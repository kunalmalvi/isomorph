# ISOMORPH

ISOMORPH finds structural analogies between systems from different fields. You describe a problem in plain language. It extracts the structure (components, relations, feedback loops, constraints), searches a knowledge base of 111 systems in 12 domains for ones with a similar structure, maps the parts across, and writes testable hypotheses. A hypothesis is simulated only when a model fitted to your own parameters exists. Otherwise the app says which model and parameters are missing.

Everything it produces is a hypothesis from structural analogy. Simulation results are not real-world evidence. Each claim carries a provenance label: `source`, `computation`, `user` or `ai_hypothesis`.

The default mode is deterministic and offline: no API key, no network, no database server.

## Quick start
Needs Python 3.9 or newer. Nothing else.
```bash
git clone https://github.com/kunalmalvi/isomorph.git
cd isomorph
python3 ./isomorph doctor      # checks the setup
python3 ./isomorph serve       # opens http://localhost:8765
```
On the home page, click a worked example (office heating is the simplest) to see a full run in seconds. To use it without a browser:
```bash
python3 ./isomorph analyze "A thermostat turns a heater on when the room is cold."
```
Data is stored in `~/.isomorph` (override with `ISOMORPH_HOME`). Run from a checkout: a plain `pip install .` does not ship the `data/` files (use `pip install -e .`, which `./install.sh` does, or set `ISOMORPH_DATA_DIR`). `make run`, `make test` and `make doctor` are shortcuts.

## Screenshots
| Home | Matches |
|---|---|
| ![Home page](docs/images/ui-home.jpg) | ![Matches tab](docs/images/ui-run-matches.jpg) |
| **Validation** | **Knowledge library** |
| ![Validation tab](docs/images/ui-run-validation.jpg) | ![Knowledge library](docs/images/ui-knowledge.jpg) |

## Worked examples
Five examples ship with the app, each with a fitted model and tests:
- **Coffee cooling:** a hot mug on the desk. Tests whether a wider, shallower vessel (an added heat-loss path) brings the coffee to a drinkable 60 degrees within 10 minutes, using Newton's law of cooling. Everyone has watched coffee cool, so it is the easiest to follow.
- **Office heating:** a thermostat problem. Tests adding feedback or a disturbance sensor in a control model.
- **Milk buffer:** smoothing daily deliveries. Tests whether extra tank capacity reduces overflow and shortfall.
- **Water network:** tests whether a redundant pipe route helps.
- **Strip rolling:** reducing metal strip thickness. The most specialist example and the engine's end-to-end scenario.

Run them all offline with `python3 scripts/run_examples.py`. Results: [docs/worked-examples-report.md](docs/worked-examples-report.md). The parameter values of the first four are illustrative inputs, not measurements. The strip rolling parameters are recalled and unverified.

## How well does it work?
Measured on sets written by the project author, so treat the numbers as regression checks, not accuracy estimates.

| Measure | Result | Set |
|---|---|---|
| Retrieval, MRR of the expected analog | 0.929 | 7 tuning pairs (seen during development) |
| Retrieval, MRR of first strong analog / hit@1 | 0.975 / 0.95 | 20 held-out queries |
| Perception, entity detection recall | 0.97 | 25 held-out problems |
| Perception, role accuracy | 0.52 | 25 held-out problems (0.51 before phase 15) |

Weak spots: perception is keyword and pattern based and misses unusual wording, about 1 in 6 assigned roles is wrong, match scores are heuristics (the roller demo's best match scores about 38 out of 100), and knowledge-base citations are unverified. Always check the extracted structure in the Progress tab. Details: [docs/benchmark-notes.md](docs/benchmark-notes.md) and [docs/limits-and-details.md](docs/limits-and-details.md).

## Testing
```bash
cd backend && python3 -m pytest tests -q -rs    # 580 passed, 2 skipped, about 3 minutes
python3 scripts/validate_seed_data.py
python3 scripts/evaluate_benchmarks.py          # retrieval metrics
```
The 2 skipped tests need FastAPI, SQLAlchemy and Alembic (`pip install -r backend/requirements-dev.txt`). The bundled UI is smoke-tested with `node scripts/ui_smoke.mjs` (needs `playwright-core` and Chromium).

## Project layout
| Path | Contents |
|---|---|
| `backend/intelligence`, `backend/experiments`, `backend/knowledge_base` | Standard-library engine, simulations, knowledge loader |
| `backend/isomorph_app` | Zero-dependency server, CLI and bundled web UI |
| `backend/api`, `backend/services`, `backend/database` | Optional FastAPI + SQLAlchemy stack |
| `backend/ai_providers` | Local provider and OpenAI, Gemini, Anthropic adapters |
| `frontend/` | Optional Next.js app (never built in the authoring environment) |
| `data/` | Domains, 111 seed systems, benchmarks, demo inputs |
| `docs/` | Architecture, API contracts, deployment, verification status, benchmark notes |
| `scripts/` | Demo, examples, evaluators, seed-data builders |

## Optional features
- **Learning from corrections.** Role corrections can extend a word list, guarded by a gate that rejects any change that lowers the frozen benchmark metrics. No improvement from it is claimed. See `python3 ./isomorph learn --help` and [docs/limits-and-details.md](docs/limits-and-details.md).
- **AI-assisted perception (off by default, not measured).** Set `AI_PROVIDER` (`openai`, `gemini` or `anthropic`) and its key, then add `--ai-perception`. It has never been run against a real provider. `python3 ./isomorph eval-perception` measures it against the deterministic baseline.
- **Full stack with Docker, PostgreSQL and Next.js.** For multi-user deployment. Never run by the author. See [docs/deployment.md](docs/deployment.md).

## Status
Verified: the zero-dependency app, engine, CLI, knowledge base and the five model families (test suite above, plus a headless Chromium smoke run). Not verified: the FastAPI/Next.js/Docker stack, the frontend build and tests, `install.sh`, and every citation in the knowledge base. Full account: [docs/verification-status.md](docs/verification-status.md).

## Contributing
See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [CHANGELOG.md](CHANGELOG.md).

## License
MIT, see [LICENSE](LICENSE).
