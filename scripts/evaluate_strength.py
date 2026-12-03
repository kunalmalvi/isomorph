#!/usr/bin/env python3
"""Precision per match strength label: development samples (probe, tuning pairs) and the frozen validation probe.

The validation numbers are aggregate counts only and are for reporting, never for tuning.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from evaluation.strength_report import NOTE, development_report, validation_aggregate  # noqa: E402


def _line(name, d):
    p = "n/a" if d["precision"] is None else f"{d['precision']:.2f}"
    return f"  {name:<9} n={d['n']:<3} correct={d['correct']:<3} precision={p}"


if __name__ == "__main__":
    print(NOTE)
    for part, labels in development_report().items():
        print(part)
        for lab, d in labels.items():
            print(_line(lab, d))
    print("validation_probe (aggregate, report only, no rule chosen from it)")
    for lab, d in validation_aggregate().items():
        print(_line(lab, d))
    print(NOTE)
