"""General sentence-shape rules for everyday prose (impact round 3, FEAT-001).

Each test uses a new sentence written for the rule it checks; none is taken from the match probe, the validation probe
or the held-out sets.
"""
from intelligence.perception import perceive_text
from intelligence.schemas import Graph, Node, Edge, Problem
from intelligence.structural_model import build_model
from intelligence.structural_model.service import sparse_graph, structural_rule_tags


def _tags(text):
    return structural_rule_tags(text)


def _model(text):
    return build_model(perceive_text(text, "t").problem, "unknown")


def test_arrivals_faster_than_service_is_accumulation_against_a_capacity():
    t = _tags("Parcels reach the sorting desk quicker than the two clerks are able to scan them.")
    assert {"accumulation", "saturation"} <= set(t["dynamics"])
    assert "capacity_limit" in t["constraints"]


def test_growing_backlog_is_queueing():
    t = _tags("By noon the backlog of repair requests swells past forty.")
    assert {"queueing", "accumulation"} <= set(t["dynamics"])


def test_switch_on_and_off_at_a_mark_is_threshold_and_regulation():
    t = _tags("The pump kicks on once the tank sits below the lower mark and cuts off when it is full.")
    assert {"threshold", "negative_feedback"} <= set(t["dynamics"])
    assert "regulate" in t["behaviours"]


def test_measure_then_act_is_a_regulating_loop():
    t = _tags("The kiln checks its heat every minute and then raises the gas a little.")
    assert "negative_feedback" in t["dynamics"]
    assert {"sense", "regulate"} <= set(t["behaviours"])


def test_effect_that_feeds_its_cause_is_positive_feedback():
    t = _tags("Weeds shade the seedlings, which leaves more bare soil, which lets more weeds take root.")
    assert "positive_feedback" in t["dynamics"]
    assert "amplify" in t["behaviours"]


def test_outflow_rising_with_the_stock_settles():
    t = _tags("The fuller the rain barrel, the faster water seeps out of the crack near its base.")
    assert {"negative_feedback", "equilibrium"} <= set(t["dynamics"])


def test_passing_something_to_those_without_it_is_spread():
    t = _tags("Every gardener who gets the new seed shares it with neighbours who do not grow it yet.")
    assert {"cascade", "positive_feedback"} <= set(t["dynamics"])
    assert "distribute" in t["behaviours"]


def test_swings_growing_stage_by_stage_is_cascade():
    t = _tags("A small wobble at the first carriage becomes larger at the next and bigger still at the last.")
    assert "cascade" in t["dynamics"]


def test_plain_description_gets_no_rule_tags():
    t = _tags("The library is a brick building with a red door and three reading rooms.")
    assert t == {"dynamics": [], "behaviours": [], "constraints": []}


def test_rules_fill_in_perceived_prose_models():
    m = _model("Calls come in faster than the help desk can answer them, and the queue grows all afternoon.")
    assert {"queueing", "accumulation", "saturation"} <= set(m.dynamics)
    assert "capacity_limit" in m.constraint_tags


def test_rules_do_not_override_an_authored_graph():
    g = Graph(nodes=[Node("a", "tank", role="buffer"), Node("b", "pipe", role="conduit")],
              edges=[Edge("e1", "a", "b", "flows_to"), Edge("e2", "b", "a", "flows_to")])
    assert not sparse_graph(g)
    p = Problem(id="p", title="t", statement="Water arrives faster than the pipe can carry it.", graph=g)
    assert "capacity_limit" not in build_model(p, "unknown").constraint_tags
    assert sparse_graph(Graph())


def test_opposite_actions_branch_adds_negative_feedback_on_its_own():
    # The switch rule supplies only threshold and sense here; negative feedback and regulate can only come from the
    # opposite-action branch (on/off). It was dead code while its patterns held a doubled backslash.
    t = _tags("A heater switches on when the room is cold and off once it is warm.")
    assert {"threshold", "negative_feedback"} <= set(t["dynamics"])
    assert "regulate" in t["behaviours"]
    no_pair = _tags("A heater switches on when the room is cold.")
    assert "negative_feedback" not in no_pair["dynamics"]
