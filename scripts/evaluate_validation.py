#!/usr/bin/env python3
"""Aggregate metrics on the frozen validation probe data/benchmark_problems/validation_probe.json.

Prints aggregates only (no per-problem output) so the set is not tuned on. Author is the same AI family as the
tuner: weaker than independent human labels, not an accuracy estimate.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from evaluation.validation_probe import NOTE, evaluate  # noqa: E402

if __name__ == "__main__":
    print(NOTE)
    print(json.dumps(evaluate(), indent=1))
    print(NOTE)
