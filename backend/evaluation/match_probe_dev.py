"""Development probe set for match ranking (FEAT-003): hit@1, hit@3 and MRR from plain problem text.

data/benchmark_problems/match_probe_dev.json is a TUNING set: author-labelled, no independent review, small. It is not
an accuracy estimate and has nothing to do with the frozen held-out set. Each problem goes through perception, is
modelled in its declared domain and searched cross-domain with the default engine, as `analyze` does. A hit is any
labelled analog (grade 1 or 2); the strong-only MRR uses grade 2 labels only.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional, Tuple

from knowledge_base import load_systems, load_domains
from knowledge_base.loader import data_dir
from intelligence.domain_engine import DomainRegistry
from intelligence.analogy_engine import AnalogyEngine
from intelligence.perception import perceive_text
from intelligence.structural_model import build_model

PROBE = os.path.join(data_dir(), "benchmark_problems", "match_probe_dev.json")
NOTE = ("NOTE: match probe set is a development set (author labelled, no independent review, 24 problems). "
        "It guides ranking changes and is not an accuracy estimate.")


def load_probe(path: Optional[str] = None) -> dict:
    with open(path or PROBE) as f:
        return json.load(f)


def _rank(ranked: List[str], wanted) -> Optional[int]:
    for i, sid in enumerate(ranked, 1):
        if sid in wanted:
            return i
    return None


def run(doc: Optional[dict] = None, engine: Optional[AnalogyEngine] = None) -> Tuple[List[dict], Dict[str, float]]:
    doc = doc or load_probe()
    eng = engine or AnalogyEngine(load_systems(), DomainRegistry(load_domains()))
    rows = []
    for it in doc["items"]:
        problem = perceive_text(it["text"], it["title"]).problem
        model = build_model(problem, it["domain"])
        rep = eng.search(model, it["domain"], top_n=len(eng.systems), cross_domain_only=True)
        ranked = [m.system_id for m in rep.matches]
        grades = {l["system_id"]: l["grade"] for l in it["labels"]}
        any_rank = _rank(ranked, set(grades))
        strong = {s for s, g in grades.items() if g == 2}
        strong_rank = _rank(ranked, strong)
        rows.append({"id": it["id"], "rank": any_rank, "strong_rank": strong_rank, "top3": ranked[:3],
                     "top_strength": rep.matches[0].strength if rep.matches else None,
                     "top_correct": bool(ranked) and ranked[0] in grades})
    n = len(rows)

    def rr(r: Optional[int]) -> float:
        return 1.0 / r if r else 0.0
    summary = {"queries": n,
               "hit_at_1": round(sum(1 for r in rows if r["rank"] == 1) / n, 4),
               "hit_at_3": round(sum(1 for r in rows if r["rank"] and r["rank"] <= 3) / n, 4),
               "mrr": round(sum(rr(r["rank"]) for r in rows) / n, 4),
               "mrr_strong": round(sum(rr(r["strong_rank"]) for r in rows) / n, 4),
               "label_status": doc.get("label_status"), "independent_review": doc.get("independent_review")}
    return rows, summary
