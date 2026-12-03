"""Everyday-prose perception and modelling rules (FEAT-002 of the follow-up validation task).

Each test uses a new sentence written for the rule it checks; none is taken from the match probe, the validation probe
or the held-out sets.
"""
from intelligence.perception import perceive_text
from intelligence.perception.service import EVERYDAY_TERMS, LEXICON, ROLE_SOURCE_TEXT, SYNONYMS, resolve_unknown_role
from intelligence.structural_model import build_model
from intelligence.structural_model.service import opposite_conditions


def _nodes(text):
    return {n.label: n for n in perceive_text(text, "t").problem.graph.nodes}


def _edges(text):
    return {(e.source, e.relation, e.target) for e in perceive_text(text, "t").problem.graph.edges}


def _model(text):
    return build_model(perceive_text(text, "t").problem, "unknown")


# ---------------------------------------------------------------- everyday vocabulary
def test_everyday_nouns_get_their_usual_role_with_a_weaker_source():
    nodes = _nodes("The wallet holds coins. The commuter buys a ticket.")
    assert nodes["wallet"].role == "buffer"
    assert nodes["commuter"].role == "consumer"
    assert nodes["ticket"].role == "medium"
    for k in ("wallet", "commuter", "ticket"):
        assert nodes[k].attrs.get("role_source") == "everyday"
        assert nodes[k].confidence < 0.7  # weaker than a technical lexicon term


def test_everyday_terms_never_override_the_technical_lexicon():
    assert not (EVERYDAY_TERMS & set(LEXICON))
    assert all(t in SYNONYMS for t in EVERYDAY_TERMS)
    assert "everyday" in ROLE_SOURCE_TEXT


def test_everyday_word_is_not_used_as_a_compound_tail():
    # 'boss' (controller) and 'book' (medium) are everyday terms; 'emboss' and 'facebook' must not inherit their roles
    assert "boss" in EVERYDAY_TERMS and "book" in EVERYDAY_TERMS
    assert (resolve_unknown_role(["emboss"]) or ("", ""))[1] != "morphology"
    assert (resolve_unknown_role(["facebook"]) or ("", ""))[1] != "morphology"


def test_everyday_medium_that_acts_takes_the_verb_role():
    # 'car' defaults to medium, but here it is the one measuring
    assert _nodes("The car measures the road grade.")["car"].role == "sensor"


def test_everyday_buffer_keeps_its_role_when_it_feeds_something():
    assert _nodes("The pond feeds the ditch.")["pond"].role == "buffer"


# ---------------------------------------------------------------- compounds with an unknown head
def test_lexicon_modifier_does_not_give_its_role_to_an_unknown_head():
    # 'relay' is a lexicon switch, but a relay box is not a switch; the role is left for the user to confirm
    nodes = _nodes("The relay box warms up.")
    assert nodes["relay box"].role is None


# ---------------------------------------------------------------- change-of-level verb frame
def test_grow_with_and_shrink_with_give_inflow_and_outflow_edges():
    edges = _edges("The stockpile grows with each delivery and shrinks with every shipment.")
    assert ("delivery", "flows_to", "stockpile") in edges
    assert ("stockpile", "flows_to", "shipment") in edges


def test_fill_from_and_drain_through():
    edges = _edges("The cistern fills from the spring. The cistern drains through the spout.")
    assert any(s == "spring" and r == "flows_to" for s, r, t in edges)
    assert any(t == "spout" and r == "flows_to" for s, r, t in edges)


def test_change_verb_without_a_preposition_adds_no_flow_edge():
    assert not any(r == "flows_to" for _, r, _ in _edges("The pile grows quickly while the crew waits."))


def test_cut_stays_a_noun_in_a_compound():
    assert any("price cut" in k for k in _nodes("A price cut lifts the demand."))


def test_tell_is_a_signal_not_a_flow():
    edges = _edges("The gauge tells the operator the level.")
    assert any(r == "signals" for _, r, _ in edges)


# ---------------------------------------------------------------- everyday dynamics and behaviour cues
def test_everyday_feedback_phrasing_is_tagged():
    m = _model("The pressure stays near its target because the vent opens a little whenever it climbs.")
    assert "negative_feedback" in m.dynamics and "regulate" in m.behaviours


def test_everyday_growth_phrasing_is_tagged_as_positive_feedback():
    m = _model("A snow bank on the slope picks up more snow the larger it gets, and the slide feeds on itself.")
    assert "positive_feedback" in m.dynamics and "amplify" in m.behaviours


def test_levels_off_is_saturation():
    assert "saturation" in _model("The mould spreads over the bread and then levels off.").dynamics


def test_opposite_conditions_mean_negative_feedback():
    assert opposite_conditions("Open the hatch when the loft is hot and shut it when the loft is cold.")
    assert opposite_conditions("If stock is low, order more; if it is high, pause orders.")
    assert not opposite_conditions("When the loft is hot the hatch opens.")
    assert not opposite_conditions("When it is hot and when it is hot again, nothing happens.")
    m = _model("The keeper adds feed when the trough is empty and stops when the trough is full.")
    assert "negative_feedback" in m.dynamics and "regulate" in m.behaviours
