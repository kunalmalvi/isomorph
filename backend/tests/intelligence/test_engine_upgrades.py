"""Tests for upgraded core engine capabilities: passive voice, coreference, phrasal/infinitive verbs,
repeated bare mentions, comparative filtering, optimal Hungarian bipartite mapping, stemmed unhashed
TF-IDF retrieval, hysteresis/equilibrium cue guards, and orchestrator conditional priors."""
import math

import pytest

from intelligence.analogy_engine import AnalogyEngine
from intelligence.domain_engine import DomainRegistry
from intelligence.fingerprint import (
    compute_fingerprint,
    sparse_cosine,
    sparse_tfidf_vector,
    tokenize,
    vector_similarity,
)
from intelligence.mapping_engine import map_graphs, optimal_assignment
from intelligence.mapping_engine.service import _greedy
from intelligence.perception import perceive_text
from intelligence.schemas import Edge, Graph, Node, Problem, System
from intelligence.structural_model import build_model
from intelligence.structural_model.service import structural_rule_tags, tags_from_text, DYNAMICS_CUES
from intelligence.learning_engine import EvidenceLog, ModelRegistry, propose_priors
from knowledge_base import load_domains, load_systems
from services.knowledge import default_knowledge
from services.orchestrator import Orchestrator
from services.run_store import InMemoryRunStore


# ---------------------------------------------------------------- perception upgrades

def test_passive_voice_edges_and_coordinated_passive():
    res = perceive_text("A lagoon is fed by a creek and drained by an aqueduct.", "lagoon")
    edges = {(e.source, e.relation, e.target) for e in res.problem.graph.edges}
    assert ("creek", "flows_to", "lagoon") in edges
    assert ("lagoon", "flows_to", "aqueduct") in edges
    assert ("creek", "flows_to", "aqueduct") not in edges
    assert any("passive_voice" in e.flags for e in res.problem.graph.edges)


def test_infinitive_complement_and_coordinated_coreference():
    text = ("A humidity detector tells a controller to open the misting valve when the bay is dry "
            "and to close it when the bay is wet.")
    res = perceive_text(text, "misting")
    edges = {(e.source, e.relation, e.target) for e in res.problem.graph.edges}
    assert ("humidity_detector", "signals", "controller") in edges
    assert ("controller", "controls", "misting_valve") in edges
    assert not any(t == "bay" and r == "controls" for _, r, t in edges)


def test_cross_sentence_coreference_and_no_double_coreference():
    res = perceive_text("A pump pushes coolant into a vessel. A regulator closes it.", "loop")
    edges = {(e.source, e.relation, e.target) for e in res.problem.graph.edges}
    assert ("regulator", "controls", "vessel") in edges
    assert any("coreference" in e.flags for e in res.problem.graph.edges)
    assert any("Resolved 'it'" in i["statement"] for i in res.inferences)

    res2 = perceive_text("A sensor tracks a boiler. It cools below it.", "dbl")
    assert not any(e.flags.count("coreference") >= 2 for e in res2.problem.graph.edges)


def test_phrasal_verb_and_switch_not_tagged_as_noun():
    res = perceive_text("A relay unit switches on when a meter reads low and switches off once pressure drops.", "sw")
    labels = {n.label for n in res.problem.graph.nodes}
    assert "switch" not in labels
    res2 = perceive_text("Small delays at the hub lead to larger delays at the depot.", "hub")
    edges2 = {(e.source, e.relation, e.target) for e in res2.problem.graph.edges}
    assert any(r == "activates" and "phrasal_verb" in e.flags for e in res2.problem.graph.edges for r in [e.relation])


def test_bare_repeated_mention_builds_real_positive_feedback_cycle():
    text = "A loan principal collects fee, which raises the principal, which collects more fee."
    # Use a cue verb in VERB_CUES ('accrues') to test repeated bare object linking
    text = "An unpaid invoice accrues penalty, which raises the invoice, which accrues more penalty."
    res = perceive_text(text, "penalty")
    model = build_model(res.problem, "economics")
    assert model.metrics["positive_loops"] >= 1
    assert "positive_feedback" in model.dynamics


def test_comparative_adjective_dropped_but_lexicon_cooler_kept():
    res = perceive_text("The larger grows fast while a cooler cools the cabinet.", "cmp")
    labels = {n.label for n in res.problem.graph.nodes}
    assert "larger" not in labels
    assert "cooler" in labels
    assert any(d["rule"] == "comparative_only" for d in res.entity_decisions)


def test_clause_verb_adjective_guard_keeps_warm_air_clean():
    res = perceive_text("When the air gets warm the fan moves the air. The set temperature stays steady.", "adj")
    edges = {(e.source, e.relation, e.target) for e in res.problem.graph.edges}
    assert not any(e.source == "air" and e.relation == "activates" for e in res.problem.graph.edges)
    assert not any(e.relation == "controls" and e.target == "temperature" for e in res.problem.graph.edges)


def test_financial_balance_not_equilibrium_and_hysteresis_rule():
    assert "equilibrium" not in tags_from_text("The card balance accrues interest.", DYNAMICS_CUES)
    assert "equilibrium" in tags_from_text("Inflow and outflow reach balance.", DYNAMICS_CUES)
    t = structural_rule_tags("The state flips between two states and does not recover until levels drop below a limit.")
    assert "threshold" in t["dynamics"]


# ---------------------------------------------------------------- optimal bipartite mapping

def test_optimal_assignment_beats_greedy_on_classic_trap():
    # Greedy grabs (a1, b1)=0.60 and gets stuck with 0.60 total; optimal chooses (a1, b2)=0.55 + (a2, b1)=0.55 = 1.10.
    ranked = [
        (("a1", "b1"), 0.60),
        (("a1", "b2"), 0.55),
        (("a2", "b1"), 0.55),
    ]
    g = _greedy(ranked, 0.2, set())
    opt = optimal_assignment(ranked, 0.2, set())
    assert sum(sc for _, _, sc in g) == pytest.approx(0.60)
    assert sum(sc for _, _, sc in opt) == pytest.approx(1.10)
    assert sorted((a, b) for a, b, _ in opt) == [("a1", "b2"), ("a2", "b1")]


def test_optimal_assignment_handles_rectangular_and_respects_min_score():
    ranked = [
        (("s1", "t1"), 0.9),
        (("s1", "t2"), 0.8),
        (("s2", "t1"), 0.7),
        (("s3", "t3"), 0.1),  # below min_score
    ]
    opt = optimal_assignment(ranked, 0.2, set())
    assert len(opt) == 2
    assert sum(sc for _, _, sc in opt) == pytest.approx(1.5)
    assert all(sc >= 0.2 for _, _, sc in opt)


def test_mapping_anchors_unlabelled_same_sign_feedback_cycle():
    g1, g2 = Graph(), Graph()
    g1.add_node(Node("a", "a", role=None))
    g1.add_node(Node("b", "b", role=None))
    g1.add_edge("a", "b", "produces")
    g1.add_edge("b", "a", "activates")
    g2.add_node(Node("x", "x", role="producer"))
    g2.add_node(Node("y", "y", role="regulator"))
    g2.add_edge("x", "y", "activates")
    g2.add_edge("y", "x", "activates")
    mp = map_graphs(g1, g2)
    assert len(mp.node_pairs) == 2
    assert len(mp.edge_pairs) == 2


# ---------------------------------------------------------------- retrieval and unhashed semantics

def test_stemmed_tokenize_and_sparse_cosine_zero_collision():
    assert tokenize("retries queued cooling thermostats") == tokenize("retry queue cool thermostat")
    a = sparse_tfidf_vector("thermostat controls cooling radiator")
    b = sparse_tfidf_vector("thermostats control cooled radiators")
    assert sparse_cosine(a, b) > 0.99
    assert sparse_cosine(sparse_tfidf_vector("automobile"), sparse_tfidf_vector("banana")) == 0.0


def test_vector_similarity_ignores_empty_query_subvectors():
    def mk_system(sid, dyn, con):
        g = Graph()
        g.add_node(Node("n1", "tank", role="buffer"))
        return System(sid, sid, "physics", "tank system", g, dynamics=dyn, constraints=con,
                      sources=[{"citation": "synthetic"}])

    q_fp = compute_fingerprint(build_model(mk_system("q", ["queueing"], [])))
    hit_fp = compute_fingerprint(build_model(mk_system("h", ["queueing"], [])))
    miss_fp = compute_fingerprint(build_model(mk_system("m", ["oscillation"], [])))
    assert vector_similarity(q_fp, hit_fp) > vector_similarity(q_fp, miss_fp)


def test_analogy_engine_uses_unhashed_semantic_and_preserves_sparse_role_candidates():
    systems = load_systems()
    reg = DomainRegistry(load_domains(), systems)
    eng = AnalogyEngine(systems, reg)
    assert eng.top_k == 60
    assert "no hash collisions" in eng.score_pair(
        build_model(systems[0]), eng.fps[systems[0].id],
        build_model(systems[1]), eng.fps[systems[1].id],
        systems[0].domain,
    ).components["semantic"]["explanation"]
    # Sparse-role everyday problem with queueing dynamics should not drop math_mm1_queue at Stage 2.
    txt = "Patients arrive at an emergency room. Ambulances wait outside when beds fill up and later arrivals wait longer."
    pm = build_model(perceive_text(txt, "er").problem, "biology")
    rep = eng.search(pm, "biology", top_n=40, cross_domain_only=True)
    assert not any(x["system_id"] == "math_mm1_queue" and x["stage"] == "2_functional" for x in rep.excluded)


# ---------------------------------------------------------------- orchestrator conditional priors

def test_orchestrator_applies_conditional_priors_matching_query_domain(tmp_path):
    store = InMemoryRunStore()
    kb = default_knowledge()
    base_orch = Orchestrator(store, kb)
    text = ("A pump feeds fluid through a pipe into a tank. A valve regulates the flow. "
            "A sensor measures the level and signals a controller to adjust the valve. "
            "The goal is to keep the level steady.")
    r_base = base_orch.run(base_orch.create_run(text=text, title="base").id)
    qd = r_base.stages["structural_extraction"].output["query_domain"]
    concepts = r_base.stages["transformation"].output["concepts"]
    assert len(concepts) >= 2
    first_ct = concepts[0]["concept_type"]
    last_ct = concepts[-1]["concept_type"]

    # Build a learned version that strongly penalizes first_ct and boosts last_ct under matching query_domain.
    log = EvidenceLog()
    for i in range(4):
        log.append("hypothesis_feedback", {
            "run_id": f"r{i}", "hypothesis_id": f"h{i}",
            "concept_type": first_ct, "decision": "rejected", "conditions": {"query_domain": qd},
        })
        log.append("hypothesis_feedback", {
            "run_id": f"r{i}", "hypothesis_id": f"g{i}",
            "concept_type": last_ct, "decision": "promoted", "conditions": {"query_domain": qd},
        })
    cand, _ = propose_priors(log.events)
    reg = ModelRegistry(str(tmp_path / "reg"))
    v1 = reg.propose(cand, [], "test priors", gate_fn=lambda *a, **kw: {
        "accepted": True, "sensitive": False, "regressions": [], "note": "ok", "metrics": {},
    })

    # Matching query_domain: priors apply and record provenance.
    orch_learned = Orchestrator(store, kb, learned_source=reg.active)
    r_match = orch_learned.run(orch_learned.create_run(text=text, title="match").id)
    tout = r_match.stages["transformation"].output
    assert tout["learned_version"] == v1["id"]
    assert tout.get("applied_priors")
    new_order = [c["concept_type"] for c in tout["concepts"]]
    assert new_order.index(last_ct) < new_order.index(first_ct)

    # Non-matching forced query_domain: priors for `qd` must NOT apply.
    other_dom = "ecology" if qd != "ecology" else "economics"
    r_other = orch_learned.run(orch_learned.create_run(text=text, title="other", config={"query_domain": other_dom}).id)
    tout_other = r_other.stages["transformation"].output
    assert tout_other["learned_version"] == v1["id"]
    assert "applied_priors" not in tout_other
