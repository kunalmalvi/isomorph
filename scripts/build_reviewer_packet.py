#!/usr/bin/env python3
"""Build BLANK review sheets for an independent human reviewer from the development label files.

Usage: python3 scripts/build_reviewer_packet.py [--out DIR]    (default DIR: docs/reviewer-packet)

Writes roles_review_sheet.json (perception_roles_dev.json) and match_review_sheet.json (match_probe_dev.json).
The sheets carry the problem text and the allowed choices but NO author label: no gold role, no grade, and for the
match sheet the labelled analogs are hidden among deterministic unlabelled decoys in an order that does not depend on
the label. The author labels are read again by scripts/ingest_reviews.py when a completed sheet comes back.
Frozen files (see data/benchmark_problems/FROZEN.sha256) are never read. Output is deterministic.
"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from intelligence.schemas import ROLES  # noqa: E402
from knowledge_base import load_systems  # noqa: E402

BENCH = os.path.join(ROOT, "data", "benchmark_problems")
ROLES_FILE = os.path.join(BENCH, "perception_roles_dev.json")
MATCH_FILE = os.path.join(BENCH, "match_probe_dev.json")
DEFAULT_OUT = os.path.join(ROOT, "docs", "reviewer-packet")
DECOYS_PER_ITEM = 6
REVIEWER_FIELDS = {"reviewer_name": "", "review_date": ""}


def _h(*parts):
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def build_roles_sheet(doc):
    rows = []
    problems = []
    for p in doc["problems"]:
        problems.append({"problem_id": p["id"], "text": p["text"]})
        for e in p["entities"]:
            rows.append({"item_id": f"{p['id']}::{e['phrase']}", "problem_id": p["id"], "phrase": e["phrase"],
                         "reviewer_role": None, "comment": ""})
    return {"sheet_type": "roles", "source_file": "data/benchmark_problems/perception_roles_dev.json",
            "instructions": "For each row choose the role of `phrase` in its problem text from allowed_roles and write it "
                            "in reviewer_role. Use null only if no role fits and say why in comment. See REVIEWER_INSTRUCTIONS.md.",
            "allowed_roles": list(ROLES), "problems": problems, **REVIEWER_FIELDS, "rows": rows}


def build_match_sheet(doc, systems):
    by_id = {s.id: s for s in systems}
    rows, items = [], []
    for it in doc["items"]:
        labelled = {l["system_id"] for l in it["labels"]}
        pool = sorted((s for s in systems if s.domain != it["domain"] and s.id not in labelled),
                      key=lambda s: _h(it["id"], "decoy", s.id))
        cands = list(labelled) + [s.id for s in pool[:DECOYS_PER_ITEM]]
        cands.sort(key=lambda sid: _h(it["id"], "order", sid))
        items.append({"item_id": it["id"], "title": it["title"], "text": it["text"], "query_domain": it["domain"]})
        for sid in cands:
            s = by_id[sid]
            rows.append({"item_id": f"{it['id']}::{sid}", "query_id": it["id"], "system_id": sid, "system_name": s.name,
                         "system_domain": s.domain, "system_summary": s.summary, "reviewer_grade": None, "comment": ""})
    return {"sheet_type": "match", "source_file": "data/benchmark_problems/match_probe_dev.json",
            "instructions": "For each row grade how well the candidate system is a structural analog of the problem: "
                            "2 strong, 1 partial, 0 not an analog. Follow docs/labelling-guide.md. Do not run the matcher.",
            "allowed_grades": [0, 1, 2], "items": items, **REVIEWER_FIELDS, "rows": rows}


def main(argv):
    out = DEFAULT_OUT
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    os.makedirs(out, exist_ok=True)
    with open(ROLES_FILE, encoding="utf-8") as f:
        roles = build_roles_sheet(json.load(f))
    with open(MATCH_FILE, encoding="utf-8") as f:
        match = build_match_sheet(json.load(f), load_systems())
    for name, sheet in (("roles_review_sheet.json", roles), ("match_review_sheet.json", match)):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            json.dump(sheet, f, indent=1, ensure_ascii=False)
            f.write("\n")
        print(f"wrote {os.path.join(out, name)}: {len(sheet['rows'])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
