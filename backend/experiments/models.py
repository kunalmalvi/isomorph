"""Problem-specific (fitted) simulation models and how a problem selects one. Stdlib only.

A hypothesis is only simulated when a model family fits the problem: every parameter the family needs is supplied
for THIS problem, as a labelled ParameterRecord (with source, range and confidence), as a numeric variable the user
stated, or (flow network) as a network table of nodes, edges and capacities. Selection looks only at the supplied
parameter names, units, values and categorical choices, never at the problem wording. When nothing fits, no simulation
is run and the result says which model and which parameters would be needed. Nothing is filled in with defaults.

Families and the transformation concept types they can test:
    strip_rolling          close_feedback_loop, add_sensing, distribute_load
    flow_network           distribute_load (add a redundant path or link that the network table marks as proposed)
    buffer_store           add_buffer (the present store versus the store with the added capacity)
    feedback_control       close_feedback_loop (open loop versus PI), add_sensing (open loop versus disturbance feedforward)
    newton_cooling         add_dissipation_path (the present heat loss versus the present loss plus an added loss path)
    queue_service          add_overload_protection (admission shedding), distribute_load (parallel servers)
    resource_allocation    allocate_resources (equal split versus marginal-value allocation)

Parameter input format (run input `parameters`, `investigate(parameters=...)`):
    {"records": [ParameterRecord dicts], "categorical": {"material": ["copper", "silver"]},
     "network": {"unit": "ML/day", "nodes": [...], "edges": [...]}, "note": "optional text shown with the parameters"}
The first categorical value is the primary scenario. Every listed value is analysed in the sensitivity step.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .fitted_runners import simc_pi
from .parameters import ParameterRecord
from .runners import MATERIALS

MAX_CATEGORICAL_VALUES = 4
MAX_RECORDS = 100
MAX_NODES = 30
MAX_EDGES = 60
MAX_NOTE = 500
STR_LIMITS = {"name": 80, "unit": 40, "source": 500, "notes": 1000, "verification": 80}
ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}")

# What a fitted model for each idea would have to describe, when no registered family covers it for this problem.
GENERIC_NEEDS: Dict[str, str] = {
    "close_feedback_loop": ("a dynamic model of the controlled output: how the adjustable input moves it (gain and delay), "
                            "the size and persistence of the disturbances, and the measurement noise and delay"),
    "add_sensing": ("a model linking a measurable upstream disturbance to the output, with the lead time and accuracy of "
                    "that measurement"),
    "add_buffer": ("measured inflow and outflow rates over time (or their distributions), the current storage capacity "
                   "and what a larger store costs"),
    "add_overload_protection": "the limit of the stressed quantity, the distribution of its peaks and how the limiting element responds",
    "add_dissipation_path": "inertia, stiffness and present damping of the oscillating quantity, or its measured step response",
    "distribute_load": "the load on the single path, the capacity of each candidate path and how load splits between paths",
    "allocate_resources": "the total budget and a measured or estimated benefit curve for each competing use",
}


@dataclass(frozen=True)
class ParamSpec:
    """What a model needs from one parameter record. Checked when parameters are parsed (server trust boundary)."""
    name: str
    label: str
    unit_hint: str
    example_unit: str = ""
    minimum: Optional[float] = None
    min_inclusive: bool = True
    maximum: Optional[float] = None
    max_inclusive: bool = True
    unit_required: bool = True
    fixed: bool = False      # a simulation setting, not uncertain: low must equal high
    integer: bool = False
    nonzero: bool = False    # the whole range must have one sign (a gain whose sign is unknown cannot be tuned for)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Plan:
    """One baseline-versus-proposed experiment a model family offers for a concept type."""
    concept_type: str
    kind: str
    metric: str
    direction: str
    needs: Tuple[str, ...]
    baseline: Dict[str, Any]
    proposed: Dict[str, Any]
    notes: Tuple[str, ...] = ()
    deterministic: bool = False
    mc_samples: int = 200
    # (metric, op, record name or literal) evaluated per arm and sample; a record name is replaced by its nominal
    criteria: Tuple[Tuple[str, str, Any], ...] = ()
    optional: Tuple[str, ...] = ()  # records used when present (for criteria or an optional model element)
    arm_labels: Tuple[str, str] = ("baseline", "proposed")


@dataclass
class ModelFamily:
    id: str
    name: str
    description: str
    # record name -> (runner param key, scale applied to the record value)
    param_map: Dict[str, Tuple[str, float]]
    units: Dict[str, Tuple[str, ...]]
    # variable (name, unit) a user may state instead of a record
    variable_aliases: Dict[str, Tuple[Tuple[str, str], ...]]
    categorical: Dict[str, Callable[[], Sequence[str]]]
    plans: Dict[str, Plan]
    limitations: str
    material_ranges: bool = False
    specs: Tuple[ParamSpec, ...] = ()
    # (problem parameters, plan) -> (derived records, static structure, missing, problems); for structured inputs
    derive: Optional[Callable[..., Tuple[Dict[str, ParameterRecord], dict, List[str], List[str]]]] = None
    check: Optional[Callable[..., List[str]]] = None   # (plan, records) -> cross-record problems
    design: Optional[Callable[..., Tuple[dict, List[str]]]] = None  # fit -> (fixed arm parameters, notes)
    structured_needs: Tuple[str, ...] = ()  # needs met by a structured input instead of a record ("network")

    def required_for(self, plan: Plan) -> List[str]:
        return list(plan.needs)

    def spec(self, name: str) -> Optional[ParamSpec]:
        for s in self.specs:
            if s.name == name:
                return s
        return None


def _strip_rolling() -> ModelFamily:
    geometry = ("thickness_mm", "width_mm", "reduction_percent", "roll_radius_mm", "friction", "material")
    return ModelFamily(
        id="strip_rolling",
        name="Flat strip cold rolling (plane strain pass model)",
        description=("Plane strain cold rolling pass: power-law flow stress, contact length sqrt(R*dh), friction hill, "
                     "bite limit 2R(1 - cos(atan mu)); gauge model adds elastic mill stretch and coil-to-coil disturbances."),
        param_map={"thickness_mm": ("thickness_mm", 1.0), "width_mm": ("width_mm", 1.0),
                   "reduction_percent": ("reduction", 0.01), "roll_radius_mm": ("roll_radius_mm", 1.0),
                   "friction": ("friction", 1.0), "mill_modulus_kn_per_mm": ("mill_modulus_kn_per_mm", 1.0),
                   "tolerance_mm": ("tolerance_mm", 1.0)},
        units={"thickness_mm": ("mm",), "width_mm": ("mm",), "reduction_percent": ("%", "percent"),
               "roll_radius_mm": ("mm",), "friction": ("-", ""), "mill_modulus_kn_per_mm": ("kN/mm",),
               "tolerance_mm": ("mm",), "roll_force_limit_kn": ("kN",)},
        variable_aliases={"thickness_mm": (("thickness", "mm"),), "width_mm": (("width", "mm"),),
                          "reduction_percent": (("reduction", "%"), ("reduction", "percent"))},
        categorical={"material": lambda: sorted(MATERIALS)},
        plans={
            "close_feedback_loop": Plan(
                "close_feedback_loop", "strip_rolling_gauge", "rms_dev_mm", "lower",
                geometry + ("mill_modulus_kn_per_mm", "tolerance_mm"),
                {"mode": "open"}, {"mode": "feedback"},
                ("Fixed screw setting versus integral gauge feedback with a 2 coil measurement delay.",
                 "Disturbance sizes, persistence and gap drift are model assumptions, not measured for this mill."),
                mc_samples=60, criteria=(("rms_dev_mm", "<=", "tolerance_mm"),)),
            "add_sensing": Plan(
                "add_sensing", "strip_rolling_gauge", "rms_dev_mm", "lower",
                geometry + ("mill_modulus_kn_per_mm", "tolerance_mm"),
                {"mode": "open"}, {"mode": "feedforward"},
                ("Fixed screw setting versus feedforward from an entry thickness gauge: the set point is re-solved from the "
                 "gauge-meter equation for each measured entry thickness.",
                 "Hardness variation is not measured, so feedforward cannot remove it. Gap drift is not corrected.",
                 "Disturbance sizes, persistence and gap drift are model assumptions, not measured for this mill."),
                mc_samples=60, criteria=(("rms_dev_mm", "<=", "tolerance_mm"),)),
            "distribute_load": Plan(
                "distribute_load", "strip_rolling_passes", "peak_roll_force_kn", "lower", geometry,
                {"passes": 1}, {"passes": 2},
                ("Splits the reduction into two equal true-strain passes. Total deformation energy is not reduced.",),
                deterministic=True, mc_samples=200,
                criteria=(("peak_roll_force_kn", "<=", "roll_force_limit_kn"), ("all_passes_bite_ok", "==", True)),
                optional=("roll_force_limit_kn",)),
        },
        limitations=("Omits roll flattening, strip tension, temperature rise, roll deflection and edge effects. "
                     "Not compared with measured mill data."),
        material_ranges=True,
    )


# ------------------------------------------------------------------ flow network
def _derive_network(params: "ProblemParameters", plan: Plan):
    """Records for every supply, demand and capacity in the network table, plus the static structure."""
    net = params.network
    if not net:
        return {}, {}, ["network (a table of nodes with supply or demand and edges with capacities)"], []
    missing, bad = [], []
    types = [n["type"] for n in net["nodes"]]
    if "source" not in types:
        missing.append("network: at least one source node with a supply")
    if "sink" not in types:
        missing.append("network: at least one sink node with a demand")
    if not any(e["proposed"] for e in net["edges"]):
        missing.append("network: at least one edge marked proposed (the redundant path or reinforcement to test)")
    if not any(not e["proposed"] for e in net["edges"]):
        missing.append("network: at least one existing (not proposed) edge")
    recs: Dict[str, ParameterRecord] = {}
    for n in net["nodes"]:
        if n["type"] in ("source", "sink"):
            recs[n["record"].name] = n["record"]
    for e in net["edges"]:
        recs[e["record"].name] = e["record"]
    demand_low = sum(n["record"].low for n in net["nodes"] if n["type"] == "sink")
    if "sink" in types and demand_low <= 0:
        bad.append("network: total demand must be positive at the low end of every demand range")
    structure = {"nodes": [{"id": n["id"], "type": n["type"], "label": n["label"]} for n in net["nodes"]],
                 "edges": [{"id": e["id"], "from": e["from"], "to": e["to"], "bidirectional": e["bidirectional"],
                            "proposed": e["proposed"]} for e in net["edges"]],
                 "network_unit": net["unit"]}
    return recs, structure, missing, bad


def _flow_network() -> ModelFamily:
    return ModelFamily(
        id="flow_network",
        name="Capacitated network flow (supply, demand and edge capacities)",
        description=("Single-commodity max flow from the sources' supply to the sinks' demand over the edge capacities in the "
                     "problem's network table. Reports unmet demand, the load factor (smallest peak edge utilisation that "
                     "still serves the servable demand; above 1 means some edge must exceed its rating) and the worst and "
                     "mean unmet demand when any single edge is out of service (N-1)."),
        param_map={"max_n1_unmet_fraction": ("max_n1_unmet_fraction", 1.0)},
        units={}, variable_aliases={}, categorical={},
        plans={
            "distribute_load": Plan(
                "distribute_load", "flow_network_service", "load_factor", "lower", ("network",),
                {"arm": "baseline"}, {"arm": "proposed"},
                ("Baseline: the network without the edges marked proposed. Proposed: the same network with them, as a "
                 "redundant path or reinforcement that shares the load.",
                 "Flow is routed freely over the network, which gives the best case a perfect operator could reach; a real "
                 "network's pressures and valve settings decide how flow actually splits."),
                deterministic=True, mc_samples=200,
                criteria=(("load_factor", "<=", 1.0), ("n1_worst_unmet_fraction", "<=", "max_n1_unmet_fraction")),
                optional=("max_n1_unmet_fraction",), arm_labels=("present network", "network with the proposed edges")),
        },
        limitations=("Static flow: no hydraulics or power flow physics (pressure, head loss, impedance), no time variation, "
                     "no storage, no costs, no losses. Capacities, supplies and demands are the problem's inputs and are only "
                     "as good as those inputs."),
        specs=(ParamSpec("max_n1_unmet_fraction", "Largest acceptable unmet demand share with one edge out", "fraction (0 to 1)",
                         "-", 0.0, True, 1.0, True, unit_required=False),),
        derive=_derive_network, structured_needs=("network",),
    )


# ------------------------------------------------------------------ buffer store
_BUFFER_NEEDS = ("inflow_mean", "inflow_sd", "demand_mean", "demand_sd", "buffer_capacity", "added_capacity", "initial_level",
                 "periods", "holding_cost", "capacity_cost", "shortage_cost", "overflow_cost")


def _split_rate(unit: str) -> Optional[Tuple[str, str]]:
    if unit.count("/") != 1:
        return None
    q, p = (x.strip() for x in unit.split("/"))
    return (q, p) if q and p else None


def _check_buffer(plan: Plan, recs: Dict[str, ParameterRecord]) -> List[str]:
    flow = recs["inflow_mean"].unit
    qp = _split_rate(flow)
    if qp is None:
        return [f"inflow_mean has unit '{flow}', expected quantity/period such as L/day"]
    q, p = qp
    bad = []
    for n in ("inflow_sd", "demand_mean", "demand_sd"):
        if recs[n].unit != flow:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {flow} (the inflow_mean unit)")
    for n in ("buffer_capacity", "added_capacity", "initial_level"):
        if recs[n].unit != q:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {q}")
    if recs["periods"].unit not in (p, p + "s"):
        bad.append(f"periods has unit '{recs['periods'].unit}', expected {p}")
    cur = recs["holding_cost"].unit.split("/")[0].strip()
    compact = lambda s: s.replace(" ", "")
    for n in ("holding_cost", "capacity_cost"):
        if not cur or compact(recs[n].unit) != compact(f"{cur}/{q}/{p}"):
            bad.append(f"{n} has unit '{recs[n].unit}', expected {cur or 'currency'}/{q}/{p}")
    for n in ("shortage_cost", "overflow_cost"):
        if not cur or compact(recs[n].unit) != compact(f"{cur}/{q}"):
            bad.append(f"{n} has unit '{recs[n].unit}', expected {cur or 'currency'}/{q}")
    if recs["initial_level"].high > recs["buffer_capacity"].low:
        bad.append("initial_level must not exceed buffer_capacity anywhere in their ranges "
                   f"(initial_level high {recs['initial_level'].high:g} > buffer_capacity low {recs['buffer_capacity'].low:g})")
    return bad


def _buffer_store() -> ModelFamily:
    q = "quantity unit, e.g. L"
    f = "quantity/period, e.g. L/day; the same unit for all four flow parameters"
    c = "currency/quantity/period, e.g. EUR/L/day"
    specs = (
        ParamSpec("inflow_mean", "Mean inflow per period", f, "L/day", 0.0),
        ParamSpec("inflow_sd", "Standard deviation of inflow per period", f, "L/day", 0.0),
        ParamSpec("demand_mean", "Mean demand (outflow wanted) per period", f, "L/day", 0.0),
        ParamSpec("demand_sd", "Standard deviation of demand per period", f, "L/day", 0.0),
        ParamSpec("buffer_capacity", "Present storage capacity (0 if there is no store)", q, "L", 0.0),
        ParamSpec("added_capacity", "Capacity the proposal adds", q, "L", 0.0, False),
        ParamSpec("initial_level", "Stored quantity at the start", q, "L", 0.0),
        ParamSpec("periods", "Number of periods to simulate", "the period of the flow unit, e.g. day", "day", 10.0, True,
                  20000.0, True, fixed=True, integer=True),
        ParamSpec("holding_cost", "Cost of holding one unit for one period", c, "EUR/L/day", 0.0),
        ParamSpec("capacity_cost", "Cost of providing one unit of capacity for one period", c, "EUR/L/day", 0.0),
        ParamSpec("shortage_cost", "Cost of one unit of demand that cannot be met", "currency/quantity, e.g. EUR/L", "EUR/L", 0.0),
        ParamSpec("overflow_cost", "Cost of one unit of inflow that cannot be stored", "currency/quantity, e.g. EUR/L", "EUR/L", 0.0),
        ParamSpec("max_shortfall_fraction", "Largest acceptable share of demand not met", "fraction (0 to 1)", "-", 0.0, True,
                  1.0, True, unit_required=False),
    )
    return ModelFamily(
        id="buffer_store",
        name="Buffer store between supply and demand (discrete periods)",
        description=("Per period: inflow and demand drawn from normal distributions (truncated at zero) with the problem's "
                     "means and standard deviations; inflow and demand are netted, unmet demand is lost, inflow above the "
                     "capacity is lost. Cost per period = holding cost x mean level + capacity cost x capacity + shortage "
                     "cost x shortfall + overflow cost x overflow."),
        param_map={n: (n, 1.0) for n in _BUFFER_NEEDS + ("max_shortfall_fraction",)},
        units={
            "inflow_mean": ("L/day", "units/day", "EUR/day"),
            "inflow_sd": ("L/day", "units/day", "EUR/day"),
            "demand_mean": ("L/day", "units/day", "EUR/day"),
            "demand_sd": ("L/day", "units/day", "EUR/day"),
            "buffer_capacity": ("L", "units", "EUR"),
            "added_capacity": ("L", "units", "EUR"),
            "initial_level": ("L", "units", "EUR"),
            "periods": ("day", "days", "period", "periods"),
            "holding_cost": ("EUR/L/day", "USD/L/day"),
            "capacity_cost": ("EUR/L/day", "USD/L/day"),
            "shortage_cost": ("EUR/L", "USD/L"),
            "overflow_cost": ("EUR/L", "USD/L"),
            "max_shortfall_fraction": ("-", ""),
        },
        variable_aliases={
            "inflow_mean": (("inflow_mean", "L/day"), ("inflow_mean", "units/day")),
            "inflow_sd": (("inflow_sd", "L/day"), ("inflow_sd", "units/day")),
            "demand_mean": (("demand_mean", "L/day"), ("demand_mean", "units/day")),
            "demand_sd": (("demand_sd", "L/day"), ("demand_sd", "units/day")),
            "buffer_capacity": (("buffer_capacity", "L"), ("capacity", "L"), ("buffer_capacity", "units")),
            "added_capacity": (("added_capacity", "L"), ("added_capacity", "units")),
            "initial_level": (("initial_level", "L"), ("initial_level", "units")),
            "periods": (("periods", "day"), ("periods", "days"), ("horizon", "days"), ("duration", "days")),
            "holding_cost": (("holding_cost", "EUR/L/day"), ("holding_cost", "USD/L/day")),
            "capacity_cost": (("capacity_cost", "EUR/L/day"), ("capacity_cost", "USD/L/day")),
            "shortage_cost": (("shortage_cost", "EUR/L"), ("shortage_cost", "USD/L")),
            "overflow_cost": (("overflow_cost", "EUR/L"), ("overflow_cost", "USD/L")),
        },
        categorical={},
        plans={
            "add_buffer": Plan(
                "add_buffer", "buffer_store", "cost_per_period", "lower", _BUFFER_NEEDS,
                {"arm": "baseline"}, {"arm": "proposed"},
                ("Baseline: the present capacity. Proposed: the present capacity plus the added capacity. Both arms start "
                 "from the same stored quantity and see the same inflow and demand draws in each seeded run.",
                 "The outcome metric is the total cost per period, so a larger store must save more in shortage and overflow "
                 "than it adds in holding and capacity cost."),
                mc_samples=200, criteria=(("shortfall_fraction", "<=", "max_shortfall_fraction"),),
                optional=("max_shortfall_fraction",), arm_labels=("present store", "store with the added capacity")),
        },
        limitations=("Independent normal draws per period (no autocorrelation, seasonality, trend or correlation between inflow "
                     "and demand); lost demand is not backlogged; no ordering or production control; no perishability. "
                     "The normal truncated at zero raises the realised mean when the standard deviation is large compared "
                     "with the mean; the metrics report the realised means."),
        specs=specs, check=_check_buffer,
    )


# ------------------------------------------------------------------ feedback control
_FC_TIME = ("time_constant", "second_time_constant", "dead_time", "sample_time", "horizon", "disturbance_time_constant")
_FC_OUT = ("disturbance_sd", "measurement_noise_sd", "disturbance_measurement_sd", "error_tolerance")
_FC_BASE = ("plant_gain", "time_constant", "dead_time", "sample_time", "horizon", "disturbance_sd", "disturbance_time_constant")


def _check_feedback(plan: Plan, recs: Dict[str, ParameterRecord]) -> List[str]:
    bad = []
    tu = recs["time_constant"].unit
    for n in _FC_TIME:
        if n in recs and recs[n].unit != tu:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {tu} (the time_constant unit)")
    yu = recs["disturbance_sd"].unit
    for n in _FC_OUT:
        if n in recs and recs[n].unit != yu:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {yu} (the disturbance_sd unit)")
    g = recs["plant_gain"].unit
    if not g.startswith(yu + "/") or len(g) <= len(yu) + 1:
        bad.append(f"plant_gain has unit '{g}', expected {yu}/<input unit>")
    if bad:
        return bad
    dt = recs["sample_time"].nominal
    steps = recs["horizon"].nominal / dt
    if not 50 <= steps <= 20000:
        bad.append(f"horizon / sample_time is {steps:g} samples; it must be between 50 and 20000")
    lags = [recs["time_constant"].low] + ([recs["second_time_constant"].low] if "second_time_constant" in recs else [])
    if dt > min(lags) / 2:
        bad.append(f"sample_time {dt:g} must be at most half the smallest time constant low value ({min(lags):g})")
    if recs["dead_time"].high / dt > 5000:
        bad.append("dead_time is more than 5000 samples")
    return bad


def _design_feedback(fit: "Fit") -> Tuple[dict, List[str]]:
    r = fit.records
    nominal = lambda n: r[n].nominal if n in r else None
    out = {"design_gain": nominal("plant_gain")}
    notes = []
    if fit.plan.proposed.get("mode") == "pi":
        d = simc_pi(nominal("plant_gain"), nominal("time_constant"), nominal("dead_time"), nominal("sample_time"),
                    nominal("second_time_constant"))
        out.update(kc=d["kc"], ti=d["ti"])
        tu = r["time_constant"].unit
        notes.append(f"PI gains from SIMC tuning on the nominal plant: Kc {d['kc']:.4g} (input per output unit), Ti {d['ti']:.4g} {tu} "
                     f"(tau_c = effective dead time {d['effective_dead_time']:.4g} {tu}, including half a sample).")
    return out, notes


def _feedback_control() -> ModelFamily:
    t = "time unit, the same for every time parameter, e.g. min"
    y = "unit of the controlled output, the same for every output parameter, e.g. degC"
    specs = (
        ParamSpec("plant_gain", "Steady-state change of the output per unit change of the input", "output unit/input unit, e.g. degC/kW",
                  "degC/kW", nonzero=True),
        ParamSpec("time_constant", "Plant time constant (the main lag)", t, "min", 0.0, False),
        ParamSpec("second_time_constant", "Second lag in series (optional; makes the plant second order)", t, "min", 0.0, False),
        ParamSpec("dead_time", "Dead time from input change to first output response", t, "min", 0.0),
        ParamSpec("sample_time", "Control interval", t, "min", 0.0, False, fixed=True),
        ParamSpec("horizon", "Simulated duration", t, "min", 0.0, False, fixed=True),
        ParamSpec("disturbance_sd", "Standard deviation of the disturbance, in output units", y, "degC", 0.0),
        ParamSpec("disturbance_time_constant", "Correlation time of the disturbance", t, "min", 0.0, False),
        ParamSpec("measurement_noise_sd", "Standard deviation of the output measurement noise", y, "degC", 0.0),
        ParamSpec("disturbance_measurement_sd", "Error of the disturbance measurement used for feedforward", y, "degC", 0.0),
        ParamSpec("error_tolerance", "Largest acceptable deviation of the output (checked against the largest absolute error)", y, "degC", 0.0, False),
    )
    common = ("The plant parameters are sampled over their ranges while the controller stays as designed for the nominal "
              "plant, so the sensitivity result shows how the design holds up when the plant differs.",)
    return ModelFamily(
        id="feedback_control",
        name="Feedback control of a lag plus dead time plant (discrete time)",
        description=("Plant with one lag (or two lags in series) and dead time, discretised exactly with a zero-order hold. "
                     "The disturbance is AR(1) in output units and moves the output through the plant lag. RMS error comes "
                     "from a regulation run with disturbance and noise; overshoot and settling time from a noise-free unit "
                     "setpoint step."),
        param_map={n: (n, 1.0) for n in ("plant_gain",) + _FC_TIME + _FC_OUT},
        units={},
        variable_aliases={
            "plant_gain": (("plant_gain", "degC/kW"), ("gain", "degC/kW")),
            "time_constant": (("time_constant", "min"), ("time_constant", "s")),
            "second_time_constant": (("second_time_constant", "min"), ("second_time_constant", "s")),
            "dead_time": (("dead_time", "min"), ("dead_time", "s"), ("delay", "min"), ("delay", "s")),
            "sample_time": (("sample_time", "min"), ("sample_time", "s"), ("step", "min"), ("step", "s")),
            "horizon": (("horizon", "min"), ("horizon", "s"), ("duration", "min")),
            "disturbance_sd": (("disturbance_sd", "degC"),),
            "disturbance_time_constant": (("disturbance_time_constant", "min"), ("disturbance_time_constant", "s")),
            "measurement_noise_sd": (("measurement_noise_sd", "degC"),),
            "disturbance_measurement_sd": (("disturbance_measurement_sd", "degC"),),
            "error_tolerance": (("error_tolerance", "degC"), ("tolerance", "degC")),
        },
        categorical={},
        plans={
            "close_feedback_loop": Plan(
                "close_feedback_loop", "feedback_control", "rms_error", "lower", _FC_BASE + ("measurement_noise_sd",),
                {"mode": "open"}, {"mode": "pi"},
                ("Baseline: open loop (the input is set once from the nominal gain and not corrected). Proposed: PI feedback "
                 "on the measured output, tuned by the SIMC rule from the nominal plant parameters.",) + common,
                mc_samples=200, criteria=(("max_abs_error", "<=", "error_tolerance"),),
                optional=("second_time_constant", "error_tolerance"), arm_labels=("open loop", "PI feedback")),
            "add_sensing": Plan(
                "add_sensing", "feedback_control", "rms_error", "lower", _FC_BASE + ("disturbance_measurement_sd",),
                {"mode": "open"}, {"mode": "feedforward"},
                ("Baseline: open loop. Proposed: the disturbance is measured (with the stated error) and cancelled through "
                 "the input using the nominal gain; the plant dead time delays the correction. There is no feedback.",) + common,
                mc_samples=200, criteria=(("max_abs_error", "<=", "error_tolerance"),),
                optional=("second_time_constant", "error_tolerance"), arm_labels=("open loop", "disturbance feedforward")),
        },
        limitations=("Linear plant without actuator limits, rate limits or nonlinearity; dead time rounded to whole samples; "
                     "disturbance modelled as one AR(1) process entering with the input; SIMC tuning is one standard rule, "
                     "not an optimised design. Not compared with measured plant data."),
        specs=specs, check=_check_feedback, design=_design_feedback,
    )


# ------------------------------------------------------------------ Newton cooling
_NC_NEEDS = ("initial_temp", "ambient_temp", "cooling_rate", "added_cooling_rate", "target_temp", "sim_duration", "sim_step")
_NC_TEMPS = ("initial_temp", "ambient_temp", "target_temp", "min_final_temp")
_NC_TIMES = ("sim_duration", "sim_step", "max_wait")


def _check_cooling(plan: Plan, recs: Dict[str, ParameterRecord]) -> List[str]:
    bad = []
    tu = recs["initial_temp"].unit
    for n in _NC_TEMPS:
        if n in recs and recs[n].unit != tu:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {tu} (the initial_temp unit)")
    du = recs["sim_duration"].unit
    for n in _NC_TIMES:
        if n in recs and recs[n].unit != du:
            bad.append(f"{n} has unit '{recs[n].unit}', expected {du} (the sim_duration unit)")
    for n in ("cooling_rate", "added_cooling_rate"):
        if recs[n].unit.replace(" ", "") != f"1/{du}":
            bad.append(f"{n} has unit '{recs[n].unit}', expected 1/{du}")
    if bad:
        return bad
    if not recs["initial_temp"].low > recs["target_temp"].high:
        bad.append("target_temp must be below initial_temp over both ranges (nothing to cool otherwise)")
    if not recs["target_temp"].low > recs["ambient_temp"].high:
        bad.append("target_temp must be above ambient_temp over both ranges (the object never cools below its surroundings)")
    if "min_final_temp" in recs and not recs["min_final_temp"].nominal > recs["ambient_temp"].high:
        bad.append("min_final_temp must be above ambient_temp")
    if "max_wait" in recs and recs["max_wait"].nominal > recs["sim_duration"].nominal:
        bad.append("max_wait must not exceed sim_duration")
    steps = recs["sim_duration"].nominal / recs["sim_step"].nominal
    if not 20 <= steps <= 100000:
        bad.append(f"sim_duration / sim_step is {steps:g} steps; it must be between 20 and 100000")
    if (recs["cooling_rate"].high + recs["added_cooling_rate"].high) * recs["sim_step"].nominal > 0.2:
        bad.append("sim_step is too large: (cooling_rate + added_cooling_rate) x sim_step must stay at or below 0.2")
    return bad


def _newton_cooling() -> ModelFamily:
    t = "temperature unit, the same for every temperature, e.g. degC"
    r = "1/time unit of sim_duration, e.g. 1/min"
    d = "time unit, e.g. min"
    specs = (
        ParamSpec("initial_temp", "Temperature of the object at the start", t, "degC"),
        ParamSpec("ambient_temp", "Temperature of the surroundings (assumed constant)", t, "degC"),
        ParamSpec("cooling_rate", "Present heat-loss rate constant k in dT/dt = -k (T - ambient)", r, "1/min", 0.0, False),
        ParamSpec("added_cooling_rate", "Extra rate constant the proposal adds to the present one", r, "1/min", 0.0),
        ParamSpec("target_temp", "Temperature the object must fall to", t, "degC"),
        ParamSpec("sim_duration", "Simulated duration", d, "min", 0.0, False, fixed=True),
        ParamSpec("sim_step", "Integration step", d, "min", 0.0, False, fixed=True),
        ParamSpec("max_wait", "Longest acceptable time to reach the target (optional)", d, "min", 0.0, False),
        ParamSpec("min_final_temp", "Lowest acceptable temperature at the end of the simulated duration (optional)", t, "degC"),
    )
    return ModelFamily(
        id="newton_cooling",
        name="Newton cooling of one lumped object",
        description=("dT/dt = -k (T - ambient) with one rate constant k, integrated with fourth-order Runge-Kutta. The "
                     "proposal adds a second rate constant to k. Metrics: time until the temperature first falls to the "
                     "target (interpolated inside the crossing step) and the temperature at the end of the duration."),
        param_map={n: (n, 1.0) for n in _NC_NEEDS + ("max_wait", "min_final_temp")},
        units={},
        variable_aliases={
            "initial_temp": (("initial_temp", "degC"), ("initial_temp", "C"), ("temperature", "degC")),
            "ambient_temp": (("ambient_temp", "degC"), ("ambient_temp", "C")),
            "cooling_rate": (("cooling_rate", "1/min"), ("cooling_rate", "1/s")),
            "added_cooling_rate": (("added_cooling_rate", "1/min"), ("added_cooling_rate", "1/s")),
            "target_temp": (("target_temp", "degC"), ("target_temp", "C")),
            "sim_duration": (("sim_duration", "min"), ("duration", "min"), ("horizon", "min")),
            "sim_step": (("sim_step", "min"), ("step", "min"), ("step", "s")),
            "max_wait": (("max_wait", "min"),),
            "min_final_temp": (("min_final_temp", "degC"), ("min_final_temp", "C")),
        },
        categorical={},
        plans={
            "add_dissipation_path": Plan(
                "add_dissipation_path", "newton_cooling", "time_to_target", "lower", _NC_NEEDS,
                {"arm": "baseline"}, {"arm": "proposed"},
                ("Baseline: the present heat loss only. Proposed: the present heat loss plus an added loss path, modelled as "
                 "an extra rate constant (for example a wider, shallower vessel with more surface). Both arms start at the "
                 "same temperature.",
                 "Time to the target is the outcome. The final temperature is also reported because a faster path keeps "
                 "cooling after the target is reached."),
                deterministic=True, mc_samples=200,
                criteria=(("time_to_target", "<=", "max_wait"), ("final_temp", ">=", "min_final_temp")),
                optional=("max_wait", "min_final_temp"), arm_labels=("present heat loss", "with the added loss path")),
        },
        limitations=("Lumped single temperature, constant surroundings, one rate constant for all losses; no evaporation, "
                     "radiation law or convection that changes with temperature, no heat stored in the vessel, no mixing. "
                     "The rate constants are inputs, not derived from vessel geometry. Not compared with measured cooling curves."),
        specs=specs, check=_check_cooling,
    )


# ------------------------------------------------------------------ queue service
_QS_BASE = ("arrival_rate", "service_rate", "servers", "queue_capacity", "retry_probability", "timeout_threshold")


def _check_queue_service(plan: Plan, recs: Dict[str, ParameterRecord]) -> List[str]:
    bad = []
    ru = recs["arrival_rate"].unit.strip()
    if recs["service_rate"].unit.strip() != ru:
        bad.append(f"service_rate has unit '{recs['service_rate'].unit}', expected {ru} (same rate unit as arrival_rate)")
    if recs["arrival_rate"].low <= 0 or recs["service_rate"].low <= 0:
        bad.append("arrival_rate and service_rate must stay positive over their ranges")
    if "shed_threshold" in recs and recs["shed_threshold"].high > recs["queue_capacity"].low:
        bad.append("shed_threshold must not exceed queue_capacity over their ranges")
    return bad


def _queue_service() -> ModelFamily:
    r_hint = "requests per time unit, e.g. req/s (same unit for arrival_rate and service_rate)"
    specs = (
        ParamSpec("arrival_rate", "External arrival rate into the service", r_hint, "req/s", 0.0, False),
        ParamSpec("service_rate", "Completion rate per server/worker/connection", r_hint, "req/s", 0.0, False),
        ParamSpec("servers", "Number of parallel servers or pool connections", "count", "servers", 1.0, True, 64.0, True,
                  unit_required=False, fixed=True, integer=True),
        ParamSpec("queue_capacity", "Maximum in-system slots (serving + waiting)", "requests", "requests", 1.0, True, 5000.0, True,
                  unit_required=False, fixed=True, integer=True),
        ParamSpec("retry_probability", "Share of timed-out or rejected attempts that retry (0 to 0.95)", "fraction (0 to 0.95)",
                  "-", 0.0, True, 0.95, True, unit_required=False),
        ParamSpec("timeout_threshold", "Response time limit above which clients time out", "time unit, e.g. s", "s", 0.0, False),
        ParamSpec("shed_threshold", "Admission cap for load shedding (for overload protection)", "requests", "requests", 1.0, True,
                  5000.0, True, unit_required=False, fixed=True, integer=True),
        ParamSpec("added_servers", "Extra parallel servers added by scaling (for distribute_load)", "count", "servers", 1.0, True,
                  64.0, True, unit_required=False, fixed=True, integer=True),
        ParamSpec("max_p95_latency", "Target upper limit for p95 latency (optional)", "time unit, e.g. s", "s", 0.0, False,
                  unit_required=False),
    )
    all_keys = _QS_BASE + ("shed_threshold", "added_servers", "max_p95_latency")
    return ModelFamily(
        id="queue_service",
        name="Queueing service with timeout retries and load shedding (M/M/c/K)",
        description=("Discrete-event M/M/c/K queue with timeout-driven retry amplification (up to 3 retries). "
                     "Overload protection caps admitted work at shed_threshold so accepted requests finish inside timeout "
                     "instead of stalling the pool; fast-fail rejects retry at 0.15x retry_probability with backoff."),
        param_map={n: (n, 1.0) for n in all_keys},
        units={},
        variable_aliases={
            "arrival_rate": (("arrival_rate", "req/s"), ("arrival_rate", "req/min"), ("rate", "req/s")),
            "service_rate": (("service_rate", "req/s"), ("service_rate", "req/min")),
            "servers": (("servers", "servers"), ("servers", "workers"), ("servers", "connections"), ("servers", "-"), ("servers", None), ("count", "servers"), ("count", "workers"), ("count", "connections")),
            "queue_capacity": (("queue_capacity", "requests"), ("capacity", "requests"), ("queue_capacity", "-")),
            "retry_probability": (("retry_probability", "-"), ("retry_probability", None), ("probability", "-"), ("probability", None)),
            "timeout_threshold": (("timeout_threshold", "s"), ("timeout", "s"), ("timeout", "ms")),
            "shed_threshold": (("shed_threshold", "requests"), ("shed_threshold", "-")),
            "added_servers": (("added_servers", "servers"), ("added_servers", "workers"), ("added_servers", "connections")),
            "max_p95_latency": (("max_p95_latency", "s"), ("latency", "s")),
        },
        categorical={},
        plans={
            "add_overload_protection": Plan(
                "add_overload_protection", "queue_service", "p95_latency", "lower", _QS_BASE + ("shed_threshold",),
                {"arm": "baseline", "mode": "shed"}, {"arm": "proposed", "mode": "shed"},
                ("Baseline: unbounded queue up to queue_capacity where timeouts trigger retry storms. Proposed: admission "
                 "cap at shed_threshold sheds excess early to protect goodput and tail latency.",),
                mc_samples=60, criteria=(("p95_latency", "<=", "max_p95_latency"),),
                optional=("max_p95_latency",), arm_labels=("unbounded queue (retry storm)", "admission shedding cap")),
            "distribute_load": Plan(
                "distribute_load", "queue_service", "p95_latency", "lower", _QS_BASE + ("added_servers",),
                {"arm": "baseline", "mode": "scale"}, {"arm": "proposed", "mode": "scale"},
                ("Baseline: current parallel servers. Proposed: current servers plus added_servers.",),
                mc_samples=60, criteria=(("p95_latency", "<=", "max_p95_latency"),),
                optional=("max_p95_latency",), arm_labels=("present server pool", "expanded server pool")),
        },
        limitations=("Poisson arrivals, exponential service times and fixed 3-retry / 0.15x fast-fail backoff rules. "
                     "Real traffic bursts and heterogeneous endpoints behave differently."),
        specs=specs, check=_check_queue_service,
    )


# ------------------------------------------------------------------ resource allocation
_RA_NEEDS = ("budget", "num_uses", "top_marginal_gain", "decay_ratio", "saturation_scale")


def _resource_allocation() -> ModelFamily:
    specs = (
        ParamSpec("budget", "Total allocatable budget or capacity", "currency or resource unit, e.g. USD", "USD", 0.0, False),
        ParamSpec("num_uses", "Number of competing uses or channels (2 to 20)", "count", "uses", 2.0, True, 20.0, True,
                  unit_required=False, fixed=True, integer=True),
        ParamSpec("top_marginal_gain", "Asymptotic benefit of the highest-return use", "utility unit, e.g. points", "points", 0.0, False),
        ParamSpec("decay_ratio", "Geometric decay across ranked uses (0.1 to 0.95)", "ratio (0.1 to 0.95)", "-", 0.1, True, 0.95, True,
                  unit_required=False),
        ParamSpec("saturation_scale", "Half-saturation budget scale per use (same unit as budget)", "same unit as budget, e.g. USD",
                  "USD", 0.0, False),
        ParamSpec("min_utility", "Minimum target total utility (optional)", "utility unit", "points", 0.0, False, unit_required=False),
    )

    def check_ra(plan: Plan, recs: Dict[str, ParameterRecord]) -> List[str]:
        if recs["saturation_scale"].unit.strip() != recs["budget"].unit.strip():
            return [f"saturation_scale has unit '{recs['saturation_scale'].unit}', expected {recs['budget'].unit}"]
        return []

    return ModelFamily(
        id="resource_allocation",
        name="Marginal resource allocation with diminishing returns",
        description=("Concave utility U_i(x) = g_i (1 - exp(-x / s_i)) across N uses with decaying effectiveness. "
                     "Compares equal budget split against greedy marginal-utility allocation."),
        param_map={n: (n, 1.0) for n in _RA_NEEDS + ("min_utility",)},
        units={},
        variable_aliases={
            "budget": (("budget", "USD"), ("budget", "EUR"), ("budget", "dollars")),
            "num_uses": (("num_uses", "uses"), ("num_uses", "channels"), ("num_uses", "-"), ("num_uses", None), ("count", "uses"), ("count", "channels")),
            "top_marginal_gain": (("top_marginal_gain", "points"), ("gain", "points")),
            "decay_ratio": (("decay_ratio", "-"), ("decay_ratio", None), ("ratio", "-"), ("ratio", None)),
            "saturation_scale": (("saturation_scale", "USD"), ("saturation_scale", "EUR"), ("saturation_scale", "dollars"), ("scale", "USD"), ("scale", "EUR")),
            "min_utility": (("min_utility", "points"), ("min_utility", "-")),
        },
        categorical={},
        plans={
            "allocate_resources": Plan(
                "allocate_resources", "resource_allocation_fitted", "total_utility", "higher", _RA_NEEDS,
                {"arm": "baseline"}, {"arm": "proposed"},
                ("Baseline: equal split across every competing use. Proposed: greedy marginal-value allocation.",),
                deterministic=True, mc_samples=120, criteria=(("total_utility", ">=", "min_utility"),),
                optional=("min_utility",), arm_labels=("equal split", "marginal allocation")),
        },
        limitations=("Independent exponential saturation curves per use; assumes no cross-channel synergies or indivisible minimums."),
        specs=specs, check=check_ra,
    )


FAMILIES: Tuple[ModelFamily, ...] = (_strip_rolling(), _flow_network(), _buffer_store(), _feedback_control(),
                                     _newton_cooling(), _queue_service(), _resource_allocation())
SPECS: Dict[str, Tuple[ModelFamily, ParamSpec]] = {}
for _fam in FAMILIES:
    for _s in _fam.specs:
        assert _s.name not in SPECS, f"parameter name {_s.name} is used by two model families"
        SPECS[_s.name] = (_fam, _s)


def concept_coverage() -> Dict[str, List[str]]:
    """concept type -> ids of the families that can test it."""
    out: Dict[str, List[str]] = {}
    for fam in FAMILIES:
        for ct in fam.plans:
            out.setdefault(ct, []).append(fam.id)
    return out


def describe_models() -> List[dict]:
    """The registry as data, for the API and the parameter form."""
    out = []
    for fam in FAMILIES:
        plans = [{"concept_type": ct, "metric": p.metric, "direction": p.direction, "needs": list(p.needs),
                  "optional": list(p.optional), "arms": list(p.arm_labels), "deterministic": p.deterministic,
                  "samples": p.mc_samples} for ct, p in fam.plans.items()]
        specs = [s.to_dict() for s in fam.specs]
        known = {s["name"] for s in specs}
        for name, units in fam.units.items():  # strip rolling records are described by their allowed units
            if name not in known:
                specs.append(ParamSpec(name, name.replace("_", " "), " or ".join(u or "(none)" for u in units), units[0],
                                       unit_required=False).to_dict())
        out.append({"id": fam.id, "name": fam.name, "description": fam.description, "limitations": fam.limitations,
                    "plans": plans, "parameters": specs, "structured_inputs": list(fam.structured_needs),
                    "categorical": {k: list(v()) for k, v in fam.categorical.items()}})
    return out


# ------------------------------------------------------------------ problem parameters
@dataclass
class ProblemParameters:
    records: Dict[str, ParameterRecord] = field(default_factory=dict)
    categorical: Dict[str, List[str]] = field(default_factory=dict)
    network: Optional[dict] = None
    note: str = ""

    @property
    def empty(self) -> bool:
        return not self.records and not self.categorical and not self.network


def _check_strings(d: dict, what: str) -> None:
    for k, limit in STR_LIMITS.items():
        if k in d and (not isinstance(d[k], str) or len(d[k]) > limit):
            raise ValueError(f"{what}: {k} must be a string of at most {limit} characters")
    for k in ("kind", "confidence", "range_basis"):
        if k in d and not isinstance(d[k], str):
            raise ValueError(f"{what}: {k} must be a string")
    if "correlations" in d and (not isinstance(d["correlations"], dict) or len(d["correlations"]) > 10):
        raise ValueError(f"{what}: correlations must be an object with at most 10 entries")


def _record(d: Any, what: str) -> ParameterRecord:
    if not isinstance(d, dict):
        raise ValueError(f"{what} must be an object")
    _check_strings(d, what)
    try:
        return ParameterRecord.from_dict(d)
    except TypeError as e:
        raise ValueError(f"invalid {what}: {e}")


def check_spec(r: ParameterRecord) -> None:
    """Bounds, unit and fixed-value rules of the model parameter with this record's name (if any)."""
    hit = SPECS.get(r.name)
    if hit is None:
        return
    fam, s = hit
    if s.unit_required and not r.unit.strip():
        raise ValueError(f"{r.name}: the {fam.name} model needs a unit ({s.unit_hint})")
    if s.fixed and r.has_range:
        raise ValueError(f"{r.name}: this is a simulation setting, give one value (low = value = high)")
    if s.integer and r.nominal != int(r.nominal):
        raise ValueError(f"{r.name}: must be a whole number")
    if s.minimum is not None and (r.low < s.minimum or (not s.min_inclusive and r.low == s.minimum)):
        raise ValueError(f"{r.name}: low end {r.low:g} must be {'at least' if s.min_inclusive else 'above'} {s.minimum:g}")
    if s.maximum is not None and (r.high > s.maximum or (not s.max_inclusive and r.high == s.maximum)):
        raise ValueError(f"{r.name}: high end {r.high:g} must be {'at most' if s.max_inclusive else 'below'} {s.maximum:g}")
    if s.nonzero and not (r.low > 0 or r.high < 0):
        raise ValueError(f"{r.name}: the range {r.low:g} to {r.high:g} must not include zero (the sign of the gain must be known)")


_NET_FIELDS = {"nominal", "low", "high", "kind", "confidence", "source", "notes", "range_basis", "verification"}


def _net_record(d: dict, name: str, unit: str, what: str, positive: bool) -> ParameterRecord:
    fields = {k: d[k] for k in _NET_FIELDS if k in d}
    for k in ("nominal", "low", "high"):
        if k not in fields:
            raise ValueError(f"{what}: {k} is required")
    fields.setdefault("kind", "user_input")
    r = _record(dict(fields, name=name, unit=unit), what)
    if r.low < 0 or (positive and r.low <= 0):
        raise ValueError(f"{what}: low end {r.low:g} must be {'above' if positive else 'at least'} 0")
    return r


def parse_network(raw: Any) -> dict:
    """Validate a network table. Node and edge ids are short identifiers; every number becomes a ParameterRecord."""
    if not isinstance(raw, dict) or set(raw) - {"unit", "nodes", "edges"}:
        raise ValueError("network must be an object with 'unit', 'nodes' and 'edges'")
    unit = raw.get("unit")
    if not isinstance(unit, str) or not unit.strip() or len(unit) > 40:
        raise ValueError("network.unit is required (the flow unit of every supply, demand and capacity, e.g. ML/day)")
    nodes, edges = raw.get("nodes") or [], raw.get("edges") or []
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
        raise ValueError(f"network.nodes must be a list of 1 to {MAX_NODES} nodes")
    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        raise ValueError(f"network.edges must be a list of at most {MAX_EDGES} edges")
    out_nodes, ids = [], set()
    for k, n in enumerate(nodes):
        what = f"network node {k + 1}"
        if not isinstance(n, dict) or set(n) - (_NET_FIELDS | {"id", "label", "type"}):
            raise ValueError(f"{what}: must be an object with id, type and, for sources and sinks, nominal, low and high")
        nid = n.get("id")
        if not isinstance(nid, str) or not ID_RE.fullmatch(nid):
            raise ValueError(f"{what}: id must start with a letter and use letters, digits, - or _ (at most 40)")
        if nid in ids:
            raise ValueError(f"{what}: duplicate node id {nid!r}")
        ids.add(nid)
        label = n.get("label", "")
        if not isinstance(label, str) or len(label) > 80:
            raise ValueError(f"{what}: label must be a string of at most 80 characters")
        typ = n.get("type")
        if typ not in ("source", "sink", "junction"):
            raise ValueError(f"{what}: type must be source, sink or junction")
        node = {"id": nid, "label": label, "type": typ}
        if typ == "junction":
            if any(k in n for k in ("nominal", "low", "high")):
                raise ValueError(f"{what}: a junction has no supply or demand")
        else:
            key = ("supply:" if typ == "source" else "demand:") + nid
            node["record"] = _net_record(n, key, unit, f"{what} ({nid}) {'supply' if typ == 'source' else 'demand'}", False)
        out_nodes.append(node)
    out_edges, eids = [], set()
    for k, e in enumerate(edges):
        what = f"network edge {k + 1}"
        if not isinstance(e, dict) or set(e) - (_NET_FIELDS | {"id", "from", "to", "bidirectional", "proposed"}):
            raise ValueError(f"{what}: must be an object with id, from, to, nominal, low, high and optional flags")
        eid = e.get("id")
        if not isinstance(eid, str) or not ID_RE.fullmatch(eid):
            raise ValueError(f"{what}: id must start with a letter and use letters, digits, - or _ (at most 40)")
        if eid in eids:
            raise ValueError(f"{what}: duplicate edge id {eid!r}")
        eids.add(eid)
        a, b = e.get("from"), e.get("to")
        if a not in ids or b not in ids:
            raise ValueError(f"{what} ({eid}): from and to must be node ids of this network")
        if a == b:
            raise ValueError(f"{what} ({eid}): an edge must join two different nodes")
        for flag in ("bidirectional", "proposed"):
            if flag in e and not isinstance(e[flag], bool):
                raise ValueError(f"{what} ({eid}): {flag} must be true or false")
        rec = _net_record(e, "edge:" + eid, unit, f"{what} ({eid}) capacity", True)
        out_edges.append({"id": eid, "from": a, "to": b, "bidirectional": bool(e.get("bidirectional")),
                          "proposed": bool(e.get("proposed")), "record": rec})
    return {"unit": unit, "nodes": out_nodes, "edges": out_edges}


def parse_parameters(raw: Optional[dict]) -> ProblemParameters:
    """Validate the `parameters` input. Raises ValueError with a readable message."""
    if raw is None:
        return ProblemParameters()
    if not isinstance(raw, dict) or set(raw) - {"records", "categorical", "network", "note"}:
        raise ValueError("parameters must be an object with optional 'records', 'categorical', 'network' and 'note'")
    recs = raw.get("records") or []
    if not isinstance(recs, list) or len(recs) > MAX_RECORDS:
        raise ValueError(f"parameters.records must be a list of at most {MAX_RECORDS} parameter records")
    out: Dict[str, ParameterRecord] = {}
    for d in recs:
        if not isinstance(d, dict):
            raise ValueError("each parameter record must be an object")
        r = _record(d, f"parameter record {str(d.get('name'))[:80]!r}")
        if not isinstance(r.name, str) or not r.name or len(r.name) > 80:
            raise ValueError("parameter record names must be non-empty strings of at most 80 characters")
        if ":" in r.name:
            raise ValueError(f"{r.name}: ':' is reserved for network table entries")
        if r.name in out:
            raise ValueError(f"duplicate parameter record {r.name!r}")
        check_spec(r)
        out[r.name] = r
    cat = raw.get("categorical") or {}
    if not isinstance(cat, dict) or len(cat) > 10:
        raise ValueError("parameters.categorical must be an object of at most 10 name -> list of values")
    cats: Dict[str, List[str]] = {}
    for k, v in cat.items():
        vals = [v] if isinstance(v, str) else v
        if not isinstance(vals, list) or not vals or len(vals) > MAX_CATEGORICAL_VALUES or \
                not all(isinstance(x, str) and 0 < len(x) <= 40 for x in vals):
            raise ValueError(f"categorical {k!r} must be 1 to {MAX_CATEGORICAL_VALUES} short strings")
        cats[str(k)] = list(dict.fromkeys(vals))
    net = parse_network(raw["network"]) if raw.get("network") is not None else None
    note = raw.get("note") or ""
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise ValueError(f"parameters.note must be a string of at most {MAX_NOTE} characters")
    return ProblemParameters(out, cats, net, note)


def _from_variables(family: ModelFamily, variables: Sequence[Any]) -> Dict[str, ParameterRecord]:
    """Numeric variables the user stated, as zero-range user_input records under the family's names."""
    out = {}
    for rec_name, aliases in family.variable_aliases.items():
        spec = family.spec(rec_name)
        allowed = family.units.get(rec_name)
        for v in variables:
            vu = getattr(v, "unit", None)
            if ((v.name, vu) in aliases or (v.name, vu or "-") in aliases) and isinstance(v.value, (int, float)) and not isinstance(v.value, bool):
                unit = (allowed[0] if allowed else (vu or (spec.example_unit if spec else "") or "-"))
                if vu and not allowed and vu in ("req/s", "req/min", "USD", "EUR", "min", "s", "1/min", "1/s", "degC", "C", "degC/kW", "requests", "servers", "uses", "points"):
                    unit = "degC" if vu == "C" else vu
                out[rec_name] = ParameterRecord(rec_name, unit, float(v.value), float(v.value),
                                                float(v.value), "user_input", source="stated in the problem text",
                                                confidence="high", notes=f"read from the problem variable '{v.name}'")
                break
    return out


def _context_records(context: Optional[dict]) -> Tuple[Dict[str, ParameterRecord], Dict[str, List[str]]]:
    """Legacy `experiment_context` values (run config) as zero-range user_input records and categorical choices."""
    recs, cats = {}, {}
    for k, v in (context or {}).items():
        if isinstance(v, str):
            cats[k] = [v]
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            recs[k] = ParameterRecord(k, "", float(v), float(v), float(v), "user_input",
                                      source="run config experiment_context", confidence="medium")
    return recs, cats


@dataclass
class Fit:
    family: ModelFamily
    plan: Plan
    records: Dict[str, ParameterRecord]
    categorical: Dict[str, List[str]]
    param_map: Dict[str, Tuple[str, float]] = field(default_factory=dict)
    structure: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.param_map:
            self.param_map = dict(self.family.param_map)


def _available(family: ModelFamily, params: ProblemParameters, variables: Sequence[Any], context: Optional[dict]):
    recs = _from_variables(family, variables)
    crecs, ccats = _context_records(context)
    recs.update(crecs)
    recs.update(params.records)  # labelled records win over stated variables
    cats = dict(ccats)
    cats.update(params.categorical)
    usable_cats = {}
    for k, allowed in family.categorical.items():
        vals = [v for v in cats.get(k, []) if v in allowed()]
        if vals:
            usable_cats[k] = vals
    return recs, usable_cats, cats


def _unit_ok(family: ModelFamily, rec: ParameterRecord) -> bool:
    units = family.units.get(rec.name)
    return units is None or rec.unit in units or rec.source == "run config experiment_context"


def _need(fam: ModelFamily, name: str) -> dict:
    """A parameter a fit still needs, described for the parameter form (name, label, unit hint, example unit)."""
    s = fam.spec(name)
    if s is not None:
        return {"name": name, "label": s.label, "unit_hint": s.unit_hint, "example_unit": s.example_unit}
    units = fam.units.get(name) or ("",)
    return {"name": name, "label": name.replace("_", " "), "unit_hint": " or ".join(u or "(none)" for u in units),
            "example_unit": units[0]}


def select(concept_type: str, variables: Sequence[Any] = (), params: Optional[ProblemParameters] = None,
           context: Optional[dict] = None) -> Tuple[Optional[Fit], dict]:
    """Pick a fitted model for a concept type. Returns (fit, requirements). `requirements` is always filled in and says,
    when fit is None, which registered models cover the idea and what they still need, or what kind of model would."""
    params = params or ProblemParameters()
    covering = []
    for fam in FAMILIES:
        plan = fam.plans.get(concept_type)
        if plan is None:
            continue
        recs, cats, given_cats = _available(fam, params, variables, context)
        missing, bad, missing_records = [], [], []
        pmap, structure, derived = dict(fam.param_map), {}, {}
        if fam.derive is not None:
            derived, structure, dmissing, dbad = fam.derive(params, plan)
            missing += dmissing
            bad += dbad
            pmap.update({n: (n, 1.0) for n in derived})
        for name in plan.needs:
            if name in fam.structured_needs:
                continue
            if name in fam.categorical:
                if name not in cats:
                    missing.append(name if name not in given_cats else
                                   f"{name} (given {', '.join(given_cats[name])}; this model has data for {', '.join(fam.categorical[name]())})")
            elif name not in recs:
                missing.append(name)
                missing_records.append(_need(fam, name))
            elif not _unit_ok(fam, recs[name]):
                bad.append(f"{name} has unit '{recs[name].unit}', expected {' or '.join(fam.units[name])}")
        used = {n: recs[n] for n in plan.needs + plan.optional if n in recs and n not in fam.structured_needs}
        if not missing and not bad and fam.check is not None:
            bad += fam.check(plan, used)
        if not missing and not bad:
            used.update(derived)
            return (Fit(fam, plan, used, cats, pmap, structure),
                    {"model": fam.id, "model_name": fam.name, "status": "fitted"})
        covering.append({"model": fam.id, "model_name": fam.name, "missing": missing, "unit_problems": bad,
                         "missing_records": missing_records,
                         "optional": [_need(fam, n) for n in plan.optional if n not in recs],
                         "structured_inputs": [n for n in fam.structured_needs if n in plan.needs]})
    req = {"status": "no_fitted_model", "concept_type": concept_type, "covering_models": covering,
           "generic_need": GENERIC_NEEDS.get(concept_type, "a quantitative model of the outcome this idea should change")}
    return None, req


def requirements_text(req: dict) -> str:
    """One readable paragraph for a no-fit result."""
    parts = ["No fitted model for this problem, so nothing was simulated."]
    for c in req.get("covering_models", []):
        need = c["missing"] + c["unit_problems"]
        parts.append(f"The {c['model_name']} model covers this idea but needs: {', '.join(need)}.")
    if not req.get("covering_models"):
        parts.append("No registered model covers this idea.")
    parts.append(f"A model for it would need {req.get('generic_need')}.")
    return " ".join(parts)


# ------------------------------------------------------------------ experiment spec from a fit
def _params_for(fit: Fit, material: Optional[str]) -> dict:
    p = {}
    for name, rec in fit.records.items():
        if name in fit.param_map:
            key, scale = fit.param_map[name]
            p[key] = rec.nominal * scale
    if material is not None:
        p["material"] = material
    if fit.structure:
        p["nodes"] = [{"id": n["id"], "type": n["type"]} for n in fit.structure["nodes"]]
        p["edges"] = [dict(e) for e in fit.structure["edges"]]
    return p


def _criteria(fit: Fit) -> List[dict]:
    out = []
    for metric, op, ref in fit.plan.criteria:
        if isinstance(ref, str):
            rec = fit.records.get(ref)
            if rec is None:
                continue  # an optional limit that was not supplied is not checked
            out.append({"metric": metric, "op": op, "value": rec.nominal, "from": ref})
        else:
            out.append({"metric": metric, "op": op, "value": ref})
    return out


def _ranges(fit: Fit, material: Optional[str]) -> List[dict]:
    """Sampled inputs: every ranged record the model uses, plus the material flow curve ranges."""
    rows = []
    for name, rec in sorted(fit.records.items()):
        if rec.has_range and name in fit.param_map:
            key, scale = fit.param_map[name]
            rows.append({"path": key, "record": name, "low": rec.low * scale, "nominal": rec.nominal * scale,
                         "high": rec.high * scale, "kind": rec.kind, "range_basis": rec.range_basis,
                         "confidence": rec.confidence})
    if fit.family.material_ranges and material in MATERIALS:
        m = MATERIALS[material]
        for k in ("K", "n"):
            rows.append({"path": f"material.{k}", "record": f"{material} {k}", "low": m[f"{k}_low"], "nominal": m[k],
                         "high": m[f"{k}_high"], "kind": "handbook" if m["confidence"] != "low" else "assumption",
                         "range_basis": m["range_basis"], "confidence": m["confidence"]})
    return rows


def experiment_spec(fit: Fit) -> dict:
    """Baseline-versus-proposed spec for validate(), with model provenance and a sensitivity plan."""
    scenarios = fit.categorical.get("material") or [None]
    primary = scenarios[0]
    design, design_notes = fit.family.design(fit) if fit.family.design else ({}, [])
    base = lambda s: dict(_params_for(fit, s), **design)
    plan = fit.plan
    records = [r.to_dict() for _, r in sorted(fit.records.items())]
    low_conf = sorted(n for n, r in fit.records.items() if r.confidence == "low")
    material_note = []
    if primary is not None:
        m = MATERIALS[primary]
        material_note.append(f"Material {primary} ({m['condition']}): K {m['K']:g} MPa, n {m['n']:g}, confidence "
                             f"{m['confidence']}, {m['verification']}.")
    model = {"id": fit.family.id, "name": fit.family.name, "description": fit.family.description,
             "limitations": fit.family.limitations, "scenario_key": "material" if primary is not None else None,
             "scenarios": [s for s in scenarios if s is not None], "parameter_records": records,
             "low_confidence_parameters": low_conf, "arms": list(plan.arm_labels),
             "parameter_kinds": sorted({r.kind for r in fit.records.values()})}
    if fit.structure:
        model["network"] = {"unit": fit.structure["network_unit"], "nodes": fit.structure["nodes"],
                            "edges": fit.structure["edges"]}
    if design:
        model["design"] = design
    return {
        "kind": plan.kind, "baseline": dict(base(primary), **plan.baseline), "proposed": dict(base(primary), **plan.proposed),
        "metric": plan.metric, "direction": plan.direction, "deterministic": plan.deterministic,
        "notes": list(plan.notes) + design_notes + material_note,
        "model": model,
        "sensitivity": {"samples": plan.mc_samples, "seed": 7, "sampling": "triangular",
                        "criteria": _criteria(fit),
                        "scenarios": [{"material": s, "base": base(s), "ranges": _ranges(fit, s)}
                                      for s in scenarios]},
    }
