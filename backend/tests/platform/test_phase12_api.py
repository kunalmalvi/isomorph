"""Phase 12 API: model registry, parameter updates on a run with rerun, input validation, examples, app/script agreement."""
import copy
import importlib.util
import os
import time

import pytest

from core.errors import Conflict
from knowledge_base.loader import load_examples
from tests.platform.test_server import start, stop

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
EX = {e["id"]: e for e in load_examples()}


def _wait(c, rid, terminal=("done", "failed", "cancelled")):
    for _ in range(1200):
        st, run = c.call("GET", f"/api/v1/discoveries/{rid}?outputs=1")
        if run["status"] in terminal:
            return run
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def _vals(run):
    out = {s["name"]: s for s in run["stages"]}
    return {v["hypothesis_id"].split("-", 1)[1]: v for v in out["validation"]["output"]["validations"]}, out


def test_models_endpoint_describes_every_family(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("GET", "/api/v1/models")
        assert st == 200
        ids = {m["id"] for m in body["items"]}
        assert ids == {"strip_rolling", "flow_network", "buffer_store", "feedback_control",
                       "newton_cooling", "queue_service", "resource_allocation"}
        assert body["coverage"]["add_buffer"] == ["buffer_store"]
        assert body["coverage"]["add_overload_protection"] == ["queue_service"]
        assert body["coverage"]["allocate_resources"] == ["resource_allocation"]
        fc = next(m for m in body["items"] if m["id"] == "feedback_control")
        spec = {p["name"]: p for p in fc["parameters"]}
        assert spec["sample_time"]["fixed"] and spec["plant_gain"]["nonzero"] and spec["time_constant"]["unit_required"]
        assert body["limits"]["records"] == 100 and body["kinds"][0] == "user_input"
    finally:
        stop(app, server)


def test_examples_endpoint_serves_the_new_examples_with_their_labels(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("GET", "/api/v1/examples")
        got = {e["id"]: e for e in body["items"]}
        for k in ("water_network_demo", "milk_buffer_demo", "office_heating_demo",
                  "coffee_cooling_demo", "checkout_queue_demo"):
            assert got[k]["illustrative"] and "ILLUSTRATIVE" in got[k]["parameters"]["note"]
        assert got["water_network_demo"]["parameters"]["network"]["unit"] == "ML/day"
    finally:
        stop(app, server)


def test_adding_parameters_to_a_run_makes_an_untested_hypothesis_simulated(tmp_path):
    ex = EX["office_heating_demo"]
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("POST", "/api/v1/discoveries", {"text": ex["statement"], "title": ex["title"]})
        rid = body["id"]
        run = _wait(c, rid)
        vals, stages = _vals(run)
        before = vals["close_feedback_loop"]
        assert before["outcome"] == "untested" and before["method"] == "none"
        cov = next(x for x in before["evidence"]["requirements"]["covering_models"] if x["model"] == "feedback_control")
        assert {m["name"] for m in cov["missing_records"]} >= {"plant_gain", "time_constant", "dead_time"}
        perception_version = stages["perception"]["version"]

        st, res = c.call("PUT", f"/api/v1/discoveries/{rid}/parameters", {"parameters": ex["parameters"]})
        assert st == 202 and res["status"] == "queued"
        run = _wait(c, rid)
        assert run["status"] == "done", run.get("error")
        vals, stages = _vals(run)
        after = vals["close_feedback_loop"]
        assert after["evidence"]["model"]["id"] == "feedback_control" and after["outcome"] in ("supported", "refuted", "inconclusive")
        assert stages["perception"]["version"] == perception_version  # earlier stages were kept
        assert run["input"]["parameters"] == ex["parameters"]
        st, got = c.call("GET", f"/api/v1/discoveries/{rid}/parameters")
        assert st == 200 and got["history"][-1]["records"] == len(ex["parameters"]["records"])
        assert got["history"][-1]["kinds"] == ["user_input"] and got["history"][-1]["source"] == "user"
        st, md = c.call("GET", f"/api/v1/discoveries/{rid}/report?format=md")
        assert b"ILLUSTRATIVE INPUTS" in md and b"(user_input, low)" in md

        # removing the parameters again returns the hypothesis to untested
        st, res = c.call("PUT", f"/api/v1/discoveries/{rid}/parameters", {"parameters": None})
        run = _wait(c, rid)
        vals, _ = _vals(run)
        assert vals["close_feedback_loop"]["outcome"] == "untested" and "parameters" not in run["input"]
    finally:
        stop(app, server)


@pytest.mark.parametrize("body,msg", [
    ({}, "parameters"),
    ({"parameters": "x"}, "object"),
    ({"parameters": {}, "rerun": "yes"}, "rerun"),
    ({"parameters": {}, "extra": 1}, "body must be"),
    ({"parameters": {"records": [{"name": "plant_gain", "unit": "degC/kW", "nominal": 1, "low": 2, "high": 3, "kind": "user_input"}]}}, "low <= nominal"),
    ({"parameters": {"records": [{"name": "plant_gain", "unit": "degC/kW", "nominal": "1", "low": 1, "high": 1, "kind": "user_input"}]}}, "finite number"),
    ({"parameters": {"records": [{"name": "time_constant", "unit": "", "nominal": 1, "low": 1, "high": 1, "kind": "user_input"}]}}, "needs a unit"),
    ({"parameters": {"records": [{"name": "a", "unit": "x", "nominal": 1, "low": 1, "high": 1, "kind": "measured"}]}}, "source"),
    ({"parameters": {"records": [{"name": "a", "unit": "x", "nominal": 1, "low": 1, "high": 1, "kind": "guess"}]}}, "kind"),
    ({"parameters": {"records": [{"name": "a", "unit": "x", "nominal": 1, "low": 1, "high": 1, "kind": "user_input", "source": "s" * 501}]}}, "source"),
    ({"parameters": {"records": [{"name": f"r{i}", "unit": "x", "nominal": 1, "low": 1, "high": 1, "kind": "user_input"} for i in range(101)]}}, "at most 100"),
    ({"parameters": {"network": {"unit": "x", "nodes": [{"id": "a", "type": "pump"}], "edges": []}}}, "type"),
])
def test_parameter_update_rejects_bad_input(tmp_path, body, msg):
    app, server, c = start(tmp_path)
    try:
        st, res = c.call("POST", "/api/v1/discoveries", {"text": EX["milk_buffer_demo"]["statement"]})
        rid = res["id"]
        _wait(c, rid)
        st, err = c.call("PUT", f"/api/v1/discoveries/{rid}/parameters", body)
        assert st == 422, err
        assert msg in err["error"]["message"]
        st, got = c.call("GET", f"/api/v1/discoveries/{rid}/parameters")
        assert got["parameters"] is None and got["history"] == []  # nothing was stored
    finally:
        stop(app, server)


def test_parameter_update_on_unknown_or_running_run(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, _ = c.call("PUT", "/api/v1/discoveries/nope/parameters", {"parameters": None})
        assert st == 404
        run = app.orch.create_run(text=EX["milk_buffer_demo"]["statement"])
        run.status = "running"
        app.store.save(run)
        with pytest.raises(Conflict):
            app.orch.update_parameters(run.id, EX["milk_buffer_demo"]["parameters"])
        st, _ = c.call("PUT", f"/api/v1/discoveries/{run.id}/parameters", {"parameters": None})
        assert st == 409
    finally:
        stop(app, server)


def test_post_discovery_validates_model_parameters_too(tmp_path):
    app, server, c = start(tmp_path)
    try:
        bad = copy.deepcopy(EX["office_heating_demo"]["parameters"])
        next(r for r in bad["records"] if r["name"] == "sample_time").update(low=1.0)
        st, err = c.call("POST", "/api/v1/discoveries", {"text": "A boiler heats the room.", "parameters": bad})
        assert st == 422 and "one value" in err["error"]["message"]
    finally:
        stop(app, server)


@pytest.mark.parametrize("ex_id,concept,model", [("water_network_demo", "distribute_load", "flow_network"),
                                                  ("milk_buffer_demo", "add_buffer", "buffer_store"),
                                                  ("office_heating_demo", "close_feedback_loop", "feedback_control"),
                                                  ("office_heating_demo", "add_sensing", "feedback_control"),
                                                  ("coffee_cooling_demo", "add_dissipation_path", "newton_cooling")])
def test_app_and_run_examples_script_agree(tmp_path, ex_id, concept, model):
    spec = importlib.util.spec_from_file_location("run_examples", os.path.join(ROOT, "scripts", "run_examples.py"))
    rx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rx)
    ex = EX[ex_id]
    script = rx.summarise(ex, rx.run_example(ex))
    srow = next(r for r in script["rows"] if r["concept_type"] == concept)
    from isomorph_app.app import App
    from isomorph_app.config import AppConfig
    a = App(AppConfig(home=str(tmp_path)), synchronous=True)
    try:
        run = a.analyze(ex["statement"], title=ex["title"], parameters=ex["parameters"])
    finally:
        a.close()
    vals, _ = _vals(run)
    av = vals[concept]
    assert av["evidence"]["model"]["id"] == srow["model"] == model
    assert av["outcome"] == srow["outcome"]
    assert av["evidence"]["baseline_mean"] == pytest.approx(srow["baseline"])
    assert av["evidence"]["proposed_mean"] == pytest.approx(srow["proposed"])
    assert [s["fraction_proposed_better"] for s in av["evidence"]["sensitivity"]["scenarios"]] == srow["fraction_better"]
