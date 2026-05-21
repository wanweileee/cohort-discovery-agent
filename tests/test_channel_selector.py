"""Tests for the channel selector — confirms each rule fires correctly.

These don't depend on GCP; they build minimal cohort dataframes locally.
"""
import pandas as pd
import pytest

from agent.channel_selector import select


def _cohort(n: int, *, days_inactive: float = 14, email_open_pct: float = 0.5, tier: str = "free") -> pd.DataFrame:
    return pd.DataFrame({
        "user_id": [f"u{i}" for i in range(n)],
        "days_since_last_active": [days_inactive] * n,
        "email_opens_pct_30d": [email_open_pct] * n,
        "days_since_last_email_open": [3.0] * n,
        "user_value_tier": [tier] * n,
        "upgraded_within_14d": [False] * n,
    })


def test_high_value_small_cohort_routes_to_sales_task():
    df = _cohort(n=30, tier="enterprise")
    result = select(df)
    assert result["primary_channel"] == "sales_task"
    assert "high-value" in result["rationale"].lower() or "small" in result["rationale"].lower()


def test_large_cohort_routes_to_paid_ads():
    df = _cohort(n=800, tier="free")
    result = select(df)
    assert result["primary_channel"] == "paid_ad_audience"


def test_recent_in_product_routes_to_in_app():
    df = _cohort(n=400, days_inactive=2, tier="pro")
    result = select(df)
    assert result["primary_channel"] == "in_app_message"


def test_weak_email_engagement_avoids_email():
    df = _cohort(n=300, days_inactive=20, email_open_pct=0.1, tier="pro")
    result = select(df)
    assert result["primary_channel"] in ("push_notification", "paid_ad_audience")


def test_default_to_email():
    df = _cohort(n=400, days_inactive=20, email_open_pct=0.6, tier="pro")
    result = select(df)
    assert result["primary_channel"] == "email"


def test_signals_returned():
    df = _cohort(n=400)
    result = select(df)
    assert "cohort_size" in result["signals"]
    assert "avg_email_open_pct_30d" in result["signals"]
    assert "dominant_user_tier" in result["signals"]
