#!/usr/bin/env python3
"""Evaluate perception role assignment on the role-labelled DEVELOPMENT set data/benchmark_problems/perception_roles_dev.json.

This is the set the phase 15 role rules were tuned on. It is author-written and is not an accuracy estimate. The frozen
held-out set (scripts/evaluate_perception.py) was not used for tuning. Metric definitions are the same as the held-out
evaluator (backend/evaluation/perception.py). Usage: python3 scripts/evaluate_perception_roles_dev.py [-v] [--json]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from evaluation.perception import evaluate  # noqa: E402

DATA = os.path.join(ROOT, "data", "benchmark_problems", "perception_roles_dev.json")


def main(argv):
    cur, misses = evaluate(data_path=DATA)
    if "--json" in argv:
        print(json.dumps(cur, indent=1))
        return
    print(f"Role development set (used for tuning): {cur['problems']} problems, {cur['gold_entities']} gold entities")
    for k in ("detection_recall", "detection_precision", "role_coverage", "role_accuracy", "precision_when_assigned",
              "perceived_entities"):
        print(f"  {k:26s}{cur[k]}")
    if "-v" in argv:
        for m in misses:
            print("  miss", *m)
    print("NOTE: development set written by the code author and used for tuning; not an accuracy estimate.")


if __name__ == "__main__":
    main(sys.argv[1:])
