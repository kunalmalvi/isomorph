#!/usr/bin/env python3
"""Evaluate match ranking on the development probe set data/benchmark_problems/match_probe_dev.json.

Small, author labelled, used for tuning: this is a development probe, not an accuracy estimate.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from evaluation.match_probe_dev import NOTE, run  # noqa: E402

if __name__ == "__main__":
    print(NOTE)
    rows, summary = run()
    for r in rows:
        print(f"{r['id']}: first labelled analog rank {r['rank']}; first strong rank {r['strong_rank']}; top3 {', '.join(r['top3'])}")
    print(json.dumps(summary, indent=1))
    print(NOTE)
