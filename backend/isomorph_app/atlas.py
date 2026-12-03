"""Deterministic pure-Python 3D PCA projection of structural fingerprints (stdlib only).

Computes exact covariance eigendecomposition (Jacobi rotations) across the normalized structural blocks
(functional, relational, topological, dynamic, constraint) of the knowledge base and optionally projects
an active problem fingerprint into the exact same 3D subspace. No fake coordinates or hardcoded layouts.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from intelligence.analogy_engine import AnalogyEngine
from intelligence.domain_engine import DomainRegistry
from intelligence.fingerprint import compute_fingerprint
from intelligence.schemas import Fingerprint, Problem
from intelligence.structural_model import build_model

# Weights match ScoreWeights structural emphasis (excluding lexical semantic surface terms for geometry).
_BLOCK_WEIGHTS: Tuple[Tuple[str, float], ...] = (
    ("functional", math.sqrt(25.0)),
    ("relational", math.sqrt(25.0)),
    ("topological", math.sqrt(20.0)),
    ("dynamic", math.sqrt(15.0)),
    ("constraint", math.sqrt(10.0)),
)


def _l2_normalize(vec: Sequence[float]) -> List[float]:
    n2 = sum(float(x) * float(x) for x in vec)
    if n2 <= 1e-18:
        return [0.0 for _ in vec]
    inv = 1.0 / math.sqrt(n2)
    return [float(x) * inv for x in vec]


def fingerprint_vector(fp: Fingerprint) -> List[float]:
    """Build a deterministic weighted structural feature vector from a Fingerprint."""
    out: List[float] = []
    for attr, weight in _BLOCK_WEIGHTS:
        unit = _l2_normalize(getattr(fp, attr))
        out.extend(v * weight for v in unit)
    return out


def jacobi_top_eigenvectors(mat: List[List[float]], k: int = 3, max_iter: int = 80) -> Tuple[List[float], List[List[float]]]:
    """Symmetric Jacobi eigenvalue decomposition returning top-k (eigenvalues, eigenvectors)."""
    d = len(mat)
    if d == 0:
        return [], []
    a = [row[:] for row in mat]
    v = [[1.0 if i == j else 0.0 for j in range(d)] for i in range(d)]

    for _ in range(max_iter * max(1, d)):
        # Find largest strictly off-diagonal magnitude
        p, q, best = 0, 0, 0.0
        for i in range(d):
            row = a[i]
            for j in range(i + 1, d):
                val = abs(row[j])
                if val > best:
                    best, p, q = val, i, j
        if best <= 1e-12:
            break
        app, aqq, apq = a[p][p], a[q][q], a[p][q]
        tau = (aqq - app) / (2.0 * apq)
        t = (1.0 / (tau + math.sqrt(1.0 + tau * tau))) if tau >= 0.0 else (-1.0 / (-tau + math.sqrt(1.0 + tau * tau)))
        c = 1.0 / math.sqrt(1.0 + t * t)
        s = t * c
        a[p][p] = app - t * apq
        a[q][q] = aqq + t * apq
        a[p][q] = a[q][p] = 0.0
        for r in range(d):
            if r == p or r == q:
                continue
            arp, arq = a[r][p], a[r][q]
            a[r][p] = a[p][r] = c * arp - s * arq
            a[r][q] = a[q][r] = s * arp + c * arq
        for r in range(d):
            vrp, vrq = v[r][p], v[r][q]
            v[r][p] = c * vrp - s * vrq
            v[r][q] = s * vrp + c * vrq

    pairs = sorted(((a[i][i], [v[r][i] for r in range(d)]) for i in range(d)), key=lambda x: -x[0])
    vals: List[float] = []
    vecs: List[List[float]] = []
    for val, vec in pairs[:k]:
        # Canonical sign: largest magnitude entry is non-negative so axes never flip across platforms
        dom = max(vec, key=abs)
        if dom < 0:
            vec = [-x for x in vec]
        vals.append(max(0.0, val))
        vecs.append(vec)
    return vals, vecs


def pca_project_3d(vectors: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """Compute exact 3D PCA projection for N x D feature matrix."""
    n = len(vectors)
    if n == 0:
        return {"coords": [], "mean": [], "components": [], "explained_variance_ratio": [0.0, 0.0, 0.0]}
    d = len(vectors[0])
    mean = [sum(vectors[i][j] for i in range(n)) / n for j in range(d)]
    centered = [[vectors[i][j] - mean[j] for j in range(d)] for i in range(n)]

    cov = [[0.0] * d for _ in range(d)]
    denom = float(max(1, n - 1))
    for i in range(d):
        for j in range(i, d):
            s = sum(centered[r][i] * centered[r][j] for r in range(n)) / denom
            cov[i][j] = cov[j][i] = s

    total_var = sum(cov[i][i] for i in range(d))
    eigvals, comps = jacobi_top_eigenvectors(cov, k=3)
    while len(comps) < 3:
        eigvals.append(0.0)
        comps.append([0.0] * d)

    coords = [
        [round(sum(centered[r][j] * comps[ax][j] for j in range(d)), 5) for ax in range(3)]
        for r in range(n)
    ]
    ratios = [round(ev / total_var, 4) if total_var > 1e-12 else 0.0 for ev in eigvals[:3]]
    return {"coords": coords, "mean": mean, "components": comps, "explained_variance_ratio": ratios}


def project_vector(vec: Sequence[float], mean: Sequence[float], components: Sequence[Sequence[float]]) -> List[float]:
    return [round(sum((float(vec[j]) - float(mean[j])) * comp[j] for j in range(len(mean))), 5) for comp in components]


_BASE_CACHE: Dict[Tuple[Any, ...], Dict[str, Any]] = {}


def _base_atlas(systems: Sequence[Any], domains: DomainRegistry) -> Dict[str, Any]:
    engine = AnalogyEngine(systems, domains)
    ordered = sorted(systems, key=lambda s: s.id)
    key = tuple((s.id, engine.fps[s.id].hash) for s in ordered)
    cached = _BASE_CACHE.get(key)
    if cached is not None:
        return cached
    vecs = [fingerprint_vector(engine.fps[s.id]) for s in ordered]
    pca = pca_project_3d(vecs)

    items = []
    for s, xyz in zip(ordered, pca["coords"]):
        fp = engine.fps[s.id]
        items.append({
            "id": s.id,
            "name": s.name,
            "domain": s.domain,
            "kind": s.kind,
            "dynamics": list(s.dynamics),
            "behaviours": list(s.behaviours),
            "provenance_class": s.provenance_class,
            "nodes": len(s.graph.nodes),
            "edges": len(s.graph.edges),
            "summary": s.summary,
            "coords": xyz,
            "fingerprint_hash": fp.hash,
        })
    res = {"pca": pca, "items": items}
    _BASE_CACHE[key] = res
    return res


def extract_run_payload(run: Any) -> Optional[dict]:
    """Extract problem dict, query_domain and matches from a discovery Run object."""
    if run is None:
        return None
    stages = getattr(run, "stages", None) or {}
    problem_dict = None
    query_domain = None
    for st_name in ("structural_modeling", "perception"):
        st = stages.get(st_name)
        out = getattr(st, "output", None) if st is not None else None
        if isinstance(out, dict):
            if problem_dict is None and isinstance(out.get("problem"), dict):
                problem_dict = out["problem"]
            if query_domain is None and isinstance(out.get("domain"), str):
                query_domain = out["domain"]
            if query_domain is None and isinstance(out.get("query_domain"), str):
                query_domain = out["query_domain"]
    sm = stages.get("structural_matching")
    sm_out = (getattr(sm, "output", None) or {}) if sm is not None else {}
    if query_domain is None and isinstance(sm_out.get("query_domain"), str):
        query_domain = sm_out["query_domain"]
    matches = sm_out.get("matches") or []
    return {"id": getattr(run, "id", "active_run"), "problem": problem_dict,
            "query_domain": query_domain, "matches": matches}


def build_atlas(systems: Sequence[Any], domains: DomainRegistry, run_record: Optional[dict] = None) -> Dict[str, Any]:
    """Project all knowledge-base systems (and an optional active run) into a shared 3D structural DNA PCA space."""
    base = _base_atlas(systems, domains)
    pca = base["pca"]
    items = base["items"]

    active = None
    if run_record and run_record.get("problem"):
        prob_dict = run_record["problem"]
        prob = Problem.from_dict(prob_dict)
        qd = run_record.get("query_domain") or "engineering"
        pmodel = build_model(prob, qd)
        pfp = compute_fingerprint(pmodel)
        pvec = fingerprint_vector(pfp)
        pxyz = project_vector(pvec, pca["mean"], pca["components"])
        matches = [m.get("system_id") for m in (run_record.get("matches") or [])[:5] if m.get("system_id")]
        active = {
            "id": run_record.get("id", "active_run"),
            "title": prob.title or "Active Investigation",
            "domain": qd,
            "coords": pxyz,
            "nodes": len(prob.graph.nodes),
            "edges": len(prob.graph.edges),
            "matched_ids": matches,
            "fingerprint_hash": pfp.hash,
        }

    return {
        "provenance": "computation",
        "method": ("Exact Jacobi eigendecomposition of covariance across normalized structural fingerprint blocks "
                   "(functional, relational, topological, dynamic, constraint)"),
        "axes": {"labels": ["PC1", "PC2", "PC3"], "explained_variance_ratio": pca["explained_variance_ratio"]},
        "count": len(items),
        "items": items,
        "active_run": active,
    }
