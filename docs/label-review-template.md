# Label review template

Purpose: let a person other than the author re-grade the held-out labels in
`data/benchmark_problems/heldout_labels.json`. As of phase 6 no such review has happened. Every label is
`author_labelled` and `independent_review: none`.

## Steps for a reviewer

1. Read `docs/labelling-guide.md`. Do not run the matcher or read any evaluation output while grading.
2. Copy `data/benchmark_problems/review_template.json` to a new file. Do not edit the template in place.
3. For each row, open the query (`query_id`) and the candidate system (`system_id`) in the data folders. Decide a grade
   (2, 1 or 0) from the guide and fill in:
   - `reviewer_grade`: 0, 1 or 2
   - `agree`: true if your grade equals `author_grade`, otherwise false
   - `role_mapping_correct`: true or false, judged against the `role_mapping` in the label file (use null if grade is 0 and the label has no mapping)
   - `comment`: free text, including any unlabelled candidate you think is a genuine analog
   - `reviewer_name` and `review_date`
4. Save and run `python3 scripts/compare_reviews.py path/to/filled_review.json` to get percent agreement, Cohen's kappa
   and the list of disputed labels.

## Rules

- The author labels are never overwritten by the review. Disputes are resolved by a logged amendment in
  `docs/benchmark-notes.md`, not by editing the file silently.
- If kappa is below 0.6 the guide is ambiguous. Fix the guide before relabelling.

## Independent review packet (roles and match labels, dev sets)

Status: **independent review has not happened.** The packet is ready to send; no reviewer labels exist.

- `python3 scripts/build_reviewer_packet.py [--out DIR]` writes blank sheets to `docs/reviewer-packet/`: `roles_review_sheet.json` (from `perception_roles_dev.json`, 545 phrases) and `match_review_sheet.json` (from `match_probe_dev.json`, 24 problems). Sheets hold the problem text and the allowed choices only. Author roles and grades are not in them. For the match sheet each problem lists its labelled analogs mixed with 6 deterministic unlabelled decoys from other domains, in a hash order, so the author's picks are not visible; a decoy counts as author grade 0.
- Send the reviewer `docs/reviewer-packet/` (`REVIEWER_INSTRUCTIONS.md` plus the two sheets), the labelling guide and nothing else. The packet reads no frozen file.
- `python3 scripts/ingest_reviews.py --roles filled_roles.json --match filled_match.json [--json]` reads the filled sheets and the author label files, then prints per label type: rows reviewed, percent agreement, Cohen's kappa (via `scripts/compare_reviews.py`; roles use the 16 roles, matches use grades 0, 1, 2), the disputed labels, and the evaluator metrics computed on the same reviewed subset once with author labels and once with reviewer labels (role accuracy, role coverage, detection recall, precision when assigned from `evaluation.perception_roles_dev`; hit@1, hit@3, MRR and per-strength-label top match precision from `evaluation.match_probe_dev` and `evaluation.strength_report`). The strength labels themselves are computed by the engine; the review changes which top matches count as correct.
- A sheet needs `reviewer_name` filled in. Unreviewed rows are skipped.
- The ingest script never writes to the label files. Disputes are handled as above: a logged amendment, not a silent edit.
- Tests in `backend/tests/intelligence/test_reviewer_packet.py` use SYNTHETIC labels only (author labels copied with deliberate flips). They check the arithmetic and that the sheets do not leak author labels. Their output is not a review result.
- The held-out and validation sets are out of scope: they are frozen and are not part of this packet. Reviewing them would need a separate decision.
