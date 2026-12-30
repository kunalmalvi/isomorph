"""Role- and relation-constrained mapping between two typed graphs.

Method (similarity flooding style, deterministic):
1. Candidate pairs only where roles are compatible (equal role 1.0, same role family 0.5, missing role 0.3) and
   entity kinds agree. Incompatible pairs are never candidates; their counts are reported in `excluded_counts`.
2. Iteratively refine pair score S(a,b) = compat(a,b) * (0.25 + 0.75 * N(a,b)) where N is the mean of an
   out-neighbourhood and an in-neighbourhood term. For each incident edge of a the best matching edge of b is
   found (relation equal 1.0, different relation with same sign 0.3, otherwise 0), weighted by the current score
   of the neighbour pair, summed and divided by max(degree(a), degree(b)). Nodes with equal (zero) degree match
   fully on that side. Scores are damped with the previous round.
3. Pairs whose relationships disagree are rejected before assignment: if both elements have relationships, at least
   one outgoing (or incoming) relation must have a same-sign outgoing (or incoming) counterpart; if one has none, only
   an exact role match is kept. Rejections are listed in `rejected_pairs` with the reason.
4. Exact maximum-weight one-to-one assignment (Kuhn-Munkres / Hungarian algorithm). Mapping is injective.
5. Edges: preserved (same relation between mapped endpoints), modified (different relation or reversed
   direction), lost (source edge with no counterpart or unmapped endpoint).

Confidence = 0.3 * mean node pair score + 0.4 * weighted edge recall + 0.3 * node coverage of the source graph.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..schemas import Graph, ROLE_FAMILIES, RELATIONS

CONFIDENCE_FORMULA = ("confidence = 0.3*mean_pair_score + 0.4*weighted_edge_recall + 0.3*node_coverage "
                      "(preserved edge = 1.0, modified same sign = 0.4, modified other = 0.2)")
MIN_PAIR_SCORE = 0.15


def role_compat(ra: Optional[str], rb: Optional[str]) -> float:
    if ra is None or rb is None:
        return 0.45
    if ra == rb:
        return 1.0
    if ROLE_FAMILIES.get(ra) is not None and ROLE_FAMILIES.get(ra) == ROLE_FAMILIES.get(rb):
        return 0.5
    return 0.0


def relation_compat(ra: str, rb: str) -> float:
    if ra == rb:
        return 1.0
    if ra in RELATIONS and rb in RELATIONS and RELATIONS[ra] == RELATIONS[rb]:
        return 0.45
    return 0.0


@dataclass
class Mapping:
    node_pairs: List[Tuple[str, str, float]] = field(default_factory=list)
    edge_pairs: List[dict] = field(default_factory=list)  # preserved and modified
    lost_edges: List[dict] = field(default_factory=list)
    unmatched_target_edges: List[str] = field(default_factory=list)
    unmapped_source: List[str] = field(default_factory=list)
    unmapped_target: List[str] = field(default_factory=list)
    confidence: float = 0.0
    edge_recall: float = 0.0
    edge_precision: float = 0.0
    edge_f1: float = 0.0
    node_coverage: float = 0.0
    mean_pair_score: float = 0.0
    formula: str = CONFIDENCE_FORMULA
    rejected_pairs: List[dict] = field(default_factory=list)  # role compatible but unanchored, with reason
    excluded_counts: Dict[str, int] = field(default_factory=dict)  # pairs never considered: role or kind incompatible

    @property
    def preserved(self) -> List[dict]:
        return [e for e in self.edge_pairs if e["status"] == "preserved"]

    @property
    def modified(self) -> List[dict]:
        return [e for e in self.edge_pairs if e["status"] == "modified"]

    def pair_dict(self) -> Dict[str, str]:
        return {s: t for s, t, _ in self.node_pairs}

    def to_dict(self) -> dict:
        return {"node_pairs": [list(p) for p in self.node_pairs], "edge_pairs": self.edge_pairs,
                "lost_edges": self.lost_edges, "unmatched_target_edges": self.unmatched_target_edges,
                "unmapped_source": self.unmapped_source, "unmapped_target": self.unmapped_target,
                "confidence": self.confidence, "edge_recall": self.edge_recall,
                "edge_precision": self.edge_precision, "edge_f1": self.edge_f1,
                "node_coverage": self.node_coverage, "formula": self.formula,
                "rejected_pairs": self.rejected_pairs, "excluded_counts": self.excluded_counts}


def candidate_compat(src: Graph, tgt: Graph, counts: Optional[Dict[str, int]] = None) -> Dict[Tuple[str, str], float]:
    """Role compatibility of every node pair, dropping pairs with incompatible roles or different entity kinds."""
    out: Dict[Tuple[str, str], float] = {}
    role_x = kind_x = 0
    for a in src.nodes:
        for b in tgt.nodes:
            if a.kind and b.kind and a.kind != b.kind:
                kind_x += 1
                continue
            c = role_compat(a.role, b.role)
            if c <= 0:
                role_x += 1
                continue
            out[(a.id, b.id)] = c
    if counts is not None:
        counts.update(role_incompatible=role_x, kind_incompatible=kind_x)
    return out


def _incident(g: Graph):
    out = {n.id: [] for n in g.nodes}
    inc = {n.id: [] for n in g.nodes}
    for e in g.edges:
        if e.source in out and e.target in inc:
            out[e.source].append(e)
            inc[e.target].append(e)
    return out, inc


def pair_scores(src: Graph, tgt: Graph, iterations: int = 6) -> Dict[Tuple[str, str], float]:
    s_out, s_in = _incident(src)
    t_out, t_in = _incident(tgt)
    compat = candidate_compat(src, tgt)
    score = dict(compat)

    def side(a, b, ea, eb, forward):
        da, db = len(ea[a]), len(eb[b])
        if da == 0 and db == 0:
            return 1.0
        if da == 0 or db == 0:
            return 0.0
        tot = 0.0
        for x in ea[a]:
            xn = x.target if forward else x.source
            best = 0.0
            for y in eb[b]:
                yn = y.target if forward else y.source
                best = max(best, relation_compat(x.relation, y.relation) * score.get((xn, yn), 0.0))
            tot += best
        return tot / max(da, db)

    for _ in range(iterations):
        new = {}
        for (a, b), c in compat.items():
            nb = 0.5 * side(a, b, s_out, t_out, True) + 0.5 * side(a, b, s_in, t_in, False)
            new[(a, b)] = 0.5 * score[(a, b)] + 0.5 * c * (0.25 + 0.75 * nb)
        score = new
    return score


def optimal_assignment(ranked, min_score: float, banned: set) -> List[Tuple[str, str, float]]:
    """Exact maximum-weight injective assignment (Kuhn-Munkres / Hungarian algorithm, pure stdlib).

    Considers only pairs with score >= min_score and not in `banned`. Deterministic tie-breaking prefers higher-ranked
    pairs by (score desc, source_id asc, target_id asc). Pads the cost matrix to square with zero-weight dummy edges so
    unmatched nodes are allowed without forcing poor assignments."""
    edges: Dict[Tuple[str, str], float] = {}
    src_set, tgt_set = set(), set()
    for (a, b), sc in ranked:
        if sc < min_score or (a, b) in banned:
            continue
        edges[(a, b)] = sc
        src_set.add(a)
        tgt_set.add(b)
    if not edges:
        return []
    srcs = sorted(src_set)
    tgts = sorted(tgt_set)
    ns, nt = len(srcs), len(tgts)
    size = max(ns, nt)
    # Build square profit matrix (1-indexed for standard Kuhn-Munkres potentials).
    # Tiny deterministic tie-break guarantees identical outputs across runs without altering scores.
    scale = 1e-12
    profit = [[0.0] * (size + 1) for _ in range(size + 1)]
    for i, a in enumerate(srcs, 1):
        for j, b in enumerate(tgts, 1):
            w = edges.get((a, b))
            if w is not None:
                tb = (size - i) * size + (size - j)
                profit[i][j] = w + tb * scale
    u = [0.0] * (size + 1)
    v = [0.0] * (size + 1)
    p = [0] * (size + 1)
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, size + 1):
                if not used[j]:
                    cur = -profit[i0][j] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    pairs: List[Tuple[str, str, float]] = []
    for j in range(1, nt + 1):
        i = p[j]
        if 1 <= i <= ns:
            key = (srcs[i - 1], tgts[j - 1])
            sc = edges.get(key)
            if sc is not None:
                pairs.append((key[0], key[1], round(sc, 6)))
    return pairs


def _greedy(ranked, min_score: float, banned: set) -> List[Tuple[str, str, float]]:
    used_s, used_t, pairs = set(), set(), []
    for (a, b), sc in ranked:
        if sc < min_score or a in used_s or b in used_t or (a, b) in banned:
            continue
        used_s.add(a)
        used_t.add(b)
        pairs.append((a, b, round(sc, 6)))
    return pairs


def _agrees(a: str, b: str, s_out, s_in, t_out, t_in, role_c: float) -> bool:
    """Local structural agreement of a candidate pair.

    When both elements take part in relationships, at least one relationship must agree in direction and sign:
    an outgoing edge of `a` with a same-sign outgoing edge of `b`, or the same for incoming edges. A pair whose only
    shared relation runs the other way (one element dissipates, the other is dissipated into) or has the opposite
    sign (controls versus constrains) plays a different part in its system and is rejected.
    When either element has no relationships there is no structural evidence, so only an exact role match is kept."""
    if not (s_out[a] or s_in[a]) or not (t_out[b] or t_in[b]):
        return role_c >= 1.0
    for ea, eb in ((s_out[a], t_out[b]), (s_in[a], t_in[b])):
        if any(relation_compat(x.relation, y.relation) > 0 for x in ea for y in eb):
            return True
    return False


def _edge_text(nid: str, out_edges, in_edges) -> str:
    parts = [f"{e.relation} to {e.target}" for e in out_edges[nid]] + [f"{e.relation} from {e.source}" for e in in_edges[nid]]
    return ", ".join(parts) if parts else "no relations"


def map_graphs(src: Graph, tgt: Graph, iterations: int = 6, min_score: float = MIN_PAIR_SCORE) -> Mapping:
    """Map src onto tgt. A pair is a candidate only if roles are compatible and kinds agree, and it is kept only if its
    relationships agree in direction and sign (see _agrees). Uses exact maximum-weight bipartite assignment over the
    surviving candidate pairs. Rejected pairs are recorded in `rejected_pairs` with the reason."""
    scores = pair_scores(src, tgt, iterations)
    ranked = sorted(scores.items(), key=lambda kv: (-round(kv[1], 12), kv[0][0], kv[0][1]))
    s_out, s_in = _incident(src)
    t_out, t_in = _incident(tgt)
    counts: Dict[str, int] = {}
    compat = candidate_compat(src, tgt, counts)
    rejected: List[dict] = []
    keep = []
    for (a, b), sc in ranked:
        if sc < min_score:
            continue
        if _agrees(a, b, s_out, s_in, t_out, t_in, compat.get((a, b), 0.0)):
            keep.append(((a, b), sc))
        else:
            no_edges = not (s_out[a] or s_in[a]) or not (t_out[b] or t_in[b])
            rejected.append({"source": a, "target": b, "score": round(sc, 6),
                             "reason": ((f"no relationships on one side and the roles only match at family level or are unknown")
                                        if no_edges else
                                        (f"roles are compatible but the relationships disagree: '{a}' has {_edge_text(a, s_out, s_in)}; "
                                         f"'{b}' has {_edge_text(b, t_out, t_in)}; none agrees in direction and sign"))})
    pairs = optimal_assignment(keep, min_score, set())
    # report only rejections that touch elements left unmapped or would have outranked the chosen pair
    # (at most 3 per problem element, highest score first)
    chosen = {a: sc for a, _, sc in pairs}
    per: Dict[str, int] = {}
    shown = []
    for r in rejected:
        if (r["source"] not in chosen or r["score"] > chosen[r["source"]]) and per.get(r["source"], 0) < 3:
            per[r["source"]] = per.get(r["source"], 0) + 1
            shown.append(r)
    rejected = shown
    counts["relationship_disagreement"] = sum(1 for (a, b), sc in ranked if sc >= min_score) - len(keep)
    pairs.sort()
    m = Mapping(node_pairs=pairs, rejected_pairs=rejected, excluded_counts=counts)
    pm = m.pair_dict()
    m.unmapped_source = sorted(n.id for n in src.nodes if n.id not in pm)
    inv = set(pm.values())
    m.unmapped_target = sorted(n.id for n in tgt.nodes if n.id not in inv)

    used_edges = set()
    weighted = 0.0
    for e in src.edges:
        a, b = pm.get(e.source), pm.get(e.target)
        if a is None or b is None:
            m.lost_edges.append({"source_edge": e.id, "relation": e.relation, "reason": "endpoint unmapped"})
            continue
        exact = [t for t in tgt.edges if t.source == a and t.target == b and t.relation == e.relation and t.id not in used_edges]
        if exact:
            t = exact[0]
            used_edges.add(t.id)
            weighted += 1.0
            m.edge_pairs.append({"source_edge": e.id, "target_edge": t.id, "status": "preserved",
                                 "relation": e.relation, "target_relation": t.relation})
            continue
        other = [t for t in tgt.edges if t.source == a and t.target == b and t.id not in used_edges]
        rev = [t for t in tgt.edges if t.source == b and t.target == a and t.relation == e.relation and t.id not in used_edges]
        cand = other or rev
        if cand:
            # prefer same sign
            cand.sort(key=lambda t: (relation_compat(e.relation, t.relation) == 0, t.id))
            t = cand[0]
            used_edges.add(t.id)
            same = relation_compat(e.relation, t.relation) > 0
            weighted += 0.4 if same else 0.2
            m.edge_pairs.append({"source_edge": e.id, "target_edge": t.id, "status": "modified",
                                 "relation": e.relation, "target_relation": t.relation,
                                 "detail": ("reversed direction" if not other else
                                            ("relation differs, same sign" if same else "relation differs, opposite sign"))})
        else:
            m.lost_edges.append({"source_edge": e.id, "relation": e.relation, "reason": "no counterpart between mapped nodes"})
    m.unmatched_target_edges = sorted(t.id for t in tgt.edges if t.id not in used_edges)
    ns, nt = len(src.edges), len(tgt.edges)
    m.edge_recall = weighted / ns if ns else 0.0
    m.edge_precision = weighted / nt if nt else 0.0
    p, r = m.edge_precision, m.edge_recall
    m.edge_f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    m.node_coverage = len(pairs) / len(src.nodes) if src.nodes else 0.0
    m.mean_pair_score = sum(s for _, _, s in pairs) / len(pairs) if pairs else 0.0
    m.confidence = round(0.3 * m.mean_pair_score + 0.4 * m.edge_recall + 0.3 * m.node_coverage, 6)
    return m
