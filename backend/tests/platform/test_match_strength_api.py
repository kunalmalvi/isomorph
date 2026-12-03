"""Match strength fields on the optional FastAPI stack.

The HTTP tests are UNVERIFIED in the authoring sandbox: they skip when fastapi, sqlalchemy, pydantic or httpx are
missing and have never been executed here. The AST tests always run and only check the source wiring.
"""
import ast
import os

import pytest

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
FIELDS = {"strength", "strength_reason", "strength_provenance"}


def _tree(*parts):
    with open(os.path.join(BACKEND, *parts), encoding="utf-8") as fh:
        return ast.parse(fh.read())


def _names(tree):
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}


def test_routers_use_with_strength_and_share_one_helper():
    matches = _tree("api", "routers", "matches.py")
    assert {"with_strength", "strength_fields"} <= _names(matches)
    helper = next(n for n in matches.body if isinstance(n, ast.FunctionDef) and n.name == "strength_fields")
    assert FIELDS <= {c.value for c in ast.walk(helper) if isinstance(c, ast.Constant)}
    discoveries = _tree("api", "routers", "discoveries.py")
    assert "strength_fields" in _names(discoveries)
    # list, detail (via _summary) and breakdown all go through the helper
    uses = [n for n in ast.walk(matches) if isinstance(n, ast.Name) and n.id == "strength_fields"]
    assert len(uses) >= 2


def test_schemas_declare_strength_fields():
    tree = _tree("api", "schemas.py")
    for cls in ("MatchOut", "MatchBreakdownOut"):
        node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
        got = {t.target.id for t in node.body if isinstance(t, ast.AnnAssign)}
        assert FIELDS <= got, cls


def test_api_http_strength_fields():
    pytest.importorskip("fastapi")
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("pydantic")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from api.main import create_app
    from core.config import load_settings
    from tests.platform.test_api import PW, STATEMENT  # noqa: F401

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        s = load_settings({"DATABASE_URL": f"sqlite:///{tmp}/t.db", "ISOMORPH_SECRET_KEY": "k" * 40,
                           "AUTH_ATTEMPTS_PER_MINUTE": "1000", "API_REQUESTS_PER_MINUTE": "100000"})
        with TestClient(create_app(s, synchronous_jobs=True, create_tables=True)) as c:
            r = c.post("/api/v1/auth/register", json={"email": "s@example.com", "password": PW})
            h = {"Authorization": "Bearer " + r.json()["access_token"]}
            pid = c.post("/api/v1/projects", json={"name": "P"}, headers=h).json()["id"]
            prob = c.post("/api/v1/problems", json={"project_id": pid, "title": "Mill", "statement": STATEMENT}, headers=h).json()["id"]
            did = c.post("/api/v1/discoveries", json={"problem_id": prob, "top_k": 5}, headers=h).json()["id"]
            items = c.get(f"/api/v1/discoveries/{did}/matches", headers=h).json()["items"]
            assert items
            for it in items:
                assert it["strength"] in ("strong", "moderate", "weak") and it["strength_reason"]
                assert it["strength_provenance"] == "computation"
            mid = items[0]["id"]
            assert c.get(f"/api/v1/matches/{mid}", headers=h).json()["strength"] == items[0]["strength"]
            assert c.get(f"/api/v1/matches/{mid}/breakdown", headers=h).json()["strength"] == items[0]["strength"]
            listed = c.get("/api/v1/matches", headers=h).json()["items"]
            assert all(x["strength"] in ("strong", "moderate", "weak") for x in listed)
