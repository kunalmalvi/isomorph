"""Build hook: copy the runtime data from data/ into the built package so a wheel works without a checkout.

The data stays in one place in git (data/). At build time `build_py` copies the runtime subset into
knowledge_base/_data/ inside the build tree. Frozen held-out and validation files under
data/benchmark_problems are not copied (only benchmarks.json is), so the wheel does not carry them.
"""
import os
import shutil

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME_DIRS = ("domains", "mechanisms", "seed_knowledge", "demo")
RUNTIME_FILES = (os.path.join("benchmark_problems", "benchmarks.json"),)


class BuildPyWithData(build_py):
    def run(self):
        super().run()
        src = os.path.join(HERE, "data")
        if not os.path.isdir(os.path.join(src, "seed_knowledge")):
            raise SystemExit("data/seed_knowledge not found next to setup.py; cannot build a wheel that works")
        dest = os.path.join(self.build_lib, "knowledge_base", "_data")
        shutil.rmtree(dest, ignore_errors=True)
        for d in RUNTIME_DIRS:
            shutil.copytree(os.path.join(src, d), os.path.join(dest, d),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for f in RUNTIME_FILES:
            os.makedirs(os.path.dirname(os.path.join(dest, f)), exist_ok=True)
            shutil.copy2(os.path.join(src, f), os.path.join(dest, f))


setup(cmdclass={"build_py": BuildPyWithData})
