"""Phase 11 app wiring: the roller demo in the app uses data/demo parameters and the same model as scripts/run_demo.py."""
import importlib.util
import os

import pytest

from isomorph_app import cli
from knowledge_base.loader import load_examples
from tests.platform.test_server import start, stop

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
ROLLER = next(e for e in load_examples() if e["id"] == "roller_strip_demo")


def _outputs(run):
    return {s["name"]: s["output"] for s in run["stages"]}


def test_http_demo_run_uses_the_fitted_model(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("POST", "/api/v1/discoveries", {"text": ROLLER["statement"], "title": ROLLER["title"],
                                                          "parameters": ROLLER["parameters"]})
        assert st == 202
        rid = body["id"]
        for _ in range(600):
            st, run = c.call("GET", f"/api/v1/discoveries/{rid}?outputs=1")
            if run["status"] in ("done", "failed"):
                break
            import time
            time.sleep(0.1)
        assert run["status"] == "done", run.get("error")
        assert run["input"]["parameters"] == ROLLER["parameters"]
        vals = _outputs(run)["validation"]["validations"]
        fitted = [v for v in vals if v["evidence"].get("model")]
        assert fitted and all(v["evidence"]["model"]["id"] == "strip_rolling" for v in fitted)
        assert all(v["method"] == "none" for v in vals if not v["evidence"].get("model"))
        # no template simulation anywhere
        kinds = {v["evidence"].get("experiment_kind") for v in vals} - {None}
        assert kinds <= {"strip_rolling_gauge", "strip_rolling_passes"}
        st, md = c.call("GET", f"/api/v1/discoveries/{rid}/report?format=md")
        assert st == 200 and b"Sensitivity (copper)" in md
    finally:
        stop(app, server)


def test_text_without_parameters_runs_no_simulation(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("POST", "/api/v1/discoveries", {"text": ROLLER["statement"]})
        rid = body["id"]
        import time
        for _ in range(600):
            st, run = c.call("GET", f"/api/v1/discoveries/{rid}?outputs=1")
            if run["status"] in ("done", "failed"):
                break
            time.sleep(0.1)
        vals = _outputs(run)["validation"]["validations"]
        assert vals and all(v["outcome"] == "untested" and v["evidence"]["reason"] == "no fitted model for this problem" for v in vals)
    finally:
        stop(app, server)


@pytest.mark.parametrize("params", [{"records": [{"name": "x"}]}, "nope", {"records": [], "bogus": 1}])
def test_invalid_parameters_are_rejected(tmp_path, params):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("POST", "/api/v1/discoveries", {"text": ROLLER["statement"], "parameters": params})
        assert st == 422, body
    finally:
        stop(app, server)


def test_seed_stores_the_demo_with_its_parameters(tmp_path, capsys):
    assert cli.main(["seed", "--home", str(tmp_path)]) == 0
    from isomorph_app.app import App
    from isomorph_app.config import AppConfig
    a = App(AppConfig(home=str(tmp_path)), synchronous=True)
    try:
        run = a.store.get("demo-roller-strip")
        assert run.input["parameters"] == ROLLER["parameters"]
    finally:
        a.close()


def test_app_and_run_demo_agree_on_fitted_validations(tmp_path):
    spec = importlib.util.spec_from_file_location("run_demo", os.path.join(ROOT, "scripts", "run_demo.py"))
    rd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rd)
    script = rd.run_demo()
    by_type = lambda hs, vs: {h.id.split("-", 1)[1]: v for h, v in zip(hs, vs)}
    s_vals = by_type(script["hypotheses"], script["validations"])
    from isomorph_app.app import App
    from isomorph_app.config import AppConfig
    a = App(AppConfig(home=str(tmp_path)), synchronous=True)
    try:
        run = a.analyze(ROLLER["statement"], title=ROLLER["title"], parameters=ROLLER["parameters"])
    finally:
        a.close()
    a_vals = {v["hypothesis_id"].split("-", 1)[1]: v for v in _outputs(run)["validation"]["validations"]}
    shared = [t for t in s_vals if t in a_vals and s_vals[t].evidence.get("model")]
    assert "close_feedback_loop" in shared
    for t in shared:
        se, ae = s_vals[t].evidence, a_vals[t]["evidence"]
        assert s_vals[t].outcome == a_vals[t]["outcome"]
        assert se["baseline_mean"] == pytest.approx(ae["baseline_mean"]) and se["proposed_mean"] == pytest.approx(ae["proposed_mean"])
        assert se["sensitivity"]["scenarios"] == ae["sensitivity"]["scenarios"]
