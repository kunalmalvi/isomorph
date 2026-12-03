"""Real baseline-versus-proposed simulation trajectories for visualization. Stdlib only.

Every curve is computed directly from the same deterministic ODE, discrete-event, control or allocation equations
used in the validation runners. Nothing is fabricated or interpolated from outside the model.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional

from .fitted_runners import (_simulate as _fc_sim, cooling_curve, network_service, simulate_queue_service,
                             simulate_resource_allocation)
from .runners import MATERIALS, roll_pass


def _downsample(xs: List[float], ys_b: List[float], ys_p: List[float], max_pts: int = 40):
    n = min(len(xs), len(ys_b), len(ys_p))
    if n <= max_pts:
        return [round(v, 4) for v in xs[:n]], [round(v, 4) for v in ys_b[:n]], [round(v, 4) for v in ys_p[:n]]
    idxs = sorted({int(round(i * (n - 1) / (max_pts - 1))) for i in range(max_pts)})
    return ([round(xs[i], 4) for i in idxs], [round(ys_b[i], 4) for i in idxs],
            [round(ys_p[i], 4) for i in idxs])


def _cooling_traj(base: dict, prop: dict, arms: List[str]) -> dict:
    dt = float(base["sim_step"])
    dur = float(base["sim_duration"])
    rb = float(base["cooling_rate"])
    rp = float(prop["cooling_rate"]) + float(prop["added_cooling_rate"])
    cb = cooling_curve(base["initial_temp"], base["ambient_temp"], rb, dur, dt)
    cp = cooling_curve(prop["initial_temp"], prop["ambient_temp"], rp, dur, dt)
    xs = [i * dt for i in range(len(cb))]
    x, yb, yp = _downsample(xs, cb, cp, 42)
    return {"title": "Cooling trajectory (RK4 integration)", "x_label": "Time", "y_label": "Temperature",
            "baseline_label": arms[0], "proposed_label": arms[1], "x": x, "baseline": yb, "proposed": yp,
            "reference": {"value": round(float(base["target_temp"]), 4), "label": "Target"}}


def _feedback_traj(base: dict, prop: dict, arms: List[str], seed: int) -> dict:
    rb = _fc_sim(base, base["mode"], random.Random(seed), step=False)
    rp = _fc_sim(prop, prop["mode"], random.Random(seed), step=False)
    dt = float(base["sample_time"])
    xs = [(i + 1) * dt for i in range(len(rb["y"]))]
    x, yb, yp = _downsample(xs, rb["y"], rp["y"], 48)
    out: Dict[str, Any] = {
        "title": "Output deviation under AR(1) disturbance", "x_label": "Time", "y_label": "Output error",
        "baseline_label": arms[0], "proposed_label": arms[1], "x": x, "baseline": yb, "proposed": yp,
        "reference": {"value": 0.0, "label": "Setpoint"},
    }
    return out


def _buffer_traj(base: dict, prop: dict, arms: List[str], seed: int) -> dict:
    def trace(p: dict) -> List[float]:
        rng = random.Random(seed)
        n = int(round(p["periods"]))
        cap = float(p["buffer_capacity"]) + (float(p["added_capacity"]) if p["arm"] == "proposed" else 0.0)
        lvl = min(float(p["initial_level"]), cap)
        mi, si, md, sd = (float(p[k]) for k in ("inflow_mean", "inflow_sd", "demand_mean", "demand_sd"))
        out = []
        for _ in range(n):
            a = max(0.0, rng.gauss(mi, si))
            b = max(0.0, rng.gauss(md, sd))
            lvl += a
            served = min(lvl, b)
            lvl -= served
            over = max(0.0, lvl - cap)
            lvl -= over
            out.append(lvl)
        return out

    lb, lp = trace(base), trace(prop)
    xs = [float(i + 1) for i in range(len(lb))]
    x, yb, yp = _downsample(xs, lb, lp, 42)
    return {"title": "Stored inventory level over periods", "x_label": "Period", "y_label": "Stored level",
            "baseline_label": arms[0], "proposed_label": arms[1], "x": x, "baseline": yb, "proposed": yp,
            "reference": {"value": round(float(base["buffer_capacity"]), 4), "label": "Baseline capacity"}}


def _queue_traj(base: dict, prop: dict, arms: List[str], seed: int) -> dict:
    rb = simulate_queue_service(base, seed, with_trace=True)["_trace"]
    rp = simulate_queue_service(prop, seed, with_trace=True)["_trace"]
    max_t = max([t for t, _, _ in rb] + [t for t, _, _ in rp] + [1.0])
    bins = 28

    def bin_lat(trace):
        buckets: List[List[float]] = [[] for _ in range(bins)]
        for t, lat, _ in trace:
            idx = min(bins - 1, max(0, int((t / max_t) * bins)))
            buckets[idx].append(lat)
        vals = []
        last = 0.0
        for b in buckets:
            if b:
                last = sum(b) / len(b)
            vals.append(round(last, 4))
        return vals

    xs = [round((i + 0.5) * max_t / bins, 3) for i in range(bins)]
    return {"title": "Mean response latency across request arrival window", "x_label": "Time",
            "y_label": "Latency", "baseline_label": arms[0], "proposed_label": arms[1],
            "x": xs, "baseline": bin_lat(rb), "proposed": bin_lat(rp),
            "reference": {"value": round(float(base["timeout_threshold"]), 4), "label": "Timeout"}}


def _alloc_traj(base: dict, prop: dict, arms: List[str], seed: int) -> dict:
    rb = simulate_resource_allocation(base, seed, with_trace=True)
    rp = simulate_resource_allocation(prop, seed, with_trace=True)
    xs = [float(i + 1) for i in range(len(rb["_utilities"]))]
    return {"title": "Utility captured per ranked use", "x_label": "Use rank (1 = highest marginal gain)",
            "y_label": "Utility", "baseline_label": arms[0], "proposed_label": arms[1],
            "x": xs, "baseline": [round(v, 4) for v in rb["_utilities"]],
            "proposed": [round(v, 4) for v in rp["_utilities"]]}


def _rolling_traj(kind: str, base: dict, prop: dict, arms: List[str], seed: int) -> Optional[dict]:
    mat = base.get("material", "copper")
    m = MATERIALS[mat] if isinstance(mat, str) else mat
    if kind == "strip_rolling_passes":
        def pass_forces(p: dict) -> List[float]:
            h0 = p.get("thickness_mm", 2.0)
            passes = int(p["passes"])
            hf = h0 * (1.0 - p["reduction"])
            ratio = (hf / h0) ** (1.0 / passes)
            h, e, out = h0, 0.0, []
            for _ in range(passes):
                hn = h * ratio
                r = roll_pass(h, hn, p.get("width_mm", 50.0), p.get("roll_radius_mm", 100.0),
                              p.get("friction", 0.08), m["K"], m["n"], e)
                out.append(round(r["roll_force_kn"], 3))
                e, h = r["strain_after"], hn
            return out
        fb, fp = pass_forces(base), pass_forces(prop)
        fb_pad = fb + [0.0] * (len(fp) - len(fb))
        xs = [float(i + 1) for i in range(max(len(fb), len(fp)))]
        return {"title": "Roll force per pass (kN)", "x_label": "Pass", "y_label": "Roll force (kN)",
                "baseline_label": arms[0], "proposed_label": arms[1], "x": xs, "baseline": fb_pad, "proposed": fp}
    # strip_rolling_gauge: trace rolling pass sensitivity across coil index using deterministic exit sequence
    from .runners import roll_force_kn

    def gauge_trace(p: dict) -> List[float]:
        rng = random.Random(seed)
        h0n = p.get("thickness_mm", 2.0)
        width, R, mu = p.get("width_mm", 50.0), p.get("roll_radius_mm", 100.0), p.get("friction", 0.08)
        M = p.get("mill_modulus_kn_per_mm", 200.0)
        target = h0n * (1.0 - p["reduction"])
        n_coils = p.get("coils", 200)
        sig_h, sig_k, sig_m = p.get("entry_sigma", 0.02), p.get("hardness_sigma", 0.05), p.get("meas_sigma_mm", 0.002)
        mode, delay, kgain = p["mode"], p.get("delay_coils", 2), p.get("gain", 0.3)
        S = target - roll_force_kn(h0n, target, width, R, mu, m["K"], m["n"]) / M
        drift_sigma, phi = p.get("drift_sigma_mm", 0.002), p.get("persistence", 0.95)
        dh = dk = 0.0
        devs, meas = [], []
        for i in range(n_coils):
            S += rng.gauss(0, drift_sigma)
            dh = phi * dh + math.sqrt(1 - phi * phi) * rng.gauss(0, sig_h)
            dk = phi * dk + math.sqrt(1 - phi * phi) * rng.gauss(0, sig_k)
            h0, Kf = h0n * (1 + dh), m["K"] * (1 + dk)
            S_eff = S
            if mode == "feedforward":
                h0m = h0 + rng.gauss(0, sig_m)
                S_eff = S + (roll_force_kn(h0n, target, width, R, mu, m["K"], m["n"]) -
                             roll_force_kn(h0m, target, width, R, mu, m["K"], m["n"])) / M
            h1 = max(S_eff, 0.05 * h0)
            for _ in range(50):
                nh = max(S_eff + roll_force_kn(h0, min(h1, h0 * 0.999), width, R, mu, Kf, m["n"]) / M, 0.05 * h0)
                if abs(nh - h1) < 1e-9:
                    break
                h1 = nh
            devs.append(abs(h1 - target))
            meas.append(h1 + rng.gauss(0, sig_m))
            if mode == "feedback" and i >= delay:
                S -= kgain * (meas[i - delay] - target)
        return devs

    db, dp = gauge_trace(base), gauge_trace(prop)
    xs = [float(i + 1) for i in range(len(db))]
    x, yb, yp = _downsample(xs, db, dp, 42)
    out: Dict[str, Any] = {"title": "Absolute gauge error across coils (mm)", "x_label": "Coil",
                           "y_label": "|Deviation| (mm)", "baseline_label": arms[0], "proposed_label": arms[1],
                           "x": x, "baseline": yb, "proposed": yp}
    if "tolerance_mm" in base:
        out["reference"] = {"value": round(float(base["tolerance_mm"]), 4), "label": "Tolerance"}
    return out


def trajectory_for(spec: dict, seed: int = 0) -> Optional[dict]:
    """Compute nominal baseline-vs-proposed trajectory for a fitted experiment spec, or None."""
    kind = spec.get("kind")
    base, prop = spec.get("baseline"), spec.get("proposed")
    if not kind or not base or not prop:
        return None
    arms = list((spec.get("model") or {}).get("arms") or ["baseline", "proposed"])
    try:
        if kind == "newton_cooling":
            return _cooling_traj(base, prop, arms)
        if kind == "feedback_control":
            return _feedback_traj(base, prop, arms, seed)
        if kind == "buffer_store":
            return _buffer_traj(base, prop, arms, seed)
        if kind == "queue_service":
            return _queue_traj(base, prop, arms, seed)
        if kind == "resource_allocation_fitted":
            return _alloc_traj(base, prop, arms, seed)
        if kind in ("strip_rolling_gauge", "strip_rolling_passes"):
            return _rolling_traj(kind, base, prop, arms, seed)
        if kind == "flow_network_service":
            rb = network_service(base, False)
            rp = network_service(prop, True)
            return {"title": "Load factor and N-1 outage severity", "x_label": "Metric index (1=Load factor, 2=Worst N-1 unmet)",
                    "y_label": "Ratio", "baseline_label": arms[0], "proposed_label": arms[1],
                    "x": [1.0, 2.0],
                    "baseline": [round(rb["load_factor"], 4), round(rb["n1_worst_unmet_fraction"], 4)],
                    "proposed": [round(rp["load_factor"], 4), round(rp["n1_worst_unmet_fraction"], 4)],
                    "reference": {"value": 1.0, "label": "Capacity limit (1.0)"}}
    except (KeyError, ValueError, ZeroDivisionError):
        return None
    return None
