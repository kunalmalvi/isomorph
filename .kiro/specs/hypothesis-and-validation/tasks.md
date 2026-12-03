# Hypothesis and Validation: Tasks

- [x] T1. Implement: Hypothesis with statement, prediction, falsifier, provenance
- [x] T2. Implement: Experiment configuration and seeded runs
- [x] T3. Implement: Result records with metrics and seed
- [x] T4. Implement: Validation record states: untested, supported, refuted, inconclusive
- [x] T5. Test: Seed reproducibility
- [x] T6. Test: Falsifier presence
- [x] T7. Test: Caveat labelling
- [x] T8. Test: Result state transitions
- [x] T9. Handle edge cases listed in design.md
- [x] T10. Update docs and record verification status

## Status (phase 2)
- T1-T8 done (hypothesis_engine, validation_engine, experiments/), plus server side decisions and notes in phase 2.
- Executed: tests/intelligence/test_reasoning.py, test_review_fixes.py and the end to end test in test_phase2_platform.py. Template experiments are labelled illustrative and capped at inconclusive.
- Checkboxes above are the original plan. Treat this section as the current state.

## Status (phase 3)
- Phase 3: no engine change. The roller model's material parameters are placeholders; see docs/benchmark-notes.md.
- Requirement to test mapping is in requirements.md.
