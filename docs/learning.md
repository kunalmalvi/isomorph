# Self-improving loop

Moved from the README.

ISOMORPH can learn from your corrections without changing its frozen benchmark data. Learning is limited to two things: a lexicon overlay (word to role, used by perception) and conditional priors (small bounded score adjustments tied to recorded conditions and a minimum count). It does not retrain the matcher, and no AI call is involved.

- **Evidence** is an append-only log: role corrections, accept/reject decisions on hypotheses (with query domain and concept type), experiment outcomes and mapping edits. Each item records who supplied it. Simulation results are never stored as real world evidence.
- **Proposals** use only that log. A word enters the lexicon only after at least 2 corrections from distinct runs with at least 80 percent agreement. Conflicting corrections are not learned. Words that occur in the held-out benchmark files are quarantined. A prior needs at least 3 matching records and stays within plus or minus 0.1.
- **Versions and gate.** Each candidate becomes a numbered version. The gate re-runs the perception, held-out retrieval and tuning metrics and rejects any candidate that lowers one. The before/after table is stored with the version and in `audit.jsonl`. Versions live under `<ISOMORPH_HOME>/learning`.
- **Rollback** makes the parent (or a chosen) version active again and is audited.
- **Limits.** The gate guards only the metrics in the frozen sets. It cannot detect harm outside them, is not sensitive to priors, and does not notice words absent from those sets. On the current data nothing is learned, perception role accuracy stays at the deterministic value (0.55 after the everyday-prose pass), and no accuracy improvement from learning is claimed. Both the lexicon overlay and conditional priors (matched on `query_domain`) apply in the orchestrator and the `investigate` pipeline; remote AI perception ignores the overlay. The Learning page renders in headless Chromium (smoke script); its cycle and rollback buttons were not clicked in a browser.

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

