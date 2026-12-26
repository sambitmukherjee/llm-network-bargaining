# Raw schema and reader interface

Schema identifier: `rule-based-events-v1`, deliberately separate from legacy LLM logs. Each episode is one UTF-8 gzip JSONL file with exact JSON integers, explicit `null` for inapplicable fields, and no NaN. Paths in inventories are relative to this experiment directory.

1. A header stores the complete frozen job, its canonical SHA-256, manifest SHA-256, source hashes, pinned runtime, per-node opaque policy seeds, protocol, and execution metadata.
2. Unchanged engine events follow in chronological order: episode start, all 72 phase starts, requested/automatic turns, offers, status transitions, deals, 24 round ends and episode end. Requested/applied actions, validity/reason, round/phase/slot/node and policy metadata are retained. There is no invented action for a participant skipped after trading: skipped slots are recoverable from complete phase orders and preceding deals. Automatic passes have `auto=true`, `requested=null`, and empty metadata. Passing does not withdraw an offer.
3. A `round_start_targets` record stores every node's target at each of 24 round starts, even without an act call: equal split 12, zero intelligence null, adaptive aspiration reconstructed from completed deals. Membership in a deal, including payoff zero, defines participation.
4. A completed footer stores exact totals, event count, body SHA-256 (exact uncompressed lines before the footer), canonical scientific SHA-256, job digest and source-compatible phase-order SHA-256. File SHA-256 in the validated inventory covers compressed bytes as well.

Canonical JSON for job/scientific digests uses sorted keys, compact separators and `allow_nan=False`. The scientific digest covers header except `execution`, engine events and targets. Timestamps, PID, host and attempt ID appear only in excluded execution metadata. Gzip uses mtime zero and no original filename. The phase digest follows the approved source serialization: compact JSON of `[round,phase,order]` lists, no newline, no key sorting needed.

Policy randomization: `node_seed = derive_seed(20261216,"rule_based_baselines_v1",block,"policy",network_id,identity,node)`. Block is `main`, `matched` or `technical-test`; identity is integer replica index for main, complete original source episode ID for matched, and a named technical identity for checks. Policy family and information setting are absent. A choice seed is `derive_seed(node_seed, round, phase, purpose)`. Purpose is `recipient`, `incoming` (both arbitrary incoming selection and best-offer ties), or `zero_intelligence_amount`. For each choice a fresh pinned NumPy PCG64 generator produces its first `random()` float, a uniform on NumPy's 53-bit lattice; index is `int(u * candidate_count)`. This is uniform to the generator's finite precision, with no label preference in distribution. It does not promise identical trajectories under arbitrary relabelings with unchanged keys. Candidate node/maker IDs use lexicographic canonical ordering; amounts use integer order 0..24. No policy-specific key splits comparable choices. Each event records purpose, resolved seed, uniform, complete eligible ordered candidates and chosen index. No prior consumption affects a future draw. Engine turn-order keys remain unchanged. The future `bootstrap` namespace is reserved for the originating chat; no bootstrap code executes here.

Frozen `jobs.jsonl` contains exactly one row per intended episode, stable readable job ID, agent/version, block, network, knowledge, identity, environment seed, paired environment ID, source metadata or null, file stem and relative raw artifact. Main pairing uses `(network_id,identity)` across three policies; matched pairing uses `source_episode_id` across three policies and its original LLM episode. Main and matched remain separate; original full-map and own-links sources are distinct identities. Network/class definitions and maximum deals are in the manifest.

`checks/validated_inventory.jsonl` adds compressed file checksum/size, scientific and phase digests, per-job validation status and check counts. No earnings summaries or scientific comparisons are produced. Failure/partial attempts live under `attempts`; they are excluded from this inventory. A file's presence never establishes validity. Resume fully validates frozen attribution, checksums, engine replay and the independent oracle before skipping. Invalid existing records are refused and retained. Completed outputs are atomically hard-linked from a validated attempt with no overwrite. Receipts are atomically replaced only for their own unique attempt. Mid-episode interruption restarts that job from its frozen inputs; all partial files and attempt receipts remain.

Reader examples (set `PYTHONPATH=src`, use `python -B`):

```python
from pathlib import Path
from llm_network_bargaining.rule_based_records import iter_jobs, read_episode, iter_rounds
root = Path('social_sim_27/camera_ready/experiments/rule_based')
job = next(iter_jobs(root))
header, events, targets, footer = read_episode(root / job['artifact'])
for row in iter_rounds(root / job['artifact']):
    # row has job, round, exact points, explicit deals and targets; no aggregation.
    pass
```

No-trade conditional shares are undefined and should remain missing in later analysis. A zero-payoff deal has a valid share zero. The reader does not calculate conditional means, matching summaries, comparisons or uncertainty.
