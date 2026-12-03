"""Runners for the general fitted models (flow network, buffer store, feedback control, Newton cooling). Stdlib only.

Every input is read from params with params[key]: these runners have no physical defaults, so a missing parameter is a
KeyError, never a silently assumed value. Randomness comes only from random.Random(seed), and every arm of a model draws
the same random numbers in the same order, so a baseline and a proposed run with one seed see the same disturbances.
"""
from __future__ import annotations

import heapq
import math
import random
from collections import deque
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .runners import runner

# ------------------------------------------------------------------ max flow (Edmonds-Karp on float capacities)


class FlowNet:
    """Directed residual network. Arc i and its reverse are i and i ^ 1."""

    def __init__(self, n: int):
        self.n = n
        self.adj: List[List[int]] = [[] for _ in range(n)]
        self.to: List[int] = []
        self.cap: List[float] = []

    def add(self, a: int, b: int, c: float) -> int:
        i = len(self.to)
        self.adj[a].append(i)
        self.to.append(b)
        self.cap.append(float(c))
        self.adj[b].append(i + 1)
        self.to.append(a)
        self.cap.append(0.0)
        return i

    def max_flow(self, s: int, t: int, eps: float = 1e-12) -> Tuple[float, set]:
        """Returns (flow value, set of nodes reachable from s in the final residual network = source side of a min cut)."""
        flow = 0.0
        while True:
            par = [-1] * self.n
            par[s] = -2
            q = deque([s])
            while q and par[t] == -1:
                v = q.popleft()
                for i in self.adj[v]:
                    w = self.to[i]
                    if par[w] == -1 and self.cap[i] > eps:
                        par[w] = i
                        q.append(w)
            if par[t] == -1:
                break
            b, w = math.inf, t
            while w != s:
                i = par[w]
                b = min(b, self.cap[i])
                w = self.to[i ^ 1]
            w = t
            while w != s:
                i = par[w]
                self.cap[i] -= b
                self.cap[i ^ 1] += b
                w = self.to[i ^ 1]
            flow += b
        reach, q = {s}, deque([s])
        while q:
            v = q.popleft()
            for i in self.adj[v]:
                w = self.to[i]
                if w not in reach and self.cap[i] > eps:
                    reach.add(w)
                    q.append(w)
        return flow, reach


def _arcs(params: dict, include_proposed: bool, removed: Optional[str] = None):
    """(node index, terminal arcs, edge arcs). Terminal arcs carry supply and demand limits, edge arcs carry capacities."""
    nodes = params["nodes"]
    idx = {n["id"]: k for k, n in enumerate(nodes)}
    S, T = len(nodes), len(nodes) + 1
    term = []
    for n in nodes:
        if n["type"] == "source":
            term.append((S, idx[n["id"]], float(params["supply:" + n["id"]])))
        elif n["type"] == "sink":
            term.append((idx[n["id"]], T, float(params["demand:" + n["id"]])))
    edges = []
    for e in params["edges"]:
        if (e.get("proposed") and not include_proposed) or e["id"] == removed:
            continue
        c = float(params["edge:" + e["id"]])
        edges.append((e["id"], idx[e["from"]], idx[e["to"]], c))
        if e.get("bidirectional"):
            edges.append((e["id"], idx[e["to"]], idx[e["from"]], c))
    return S, T, term, edges


def _solve(S: int, T: int, n: int, term, edges, scale: float) -> Tuple[float, set]:
    net = FlowNet(n)
    for a, b, c in term:
        net.add(a, b, c)
    for _, a, b, c in edges:
        net.add(a, b, scale * c)
    return net.max_flow(S, T)


def network_service(params: dict, include_proposed: bool) -> Dict[str, Any]:
    """Max flow from supplies to demands over the edge capacities, the smallest peak edge utilisation that still serves
    what the network can serve, and the worst single-edge outage. See the 'flow_network_service' limitation text."""
    S, T, term, edges = _arcs(params, include_proposed)
    n = len(params["nodes"]) + 2
    demand = sum(c for a, b, c in term if b == T)
    if demand <= 0:
        raise ValueError("total demand must be positive")
    big = sum(c for _, _, c in term) + 1.0
    target, _ = _solve(S, T, n, term, [(i, a, b, big) for i, a, b, _ in edges], 1.0)  # edge capacities unlimited
    delivered, _ = _solve(S, T, n, term, edges, 1.0)
    tol = 1e-9 * max(1.0, target)
    # Smallest u such that max flow with every edge capacity scaled by u reaches `target`. maxflow(u) is the minimum of
    # the cut lines u * c_edges(K) + c_terminal(K), so it is concave and piecewise linear. Newton steps from u = 0 along
    # the current min cut line approach the answer from below and stop at it after finitely many cuts.
    u, bottleneck = 0.0, []
    if target > tol:
        for _ in range(200):
            f, reach = _solve(S, T, n, term, edges, u)
            if f >= target - tol:
                break
            ce = sum(c for _, a, b, c in edges if a in reach and b not in reach)
            ct = sum(c for a, b, c in term if a in reach and b not in reach)
            if ce <= 0:
                raise ValueError("internal error: cut without edges below the unlimited-capacity flow")
            u_new = (target - ct) / ce
            bottleneck = sorted({i for i, a, b, _ in edges if a in reach and b not in reach})
            if u_new <= u * (1 + 1e-12):
                break
            u = u_new
        else:
            raise ValueError("load factor did not converge")
    outages = []
    for eid in sorted({i for i, _, _, _ in edges}):
        S2, T2, term2, edges2 = _arcs(params, include_proposed, removed=eid)
        f, _ = _solve(S2, T2, n, term2, edges2, 1.0)
        outages.append(max(0.0, (demand - f) / demand))
    unmet = max(0.0, (demand - delivered) / demand)
    return {"unmet_demand_fraction": unmet if unmet > 1e-12 else 0.0,
            "delivered_fraction": min(1.0, delivered / demand),
            "max_deliverable_fraction": min(1.0, target / demand),
            "load_factor": u,
            "n1_worst_unmet_fraction": max(outages) if outages else unmet,
            "n1_mean_unmet_fraction": (sum(outages) / len(outages)) if outages else unmet,
            "edges_in_service": len({i for i, _, _, _ in edges}),
            "bottleneck_edge_ids": bottleneck}


@runner("flow_network_service",
        "Static single-commodity network flow: supplies, demands and edge capacities from the problem's network table. "
        "load_factor is the smallest peak edge utilisation (flow over capacity) with which the network can still serve the "
        "demand it can serve with unlimited edge capacity; above 1 means some edge must exceed its rating. Flow is routed "
        "freely: no pressure or head loss, no pump curves, no time variation of demand, no storage and no costs.")
def _flow_network(params: dict, seed: int) -> Dict[str, Any]:
    arm = params["arm"]
    if arm not in ("baseline", "proposed"):
        raise ValueError("arm must be baseline or proposed")
    return network_service(params, include_proposed=arm == "proposed")


# ------------------------------------------------------------------ buffer store


@runner("buffer_store",
        "Discrete-period store between a supply stream and a demand stream. Per period, inflow and demand are independent "
        "normal draws truncated at zero (no autocorrelation, seasonality or trend); within a period inflow and demand are "
        "netted before the capacity limit applies; demand that cannot be met is lost (not backlogged) and inflow that does "
        "not fit is lost. The store is passive: no ordering, production control or perishability.")
def _buffer(params: dict, seed: int) -> Dict[str, Any]:
    rng = random.Random(seed)
    arm = params["arm"]
    if arm not in ("baseline", "proposed"):
        raise ValueError("arm must be baseline or proposed")
    n = int(round(params["periods"]))
    if n < 1:
        raise ValueError("periods must be at least 1")
    cap = float(params["buffer_capacity"]) + (float(params["added_capacity"]) if arm == "proposed" else 0.0)
    level = min(float(params["initial_level"]), cap)
    mi, si, md, sd = (float(params[k]) for k in ("inflow_mean", "inflow_sd", "demand_mean", "demand_sd"))
    tot_in = tot_dem = tot_short = tot_over = tot_served = level_sum = 0.0
    for _ in range(n):
        a = max(0.0, rng.gauss(mi, si))  # both draws are always made so every arm sees the same sequence
        b = max(0.0, rng.gauss(md, sd))
        level += a
        served = min(level, b)
        level -= served
        over = max(0.0, level - cap)
        level -= over
        tot_in += a
        tot_dem += b
        tot_served += served
        tot_short += b - served
        tot_over += over
        level_sum += level
    mean_level = level_sum / n
    cost = (params["holding_cost"] * mean_level + params["capacity_cost"] * cap
            + params["shortage_cost"] * tot_short / n + params["overflow_cost"] * tot_over / n)
    return {"shortfall_fraction": tot_short / tot_dem if tot_dem > 0 else 0.0,
            "overflow_fraction": tot_over / tot_in if tot_in > 0 else 0.0,
            "shortfall_per_period": tot_short / n, "overflow_per_period": tot_over / n,
            "mean_level": mean_level, "cost_per_period": cost, "capacity": cap,
            "realised_inflow_mean": tot_in / n, "realised_demand_mean": tot_dem / n, "final_level": level}


# ------------------------------------------------------------------ feedback control


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def expm(m: List[List[float]]) -> List[List[float]]:
    """Matrix exponential by scaling and squaring with a 24 term Taylor series (small dense matrices)."""
    n = len(m)
    norm = max(sum(abs(x) for x in row) for row in m) or 0.0
    s = max(0, int(math.ceil(math.log2(norm))) + 1) if norm > 0.5 else 0
    a = [[x / (2 ** s) for x in row] for row in m]
    res = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    term = [row[:] for row in res]
    for k in range(1, 25):
        term = [[x / k for x in row] for row in _matmul(term, a)]
        res = [[res[i][j] + term[i][j] for j in range(n)] for i in range(n)]
    for _ in range(s):
        res = _matmul(res, res)
    return res


def discretise(time_constant: float, second_time_constant: Optional[float], dt: float):
    """Exact zero-order-hold discretisation of one lag, or two lags in series, with unit steady-state gain from the
    combined input v to the output. Returns (Phi, Gamma) with x[k+1] = Phi x[k] + Gamma v[k] and y = last state."""
    t1 = float(time_constant)
    if second_time_constant is None:
        a = math.exp(-dt / t1)
        return [[a]], [1.0 - a]
    t2 = float(second_time_constant)
    # x1' = (-x1 + v)/t1, x2' = (x1 - x2)/t2; augmented [[A, B], [0, 0]] gives Phi and Gamma in one exponential
    aug = [[-1.0 / t1 * dt, 0.0, 1.0 / t1 * dt], [1.0 / t2 * dt, -1.0 / t2 * dt, 0.0], [0.0, 0.0, 0.0]]
    e = expm(aug)
    return [[e[0][0], e[0][1]], [e[1][0], e[1][1]]], [e[0][2], e[1][2]]


def simc_pi(gain: float, time_constant: float, dead_time: float, dt: float,
            second_time_constant: Optional[float] = None) -> Dict[str, float]:
    """SIMC PI tuning (Skogestad, J. Process Control 13 (2003) 291-309) with the recommended tau_c = theta.
    A second lag is folded in with Skogestad's half rule. Half a sample is added to the delay for the sample and hold."""
    t1, theta = float(time_constant), float(dead_time) + dt / 2.0
    if second_time_constant is not None:
        t1 += second_time_constant / 2.0
        theta += second_time_constant / 2.0
    tc = theta
    return {"kc": t1 / (gain * (tc + theta)), "ti": min(t1, 4.0 * (tc + theta)), "tau_c": tc,
            "effective_time_constant": t1, "effective_dead_time": theta}


DIVERGED = 1e6  # output magnitude (in multiples of the disturbance or the step) treated as unstable


def _simulate(params: dict, mode: str, rng: Optional[random.Random], step: bool) -> Dict[str, float]:
    K = float(params["plant_gain"])
    Kd = float(params["design_gain"])
    dt = float(params["sample_time"])
    n = int(round(float(params["horizon"]) / dt))
    nd = int(round(float(params["dead_time"]) / dt))
    tau2 = params.get("second_time_constant")  # optional by design: present only for a two-lag plant
    phi_m, gam = discretise(params["time_constant"], tau2, dt)
    x = [0.0] * len(gam)
    sw = 0.0 if step else float(params["disturbance_sd"])
    sm = float(params["measurement_noise_sd"]) if (mode in ("pi", "p") and not step) else 0.0
    sf = float(params["disturbance_measurement_sd"]) if (mode == "feedforward" and not step) else 0.0
    phi = math.exp(-dt / float(params["disturbance_time_constant"])) if not step else 0.0
    w = rng.gauss(0.0, sw) if rng is not None else 0.0
    r = 1.0 if step else 0.0
    kc = float(params["kc"]) if mode in ("pi", "p") else None
    ti = float(params["ti"]) if mode == "pi" else None
    hist = deque([0.0] * nd)
    integ = 0.0
    ys, us = [], []
    cap = DIVERGED * max(1.0, sw)
    stable = True
    for _ in range(n):
        e_meas = rng.gauss(0.0, 1.0) if rng is not None else 0.0
        e_ff = rng.gauss(0.0, 1.0) if rng is not None else 0.0
        e_w = rng.gauss(0.0, 1.0) if rng is not None else 0.0
        y = x[-1]
        ym = y + sm * e_meas
        if mode == "open":
            u = r / Kd
        elif mode == "feedforward":
            u = r / Kd - (w + sf * e_ff) / Kd
        elif mode in ("pi", "p"):
            err = r - ym
            if mode == "pi":
                integ += err * dt
                u = kc * (err + integ / ti)
            else:
                u = kc * err
        else:
            raise ValueError("mode must be open, feedforward, pi or p")
        hist.append(u)
        v = K * hist.popleft() + w
        x = [sum(phi_m[i][j] * x[j] for j in range(len(x))) + gam[i] * v for i in range(len(x))]
        ys.append(x[-1])
        us.append(u)
        if not math.isfinite(x[-1]) or abs(x[-1]) > cap:
            stable = False
            break
        w = phi * w + math.sqrt(max(0.0, 1.0 - phi * phi)) * sw * e_w
    if not stable:
        ys += [cap] * (n - len(ys))
        us += [0.0] * (n - len(us))
        ys = [min(cap, abs(v)) if math.isfinite(v) else cap for v in ys]
    return {"y": ys, "u": us, "stable": stable, "n": n, "dt": dt, "r": r}


def _clean(x: float) -> float:
    return 0.0 if abs(x) < 1e-9 else x


@runner("feedback_control",
        "Linear plant with one lag, or two lags in series, plus dead time, discretised exactly with a zero-order hold at the "
        "given sample time; dead time is rounded to whole samples. The disturbance is AR(1) in output units entering with "
        "the control input (it moves the output through the same lag), with the given standard deviation and correlation "
        "time; measurement noise is white. No actuator limits, no nonlinearity, no parameter drift during a run. "
        "Overshoot and settling time come from a separate noise-free unit setpoint step.")
def _feedback_control(params: dict, seed: int) -> Dict[str, Any]:
    mode = params["mode"]
    reg = _simulate(params, mode, random.Random(seed), step=False)
    stp = _simulate(params, mode, None, step=True)
    ys, us, n, dt = reg["y"], reg["u"], reg["n"], reg["dt"]
    rms = math.sqrt(sum(y * y for y in ys) / n)
    sy = stp["y"]
    band = 0.02
    # sy[k] is the output at time (k + 1) * dt. Settling time: time of the first sample from which every later
    # sample stays within 2 percent of the setpoint.
    first_in = 0
    for k in range(n - 1, -1, -1):
        if abs(sy[k] - 1.0) > band:
            first_in = k + 1
            break
    settled = abs(sy[-1] - 1.0) <= band and stp["stable"]
    return {"rms_error": rms, "max_abs_error": max(abs(y) for y in ys),
            "rms_control": math.sqrt(sum(u * u for u in us) / n),
            "overshoot": max(0.0, max(sy) - 1.0) if stp["stable"] else DIVERGED,
            "settling_time": ((first_in + 1) * dt) if settled else n * dt,
            "settled_within_horizon": 1.0 if settled else 0.0,
            "steady_state_error": _clean(abs(1.0 - sy[-1])) if stp["stable"] else DIVERGED,
            "stable": 1.0 if (reg["stable"] and stp["stable"]) else 0.0}


# ------------------------------------------------------------------ Newton cooling of one object
def cooling_curve(initial_temp: float, ambient_temp: float, rate: float, duration: float, step: float) -> List[float]:
    """Temperatures at t = 0, step, 2 step, ... from dT/dt = -rate (T - ambient), integrated with classical RK4.
    The exact solution is ambient + (initial - ambient) exp(-rate t); tests compare the two."""
    n = int(round(duration / step))
    T = float(initial_temp)
    out = [T]
    f = lambda x: -rate * (x - ambient_temp)
    for _ in range(n):
        k1 = f(T)
        k2 = f(T + 0.5 * step * k1)
        k3 = f(T + 0.5 * step * k2)
        k4 = f(T + step * k3)
        T += step / 6.0 * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
        out.append(T)
    return out


@runner("newton_cooling",
        "One lumped object that loses heat to constant surroundings in proportion to the temperature difference (Newton's "
        "law of cooling), integrated with fourth-order Runge-Kutta at the given step. The proposed arm adds a second "
        "heat-loss rate to the present one. Time to the target is found by linear interpolation inside the step that "
        "crosses it. No evaporation, radiation or convection that changes with temperature, no heat stored in the cup, "
        "no stirring or mixing; the surroundings do not warm up.")
def _newton_cooling(params: dict, seed: int) -> Dict[str, Any]:
    arm = params["arm"]
    if arm not in ("baseline", "proposed"):
        raise ValueError("arm must be baseline or proposed")
    rate = float(params["cooling_rate"]) + (float(params["added_cooling_rate"]) if arm == "proposed" else 0.0)
    dt = float(params["sim_step"])
    target = float(params["target_temp"])
    curve = cooling_curve(params["initial_temp"], params["ambient_temp"], rate, params["sim_duration"], dt)
    t_hit = None
    if curve[0] <= target:
        t_hit = 0.0
    else:
        for k in range(1, len(curve)):
            if curve[k] <= target:
                t_hit = (k - 1 + (curve[k - 1] - target) / (curve[k - 1] - curve[k])) * dt
                break
    return {"time_to_target": t_hit if t_hit is not None else (len(curve) - 1) * dt,
            "reached_target": 1.0 if t_hit is not None else 0.0,
            "final_temp": curve[-1], "total_rate": rate}


# ------------------------------------------------------------------ queue service with retry amplification
def simulate_queue_service(params: dict, seed: int, with_trace: bool = False) -> Dict[str, Any]:
    """Discrete-event M/M/c/K queue with timeout-driven retry amplification and optional admission shedding.

    Both arms use common random numbers for external arrivals, service work and per-attempt retry coin flips.
    """
    rng = random.Random(seed)
    arm = params["arm"]
    if arm not in ("baseline", "proposed"):
        raise ValueError("arm must be baseline or proposed")
    mode = params.get("mode", "shed")
    lam = float(params["arrival_rate"])
    mu = float(params["service_rate"])
    c_base = int(round(params["servers"]))
    c_add = int(round(params.get("added_servers", 0))) if (arm == "proposed" and mode == "scale") else 0
    c = c_base + c_add
    cap = int(round(params["queue_capacity"]))
    p_retry = float(params["retry_probability"])
    timeout = float(params["timeout_threshold"])
    shed_cap = int(round(params["shed_threshold"])) if mode == "shed" else cap
    limit = min(cap, shed_cap) if (arm == "proposed" and mode == "shed") else cap
    n_jobs = int(round(params.get("jobs", 600)))
    max_retries = 3
    if c < 1 or cap < 1 or lam <= 0 or mu <= 0 or timeout <= 0:
        raise ValueError("invalid queue_service parameters")

    # Pre-generate common random streams so baseline and proposed see identical external demand
    t_acc = 0.0
    ext = []
    retry_draws = []
    for _ in range(n_jobs):
        t_acc += rng.expovariate(lam)
        ext.append((t_acc, rng.expovariate(1.0)))
        retry_draws.append([(rng.random(), rng.random()) for _ in range(max_retries)])

    events: List[Tuple[float, int, int, int, float]] = []
    seq = 0
    for idx, (arr, work) in enumerate(ext):
        heapq.heappush(events, (arr, seq, idx, 0, work))
        seq += 1

    free_at = [0.0] * c
    active_ends: List[float] = []
    latencies: List[float] = []
    samples_t: List[Tuple[float, float, int]] = []
    goodput_ids = set()
    shed_attempts = timeout_attempts = total_attempts = 0
    busy = 0.0
    backoff_unit = max(0.05, 0.25 * timeout)

    while events:
        t, _, jid, attempt, work_u = heapq.heappop(events)
        total_attempts += 1
        while active_ends and active_ends[0] <= t:
            heapq.heappop(active_ends)
        if len(active_ends) >= limit:
            shed_attempts += 1
            if attempt < max_retries:
                u_r, u_b = retry_draws[jid][attempt]
                eff_p = 0.15 * p_retry if (arm == "proposed" and mode == "shed") else p_retry
                if u_r < eff_p:
                    delay = backoff_unit * (1.0 + u_b) if (arm == "proposed" and mode == "shed") else 0.1 * timeout * (0.5 + u_b)
                    heapq.heappush(events, (t + delay, seq, jid, attempt + 1, work_u))
                    seq += 1
            if with_trace:
                samples_t.append((t, timeout, len(active_ends)))
            continue
        k = min(range(c), key=lambda i: (free_at[i], i))
        start = max(t, free_at[k])
        svc = work_u / mu
        finish = start + svc
        sojourn = finish - t
        free_at[k] = finish
        heapq.heappush(active_ends, finish)
        busy += svc
        latencies.append(sojourn)
        if with_trace:
            samples_t.append((t, sojourn, len(active_ends)))
        if sojourn > timeout:
            timeout_attempts += 1
            if attempt < max_retries:
                u_r, u_b = retry_draws[jid][attempt]
                if u_r < p_retry:
                    heapq.heappush(events, (t + timeout + 0.1 * timeout * (0.5 + u_b), seq, jid, attempt + 1, work_u))
                    seq += 1
        else:
            goodput_ids.add(jid)

    horizon = max(free_at) if free_at else 1.0
    lat_sorted = sorted(latencies)
    p95 = lat_sorted[int(0.95 * (len(lat_sorted) - 1))] if lat_sorted else timeout
    mean_lat = sum(latencies) / len(latencies) if latencies else timeout
    out: Dict[str, Any] = {
        "p95_latency": p95,
        "mean_latency": mean_lat,
        "goodput_fraction": len(goodput_ids) / n_jobs,
        "drop_fraction": shed_attempts / max(total_attempts, 1),
        "timeout_fraction": timeout_attempts / max(len(latencies), 1),
        "retry_amplification": total_attempts / n_jobs,
        "utilization": min(1.0, busy / (c * horizon)) if horizon > 0 else 0.0,
    }
    if with_trace:
        out["_trace"] = samples_t
    return out


@runner("queue_service",
        "Discrete-event M/M/c/K queue with exponential inter-arrivals and service, timeout-driven client retries (up to 3), "
        "and either admission load-shedding (damped fast-fail retries at 0.15x retry_probability with backoff) or added servers. "
        "Exponential times and fixed retry rules simplify real traffic bursts and client backoff.")
def _queue_service(params: dict, seed: int) -> Dict[str, Any]:
    return simulate_queue_service(params, seed, with_trace=False)


# ------------------------------------------------------------------ diminishing-returns resource allocation
def simulate_resource_allocation(params: dict, seed: int, with_trace: bool = False) -> Dict[str, Any]:
    """Concave utility allocation across N uses: U_i(x) = g_i * (1 - exp(-x / s_i)). Deterministic given params."""
    arm = params["arm"]
    if arm not in ("baseline", "proposed"):
        raise ValueError("arm must be baseline or proposed")
    budget = float(params["budget"])
    n = int(round(params["num_uses"]))
    g0 = float(params["top_marginal_gain"])
    r = float(params["decay_ratio"])
    s0 = float(params["saturation_scale"])
    if n < 2 or budget <= 0 or g0 <= 0 or s0 <= 0 or not (0.05 <= r <= 0.99):
        raise ValueError("invalid resource_allocation parameters")
    gains = [g0 * (r ** i) for i in range(n)]
    scales = [s0 * (1.0 + 0.15 * i) for i in range(n)]
    util = lambda i, x: gains[i] * (1.0 - math.exp(-x / scales[i]))
    if arm == "baseline":
        alloc = [budget / n] * n
    else:
        steps = 1000
        step = budget / steps
        alloc = [0.0] * n
        for _ in range(steps):
            best_i = max(range(n), key=lambda k: (util(k, alloc[k] + step) - util(k, alloc[k]), -k))
            alloc[best_i] += step
    utilities = [util(i, alloc[i]) for i in range(n)]
    total = sum(utilities)
    max_possible = sum(gains)
    out: Dict[str, Any] = {
        "total_utility": total,
        "efficiency_ratio": total / max_possible if max_possible > 0 else 0.0,
        "top_use_share": max(alloc) / budget if budget > 0 else 0.0,
    }
    if with_trace:
        out["_alloc"] = alloc
        out["_utilities"] = utilities
    return out


@runner("resource_allocation_fitted",
        "Deterministic concave diminishing-returns allocation across N competing uses: U_i(x) = g_i * (1 - exp(-x / s_i)) "
        "with geometrically decaying gains g_i = top_marginal_gain * decay_ratio^i. Equal split versus greedy marginal "
        "allocation. Real benefit curves may interact or have discrete steps.")
def _resource_allocation_fitted(params: dict, seed: int) -> Dict[str, Any]:
    return simulate_resource_allocation(params, seed, with_trace=False)
