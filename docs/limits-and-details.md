# Details, limits and status

Moved out of the README to keep it short. Nothing here was changed in the move except heading levels; see also [verification-status.md](verification-status.md) and [benchmark-notes.md](benchmark-notes.md).

## Honest limits
- Perception is keyword and sentence-pattern based. Unusual wording can be missed, so check the extracted structure in the Progress tab and edit it. The Progress tab also lists every phrase perception dropped or merged (for example a participle like "rated", or "the works" as a short mention of "the treatment works") with the rule and the reason.
- The problem's domain is detected from vocabulary (TF-IDF against word profiles built from the knowledge base). It is reported with a confidence and a runner-up; when the margin is small the app says "low confidence, also plausible: ...". The 12 domains are the knowledge base's filing scheme and have no category for, say, water infrastructure. Set `query_domain` in the run config to override it.
- Uploads: .txt, .md, .csv and text PDFs (best effort, stdlib extractor tested only on generated PDFs) are read. JSON, scanned or encrypted PDFs and images are stored but reported as not interpreted. Remote vision is UNVERIFIED.
- Perception of unfamiliar words is better but weak: on a 25 problem held-out set written by the author, detection recall is 0.97, role accuracy 0.52 (0.12 before phase 5, 0.40 before phase 14, 0.51 before phase 15) and about 1 in 6 assigned roles is wrong (precision when assigned 0.844; it fell from 0.857 to 0.841 in phase 14). Phase 14 rules were tuned on a separate 42 problem development set and phase 15 role vocabulary on a 45 problem role-labelled development set (`perception-roles-dev-labelling.md`), both author-written; the phase 15 gain there (role accuracy 0.33 to 0.63) is in-sample, the held-out gain is 0.009. See `benchmark-notes.md`.
- Benchmarks: the 7 pair tuning set was seen during matcher development. A separate 20 query held-out set exists with graded labels, a labelling guide and a review template (`labelling-guide.md`, `label-review-template.md`). All labels are author-written and no independent review has happened, and the author also wrote the matcher, so the held-out set is not independent. Run `python3 scripts/evaluate_heldout.py`. Citations in the knowledge base are unverified. See `benchmark-notes.md`.
- The roller demo scores about 37.7 out of 100 against its best analog in `scripts/run_demo.py` (VAV zone control, with 36.8 second) and 34.8 in the app (Passive solar gain, from text alone), which are weak matches. Its parameters are labelled records in `data/demo/roller_problem.json`, recalled and unverified (no source was checked, silver is a low confidence estimate). Results of its strip rolling model are conceptual, not verified or certified engineering analysis.
- Simulation is problem specific. A hypothesis is simulated only with a model that fits the parameters supplied for that problem (`backend/experiments/models.py`). Five families exist: flat strip cold rolling (gauge feedback, entry-gauge feedforward, two passes), Newton cooling of one lumped object (`add_dissipation_path`: the present heat loss versus an added loss path), capacitated network flow (`distribute_load`: a proposed redundant path in a user network table), a buffer store (`add_buffer`) and feedback control of a lag plus dead time plant (`close_feedback_loop`: open loop vs SIMC-tuned PI; `add_sensing`: open loop vs disturbance feedforward). Nothing is defaulted: a missing parameter leaves the hypothesis untested and the result names it. A `supported` result must hold in 90 percent of paired samples over the stated parameter ranges. Parameters are entered in the browser (New discovery, or a run's Parameters tab, where "Add these parameters" prefills what a no-fit hypothesis needs), or sent with `POST /api/v1/discoveries` / `PUT /api/v1/discoveries/{id}/parameters`. Worked examples for each model are in `data/demo` (water network, milk buffer, office heating, coffee cooling); their values are illustrative user inputs, not measurements. `python3 scripts/run_examples.py` runs them all; results in `worked-examples-report.md`.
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
- **Limits.** The gate guards only the metrics in the frozen sets. It cannot detect harm outside them, is not sensitive to priors, and does not notice words absent from those sets. On the current data nothing is learned, perception role accuracy stays at the deterministic value (0.519 since phase 15), and no accuracy improvement from learning is claimed. Both the lexicon overlay and conditional priors (matched on `query_domain`) apply in the orchestrator and the `investigate` pipeline; remote AI perception ignores the overlay. The Learning page renders in headless Chromium (smoke script); its cycle and rollback buttons were not clicked in a browser.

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
  It prints the deterministic baseline next to the AI numbers on the same held-out problems and writes a results file under `data/benchmark_problems/ai_perception_results/` (provider, model, date, token usage, per problem outputs). Without a provider it refuses and prints no numbers. `--plumbing-test` runs a fake provider to test the harness and labels its output as NOT AI performance. Details: `benchmark-notes.md`.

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

More detail: [docs/verification-status.md](verification-status.md).

