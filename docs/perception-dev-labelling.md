# Labelling note: perception development set

File: `data/benchmark_problems/perception_dev.json` (42 problems, 276 required entities). Evaluated by `python3 scripts/evaluate_perception_dev.py` (metric definitions in `backend/evaluation/perception_dev.py`).

## What it is for
This is the **development (tuning) set** for phase 14: entity chunking, merging, junk filtering and domain detection were changed while looking at its results. Its numbers therefore show that the rules do what they were written to do on this text. They are not an accuracy estimate. The frozen held-out set (`perception_heldout.json`) is separate, was not edited, and is run only for before/after reporting.

## Who wrote it and from what
- Every problem text and label was written by the ISOMORPH code author in phase 14 (`label_status: author_labelled`, `independent_review: none`).
- No sentence was copied from `perception_heldout.json`, `heldout_labels.json`, `benchmarks.json` or the worked examples in `data/demo`. Water supply networks were left out on purpose so the set does not resemble the water worked example.
- The first 36 problems (3 per domain) were written before the new domain classifier existed. Problems dv37 to dv42 were added before any phase 14 code change, to include harder, mixed-vocabulary texts, after the old classifier scored 0.83 on the first 36.

## Rules for gold labels
1. **Domain.** `domain` is the one of the 12 knowledge base domains (`data/domains/domains.json`) a careful reader would pick as primary. `acceptable_domains` lists other domains that are defensible as primary (for example an HVAC text can be architecture or mechanical engineering). A prediction in that list counts as acceptable, not as exact.
2. **Entities are elements.** Label physical parts, actors, organisations, places, and the materials, media or signals that flow between them ("water", "packets", "insulin"). Use the phrase as it first appears in the text, verbatim and whole ("gas compressor station", "district heating plant", "work in progress").
3. **Aliases.** Other surface forms that refer to the same element in the text go in `aliases` ("bar" for "copper bar", "store" for "stores").
4. **Not entities.** Quantities and attributes (capacity, rate, cost, level, temperature as a measured value), time words, goal words, adjectives, participles, quantifiers and function words are not elements. Measured variables and attributes that a reader could reasonably extract ("blood sugar", "queue length", "reactor temperature") are listed under `optional`: extracting them is neither required nor counted as junk.
5. **Distinct elements stay distinct.** Two elements with the same head noun but different modifiers ("trunk" and "branch" mains, "paint station" and "stations") are separate entities unless the text says they are the same.

## How it is scored
- Strict recall: a perceived node's label, span or alias equals the gold phrase or an alias (word by word, singular forms).
- Lenient recall: as strict, or the same head (last) word, which is the held-out set's rule.
- Precision: perceived nodes that match a required or optional phrase, over all perceived nodes. The gold lists here are meant to be exhaustive, so an unmatched node counts as junk. The held-out set is not exhaustive, so its `detection_precision` is only a lower bound.
- Duplicates: gold entities that two or more perceived nodes were assigned to.
- Domain: exact accuracy, acceptable accuracy, and both split by the classifier's own low-confidence flag.

## Known weaknesses of the set
- One author, 42 short texts, written in the style the author expects users to write. Entity boundaries are judgement calls ("work in progress", "policy rate").
- Several texts use strong domain words, so domain accuracy here is easier than on other people's text. On the 27 statements of the frozen matcher benchmark queries (labelled with a domain by the same author, report only), the new classifier scores 12 of 27.
- The set has no role labels, so the role rules were not tuned or checked on it.

## Amendment log
None. Any change to labels must be listed here with its reason and commit.
