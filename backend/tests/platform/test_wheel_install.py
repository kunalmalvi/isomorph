"""A wheel built from the repo ships the runtime data and works outside the checkout (no network needed)."""
import glob
import os
import subprocess
import sys
import zipfile

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def test_wheel_ships_data_and_doctor_passes(tmp_path):
    pytest.importorskip("setuptools")
    wheeldir = tmp_path / "wheel"
    b = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-q", "-w", str(wheeldir), REPO],
                       capture_output=True, text=True, timeout=300, cwd=str(tmp_path))
    if b.returncode != 0:
        pytest.skip("cannot build a wheel here: " + (b.stderr or b.stdout)[-300:])
    whl = glob.glob(str(wheeldir / "isomorph-*.whl"))[0]
    names = zipfile.ZipFile(whl).namelist()
    assert any(n.startswith("knowledge_base/_data/seed_knowledge/") for n in names)
    assert any(n.startswith("knowledge_base/_data/demo/") for n in names)
    # frozen held-out and validation files are not shipped
    assert not [n for n in names if "heldout" in n or "validation_probe" in n]
    # install into a fresh directory and run doctor from outside the checkout, without the repo on the path
    site = tmp_path / "site"
    site.mkdir()
    import zipfile as z
    z.ZipFile(whl).extractall(site)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "ISOMORPH_DATA_DIR")}
    env.update(PYTHONPATH=str(site), ISOMORPH_HOME=str(tmp_path / "home"))
    d = subprocess.run([sys.executable, "-m", "isomorph_app", "doctor"], cwd=str(tmp_path), env=env,
                       capture_output=True, text=True, timeout=120)
    assert d.returncode == 0, d.stdout + d.stderr
    assert "knowledge base: 111 systems valid" in d.stdout
