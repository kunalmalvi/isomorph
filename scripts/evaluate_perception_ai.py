#!/usr/bin/env python3
"""Measure AI-assisted perception on the frozen held-out perception set (same metrics as evaluate_perception.py).

Requires a real provider: set AI_PROVIDER (openai | gemini | anthropic) and the matching *_API_KEY, with network access.
Without one this script refuses and prints no numbers. Equivalent to `python3 ./isomorph eval-perception`.
  --plumbing-test   run the built-in FAKE provider to test the harness; output is labelled NOT AI performance.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from isomorph_app.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["eval-perception"] + sys.argv[1:]))
