# ISOMORPH

ISOMORPH turns a plain-language problem into a structural description, searches a curated knowledge base for systems in other domains with a similar structure, maps mechanisms across and writes testable hypotheses. Everything it produces is a hypothesis from structural analogy, and every claim carries a provenance label: `source`, `computation`, `user` or `ai_hypothesis`. Perception is keyword and sentence-pattern based, so unusual wording can be missed; check the extracted structure.

```bash
git clone https://github.com/kunalmalvi/isomorph.git && cd isomorph
python3 ./isomorph examples          # list the four worked examples
python3 ./isomorph analyze "Our checkout page slows down at peak because requests queue behind a single database connection pool. Retries lengthen the queue. The goal is to keep response time low."
```
Then `python3 ./isomorph serve` opens the app at http://localhost:8765. Python 3.9+ only, no install, no network, no API key.

Real output (head of the report, copied from the run; the top matches are all `weak`, which is what the tool says about this problem):
```
## Summary
Detected domain: computer_science, confidence 0.81
Top matches:
1. Little's law for a transit station (transportation): score 37.3087, match strength weak
2. Saddle-node bifurcation with hysteresis (mathematics): score 31.1154, match strength weak
3. Harvested fishery with surplus production (ecology): score 29.9195, match strength weak
Match strength labels are computation heuristics with thresholds fitted to small development samples and not independently validated. On all of these samples no `moderate` top match was correct and the only correct matches were `weak`. The frozen validation probe has 0 of 3 `moderate` top matches correct and 2 of 19 `weak`, with 0 `strong` (precision per label: `python3 scripts/evaluate_strength.py`, [benchmark notes](docs/benchmark-notes.md)).
These results are hypotheses from structural analogy, not findings. Nothing here is proven.
```

## How much to trust it
All label sets are written by the author, who also wrote the matcher. None has an independent review. Details: [docs/trust.md](docs/trust.md). Reproduce everything with `python3 scripts/bench_all.py`.

| Metric | Value | n | Labels by | Independent review | Reproduce |
|---|---|---|---|---|---|
| Held-out retrieval MRR (strong analogs) | 0.975 (hit@1 0.95) | 20 queries | author | none | `python3 scripts/evaluate_heldout.py` |
| Everyday-problem match probe | hit@1 0.083, hit@3 0.25, MRR 0.20; 0 of 24 return no match (was 5, MRR 0.19) | 24 problems | author | none | `python3 scripts/evaluate_match_probe_dev.py` |
| Held-out perception role accuracy | 0.55 (detection recall 0.97) | 25 problems, 104 entities | author | none | `python3 scripts/evaluate_perception.py` |
| Role dev set role accuracy | 0.55 (was 0.40, and 0.33 before that) | 49 problems, 336 roles | author | none | `python3 scripts/evaluate_perception_dev.py` |
| Entity dev set strict recall | 0.78 | 42 problems, 276 entities | author | none | `python3 scripts/evaluate_perception_dev.py` |
| Tuning pairs MRR | 0.9286 | 7 pairs | author | none | `python3 scripts/evaluate_benchmarks.py` |
| Validation probe (frozen, report only, no rule chosen from it; its aggregate was visible during development) | hit@1 0.087, hit@3 0.304, MRR 0.22; 1 of 23 returns no match | 23 everyday problems | an AI of the same family as the tuner | none | `python3 scripts/evaluate_validation.py` |

Limits that matter most: the held-out numbers are not independent, and the held-out perception aggregates were used as a go/no-go gate while choosing role rules, so they are no longer a clean estimate. Everyday prose still matches weakly: every probe now returns candidates, but the labelled analog is in the top 3 for only 6 of 24. The validation probe has wide uncertainty (23 problems, so one problem is 4 percentage points of hit@1) and its author is the same AI family as the tuner. Match strength labels (`weak`, `moderate`, `strong`) are computation heuristics with weakly validated thresholds: on the tuning pairs `strong` was also given to 4 of the 14 wrong candidates, and no probe or validation top match read `strong`. The roller demo's best match (37.7) reads `weak` with 1 of 6 relationships preserved. Before and after numbers for this follow-up are in [docs/verification-status.md](docs/verification-status.md#final-benchmark-summary-impact-follow-up-validation-everyday-prose-strength-labels). Full list: [docs/limits.md](docs/limits.md).

No `LICENSE` file exists yet; choosing one is the repository owner's decision. The CI workflow (`.github/workflows/ci.yml`) has never run on GitHub.

Links: [limits](docs/limits.md), [trust](docs/trust.md), [learning loop](docs/learning.md), [AI providers](docs/providers.md), [full stack](docs/full-stack.md), [contributing](CONTRIBUTING.md), [status](#status), [benchmark notes](docs/benchmark-notes.md).

> **Read the status section first.** The zero-dependency app (stdlib HTTP server, SQLite, bundled web UI, CLI) is tested by running it. The bundled UI was checked in headless Chromium by `scripts/ui_smoke.mjs` in an earlier phase (every page, the roller demo through the UI, no console errors or CSP violations, bar widths proportional to values). The match strength badge added since then has not been seen in a browser: this sandbox has no Chromium or `playwright-core`, `ui_smoke.mjs` was not run, and the screenshots in `docs/images` were not regenerated. Only the Node unit tests (`ui_helpers.test.mjs`) ran. The older FastAPI, Next.js and Postgres stack is optional and still UNVERIFIED ([docs/full-stack.md](docs/full-stack.md)). See [What is complete, incomplete and unverified](#status).

Default mode is deterministic and offline. Remote AI providers are optional and only used for the perception stage ([docs/providers.md](docs/providers.md)).

## Setup details
The app opens in your browser at http://localhost:8765. It needs no install, no Docker, no Node and no Postgres. Data is kept in `~/.isomorph` (set `ISOMORPH_HOME` to move it). On a fresh start, click one of the four worked examples on the home page to see a full run in seconds, or run `python3 ./isomorph analyze --example roller_strip_demo`.

Run it from a checkout. A plain `pip install .` (wheel) ships the code but not the `data/` knowledge files, so `serve` and `doctor` report an error; use `pip install -e .` (what `./install.sh` does) or set `ISOMORPH_DATA_DIR`. `restore` and `reset` refuse to run while a server uses the same data directory; stop the server first. Without a token the server only answers requests addressed to localhost and rejects cross-origin and non-JSON writes.

Optional: `./install.sh` creates `.venv` and installs an `isomorph` command (`.venv/bin/isomorph serve`). `make run`, `make test`, `make doctor` and `make backup` are shortcuts. `python3 ./isomorph doctor` checks your setup, `backup` and `restore` manage the database, and `analyze "your problem text"` prints a report without the UI.

## Screenshots
Desktop screenshots of the bundled UI (not regenerated since the strength badge was added), taken by `scripts/ui_smoke.mjs` (with `DOCS_DIR=docs/images`) on the four worked examples. The visual language is described in [docs/design-system.md](docs/design-system.md).

| Home: latest finding as an isomorphism view, totals from `/api/v1/overview` | Matches: problem structure, analog structure and the recorded element pairs |
|---|---|
| ![Home page](docs/images/ui-home.jpg) | ![Matches tab](docs/images/ui-run-matches.jpg) |
| **Validation: fitted flow model, network drawn with label collision avoidance** | **Knowledge library: one fingerprint glyph per system** |
| ![Validation tab](docs/images/ui-run-validation.jpg) | ![Knowledge library](docs/images/ui-knowledge.jpg) |

## More
- Long limits list: [docs/limits.md](docs/limits.md)
- Self-improving loop (CLI and API): [docs/learning.md](docs/learning.md)
- AI provider configuration and optional AI-assisted perception (NOT MEASURED): [docs/providers.md](docs/providers.md)
- Full stack with Docker or without (UNVERIFIED): [docs/full-stack.md](docs/full-stack.md)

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
python3 scripts/run_demo.py          # the flagship roller scenario, end to end, prints results
cd backend && python3 -m pytest tests -q -rs
```

## Tests
| Suite | Command | Status |
|---|---|---|
| Everything runnable (engine, SQLite app, HTTP server, CLI, UI assets) | `cd backend && python3 -m pytest tests -q -rs` | 595 passed, 3 skipped (FastAPI and SQLAlchemy missing) |
| Bundled UI in a real browser | start `python3 ./isomorph serve --no-browser`, then `node scripts/ui_smoke.mjs` (needs `playwright-core` and a Chromium; see the script header) | Passed in an earlier phase. Not run since the strength badge was added (no Chromium here) |
| UI helper functions | `node backend/tests/platform/ui_helpers.test.mjs` (also run by pytest) | Passing |
| Backend API with FastAPI | same command, after installing `requirements-dev.txt` | Skipped in the sandbox, never run. The `strength` fields added to the match routes are unexecuted |
| Frontend unit (vitest) | `cd frontend && npm test` | Written, never run |
| Frontend type check and lint | `npm run typecheck`, `npm run lint` | Never run |
| End to end (Playwright) | start the stack, then `cd frontend && npx playwright install chromium && npm run test:e2e` | Written, never run |

E2E specs register a fresh user per test, so they can run against an empty database. Override `E2E_BASE_URL` if the frontend is not on port 3000.

## Flagship demo
The demo scenario reduces copper or silver strip thickness with rolls. Walkthrough: [docs/demo-script.md](docs/demo-script.md). Sample report: [docs/sample-discovery-report.md](docs/sample-discovery-report.md). The demo material model is a clearly labelled demo only scenario with labelled but unverified parameters (see docs/verification-status.md, Phase 7). It omits roll flattening, tension, temperature, roll deflection and edge effects, and was not compared with measured mill data.

## Deploy
See [docs/deployment.md](docs/deployment.md) for configuration, security notes and a pre-flight checklist.

<a id="status"></a>
## What is complete, incomplete and unverified
**Complete and tested (stdlib, runs in the sandbox)**
- Structural engine: schemas, perception heuristics, graph engine, fingerprints, multi-stage matching with configurable weights, mapping, transformation with hard constraint checks, hypotheses, seeded validation, learning memory, benchmarks.
- Seed knowledge with sources and a validator script.
- Security helpers, rate limiter, upload validator, AI provider abstraction (mocked transport), nine stage orchestrator with edit and rerun, job runner, report builder.
- Migration versus design document check (all documented tables and columns).

**Written to specification, never executed (UNVERIFIED)**
- `backend/api`, `backend/database`, `backend/migrations`: need FastAPI, SQLAlchemy and PostgreSQL to run. The 13 API tests exist and are skipped here.
- Frontend: all 11 sections, command palette, API client, SSE client, vitest and Playwright specs. `npm install` was blocked, so nothing was built, type checked against real React and Next types, linted or rendered. A partial TypeScript pass without the React and Next type packages showed only errors caused by those missing packages. Phase 2 backend result: 169 passed, 2 skipped. Pure logic modules (universe layout, formatting, CSV, SSE parsing, graph layout, comparison limit) were executed under Node and behaved as expected.
- `docker-compose.yml`, `frontend/Dockerfile`, `backend/Dockerfile`: never built.

**Known gaps (by design in this version)**
- In the FastAPI stack, PDF and image uploads are validated but not interpreted. The zero-dependency app reads text PDFs (best effort) and reports scans and images as not interpreted (no OCR).
- The 3D Discovery Universe view (Next.js frontend) is a dependency free SVG projection and is UNVERIFIED (never rendered). Its layout math ran under Node.
- Hypothesis decisions and notes are saved server side through phase 2 endpoints (UNVERIFIED, API not runnable here), with browser storage as fallback.
- Saved default weights are used by the Advanced form and are not applied by the server on its own.
- In the Next.js frontend the auth token is kept in `localStorage`, so an XSS bug would expose it; cookie based sessions are not done. The bundled UI keeps it in `sessionStorage` and is served with a strict Content-Security-Policy (`default-src 'self'`, no inline styles or scripts).
- The job runner is in process. Startup recovery marks interrupted runs failed (single process assumed, also for the JSON annotation store). The rate limiter is in memory.
- Seed data is served from `data/` JSON. An idempotent seeding function exists but is not run automatically and is UNVERIFIED against a database.
- No `package-lock.json` (npm install blocked here).
- Seed knowledge is a curated starting set, not a complete reference. Domain distance and scores are heuristics.

More detail: [docs/verification-status.md](docs/verification-status.md).
