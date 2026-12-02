"""Falsifiable hypotheses from transformation concepts, with an experiment specification only when a model fitted to
the problem exists (experiments.models). Otherwise the hypothesis stays 'untested' and records which model and which
parameters would be needed. No generic template simulation is attached."""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from experiments.models import ProblemParameters, experiment_spec, select

from ..schemas import Hypothesis, Problem, Provenance
from ..transformation_engine import Concept

CATEGORIES = ("performance", "robustness", "efficiency", "safety", "scalability", "stability")
CONCEPT_CATEGORY = {
    "close_feedback_loop": "robustness", "add_sensing": "robustness", "add_buffer": "scalability",
    "add_overload_protection": "safety", "add_dissipation_path": "stability", "distribute_load": "performance",
    "allocate_resources": "efficiency",
}
DEFAULT_MIN_EFFECT = 0.05


def experiment_for(concept_type: str, problem: Problem, context: Optional[dict] = None,
                   parameters: Optional[ProblemParameters] = None) -> Optional[dict]:
    """Experiment spec from a model fitted to THIS problem, or None. There is no template fallback: a simulation whose
    parameters do not come from the problem cannot say anything about it."""
    spec, _ = plan_for(concept_type, problem, context, parameters)
    return spec


def plan_for(concept_type: str, problem: Problem, context: Optional[dict] = None,
             parameters: Optional[ProblemParameters] = None) -> Tuple[Optional[dict], dict]:
    """(spec or None, requirements). Selection uses the problem's stated variables and supplied parameter records only."""
    fit, req = select(concept_type, problem.variables, parameters, context)
    if fit is None:
        return None, req
    spec = experiment_spec(fit)
    spec["min_effect"] = DEFAULT_MIN_EFFECT
    return spec, req


def generate(concepts: Sequence[Concept], problem: Problem, context: Optional[dict] = None,
             provenance: Provenance = Provenance.COMPUTATION, parameters: Optional[ProblemParameters] = None) -> List[Hypothesis]:
    out = []
    for i, c in enumerate(concepts, 1):
        cat = CONCEPT_CATEGORY.get(c.concept_type, "performance")
        spec, req = plan_for(c.concept_type, problem, context, parameters)
        metric = spec["metric"] if spec else "the relevant outcome metric"
        direction = ("lower" if spec is None or spec["direction"] == "lower" else "higher")
        eff = int(DEFAULT_MIN_EFFECT * 100)
        if spec:
            statement = (f"If the design applies '{c.name}' (transferred from {c.analog_name}), then {metric} will be "
                         f"{direction} than in the current design.")
        else:
            statement = (f"If the design applies '{c.name}' (transferred from {c.analog_name}), the problem's key outcome "
                         f"will improve compared with the current design. No model fitted to this problem covers this idea, so "
                         f"the outcome metric and its model still have to be supplied.")
        prediction = (f"{metric} is {direction} by at least {eff}% on average and in at least 90% of seeded runs "
                      f"compared with the baseline arm.") if spec else \
            f"{metric} improves; no quantitative prediction is possible without a fitted model (see the validation result for what it needs)."
        falsifier = (f"The hypothesis is falsified if the mean improvement in {metric} is below {eff}% or the proposed arm "
                     f"wins in fewer than 90% of seeded runs, or if any hard constraint is violated.") if spec else \
            "Not falsifiable yet: define the outcome metric and supply a model fitted to this problem."
        out.append(Hypothesis(id=f"H{i}-{c.concept_type}", statement=statement, prediction=prediction, falsifier=falsifier,
                              category=cat, provenance=provenance, status="untested", experiment=spec,
                              based_on=[c.id], model_requirements=None if spec else req))
    return out
