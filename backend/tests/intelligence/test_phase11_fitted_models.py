"""Phase 11: relationship-consistent mapping, fitted-model selection, robustness rule and caveat de-duplication."""
import copy
import json
import os

import pytest

from experiments import run_experiment
from experiments.models import parse_parameters, select, experiment_spec
from intelligence.hypothesis_engine.service import generate, plan_for
from intelligence.mapping_engine import map_graphs
from intelligence.perception import perceive_text
from intelligence.schemas import Graph, Problem
from intelligence.validation_engine import service as vs
from intelligence.validation_engine.service import join_unique, validate
from knowledge_base.loader import load_examples, load_systems

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
ROLLER = next(e for e in load_examples() if e["id"] == "roller_strip_demo")


class C:  # minimal concept stand-in
    def __init__(self, t):
        self.concept_type, self.name, self.analog_name, self.id = t, "concept " + t, "Analog", t + ":x"


def _g(nodes, edges):
    return Graph.from_dict({"nodes": [{"id": i, "label": i, "role": r} for i, r in nodes],
                            "edges": [{"id": f"e{k}", "source": s, "target": t, "relation": rel} for k, (s, t, rel) in enumerate(edges)]})


# ------------------------------------------------------------------ mapping
def test_reversed_dissipation_and_opposite_sign_pairs_are_rejected_with_reason():
    # problem: friction dissipates INTO energy. analog: room dissipates INTO loss. Same roles, opposite parts.
    src = _g([("friction", "dissipater"), ("energy", "medium"), ("operator", "controller"), ("screw", "actuator")],
             [("friction", "energy", "dissipates_to"), ("operator", "screw", "controls")])
    tgt = _g([("room", "medium"), ("loss", "dissipater"), ("shade", "regulator"), ("glazing", "conduit")],
             [("room", "loss", "dissipates_to"), ("shade", "glazing", "constrains"), ("glazing", "room", "flows_to")])
    m = map_graphs(src, tgt)
    pairs = {(a, b) for a, b, _ in m.node_pairs}
    assert ("energy", "room") not in pairs and ("friction", "loss") not in pairs and ("operator", "shade") not in pairs
    rej = {(r["source"], r["target"]): r["reason"] for r in m.rejected_pairs}
    assert ("energy", "room") in rej and "disagree" in rej[("energy", "room")]
    assert ("operator", "shade") in rej
    assert m.excluded_counts["role_incompatible"] > 0


def test_agreeing_pair_is_kept():
    src = _g([("pump", "source"), ("pipe", "conduit")], [("pump", "pipe", "flows_to")])
    tgt = _g([("heart", "source"), ("artery", "conduit")], [("heart", "artery", "flows_to")])
    m = map_graphs(src, tgt)
    assert {(a, b) for a, b, _ in m.node_pairs} == {("pump", "heart"), ("pipe", "artery")}
    assert m.edge_f1 == 1.0 and not m.rejected_pairs


def test_entity_kind_mismatch_is_never_a_candidate():
    src = Graph.from_dict({"nodes": [{"id": "a", "label": "a", "role": "source", "kind": "quantity"}], "edges": []})
    tgt = Graph.from_dict({"nodes": [{"id": "b", "label": "b", "role": "source", "kind": "entity"}], "edges": []})
    m = map_graphs(src, tgt)
    assert not m.node_pairs and m.excluded_counts["kind_incompatible"] == 1


def test_roller_demo_no_longer_maps_energy_to_room_air():
    """The observed bad mapping: energy -> room, friction -> loss, operator -> shade against passive solar gain."""
    problem = perceive_text(ROLLER["statement"], ROLLER["title"]).problem
    solar = next(s for s in load_systems() if s.id == "arch_passive_solar_mass")
    m = map_graphs(problem.graph, solar.graph)
    pairs = {(a, b) for a, b, _ in m.node_pairs}
    assert not pairs & {("energy", "room"), ("friction", "loss"), ("operator", "shade")}
    assert {r["source"] for r in m.rejected_pairs} >= {"energy", "friction", "operator"}


# ------------------------------------------------------------------ model selection
def test_roller_parameters_fit_the_rolling_model_for_gauge_ideas():
    p = parse_parameters(ROLLER["parameters"])
    for ct in ("close_feedback_loop", "add_sensing", "distribute_load"):
        fit, req = select(ct, (), p)
        assert fit is not None and req["status"] == "fitted" and fit.family.id == "strip_rolling", ct
    # phase 16: queue_service and resource_allocation cover overload protection and allocation, but roller records give them nothing they need
    fit, req = select("add_overload_protection", (), p)
    assert fit is None and [c["model"] for c in req["covering_models"]] == ["queue_service"]
    assert "arrival_rate" in req["covering_models"][0]["missing"]
    fit, req = select("allocate_resources", (), p)
    assert fit is None and [c["model"] for c in req["covering_models"]] == ["resource_allocation"]
    assert "budget" in req["covering_models"][0]["missing"]
    # unknown or uncovered concept type has no covering model
    fit, req = select("uncovered_custom_idea", (), p)
    assert fit is None and req["status"] == "no_fitted_model" and not req["covering_models"]
    # phase 15: the Newton cooling model covers add_dissipation_path, but the roller records give it nothing it needs
    fit, req = select("add_dissipation_path", (), p)
    assert fit is None and [c["model"] for c in req["covering_models"]] == ["newton_cooling"]
    # phase 12: the buffer model covers add_buffer, but the roller records give it nothing it needs
    fit, req = select("add_buffer", (), p)
    assert fit is None and [c["model"] for c in req["covering_models"]] == ["buffer_store"]
    assert "inflow_mean" in req["covering_models"][0]["missing"]


def test_selection_depends_on_parameters_not_on_wording():
    p = parse_parameters(ROLLER["parameters"])
    unrelated = Problem("x", "x", "A pump moves fluid through a pipe.")
    assert plan_for("close_feedback_loop", unrelated, parameters=p)[0] is not None
    roller_text_only = perceive_text(ROLLER["statement"], ROLLER["title"]).problem
    spec, req = plan_for("close_feedback_loop", roller_text_only)
    assert spec is None and "roll_radius_mm" in req["covering_models"][0]["missing"]


def test_spec_uses_the_problem_records_and_both_materials():
    fit, _ = select("close_feedback_loop", (), parse_parameters(ROLLER["parameters"]))
    spec = experiment_spec(fit)
    recs = {r["name"]: r for r in ROLLER["parameters"]["records"]}
    assert spec["baseline"]["friction"] == recs["friction"]["nominal"]
    assert spec["baseline"]["reduction"] == pytest.approx(recs["reduction_percent"]["nominal"] / 100)
    assert spec["baseline"]["mill_modulus_kn_per_mm"] == recs["mill_modulus_kn_per_mm"]["nominal"]
    assert spec["baseline"]["material"] == "copper" and spec["model"]["scenarios"] == ["copper", "silver"]
    sampled = {r["path"] for r in spec["sensitivity"]["scenarios"][0]["ranges"]}
    assert sampled == {"friction", "roll_radius_mm", "mill_modulus_kn_per_mm", "material.K", "material.n"}
    assert spec["sensitivity"]["criteria"] == [{"metric": "rms_dev_mm", "op": "<=", "value": 0.02, "from": "tolerance_mm"}]


def test_unknown_material_is_reported_not_guessed():
    raw = copy.deepcopy(ROLLER["parameters"])
    raw["categorical"] = {"material": ["unobtainium"]}
    fit, req = select("close_feedback_loop", (), parse_parameters(raw))
    assert fit is None and any("unobtainium" in m for m in req["covering_models"][0]["missing"])


@pytest.mark.parametrize("bad", [{"records": "x"}, {"records": [{"name": "a"}]}, {"other": 1},
                                 {"records": [], "categorical": {"material": []}}])
def test_invalid_parameters_raise(bad):
    with pytest.raises(ValueError):
        parse_parameters(bad)


# ------------------------------------------------------------------ validation
def test_fitted_validation_reports_sensitivity_and_agrees_with_the_script_nominal():
    p = parse_parameters(ROLLER["parameters"])
    h = generate([C("close_feedback_loop")], Problem("x", "x", "s"), parameters=p)[0]
    v = validate(h)
    sens = v.evidence["sensitivity"]
    assert [s["scenario"] for s in sens["scenarios"]] == ["copper", "silver"]
    assert all(0 <= s["fraction_proposed_better"] <= 1 and s["samples"] == 60 for s in sens["scenarios"])
    assert v.outcome == "supported" and sens["min_fraction_proposed_better"] >= 0.9
    assert v.method.startswith("fitted model: Flat strip cold rolling")
    # same nominal numbers as the rolling gauge runner called directly with the demo values
    direct = [run_experiment("strip_rolling_gauge", dict(h.experiment["baseline"]), s).metrics["rms_dev_mm"] for s in range(20)]
    assert v.evidence["baseline_mean"] == pytest.approx(sum(direct) / 20)


def test_not_robust_nominal_support_is_downgraded(monkeypatch):
    p = parse_parameters(ROLLER["parameters"])
    h = generate([C("close_feedback_loop")], Problem("x", "x", "s"), parameters=p)[0]
    real = vs.sensitivity

    def weak(spec):
        out = real(dict(spec, sensitivity=dict(spec["sensitivity"], samples=4)))
        out["scenarios"][0]["fraction_proposed_better"] = 0.5
        out["min_fraction_proposed_better"] = 0.5
        return out
    monkeypatch.setattr(vs, "sensitivity", weak)
    v = validate(h, seeds=(0, 1, 2))
    assert v.outcome == "inconclusive" and v.caveats.startswith("NOT ROBUST")


def test_feedforward_mode_leaves_open_and_feedback_arms_unchanged():
    fit, _ = select("add_sensing", (), parse_parameters(ROLLER["parameters"]))
    base = experiment_spec(fit)["baseline"]
    # values recorded before the feedforward mode existed (phase 10 run_demo output)
    assert run_experiment("strip_rolling_gauge", base, 0).metrics["rms_dev_mm"] > 0
    open_mean = sum(run_experiment("strip_rolling_gauge", base, s).metrics["rms_dev_mm"] for s in range(20)) / 20
    fb_mean = sum(run_experiment("strip_rolling_gauge", dict(base, mode="feedback"), s).metrics["rms_dev_mm"] for s in range(20)) / 20
    assert open_mean == pytest.approx(0.01688659931102533, rel=1e-9)
    assert fb_mean == pytest.approx(0.009033708634452627, rel=1e-9)
    with pytest.raises(ValueError):
        run_experiment("strip_rolling_gauge", dict(base, mode="nonsense"), 0)


def test_caveats_have_no_repeated_sentence():
    p = parse_parameters(ROLLER["parameters"])
    for ct in ("close_feedback_loop", "add_sensing", "add_buffer"):
        v = validate(generate([C(ct)], Problem("x", "x", "s"), parameters=p)[0], seeds=(0, 1, 2))
        sents = [s.strip().lower() for s in v.caveats.split(". ") if s.strip()]
        assert len(sents) == len(set(sents)), ct
        assert v.caveats.count("Simulation results come from simplified models") <= 1
    assert join_unique(["A b. C d.", "C d. E f."]) == "A b. C d. E f."


def test_no_fit_validation_says_what_is_needed():
    v = validate(generate([C("add_buffer")], Problem("x", "x", "s"))[0])
    assert v.outcome == "untested" and v.method == "none"
    assert "No fitted model for this problem" in v.caveats and "inflow and outflow" in v.caveats
    assert v.evidence["requirements"]["generic_need"]


def test_demo_file_and_examples_loader_agree():
    with open(os.path.join(ROOT, "data", "demo", "roller_problem.json"), encoding="utf-8") as f:
        spec = json.load(f)
    assert ROLLER["statement"] == spec["statement"]
    assert ROLLER["parameters"] == {"records": spec["parameter_records"], "categorical": spec["categorical_parameters"]}
