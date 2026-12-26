"""Shared offline workspace, deterministic streams and fresh-output writers."""

from collections import defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from ..networks import get_network
from ..seeds import derive_seed
from .data import NETWORKS, POLICIES, PaperData


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def load(path):
    return json.loads(Path(path).read_text())


def rows(path):
    with (gzip.open if str(path).endswith(".gz") else open)(path, "rt") as source:
        for line in source:
            yield json.loads(line)


def readcsv(path):
    with Path(path).open(newline="") as source:
        return list(csv.DictReader(source))


class Workspace:
    """One run, confined to a fresh output directory and explicit local inputs."""

    def __init__(self, root, output, human_inputs=None):
        self.root = Path(root).resolve()
        self.output = Path(output).resolve()
        require(self.output != self.root and not self.root.is_relative_to(self.output), "Output must not contain the repository")
        require(not self.output.is_relative_to(self.root / "data"), "Saved data cannot be an output")
        require(not self.output.is_relative_to(self.root / "paper"), "Paper sources cannot be an output")
        if self.output.is_relative_to(self.root):
            require(self.output.is_relative_to(self.root / "outputs"), "Outputs inside the repository must be under outputs/")
        self.data = PaperData(self.root)
        self.config = load(self.root / "configs/paper/analysis.json")
        self.human_directory = Path(human_inputs).resolve() if human_inputs else self.root / "outputs/acquired/human"
        self._stream_cache = {}

    def folder(self, name):
        path = (self.output / name).resolve()
        require(path.is_relative_to(self.output), "Output path escapes this run")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, path, value):
        path = Path(path).resolve()
        require(path.is_relative_to(self.output), "Write outside this run")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")

    def text(self, path, value):
        path = Path(path).resolve()
        require(path.is_relative_to(self.output), "Write outside this run")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def json_rows(self, path, records):
        path = Path(path).resolve()
        require(path.is_relative_to(self.output), "Write outside this run")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as raw:
            if path.suffix == ".gz":
                with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as target:
                    for row in records:
                        target.write(canonical(row) + b"\n")
            else:
                for row in records:
                    raw.write(canonical(row) + b"\n")

    def csv(self, path, records):
        records = list(records)
        path = Path(path).resolve()
        require(path.is_relative_to(self.output), "Write outside this run")
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = list(dict.fromkeys(k for row in records for k in row))
        with path.open("w", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)

    def indices(self, stream_id):
        if stream_id not in self._stream_cache:
            recipe = next(r for r in self.config["bootstrap_streams"] if r["stream_id"] == stream_id)
            seed = derive_seed(recipe["parent_seed"], *recipe["typed_labels"])
            size = recipe["shape"][1]
            self._stream_cache[stream_id] = np.random.Generator(np.random.PCG64(seed)).integers(
                0, size, size=tuple(recipe["shape"]), dtype=np.int32)
        return self._stream_cache[stream_id]

    def stream_catalogue(self):
        records = []
        folder = self.folder("bootstrap")
        for recipe in self.config["bootstrap_streams"]:
            array = self.indices(recipe["stream_id"])
            path = folder / (recipe["stream_id"].replace("/", "__") + ".npy")
            if not path.exists():
                np.save(path, array, allow_pickle=False)
            records.append({**recipe, "seed": derive_seed(recipe["parent_seed"], *recipe["typed_labels"]),
                            "indices_file": str(path), "npy_sha256": sha(path),
                            "indices_sha256": hashlib.sha256(array.astype("<i4").tobytes()).hexdigest()})
        return {"draws": 2000, "streams": records}

    def sources(self, include_rule_based=True):
        result = []
        for ref in self.data.iter_llm():
            header = self.data.read(ref).header
            result.append({"agent": "llm", "analysis_episode_id": "llm::" + ref.record_id,
                "bytes": ref.bytes, "environment_group_id": "matched/" + ref.network + "/" + ref.record_id,
                "environment_seed": ref.environment_seed, "identity": header["episode_index"],
                "information_setting": ref.knowledge, "network_id": ref.network,
                "path": str(self.data.path(ref)), "project_relative_path": ref.relative_path,
                "original_path": ref.historical_path, "sample": "llm_original", "sha256": ref.sha256,
                "source_episode_id": ref.record_id, "source_kind": "original_sprint_LLM",
                "selected_completed_attempt": header["attempt"]})
        if include_rule_based:
            for sample in ("main", "matched"):
                for ref in self.data.iter_rule_based(sample):
                    identity = int(ref.record_id.split("/")[2]) if sample == "main" else ref.source_episode_id
                    result.append({"agent": ref.policy, "analysis_episode_id": "rb::" + ref.record_id,
                        "bytes": ref.bytes, "environment_group_id": ref.pairing_key,
                        "environment_seed": ref.environment_seed, "identity": identity,
                        "information_setting": ref.knowledge, "network_id": ref.network,
                        "path": str(self.data.path(ref)), "project_relative_path": ref.relative_path,
                        "job_id": ref.record_id, "sample": sample, "sha256": ref.sha256,
                        "source_episode_id": ref.source_episode_id, "source_kind": "rule_based_scientific"})
        return result

    def strata(self):
        sources = self.sources()
        result = []
        for network in NETWORKS:
            units = [{"index": i, "environment_group_id": f"main/{network}/{i}",
                      "members": {p: f"rb::main/{network}/{i}/{p}" for p in POLICIES}} for i in range(1000)]
            result.append({"stream_id": "main/" + network, "sample": "main", "network_id": network,
                           "information_setting": None, "n": 1000, "units": units})
            for setting in ("full_map", "own_links"):
                llm = sorted((r for r in sources if r["agent"] == "llm" and r["network_id"] == network and r["information_setting"] == setting), key=lambda r: r["identity"])
                units = []
                for i, row in enumerate(llm):
                    key = row["environment_group_id"]
                    units.append({"index": i, "environment_group_id": key,
                                  "members": {"llm": row["analysis_episode_id"], **{p: "rb::" + key + "/" + p for p in POLICIES}}})
                result.append({"stream_id": f"llm/{network}/{setting}", "sample": "matched", "network_id": network,
                               "information_setting": setting, "n": 10, "units": units})
        return {"strata": result}
