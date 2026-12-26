"""New batches: exact policies, offline requests, independent validation and resume."""

from dataclasses import replace
import gzip
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from llm_network_bargaining import experiments as exp
from llm_network_bargaining.experiment_analysis import (analyze, episode_metrics, inspect_batch,
                                                       validate_rule)
from llm_network_bargaining.rule_based_records import read_episode

ROOT = Path(__file__).resolve().parents[1]


def specification(kind="rule_based", **updates):
    data = {"kind": kind, "name": "example", "seed": 1729, "networks": ["line3"],
            "knowledge": ["full_map"], "episodes": 2, "rounds": 4}
    if kind == "rule_based":
        data["policies"] = list(exp.AGENTS)
    else:
        data["models"] = {"test": {"provider": "openai", "model_id": "fixture-model",
            "max_completion_tokens": 300, "price_input_per_m": 0,
            "price_cached_input_per_m": 0, "price_output_per_m": 0}}
        data["assignments"] = [{"name": "test", "default": "test"}]
    data.update(updates)
    source = yaml.safe_dump(data).encode()
    return exp.ExperimentSpec.model_validate(data), source


def test_offline_llm_complete_validation_analysis_and_noop_resume(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    spec, source = specification("llm", knowledge=["full_map", "own_links"])
    root = tmp_path / "offline batch"
    assert exp.run(spec, source, root, workers=2)["status"] == "COMPLETE"
    rows, report = inspect_batch(root)
    assert report["completed"] == 4 and report["mode"] == "offline_fixture"
    assert all(r["header"]["dry_run_bot"] == exp.FIXTURE for r in rows)
    hashes = {r["artifact"]: r["sha256"] for r in rows}
    def refuse(*args, **kwargs):
        raise AssertionError("No fixture request should occur when resuming complete outputs")
    monkeypatch.setattr(exp, "fixture_client", refuse)
    # A completed resume should not even construct a fake client.
    assert exp.run(spec, source, root, resume=True)["status"] == "COMPLETE"
    assert {r["artifact"]: r["sha256"] for r in inspect_batch(root)[0]} == hashes
    target = analyze(root, draws=20)
    summary = json.loads((target / "summary.json").read_text())
    assert summary["sampling_unit"] == "episode" and summary["hypothesis_tests"] == 0
    assert {r["metric"] for r in summary["summary"]} == {"earnings", "participation", "conditional_share", "efficiency"}
    with pytest.raises(ValueError, match="already exists"):
        analyze(root, draws=20)


def test_modes_and_changed_config_are_rejected_before_any_requests(tmp_path, monkeypatch):
    spec, source = specification("llm")
    root = tmp_path / "batch"
    exp.run(spec, source, root)
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    before = (root / "experiment.json").read_bytes()
    for changed, live in [(spec, True), (spec.model_copy(update={"seed": 1}), False)]:
        with pytest.raises(ValueError, match="Resume configuration"):
            exp.run(changed, source, root, live=live, resume=True)
    assert (root / "experiment.json").read_bytes() == before
    with pytest.raises(ValueError, match="already exists"):
        exp.run(spec, source, root)


def test_cli_never_enters_live_without_explicit_flag_key_and_model(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.yaml"
    spec, source = specification("llm")
    path.write_bytes(source)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    root = tmp_path / "missing key"
    assert exp.main(["run", "--config", str(path), "--output", str(root), "--live"]) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err and not root.exists()
    assert exp.main(["plan", "--config", str(path)]) == 0
    assert not root.exists()


@pytest.mark.parametrize("relative", ["data/new", "paper/social_sim_2027/new", "runs/new", "outputs/reproduction/new", "src/new"])
def test_saved_inputs_and_other_outputs_cannot_be_collection_destinations(relative):
    with pytest.raises(ValueError, match="outputs/experiments"):
        exp.output_root(ROOT / relative)


def test_rule_workers_are_deterministic_and_seeds_couple_policies_and_settings(tmp_path):
    spec, source = specification(networks=["line3", "star4"], knowledge=["full_map", "own_links"])
    jobs = exp.plan(spec)
    for network in spec.networks:
        for index in range(2):
            selected = [j for j in jobs if j["network_id"] == network and j["identity"] == index]
            assert len({j["environment_seed"] for j in selected}) == 1
            assert all(j["node_policy_seeds"] == selected[0]["node_policy_seeds"] for j in selected)
    first, second = tmp_path / "one", tmp_path / "two"
    exp.run(spec, source, first, workers=1)
    exp.run(spec, source, second, workers=3)
    a, _ = inspect_batch(first); b, report = inspect_batch(second)
    assert report["independent_policy_turns_checked"] > 0
    assert [r["scientific_sha256"] for r in a] == [r["scientific_sha256"] for r in b]
    before = {r["artifact"]: r["sha256"] for r in a}
    exp.run(spec, source, first, resume=True)
    assert before == {r["artifact"]: r["sha256"] for r in inspect_batch(first)[0]}


@pytest.mark.parametrize("network", ["pair", "line3", "line4", "line5", "star3", "star4", "stem", "triangle"])
def test_explicit_published_main_seeds_reproduce_original_policy_actions(tmp_path, network):
    spec, source = specification(seed=20261216, seed_scheme="published_main", networks=[network], episodes=1, rounds=24)
    root = tmp_path / network
    exp.run(spec, source, root)
    rows, _ = inspect_batch(root)
    for row in rows:
        policy = row["job"]["agent"]
        original = ROOT / f"data/rule_based/main/{network}/{policy}/0000.jsonl.gz"
        _, events, targets, _ = read_episode(original)
        assert row["events"] == events
        assert row["targets"] == targets


def test_saved_checksum_and_independent_policy_checks_both_detect_changes(tmp_path):
    spec, source = specification(policies=["zero_intelligence"], episodes=1)
    root = tmp_path / "tamper"
    exp.run(spec, source, root)
    row = inspect_batch(root)[0][0]
    path = root / row["artifact"]
    original = path.read_bytes()
    with gzip.open(path, "rt") as stream:
        records = [json.loads(line) for line in stream]
    turn = next(r for r in records if r["type"] == "turn" and not r["auto"])
    turn["meta"]["draws"][0]["u"] = .999999
    from llm_network_bargaining.rule_based_records import encoded, scientific_digest
    body = b"".join(encoded(r) + b"\n" for r in records[:-1])
    records[-1]["body_sha256"] = hashlib.sha256(body).hexdigest()
    records[-1]["scientific_sha256"] = scientific_digest(records[0], records[1:-2], records[-2]["rows"])
    with gzip.open(path, "wb") as stream:
        stream.write(body + encoded(records[-1]) + b"\n")
    with pytest.raises(ValueError, match="saved checksum"):
        inspect_batch(root)
    manifest, _ = exp.read_manifest(root)
    with pytest.raises(ValueError, match="draws/threshold"):
        validate_rule(path, row["job"], spec, manifest["manifest_sha256"])
    assert path.read_bytes() != original


def test_failure_is_retained_and_resume_restarts_only_pending_rule_episode(tmp_path, monkeypatch):
    spec, source = specification(policies=["equal_split"], episodes=2)
    root = tmp_path / "resume"
    original = exp.run_episode
    calls = 0
    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("fixture interruption")
        return original(*args, **kwargs)
    with monkeypatch.context() as guard:
        guard.setattr(exp, "run_episode", fail_once)
        assert exp.run(spec, source, root)["status"] == "INCOMPLETE"
    rows, report = inspect_batch(root, allow_pending=True)
    assert report["completed"] == report["pending"] == 1
    saved = rows[0]["sha256"]
    with pytest.raises(ValueError, match="pending episodes"):
        analyze(root, draws=20)
    assert exp.run(spec, source, root, resume=True)["status"] == "COMPLETE"
    assert inspect_batch(root)[0][1]["sha256"] == saved
    assert any(json.loads(p.read_text()).get("status") == "FAILED" for p in (root / "attempts").rglob("*.json"))


def test_zero_point_deal_is_participation_and_no_trade_share_stays_undefined():
    # A three-node round: A trades with B for zero, C does not trade.
    record = {"job": {"job_id": "example/0", "condition_key": "example", "network_id": "line3",
              "knowledge": "full_map", "agent": "fixture", "identity": 0, "environment_seed": 1},
              "events": [{"type": "deal", "round": 1, "maker": "A", "recipient": "B",
                          "maker_points": 0, "recipient_points": 24},
                         {"type": "round_end", "round": 1, "points": {"A": 0, "B": 24, "C": 0}}]}
    nodes, classes, efficiency = episode_metrics(record, 1, 1)
    by = {r["node"]: r for r in nodes}
    assert by["A"]["participation"] == 1 and by["A"]["conditional_share"] == 0
    assert by["C"]["participation"] == 0 and by["C"]["conditional_share"] is None
    endpoints = next(r for r in classes if r["node_class"] == "A|C")
    assert endpoints["conditional_share"] == 0 and endpoints["defined_share_members"] == 1
    assert efficiency["efficiency"] == 1


def test_llm_interrupted_attempt_is_preserved_and_resumed_offline(tmp_path):
    from llm_network_bargaining.fake_client import FakeChatClient
    from llm_network_bargaining.model_client import FatalAPIError
    spec, source = specification("llm", episodes=1)
    root = tmp_path / "interrupted llm"
    with pytest.raises(FatalAPIError, match="offline interruption"):
        exp.run(spec, source, root, client=FakeChatClient(lambda request: FatalAPIError("offline interruption")))
    assert len(list(root.rglob("*.partial.jsonl"))) == 1
    assert exp.run(spec, source, root, resume=True)["status"] == "COMPLETE"
    rows, report = inspect_batch(root)
    assert len(rows) == 1 and report["noncompleted_attempts"] == 1
    assert len(list(root.rglob("*.interrupted*.jsonl.gz"))) == 1


def test_analysis_keeps_undefined_episodes_in_resampling():
    from llm_network_bargaining.experiment_analysis import interval
    lower, upper, undefined, reason = interval([None, None, None], 100, 1)
    assert lower is upper is None and undefined == 100 and reason
    lower, upper, undefined, reason = interval([0., 1., None], 2000, 1)
    assert lower is not None and upper is not None and undefined > 0 and reason is None


def test_unowned_directories_and_escaped_symlinks_are_not_overwritten(tmp_path):
    spec, source = specification()
    root = tmp_path / "someone elses output"
    root.mkdir()
    marker = root / "keep.txt"
    marker.write_text("keep these bytes")
    with pytest.raises(ValueError, match="already exists"):
        exp.run(spec, source, root)
    with pytest.raises(FileNotFoundError):
        exp.run(spec, source, root, resume=True)
    assert marker.read_text() == "keep these bytes" and not (root / "experiment.json").exists()
    safe = tmp_path / "owned"
    exp.run(spec, source, safe)
    external = tmp_path / "external"
    external.mkdir()
    (safe / "checks").symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes"):
        inspect_batch(safe)
    assert not list(external.iterdir())


def test_live_lock_stops_new_wrapper_before_any_record_change(tmp_path):
    import os
    import socket
    spec, source = specification(episodes=1)
    root = tmp_path / "locked"
    exp.run(spec, source, root)
    hashes = (root / "artifacts.json").read_bytes()
    lock = root / ".execution.lock"
    lock.write_text(json.dumps({"pid": os.getpid(), "hostname": socket.gethostname()}))
    with pytest.raises(RuntimeError, match="live process"):
        exp.run(spec, source, root, resume=True)
    assert (root / "artifacts.json").read_bytes() == hashes and lock.exists()


def test_live_placeholder_and_incompatible_published_design_fail_before_output(tmp_path, monkeypatch, capsys):
    spec, source = exp.load_spec(ROOT / "configs/examples/llm_small.yaml")
    monkeypatch.setenv("OPENAI_API_KEY", "local-test-placeholder")
    with pytest.raises(ValueError, match="Replace the example model_id"):
        exp.run(spec, source, tmp_path / "must not exist", live=True)
    assert not (tmp_path / "must not exist").exists()
    for updates in [{"seed": 1}, {"rounds": 4}, {"knowledge": ["own_links"]}]:
        with pytest.raises(ValueError, match="published_main requires"):
            specification(seed=updates.get("seed", 20261216), seed_scheme="published_main",
                rounds=updates.get("rounds", 24), knowledge=updates.get("knowledge", ["full_map"]))
