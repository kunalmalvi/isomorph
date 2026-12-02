# Changelog
All notable changes are listed here, based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The package version in `pyproject.toml` is 0.4.0. Earlier work was done in numbered phases; see `git log` and `docs/verification-status.md` for detail.

## [Unreleased]
### Added
- CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue and pull request templates, and a GitHub Actions workflow (not yet executed).
- README worked examples section that leads with everyday examples (office heating, milk buffer).

### Changed
- Gauge simulation uses a lighter `roll_force_kn` (same arithmetic as `roll_pass`, asserted bit-identical). `run_demo()` went from 8.45 s to 5.53 s and the backend test suite from 211 s to 162 s on this machine (single runs, not averaged). Results are unchanged.
- README rewritten and shortened; the long limits, learning and AI sections moved to `docs/limits-and-details.md`.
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
