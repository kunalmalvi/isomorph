#!/usr/bin/env python3
"""Ingest COMPLETED reviewer sheets, report agreement with the author labels and rerun the metrics on the reviewer labels.

Usage: python3 scripts/ingest_reviews.py [--roles roles_sheet.json] [--match match_sheet.json]
                                         [--roles-data PATH] [--match-data PATH] [--json]

Sheets come from scripts/build_reviewer_packet.py. Author labels are read from the label files, not the sheets.
Per label type it prints rows reviewed, percent agreement, Cohen's kappa (scripts/compare_reviews.py), the disputed
labels, and the evaluator metrics computed twice on the same reviewed subset: against the author labels and against the
reviewer labels. Metrics are those of backend/evaluation (perception_roles_dev.evaluate_roles, match_probe_dev.run,
strength_report.per_label). Unreviewed rows (null) are skipped. A sheet needs reviewer_name filled in unless it is
marked "synthetic": true, which prints a SYNTHETIC banner (used only by tests). Nothing is written to the label files.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from compare_reviews import cohen_kappa, compare  # noqa: E402

BENCH = os.path.join(ROOT, "data", "benchmark_problems")
ROLES_FILE = os.path.join(BENCH, "perception_roles_dev.json")
MATCH_FILE = os.path.join(BENCH, "match_probe_dev.json")
KEYS = ("detection_recall", "role_coverage", "role_accuracy", "precision_when_assigned")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _check_sheet(sheet, kind):
    if sheet.get("sheet_type") != kind:
        raise ValueError(f"expected a {kind} sheet, got sheet_type={sheet.get('sheet_type')!r}")
    if not sheet.get("synthetic") and not str(sheet.get("reviewer_name", "")).strip():
        raise ValueError("reviewer_name is empty: a real review must name the reviewer")
    ids = [r["item_id"] for r in sheet["rows"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate item_id in sheet")


def ingest_roles(sheet, author_doc=None):
    from evaluation.perception_roles_dev import evaluate_roles
    from intelligence.perception import perceive_text
    from intelligence.schemas import ROLES
    _check_sheet(sheet, "roles")
    author_doc = author_doc or _load(ROLES_FILE)
    gold = {f"{p['id']}::{e['phrase']}": (p["id"], e) for p in author_doc["problems"] for e in p["entities"]}
    rev_ents, auth_ents, a, b, disputed = {}, {}, [], [], []
    unknown = []
    for r in sheet["rows"]:
        if r["item_id"] not in gold:
            unknown.append(r["item_id"])
            continue
        if r.get("reviewer_role") is None:
            continue
        if r["reviewer_role"] not in ROLES:
            raise ValueError(f"{r['item_id']}: {r['reviewer_role']!r} is not one of the allowed roles")
        pid, e = gold[r["item_id"]]
        a.append(e["role"])
        b.append(r["reviewer_role"])
        rev_ents.setdefault(pid, []).append({"phrase": e["phrase"], "role": r["reviewer_role"]})
        auth_ents.setdefault(pid, []).append(e)
        if e["role"] != r["reviewer_role"]:
            disputed.append({"item_id": r["item_id"], "author": e["role"], "reviewer": r["reviewer_role"],
                             "comment": r.get("comment", "")})
    n = len(a)
    texts = {p["id"]: p["text"] for p in author_doc["problems"]}

    def metrics(ents):
        data = {"problems": [{"id": pid, "text": texts[pid], "entities": es} for pid, es in ents.items()]}
        if not data["problems"]:
            return None
        m = evaluate_roles(perceive_text, data=data)
        return {k: m[k] for k in ("problems", "gold_entities") + KEYS}
    return {"label_type": "roles", "rows_reviewed": n, "rows_total": len(sheet["rows"]), "unknown_item_ids": unknown,
            "percent_agreement": round(100.0 * sum(x == y for x, y in zip(a, b)) / n, 2) if n else None,
            "cohens_kappa": round(cohen_kappa(a, b, categories=tuple(ROLES)), 4) if n else None,
            "disputed": disputed, "metrics_author_labels": metrics(auth_ents), "metrics_reviewer_labels": metrics(rev_ents)}


def ingest_match(sheet, author_doc=None):
    from evaluation import match_probe_dev, strength_report
    _check_sheet(sheet, "match")
    author_doc = author_doc or _load(MATCH_FILE)
    items = {it["id"]: it for it in author_doc["items"]}
    author_grade = {}
    for it in author_doc["items"]:
        labelled = {l["system_id"]: l["grade"] for l in it["labels"]}
        for r in sheet["rows"]:
            if r["query_id"] == it["id"]:
                author_grade[r["item_id"]] = labelled.get(r["system_id"], 0)
    rows, unknown = [], []
    for r in sheet["rows"]:
        if r["query_id"] not in items:
            unknown.append(r["item_id"])
            continue
        g = r.get("reviewer_grade")
        if g is not None and g not in (0, 1, 2):
            raise ValueError(f"{r['item_id']}: grade {g!r} is not 0, 1 or 2")
        rows.append({"item_id": r["item_id"], "author_grade": author_grade[r["item_id"]], "reviewer_grade": g,
                     "comment": r.get("comment", "")})
    res = compare({"rows": rows})
    res.update({"label_type": "match", "unknown_item_ids": unknown})
    # Rerun only on queries whose every candidate row was graded, once with author labels, once with reviewer labels.
    done = {q for q in items if all(r.get("reviewer_grade") is not None for r in sheet["rows"] if r["query_id"] == q)
            and any(r["query_id"] == q for r in sheet["rows"])}
    rev_by_q = {}
    for r in sheet["rows"]:
        if r["query_id"] in done and r["reviewer_grade"] > 0:
            rev_by_q.setdefault(r["query_id"], []).append({"system_id": r["system_id"], "grade": r["reviewer_grade"]})

    def rerun(its):
        if not its:
            return None
        rws, summ = match_probe_dev.run({"items": its, "label_status": "reviewed"})
        out = {k: summ[k] for k in ("queries", "hit_at_1", "hit_at_3", "mrr", "mrr_strong")}
        out["strength_top_match"] = strength_report.per_label(
            [{"id": x["id"], "correct": x["top_correct"], "strength": x["top_strength"]} for x in rws if x["top_strength"]])
        return out
    auth_its = [items[q] for q in items if q in done and items[q]["labels"]]
    rev_its = [dict(items[q], labels=rev_by_q[q]) for q in items if q in rev_by_q]
    res["queries_fully_reviewed"] = len(done)
    res["queries_dropped_no_positive_label"] = {"author": len([q for q in done if not items[q]["labels"]]),
                                                "reviewer": len([q for q in done if q not in rev_by_q])}
    res["metrics_author_labels"] = rerun(auth_its)
    res["metrics_reviewer_labels"] = rerun(rev_its)
    return res


def _print(res, synthetic):
    print(f"== {res['label_type']} labels{'  [SYNTHETIC TEST DATA, NOT A REAL REVIEW]' if synthetic else ''}")
    print(f"reviewed {res['rows_reviewed']} of {res['rows_total']} rows")
    print(f"percent agreement: {res['percent_agreement']}")
    print(f"Cohen's kappa: {res['cohens_kappa']}" + ("  (below 0.6: the guide is ambiguous, fix it before relabelling)"
          if res["cohens_kappa"] is not None and res["cohens_kappa"] < 0.6 else ""))
    if res.get("unknown_item_ids"):
        print(f"ignored {len(res['unknown_item_ids'])} item ids not in the label file")
    for key in ("metrics_author_labels", "metrics_reviewer_labels"):
        print(f"{key.replace('_', ' ')} (same reviewed subset):")
        print("  " + json.dumps(res[key]))
    print("disputed labels:")
    for d in res["disputed"]:
        a = d.get("author", d.get("author_grade"))
        r = d.get("reviewer", d.get("reviewer_grade"))
        print(f"  {d['item_id']}: author {a} reviewer {r} {d.get('comment', '')}")
    if not res["disputed"]:
        print("  none")


def main(argv):
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv else None
    if not (opt("--roles") or opt("--match")):
        print(__doc__)
        return 2
    try:
        return _run(argv, opt)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def _run(argv, opt):
    results = []
    if opt("--roles"):
        sheet = _load(opt("--roles"))
        results.append((ingest_roles(sheet, _load(opt("--roles-data")) if opt("--roles-data") else None), sheet.get("synthetic")))
    if opt("--match"):
        sheet = _load(opt("--match"))
        results.append((ingest_match(sheet, _load(opt("--match-data")) if opt("--match-data") else None), sheet.get("synthetic")))
    if "--json" in argv:
        print(json.dumps([r for r, _ in results], indent=1))
    else:
        for r, syn in results:
            _print(r, syn)
        print("NOTE: agreement and metrics are only as good as the review. One reviewer on dev sets is not an accuracy estimate.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
