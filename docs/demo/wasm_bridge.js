// Browser transport adapter for static GitHub Pages deployment.
// Serves instant pre-computed snapshots from ./bootstrap.json at millisecond zero while booting the real
// pure-Python ISOMORPH engine (local_api + App + SQLite) inside Pyodide WebAssembly in the background,
// and persists user runs, parameter edits, notes, deletions, and learning evidence in localStorage.
(function () {
  const STORAGE_KEY = "isomorph_wasm_v1";
  const bootPromise = fetch("./bootstrap.json").then((r) => {
    if (!r.ok) throw new Error("bootstrap.json HTTP " + r.status);
    return r.json();
  });

  let wasmReady = false;
  let pyodideInst = null;
  let pyBootPromise = null;
  let pyDispatchFn = null;
  let pyExportFn = null;
  let pyResetFn = null;
  let pyLock = Promise.resolve();

  function loadSavedWorkspace() {
    try {
      const raw = globalThis.localStorage ? globalThis.localStorage.getItem(STORAGE_KEY) : null;
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function saveSavedWorkspace(jsonText) {
    try {
      if (!globalThis.localStorage) return false;
      globalThis.localStorage.setItem(STORAGE_KEY, jsonText);
      return true;
    } catch (_) {
      return false;
    }
  }

  function clearSavedWorkspace() {
    try {
      if (globalThis.localStorage) globalThis.localStorage.removeItem(STORAGE_KEY);
      return true;
    } catch (_) {
      return false;
    }
  }

  function summarizeRun(r) {
    return {
      id: r.id,
      status: r.status,
      title: (r.input && r.input.title) || "",
      created_at: r.created_at,
      updated_at: r.updated_at,
    };
  }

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

    const saved = loadSavedWorkspace();
    const deletedSet = new Set((saved && saved.deletedIds) || []);
    const savedRuns = (saved && Array.isArray(saved.runs)) ? saved.runs : [];
    const savedMap = new Map(savedRuns.map((r) => [r.id, r]));

    if (pathname.startsWith("/discoveries/") && pathname.split("/").length === 3) {
      const rid = decodeURIComponent(pathname.slice("/discoveries/".length));
      if (deletedSet.has(rid)) return null;
      if (savedMap.has(rid)) {
        const rec = savedMap.get(rid);
        if (wantsOutputs) return wrapBody(rec, raw);
        const sum = saved && saved.savedSummaries && saved.savedSummaries[rid];
        return wrapBody(sum || summarizeRun(rec), raw);
      }
      if (wantsOutputs && boot.routes[pathname + "?outputs=true"] !== undefined) {
        return wrapBody(boot.routes[pathname + "?outputs=true"], raw);
      }
      if (!wantsOutputs && boot.routes[pathname] !== undefined) {
        return wrapBody(boot.routes[pathname], raw);
      }
    }
    if ((savedRuns.length || deletedSet.size) && pathname === "/discoveries") {
      const base = boot.routes["/discoveries?limit=100&offset=0"] || boot.routes["/discoveries?limit=20&offset=0"] || { items: [] };
      const stFilter = q.get("status") || "";
      const keptSeed = (base.items || []).filter((item) => !deletedSet.has(item.id) && !savedMap.has(item.id));
      let combined = keptSeed.concat(savedRuns.map(summarizeRun));
      if (stFilter) combined = combined.filter((item) => item.status === stFilter);
      combined.sort((a, b) => (Number(b.created_at || 0) - Number(a.created_at || 0)) || String(a.id).localeCompare(String(b.id)));
      return wrapBody(pageSlice(combined, q), raw);
    }
    if (saved && saved.overviewSnapshot && (savedRuns.length || deletedSet.size) && pathname === "/overview") {
      const recN = Math.min(100, Math.max(1, Number(q.get("recent") || 8)));
      const snap = Object.assign({}, saved.overviewSnapshot, {
        recent: (saved.overviewSnapshot.recent || []).slice(0, recN),
      });
      return wrapBody(snap, raw);
    }
    if (!savedRuns.length && !deletedSet.size && boot.routes[pathWithQuery] !== undefined) {
      return wrapBody(boot.routes[pathWithQuery], raw);
    }
    if (!savedRuns.length && !deletedSet.size && boot.routes[pathname] !== undefined) {
      return wrapBody(boot.routes[pathname], raw);
    }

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
      if (boot.routes[key] && (!rid || (!savedMap.has(rid) && !deletedSet.has(rid)))) return wrapBody(boot.routes[key], raw);
      if (rid && savedMap.has(rid)) return null;
      if (!savedRuns.length && !deletedSet.size && boot.routes["/atlas"]) return wrapBody(boot.routes["/atlas"], raw);
    }
    if (pathname.endsWith("/matches")) {
      const prefix = pathname + "?limit=20&offset=0";
      if (boot.routes[prefix] && !deletedSet.size && !savedRuns.length) return wrapBody(boot.routes[prefix], raw);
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
      const savedObj = loadSavedWorkspace();
      py.globals.set("_SEED_RUNS_JSON", JSON.stringify(seedRuns));
      py.globals.set("_SAVED_STATE_JSON", savedObj ? JSON.stringify(savedObj) : "{}");
      await py.runPythonAsync(`
import json, os, shutil, sys, zipfile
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

_CFG = AppConfig(home='/isomorph_home')
_SAVED = {}
try:
    _SAVED = json.loads(_SAVED_STATE_JSON) or {}
except Exception:
    _SAVED = {}

_LEARNING_FILES = _SAVED.get('learningFiles') or {}
if isinstance(_LEARNING_FILES, dict) and _LEARNING_FILES:
    os.makedirs(_CFG.learning_dir, exist_ok=True)
    for _fn, _txt in _LEARNING_FILES.items():
        if isinstance(_fn, str) and '/' not in _fn and '\\\\' not in _fn and isinstance(_txt, str):
            with open(os.path.join(_CFG.learning_dir, _fn), 'w', encoding='utf-8') as _lf:
                _lf.write(_txt)

_APP = App(_CFG, synchronous=True)
_SEED_LIST = json.loads(_SEED_RUNS_JSON)
_SEED_IDS = set()
_SEED_SIGNATURES = {}
_DELETED_IDS = set(_SAVED.get('deletedIds') or [])
_SAVED_RUNS = {r['id']: r for r in (_SAVED.get('runs') or []) if isinstance(r, dict) and r.get('id')}

for _rd in _SEED_LIST:
    _rec = RunRecord.from_dict(_rd)
    _SEED_IDS.add(_rec.id)
    _SEED_SIGNATURES[_rec.id] = json.dumps(_rec.to_dict(), sort_keys=True)
    if _rec.id not in _DELETED_IDS and _rec.id not in _SAVED_RUNS:
        _APP.store.save(_rec)

for _rid, _rd in _SAVED_RUNS.items():
    if _rid not in _DELETED_IDS:
        _APP.store.save(RunRecord.from_dict(_rd))

_SAVED_ANNS = _SAVED.get('annotations') or {}
if isinstance(_SAVED_ANNS, dict):
    for _rid, _hmap in _SAVED_ANNS.items():
        if isinstance(_hmap, dict) and _rid not in _DELETED_IDS:
            _APP.annotations._write(_rid, _hmap)

def _wasm_dispatch(method, path, body_json, upload_name, upload_bytes, raw):
    body = json.loads(body_json) if body_json else None
    up = bytes(upload_bytes) if upload_bytes is not None else None
    if method == 'UPLOAD':
        method = 'POST'
    res = _dispatch(_APP, method, path, body=body, upload_bytes=up, upload_name=upload_name or '', raw=bool(raw))
    return json.dumps(res)

def _wasm_export_state():
    current_ids = set(_APP.store.all_ids())
    deleted_ids = sorted(rid for rid in _SEED_IDS if rid not in current_ids)
    runs = []
    annotations = {}
    for rid in _APP.store.all_ids():
        rec = _APP.store.get(rid)
        if rec is None:
            continue
        rd = rec.to_dict()
        sig = json.dumps(rd, sort_keys=True)
        if rid not in _SEED_IDS or sig != _SEED_SIGNATURES.get(rid):
            runs.append(rd)
        ann = _APP.annotations.list(rid)
        if ann:
            annotations[rid] = ann
    learning_files = {}
    ldir = _APP.config.learning_dir
    if os.path.isdir(ldir):
        for fn in sorted(os.listdir(ldir)):
            fp = os.path.join(ldir, fn)
            if os.path.isfile(fp):
                with open(fp, 'r', encoding='utf-8') as f:
                    learning_files[fn] = f.read()
    saved_summaries = {}
    for rd in runs:
        rid = rd['id']
        s_res = _dispatch(_APP, 'GET', '/discoveries/' + str(rid), raw=False)
        if s_res.get('status') == 200:
            saved_summaries[rid] = s_res['body']
    ov_res = _dispatch(_APP, 'GET', '/overview?recent=20', raw=False)
    ov_body = ov_res.get('body') if ov_res.get('status') == 200 else None
    return json.dumps({
        'version': 1,
        'runs': runs,
        'deletedIds': deleted_ids,
        'annotations': annotations,
        'learningFiles': learning_files,
        'savedSummaries': saved_summaries,
        'overviewSnapshot': ov_body,
    })

def _wasm_reset_state():
    global _APP
    for rid in list(_APP.store.all_ids()):
        _APP.store.delete(rid)
    try:
        _APP.close()
    except Exception:
        pass
    if os.path.isdir(_CFG.learning_dir):
        shutil.rmtree(_CFG.learning_dir, ignore_errors=True)
    _APP = App(_CFG, synchronous=True)
    for _rd in _SEED_LIST:
        _APP.store.save(RunRecord.from_dict(_rd))
    return json.dumps({'ok': True, 'seed_runs': len(_SEED_LIST)})
`);
      pyDispatchFn = py.globals.get("_wasm_dispatch");
      pyExportFn = py.globals.get("_wasm_export_state");
      pyResetFn = py.globals.get("_wasm_reset_state");
      pyodideInst = py;
      wasmReady = true;
      const restoredCount = savedObj && Array.isArray(savedObj.runs) ? savedObj.runs.length : 0;
      setStatus(
        restoredCount > 0
          ? ("Live Pyodide WASM Ready (restored " + restoredCount + " saved investigation" + (restoredCount === 1 ? "" : "s") + ")")
          : "Live Pyodide WASM Engine Ready (in-browser Python)",
        "ok"
      );
      return py;
    })().catch((err) => {
      pyBootPromise = null;
      setStatus("Snapshot Mode (WASM load error: " + (err.message || err) + ")", "warn");
      throw err;
    });
    return pyBootPromise;
  }

  window.__ISOMORPH_WASM_READY = () => wasmReady;
  window.__ISOMORPH_WASM_STATS = function () {
    let raw = "";
    let supported = false;
    try {
      supported = Boolean(globalThis.localStorage);
      raw = supported ? (globalThis.localStorage.getItem(STORAGE_KEY) || "") : "";
    } catch (_) {}
    const saved = loadSavedWorkspace();
    const runs = saved && Array.isArray(saved.runs) ? saved.runs.length : 0;
    const deleted = saved && Array.isArray(saved.deletedIds) ? saved.deletedIds.length : 0;
    const annRuns = saved && saved.annotations ? Object.keys(saved.annotations).length : 0;
    const learnFiles = saved && saved.learningFiles ? Object.keys(saved.learningFiles).length : 0;
    return {
      storageSupported: supported,
      storageBytes: raw.length,
      savedRuns: runs,
      deletedSeedRuns: deleted,
      persistedAnnotations: annRuns,
      learningFiles: learnFiles,
      wasmReady: wasmReady,
    };
  };
  window.__ISOMORPH_RESET_WORKSPACE = async function () {
    clearSavedWorkspace();
    let wasmReset = false;
    if (wasmReady && pyResetFn) {
      const runReset = async () => {
        const res = JSON.parse(pyResetFn());
        wasmReset = Boolean(res && res.ok);
        return res;
      };
      const p = pyLock.then(runReset, runReset);
      pyLock = p.catch(() => {});
      await p;
      setStatus("Live Pyodide WASM Ready (browser workspace reset to defaults)", "ok");
    }
    return { ok: true, wasmReset };
  };

  window.__ISOMORPH_TRANSPORT = async function (method, path, body, raw) {
    const m = String(method || "GET").toUpperCase();
    // Instant zero-latency reads from bootstrap snapshot + localStorage overlay until WASM hydrates
    if (!wasmReady && (m === "GET" || m === "HEAD")) {
      const boot = await bootPromise;
      const hit = handleBootstrap(boot, m, path, raw);
      if (hit) return hit;
    }
    const isMutation = m === "POST" || m === "PUT" || m === "PATCH" || m === "DELETE" || m === "UPLOAD";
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
        const res = JSON.parse(outJson);
        if (isMutation && res && res.status < 400 && pyExportFn) {
          saveSavedWorkspace(pyExportFn());
        }
        return res;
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
      const saved = loadSavedWorkspace();
      const savedN = saved && Array.isArray(saved.runs) ? saved.runs.length : 0;
      badge.textContent = savedN > 0
        ? ("Instant Snapshot (" + savedN + " saved) · Booting Live Python WASM...")
        : "Instant Snapshot · Booting Live Python WASM...";
      foot.append(sep, badge);
    }
    // Start booting real WASM runtime immediately after first UI paint
    setTimeout(() => { ensurePyodide().catch(() => {}); }, 250);
  });
})();
