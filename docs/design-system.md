# ISOMORPH UI design system (phase 13)

The bundled web UI (`backend/isomorph_app/static/`) has no dependencies and no build step and runs under a strict CSP (`default-src 'self'`, no inline styles). This page describes its visual language and, for every visual that encodes data, which recorded data drives which channel. Rule: nothing is drawn that is not in a stored stage output, the knowledge base or the mapping the engine recorded. When data is missing the UI shows an empty state that says so.

## Principles
- **Ink and paper chrome, colour for data.** Surfaces, text and controls are neutral. The primary action, focus ring and mapping links use one warm off-white ("paper"). Hue is reserved for the 12 knowledge-base domains and the 4 validation outcomes.
- **Never colour alone.** Every domain colour sits next to its text label (`ARCH Architecture`). Every outcome has a drawn symbol and a word (check = supported, cross = refuted, wave = inconclusive, ring = untested). Stage status in the rail is a symbol (check, cross, `!` for stale, a spinner, or the stage number) plus a status word.
- **Motion only for change.** The stage rail marker pops once when a stage completes during a live run, the rail line fills, and mapping links draw in once when an isomorphism view appears. `prefers-reduced-motion: reduce` turns all animation and transitions off.
- **State shared text once.** Read-only parameter tables state values every record shares (kind, confidence, verification, source) in one note above the table; a source that differs per row opens on demand. Sampled ranges, rejected pairs, lost relationships, differences and limitations are collapsed with counts.

## Palette (`styles.css` `:root`)
| Token | Hex | Use |
|---|---|---|
| `--bg` | `#0c0f14` | page |
| `--surface` / `--surface-2` / `--sunken` | `#12161d` / `#181d26` / `#0a0c10` | cards, hovered or pressed cards, drawings and inputs |
| `--line` / `--line-strong` | `#262d39` / `#3a4352` | borders |
| `--text` / `--muted` | `#ebe7de` / `#9ba4b3` | text, secondary text |
| `--paper` / `--ink` | `#efe9da` / `#0c0f14` | primary buttons, focus ring, mapping links / text on paper |
| `--faint` | `#5d6778` | non-text marks only (absent glyph tags, relationships not carried over) |
| `--ok` `--bad` `--warn` `--info` | `#6fd39a` `#ff8a80` `#f2c46d` `#9cc0ff` | supported, refuted, inconclusive, informational |

Domain colours (Paul Tol's "light" scheme extended to 12; the label, not the hue, identifies the domain):

| Domain | Label | Hex |
|---|---|---|
| physics | PHY | `#77aadd` |
| transportation | TRAN | `#99ddff` |
| biology | BIO | `#44bb99` |
| ecology | ECOL | `#bbcc33` |
| mechanical_engineering | MECH | `#b4b4b4` |
| architecture | ARCH | `#eedd88` |
| chemistry | CHEM | `#ee8866` |
| economics | ECON | `#ffaabb` |
| mathematics | MATH | `#c3a5f5` |
| computer_science | CS | `#8fb0ff` |
| energy_systems | ENRG | `#f4b942` |
| logistics | LOG | `#d6a77a` |

**Contrast (computed, WCAG 2 relative luminance).** `backend/tests/platform/ui_helpers.test.mjs` reads the hex values from the shipped `styles.css` and checks 80 text/background pairs: `text`, `muted`, `ok`, `bad`, `warn`, `info`, `paper`, the 12 domain colours and the fallback against `bg`, `surface`, `surface-2` and `sunken`. All are at least 4.5:1 (AA for body text). Lowest: `muted` and `chemistry` on `surface-2`, 6.72:1. Ink on paper (primary buttons) 15.85:1. Input placeholders (`#7d8797` on `sunken`) are 5.39:1. `--faint` (3.43:1 on `sunken`) is only used for non-text graphics, which need 3:1.

Not verified: how distinguishable the 12 hues are under colour-vision deficiencies. With 12 hues some pairs (for example physics and computer science) are close for some viewers, which is why the label is always shown.

## Type and spacing
- Sans: `ui-sans-serif, system-ui, -apple-system, "Segoe UI", "Noto Sans", Roboto, "Helvetica Neue", Arial, sans-serif`. Monospace for data, ids and scores: `ui-monospace, "SF Mono", "Cascadia Mono", "JetBrains Mono", Menlo, Consolas, "DejaVu Sans Mono", "Liberation Mono", monospace`. No web fonts. The screenshots in this repository were rendered with Noto Sans (the only font in the sandbox); other systems will use their own UI font.
- Scale (ratio 1.25 around 15 px): 12, 13, 15 (body), 18, 23, 29 (page title), 36 (home title). Numbers use tabular figures.
- Spacing scale: 4, 8, 12, 16, 24, 32, 48 px. Radius 12 px for cards, 8 px for controls.
- Long text is limited to about 70 to 80 characters per line.

## Signature visual: the isomorphism view
Where: the home page (latest finished investigation, top match) and every match card (the first is open; others load on opening).

Inputs: the problem graph from the run's `structural_extraction` output (`model.graph`), the analog's graph from the knowledge base (`GET /knowledge-systems/{id}`), and the top match's stored `mapping` (`node_pairs`, `edge_pairs`). Layout: `layoutIsomorphism` in `lib.js`.

| Visual | Data |
|---|---|
| Left column of boxes | problem elements, ordered by a breadth-first walk of the problem graph |
| Right column of boxes | analog elements |
| Box outline colour | domain of that side (problem: `query_domain`; analog: the system's domain) |
| Solid box sharing a row with a box on the other side | a recorded `node_pairs` entry |
| Horizontal paper link between them, width and opacity | the pair's score (1.2 + 3.5 x score px); the number is printed above on desktop |
| Dashed box | element with no counterpart (`unmapped_source` / `unmapped_target`) |
| Arc on the outer side, with an arrow | a relationship (edge) inside that structure, source to target |
| Solid thick arc | edge whose `edge_pairs` status is `preserved` |
| Dashed arc in domain colour | `modified` (relation differs or reversed) |
| Faint dotted arc | `lost` (problem) or `unmatched` (analog): not carried over by the mapping |
| Header text | number of pairs and preserved / total problem relationships |

Each pair is on its own row, so labels cannot collide; long labels are truncated with the full label and role in the element's tooltip. On the home page at most 5 unmapped elements per side are drawn and the number left out is stated. A "Mapping as text" disclosure lists every pair with its score, and the SVG has an `aria-label` with the counts. When nothing maps, both structures are drawn without links and a sentence says why.

## Structural fingerprint glyph
Where: home page investigation list (48 px), run header (64 px), knowledge library list (56 px) and detail (120 px, with a legend).

Inputs: the stored Structural DNA fingerprint (run: `structural_dna.output.fingerprint`; knowledge system: the engine's precomputed fingerprint, exposed as `glyph` by the API) and the order from `GET /fingerprint-schema`. Geometry: `glyphGeometry` in `lib.js`.

| Channel | Data |
|---|---|
| Shape: 12 spokes, clockwise from 12 o'clock | the 12 `topological` features of fingerprint v1, in order: elements n/(n+8), relationships e/(e+10), density, mean degree d/(d+3), largest out-degree, largest in-degree, cycles c/(c+3), balancing loops c/(c+2), reinforcing loops c/(c+2), depth d/(d+4), highest betweenness, feed-forward and bi-fan motifs m/(m+2). Radius = value (0..1) |
| Ring ticks (first 14 positions) | `dynamic` indicator: one fixed angle per dynamics tag (negative_feedback ... adaptation); a tick is drawn when the tag is present, a faint dot when absent |
| Ring dots (last 10 positions) | `constraint` indicator: one fixed angle per constraint tag (capacity_limit ... equilibrium_condition) |
| Fill and outline colour | the domain (run: `query_domain`; system: its domain) |
| `aria-label` / tooltip | element, relationship and cycle counts and the names of the tags present |

Not encoded: the functional (role) and relational parts and the 64 semantic hash bins. Roles are visible in the isomorphism view, and the semantic part is a lexical hash with no stable meaning per bin. Because features sit at fixed angles, two systems with similar glyphs have similar graph shape, dynamics and constraints; the glyph is not the retrieval similarity itself.

## Other data visuals
- **Stage rail** (run view, every tab): one marker per pipeline stage from the run's stored stage statuses. Clicking a marker opens that stage's stored output on the Progress tab.
- **Summary sentence** (run header and home): `findingSegments` in `lib.js`, built only from the top match (name, domain, score, display band) and the counts of validation outcomes. While a stage has not finished it says so.
- **Home totals**: `GET /api/v1/overview` `counts`; the smoke test checks that the page shows exactly those numbers.
- **Score bars**: match score / 100 in the analog's domain colour; dimension bars are contribution / weight. The smoke test checks rendered widths against `data-fill`.
- **Network drawing** (Validation and Parameters tabs): layered by distance from sources; labels are placed by `placeLabels` (greedy, tries below/above/beside nodes and several points along each edge, stays inside the drawing). The smoke test fails if any two text labels in a network or isomorphism SVG intersect on screen.
- **Baseline versus proposed chart**: p05 to p95 band and median of each arm over the stored sensitivity samples.

## Accessibility
Visible focus ring (2 px paper outline) on every control; the native file inputs stay in the tab order and their styled label shows focus; the stage rail, domain filter chips, example cards and in-page "jump to" links are buttons or links. SVGs have `role="img"` and an `aria-label` with the same numbers the picture shows. UNVERIFIED: screen-reader behaviour, Windows high-contrast mode.
