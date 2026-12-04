"""Tests for automatic prose numeric parameter extraction and enriched CSV parsing."""
from __future__ import annotations

from experiments.models import experiment_spec, select
from experiments.runners import run_experiment
from isomorph_app.app import App
from isomorph_app.config import AppConfig
from isomorph_app.local_api import dispatch
from intelligence.perception.service import perceive_csv, perceive_text


def test_prose_queue_metrics_auto_simulate_without_manual_form(tmp_path):
    text = (
        "Our checkout service receives arrival rate 18 req/s across 4 servers with service rate 5 req/s "
        "and queue capacity 60 requests. Slow calls hit timeout threshold 0.8 s, triggering retry probability 0.75, "
        "and shedding load beyond shed threshold 6 requests prevents tail collapse."
    )
    app = App(AppConfig(home=str(tmp_path)), synchronous=True)
    rec = app.start_run(text=text, title="Queue prose auto-params")
    full = dispatch(app, "GET", "/discoveries/" + rec["id"] + "?outputs=true")["body"]
    assert full["status"] == "done", full.get("error")
    val_stage = next(s["output"] for s in full["stages"] if s["name"] == "validation")
    outcomes = {v["hypothesis_id"]: v for v in val_stage["validations"]}
    simulated = [v for v in outcomes.values() if v["outcome"] in ("supported", "refuted", "inconclusive")]
    assert simulated, f"expected prose variables to simulate at least one hypothesis, got: {outcomes}"
    assert any("queue_service" in (v.get("method") or "") for v in simulated)


def test_prose_budget_metrics_auto_simulate_resource_allocation():
    text = (
        "We want to allocate budget 10000 USD across num uses 5 channels with top marginal gain 120 points, "
        "decay ratio 0.65, and saturation scale 2500 USD so marginal utility exceeds equal split."
    )
    perc = perceive_text(text, title="Budget split")
    var_names = {v.name for v in perc.problem.variables}
    assert {"budget", "num_uses", "top_marginal_gain", "decay_ratio", "saturation_scale"} <= var_names

    fit, needs = select("allocate_resources", variables=perc.problem.variables)
    assert fit is not None, needs
    assert fit.family.id == "resource_allocation"
    spec = experiment_spec(fit)
    base = run_experiment(spec["kind"], spec["baseline"], seed=0)
    prop = run_experiment(spec["kind"], spec["proposed"], seed=0)
    assert prop.metrics[spec["metric"]] > base.metrics[spec["metric"]]


def test_perceive_csv_extracts_units_sd_and_monotonic_time_edges():
    csv_text = (
        "day,latency (ms),throughput [req/s],error_rate\n"
        "1,120,250,0.02\n"
        "2,145,230,0.04\n"
        "3,180,205,0.07\n"
        "4,225,180,0.11\n"
    )
    perc = perceive_csv(csv_text, title="Traffic trace")
    nodes = {n.id: n for n in perc.problem.graph.nodes}
    variables = {v.name: v for v in perc.problem.variables}
    assert variables["latency"].unit == "ms"
    assert variables["throughput"].unit == "req/s"
    assert nodes["latency"].attrs["sd"] > 0

    edges = {(e.source, e.relation, e.target) for e in perc.problem.graph.edges}
    assert ("day", "activates", "latency") in edges
    assert ("day", "inhibits", "throughput") in edges
    assert any("correlation is not causation" in inf["statement"].lower() for inf in perc.inferences)


def test_perceive_csv_does_not_misclassify_latency_as_time_column():
    csv_text = (
        "latency,backlog\n"
        "10,2\n"
        "20,4\n"
        "30,6\n"
        "40,8\n"
    )
    perc = perceive_csv(csv_text, title="Non-time first column")
    edges = [(e.source, e.relation, e.target) for e in perc.problem.graph.edges]
    assert ("latency", "activates", "backlog") not in edges
    assert ("latency", "couples_to", "backlog") in edges
