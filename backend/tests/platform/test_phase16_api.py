"""Phase 16 platform tests: /api/v1/atlas, /api/v1/simulate, /api/v1/settings providers, Gemini model default."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

from ai_providers.gemini import GeminiProvider  # noqa: E402
from isomorph_app.app import App  # noqa: E402
from isomorph_app.config import AppConfig  # noqa: E402
from isomorph_app.local_api import dispatch  # noqa: E402
from tests.platform.test_phase12_api import start, stop  # noqa: E402


def _wait_done(client, rid: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st, body = client.call("GET", f"/api/v1/discoveries/{rid}")
        assert st == 200
        if body["status"] in ("done", "failed", "cancelled"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {rid} did not finish")


def test_gemini_default_model_updated():
    assert GeminiProvider.default_model == "gemini-2.5-flash"


def test_settings_includes_provider_status(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("GET", "/api/v1/settings")
        assert st == 200
        assert isinstance(body["providers"], list)
        names = {p["name"]: p for p in body["providers"]}
        assert "local" in names and names["local"]["configured"]
        assert "gemini" in names
    finally:
        stop(app, server)


def test_atlas_projects_all_systems_and_active_run(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, atlas = c.call("GET", "/api/v1/atlas")
        assert st == 200
        assert atlas["provenance"] == "computation"
        assert atlas["count"] >= 111
        assert atlas["axes"]["labels"] == ["PC1", "PC2", "PC3"]
        evr = atlas["axes"]["explained_variance_ratio"]
        assert len(evr) == 3 and all(0.0 <= v <= 1.0 for v in evr) and evr[0] >= evr[1] >= evr[2]
        assert atlas["active_run"] is None
        first = atlas["items"][0]
        assert len(first["coords"]) == 3

        # Start checkout_queue_demo run and project it onto the same atlas
        _, exs = c.call("GET", "/api/v1/examples")
        q_ex = next(e for e in exs["items"] if e["id"] == "checkout_queue_demo")
        st2, created = c.call("POST", "/api/v1/discoveries",
                              {"text": q_ex["statement"], "title": q_ex["title"], "parameters": q_ex["parameters"]})
        assert st2 == 202
        _wait_done(c, created["id"])

        st3, atlas2 = c.call("GET", f"/api/v1/atlas?run_id={created['id']}")
        assert st3 == 200
        assert atlas2["active_run"] is not None
        assert atlas2["active_run"]["id"] == created["id"]
        assert len(atlas2["active_run"]["coords"]) == 3
        assert len(atlas2["active_run"]["matched_ids"]) >= 1
    finally:
        stop(app, server)


def test_simulate_endpoint_runs_whatif_and_validates_inputs(tmp_path):
    app, server, c = start(tmp_path)
    try:
        _, exs = c.call("GET", "/api/v1/examples")
        q_ex = next(e for e in exs["items"] if e["id"] == "checkout_queue_demo")
        st, res = c.call("POST", "/api/v1/simulate", {
            "concept_type": "add_overload_protection",
            "parameters": q_ex["parameters"],
            "seed": 2,
            "seeds_count": 4,
        })
        assert st == 200
        assert res["status"] == "ok"
        assert res["model"]["id"] == "queue_service"
        assert res["outcome"] == "supported"
        assert res["proposed_mean"] < res["baseline_mean"]
        assert res["trajectory"] and len(res["trajectory"]["x"]) >= 10

        # Invalid parameters return clean 400 validation_failed
        st_bad, err = c.call("POST", "/api/v1/simulate", {
            "concept_type": "",
            "parameters": {},
        })
        assert st_bad == 422
        assert err["error"]["code"] == "validation_error"
    finally:
        stop(app, server)


def test_local_api_dispatch_works_without_sockets(tmp_path):
    app = App(AppConfig(home=str(tmp_path / "h")), synchronous=True)
    try:
        r_h = dispatch(app, "GET", "/health")
        assert r_h["status"] == 200 and r_h["body"]["status"] == "ok"
        r_a = dispatch(app, "GET", "/atlas")
        assert r_a["status"] == 200 and r_a["body"]["count"] >= 111
        r_ex = dispatch(app, "GET", "/examples")
        q_ex = next(e for e in r_ex["body"]["items"] if e["id"] == "checkout_queue_demo")
        r_sim = dispatch(app, "POST", "/simulate", {
            "concept_type": "add_overload_protection",
            "parameters": q_ex["parameters"],
            "seed": 0,
            "seeds_count": 3,
        })
        assert r_sim["status"] == 200 and r_sim["body"]["status"] == "ok"
        r_run = dispatch(app, "POST", "/discoveries", {"text": q_ex["statement"], "title": q_ex["title"], "parameters": q_ex["parameters"]})
        assert r_run["status"] == 202
        rid = r_run["body"]["id"]
        r_done = dispatch(app, "GET", f"/discoveries/{rid}?outputs=true")
        assert r_done["status"] == 200 and r_done["body"]["status"] == "done"
        r_md = dispatch(app, "GET", f"/discoveries/{rid}/report?format=md", raw=True)
        assert r_md["status"] == 200 and "ISOMORPH" in r_md["body"]
    finally:
        app.close()
