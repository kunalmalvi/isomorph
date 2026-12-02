"""Phase 14 in the app: the extraction stage records the domain detection with confidence and runner-up, perception
records its dropped and merged candidates, the report states a low-confidence domain, and overview carries both."""
from isomorph_app.app import App
from isomorph_app.config import AppConfig
from isomorph_app.overview import overview
from knowledge_base.loader import load_examples
from services.reports import build_report, report_markdown

EX = {e["id"]: e for e in load_examples()}


def test_extraction_stage_records_domain_detection_and_perception_decisions(tmp_path):
    a = App(AppConfig(home=str(tmp_path)), synchronous=True)
    try:
        ex = EX["water_network_demo"]
        run = a.analyze(ex["statement"], title=ex["title"], parameters=ex["parameters"])
        st = {s["name"]: s["output"] for s in run["stages"]}
        det = st["structural_extraction"]["domain_detection"]
        assert det["domain"] == st["structural_extraction"]["query_domain"]
        assert set(det) >= {"confidence", "low_confidence", "runner_up", "also_plausible", "evidence", "note", "method"}
        labels = {n["label"] for n in st["perception"]["problem"]["graph"]["nodes"]}
        decisions = st["perception"]["entity_decisions"]
        assert decisions and all(d["reason"] and d["rule"] for d in decisions)
        # none of the dropped candidates became an element
        dropped = {d["candidate"].lower() for d in decisions if d["action"] == "dropped"}
        assert not (dropped & labels)
        stored = a.store.get(run["id"])
        rep = report_markdown(build_report(ex["title"], run))
        if det["low_confidence"]:
            assert "low confidence" in rep and "also plausible" in rep
        ov = overview(a.store, a.kb)
        assert ov["recent"][0]["domain"]["low_confidence"] == det["low_confidence"]
        assert ov["featured"]["selection"]["kind"] in ("latest", "latest_weak", "latest_weak_older_shown")
        assert stored is not None
    finally:
        a.close()


def test_forced_query_domain_is_recorded_as_forced(tmp_path):
    a = App(AppConfig(home=str(tmp_path)), synchronous=True)
    try:
        ex = EX["office_heating_demo"]
        run = a.analyze(ex["statement"], title=ex["title"], config={"query_domain": "physics"})
        ext = next(s for s in run["stages"] if s["name"] == "structural_extraction")["output"]
        assert ext["query_domain"] == "physics" and ext["domain_detection"]["forced"] == "physics"
        assert "set by the run configuration" in ext["domain_detection"]["note"]
    finally:
        a.close()
