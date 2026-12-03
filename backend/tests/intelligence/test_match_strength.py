"""Match strength label (strong, moderate, weak) and the match probe development set."""
import json
import os

from evaluation.match_probe_dev import PROBE, load_probe, run as run_probe
from intelligence.analogy_engine.strength import classify_strength, with_strength
from intelligence.domain_engine import DomainRegistry
from intelligence.pipeline import investigate
from knowledge_base import load_domains, load_systems


def _mapping(pairs, kept, lost, coverage, modified=0):
    return {"node_pairs": [[f"s{i}", f"t{i}", 1.0] for i in range(pairs)],
            "edge_pairs": [{"status": "preserved"}] * kept + [{"status": "modified"}] * modified,
            "lost_edges": [{}] * lost, "node_coverage": coverage}


def test_strong_needs_score_coverage_and_preserved_relations():
    r = classify_strength(75.0, _mapping(5, 5, 1, 0.9))
    assert r["strength"] == "strong" and r["strength_provenance"] == "computation"
    assert "5 of 6 relationships preserved" in r["strength_reason"]


def test_high_score_with_thin_mapping_is_not_strong():
    assert classify_strength(80.0, _mapping(5, 2, 4, 0.9))["strength"] == "moderate"
    assert classify_strength(80.0, _mapping(5, 5, 0, 0.5))["strength"] == "moderate"


def test_low_score_with_full_mapping_is_moderate_not_strong():
    r = classify_strength(37.0, _mapping(5, 5, 0, 1.0))
    assert r["strength"] == "moderate" and "score 37 is under 60" in r["strength_reason"]


def test_weak_rule_matches_the_home_page_rule():
    assert classify_strength(90.0, _mapping(1, 3, 0, 1.0))["strength"] == "weak"       # one element pair
    assert classify_strength(90.0, _mapping(4, 3, 0, 0.2))["strength"] == "weak"       # under 30 percent mapped
    r = classify_strength(90.0, _mapping(3, 0, 2, 0.8, modified=1))                      # nothing preserved
    assert r["strength"] == "weak" and "no relationship carried over" in r["strength_reason"]
    assert classify_strength(50.0, None)["strength"] == "weak"


def test_small_share_of_relationships_is_weak_not_moderate():
    # The roller demo's best match: 1 of 6 relationships preserved, score 38, a third of the elements mapped.
    r = classify_strength(37.7, _mapping(2, 1, 5, 0.33))
    assert r["strength"] == "weak" and "only 1 of 6 relationships carried over" in r["strength_reason"]
    assert classify_strength(37.7, _mapping(2, 1, 2, 0.5))["strength"] == "moderate"      # 1 of 3 stays moderate
    assert classify_strength(80.0, _mapping(5, 1, 5, 1.0))["strength"] == "weak"          # a high score does not rescue it


def test_with_strength_fills_old_stored_matches_only():
    old = {"score": 30.0, "mapping": _mapping(1, 0, 1, 0.5)}
    assert with_strength(old)["strength"] == "weak"
    kept = {"score": 30.0, "strength": "strong", "strength_reason": "x"}
    assert with_strength(kept) is kept


def test_every_search_match_carries_strength():
    systems, domains = load_systems(), DomainRegistry(load_domains())
    r = investigate("A tank is fed by a pump and drained by a valve. A level sensor tells a controller, which slows the pump "
                    "when the tank is full.", systems, domains, top_n=5)
    assert r["search"].matches
    for m in r["search"].matches:
        d = m.to_dict()
        assert d["strength"] in ("strong", "moderate", "weak") and d["strength_reason"]
        assert d["strength_provenance"] == "computation"


def test_roller_demo_best_match_is_not_strong():
    here = os.path.dirname(os.path.abspath(__file__))
    demo = os.path.join(here, "..", "..", "..", "data", "demo", "sample_investigation.json")
    with open(demo, encoding="utf-8") as fh:
        doc = json.load(fh)
    matches = doc["search"]["matches"]
    assert matches and all(m["strength"] in ("moderate", "weak") for m in matches), "roller demo must not show a strong match"
    # 1 of 6 relationships preserved: under MIN_RELATION_SHARE, and every development match in that band was wrong
    assert matches[0]["score"] < 60 and matches[0]["strength"] == "weak" and "1 of 6" in matches[0]["strength_reason"]


def test_probe_set_is_honestly_labelled_and_large_enough():
    doc = load_probe()
    assert len(doc["items"]) >= 20
    assert doc["label_status"] == "author_labelled" and doc["independent_review"] == "none" and doc["use"] == "tuning"
    systems = {s.id: s for s in load_systems()}
    for it in doc["items"]:
        assert it["labels"], it["id"]
        for lab in it["labels"]:
            assert lab["system_id"] in systems and lab["grade"] in (1, 2)
            assert systems[lab["system_id"]].domain != it["domain"], "labels must be cross-domain"


def test_probe_set_regression():
    # Measured before the change: hit@1 0.0833, hit@3 0.25, MRR 0.19. After: MRR 0.1906. Small development set.
    _, s = run_probe()
    assert s["queries"] >= 20
    assert s["hit_at_1"] >= 0.083 and s["hit_at_3"] >= 0.25 and s["mrr"] >= 0.19


def test_strength_report_precision_per_label():
    from evaluation.strength_report import development_report, validation_aggregate
    rep = development_report()
    probe, tuning, comb = rep["probe_top_match"], rep["tuning_candidates"], rep["combined"]
    assert sum(d["n"] for d in probe.values()) == 24 and sum(d["n"] for d in tuning.values()) == 21
    assert tuning["strong"]["n"] >= 1 and tuning["strong"]["precision"] > 0.5      # every tuning positive reads strong
    assert tuning["strong"]["correct"] == 7
    assert comb["moderate"]["correct"] <= 1                                        # moderate has almost no support (1 of 8)
    for d in comb.values():
        assert d["correct"] <= d["n"]
    # aggregate counts only, no per-problem detail
    val = validation_aggregate()
    assert set(val) == {"strong", "moderate", "weak"} and all(set(d) == {"n", "correct", "precision"} for d in val.values())


def test_with_strength_labels_stored_matches_without_a_mapping():
    # the FastAPI routers call with_strength on stored breakdowns; any shape must classify, not raise
    for b in ({}, {"mapping": None}, {"mapping": {}}, {"mapping": {"pairs": []}}):
        for score in (None, 0.0, 12.5):
            out = with_strength(dict(b, score=score))
            assert out["strength"] == "weak" and out["strength_reason"]
