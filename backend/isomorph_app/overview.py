"""Read-only summaries for the bundled UI: home page counts, recent investigations, the featured isomorphism and
fingerprint glyph features. Everything here is read from stored stage outputs or the knowledge engine's existing
fingerprints. Nothing is recomputed, scored or estimated, and missing data is reported as null, never filled in.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from intelligence.analogy_engine.strength import MIN_NODE_COVERAGE, MIN_PAIRS, MIN_RELATIONS_KEPT
from intelligence.fingerprint.service import FINGERPRINT_VERSION
from intelligence.schemas import CONSTRAINT_TAGS, DYNAMICS_TAGS, ROLES

# The 12 topological features of fingerprint version 1, in vector order (see intelligence/fingerprint/service.py,
# topological_features). Each is already in [0, 1]: counts use a saturating map x / (x + k).
TOPOLOGICAL_FEATURES = (
    ("nodes", "elements, n/(n+8)"), ("edges", "relationships, e/(e+10)"), ("density", "graph density"),
    ("mean_degree", "mean degree, d/(d+3)"), ("max_out_degree", "largest out-degree, d/(d+3)"),
    ("max_in_degree", "largest in-degree, d/(d+3)"), ("cycles", "cycles, c/(c+3)"),
    ("negative_loops", "balancing loops, c/(c+2)"), ("positive_loops", "reinforcing loops, c/(c+2)"),
    ("depth", "longest path depth, d/(d+4)"), ("max_betweenness", "highest betweenness"),
    ("motifs", "feed-forward and bi-fan motifs, m/(m+2)"),
)
OUTCOMES = ("supported", "refuted", "inconclusive", "untested")
# A top match is called weak for the home page's featured panel when its recorded mapping is thin. These are plain
# reading thresholds on the stored mapping, not scores: under 30 percent of the problem's elements mapped, fewer than
# two element pairs, or no relationship carried over.
# The constants live with the engine's strength label so both use one rule.
FEATURE_MIN_NODE_COVERAGE = MIN_NODE_COVERAGE
FEATURE_MIN_PAIRS = MIN_PAIRS
FEATURE_MIN_RELATIONS_KEPT = MIN_RELATIONS_KEPT


def fingerprint_schema() -> dict:
    """Names and order of the fingerprint parts the glyph draws, so every glyph puts a feature at the same angle."""
    return {"version": FINGERPRINT_VERSION,
            "topological": [{"name": n, "description": d} for n, d in TOPOLOGICAL_FEATURES],
            "dynamics": list(DYNAMICS_TAGS), "constraints": list(CONSTRAINT_TAGS), "roles": list(ROLES)}


def glyph_features(fp: dict, metrics: Optional[dict] = None) -> Optional[dict]:
    """Glyph input from a stored fingerprint dict (Fingerprint.to_dict()) and optional raw graph metrics.

    topological: the 12 values as stored. dynamics / constraints: names of the tags whose indicator is 1.
    roles: role shares (first len(ROLES) values of the functional part). nodes / edges / cycles: raw counts when the
    metrics are known, else null.
    """
    if not fp or len(fp.get("topological") or []) != len(TOPOLOGICAL_FEATURES):
        return None
    dyn, con, fun = fp.get("dynamic") or [], fp.get("constraint") or [], fp.get("functional") or []
    m = metrics or {}
    return {"version": fp.get("schema_version", FINGERPRINT_VERSION),
            "topological": [round(float(x), 6) for x in fp["topological"]],
            "dynamics": [t for t, x in zip(DYNAMICS_TAGS, dyn) if x],
            "constraints": [t for t, x in zip(CONSTRAINT_TAGS, con) if x],
            "roles": {r: round(float(x), 6) for r, x in zip(ROLES, fun[:len(ROLES)]) if x},
            "nodes": m.get("node_count"), "edges": m.get("edge_count"), "cycles": m.get("cycle_count"),
            "hash": (fp.get("hash") or "")[:12]}


def system_glyph(engine, system_id: str) -> Optional[dict]:
    fp = engine.fps.get(system_id)
    if fp is None:
        return None
    return glyph_features(fp.to_dict(), engine.models[system_id].metrics)


def _done(run, name: str) -> Optional[dict]:
    st = run.stages.get(name)
    return st.output if st is not None and st.status == "done" and isinstance(st.output, dict) else None


def _title(run) -> str:
    inp = run.input or {}
    if inp.get("title"):
        return inp["title"]
    t = (inp.get("text") or (inp.get("problem") or {}).get("statement") or "").strip()
    return (t[:70] + "...") if len(t) > 70 else (t or "Untitled investigation")


def _graph(g: dict) -> dict:
    return {"nodes": [{"id": n["id"], "label": n.get("label") or n["id"], "role": n.get("role")} for n in g.get("nodes", [])],
            "edges": [{"id": e["id"], "source": e["source"], "target": e["target"], "relation": e.get("relation")}
                      for e in g.get("edges", [])]}


def _domain_info(ext: Optional[dict]) -> Optional[dict]:
    det = (ext or {}).get("domain_detection")
    if not det:
        return None
    return {"domain": det.get("domain"), "confidence": det.get("confidence"), "low_confidence": bool(det.get("low_confidence")),
            "runner_up": (det.get("runner_up") or {}).get("domain"), "also_plausible": list(det.get("also_plausible") or []),
            "forced": det.get("forced"), "note": det.get("note")}


def mapping_strength(mapping: Optional[dict], problem_edges: int) -> dict:
    """How much of the problem the top match's recorded mapping covers, and why it counts as weak if it does."""
    mp = mapping or {}
    pairs = len(mp.get("node_pairs") or [])
    kept = sum(1 for e in (mp.get("edge_pairs") or []) if e.get("status") == "preserved")  # as the UI's "relations kept"
    cov = float(mp.get("node_coverage") or 0.0)
    reasons = []
    if pairs < FEATURE_MIN_PAIRS:
        reasons.append(f"only {pairs} element pair{'s' if pairs != 1 else ''} mapped")
    if cov < FEATURE_MIN_NODE_COVERAGE:
        reasons.append(f"{cov:.0%} of the problem's elements mapped")
    if kept < FEATURE_MIN_RELATIONS_KEPT:
        reasons.append(f"no relationship carried over (0 of {problem_edges})")
    return {"weak": bool(reasons), "reasons": reasons, "node_pairs": pairs, "node_coverage": round(cov, 4),
            "relations_kept": kept, "problem_relations": problem_edges}


def run_summary(run) -> dict:
    """One investigation as the home page lists it. Fields are null when the producing stage has not finished."""
    ext, dna = _done(run, "structural_extraction"), _done(run, "structural_dna")
    match, val = _done(run, "structural_matching"), _done(run, "validation")
    top = None
    if match and match.get("matches"):
        m = match["matches"][0]
        top = {"system_id": m["system_id"], "system_name": m["system_name"], "domain": m["domain"], "score": m["score"]}
    outcomes = None
    if val is not None:
        vs = val.get("validations") or []
        outcomes = {o: sum(1 for v in vs if v.get("outcome") == o) for o in OUTCOMES}
        outcomes["simulated"] = sum(1 for v in vs if v.get("method") not in (None, "none"))
    stages = list(run.stages.values())
    return {"id": run.id, "title": _title(run), "status": run.status, "created_at": run.created_at,
            "stages_done": sum(1 for s in stages if s.status == "done"), "stages_total": len(stages),
            "query_domain": ext.get("query_domain") if ext else None, "domain": _domain_info(ext),
            "glyph": glyph_features(dna["fingerprint"], (ext or {}).get("model", {}).get("metrics")) if dna else None,
            "top_match": top, "outcomes": outcomes}


def featured(run, kb) -> Optional[dict]:
    """Problem structure, the top analog's structure and the recorded mapping between them, for a finished run."""
    ext, match = _done(run, "structural_extraction"), _done(run, "structural_matching")
    if not ext or not match or not match.get("matches"):
        return None
    m = match["matches"][0]
    system = kb.by_id.get(m["system_id"])
    if system is None:
        return None
    mp = m.get("mapping") or {}
    edges = len(ext["model"]["graph"].get("edges", []))
    return {"run_id": run.id, "title": _title(run), "query_domain": ext.get("query_domain"), "domain": _domain_info(ext),
            "strength": mapping_strength(mp, edges),
            "problem_graph": _graph(ext["model"]["graph"]), "analog_graph": _graph(system.to_dict()["graph"]),
            "match": {"system_id": m["system_id"], "system_name": m["system_name"], "domain": m["domain"], "score": m["score"],
                      "mapping": {k: mp.get(k) for k in ("node_pairs", "edge_pairs", "unmapped_source", "unmapped_target",
                                                         "node_coverage", "edge_f1", "confidence")}}}


def choose_featured(runs: List, summaries: List[dict], kb) -> Optional[dict]:
    """The featured finding: the newest finished run, unless its top match is weak (see mapping_strength).

    - newest run meaningful: feature it (selection.kind 'latest').
    - newest run weak and an older finished run has a meaningful mapping: feature that one and name the newest run and
      why it was passed over (kind 'latest_weak_older_shown').
    - every finished run weak: feature the newest one anyway, marked weak with the reasons (kind 'latest_weak').
    Weak results are never hidden: the newest run is always named, and its own page is unchanged."""
    cands = []
    for r, s in zip(runs, summaries):
        if r.status != "done":
            continue
        f = featured(r, kb)
        if f:
            f["summary"] = s
            cands.append(f)
    if not cands:
        return None
    latest = cands[0]
    if not latest["strength"]["weak"]:
        latest["selection"] = {"kind": "latest", "latest": None,
                               "reason": "The newest finished investigation; its top match maps enough of the problem to show."}
        return latest
    older = next((f for f in cands[1:] if not f["strength"]["weak"]), None)
    passed = {"run_id": latest["run_id"], "title": latest["title"], "system_name": latest["match"]["system_name"],
              "score": latest["match"]["score"], "reasons": latest["strength"]["reasons"]}
    if older is not None:
        older["selection"] = {"kind": "latest_weak_older_shown", "latest": passed,
                              "reason": (f"The newest investigation, '{latest['title']}', has only a weak top match "
                                         f"({latest['match']['system_name']}: " + "; ".join(latest["strength"]["reasons"]) +
                                         "). This panel shows the most recent investigation whose top match maps a meaningful part of its problem.")}
        return older
    latest["selection"] = {"kind": "latest_weak", "latest": passed,
                           "reason": ("No finished investigation has a top match with a meaningful mapping. This is the newest "
                                      "one, and its top match is weak: " + "; ".join(latest["strength"]["reasons"]) + ".")}
    return latest


def overview(store, kb, recent: int = 8) -> dict:
    """Counts over every stored investigation, the most recent ones, and the featured isomorphism.

    counts.hypotheses: outcomes of finished validation stages (a run whose validation has not finished adds nothing).
    counts.experiments: hypotheses simulated with a fitted model (validation method other than "none").
    """
    by_status: Dict[str, int] = {}
    hyp = {o: 0 for o in OUTCOMES}
    experiments = 0
    runs: List = []
    for rid in store.all_ids():
        run = store.get(rid)
        if run is None:
            continue
        runs.append(run)
        by_status[run.status] = by_status.get(run.status, 0) + 1
    runs.sort(key=lambda r: (-r.created_at, r.id))
    summaries = [run_summary(r) for r in runs]
    for s in summaries:
        for o in OUTCOMES:
            hyp[o] += (s["outcomes"] or {}).get(o, 0)
        experiments += (s["outcomes"] or {}).get("simulated", 0)
    feat = choose_featured(runs, summaries, kb)
    return {"counts": {"investigations": len(runs), "by_status": by_status, "hypotheses": dict(hyp, total=sum(hyp.values())),
                       "experiments": experiments},
            "recent": summaries[:recent], "featured": feat}
