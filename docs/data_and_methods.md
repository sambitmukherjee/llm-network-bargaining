# Data and methods

This reference explains the saved samples, outcome definitions and checks used to reproduce the submitted paper. For commands, use [Reproduce the paper](reproduce_paper.md), [Run an LLM experiment](run_llm_experiments.md) or [Run rule-based experiments](run_rule_based_experiments.md).

## Saved samples and experiment identities

The LLM study contains 160 episodes collected on 6 November 2026: eight networks, two information settings and ten episodes per condition. Every episode has 24 rounds and three phases per round. Each completed deal divides 24 points, and an agent can complete at most one deal per round.

The recorded model settings were `gpt-6.1-terra`, reasoning effort `none`, a maximum completion of 300 tokens and base experiment seed `20261106`. No dated model snapshot or explicit temperature, top-p or API sampling seed was recorded. These describe the saved experiment; they do not establish current model availability.

The rule-based study contains two separate samples:

| Sample | Design | Pairing for comparisons |
| --- | --- | --- |
| Main: 24,000 episodes | Three policies × eight networks × 1,000 episodes, using full-map information | The three policies share each of 8,000 environment groups |
| Matched: 480 episodes | Three policies in each of the 160 original LLM environments | Each group contains one LLM episode and its three corresponding policy episodes; 240 policy episodes match full-map and 240 match own-links LLM episodes |

The main and matched samples remain separate. The two original LLM information settings are independent experiments: identical episode suffixes do not pair them. Pilot episodes, technical preflights, failed attempts and later user runs are outside the scientific samples.

The [LLM index](../data/llm/index.jsonl) and [rule-based inventory](../data/rule_based/provenance/validated_inventory.jsonl.gz) retain complete identities, seeds and compressed-file checksums. The [rule-based index](../data/rule_based/index.json) points to the original manifests and source fingerprints. Historical path strings are retained inside these records; the loader maps indexed identities to current public paths without rewriting the records.

`PaperData.llm(id)` resolves a complete LLM source ID; `llm_from_historical_path(path)` resolves its original `runs/...` path. `PaperData.rule_based(path)` resolves an original `raw/main/...` or `raw/matched/...` name. `matched_source(record)` finds the corresponding original LLM episode. Original collection summaries remain under [minimum_study](../data/llm/minimum_study/summary.json) and [own_links_arm](../data/llm/own_links_arm/summary.json).

## Earnings, participation and received share

An **episode** is one independent experimental repetition. Rounds, participants, offers and decisions are repeated observations within that episode.

- **Earnings:** points received per round, including zero-point rounds without a deal.
- **Participation:** whether the participant completed a deal in a round. A completed deal paying zero still counts as participation.
- **Matching efficiency:** the number of completed deals divided by the maximum number the network permits in that round.
- **Conditional received share:** the participant's share of the 24 points in completed deals. A participant with no deals has an undefined share, rather than a share of zero.
- **Node class:** positions that are structurally interchangeable in a network, such as the endpoints of a three-node line.

For the original class outcomes, calculate each participant's outcome first, average participants within a node class inside each episode, then average episodes equally. Conditional shares first average each participant's own completed deals. Averaging all transactions together would give frequent traders more weight and would change the estimator.

Primary outcomes use **rounds 13–24**; the final-round sensitivity uses **13–23**. Temporal analyses use all 24 rounds. Different appendices specify different measures, weights and uncertainty calculations; those definitions are recorded in the [paper calculation registry](../reproduction/paper_items.json).

## Allocation benchmarks

The paper uses a matching game: a set of participants can earn 24 points for every deal in a maximum matching of their induced network. A matching is a set of deals with no participant used twice; a maximum matching completes as many deals as the network permits.

| Benchmark | Calculation |
| --- | --- |
| Equal-split earnings | Choose uniformly among maximum matchings and divide each deal 12–12 |
| Matching-game Myerson | Average each participant's added coalition value over all participant arrival orders |
| Matching-game position value | Average each link's added value over link arrival orders, then divide its credit equally between its endpoints |
| Balanced outcome | Use the matching-game nucleolus; verify core membership and the stated outside-option balance conditions |

Coalition worth is `24 × maximum matching size`. The worth of an available link set is recomputed on that link set. These are the paper's matching-game formulations. The triangle has an empty core and no balanced-outcome benchmark.

The main root mean squared error comparison gives equal weight to **15 node classes across seven networks**, including the pair and excluding the triangle. The rule-based comparison also uses a distinct **16-class, eight-network** scope. Computing errors from episode-level or network-level errors and then averaging them would give different results.

## Uncertainty and planned comparisons

Uncertainty intervals resample whole episodes, carrying the relevant participants, rounds and conditions together. The original LLM comparisons retain their analysis seed of 1 and 2,000 bootstrap draws. The main H1/H3/H4/H5 test family uses its original Holm adjustment for multiple comparisons; H1's network-level tests form a separate family. The exact test procedures, draw counts, stream keys, rounding and requirements for defined draws are retained in the registry and producing code.

Rule-based comparisons preserve shared environment groups across policies. Matched comparisons keep the LLM episode and its three corresponding policy episodes together. The exploratory benchmark analyses add no new significance-test family. Both the rule-based and exploratory analyses were developed after the original LLM results.

Offer and temporal analyses distinguish raw event counts from averages of episode-level rates. The displayed node-class, offer and agreement measures keep their specified denominators and missing outcomes. Their bootstrap streams and the human appendix's streams are source-specific; they are not interchangeable.

Appendix H selects three saved decision sequences and reproduces their actions, names, deal amounts and private notes directly. It performs no judge-label analysis or additional note coding.

## Human-comparison methods

The [human input guide](../data/human/README.md) lists the external records and included published estimates. Each source retains its own protocol, observation unit and uncertainty measure.

### South Carolina records

The source mapping identifies 56 primary candidate runs in nine cohorts and three secondary masked-star candidates. A candidate is a run selected for inspection, not a guarantee that every outcome can be reconstructed. The original initial exclusions remain in the cohort table; additional measure-specific results are withheld when the time sequence or final outcome cannot be resolved. Missing events are never replaced with invented zero earnings.

The earlier confirmation protocol and later acceptance protocol define completed deals differently. The earlier and later five-node-line cohorts stay separate, as do the three stem experience cohorts. The masked-star cohort is secondary and differs from the LLM own-links treatment. Forty-two other archive members are excluded because of experience interventions or changed exchange capacity. In particular, a hub permitted four deals is not a comparator for the study's one-deal four-leaf star. A 24-point deal size is the documented archive protocol assumption.

Reconstruction preserves participant positions, periods and run weights. Reported means weight runs equally and show defined run observations. No new cross-run confidence interval is added because participant reuse across runs is insufficiently documented.

### Corrected Charness records

The corrected file contains 15 physical sessions. Retained comparisons use periods 1–4, before the added link, for the source conditions V with N, N with V, and V with X. These source network labels are mapped explicitly in the comparison definitions; X supplies context rather than a retained four-node study network.

The points earned from bargaining are put on a 24-point scale as `24 × (payment − 200) / 2100`: initial pool 2500, delay decrement 100 and disagreement payment 200. Final recorded appearance and feasible matching constraints distinguish completed deals from placeholders. Uncertainty resamples whole physical sessions, retaining missing components during joint resampling. LLM counterparts resample episodes using this appendix's recorded seed keys.

### Published estimates and historical summaries

The [published-estimate table](../data/human/published_estimates.csv) contains four Skvoretz–Willer adjusted exchange-payment estimates with standard errors, two Willer–Emanuel final-three-round period means with standard deviations, and four Takács–Janky–Flache exchange frequencies. Their source-specific counts, weighting, conditions, table locations and uncertainty units are preserved. A period count is not an independent-session count, and a standard deviation is not a standard error. The LLM counterparts for the first two sources also use their distinct averaging rules.

The three historical ranges summarize completed-deal payments or shares. They are neither confidence intervals nor unconditional earnings. Original participant records behind these fixed published inputs are unavailable here, and some primary-table locations remain unresolved. Five related-work passages remain attributed literature inputs; their source-verification limits are recorded in [literature_facts.json](../data/human/literature_facts.json). Reproduction checks their declared inputs and all downstream calculations, without claiming to reconstruct unavailable sessions.

## Seeds for new experiments

New LLM batches use the configuration seed to derive condition and episode environments, displayed names and action orders. The full-map and own-links conditions have independent condition seeds. No API sampling seed is sent.

For new rule-based batches, the environment seed is `derive_seed(seed, "user_rule_based_v1", "environment", network, episode_index)`. Each node's policy key uses the same base seed and namespace followed by `"policy", network, episode_index, node`. Policy and information setting are deliberately omitted, so those conditions share environments and random-number keys for each node's decisions. Logs save the resulting seeds and draws.

`seed_scheme: published_main` uses the original main-study environment and node-key recipes. It requires seed `20261216`, 24 rounds and full-map information. It does not implement the separate matched-to-LLM design. The [rule-based experiment guide](run_rule_based_experiments.md) explains how to select it for a new batch.

## Analysis of new experiments

The new-batch analysis is descriptive. It reports earnings, participation, conditional received shares and matching efficiency, using the second half of the episode unless another window is selected. It averages participants within node class and then episodes equally, keeping no-trade shares undefined and zero-payoff deals as participation.

Intervals resample whole episodes and retain undefined outcomes. An interval is withheld when fewer than two episodes have defined outcomes or more than 5% of bootstrap draws are undefined; the summary reports the reason. Small demonstrations test the workflow and do not provide a sufficient sample for substantive inference. The command adds no confirmatory tests or paper-wide multiple-comparison adjustment.

New rule-based records use `user-rule-based-events-v1`, distinct from the saved study's schema. Validation checks identity, seeded actions and draws, aspiration trajectories and engine events against the independent policy validator. New LLM validation checks prompts, replies, quizzes, seeded orders and replayed outcomes. Completed-file checksums detect later edits. Failed and partial attempts remain outside outcome estimates.

## Environment and verification

Fresh installations on macOS 26.6.2 arm64 passed all 13,165 paper checks, all 806 regression tests, and the offline experiment examples in both environments below.

| Python | Installation used |
| --- | --- |
| 3.14.3 | [requirements-reproduction.txt](../requirements-reproduction.txt), plus the project's `dev` extra for tests |
| 3.11.5 | The project and its `dev` extra, with compatible dependency versions selected by the installer |

Use the Python 3.14 instructions for the reference environment. The requirements pin direct scientific dependencies; they are not a complete lock of all transitive dependencies. Each run records its resolved package versions in `run.json`. Linux and Windows have not been validated.

The [submitted PDF and source](../paper/social_sim_2027/README.md) are fixed comparison targets. Expected numerical results are stored separately under [reproduction/reference/](../reproduction/reference/); calculations do not read them as scientific inputs. Verification checks saved-file identities, benchmark values, arrays and draw streams, table numbers, figure data and geometry, and exact case actions and quotations. Direct numerical checks use the specified tolerances; complete-output fingerprints round to nine decimal places, with the original extraction separately checked at absolute tolerance `1e-10`.

Regenerated graphics use Matplotlib's DejaVu fonts in place of historical system fonts. Four documented spacing changes accommodate those fonts: the outside-options diagram, offer-status figure, rule-based contrast panel and human earnings overview. Values and checked dimensions are preserved, but the regenerated graphics are not byte-identical to the submitted graphics. The [layout settings](../configs/paper/figure_layout.json) record the adjustments.

Software and scientific-data license selection is pending. External human records and publisher PDFs are not redistributed by this repository; source metadata records the access and redistribution limits.
