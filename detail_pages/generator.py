"""Generate one HTML detail page per cohort and upload to Cloud Storage.

The template has three tabs (Marketing / Data / Compliance). We pass a
dense `cohort` dict and a `cycle` dict — see usage below.

If the Cloud Storage bucket isn't writable (no creds), we still write the
file locally to detail_pages/output/ so the demo doesn't fail.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()
_BUCKET = _cfg["detail_pages"]["bucket"]
_BASE_URL = _cfg["detail_pages"]["base_url"]

_TPL_DIR = Path(__file__).parent / "templates"
_OUT_DIR = Path(__file__).parent / "output"
_OUT_DIR.mkdir(parents=True, exist_ok=True)

_env = Environment(
    loader=FileSystemLoader(str(_TPL_DIR)),
    autoescape=select_autoescape(["html"]),
)


def _build_cohort_context(candidate: dict, campaign_id: str) -> dict[str, Any]:
    h = candidate["hypothesis"]
    s = candidate["stats"]
    sc = candidate["score"]
    cs = candidate["channel_choice"]
    users_df = candidate["users"]

    sample_users = (
        users_df[["user_id", "plan_tier", "upgraded_within_14d"]]
        .head(10)
        .to_dict("records")
        if "plan_tier" in users_df.columns else
        users_df[["user_id", "upgraded_within_14d"]].head(10).to_dict("records")
    )

    return {
        "name": h.get("behavioral_pattern", "Unnamed cohort"),
        "cohort_id": candidate["cohort_id"],
        "campaign_id": campaign_id,
        "discovered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "channel": cs["primary_channel"],
        "channel_rationale": cs["rationale"],
        "channel_fallbacks": cs.get("fallback_channels") or [],
        "tl_dr": f"{s['n']} users matching this pattern convert at {s['lift']:.1f}x baseline (p={s['p_value']:.4f}). Projected ARR if activated: ${sc['projected_arr']:,.0f}.",
        "rationale": h.get("rationale", ""),
        "pattern": h.get("behavioral_pattern", ""),
        "n": s["n"],
        "lift": s["lift"],
        "lift_ci_low": s["lift_ci_95"][0],
        "lift_ci_high": s["lift_ci_95"][1],
        "p_value": s["p_value"],
        "z": s["z"],
        "cohort_rate": s["cohort_rate"],
        "baseline_rate": s["baseline_rate"],
        "passes": s["passes"],
        "reason": s.get("reason", ""),
        "composite_score": sc["composite_score"],
        "projected_arr": sc["projected_arr"],
        "cohort_sql": candidate.get("cohort_sql", ""),
        "sql_source": candidate.get("sql_source", "template"),
        "sample_users": sample_users,
        "campaign": candidate["campaign"],
    }


def _build_cycle_context(cycle_summary: dict) -> dict[str, Any]:
    return {
        "hypothesis_count": cycle_summary.get("hypothesis_count", 0),
        "passing_cohorts": cycle_summary.get("passing_cohorts", 0),
        "duration_seconds": round(cycle_summary.get("duration_seconds", 0), 1),
        "all_hypotheses": cycle_summary.get("all_hypotheses", []),
    }


def generate_page(candidate: dict, campaign_id: str, cycle_summary: dict) -> str:
    """Render the HTML, write to GCS (best-effort) + local file, return the URL."""
    tpl = _env.get_template("cohort_detail.html")
    html = tpl.render(
        cohort=_build_cohort_context(candidate, campaign_id),
        cycle=_build_cycle_context(cycle_summary),
    )

    filename = f"cohort_{campaign_id}.html"
    local_path = _OUT_DIR / filename
    local_path.write_text(html, encoding="utf-8")

    # Best-effort upload to Cloud Storage.
    try:
        from google.cloud import storage
        client = storage.Client(project=_cfg["gcp"]["project_id"])
        bucket = client.bucket(_BUCKET)
        blob = bucket.blob(filename)
        blob.upload_from_string(html, content_type="text/html; charset=utf-8")
        public_url = f"{_BASE_URL}/{filename}"
        _log.info("Uploaded %s → %s", filename, public_url)
        return public_url
    except Exception as e:
        _log.warning("GCS upload failed, returning local file URL: %s", e)
        return local_path.resolve().as_uri()
