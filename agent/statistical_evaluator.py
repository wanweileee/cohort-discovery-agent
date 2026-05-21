"""Pure-Python gate that decides whether a cohort's lift is real.

No LLM here. Trust-critical: if this is wrong, the agent ships campaigns
based on noise. Tests live in tests/test_evaluator.py.

Gate (all must pass):
  - n ≥ min_cohort_size       (default 200)
  - lift ≥ min_lift           (default 1.5)
  - p-value < max_p_value     (default 0.01, two-proportion z-test)
  - lift's 95% CI lower bound > 1.0
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportions_ztest

from agent.tools.config_loader import load_config

_cfg = load_config()
_MIN_N = _cfg["evaluation"]["min_cohort_size"]
_MIN_LIFT = _cfg["evaluation"]["min_lift"]
_MAX_P = _cfg["evaluation"]["max_p_value"]


def evaluate_cohort(
    cohort_df: pd.DataFrame,
    baseline_rate: float,
    outcome_col: str = "upgraded_within_14d",
) -> dict:
    """Return a dict with `passes` + diagnostic fields.

    Comparison is cohort-vs-baseline using a two-proportion z-test. We treat
    the baseline as a synthetic "comparison group" of size 10× the cohort
    sampled at the baseline rate — a standard approximation when the global
    baseline is known with high precision (i.e. from millions of users).
    """
    n = len(cohort_df)
    if n < _MIN_N:
        return {"passes": False, "reason": "too_small", "n": n, "baseline_rate": baseline_rate}

    if outcome_col not in cohort_df.columns:
        return {"passes": False, "reason": "missing_outcome_column", "n": n, "baseline_rate": baseline_rate}

    outcomes = cohort_df[outcome_col].astype(int)
    cohort_successes = int(outcomes.sum())
    cohort_rate = cohort_successes / n

    if baseline_rate <= 0:
        return {"passes": False, "reason": "baseline_zero", "n": n, "cohort_rate": cohort_rate, "baseline_rate": baseline_rate}

    lift = cohort_rate / baseline_rate
    comp_n = n * 10
    comp_successes = int(round(baseline_rate * comp_n))

    try:
        z, p_value = proportions_ztest(
            count=[cohort_successes, comp_successes],
            nobs=[n, comp_n],
            alternative="larger",  # we only care about positive lift
        )
    except Exception:
        z, p_value = 0.0, 1.0

    # 95% CI for lift via normal approx on cohort rate.
    se = math.sqrt(cohort_rate * (1 - cohort_rate) / n) if 0 < cohort_rate < 1 else 0.0
    ci_low = (cohort_rate - 1.96 * se) / baseline_rate
    ci_high = (cohort_rate + 1.96 * se) / baseline_rate

    passes = (
        n >= _MIN_N
        and lift >= _MIN_LIFT
        and p_value < _MAX_P
        and ci_low > 1.0
    )

    return {
        "passes": bool(passes),
        "n": n,
        "cohort_rate": float(cohort_rate),
        "baseline_rate": float(baseline_rate),
        "lift": float(lift),
        "lift_ci_95": [float(ci_low), float(ci_high)],
        "p_value": float(p_value),
        "z": float(z),
        "reason": "passes" if passes else ("low_lift" if lift < _MIN_LIFT else ("high_p" if p_value >= _MAX_P else "ci_includes_one")),
    }
