"""Turn a hypothesis into a validated BigQuery query and execute it.

Flow:
  1. Try a deterministic template if the hypothesis maps to a known signal column.
  2. Otherwise, ask Gemini for SQL, then run it through bigquery_tool.validate_select_only().
  3. If validation fails, fall back to a "generic single-signal" template.
  4. Execute and return a dataframe with the outcome column.

The template fallback is what keeps the demo robust: even if Gemini produces
nonsense SQL, the cycle still produces evaluable cohorts.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from agent.tools import bigquery_tool
from agent.tools.config_loader import load_config
from agent.tools.gemini_client import safe_generate

_log = logging.getLogger(__name__)
_cfg = load_config()
_PROJECT = _cfg["gcp"]["project_id"]
_MARTS = _cfg["gcp"]["bigquery_dataset_marts"]
_PROMPT_PATH = Path(__file__).parent / "prompts" / "sql_builder.txt"


# Deterministic templates for common single-signal hypotheses.
# Each entry: signal column → (predicate, friendly name).
_TEMPLATES: dict[str, str] = {
    "feature_exports_first_session": "feature_exports_first_session >= 3",
    "brand_assets_imported_first_24h": "brand_assets_imported_first_24h >= 1",
    "feature_invites_30d": "feature_invites_30d >= 1 AND invites_accepted_30d = 0",
    "soft_limits_hit_30d": "soft_limits_hit_30d >= 1",
    "feature_exports_30d": "feature_exports_30d >= 5",
    "events_last_7d": "events_last_7d >= 10",
    "email_opens_30d": "email_opens_30d >= 3",
}


def _template_query(predicate: str) -> str:
    return f"""
    SELECT
      user_id,
      plan_tier,
      user_value_tier,
      days_since_last_active,
      days_since_last_email_open,
      email_opens_pct_30d,
      upgraded_within_14d
    FROM `{_PROJECT}.{_MARTS}.user_360`
    WHERE signup_date <= DATE_SUB(CURRENT_DATE(), INTERVAL 14 DAY)
      AND ({predicate})
    """


def _try_templates(hypothesis: dict) -> str | None:
    """Pick a template based on which signal columns the hypothesis cites."""
    signals = [s.strip() for s in (hypothesis.get("signals_used") or [])]
    for sig in signals:
        if sig in _TEMPLATES:
            return _template_query(_TEMPLATES[sig])
    # Pattern-string heuristics for hypotheses that didn't name the column cleanly
    pattern = (hypothesis.get("behavioral_pattern") or "").lower()
    for keyword, col in [
        ("export", "feature_exports_first_session"),
        ("brand asset", "brand_assets_imported_first_24h"),
        ("invite", "feature_invites_30d"),
        ("soft limit", "soft_limits_hit_30d"),
    ]:
        if keyword in pattern and col in _TEMPLATES:
            return _template_query(_TEMPLATES[col])
    return None


def _render_prompt(hypothesis: dict) -> str:
    tpl = _PROMPT_PATH.read_text(encoding="utf-8")
    return (
        tpl
        .replace("{{pattern}}", hypothesis.get("behavioral_pattern", ""))
        .replace("{{rationale}}", hypothesis.get("rationale", ""))
        .replace("{{signals}}", ", ".join(hypothesis.get("signals_used") or []))
        .replace("{{schema_summary}}", bigquery_tool.get_schema_summary())
        .replace("{{project}}", _PROJECT)
        .replace("{{marts_dataset}}", _MARTS)
    )


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n", "", s)
        if s.endswith("```"):
            s = s[: -3]
    return s.strip()


def build_and_execute(hypothesis: dict) -> tuple[pd.DataFrame, str, str]:
    """Return (cohort_df, sql_used, source_label).

    source_label is one of: "template", "llm", "fallback".
    """
    # 1) Template first — fastest and safest.
    tpl_sql = _try_templates(hypothesis)
    if tpl_sql:
        v = bigquery_tool.validate_select_only(tpl_sql)
        if v.ok:
            df = bigquery_tool.execute_query(tpl_sql)
            return df, tpl_sql, "template"

    # 2) Ask Gemini.
    prompt = _render_prompt(hypothesis)
    text = safe_generate(prompt, temperature=_cfg["model"]["temperature_sql"])
    if text:
        sql = _strip_fences(text)
        v = bigquery_tool.validate_select_only(sql)
        if v.ok:
            try:
                df = bigquery_tool.execute_query(sql)
                return df, sql, "llm"
            except Exception as e:
                _log.warning("LLM SQL executed-but-errored: %s", e)
        else:
            _log.warning("LLM SQL validation failed: %s", v.reason)

    # 3) Last resort: broad fallback ensuring the cycle still produces something.
    fb_sql = _template_query("events_last_30d >= 5")
    df = bigquery_tool.execute_query(fb_sql)
    return df, fb_sql, "fallback"
