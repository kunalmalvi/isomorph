"""README headline numbers must match the evaluation code, so stale claims fail."""
import os
import sys
import re

from evaluation import match_probe_dev, perception

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
README = os.path.join(ROOT, "README.md")
LIMITS = os.path.join(ROOT, "docs", "limits.md")
LEARNING = os.path.join(ROOT, "docs", "learning.md")


def _decimals(pattern, text):
    m = re.search(pattern, text)
    assert m, f"README no longer quotes: {pattern}"
    return m.group(1)


def _matches(quoted, value):
    places = len(quoted.split(".")[1])
    return f"{value:.{places}f}" == quoted


def test_readme_perception_numbers_match_evaluation():
    text = "\n".join(open(f, encoding="utf-8").read() for f in (README, LIMITS, LEARNING))
    cur, _ = perception.evaluate()
    checks = [
        (r"detection recall is (0\.\d+)", cur["detection_recall"]),
        (r"role accuracy (0\.\d+) \(", cur["role_accuracy"]),
        (r"is (0\.\d+) now\)", cur["precision_when_assigned"]),
        (r"role accuracy stays at the deterministic value \((0\.\d+) after", cur["role_accuracy"]),
    ]
    for pattern, value in checks:
        quoted = _decimals(pattern, text)
        assert _matches(quoted, value), f"README quotes {quoted} for {pattern!r} but code gives {value:.4f}"


def test_matches_helper_detects_stale_number():
    assert _matches("0.96", 0.9615) and not _matches("0.97", 0.9615)


def _trust_table_rows():
    text = open(README, encoding="utf-8").read()
    block = text.split("## How much to trust it", 1)[1].split("\n## ", 1)[0]
    return [ln for ln in block.splitlines() if ln.startswith("| ") and not ln.startswith("| Metric") and not ln.startswith("|---")]


def _row(rows, start):
    hit = [r for r in rows if r.startswith("| " + start)]
    assert len(hit) == 1, f"trust table row missing: {start}"
    return hit[0]


def test_readme_trust_table_matches_bench_all():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import bench_all
    m = bench_all.collect()
    rows = _trust_table_rows()
    probe_rows, _ = match_probe_dev.run()
    no_match = sum(1 for r in probe_rows if not r["top3"])
    checks = [
        ("Held-out retrieval MRR", [(r"\| (0\.\d+) \(hit@1 (0\.\d+)\)", [m["heldout_retrieval"]["mrr_strong"], m["heldout_retrieval"]["hit_at_1_strong"]])]),
        ("Everyday-problem match probe", [(r"hit@1 (0\.\d+), hit@3 (0\.\d+), MRR (0\.\d+); (\d+) of 24", [m["match_probe_dev"]["hit_at_1"], m["match_probe_dev"]["hit_at_3"], m["match_probe_dev"]["mrr"], no_match])]),
        ("Held-out perception role accuracy", [(r"\| (0\.\d+) \(detection recall (0\.\d+)\)", [m["heldout_perception"]["role_accuracy"], m["heldout_perception"]["detection_recall"]])]),
        ("Role dev set role accuracy", [(r"\| (0\.\d+) \(was", [m["perception_roles_dev"]["role_accuracy"]])]),
        ("Entity dev set strict recall", [(r"\| (0\.\d+) \|", [m["perception_dev"]["strict_recall"]])]),
        ("Tuning pairs MRR", [(r"\| (0\.\d+) \|", [m["tuning"]["mrr_primary"]])]),
    ]
    for start, pats in checks:
        row = _row(rows, start)
        for pattern, values in pats:
            found = re.search(pattern, row)
            assert found, f"{start}: no match for {pattern}"
            for quoted, value in zip(found.groups(), values):
                if "." in quoted:
                    assert _matches(quoted, value), f"{start}: quotes {quoted}, code gives {value}"
                else:
                    assert int(quoted) == value, f"{start}: quotes {quoted}, code gives {value}"


def test_readme_first_screen_has_pitch_example_trust_table_and_limits():
    head = "\n".join(open(README, encoding="utf-8").read().splitlines()[:45])
    for needle in ("`source`, `computation`, `user` or `ai_hypothesis`", "keyword and sentence-pattern based",
                   "match strength", "## How much to trust it", "| Metric |"):
        assert needle in head, needle


def test_internal_links_resolve():
    files = [README, os.path.join(ROOT, "CONTRIBUTING.md")]
    docs = os.path.join(ROOT, "docs")
    files += [os.path.join(docs, f) for f in os.listdir(docs) if f.endswith(".md")]
    for f in files:
        text = open(f, encoding="utf-8").read()
        anchors = set(re.findall(r'<a id="([^"]+)"', text))
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"[a-z]+:", target):
                continue
            path, _, frag = target.partition("#")
            dest = f if not path else os.path.normpath(os.path.join(os.path.dirname(f), path))
            assert os.path.exists(dest), f"{os.path.relpath(f, ROOT)}: broken link {target}"
            if frag and dest == f:
                assert frag in anchors or any(frag == re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-")
                                              for h in re.findall(r"^#+ (.+)$", text, re.M)), f"{f}: missing anchor #{frag}"
