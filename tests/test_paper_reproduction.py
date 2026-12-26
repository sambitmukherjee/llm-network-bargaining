"""Offline input boundaries, identity coupling and portable saved-record loading."""

from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from llm_network_bargaining.reproduction.data import NETWORKS, POLICIES, PaperData


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def study():
    return PaperData(ROOT)


def test_original_sample_identity_and_independent_information_arms(study):
    records = list(study.iter_llm())
    assert len({r.record_id for r in records}) == 160
    assert Counter((r.network, r.knowledge) for r in records) == {
        (network, knowledge): 10 for network in NETWORKS for knowledge in ("full_map", "own_links")}
    full = study.llm("minimum_study/line3/full_map/terra/000")
    own = study.llm("own_links_arm/line3/own_links/terra/000")
    assert full != own and full.environment_seed != own.environment_seed
    assert study.llm_from_historical_path(full.historical_path) == full
    assert [r.record_id for r in records] == sorted(r.record_id for r in records)


def test_policy_environment_groups_and_complete_matched_source_ids(study):
    main = list(study.iter_rule_based("main"))
    matched = list(study.iter_rule_based("matched"))
    assert Counter(r.policy for r in main) == {policy: 8000 for policy in POLICIES}
    assert Counter(r.policy for r in matched) == {policy: 160 for policy in POLICIES}
    assert Counter(r.knowledge for r in matched) == {"full_map": 240, "own_links": 240}
    for sample, expected_groups in ((main, 8000), (matched, 160)):
        groups = defaultdict(list)
        for ref in sample:
            groups[ref.pairing_key].append(ref)
            assert study.rule_based(ref.historical_path) == ref
        assert len(groups) == expected_groups
        for rows in groups.values():
            assert {r.policy for r in rows} == set(POLICIES)
            assert len({(r.environment_seed, r.phase_order_sha256) for r in rows}) == 1
    sources = Counter(study.matched_source(r).record_id for r in matched)
    assert sources == {r.record_id: 3 for r in study.iter_llm()}
    for ref in matched:
        source = study.matched_source(ref)
        assert (source.environment_seed, source.network, source.knowledge) == (
            ref.environment_seed, ref.network, ref.knowledge)
    with pytest.raises(ValueError, match="only for matched"):
        study.matched_source(main[0])


@pytest.mark.parametrize("knowledge", ["full_map", "own_links"])
def test_existing_llm_reader_on_original_compressed_records(study, knowledge):
    ref = next(study.iter_llm(network="line3", knowledge=knowledge))
    records = study.read(ref)
    assert records.header["episode_seed"] == ref.environment_seed
    assert records.header["knowledge"] == knowledge
    assert records.failure is None and records.footer["status"] == "completed"
    assert len([r for r in records.events if r["type"] == "round_end"]) == 24


@pytest.mark.parametrize("sample", ["main", "matched"])
@pytest.mark.parametrize("policy", POLICIES)
def test_existing_rule_reader_retains_envelope_and_targets(study, sample, policy):
    ref = next(study.iter_rule_based(sample, policy=policy, network="line5"))
    header, events, targets, footer = study.read(ref)
    assert header["job"]["job_id"] == ref.record_id
    assert footer["status"] == "completed" and len(targets) == 24
    assert len([r for r in events if r["type"] == "phase_start"]) == 72


@pytest.fixture
def relocated(tmp_path, study):
    root = tmp_path / "public copy"
    llm = study.llm("own_links_arm/line3/own_links/terra/000")
    matched = next(study.iter_rule_based("matched", policy="equal_split", network="line3", knowledge="own_links"))
    for relative in ("data/llm/index.jsonl", "data/rule_based/index.json",
                     "data/rule_based/provenance/validated_inventory.jsonl.gz", "data/human/sources.json",
                     llm.relative_path, matched.relative_path):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)
    return PaperData(root), llm, matched


def test_readers_work_from_public_tree_without_original_paths(relocated, tmp_path, monkeypatch):
    portable, llm, matched = relocated
    monkeypatch.chdir(tmp_path)
    assert not (portable.root / "runs").exists()
    assert not (portable.root / "social_sim_27").exists()
    assert portable.read(portable.llm_from_historical_path(llm.historical_path)).header["knowledge"] == "own_links"
    assert portable.read(portable.rule_based(matched.historical_path))[0]["job"]["job_id"] == matched.record_id
    assert portable.matched_source(matched).record_id == llm.record_id


def test_changed_record_and_inventory_are_rejected(relocated):
    portable, llm, _ = relocated
    path = portable.path(llm)
    path.write_bytes(path.read_bytes()[:-10])
    with pytest.raises(ValueError, match="recorded bytes"):
        portable.read(llm)
    path.rename(path.with_suffix(".corrupt.bin"))
    inventory = portable.root / "data/rule_based/provenance/validated_inventory.jsonl.gz"
    inventory.write_bytes(inventory.read_bytes()[:-10])
    with pytest.raises(ValueError, match="recorded bytes"):
        list(portable.iter_rule_based("main"))
    # Keep malformed gzip bytes outside the repository's session-wide gzip scan;
    # the bytes remain available as failed-input evidence in the test directory.
    inventory.rename(inventory.with_suffix(".corrupt.bin"))


@pytest.mark.parametrize("relative", ["../secret", "/tmp/secret", "data/llm/../secret", "data/llm//episode.gz", "data/rule_based/main/pair/equal_split/0000.jsonl.gz"])
def test_record_paths_cannot_escape_declared_data_subtree(study, relative):
    original = next(study.iter_llm())
    with pytest.raises(ValueError):
        study.path(replace(original, relative_path=relative))


def test_external_symlink_is_not_followed(relocated, tmp_path):
    portable, llm, _ = relocated
    external = tmp_path / "outside.jsonl.gz"
    shutil.copyfile(portable.path(llm), external)
    original = portable.path(llm)
    original.unlink()
    original.symlink_to(external)
    with pytest.raises(ValueError, match="escapes"):
        portable.read(llm)


@pytest.mark.parametrize("kwargs", [{"sample": "all"}, {"sample": "main", "policy": "old_bot"}, {"sample": "matched", "knowledge": "masked"}, {"sample": "main", "network": "typo"}])
def test_unknown_population_filters_do_not_silently_return_empty_samples(study, kwargs):
    with pytest.raises(ValueError, match="Unknown"):
        list(study.iter_rule_based(**kwargs))


def test_external_human_input_missing_and_exact_byte_validation(relocated, tmp_path):
    portable, _, _ = relocated
    with pytest.raises(FileNotFoundError, match="No download was attempted"):
        portable.human_inputs()
    assert not (portable.root / "outputs").exists()
    # A small declared input exercises user-supplied files without depending on
    # the author's local human-data archive or access to the remote sources.
    known = b"known external input\n"
    manifest = {"sources": [{"id": "known.txt", "path": "outputs/acquired/human/known.txt",
                             "bytes": len(known), "sha256": hashlib.sha256(known).hexdigest(),
                             "url": "https://example.invalid/explicit-acquisition"}]}
    (portable.root / "data/human/sources.json").write_text(json.dumps(manifest))
    acquired = tmp_path / "user supplied inputs"
    acquired.mkdir()
    (acquired / "known.txt").write_bytes(known)
    assert portable.human_inputs(acquired) == {"known.txt": acquired / "known.txt"}
    (acquired / "known.txt").write_bytes(b"changed data")
    with pytest.raises(ValueError, match="recorded bytes"):
        portable.human_inputs(acquired)


@pytest.mark.parametrize("relative", ["data/new_results", "paper/social_sim_2027/new_results", "src/new_results", ".git/new_results"])
def test_calculations_cannot_write_into_public_inputs_or_sources(relative):
    from llm_network_bargaining.reproduction.core import Workspace
    with pytest.raises(ValueError):
        Workspace(ROOT, ROOT / relative)


def test_renderer_resolves_primary_statistics_and_keeps_iqr_distinct_from_ci(tmp_path):
    from llm_network_bargaining.reproduction.core import Workspace
    from llm_network_bargaining.reproduction.render import prepare_inputs
    root = tmp_path / "public"
    (root / "configs/paper").mkdir(parents=True)
    (root / "configs/paper/analysis.json").write_text("{}")
    definitions = {"series": {"rule_based": [
        {"source_statistic_id": "profile", "scale": "1", "uncertainty_kind": "pointwise_95_percentile_CI"},
        {"source_statistic_id": "trajectory", "scale": "1", "uncertainty_kind": "episode_class_target_IQR"},
    ]}}
    (root / "configs/paper/figure_layout.json").write_text(json.dumps(definitions))
    output = root / "outputs/test"
    folder = output / "rule_based/profiles"
    folder.mkdir(parents=True)
    # A contrast references the profile ID. It must not become the profile's
    # plotted value merely because its file sorts before the profile file.
    (folder / "primary_contrasts.jsonl").write_text(json.dumps({
        "contrast_id": "contrast", "left_summary_id": "profile", "point_estimate": 0,
        "ci_lower": 0, "ci_upper": 0}) + "\n")
    (folder / "summary_estimates.jsonl").write_text(json.dumps({
        "summary_id": "profile", "point_estimate": 12, "ci_lower": 11.8, "ci_upper": 12.2}) + "\n")
    focus = output / "rule_based/focus"
    focus.mkdir()
    (focus / "adaptive_trajectories.jsonl").write_text(json.dumps({
        "trajectory_id": "trajectory", "point_estimate": 12, "ci_lower": 11.8, "ci_upper": 12.2,
        "q25": 11, "q75": 13, "median": 12}) + "\n")
    prepare_inputs(Workspace(root, output), kinds={"rule_based"})
    import csv
    plotted = list(csv.DictReader((output / "render_inputs/rule_based/plotted_series.csv").open()))
    assert plotted[0]["display_point"] == "12.0"
    assert (plotted[0]["display_lower"], plotted[0]["display_upper"]) == ("11.8", "12.2")
    assert (plotted[1]["display_lower"], plotted[1]["display_upper"]) == ("11.0", "13.0")
    assert (plotted[1]["ci_lower"], plotted[1]["ci_upper"]) == ("11.8", "12.2")


def test_independent_output_contract_detects_changed_values_identities_and_missingness():
    from llm_network_bargaining.reproduction.verify import close, numeric_signature
    records = [{"estimate_id": "episode-A", "estimate": 0.0, "ci_low": None}]
    signature = numeric_signature(records)
    for changed in [
        [{"estimate_id": "episode-A", "estimate": 0.1, "ci_low": None}],
        [{"estimate_id": "episode-B", "estimate": 0.0, "ci_low": None}],
        [{"estimate_id": "episode-A", "estimate": 0.0, "ci_low": 0.0}],
    ]:
        assert numeric_signature(changed) != signature
    with pytest.raises(ValueError, match="missingness|differs"):
        close(0, None)


def test_scientific_calculators_do_not_import_verification_targets():
    import ast
    folder = ROOT / "src/llm_network_bargaining/reproduction"
    for path in folder.glob("*.py"):
        if path.name == "verify.py":
            continue
        tree = ast.parse(path.read_text())
        imports = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert all(n.module not in ("verify", "verification") for n in imports), path
        literals = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        assert not any("expected_items.json" in s or "expected_graphics.json" in s for s in literals), path


def test_submitted_cases_replay_from_episode_records_without_judge_inputs(tmp_path):
    from llm_network_bargaining.reproduction.core import Workspace
    from llm_network_bargaining.reproduction import cases, records
    from llm_network_bargaining.reproduction.verify import check_case_sources

    root = tmp_path / "public case inputs"
    config = root / "configs/paper/analysis.json"
    config.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "configs/paper/analysis.json", config)
    saved = Workspace(ROOT, tmp_path / "unused").sources(False)
    ids = {"minimum_study/star4/full_map/terra/000", "minimum_study/line5/full_map/terra/000"}
    selected = [dict(r) for r in saved if r["source_episode_id"] in ids]
    assert len(selected) == 2
    for source in selected:
        destination = root / source["project_relative_path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(source["path"]), destination)
        source["path"] = str(destination)
    context = Workspace(root, root / "outputs/cases")
    context.config["decision"]["sample"]["networks"] = ["line5", "star4"]
    context.sources = lambda include_rule_based=True: selected
    assert not (root / "notes_study_judge_v5").exists()
    assert not (root / "data/llm/note_coding.json.gz").exists()
    records.run(context)
    cases.run(context)
    assert not (context.output / "cases/notes").exists()
    assert json.loads((context.output / "records/table_registry.json").read_text())["global_tables"] == {}
    targets = json.loads((ROOT / "reproduction/reference/expected_items.json").read_text())["case_bindings"]
    assert len(targets) == 15
    for case in ("S1", "L1", "L2"):
        trace = json.loads((context.output / "cases/cases" / (case + "_trace.json")).read_text())
        check_case_sources(trace)
        changed = json.loads(json.dumps(trace))
        requested = next(r for r in changed["slots"] if r["decision"] and r["decision"]["requested_decision"])
        requested["decision"]["raw_note"] += " altered quotation"
        with pytest.raises(ValueError, match="Exact source quotation"):
            check_case_sources(changed)
        for target in (r for r in targets if r["case"] == case):
            row = next(r for r in trace["slots"] if r["scheduled_slot"]["phase"] == target["phase"]
                       and r["scheduled_slot"]["slot"] == target["slot"])
            assert row["decision"]["requested"] == target["requested_action"]
            assert row["decision"]["raw_note"].replace("’", "'") == target["source_note"].replace("’", "'")
