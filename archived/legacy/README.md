# Paper-related reference code and earlier outputs

These folders preserve code and results that contributed to the project and the submitted Social Sim 2027 paper. They include original theoretical calculations and earlier analyses of the paper's LLM experiments, as well as pilot work and the older Apart report.

The current [paper reproduction command](../../docs/reproduce_paper.md) recalculates the submitted results from the saved episodes and declared human inputs. Use this archive to inspect earlier implementations, reports and recorded outputs.

| Folder | Contents and relationship to the paper |
| --- | --- |
| [predictions/](predictions/) | Original saved theoretical allocation tables. Their benchmark values are relevant to the paper; the active code recalculates them. |
| [preexisting/](preexisting/) | The original standalone `predict.py` theory script. It covers matching-game Myerson values, position values, core checks and nucleolus calculations. Current implementations are in [theory.py](../../src/llm_network_bargaining/theory.py). |
| [reports/study/](reports/study/) | An earlier report, tables and plots from the same 160 LLM episodes used in the submitted paper. Current calculations regenerate the estimates and prepare the paper's final displays. |
| [sprint_report/](sprint_report/) | The earlier Apart results and reproduction package, which covers part of the project's development before the complete Social Sim paper and appendices. |
| [reports/pilot/](reports/pilot/) and [runs_pilot/](runs_pilot/) | Pilot analyses and records. These episodes are separate from the paper's 160-episode LLM sample. |
| [notes_pilot_judge_v5/](notes_pilot_judge_v5/) and [notes_study_judge_v5/](notes_study_judge_v5/) | Earlier model-assisted coding of private notes and coding-consistency outputs. Appendix H's current reproduction reads saved actions and private notes directly and does not use these labels. |
| [notebooks/](notebooks/) and [docs/](docs/) | An earlier analysis notebook and development notes. |

The files retain their original contents, including historical paths and instructions. For runnable commands in the current layout, follow the [paper](../../docs/reproduce_paper.md), [LLM](../../docs/run_llm_experiments.md) and [rule-based](../../docs/run_rule_based_experiments.md) guides.
