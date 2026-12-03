#!/usr/bin/env python3
"""Run every benchmark metric in one pass and optionally check them against stored floors.

Usage: python3 scripts/bench_all.py [--json] [--check] [--floors PATH]

Metrics come from backend/evaluation (tuning pairs, held-out retrieval, held-out perception, perception dev set, match probe dev set).
--check compares them with data/benchmark_problems/metric_floors.json and exits 1 if a higher-is-better metric
falls below its floor or a lower-is-better metric rises above its ceiling. This is a regression guard, not an
accuracy estimate: all sets are author-written. Never writes the frozen baseline files. Stdlib only.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

DEFAULT_FLOORS = os.path.join(ROOT, "data", "benchmark_problems", "metric_floors.json")
EPS = 1e-9


def collect():
    """Return {section: {metric: value}} computed from the evaluation code."""
    from evaluation import benchmarks, heldout, match_probe_dev, perception, perception_dev, perception_roles_dev
    from intelligence.domain_engine import DomainRegistry
    from intelligence.perception import perceive_text
    from knowledge_base import load_domains, load_systems

    _, tune = benchmarks.run(verbose=False)
    _, held = heldout.run()
    perc, _ = perception.evaluate()
    reg = DomainRegistry(load_domains(), systems=load_systems())
    detect = reg.domain_detection if hasattr(reg, "domain_detection") else reg.detect_domain
    ents = perception_dev.evaluate_entities(lambda text, pid: perceive_text(text, pid))
    doms = perception_dev.evaluate_domains(detect)
    roles = perception_roles_dev.evaluate_roles(lambda text, pid: perceive_text(text, pid))
    _, probe = match_probe_dev.run()
    return {
        "tuning": {k: tune[k] for k in ("positive_beats_all_negatives", "hit_at_1", "hit_at_3", "mrr_primary")},
        "heldout_retrieval": {k: held[k] for k in (
            "hit_at_1_strong", "hit_at_3_strong", "mrr_strong", "ndcg_at_10", "lookalike_beats_best_strong")},
        "heldout_perception": {k: perc[k] for k in (
            "detection_recall", "detection_precision", "role_accuracy", "precision_when_assigned")},
        "perception_dev": {
            "strict_recall": ents["strict_recall"], "lenient_recall": ents["lenient_recall"],
            "precision": ents["precision"], "junk_entities": ents["junk_entities"],
            "domain_exact": doms["exact_accuracy"], "domain_acceptable": doms["acceptable_accuracy"]},
        "perception_roles_dev": {k: roles[k] for k in ("detection_recall", "role_accuracy", "precision_when_assigned")},
        "match_probe_dev": {k: probe[k] for k in ("hit_at_1", "hit_at_3", "mrr")},
    }


def check(metrics, floors):
    """Return a list of failure strings. floors = {"floors": {section: {metric: min}}, "ceilings": {...max}}."""
    bad = []
    for section, kind in (("floors", "min"), ("ceilings", "max")):
        for sec, vals in floors.get(section, {}).items():
            for name, limit in vals.items():
                cur = metrics.get(sec, {}).get(name)
                if cur is None:
                    bad.append(f"{sec}.{name}: missing")
                elif kind == "min" and cur < limit - EPS:
                    bad.append(f"{sec}.{name}: {cur} is below floor {limit}")
                elif kind == "max" and cur > limit + EPS:
                    bad.append(f"{sec}.{name}: {cur} is above ceiling {limit}")
    return bad


def render(metrics, floors):
    lines = [f"{'metric':44s}{'current':>10s}{'limit':>10s}"]
    for sec, vals in metrics.items():
        for name, cur in vals.items():
            lim = floors.get("floors", {}).get(sec, {}).get(name)
            sign = ">="
            if lim is None:
                lim = floors.get("ceilings", {}).get(sec, {}).get(name)
                sign = "<="
            lines.append(f"{sec + '.' + name:44s}{cur:>10}{(sign + ' ' + str(lim)) if lim is not None else '-':>10s}")
    return "\n".join(lines)


def render_validation():
    """Report-only section: aggregates from the frozen validation probe. Not in the floors and not gated."""
    from evaluation import validation_probe
    v = validation_probe.evaluate()
    body = ", ".join(f"{k}={v[k]}" for k in ("hit_at_1", "hit_at_3", "mrr", "no_match", "role_accuracy"))
    return f"\nvalidation_probe (report only, not gated): {body}\n{validation_probe.NOTE}"


def main(argv):
    path = DEFAULT_FLOORS
    if "--floors" in argv:
        path = argv[argv.index("--floors") + 1]
    metrics = collect()
    floors = json.load(open(path)) if os.path.exists(path) else {}
    failures = check(metrics, floors) if "--check" in argv else []
    if "--json" in argv:
        print(json.dumps({"metrics": metrics, "failures": failures}, indent=1))
    else:
        print(render(metrics, floors))
        print("NOTE: author-written sets; a regression guard, not an accuracy estimate.")
        print(render_validation())
        for f in failures:
            print("REGRESSION", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
