"""Platform tests for the stdio MCP server (dispatcher and live subprocess stdio framing)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

from isomorph_app.mcp_server import McpDispatcher, PROTOCOL_VERSION  # noqa: E402
from knowledge_base.loader import load_examples  # noqa: E402


def test_mcp_dispatcher_tools_and_resources():
    d = McpDispatcher()
    init = d.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["protocolVersion"] == PROTOCOL_VERSION
    assert d.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    tools = d.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"analyze_problem", "search_analogs", "get_system_dna", "simulate_model", "list_models"} <= names

    # list_models covers all 7 families
    m_res = d.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                      "params": {"name": "list_models", "arguments": {}}})
    assert not m_res["result"]["isError"]
    m_data = json.loads(m_res["result"]["content"][0]["text"])
    assert {m["id"] for m in m_data["models"]} == {
        "strip_rolling", "flow_network", "buffer_store", "feedback_control",
        "newton_cooling", "queue_service", "resource_allocation",
    }

    # simulate_model runs real queue_service simulation
    q_ex = next(e for e in load_examples() if e["id"] == "checkout_queue_demo")
    s_res = d.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                      "params": {"name": "simulate_model", "arguments": {
                          "concept_type": "add_overload_protection",
                          "parameters": q_ex["parameters"],
                          "seed": 1,
                          "seeds_count": 3,
                      }}})
    assert not s_res["result"]["isError"]
    s_data = json.loads(s_res["result"]["content"][0]["text"])
    assert s_data["status"] == "ok" and s_data["outcome"] == "supported" and s_data["trajectory"]

    # get_system_dna includes 3d atlas coordinates
    g_res = d.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                      "params": {"name": "get_system_dna", "arguments": {"query": "governor"}}})
    assert not g_res["result"]["isError"]
    g_data = json.loads(g_res["result"]["content"][0]["text"])
    assert g_data["count"] >= 1 and len(g_data["items"][0]["coords"]) == 3

    # resource read
    r_res = d.handle({"jsonrpc": "2.0", "id": 6, "method": "resources/read",
                      "params": {"uri": "isomorph://knowledge/summary"}})
    summary = json.loads(r_res["result"]["contents"][0]["text"])
    assert summary["systems"] >= 111 and summary["domains"] >= 12


def test_cli_mcp_subprocess_jsonl_and_lsp_framing():
    reqs = (
        json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                      "params": {"name": "search_analogs", "arguments": {
                          "statement": "The pump pushes fluid into a tank, while downstream demand varies."
                      }}}) + "\n"
    ).encode("utf-8")

    proc = subprocess.run(
        [sys.executable, "-u", str(ROOT / "isomorph"), "mcp"],
        input=reqs,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    lines = [json.loads(line) for line in proc.stdout.decode("utf-8").strip().splitlines() if line.strip()]
    assert len(lines) == 2
    assert lines[0]["id"] == 10 and lines[0]["result"] == {}
    matches_payload = json.loads(lines[1]["result"]["content"][0]["text"])
    assert len(matches_payload["matches"]) >= 1
