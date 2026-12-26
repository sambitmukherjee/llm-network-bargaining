# Rule-based bot specifications

Updated 16 December 2026. This is the current behavioral specification record. It supersedes earlier recommendations in the discussion notes. No implementation or experiment has begun.

The user has included zero intelligence, adaptive aspiration and equal split. Outside options are excluded for now. SPE, AQRE and a separate implementation of Kanoria message dynamics are excluded.

## Zero intelligence: approved

At every turn, accept a live incoming offer if any exists, choosing uniformly among them. Zero received points are allowed. Otherwise, in phases 1–2, choose a legal neighbor uniformly and an integer own payoff uniformly from 0–24, making a new offer even when this replaces an open outgoing offer. In phase 3, pass when no incoming offer exists. Passing preserves any outgoing offer until its ordinary protocol expiration. Do not learn from bargaining history or add an independent random-pass probability. No standing-offer-retention sensitivity is to be run.

## Adaptive aspiration: approved

* Start each episode at aspiration 12, bounded within 0–24.
* Keep aspiration fixed within each round and use it as the acceptance threshold in every phase; no phase 3 concession.
* Accept the highest-paying live incoming offer meeting aspiration. Resolve equal-payoff choices uniformly.
* Otherwise, in phases 1–2, if no outgoing offer remains open, offer to a uniformly chosen legal neighbor, retaining aspiration points and giving the neighbor the remainder.
* Retain an outgoing offer while it is open, while remaining willing to accept a qualifying incoming offer. An expired outgoing offer does not prevent another legal proposal in phase 2.
* After a round without a deal, lower aspiration by one, stopping at 0.
* After a completed deal paying strictly more than that round's aspiration, raise aspiration by one, stopping at 24. A deal paying exactly aspiration leaves it unchanged.
* Do not condition upward adjustment on the number of offer makers.
* Reset before each episode. No independent random-pass probability.

The user explicitly adopted bounds 0–24, no two-neighbor condition, no phase 3 concession, and a strict-greater earnings trigger. Initial aspiration 12, one-point updates and retention of standing offers remain the previously discussed defaults. No completed deal below aspiration can occur under this policy.

## Equal split: approved

The user has adopted the following specification. Use the same action-selection conventions as adaptive aspiration, holding the target permanently at 12:

| Choice | Approved rule |
| --- | --- |
| Proposal | Always 12–12 |
| Acceptance | Highest-paying live offer giving at least 12; uniform ties |
| Priority | Accept a qualifying incoming offer before proposing |
| Partner | Uniform among legal recipients |
| Standing offer | Retain while open; accepting another offer remains possible |
| Phase 3 | Threshold remains 12; accept if possible, otherwise pass without withdrawing the outgoing offer |
| Learning/random pass | None |

In homogeneous equal-split self-play all offers are 12–12. Accepting exactly 12 versus at least 12, or choosing the best versus any qualifying offer, therefore makes no difference there. The general conventions keep the agent well-defined if it receives another legal division, without adding a mixed-population experiment to the plan.

Do not use the current source bot's alphabetical partner preference or canonical-label offer ties. This control performs no global matching coordination and need not reproduce the allocation benchmark's uniform maximum-matching lottery. Sample sizes, environment seeds, bot RNG conventions and analysis/uncertainty rules remain shared experimental-design decisions.
