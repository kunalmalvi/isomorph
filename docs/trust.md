# How much to trust the numbers

Every benchmark set in this repository was written by the person who also wrote the matcher and the perception rules. No set has had an independent review. The numbers below are regression checks and indicators, not accuracy estimates. Reproduce all of them with `python3 scripts/bench_all.py` (add `--check` to compare with the regression floors in `data/benchmark_problems/metric_floors.json`).

## The sets

| Set | File | n | Used for tuning? | Independent? | Current numbers |
|---|---|---|---|---|---|
| Tuning pairs | `benchmarks.json` (frozen) | 7 pairs | Yes. Seen during matcher development | No | MRR 0.9286, hit@1 1.0 |
| Held-out retrieval | `heldout_labels.json` (frozen) | 20 queries | Not for the matcher weights, but aggregates were used as a go/no-go gate for ranking variants (see below). Graded labels, written before the final evaluation | No. Author-labelled, and the author wrote the matcher | MRR (strong analogs) 0.975, hit@1 0.95, hit@3 1.0, nDCG@10 0.8381 |
| Held-out perception | `perception_heldout.json` (frozen) | 25 problems, 104 entities | Aggregates were used as a go/no-go gate (see below) | No | detection recall 0.971, role accuracy 0.548, precision when assigned 0.891 |
| Perception dev | `perception_dev.json` | 42 problems, 276 entities | Yes, entity and domain rules | No | strict recall 0.7826, lenient 0.8406, precision 0.915, domain exact 0.881 |
| Role dev | `perception_roles_dev.json` | 49 problems, 336 role labels | Yes, role rules | No | role accuracy 0.5506 (was 0.4048, and 0.3304 before that), precision when assigned 0.8371, detection recall 0.878 |
| Match probe | `match_probe_dev.json` | 24 everyday problems | Yes, it guides ranking changes | No | hit@1 0.083, hit@3 0.25, MRR 0.2031; 0 of 24 return no match (was 5) |

## What is not clean

- **Held-out retrieval MRR 0.975** is measured on structured, author-labelled queries. The labels are not independent of the matcher. Held-out retrieval aggregates (nDCG@10 0.8327 and MRR) were also used as a go/no-go gate in the match ranking work: topological-damping variants were rejected because held-out nDCG@10 fell (0.8327 to 0.8322), and the no-anchor score factor was kept partly because held-out stayed unchanged. The held-out retrieval figures are therefore no longer a clean estimate either. It is not evidence that the tool finds good analogs for everyday problems.
- **Held-out perception** was frozen before the role work, but its aggregate numbers were used as a go/no-go gate while choosing the later role rules: a rule that lowered them was dropped. The held-out figures (role accuracy 0.510 before, 0.538 after the role-quality pass, 0.548 now; the role dev set moved 0.330 to 0.405 to 0.551) are therefore no longer a clean estimate of performance on unseen text. The everyday-prose pass also printed held-out aggregates while it was developed: the held-out precision floor failing was what prompted a second look at the `modifier` role guess, which was then retired on development-set evidence (right 1 time in 6). The role dev set, not the held-out set, is where the rules were developed.
- **Match probe** shows that everyday prose matches weakly. The everyday-prose pass (everyday vocabulary, a grow/shrink/fill/drain verb frame, everyday feedback and saturation phrasing) made every probe return candidates (5 returned none before) and moved MRR from 0.1906 to 0.2031, with hit@1 and hit@3 unchanged. That is a small gain on a 24 problem set that was used for tuning. Perception still extracts shallow structure from everyday text.
- **Match strength labels** (`weak`, `moderate`, `strong`) have `computation` provenance. Their thresholds in `backend/intelligence/analogy_engine/strength.py` are judgement calls fitted to small development samples and have not been validated by anyone independent. The roller demo's best match (37.7) reads `weak` with 1 of 6 relationships preserved. Precision per label, meaning how often the top match is a labelled analog (`python3 scripts/evaluate_strength.py`): `strong` 7 of 11 on the 7 tuning pairs (4 lookalikes also read strong) and 0 strong top matches on the 24 probe problems or the 23 validation problems; `moderate` 0 of 7 probe and 0 of 2 tuning, 0 of 3 on the validation probe; `weak` 2 of 17 probe, 2 of 19 validation. The validation numbers are aggregate counts, no rule was chosen from them (the aggregate was visible during development), and they are tiny.
- **Strength label in the optional FastAPI stack**: the match routes in `backend/api` now return `strength`, `strength_reason` and `strength_provenance`, but that code has not been executed (FastAPI is not installed here; only AST-level wiring tests ran).
- **UI badge, CI and licence**: the strength badge has not been seen in a real browser (no Chromium; `scripts/ui_smoke.mjs` not run; `docs/images` not regenerated). `.github/workflows/ci.yml` has never run on GitHub. There is no `LICENSE` file; that is the owner's decision.
- **Validation probe limits**: 23 problems written by an AI of the same family as the tuner, so wide uncertainty. `strong` was also given to 4 of 14 wrong tuning candidates, so strength labels are weakly validated.
- **Citations** in the knowledge base are recalled, not verified (`unverified_no_network`).

## Frozen files

`benchmarks.json`, `heldout_labels.json`, `perception_heldout.json` and `perception_heldout_baseline.json` are frozen. Their SHA-256 hashes are in `data/benchmark_problems/FROZEN.sha256` and a test fails if they change. `validation_probe.json` (23 everyday-prose problems, report only, not gated, written by an AI of the same family as the tuner and so weaker than independent human labels) is hashed the same way; run `python3 scripts/evaluate_validation.py` for its aggregate metrics. Before the everyday-prose pass: hit@1 0.0435, hit@3 0.087, MRR 0.1123, 1 no match, role accuracy 0.1667. After: hit@1 0.087, hit@3 0.3043, MRR 0.2247, 1 no match, role accuracy 0.2167, precision when assigned 0.4643 (aggregate only; `bench_all.py --check` prints this line, so intermediate aggregates were visible during development, but no rule was chosen or changed in response to them). Do not edit or regenerate them.

## Independent label review is wanted

The most useful contribution is a second person grading the labels without running the matcher. Follow [label-review-template.md](label-review-template.md) and [labelling-guide.md](labelling-guide.md), then run `python3 scripts/compare_reviews.py` on your filled file. Send the filled file and its output in a pull request or issue. A review would let this page replace "none" with a real agreement figure.

See also [limits.md](limits.md), [benchmark-notes.md](benchmark-notes.md) and [verification-status.md](verification-status.md).
