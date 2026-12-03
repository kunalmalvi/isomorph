"""Validation of hypotheses by seeded baseline-vs-proposed simulation.

Outcome rules (documented, deterministic):
- untested: no applicable experiment or no baseline.
- supported: proposed wins in at least `min_win_rate` of seeds AND mean relative improvement >= min_effect.
- refuted: mean improvement <= 0 or win rate below 0.5.
- inconclusive: everything else, including a nominal 'supported' that is not robust: when the spec comes from a fitted
  model with parameter ranges, the proposed arm must also be better in at least ROBUST_FRACTION of the paired Monte
  Carlo samples of every scenario.
- untested with a 'no fitted model' reason when the hypothesis carries model requirements instead of an experiment.
'supported' always carries a caveat that the evidence is simulation under stated assumptions only.
"""
from __future__ import annotations

import math
import operator
import re
from typing import Dict, List, Optional, Sequence

from experiments import run_experiment, CODE_VERSION, MODEL_DISCLAIMER
from experiments.models import requirements_text
from experiments.runners import LIMITATIONS
from experiments.sensitivity import monte_carlo
from experiments.trajectories import trajectory_for
from ..schemas import Hypothesis, Validation

ROBUST_FRACTION = 0.9  # 'supported' needs the proposed arm to win in at least this share of sampled parameter sets
_OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt, "==": operator.eq}


def join_unique(parts: Sequence[str]) -> str:
    """Join caveat texts, dropping sentences that already appeared (texts often embed the shared disclaimer)."""
    seen, out = set(), []
    for part in parts:
        for sent in re.split(r"(?<=[.!?])\s+", (part or "").strip()):
            key = sent.strip().lower()
            if key and key not in seen:
                seen.add(key)
                out.append(sent.strip())
    return " ".join(out)


def _passes(metrics: dict, criteria: Sequence[dict]) -> bool:
    for c in criteria:
        v = metrics[c["metric"]]
        if not _OPS[c["op"]](v, c["value"]):
            return False
    return True


def sensitivity(spec: dict) -> Optional[dict]:
    """Paired Monte Carlo over the stated parameter ranges for each scenario: both arms see the same sampled inputs and
    run seeds. Returns per scenario the share of samples where the proposed arm is better, metric percentiles and, when
    the model has pass criteria (limits from the problem's parameters), the pass fraction of each arm."""
    plan = spec.get("sensitivity")
    if not plan:
        return None
    kind, metric, direction = spec["kind"], spec["metric"], spec["direction"]
    arm_b = {k: v for k, v in spec["baseline"].items() if k not in plan["scenarios"][0]["base"]}
    arm_p = {k: v for k, v in spec["proposed"].items() if k not in plan["scenarios"][0]["base"]}
    crit = plan.get("criteria") or []
    names = sorted({metric} | {c["metric"] for c in crit})
    out = []
    for sc in plan["scenarios"]:
        ranges = {r["path"]: (r["low"], r["nominal"], r["high"]) for r in sc["ranges"]}
        n, seed = int(plan["samples"]), int(plan["seed"])
        pred = (lambda m: _passes(m, crit)) if crit else None
        mb = monte_carlo(kind, dict(sc["base"], **arm_b), ranges, names, n, seed, pred, plan.get("sampling", "triangular"))
        mp = monte_carlo(kind, dict(sc["base"], **arm_p), ranges, names, n, seed, pred, plan.get("sampling", "triangular"))
        b, p = mb["values"][metric], mp["values"][metric]
        better = sum(1 for x, y in zip(b, p) if (y < x if direction == "lower" else y > x)) / n
        pct = lambda mc: {k: mc["metrics"][metric][k] for k in ("p05", "median", "p95")}
        out.append({"scenario": sc.get("material"), "samples": n, "seed": seed, "sampling": plan.get("sampling", "triangular"),
                    "ranges": sc["ranges"], "fraction_proposed_better": better,
                    "baseline": pct(mb), "proposed": pct(mp),
                    "baseline_pass_fraction": mb["pass_fraction"], "proposed_pass_fraction": mp["pass_fraction"]})
    return {"metric": metric, "direction": direction, "criteria": crit, "robust_fraction_required": ROBUST_FRACTION,
            "scenarios": out, "min_fraction_proposed_better": min(s["fraction_proposed_better"] for s in out)}


def _improvement(b: float, p: float, direction: str) -> float:
    denom = abs(b) if abs(b) > 1e-12 else 1.0
    return (b - p) / denom if direction == "lower" else (p - b) / denom


def validate(h: Hypothesis, seeds: Sequence[int] = tuple(range(20)), min_win_rate: float = 0.9) -> Validation:
    spec = h.experiment
    if not spec or not spec.get("baseline") or not spec.get("proposed"):
        req = getattr(h, "model_requirements", None)
        if not spec and req and req.get("status") == "no_fitted_model":
            return Validation(h.id, "untested", requirements_text(req) + " No claim about this hypothesis is made.", "none",
                              {"reason": "no fitted model for this problem", "requirements": req})
        why = "no applicable experiment" if not spec else "baseline arm missing"
        return Validation(h.id, "untested", f"Not tested: {why}. No claim about this hypothesis is made.", "none",
                          {"reason": why})
    kind, metric, direction = spec["kind"], spec["metric"], spec["direction"]
    min_effect = spec.get("min_effect", 0.05)
    seeds = [0] if spec.get("deterministic") else list(seeds)
    imps, wins, bvals, pvals = [], 0, [], []
    all_b: Dict[str, List[float]] = {}
    all_p: Dict[str, List[float]] = {}
    hashes = None
    for s in seeds:
        rb = run_experiment(kind, spec["baseline"], s)
        rp = run_experiment(kind, spec["proposed"], s)
        hashes = hashes or (rb.config_hash, rp.config_hash)
        b, p = rb.metrics[metric], rp.metrics[metric]
        bvals.append(b)
        pvals.append(p)
        imp = _improvement(b, p, direction)
        imps.append(imp)
        wins += 1 if imp > 0 else 0
        for k, v in rb.metrics.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                all_b.setdefault(k, []).append(v)
        for k, v in rp.metrics.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                all_p.setdefault(k, []).append(v)
    n = len(seeds)
    mean_imp = sum(imps) / n
    sd = math.sqrt(sum((x - mean_imp) ** 2 for x in imps) / (n - 1)) if n > 1 else 0.0
    ci = 1.96 * sd / math.sqrt(n) if n > 1 else 0.0
    win_rate = wins / n
    if win_rate >= min_win_rate and mean_imp >= min_effect:
        outcome = "supported"
    elif mean_imp <= 0 or win_rate < 0.5:
        outcome = "refuted"
    else:
        outcome = "inconclusive"
    illustrative_cap = False
    if spec.get("illustrative") and outcome != "inconclusive":
        # template parameters are not derived from the problem, so the result cannot support or refute anything
        outcome, illustrative_cap = "inconclusive", True
    sens = sensitivity(spec)
    not_robust = False
    if sens is not None and outcome == "supported" and sens["min_fraction_proposed_better"] < ROBUST_FRACTION:
        outcome, not_robust = "inconclusive", True
    other_changes = []  # other metrics that moved by more than 5% in either direction
    for k in sorted(all_b):
        mb, mp = sum(all_b[k]) / n, sum(all_p[k]) / n
        if k != metric and abs(mb) > 1e-12 and abs(mp - mb) / abs(mb) > 0.05:
            other_changes.append({"metric": k, "baseline_mean": mb, "proposed_mean": mp})
    caveats = [MODEL_DISCLAIMER, LIMITATIONS[kind]]
    model = spec.get("model")
    if model:
        caveats.append(model.get("limitations", ""))
        if model.get("low_confidence_parameters"):
            caveats.append("Low confidence inputs: " + ", ".join(model["low_confidence_parameters"]) +
                           ". Every parameter is unverified unless its record says otherwise.")
    if not_robust:
        worst = min(sens["scenarios"], key=lambda x: x["fraction_proposed_better"])
        caveats.insert(0, f"NOT ROBUST: the proposed arm is better in only {worst['fraction_proposed_better']:.0%} of sampled "
                          f"parameter sets{' for ' + worst['scenario'] if worst['scenario'] else ''} (needs "
                          f"{ROBUST_FRACTION:.0%}), so the nominal result depends on the assumed values.")
    if outcome == "supported":
        caveats.insert(0, "SUPPORTED IN SIMULATION ONLY under the stated model assumptions; not confirmed by real-world evidence.")
    if illustrative_cap:
        caveats.insert(0, "CAPPED AT INCONCLUSIVE: this experiment uses illustrative template parameters that are not fitted to the problem, "
                          "so its result does not depend on the problem and is not evidence for or against the hypothesis.")
    if spec.get("deterministic"):
        caveats.append("Experiment is deterministic, so a single run is reported; win rate is not a statistical measure here.")
    caveats += list(spec.get("notes", []))
    evidence = {"experiment_kind": kind, "metric": metric, "direction": direction, "seeds": seeds, "n": n,
                "config_hashes": list(hashes) if hashes else [], "code_version": CODE_VERSION,
                "baseline_mean": sum(bvals) / n, "proposed_mean": sum(pvals) / n,
                "mean_relative_improvement": mean_imp, "ci95_half_width": ci, "win_rate": win_rate,
                "illustrative": bool(spec.get("illustrative")), "min_effect": min_effect, "min_win_rate": min_win_rate, "other_metric_changes": other_changes}
    if model:
        evidence["model"] = model
    if sens is not None:
        evidence["sensitivity"] = sens
    traj = trajectory_for(spec, seeds[0] if seeds else 0)
    if traj is not None:
        evidence["trajectory"] = traj
    method = f"fitted model: {model['name']} ({kind})" if model else f"seeded simulation: {kind}"
    return Validation(h.id, outcome, join_unique(caveats), method, evidence)
