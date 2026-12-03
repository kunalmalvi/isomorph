"""Match strength label: strong, moderate or weak, from the score and what the mapping carries over.

This is a reading aid, not a probability. Provenance is computation. The weak rule is the one the home page uses for
its featured panel (isomorph_app.overview.mapping_strength imports these constants):
- weak: fewer than MIN_PAIRS element pairs mapped, or under MIN_NODE_COVERAGE of the problem's elements mapped, or no
  relationship preserved, or under MIN_RELATION_SHARE of the problem's relationships preserved. Weak matches are
  leads to look at, never findings.
- strong: not weak, and score >= STRONG_SCORE, node coverage >= STRONG_NODE_COVERAGE, and at least
  STRONG_RELATION_SHARE of the problem's relationships preserved.
- moderate: everything else.

What the data says (evaluation.strength_report, scripts/evaluate_strength.py; label of the top match against whether it
is a labelled analog). Development data only: 24 everyday-prose probe problems (author labelled, tuning use) and the 7
tuning pairs (7 positives, 14 lookalike or rewired negatives, scored against each query).
- The MIN_RELATION_SHARE rule (0.3) was added from that data: every match with some but under 30% of relationships
  preserved was wrong (0 of 7 development matches; the validation probe was not consulted, and 0.3 is a cut
  placed where the development data has no other points, not a fitted optimum), including the roller demo's best match (1 of 6 preserved, score 38),
  which was "moderate" before and is "weak" now.
- Strong: all 7 tuning positives are strong, but so are 4 of the 14 tuning negatives (precision 7 of 11). No probe top
  match is strong, so there is no evidence that "strong" holds on everyday prose.
- Moderate: 0 correct of 9 in the development data. Read it as "partly mapped, unproven", not as a middling
  probability.
- Weak: the only correct probe top matches (2 of 24) are weak, so weak is a lead and not a rejection.
STRONG_SCORE is 60 because the tuning positives score 65 to 83 and the roller demo's best cross-domain match scores
about 38. The thresholds are judgement calls fitted to samples this small; they are not validated against independent
labels. The frozen validation probe is only reported, as aggregate counts. No rule was chosen from it, though its
aggregate was visible during development. Its top matches were 0 strong, 3 moderate (0 correct) and 19 weak
(2 correct) of 22 with a match (`python3 scripts/evaluate_strength.py`).
"""
from __future__ import annotations

from typing import Optional

MIN_PAIRS = 2
MIN_NODE_COVERAGE = 0.3
MIN_RELATIONS_KEPT = 1
MIN_RELATION_SHARE = 0.3
STRONG_SCORE = 60.0
STRONG_NODE_COVERAGE = 0.6
STRONG_RELATION_SHARE = 0.5

PROVENANCE = "computation"


def weak_reasons(pairs: int, node_coverage: float, kept: int, problem_edges: int) -> list:
    reasons = []
    if pairs < MIN_PAIRS:
        reasons.append(f"only {pairs} element pair{'s' if pairs != 1 else ''} mapped")
    if node_coverage < MIN_NODE_COVERAGE:
        reasons.append(f"{node_coverage:.0%} of the problem's elements mapped")
    if kept < MIN_RELATIONS_KEPT:
        reasons.append(f"no relationship carried over (0 of {problem_edges})")
    elif problem_edges and kept / problem_edges < MIN_RELATION_SHARE:
        reasons.append(f"only {kept} of {problem_edges} relationships carried over (under {MIN_RELATION_SHARE:.0%})")
    return reasons


def classify_strength(score: float, mapping: Optional[dict]) -> dict:
    """Return {strength, strength_reason, provenance, ...inputs} from a 0 to 100 score and a Mapping.to_dict()."""
    mp = mapping or {}
    pairs = len(mp.get("node_pairs") or [])
    edge_pairs = mp.get("edge_pairs") or []
    kept = sum(1 for e in edge_pairs if e.get("status") == "preserved")
    problem_edges = len(edge_pairs) + len(mp.get("lost_edges") or [])
    cov = float(mp.get("node_coverage") or 0.0)
    weak = weak_reasons(pairs, cov, kept, problem_edges)
    share = kept / problem_edges if problem_edges else 0.0
    if weak:
        label, reason = "weak", "; ".join(weak)
    elif score >= STRONG_SCORE and cov >= STRONG_NODE_COVERAGE and share >= STRONG_RELATION_SHARE:
        label = "strong"
        reason = f"score {score:.0f}, {cov:.0%} of elements mapped, {kept} of {problem_edges} relationships preserved"
    else:
        misses = []
        if score < STRONG_SCORE:
            misses.append(f"score {score:.0f} is under {STRONG_SCORE:.0f}")
        if cov < STRONG_NODE_COVERAGE:
            misses.append(f"{cov:.0%} of elements mapped is under {STRONG_NODE_COVERAGE:.0%}")
        if share < STRONG_RELATION_SHARE:
            misses.append(f"{kept} of {problem_edges} relationships preserved is under {STRONG_RELATION_SHARE:.0%}")
        label, reason = "moderate", "not strong: " + "; ".join(misses)
    return {"strength": label, "strength_reason": reason, "strength_provenance": PROVENANCE}


def with_strength(match: dict) -> dict:
    """A stored match dict with strength fields, computed from its recorded score and mapping when a run predates them."""
    if match.get("strength") and match.get("strength_reason"):
        return match
    return dict(match, **classify_strength(float(match.get("score") or 0.0), match.get("mapping")))
