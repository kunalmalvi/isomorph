# How much to trust the numbers

Every benchmark set in this repository was written by the person who also wrote the matcher and the perception rules. No set has had an independent review. The numbers below are regression checks and indicators, not accuracy estimates. Reproduce all of them with `python3 scripts/bench_all.py` (add `--check` to compare with the regression floors in `data/benchmark_problems/metric_floors.json`).

## The sets

| Set | File | n | Used for tuning? | Independent? | Current numbers |
|---|---|---|---|---|---|
| Tuning pairs | `benchmarks.json` (frozen) | 7 pairs | Yes. Seen during matcher development | No | MRR 0.9286, hit@1 1.0 |
| Held-out retrieval | `heldout_labels.json` (frozen) | 20 queries | Not for the matcher weights, but aggregates were used as a go/no-go gate for ranking variants (see below). Graded labels, written before the final evaluation | No. Author-labelled, and the author wrote the matcher | MRR (strong analogs) 0.975, hit@1 0.95, hit@3 1.0, nDCG@10 0.8327 |
| Held-out perception | `perception_heldout.json` (frozen) | 25 problems, 104 entities | Aggregates were used as a go/no-go gate (see below) | No | detection recall 0.971, role accuracy 0.538, precision when assigned 0.849 |
| Perception dev | `perception_dev.json` | 42 problems, 276 entities | Yes, entity and domain rules | No | strict recall 0.7717, lenient 0.8297, precision 0.9138, domain exact 0.881 |
| Role dev | `perception_roles_dev.json` | 49 problems, 336 role labels | Yes, role rules | No | role accuracy 0.4048 (was 0.3304), precision when assigned 0.7514, detection recall 0.7976 |
| Match probe | `match_probe_dev.json` | 24 everyday problems | Yes, it guides ranking changes | No | hit@1 0.083, hit@3 0.25, MRR 0.19; 5 of 24 return no match |

## What is not clean

- **Held-out retrieval MRR 0.975** is measured on structured, author-labelled queries. The labels are not independent of the matcher. Held-out retrieval aggregates (nDCG@10 0.8327 and MRR) were also used as a go/no-go gate in the match ranking work: topological-damping variants were rejected because held-out nDCG@10 fell (0.8327 to 0.8322), and the no-anchor score factor was kept partly because held-out stayed unchanged. The held-out retrieval figures are therefore no longer a clean estimate either. It is not evidence that the tool finds good analogs for everyday problems.
- **Held-out perception** was frozen before the role work, but its aggregate numbers were used as a go/no-go gate while choosing the later role rules: a rule that lowered them was dropped. The held-out figures (role accuracy 0.510 before, 0.538 now; the role dev set moved 0.330 to 0.405) are therefore no longer a clean estimate of performance on unseen text. The role dev set, not the held-out set, is where the rules were developed.
- **Match probe** shows that everyday prose matches weakly. The main cause is that perception extracts little structure from everyday text. Five of the 24 probes return no match. This is the current limit, not a bug fixed by this work: the match strength label and no-anchor score factor work left the probe numbers almost unchanged (MRR 0.1900 to 0.1906).
- **Match strength labels** (`weak`, `moderate`, `strong`) have `computation` provenance. Their thresholds in `backend/intelligence/analogy_engine/strength.py` are judgement calls and have not been validated. The roller demo's best match (37.7) reads `moderate` with 1 of 6 relationships preserved.
- **Strength label in the optional FastAPI stack**: `backend/api` does not return `strength`; only the stdlib server, report and CLI do.
- **Citations** in the knowledge base are recalled, not verified (`unverified_no_network`).

## Frozen files

`benchmarks.json`, `heldout_labels.json`, `perception_heldout.json` and `perception_heldout_baseline.json` are frozen. Their SHA-256 hashes are in `data/benchmark_problems/FROZEN.sha256` and a test fails if they change. `validation_probe.json` (23 everyday-prose problems, report only, not gated, written by an AI of the same family as the tuner and so weaker than independent human labels) is hashed the same way; run `python3 scripts/evaluate_validation.py` for its aggregate metrics. Do not edit or regenerate them.

## Independent label review is wanted

The most useful contribution is a second person grading the labels without running the matcher. Follow [label-review-template.md](label-review-template.md) and [labelling-guide.md](labelling-guide.md), then run `python3 scripts/compare_reviews.py` on your filled file. Send the filled file and its output in a pull request or issue. A review would let this page replace "none" with a real agreement figure.

See also [limits.md](limits.md), [benchmark-notes.md](benchmark-notes.md) and [verification-status.md](verification-status.md).
