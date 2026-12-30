"""Fit simulation model ParameterRecords from real CSV/tabular measurements. Pure Python stdlib.

Nothing is fabricated: only parameters directly estimable from the CSV columns are emitted (kind='measured',
range_basis='source', verification='user_csv_fit', with standard-error bounds when estimable). Missing parameters
required to run a simulation are returned honestly in `still_needed`. Goodness-of-fit diagnostics (R^2, RMSE, n,
coefficient of variation, correlation warnings) accompany every fit.
"""
from __future__ import annotations

import csv
import io
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .parameters import ParameterRecord

SUPPORTED_FIT_MODELS = ("newton_cooling", "buffer_store", "queue_service", "resource_allocation")
VERIFICATION_CSV = "user_csv_fit"
_PHI = (math.sqrt(5.0) - 1.0) / 2.0
_Z95 = 1.96
_HEADER_RE = re.compile(r"^(.*?)\s*[\(\[]\s*([^\)\]]+?)\s*[\)\]]\s*$")


# ------------------------------------------------------------------ numeric helpers
def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _sd(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def _pearson(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    n = len(a)
    if n < 3 or n != len(b):
        return None
    ma, mb = _mean(a), _mean(b)
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0.0 or vb <= 0.0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def _percentile(xs: Sequence[float], q: float) -> float:
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def _ols(xs: Sequence[float], ys: Sequence[float]) -> Optional[Tuple[float, float, float, float, float]]:
    """Simple linear regression y = slope*x + intercept.
    Returns (slope, intercept, r_squared, rmse, se_slope) or None when degenerate."""
    n = len(xs)
    if n < 2 or n != len(ys):
        return None
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0.0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    intercept = my - slope * mx
    ssr = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    sst = sum((y - my) ** 2 for y in ys)
    r2 = 1.0 - ssr / sst if sst > 0.0 else (1.0 if ssr <= 1e-18 else 0.0)
    rmse = math.sqrt(ssr / n)
    if n >= 3:
        s2 = ssr / (n - 2)
        se_slope = math.sqrt(max(0.0, s2 / sxx))
    else:
        se_slope = 0.0
    return slope, intercept, max(-1.0, min(1.0, r2)), rmse, se_slope


def _golden_min(fn, lo: float, hi: float, iters: int = 48) -> Tuple[float, float]:
    """Deterministic golden-section search on [lo, hi]. Returns (x_best, f_best)."""
    a, b = lo, hi
    c = b - _PHI * (b - a)
    d = a + _PHI * (b - a)
    fc, fd = fn(c), fn(d)
    for _ in range(iters):
        if fc <= fd:
            b, d, fd = d, c, fc
            c = b - _PHI * (b - a)
            fc = fn(c)
        else:
            a, c, fc = c, d, fd
            d = a + _PHI * (b - a)
            fd = fn(d)
    x = 0.5 * (a + b)
    fx = fn(x)
    if fc < fx:
        x, fx = c, fc
    if fd < fx:
        x, fx = d, fd
    return x, fx


def _r2_rmse(obs: Sequence[float], pred: Sequence[float]) -> Tuple[float, float]:
    n = len(obs)
    my = _mean(obs)
    ssr = sum((y - yh) ** 2 for y, yh in zip(obs, pred))
    sst = sum((y - my) ** 2 for y in obs)
    r2 = 1.0 - ssr / sst if sst > 0.0 else (1.0 if ssr <= 1e-18 else 0.0)
    rmse = math.sqrt(ssr / n)
    return r2, rmse


def _round_sig(x: float, sig: int = 6) -> float:
    if not math.isfinite(x) or x == 0.0:
        return 0.0
    return float(f"{x:.{sig}g}")


def _confidence_from_fit(n: int, r2: Optional[float] = None) -> str:
    if r2 is not None:
        if n >= 8 and r2 >= 0.95:
            return "high"
        if n >= 4 and r2 >= 0.80:
            return "medium"
        return "low"
    if n >= 30:
        return "high"
    if n >= 10:
        return "medium"
    return "low"


def _rec(name: str, unit: str, nominal: float, low: float, high: float, source: str,
         confidence: str, notes: str = "", kind: str = "measured", range_basis: str = "source") -> dict:
    lo = min(low, nominal)
    hi = max(high, nominal)
    return ParameterRecord(
        name=name, unit=unit, nominal=_round_sig(nominal), low=_round_sig(lo), high=_round_sig(hi),
        kind=kind, source=source, range_basis=range_basis, confidence=confidence,
        verification=VERIFICATION_CSV, notes=notes,
    ).to_dict()


# ------------------------------------------------------------------ CSV parsing
def _parse_header(raw: str) -> Tuple[str, Optional[str]]:
    m = _HEADER_RE.match(raw.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip() or None
    return raw.strip(), None


def parse_csv_table(csv_text: str) -> Tuple[List[str], Dict[str, List[float]], Dict[str, List[str]], Dict[str, str], Dict[str, Optional[str]]]:
    """Parse CSV into numeric and string columns, clean names, and optional header units."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("CSV input is empty")
    csv_text = csv_text.lstrip("\ufeff")
    rows = [r for r in csv.reader(io.StringIO(csv_text)) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("CSV must contain a header row and at least one data row")
    headers = [h.strip() for h in rows[0]]
    data = rows[1:]
    num_cols: Dict[str, List[float]] = {}
    str_cols: Dict[str, List[str]] = {}
    names: Dict[str, str] = {}
    units: Dict[str, Optional[str]] = {}
    for j, raw_h in enumerate(headers):
        clean, unit = _parse_header(raw_h)
        names[raw_h] = clean
        units[raw_h] = unit
        cells = [r[j].strip() if j < len(r) else "" for r in data]
        vals = []
        ok = True
        for c in cells:
            if c == "":
                ok = False
                break
            try:
                v = float(c)
                if not math.isfinite(v):
                    ok = False
                    break
                vals.append(v)
            except ValueError:
                ok = False
                break
        if ok and vals:
            num_cols[raw_h] = vals
        else:
            str_cols[raw_h] = cells
    return headers, num_cols, str_cols, names, units


def _find_col(keys: Sequence[str], names: Dict[str, str], patterns: Sequence[str], exclude: Sequence[str] = ()) -> Optional[str]:
    low_map = {k: names[k].lower().replace("_", " ").strip() for k in keys}
    for pat in patterns:
        for k in keys:
            lk = low_map[k]
            if any(ex in lk for ex in exclude):
                continue
            if lk == pat:
                return k
    for pat in patterns:
        for k in keys:
            lk = low_map[k]
            if any(ex in lk for ex in exclude):
                continue
            if pat in lk:
                return k
    return None


# ------------------------------------------------------------------ model fitters
def _fit_cooling(num_cols, str_cols, names, units, source: str, ambient_temp: Optional[float] = None) -> dict:
    keys = list(num_cols)
    t_col = _find_col(keys, names, ("time", "t", "elapsed", "minute", "min", "second", "sec", "hour"), exclude=("temp", "ambient"))
    y_col = _find_col(keys, names, ("temperature", "temp", "degc", "celsius"), exclude=("ambient", "room", "env", "target"))
    amb_col = _find_col(keys, names, ("ambient", "room temp", "env temp", "surround"))
    if not t_col or not y_col:
        raise ValueError("newton_cooling requires numeric time and temperature columns (e.g. 'time (min), temp (degC)')")
    ts = num_cols[t_col]
    ys = num_cols[y_col]
    if len(ts) < 3:
        raise ValueError("newton_cooling needs at least 3 data points")
    # Sort by time.
    pairs = sorted(zip(ts, ys), key=lambda p: p[0])
    ts = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    t0_shift = ts[0]
    t_rel = [t - t0_shift for t in ts]
    if t_rel[-1] <= 0.0:
        raise ValueError("time column must span a positive duration")
    if ys[-1] >= ys[0]:
        raise ValueError("temperature must decrease over time to fit Newton cooling")

    t_unit = units.get(t_col) or "min"
    y_unit = units.get(y_col) or "degC"
    rate_unit = f"1/{t_unit}"

    amb_given = ambient_temp is not None or amb_col is not None
    if ambient_temp is not None:
        ta_fixed = float(ambient_temp)
    elif amb_col is not None:
        ta_fixed = _mean(num_cols[amb_col])
    else:
        ta_fixed = None

    def fit_for_ambient(ta: float):
        pts = [(t, y - ta) for t, y in zip(t_rel, ys) if y > ta]
        if len(pts) < 3:
            return None
        xs = [p[0] for p in pts]
        lys = [math.log(p[1]) for p in pts]
        ols = _ols(xs, lys)
        if ols is None:
            return None
        slope, intercept, _, _, se_slope = ols
        k = -slope
        if k <= 0.0:
            return None
        d0 = math.exp(intercept)
        preds = [ta + d0 * math.exp(-k * t) for t in t_rel]
        r2, rmse = _r2_rmse(ys, preds)
        ssr = sum((y - p) ** 2 for y, p in zip(ys, preds))
        return {"ta": ta, "t0": ta + d0, "k": k, "se_k": se_slope, "r2": r2, "rmse": rmse, "ssr": ssr, "n_used": len(pts)}

    if ta_fixed is not None:
        if ta_fixed >= min(ys):
            raise ValueError(f"ambient_temp ({ta_fixed:g}) must be strictly below the minimum observed temperature ({min(ys):g})")
        best = fit_for_ambient(ta_fixed)
        if best is None:
            raise ValueError("could not fit a positive cooling rate for the given ambient_temp")
        amb_note = "provided by ambient column" if amb_col and ambient_temp is None else "supplied as argument"
    else:
        ymin = min(ys)
        span = max(ys) - ymin
        lo = ymin - max(span * 2.5, 1.0)
        hi = ymin - max(span * 1e-3, 1e-3)
        grid = [lo + (hi - lo) * i / 40.0 for i in range(41)]
        candidates = [(g, fit_for_ambient(g)) for g in grid]
        valid = [(g, f) for g, f in candidates if f is not None]
        if not valid:
            raise ValueError("could not fit a valid exponential cooling curve to these data")
        g_best, best = min(valid, key=lambda item: item[1]["ssr"])
        step = (hi - lo) / 40.0
        sub_lo = max(lo, g_best - step)
        sub_hi = min(hi, g_best + step)

        def obj(ta: float) -> float:
            f = fit_for_ambient(ta)
            return f["ssr"] if f is not None else float("inf")

        ta_opt, _ = _golden_min(obj, sub_lo, sub_hi, iters=36)
        opt_fit = fit_for_ambient(ta_opt)
        if opt_fit is not None and opt_fit["ssr"] < best["ssr"]:
            best = opt_fit
        amb_note = "estimated by nonlinear least squares (verify against room temperature)"

    n = len(ys)
    conf = _confidence_from_fit(n, best["r2"])
    k = best["k"]
    k_lo = max(1e-6, k - _Z95 * best["se_k"]) if best["se_k"] > 0 else k * 0.95
    k_hi = k + _Z95 * best["se_k"] if best["se_k"] > 0 else k * 1.05
    t0_lo = max(best["ta"] + 1e-4, best["t0"] - _Z95 * best["rmse"])
    t0_hi = best["t0"] + _Z95 * best["rmse"]
    ta_lo = best["ta"] if amb_given else best["ta"] - max(best["rmse"], 0.1)
    ta_hi = best["ta"] if amb_given else best["ta"] + max(best["rmse"], 0.1)
    if amb_col and ambient_temp is None and len(num_cols[amb_col]) >= 2:
        ase = _sd(num_cols[amb_col]) / math.sqrt(len(num_cols[amb_col]))
        ta_lo = best["ta"] - _Z95 * ase
        ta_hi = best["ta"] + _Z95 * ase

    dur = t_rel[-1]
    # Pick a clean fixed sim_step keeping (k_high * step <= 0.1) and 20 <= steps <= 5000.
    max_step = 0.08 / max(k_hi, 1e-6)
    sim_step = min(dur / 100.0, max_step)
    if dur / sim_step > 5000:
        sim_step = dur / 5000.0
    if dur / sim_step < 20:
        sim_step = dur / 20.0

    records = [
        _rec("initial_temp", y_unit, best["t0"], t0_lo, t0_hi, source, conf,
             f"fitted T(0) from {n} points (RMSE {best['rmse']:.4g} {y_unit})"),
        _rec("ambient_temp", y_unit, best["ta"], ta_lo, ta_hi, source, "medium" if amb_given else "low", amb_note),
        _rec("cooling_rate", rate_unit, k, k_lo, k_hi, source, conf,
             f"exponential fit k (R^2={best['r2']:.4f}, RMSE={best['rmse']:.4g} {y_unit}, n={n})"),
        _rec("sim_duration", t_unit, dur, dur, dur, source, "high",
             "observed time span from CSV", kind="user_input", range_basis="none"),
        _rec("sim_step", t_unit, sim_step, sim_step, sim_step, source, "high",
             "numerical integration step chosen from observed span and cooling rate", kind="user_input", range_basis="none"),
    ]
    return {
        "status": "fitted",
        "model": "newton_cooling",
        "provenance": "computation",
        "records": records,
        "still_needed": ["added_cooling_rate", "target_temp"],
        "diagnostics": {
            "n": n, "r_squared": round(best["r2"], 6), "rmse": round(best["rmse"], 6),
            "time_column": t_col, "temp_column": y_col, "ambient_column": amb_col,
            "ambient_estimated": not amb_given,
        },
        "notes": [
            f"Fitted T(t) = T_amb + (T0 - T_amb) exp(-k t) on {n} rows (R^2={best['r2']:.4f}, RMSE={best['rmse']:.4g} {y_unit}).",
            "Still supply added_cooling_rate and target_temp to run the add_dissipation_path simulation.",
        ],
    }


def _fit_buffer(num_cols, str_cols, names, units, source: str) -> dict:
    keys = list(num_cols)
    in_col = _find_col(keys, names, ("inflow", "supply", "arrival", "deliver", "input", "receipt"))
    dem_col = _find_col(keys, names, ("demand", "outflow", "usage", "consumption", "output", "withdraw"))
    if not in_col or not dem_col:
        raise ValueError("buffer_store requires numeric inflow and demand columns (e.g. 'inflow (L/day), demand (L/day)')")
    inflows = num_cols[in_col]
    demands = num_cols[dem_col]
    n = len(inflows)
    if n < 3:
        raise ValueError("buffer_store needs at least 3 periods")
    if min(inflows) < 0.0 or min(demands) < 0.0:
        raise ValueError("inflow and demand values must be non-negative")
    flow_unit = units.get(in_col) or units.get(dem_col) or "units/day"
    if "/" not in flow_unit:
        flow_unit = f"{flow_unit}/day"
    period_unit = flow_unit.split("/", 1)[1].strip() or "day"
    conf = _confidence_from_fit(n)

    def mean_sd_recs(prefix: str, vals: Sequence[float]):
        m, s = _mean(vals), _sd(vals)
        se_m = s / math.sqrt(n)
        se_s = s / math.sqrt(2.0 * max(n - 1, 1))
        return [
            _rec(f"{prefix}_mean", flow_unit, m, max(0.0, m - _Z95 * se_m), m + _Z95 * se_m, source, conf,
                 f"sample mean over {n} periods (SE={se_m:.4g})"),
            _rec(f"{prefix}_sd", flow_unit, s, max(0.0, s - _Z95 * se_s), s + _Z95 * se_s, source, conf,
                 f"sample SD over {n} periods (approx SE={se_s:.4g})"),
        ]

    records = mean_sd_recs("inflow", inflows) + mean_sd_recs("demand", demands)
    still_needed = ["buffer_capacity", "added_capacity", "initial_level",
                    "holding_cost", "capacity_cost", "shortage_cost", "overflow_cost"]
    if 10 <= n <= 20000:
        records.append(_rec("periods", period_unit, float(n), float(n), float(n), source, "high",
                            "number of observed periods in CSV", kind="user_input", range_basis="none"))
    else:
        still_needed.insert(0, "periods")
    corr = _pearson(inflows, demands)
    notes = [f"Estimated inflow and demand means/SDs from {n} rows (units: {flow_unit})."]
    if corr is not None and abs(corr) >= 0.3:
        notes.append(f"Warning: inflow and demand correlate (r={corr:.2f}), whereas buffer_store assumes independent draws.")
    notes.append("Still supply storage capacity, added_capacity, initial_level, and cost parameters to simulate add_buffer.")
    return {
        "status": "fitted",
        "model": "buffer_store",
        "provenance": "computation",
        "records": records,
        "still_needed": still_needed,
        "diagnostics": {
            "n": n, "inflow_column": in_col, "demand_column": dem_col,
            "inflow_demand_correlation": round(corr, 4) if corr is not None else None,
        },
        "notes": notes,
    }


def _fit_queue(num_cols, str_cols, names, units, source: str) -> dict:
    keys = list(num_cols)
    ar_col = _find_col(keys, names, ("arrival rate", "lambda", "arr rate", "throughput", "rps"))
    sr_col = _find_col(keys, names, ("service rate", "mu", "svc rate"))
    ia_col = _find_col(keys, names, ("interarrival", "inter arrival", "iat"))
    st_col = _find_col(keys, names, ("service time", "processing time", "duration", "svc time"))
    ts_col = _find_col(keys, names, ("timestamp", "arrival time", "time"), exclude=("service", "inter", "response", "wait", "latency"))
    lat_col = _find_col(keys, names, ("latency", "response time", "wait time", "wait"))

    records: List[dict] = []
    diag: Dict[str, Any] = {}
    notes: List[str] = []
    rate_unit = "req/s"

    if ar_col and sr_col:
        ars, srs = num_cols[ar_col], num_cols[sr_col]
        if len(ars) < 2 or min(ars) <= 0.0 or min(srs) <= 0.0:
            raise ValueError("arrival_rate and service_rate columns must have >= 2 positive values")
        n = len(ars)
        rate_unit = units.get(ar_col) or units.get(sr_col) or "req/s"
        conf = _confidence_from_fit(n)
        for nm, vals in (("arrival_rate", ars), ("service_rate", srs)):
            m, s = _mean(vals), _sd(vals)
            se = s / math.sqrt(n)
            records.append(_rec(nm, rate_unit, m, max(1e-6, m - _Z95 * se), m + _Z95 * se, source, conf,
                                f"sample mean over {n} intervals (SE={se:.4g})"))
        diag.update(mode="direct_rates", n=n, arrival_column=ar_col, service_column=sr_col)
        notes.append(f"Averaged arrival_rate and service_rate directly across {n} rows.")
    elif st_col and (ia_col or ts_col):
        sts = num_cols[st_col]
        if len(sts) < 3 or min(sts) <= 0.0:
            raise ValueError("service_time column must have >= 3 positive values")
        n = len(sts)
        tu = units.get(st_col) or "s"
        rate_unit = f"req/{tu}"
        conf = _confidence_from_fit(n)
        ms, sds = _mean(sts), _sd(sts)
        mu = 1.0 / ms
        se_mu = sds / ((ms ** 2) * math.sqrt(n))
        cv_s = sds / ms if ms > 0 else 0.0
        if ia_col:
            ias = num_cols[ia_col]
            if min(ias) <= 0.0:
                raise ValueError("interarrival values must be positive")
            mia, sdia = _mean(ias), _sd(ias)
            lam = 1.0 / mia
            se_lam = sdia / ((mia ** 2) * math.sqrt(len(ias)))
            cv_a = sdia / mia if mia > 0 else 0.0
            mode = "interarrival_and_service_time"
            diag.update(interarrival_column=ia_col, interarrival_cv=round(cv_a, 4))
            if abs(cv_a - 1.0) > 0.35:
                notes.append(f"Note: interarrival CV={cv_a:.2f} (exponential/Poisson expects 1.0).")
        else:
            ts = sorted(num_cols[ts_col])
            span = ts[-1] - ts[0]
            if span <= 0.0:
                raise ValueError("timestamp column must span a positive interval")
            lam = (len(ts) - 1) / span
            se_lam = lam / math.sqrt(max(len(ts) - 1, 1))
            mode = "timestamp_and_service_time"
            diag.update(timestamp_column=ts_col, span=round(span, 6))
        if abs(cv_s - 1.0) > 0.35:
            notes.append(f"Note: service_time CV={cv_s:.2f} (exponential expects 1.0).")
        records.append(_rec("arrival_rate", rate_unit, lam, max(1e-6, lam - _Z95 * se_lam), lam + _Z95 * se_lam,
                            source, conf, f"estimated from {n} events ({mode})"))
        records.append(_rec("service_rate", rate_unit, mu, max(1e-6, mu - _Z95 * se_mu), mu + _Z95 * se_mu,
                            source, conf, f"1 / mean(service_time) from {n} events (CV={cv_s:.2f})"))
        diag.update(mode=mode, n=n, service_column=st_col, service_cv=round(cv_s, 4))
    else:
        raise ValueError("queue_service needs (arrival_rate, service_rate) OR (interarrival/timestamp, service_time) columns")

    if lat_col:
        lats = num_cols[lat_col]
        diag["observed_mean_latency"] = round(_mean(lats), 6)
        diag["observed_p95_latency"] = round(_percentile(lats, 0.95), 6)
        notes.append(f"Observed latency from '{lat_col}': mean={_mean(lats):.4g}, p95={_percentile(lats, 0.95):.4g}.")
    notes.append("Still supply servers, queue_capacity, retry_probability, timeout_threshold, and shed_threshold or added_servers.")
    return {
        "status": "fitted",
        "model": "queue_service",
        "provenance": "computation",
        "records": records,
        "still_needed": ["servers", "queue_capacity", "retry_probability", "timeout_threshold", "shed_threshold"],
        "diagnostics": diag,
        "notes": notes,
    }


def _fit_concave_curve(xs: Sequence[float], ys: Sequence[float]) -> Optional[Tuple[float, float, float, float]]:
    """Separable nonlinear least squares for U(x) = a * (1 - exp(-x / s)), returning (a, s, r2, rmse)."""
    xmax = max(xs)
    if xmax <= 0.0 or len(xs) < 3:
        return None

    def solve_a(s: float) -> Tuple[float, float, float, float]:
        basis = [1.0 - math.exp(-x / s) for x in xs]
        den = sum(b * b for b in basis)
        if den <= 1e-18:
            return 0.0, float("inf"), 0.0, float("inf")
        a = max(0.0, sum(b * y for b, y in zip(basis, ys)) / den)
        preds = [a * b for b in basis]
        ssr = sum((y - p) ** 2 for y, p in zip(ys, preds))
        r2, rmse = _r2_rmse(ys, preds)
        return a, ssr, r2, rmse

    lo = xmax * 0.05
    hi = xmax * 10.0
    grid = [lo * ((hi / lo) ** (i / 32.0)) for i in range(33)]
    scored = [(s, solve_a(s)[1]) for s in grid]
    s_best = min(scored, key=lambda p: p[1])[0]
    s_opt, _ = _golden_min(lambda s: solve_a(s)[1], max(lo, s_best * 0.4), min(hi, s_best * 2.5), iters=36)
    a, _, r2, rmse = solve_a(s_opt)
    if a <= 0.0:
        return None
    return a, s_opt, r2, rmse


def _fit_allocation(num_cols, str_cols, names, units, source: str) -> dict:
    keys = list(num_cols)
    spend_col = _find_col(keys, names, ("spend", "cost", "budget", "alloc", "invest"))
    gain_col = _find_col(keys, names, ("gain", "return", "benefit", "utility", "revenue", "signup", "output", "yield", "conversion"))
    chan_col = _find_col(list(str_cols), names, ("channel", "use", "campaign", "segment", "group", "name"))
    if not spend_col or not gain_col:
        raise ValueError("resource_allocation requires numeric spend and gain/return columns (optional channel column)")
    xs = num_cols[spend_col]
    ys = num_cols[gain_col]
    if len(xs) < 3 or min(xs) < 0.0 or max(xs) <= 0.0:
        raise ValueError("resource_allocation needs >= 3 rows with non-negative spend")
    spend_unit = units.get(spend_col) or "USD"
    gain_unit = units.get(gain_col) or "points"

    per_channel: List[Tuple[str, float, float, float, float]] = []
    if chan_col:
        groups: Dict[str, Tuple[List[float], List[float]]] = {}
        for ch, x, y in zip(str_cols[chan_col], xs, ys):
            if ch:
                gx, gy = groups.setdefault(ch, ([], []))
                gx.append(x)
                gy.append(y)
        for ch, (gx, gy) in groups.items():
            if len(gx) >= 3:
                res = _fit_concave_curve(gx, gy)
                if res is not None:
                    per_channel.append((ch, *res))

    if len(per_channel) >= 2:
        per_channel.sort(key=lambda r: -r[1])
        k_ch = len(per_channel)
        top_a = per_channel[0][1]
        s_vals = [r[2] for r in per_channel]
        sat_s = _mean(s_vals)
        sat_sd = _sd(s_vals)
        log_as = [math.log(max(r[1], 1e-9)) for r in per_channel]
        ols = _ols(list(range(k_ch)), log_as)
        raw_decay = math.exp(ols[0]) if ols is not None else 0.7
        decay = max(0.1, min(0.95, raw_decay))
        r2 = _mean([r[3] for r in per_channel])
        rmse = _mean([r[4] for r in per_channel])
        conf = _confidence_from_fit(len(xs), r2)
        se_s = sat_sd / math.sqrt(k_ch) if k_ch >= 2 else sat_s * 0.1
        decay_lo = max(0.1, decay - 0.1)
        decay_hi = min(0.95, decay + 0.1)
        records = [
            _rec("num_uses", "uses", float(min(20, max(2, k_ch))), float(min(20, max(2, k_ch))),
                 float(min(20, max(2, k_ch))), source, "high",
                 f"{k_ch} fitted channels from '{chan_col}'", kind="user_input", range_basis="none"),
            _rec("top_marginal_gain", gain_unit, top_a, max(1e-6, top_a - _Z95 * rmse), top_a + _Z95 * rmse,
                 source, conf, f"top channel '{per_channel[0][0]}' asymptotic gain (mean R^2={r2:.4f})"),
            _rec("decay_ratio", "-", decay, decay_lo, decay_hi, source, conf,
                 f"geometric decay across {k_ch} ranked channels (raw={raw_decay:.3f})"),
            _rec("saturation_scale", spend_unit, sat_s, max(1e-6, sat_s - _Z95 * se_s), sat_s + _Z95 * se_s,
                 source, conf, f"mean fitted saturation scale across {k_ch} channels"),
        ]
        diag = {"n": len(xs), "channels_fitted": k_ch, "r_squared": round(r2, 6), "rmse": round(rmse, 6),
                "total_observed_spend": round(sum(xs), 4),
                "per_channel": [{"channel": r[0], "gain": round(r[1], 4), "scale": round(r[2], 4), "r_squared": round(r[3], 4)}
                                for r in per_channel]}
        still_needed = ["budget"]
        notes = [f"Fitted diminishing-returns curves U(x)=a(1-exp(-x/s)) for {k_ch} channels (mean R^2={r2:.4f}).",
                 "Supply budget to run the allocate_resources simulation."]
    else:
        fit = _fit_concave_curve(xs, ys)
        if fit is None:
            raise ValueError("could not fit a concave diminishing-returns curve to spend/gain data")
        a, s_opt, r2, rmse = fit
        conf = _confidence_from_fit(len(xs), r2)
        records = [
            _rec("top_marginal_gain", gain_unit, a, max(1e-6, a - _Z95 * rmse), a + _Z95 * rmse,
                 source, conf, f"pooled concave fit U(x)=a(1-exp(-x/s)), R^2={r2:.4f}"),
            _rec("saturation_scale", spend_unit, s_opt, max(1e-6, s_opt * 0.85), s_opt * 1.15,
                 source, conf, f"pooled saturation scale across {len(xs)} rows"),
        ]
        diag = {"n": len(xs), "channels_fitted": 1, "r_squared": round(r2, 6), "rmse": round(rmse, 6),
                "total_observed_spend": round(sum(xs), 4)}
        still_needed = ["budget", "num_uses", "decay_ratio"]
        notes = [f"Fitted pooled diminishing-returns curve (R^2={r2:.4f}, RMSE={rmse:.4g} {gain_unit}).",
                 "Supply budget, num_uses, and decay_ratio (or add a channel column with >=3 rows per channel) to simulate."]
    return {
        "status": "fitted",
        "model": "resource_allocation",
        "provenance": "computation",
        "records": records,
        "still_needed": still_needed,
        "diagnostics": diag,
        "notes": notes,
    }


def _detect_model(num_cols, str_cols, names) -> Optional[str]:
    keys = list(num_cols)
    if _find_col(keys, names, ("temperature", "temp", "degc", "celsius"), exclude=("ambient",)) and \
            _find_col(keys, names, ("time", "t", "elapsed", "minute", "min", "second", "sec", "hour"), exclude=("temp",)):
        return "newton_cooling"
    if _find_col(keys, names, ("inflow", "supply", "deliver", "receipt")) and \
            _find_col(keys, names, ("demand", "outflow", "usage", "consumption", "withdraw")):
        return "buffer_store"
    if (_find_col(keys, names, ("arrival rate", "lambda", "rps")) and _find_col(keys, names, ("service rate", "mu"))) or \
            (_find_col(keys, names, ("service time", "processing time", "svc time")) and
             _find_col(keys, names, ("interarrival", "inter arrival", "iat", "timestamp", "arrival time", "time"), exclude=("service", "wait", "latency"))):
        return "queue_service"
    if _find_col(keys, names, ("spend", "cost", "budget", "alloc", "invest")) and \
            _find_col(keys, names, ("gain", "return", "benefit", "utility", "revenue", "signup", "output", "yield", "conversion")):
        return "resource_allocation"
    return None


def fit_csv(csv_text: str, model: Optional[str] = None, ambient_temp: Optional[float] = None,
            source: str = "uploaded CSV") -> dict:
    """Auto-detect (or use `model`) and fit ParameterRecords from measured CSV data."""
    if model is not None and model not in SUPPORTED_FIT_MODELS:
        raise ValueError(f"model must be one of {SUPPORTED_FIT_MODELS}")
    if ambient_temp is not None:
        if isinstance(ambient_temp, bool) or not math.isfinite(float(ambient_temp)):
            raise ValueError("ambient_temp must be a finite number")
        ambient_temp = float(ambient_temp)
    _, num_cols, str_cols, names, units = parse_csv_table(csv_text)
    chosen = model or _detect_model(num_cols, str_cols, names)
    if chosen is None:
        return {
            "status": "no_model_matched",
            "model": None,
            "provenance": "computation",
            "records": [],
            "still_needed": list(SUPPORTED_FIT_MODELS),
            "diagnostics": {"numeric_columns": list(num_cols), "text_columns": list(str_cols)},
            "notes": [
                "Could not identify a supported fitted model from the CSV headers. "
                f"Supported: {', '.join(SUPPORTED_FIT_MODELS)}."
            ],
        }
    if chosen == "newton_cooling":
        return _fit_cooling(num_cols, str_cols, names, units, source, ambient_temp=ambient_temp)
    if chosen == "buffer_store":
        return _fit_buffer(num_cols, str_cols, names, units, source)
    if chosen == "queue_service":
        return _fit_queue(num_cols, str_cols, names, units, source)
    return _fit_allocation(num_cols, str_cols, names, units, source)
