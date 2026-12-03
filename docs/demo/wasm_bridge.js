// Browser transport adapter for static GitHub Pages deployment.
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

  function handleBootstrap(boot, method, pathWithQuery) {
    if (method !== "GET" && method !== "HEAD") return null;
    const u = new URL(pathWithQuery, "https://local.invalid");
    const pathname = u.pathname;
    const q = u.searchParams;

    if (boot.routes[pathWithQuery] !== undefined) return { status: 200, body: boot.routes[pathWithQuery] };
    if (boot.routes[pathname] !== undefined) return { status: 200, body: boot.routes[pathname] };

    if (pathname === "/discoveries") {
      return { status: 200, body: boot.routes["/discoveries?limit=20&offset=0"] };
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
      return { status: 200, body: pageSlice(list, q) };
    }
    if (pathname.startsWith("/knowledge-systems/")) {
      const sid = decodeURIComponent(pathname.slice("/knowledge-systems/".length));
      if (boot.system_details[sid]) return { status: 200, body: boot.system_details[sid] };
    }
    if (pathname === "/overview") {
      const rec = q.get("recent") || "8";
      return { status: 200, body: boot.routes["/overview?recent=" + rec] || boot.routes["/overview?recent=8"] };
    }
    if (pathname === "/atlas") {
      const rid = q.get("run_id");
      const key = rid ? ("/atlas?run_id=" + rid) : "/atlas";
      if (boot.routes[key]) return { status: 200, body: boot.routes[key] };
      return { status: 200, body: boot.routes["/atlas"] };
    }
    if (pathname.endsWith("/matches")) {
      const prefix = pathname + "?limit=20&offset=0";
      if (boot.routes[prefix]) return { status: 200, body: boot.routes[prefix] };
    }
    if (pathname.startsWith("/discoveries/") && u.search.includes("outputs=false")) {
      return { status: 200, body: boot.routes[pathname] };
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

  window.__ISOMORPH_TRANSPORT = async function (method, path, body, raw) {
    const m = String(method || "GET").toUpperCase();
    // Instant zero-latency reads from bootstrap snapshot until WASM engine is hydrated
    if (!wasmReady && (m === "GET" || m === "HEAD")) {
      const boot = await bootPromise;
      const hit = handleBootstrap(boot, m, path);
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
