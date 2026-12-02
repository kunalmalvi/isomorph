"""Development-set evaluation for perception entity extraction and domain detection.

data/benchmark_problems/perception_dev.json is the TUNING set for phase 14 work (author-written, see
docs/perception-dev-labelling.md). The frozen held-out set (perception_heldout.json) is evaluated separately by
evaluation.perception and must not be used for tuning.

Entity metrics (perceived graph nodes against gold entities, every word compared in singular form):
- strict recall: gold entities whose phrase or an alias equals a perceived node's label or span.
- lenient recall: as strict, or the head (last) word is equal (the held-out rule).
- precision: perceived nodes that match a gold entity (strict or lenient, phrase or alias) or an optional phrase,
  over all perceived nodes. Gold entities in this set are meant to be exhaustive, so a perceived node that matches
  nothing is counted as junk.
- duplicates: gold entities that more than one perceived node is assigned to (each node goes to its best gold).

Domain metrics: top-1 accuracy against the gold domain, acceptable accuracy (gold or acceptable_domains), and the
same two split by the classifier's confidence flag.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Dict, List, Optional

from knowledge_base.loader import data_dir

DEV = os.path.join(data_dir(), "benchmark_problems", "perception_dev.json")


def _sing(w: str) -> str:
    w = w.lower()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("ches", "shes", "xes", "sses")) and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        return w[:-1]
    return w


def _words(phrase: str) -> List[str]:
    return [_sing(w) for w in phrase.replace("-", " ").lower().split() if w]


def _node_forms(n) -> List[List[str]]:
    forms = [_words(n.label)]
    if n.span:
        forms.append(_words(n.span))
    for a in (n.attrs or {}).get("aliases", []) or []:
        forms.append(_words(a))
    return [f for f in forms if f]


def _assign(n, gold: List[dict]) -> Optional[int]:
    """Index of the gold entity this node stands for: exact form first, then head word; None if no match."""
    forms = _node_forms(n)
    for k, g in enumerate(gold):
        gforms = [_words(g["phrase"])] + [_words(a) for a in g.get("aliases", [])]
        if any(f == gf for f in forms for gf in gforms):
            return k
    for k, g in enumerate(gold):
        gforms = [_words(g["phrase"])] + [_words(a) for a in g.get("aliases", [])]
        if any(f[-1] == gf[-1] for f in forms[:2] for gf in gforms if gf):
            return k
    return None


def load_dev(path: Optional[str] = None) -> dict:
    with open(path or DEV, encoding="utf-8") as fh:
        return json.load(fh)


def evaluate_entities(perceive: Callable, path: Optional[str] = None) -> dict:
    data = load_dev(path)
    gold_total = strict = lenient = 0
    perceived = correct = dup = 0
    per_problem = []
    for p in data["problems"]:
        res = perceive(p["text"], p["id"])
        nodes = [n for n in res.problem.graph.nodes if n.kind == "entity"]
        gold = p["entities"]
        opt = [_words(o) for o in p.get("optional", [])]
        assigned: Dict[int, List[str]] = {}
        junk = []
        for n in nodes:
            perceived += 1
            k = _assign(n, gold)
            if k is not None:
                assigned.setdefault(k, []).append(n.label)
                correct += 1
            elif any(f == o for f in _node_forms(n) for o in opt):
                correct += 1
            else:
                junk.append(n.label)
        missed = []
        for k, g in enumerate(gold):
            gold_total += 1
            gforms = [_words(g["phrase"])] + [_words(a) for a in g.get("aliases", [])]
            exact = any(f == gf for n in nodes for f in _node_forms(n) for gf in gforms)
            strict += exact
            if k in assigned:
                lenient += 1
            else:
                missed.append(g["phrase"])
            if len(assigned.get(k, [])) > 1:
                dup += 1
        per_problem.append({"id": p["id"], "junk": junk, "missed": missed,
                            "duplicates": {gold[k]["phrase"]: v for k, v in assigned.items() if len(v) > 1}})
    return {"problems": len(data["problems"]), "gold_entities": gold_total, "perceived_entities": perceived,
            "strict_recall": round(strict / gold_total, 4), "lenient_recall": round(lenient / gold_total, 4),
            "precision": round(correct / max(perceived, 1), 4), "junk_entities": perceived - correct,
            "duplicate_gold": dup, "per_problem": per_problem}


def evaluate_domains(detect: Callable, path: Optional[str] = None) -> dict:
    """detect(text) -> dict with at least 'domain' and 'low_confidence' (DomainRegistry.domain_detection), or a
    plain domain id string (older detect_domain; low_confidence is then unknown)."""
    data = load_dev(path)
    n = exact = acceptable = 0
    buckets = {"high": [0, 0, 0], "low": [0, 0, 0]}  # count, exact, acceptable
    rows = []
    for p in data["problems"]:
        out = detect(p["text"])
        if isinstance(out, str):
            out = {"domain": out, "low_confidence": None}
        d = out["domain"]
        ok = d == p["domain"]
        acc = ok or d in p.get("acceptable_domains", [])
        n += 1
        exact += ok
        acceptable += acc
        if out.get("low_confidence") is not None:
            b = buckets["low" if out["low_confidence"] else "high"]
            b[0] += 1
            b[1] += ok
            b[2] += acc
        rows.append({"id": p["id"], "gold": p["domain"], "predicted": d, "exact": ok, "acceptable": acc,
                     "low_confidence": out.get("low_confidence"), "runner_up": out.get("runner_up"),
                     "confidence": out.get("confidence")})
    def share(a, b):
        return round(a / b, 4) if b else None
    return {"problems": n, "exact_accuracy": share(exact, n), "acceptable_accuracy": share(acceptable, n),
            "high_confidence": {"count": buckets["high"][0], "exact": share(buckets["high"][1], buckets["high"][0]),
                                "acceptable": share(buckets["high"][2], buckets["high"][0])},
            "low_confidence": {"count": buckets["low"][0], "exact": share(buckets["low"][1], buckets["low"][0]),
                               "acceptable": share(buckets["low"][2], buckets["low"][0])},
            "rows": rows}
