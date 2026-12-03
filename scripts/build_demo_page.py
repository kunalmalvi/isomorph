#!/usr/bin/env python3
"""Build docs/demo/index.html and docs/demo/isomorph_engine.zip for the live GitHub Pages app.

Usage: python3 scripts/build_demo_page.py [--check]
--check exits 1 if the committed demo files differ from what this script produces now.

Generates deterministic artifacts:
1. docs/demo/isomorph_engine.zip: pure-Python ISOMORPH core engine + curated knowledge base (111 systems,
   7 model families, PCA Atlas), normalized with LF newlines and fixed timestamps for byte reproducibility.
2. docs/demo/index.html: pre-rendered results, SVG trajectories, 3D Structural DNA Atlas for all 6 worked
   examples, plus an interactive Pyodide WebAssembly engine runner that executes arbitrary user problem
   descriptions directly in the browser tab.
"""
import argparse
import html
import io
import json
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
OUT_HTML = os.path.join(ROOT, "docs", "demo", "index.html")
OUT_ZIP = os.path.join(ROOT, "docs", "demo", "isomorph_engine.zip")
EXAMPLE_ORDER = [
    "checkout_queue_demo",
    "coffee_cooling_demo",
    "office_heating_demo",
    "milk_buffer_demo",
    "water_network_demo",
    "roller_strip_demo",
]

ZIP_DIRS = [
    ("backend/intelligence", "intelligence"),
    ("backend/experiments", "experiments"),
    ("backend/knowledge_base", "knowledge_base"),
    ("data/domains", "data/domains"),
    ("data/seed_knowledge", "data/seed_knowledge"),
    ("data/mechanisms", "data/mechanisms"),
    ("data/demo", "data/demo"),
]
ZIP_FILES = [
    ("backend/isomorph_app/atlas.py", "isomorph_app/atlas.py"),
]

CSS = """
:root{--bg:#0c0f14;--surface:#12161d;--surface2:#181d26;--sunken:#0a0c10;--line:#262d39;--strong:#3a4352;--text:#ebe7de;--muted:#9ba4b3;--paper:#efe9da;--ink:#0c0f14;--ok:#6fd39a;--bad:#ff8a80;--warn:#f2c46d;--info:#9cc0ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:74rem;margin:0 auto;padding:28px 18px 64px}
a{color:var(--info)}
h1,h2,h3{line-height:1.2;margin-top:0}
code,pre{font-family:ui-monospace,"Cascadia Mono",Menlo,Consolas,monospace;background:var(--sunken);border:1px solid var(--line);border-radius:6px;padding:1px 5px;font-size:.9em}
.eyebrow{text-transform:uppercase;letter-spacing:.08em;font-size:12px;color:var(--muted);margin:0 0 6px}
.sub{color:var(--muted);max-width:62ch}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:18px;margin:16px 0}
.card.hero{border-color:var(--strong)}
.note{border-left:4px solid var(--warn);background:rgba(242,196,109,.08);padding:10px 14px;border-radius:8px;margin:12px 0}
.tag{display:inline-block;border:1px solid var(--strong);border-radius:999px;padding:1px 8px;font-size:12px;margin-right:4px;color:var(--text)}
.tag.supported{border-color:var(--ok);color:var(--ok)}.tag.refuted{border-color:var(--bad);color:var(--bad)}.tag.inconclusive{border-color:var(--warn);color:var(--warn)}
.tag.strong{border-color:var(--ok);color:var(--ok)}.tag.moderate{border-color:var(--warn);color:var(--warn)}.tag.weak{color:var(--muted)}
.grid2{display:grid;grid-template-columns:1.2fr 1fr;gap:16px;align-items:start}
table{border-collapse:collapse;width:100%;margin:8px 0}
th,td{border:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top;font-size:14px}
th{color:var(--muted);font-weight:600;background:var(--surface2)}
textarea,input{width:100%;background:var(--sunken);color:var(--text);border:1px solid var(--strong);border-radius:8px;padding:10px;font:inherit}
button{background:var(--paper);color:var(--ink);border:0;border-radius:8px;padding:9px 16px;font:inherit;font-weight:600;cursor:pointer}
button.sec{background:var(--surface2);color:var(--text);border:1px solid var(--strong)}
button:disabled{opacity:.5;cursor:not-allowed}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
svg.chart{width:100%;max-width:560px;height:auto;background:var(--sunken);border:1px solid var(--line);border-radius:8px;display:block;margin:8px 0}
svg.atlas{width:100%;height:auto;background:var(--sunken);border:1px solid var(--line);border-radius:10px;display:block;cursor:grab;user-select:none}
.pillnav{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0}
.pillnav a{padding:4px 10px;border:1px solid var(--line);border-radius:999px;text-decoration:none;color:var(--text);font-size:13px;background:var(--surface2)}
.pillnav a:hover{border-color:var(--paper)}
details{margin:6px 0}
@media(max-width:860px){.grid2{grid-template-columns:1fr}}
"""


def e(x):
    return html.escape(str(x), quote=True)


def build_engine_zip() -> bytes:
    """Build deterministic LF-normalized ZIP of the stdlib Python engine + knowledge base."""
    buf = io.BytesIO()
    fixed_dt = (2026, 1, 1, 0, 0, 0)
    entries = []
    for src_rel, dst_rel in ZIP_DIRS:
        src_root = os.path.join(ROOT, src_rel.replace("/", os.sep))
        for dirpath, dirnames, filenames in os.walk(src_root):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", "_data"))
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, src_root).replace(os.sep, "/")
                entries.append((full, f"{dst_rel}/{rel}"))
    for src_rel, dst_rel in ZIP_FILES:
        entries.append((os.path.join(ROOT, src_rel.replace("/", os.sep)), dst_rel))
    # Tiny isomorph_app package init for atlas import
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zi_init = zipfile.ZipInfo("isomorph_app/__init__.py", fixed_dt)
        zi_init.create_system = 3
        zi_init.external_attr = 0o644 << 16
        zf.writestr(zi_init, b'__version__ = "0.16.0"\n')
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


def analyze_all():
    from intelligence.domain_engine import DomainRegistry
    from isomorph_app.app import App
    from isomorph_app.atlas import build_atlas
    from isomorph_app.config import AppConfig
    from knowledge_base.loader import load_domains, load_examples, load_systems

    specs = {s["id"]: s for s in load_examples()}
    out = []
    with tempfile.TemporaryDirectory() as home:
        app = App(AppConfig(home=home), synchronous=True)
        try:
            for ex_id in EXAMPLE_ORDER:
                spec = specs[ex_id]
                run = app.analyze(spec["statement"], spec["title"], None, spec["parameters"])
                if run["status"] != "done":
                    raise SystemExit(f"{ex_id}: analysis {run['status']}: {run.get('error')}")
                out.append((spec, app.report(run["id"], "json")))
        finally:
            app.close()
    systems = load_systems()
    atlas = build_atlas(systems, DomainRegistry(load_domains(), systems), None)
    return out, atlas


def num(x):
    return f"{x:.4g}"


def render_svg_trajectory(traj):
    if not traj or not traj.get("x"):
        return ""
    w, h = 560, 180
    pl, pr, pt, pb = 50, 16, 18, 28
    pw, ph = w - pl - pr, h - pt - pb
    xs = [float(v) for v in traj["x"]]
    yb = [float(v) for v in traj["baseline"]]
    yp = [float(v) for v in traj["proposed"]]
    ref = traj.get("reference")
    all_y = yb + yp + ([float(ref["value"])] if ref and ref.get("value") is not None else [])
    ymin, ymax = min(all_y), max(all_y)
    if abs(ymax - ymin) < 1e-9:
        ymin, ymax = ymin - 1.0, ymax + 1.0
    span = ymax - ymin
    ymin -= 0.08 * span
    ymax += 0.08 * span
    xmin, xmax = min(xs), max(xs)
    xspan = 1.0 if abs(xmax - xmin) < 1e-9 else (xmax - xmin)
    sx = lambda v: pl + ((v - xmin) / xspan) * pw
    sy = lambda v: pt + ph - ((v - ymin) / (ymax - ymin)) * ph
    pb_pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, yb))
    pp_pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, yp))
    ref_line = ""
    if ref and ref.get("value") is not None:
        ry = sy(float(ref["value"]))
        ref_line = (f'<line x1="{pl}" x2="{w-pr}" y1="{ry:.1f}" y2="{ry:.1f}" stroke="#f2c46d" '
                    f'stroke-dasharray="3 3" stroke-width="1.3"/><text x="{pl+4}" y="{max(pt+10, ry-4):.1f}" '
                    f'fill="#9ba4b3" font-size="10">{e(ref.get("label", "Reference"))}</text>')
    return (
        f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{e(traj.get("title", "Trajectory"))}">'
        f'<line x1="{pl}" x2="{w-pr}" y1="{pt+ph}" y2="{pt+ph}" stroke="#262d39"/>'
        f'<line x1="{pl}" x2="{pl}" y1="{pt}" y2="{pt+ph}" stroke="#262d39"/>'
        f'{ref_line}'
        f'<polyline fill="none" stroke="#ff8a80" stroke-width="2" stroke-dasharray="5 3" points="{pb_pts}"/>'
        f'<polyline fill="none" stroke="#6fd39a" stroke-width="2.5" points="{pp_pts}"/>'
        f'<text x="{pl}" y="{h-8}" fill="#9ba4b3" font-size="10">{e(traj.get("x_label", "Time"))}: {num(xmin)}..{num(xmax)}</text>'
        f'<text x="{w-pr}" y="{h-8}" text-anchor="end" fill="#6fd39a" font-size="10">Baseline (red dashed) vs Proposed (green solid)</text>'
        f'</svg>'
    )


def render_example(spec, rep):
    L = [f'<section class="card" id="{e(spec["id"])}">',
         f'<p class="eyebrow">Worked example: <code>{e(spec["id"])}</code></p>',
         f'<h2>{e(spec["title"])}</h2>']
    if spec.get("illustrative"):
        L.append('<p class="note"><b>Illustrative inputs:</b> values were chosen so the example runs cleanly; replace them with real measurements before making decisions.</p>')
    L.append(f'<p><b>Problem:</b> {e(rep["problem"]["statement"])}</p>')
    det = rep.get("domain_detection") or {}
    conf = f'{det["confidence"]:.2f}' if isinstance(det.get("confidence"), (int, float)) else "n/a"
    low = " (low confidence)" if det.get("low_confidence") else ""
    L.append(f'<p>Detected domain: <b>{e(rep.get("query_domain") or "unknown")}</b>, confidence {conf}{low} <span class="tag">computation</span></p>')
    L.append('<h3>Top cross-domain analogs</h3><table><tr><th>System</th><th>Domain</th><th>Score</th><th>Strength</th><th>Evidence summary</th></tr>')
    for m in rep["matches"][:3]:
        L.append(f'<tr><td>{e(m["system_name"])}</td><td>{e(m["domain"])}</td><td>{m["score"]:.1f}</td>'
                 f'<td><span class="tag {e(m["strength"])}">{e(m["strength"])}</span></td>'
                 f'<td>{e(m.get("strength_reason", ""))}</td></tr>')
    L.append('</table><h3>Hypotheses and computed simulation evidence</h3><table><tr><th>Hypothesis</th><th>Provenance</th><th>Status</th><th>Computed result &amp; curve</th></tr>')
    for h in rep["hypotheses"]:
        v = h.get("validation") or {}
        ev = v.get("evidence") or {}
        if ev.get("model"):
            arms = ev["model"].get("arms") or ["baseline", "proposed"]
            traj_svg = render_svg_trajectory(ev.get("trajectory"))
            res = (f'Model <code>{e(ev["model"]["id"])}</code> ({e(arms[0])} vs {e(arms[1])}). <b>{e(ev["metric"])}</b>: '
                   f'{num(ev["baseline_mean"])} -> {num(ev["proposed_mean"])}, proposed better in {ev["win_rate"]:.0%} of {ev["n"]} '
                   f'{"deterministic run" if ev["n"] == 1 else "seeded runs"}.{traj_svg}')
        else:
            res = "Not simulated: " + e(v.get("reason") or v.get("summary") or "no fitted model covers this idea with the inputs given") + "."
        L.append(f'<tr><td><b>{e(h["id"])}</b><br>{e(h["statement"])}<details><summary>Prediction and falsifier</summary>'
                 f'<p>{e(h["prediction"])}</p><p>{e(h["falsifier"])}</p></details></td>'
                 f'<td><span class="tag">{e(h.get("provenance", ""))}</span></td>'
                 f'<td><span class="tag {e(h["status"])}">{e(h["status"])}</span></td><td>{res}</td></tr>')
    L.append('</table></section>')
    return "\n".join(L)


BROWSER_JS = r"""
(function(){
  const ATLAS = JSON.parse(document.getElementById("atlas-data").textContent);
  const svg = document.getElementById("atlas-svg");
  const info = document.getElementById("atlas-info");
  let yaw = 0.62, pitch = 0.34, drag = null;
  function proj(xyz){
    const x0=xyz[0], y0=xyz[1], z0=xyz[2];
    const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
    const x1=cy*x0+sy*z0, z1=-sy*x0+cy*z0, y2=cp*y0-sp*z1, z2=sp*y0+cp*z1;
    const sc=9/(Math.max(1.2,9-z2));
    return {x:310+x1*sc*42, y:185-y2*sc*42, z:z2, sc};
  }
  function drawAtlas(){
    while(svg.firstChild) svg.removeChild(svg.firstChild);
    const NS="http://www.w3.org/2000/svg";
    const mk=(t,a)=>{const el=document.createElementNS(NS,t); for(const k in a) el.setAttribute(k,a[k]); return el;};
    const orig=proj([0,0,0]);
    [[2.4,0,0],[0,2.4,0],[0,0,2.4]].forEach((ax,i)=>{
      const tip=proj(ax);
      svg.appendChild(mk("line",{x1:orig.x,y1:orig.y,x2:tip.x,y2:tip.y,stroke:"#3a4352","stroke-dasharray":"4 3"}));
      const tx=mk("text",{x:tip.x+4,y:tip.y-3,fill:"#9ba4b3","font-size":"10"}); tx.textContent="PC"+(i+1); svg.appendChild(tx);
    });
    const pts=ATLAS.items.map(it=>({it,p:proj(it.coords)})).sort((a,b)=>a.p.z-b.p.z);
    for(const {it,p} of pts){
      const c=mk("circle",{cx:p.x.toFixed(1),cy:p.y.toFixed(1),r:(4.4*p.sc).toFixed(1),fill:"#9cc0ff",stroke:"#0c0f14"});
      const ti=mk("title",{}); ti.textContent=it.name+" ("+it.domain+")"; c.appendChild(ti);
      c.addEventListener("click",()=>{ info.textContent=it.name+" ["+it.domain+"] - "+it.summary+" ("+it.nodes+" nodes, "+it.edges+" edges, coords ["+it.coords.map(v=>v.toFixed(2)).join(", ")+"])"; });
      svg.appendChild(c);
    }
  }
  svg.addEventListener("pointerdown",e=>{drag={x:e.clientX,y:e.clientY,yaw,pitch};});
  window.addEventListener("pointermove",e=>{if(!drag)return; yaw=drag.yaw+(e.clientX-drag.x)*0.008; pitch=Math.max(-1.4,Math.min(1.4,drag.pitch+(e.clientY-drag.y)*0.008)); drawAtlas();});
  window.addEventListener("pointerup",()=>{drag=null;});
  drawAtlas();

  // Lazy Pyodide in-browser real Python engine runner
  let pyodide = null, booting = null;
  const bootBtn = document.getElementById("py-boot");
  const runBtn = document.getElementById("py-run");
  const statusEl = document.getElementById("py-status");
  const outEl = document.getElementById("py-out");
  const stmtEl = document.getElementById("py-stmt");

  async function ensurePyodide(){
    if(pyodide) return pyodide;
    if(booting) return booting;
    booting = (async()=>{
      bootBtn.disabled = true;
      statusEl.textContent = "Loading WebAssembly Python runtime + isomorph_engine.zip (one-time ~6 MB)...";
      await new Promise((res,rej)=>{
        const s=document.createElement("script");
        s.src="https://cdn.jsdelivr.net/pyodide/v0.27.2/full/pyodide.js";
        s.onload=res; s.onerror=()=>rej(new Error("Could not load Pyodide CDN"));
        document.head.appendChild(s);
      });
      const py = await loadPyodide();
      const resp = await fetch("./isomorph_engine.zip");
      if(!resp.ok) throw new Error("Failed to fetch isomorph_engine.zip: "+resp.status);
      const buf = new Uint8Array(await resp.arrayBuffer());
      py.FS.writeFile("/engine.zip", buf);
      await py.runPythonAsync(`
import zipfile, sys, os, json
os.makedirs('/isomorph', exist_ok=True)
with zipfile.ZipFile('/engine.zip') as zf:
    zf.extractall('/isomorph')
sys.path.insert(0, '/isomorph')
os.environ['ISOMORPH_DATA_DIR'] = '/isomorph/data'
from knowledge_base import load_systems, load_domains
from intelligence.domain_engine import DomainRegistry
from intelligence.pipeline import investigate
_SYS = load_systems('/isomorph/data')
_DOM = DomainRegistry(load_domains('/isomorph/data'), _SYS)
def run_live(stmt):
    res = investigate(stmt, _SYS, _DOM, title='Live browser investigation', top_n=5, seeds=tuple(range(6)))
    return json.dumps({
        'query_domain': res['query_domain'],
        'confidence': res['domain_detection'].get('confidence'),
        'nodes': [{'id': n.id, 'label': n.label, 'role': n.role} for n in res['problem'].graph.nodes],
        'edges': [{'source': e.source, 'target': e.target, 'relation': e.relation} for e in res['problem'].graph.edges],
        'matches': [{'name': m.system_name, 'domain': m.domain, 'score': round(m.score, 1)} for m in res['search'].matches],
        'concepts': [{'id': c.id, 'name': c.name, 'effect': c.expected_effect} for c in res['concepts']],
    }, indent=2)
`);
      pyodide = py;
      runBtn.disabled = false;
      statusEl.textContent = "Live Python engine ready in your browser tab (0 server round-trips).";
      return py;
    })().catch(err=>{
      booting = null;
      bootBtn.disabled = false;
      statusEl.textContent = "WebAssembly load note: "+err.message+" (pre-rendered results above remain available).";
      throw err;
    });
    return booting;
  }

  bootBtn.addEventListener("click", ()=>ensurePyodide().catch(()=>{}));
  runBtn.addEventListener("click", async ()=>{
    try{
      const py = await ensurePyodide();
      const stmt = (stmtEl.value || "").trim();
      if(stmt.length < 15){ outEl.textContent = "Enter at least a couple of sentences."; return; }
      py.globals.set("_USER_STMT", stmt);
      const resJson = await py.runPythonAsync("run_live(_USER_STMT)");
      outEl.textContent = resJson;
    }catch(e){ outEl.textContent = "Error: "+e.message; }
  });
})();
"""


def render(results, atlas):
    atlas_json = json.dumps({"count": atlas["count"], "items": atlas["items"]}, separators=(",", ":")).replace("</", "<\\/")
    evr = atlas["axes"]["explained_variance_ratio"]
    nav = " ".join(f'<a href="#{e(s["id"])}">{e(s["title"])}</a>' for s, _ in results)
    body_ex = "\n".join(render_example(s, r) for s, r in results)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ISOMORPH Live Lab: Cross-Domain Structural Discovery</title><style>{CSS}</style></head><body><main>
<p class="eyebrow">ISOMORPH WebAssembly &amp; Verification Portal</p>
<h1>ISOMORPH: Real Cross-Domain Structural Discovery</h1>
<p class="sub">Runs deterministic graph extraction, 3D structural DNA PCA across 111 curated systems, cross-domain isomorphism search, and 7 fitted scientific simulation models (including ODE thermal cooling, discrete-event queueing with retries, and diminishing-returns allocation). Clone <a href="https://github.com/kunalmalvi/isomorph">github.com/kunalmalvi/isomorph</a> and run <code>python ./isomorph serve</code> for the full local IDE &amp; MCP server.</p>

<div class="grid2">
<section class="card hero">
<p class="eyebrow">Run Real Python Engine in Browser (Pyodide WebAssembly)</p>
<h2>Live In-Browser Discovery Sandbox</h2>
<p class="muted">Executes the actual <code>intelligence/</code> and <code>knowledge_base/</code> Python modules inside your browser via WebAssembly (<code>isomorph_engine.zip</code>) with zero backend API calls.</p>
<textarea id="py-stmt" rows="4">Our checkout page slows down at peak because requests queue behind a single database connection pool. Retries lengthen the queue when requests time out. The goal is to keep response latency low and preserve goodput.</textarea>
<div class="row" style="margin-top:10px">
<button id="py-boot" type="button" class="sec">Boot WebAssembly Python Engine</button>
<button id="py-run" type="button" disabled>Run Live Engine</button>
</div>
<p id="py-status" class="muted">Click "Boot WebAssembly Python Engine" once to run arbitrary prompts locally in WASM.</p>
<pre id="py-out" style="white-space:pre-wrap;max-height:260px;overflow:auto">Waiting to run live query...</pre>
</section>

<section class="card">
<p class="eyebrow">Exact Jacobi Covariance PCA (PC1 {evr[0]:.0%}, PC2 {evr[1]:.0%}, PC3 {evr[2]:.0%})</p>
<h2>3D Structural DNA Atlas ({atlas["count"]} systems)</h2>
<svg id="atlas-svg" class="atlas" viewBox="0 0 620 370" role="img" aria-label="Interactive 3D PCA Structural DNA Atlas"></svg>
<p id="atlas-info" class="muted">Drag horizontally or vertically to orbit; click any system point to inspect its coordinates and summary.</p>
</section>
</div>

<div class="note"><b>Provenance and honest limits:</b>
<span class="tag">computation</span> indicates program calculation from supplied inputs; <span class="tag">source</span> indicates a cited textbook/standard/paper; <span class="tag">user</span> indicates user inputs. All worked examples below use real engine runs generated by <code>scripts/build_demo_page.py</code> with illustrative input parameters.</div>

<nav class="pillnav" aria-label="Worked examples">{nav}</nav>
{body_ex}
<script id="atlas-data" type="application/json">{atlas_json}</script>
<script>{BROWSER_JS}</script>
</main></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    results, atlas = analyze_all()
    page = render(results, atlas)
    eng_zip = build_engine_zip()
    if a.check:
        cur_html = open(OUT_HTML, encoding="utf-8", newline="").read().replace("\r\n", "\n") if os.path.exists(OUT_HTML) else ""
        cur_zip = open(OUT_ZIP, "rb").read() if os.path.exists(OUT_ZIP) else b""
        html_ok = cur_html == page.replace("\r\n", "\n")
        zip_ok = _zip_manifest(cur_zip) == _zip_manifest(eng_zip)
        if not html_ok or not zip_ok:
            print(f"docs/demo artifacts out of date (html_ok={html_ok}, zip_ok={zip_ok}); run python scripts/build_demo_page.py")
            return 1
        print("docs/demo artifacts are up to date")
        return 0
    os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
    with open(OUT_HTML, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    with open(OUT_ZIP, "wb") as f:
        f.write(eng_zip)
    print(f"wrote {os.path.relpath(OUT_HTML, ROOT)} ({len(page)} chars) and {os.path.relpath(OUT_ZIP, ROOT)} ({len(eng_zip)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
