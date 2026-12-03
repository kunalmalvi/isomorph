"""Phase 16 tests: queue_service, resource_allocation_fitted, real simulation trajectories, and prose perception."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

from experiments.fitted_runners import simulate_queue_service, simulate_resource_allocation  # noqa: E402
from experiments.models import experiment_spec, parse_parameters, select  # noqa: E402
from experiments.trajectories import trajectory_for  # noqa: E402
from intelligence.domain_engine import DomainRegistry  # noqa: E402
from intelligence.pipeline import investigate  # noqa: E402
from knowledge_base import load_domains, load_systems  # noqa: E402
from knowledge_base.loader import load_examples  # noqa: E402


def test_queue_service_retry_storm_improved_by_shedding_and_scaling():
    base = {
        "arm": "baseline", "mode": "shed", "arrival_rate": 4.2, "service_rate": 1.1,
        "servers": 4, "queue_capacity": 40, "retry_probability": 0.75,
        "timeout_threshold": 1.8, "shed_threshold": 10, "added_servers": 2, "jobs": 300,
    }
    prop_shed = {**base, "arm": "proposed", "mode": "shed"}
    prop_scale = {**base, "arm": "proposed", "mode": "scale"}
    rb = simulate_queue_service(base, seed=7)
    rs = simulate_queue_service(prop_shed, seed=7)
    rc = simulate_queue_service(prop_scale, seed=7)
    assert rb["p95_latency"] > rs["p95_latency"]
    assert rb["p95_latency"] > rc["p95_latency"]
    assert rs["retry_amplification"] < rb["retry_amplification"]
    assert rs["goodput_fraction"] > rb["goodput_fraction"]

    with pytest.raises(ValueError):
        simulate_queue_service({**base, "arm": "other"}, seed=1)
    with pytest.raises(ValueError):
        simulate_queue_service({**base, "servers": 0}, seed=1)


def test_resource_allocation_greedy_beats_equal_split():
    base = {
        "arm": "baseline", "budget": 120.0, "num_uses": 5,
        "top_marginal_gain": 100.0, "decay_ratio": 0.65, "saturation_scale": 25.0,
    }
    prop = {**base, "arm": "proposed"}
    rb = simulate_resource_allocation(base, seed=0)
    rp = simulate_resource_allocation(prop, seed=0)
    assert rp["total_utility"] > rb["total_utility"]
    assert rp["efficiency_ratio"] > rb["efficiency_ratio"]
    assert rp["top_use_share"] > rb["top_use_share"]

    with pytest.raises(ValueError):
        simulate_resource_allocation({**base, "decay_ratio": 1.2}, seed=0)


def test_checkout_queue_demo_selects_and_validates_with_trajectory():
    demo = next(e for e in load_examples() if e["id"] == "checkout_queue_demo")
    systems = load_systems()
    domains = DomainRegistry(load_domains())
    res = investigate(demo["statement"], systems, domains, title=demo["title"], seeds=tuple(range(10)),
                      parameters=demo["parameters"])
    supported = [(h, v) for h, v in zip(res["hypotheses"], res["validations"]) if v.outcome == "supported"]
    assert supported
    h_top, v_top = supported[0]
    assert h_top.id.split("-", 1)[1] == "add_overload_protection"
    assert v_top.evidence["model"]["id"] == "queue_service"
    traj = v_top.evidence.get("trajectory")
    assert traj and len(traj["x"]) >= 10
    assert len(traj["baseline"]) == len(traj["x"]) == len(traj["proposed"])
    timeout_rec = next(r for r in demo["parameters"]["records"] if r["name"] == "timeout_threshold")
    assert traj["reference"]["value"] == pytest.approx(float(timeout_rec["nominal"]))

    p = res["problem"]
    assert len(p.graph.nodes) >= 5 and len(p.graph.edges) >= 3


def test_trajectory_for_allocation_and_missing_spec():
    assert trajectory_for({}) is None
    raw = {
        "note": "ILLUSTRATIVE",
        "records": [
            {"name": "budget", "nominal": 100.0, "low": 90.0, "high": 110.0, "unit": "USD", "kind": "user_input", "source": "test"},
            {"name": "num_uses", "nominal": 4.0, "low": 4.0, "high": 4.0, "unit": "uses", "kind": "user_input", "source": "test"},
            {"name": "top_marginal_gain", "nominal": 80.0, "low": 70.0, "high": 90.0, "unit": "points", "kind": "user_input", "source": "test"},
            {"name": "decay_ratio", "nominal": 0.6, "low": 0.5, "high": 0.7, "unit": "-", "kind": "user_input", "source": "test"},
            {"name": "saturation_scale", "nominal": 20.0, "low": 15.0, "high": 25.0, "unit": "USD", "kind": "user_input", "source": "test"},
        ],
    }
    fit, _ = select("allocate_resources", params=parse_parameters(raw))
    assert fit is not None
    spec = experiment_spec(fit)
    traj = trajectory_for(spec, seed=0)
    assert traj is not None
    assert len(traj["x"]) == 4
    assert sum(traj["proposed"]) > sum(traj["baseline"])
