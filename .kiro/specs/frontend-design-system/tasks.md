# Frontend and Design System: Tasks

- [x] T1. Implement: Screens: dashboard, projects, problem intake, discovery, structural model, matches, mapping, transformation, hypotheses, experiments, validation, archive, reports, settings (in dependency-free bundled UI)
- [x] T2. Implement: Shared components: Card, Table, ScoreBar, ProvenanceBadge, GraphView, EmptyState, ErrorState, LoadingState
- [ ] T3. Implement: Typed API client generated from docs/api-contracts.md
- [x] T4. Implement: Accessible, keyboard navigable, responsive layout
- [ ] T5. Test: Component render tests (vitest, legacy Next.js prototype)
- [x] T6. Test: Playwright flow + browser smoke + Node helper unit tests
- [x] T7. Test: Accessibility audit checklist (WCAG AA contrast >= 4.5:1 verified)
- [x] T8. Handle edge cases listed in design.md
- [x] T9. Update docs and record verification status

## Status (phase 16)
- The production UI in `backend/isomorph_app/static/` adds interactive 3D DNA Atlas (`#/atlas`), Side-by-Side Mapping and Structural Transplant modes, real SVG trajectory plots, What-If parameter sliders, Home instant sandbox, and `Ctrl+K` command palette.
- Verified with `node backend/tests/platform/ui_helpers.test.mjs`, `tests/platform/test_ui_bundle.py`, and headless Chrome `scripts/ui_smoke.mjs`.

## Status (phase 2)
- T1-T4 written under frontend/, including the phase 2 3D Discovery Universe view (frontend/components/graph/universe-3d.tsx, pure layout in frontend/lib/universe-layout.ts).
- UNVERIFIED: npm install is blocked. Only pure lib modules ran under Node type stripping. T5 and T6 are written, never run. T7 not done.
- Checkboxes above are the original plan. Treat this section as the current state.

## Status (phase 3)
- Phase 3: no frontend code changed. All frontend items remain UNVERIFIED (no npm, tsc or vitest).
- Requirement to test mapping is in requirements.md.
