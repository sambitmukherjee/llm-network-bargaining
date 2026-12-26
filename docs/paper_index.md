# Find a paper result

This index covers all **23 figures, 26 tables and 392 numerical passages** in the [submitted paper](../paper/social_sim_2027/Mukherjee.pdf). Page links use physical PDF page numbers. Appendix letters follow the paper.

The **command ID** is the exact value accepted by `--item`. To recalculate one item in a fresh output directory, use these examples after [setting up the reproduction environment](reproduce_paper.md#1-install-the-environment).

```sh
.venv/bin/python reproduction/run.py all --item fig:reader-maximum-matchings --output outputs/reproduction/matchings
.venv/bin/python reproduction/run.py all --item tab:reader-four-round --output outputs/reproduction/example
.venv/bin/python reproduction/run.py all --item prose/L0042 --output outputs/reproduction/abstract
```

A figure or table command also runs its required calculations and checks. A prose command checks the selected numerical passage. Human-comparison items require the [four external human inputs](../data/human/README.md).

## Figures

| Paper item | What it shows | Command ID |
| --- | --- | --- |
| [Figure 1, p. 3](../paper/social_sim_2027/Mukherjee.pdf#page=3) | [Eight networks and observed earnings](../paper/social_sim_2027/figures/01_figure_1_eight_network_atlas_compact.pdf) | `fig:earnings` |
| [Figure 2, p. 4](../paper/social_sim_2027/Mukherjee.pdf#page=4) | [Five-node-line earnings versus allocation benchmarks](../paper/social_sim_2027/figures/02_figure_2_five_node_benchmarks_compact.pdf) | `fig:benchmarks` |
| [Figure C1, p. 12](../paper/social_sim_2027/Mukherjee.pdf#page=12) | [Maximum matchings in all eight networks](../paper/social_sim_2027/figures/03_figure_i1_maximum_matchings.pdf) | `fig:reader-maximum-matchings` |
| [Figure C2, p. 15](../paper/social_sim_2027/Mukherjee.pdf#page=15) | [Outside options, stability and balance](../paper/social_sim_2027/figures/04_figure_i2_outside_options_compact.pdf) | `fig:reader-outside-options` |
| [Figure D1, p. 19](../paper/social_sim_2027/Mukherjee.pdf#page=19) | [Which links completed deals](../paper/social_sim_2027/figures/05_figure_1_completed_links.pdf) | `fig:pc-completed-links` |
| [Figure D2, p. 21](../paper/social_sim_2027/Mukherjee.pdf#page=21) | [Episode earnings and the four benchmarks](../paper/social_sim_2027/figures/06_figure_2_earnings.pdf) | `fig:pc-earnings-benchmarks` |
| [Figure D3, p. 23](../paper/social_sim_2027/Mukherjee.pdf#page=23) | [Differences between information settings](../paper/social_sim_2027/figures/07_figure_c1_knowledge_differences_full_width.pdf) | `fig:pc-information-differences` |
| [Figure E1, p. 24](../paper/social_sim_2027/Mukherjee.pdf#page=24) | [Allocation predictions across networks](../paper/social_sim_2027/figures/08_H1_H2_allocation_atlas_combined.pdf) | `fig:exploratory_allocation_atlas` |
| [Figure E2, p. 25](../paper/social_sim_2027/Mukherjee.pdf#page=25) | [Benchmark fit when networks are omitted](../paper/social_sim_2027/figures/09_H5_network_omissions.pdf) | `fig:exploratory_network_omissions` |
| [Figure E3, p. 27](../paper/social_sim_2027/Mukherjee.pdf#page=27) | [Observed and predicted earnings orderings](../paper/social_sim_2027/figures/10_H8_ordering.pdf) | `fig:exploratory_ordering` |
| [Figure E4, p. 28](../paper/social_sim_2027/Mukherjee.pdf#page=28) | [Relative bargaining-power measures](../paper/social_sim_2027/figures/11_E_primary_focal_indices.pdf) | `fig:exploratory_matching_indices` |
| [Figure F1, p. 29](../paper/social_sim_2027/Mukherjee.pdf#page=29) | [Earnings across all 24 rounds](../paper/social_sim_2027/figures/12_figure_f_earnings_atlas.pdf) | `fig:dyn-earnings-atlas` |
| [Figure F2, p. 30](../paper/social_sim_2027/Mukherjee.pdf#page=30) | [Star-network earnings and proposed divisions](../paper/social_sim_2027/figures/13_figure_f_star_hub_terms.pdf) | `fig:dyn-star-terms` |
| [Figure F3, p. 31](../paper/social_sim_2027/Mukherjee.pdf#page=31) | [Five-node-line earnings and received-share gaps](../paper/social_sim_2027/figures/14_figure_f_line5_earnings_shares.pdf) | `fig:dyn-line5-gaps` |
| [Figure G1, p. 33](../paper/social_sim_2027/Mukherjee.pdf#page=33) | [Offer outcomes and agreement formation](../paper/social_sim_2027/figures/15_figure_g_offer_terminal_states.pdf) | `fig:op-overview` |
| [Figure G2, p. 34](../paper/social_sim_2027/Mukherjee.pdf#page=34) | [Who proposed star agreements and what hubs received](../paper/social_sim_2027/figures/16_figure_g_star_agreement_authorship_and_hub_points.pdf) | `fig:op-star-terms` |
| [Figure G3, p. 35](../paper/social_sim_2027/Mukherjee.pdf#page=35) | [Proposed divisions on the five-node line](../paper/social_sim_2027/figures/17_figure_g_line5_offer_amounts_readable.pdf) | `fig:op-five-node-amounts` |
| [Figure G4, p. 37](../paper/social_sim_2027/Mukherjee.pdf#page=37) | [How the central position was excluded from deals](../paper/social_sim_2027/figures/18_figure_g_matchings_exclusion_counts.pdf) | `fig:op-matching-sequences` |
| [Figure I1, p. 40](../paper/social_sim_2027/Mukherjee.pdf#page=40) | [LLM and rule-based outcome profiles](../paper/social_sim_2027/figures/19_figure_i_primary_profiles_full_map.pdf) | `fig:rb-primary-profiles` |
| [Figure I2, p. 42](../paper/social_sim_2027/Mukherjee.pdf#page=42) | [Five-node-line and star comparisons](../paper/social_sim_2027/figures/20_figure_i_five_node_and_star_earnings.pdf) | `fig:rb-focused-comparison` |
| [Figure J1, p. 45](../paper/social_sim_2027/Mukherjee.pdf#page=45) | [Human and LLM earnings across networks](../paper/social_sim_2027/figures/21_figure_j_earnings_full_map.pdf) | `fig:hc:earnings_overview` |
| [Figure J2, p. 46](../paper/social_sim_2027/Mukherjee.pdf#page=46) | [Human and LLM five-node-line comparisons](../paper/social_sim_2027/figures/22_figure_j_five_node.pdf) | `fig:hc:five_node_gap` |
| [Figure J3, p. 49](../paper/social_sim_2027/Mukherjee.pdf#page=49) | [Corrected Charness-session comparisons](../paper/social_sim_2027/figures/23_figure_j_charness_full_map.pdf) | `fig:hc:charness` |

## Tables

| Paper item | What it shows | Command ID |
| --- | --- | --- |
| [Table 1, p. 4](../paper/social_sim_2027/Mukherjee.pdf#page=4) | Overall benchmark error and uncertainty intervals | `tab:rmse` |
| [Table B1, p. 9](../paper/social_sim_2027/Mukherjee.pdf#page=9) | Networks and permitted observations | `tab:task-networks` |
| [Table B2, p. 10](../paper/social_sim_2027/Mukherjee.pdf#page=10) | Decision response fields | `tab:task-response-fields` |
| [Table B3, p. 11](../paper/social_sim_2027/Mukherjee.pdf#page=11) | Model requests, randomization and recovery settings | `tab:task-request-settings` |
| [Table C1, p. 12](../paper/social_sim_2027/Mukherjee.pdf#page=12) | Four-round earnings, participation and share example | `tab:reader-four-round` |
| [Table C2, p. 13](../paper/social_sim_2027/Mukherjee.pdf#page=13) | Link contributions on the three-node line | `tab:reader-link-contributions` |
| [Table D1, p. 17](../paper/social_sim_2027/Mukherjee.pdf#page=17) | Planned questions, measures and samples | `tab:pc-questions` |
| [Table D2, p. 17](../paper/social_sim_2027/Mukherjee.pdf#page=17) | Episode resampling worked example | `tab:pc-bootstrap-example` |
| [Table D3, p. 20](../paper/social_sim_2027/Mukherjee.pdf#page=20) | Class earnings in both information settings | `tab:pc-class-earnings` |
| [Table D4, p. 20](../paper/social_sim_2027/Mukherjee.pdf#page=20) | Advantaged-position shares and final-round sensitivity | `tab:pc-h1-constituents` |
| [Table D5, p. 21](../paper/social_sim_2027/Mukherjee.pdf#page=21) | Balanced benchmarks used to scale bargaining power | `tab:pc-index-anchors` |
| [Table D6, p. 23](../paper/social_sim_2027/Mukherjee.pdf#page=23) | Planned test results and adjusted probabilities | `tab:pc-tests` |
| [Table D7, p. 23](../paper/social_sim_2027/Mukherjee.pdf#page=23) | Benchmark errors in both settings and analysis windows | `tab:pc-benchmark-fit` |
| [Table E1, p. 25](../paper/social_sim_2027/Mukherjee.pdf#page=25) | Paired error differences under three weighting rules | `tab:eb:h3` |
| [Table F1, p. 30](../paper/social_sim_2027/Mukherjee.pdf#page=30) | Early and later outcomes in star networks | `tab:dyn-star-windows` |
| [Table G1, p. 34](../paper/social_sim_2027/Mukherjee.pdf#page=34) | Available partners and recipient choices | `tab:op-recipients` |
| [Table G2, p. 36](../paper/social_sim_2027/Mukherjee.pdf#page=36) | Choices between simultaneous incoming offers | `tab:op-dual-offers` |
| [Table H1, p. 36](../paper/social_sim_2027/Mukherjee.pdf#page=36) | Star decision sequence S1 | `tab:seq-S1` |
| [Table H2, p. 38](../paper/social_sim_2027/Mukherjee.pdf#page=38) | Five-node-line decision sequence L1 | `tab:seq-L1` |
| [Table H3, p. 38](../paper/social_sim_2027/Mukherjee.pdf#page=38) | Five-node-line decision sequence L2 | `tab:seq-L2` |
| [Table I1, p. 39](../paper/social_sim_2027/Mukherjee.pdf#page=39) | Rule-based deal completion and efficiency | `tab:rb-completion` |
| [Table I2, p. 42](../paper/social_sim_2027/Mukherjee.pdf#page=42) | LLM–rule-based differences across analysis windows | `tab:rb-rmse-windows` |
| [Table J1, p. 44](../paper/social_sim_2027/Mukherjee.pdf#page=44) | Human study protocols and comparison limits | `tab:hc:protocols` |
| [Table J2, p. 48](../paper/social_sim_2027/Mukherjee.pdf#page=48) | Published human deal payments and LLM counterparts | `tab:hc:published_deals` |
| [Table J3, p. 48](../paper/social_sim_2027/Mukherjee.pdf#page=48) | Published human participation and LLM counterparts | `tab:hc:published_participation` |
| [Table J4, p. 50](../paper/social_sim_2027/Mukherjee.pdf#page=50) | Human-source positions mapped to study networks | `tab:hc:mappings` |

## Numerical claims in the text

The following table groups all 392 indexed passages. Each example ID selects one passage; its source link shows the exact LaTeX lines. The [complete registry](../reproduction/paper_items.json) lists every passage, its location, required calculations and checks.

| Location | Claims covered | Passages | Example command ID |
| --- | --- | ---: | --- |
| Abstract and main text | Study counts, network earnings, efficiency and benchmark comparisons | 25 | [`prose/L0042`](../paper/social_sim_2027/Mukherjee.tex#L42) |
| Appendix A: related work | Attributed findings and numerical descriptions of earlier studies | 13 | [`prose/L0419`](../paper/social_sim_2027/Mukherjee.tex#L419) |
| Appendix B: task and settings | Network sizes, rules, model settings, quiz and request counts | 52 | [`prose/L0499`](../paper/social_sim_2027/Mukherjee.tex#L499) |
| Appendix C: reader’s guide | Matching-game values, outside options and worked examples | 84 | [`prose/L0953`](../paper/social_sim_2027/Mukherjee.tex#L953) |
| Appendix D: planned comparisons | Outcome estimates, uncertainty intervals and planned tests | 56 | [`prose/L1542`](../paper/social_sim_2027/Mukherjee.tex#L1542) |
| Appendix E: exploratory comparisons | Alternative weights, omitted networks and earnings orderings | 34 | [`prose/L2034`](../paper/social_sim_2027/Mukherjee.tex#L2034) |
| Appendix F: dynamics | Round-by-round outcomes and early/later comparisons | 18 | [`prose/L2240`](../paper/social_sim_2027/Mukherjee.tex#L2240) |
| Appendix G: offers and agreements | Proposal amounts, opportunities, recipient choices and exclusions | 17 | [`prose/L2455`](../paper/social_sim_2027/Mukherjee.tex#L2455) |
| Appendix H: decision sequences | Saved actions, deal amounts and private-note quotations | 5 | [`prose/L2762`](../paper/social_sim_2027/Mukherjee.tex#L2762) |
| Appendix I: rule-based agents | Policy outcomes, efficiency and comparisons with the LLM study | 40 | [`prose/L2810`](../paper/social_sim_2027/Mukherjee.tex#L2810) |
| Appendix J: human comparisons | Reconstructed records, published estimates and source-specific counts | 48 | [`prose/L3070`](../paper/social_sim_2027/Mukherjee.tex#L3070) |

Five related-work passages are checked as attributed literature inputs. The repository does not reconstruct the unavailable original sessions behind those passages or behind fixed published estimates. See [Human-comparison methods](data_and_methods.md#human-comparison-methods) for the source-specific limits.

## Where the calculations live

| Paper material | Producing code | Main supporting output folder |
| --- | --- | --- |
| Network definitions and allocation benchmarks | [theory.py](../src/llm_network_bargaining/reproduction/theory.py) | `theory/` |
| Original LLM outcomes and planned comparisons | [planned.py](../src/llm_network_bargaining/reproduction/planned.py) | `planned/` |
| Task, model requests and quizzes | [protocol.py](../src/llm_network_bargaining/reproduction/protocol.py) | `protocol/` |
| Exploratory benchmark comparisons | [exploratory.py](../src/llm_network_bargaining/reproduction/exploratory.py) | `exploratory/` |
| Saved decisions | [records.py](../src/llm_network_bargaining/reproduction/records.py) | `records/` |
| Illustrative decision sequences | [cases.py](../src/llm_network_bargaining/reproduction/cases.py) | `cases/` |
| Changes across rounds | [dynamics.py](../src/llm_network_bargaining/reproduction/dynamics.py) | `dynamics/` |
| Offers and agreement formation | [offers.py](../src/llm_network_bargaining/reproduction/offers.py) | `offers/` |
| Rule-based comparisons | [rule_based.py](../src/llm_network_bargaining/reproduction/rule_based.py) | `rule_based/` |
| Human comparisons | [human.py](../src/llm_network_bargaining/reproduction/human.py) | `human/` |

Output folders are inside the reproduction directory you selected. Rendered graphics are in `figures/`; tables are in `tables/`, where colons in an ID become underscores. For example, Table 1 is `tables/tab_rmse.md`. See the [reproduction guide](reproduce_paper.md#4-read-the-outputs) for run status and verification reports.
