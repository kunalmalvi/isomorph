#!/usr/bin/env python3
"""Build docs/demo/index.html: a static, self-contained page of real `isomorph analyze` output for the worked examples.

Usage: python3 scripts/build_demo_page.py [--check]
--check exits 1 if the committed page differs from what this script produces now.

Each example runs through the same code path as `isomorph analyze --example <id> --format json` (App.analyze in a
temporary home), so the page shows what the tool prints. No server, no JavaScript, no external requests. The output
is deterministic (no timestamps, no run ids). Numbers are read from the report, not typed in.
"""
import argparse
import html
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
OUT = os.path.join(ROOT, "docs", "demo", "index.html")
EXAMPLE_ORDER = ["coffee_cooling_demo", "office_heating_demo", "milk_buffer_demo", "water_network_demo", "roller_strip_demo"]

CSS = """
body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1c1c1c}
h1,h2,h3{line-height:1.2} code{background:#f2f2f2;padding:0 .25em}
.note{border-left:4px solid #b36b00;background:#fff6e5;padding:.5rem 1rem;margin:1rem 0}
.ex{border:1px solid #ccc;border-radius:6px;padding:0 1rem 1rem;margin:2rem 0}
table{border-collapse:collapse;width:100%} th,td{border:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}
.tag{display:inline-block;border:1px solid #666;border-radius:3px;padding:0 .35em;font-size:.8em;margin-right:.3em}
.weak{background:#eee}.moderate{background:#ffe9b3}.strong{background:#c9ecc9}
.supported{background:#c9ecc9}.inconclusive{background:#ffe9b3}.untested{background:#eee}
details{margin:.4rem 0} small{color:#444}
"""


def e(x):
    return html.escape(str(x), quote=True)


def analyze_all():
    from isomorph_app.app import App
    from isomorph_app.config import AppConfig
    from knowledge_base.loader import load_examples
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
    return out


def num(x):
    return f"{x:.4g}"


def render_example(spec, rep):
    L = [f'<section class="ex" id="{e(spec["id"])}">', f'<h2>{e(spec["title"])}</h2>', f'<p><code>isomorph analyze --example {e(spec["id"])}</code></p>']
    if spec.get("illustrative"):
        L.append('<p class="note">The parameter values for this example are <b>illustrative user inputs</b> written for the example. They are not measurements.</p>')
    L.append(f'<h3>Problem (user input)</h3><p>{e(rep["problem"]["statement"])}</p>')
    det = rep.get("domain_detection") or {}
    conf = f'{det["confidence"]:.2f}' if isinstance(det.get("confidence"), (int, float)) else "n/a"
    low = " (low confidence)" if det.get("low_confidence") else ""
    L.append(f'<p>Detected domain: <b>{e(rep.get("query_domain") or "unknown")}</b>, confidence {conf}{low} '
             '<span class="tag">computation</span></p>')
    L.append('<h3>Top cross-domain matches</h3><table><tr><th>System</th><th>Domain</th><th>Score</th><th>Match strength</th><th>Why this label</th></tr>')
    for m in rep["matches"][:3]:
        L.append(f'<tr><td>{e(m["system_name"])}</td><td>{e(m["domain"])}</td><td>{m["score"]:.1f}</td>'
                 f'<td><span class="tag {e(m["strength"])}">{e(m["strength"])}</span><span class="tag">{e(m.get("strength_provenance", "computation"))}</span></td>'
                 f'<td>{e(m.get("strength_reason", ""))}</td></tr>')
    L.append('</table><p><small>Match strength labels are computation heuristics. Their thresholds were set on the author\'s own development data and are not validated.</small></p>')
    L.append('<h3>Hypotheses</h3><table><tr><th>Hypothesis</th><th>Provenance</th><th>Status</th><th>Simulation result</th></tr>')
    for h in rep["hypotheses"]:
        v = h.get("validation") or {}
        ev = v.get("evidence") or {}
        if ev.get("model"):
            arms = ev["model"].get("arms") or ["baseline", "proposed"]
            res = (f'Model <code>{e(ev["model"]["id"])}</code> ({e(arms[0])} vs {e(arms[1])}). {e(ev["metric"])}: '
                   f'{num(ev["baseline_mean"])} vs {num(ev["proposed_mean"])}, proposed better in {ev["win_rate"]:.0%} of {ev["n"]} '
                   f'{"deterministic run" if ev["n"] == 1 else "seeded runs"}. Simulation only, with illustrative or unverified inputs.')
        else:
            res = "Not simulated: " + e(v.get("reason") or v.get("summary") or "no fitted model covers this idea with the inputs given") + "."
        L.append(f'<tr><td><b>{e(h["id"])}</b><br>{e(h["statement"])}<details><summary>Prediction and falsifier</summary>'
                 f'<p>{e(h["prediction"])}</p><p>{e(h["falsifier"])}</p></details></td>'
                 f'<td><span class="tag">{e(h.get("provenance", ""))}</span></td>'
                 f'<td><span class="tag {e(h["status"])}">{e(h["status"])}</span></td><td>{res}</td></tr>')
    L.append('</table></section>')
    return "\n".join(L)


def render(results):
    head = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ISOMORPH demo: real output on five worked examples</title><style>{CSS}</style></head><body>
<h1>ISOMORPH: real output on five worked examples</h1>
<p>This page is static. It was generated by <code>scripts/build_demo_page.py</code> from the output of <code>isomorph analyze</code>
on the problems in <code>data/demo</code>. Nothing runs in your browser and nothing here is a live service.
To run it yourself: <code>pip install isomorph</code> once released, or clone <a href="https://github.com/kunalmalvi/isomorph">the repository</a>
and run <code>python3 -m isomorph_app analyze --example coffee_cooling_demo</code> from <code>backend/</code>.</p>
<div class="note"><b>Read this first.</b>
<ul>
<li><b>Provenance labels.</b> <span class="tag">computation</span> means a program produced it from the inputs. <span class="tag">source</span> means it comes from a cited source, <span class="tag">user</span> means you supplied it, <span class="tag">ai_hypothesis</span> means a language model proposed it. Everything on this page is computation or user input. No AI provider was used.</li>
<li><b>Strength labels</b> (<code>weak</code>, <code>moderate</code>, <code>strong</code>) are heuristics with thresholds tuned on the author's development data. No independent label review has happened. On the frozen validation probe, hit@1 is 0.130, so a top match is usually not the one an author would pick. Most matches here are <code>weak</code>, and that is the honest reading.</li>
<li><b>Hypotheses are analogies, not findings.</b> A "supported" status means a simplified simulation with the inputs given favoured the proposal. It is not real-world evidence. Four examples use illustrative values written for the example. The roller example's values were never checked against a source.</li>
<li><b>Measured numbers</b> (author-written labels, same author wrote the matcher): match probe dev set hit@1 0.333 (tuned on that set), validation probe hit@1 0.130 (unchanged by tuning), held-out retrieval nDCG@10 0.835. See <a href="https://github.com/kunalmalvi/isomorph/blob/main/docs/trust.md">docs/trust.md</a>.</li>
</ul></div>
<nav><b>Examples:</b> {" | ".join(f'<a href="#{e(s["id"])}">{e(s["title"])}</a>' for s, _ in results)}</nav>
"""
    return head + "\n".join(render_example(s, r) for s, r in results) + "\n</body></html>\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    page = render(analyze_all())
    if a.check:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != page:
            print("docs/demo/index.html is out of date; run python3 scripts/build_demo_page.py")
            return 1
        print("docs/demo/index.html is up to date")
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {os.path.relpath(OUT, ROOT)} ({len(page)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
