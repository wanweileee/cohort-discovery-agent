"""Pick the right channel for a cohort. Deterministic rules from BUILD_SPEC §2.5.

No LLM here — channel choice is policy, not reasoning. Rules apply in order;
the first matching tier wins.

Inputs (computed from the cohort dataframe):
  - avg days_since_last_active            → in-app viability
  - avg email_opens_pct_30d               → email viability
  - cohort size                           → sales-task vs paid-ads viability
  - dominant user_value_tier              → enterprise vs mass-market routing

Output: {primary_channel, fallback_channels, rationale, signals}.
"""
from __future__ import annotations

from collections import Counter

import pandas as pd

from agent.tools.config_loader import load_config

_cfg = load_config()
_RULES = _cfg["channels"]["selection_rules"]
_AVAILABLE = set(_cfg["channels"]["available_channels"])


def _dominant_tier(values: list[str]) -> str:
    if not values:
        return "free"
    return Counter(values).most_common(1)[0][0]


def select(cohort_df: pd.DataFrame) -> dict:
    n = len(cohort_df)
    signals: dict = {"cohort_size": n}

    # Defensive: not every template returns every column. Use safe defaults.
    def _avg(col: str, default: float = 0.0) -> float:
        if col in cohort_df.columns and len(cohort_df) > 0:
            return float(cohort_df[col].fillna(default).mean())
        return default

    avg_days_inactive = _avg("days_since_last_active", 999)
    avg_email_open_pct = _avg("email_opens_pct_30d", 0.0)
    avg_days_since_email_open = _avg("days_since_last_email_open", 999)
    tiers = cohort_df["user_value_tier"].astype(str).tolist() if "user_value_tier" in cohort_df.columns else []
    dominant_tier = _dominant_tier(tiers)

    signals.update({
        "avg_days_inactive": round(avg_days_inactive, 1),
        "avg_email_open_pct_30d": round(avg_email_open_pct, 3),
        "avg_days_since_email_open": round(avg_days_since_email_open, 1),
        "dominant_user_tier": dominant_tier,
    })

    # ----- Rule 1: high-value small cohort → sales task
    is_enterprise = dominant_tier in ("enterprise", "business")
    if (
        is_enterprise
        and n < _RULES["high_value_small_cohort_threshold"]
        and "sales_task" in _AVAILABLE
    ):
        return {
            "primary_channel": "sales_task",
            "fallback_channels": [c for c in ("email", "in_app_message") if c in _AVAILABLE],
            "rationale": (
                f"Cohort is small ({n}) and skews high-value ({dominant_tier}). "
                "Manual outreach via Salesforce is higher-leverage than scaled channels."
            ),
            "signals": signals,
        }

    # ----- Rule 2: large, broad cohort → paid ads
    if n >= _RULES["paid_ads_min_cohort_size"] and "paid_ad_audience" in _AVAILABLE:
        fallbacks = [c for c in ("email", "in_app_message") if c in _AVAILABLE]
        return {
            "primary_channel": "paid_ad_audience",
            "fallback_channels": fallbacks,
            "rationale": (
                f"Cohort is large ({n} ≥ {_RULES['paid_ads_min_cohort_size']}). "
                "Paid retargeting + email is the most scalable combination."
            ),
            "signals": signals,
        }

    # ----- Rule 3: recent in product → in-app message
    if avg_days_inactive <= _RULES["in_app_recency_max_days"] and "in_app_message" in _AVAILABLE:
        return {
            "primary_channel": "in_app_message",
            "fallback_channels": [c for c in ("email", "push_notification") if c in _AVAILABLE],
            "rationale": (
                f"Cohort is active in-product (avg {signals['avg_days_inactive']}d "
                f"≤ {_RULES['in_app_recency_max_days']}d). In-app reaches them in context."
            ),
            "signals": signals,
        }

    # ----- Rule 4: weak email engagement → avoid email, prefer push or ads
    if avg_email_open_pct < _RULES["email_engagement_min_30d_open_pct"]:
        if "push_notification" in _AVAILABLE:
            return {
                "primary_channel": "push_notification",
                "fallback_channels": [c for c in ("paid_ad_audience", "in_app_message") if c in _AVAILABLE],
                "rationale": (
                    f"Email engagement is weak (avg 30d open rate {signals['avg_email_open_pct_30d']:.0%} "
                    f"< {_RULES['email_engagement_min_30d_open_pct']:.0%}). Push reaches them more reliably."
                ),
                "signals": signals,
            }
        if "paid_ad_audience" in _AVAILABLE:
            return {
                "primary_channel": "paid_ad_audience",
                "fallback_channels": [c for c in ("in_app_message",) if c in _AVAILABLE],
                "rationale": (
                    f"Email engagement is weak (avg 30d open rate {signals['avg_email_open_pct_30d']:.0%}). "
                    "Paid retargeting can reach them outside the inbox."
                ),
                "signals": signals,
            }

    # ----- Default: email
    return {
        "primary_channel": "email",
        "fallback_channels": [c for c in ("in_app_message", "push_notification") if c in _AVAILABLE],
        "rationale": (
            f"Cohort has healthy email engagement (avg open rate {signals['avg_email_open_pct_30d']:.0%}) "
            f"and moderate product recency (avg {signals['avg_days_inactive']}d). Email is the highest-leverage default."
        ),
        "signals": signals,
    }
