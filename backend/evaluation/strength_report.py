"""Precision per match strength label: how often a match carrying a label is a correct one.

A label's meaning here is narrow: of the matches that got this label, how many were the labelled analog. Samples:
- probe: the top match for each problem in match_probe_dev.json (24 everyday-prose problems, author labelled). A top
  match is correct when it is any labelled analog (grade 1 or 2).
- tuning: for each of the 7 pairs in benchmarks.json, the positive (correct) and its lookalike and rewired-control
  negatives (wrong), scored by the engine with the full candidate list as the benchmark does.
Both are development data, used to choose the thresholds in analogy_engine.strength. Samples are small and the two
differ in kind (prose perceived by the engine against hand-written graphs), so counts are reported with every rate.

validation_aggregate() does the same for the frozen validation probe and returns counts per label only: no problem
ids, no per-problem rows. It is for reporting and must not be used to tune.
"""
from __future__ import annotations

from typing import Dict, List

from knowledge_base import load_systems, load_domains, load_benchmarks
from knowledge_base.loader import make_rewired_control
from intelligence.schemas import Problem, System
from intelligence.domain_engine import DomainRegistry
from intelligence.analogy_engine import AnalogyEngine
from intelligence.structural_model import build_model
from intelligence.fingerprint import compute_fingerprint

from . import match_probe_dev

LABELS = ("strong", "moderate", "weak")
NOTE = ("NOTE: precision per label on small development samples; thresholds were chosen from them, so these rates "
        "are optimistic. Not an accuracy estimate.")


def tuning_samples() -> List[dict]:
    """One row per tuning-pair candidate: label, whether it is the positive, and the strength inputs."""
    bench, seed = load_benchmarks(), load_systems()
    domains = DomainRegistry(load_domains())
    rows = []
    for pair in bench["pairs"]:
        q = pair["query"]
        problem = Problem.from_dict({k: q[k] for k in ("id", "title", "statement", "goal", "graph", "constraints")})
        pos = next(s for s in seed if s.id == pair["positive"])
        negs = [System.from_dict(d) for d in pair["lookalikes"]] + [make_rewired_control(pos)]
        eng = AnalogyEngine(seed + negs, domains)
        qm = build_model(problem, q["domain"])
        fq = compute_fingerprint(qm, eng.idf)
        for s in [pos] + negs:
            m = eng.score_pair(qm, fq, eng.models[s.id], eng.fps[s.id], q["domain"])
            rows.append({"query": q["id"], "system": s.id, "correct": s.id == pos.id, "strength": m.strength,
                         "score": m.score})
    return rows


def probe_samples() -> List[dict]:
    rows, _ = match_probe_dev.run()
    return [{"id": r["id"], "correct": r["top_correct"], "strength": r["top_strength"]} for r in rows if r["top_strength"]]


def per_label(rows: List[dict]) -> Dict[str, dict]:
    out = {}
    for lab in LABELS:
        got = [r for r in rows if r["strength"] == lab]
        right = sum(1 for r in got if r["correct"])
        out[lab] = {"n": len(got), "correct": right, "precision": round(right / len(got), 4) if got else None}
    return out


def development_report() -> Dict[str, Dict[str, dict]]:
    probe, tuning = probe_samples(), tuning_samples()
    return {"probe_top_match": per_label(probe), "tuning_candidates": per_label(tuning),
            "combined": per_label(probe + tuning)}


def validation_aggregate() -> Dict[str, dict]:
    """Per label counts of top matches on the frozen validation probe. Aggregate only, report only."""
    from .validation_probe import PATH
    rows, _ = match_probe_dev.run(match_probe_dev.load_probe(PATH))
    return per_label([{"correct": r["top_correct"], "strength": r["top_strength"]} for r in rows if r["top_strength"]])
