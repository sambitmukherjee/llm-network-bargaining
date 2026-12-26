# Saved experimental data

The submitted Social Sim 2027 paper uses **160 LLM episodes** and **24,480 rule-based episodes**. Each compressed record preserves the original experiment bytes. Pilot runs, technical checks, failed attempts and new user experiments are outside these samples.

| Sample | Episodes | Where to look |
| --- | ---: | --- |
| Original LLM study | 160 | [llm/](llm/): eight networks × two information settings × ten episodes |
| Main rule-based study | 24,000 | [rule_based/main/](rule_based/main/): eight networks × three policies × 1,000 episodes |
| Rule-based study matched to the LLM environments | 480 | [rule_based/matched/](rule_based/matched/): three policies × 160 LLM environments |

Each episode has 24 rounds and three phases per round. The main paper estimates use rounds 13–24. The compressed episode files total **313,165,265 bytes**, about 299 MiB; indexes and supporting metadata are additional.

## Read a saved episode

From the repository root, with the package installed:

```python
from llm_network_bargaining.reproduction.data import PaperData

data = PaperData(".")

# One original LLM episode.
llm_episode = next(data.iter_llm(network="line3", knowledge="full_map"))
print(llm_episode.record_id, data.path(llm_episode))
log = data.read(llm_episode)  # header, quizzes, events and footer

# One rule-based episode from the matched sample.
rule_episode = next(data.iter_rule_based(
    "matched", policy="adaptive_aspiration", network="line3",
    knowledge="own_links",
))
header, events, round_start_targets, footer = data.read(rule_episode)
original_llm = data.matched_source(rule_episode)
```

`read()` checks the original compressed size and checksum before decoding. Select `main` or `matched` explicitly for rule-based data. When running elsewhere, give `PaperData` the repository directory instead of `"."`.

Networks are named `pair`, `line3`, `line4`, `line5`, `star3`, `star4`, `stem` and `triangle`. Policies are `equal_split`, `zero_intelligence` and `adaptive_aspiration`. The information settings are `full_map` and `own_links`.

## Find identities, seeds and specifications

| File | Purpose |
| --- | --- |
| [LLM index](llm/index.jsonl) | Episode identities, original paths, seeds, configuration checksums and compressed-file checksums |
| [Original study settings](../configs/minimum_study.yaml) and [own-links settings](../configs/own_links_arm.yaml) | Recorded LLM configuration |
| [Rule-based index](rule_based/index.json) | Sample counts, policies, public paths and preserved manifests |
| [Rule-based inventory](rule_based/provenance/validated_inventory.jsonl.gz) | Every scientific record's job, seed, pairing information and validation hashes |
| [Policy specification](rule_based/provenance/approved_policies.md) and [record format](rule_based/provenance/SCHEMA.md) | Exact agent rules and event definitions |

The main and matched rule-based samples answer different questions and must be analyzed separately. Episodes with the same numeric suffix in the two LLM information settings are independent experiments. The [methods reference](../docs/data_and_methods.md) explains sample pairing, outcome definitions and uncertainty calculations.

## Human comparisons and paper reproduction

The human appendix combines reconstructed external records with published numerical estimates. The [human input guide](human/README.md) lists the four files to supply and the included source tables.

Use [Reproduce the paper](../docs/reproduce_paper.md) for calculations and checks, or the [paper index](../docs/paper_index.md) to find a particular result.
