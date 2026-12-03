# Contributing

Independent review of the benchmark labels is the most valuable contribution (see below).

## Run the tests and checks
```bash
cd backend && python3 -m pytest tests -q -rs    # about 4 minutes
make check                                      # compileall, validate_seed_data, bench_all --check
```
The project uses the Python standard library only in the engine and app. FastAPI, SQLAlchemy and the frontend tests are skipped or not runnable in most environments.

## Frozen data
Never edit or regenerate `data/benchmark_problems/{benchmarks,heldout_labels,perception_heldout,perception_heldout_baseline}.json`. Their hashes are in `FROZEN.sha256` and `backend/tests/intelligence/test_frozen_data.py` fails on any change. Do not pass `--write-baseline`. `validation_probe.json` is hashed in the same file: never tune on it or edit it, and read only its aggregate output (`scripts/evaluate_validation.py`). Do not tune a rule on the held-out sets and then report them as clean. Regression floors in `metric_floors.json` may be raised when a metric improves, never lowered to make a change pass.

## Add a knowledge-base system
1. Add a `dict(...)` entry to the seed DSL in `scripts/seed_systems_c.py` (or a new part imported by `scripts/build_seed_data.py`). Every reference key must exist in `scripts/seed_refs.py`. Never invent a citation; a system without a real source is rejected. Use `prov="hypothesis"` when the graph is your abstraction and the references support only background facts.
2. Regenerate with `python3 scripts/build_seed_data.py`, then validate with `python3 scripts/validate_seed_data.py` and `python3 ./isomorph validate`.
3. Run `python3 scripts/bench_all.py --check`. A new system can displace an old top match. Report that change; do not tune to hide it.

## Provenance labels
Every claim carries one of `source`, `computation`, `user` or `ai_hypothesis`. AI output is always `ai_hypothesis` and never written into `source` or `computation`. Do not add other labels.

## Style
Python 3.9+ compatible, type hints, `from __future__ import annotations`, no em dashes in docs or comments, no secrets in code. Run `python3 -m compileall -q backend scripts` before committing. Describe results at their measured size; state when a number is on author-labelled data.

## Submit an independent label review
Follow [docs/label-review-template.md](docs/label-review-template.md) and [docs/labelling-guide.md](docs/labelling-guide.md). Do not run the matcher while grading. Open a pull request with your filled copy of `review_template.json` and the output of `python3 scripts/compare_reviews.py`. Disputed labels are resolved by a logged amendment in `docs/benchmark-notes.md`, never by silent edits. See [docs/trust.md](docs/trust.md) for what each set is.

No license file exists yet. Choosing one is the repository owner's decision.
