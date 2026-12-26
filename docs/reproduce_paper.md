# Reproduce the submitted paper

Recalculate all **23 figures and 26 tables**, including the appendices, from the saved experiments and human-comparison inputs. The calculation runs offline and makes no model calls. It writes new results under `outputs/` and leaves the submitted manuscript unchanged.

## 1. Install the environment

Run the following from the repository root using Python 3.14. Initial installation needs access to your package index:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-reproduction.txt
```

Reuse `.venv` if you already installed these dependencies. The commands here use a macOS/Linux shell. See [environment and verification notes](data_and_methods.md#environment-and-verification) for the validated versions and platforms.

## 2. Supply the human-comparison inputs

Appendix J needs three South Carolina data archives and the corrected Charness data file. The [human input guide](../data/human/README.md) lists their download locations, required names and file checks. Keep the ZIP files compressed.

Place the four files in a directory you control. Replace the example path below with that directory:

```sh
.venv/bin/python reproduction/run.py inputs --human-inputs /path/to/human/files
```

This checks the names, sizes and checksums, then copies matching files to `outputs/acquired/human/`. It rejects different contents and does not download anything. This setup is needed once per checkout.

## 3. Recalculate and check all results

```sh
.venv/bin/python reproduction/run.py all --output outputs/reproduction/paper
```

Choose a **new output directory** each time. The command prints its progress and checks the regenerated results before finishing. A failed run keeps its partial results and detailed logs, so you can inspect the problem. Add `--verbose` to show those details in the terminal.

## 4. Read the outputs

All paths in this table are inside the output directory you selected.

| Location | What to open |
| --- | --- |
| `figures/` | The 23 regenerated PDF graphics |
| `tables/` | The 26 tables in Markdown, CSV and JSON; Markdown is easiest to read |
| `verification.json` | Check that `passed` is `true` and `failed_checks` is `0` |
| `run.json` | Completion status, calculation times, software versions and source checksums |
| `logs/` | Detailed progress and errors for each calculation |
| `planned/`, `exploratory/`, `dynamics/`, `offers/`, `cases/`, `rule_based/`, `human/` | Supporting estimates, intervals, counts and examples |
| `theory/`, `protocol/`, `records/` | Calculated benchmarks, task checks and reconstructed decisions |

Use the [paper index](paper_index.md) to connect a result to its paper location and calculation. The [methods reference](data_and_methods.md) explains the checks, outcome definitions and differences in font appearance from the submitted figures.

## Recalculate one item

The index gives each figure, table and numerical passage a command ID. For example:

```sh
# Figure C1: maximum matchings.
.venv/bin/python reproduction/run.py all --item fig:reader-maximum-matchings --output outputs/reproduction/matchings

# Table C1: the four-round worked example.
.venv/bin/python reproduction/run.py all --item tab:reader-four-round --output outputs/reproduction/example

# Numerical claims in the abstract.
.venv/bin/python reproduction/run.py all --item prose/L0042 --output outputs/reproduction/abstract
```

Each command runs the calculations needed by that item and checks its results. Only human-comparison items need the four external files. Appendix H's decision examples use the exact actions and private notes saved in the original episodes; they need no judge labels.

## Other useful checks

```sh
# Check every saved LLM and rule-based episode against its recorded checksum.
.venv/bin/python reproduction/run.py check

# Recheck a completed full run without recalculating it.
.venv/bin/python reproduction/run.py verify --output outputs/reproduction/paper

# Calculate earnings and offer trends across rounds, without rendering figures.
.venv/bin/python reproduction/run.py stage --stage dynamics --output outputs/reproduction/dynamics
```

To read human inputs from another location without copying them, add `--human-inputs /path/to/human/files` to the full calculation command.
