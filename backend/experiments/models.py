"""Problem-specific (fitted) simulation models and how a problem selects one. Stdlib only.

A hypothesis is only simulated when a model family fits the problem: every parameter the family needs is supplied
for THIS problem, as a labelled ParameterRecord (with source, range and confidence) or as a numeric variable the
user stated. Selection looks only at the supplied parameter names, units and categorical choices. It never looks
at the problem wording. When nothing fits, no simulation is run and the result says which model and which
parameters would be needed. Generic template simulations with made-up parameters are not used for hypotheses.

Parameter input format (run input `parameters`, `investigate(parameters=...)`):
    {"records": [ParameterRecord dicts], "categorical": {"material": ["copper", "silver"]}}
The first categorical value is the primary scenario. Every listed value is analysed in the sensitivity step.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .parameters import ParameterRecord
from .runners import MATERIALS

MAX_CATEGORICAL_VALUES = 4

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
    optional: Tuple[str, ...] = ()  # records used when present (for criteria)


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

    def required_for(self, plan: Plan) -> List[str]:
        return list(plan.needs)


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


FAMILIES: Tuple[ModelFamily, ...] = (_strip_rolling(),)


# ------------------------------------------------------------------ problem parameters
@dataclass
class ProblemParameters:
    records: Dict[str, ParameterRecord] = field(default_factory=dict)
    categorical: Dict[str, List[str]] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.records and not self.categorical


def parse_parameters(raw: Optional[dict]) -> ProblemParameters:
    """Validate the `parameters` input. Raises ValueError with a readable message."""
    if raw is None:
        return ProblemParameters()
    if not isinstance(raw, dict) or set(raw) - {"records", "categorical"}:
        raise ValueError("parameters must be an object with optional 'records' and 'categorical'")
    recs = raw.get("records") or []
    if not isinstance(recs, list) or len(recs) > 100:
        raise ValueError("parameters.records must be a list of at most 100 parameter records")
    out: Dict[str, ParameterRecord] = {}
    for d in recs:
        if not isinstance(d, dict):
            raise ValueError("each parameter record must be an object")
        try:
            r = ParameterRecord.from_dict(d)
        except TypeError as e:
            raise ValueError(f"invalid parameter record: {e}")
        if not isinstance(r.name, str) or not r.name or len(r.name) > 80:
            raise ValueError("parameter record names must be non-empty strings of at most 80 characters")
        if r.name in out:
            raise ValueError(f"duplicate parameter record {r.name!r}")
        out[r.name] = r
    cat = raw.get("categorical") or {}
    if not isinstance(cat, dict):
        raise ValueError("parameters.categorical must be an object of name -> list of values")
    cats: Dict[str, List[str]] = {}
    for k, v in cat.items():
        vals = [v] if isinstance(v, str) else v
        if not isinstance(vals, list) or not vals or len(vals) > MAX_CATEGORICAL_VALUES or \
                not all(isinstance(x, str) and 0 < len(x) <= 40 for x in vals):
            raise ValueError(f"categorical {k!r} must be 1 to {MAX_CATEGORICAL_VALUES} short strings")
        cats[str(k)] = list(dict.fromkeys(vals))
    return ProblemParameters(out, cats)


def _from_variables(family: ModelFamily, variables: Sequence[Any]) -> Dict[str, ParameterRecord]:
    """Numeric variables the user stated, as zero-range user_input records under the family's names."""
    out = {}
    for rec_name, aliases in family.variable_aliases.items():
        for v in variables:
            if (v.name, v.unit) in aliases and isinstance(v.value, (int, float)) and not isinstance(v.value, bool):
                out[rec_name] = ParameterRecord(rec_name, family.units[rec_name][0], float(v.value), float(v.value),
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
        missing, bad = [], []
        for name in plan.needs:
            if name in fam.categorical:
                if name not in cats:
                    missing.append(name if name not in given_cats else
                                   f"{name} (given {', '.join(given_cats[name])}; this model has data for {', '.join(fam.categorical[name]())})")
            elif name not in recs:
                missing.append(name)
            elif not _unit_ok(fam, recs[name]):
                bad.append(f"{name} has unit '{recs[name].unit}', expected {' or '.join(fam.units[name])}")
        if not missing and not bad:
            used = {n: recs[n] for n in plan.needs + plan.optional if n in recs}
            return Fit(fam, plan, used, cats), {"model": fam.id, "model_name": fam.name, "status": "fitted"}
        covering.append({"model": fam.id, "model_name": fam.name, "missing": missing, "unit_problems": bad})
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
        if name in fit.family.param_map:
            key, scale = fit.family.param_map[name]
            p[key] = rec.nominal * scale
    if material is not None:
        p["material"] = material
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
        if rec.has_range and name in fit.family.param_map:
            key, scale = fit.family.param_map[name]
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
    base = _params_for(fit, primary)
    plan = fit.plan
    records = [r.to_dict() for _, r in sorted(fit.records.items())]
    low_conf = sorted(n for n, r in fit.records.items() if r.confidence == "low")
    material_note = []
    if primary is not None:
        m = MATERIALS[primary]
        material_note.append(f"Material {primary} ({m['condition']}): K {m['K']:g} MPa, n {m['n']:g}, confidence "
                             f"{m['confidence']}, {m['verification']}.")
    return {
        "kind": plan.kind, "baseline": dict(base, **plan.baseline), "proposed": dict(base, **plan.proposed),
        "metric": plan.metric, "direction": plan.direction, "deterministic": plan.deterministic,
        "notes": list(plan.notes) + material_note,
        "model": {"id": fit.family.id, "name": fit.family.name, "description": fit.family.description,
                  "limitations": fit.family.limitations, "scenario_key": "material" if primary is not None else None,
                  "scenarios": [s for s in scenarios if s is not None], "parameter_records": records,
                  "low_confidence_parameters": low_conf},
        "sensitivity": {"samples": plan.mc_samples, "seed": 7, "sampling": "triangular",
                        "criteria": _criteria(fit),
                        "scenarios": [{"material": s, "base": _params_for(fit, s), "ranges": _ranges(fit, s)}
                                      for s in scenarios]},
    }
