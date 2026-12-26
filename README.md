# LLM network bargaining

Code and saved experiments for **[Positional Advantage: Network Structure and Bargaining Power among LLM Agents](paper/social_sim_2027/Mukherjee.pdf)** by Sambit Mukherjee. The paper studies how an agent's position in a trading network affects its earnings, participation and share of a deal. The camera-ready manuscript was submitted to Social Sim 2027, a non-archival workshop.

## Reproduce the paper or run an experiment

| I want to… | Start here |
| --- | --- |
| Recalculate the submitted results | [Reproduce the paper](docs/reproduce_paper.md): generate all 23 figures and 26 tables from saved records, without model calls |
| Find a particular figure, table or numerical claim | [Paper index](docs/paper_index.md): paper locations and commands for focused recalculation |
| Collect a new LLM experiment | [LLM experiment guide](docs/run_llm_experiments.md): begin with a small offline example, then configure a model |
| Simulate rule-based agents | [Rule-based experiment guide](docs/run_rule_based_experiments.md): run equal-split, zero-intelligence and adaptive-aspiration agents |

## Explore the data

| Saved sample | Episodes | Location |
| --- | ---: | --- |
| Original LLM study | 160 | [LLM records](data/llm/): eight networks, two information settings, ten episodes per condition |
| Main rule-based study | 24,000 | [Main records](data/rule_based/main/): three policies across eight networks |
| Rule-based runs matched to the LLM study | 480 | [Matched records](data/rule_based/matched/): three policies in each original LLM environment |

The **[data guide](data/README.md)** explains how to find and read the saved episodes. The human-comparison appendix also requires [four external input files](data/human/README.md), supplied separately. Definitions of the outcome measures, samples and uncertainty calculations are in [Data and methods](docs/data_and_methods.md).

## Repository layout

| Folder | Purpose |
| --- | --- |
| `src/`, `configs/`, `tests/` | Current experiment and analysis code, settings and tests |
| `data/` | Saved scientific episodes and human-comparison input definitions |
| `reproduction/` | Paper calculation command and expected results used for checking |
| `paper/social_sim_2027/` | Submitted PDF, LaTeX, bibliography and figures |
| `outputs/` | Generated results and new experiments; kept outside version control |
| `archived/` | [Paper-related reference code and earlier outputs](archived/legacy/README.md), alongside ignored local working history |

## Cite the paper

Sambit Mukherjee (2026). *Positional Advantage: Network Structure and Bargaining Power among LLM Agents*. Camera-ready manuscript submitted to Social Sim 2027.

[CITATION.cff](CITATION.cff) provides citation metadata. Software and dataset license selection is pending.
