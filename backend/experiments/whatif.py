"""Interactive What-If simulation runner using the exact fitted experiment validation models. Stdlib only."""
from __future__ import annotations

from typing import Any, Dict

from intelligence.schemas import Hypothesis
from intelligence.validation_engine import validate

from .models import experiment_spec, parse_parameters, select


def simulate_whatif(concept_type: str, raw_parameters: dict, seed: int = 0, seeds_count: int = 8,
                    hypothesis_id: str = "whatif") -> Dict[str, Any]:
    """Run deterministic/common-random-number What-If simulation for one intervention and parameter set.

    Reuses experiments.models.select and intelligence.validation_engine.validate so interactive slider outputs
    and trajectories come from the exact same simulation code as main discovery validation.
    """
    parsed = parse_parameters(raw_parameters or {})
    fit, req = select(concept_type, params=parsed)
    if fit is None:
        return {
            "status": "needs_parameters",
            "provenance": "computation",
            "concept_type": concept_type,
            "requirements": req,
        }

    n_seeds = 1 if fit.plan.deterministic else max(1, min(20, int(seeds_count)))
    base_seed = int(seed)
    seeds = tuple(range(base_seed, base_seed + n_seeds))
    hyp = Hypothesis(
        id=str(hypothesis_id or "whatif"),
        statement=f"What-if simulation for {concept_type}",
        prediction="computed by runner",
        falsifier="baseline >= proposed",
        category="whatif",
        experiment=experiment_spec(fit),
    )
    val = validate(hyp, seeds=seeds)
    ev = dict(val.evidence or {})
    return {
        "status": "ok",
        "provenance": "computation",
        "concept_type": concept_type,
        "outcome": val.outcome,
        "method": val.method,
        "caveats": val.caveats,
        "model": ev.get("model"),
        "metric": ev.get("metric"),
        "direction": ev.get("direction"),
        "baseline_mean": ev.get("baseline_mean"),
        "proposed_mean": ev.get("proposed_mean"),
        "win_rate": ev.get("win_rate"),
        "n": ev.get("n"),
        "criteria": (ev.get("sensitivity") or {}).get("criteria", []),
        "other_metric_changes": ev.get("other_metric_changes", []),
        "trajectory": ev.get("trajectory"),
    }
