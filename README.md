# ISOMORPH

ISOMORPH finds structural analogies between systems from different fields. You describe a problem in plain language. It extracts the structure (components, relations, feedback loops, constraints), searches a knowledge base of 111 systems in 12 domains for ones with a similar structure, maps the parts across, and writes testable hypotheses. A hypothesis is simulated only when a model fitted to your own parameters exists. Otherwise the app says which model and parameters are missing.

Perception is keyword and sentence-pattern based, so unusual wording can be missed; check the extracted structure. Everything it produces is a hypothesis from structural analogy. Simulation results are not real-world evidence. Each claim carries a provenance label: `source`, `computation`, `user` or `ai_hypothesis`.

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
python3 ./isomorph analyze "Our checkout page slows down at peak because requests queue behind a single database connection pool. Retries lengthen the queue. The goal is to keep response time low."
```
A real run (head of the report printed by the command above; the top matches are all `weak`, which is what the tool says about this problem):
```
## Summary
Detected domain: computer_science, confidence 0.81
Top matches:
1. Little's law for a transit station (transportation): score 37.3087, match strength weak
2. Saddle-node bifurcation with hysteresis (mathematics): score 31.1154, match strength weak
3. Harvested fishery with surplus production (ecology): score 29.9195, match strength weak
Match strength labels are computation heuristics with thresholds that have not been validated.
These results are hypotheses from structural analogy, not findings. Nothing here is proven.
```
On every development sample so far no `moderate` top match was correct and the only correct matches were `weak` (per-label precision: `python3 scripts/evaluate_strength.py`).

Data is stored in `~/.isomorph` (override with `ISOMORPH_HOME`). A wheel built from this repo carries a copy of the runtime data (systems, mechanisms, domains, demo problems, `benchmarks.json`) inside the package; a checkout or `pip install -e .` (what `./install.sh` does) reads `data/` directly, and `ISOMORPH_DATA_DIR` overrides both. The frozen held-out and validation files are not shipped in the wheel or sdist. `make run`, `make test` and `make doctor` are shortcuts.

## How much to trust it
All label sets are written by the author, who also wrote the matcher. None has an independent review. Details: [docs/trust.md](docs/trust.md). Reproduce everything with `python3 scripts/bench_all.py`, which also checks the regression floors in `data/benchmark_problems/metric_floors.json`.

| Metric | Value | n | Labels by | Independent review | Reproduce |
|---|---|---|---|---|---|
| Held-out retrieval MRR (strong analogs) | 0.975 (hit@1 0.95) | 20 queries | author | none | `python3 scripts/evaluate_heldout.py` |
| Everyday-problem match probe | hit@1 0.333, hit@3 0.5, MRR 0.457; 0 of 24 return no match (was 5, MRR 0.19; hit@1 0.083 and MRR 0.20 before the structural prose rules, tuned on this set) | 24 problems | author | none | `python3 scripts/evaluate_match_probe_dev.py` |
| Held-out perception role accuracy | 0.55 (detection recall 0.97) | 25 problems, 104 entities | author | none | `python3 scripts/evaluate_perception.py` |
| Role dev set role accuracy | 0.59 (was 0.55 on the 49-problem part before the two role sets were merged, and 0.33 before the role work) | 94 problems, 545 roles | author | none | `python3 scripts/evaluate_perception_dev.py` |
| Entity dev set strict recall | 0.79 | 42 problems, 276 entities | author | none | `python3 scripts/evaluate_perception_dev.py` |
| Tuning pairs MRR | 0.9286 | 7 pairs | author | none | `python3 scripts/evaluate_benchmarks.py` |
| Validation probe (frozen, report only, no rule chosen from it; its aggregate was visible during development) | hit@1 0.174, hit@3 0.304, MRR 0.282; 1 of 23 returns no match | 23 everyday problems | an AI of the same family as the tuner | none | `python3 scripts/evaluate_validation.py` |

Limits that matter most: the held-out numbers are not independent, and the held-out perception aggregates were used as a go/no-go gate while choosing role rules, so they are no longer a clean estimate. Everyday prose still matches weakly: every probe returns candidates, but the labelled analog is in the top 3 for only 6 of 24. The validation probe is small (23 problems, so one problem is 4 percentage points of hit@1) and its author is the same AI family as the tuner. Match strength labels (`weak`, `moderate`, `strong`) are computation heuristics with weakly validated thresholds: on the tuning pairs `strong` was also given to 4 of the 14 wrong candidates, and no probe or validation top match read `strong`. About 1 in 5 assigned roles is wrong, knowledge-base citations are unverified, and the roller demo's best match scores about 38 out of 100 and reads `weak`. Always check the extracted structure in the Progress tab. Full list: [docs/limits.md](docs/limits.md) and [docs/limits-and-details.md](docs/limits-and-details.md). Before and after numbers: [docs/verification-status.md](docs/verification-status.md#final-benchmark-summary-impact-follow-up-validation-everyday-prose-strength-labels) and [docs/benchmark-notes.md](docs/benchmark-notes.md).

## Worked examples
Six examples ship with the app, each with a fitted model and tests:
- **Checkout queue retry storm:** database connection pool saturation under timeout retries. Tests whether admission load shedding preserves goodput and bounds p95 latency, using a discrete-event M/M/c/K queue with retry amplification.
- **Coffee cooling:** a hot mug on the desk. Tests whether a wider, shallower vessel (an added heat-loss path) brings the coffee to a drinkable 60 degrees within 10 minutes, using Newton's law of cooling. Everyone has watched coffee cool, so it is the easiest to follow.
- **Office heating:** a thermostat problem. Tests adding feedback or a disturbance sensor in a control model.
- **Milk buffer:** smoothing daily deliveries. Tests whether extra tank capacity reduces overflow and shortfall.
- **Water network:** tests whether a redundant pipe route helps.
- **Strip rolling:** reducing metal strip thickness. The most specialist example and the engine's end-to-end scenario.

Run them all offline with `python3 scripts/run_examples.py`. Results: [docs/worked-examples-report.md](docs/worked-examples-report.md). The parameter values of the first five are illustrative inputs, not measurements. The strip rolling parameters are recalled and unverified.

## Screenshots
Regenerated from live headless Chrome runs via `scripts/ui_smoke.mjs`.

| Home & Instant Lab | 3D Structural DNA Atlas |
|---|---|
| ![Home page](docs/images/ui-home.jpg) | ![3D Structural DNA Atlas](docs/images/ui-atlas.jpg) |
| **Matches & Structural Transplant** | **Validation & What-If Trajectory** |
| ![Matches tab](docs/images/ui-run-matches.jpg) | ![What-If Sandbox and Trajectory](docs/images/ui-whatif-trajectory.jpg) |
| **Network Validation** | **Knowledge library (111 systems)** |
| ![Validation tab](docs/images/ui-run-validation.jpg) | ![Knowledge library](docs/images/ui-knowledge.jpg) |

## Testing
```bash
cd backend && python3 -m pytest tests -q -rs    # 662 passed, 3 skipped (optional FastAPI/SQLAlchemy/Alembic)
node backend/tests/platform/ui_helpers.test.mjs  # 27 pure UI/geometry tests + 80 WCAG AA contrast pairs
python3 scripts/validate_seed_data.py
python3 scripts/bench_all.py --check            # all 25 benchmarks against their regression floors
python3 scripts/build_demo_page.py --check      # deterministic check for docs/demo live Pyodide artifacts
python3 scripts/evaluate_benchmarks.py          # retrieval metrics
```
The 3 skipped tests need FastAPI, SQLAlchemy and Alembic (`pip install -r backend/requirements-dev.txt`). The bundled UI is smoke-tested in headless Chromium with `node scripts/ui_smoke.mjs` (needs `playwright-core` and Chrome/Chromium).

## Project layout
| Path | Contents |
|---|---|
| `backend/intelligence`, `backend/experiments`, `backend/knowledge_base` | Standard-library engine, 7 fitted simulations, trajectories, What-If runner, knowledge loader |
| `backend/isomorph_app` | Zero-dependency server, CLI, Jacobi 3D PCA Atlas, stdio MCP server (`isomorph mcp`), bundled web UI |
| `backend/api`, `backend/services`, `backend/database` | Optional FastAPI + SQLAlchemy stack |
| `backend/ai_providers` | Local provider and OpenAI, Gemini, Anthropic adapters |
| `frontend/` | Legacy optional Next.js prototype (the production UI runs from `backend/isomorph_app/static`) |
| `data/` | Domains, 111 seed systems, benchmarks, 6 demo inputs |
| `docs/` | Architecture, API contracts, interactive live Pyodide WebAssembly portal (`docs/demo`), verification status |
| `.kiro/` | Kiro 2026 specs (`10` features), v1 hooks, steering rules, `@isomorph` MCP config, specialized agents |
| `scripts/` | Demo builders, examples runner, evaluators, headless Chrome smoke runner |

## Optional features
- **Learning from corrections.** Role corrections can extend a word list, guarded by a gate that rejects any change that lowers the frozen benchmark metrics. No improvement from it is claimed. See `python3 ./isomorph learn --help` and [docs/limits-and-details.md](docs/limits-and-details.md).
- **AI-assisted perception (off by default, not measured against live external APIs here).** Set `AI_PROVIDER` (`openai`, `gemini` or `anthropic`) and its key, or choose the provider in New Discovery; external extractions are labelled `ai_hypothesis`. `python3 ./isomorph eval-perception` measures it against the deterministic baseline.
- **Kiro MCP integration.** Run `python3 ./isomorph mcp` (configured in `.kiro/settings/mcp.json`) to connect Kiro or any MCP client to `analyze_problem`, `search_analogs`, `get_system_dna`, `simulate_model`, and `list_models`.
- **Interactive browser demo (GitHub Pages).** Built deterministically by `scripts/build_demo_page.py` into `docs/demo/` with pre-rendered worked examples, 3D PCA Atlas, and an in-browser Pyodide WebAssembly runtime (`docs/demo/isomorph_engine.zip`).
- **Full stack with Docker, PostgreSQL and Next.js.** For multi-user deployment. Never run by the author. See [docs/deployment.md](docs/deployment.md).

## Status
Verified in this environment: the zero-dependency app, engine, CLI, stdio MCP server, Jacobi 3D PCA Atlas, What-If simulation API, 111-system curated knowledge base, all 7 fitted simulation model families (`662 passed, 3 skipped` in pytest), 27 JS unit tests and 80 WCAG AA contrast pairs (`ui_helpers.test.mjs`), 25 benchmark regression gates (`bench_all.py --check`), deterministic GitHub Pages Pyodide bundle build (`build_demo_page.py --check`), and headless Chrome UI smoke suite (`ui_smoke.mjs` with updated screenshots in `docs/images/`). Not verified: running against live external OpenAI/Gemini/Anthropic API keys, the optional FastAPI/SQLAlchemy/Docker stack, `install.sh`, Kiro desktop IDE binary hook execution, and independent citation auditing across the 111 seed entries. Full account: [docs/verification-status.md](docs/verification-status.md).

## Contributing
See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [CHANGELOG.md](CHANGELOG.md).

## License
MIT, see [LICENSE](LICENSE).
