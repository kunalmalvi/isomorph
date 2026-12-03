"""Report builder: turns a finished run into a JSON document and Markdown. Stdlib only.

Every statement keeps its provenance. Simulation outcomes are labelled as simulation, not real world evidence.
"""
from __future__ import annotations

from typing import List

from intelligence.analogy_engine.strength import with_strength


def build_report(title: str, run: dict) -> dict:
    """`run` is RunRecord.to_dict(). Missing stages are reported as not completed, never invented."""
    st = {s["name"]: s for s in run["stages"]}
    out = lambda n: (st.get(n) or {}).get("output") or {}
    matches = [with_strength(m) for m in out("structural_matching").get("matches", [])]
    concepts = out("transformation").get("concepts", [])
    hyps = out("validation").get("hypotheses") or out("hypothesis_generation").get("hypotheses", [])
    vals = {v["hypothesis_id"]: v for v in out("validation").get("validations", [])}
    problem = out("perception").get("problem", {})
    return {
        "title": title, "run_id": run["id"], "run_status": run["status"],
        "stage_status": {n: s["status"] for n, s in st.items()},
        "problem": {"title": problem.get("title"), "statement": problem.get("statement"), "goal": problem.get("goal")},
        "parameters_note": ((run.get("input") or {}).get("parameters") or {}).get("note") or "",
        "query_domain": out("structural_extraction").get("query_domain"),
        "domain_detection": out("structural_extraction").get("domain_detection"),
        "learned_version": out("perception").get("learned_version"),
        "matches": [{"system_name": m["system_name"], "domain": m["domain"], "score": m["score"],
                     "domain_distance": m["domain_distance"], "strength": m["strength"],
                     "strength_reason": m["strength_reason"], "strength_provenance": "computation", "limitations": m.get("limitations", [])} for m in matches[:10]],
        "concepts": [{"name": c["name"], "analog": c["analog_name"], "status": c["status"], "rationale": c["rationale"],
                      "caveats": c.get("caveats", [])} for c in concepts],
        "hypotheses": [{"id": h["id"], "statement": h["statement"], "prediction": h["prediction"], "falsifier": h["falsifier"],
                        "provenance": h["provenance"], "status": h["status"],
                        "validation": vals.get(h["id"])} for h in hyps],
        "disclaimer": "Matches are heuristic structural analogies. Validation outcomes come from seeded simulation of models fitted "
                      "to the problem's stated parameters, under stated assumptions, and are not real-world evidence. "
                      "Hypotheses without a fitted model are not simulated.",
    }


def report_markdown(rep: dict) -> str:
    L: List[str] = [f"# {rep['title']}", "", f"Run `{rep['run_id']}`, status: {rep['run_status']}", ""]
    p = rep["problem"]
    L += ["## Problem", p.get("statement") or "(not available)", ""]
    if p.get("goal"):
        L += [f"Goal: {p['goal']}", ""]
    if rep.get("parameters_note"):
        L += [f"Parameter note: {rep['parameters_note']}", ""]
    det = rep.get("domain_detection") or {}
    note = f" ({det['note']})" if det.get("low_confidence") or det.get("forced") else ""
    L += [f"Detected domain: {rep.get('query_domain') or 'unknown'}{note}"]
    if rep.get("learned_version") not in (None, "v0"):
        L += [f"Perception used learned config version {rep['learned_version']} (see the learning panel for its evidence and gate report)."]
    L += ["", "## Stages"]
    L += [f"- {n}: {s}" for n, s in rep["stage_status"].items()]
    L += ["", "## Top matches"]
    L += [f"- {m['system_name']} ({m['domain']}): score {m['score']}, domain distance {m['domain_distance']}, "
          f"match strength {m['strength']} ({m['strength_reason']})" for m in rep["matches"]] or ["- none"]
    if rep["matches"] and all(m["strength"] == "weak" for m in rep["matches"]):
        L += ["", "Every match is weak: little of the problem maps onto any analog. Treat them as prompts for describing the problem in more detail, not as findings."]
    L += ["", "## Transformation concepts"]
    for c in rep["concepts"]:
        L.append(f"- **{c['name']}** from {c['analog']} (constraint status: {c['status']}). {c['rationale']}")
    if not rep["concepts"]:
        L.append("- none")
    L += ["", "## Hypotheses"]
    for h in rep["hypotheses"]:
        L += [f"### {h['id']} ({h['status']}, provenance: {h['provenance']})", f"- Statement: {h['statement']}",
              f"- Prediction: {h['prediction']}", f"- Falsifier: {h['falsifier']}"]
        v = h.get("validation")
        if v:
            L.append(f"- Validation: {v['outcome']} ({v.get('method', 'none')}). {v['caveats']}")
            ev = v.get("evidence") or {}
            if "baseline_mean" in ev:
                L.append(f"- Nominal parameters: {ev['metric']} {ev['baseline_mean']:.4g} (baseline) vs {ev['proposed_mean']:.4g} "
                         f"(proposed), proposed better in {ev['win_rate']:.0%} of {ev['n']} seeded runs.")
            model = ev.get("model") or {}
            if model.get("parameter_records"):
                L.append(f"- Model: {model['name']}. Parameters used (name = value [low to high] unit, provenance kind, confidence): " +
                         "; ".join(f"{r['name']} = {r['nominal']:g}" + (f" [{r['low']:g} to {r['high']:g}]" if r['high'] > r['low'] else "") +
                                   (f" {r['unit']}" if r.get('unit') and r['unit'] != '-' else "") + f" ({r['kind']}, {r['confidence']})"
                                   for r in model["parameter_records"]) + ".")
            for sc in (ev.get("sensitivity") or {}).get("scenarios", []):
                ranged = ", ".join(f"{r['record']} {r['low']:g} to {r['high']:g}" for r in sc["ranges"]) or "none"
                line = (f"- Sensitivity{' (' + sc['scenario'] + ')' if sc['scenario'] else ''}: {sc['samples']} paired samples over "
                        f"{ranged}; proposed better in {sc['fraction_proposed_better']:.0%}")
                if sc.get("baseline_pass_fraction") is not None:
                    line += (f"; limits met by baseline in {sc['baseline_pass_fraction']:.0%} and by proposed in "
                             f"{sc['proposed_pass_fraction']:.0%}")
                L.append(line + ".")
            req = ev.get("requirements")
            if req:
                L.append("- Model needed: " + (req.get("generic_need") or ""))
    if not rep["hypotheses"]:
        L.append("- none")
    L += ["", "## Disclaimer", rep["disclaimer"], ""]
    return "\n".join(L)
