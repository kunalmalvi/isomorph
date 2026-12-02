# ISOMORPH

ISOMORPH is a cross-domain structural reasoning platform. You describe a problem in plain language. The platform extracts its structure (components, relations, feedback, constraints), searches a curated knowledge base for systems in other domains with a similar structure, maps mechanisms across, derives candidate transformations and writes testable hypotheses. Hypotheses are simulated only when a model fitted to the problem's own parameters exists; otherwise the app says which model and parameters would be needed.

Everything it produces is a hypothesis from structural analogy. Nothing is proven, and simulation outcomes are not real world evidence. Every claim carries a provenance label: `source`, `computation`, `user` or `ai_hypothesis`.

Default mode is deterministic and offline. No API key and no network are needed. Remote AI providers are optional and only used for the perception stage.

## Quick start (Python only)
```bash
git clone https://github.com/kunalmalvi/isomorph.git
cd isomorph
python3 ./isomorph doctor       # checks the setup
python3 ./isomorph serve        # http://localhost:8765
```
The app opens in your browser at http://localhost:8765. It needs no install, no Docker, no Node and no Postgres, and no network or API key. Python 3.9 or newer is required. Data is kept in `~/.isomorph` (set `ISOMORPH_HOME` to move it; if that directory is read-only, run for example `ISOMORPH_HOME=/tmp/isomorph python3 ./isomorph serve`). On a fresh start, click one of the four worked examples on the home page to see a full run in seconds.

Run it from a checkout. A plain `pip install .` (wheel) ships the code but not the `data/` knowledge files, so `serve` and `doctor` report an error; use `pip install -e .` (what `./install.sh` does) or set `ISOMORPH_DATA_DIR`. `restore` and `reset` refuse to run while a server uses the same data directory; stop the server first. Without a token the server only answers requests addressed to localhost and rejects cross-origin and non-JSON writes.

Optional: `./install.sh` creates `.venv` and installs an `isomorph` command (`.venv/bin/isomorph serve`). `make run`, `make test`, `make doctor` and `make backup` are shortcuts. `backup` and `restore` manage the database, and `analyze "your problem text"` prints a report without the UI.

## Screenshots
Desktop screenshots of the bundled UI, taken by `scripts/ui_smoke.mjs` (with `DOCS_DIR=docs/images`) on the four worked examples. The visual language is described in [docs/design-system.md](docs/design-system.md).

| Home: latest finding as an isomorphism view, totals from `/api/v1/overview` | Matches: problem structure, analog structure and the recorded element pairs |
|---|---|
| ![Home page](docs/images/ui-home.jpg) | ![Matches tab](docs/images/ui-run-matches.jpg) |
| **Validation: fitted flow model, network drawn with label collision avoidance** | **Knowledge library: one fingerprint glyph per system** |
| ![Validation tab](docs/images/ui-run-validation.jpg) | ![Knowledge library](docs/images/ui-knowledge.jpg) |

## What is implemented and what is not
- **Implemented and run:** the whole zero-dependency app (stdlib HTTP server, SQLite, bundled UI, CLI), the structural engine, the 111 system knowledge base and the four simulation model families. `cd backend && python3 -m pytest tests -q -rs` gives 545 passed, 2 skipped. The bundled UI was checked in headless Chromium by `scripts/ui_smoke.mjs` (see `docs/verification-status.md`).
- **Heuristic:** perception is keyword and pattern based (role accuracy 0.51 on an author-written held-out set), and match scores are heuristics. Several worked-example matches are weak and the app says so.
- **Not independent or not verified:** all benchmark labels are author-written, citations in the knowledge base are unverified, and simulation results are not real world evidence. The FastAPI, Next.js, Postgres and Docker stack has never been run in the environment where this code was written, and the frontend build, lint, vitest and Playwright suites have never been run. `install.sh` was checked with `bash -n` and by reading it, and was not executed. Everything is a hypothesis from structural analogy, not a proven result.

## Honest limits
- Perception is keyword and sentence-pattern based. Unusual wording can be missed, so check the extracted structure in the Progress tab and edit it. The Progress tab also lists every phrase perception dropped or merged (for example a participle like "rated", or "the works" as a short mention of "the treatment works") with the rule and the reason.
- The problem's domain is detected from vocabulary (TF-IDF against word profiles built from the knowledge base). It is reported with a confidence and a runner-up; when the margin is small the app says "low confidence, also plausible: ...". The 12 domains are the knowledge base's filing scheme and have no category for, say, water infrastructure. Set `query_domain` in the run config to override it.
- Uploads: .txt, .md, .csv and text PDFs (best effort, stdlib extractor tested only on generated PDFs) are read. JSON, scanned or encrypted PDFs and images are stored but reported as not interpreted. Remote vision is UNVERIFIED.
- Perception of unfamiliar words is better but weak: on a 25 problem held-out set written by the author, detection recall is 0.96, role accuracy 0.51 (0.12 before phase 5, 0.40 before phase 14) and about 1 in 6 assigned roles is wrong (precision when assigned fell from 0.857 to 0.841 in phase 14). Phase 14 rules were tuned on a separate 42 problem development set, also author-written. See `docs/benchmark-notes.md`.
- Benchmarks: the 7 pair tuning set was seen during matcher development. A separate 20 query held-out set exists with graded labels, a labelling guide and a review template (`docs/labelling-guide.md`, `docs/label-review-template.md`). All labels are author-written and no independent review has happened, and the author also wrote the matcher, so the held-out set is not independent. Run `python3 scripts/evaluate_heldout.py`. Citations in the knowledge base are unverified. See `docs/benchmark-notes.md`.
- The roller demo scores about 37.7 out of 100 against its best analog in `scripts/run_demo.py` (VAV zone control, with 36.8 second) and 34.8 in the app (Passive solar gain, from text alone), which are weak matches. Its parameters are labelled records in `data/demo/roller_problem.json`, recalled and unverified (no source was checked, silver is a low confidence estimate). Results of its strip rolling model are conceptual, not verified or certified engineering analysis.
- Simulation is problem specific. A hypothesis is simulated only with a model that fits the parameters supplied for that problem (`backend/experiments/models.py`). Four families exist: flat strip cold rolling (gauge feedback, entry-gauge feedforward, two passes), capacitated network flow (`distribute_load`: a proposed redundant path in a user network table), a buffer store (`add_buffer`) and feedback control of a lag plus dead time plant (`close_feedback_loop`: open loop vs SIMC-tuned PI; `add_sensing`: open loop vs disturbance feedforward). Nothing is defaulted: a missing parameter leaves the hypothesis untested and the result names it. A `supported` result must hold in 90 percent of paired samples over the stated parameter ranges. Parameters are entered in the browser (New discovery, or a run's Parameters tab, where "Add these parameters" prefills what a no-fit hypothesis needs), or sent with `POST /api/v1/discoveries` / `PUT /api/v1/discoveries/{id}/parameters`. Worked examples for each model are in `data/demo` (water network, milk buffer, office heating); their values are illustrative user inputs, not measurements. `python3 scripts/run_examples.py` runs them all; results in `docs/worked-examples-report.md`.
- The home page features the newest finished investigation only when its top match maps a meaningful part of the problem (at least 2 element pairs, 30 percent of elements and one preserved relationship). Otherwise it shows the most recent meaningful one and says which newer investigation was weak and why, or marks the finding as a weak match.
- The mapper rejects element pairs whose relationships disagree in direction or sign and lists them in the Matches tab. A match can still rank first with nothing mapped; it is flagged `no_anchored_mapping`.
- Runs execute in the server process (thread pool). A restart marks interrupted runs failed and you can resume them.
- Single user, local mode. Binding a non-local address requires `ISOMORPH_TOKEN`; put a TLS proxy in front if you expose it.

## Self-improving loop
ISOMORPH can learn from your corrections without changing its frozen benchmark data. Learning is limited to two things: a lexicon overlay (word to role, used by perception) and conditional priors (small bounded score adjustments tied to recorded conditions and a minimum count). It does not retrain the matcher, and no AI call is involved.

- **Evidence** is an append-only log: role corrections, accept/reject decisions on hypotheses (with query domain and concept type), experiment outcomes and mapping edits. Each item records who supplied it. Simulation results are never stored as real world evidence.
- **Proposals** use only that log. A word enters the lexicon only after at least 2 corrections from distinct runs with at least 80 percent agreement. Conflicting corrections are not learned. Words that occur in the held-out benchmark files are quarantined. A prior needs at least 3 matching records and stays within plus or minus 0.1.
- **Versions and gate.** Each candidate becomes a numbered version. The gate re-runs the perception, held-out retrieval and tuning metrics and rejects any candidate that lowers one. The before/after table is stored with the version and in `audit.jsonl`. Versions live under `<ISOMORPH_HOME>/learning`.
- **Rollback** makes the parent (or a chosen) version active again and is audited.
- **Limits.** The gate guards only the metrics in the frozen sets. It cannot detect harm outside them, is not sensitive to priors, and does not notice words absent from those sets. On the current data nothing is learned, perception role accuracy stays at the deterministic value (0.510 since phase 14), and no accuracy improvement from learning is claimed. The orchestrator applies only the lexicon overlay, and remote AI perception ignores it. The Learning page renders in headless Chromium (smoke script); its cycle and rollback buttons were not clicked in a browser.

CLI:
```
python3 ./isomorph learn status
python3 ./isomorph learn correct --term zorblat --role buffer --run <discovery id>
python3 ./isomorph learn cycle
python3 ./isomorph learn history
python3 ./isomorph learn rollback [--to v1]
```
API (all under `/api/v1`): `GET /learning`, `POST /learning/corrections` with `{run_id?, term, role}`, `POST /learning/cycle`, `GET /learning/versions`, `POST /learning/rollback` with `{to?}`. Invalid input returns 422.

Sensitivity analysis can also take an optional, user supplied correlation between two sampled parameters (`correlations` in `experiments.sensitivity.monte_carlo`, or `ParameterRecord.correlations`). It is never defaulted.

## Repository layout
| Path | Contents |
|---|---|
| `backend/intelligence`, `backend/experiments`, `backend/knowledge_base` | Pure standard library engine, seeded experiments, knowledge loader |
| `backend/isomorph_app` | Zero-dependency server, CLI and bundled web UI (`static/`) |
| `backend/api`, `backend/services`, `backend/database`, `backend/migrations` | FastAPI app, orchestrator and job runner, SQLAlchemy models, Alembic |
| `backend/ai_providers` | Local deterministic provider plus OpenAI, Gemini and Anthropic adapters |
| `frontend/` | Optional Next.js App Router, TypeScript strict, Tailwind |
| `data/` | Seed domains, systems, mechanisms, benchmark problems, demo input and output |
| `docs/` | Architecture, API contracts, schemas, database design, deployment, demo script, verification status |
| `.kiro/` | Specs, steering and hooks used to build the project |

## Developer quick start: engine scripts and tests
```bash
python3 scripts/validate_seed_data.py
python3 scripts/run_demo.py          # the strip rolling scenario, end to end, prints results
cd backend && python3 -m pytest tests -q -rs
```

## Optional advanced path: full stack with Docker (UNVERIFIED)
For a multi-user deployment with PostgreSQL. Most people want the quick start above. A single-container variant with SQLite is `docker compose -f docker-compose.simple.yml up --build` (also UNVERIFIED as an image build; its start command was run outside Docker from a clean `git archive` copy with the same environment variables: it refuses to bind `0.0.0.0` without `ISOMORPH_TOKEN`, and with a token `/api/v1/health` and `/` answer 200).

```bash
cp .env.example .env                 # set POSTGRES_PASSWORD and ISOMORPH_SECRET_KEY
docker compose up --build
```
Open http://localhost:3000, register an account, and start with New Discovery. API docs are at http://localhost:8000/api/v1/docs. The backend container runs `alembic upgrade head` before starting. `NEXT_PUBLIC_API_URL` is baked into the frontend image at build time and must be reachable from your browser.

## Optional advanced path: full stack without Docker (UNVERIFIED)
Backend (Python 3.12 recommended, PostgreSQL 16 with pgvector recommended):
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://isomorph:change-me@localhost:5432/isomorph
export ISOMORPH_DATA_DIR=$PWD/data
cd backend
alembic upgrade head                 # set USE_PGVECTOR=false if the extension is not installed
uvicorn api.main:create_app --factory --reload
```
Frontend (Node 20 or newer):
```bash
cd frontend
npm install
npm run dev       # http://localhost:3000, expects the API at http://localhost:8000/api/v1
```
Set `NEXT_PUBLIC_API_URL` to point the frontend at a different API. Set `CORS_ORIGINS` on the backend to the frontend origin.

## AI provider configuration
Set these on the backend (see `.env.example`).
| Variable | Meaning |
|---|---|
| `AI_PROVIDER` | `local` (default), `openai`, `gemini` or `anthropic` |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | Key for the chosen provider. Keys are read from the environment only and never returned by the API |

Behavior to know about:
- Only the perception stage (turning text into a structural draft) can use a remote provider. All other stages are deterministic engine code.
- Output from a remote provider is labelled `ai_hypothesis` and is validated against a schema. Invalid output fails the stage. It is never replaced with invented data.
- Selecting a remote provider without a key fails the run with a visible error. There is no silent fallback to local.
- The adapters follow the public API shapes and were tested only against a mocked transport. They have never called a real endpoint.
- Settings shows which providers are configured (never the key values).

### Optional AI-assisted perception (off by default, NOT MEASURED)
Rule based perception stays the default. An opt-in mode asks a provider to propose entities, roles, relations and constraints and merges them in, validated and marked `ai_hypothesis` with low or medium confidence. Nothing from it becomes a fact, and it never overwrites a role the rules assigned.
- Enable per run: `python3 ./isomorph analyze --file problem.txt --ai-perception [--provider openai|gemini|anthropic]`, or run config `{"ai_perception": true}`. Enable by default for every run: `AI_PERCEPTION=true`. Both need `AI_PROVIDER` (or `--provider`) and the matching key. With the local provider or a missing key the perception stage fails with a visible error. There is no fallback.
- The problem text and uploaded document text are treated as untrusted data: they are sent as a JSON string value, never as instructions, and the reply must pass a strict schema and quote checks or the whole answer is rejected. This lowers prompt injection risk and does not remove it. Constraint text is taken from the quoted evidence only, labels must match whole words, AI mode rejects text over 20,000 characters (uploads allow 5 MB; shorten the text or use `ai_perception: false`), and `ai_perception: true` with structured `problem` input is rejected. Anyone who can set run config can enable AI perception and spend the provider key (bounded by the rate limit).
- **No claim is made that this mode is better.** It has not been run against any real provider. The sandbox that built it had no network and no key. Measure it yourself:
  ```
  export AI_PROVIDER=openai OPENAI_API_KEY=...      # or gemini / anthropic
  python3 ./isomorph eval-perception                # about 25 provider calls
  ```
  It prints the deterministic baseline next to the AI numbers on the same held-out problems and writes a results file under `data/benchmark_problems/ai_perception_results/` (provider, model, date, token usage, per problem outputs). Without a provider it refuses and prints no numbers. `--plumbing-test` runs a fake provider to test the harness and labels its output as NOT AI performance. Details: `docs/benchmark-notes.md`.

## Tests
| Suite | Command | Status |
|---|---|---|
| Everything runnable (engine, SQLite app, HTTP server, CLI, UI assets) | `cd backend && python3 -m pytest tests -q -rs` | 545 passed, 2 skipped (FastAPI, SQLAlchemy and related packages not installed) |
| Bundled UI in a real browser | start `python3 ./isomorph serve --no-browser`, then `node scripts/ui_smoke.mjs` (needs `playwright-core` and a Chromium; see the script header) | Passing in headless Chromium, screenshots in `$OUT` |
| UI helper functions | `node backend/tests/platform/ui_helpers.test.mjs` (also run by pytest) | Passing |
| Backend API with FastAPI | same command, after installing `requirements-dev.txt` | Skipped without those packages, never run by the author |
| Frontend unit (vitest) | `cd frontend && npm test` | Written, never run |
| Frontend type check and lint | `npm run typecheck`, `npm run lint` | Never run |
| End to end (Playwright) | start the stack, then `cd frontend && npx playwright install chromium && npm run test:e2e` | Written, never run |

E2E specs register a fresh user per test, so they can run against an empty database. Override `E2E_BASE_URL` if the frontend is not on port 3000.

### Running the 2 skipped tests
The two skipped tests are `backend/tests/platform/test_api.py` (needs `fastapi`, `sqlalchemy`, `pydantic` and `httpx`) and the Alembic migration check in `backend/tests/platform/test_migration_schema.py` (needs `sqlalchemy` and `alembic`). Install the development requirements and run the suite again:
```bash
pip install -r backend/requirements-dev.txt
cd backend && python3 -m pytest tests -q -rs
```
These tests have never been run by the author, so a failure there is possible and worth reporting as an issue.

## Quick demo
1. Start the app (`python3 ./isomorph serve`) and open http://localhost:8765.
2. On the home page click a worked example (start with office heating or milk buffer; water network and strip rolling are also there). The run finishes in seconds.
3. Look at: **Matches** (problem structure next to the analog from another domain, with the mapped element pairs and rejected pairs), **Hypotheses** (each with a provenance label), **Validation** (a simulation result only where a fitted model exists, otherwise "untested" and the parameters still needed), and **Progress** (what perception extracted and dropped).
4. No browser: `python3 ./isomorph analyze "your problem text"` prints a report, and `python3 scripts/run_examples.py` runs the four examples offline (`python3 scripts/run_demo.py` runs the strip rolling scenario alone).

## Worked examples
Four examples ship with the app, from everyday to specialist:
- **Office heating** ("keep an office zone near its temperature setpoint"): a thermostat problem. The tool finds feedback systems in other domains, such as an electronic amplifier, and tests two ideas (add feedback, add a disturbance sensor) in a fitted control model.
- **Milk buffer** ("smooth daily milk deliveries to a dairy plant"): a storage tank problem. Tests whether extra buffer capacity reduces overflow and shortfall.
- **Water network** (a pipe network with a limited route): tests whether a redundant path helps.
- **Strip rolling** (reducing copper or silver strip thickness with rolls): the most specialist example, used as the engine's end to end scenario.

Run all four offline with `python3 scripts/run_examples.py`; results are in [docs/worked-examples-report.md](docs/worked-examples-report.md). Walkthrough of the app: [docs/demo-script.md](docs/demo-script.md). Sample report (strip rolling): [docs/sample-discovery-report.md](docs/sample-discovery-report.md). The parameter values of the office, milk and water examples are illustrative inputs, not measurements. The strip rolling parameters are labelled, recalled and unverified (see docs/verification-status.md, Phase 7); that model omits roll flattening, tension, temperature, roll deflection and edge effects and was not compared with measured mill data.

## Deploy
See [docs/deployment.md](docs/deployment.md) for configuration, security notes and a pre-flight checklist.

## What is complete, incomplete and unverified
**Complete and tested (stdlib)**
- Structural engine: schemas, perception heuristics, graph engine, fingerprints, multi-stage matching with configurable weights, mapping, transformation with hard constraint checks, hypotheses, seeded validation, learning memory, benchmarks.
- Seed knowledge with sources and a validator script.
- Security helpers, rate limiter, upload validator, AI provider abstraction (mocked transport), nine stage orchestrator with edit and rerun, job runner, report builder.
- Migration versus design document check (all documented tables and columns).

**Written to specification, never executed by the author (UNVERIFIED)**
- `backend/api`, `backend/database`, `backend/migrations`: need FastAPI, SQLAlchemy and PostgreSQL to run. The 13 API tests exist and are skipped without FastAPI and SQLAlchemy.
- Frontend: all 11 sections, command palette, API client, SSE client, vitest and Playwright specs. `npm install` was never completed in the authoring environment, so nothing was built, type checked against real React and Next types, linted or rendered. A partial TypeScript pass without the React and Next type packages showed only errors caused by those missing packages. Pure logic modules (universe layout, formatting, CSV, SSE parsing, graph layout, comparison limit) were executed under Node and behaved as expected.
- `docker-compose.yml`, `frontend/Dockerfile`, `backend/Dockerfile`: never built.

**Known gaps (by design in this version)**
- In the FastAPI stack, PDF and image uploads are validated but not interpreted. The zero-dependency app reads text PDFs (best effort) and reports scans and images as not interpreted (no OCR).
- The 3D Discovery Universe view (Next.js frontend) is a dependency free SVG projection and is UNVERIFIED (never rendered). Its layout math ran under Node.
- Hypothesis decisions and notes are saved server side through phase 2 endpoints (UNVERIFIED, API stack not run), with browser storage as fallback.
- Saved default weights are used by the Advanced form and are not applied by the server on its own.
- In the Next.js frontend the auth token is kept in `localStorage`, so an XSS bug would expose it; cookie based sessions are not done. The bundled UI keeps it in `sessionStorage` and is served with a strict Content-Security-Policy (`default-src 'self'`, no inline styles or scripts).
- The job runner is in process. Startup recovery marks interrupted runs failed (single process assumed, also for the JSON annotation store). The rate limiter is in memory.
- Seed data is served from `data/` JSON. An idempotent seeding function exists but is not run automatically and is UNVERIFIED against a database.
- No `frontend/package-lock.json` is committed, so frontend installs (`npm install`, and the frontend Docker build, which falls back to `npm install`) resolve the latest versions matching the ranges in `package.json`. Commit a lock file after the first successful `npm install`.
- Seed knowledge is a curated starting set, not a complete reference. Domain distance and scores are heuristics.

More detail: [docs/verification-status.md](docs/verification-status.md).

## Development workspace
The repo contains the Kiro workspace used for this project: nine spec folders in `.kiro/specs` (requirements, design and tasks for areas such as structural DNA engine, cross-domain discovery and hypothesis validation), seven steering files in `.kiro/steering` (architecture, coding conventions, data integrity, product vision, testing requirements and others) and six hooks in `.kiro/hooks` (for example `tests-on-change` runs the test suite when backend Python files are edited). See [CONTRIBUTING.md](CONTRIBUTING.md) for the rules that apply to changes.

## Contributing, security and changelog
- [CONTRIBUTING.md](CONTRIBUTING.md): how to run the tests and the rules for changes.
- [SECURITY.md](SECURITY.md): how to report a vulnerability.
- [CHANGELOG.md](CHANGELOG.md): notable changes.
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)

## License
MIT, see [LICENSE](LICENSE).
