"""Frozen held-out files and the validation probe must never change."""
import hashlib
import json
import os

BENCH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "benchmark_problems"))
HELDOUT = {"heldout_labels.json", "perception_heldout.json", "benchmarks.json", "perception_heldout_baseline.json"}
VALIDATION = "validation_probe.json"


def _expected():
    out = {}
    for line in open(os.path.join(BENCH, "FROZEN.sha256")):
        if line.strip():
            digest, name = line.split()
            out[name] = digest
    return out


def test_frozen_files_are_listed():
    assert set(_expected()) == HELDOUT | {VALIDATION}


def test_frozen_files_unchanged():
    for name, digest in _expected().items():
        actual = hashlib.sha256(open(os.path.join(BENCH, name), "rb").read()).hexdigest()
        assert actual == digest, (
            f"{name} changed. Changing a frozen file invalidates the held-out and validation claims (the labels and "
            f"baselines must predate the code they judge). Revert the edit; do not update FROZEN.sha256 to make "
            f"this pass.")


def test_validation_probe_not_gated():
    floors = json.load(open(os.path.join(BENCH, "metric_floors.json")))
    for kind in ("floors", "ceilings"):
        assert not any("validation" in k for k in floors.get(kind, {}))


def test_validation_probe_schema():
    from intelligence.schemas import ROLES
    from knowledge_base import load_systems
    systems = {s.id: s.domain for s in load_systems()}
    doc = json.load(open(os.path.join(BENCH, VALIDATION)))
    assert len(doc["items"]) >= 20
    assert len({i["id"] for i in doc["items"]}) == len(doc["items"])
    for it in doc["items"]:
        assert it["labels"] and it["entities"]
        for l in it["labels"]:
            assert l["grade"] in (1, 2) and systems[l["system_id"]] != it["domain"]
        for e in it["entities"]:
            assert e["role"] in ROLES and e["phrase"].lower() in it["text"].lower()
