"""Resolve saved study identities without consulting historical workspaces.

Paths in the portable indexes are relative to an explicitly supplied repository
root. Frozen record headers and provenance are never rewritten. The two record
formats retain their existing readers; this module does not compute estimates.
"""

from collections import Counter
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Iterator


NETWORKS = ("pair", "line3", "line4", "line5", "star3", "star4", "stem", "triangle")
POLICIES = ("equal_split", "zero_intelligence", "adaptive_aspiration")
INFORMATION = ("full_map", "own_links")


def _relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (not value or "\\" in value or path.is_absolute() or ".." in path.parts
            or path.as_posix() != value or path == PurePosixPath(".")):
        raise ValueError(f"Expected a canonical relative path, got {value!r}")
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify(path: Path, size: int, sha256: str) -> None:
    if path.stat().st_size != size or _sha256(path) != sha256:
        raise ValueError(f"Saved input differs from its recorded bytes: {path}")


def _filter(value: str | None, choices: tuple[str, ...], name: str) -> None:
    if value is not None and value not in choices:
        raise ValueError(f"Unknown {name}: {value!r}; choose from {choices}")


@dataclass(frozen=True)
class RecordRef:
    """One scientific episode, with its original identity and compressed hash."""

    record_id: str
    kind: str
    sample: str
    relative_path: str
    historical_path: str
    bytes: int
    sha256: str
    network: str
    knowledge: str
    environment_seed: int
    policy: str | None = None
    pairing_key: str | None = None
    source_episode_id: str | None = None
    phase_order_sha256: str | None = None


class PaperData:
    """Read only the declared scientific sample beneath ``root``.

    LLM records iterate in complete source-ID order. Rule-based records iterate
    in the original validated inventory order. The main/matched sample argument
    is required so callers must select their intended population explicitly.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self._llm: dict[str, RecordRef] | None = None
        self._llm_paths: dict[str, RecordRef] = {}
        self._rules: dict[str, RecordRef] | None = None

    def _path(self, value: str, subtree: str) -> Path:
        relative = _relative(value)
        if not relative.is_relative_to(PurePosixPath(subtree)):
            raise ValueError(f"Input path is outside {subtree}: {value!r}")
        path = (self.root / Path(relative)).resolve()
        if not path.is_relative_to((self.root / subtree).resolve()) or not path.is_relative_to(self.root):
            raise ValueError(f"Input path escapes the repository data tree: {value!r}")
        return path

    def _load_llm(self) -> dict[str, RecordRef]:
        if self._llm is None:
            records = {}
            historical = {}
            with self._path("data/llm/index.jsonl", "data/llm").open() as stream:
                for line in stream:
                    row = json.loads(line)
                    _filter(row["network"], NETWORKS, "network")
                    _filter(row["knowledge"], INFORMATION, "information setting")
                    path = _relative(row["path"])
                    old = _relative(row["historical_path"])
                    if not path.is_relative_to("data/llm") or not old.is_relative_to("runs"):
                        raise ValueError("Invalid LLM index path")
                    ref = RecordRef(row["source_episode_id"], "llm", "llm", row["path"],
                                    row["historical_path"], row["bytes"], row["sha256"],
                                    row["network"], row["knowledge"], row["episode_seed"],
                                    source_episode_id=row["source_episode_id"])
                    if ref.record_id in records or ref.historical_path in historical:
                        raise ValueError("Duplicate LLM episode identity/path")
                    records[ref.record_id] = ref
                    historical[ref.historical_path] = ref
            if len(records) != 160:
                raise ValueError("The saved LLM study must contain exactly 160 episodes")
            self._llm = dict(sorted(records.items()))
            self._llm_paths = historical
        return self._llm

    def _load_rules(self) -> dict[str, RecordRef]:
        if self._rules is None:
            with self._path("data/rule_based/index.json", "data/rule_based").open() as stream:
                metadata = json.load(stream)
            inventory = metadata["inventory"]
            path = self._path(inventory["path"], "data/rule_based/provenance")
            _verify(path, inventory["bytes"], inventory["sha256"])
            records = {}
            jobs = set()
            digest = hashlib.sha256()
            with gzip.open(path, "rb") as stream:
                for line in stream:
                    digest.update(line)
                    row = json.loads(line)
                    artifact = _relative(row["artifact"])
                    if (len(artifact.parts) != 5 or artifact.parts[0] != "raw"
                            or artifact.parts[1] not in ("main", "matched")
                            or row["block"] != artifact.parts[1]
                            or row["network_id"] != artifact.parts[2]
                            or row["agent"] != artifact.parts[3]
                            or row["status"] != "validated" or not row["checks"]["passed"]):
                        raise ValueError("Unexpected scientific inventory entry")
                    _filter(row["agent"], POLICIES, "policy")
                    _filter(row["network_id"], NETWORKS, "network")
                    _filter(row["knowledge"], INFORMATION, "information setting")
                    source = row["source"]
                    if (row["block"] == "matched") != (source is not None):
                        raise ValueError("Unexpected main/matched source identity")
                    if source is not None:
                        llm = self.llm(source["source_episode_id"])
                        if (source["source_sha256"] != llm.sha256
                                or source["environment_seed"] != llm.environment_seed
                                or row["environment_seed"] != llm.environment_seed
                                or source["network_id"] != llm.network
                                or row["network_id"] != llm.network
                                or source["information_setting"] != llm.knowledge
                                or row["knowledge"] != llm.knowledge
                                or source["phase_order_sha256"] != row["checks"]["phase_order_sha256"]):
                            raise ValueError("Matched episode differs from its original LLM environment")
                    ref = RecordRef(row["job_id"], "rule_based", row["block"],
                                    "data/rule_based/" + "/".join(artifact.parts[1:]),
                                    row["artifact"], row["bytes"], row["file_sha256"],
                                    row["network_id"], row["knowledge"], row["environment_seed"],
                                    row["agent"], row["pairing_key"],
                                    source["source_episode_id"] if source else None,
                                    row["checks"]["phase_order_sha256"])
                    if ref.historical_path in records or ref.record_id in jobs:
                        raise ValueError("Duplicate rule-based episode identity/path")
                    records[ref.historical_path] = ref
                    jobs.add(ref.record_id)
            if digest.hexdigest() != inventory["uncompressed_sha256"]:
                raise ValueError("Original validated inventory checksum mismatch")
            if Counter(r.sample for r in records.values()) != {"main": 24000, "matched": 480}:
                raise ValueError("The saved rule-based study must contain 24,000 main and 480 matched episodes")
            self._rules = records
        return self._rules

    def iter_llm(self, *, network: str | None = None, knowledge: str | None = None) -> Iterator[RecordRef]:
        """Select original LLM episodes; same numeric indices in different arms stay distinct."""
        _filter(network, NETWORKS, "network")
        _filter(knowledge, INFORMATION, "information setting")
        for ref in self._load_llm().values():
            if (network is None or ref.network == network) and (knowledge is None or ref.knowledge == knowledge):
                yield ref

    def iter_rule_based(self, sample: str, *, policy: str | None = None,
                        network: str | None = None, knowledge: str | None = None) -> Iterator[RecordRef]:
        """Select main or matched episodes, preserving original policy/environment groups."""
        _filter(sample, ("main", "matched"), "sample")
        if sample is None:
            raise ValueError("Select main or matched explicitly")
        _filter(policy, POLICIES, "policy")
        _filter(network, NETWORKS, "network")
        _filter(knowledge, INFORMATION, "information setting")
        for ref in self._load_rules().values():
            if (ref.sample == sample and (policy is None or ref.policy == policy)
                    and (network is None or ref.network == network)
                    and (knowledge is None or ref.knowledge == knowledge)):
                yield ref

    def llm(self, source_episode_id: str) -> RecordRef:
        """Resolve a complete source ID, including original study arm and setting."""
        return self._load_llm()[source_episode_id]

    def llm_from_historical_path(self, logical_path: str) -> RecordRef:
        """Resolve an indexed ``runs/...`` name; never open that historical path."""
        _relative(logical_path)
        self._load_llm()
        return self._llm_paths[logical_path]

    def rule_based(self, artifact: str) -> RecordRef:
        """Resolve an original ``raw/main/...`` or ``raw/matched/...`` artifact."""
        _relative(artifact)
        return self._load_rules()[artifact]

    def matched_source(self, record: RecordRef) -> RecordRef:
        """Resolve the original LLM environment for one matched policy episode."""
        if record.kind != "rule_based" or record.sample != "matched" or record.source_episode_id is None:
            raise ValueError("An original LLM source exists only for matched rule-based episodes")
        return self.llm(record.source_episode_id)

    def path(self, record: RecordRef) -> Path:
        """Return the portable physical path; frozen path strings are not executed."""
        if record.kind not in ("llm", "rule_based"):
            raise ValueError(f"Unknown record kind: {record.kind!r}")
        return self._path(record.relative_path, f"data/{record.kind}")

    def verify(self, record: RecordRef) -> None:
        """Verify original compressed size and SHA-256 before decoding."""
        _verify(self.path(record), record.bytes, record.sha256)

    def read(self, record: RecordRef, *, verify: bool = True):
        """Return LLM ``LogRecords`` or rule-based (header, events, targets, footer).

        The rule-based reader also checks its body envelope. Disabling compressed
        hash verification is for already-verified batch inputs, not new samples.
        """
        if verify:
            self.verify(record)
        path = self.path(record)
        if record.kind == "llm":
            from ..runlog import read_log
            return read_log(path)
        from ..rule_based_records import read_episode
        return read_episode(path)

    def human_inputs(self, directory: str | Path | None = None) -> dict[str, Path]:
        """Verify four explicitly acquired external files; never download anything.

        The default is ignored ``outputs/acquired/human``. A caller may instead
        supply a directory holding the exact files named in ``sources.json``.
        """
        with self._path("data/human/sources.json", "data/human").open() as stream:
            sources = json.load(stream)["sources"]
        result = {}
        for source in sources:
            name = _relative(source["id"])
            if len(name.parts) != 1:
                raise ValueError("External source filename must be a basename")
            path = (Path(directory) / str(name)) if directory is not None else self._path(source["path"], "outputs/acquired/human")
            if not path.is_file():
                raise FileNotFoundError(f"Acquire {name} explicitly from the recorded source {source['url']}, then place it at {path}. No download was attempted.")
            _verify(path, source["bytes"], source["sha256"])
            result[str(name)] = path
        return result
