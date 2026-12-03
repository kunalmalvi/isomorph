# Labelling note: role-labelled perception development set

File: `data/benchmark_problems/perception_roles_dev.json`. This note covers the 45 problems with ids `rm01` to `rm45` (214 gold entities); the same file also holds 49 problems `rd01` to `rd49` described in [perception-dev-labelling.md](perception-dev-labelling.md), 94 problems and 545 gold entities in all (see [trust.md](trust.md)). Each entity has one role from `intelligence.schemas.ROLES`. Evaluated by `python3 scripts/evaluate_perception_roles_dev.py [-v] [--json]`; the metric code is the same function as the frozen held-out evaluator (`evaluation.perception.evaluate(data_path=...)`).

## What it is for
The existing development set `perception_dev.json` has no role labels, so phase 14 could not tune or check role rules on it. This set exists so that role rules and role vocabulary can be adjusted without looking at the frozen held-out set (`perception_heldout.json`). Phase 15 role vocabulary was written while reading this set's misses. Its numbers show that the rules do what they were written to do on this text. They are not an accuracy estimate.

## Who wrote it and from what
- Every text and label was written by the ISOMORPH code author in phase 15 (`label_status: author_labelled`, `independent_review: none`).
- Everyday scenes (kitchen, garden, school, hospital, farm, transport, office, hobbies). No sentence is copied from `perception_heldout.json`, `perception_dev.json`, `benchmarks.json`, `heldout_labels.json` or `data/demo`, and no entity phrase equals a held-out entity phrase. Both facts are checked by `tests/intelligence/test_phase15_roles.py`. Six phrases that did equal held-out phrases in the first draft were replaced before any tuning ("terminal", "soil moisture probe", "anemometer", "pyrometer", "ticket rail", "building manager").
- The held-out set was not read per problem while this set was written or while rules were tuned. Only its summary metrics were run.

## Rules for gold labels
1. Label the functional role a careful reader would give the element in the process the sentence describes (the role list is the project's 16 roles). Things that flow between elements are `medium`; a place or part that holds things back is `buffer`; a person who decides or operates a process is `controller`; a person or part that does the physical work on command is `actuator`.
2. Use the phrase as written. Entities are physical parts, actors, places and the media that flow between them. Quantities and attributes are not labelled.
3. Not every element in a text is labelled, so `detection_precision` here is a lower bound, as for the held-out set.
4. Ambiguous cases were labelled by the author's reading of the sentence, not by the code's output. Examples where another careful reader could disagree: `depot`, `stockroom`, `pantry`, `warehouse` (source or buffer), `technician` (sensor or controller), `teacher` (actuator or controller), `fans` as people (consumer) versus the lexicon word `fan` (actuator), `checkout line` (buffer, but `line` is a conduit word), `roots` (source). They are kept and count as misses when the code chooses the other reading.

## Metrics
Same definitions as `scripts/evaluate_perception.py`: detection recall (gold entity matched by a perceived node, same words or same head word), role accuracy over all gold entities (undetected ones count as wrong), role coverage (perceived nodes that have any role), precision when assigned, detection precision (lower bound).

## Known weaknesses
- One author, 45 short texts written in a style the author expects. Several role labels are judgement calls (see rule 4).
- The role vocabulary added in phase 15 was chosen with this set's misses in view, so the gain here is in-sample and larger than the gain on text the author has not seen.
- Phrases without a determiner at the start of a sentence ("Commuters ride", "Fans collect") are not detected by perception. Those entities count as missed and no role rule can help them.

## Amendment log
- Before tuning: the first draft reused six phrases that also appear in the held-out set; replaced as listed above, and the baseline was re-measured on the final file (the numbers in `benchmark-notes.md` use the final file).
- Later amendments: none. Any change to labels must be listed here with its reason.
