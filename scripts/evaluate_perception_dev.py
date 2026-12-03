#!/usr/bin/env python3
"""Evaluate entity extraction, domain detection and roles on the DEVELOPMENT set data/benchmark_problems/perception_dev.json.

This is the set phase 14 tuning looked at. It is author-written and is not an accuracy estimate. The frozen held-out
set is evaluated by scripts/evaluate_perception.py and is not used for tuning.

Usage: python3 scripts/evaluate_perception_dev.py [-v] [--json]
Metric definitions: backend/evaluation/perception_dev.py. Stdlib only.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from evaluation.perception_dev import evaluate_domains, evaluate_entities  # noqa: E402
from evaluation.perception_roles_dev import evaluate_roles  # noqa: E402
from intelligence.domain_engine import DomainRegistry  # noqa: E402
from intelligence.perception import perceive_text  # noqa: E402
from knowledge_base import load_domains, load_systems  # noqa: E402


def main(argv):
    reg = DomainRegistry(load_domains(), systems=load_systems())
    detect = reg.domain_detection if hasattr(reg, "domain_detection") else reg.detect_domain
    ents = evaluate_entities(lambda text, pid: perceive_text(text, pid))
    doms = evaluate_domains(detect)
    roles = evaluate_roles(lambda text, pid: perceive_text(text, pid))
    if "--json" in argv:
        print(json.dumps({"entities": ents, "domains": doms, "roles": roles}, indent=1))
        return
    print(f"Development set (author-written, used for tuning): {ents['problems']} problems, {ents['gold_entities']} gold entities")
    print("Entities")
    for k in ("strict_recall", "lenient_recall", "precision", "perceived_entities", "junk_entities", "duplicate_gold"):
        print(f"  {k:22s}{ents[k]}")
    print("Domain detection")
    print(f"  exact accuracy        {doms['exact_accuracy']}")
    print(f"  acceptable accuracy   {doms['acceptable_accuracy']}")
    for b in ("high_confidence", "low_confidence"):
        v = doms[b]
        print(f"  {b:22s}count {v['count']}, exact {v['exact']}, acceptable {v['acceptable']}")
    print(f"Roles (role-labelled development set, {roles['problems']} problems, {roles['gold_entities']} gold entities)")
    for k in ("detection_recall", "role_coverage", "role_accuracy", "precision_when_assigned", "perceived_entities"):
        print(f"  {k:24s}{roles[k]}")
    print("  top confusions (gold -> got):")
    for c in roles["confusion"][:8]:
        print(f"    {c['gold']:12s} -> {c['got']:14s} {c['count']}")
    if "-v" in argv:
        for w in roles["wrong"]:
            print(f"  role {w['id']} {w['phrase']!r}: gold {w['gold']}, got {w['got']} {w.get('source') or ''}")
        for r in doms["rows"]:
            flag = "ok " if r["exact"] else ("acc" if r["acceptable"] else "BAD")
            print(f"  {flag} {r['id']} gold {r['gold']:24s} got {r['predicted']:24s} low={r['low_confidence']} "
                  f"conf={r['confidence']} runner_up={r['runner_up']}")
        for p in ents["per_problem"]:
            if p["junk"] or p["missed"] or p["duplicates"]:
                print(f"  {p['id']} junk={p['junk']} missed={p['missed']} dup={p['duplicates']}")
    print("NOTE: development set written by the code author and used for tuning; not an accuracy estimate.")


if __name__ == "__main__":
    main(sys.argv[1:])
