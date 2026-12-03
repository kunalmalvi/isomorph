# API Contracts

Base path: `/api/v1`. JSON only. Status: DESIGN, to be implemented with FastAPI. The authoring sandbox cannot install FastAPI, so the server code is UNVERIFIED there. 66 endpoints across 17 groups.

## Conventions
- Auth: `Authorization: Bearer <token>`. 401 when missing or invalid, 403 when the role is insufficient, 404 when absent.
- Pagination: `limit` (default 20, max 100) and `offset`. Responses: `{"items": [...], "total": n, "limit": n, "offset": n}`.
- Error envelope: `{"error": {"code": "validation_error", "message": "...", "details": [...]}}`.
- Status codes: 200 read, 201 create, 202 accepted async run, 204 delete, 413 too large, 422 validation.
- Every claim object includes `provenance` in source, computation, user, ai_hypothesis.
- Weights in score requests must sum to 100 (default 25, 25, 20, 15, 10, 5); otherwise 422.

## Endpoints
### /api/v1/projects
- `GET /projects`
- `POST /projects`
- `GET /projects/{id}`
- `PATCH /projects/{id}`
- `DELETE /projects/{id}`
- `GET /projects/{id}/members`
- `POST /projects/{id}/members`
- `DELETE /projects/{id}/members/{user_id}`

### /api/v1/problems
- `GET /problems`
- `POST /problems`
- `GET /problems/{id}`
- `PATCH /problems/{id}`
- `DELETE /problems/{id}`
- `POST /problems/{id}/entities`
- `POST /problems/{id}/relationships`
- `POST /problems/{id}/constraints`
- `POST /problems/{id}/variables`
- `POST /problems/{id}/assumptions`
- `POST /problems/{id}/evidence`

### /api/v1/discoveries
- `POST /discoveries` (zero-dependency server) takes exactly one of `text`, `problem` or `upload_id` (64 character sha256 of a stored upload). With `upload_id` the extracted text feeds perception (CSV files use the CSV path). 404 when the upload is unknown, 422 when it was not interpreted.
- `GET /discoveries`
- `GET /discoveries/{id}`
- `GET /discoveries/{id}/matches`
- `POST /discoveries/{id}/cancel`

### /api/v1/structural-models
- `POST /structural-models`
- `GET /structural-models/{id}`
- `GET /structural-models/{id}/graph`

### /api/v1/structural-dna
- `GET /structural-dna/{model_id}`
- `POST /structural-dna/compare`

### /api/v1/domains
- `GET /domains`
- `GET /domains/{id}`
- `GET /domains/{id}/systems`

### /api/v1/knowledge-systems
- `GET /knowledge-systems`
- `GET /knowledge-systems/{id}`
- `GET /knowledge-systems/{id}/graph`

### /api/v1/mechanisms
- `GET /mechanisms`
- `GET /mechanisms/{id}`

### /api/v1/matches
- `GET /matches`
- `GET /matches/{id}`
- `GET /matches/{id}/breakdown`

### /api/v1/mappings
- `POST /mappings`
- `GET /mappings/{id}`

### /api/v1/transformations
- `POST /transformations`
- `GET /transformations/{id}`

### /api/v1/hypotheses
- `GET /hypotheses`
- `POST /hypotheses`
- `GET /hypotheses/{id}`
- `PATCH /hypotheses/{id}`

### /api/v1/experiments
- `POST /experiments`
- `GET /experiments/{id}`
- `POST /experiments/{id}/runs`
- `GET /experiments/{id}/runs/{run_id}`

### /api/v1/validation
- `POST /validation`
- `GET /validation/{id}`
- `GET /validation?hypothesis_id=`

### /api/v1/archive
- `GET /archive`
- `POST /archive/{project_id}`
- `POST /archive/{project_id}/restore`

### /api/v1/reports
- `GET /reports`
- `POST /reports`
- `GET /reports/{id}`
- `GET /reports/{id}/export?format=md|json`

### /api/v1/settings
- `GET /settings`
- `PATCH /settings`
- `GET /settings/providers`
- `PATCH /settings/weights`

## Zero-dependency server upload endpoint
- `POST /api/v1/uploads?filename=<name>[&interpret=<provider>]` with the raw file as body, or a multipart body with one file part. Subject to `max_body_bytes`, auth and Host/Origin checks. Returns 201 with the provenance record: `sha256`, `kind`, `size`, `interpreted` (boolean), `note` (reason when not interpreted), and `extraction` (including a text preview). 422 for bad extension, bad magic bytes or invalid file, 413 for oversize.
- `interpreted` is true for txt, md, csv and PDFs where text was extracted. It is false, with a reason, for JSON (stored, not read; a JSON `upload_id` is rejected with 422), scanned, encrypted or unreadable PDFs and for images unless `interpret` names a vision-capable provider. Unsupported providers raise an error; no content is invented.
- CLI: `isomorph upload <file> [--analyze] [--title T] [--interpret PROVIDER]` stores and reads a file, and with `--analyze` starts a discovery from the extracted text.
- The FastAPI route below is separate and still uses the old interpretation. UNVERIFIED.

## Additional endpoints (implemented beyond the 66 listed)
- `GET /health` liveness.
- `POST /auth/register`, `POST /auth/login` return `{access_token, token_type, expires_in}` (both are rate limited per client address). `GET /auth/me`.
- `POST /problems/{id}/uploads` multipart. Validates size (413), extension and content signature (422). Text and CSV files return a proposed structure and store nothing.
- Stage inspection for a discovery: `GET /discoveries/{id}/stages`, `GET /discoveries/{id}/stages/{stage}`, `PUT /discoveries/{id}/stages/{stage}` (replace output, later stages become `stale`), `POST /discoveries/{id}/stages/{stage}/rerun?mode=downstream|from` (202).
- `GET /discoveries/{id}/events` Server-Sent Events. Event `progress` carries `{run_id, status, completed, total, stages:[{name,status,version,source}]}` on every change. Event `end` carries the final status.
  A connection lasts at most `SSE_MAX_SECONDS` (default 15) and polls the run about once per second. The stream starts with `retry: 2000`. When the limit is reached the server sends event `timeout` (`{reconnect: true}`) and closes. The client reconnects with the `Last-Event-ID` header, ids continue from that value, and the first event of the new connection is the current snapshot. Event `error` is sent when the run no longer exists.
  Sizing: the stream is a synchronous generator, so each open connection holds one thread of the server's request thread pool (Starlette default 40) for up to `SSE_MAX_SECONDS`. One process therefore serves roughly 40 concurrent watchers, minus threads used by ordinary requests. A shorter limit frees threads sooner but makes every watcher reconnect more often: 15 seconds means about one extra request per watcher every 15 seconds (4 per minute), each with a database read of the run. Each connection polls once per second. Raise `SSE_MAX_SECONDS` only if reconnect load matters more than thread availability. UNVERIFIED under load (no load test was run).
- Hypothesis decisions and notes, scoped to a discovery and keyed by the generated hypothesis id (for example `H1-close_feedback_loop`):
  - `GET /discoveries/{id}/annotations` returns `{items: {<hypothesis_id>: {hypothesis_id, decision, note, provenance: "user", updated_at}}}` (viewer).
  - `PUT /discoveries/{id}/annotations/{hypothesis_id}` with `{decision: none|saved|rejected|promoted, note: string up to 5000}` (editor). 404 when the id is not a hypothesis of this run, 422 on an invalid decision.
  - `DELETE /discoveries/{id}/annotations/{hypothesis_id}` returns 204 (editor).
  - Annotations never change the hypothesis text or its validation outcome. They are stored as JSON files under `ISOMORPH_STATE_DIR/annotations`, or in memory (lost on restart) when that variable is empty. There is no SQL table for them because `docs/database-design.md` has none that fits.
- Rate limit client key: the direct peer address. `X-Forwarded-For` is used only when the peer matches an entry of `TRUSTED_PROXIES` (comma separated IPs or CIDR networks). The header is read from the right, skipping trusted proxies, so values a client prepends are ignored.
- Restart recovery: at API startup every run left `queued` or `running` is set to `failed` with error `interrupted by restart`, and its running stage is failed with the same reason. Completed stage outputs are kept, so `rerun` resumes. This assumes a single API process owns the database.
- Seeding: `python -m database.seed [--dry-run]` loads `data/` into domains, sources, domain_systems, system_entities, system_relationships and mechanisms. It is idempotent and is never run at startup.
- Stage names: perception, structural_extraction, structural_dna, cross_domain_search, structural_matching, mechanism_mapping, transformation, hypothesis_generation, validation.
- Resources of another user's project answer 404. A project member with too low a role gets 403 (viewer reads, editor writes, owner manages members, archive and delete).

## Key request and response shapes
- `POST /discoveries` body: `{"problem_id": uuid, "weights": {...} | null, "threshold": float | null, "top_k": int}`. Returns 202 with a session `{id, status}`.
- `GET /matches/{id}/breakdown` returns `{"total": float, "components": {"functional": {"score": 0..1, "weight": 25, "explanation": str}, ...}, "domain_distance": float}`.
- `POST /mappings` body: `{"match_id": uuid}`. Returns node pairs, edge pairs, `unmapped_source`, `unmapped_target`, `confidence`.
- `POST /transformations` body: `{"mapping_id": uuid}`. Returns steps, `constraint_report`, `status` in ok or blocked.
- `POST /experiments/{id}/runs` body: `{"seed": int}`. Identical seed and configuration yield identical results.

## Learning loop endpoints (zero-dependency server)
Under `/api/v1`. No AI call is made. Validation errors are 422 with the standard error envelope.
- `GET /learning`: active version, evidence counts, pending candidate, last gate report, limits text.
- `GET /learning/versions`: versions with status and gate reports, plus the audit log.
- `POST /learning/corrections` with `{run_id?, term, role, note?}`: records a role correction (201). `role` must be one of the fixed roles.
- `POST /learning/cycle`: builds a candidate from evidence, runs the gate, activates or rejects, returns the before/after table.
- `POST /learning/rollback` with `{to?}`: activates the parent or the named version.
The gate guards only the frozen benchmark metrics. Status: executed by pytest against the stdlib server. Not part of the FastAPI design (UNVERIFIED there).

## Fitted-model parameters (zero-dependency server, phase 12)
- `GET /api/v1/models`: the model registry. `items[]` has `id`, `name`, `description`, `limitations`, `plans[]` (`concept_type`, `metric`, `direction`, `needs`, `optional`, `arms`), `parameters[]` (name, label, `unit_hint`, `example_unit`, `minimum`, `maximum`, `unit_required`, `fixed`, `integer`, `nonzero`) and `structured_inputs` (`network` for the flow model). Also `coverage` (concept type -> model ids), `limits`, `kinds`, `confidences`.
- `GET /api/v1/discoveries/{id}/parameters` -> `{parameters, history}`. `history` holds at most 20 entries `{at, source: "user", records, network_nodes, network_edges, kinds}`.
- `PUT /api/v1/discoveries/{id}/parameters` body `{"parameters": {...} | null, "rerun": true}`. Validates (422 on error, nothing stored), replaces `input.parameters`, marks `hypothesis_generation` and `validation` stale and, with `rerun` (default), requeues the run (202 `{id, status: "queued"}`). Earlier stages are kept. 404 unknown run, 409 while queued or running.
- `parameters` shape (also accepted by `POST /api/v1/discoveries`): `{"records": [ParameterRecord], "categorical": {name: [values]}, "network": {"unit", "nodes": [{id, label, type: source|sink|junction, nominal, low, high, kind, confidence, source, notes}], "edges": [{id, from, to, nominal, low, high, bidirectional, proposed, kind, confidence, source, notes}]}, "note": "<= 500 chars"}`.
- Checks at the trust boundary: at most 100 records, 30 nodes, 60 edges, 10 categorical keys; name <= 80, unit <= 40, source <= 500, notes <= 1000 characters; numbers finite and `low <= nominal <= high`; kind in user_input, measured, handbook, assumption (measured and handbook need a source); names with `:` are reserved for network entries; node and edge ids `[A-Za-z][A-Za-z0-9_-]{0,39}`, unique, edges between two distinct known nodes, capacities above 0, supplies and demands at least 0. A record whose name is a model parameter must also meet that parameter's rule (unit required, bounds, fixed value, whole number, range not crossing zero). Cross-record unit consistency (for example all flow rates in one unit) is checked at model selection and reported in `requirements.covering_models[].unit_problems`, which keeps the hypothesis untested.
- No-fit validations carry `evidence.requirements.covering_models[]` with `missing` (text), `missing_records` (`{name, label, unit_hint, example_unit}` for the form), `optional` and `structured_inputs`.

## Read-only UI summaries (zero-dependency server, phase 13)
Nothing here computes scores or changes engine behaviour; every value is read from stored stage outputs or the knowledge engine's existing fingerprints (`backend/isomorph_app/overview.py`).
- `GET /api/v1/overview?recent=8` (`recent` 0..50, 422 otherwise) -> `{counts, recent, featured, knowledge}`.
  - `counts`: `investigations`, `by_status`, `hypotheses` (`supported`, `refuted`, `inconclusive`, `untested`, `total`: outcomes of finished validation stages only), `experiments` (validations whose method is not `none`, i.e. hypotheses simulated with a fitted model).
  - `recent[]`, newest first: `id`, `title`, `status`, `created_at`, `stages_done`, `stages_total`, `query_domain`, `domain` (phase 14: `domain`, `confidence`, `low_confidence`, `runner_up`, `also_plausible`, `forced`, `note` from the extraction stage's `domain_detection`, or `null`), `glyph` (below), `top_match` (`system_id`, `system_name`, `domain`, `score`), `outcomes` (per outcome plus `simulated`). Fields are `null` while the producing stage has not finished.
  - `featured`: the newest finished run with a top match: `problem_graph` and `analog_graph` (`nodes[{id,label,role}]`, `edges[{id,source,target,relation}]`), `match` (`system_id`, `system_name`, `domain`, `score`, `mapping` with `node_pairs`, `edge_pairs`, `unmapped_source`, `unmapped_target`, `node_coverage`, `edge_f1`, `confidence` exactly as stored) and `summary` (the run's `recent` entry). `null` when no run has finished.
  - Phase 14: `featured` also has `domain` (as above), `strength` (`weak`, `reasons[]`, `node_pairs`, `node_coverage`, `relations_kept`, `problem_relations`) and `selection` (`kind`: `latest`, `latest_weak_older_shown` or `latest_weak`; `reason` text; `latest`: the newest finished run that was passed over or marked weak, with `run_id`, `title`, `system_name`, `score`, `reasons`, else `null`). A top match is weak with fewer than 2 element pairs, under 30% node coverage, or no preserved relationship. The newest run is featured unless weak; a weak newest run is replaced by the most recent meaningful one and named; if all are weak the newest is featured and marked weak.
- Phase 14 stage output additions: `structural_extraction.domain_detection` (`domain`, `score`, `confidence` = relative margin over the runner-up, `low_confidence`, `runner_up`, `alternatives`, `also_plausible`, `evidence`, `runner_up_evidence`, `method`, `note`, and `forced` when the run config set `query_domain`); `perception.entity_decisions[]` (`candidate`, `span`, `action` dropped or merged, `rule`, `into`, `reason`). Default run config `mapping_k` is 10 (was 5).
  - `knowledge`: `{systems, domains}`.
- `GET /api/v1/fingerprint-schema` -> `{version, topological[{name, description}] (12), dynamics[14], constraints[10], roles[16]}`: the order the glyph draws features in.
- `glyph` (in `recent[]`, `GET /knowledge-systems` items and `GET /knowledge-systems/{id}`): `{version, topological[12] (stored values, 0..1), dynamics[names present], constraints[names present], roles{role: share}, nodes, edges, cycles (raw counts or null), hash (12 chars)}`.
- Status: executed by pytest (`backend/tests/platform/test_phase13_overview.py`) against the stdlib server.

## Phase 16 endpoints (3D Atlas PCA, What-If simulation, MCP server)
- `GET /api/v1/atlas[?run_id=<id>]` (`backend/isomorph_app/atlas.py`): computes exact Jacobi covariance 3D PCA across normalized structural fingerprint blocks (`functional`, `relational`, `topological`, `dynamic`, `constraint`) for all 111 curated systems and optionally projects an active discovery run into the same coordinates. Returns `{provenance: "computation", method, axes: {labels, explained_variance_ratio}, count, items[], active_run}`. 404 when `run_id` is unknown, 422 on malformed `run_id`.
- `POST /api/v1/simulate` (`backend/experiments/whatif.py`): stateless live simulation for UI What-If sliders and MCP tools. Accepts `{concept_type, parameters, seed?, seeds_count?, hypothesis_id?}` and executes the exact fitted model runner (`experiments.models.select` + `intelligence.validation_engine.validate` + `experiments.trajectories.trajectory_for`) without mutating saved discovery runs. Returns `{status: "ok" | "needs_parameters", outcome, metric, baseline_mean, proposed_mean, win_rate, criteria, trajectory}`. Returns 422 (`validation_error`) on invalid types or out-of-bounds parameter records.
- `GET /api/v1/settings`: now also includes `providers` (`ai_providers.factory.provider_status`), and Gemini defaults to `gemini-2.5-flash`.
- Stdio Model Context Protocol (MCP): `python ./isomorph mcp` serves MCP `2024-11-05` JSON-RPC 2.0 (both newline-delimited JSONL and `Content-Length` framing) with tools `analyze_problem`, `search_analogs`, `get_system_dna`, `simulate_model`, `list_models` and resource `isomorph://knowledge/summary`. Verified by `backend/tests/platform/test_phase16_api.py` and `backend/tests/platform/test_mcp_server.py`.
