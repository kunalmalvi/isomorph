"""AI perception wiring: setting, run config, orchestrator stage, CLI. FakeProvider is plumbing only."""
import json

import pytest

from ai_providers.fake import FakeProvider
from core.errors import ValidationFailed
from isomorph_app import cli
from services.knowledge import default_knowledge
from services.orchestrator import Orchestrator, validate_config
from services.run_store import InMemoryRunStore

TEXT = "The frobnicator touches the zorblat. A pump moves the water. The flow must not exceed 5 L/s."
ANS = {"entities": [{"label": "frobnicator", "role": "sensor", "confidence": "low"}], "relations": [], "constraints": []}


@pytest.fixture(scope="module")
def kb():
    return default_knowledge()


def test_default_is_off_and_provider_untouched(kb):
    p = FakeProvider(responder=lambda t: ANS)
    o = Orchestrator(InMemoryRunStore(), kb, provider=p)
    r = o.run(o.create_run(text=TEXT).id)
    assert r.status == "done" and p.calls == []
    assert not r.stages["perception"].output.get("ai_assisted")


def test_config_enables_ai_perception_and_marks_downstream(kb):
    p = FakeProvider(responder=lambda t: ANS)
    o = Orchestrator(InMemoryRunStore(), kb, provider=p)
    r = o.run(o.create_run(text=TEXT, config={"ai_perception": True}).id)
    st = r.stages["perception"]
    assert r.status == "done" and len(p.calls) == 1 and st.source == "ai_hypothesis"
    assert st.output["ai_assisted"] is True and all(f["provenance"] == "user" for f in st.output["facts"])
    node = next(n for n in st.output["problem"]["graph"]["nodes"] if n["label"] == "frobnicator")
    assert node["role"] == "sensor" and node["attrs"]["role_provenance"] == "ai_hypothesis"
    hyps = r.stages["hypothesis_generation"].output["hypotheses"]
    assert hyps and all(h["provenance"] == "ai_hypothesis" for h in hyps)


def test_setting_default_on_can_be_overridden_per_run(kb):
    p = FakeProvider(responder=lambda t: ANS)
    o = Orchestrator(InMemoryRunStore(), kb, provider=p, ai_perception_default=True)
    o.run(o.create_run(text=TEXT).id)
    assert len(p.calls) == 1
    o.run(o.create_run(text=TEXT, config={"ai_perception": False}).id)
    assert len(p.calls) == 1


def test_invalid_ai_answer_fails_the_stage_with_no_fallback(kb):
    p = FakeProvider(responder=lambda t: {"entities": [{"label": "ghost", "role": "sensor", "confidence": "low"}],
                                          "relations": [], "constraints": []})
    o = Orchestrator(InMemoryRunStore(), kb, provider=p)
    r = o.run(o.create_run(text=TEXT, config={"ai_perception": True}).id)
    st = r.stages["perception"]
    assert r.status == "failed" and st.status == "failed" and st.output is None and "AIPerceptionRejected" in st.error


def test_local_only_install_fails_clearly_instead_of_falling_back(kb):
    o = Orchestrator(InMemoryRunStore(), kb)
    r = o.run(o.create_run(text=TEXT, config={"ai_perception": True}).id)
    assert r.status == "failed" and r.stages["perception"].output is None
    assert "non-local AI provider" in r.stages["perception"].error


def test_config_validation():
    assert validate_config(None)["ai_perception"] is None
    with pytest.raises(ValidationFailed):
        validate_config({"ai_perception": "yes"})


def test_cli_analyze_ai_perception_without_provider_fails_and_default_still_works(tmp_path, capsys, monkeypatch):
    for k in ("AI_PROVIDER", "OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "AI_PERCEPTION"):
        monkeypatch.delenv(k, raising=False)
    home = str(tmp_path / "h")
    assert cli.main(["analyze", TEXT, "--home", home]) == 0
    capsys.readouterr()
    assert cli.main(["analyze", TEXT, "--ai-perception", "--home", home]) == 1
    assert "failed" in capsys.readouterr().err
    assert cli.main(["analyze", TEXT, "--ai-perception", "--provider", "openai", "--home", home]) == 1
    assert "API key is not configured" in capsys.readouterr().err


def test_cli_eval_perception_refuses_without_provider_and_writes_nothing(tmp_path, capsys, monkeypatch):
    for k in ("AI_PROVIDER", "OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    out = tmp_path / "r.json"
    assert cli.main(["eval-perception", "--out", str(out)]) == 2
    err = capsys.readouterr()
    assert "refused" in err.err and not out.exists() and "role_accuracy" not in err.out
    assert cli.main(["eval-perception", "--provider", "openai", "--out", str(out)]) == 2
    assert "API key is not configured" in capsys.readouterr().err and not out.exists()


def test_cli_eval_perception_plumbing_test_is_labelled(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert cli.main(["eval-perception", "--plumbing-test", "--limit", "3", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "PLUMBING TEST ONLY" in text
    d = json.load(open(out))
    assert d["kind"] == "plumbing_test_only" and d["real_ai_performance"] is False and d["provider"] == "fake"


def test_ai_perception_true_with_structured_problem_is_rejected_not_ignored(kb):
    seed = Orchestrator(InMemoryRunStore(), kb)
    prob = seed.run(seed.create_run(text=TEXT).id).stages["perception"].output["problem"]
    p = FakeProvider(responder=lambda t: ANS)
    o = Orchestrator(InMemoryRunStore(), kb, provider=p)
    with pytest.raises(ValidationFailed, match="structured problem"):
        o.create_run(problem=prob, config={"ai_perception": True})
    assert p.calls == []


def test_structured_problem_with_setting_default_on_records_a_note(kb):
    seed = Orchestrator(InMemoryRunStore(), kb)
    prob = seed.run(seed.create_run(text=TEXT).id).stages["perception"].output["problem"]
    p = FakeProvider(responder=lambda t: ANS)
    o = Orchestrator(InMemoryRunStore(), kb, provider=p, ai_perception_default=True)
    r = o.run(o.create_run(problem=prob).id)
    assert p.calls == []
    assert any("not applied" in f for f in r.stages["perception"].output["flags"])
