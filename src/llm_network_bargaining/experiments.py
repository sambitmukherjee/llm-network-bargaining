"""Run new, separately indexed experiments with the approved game and policies.

The public entry point is ``python -m llm_network_bargaining.experiments``.
This module never edits the saved study indexes or invokes the frozen study CLI.
"""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import uuid
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
import yaml

from .config import ExperimentConfig, ModelAssignment, ModelSpec
from .engine import run_episode
from .networks import get_network
from .model_client import FatalAPIError
from .rule_based_agents import (AGENTS, POLICY_VERSION, STUDY_ID, STUDY_SEED,
                                KeyedDraws, RuleBasedAgent, node_seed)
from .rule_based_records import digest, file_sha256, write_record
from .seeds import derive_seed

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_SCHEMA = "user-experiment-v1"
RULE_SCHEMA = "user-rule-based-events-v1"
FIXTURE = "fixture_equal_split"
CORE_FILES = ("__init__.py", "actions.py", "adapters.py", "config.py", "engine.py",
              "fake_client.py", "llm_agent.py", "model_client.py", "names.py", "networks.py",
              "observation.py", "prompts.py", "_prompt_examples.py", "quiz.py", "runlog.py",
              "runner.py", "schema.py", "seeds.py", "structure.py", "rule_based_agents.py",
              "rule_based_records.py", "rule_based_validation.py", "experiments.py",
              "experiment_analysis.py")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with temporary.open("x") as target:
        json.dump(value, target, sort_keys=True, indent=2, allow_nan=False)
        target.write("\n")
        target.flush()
        os.fsync(target.fileno())
    os.replace(temporary, path)


def safe_path(root, relative):
    path = (Path(root) / relative).resolve()
    require(path.is_relative_to(Path(root).resolve()), "Experiment path escapes its output directory")
    return path


def output_root(path):
    path = Path(path).resolve()
    require(path != ROOT and not ROOT.is_relative_to(path), "Output must not contain the repository")
    if path.is_relative_to(ROOT):
        base = ROOT / "outputs/experiments"
        require(path != base and path.is_relative_to(base),
                "New outputs inside the repository must be under outputs/experiments/<name>/")
    return path


class ExperimentSpec(BaseModel):
    """Portable new-batch configuration; no secrets or historical workspace files."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["llm", "rule_based"]
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    seed: int = Field(ge=0)
    networks: list[str] = Field(min_length=1)
    knowledge: list[Literal["full_map", "own_links"]] = Field(default_factory=lambda: ["full_map"])
    episodes: int = Field(default=2, ge=1)
    rounds: int = Field(default=24, ge=1)
    policies: list[Literal["equal_split", "zero_intelligence", "adaptive_aspiration"]] = Field(default_factory=list)
    seed_scheme: Literal["new", "published_main"] = "new"
    models: dict[str, ModelSpec] = Field(default_factory=dict)
    assignments: list[ModelAssignment] = Field(default_factory=list)

    @model_validator(mode="after")
    def references(self) -> Self:
        for values, label in [(self.networks, "networks"), (self.knowledge, "knowledge"),
                              (self.policies, "policies")]:
            require(bool(values) or label == "policies", label + " cannot be empty")
            require(len(values) == len(set(values)), label + " cannot contain duplicates")
        for name in self.networks:
            try:
                network = get_network(name)
            except KeyError:
                raise ValueError("Unknown network: " + name) from None
            require(network.kind == "exchange" and network.pie == 24,
                    "New experiments support exchange networks with a 24-point deal")
        if self.kind == "llm":
            require(not self.policies and self.seed_scheme == "new", "LLM configs use models and assignments")
            require(bool(self.models) and bool(self.assignments), "LLM configs need models and assignments")
            self.llm_config()
        else:
            require(bool(self.policies) and not self.models and not self.assignments,
                    "Rule-based configs need policies and cannot contain model assignments")
            if self.seed_scheme == "published_main":
                require(self.seed == STUDY_SEED and self.rounds == 24 and self.knowledge == ["full_map"],
                        "published_main requires seed 20261216, 24 rounds and full_map only")
        return self

    def llm_config(self):
        config = ExperimentConfig.model_validate(dict(
            name=self.name, seed=self.seed, networks=self.networks, knowledge=self.knowledge,
            models=self.models, assignments=self.assignments,
            settings={"rounds": self.rounds, "episodes_per_condition": self.episodes}))
        config._source_sha256 = digest(self.model_dump(mode="json"))
        return config


def load_spec(path):
    source = Path(path).read_bytes()
    value = yaml.safe_load(source)
    require(isinstance(value, dict), "The experiment config must be a YAML mapping")
    return ExperimentSpec.model_validate(value), source


def implementation():
    package = Path(__file__).resolve().parent
    return {name: file_sha256(package / name) for name in CORE_FILES}


def runtime():
    return {"python": platform.python_version(), **{
        name: importlib.metadata.version(name) for name in ("numpy", "networkx", "pydantic", "openai", "pandas")}}


def policy_seeds(spec, network, index):
    nodes = get_network(network).nodes
    if spec.seed_scheme == "published_main":
        return {node: node_seed("main", network, index, node) for node in nodes}
    return {node: derive_seed(spec.seed, "user_rule_based_v1", "policy", network, index, node)
            for node in nodes}


def plan(spec):
    if spec.kind == "llm":
        from .runner import plan_jobs
        return [{"job_id": job.condition.key + "/" + str(job.episode_index),
            "condition_key": job.condition.key, "network_id": job.condition.network_id,
            "knowledge": job.condition.knowledge_setting, "agent": job.condition.assignment_name,
            "identity": job.episode_index, "environment_seed": job.episode_seed,
            "artifact": str(Path("logs") / job.log_dir / f"episode_{job.episode_index:03d}.jsonl.gz")}
            for job in plan_jobs([spec.llm_config()])]
    jobs = []
    for network in spec.networks:
        for setting in spec.knowledge:
            for policy in spec.policies:
                condition = f"{spec.name}/{network}/{setting}/{policy}"
                for index in range(spec.episodes):
                    environment = (derive_seed(STUDY_SEED, STUDY_ID, "main", "environment", network, index)
                        if spec.seed_scheme == "published_main" else
                        derive_seed(spec.seed, "user_rule_based_v1", "environment", network, index))
                    jobs.append({"job_id": condition + "/" + str(index), "condition_key": condition,
                        "network_id": network, "knowledge": setting, "agent": policy, "identity": index,
                        "environment_seed": environment, "environment_group_id": f"{network}/{index}",
                        "node_policy_seeds": policy_seeds(spec, network, index),
                        "artifact": f"logs/{network}/{setting}/{policy}/{index:04d}.jsonl.gz"})
    return jobs


def mode_for(spec, live):
    require(not live or spec.kind == "llm", "--live applies only to LLM experiments")
    return "rule_based" if spec.kind == "rule_based" else "live" if live else "offline_fixture"


def manifest_identity(spec, source_sha256, live):
    return {"schema": MANIFEST_SCHEMA, "spec": spec.model_dump(mode="json"),
        "input_config_sha256": source_sha256, "mode": mode_for(spec, live),
        "implementation": implementation(), "runtime": runtime(), "jobs": plan(spec)}


def read_manifest(root):
    value = json.loads(safe_path(root, "experiment.json").read_text())
    require(value["identity"]["schema"] == MANIFEST_SCHEMA, "Unsupported new-experiment manifest")
    require(digest(value["identity"]) == value["manifest_sha256"], "Experiment manifest checksum differs")
    spec = ExperimentSpec.model_validate(value["identity"]["spec"])
    require(value["identity"]["jobs"] == plan(spec), "Manifest jobs differ from their configuration/seeds")
    require(file_sha256(safe_path(root, "input.yaml")) == value["identity"]["input_config_sha256"],
            "Saved input config bytes differ")
    return value, spec


@contextmanager
def read_only_git():
    """The reused LLM provenance reader must not refresh the user's Git index."""
    old = os.environ.get("GIT_OPTIONAL_LOCKS")
    os.environ["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("GIT_OPTIONAL_LOCKS", None)
        else:
            os.environ["GIT_OPTIONAL_LOCKS"] = old


def rule_job(job, spec, root, manifest):
    """Write a new-schema attempt; promote it only after independent validation."""
    from .experiment_analysis import validate_rule
    attempt = uuid.uuid4().hex
    folder = safe_path(root, "attempts/" + job["job_id"])
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (attempt + ".partial.jsonl.gz")
    receipt_path = folder / (attempt + ".json")
    receipt = {"job_id": job["job_id"], "started_utc": now(), "status": "RUNNING"}
    atomic_json(receipt_path, receipt)
    try:
        agents = {node: RuleBasedAgent(job["agent"], KeyedDraws(seed))
                  for node, seed in job["node_policy_seeds"].items()}
        result = run_episode(get_network(job["network_id"]), agents, knowledge=job["knowledge"],
            n_rounds=spec.rounds, n_phases=3, episode_seed=job["environment_seed"])
        header = {"type": "header", "schema": RULE_SCHEMA, "job": job,
            "job_sha256": digest(job), "manifest_sha256": manifest["manifest_sha256"],
            "policy_version": POLICY_VERSION, "protocol": {"rounds": spec.rounds, "phases": 3, "pie": 24},
            "execution": {"attempt_id": attempt, "started_utc": receipt["started_utc"]}}
        write_record(partial, header, result)
        validate_rule(partial, job, spec, manifest["manifest_sha256"])
        target = safe_path(root, job["artifact"])
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(partial, target)  # Atomic no-overwrite promotion, never a backup of original data.
        partial.unlink()
        receipt.update(status="COMPLETE", artifact=job["artifact"])
    except Exception as error:
        receipt.update(status="FAILED", error=str(error),
                       partial=str(partial.relative_to(root)) if partial.exists() else None)
    finally:
        receipt["finished_utc"] = now()
        atomic_json(receipt_path, receipt)
    return receipt


def fixture_client(spec):
    from .fake_client import BotResponder, FakeChatClient
    class StreamingFixture(FakeChatClient):
        async def complete(self, request):
            try:
                return await super().complete(request)
            finally:
                self.requests.clear()  # Full requests are already retained in episode logs.
    nodes = {node for name in spec.networks for node in get_network(name).nodes}
    bots = {node: RuleBasedAgent("equal_split", KeyedDraws(derive_seed(spec.seed, "offline_fixture", node)))
            for node in nodes}
    return StreamingFixture(BotResponder(bots))


def seal_completed(root, records):
    path = root / "artifacts.json"
    index = json.loads(path.read_text()) if path.exists() else {}
    for item in records:
        info = {"sha256": item["sha256"], "bytes": item["bytes"]}
        if item["artifact"] in index:
            require(index[item["artifact"]] == info, "A completed result differs from its recorded checksum")
        index[item["artifact"]] = info
    atomic_json(path, index)


def run(spec, source, output, *, live=False, resume=False, workers=1, client=None):
    """Execute only a new owned batch; a live run needs explicit opt-in and a key."""
    from .experiment_analysis import inspect_batch
    from .rule_based_runner import acquire_lock
    root = output_root(output)
    require(1 <= workers <= 8, "workers must be between 1 and 8")
    identity = manifest_identity(spec, hashlib.sha256(source).hexdigest(), live)
    if live:
        require(bool(os.environ.get("OPENAI_API_KEY")), "Set OPENAI_API_KEY for an explicitly requested --live run")
        require(all(not s.model_id.startswith("replace-") for s in spec.models.values()),
                "Replace the example model_id with a model available to your account before --live")
    if root.exists():
        require(resume, "Output already exists; use --resume with its unchanged configuration")
        manifest, _ = read_manifest(root)
        require(identity == manifest["identity"], "Resume configuration, mode, source code or runtime differs")
    else:
        require(not resume, "Cannot resume an output directory that does not exist")
        root.mkdir(parents=True)
        manifest = {"identity": identity, "manifest_sha256": digest(identity), "created_utc": now()}
        (root / "input.yaml").write_bytes(source)
        with (root / "experiment.json").open("x") as target:
            json.dump(manifest, target, indent=2, sort_keys=True)
            target.write("\n")
    lock = acquire_lock(root)
    status = {"status": "RUNNING", "started_utc": now(), "mode": identity["mode"], "workers": workers}
    atomic_json(root / "execution.json", status)
    try:
        existing, _ = inspect_batch(root, allow_pending=True, retain_events=False)
        seal_completed(root, existing)
        done = {r["job_id"] for r in existing}
        pending = [job for job in identity["jobs"] if job["job_id"] not in done]
        print(f"{identity['mode']}: {len(done)} complete, {len(pending)} pending", flush=True)
        failures = []
        if spec.kind == "rule_based":
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(rule_job, job, spec, root, manifest) for job in pending]
                for index, future in enumerate(as_completed(futures), 1):
                    receipt = future.result()
                    if receipt["status"] != "COMPLETE":
                        failures.append(receipt)
                    if index % 100 == 0 or index == len(pending) or receipt["status"] != "COMPLETE":
                        print(f"Processed {index}/{len(pending)} new rule episodes; {len(failures)} failures", flush=True)
        elif pending:
            from .runner import plan_jobs, run_jobs
            config = spec.llm_config()
            jobs = plan_jobs([config])
            with read_only_git():
                asyncio.run(run_jobs(jobs, out_root=root / "logs", concurrency=workers,
                    dry_run_bot=None if live else FIXTURE,
                    client=client if client is not None else None if live else fixture_client(spec)))
        completed, report = inspect_batch(root, allow_pending=True, retain_events=False)
        seal_completed(root, completed)
        status.update(status="COMPLETE" if not report["pending"] and not failures else "INCOMPLETE",
                      completed=len(completed), pending=report["pending"], failed_jobs=len(failures))
    except BaseException as error:
        status.update(status="INTERRUPTED" if isinstance(error, (KeyboardInterrupt, SystemExit)) else "FAILED",
                      error=str(error))
        raise
    finally:
        status["finished_utc"] = now()
        atomic_json(root / "execution.json", status)
        lock.unlink()
    print("Results: " + str(root), flush=True)
    return status


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "run", "status", "validate", "analyze"))
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--live", action="store_true", help="Explicitly enable real LLM calls for run")
    parser.add_argument("--policy", choices=AGENTS, help="Run one policy from a rule-based config")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--window", default="second_half", help="all, second_half, or inclusive START:END")
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--analysis-seed", type=int, default=1)
    parser.add_argument("--analysis-name", default="summary", help="Fresh subfolder under analysis/")
    args = parser.parse_args(argv)
    try:
        if args.command in ("status", "validate", "analyze"):
            require(args.output is not None, "Provide --output for the existing experiment")
            require(not (args.live or args.resume or args.config or args.policy),
                    "status, validate and analyze use the saved manifest and make no new model calls")
            from .experiment_analysis import analyze, inspect_batch
            root = output_root(args.output)
            if args.command == "analyze":
                result = analyze(root, args.window, args.bootstrap, args.analysis_seed, args.analysis_name)
                print("Analysis: " + str(result), flush=True)
            else:
                _, report = inspect_batch(root, allow_pending=args.command == "status", retain_events=False)
                if args.command == "validate":atomic_json(root / "checks/validation.json", report)
                print(json.dumps(report, indent=2))
            return 0
        if args.config:
            spec, source = load_spec(args.config)
        else:
            require(args.command == "run" and args.resume and args.output is not None,
                    "Provide --config (or --resume --output for an existing batch)")
            manifest, spec = read_manifest(output_root(args.output))
            source = safe_path(args.output, "input.yaml").read_bytes()
        if args.policy:
            require(spec.kind == "rule_based" and args.policy in spec.policies, "Policy is not selected in this config")
            spec = spec.model_copy(update={"policies": [args.policy]})
        mode = mode_for(spec, args.live)
        if args.command == "plan":
            jobs = plan(spec)
            estimate = None
            if spec.kind == "llm" and any(s.price_input_per_m or s.price_output_per_m for s in spec.models.values()):
                from .runner import estimate_cost, plan_jobs
                estimate = sum(estimate_cost(job, spec.models) for job in plan_jobs([spec.llm_config()]))
            print(json.dumps({"name": spec.name, "mode": mode, "episodes": len(jobs),
                "rounds": spec.rounds, "networks": spec.networks, "knowledge": spec.knowledge,
                "policies": spec.policies, "seed": spec.seed, "seed_scheme": spec.seed_scheme,
                "configured_price_cost_estimate_usd": estimate, "plan_makes_model_calls": False,
                "example_jobs": jobs[:3]}, indent=2))
            return 0
        require(args.output is not None, "Provide --output for a new independent batch")
        result = run(spec, source, args.output, live=args.live, resume=args.resume, workers=args.workers)
        return 0 if result["status"] == "COMPLETE" else 1
    except ValidationError as error:
        details = "; ".join(".".join(map(str, e["loc"])) + ": " + e["msg"]
                            for e in error.errors(include_input=False))
        print("Invalid experiment configuration: " + details, file=sys.stderr)
        return 1
    except (ValueError, OSError, RuntimeError, KeyError, FatalAPIError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
