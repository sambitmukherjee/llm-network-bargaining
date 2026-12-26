# Run rule-based experiments

Simulate bargaining with **equal-split**, **zero-intelligence** and **adaptive-aspiration** agents. These use the paper's game engine and exact policy implementations. They need no model client or API key. New simulations remain separate from the saved paper samples.

## Install

From the repository root, using Python 3.14:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -e .
```

An existing [paper reproduction environment](reproduce_paper.md#1-install-the-environment) also works. Run all commands below from the repository root.

## Run the small example

The [example configuration](../configs/examples/rule_based_small.yaml) runs each policy on the three-node line and four-leaf star, with two 24-round episodes per combination: **12 episodes**.

```sh
.venv/bin/python -m llm_network_bargaining.experiments plan --config configs/examples/rule_based_small.yaml
.venv/bin/python -m llm_network_bargaining.experiments run --config configs/examples/rule_based_small.yaml --output outputs/experiments/rule_demo --workers 2
.venv/bin/python -m llm_network_bargaining.experiments validate --output outputs/experiments/rule_demo
.venv/bin/python -m llm_network_bargaining.experiments analyze --output outputs/experiments/rule_demo
```

Open `outputs/experiments/rule_demo/analysis/summary/README.md` for a readable report. CSV and JSON files beside it contain the estimates and episode outcomes. Choose another batch name if `rule_demo` already exists.

To run just one policy, use its exact configuration name and a separate output directory:

```sh
.venv/bin/python -m llm_network_bargaining.experiments run --config configs/examples/rule_based_small.yaml --policy equal_split --output outputs/experiments/equal_split_demo
.venv/bin/python -m llm_network_bargaining.experiments run --config configs/examples/rule_based_small.yaml --policy zero_intelligence --output outputs/experiments/zero_intelligence_demo
.venv/bin/python -m llm_network_bargaining.experiments run --config configs/examples/rule_based_small.yaml --policy adaptive_aspiration --output outputs/experiments/adaptive_aspiration_demo
```

## What the policies do

Each agent acts from its permitted view of the game. Random choices use recorded seed-based draws. In the final phase an agent may accept or pass, but cannot propose a new deal.

| Configuration name | Decision rule |
| --- | --- |
| `equal_split` | Accept the highest-paying incoming offer worth at least 12 points, choosing randomly among ties. Otherwise, if no outgoing offer is still open, offer a randomly chosen available neighbor a 12–12 split. |
| `zero_intelligence` | Accept a randomly selected incoming offer, including one worth zero. With no incoming offer, choose a legal recipient and retained amount from 0–24 at random; an existing outgoing offer may be replaced. |
| `adaptive_aspiration` | Accept the highest-paying incoming offer that meets the current payoff target, choosing randomly among ties. Otherwise, with no outgoing offer still open, propose a deal retaining that target. Start at 12; lower the target by one after a round without trade, and raise it by one after earnings strictly exceed the target. Equal earnings leave it unchanged. The target stays between 0 and 24, with no special final-round concession. |

See the [complete policy specification](../data/rule_based/provenance/approved_policies.md) for the precise tie-breaking, standing-offer and update rules, and [the implementation](../src/llm_network_bargaining/rule_based_agents.py) for the code.

## Set up a larger batch

Save this YAML as `outputs/configs/rule_large.yaml`, creating the directory if needed:

```yaml
kind: rule_based
name: rule_large
seed: 20261226
seed_scheme: new
networks: [pair, line3, line4, line5, star3, star4, stem, triangle]
knowledge: [full_map, own_links]
episodes: 100
rounds: 24
policies: [equal_split, zero_intelligence, adaptive_aspiration]
```

Here `episodes` means episodes per network, information setting and policy. This configuration therefore requests **4,800 episodes**. Check it before collection:

```sh
.venv/bin/python -m llm_network_bargaining.experiments plan --config outputs/configs/rule_large.yaml
```

Use that configuration path with `run` and choose a fresh batch output directory. `--workers` accepts 1–8; changing worker scheduling does not change seeded actions or outcomes. `full_map` shows the whole network and `own_links` shows each agent's neighbors.

With `seed_scheme: new`, policies and information settings share environments and agent random-number keys for a given network and episode index. The base seed and episode index select new environments. Preserve these groups when making paired comparisons; the [methods reference](data_and_methods.md#seeds-for-new-experiments) gives the exact seed formulas.

For the paper's original **main-sample seed convention**, use `seed_scheme: published_main`, `seed: 20261216`, `rounds: 24` and `knowledge: [full_map]`. The interface checks these settings. This creates a new batch using that convention; it does not add records to the paper's sample or recreate the separately matched-to-LLM design.

## Resume and analyze

```sh
.venv/bin/python -m llm_network_bargaining.experiments status --output outputs/experiments/rule_demo
.venv/bin/python -m llm_network_bargaining.experiments run --output outputs/experiments/rule_demo --resume --workers 1
.venv/bin/python -m llm_network_bargaining.experiments analyze --output outputs/experiments/rule_demo --window all --analysis-name all_rounds
```

Resume validates completed files and runs only pending jobs. It retains failed attempts and partial records; an interrupted episode restarts from its beginning with the same seeds. A changed configuration, code or recorded runtime requires a fresh batch.

| Output inside the batch directory | Contents |
| --- | --- |
| `experiment.json`, `input.yaml` | Configuration, seeds, planned jobs and software identity |
| `logs/` | Completed episodes, organized by network, information setting and policy |
| `attempts/` | Attempt history and retained partial records |
| `execution.json`, `artifacts.json`, `checks/` | Completion status, file checksums and validation results |
| `analysis/<name>/` | Readable summary, node-class outcomes, efficiency and uncertainty intervals |

`validate` checks the saved file identity, seeded orders, policy actions, random draws, aspiration targets and game outcomes. Analysis uses rounds 13–24 by default for a 24-round batch; `--window all` or an inclusive range such as `--window 5:12` selects other rounds. Use a fresh `--analysis-name` to keep another analysis.

The [analysis definitions](data_and_methods.md#analysis-of-new-experiments) explain how averages and intervals are calculated. Outputs inside the repository belong under `outputs/experiments/<name>/`; the saved data and submitted paper are protected destinations.
