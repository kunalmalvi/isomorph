"""Reviewer packet builder and review ingest.

EVERYTHING FILLED IN HERE IS SYNTHETIC. The "reviewer" labels are made up by copying the author labels and flipping a few
on purpose so the ingest arithmetic can be checked. They are not a review and no result from this file may be quoted as one.
No independent review has happened."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_reviewer_packet as brp  # noqa: E402
import ingest_reviews as ing  # noqa: E402
from knowledge_base import load_systems  # noqa: E402

ROLES_DOC = json.load(open(brp.ROLES_FILE))
MATCH_DOC = json.load(open(brp.MATCH_FILE))


def _blank():
    return brp.build_roles_sheet(ROLES_DOC), brp.build_match_sheet(MATCH_DOC, load_systems())


def test_blank_sheets_do_not_leak_author_labels():
    roles, match = _blank()
    assert len(roles["rows"]) == sum(len(p["entities"]) for p in ROLES_DOC["problems"])
    assert all(r["reviewer_role"] is None for r in roles["rows"])
    assert all(r["reviewer_grade"] is None for r in match["rows"])
    assert set(roles["rows"][0]) == {"item_id", "problem_id", "phrase", "reviewer_role", "comment"}
    assert not any(k in r for r in match["rows"] for k in ("grade", "author_grade", "label"))
    assert all(p["text"] for p in roles["problems"]) and all(i["text"] for i in match["items"])
    assert roles["allowed_roles"] and match["allowed_grades"] == [0, 1, 2]
    # every author-labelled analog is present, hidden among unlabelled decoys
    present = {r["item_id"] for r in match["rows"]}
    for it in MATCH_DOC["items"]:
        labelled = {l["system_id"] for l in it["labels"]}
        assert all(f"{it['id']}::{s}" in present for s in labelled)
        cands = [r for r in match["rows"] if r["query_id"] == it["id"]]
        assert len(cands) > len(labelled)
        assert all(r["system_domain"] != it["domain"] for r in cands)


def test_builder_is_deterministic_and_avoids_frozen_files():
    assert _blank() == _blank()
    src = open(os.path.join(ROOT, "scripts", "build_reviewer_packet.py")).read()
    assert "heldout" not in src.replace("held-out", "") and "validation_probe" not in src


def _synthetic_roles(flip_every=4, n_problems=4):
    sheet, _ = _blank()
    sheet["synthetic"] = True
    keep = {p["problem_id"] for p in sheet["problems"][:n_problems]}
    sheet["rows"] = [r for r in sheet["rows"] if r["problem_id"] in keep]
    gold = {f"{p['id']}::{e['phrase']}": e["role"] for p in ROLES_DOC["problems"] for e in p["entities"]}
    for i, r in enumerate(sheet["rows"]):
        role = gold[r["item_id"]]
        r["reviewer_role"] = "sensor" if i % flip_every == 0 and role != "sensor" else role
    return sheet


def test_ingest_roles_on_synthetic_sheet():
    sheet = _synthetic_roles()
    res = ing.ingest_roles(sheet)
    n = len(sheet["rows"])
    assert res["rows_reviewed"] == n
    flips = len(res["disputed"])
    assert 0 < flips < n
    assert res["percent_agreement"] == round(100.0 * (n - flips) / n, 2)
    assert 0 < res["cohens_kappa"] < 1
    assert res["metrics_author_labels"]["gold_entities"] == res["metrics_reviewer_labels"]["gold_entities"] == n
    assert res["metrics_author_labels"]["role_accuracy"] != res["metrics_reviewer_labels"]["role_accuracy"]


def test_ingest_roles_perfect_agreement_gives_same_metrics():
    sheet = _synthetic_roles(flip_every=10 ** 9)
    sheet["rows"][0]["reviewer_role"] = ROLES_DOC["problems"][0]["entities"][0]["role"]
    res = ing.ingest_roles(sheet)
    assert res["percent_agreement"] == 100.0 and res["disputed"] == []
    assert res["metrics_author_labels"] == res["metrics_reviewer_labels"]


def test_ingest_match_on_synthetic_sheet():
    _, sheet = _blank()
    sheet["synthetic"] = True
    keep = [it["id"] for it in MATCH_DOC["items"][:3]]
    sheet["rows"] = [r for r in sheet["rows"] if r["query_id"] in keep]
    author = {f"{it['id']}::{l['system_id']}": l["grade"] for it in MATCH_DOC["items"] for l in it["labels"]}
    for r in sheet["rows"]:
        r["reviewer_grade"] = author.get(r["item_id"], 0)
    sheet["rows"][0]["reviewer_grade"] = 2 if sheet["rows"][0]["reviewer_grade"] != 2 else 1  # one deliberate dispute
    res = ing.ingest_match(sheet)
    assert res["rows_reviewed"] == len(sheet["rows"])
    assert len(res["disputed"]) == 1
    assert res["cohens_kappa"] < 1 and res["percent_agreement"] < 100
    assert res["queries_fully_reviewed"] == 3
    assert res["metrics_author_labels"]["queries"] <= 3
    assert set(res["metrics_reviewer_labels"]["strength_top_match"]) == {"strong", "moderate", "weak"}


def test_ingest_rejects_unnamed_real_sheet_and_bad_values():
    sheet = _synthetic_roles()
    sheet.pop("synthetic")
    with pytest.raises(ValueError, match="reviewer_name"):
        ing.ingest_roles(sheet)
    sheet["reviewer_name"] = "x"
    sheet["rows"][0]["reviewer_role"] = "banana"
    with pytest.raises(ValueError, match="allowed roles"):
        ing.ingest_roles(sheet)


def test_committed_sheets_are_blank():
    for name in ("roles_review_sheet.json", "match_review_sheet.json"):
        path = os.path.join(brp.DEFAULT_OUT, name)
        sheet = json.load(open(path))
        assert not sheet.get("synthetic") and sheet["reviewer_name"] == ""
        assert all(r.get("reviewer_role", r.get("reviewer_grade")) is None for r in sheet["rows"])
    assert json.load(open(os.path.join(brp.DEFAULT_OUT, "roles_review_sheet.json"))) == _blank()[0]
