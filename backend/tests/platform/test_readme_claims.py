"""README headline numbers must match the evaluation code, so stale claims fail."""
import os
import re

from evaluation import perception

README = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "README.md"))


def _decimals(pattern, text):
    m = re.search(pattern, text)
    assert m, f"README no longer quotes: {pattern}"
    return m.group(1)


def _matches(quoted, value):
    places = len(quoted.split(".")[1])
    return f"{value:.{places}f}" == quoted


def test_readme_perception_numbers_match_evaluation():
    text = open(README, encoding="utf-8").read()
    cur, _ = perception.evaluate()
    checks = [
        (r"detection recall is (0\.\d+)", cur["detection_recall"]),
        (r"role accuracy (0\.\d+) \(", cur["role_accuracy"]),
        (r"to (0\.\d+) in phase 14\)", cur["precision_when_assigned"]),
        (r"role accuracy stays at the deterministic value \((0\.\d+) since", cur["role_accuracy"]),
    ]
    for pattern, value in checks:
        quoted = _decimals(pattern, text)
        assert _matches(quoted, value), f"README quotes {quoted} for {pattern!r} but code gives {value:.4f}"


def test_matches_helper_detects_stale_number():
    assert _matches("0.96", 0.9615) and not _matches("0.97", 0.9615)
