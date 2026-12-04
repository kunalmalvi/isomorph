#!/usr/bin/env python3
"""Build the full interactive GitHub Pages web application under docs/demo/.

Usage: python3 scripts/build_demo_page.py [--check]
--check exits 1 if the committed docs/demo files differ from what this script produces now.

Generates deterministic assets for static hosting under a subpath such as /isomorph/:
1. docs/demo/{index.html, styles.css, lib.js, app.js, favicon.svg}: the complete ISOMORPH dark-mode UI.
2. docs/demo/bootstrap.json: deterministic snapshot of 4 worked examples, 111 curated systems, 3D PCA Atlas,
   model registry, and stage outputs for instant zero-latency browsing on page load.
3. docs/demo/isomorph_engine.zip: full pure-Python stdlib backend (intelligence, experiments, knowledge_base,
   core, services, workers, ai_providers, isomorph_app + data) executed in-browser via Pyodide WebAssembly.
4. docs/demo/wasm_bridge.js: browser transport linking app.js seamlessly to bootstrap.json (instant) and
   live Pyodide SQLite + local_api.dispatch (interactive compute, simulation sliders, new discoveries).
"""
import argparse
import io
import json
import math
import os
import sys
import tempfile
import time
import uuid
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

OUT_DIR = os.path.join(ROOT, "docs", "demo")
STATIC_DIR = os.path.join(ROOT, "backend", "isomorph_app", "static")

EXAMPLE_ORDER = [
    "coffee_cooling_demo",
    "water_network_demo",
    "checkout_queue_demo",
]

CAFE_RUSH_SHOWCASE = {
    "title": "Keep a cafe line moving during morning rush",
    "text": (
        "Customers arrive in bursts into a line waiting for baristas. "
        "Long waits cause impatient retries and counter backlog that slow down orders even further. "
        "Adding an express pre-order lane and queue limit prevents morning rush collapse."
    ),
    "example_params": "checkout_queue_demo",
}

HVAC_FEEDBACK_SHOWCASE = {
    "title": "Stop office HVAC cooling from oscillating too hot and cold",
    "text": (
        "A heating plant supplies heat to room air while outside cold disturbs room temperature. "
        "A temperature sensor measures room heat and signals the controller to adjust the boiler. "
        "Closing the feedback loop with fast disturbance sensing holds room temperature near target."
    ),
    "example_params": "office_heating_demo",
}

ZIP_DIRS = [
    ("backend/intelligence", "intelligence"),
    ("backend/experiments", "experiments"),
    ("backend/knowledge_base", "knowledge_base"),
    ("backend/core", "core"),
    ("backend/services", "services"),
    ("backend/workers", "workers"),
    ("backend/ai_providers", "ai_providers"),
    ("backend/isomorph_app", "isomorph_app"),
    ("data/domains", "data/domains"),
    ("data/seed_knowledge", "data/seed_knowledge"),
    ("data/mechanisms", "data/mechanisms"),
    ("data/demo", "data/demo"),
]


def _lf_text(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read().replace(b"\r\n", b"\n")


def build_engine_zip() -> bytes:
    """Build deterministic LF-normalized ZIP of the stdlib Python backend + curated knowledge data."""
    buf = io.BytesIO()
    fixed_dt = (2026, 1, 1, 0, 0, 0)
    entries = []
    for src_rel, dst_rel in ZIP_DIRS:
        src_root = os.path.join(ROOT, src_rel.replace("/", os.sep))
        for dirpath, dirnames, filenames in os.walk(src_root):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", "_data", "static"))
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, src_root).replace(os.sep, "/")
                entries.append((full, f"{dst_rel}/{rel}"))
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for full, arc in sorted(entries, key=lambda x: x[1]):
            raw = open(full, "rb").read()
            if arc.endswith((".py", ".json", ".md", ".txt", ".sha256")):
                raw = raw.replace(b"\r\n", b"\n")
            zi = zipfile.ZipInfo(arc, fixed_dt)
            zi.create_system = 3
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, raw)
    return buf.getvalue()


def _zip_manifest(zip_bytes: bytes) -> dict:
    """Compare archive member paths and uncompressed contents (OS/zlib-stream independent)."""
    if not zip_bytes:
        return {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        return {info.filename: zf.read(info.filename) for info in sorted(zf.infolist(), key=lambda x: x.filename)}


def build_bootstrap() -> bytes:
    """Run deterministic local_api calls to pre-populate the browser UI before Pyodide finishes booting."""
    from isomorph_app.app import App
    from isomorph_app.config import AppConfig
    from isomorph_app.local_api import dispatch
    from knowledge_base.loader import load_examples

    orig_uuid = uuid.uuid4
    counter = [0]

    def det_uuid4():
        counter[0] += 1
        return uuid.UUID(f"00000000-0000-4000-8000-{counter[0]:012x}")

    uuid.uuid4 = det_uuid4
    try:
        with tempfile.TemporaryDirectory() as home:
            app = App(AppConfig(home=home), synchronous=True)
            try:
                specs = {s["id"]: s for s in load_examples()}
                run_ids = []
                import sqlite3
                seed_specs = [
                    {
                        "text": specs[ex_id]["statement"],
                        "title": specs[ex_id]["title"],
                        "parameters": specs[ex_id]["parameters"],
                    }
                    for ex_id in EXAMPLE_ORDER
                ] + [
                    {
                        "text": CAFE_RUSH_SHOWCASE["text"],
                        "title": CAFE_RUSH_SHOWCASE["title"],
                        "parameters": specs[CAFE_RUSH_SHOWCASE["example_params"]]["parameters"],
                    },
                    {
                        "text": HVAC_FEEDBACK_SHOWCASE["text"],
                        "title": HVAC_FEEDBACK_SHOWCASE["title"],
                        "parameters": specs[HVAC_FEEDBACK_SHOWCASE["example_params"]]["parameters"],
                    },
                ]
                for idx, sp in enumerate(seed_specs):
                    r = dispatch(app, "POST", "/discoveries", {
                        "text": sp["text"],
                        "title": sp["title"],
                        "parameters": sp["parameters"],
                    })
                    assert r["status"] == 202, r
                    rid = r["body"]["id"]
                    run = app.require_run(rid)
                    base_t = 1796340000.0 + idx * 10.0
                    run.created_at = base_t
                    run.updated_at = base_t + 1.0
                    for j, st in enumerate(run.stages.values()):
                        st.started_at = base_t + j * 0.05
                        st.finished_at = base_t + j * 0.05 + 0.02
                    app.store.save(run)
                    conn = sqlite3.connect(app.config.db_path)
                    try:
                        conn.execute("UPDATE runs SET created_at=?, updated_at=? WHERE id=?", (base_t, base_t + 1.0, rid))
                        conn.commit()
                    finally:
                        conn.close()
                    run_ids.append(rid)

                routes = {}
                static_paths = [
                    "/health",
                    "/settings",
                    "/fingerprint-schema",
                    "/examples",
                    "/models",
                    "/domains?limit=100&offset=0",
                    "/overview?recent=8",
                    "/overview?recent=12",
                    "/atlas",
                    "/learning",
                    "/learning/versions",
                    "/discoveries?limit=20&offset=0",
                ]
                for rid in run_ids:
                    static_paths.extend([
                        f"/atlas?run_id={rid}",
                        f"/discoveries/{rid}",
                        f"/discoveries/{rid}?outputs=true",
                        f"/discoveries/{rid}/matches?limit=20&offset=0",
                        f"/discoveries/{rid}/annotations",
                        f"/discoveries/{rid}/parameters",
                        f"/discoveries/{rid}/report?format=json",
                        f"/discoveries/{rid}/report?format=md",
                    ])
                for p in static_paths:
                    raw = p.endswith("format=md")
                    res = dispatch(app, "GET", p, raw=raw)
                    assert res["status"] == 200, (p, res)
                    body = res["body"]
                    if p == "/settings" and isinstance(body, dict):
                        body = dict(body, home="~/.isomorph (browser WASM sandbox)")
                    if p == "/learning" and isinstance(body, dict) and isinstance(body.get("active"), dict):
                        body["active"]["created"] = 1796340000
                    if p == "/learning/versions" and isinstance(body, dict):
                        for item in body.get("items") or []:
                            item["created"] = 1796340000
                    routes[p] = body

                ks0 = dispatch(app, "GET", "/knowledge-systems?limit=100&offset=0")["body"]["items"]
                ks1 = dispatch(app, "GET", "/knowledge-systems?limit=100&offset=100")["body"]["items"]
                all_systems = ks0 + ks1
                system_details = {
                    s["id"]: dispatch(app, "GET", f"/knowledge-systems/{s['id']}")["body"]
                    for s in all_systems
                }
            finally:
                app.close()
    finally:
        uuid.uuid4 = orig_uuid

    payload = {
        "routes": routes,
        "run_ids": run_ids,
        "systems": all_systems,
        "system_details": system_details,
    }
    return (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


WASM_BRIDGE_JS = r"""// Browser transport adapter for static GitHub Pages deployment.
// Serves instant pre-computed snapshots from ./bootstrap.json at millisecond zero while booting the real
// pure-Python ISOMORPH engine (local_api + App + SQLite) inside Pyodide WebAssembly in the background.
(function () {
  const bootPromise = fetch("./bootstrap.json").then((r) => {
    if (!r.ok) throw new Error("bootstrap.json HTTP " + r.status);
    return r.json();
  });

  let wasmReady = false;
  let pyodideInst = null;
  let pyBootPromise = null;
  let pyDispatchFn = null;
  let pyLock = Promise.resolve();

  function setStatus(text, tone) {
    const el = document.getElementById("wasm-status");
    if (!el) return;
    el.textContent = text;
    el.className = "pill " + (tone || "mute");
  }

  function pageSlice(items, q) {
    const lim = Math.min(100, Math.max(1, Number(q.get("limit") || 20)));
    const off = Math.max(0, Number(q.get("offset") || 0));
    return { items: items.slice(off, off + lim), total: items.length, limit: lim, offset: off };
  }

  function wrapBody(body, raw) {
    if (raw && body !== null && typeof body !== "string") {
      return { status: 200, body: JSON.stringify(body, null, 2) };
    }
    return { status: 200, body };
  }

  function handleBootstrap(boot, method, pathWithQuery, raw) {
    if (method !== "GET" && method !== "HEAD") return null;
    const u = new URL(pathWithQuery, "https://local.invalid");
    const pathname = u.pathname;
    const q = u.searchParams;
    const outs = q.get("outputs");
    const wantsOutputs = outs === "1" || outs === "true";

    if (pathname.startsWith("/discoveries/") && pathname.split("/").length === 3) {
      if (wantsOutputs && boot.routes[pathname + "?outputs=true"] !== undefined) {
        return wrapBody(boot.routes[pathname + "?outputs=true"], raw);
      }
      if (!wantsOutputs && boot.routes[pathname] !== undefined) {
        return wrapBody(boot.routes[pathname], raw);
      }
    }
    if (boot.routes[pathWithQuery] !== undefined) return wrapBody(boot.routes[pathWithQuery], raw);
    if (boot.routes[pathname] !== undefined) return wrapBody(boot.routes[pathname], raw);

    if (pathname === "/domains") {
      return wrapBody(boot.routes["/domains?limit=100&offset=0"], raw);
    }
    if (pathname === "/discoveries") {
      return wrapBody(boot.routes["/discoveries?limit=20&offset=0"], raw);
    }
    if (pathname === "/knowledge-systems" || pathname === "/mechanisms") {
      const dom = q.get("domain") || "";
      const txt = (q.get("q") || "").toLowerCase();
      const onlyMech = pathname === "/mechanisms";
      const list = boot.systems.filter((s) =>
        (!onlyMech || s.kind === "mechanism") &&
        (!dom || s.domain === dom) &&
        (!txt || (s.name + " " + (s.summary || "")).toLowerCase().includes(txt))
      );
      return wrapBody(pageSlice(list, q), raw);
    }
    if (pathname.startsWith("/knowledge-systems/")) {
      const sid = decodeURIComponent(pathname.slice("/knowledge-systems/".length));
      if (boot.system_details[sid]) return wrapBody(boot.system_details[sid], raw);
    }
    if (pathname === "/overview") {
      const rec = q.get("recent") || "8";
      return wrapBody(boot.routes["/overview?recent=" + rec] || boot.routes["/overview?recent=8"], raw);
    }
    if (pathname === "/atlas") {
      const rid = q.get("run_id");
      const key = rid ? ("/atlas?run_id=" + rid) : "/atlas";
      if (boot.routes[key]) return wrapBody(boot.routes[key], raw);
      return wrapBody(boot.routes["/atlas"], raw);
    }
    if (pathname.endsWith("/matches")) {
      const prefix = pathname + "?limit=20&offset=0";
      if (boot.routes[prefix]) return wrapBody(boot.routes[prefix], raw);
    }
    return null;
  }

  async function ensurePyodide() {
    if (wasmReady && pyodideInst) return pyodideInst;
    if (pyBootPromise) return pyBootPromise;
    pyBootPromise = (async () => {
      setStatus("Booting Python WebAssembly runtime...", "run");
      await new Promise((res, rej) => {
        if (typeof globalThis.loadPyodide === "function") return res();
        const s = document.createElement("script");
        s.src = "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/pyodide.js";
        s.onload = res;
        s.onerror = () => rej(new Error("Could not load Pyodide WebAssembly CDN"));
        document.head.appendChild(s);
      });
      const py = await globalThis.loadPyodide();
      await py.loadPackage("sqlite3");
      const zipResp = await fetch("./isomorph_engine.zip");
      if (!zipResp.ok) throw new Error("Failed to fetch isomorph_engine.zip");
      const zipBuf = new Uint8Array(await zipResp.arrayBuffer());
      py.FS.writeFile("/engine.zip", zipBuf);

      const boot = await bootPromise;
      const seedRuns = (boot.run_ids || []).map((rid) => boot.routes["/discoveries/" + rid + "?outputs=true"]).filter(Boolean);
      py.globals.set("_SEED_RUNS_JSON", JSON.stringify(seedRuns));
      await py.runPythonAsync(`
import json, os, sys, zipfile
os.makedirs('/isomorph', exist_ok=True)
with zipfile.ZipFile('/engine.zip') as zf:
    zf.extractall('/isomorph')
if '/isomorph' not in sys.path:
    sys.path.insert(0, '/isomorph')
os.environ['ISOMORPH_DATA_DIR'] = '/isomorph/data'
from isomorph_app.app import App
from isomorph_app.config import AppConfig
from isomorph_app.local_api import dispatch as _dispatch
from services.run_store import RunRecord

_APP = App(AppConfig(home='/isomorph_home'), synchronous=True)
for _rd in json.loads(_SEED_RUNS_JSON):
    _APP.store.save(RunRecord.from_dict(_rd))

def _wasm_dispatch(method, path, body_json, upload_name, upload_bytes, raw):
    body = json.loads(body_json) if body_json else None
    up = bytes(upload_bytes) if upload_bytes is not None else None
    if method == 'UPLOAD':
        method = 'POST'
    res = _dispatch(_APP, method, path, body=body, upload_bytes=up, upload_name=upload_name or '', raw=bool(raw))
    return json.dumps(res)
`);
      pyDispatchFn = py.globals.get("_wasm_dispatch");
      pyodideInst = py;
      wasmReady = true;
      setStatus("Live Pyodide WASM Engine Ready (in-browser Python)", "ok");
      return py;
    })().catch((err) => {
      pyBootPromise = null;
      setStatus("Snapshot Mode (WASM load error: " + (err.message || err) + ")", "warn");
      throw err;
    });
    return pyBootPromise;
  }

  window.__ISOMORPH_WASM_READY = () => wasmReady;
  window.__ISOMORPH_TRANSPORT = async function (method, path, body, raw) {
    const m = String(method || "GET").toUpperCase();
    // Instant zero-latency reads from bootstrap snapshot until WASM engine is hydrated
    if (!wasmReady && (m === "GET" || m === "HEAD")) {
      const boot = await bootPromise;
      const hit = handleBootstrap(boot, m, path, raw);
      if (hit) return hit;
    }
    const runTask = async () => {
      const py = await ensurePyodide();
      let bodyJson = "";
      let uploadName = "";
      let uploadBytes = null;
      if (m === "UPLOAD" && body && body.bytes) {
        uploadName = body.name || "upload.txt";
        uploadBytes = py.toPy(body.bytes);
      } else if (body !== undefined && body !== null) {
        bodyJson = JSON.stringify(body);
      }
      try {
        const outJson = pyDispatchFn(m, String(path), bodyJson, uploadName, uploadBytes, Boolean(raw));
        return JSON.parse(outJson);
      } finally {
        if (uploadBytes && typeof uploadBytes.destroy === "function") uploadBytes.destroy();
      }
    };
    const resPromise = pyLock.then(runTask, runTask);
    pyLock = resPromise.catch(() => {});
    return resPromise;
  };

  window.addEventListener("DOMContentLoaded", () => {
    const foot = document.querySelector("footer.foot p");
    if (foot) {
      const sep = document.createTextNode(" ");
      const badge = document.createElement("span");
      badge.id = "wasm-status";
      badge.className = "pill mute";
      badge.textContent = "Instant Snapshot · Booting Live Python WASM...";
      foot.append(sep, badge);
    }
    // Start booting real WASM runtime immediately after first UI paint
    setTimeout(() => { ensurePyodide().catch(() => {}); }, 250);
  });
})();
"""


def render_demo_index() -> bytes:
    html = _lf_text(os.path.join(STATIC_DIR, "index.html")).decode("utf-8")
    html = html.replace('href="/favicon.svg"', 'href="./favicon.svg"')
    html = html.replace('href="/styles.css"', 'href="./styles.css"')
    html = html.replace('<script type="module" src="/app.js"></script>',
                        '<script src="./wasm_bridge.js"></script>\n<script type="module" src="./app.js"></script>')
    return html.encode("utf-8")


def build_all_files() -> dict:
    files = {
        "index.html": render_demo_index(),
        "styles.css": _lf_text(os.path.join(STATIC_DIR, "styles.css")),
        "lib.js": _lf_text(os.path.join(STATIC_DIR, "lib.js")),
        "app.js": _lf_text(os.path.join(STATIC_DIR, "app.js")),
        "favicon.svg": _lf_text(os.path.join(STATIC_DIR, "favicon.svg")),
        "wasm_bridge.js": WASM_BRIDGE_JS.replace("\r\n", "\n").encode("utf-8"),
        "bootstrap.json": build_bootstrap(),
        "isomorph_engine.zip": build_engine_zip(),
    }
    return files


def _json_close(a, b) -> bool:
    """Compare JSON structures across platforms allowing 1e-9 float precision (MSVC vs glibc libm)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_json_close(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_close(x, y) for x, y in zip(a, b))
    return a == b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    expected = build_all_files()

    if a.check:
        mismatches = []
        for name, content in expected.items():
            path = os.path.join(OUT_DIR, name)
            if not os.path.exists(path):
                mismatches.append(f"missing:{name}")
                continue
            cur = open(path, "rb").read()
            if name == "isomorph_engine.zip":
                if _zip_manifest(cur) != _zip_manifest(content):
                    mismatches.append(name)
            elif name == "bootstrap.json":
                try:
                    if not _json_close(json.loads(cur.decode("utf-8")), json.loads(content.decode("utf-8"))):
                        mismatches.append(name)
                except ValueError:
                    mismatches.append(name)
            else:
                if cur.replace(b"\r\n", b"\n") != content.replace(b"\r\n", b"\n"):
                    mismatches.append(name)
        if mismatches:
            print(f"docs/demo artifacts out of date ({', '.join(mismatches)}); run python scripts/build_demo_page.py")
            return 1
        print("docs/demo artifacts are up to date")
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    for name, content in expected.items():
        path = os.path.join(OUT_DIR, name)
        with open(path, "wb") as f:
            f.write(content)
    summary = ", ".join(f"{k}={len(v)}" for k, v in sorted(expected.items()))
    print(f"wrote docs/demo: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
