"""Phase 15: the cooling cup of coffee example and its Newton cooling model.

The runner is checked against the exact solution of dT/dt = -k (T - ambient), and the example is checked through the
general pipeline. Nothing here depends on the example's wording: selection reads the parameter records only."""
import copy
import math

import pytest

from experiments import run_experiment
from experiments.fitted_runners import cooling_curve
from experiments.models import experiment_spec, parse_parameters, select
from intelligence.hypothesis_engine.service import generate
from intelligence.schemas import Problem
from intelligence.validation_engine.service import validate
from knowledge_base import load_domains, load_systems
from knowledge_base.loader import load_examples
from intelligence.domain_engine import DomainRegistry
from intelligence.pipeline import investigate

COFFEE = {e["id"]: e for e in load_examples()}["coffee_cooling_demo"]
REC = {r["name"]: r["nominal"] for r in COFFEE["parameters"]["records"]}


class C:
    def __init__(self, t):
        self.concept_type, self.name, self.analog_name, self.id = t, "concept " + t, "Analog", t + ":x"


def _params(arm="baseline", **over):
    p = {k: REC[k] for k in ("initial_temp", "ambient_temp", "cooling_rate", "added_cooling_rate", "target_temp",
                              "sim_duration", "sim_step")}
    p.update(arm=arm, **over)
    return p


def _exact_time(t0, ta, tt, k):
    return math.log((t0 - ta) / (tt - ta)) / k


def test_curve_matches_the_exact_solution():
    curve = cooling_curve(90.0, 21.0, 0.034, 30.0, 0.1)
    for i in (0, 10, 100, 300):
        assert curve[i] == pytest.approx(21.0 + 69.0 * math.exp(-0.034 * i * 0.1), abs=1e-9)


@pytest.mark.parametrize("k,t0,ta,tt", [(0.034, 90.0, 21.0, 60.0), (0.1, 80.0, 20.0, 40.0), (0.02, 95.0, 18.0, 70.0)])
def test_time_to_target_matches_the_analytic_value(k, t0, ta, tt):
    m = run_experiment("newton_cooling", _params(cooling_rate=k, initial_temp=t0, ambient_temp=ta, target_temp=tt,
                                                 sim_duration=200.0)).metrics
    assert m["reached_target"] == 1.0
    assert m["time_to_target"] == pytest.approx(_exact_time(t0, ta, tt, k), abs=2e-3)


def test_added_loss_path_cools_faster_and_ends_cooler():
    base, prop = (run_experiment("newton_cooling", _params(a)).metrics for a in ("baseline", "proposed"))
    assert prop["time_to_target"] < base["time_to_target"]
    assert prop["final_temp"] < base["final_temp"]
    assert prop["total_rate"] == pytest.approx(REC["cooling_rate"] + REC["added_cooling_rate"])
    assert base["time_to_target"] == pytest.approx(_exact_time(90.0, 21.0, 60.0, 0.034), abs=2e-3)
    assert prop["time_to_target"] == pytest.approx(_exact_time(90.0, 21.0, 60.0, 0.084), abs=2e-3)


def test_time_to_target_falls_as_the_rate_rises_and_final_temp_never_crosses_ambient():
    times = [run_experiment("newton_cooling", _params(cooling_rate=k)).metrics["time_to_target"] for k in (0.02, 0.03, 0.05, 0.08)]
    assert times == sorted(times, reverse=True) and len(set(times)) == 4
    m = run_experiment("newton_cooling", _params(cooling_rate=0.5, sim_duration=200.0)).metrics
    assert 21.0 < m["final_temp"] < 21.001


def test_target_never_reached_is_reported_not_hidden():
    m = run_experiment("newton_cooling", _params(cooling_rate=0.001)).metrics
    assert m["reached_target"] == 0.0 and m["time_to_target"] == pytest.approx(30.0)
    assert run_experiment("newton_cooling", _params(initial_temp=50.0)).metrics["time_to_target"] == 0.0


def test_runner_has_no_defaults():
    p = _params()
    del p["ambient_temp"]
    with pytest.raises(KeyError):
        run_experiment("newton_cooling", p)
    with pytest.raises(ValueError):
        run_experiment("newton_cooling", _params(arm="sideways"))


def test_example_fits_whatever_the_wording_and_is_illustrative():
    fit, req = select("add_dissipation_path", (), parse_parameters(COFFEE["parameters"]))
    assert fit is not None and fit.family.id == "newton_cooling", req
    h = generate([C("add_dissipation_path")], Problem("x", "x", "Some unrelated text."), parameters=parse_parameters(COFFEE["parameters"]))[0]
    assert h.experiment["model"]["id"] == "newton_cooling"
    assert COFFEE["illustrative"] and "ILLUSTRATIVE" in COFFEE["parameters"]["note"]
    assert all(r["kind"] == "user_input" and r["verification"] == "illustrative_not_measured" for r in COFFEE["parameters"]["records"])


def test_validation_uses_the_example_numbers_and_reports_the_trade_off():
    h = generate([C("add_dissipation_path")], Problem("x", "x", "t"), parameters=parse_parameters(COFFEE["parameters"]))[0]
    v = validate(h)
    ev = v.evidence
    assert v.outcome == "supported" and ev["metric"] == "time_to_target" and ev["n"] == 1
    assert ev["baseline_mean"] == pytest.approx(_exact_time(90.0, 21.0, 60.0, 0.034), abs=2e-3)
    assert ev["proposed_mean"] == pytest.approx(_exact_time(90.0, 21.0, 60.0, 0.084), abs=2e-3)
    sc = ev["sensitivity"]["scenarios"][0]
    assert sc["fraction_proposed_better"] == 1.0
    # the 10 minute limit from the statement: the present mug misses it, the added path meets it
    assert sc["baseline_pass_fraction"] == 0.0 and sc["proposed_pass_fraction"] == 1.0
    assert any(o["metric"] == "final_temp" and o["proposed_mean"] < o["baseline_mean"] for o in ev["other_metric_changes"])


def test_a_broken_model_would_be_noticed_by_the_validation():
    # with no added loss path the idea must not be supported: the arms are identical
    raw = copy.deepcopy(COFFEE["parameters"])
    for r in raw["records"]:
        if r["name"] == "added_cooling_rate":
            r.update(nominal=0.0, low=0.0, high=0.0)
    h = generate([C("add_dissipation_path")], Problem("x", "x", "t"), parameters=parse_parameters(raw))[0]
    assert validate(h).outcome != "supported"


@pytest.mark.parametrize("name,change,msg", [
    ("target_temp", {"nominal": 15.0, "low": 15.0, "high": 15.0}, "above ambient_temp"),
    ("target_temp", {"nominal": 95.0, "low": 95.0, "high": 95.0}, "below initial_temp"),
    ("cooling_rate", {"unit": "1/hour"}, "expected 1/min"),
    ("ambient_temp", {"unit": "K"}, "initial_temp unit"),
    ("sim_step", {"nominal": 5.0, "low": 5.0, "high": 5.0}, "sim_step is too large"),
    ("max_wait", {"nominal": 40.0, "low": 40.0, "high": 40.0}, "max_wait must not exceed"),
])
def test_cooling_input_checks(name, change, msg):
    raw = copy.deepcopy(COFFEE["parameters"])
    for r in raw["records"]:
        if r["name"] == name:
            r.update(change)
    fit, req = select("add_dissipation_path", (), parse_parameters(raw))
    probs = next(c for c in req["covering_models"] if c["model"] == "newton_cooling")["unit_problems"]
    assert fit is None and any(msg in p for p in probs), probs


def test_every_needed_record_is_required():
    fit, _ = select("add_dissipation_path", (), parse_parameters(COFFEE["parameters"]))
    for name in fit.plan.needs:
        raw = copy.deepcopy(COFFEE["parameters"])
        raw["records"] = [r for r in raw["records"] if r["name"] != name]
        f2, req = select("add_dissipation_path", (), parse_parameters(raw))
        cov = next(c for c in req["covering_models"] if c["model"] == "newton_cooling")
        assert f2 is None and [m["name"] for m in cov["missing_records"]] == [name], name


def test_general_pipeline_proposes_the_dissipation_idea_and_simulates_it():
    r = investigate(COFFEE["statement"], load_systems(), DomainRegistry(load_domains()), title=COFFEE["title"],
                    seeds=(0, 1), parameters=COFFEE["parameters"])
    by = {h.id.split("-", 1)[1]: v for h, v in zip(r["hypotheses"], r["validations"])}
    assert by["add_dissipation_path"].evidence["model"]["id"] == "newton_cooling"
    assert by["add_dissipation_path"].outcome == "supported"
