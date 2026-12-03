"""Role metrics on the DEVELOPMENT set data/benchmark_problems/perception_roles_dev.json.

Author-written, used to tune role rules, not an accuracy estimate (see docs/perception-dev-labelling.md). The frozen
held-out set is scored by evaluation.perception and is not used for tuning.

Definitions (same as the held-out role metrics, so the two are comparable):
- detection_recall: gold entities matched by a perceived node (same words, else same head word).
- role_accuracy: gold entities whose matched node has the gold role, over all gold entities.
- precision_when_assigned: among gold entities whose matched node has any role, the share with the gold role.
- role_coverage: perceived nodes that have any role, over all perceived nodes.
- confusion: gold role -> role given ("none" when unassigned, "not detected" when no node matched) -> count.
"""
from __future__ import annotations

import json
import os
from collections import Counter
from typing import Callable, Dict, List, Optional

from knowledge_base.loader import data_dir
from intelligence.schemas import ROLES

from .perception_dev import _words

DATA = os.path.join(data_dir(), "benchmark_problems", "perception_roles_dev.json")


def _match(phrase: str, nodes: list):
    p = _words(phrase)
    for n in nodes:
        if _words(n.span or n.label) == p:
            return n
    for n in nodes:
        w = _words(n.span or n.label)
        if w and w[-1] == p[-1]:
            return n
    return None


def evaluate_roles(perceive: Callable, path: Optional[str] = None, data: Optional[dict] = None) -> dict:
    """`data` may be a preloaded {"problems": [{id, text, entities}]} document; otherwise `path` or the dev file is read."""
    if data is None:
        with open(path or DATA, encoding="utf-8") as fh:
            data = json.load(fh)
    gold_total = detected = correct = assigned = assigned_correct = 0
    perceived = with_role = 0
    confusion: Counter = Counter()
    wrong: List[dict] = []
    for p in data["problems"]:
        res = perceive(p["text"], p["id"])
        nodes = [n for n in res.problem.graph.nodes if n.kind == "entity"]
        perceived += len(nodes)
        with_role += sum(1 for n in nodes if n.role is not None)
        for g in p["entities"]:
            assert g["role"] in ROLES, g
            gold_total += 1
            n = _match(g["phrase"], nodes)
            if n is None:
                confusion[(g["role"], "not detected")] += 1
                wrong.append({"id": p["id"], "phrase": g["phrase"], "gold": g["role"], "got": "not detected"})
                continue
            detected += 1
            if n.role is not None:
                assigned += 1
            if n.role == g["role"]:
                correct += 1
                assigned_correct += 1
            else:
                got = n.role or "none"
                confusion[(g["role"], got)] += 1
                wrong.append({"id": p["id"], "phrase": g["phrase"], "gold": g["role"], "got": got,
                              "source": (n.attrs or {}).get("role_source")})
    per_role: Dict[str, dict] = {}
    for r in ROLES:
        tot = sum(1 for p in data["problems"] for g in p["entities"] if g["role"] == r)
        miss = sum(c for (gr, _), c in confusion.items() if gr == r)
        if tot:
            per_role[r] = {"gold": tot, "correct": tot - miss}
    return {"problems": len(data["problems"]), "gold_entities": gold_total, "perceived_entities": perceived,
            "detection_recall": round(detected / gold_total, 4),
            "role_coverage": round(with_role / max(perceived, 1), 4),
            "role_accuracy": round(correct / gold_total, 4),
            "precision_when_assigned": round(assigned_correct / assigned, 4) if assigned else None,
            "confusion": [{"gold": g, "got": o, "count": c} for (g, o), c in confusion.most_common()],
            "per_role": per_role, "wrong": wrong}
