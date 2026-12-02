"""bench_all exits 0 on current data and 1 when a floor is raised above the current value."""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SCRIPT = os.path.join(ROOT, "scripts", "bench_all.py")


def _run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=600)


def test_check_passes_and_raised_floor_fails(tmp_path):
    ok = _run("--check")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    for part in ("tuning.", "heldout_retrieval.", "heldout_perception.", "perception_dev."):
        assert part in ok.stdout
    floors = json.load(open(os.path.join(ROOT, "data", "benchmark_problems", "metric_floors.json")))
    floors["floors"]["heldout_perception"]["role_accuracy"] = 0.99
    f = tmp_path / "floors.json"
    f.write_text(json.dumps(floors))
    bad = _run("--check", "--floors", str(f))
    assert bad.returncode == 1 and "role_accuracy" in bad.stdout


def test_check_fails_when_ceiling_lowered(tmp_path):
    floors = {"ceilings": {"perception_dev": {"junk_entities": 0}}}
    f = tmp_path / "floors.json"
    f.write_text(json.dumps(floors))
    assert _run("--check", "--floors", str(f)).returncode == 1
