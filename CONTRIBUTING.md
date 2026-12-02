# Contributing

Thanks for helping with ISOMORPH. Issues and pull requests are welcome at [github.com/kunalmalvi/isomorph](https://github.com/kunalmalvi/isomorph).

## Set up and run the tests
The engine and the bundled app use only the Python standard library (Python 3.9 or newer).
```bash
git clone https://github.com/kunalmalvi/isomorph.git
cd isomorph
cd backend && python3 -m pytest tests -q -rs     # about 3.5 minutes
```
Without FastAPI and SQLAlchemy installed, 2 tests are skipped (expected: 545 passed, 2 skipped). To run them too:
```bash
pip install -r backend/requirements-dev.txt
cd backend && python3 -m pytest tests -q -rs
```
Other checks used in this repo:
```bash
python3 -m compileall -q backend scripts
python3 scripts/validate_seed_data.py
python3 scripts/run_demo.py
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

## Pull requests
Use a short branch name, a conventional commit prefix (`feat:`, `fix:`, `docs:`, `test:`, `chore:`) and fill in the pull request template. Say what you ran and what you could not run.

By contributing you agree your work is released under the MIT license ([LICENSE](LICENSE)). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
