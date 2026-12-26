"""Independent validation and descriptive analysis of new experiment outputs."""

from collections import Counter, defaultdict
from dataclasses import asdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from .actions import Action, Decision
from .engine import Episode
from .experiments import (FIXTURE, RULE_SCHEMA, atomic_json, read_manifest, require, safe_path)
from .networks import get_network
from .rule_based_records import digest, file_sha256, phase_digest, scientific_digest
from .rule_based_validation import oracle
from .seeds import derive_seed, make_rng
from .structure import class_label, max_deals, node_classes


def validate_rule(path, job, spec, manifest_sha256):
    """Check a new record without changing the frozen study's validator/guards."""
    with gzip.open(path, "rb") as source:
        lines = list(source)
    require(len(lines) >= 4, "Incomplete rule record")
    records = [json.loads(line) for line in lines]
    header, footer = records[0], records[-1]
    events, target_record = records[1:-2], records[-2]
    require(header.get("type") == "header" and header.get("schema") == RULE_SCHEMA,
            "Unsupported new rule-record schema")
    require(footer.get("type") == "footer" and footer.get("status") == "completed", "Missing completed footer")
    require(target_record.get("type") == "round_start_targets", "Missing round-start target table")
    require(footer["body_sha256"] == hashlib.sha256(b"".join(lines[:-1])).hexdigest(), "Rule body checksum differs")
    require(header["job"] == job and header["job_sha256"] == footer["job_sha256"] == digest(job), "Rule job identity differs")
    require(header["manifest_sha256"] == manifest_sha256, "Rule manifest identity differs")
    require(header["policy_version"] == "approved-v1", "Unsupported policy version")
    require(header["protocol"] == {"rounds": spec.rounds, "phases": 3, "pie": 24}, "Rule protocol differs")
    require(footer["events"] == len(events) and footer["phase_order_sha256"] == phase_digest(events), "Rule event/order inventory differs")
    require(footer["scientific_sha256"] == scientific_digest(header, events, target_record["rows"]),
            "Rule scientific checksum differs")
    network = get_network(job["network_id"])
    rng = make_rng(derive_seed(job["environment_seed"], "turn_order"))
    orders = [[r, p, [network.nodes[int(i)] for i in rng.permutation(len(network.nodes))]]
              for r in range(1, spec.rounds + 1) for p in range(1, 4)]
    require([[e["round"], e["phase"], e["order"]] for e in events if e["type"] == "phase_start"] == orders,
            "Rule phase orders differ from the configured seed")
    episode = Episode(network, knowledge=job["knowledge"], n_rounds=spec.rounds,
                      n_phases=3, episode_seed=job["environment_seed"])
    targets = {node: None if job["agent"] == "zero_intelligence" else 12 for node in network.nodes}
    table, deals = [], {}
    cursor = 0
    policy_checks = 0

    def compare():
        nonlocal cursor, deals
        for event in episode.events_since(cursor):
            require(cursor < len(events) and event == events[cursor], "Rule engine replay differs at event " + str(cursor))
            if event["type"] == "phase_start" and event["phase"] == 1:
                table.append({"round": event["round"], "targets": dict(targets)})
            elif event["type"] == "turn":
                require(event["valid"] and event["reason"] is None, "Invalid approved-policy action")
            elif event["type"] == "deal":
                for node, points in [(event["maker"], event["maker_points"]),
                                     (event["recipient"], event["recipient_points"])]:
                    require(node not in deals, "Participant traded twice in one round")
                    require(job["agent"] == "zero_intelligence" or points >= targets[node], "Deal below aspiration")
                    deals[node] = points
            elif event["type"] == "round_end":
                require(all(event["points"][node] == deals.get(node, 0) for node in network.nodes), "Round point accounting differs")
                if job["agent"] == "adaptive_aspiration":
                    for node in network.nodes:
                        if node not in deals:
                            targets[node] = max(0, targets[node] - 1)
                        elif deals[node] > targets[node]:
                            targets[node] = min(24, targets[node] + 1)
                deals = {}
            cursor += 1

    compare()
    while True:
        pending = episode.next_turn()
        compare()
        if pending is None:
            break
        require(cursor < len(events), "Missing requested rule turn")
        turn = events[cursor]
        expected_action, expected_meta = oracle(pending.observation, job["agent"], targets[pending.agent],
                                                job["node_policy_seeds"][pending.agent])
        require(turn["type"] == "turn" and not turn["auto"], "Missing requested turn")
        require(turn["requested"] == expected_action, "Independent policy action differs")
        require(turn["meta"] == expected_meta, "Independent policy draws/threshold differ")
        policy_checks += 1
        episode.submit(Decision(Action(**turn["requested"]), turn["meta"]))
        compare()
    require(episode.finished and cursor == len(events), "Incomplete rule replay")
    require(sum(e["type"] == "round_end" for e in events) == spec.rounds, "Rule round count differs")
    require(footer["totals"] == episode.result().totals and target_record["rows"] == table, "Rule totals/targets differ")
    return {"header": header, "events": events, "targets": table, "footer": footer,
            "scientific_sha256": footer["scientific_sha256"], "policy_checks": policy_checks}


def validate_llm(path, job, spec, mode):
    from .replay import replay_log
    from .runlog import read_log
    log = read_log(path)
    header, footer = log.header, log.footer
    config = spec.llm_config()
    require(footer is not None and footer["status"] == "completed", "Missing completed LLM footer")
    expected = {"config_name": spec.name, "config_sha256": config.source_sha256,
        "condition_key": job["condition_key"], "network_id": job["network_id"],
        "knowledge": job["knowledge"], "assignment": job["agent"],
        "episode_index": job["identity"], "episode_seed": job["environment_seed"],
        "settings": config.settings.model_dump(), "models": {k: v.model_dump() for k, v in spec.models.items()},
        "dry_run_bot": FIXTURE if mode == "offline_fixture" else None}
    require(all(header.get(key) == value for key, value in expected.items()), "LLM header differs from its experiment manifest")
    replay = replay_log(path)
    require(replay.ok, "LLM replay failed: " + "; ".join(replay.mismatches))
    require(sum(e["type"] == "round_end" for e in log.events) == spec.rounds, "LLM round count differs")
    require(len(log.quizzes) == len(get_network(job["network_id"]).nodes), "Missing LLM rules quizzes")
    scientific = {"header": expected, "events": [{k: v for k, v in e.items() if k != "meta"} for e in log.events],
                  "totals": footer["totals"]}
    return {"header": header, "events": log.events, "footer": footer,
            "scientific_sha256": digest(scientific), "policy_checks": 0}


def inspect_batch(root, *, allow_pending=False, retain_events=True, consume=None):
    """Validate all completed files and report missing/failed work explicitly."""
    root = Path(root).resolve()
    manifest, spec = read_manifest(root)
    identity = manifest["identity"]
    jobs = identity["jobs"]
    expected = {job["artifact"]: job for job in jobs}
    for parent in (root / "logs", root / "attempts", root / "checks", root / "analysis"):
        safe_path(root, parent.relative_to(root))
    index_path = safe_path(root, "artifacts.json")
    sealed = json.loads(index_path.read_text()) if index_path.exists() else {}
    for name, recorded in sealed.items():
        require(name in expected, "Checksum index names an unknown completed record")
        path = safe_path(root, name)
        require(path.is_file() and recorded == {"sha256": file_sha256(path), "bytes": path.stat().st_size},
                "Completed record differs from its saved checksum: " + name)
    attempts = 0
    if (root / "logs").exists():
        for path in (root / "logs").rglob("*"):
            safe_path(root, path.relative_to(root))
            if not path.is_file() or not path.name.endswith((".jsonl.gz", ".partial.jsonl")):
                continue
            relative = str(path.relative_to(root))
            if relative in expected:
                continue
            if spec.kind == "rule_based":
                raise ValueError("Unknown completed rule artifact: " + relative)
            from .runlog import read_log
            match = re.fullmatch(r"episode_(\d+)\.(?:(?:failed|interrupted)\d+\.jsonl\.gz|partial\.jsonl)", path.name)
            require(match is not None, "Unknown LLM attempt filename: " + relative)
            completed_name = str(path.parent.relative_to(root) / f"episode_{int(match.group(1)):03d}.jsonl.gz")
            require(completed_name in expected, "Attempt is outside the planned jobs")
            log = read_log(path)
            if log.header:
                job = expected[completed_name]
                require(log.header["config_sha256"] == spec.llm_config().source_sha256
                    and log.header["condition_key"] == job["condition_key"]
                    and log.header["episode_index"] == job["identity"]
                    and log.header["episode_seed"] == job["environment_seed"]
                    and log.header.get("dry_run_bot") == (FIXTURE if identity["mode"] == "offline_fixture" else None),
                    "LLM attempt identity/mode differs")
            attempts += 1
    completed = []
    invalid_turns = 0
    for job in jobs:
        path = safe_path(root, job["artifact"])
        if not path.exists():
            continue
        require(path.is_file(), "Expected a completed record file")
        record = (validate_rule(path, job, spec, manifest["manifest_sha256"])
                  if spec.kind == "rule_based" else validate_llm(path, job, spec, identity["mode"]))
        item = {**record, "job": job, "job_id": job["job_id"], "artifact": job["artifact"],
                "sha256": file_sha256(path), "bytes": path.stat().st_size}
        invalid_turns += sum(e["type"] == "turn" and not e["auto"] and not e["valid"] for e in record["events"])
        if consume is not None:
            consume(item)
        if not retain_events:
            item = {k: v for k, v in item.items() if k not in ("header", "events", "targets", "footer")}
        completed.append(item)
    if spec.kind == "rule_based" and (root / "attempts").exists():
        for path in (root / "attempts").rglob("*.json"):
            safe_path(root, path.relative_to(root))
            # Stale-lock recovery receipts are not episode failures.
            if "interrupted_execution_locks" in path.parts:
                continue
            attempts += json.loads(path.read_text()).get("status") != "COMPLETE"
    pending = len(jobs) - len(completed)
    report = {"passed": True, "mode": identity["mode"], "intended": len(jobs),
        "completed": len(completed), "pending": pending, "noncompleted_attempts": attempts,
        "independent_policy_turns_checked": sum(r["policy_checks"] for r in completed),
        "invalid_requested_turns": invalid_turns,
        "new_model_calls": False, "saved_study_indexes_used": False}
    require(allow_pending or pending == 0, f"Batch has {pending} pending episodes; use status or resume before analysis")
    return completed, report


def selected_window(rounds, window):
    if window == "all":
        return 1, rounds
    if window == "second_half":
        return rounds // 2 + 1, rounds
    require(re.fullmatch(r"\d+:\d+", window) is not None, "Window must be all, second_half or START:END")
    first, last = map(int, window.split(":"))
    require(1 <= first <= last <= rounds, "Window is outside the experiment rounds")
    return first, last


def episode_metrics(record, first, last):
    job, events = record["job"], record["events"]
    network = get_network(job["network_id"])
    points = {e["round"]: e["points"] for e in events if e["type"] == "round_end" and first <= e["round"] <= last}
    deals = [e for e in events if e["type"] == "deal" and first <= e["round"] <= last]
    traded = {(e["round"], node) for e in deals for node in (e["maker"], e["recipient"])}
    count = last - first + 1
    require(set(points) == set(range(first, last + 1)), "Missing selected round outcome")
    require(all(sum(points[r].values()) == 24 * sum(e["round"] == r for e in deals) for r in points),
            "Analysis point/deal accounting differs")
    common = {"job_id": job["job_id"], "condition": job["condition_key"], "network": job["network_id"],
              "knowledge": job["knowledge"], "agent": job["agent"], "episode": job["identity"],
              "environment_seed": job["environment_seed"], "first_round": first, "last_round": last}
    nodes = []
    for node in network.nodes:
        received = [points[r][node] / 24 for r in points if (r, node) in traded]
        nodes.append({**common, "node": node, "earnings": sum(points[r][node] for r in points) / count,
                      "participation": len(received) / count,
                      "conditional_share": float(np.mean(received)) if received else None})
    classes = []
    for members in node_classes(network):
        selected = [r for r in nodes if r["node"] in members]
        defined = [r["conditional_share"] for r in selected if r["conditional_share"] is not None]
        classes.append({**common, "node_class": class_label(members),
            "earnings": float(np.mean([r["earnings"] for r in selected])),
            "participation": float(np.mean([r["participation"] for r in selected])),
            "conditional_share": float(np.mean(defined)) if defined else None,
            "defined_share_members": len(defined), "members": len(members)})
    efficiency = {**common, "efficiency": len(deals) / (max_deals(network) * count)}
    return nodes, classes, efficiency


def interval(values, draws, seed):
    values = np.array([np.nan if v is None else v for v in values], dtype=float)
    rng = make_rng(seed)
    samples = values[rng.integers(0, len(values), size=(draws, len(values)))]
    counts = np.sum(np.isfinite(samples), axis=1)
    means = np.divide(np.nansum(samples, axis=1), counts,
                      out=np.full(draws, np.nan), where=counts > 0)
    undefined = int(np.sum(counts == 0))
    reason = ("fewer_than_two_defined_episodes" if np.sum(np.isfinite(values)) < 2
              else "more_than_five_percent_undefined_draws" if undefined > .05 * draws else None)
    lower, upper = (None, None) if reason else tuple(float(v) for v in np.quantile(
        means[np.isfinite(means)], [.025, .975], method="linear"))
    return lower, upper, undefined, reason


def write_csv(path, records):
    fields = list(dict.fromkeys(k for r in records for k in r))
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)


def analyze(root, window="second_half", draws=2000, seed=1, name="summary"):
    require(draws >= 10 and seed >= 0, "Use at least 10 bootstrap draws and a nonnegative analysis seed")
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name) is not None, "Use a simple analysis folder name")
    root = Path(root).resolve()
    manifest, spec = read_manifest(root)
    first, last = selected_window(spec.rounds, window)
    destination = safe_path(root, "analysis/" + name)
    require(not destination.exists(), "Analysis already exists; choose a fresh --analysis-name")
    nodes, classes, efficiencies = [], [], []
    groups = defaultdict(list)
    def consume(record):
        ns, cs, efficiency = episode_metrics(record, first, last)
        nodes.extend(ns); classes.extend(cs); efficiencies.append(efficiency)
        for row in cs:
            for metric in ["earnings", "participation", "conditional_share"]:
                groups[row["condition"], row["node_class"], metric].append(row[metric])
        groups[efficiency["condition"], "all", "efficiency"].append(efficiency["efficiency"])
    _, validation = inspect_batch(root, retain_events=False, consume=consume)
    summaries = []
    for (condition, node_class, metric), values in sorted(groups.items()):
        defined = [v for v in values if v is not None]
        lower, upper, undefined, reason = interval(values, draws, derive_seed(seed, condition, node_class, metric))
        summaries.append({"mode": manifest["identity"]["mode"], "condition": condition,
            "node_class": node_class, "metric": metric,
            "estimate": float(np.mean(defined)) if defined else None,
            "ci_lower": lower, "ci_upper": upper, "defined_episodes": len(defined),
            "total_episodes": len(values), "undefined_episodes": len(values) - len(defined),
            "undefined_bootstrap_draws": undefined, "interval_withheld_reason": reason})
    destination.mkdir(parents=True)
    for filename, rows in [("episode_nodes.csv", nodes), ("episode_classes.csv", classes),
                           ("episode_efficiency.csv", efficiencies), ("summary.csv", summaries)]:
        write_csv(destination / filename, rows)
    atomic_json(destination / "summary.json", {"validation": validation, "window": [first, last],
        "bootstrap_draws": draws, "analysis_seed": seed, "sampling_unit": "episode",
        "intervals": "resample all episodes, retaining missingness; pointwise percentile intervals withheld with fewer than two defined episodes or over 5% undefined draws",
        "no_trade_share": "undefined", "zero_payoff_deal_counts_as_participation": True,
        "conditional_share": "defined participant means, then equal class members, then equal episodes",
        "hypothesis_tests": 0, "summary": summaries})
    lines = ["# New experiment summary", "", "Mode: " + manifest["identity"]["mode"] + ".",
        f"Rounds {first}–{last}; independent replication unit: episode.", "",
        "| Condition | Class | Measure | Mean | 95% interval | Defined episodes |",
        "| --- | --- | --- | ---: | --- | ---: |"]
    for row in summaries:
        fmt = lambda x: "undefined" if x is None else f"{x:.4f}"
        bounds = "withheld" if row["ci_lower"] is None else f"[{fmt(row['ci_lower'])}, {fmt(row['ci_upper'])}]"
        lines.append(f"| {row['condition']} | {row['node_class']} | {row['metric']} | {fmt(row['estimate'])} | {bounds} | {row['defined_episodes']}/{row['total_episodes']} |")
    (destination / "README.md").write_text("\n".join(lines) + "\n")
    return destination
