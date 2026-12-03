# Contributing

Thanks for helping with ISOMORPH. Issues and pull requests are welcome at [github.com/kunalmalvi/isomorph](https://github.com/kunalmalvi/isomorph).

## Set up and run the tests
The engine and the bundled app use only the Python standard library (Python 3.9 or newer).
```bash
git clone https://github.com/kunalmalvi/isomorph.git
cd isomorph
cd backend && python3 -m pytest tests -q -rs     # about 3.5 minutes
```
Without FastAPI and SQLAlchemy installed, 2 tests are skipped (expected: 547 passed, 2 skipped). To run them too:
```bash
pip install -r backend/requirements-dev.txt
cd backend && python3 -m pytest tests -q -rs
```
Other checks used in this repo:
```bash
python3 -m compileall -q backend scripts
python3 scripts/validate_seed_data.py
python3 scripts/run_demo.py
make check          # compileall, validate_seed_data, bench_all --check (benchmark floors)
```
Frontend (optional, `frontend/`): `npm install`, then `npm run typecheck`, `npm run lint`, `npm test`.

## Code conventions
Full text: [.kiro/steering/coding-conventions.md](.kiro/steering/coding-conventions.md) and [.kiro/steering/testing-requirements.md](.kiro/steering/testing-requirements.md). In short:
- Python modules start with `from __future__ import annotations`, use type hints and a short docstring. Names are snake_case in Python, camelCase for TypeScript variables, PascalCase for classes and components. TypeScript is strict.
- Randomness only through a seeded `random.Random` passed in. No global mutable state, no secrets in code, configuration through environment variables.
- API errors use the envelope built in `backend/core/errors.py`.
- Unknown input is kept and flagged, not dropped or repaired.
- Do not use em dashes in docs or comments.

## Tests
- Engine, experiments and knowledge base tests must run with the standard library only. Tests that need other packages use `pytest.importorskip`.
- New behavior needs a happy path test, a validation failure test and at least one edge case. Bug fixes add a test named for the behavior.
- Tests must be deterministic and must not use the network or real sleeps.
- Report honestly which tests ran and which were skipped. When a count changes, update `docs/verification-status.md` in the same change.

## Data integrity
Rules are in [.kiro/steering/data-integrity.md](.kiro/steering/data-integrity.md). In short:
- Every claim carries a provenance label: `source`, `computation`, `user` or `ai_hypothesis`.
- Do not invent citations, numbers or results. Knowledge base citations are unverified unless stated otherwise.
- Do not tune weights or data so that results look better. If a change moves a benchmark number, record it in `docs/benchmark-notes.md`.
- Simulation outcomes are not real world evidence, and a hypothesis is simulated only when a model fits the parameters supplied for it.

## Frozen data
Never edit or regenerate `data/benchmark_problems/{benchmarks,heldout_labels,perception_heldout,perception_heldout_baseline}.json`. Their hashes are in `FROZEN.sha256` and `backend/tests/intelligence/test_frozen_data.py` fails on any change. Do not pass `--write-baseline`. `validation_probe.json` is hashed in the same file: never tune on it or edit it, and read only its aggregate output (`scripts/evaluate_validation.py`). Do not tune a rule on the held-out sets and then report them as clean. Regression floors in `metric_floors.json` may be raised when a metric improves, never lowered to make a change pass.

## Add a knowledge-base system
1. Add a `dict(...)` entry to the seed DSL in `scripts/seed_systems_c.py` (or a new part imported by `scripts/build_seed_data.py`). Every reference key must exist in `scripts/seed_refs.py`. Never invent a citation; a system without a real source is rejected. Use `prov="hypothesis"` when the graph is your abstraction and the references support only background facts.
2. Regenerate with `python3 scripts/build_seed_data.py`, then validate with `python3 scripts/validate_seed_data.py` and `python3 ./isomorph validate`.
3. Run `python3 scripts/bench_all.py --check`. A new system can displace an old top match. Report that change; do not tune to hide it.

## Submit an independent label review
Follow [docs/label-review-template.md](docs/label-review-template.md) and [docs/labelling-guide.md](docs/labelling-guide.md). Do not run the matcher while grading. Open a pull request with your filled copy of `review_template.json` and the output of `python3 scripts/compare_reviews.py`. Disputed labels are resolved by a logged amendment in `docs/benchmark-notes.md`, never by silent edits. See [docs/trust.md](docs/trust.md) for what each set is.

## Pull requests
Use a short branch name, a conventional commit prefix (`feat:`, `fix:`, `docs:`, `test:`, `chore:`) and fill in the pull request template. Say what you ran and what you could not run.

By contributing you agree your work is released under the MIT license ([LICENSE](LICENSE)). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
