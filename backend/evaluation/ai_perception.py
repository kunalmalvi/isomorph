"""Measure AI-assisted perception on the frozen held-out perception set and compare it with the deterministic baseline.

Honesty rules enforced here:
- No provider, or the deterministic local provider: refuse. No numbers are produced.
- The FAKE provider runs only with plumbing_test=True and its file is labelled plumbing_test_only with
  real_ai_performance=false. Its numbers are never put under an "ai" key.
- One provider call per problem. A call that fails or whose answer fails validation is recorded as failed and is
  excluded from scoring; the baseline is scored on the same problems so the comparison is like for like. If every
  problem fails, no metrics are reported.
- Provider, model, date, token usage, prompt fingerprint, data hash and per problem validated outputs are written
  so a result can be audited and re-scored offline.
- This module never touches the learning service, so nothing here becomes learning evidence.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import subprocess
import tempfile
import time
from typing import Callable, Optional

from ai_providers.base import Provider, ProviderError, ProviderRateLimited
from intelligence.perception import perceive_text
from intelligence.perception.ai import MAX_TEXT_CHARS, PROMPT_VERSION, apply_extraction, prompt_fingerprint, request_extraction
from intelligence.perception.service import _perceive_text

from .perception import DATA, evaluate

METRICS = ("detection_recall", "role_coverage", "role_accuracy", "precision_when_assigned", "perceived_entities")
SCHEMA_VERSION = 1


class MeasurementRefused(Exception):
    """Raised instead of reporting numbers that would not be a real measurement."""


def _check_provider(provider: Optional[Provider], plumbing_test: bool) -> str:
    if provider is None:
        raise MeasurementRefused("no AI provider is configured. Set AI_PROVIDER and the matching API key; no numbers were produced.")
    if provider.provenance == "computation":
        raise MeasurementRefused("no AI provider is configured: the provider is 'local' (the deterministic engine, not an AI model). Set AI_PROVIDER and its API key, or pass --provider.")
    if provider.provenance == "test_fake":
        if not plumbing_test:
            raise MeasurementRefused("the fake provider only runs with plumbing_test=True and its output is not AI performance.")
        return "plumbing_test_only"
    if provider.provenance != "ai_hypothesis":
        raise MeasurementRefused(f"unrecognised provider provenance {provider.provenance!r}")
    if plumbing_test:
        raise MeasurementRefused("plumbing_test is only for the fake provider")
    return "real_ai_measurement"


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _git_commit() -> Optional[str]:
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _call(provider: Provider, text: str, sleep: Callable[[float], None], tries: int = 6):
    for i in range(tries):
        try:
            return request_extraction(text, provider)
        except ProviderRateLimited as e:
            if i == tries - 1:
                raise
            sleep(e.retry_after + 0.1)


def run_measurement(provider: Optional[Provider], plumbing_test: bool = False, limit: Optional[int] = None,
                    now: Optional[Callable[[], _dt.datetime]] = None, sleep: Callable[[float], None] = time.sleep) -> dict:
    kind = _check_provider(provider, plumbing_test)
    with open(DATA, encoding="utf-8") as f:
        problems = json.load(f)["problems"]
    if limit is not None:
        problems = problems[:max(0, limit)]
    per, extractions = [], {}
    prompt_total = completion_total = 0
    for p in problems:
        rec = {"id": p["id"], "status": "ok", "error": None, "usage": {}, "ai_output": None}
        try:
            ex, out = _call(provider, p["text"], sleep)
            rec["ai_output"], rec["usage"] = ex, dict(out.usage)
            extractions[p["id"]] = (ex, out)
            prompt_total += int(out.usage.get("prompt_tokens", 0))
            completion_total += int(out.usage.get("completion_tokens", 0))
        except ProviderError as e:
            rec.update(status="failed", error=f"{type(e).__name__}: {e}")
        per.append(rec)
    ok_ids = [r["id"] for r in per if r["status"] == "ok"]
    when = (now or (lambda: _dt.datetime.now(_dt.timezone.utc)))()
    result = {
        "schema_version": SCHEMA_VERSION, "kind": kind, "real_ai_performance": kind == "real_ai_measurement",
        "date_utc": when.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provider": provider.name, "model": provider.model,
        "settings": {"temperature": 0.0, "prompt_version": PROMPT_VERSION, "prompt_fingerprint": prompt_fingerprint(),
                     "max_text_chars": MAX_TEXT_CHARS, "calls_per_problem": 1},
        "data": {"file": "data/benchmark_problems/perception_heldout.json", "sha256": _sha256(DATA)},
        "code_commit": _git_commit(),
        "token_usage": {"prompt_tokens": prompt_total, "completion_tokens": completion_total,
                        "reported_by_provider": any(r["usage"] for r in per)},
        "problems_total": len(problems), "problems_scored": len(ok_ids), "problems_failed": len(per) - len(ok_ids),
        "per_problem": per,
        "metric_definitions": "see scripts/evaluate_perception.py; all four metrics are the same code for baseline and AI",
        "note": "Small hand-labelled set written by the code author. A regression check, not an accuracy estimate.",
    }
    if not ok_ids:
        result["metrics"] = None
        result["warning"] = "no problem produced a valid AI answer; no metrics are reported"
        return result
    ids = set(ok_ids)

    def ai_only(text, pid):
        ex, out = extractions[pid]
        shell = _perceive_text("", pid)
        shell.problem.statement = text
        shell.unknowns, shell.clarification_questions, shell.flags = [], [], []
        shell.facts, shell.inferences, shell.assumptions, shell.limitations = [], [], [], ""
        return apply_extraction(shell, ex, out.provider, out.model)

    def augment(text, pid):
        ex, out = extractions[pid]
        return apply_extraction(perceive_text(text, pid), ex, out.provider, out.model)

    base, _ = evaluate(problem_ids=ids)
    ao, _ = evaluate(perceive=ai_only, problem_ids=ids)
    au, _ = evaluate(perceive=augment, problem_ids=ids)
    key = "ai_only" if kind == "real_ai_measurement" else "fake_provider_ai_only"
    key2 = "ai_augmented" if kind == "real_ai_measurement" else "fake_provider_ai_augmented"
    result["metrics"] = {"deterministic_baseline": base, key: ao, key2: au}
    result["scored_on"] = "only the problems with a valid AI answer; the baseline is scored on the same problems"
    if result["problems_failed"]:
        result["warning"] = f"{result['problems_failed']} of {result['problems_total']} problems failed and are excluded from scoring"
    if kind == "plumbing_test_only":
        result["warning"] = ("PLUMBING TEST ONLY. The fake provider is not an AI model. These numbers say nothing about AI "
                             "performance." + (" " + result.get("warning", "") if result.get("warning") else ""))
    return result


def format_report(result: dict) -> str:
    lines = []
    if result["kind"] == "plumbing_test_only":
        lines += ["*** PLUMBING TEST ONLY: fake provider, NOT AI performance ***"]
    lines.append(f"provider {result['provider']}  model {result['model']}  date {result['date_utc']}  "
                 f"tokens in/out {result['token_usage']['prompt_tokens']}/{result['token_usage']['completion_tokens']}")
    lines.append(f"problems scored {result['problems_scored']}/{result['problems_total']}")
    if result.get("warning"):
        lines.append("warning: " + result["warning"])
    m = result.get("metrics")
    if not m:
        lines.append("no metrics reported")
        return "\n".join(lines)
    cols = list(m)
    lines.append(f"{'metric':26s}" + "".join(f"{c[:28]:>30s}" for c in cols))
    for k in METRICS:
        row = f"{k:26s}"
        for c in cols:
            v = m[c].get(k)
            row += f"{'n/a' if v is None else (format(v, '.3f') if isinstance(v, float) else v):>30}"
        lines.append(row)
    return "\n".join(lines)


def write_results(result: dict, path: str) -> str:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return path


def default_results_path(result: dict, root: str) -> str:
    stamp = result["date_utc"].replace(":", "").replace("-", "")
    if result["kind"] == "plumbing_test_only":
        return os.path.join(root, ".scratch", f"ai_perception_plumbing_test_{stamp}.json")
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in f"{result['provider']}_{result['model']}")
    return os.path.join(root, "data", "benchmark_problems", "ai_perception_results", f"{stamp}_{safe}.json")
