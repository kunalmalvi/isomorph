# Reviewer instructions

Thank you for re-labelling a small set of examples. Your labels are meant to be independent of the author's, so please work alone and do not look up the author's labels.

## What you receive
- `roles_review_sheet.json`: 94 short problem texts and 545 phrases. For each phrase pick the role it plays in that text.
- `match_review_sheet.json`: 24 problem texts and 215 candidate systems (about 9 per problem). Grade each candidate. Most candidates are not analogs; that is expected.

## Rules
1. Do not run the project's matcher, perception code or any evaluation script while you review. Do not open `data/benchmark_problems/`.
2. Copy each sheet before editing. Edit only `reviewer_role` (roles sheet) or `reviewer_grade` (match sheet), the optional `comment`, and the top-level `reviewer_name` and `review_date`.
3. Roles: use exactly one of the strings in `allowed_roles`. Judge the functional role of the phrase in the process the text describes. Things that flow between parts are `medium`; a part that holds things back is `buffer`; a person who decides is a `controller`; a part that does the physical work on command is an `actuator`. If no role fits, leave it null and explain in `comment`.
4. Matches: grade 2 = strong structural analog (same feedback or flow structure, parts correspond one to one), 1 = partial analog (some structure shared), 0 = not an analog (shared words or a shared field do not count). Full definitions and worked examples are in `docs/labelling-guide.md`; read it first.
5. Leave a row null if you cannot decide. Null rows are skipped, not counted as disagreement.
6. Return the filled sheets unchanged in structure. It is fine to review only part of a sheet; the match metrics are rerun only on problems where every candidate row is graded.

Expected time: roughly 2 to 3 hours for both sheets.

The maintainer will run `python3 scripts/ingest_reviews.py --roles roles_review_sheet.json --match match_review_sheet.json`.
