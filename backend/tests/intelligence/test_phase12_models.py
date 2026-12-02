"""Phase 12: flow network, buffer store and feedback control models. Analytic checks, selection and validation."""
import copy
import itertools
import math
import random

import pytest

from experiments import run_experiment
from experiments.fitted_runners import discretise, expm, simc_pi
from experiments.models import FAMILIES, concept_coverage, describe_models, experiment_spec, parse_parameters, select
from intelligence.hypothesis_engine.service import generate
from intelligence.schemas import Problem
from intelligence.validation_engine.service import validate
from knowledge_base.loader import load_examples

EX = {e["id"]: e for e in load_examples()}
WATER, MILK, HEAT = EX["water_network_demo"], EX["milk_buffer_demo"], EX["office_heating_demo"]
UNRELATED = Problem("x", "x", "Some text that names nothing in particular.")


class C:  # minimal concept stand-in
    def __init__(self, t):
        self.concept_type, self.name, self.analog_name, self.id = t, "concept " + t, "Analog", t + ":x"


# ------------------------------------------------------------------ flow network
def _net(nodes, edges, vals, arm="baseline"):
    p = {"arm": arm, "nodes": [{"id": i, "type": t} for i, t in nodes],
         "edges": [dict(id=i, **{"from": a, "to": b}, **flags) for i, a, b, flags in edges]}
    p.update(vals)
    return run_experiment("flow_network_service", p).metrics


def test_parallel_edges_share_load_and_n1():
    m = _net([("s", "source"), ("t", "sink")], [("a", "s", "t", {}), ("b", "s", "t", {})],
             {"supply:s": 100.0, "demand:t": 50.0, "edge:a": 30.0, "edge:b": 70.0})
    assert m["unmet_demand_fraction"] == 0.0
    assert m["load_factor"] == pytest.approx(50 / 100)  # both paths carry the same utilisation
    assert m["n1_worst_unmet_fraction"] == pytest.approx(20 / 50)  # lose b: only 30 of 50 delivered
    assert m["n1_mean_unmet_fraction"] == pytest.approx(0.2)


def test_series_bottleneck_and_proposed_bypass():
    nodes = [("s", "source"), ("j", "junction"), ("t", "sink")]
    edges = [("a", "s", "j", {}), ("b", "j", "t", {}), ("c", "s", "t", {"proposed": True})]
    vals = {"supply:s": 100.0, "demand:t": 50.0, "edge:a": 40.0, "edge:b": 60.0, "edge:c": 20.0}
    base, prop = _net(nodes, edges, vals), _net(nodes, edges, vals, "proposed")
    assert base["load_factor"] == pytest.approx(50 / 40) and base["unmet_demand_fraction"] == pytest.approx(0.2)
    assert base["edges_in_service"] == 2 and base["bottleneck_edge_ids"] == ["a"]
    # with the bypass the cut {s} has capacity 40u + 20u against 50
    assert prop["load_factor"] == pytest.approx(50 / 60) and prop["unmet_demand_fraction"] == 0.0
    assert prop["n1_worst_unmet_fraction"] == pytest.approx(30 / 50)


def test_bidirectional_edge_carries_flow_both_ways():
    nodes = [("s", "source"), ("t", "sink")]
    one = _net(nodes, [("a", "t", "s", {})], {"supply:s": 10.0, "demand:t": 10.0, "edge:a": 10.0})
    both = _net(nodes, [("a", "t", "s", {"bidirectional": True})], {"supply:s": 10.0, "demand:t": 10.0, "edge:a": 10.0})
    assert one["delivered_fraction"] == 0.0 and both["delivered_fraction"] == 1.0


def _brute_cuts(nodes, edges, vals, scale=1.0, unlimited=False):
    """Minimum s-t cut over every subset of the real nodes (super source S and super sink T added)."""
    ids = [i for i, _ in nodes]
    best = math.inf
    for k in range(len(ids) + 1):
        for side in itertools.combinations(ids, k):
            A = set(side) | {"S"}
            cut = 0.0
            for i, t in nodes:
                if t == "source" and i not in A:
                    cut += vals["supply:" + i]
                if t == "sink" and i in A:
                    cut += vals["demand:" + i]
            for eid, a, b, flags in edges:
                c = (1e9 if unlimited else scale * vals["edge:" + eid])
                if a in A and b not in A:
                    cut += c
                if flags.get("bidirectional") and b in A and a not in A:
                    cut += c
            best = min(best, cut)
    return best


@pytest.mark.parametrize("seed", range(12))
def test_max_flow_equals_min_cut_and_load_factor_is_minimal(seed):
    rng = random.Random(seed)
    ids = [f"n{i}" for i in range(6)]
    types = ["source", "source", "sink", "sink", "junction", "junction"]
    nodes = list(zip(ids, types))
    edges, vals = [], {}
    for k in range(9):
        a, b = rng.sample(ids, 2)
        edges.append((f"e{k}", a, b, {"bidirectional": rng.random() < 0.3}))
        vals[f"edge:e{k}"] = round(rng.uniform(1, 20), 3)
    for i, t in nodes:
        if t == "source":
            vals["supply:" + i] = round(rng.uniform(5, 30), 3)
        elif t == "sink":
            vals["demand:" + i] = round(rng.uniform(5, 30), 3)
    m = _net(nodes, edges, vals)
    demand = sum(v for k, v in vals.items() if k.startswith("demand:"))
    assert m["delivered_fraction"] * demand == pytest.approx(_brute_cuts(nodes, edges, vals), rel=1e-9, abs=1e-9)
    target = _brute_cuts(nodes, edges, vals, unlimited=True)
    assert m["max_deliverable_fraction"] * demand == pytest.approx(min(target, demand), rel=1e-9)
    if target > 1e-9:
        u = m["load_factor"]
        assert _brute_cuts(nodes, edges, vals, scale=u) == pytest.approx(target, rel=1e-7)
        assert _brute_cuts(nodes, edges, vals, scale=u * 0.999) < target - 1e-9 or u == 0.0


def test_flow_runner_has_no_defaults():
    with pytest.raises(KeyError):
        _net([("s", "source"), ("t", "sink")], [("a", "s", "t", {})], {"supply:s": 1.0, "demand:t": 1.0})


# ------------------------------------------------------------------ buffer store
def _buf(arm="baseline", seed=0, **kw):
    p = dict(arm=arm, holding_cost=0.0, capacity_cost=0.0, shortage_cost=0.0, overflow_cost=0.0, added_capacity=1.0)
    p.update(kw)
    return run_experiment("buffer_store", p, seed).metrics


def test_buffer_deterministic_surplus_and_deficit():
    m = _buf(periods=10, buffer_capacity=20, initial_level=5, inflow_mean=10, inflow_sd=0, demand_mean=7, demand_sd=0)
    # level 8, 11, 14, 17, 20, then 3 per period overflows
    assert m["overflow_per_period"] * 10 == pytest.approx(15.0) and m["shortfall_fraction"] == 0.0
    assert m["mean_level"] == pytest.approx(17.0)
    m = _buf(periods=10, buffer_capacity=20, initial_level=10, inflow_mean=5, inflow_sd=0, demand_mean=8, demand_sd=0)
    assert m["shortfall_per_period"] * 10 == pytest.approx(20.0) and m["shortfall_fraction"] == pytest.approx(20 / 80)


def test_buffer_cost_formula():
    m = _buf(periods=10, buffer_capacity=20, initial_level=5, inflow_mean=10, inflow_sd=0, demand_mean=7, demand_sd=0,
             holding_cost=2.0, capacity_cost=0.5, shortage_cost=100.0, overflow_cost=3.0)
    assert m["cost_per_period"] == pytest.approx(2.0 * 17.0 + 0.5 * 20 + 3.0 * 1.5)


def test_no_store_loses_sigma_over_sqrt_2pi_each_side():
    """Capacity 0: shortfall = E[max(0, D - I)] = sigma / sqrt(2 pi) for normal I - D with zero mean."""
    m = _buf(periods=40000, buffer_capacity=0, initial_level=0, inflow_mean=1000, inflow_sd=30, demand_mean=1000, demand_sd=40, seed=1)
    expected = 50.0 / math.sqrt(2 * math.pi)
    assert m["shortfall_per_period"] == pytest.approx(expected, rel=0.03)
    assert m["overflow_per_period"] == pytest.approx(expected, rel=0.03)


def test_store_matches_reflected_random_walk_theory():
    """Zero drift walk between 0 and C: stationary level uniform (mean C/2) and loss rate at each boundary
    sigma^2 / (2 (C + 2 * 0.5826 sigma)) (diffusion limit with Siegmund's overshoot correction for Gaussian steps)."""
    sig = 50.0
    C = 20 * sig
    sh, ov, ml = [], [], []
    for s in range(4):
        m = _buf(periods=50000, buffer_capacity=C, initial_level=C / 2, inflow_mean=1000, inflow_sd=30, demand_mean=1000,
                 demand_sd=40, seed=s)
        sh.append(m["shortfall_per_period"])
        ov.append(m["overflow_per_period"])
        ml.append(m["mean_level"])
    rate = sig ** 2 / (2 * (C + 2 * 0.5826 * sig))
    assert sum(sh) / 4 == pytest.approx(rate, rel=0.05) and sum(ov) / 4 == pytest.approx(rate, rel=0.05)
    assert sum(ml) / 4 == pytest.approx(C / 2, rel=0.03)


@pytest.mark.parametrize("seed", range(5))
def test_buffer_mass_balance_and_larger_store_never_loses_more(seed):
    kw = dict(periods=500, buffer_capacity=50, added_capacity=80, initial_level=20, inflow_mean=30, inflow_sd=12,
              demand_mean=31, demand_sd=9)
    b, p = _buf("baseline", seed, **kw), _buf("proposed", seed, **kw)
    for m, cap in ((b, 50), (p, 130)):
        served = m["realised_demand_mean"] - m["shortfall_per_period"]
        lhs = 20 + 500 * (m["realised_inflow_mean"] - served - m["overflow_per_period"])
        assert lhs == pytest.approx(m["final_level"], abs=1e-6) and 0 <= m["final_level"] <= cap
    assert b["realised_inflow_mean"] == p["realised_inflow_mean"]  # same draws in both arms
    assert p["shortfall_per_period"] <= b["shortfall_per_period"] + 1e-12
    assert p["overflow_per_period"] <= b["overflow_per_period"] + 1e-12


# ------------------------------------------------------------------ feedback control
def _fc(mode="open", seed=0, **kw):
    p = dict(mode=mode, plant_gain=2.0, design_gain=2.0, sample_time=1.0, horizon=400.0, dead_time=3.0, time_constant=20.0,
             disturbance_sd=0.0, disturbance_time_constant=30.0, measurement_noise_sd=0.0)
    p.update(kw)
    return p


def test_expm_and_two_lag_discretisation():
    e = expm([[0.0, 1.0], [-1.0, 0.0]])  # rotation by 1 rad
    assert e[0][0] == pytest.approx(math.cos(1)) and e[0][1] == pytest.approx(math.sin(1))
    phi, gam = discretise(10.0, None, 1.0)
    assert phi[0][0] == pytest.approx(math.exp(-0.1)) and gam[0] == pytest.approx(1 - math.exp(-0.1))


def test_open_loop_first_order_step_is_exact():
    from experiments.fitted_runners import _simulate
    p = _fc(plant_gain=2.5, design_gain=2.0)
    ys = _simulate(p, "open", None, step=True)["y"]
    for k, y in enumerate(ys):
        t = (k + 1) * 1.0
        want = 0.0 if t <= 3.0 else 1.25 * (1 - math.exp(-(t - 3.0) / 20.0))  # K/Kd (1 - e^-(t-theta)/tau)
        assert y == pytest.approx(want, abs=1e-12)


def test_open_loop_settling_time_is_theta_plus_tau_ln50():
    m = run_experiment("feedback_control", _fc()).metrics
    assert m["overshoot"] == 0.0 and m["steady_state_error"] < 1e-6
    assert abs(m["settling_time"] - (3.0 + 20.0 * math.log(50))) <= 1.0


def test_two_lag_step_matches_analytic():
    from experiments.fitted_runners import _simulate
    p = _fc(dead_time=0.0, second_time_constant=5.0, sample_time=0.5)
    ys = _simulate(p, "open", None, step=True)["y"]
    for k in (5, 20, 60, 200):
        t = (k + 1) * 0.5
        want = 1 - (20 * math.exp(-t / 20) - 5 * math.exp(-t / 5)) / (20 - 5)
        assert ys[k] == pytest.approx(want, abs=1e-9)


def test_proportional_control_steady_state_error():
    m = run_experiment("feedback_control", _fc("p", kc=1.5, dead_time=0.0, horizon=2000.0)).metrics
    assert m["steady_state_error"] == pytest.approx(1 / (1 + 2.0 * 1.5), rel=1e-6)  # y_ss = K Kc / (1 + K Kc)


def test_pi_removes_steady_state_error_and_simc_formula():
    d = simc_pi(2.0, 20.0, 3.0, 1.0)
    theta = 3.5
    assert d["kc"] == pytest.approx(20.0 / (2.0 * 2 * theta)) and d["ti"] == pytest.approx(min(20.0, 8 * theta))
    m = run_experiment("feedback_control", _fc("pi", kc=d["kc"], ti=d["ti"], horizon=1000.0)).metrics
    assert m["stable"] == 1.0 and m["steady_state_error"] < 1e-6 and m["settled_within_horizon"] == 1.0


def test_open_loop_output_variance_matches_ar1_through_lag():
    """y[k+1] = a y[k] + (1 - a) w[k], w AR(1) with phi and variance s^2: Var y = (1-a)^2 s^2 (1 + a phi) / ((1 - a^2)(1 - a phi))."""
    a, phi = math.exp(-0.1), math.exp(-1 / 20)
    want = (1 - a) ** 2 * (1 + a * phi) / ((1 - a * a) * (1 - a * phi))
    got = sum(run_experiment("feedback_control", _fc(horizon=40000.0, dead_time=0.0, time_constant=10.0, disturbance_sd=1.0,
                                                     disturbance_time_constant=20.0), s).metrics["rms_error"] ** 2 for s in range(5)) / 5
    assert got == pytest.approx(want, rel=0.04)


def test_perfect_feedforward_without_delay_cancels_the_disturbance():
    m = run_experiment("feedback_control", _fc("feedforward", dead_time=0.0, disturbance_sd=1.0, disturbance_measurement_sd=0.0), 3).metrics
    o = run_experiment("feedback_control", _fc("open", dead_time=0.0, disturbance_sd=1.0), 3).metrics
    assert m["rms_error"] < 1e-12 < o["rms_error"]


def test_unstable_loop_is_reported_finite():
    m = run_experiment("feedback_control", _fc("pi", kc=50.0, ti=1.0, disturbance_sd=1.0)).metrics
    assert m["stable"] == 0.0 and all(math.isfinite(v) for v in m.values())


def test_feedback_runner_has_no_defaults():
    p = _fc("pi", kc=1.0, ti=10.0)
    del p["measurement_noise_sd"]
    with pytest.raises(KeyError):
        run_experiment("feedback_control", p)


# ------------------------------------------------------------------ selection and validation
def test_concept_coverage_uses_existing_concept_types():
    from intelligence.transformation_engine.service import CONCEPT_TYPES
    cov = concept_coverage()
    assert set(cov) <= set(CONCEPT_TYPES)
    assert cov["add_buffer"] == ["buffer_store"] and "flow_network" in cov["distribute_load"]
    assert "feedback_control" in cov["close_feedback_loop"] and "feedback_control" in cov["add_sensing"]
    assert {m["id"] for m in describe_models()} == {f.id for f in FAMILIES}


@pytest.mark.parametrize("ex,concept,model", [(WATER, "distribute_load", "flow_network"), (MILK, "add_buffer", "buffer_store"),
                                              (HEAT, "close_feedback_loop", "feedback_control"), (HEAT, "add_sensing", "feedback_control")])
def test_examples_fit_their_model_whatever_the_wording(ex, concept, model):
    fit, req = select(concept, (), parse_parameters(ex["parameters"]))
    assert fit is not None and fit.family.id == model, req
    # selection reads parameters only: the same parameters on unrelated text give the same plan
    spec = generate([C(concept)], UNRELATED, parameters=parse_parameters(ex["parameters"]))[0].experiment
    assert spec["model"]["id"] == model


@pytest.mark.parametrize("ex,concept", [(MILK, "add_buffer"), (HEAT, "close_feedback_loop"), (HEAT, "add_sensing")])
def test_every_needed_record_is_required(ex, concept):
    fit, _ = select(concept, (), parse_parameters(ex["parameters"]))
    for name in fit.plan.needs:
        raw = copy.deepcopy(ex["parameters"])
        raw["records"] = [r for r in raw["records"] if r["name"] != name]
        f2, req = select(concept, (), parse_parameters(raw))
        cov = next(c for c in req["covering_models"] if c["model"] == fit.family.id)
        assert f2 is None and [m["name"] for m in cov["missing_records"]] == [name], name


def test_network_without_proposed_edge_names_what_is_missing():
    raw = copy.deepcopy(WATER["parameters"])
    raw["network"]["edges"] = [e for e in raw["network"]["edges"] if not e.get("proposed")]
    fit, req = select("distribute_load", (), parse_parameters(raw))
    cov = next(c for c in req["covering_models"] if c["model"] == "flow_network")
    assert fit is None and any("proposed" in m for m in cov["missing"]) and cov["structured_inputs"] == ["network"]
    fit, req = select("distribute_load", (), parse_parameters({"records": []}))
    assert fit is None and any(m.startswith("network") for c in req["covering_models"] for m in c["missing"])


@pytest.mark.parametrize("name,unit,msg", [("demand_sd", "L/week", "expected L/day"), ("initial_level", "kg", "expected L"),
                                           ("holding_cost", "EUR/L", "expected EUR/L/day"), ("periods", "hour", "expected day")])
def test_buffer_unit_consistency_is_checked(name, unit, msg):
    raw = copy.deepcopy(MILK["parameters"])
    next(r for r in raw["records"] if r["name"] == name)["unit"] = unit
    fit, req = select("add_buffer", (), parse_parameters(raw))
    assert fit is None and any(msg in p for p in req["covering_models"][0]["unit_problems"])


def test_feedback_unit_and_sampling_checks():
    raw = copy.deepcopy(HEAT["parameters"])
    next(r for r in raw["records"] if r["name"] == "dead_time")["unit"] = "s"
    fit, req = select("close_feedback_loop", (), parse_parameters(raw))
    probs = next(c for c in req["covering_models"] if c["model"] == "feedback_control")["unit_problems"]
    assert fit is None and any("dead_time has unit 's'" in p for p in probs)
    raw = copy.deepcopy(HEAT["parameters"])
    r = next(r for r in raw["records"] if r["name"] == "sample_time")
    r.update(nominal=200.0, low=200.0, high=200.0)
    fit, req = select("close_feedback_loop", (), parse_parameters(raw))
    assert fit is None


@pytest.mark.parametrize("change,msg", [
    ({"name": "time_constant", "low": -1.0}, "must be above 0"),
    ({"name": "plant_gain", "low": -0.1}, "must not include zero"),
    ({"name": "sample_time", "high": 3.0}, "one value"),
    ({"name": "time_constant", "unit": ""}, "needs a unit"),
    ({"name": "periods", "nominal": 36.5, "low": 36.5, "high": 36.5}, "whole number"),
    ({"name": "max_shortfall_fraction", "nominal": 2.0, "low": 2.0, "high": 2.0}, "at most 1"),
])
def test_parse_rejects_out_of_range_model_parameters(change, msg):
    base = {"name": change["name"], "unit": "x", "nominal": 1.0, "low": 1.0, "high": 1.0, "kind": "user_input"}
    rec = dict(base, **change)
    rec["nominal"] = min(max(rec["nominal"], rec["low"]), rec["high"])
    with pytest.raises(ValueError, match=msg):
        parse_parameters({"records": [rec]})


@pytest.mark.parametrize("net,msg", [
    ({"unit": "", "nodes": [{"id": "a", "type": "junction"}], "edges": []}, "unit is required"),
    ({"unit": "x", "nodes": [{"id": "a", "type": "junction"}, {"id": "a", "type": "junction"}], "edges": []}, "duplicate node"),
    ({"unit": "x", "nodes": [{"id": "a", "type": "junction"}], "edges": [{"id": "e", "from": "a", "to": "zz", "nominal": 1, "low": 1, "high": 1}]}, "node ids"),
    ({"unit": "x", "nodes": [{"id": "a", "type": "junction"}, {"id": "b", "type": "junction"}],
      "edges": [{"id": "e", "from": "a", "to": "b", "nominal": 0, "low": 0, "high": 0}]}, "above 0"),
    ({"unit": "x", "nodes": [{"id": "1bad", "type": "junction"}], "edges": []}, "start with a letter"),
    ({"unit": "x", "nodes": [{"id": f"n{i}", "type": "junction"} for i in range(31)], "edges": []}, "1 to 30"),
    ({"unit": "x", "nodes": [{"id": "s", "type": "source", "nominal": 5, "low": 6, "high": 7}], "edges": []}, "low <= nominal"),
    ({"unit": "x", "nodes": [{"id": "s", "type": "source", "nominal": 5, "low": 5, "high": 5, "kind": "measured"}], "edges": []}, "source"),
    ({"unit": "x", "nodes": [{"id": "s", "type": "junction", "nominal": 5}], "edges": []}, "junction has no"),
])
def test_parse_rejects_bad_networks(net, msg):
    with pytest.raises(ValueError, match=msg):
        parse_parameters({"network": net})


def test_parse_bounds_strings_and_counts():
    long = {"name": "a", "unit": "u" * 41, "nominal": 1, "low": 1, "high": 1, "kind": "user_input"}
    with pytest.raises(ValueError, match="unit"):
        parse_parameters({"records": [long]})
    with pytest.raises(ValueError, match="at most 100"):
        parse_parameters({"records": [dict(long, name=f"r{i}", unit="u") for i in range(101)]})
    with pytest.raises(ValueError, match="note"):
        parse_parameters({"note": "x" * 501})
    with pytest.raises(ValueError, match="reserved"):
        parse_parameters({"records": [dict(long, name="edge:x", unit="u")]})


@pytest.mark.parametrize("ex,concept,metric", [(WATER, "distribute_load", "load_factor"), (MILK, "add_buffer", "cost_per_period"),
                                               (HEAT, "close_feedback_loop", "rms_error"), (HEAT, "add_sensing", "rms_error")])
def test_fitted_validation_is_paired_and_uses_the_problem_values(ex, concept, metric):
    p = parse_parameters(ex["parameters"])
    h = generate([C(concept)], UNRELATED, parameters=p)[0]
    v = validate(h, seeds=(0, 1, 2))
    ev = v.evidence
    assert ev["metric"] == metric and ev["model"]["parameter_records"]
    assert {r["kind"] for r in ev["model"]["parameter_records"]} == {"user_input"}
    sc = ev["sensitivity"]["scenarios"][0]
    assert sc["ranges"] and 0.0 <= sc["fraction_proposed_better"] <= 1.0
    # nominal run equals the runner called directly with the example's nominal values
    direct = [run_experiment(h.experiment["kind"], h.experiment["baseline"], s).metrics[metric] for s in ev["seeds"]]
    assert ev["baseline_mean"] == pytest.approx(sum(direct) / len(direct))
    names = {r["name"] for r in ev["model"]["parameter_records"]}
    if ex is WATER:
        assert "edge:works_east_main" in names and h.experiment["baseline"]["edge:trunk"] == 80.0
    else:
        recs = {r["name"]: r["nominal"] for r in ex["parameters"]["records"]}
        for n in names & set(recs):
            assert h.experiment["baseline"][n] == recs[n]


def test_controller_design_comes_from_the_nominal_plant():
    fit, _ = select("close_feedback_loop", (), parse_parameters(HEAT["parameters"]))
    spec = experiment_spec(fit)
    r = {x["name"]: x["nominal"] for x in HEAT["parameters"]["records"]}
    d = simc_pi(r["plant_gain"], r["time_constant"], r["dead_time"], r["sample_time"])
    assert spec["proposed"]["kc"] == pytest.approx(d["kc"]) and spec["proposed"]["ti"] == pytest.approx(d["ti"])
    assert "kc" not in {x["path"] for x in spec["sensitivity"]["scenarios"][0]["ranges"]}


def test_examples_are_labelled_illustrative():
    for ex in (WATER, MILK, HEAT):
        assert ex["illustrative"] and "ILLUSTRATIVE" in ex["parameters"]["note"]
        recs = ex["parameters"]["records"] + [x for x in (ex["parameters"].get("network") or {}).get("nodes", []) + (ex["parameters"].get("network") or {}).get("edges", []) if "nominal" in x]
        assert all(r["kind"] == "user_input" for r in recs)
        assert all("illustrative" in r["source"] or r["source"] == "stated in the problem statement" for r in recs)
