"""In-process API dispatcher routing directly through server.Handler._route without sockets or threads.

Enables both fast in-process verification and in-browser execution inside Pyodide WebAssembly while keeping
the exact validation, error envelopes, and endpoints of the local HTTP server.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from core.errors import AppError

from .server import Handler


class _MemoryCall:
    def __init__(self, app: Any, method: str, body: Any = None, upload_bytes: Optional[bytes] = None,
                 upload_name: str = ""):
        self.server = SimpleNamespace(app=app, quiet=True)
        self.command = method
        self._body_val = body
        self._upload_bytes = upload_bytes
        self._upload_name = upload_name
        self.status = 500
        self.raw_bytes = b""
        self.ctype = "application/json; charset=utf-8"

    @property
    def app(self):
        return self.server.app

    def _read_json(self) -> dict:
        if isinstance(self._body_val, dict):
            return self._body_val
        if isinstance(self._body_val, str) and self._body_val.strip():
            obj = json.loads(self._body_val)
            if isinstance(obj, dict):
                return obj
        return {}

    def _read_upload(self, q: dict):
        if self._upload_bytes is None:
            return Handler._read_upload(self, q)  # pragma: no cover
        return self._upload_name or q.get("filename") or "upload.txt", self._upload_bytes

    def _send(self, status: int, body: bytes, ctype: str, extra: Optional[dict] = None) -> None:
        self.status = status
        self.raw_bytes = body
        self.ctype = ctype

    def _json(self, status: int, payload: Any = None) -> None:
        if status == 204:
            self.status = 204
            self.raw_bytes = b""
            return
        self._send(status, json.dumps(payload, sort_keys=True).encode("utf-8"), "application/json; charset=utf-8")


def dispatch(app: Any, method: str, path_with_query: str, body: Any = None,
             upload_bytes: Optional[bytes] = None, upload_name: str = "", raw: bool = False) -> Dict[str, Any]:
    """Execute one `/api/v1` request against an App instance and return `{status, body}`."""
    u = urlsplit(path_with_query)
    path = u.path
    if path.startswith("/api/v1"):
        path = path[len("/api/v1"):]
    if not path.startswith("/"):
        path = "/" + path
    q = {k: v[-1] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
    call = _MemoryCall(app, method.upper(), body=body, upload_bytes=upload_bytes, upload_name=upload_name)
    try:
        Handler._route(call, method.upper(), path, q)
    except AppError as e:
        call._json(e.status, e.envelope())

    if call.status == 204:
        return {"status": 204, "body": None}
    text = call.raw_bytes.decode("utf-8", errors="replace")
    if raw or not call.ctype.startswith("application/json"):
        return {"status": call.status, "body": text}
    try:
        return {"status": call.status, "body": json.loads(text) if text else None}
    except ValueError:
        return {"status": call.status, "body": text}
