"""Phase 13 read-only API for the UI: /overview counts and featured isomorphism, fingerprint glyph features."""
import time

from intelligence.schemas import CONSTRAINT_TAGS, DYNAMICS_TAGS, ROLES
from isomorph_app.overview import TOPOLOGICAL_FEATURES, glyph_features
from knowledge_base.loader import load_examples
from tests.platform.test_server import start, stop

EX = {e["id"]: e for e in load_examples()}


def _wait(c, rid):
    for _ in range(1200):
        st, run = c.call("GET", f"/api/v1/discoveries/{rid}?outputs=1")
        if run["status"] in ("done", "failed", "cancelled"):
            return run
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_overview_is_empty_and_honest_without_runs(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("GET", "/api/v1/overview")
        assert st == 200
        assert body["counts"] == {"investigations": 0, "by_status": {}, "experiments": 0,
                                  "hypotheses": {"supported": 0, "refuted": 0, "inconclusive": 0, "untested": 0, "total": 0}}
        assert body["recent"] == [] and body["featured"] is None
        assert c.call("GET", "/api/v1/overview?recent=999")[0] == 422
        assert c.call("GET", "/api/v1/overview?recent=x")[0] == 422
    finally:
        stop(app, server)


def test_overview_counts_equal_the_stored_stage_outputs(tmp_path):
    app, server, c = start(tmp_path)
    try:
        ids = []
        for k in ("water_network_demo", "office_heating_demo"):
            ex = EX[k]
            st, res = c.call("POST", "/api/v1/discoveries", {"text": ex["statement"], "title": ex["title"], "parameters": ex["parameters"]})
            assert st == 202
            ids.append(res["id"])
        runs = [_wait(c, rid) for rid in ids]
        st, body = c.call("GET", "/api/v1/overview")
        assert st == 200
        want = {"supported": 0, "refuted": 0, "inconclusive": 0, "untested": 0}
        sim = 0
        for run in runs:
            val = next(s for s in run["stages"] if s["name"] == "validation")["output"]
            for v in val["validations"]:
                want[v["outcome"]] += 1
                sim += v["method"] != "none"
        assert body["counts"]["investigations"] == 2 and body["counts"]["by_status"] == {"done": 2}
        assert body["counts"]["hypotheses"] == dict(want, total=sum(want.values()))
        assert body["counts"]["experiments"] == sim and sim >= 3
        # newest first; each summary carries the stored top match and the fingerprint features
        assert [r["id"] for r in body["recent"]] == ids[::-1]
        for r, run in zip(body["recent"], runs[::-1]):
            stages = {s["name"]: s["output"] for s in run["stages"]}
            top = stages["structural_matching"]["matches"][0]
            assert r["top_match"] == {"system_id": top["system_id"], "system_name": top["system_name"], "domain": top["domain"], "score": top["score"]}
            fp = stages["structural_dna"]["fingerprint"]
            assert r["glyph"]["topological"] == [round(x, 6) for x in fp["topological"]]
            assert r["glyph"]["dynamics"] == [t for t, x in zip(DYNAMICS_TAGS, fp["dynamic"]) if x]
            assert r["glyph"]["nodes"] == stages["structural_extraction"]["model"]["metrics"]["node_count"]
            assert r["query_domain"] == stages["structural_extraction"]["query_domain"]
            assert r["stages_done"] == r["stages_total"] == 9
        # featured (phase 14 rule): the newest finished run unless its top match is weak, in which case the most recent
        # run with a meaningful mapping is shown and the newest one is named with the reasons. Graphs and the recorded
        # mapping are passed through unchanged.
        from isomorph_app.overview import mapping_strength
        f = body["featured"]
        strengths = []
        for run in runs:
            o = {s["name"]: s["output"] for s in run["stages"]}
            strengths.append(mapping_strength(o["structural_matching"]["matches"][0]["mapping"],
                                              len(o["structural_extraction"]["model"]["graph"]["edges"])))
        if not strengths[-1]["weak"]:
            want_idx, kind = len(runs) - 1, "latest"
        elif not strengths[0]["weak"]:
            want_idx, kind = 0, "latest_weak_older_shown"
        else:
            want_idx, kind = len(runs) - 1, "latest_weak"
        assert f["selection"]["kind"] == kind and f["strength"] == strengths[want_idx]
        if kind != "latest":
            assert f["selection"]["latest"]["run_id"] == ids[-1] and f["selection"]["latest"]["reasons"] == strengths[-1]["reasons"]
        newest = {s["name"]: s["output"] for s in runs[want_idx]["stages"]}
        top = newest["structural_matching"]["matches"][0]
        assert f["run_id"] == ids[want_idx] and f["match"]["system_id"] == top["system_id"]
        assert f["match"]["mapping"]["node_pairs"] == top["mapping"]["node_pairs"]
        assert f["match"]["mapping"]["edge_pairs"] == top["mapping"]["edge_pairs"]
        assert {n["id"] for n in f["problem_graph"]["nodes"]} == {n["id"] for n in newest["structural_extraction"]["model"]["graph"]["nodes"]}
        st, sysd = c.call("GET", "/api/v1/knowledge-systems/" + top["system_id"])
        assert {n["id"] for n in f["analog_graph"]["nodes"]} == {n["id"] for n in sysd["graph"]["nodes"]}
        assert len(f["analog_graph"]["edges"]) == len(sysd["graph"]["edges"])
        assert c.call("GET", "/api/v1/overview?recent=1")[1]["recent"][0]["id"] == ids[-1]
    finally:
        stop(app, server)


def test_knowledge_systems_carry_their_engine_fingerprint_glyph(tmp_path):
    app, server, c = start(tmp_path)
    try:
        st, body = c.call("GET", "/api/v1/knowledge-systems?limit=100")
        assert st == 200 and body["items"]
        eng = app.kb.engine()
        for item in body["items"]:
            g = item["glyph"]
            fp = eng.fps[item["id"]]
            assert g["topological"] == [round(x, 6) for x in fp.topological]
            assert g["constraints"] == [t for t, x in zip(CONSTRAINT_TAGS, fp.constraint) if x]
            assert g["nodes"] == item["node_count"] and g["edges"] == item["edge_count"]
            assert all(0.0 <= x <= 1.0 for x in g["topological"])
        st, one = c.call("GET", "/api/v1/knowledge-systems/" + body["items"][0]["id"])
        assert one["glyph"] == body["items"][0]["glyph"]
        st, schema = c.call("GET", "/api/v1/fingerprint-schema")
        assert st == 200 and len(schema["topological"]) == 12 == len(TOPOLOGICAL_FEATURES)
        assert schema["dynamics"] == list(DYNAMICS_TAGS) and schema["constraints"] == list(CONSTRAINT_TAGS) and schema["roles"] == list(ROLES)
    finally:
        stop(app, server)


def test_glyph_features_reject_incomplete_fingerprints():
    assert glyph_features({}) is None
    assert glyph_features({"topological": [0.1] * 5}) is None
    g = glyph_features({"topological": [0.5] * 12, "dynamic": [1] + [0] * 13, "constraint": [0] * 10, "functional": [1.0] + [0.0] * 31})
    assert g["dynamics"] == [DYNAMICS_TAGS[0]] and g["constraints"] == [] and g["roles"] == {ROLES[0]: 1.0}
    assert g["nodes"] is None  # unknown metrics stay null, nothing is inferred
