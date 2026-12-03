"""Aggregate-only report on the validation probe data/benchmark_problems/validation_probe.json.

The file is frozen by hash (FROZEN.sha256) and must never be used for tuning. It holds everyday-prose problems with
a gold best-match system list and gold entity roles. The author is the same AI family as the engine's tuner, so it is
a weaker check than labels from an independent human. Only aggregates are returned or printed: per-problem output
would invite tuning on the set.

Metrics: hit@1, hit@3 and MRR over labelled analogs (grade 1 or 2), no-match count (problems for which the search
returned no candidates at all), and role detection and role accuracy using the same definitions as
evaluation.perception_roles_dev.
"""
from __future__ import annotations

import os
from typing import Dict

from knowledge_base.loader import data_dir
from intelligence.perception import perceive_text

from . import match_probe_dev, perception_roles_dev

PATH = os.path.join(data_dir(), "benchmark_problems", "validation_probe.json")
NOTE = ("NOTE: validation probe, aggregate only. 23 everyday-prose problems written by an AI (same family as the "
        "tuner) before tuning, frozen by hash. Weaker than independent human labels; not an accuracy estimate.")


def evaluate(path: str = PATH) -> Dict[str, object]:
    doc = match_probe_dev.load_probe(path)
    rows, m = match_probe_dev.run(doc)
    roles = perception_roles_dev.evaluate_roles(
        lambda text, pid: perceive_text(text, pid),
        data={"problems": [{"id": i["id"], "text": i["text"], "entities": i["entities"]} for i in doc["items"]]})
    return {"problems": m["queries"], "hit_at_1": m["hit_at_1"], "hit_at_3": m["hit_at_3"], "mrr": m["mrr"],
            "mrr_strong": m["mrr_strong"], "no_match": sum(1 for r in rows if not r["top3"]),
            "gold_entities": roles["gold_entities"], "detection_recall": roles["detection_recall"],
            "role_accuracy": roles["role_accuracy"], "precision_when_assigned": roles["precision_when_assigned"]}
