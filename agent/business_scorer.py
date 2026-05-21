"""Project incremental ARR and a composite ranking score.

Deterministic. No LLM. Used to rank passing cohorts before approval routing.
"""
from __future__ import annotations

import math

from agent.tools.config_loader import load_config

_cfg = load_config()
_INTERVENTION_EFFECT = _cfg["evaluation"]["intervention_effect_assumption"]
_AVG_REV = _cfg["evaluation"]["avg_revenue_per_conversion"]


def score(stats: dict) -> dict:
    """Score a cohort. Inputs are the dict from statistical_evaluator.evaluate_cohort."""
    n = stats["n"]
    cohort_rate = stats["cohort_rate"]
    baseline_rate = stats["baseline_rate"]
    lift = stats["lift"]
    p_value = stats["p_value"]

    incremental_conversions = n * max(cohort_rate - baseline_rate, 0) * _INTERVENTION_EFFECT
    projected_arr = incremental_conversions * _AVG_REV

    # Confidence factor: tighter p-values get more weight, capped at 1.0.
    # log10(1/p) maps p=0.01 → 2, p=0.001 → 3; clip into [0, 3].
    confidence_factor = min(3.0, max(0.0, math.log10(1.0 / max(p_value, 1e-9)))) / 3.0

    composite = lift * math.log(max(n, 2)) * (0.5 + 0.5 * confidence_factor)

    return {
        "incremental_conversions": float(incremental_conversions),
        "projected_arr": float(projected_arr),
        "confidence_factor": float(confidence_factor),
        "composite_score": float(composite),
    }
