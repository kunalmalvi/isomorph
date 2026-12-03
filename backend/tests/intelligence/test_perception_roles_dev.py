"""Role rules of the perception stage, checked on the role-labelled DEVELOPMENT set and on single sentences.

The development set (data/benchmark_problems/perception_roles_dev.json) is author-written and was used to tune the
rules, so its numbers are not an accuracy estimate. The unit tests each use a sentence that the rule below fixes.
"""
import json
import os

from evaluation.perception_roles_dev import DATA, evaluate_roles
from intelligence.perception import perceive_text

# Measured when the rules were written. Before the change: accuracy 0.3304, precision when assigned 0.74.
# After the everyday-prose pass (everyday vocabulary, modifier role guess retired): accuracy 0.5506 (was 0.4048).
MEASURED_ACCURACY = 0.5963  # merged 94-problem set (545 entities); the 49 branch problems alone: 0.568
BEFORE_PRECISION = 0.74


def _roles(text):
    return {n.label: n.role for n in perceive_text(text, "t").problem.graph.nodes}


def _by_stem(roles, stem):
    hits = [r for k, r in roles.items() if stem in k]
    assert hits, f"no entity containing {stem!r} in {roles}"
    return hits[0]


def test_dev_set_is_honestly_labelled_and_large_enough():
    with open(DATA, encoding="utf-8") as fh:
        d = json.load(fh)
    assert len(d["problems"]) >= 40
    assert len({p["setting"] for p in d["problems"]}) >= 8
    assert d["label_status"] == "author_labelled" and d["independent_review"] == "none"
    assert "tuning" in d["description"] and "not an accuracy estimate" in d["description"]


def test_dev_role_accuracy_does_not_regress():
    r = evaluate_roles(lambda text, pid: perceive_text(text, pid))
    assert r["role_accuracy"] >= MEASURED_ACCURACY - 0.01
    assert r["precision_when_assigned"] >= BEFORE_PRECISION - 0.02
    assert r["problems"] >= 40 and r["confusion"]


def test_bare_plural_subject_is_an_element():
    assert any("engineer" in k for k in _roles("Engineers adjust the valve."))


def test_bare_plural_after_relation_verb_is_an_element_with_a_medium_role():
    roles = _roles("The mill produces ingots.")
    assert _by_stem(roles, "ingot") == "medium"


def test_modifier_ing_form_before_plural_is_not_a_bare_plural_object():
    # 'borrowing' is a modifier here, so 'costs' is not read as the object of the verb 'borrow'
    assert not any(k == "costs" for k in _roles("Higher borrowing costs reduce the demand."))


def test_verb_frame_gives_subject_role():
    assert _by_stem(_roles("The auditor reviews the ledger."), "auditor") == "sensor"
    assert _by_stem(_roles("The hauler lifts the crate."), "hauler") == "actuator"


def test_object_of_a_carrying_verb_is_the_medium_but_not_after_a_preposition():
    roles = _roles("The hauler carries the ballast to the dock.")
    assert _by_stem(roles, "ballast") == "medium"
    assert _by_stem(roles, "dock") != "medium"


def test_motion_preposition_gives_origin_and_path_roles():
    roles = _roles("Stone moves from the quarry through the culvert.")
    assert _by_stem(roles, "quarry") == "source"
    assert _by_stem(roles, "culvert") == "conduit"


def test_passive_agent_takes_the_verb_subject_role():
    roles = _roles("The valve is adjusted by the foreman.")
    assert _by_stem(roles, "foreman") == "controller"


def test_known_role_is_not_overridden_by_context():
    assert _by_stem(_roles("The foreman reviews the pump."), "pump") == "actuator"
