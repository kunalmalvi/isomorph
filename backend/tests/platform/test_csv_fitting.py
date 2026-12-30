import json
import math
import pytest

from experiments.fitting import SUPPORTED_FIT_MODELS, fit_csv, parse_csv_table
from experiments.models import parse_parameters
from isomorph_app.cli import main as cli_main
from tests.platform.test_server import start, stop


def _by_name(res):
    return {r["name"]: r for r in res["records"]}


def test_newton_cooling_known_ambient_recovers_rate():
    ts = [0, 2, 4, 6, 8, 10, 15, 20, 30]
    ta, t0, k = 20.0, 80.0, 0.08
    rows = ["time (min), temp (degC)"] + [f"{t}, {ta + (t0 - ta) * math.exp(-k * t):.4f}" for t in ts]
    res = fit_csv("\n".join(rows), ambient_temp=ta, source="sensor.csv")
    assert res["status"] == "fitted" and res["model"] == "newton_cooling"
    assert res["diagnostics"]["r_squared"] > 0.9999
    assert res["diagnostics"]["ambient_estimated"] is False
    assert res["still_needed"] == ["added_cooling_rate", "target_temp"]
    recs = _by_name(res)
    assert math.isclose(recs["cooling_rate"]["nominal"], k, rel_tol=0.01)
    assert math.isclose(recs["initial_temp"]["nominal"], t0, abs_tol=0.1)
    assert recs["ambient_temp"]["nominal"] == ta
    assert recs["cooling_rate"]["kind"] == "measured"
    assert recs["cooling_rate"]["verification"] == "user_csv_fit"
    assert recs["cooling_rate"]["range_basis"] == "source"
    parsed = parse_parameters({"records": res["records"]})
    assert parsed.records


def test_newton_cooling_unknown_ambient_and_bom():
    ts = [0, 2, 4, 6, 10, 15, 20, 30, 45, 60]
    ta, t0, k = 22.0, 85.0, 0.07
    rows = ["\ufefftime (min), temperature (degC)"] + [f"{t}, {ta + (t0 - ta) * math.exp(-k * t):.4f}" for t in ts]
    res = fit_csv("\n".join(rows))
    assert res["status"] == "fitted" and res["model"] == "newton_cooling"
    assert res["diagnostics"]["ambient_estimated"] is True
    assert res["diagnostics"]["r_squared"] > 0.999
    recs = _by_name(res)
    assert math.isclose(recs["ambient_temp"]["nominal"], ta, abs_tol=0.5)
    assert math.isclose(recs["cooling_rate"]["nominal"], k, rel_tol=0.05)
    assert recs["ambient_temp"]["confidence"] == "low"
    parse_parameters({"records": res["records"]})


def test_buffer_store_fit_and_correlation_warning():
    inflows = [100, 102, 98, 105, 110, 95, 101, 108, 112, 97, 99, 106]
    demands = [80, 82, 79, 85, 90, 76, 81, 88, 92, 77, 80, 86]
    rows = ["inflow (L/day), demand (L/day)"] + [f"{a}, {b}" for a, b in zip(inflows, demands)]
    res = fit_csv("\n".join(rows), source="dairy.csv")
    assert res["status"] == "fitted" and res["model"] == "buffer_store"
    assert res["diagnostics"]["inflow_demand_correlation"] > 0.9
    assert any("correlate" in n.lower() for n in res["notes"])
    recs = _by_name(res)
    assert math.isclose(recs["inflow_mean"]["nominal"], sum(inflows) / len(inflows), rel_tol=1e-4)
    assert math.isclose(recs["demand_mean"]["nominal"], sum(demands) / len(demands), rel_tol=1e-4)
    assert recs["periods"]["nominal"] == 12
    assert recs["periods"]["kind"] == "user_input"
    assert "buffer_capacity" in res["still_needed"]
    parse_parameters({"records": res["records"]})


def test_queue_service_modes_and_latency():
    direct = "arrival_rate (req/s), service_rate (req/s)\n10, 20\n12, 22\n14, 18\n"
    r1 = fit_csv(direct)
    assert r1["model"] == "queue_service" and r1["diagnostics"]["mode"] == "direct_rates"
    recs1 = _by_name(r1)
    assert math.isclose(recs1["arrival_rate"]["nominal"], 12.0, rel_tol=1e-4)
    assert math.isclose(recs1["service_rate"]["nominal"], 20.0, rel_tol=1e-4)
    parse_parameters({"records": r1["records"]})

    events = (
        "interarrival (s), service_time (s), latency (ms)\n"
        "0.2, 0.1, 150\n0.2, 0.1, 180\n0.2, 0.1, 210\n0.2, 0.1, 250\n0.2, 0.1, 400\n"
    )
    r2 = fit_csv(events)
    assert r2["model"] == "queue_service" and r2["diagnostics"]["mode"] == "interarrival_and_service_time"
    recs2 = _by_name(r2)
    assert math.isclose(recs2["arrival_rate"]["nominal"], 5.0, rel_tol=1e-4)
    assert math.isclose(recs2["service_rate"]["nominal"], 10.0, rel_tol=1e-4)
    assert r2["diagnostics"]["observed_p95_latency"] > r2["diagnostics"]["observed_mean_latency"]
    assert any("CV=" in n for n in r2["notes"])
    parse_parameters({"records": r2["records"]})

    ts_csv = "timestamp (s), service_time (s)\n0.0, 0.2\n1.0, 0.25\n2.0, 0.2\n3.0, 0.15\n4.0, 0.2\n"
    r3 = fit_csv(ts_csv)
    assert r3["model"] == "queue_service" and r3["diagnostics"]["mode"] == "timestamp_and_service_time"
    recs3 = _by_name(r3)
    assert math.isclose(recs3["arrival_rate"]["nominal"], 1.0, rel_tol=1e-4)
    assert math.isclose(recs3["service_rate"]["nominal"], 5.0, rel_tol=1e-4)
    parse_parameters({"records": r3["records"]})


def test_resource_allocation_multichannel_and_pooled():
    channels = [("search", 100.0), ("social", 60.0), ("display", 36.0)]
    scale = 500.0
    spends = [100, 300, 600, 1000, 1500]
    rows = ["channel, spend (USD), gain (signups)"]
    for ch, a in channels:
        for x in spends:
            rows.append(f"{ch}, {x}, {a * (1.0 - math.exp(-x / scale)):.4f}")
    res = fit_csv("\n".join(rows), source="ads.csv")
    assert res["status"] == "fitted" and res["model"] == "resource_allocation"
    assert res["diagnostics"]["channels_fitted"] == 3
    assert res["diagnostics"]["r_squared"] > 0.9999
    assert res["still_needed"] == ["budget"]
    recs = _by_name(res)
    assert recs["num_uses"]["nominal"] == 3
    assert math.isclose(recs["top_marginal_gain"]["nominal"], 100.0, rel_tol=0.01)
    assert math.isclose(recs["decay_ratio"]["nominal"], 0.6, rel_tol=0.02)
    assert math.isclose(recs["saturation_scale"]["nominal"], scale, rel_tol=0.02)
    parse_parameters({"records": res["records"]})

    pooled_rows = ["spend (USD), gain (points)"] + [f"{x}, {80.0 * (1.0 - math.exp(-x / 400.0)):.4f}" for x in spends]
    p_res = fit_csv("\n".join(pooled_rows))
    assert p_res["diagnostics"]["channels_fitted"] == 1
    assert set(p_res["still_needed"]) == {"budget", "num_uses", "decay_ratio"}
    parse_parameters({"records": p_res["records"]})


def test_no_model_matched_and_validation_errors():
    res = fit_csv("alpha, beta\n1, 2\n3, 4\n")
    assert res["status"] == "no_model_matched" and res["model"] is None and res["records"] == []
    assert tuple(res["still_needed"]) == SUPPORTED_FIT_MODELS

    with pytest.raises(ValueError):
        parse_csv_table("")
    with pytest.raises(ValueError):
        parse_csv_table("time, temp\n")
    with pytest.raises(ValueError):
        fit_csv("time, temp\n0, 80\n1, 70\n2, 60\n", model="unknown_model")
    with pytest.raises(ValueError):
        fit_csv("time, temp\n0, 80\n1, 70\n2, 60\n", ambient_temp=float("nan"))
    with pytest.raises(ValueError):
        fit_csv("time, temp\n0, 20\n1, 30\n2, 40\n")
    with pytest.raises(ValueError):
        fit_csv("time, temp\n0, 80\n1, 70\n2, 60\n", ambient_temp=65.0)


def test_fit_csv_http_endpoint_and_discovery_compatibility(tmp_path):
    csv_text = "time (min), temp (degC)\n0, 80\n5, 60.2\n10, 47.0\n15, 38.1\n20, 32.1\n"
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("POST", "/api/v1/fit-csv", {"csv": csv_text, "ambient_temp": 20.0, "source": "mug.csv"})
        assert st == 200 and body["status"] == "fitted" and body["model"] == "newton_cooling"
        assert _by_name(body)["cooling_rate"]["kind"] == "measured"

        # Records emitted by /fit-csv must be accepted directly by POST /api/v1/discoveries.
        st_run, run = c.call("POST", "/api/v1/discoveries", {
            "text": "Hot coffee cools in a ceramic mug toward room temperature.",
            "title": "coffee fit",
            "parameters": {"records": body["records"]},
        })
        assert st_run == 202, run

        for bad in (
            {"csv": ""},
            {"csv": csv_text, "model": "nope"},
            {"csv": csv_text, "ambient_temp": True},
            {"csv": csv_text, "source": ""},
        ):
            st_bad, _ = c.call("POST", "/api/v1/fit-csv", bad)
            assert st_bad == 422, bad
    finally:
        stop(app, server)


def test_fit_csv_cli(tmp_path, capsys):
    csv_path = tmp_path / "cool.csv"
    csv_path.write_text("time (min), temp (degC)\n0, 80\n5, 60.2\n10, 47.0\n15, 38.1\n20, 32.1\n", encoding="utf-8")
    out_path = tmp_path / "fitted.json"

    rc = cli_main(["fit-csv", str(csv_path), "--ambient", "20", "--format", "json", "--out", str(out_path)])
    assert rc == 0
    doc = json.loads(out_path.read_text(encoding="utf-8"))
    assert doc["status"] == "fitted" and doc["model"] == "newton_cooling"

    rc_txt = cli_main(["fit-csv", str(csv_path), "--ambient", "20"])
    assert rc_txt == 0
    out = capsys.readouterr().out
    assert "model: newton_cooling" in out and "cooling_rate:" in out and "still_needed:" in out

    unknown_path = tmp_path / "unknown.csv"
    unknown_path.write_text("foo, bar\n1, 2\n3, 4\n", encoding="utf-8")
    assert cli_main(["fit-csv", str(unknown_path)]) == 1
    assert cli_main(["fit-csv", str(tmp_path / "missing.csv")]) == 2
