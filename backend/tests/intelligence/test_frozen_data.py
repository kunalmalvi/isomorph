"""Frozen held-out files must never change."""
import hashlib
import os

BENCH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "benchmark_problems"))


def _expected():
    out = {}
    for line in open(os.path.join(BENCH, "FROZEN.sha256")):
        if line.strip():
            digest, name = line.split()
            out[name] = digest
    return out


def test_frozen_files_are_listed():
    assert set(_expected()) == {"heldout_labels.json", "perception_heldout.json", "benchmarks.json",
                                "perception_heldout_baseline.json"}


def test_frozen_files_unchanged():
    for name, digest in _expected().items():
        actual = hashlib.sha256(open(os.path.join(BENCH, name), "rb").read()).hexdigest()
        assert actual == digest, (
            f"{name} changed. Changing a frozen file invalidates the held-out claims (the labels and baselines "
            f"must predate the code they judge). Revert the edit; do not update FROZEN.sha256 to make this pass.")
