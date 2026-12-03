"""Phase 14: domain detection with confidence, noun-phrase chunking, variant merging, junk filtering with recorded
reasons, motion-path relations, split-and-recombine load sharing, and the home page's featured-finding rule."""
import pytest

from evaluation.perception_dev import evaluate_domains, evaluate_entities, load_dev
from intelligence.domain_engine import DomainRegistry
from intelligence.domain_engine.service import domain_tokens
from intelligence.perception import perceive_text
from intelligence.schemas import Graph
from intelligence.structural_model.service import split_and_recombine
from isomorph_app.overview import choose_featured, mapping_strength
from knowledge_base import load_domains, load_systems
from knowledge_base.loader import load_examples


@pytest.fixture(scope="module")
def reg():
    return DomainRegistry(load_domains(), systems=load_systems())


def _labels(text):
    r = perceive_text(text, "t")
    return r, [n.label for n in r.problem.graph.nodes]


def _decisions(r, rule):
    return [d for d in r.entity_decisions if d["rule"] == rule]


# ---------------------------------------------------------------- domain detection
DEV = {p["id"]: p for p in load_dev()["problems"]}


@pytest.mark.parametrize("pid", ["dv01", "dv07", "dv12", "dv14", "dv19", "dv23", "dv25", "dv28", "dv31", "dv34"])
def test_dev_cases_are_classified_confidently_and_correctly(reg, pid):
    d = reg.domain_detection(DEV[pid]["text"])
    assert d["domain"] == DEV[pid]["domain"]
    assert d["low_confidence"] is False and d["runner_up"]["domain"] != d["domain"]
    assert 0.0 <= d["confidence"] <= 1.0 and d["evidence"]


def test_dev_set_domain_metrics_do_not_regress(reg):
    m = evaluate_domains(reg.domain_detection)
    assert m["problems"] == 42
    assert m["exact_accuracy"] >= 0.88
    # every confident answer on the development set is right; the misses are all flagged low confidence
    assert m["high_confidence"]["exact"] == 1.0 and m["high_confidence"]["count"] >= 30


def test_words_used_by_many_domains_carry_little_weight(reg):
    reg.profiles()
    assert reg._idf["supply"] < reg._idf["inflation"] and reg._idf["flow"] < reg._idf["junction"]
    d = reg.domain_detection("Supply and demand.")
    assert d["low_confidence"] is True and "also plausible" in d["note"]


def test_no_domain_vocabulary_gives_unknown_not_a_guess(reg):
    d = reg.domain_detection("Zorblat quux frobnicates.")
    assert d["domain"] == "unknown" and d["low_confidence"] and d["runner_up"] is None
    assert reg.detect_domain("") == "unknown"


def test_low_confidence_note_lists_every_close_alternative(reg):
    for ex in load_examples():
        d = reg.domain_detection(ex["statement"] + " " + ex["title"])
        assert d["runner_up"] is not None and d["note"]
        if d["low_confidence"]:
            assert d["note"].startswith("low confidence") and d["also_plausible"]
            assert d["runner_up"]["domain"] in d["also_plausible"]
    roller = next(e for e in load_examples() if e["id"] == "roller_strip_demo")
    d = reg.domain_detection(roller["statement"] + " " + roller["title"])
    assert d["domain"] == "mechanical_engineering" and not d["low_confidence"]


def test_stemming_is_shared_by_profiles_and_text():
    assert domain_tokens("The supplies were supplied") == domain_tokens("supply supply")
    assert "the" not in domain_tokens("the through without each")


# ---------------------------------------------------------------- noun-phrase chunking
def test_plural_head_followed_by_a_verb_stays_one_phrase():
    r, labels = _labels("The treatment works supplies drinking water to three towns.")
    assert "treatment works" in labels and "treatment" not in labels
    assert "supply" not in labels and _decisions(r, "verb_use")


def test_modifier_after_a_preposition_joins_the_lexicon_head():
    _, labels = _labels("Water flows through branch mains to the houses.")
    assert "branch mains" in labels and "mains" not in labels


def test_gerund_and_lexicon_modifiers_join_the_head():
    _, labels = _labels("A cooling jacket removes heat. The battery inverter injects power.")
    assert "cooling jacket" in labels and "battery inverter" in labels and "battery" not in labels


def test_function_words_end_a_phrase():
    _, labels = _labels("Water flows from the works through the pipe. The goal is to serve every town without loss.")
    assert not any(l.endswith((" through", " without")) for l in labels)
    assert "town" in labels


def test_no_phrase_across_punctuation():
    _, labels = _labels("The kiln, fan and damper share a duct.")
    assert "kiln fan" not in labels


def test_frequent_verbs_end_a_subject_phrase():
    _, labels = _labels("The treasury wants stable growth. The jobs wait in the queue.")
    assert "treasury" in labels and "treasury wants stable" not in labels
    assert "jobs" in labels and not any(l.startswith("jobs wait") for l in labels)


# ---------------------------------------------------------------- merging
def test_singular_and_plural_are_one_element():
    r, labels = _labels("Each pallet goes to a rack. The pallets wait at the dock.")
    assert labels.count("pallet") + labels.count("pallets") == 1
    assert _decisions(r, "variant")


def test_short_mention_of_a_unique_longer_name_is_an_alias():
    r, labels = _labels("The relief valve vents the vessel. When pressure is high the valve opens.")
    node = next(n for n in r.problem.graph.nodes if n.label == "relief valve")
    assert "valve" not in labels and node.attrs.get("aliases") == ["valve"]
    assert _decisions(r, "head_noun")[0]["into"] == "relief valve"


def test_genuinely_different_elements_stay_apart_and_generic_mention_is_dropped():
    r, labels = _labels("The trunk main feeds a junction. The junction feeds the branch main. Each main carries water.")
    assert "trunk main" in labels and "branch main" in labels and "main" not in labels
    d = _decisions(r, "generic_mention")
    assert d and "trunk main" in d[0]["reason"] and "branch main" in d[0]["reason"] and d[0]["action"] == "dropped"


def test_event_head_is_folded_into_the_element():
    r, labels = _labels("The pump feeds the tank. A pump failure empties the tank.")
    assert "pump failure" not in labels and "pump" in labels
    assert _decisions(r, "event_head")[0]["into"] == "pump"


# ---------------------------------------------------------------- junk filtering with reasons
def test_lone_participle_is_dropped_with_a_reason():
    r, labels = _labels("Each pipe carries a flow up to its rated capacity.")
    assert "rated" not in labels
    d = _decisions(r, "participle")
    assert d and d[0]["candidate"] == "rated" and "participle" in d[0]["reason"]


def test_quantifier_is_never_an_element():
    _, labels = _labels("The trunk pipe carries the whole flow.")
    assert "whole" not in labels


def test_modifier_of_a_quantity_is_dropped_unless_it_names_an_element():
    r, labels = _labels("The goal is to cut losses at an acceptable cost.")
    assert "acceptable" not in labels
    d = _decisions(r, "quantity_modifier")
    assert d and "cost" in d[0]["reason"]
    r, labels = _labels("The office zone loses heat. The zone temperature must stay near 21 C.")
    assert "office zone" in labels and "zone" not in labels


def test_every_decision_has_span_rule_and_reason():
    for ex in load_examples():
        r = perceive_text(ex["statement"], ex["title"])
        for d in r.entity_decisions:
            assert d["action"] in ("dropped", "merged") and d["reason"] and d["rule"]
            s, e = d["span"]
            assert ex["statement"][s:e] == d["candidate"]
            if d["action"] == "merged":
                assert d["into"] in {n.label for n in r.problem.graph.nodes}
        assert "entity_decisions" in r.to_dict()


def test_dev_set_entity_metrics_do_not_regress():
    m = evaluate_entities(lambda t, p: perceive_text(t, p))
    assert m["precision"] >= 0.9 and m["strict_recall"] >= 0.74 and m["duplicate_gold"] <= 3


# ---------------------------------------------------------------- relations and dynamics
def test_motion_path_becomes_a_chain():
    r = perceive_text("Water flows from the reservoir through the pipe to the tank.", "t")
    edges = {(e.source, e.target) for e in r.problem.graph.edges if e.relation == "flows_to"}
    assert ("reservoir", "pipe") in edges and ("pipe", "tank") in edges
    assert not any("water" in (a, b) for a, b in edges)


def test_split_and_recombine_is_load_sharing_but_a_fan_out_is_not():
    g = Graph()
    for a, b in (("s", "j"), ("j", "a"), ("j", "b")):
        g.add_edge(a, b, "flows_to")
    assert split_and_recombine(g) is False
    g.add_edge("a", "t", "flows_to")
    g.add_edge("b", "t", "flows_to")
    assert split_and_recombine(g) is True
    h = Graph()
    for a, b in (("s", "a"), ("s", "b"), ("a", "t")):
        h.add_edge(a, b, "flows_to")
    h.add_edge("b", "t", "signals")  # not a load path
    assert split_and_recombine(h) is False


# ---------------------------------------------------------------- featured finding
class _St:
    def __init__(self, out):
        self.status, self.output = "done", out


class _Run:
    def __init__(self, rid, created, coverage, pairs, kept, sid):
        mp = {"node_pairs": [["p%d" % i, "q%d" % i, 0.5] for i in range(pairs)],
              "edge_pairs": [{"status": "preserved"}] * kept + [{"status": "modified"}], "node_coverage": coverage,
              "unmapped_source": [], "unmapped_target": [], "edge_f1": 0.0, "confidence": 0.1}
        self.id, self.status, self.created_at, self.input = rid, "done", created, {"title": rid}
        self.stages = {"structural_extraction": _St({"query_domain": "logistics", "model": {"graph": {"nodes": [], "edges": [
            {"id": "e%d" % i, "source": "a", "target": "b", "relation": "flows_to"} for i in range(7)]}}}),
                       "structural_matching": _St({"matches": [{"system_id": sid, "system_name": "S", "domain": "physics",
                                                                "score": 30.0, "mapping": mp}]})}


class _KB:
    def __init__(self):
        self.by_id = {s.id: s for s in load_systems()}


def test_mapping_strength_names_the_reasons():
    s = mapping_strength({"node_pairs": [[1, 2, 0.2], [3, 4, 0.2]], "edge_pairs": [], "node_coverage": 0.14}, 7)
    assert s["weak"] and any("14%" in r for r in s["reasons"]) and any("0 of 7" in r for r in s["reasons"])
    assert not mapping_strength({"node_pairs": [[1, 2, 1]] * 3, "edge_pairs": [{"status": "preserved"}] * 3, "node_coverage": 0.43}, 7)["weak"]
    thin = mapping_strength({"node_pairs": [[1, 2, 1]] * 3, "edge_pairs": [{"status": "preserved"}], "node_coverage": 0.43}, 7)
    assert thin["weak"] and any("only 1 of 7 relationships" in r for r in thin["reasons"])   # same rule as the engine's label


def test_featured_prefers_latest_meaningful_and_names_the_weak_one():
    kb = _KB()
    sid = next(iter(kb.by_id))
    weak, good = _Run("weak", 2.0, 0.14, 2, 0, sid), _Run("good", 1.0, 0.43, 3, 3, sid)
    runs = [weak, good]
    f = choose_featured(runs, [{"id": r.id} for r in runs], kb)
    assert f["run_id"] == "good" and f["selection"]["kind"] == "latest_weak_older_shown"
    assert f["selection"]["latest"]["run_id"] == "weak" and "weak" in f["selection"]["reason"]
    only_weak = choose_featured([weak], [{"id": "weak"}], kb)
    assert only_weak["run_id"] == "weak" and only_weak["selection"]["kind"] == "latest_weak" and only_weak["strength"]["weak"]
    newest_good = choose_featured([good, weak], [{"id": "good"}, {"id": "weak"}], kb)
    assert newest_good["run_id"] == "good" and newest_good["selection"]["kind"] == "latest"
    assert choose_featured([], [], kb) is None
