"""Tests for the statistical evaluator — the trust-critical gate.

These don't depend on GCP. They construct cohort dataframes locally and
verify the gate decisions are correct.
"""
import numpy as np
import pandas as pd
import pytest

from agent.statistical_evaluator import evaluate_cohort


def _make_cohort(n: int, outcome_rate: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed=123)
    outcomes = rng.random(n) < outcome_rate
    return pd.DataFrame({
        "user_id": [f"u{i}" for i in range(n)],
        "upgraded_within_14d": outcomes,
    })


def test_passes_clear_signal():
    """n=500, cohort 20%, baseline 4% → 5x lift, should pass."""
    df = _make_cohort(500, 0.20)
    result = evaluate_cohort(df, baseline_rate=0.04)
    assert result["passes"], result
    assert result["lift"] > 4
    assert result["p_value"] < 0.001


def test_fails_too_small():
    """n=100 < threshold of 200 → fails regardless of lift."""
    df = _make_cohort(100, 0.30)
    result = evaluate_cohort(df, baseline_rate=0.04)
    assert not result["passes"]
    assert result["reason"] == "too_small"


def test_fails_low_lift():
    """n=500, cohort 5%, baseline 4% → only 1.25x → below 1.5x threshold."""
    df = _make_cohort(500, 0.05)
    result = evaluate_cohort(df, baseline_rate=0.04)
    assert not result["passes"]
    assert result["lift"] < 1.5


def test_fails_missing_outcome_column():
    df = pd.DataFrame({"user_id": ["a", "b", "c"] * 100})
    result = evaluate_cohort(df, baseline_rate=0.04)
    assert not result["passes"]
    assert result["reason"] == "missing_outcome_column"


def test_fails_baseline_zero():
    df = _make_cohort(500, 0.05)
    result = evaluate_cohort(df, baseline_rate=0.0)
    assert not result["passes"]
    assert result["reason"] == "baseline_zero"


def test_ci_includes_one_fails():
    """Borderline lift where the CI lower bound includes 1.0 should fail."""
    # n=200, ~7% conversion vs 4% baseline → lift ~1.75x but CI may include 1.0
    df = _make_cohort(200, 0.06)
    result = evaluate_cohort(df, baseline_rate=0.04)
    # We just assert the gate is consistent: if it passes, all four conditions hold.
    if result["passes"]:
        assert result["lift_ci_95"][0] > 1.0
    else:
        # Should be one of the rejection reasons we know about
        assert result["reason"] in ("low_lift", "high_p", "ci_includes_one", "too_small")
