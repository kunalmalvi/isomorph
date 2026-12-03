"""Zero-dependency stdio Model Context Protocol (MCP) server for ISOMORPH (stdlib only).

Exposes the deterministic structural discovery engine, curated 111-system knowledge base,
Jacobi PCA 3D Atlas coordinates, and fitted ODE/discrete-event simulation models over JSON-RPC 2.0
(supporting both standard MCP newline-delimited JSON and Content-Length framing).
"""
from __future__ import annotations

import json
import sys
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

from . import __version__
from experiments.models import concept_coverage, describe_models
from experiments.whatif import simulate_whatif
from intelligence.analogy_engine import AnalogyEngine
from intelligence.domain_engine import DomainRegistry
from intelligence.pipeline import investigate
from knowledge_base import load_domains, load_systems

from .atlas import build_atlas

PROTOCOL_VERSION = "2024-11-05"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "analyze_problem",
        "description": ("Run the end-to-end ISOMORPH pipeline on a plain-text system problem (with optional fitted "
                        "parameter records): structural perception, 3D DNA fingerprint, cross-domain analog search, "
                        "concept derivation, testable hypotheses, and computed simulation validations."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "statement": {"type": "string", "description": "Plain-text description of the system problem."},
                "title": {"type": "string", "description": "Optional short title."},
                "parameters": {"type": "object", "description": "Optional {records, categorical, network} parameters."},
                "top_n": {"type": "integer", "description": "Number of top cross-domain matches (default 5)."},
                "cross_domain_only": {"type": "boolean", "description": "Restrict matches to other domains (default true)."},
            },
            "required": ["statement"],
        },
    },
    {
        "name": "search_analogs",
        "description": "Search the curated knowledge base for cross-domain structural analogs matching a problem statement.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "statement": {"type": "string", "description": "Problem description."},
                "title": {"type": "string"},
                "top_n": {"type": "integer", "description": "Maximum analogs to return (default 5)."},
                "cross_domain_only": {"type": "boolean", "description": "Restrict to other domains (default true)."},
            },
            "required": ["statement"],
        },
    },
    {
        "name": "get_system_dna",
        "description": "Inspect a curated system or search by name/id, returning graph structure, citations, dynamics, and 3D PCA coordinates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "system_id": {"type": "string", "description": "Exact system id in data/seed_knowledge or mechanisms."},
                "query": {"type": "string", "description": "Search substring across system ids, names, and summaries."},
            },
        },
    },
    {
        "name": "simulate_model",
        "description": "Run a real deterministic or common-random-number What-If simulation and compute its trajectory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "concept_type": {"type": "string", "description": "Intervention concept type (e.g. add_overload_protection, add_buffer, accelerate_decay)."},
                "parameters": {"type": "object", "description": "Parameter payload {records, categorical, network}."},
                "seed": {"type": "integer", "description": "Base RNG seed (default 0)."},
                "seeds_count": {"type": "integer", "description": "Number of seeded runs (1..20, default 8)."},
            },
            "required": ["concept_type", "parameters"],
        },
    },
    {
        "name": "list_models",
        "description": "List all registered simulation model families, parameter specs, units, bounds, and concept coverage.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class McpDispatcher:
    def __init__(self, data_path: Optional[str] = None):
        self.systems = load_systems(data_path)
        self.domains_doc = load_domains(data_path)
        self.domains = DomainRegistry(self.domains_doc, self.systems)
        self.by_id = {s.id: s for s in self.systems}
        self._atlas_cache: Optional[Dict[str, Any]] = None

    def _atlas(self) -> Dict[str, Any]:
        if self._atlas_cache is None:
            self._atlas_cache = build_atlas(self.systems, self.domains, None)
        return self._atlas_cache

    def handle(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not isinstance(req, dict):
            return self._err(None, -32600, "Invalid Request")
        rid = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        if not isinstance(method, str):
            return self._err(rid, -32600, "Invalid Request: missing method")

        if method.startswith("notifications/"):
            return None
        if method == "initialize":
            return self._ok(rid, {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False}},
                "serverInfo": {"name": "isomorph", "version": __version__},
                "instructions": ("Use analyze_problem or search_analogs for cross-domain structural discovery, "
                                 "list_models and simulate_model for deterministic ODE/queue/allocation validation, "
                                 "and get_system_dna for knowledge-base graphs and 3D PCA coordinates."),
            })
        if method == "ping":
            return self._ok(rid, {})
        if method == "tools/list":
            return self._ok(rid, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(rid, params)
        if method == "resources/list":
            return self._ok(rid, {"resources": [{
                "uri": "isomorph://knowledge/summary",
                "name": "ISOMORPH Knowledge Base Summary",
                "description": "Counts of curated systems, domains, and registered simulation model families.",
                "mimeType": "application/json",
            }]})
        if method == "resources/read":
            uri = params.get("uri") if isinstance(params, dict) else None
            if uri != "isomorph://knowledge/summary":
                return self._err(rid, -32002, f"Resource not found: {uri!r}")
            summary = {
                "version": __version__,
                "systems": len(self.systems),
                "domains": len(self.domains.domains),
                "models": [m["id"] for m in describe_models()],
                "concept_coverage": concept_coverage(),
            }
            return self._ok(rid, {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(summary, indent=2)}]})
        if rid is None:
            return None
        return self._err(rid, -32601, f"Method not found: {method}")

    def _call_tool(self, rid: Any, params: Any) -> Dict[str, Any]:
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return self._err(rid, -32602, "Invalid params: 'name' is required")
        name = params["name"]
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return self._err(rid, -32602, "Invalid params: 'arguments' must be an object")
        try:
            payload = self._dispatch_tool(name, args)
            return self._ok(rid, {"content": [{"type": "text", "text": json.dumps(payload, indent=2, sort_keys=True)}], "isError": False})
        except ValueError as e:
            return self._ok(rid, {"content": [{"type": "text", "text": json.dumps({"error": str(e)})}], "isError": True})

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == "analyze_problem":
            stmt = str(args.get("statement") or "").strip()
            if len(stmt) < 5:
                raise ValueError("statement must be a non-empty problem description")
            top_n = max(1, min(15, int(args.get("top_n", 5))))
            res = investigate(
                stmt,
                self.systems,
                self.domains,
                title=str(args.get("title") or ""),
                cross_domain_only=bool(args.get("cross_domain_only", True)),
                top_n=top_n,
                seeds=tuple(range(10)),
                parameters=args.get("parameters"),
            )
            return {
                "query_domain": res["query_domain"],
                "domain_detection": res["domain_detection"],
                "problem": res["problem"].to_dict(),
                "matches": [m.to_dict() for m in res["search"].matches],
                "concepts": [c.to_dict() for c in res["concepts"]],
                "hypotheses": [h.to_dict() for h in res["hypotheses"]],
                "validations": [v.to_dict() for v in res["validations"]],
            }
        if name == "search_analogs":
            stmt = str(args.get("statement") or "").strip()
            if len(stmt) < 5:
                raise ValueError("statement must be a non-empty problem description")
            from intelligence.perception import perceive_text
            from intelligence.structural_model import build_model
            perc = perceive_text(stmt, str(args.get("title") or ""))
            det = self.domains.domain_detection(stmt)
            qd = det["domain"]
            pmodel = build_model(perc.problem, qd)
            eng = AnalogyEngine(self.systems, self.domains)
            rep = eng.search(pmodel, qd, top_n=max(1, min(20, int(args.get("top_n", 5)))),
                             cross_domain_only=bool(args.get("cross_domain_only", True)))
            return {"query_domain": qd, "domain_detection": det, "matches": [m.to_dict() for m in rep.matches]}
        if name == "get_system_dna":
            atlas = self._atlas()
            atlas_by_id = {x["id"]: x for x in atlas["items"]}
            sid = args.get("system_id")
            if sid:
                s = self.by_id.get(str(sid))
                if s is None:
                    raise ValueError(f"system not found: {sid!r}")
                d = s.to_dict()
                d["atlas"] = atlas_by_id.get(s.id)
                return d
            q = str(args.get("query") or "").strip().lower()
            hits = [atlas_by_id[s.id] for s in self.systems if not q or q in (s.id + " " + s.name + " " + s.summary).lower()]
            return {"count": len(hits), "items": hits[:25]}
        if name == "simulate_model":
            ct = str(args.get("concept_type") or "").strip()
            params = args.get("parameters")
            if not ct or not isinstance(params, dict):
                raise ValueError("concept_type and parameters object are required")
            return simulate_whatif(ct, params, seed=int(args.get("seed", 0)), seeds_count=int(args.get("seeds_count", 8)))
        if name == "list_models":
            return {"coverage": concept_coverage(), "models": describe_models()}
        raise ValueError(f"unknown tool: {name!r}")

    @staticmethod
    def _ok(rid: Any, result: Any) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    @staticmethod
    def _err(rid: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _read_message(stream: BinaryIO) -> Optional[Tuple[Dict[str, Any], str]]:
    while True:
        line = stream.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return json.loads(body.decode("utf-8")), "lsp"
        return json.loads(stripped.decode("utf-8")), "jsonl"


def _write_message(stream: BinaryIO, payload: Dict[str, Any], framing: str = "jsonl") -> None:
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stream.write(header + raw)
    else:
        stream.write(raw + b"\n")
    stream.flush()


def run_stdio_server(stdin: Optional[BinaryIO] = None, stdout: Optional[BinaryIO] = None,
                     data_path: Optional[str] = None) -> int:
    """Serve JSON-RPC 2.0 MCP requests over stdio until EOF."""
    in_buf = stdin or sys.stdin.buffer
    out_buf = stdout or sys.stdout.buffer
    dispatcher = McpDispatcher(data_path)
    while True:
        framing = "jsonl"
        try:
            msg_pair = _read_message(in_buf)
            if msg_pair is None:
                return 0
            req, framing = msg_pair
            resp = dispatcher.handle(req)
        except json.JSONDecodeError as e:
            resp = McpDispatcher._err(None, -32700, f"Parse error: {e}")
        except Exception as e:
            resp = McpDispatcher._err(None, -32603, f"Internal error: {type(e).__name__}: {e}")
        if resp is not None:
            _write_message(out_buf, resp, framing=framing)
