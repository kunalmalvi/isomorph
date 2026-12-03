# Changelog
All notable changes are listed here, based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The package version in `pyproject.toml` is 0.4.0. Earlier work was done in numbered phases; see `git log` and `docs/verification-status.md` for detail.

## [Unreleased]
### Changed (impact round 3: structural prose rules)
- Problem models built from sparse, perceived graphs get dynamics, behaviour and constraint tags from general sentence shapes (`STRUCTURAL_RULES` in `backend/intelligence/structural_model/service.py`): rates compared with a capacity, growing waiting lines, on/off switching at a condition, measure-then-act loops, effects that feed their cause, outflow rising with the stock, spread to others, growth stage by stage. Authored graphs are unaffected. Measured: match probe dev hit@1 0.0833 to 0.3333, hit@3 0.25 to 0.5, MRR 0.2031 to 0.4574 (tuned on that set); validation probe unchanged (hit@1 0.1304, MRR 0.2562); held-out retrieval nDCG@10 0.8381 to 0.8349, other held-out aggregates unchanged. Match probe floors raised to 0.333 / 0.5 / 0.457.
- Match strength counts moved with the new rankings (probe `moderate` 1 of 6, `weak` 7 of 18); the strength test now allows one correct `moderate` match.

### Added
- Independent label review packet: `scripts/build_reviewer_packet.py` writes blank role and match sheets (no author labels) to `docs/reviewer-packet/` with `REVIEWER_INSTRUCTIONS.md`; `scripts/ingest_reviews.py` reports percent agreement and Cohen's kappa against author labels and reruns the dev metrics on reviewer labels. Tested on synthetic data only; no independent review has happened.
- Non-blocking `ui-smoke` GitHub Actions workflow (headless Chromium, uploads screenshots) and strength badge assertions in `scripts/ui_smoke.mjs`. Neither has run yet, so the UI and `docs/images` are not browser-verified.
- CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue and pull request templates, and a GitHub Actions workflow.
- README worked examples section that leads with everyday examples (coffee cooling, office heating, milk buffer).
- Worked example `coffee_cooling_demo` (a hot mug, Newton's law of cooling) with a fifth fitted model family, `newton_cooling`, for `add_dissipation_path`: RK4 integration checked against the exact solution, illustrative inputs, tests that fail if the model is broken.
- Role-labelled development set `data/benchmark_problems/perception_roles_dev.json` (45 problems, 214 entities), evaluator `scripts/evaluate_perception_roles_dev.py`, labelling note `docs/perception-roles-dev-labelling.md`, and a test that the new role vocabulary contains no word of a held-out entity phrase.

- Benchmark runner `scripts/bench_all.py` with regression floors (`data/benchmark_problems/metric_floors.json`, `make check`), a frozen-data hash test (`FROZEN.sha256`), README claim tests, a match probe, a validation probe (frozen, report only) and match strength labels (`weak`, `moderate`, `strong`) in reports, with `scripts/evaluate_strength.py` for per-label precision. A trust table in the README states what each set is.
- CI runs `scripts/validate_seed_data.py` and `scripts/bench_all.py --check` in the stdlib job.

### Changed
- Perception has 220 more general role words (`ROLE_LEXICON_EXTRA`). Measured: role dev set accuracy 0.327 to 0.626 (in-sample), frozen held-out role accuracy 0.510 to 0.519, coverage 0.486 to 0.535, precision when assigned 0.841 to 0.844. Retrieval metrics are unchanged. The milk example's top cross-domain match moved from Heat conduction through an insulated wall (34.1) to Chromatography column separation (35.1).
- Gauge simulation uses a lighter `roll_force_kn` (same arithmetic as `roll_pass`, asserted bit-identical). `run_demo()` went from 8.45 s to 5.53 s and the backend test suite from 211 s to 162 s on this machine (single runs, not averaged). Results are unchanged.
- README rewritten and shortened; the long limits, learning and AI sections moved to `docs/limits-and-details.md`.
- CI fix: the stdlib job runs Python 3.9 on `ubuntu-22.04` (`ubuntu-latest` no longer ships 3.9, which failed every run in seconds).
- The two role-labelled development sets (this branch's 49 problems and phase 15's 45) are one file, `perception_roles_dev.json`: 94 problems, 545 role labels after five entities that also occur in the frozen held-out set were dropped. Floors for it were re-based on the merged set. Measured: role accuracy 0.591, precision when assigned 0.805, detection recall 0.906. Frozen held-out role accuracy 0.548 (was 0.519 on main), detection precision 0.540, retrieval unchanged. Words `data`, `vent` and `blood` were left out of the phase 15 vocabulary because each added entity noise on the entity dev set.
- Everyday-prose perception terms keep a weaker `everyday` role source when a phase 15 word has the same role.
- README restructured: quick start, what is implemented and what is not, and a status section that states what was and was not verified.

## [0.4.0]
### Added
- Zero-dependency app: stdlib HTTP server, SQLite storage, bundled web UI and CLI (`serve`, `doctor`, `analyze`, `backup`, `restore`, `export`, `reset`, `learn`, `eval-perception`).
- Knowledge base of 111 systems in 12 domains with provenance metadata, and held-out benchmark labels.
- Perception for unfamiliar vocabulary, domain detection with confidence, PDF text extraction.
- Four fitted simulation model families (strip rolling, network flow, buffer store, feedback control), labelled parameter records and sensitivity analysis.
- Gated self-improving loop (evidence log, versioned lexicon overlay, rollback).
- Opt-in AI-assisted perception with a held-out measurement harness (never run against a real provider).
- MIT license.

### Fixed
- CLI `restore` collision handling, clearer errors, read-only home directory message, broken pipe handling.

## Earlier
- Phases 1 to 3: structural engine, FastAPI backend, Next.js frontend, Docker files and Kiro specs, steering and hooks (the FastAPI, Next.js and Docker parts were never run by the author).
