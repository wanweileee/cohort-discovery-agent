"""Persistence layer for the agent.

Two backends:
  - BigQuery `agent_state.*` for durable, queryable history
    (hypotheses, cohorts, campaigns, decisions)
  - Firestore for short-lived state — pending approvals, cycle metadata

Slack webhook reads Firestore (low latency, native to GCP). The agent reads
BigQuery when it needs to look back over multiple cycles.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from google.cloud import firestore

from agent.tools import bigquery_tool
from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()
_STATE = _cfg["gcp"]["bigquery_dataset_state"]

_firestore = firestore.Client(project=_cfg["gcp"]["project_id"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------------------
# Hypotheses
# ---------------------------------------------------------------------------
def save_hypothesis(outcome: str, h: dict) -> str:
    hid = new_id("hyp")
    bigquery_tool.insert_row(_STATE, "hypotheses", {
        "hypothesis_id": hid,
        "outcome": outcome,
        "behavioral_pattern": h.get("behavioral_pattern", ""),
        "rationale": h.get("rationale", ""),
        "signals_used": h.get("signals_used", []),
        "priority_score": float(h.get("priority_score", 0)),
        "generated_at": _now(),
        "status": "pending",
    })
    return hid


def recent_hypothesis_patterns(outcome: str, days: int = 30) -> list[str]:
    """Patterns the agent has already tested in the last N days. Used to avoid repeats."""
    sql = f"""
    SELECT DISTINCT behavioral_pattern
    FROM `{_cfg['gcp']['project_id']}.{_STATE}.hypotheses`
    WHERE outcome = '{outcome}'
      AND generated_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {days} DAY)
    """
    try:
        df = bigquery_tool.query_to_dataframe(sql)
        return df["behavioral_pattern"].tolist()
    except Exception as e:
        _log.warning("recent_hypothesis_patterns failed: %s", e)
        return []


# ---------------------------------------------------------------------------
# Cohorts
# ---------------------------------------------------------------------------
def save_cohort(hypothesis_id: str, stats: dict, score: dict, sql: str) -> str:
    cid = new_id("coh")
    bigquery_tool.insert_row(_STATE, "cohorts", {
        "cohort_id": cid,
        "hypothesis_id": hypothesis_id,
        "n": int(stats.get("n", 0)),
        "cohort_rate": float(stats.get("cohort_rate", 0)),
        "baseline_rate": float(stats.get("baseline_rate", 0)),
        "lift": float(stats.get("lift", 0)),
        "lift_ci_low": float(stats.get("lift_ci_95", [0, 0])[0]),
        "lift_ci_high": float(stats.get("lift_ci_95", [0, 0])[1]),
        "p_value": float(stats.get("p_value", 1.0)),
        "projected_arr": float(score.get("projected_arr", 0)),
        "composite_score": float(score.get("composite_score", 0)),
        "passes_thresholds": bool(stats.get("passes", False)),
        "discovered_at": _now(),
        "cohort_sql": sql,
    })
    return cid


# ---------------------------------------------------------------------------
# Campaigns + decisions
# ---------------------------------------------------------------------------
def save_campaign_draft(cohort_id: str, channel: str, campaign: dict, detail_page_url: str | None = None) -> str:
    import json
    cmid = new_id("cmp")
    bigquery_tool.insert_row(_STATE, "campaigns", {
        "campaign_id": cmid,
        "cohort_id": cohort_id,
        "channel": channel,
        "variants": json.dumps(campaign),
        "status": "pending_approval",
        "approver_email": None,
        "approved_at": None,
        "launched_at": None,
        "detail_page_url": detail_page_url,
        "outcomes": None,
    })
    return cmid


def save_decision(campaign_id: str, decided_by: str, decision: str, reason: str = "") -> str:
    did = new_id("dec")
    bigquery_tool.insert_row(_STATE, "decisions", {
        "decision_id": did,
        "campaign_id": campaign_id,
        "decided_by": decided_by,
        "decision": decision,
        "reason": reason,
        "decided_at": _now(),
    })
    return did


# ---------------------------------------------------------------------------
# Firestore: pending approvals + cycle metadata
# ---------------------------------------------------------------------------
def write_pending_approval(campaign_id: str, doc: dict) -> None:
    _firestore.collection("pending_approvals").document(campaign_id).set({
        **doc,
        "status": "pending",
        "created_at": _now(),
    })


def mark_approval_decision(campaign_id: str, decision: str, decided_by: str) -> dict:
    ref = _firestore.collection("pending_approvals").document(campaign_id)
    ref.update({
        "status": decision,
        "decided_at": _now(),
        "decided_by": decided_by,
    })
    return ref.get().to_dict()


def open_cycle(outcome: str, mode: str = "live") -> str:
    cycle_id = new_id("cyc")
    _firestore.collection("cycles").document(cycle_id).set({
        "outcome": outcome,
        "started_at": _now(),
        "mode": mode,
        "completed_at": None,
        "hypothesis_count": 0,
        "passing_cohorts": 0,
        "top_cohort_ids": [],
    })
    return cycle_id


def close_cycle(cycle_id: str, hypothesis_count: int, passing_cohorts: int, top_cohort_ids: list[str]) -> None:
    _firestore.collection("cycles").document(cycle_id).update({
        "completed_at": _now(),
        "hypothesis_count": hypothesis_count,
        "passing_cohorts": passing_cohorts,
        "top_cohort_ids": top_cohort_ids,
    })
