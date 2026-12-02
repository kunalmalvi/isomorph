"""Regression tests for review findings, updated in phase 11: no template experiments, fitted models only."""
import pytest

from experiments.models import parse_parameters
from intelligence.hypothesis_engine.service import experiment_for, plan_for
from intelligence.schemas import Problem, Variable
from intelligence.validation_engine.service import validate
from intelligence.schemas import Hypothesis

CONCEPTS = ["close_feedback_loop", "add_sensing", "add_buffer", "distribute_load", "allocate_resources", "add_dissipation_path"]


def _hyp(spec, req=None):
    return Hypothesis(id="h1", statement="s", prediction="p", falsifier="f", category="efficiency", provenance="computation",
                      status="untested", experiment=spec, based_on=[], model_requirements=req)


@pytest.mark.parametrize("concept", CONCEPTS)
def test_no_template_experiment_without_problem_parameters(concept):
    p = Problem("p", "t", "s")
    spec, req = plan_for(concept, p)
    assert spec is None and experiment_for(concept, p) is None
    assert req["status"] == "no_fitted_model" and req["generic_need"]
    v = validate(_hyp(spec, req))
    assert v.outcome == "untested"
    assert v.evidence["reason"] == "no fitted model for this problem"
    assert "No fitted model for this problem" in v.caveats


def test_stated_variables_alone_do_not_fit_the_rolling_model():
    # before phase 11 these three variables triggered the rolling model with default friction, radius and material
    p = Problem("p", "t", "s", variables=[Variable("reduction", "%", value=20.0), Variable("thickness", "mm", value=2.0),
                                           Variable("width", "mm", value=1000.0)])
    spec, req = plan_for("close_feedback_loop", p)
    assert spec is None
    missing = req["covering_models"][0]["missing"]
    assert {"roll_radius_mm", "friction", "material", "mill_modulus_kn_per_mm", "tolerance_mm"} <= set(missing)
    assert "thickness_mm" not in missing and "reduction_percent" not in missing  # read from the stated variables


@pytest.mark.parametrize("missing", ["reduction", "thickness", "width"])
def test_unset_variable_is_reported_missing_instead_of_raising(missing):
    vals = {"reduction": 20.0, "thickness": 2.0, "width": 1000.0}
    vals[missing] = None
    p = Problem("p", "t", "s", variables=[Variable(k, "%" if k == "reduction" else "mm", value=v) for k, v in vals.items()])
    spec, req = plan_for("close_feedback_loop", p)
    assert spec is None
    name = {"reduction": "reduction_percent", "thickness": "thickness_mm", "width": "width_mm"}[missing]
    assert name in req["covering_models"][0]["missing"]


def test_illustrative_flag_still_caps_a_hand_written_spec():
    spec = {"kind": "queueing", "baseline": {"arrival_rate": 0.9, "service_rate": 1.0, "servers": 1, "capacity": 3},
            "proposed": {"arrival_rate": 0.9, "service_rate": 1.0, "servers": 1, "capacity": 12},
            "metric": "loss_fraction", "direction": "lower", "illustrative": True}
    assert validate(_hyp(spec), seeds=(0, 1, 2)).outcome == "inconclusive"


def test_wrong_unit_is_named():
    recs = parse_parameters({"records": [{"name": "friction", "unit": "-", "nominal": 0.08, "low": 0.08, "high": 0.08, "kind": "user_input"},
                                         {"name": "roll_radius_mm", "unit": "in", "nominal": 4.0, "low": 4.0, "high": 4.0, "kind": "user_input"}]})
    _, req = plan_for("distribute_load", Problem("p", "t", "s"), parameters=recs)
    assert any("roll_radius_mm has unit 'in'" in u for u in req["covering_models"][0]["unit_problems"])
