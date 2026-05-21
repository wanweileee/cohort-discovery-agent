"""On approval, route to the channel-appropriate (mocked) destination.

Every path:
  1. Writes the cohort user list to `agent_state.activations_{campaign_id}` BigQuery table
     (this is the audience the destination tool would receive).
  2. Calls the mock client for that channel — writes a realistic JSON payload
     to logs/{tool}.jsonl and returns a fake external id.
  3. Reads the campaign + cohort back from state for a clean confirmation message.
  4. Returns a confirmation dict the caller (Slack webhook or main loop) can post.

The "Fivetran Activations" framing is in the log payload, not the wire call —
in production this would be Fivetran moving the audience BQ table into Braze etc.
"""
from __future__ import annotations

import json
import logging
import random

from google.cloud import bigquery

from agent import state_manager
from agent.tools import bigquery_tool
from agent.tools.activation_mocks import (
    braze_email,
    braze_inapp,
    meta_ads_audience,
    onesignal_push,
    salesforce_task,
)
from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()
_PROJECT = _cfg["gcp"]["project_id"]
_STATE = _cfg["gcp"]["bigquery_dataset_state"]

_bq = bigquery.Client(project=_PROJECT)


def _write_audience_table(campaign_id: str, audience_df) -> str:
    """Materialize the cohort audience to a per-campaign table. Returns table id."""
    table_id = f"{_PROJECT}.{_STATE}.activations_{campaign_id.replace('-', '_')}"
    job = _bq.load_table_from_dataframe(
        audience_df,
        table_id,
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
    )
    job.result()
    return table_id


def _split_holdout(user_ids: list[str], pct: int) -> tuple[list[str], list[str]]:
    """Random holdout. Seeded for demo reproducibility."""
    rng = random.Random(42)
    shuffled = user_ids[:]
    rng.shuffle(shuffled)
    cutoff = int(len(shuffled) * pct / 100)
    return shuffled[cutoff:], shuffled[:cutoff]  # treatment, control


def execute(campaign_id: str, cohort_users_df, channel: str, campaign: dict) -> dict:
    """Run the activation for an approved campaign. Returns a confirmation dict."""
    user_ids = cohort_users_df["user_id"].astype(str).tolist()
    emails = cohort_users_df["email"].astype(str).tolist() if "email" in cohort_users_df.columns else []

    holdout_pct = int(campaign.get("control_holdout_pct", 10))
    treatment, control = _split_holdout(user_ids, holdout_pct)

    # Materialize audience so a real Fivetran Activations sync could pick it up.
    table_id = _write_audience_table(campaign_id, cohort_users_df.assign(
        in_control_holdout=[uid in set(control) for uid in user_ids],
    ))

    # Dispatch.
    if channel == "email":
        result = braze_email.send(campaign_id, treatment, campaign)
        confirmation = f"✅ Audience synced to Braze via Fivetran Activations. Campaign scheduled for {campaign.get('send_time', 'next Tue 10am')} — {len(treatment)} users; {len(control)} held out as control."
    elif channel == "in_app_message":
        result = braze_inapp.send(campaign_id, treatment, campaign)
        confirmation = f"✅ In-app message configured in Braze. Will display on next login for {len(treatment)} targeted users; {len(control)} held out."
    elif channel == "push_notification":
        result = onesignal_push.send(campaign_id, treatment, campaign)
        confirmation = f"✅ Push notification scheduled via OneSignal — sending {campaign.get('send_time', 'next Tue 10am')} to {len(treatment)} users; {len(control)} held out."
    elif channel == "paid_ad_audience":
        result = meta_ads_audience.send(campaign_id, treatment, emails, campaign)
        confirmation = f"✅ Custom audience '{campaign.get('audience_name', '')}' synced to {', '.join(campaign.get('destinations') or ['meta_ads'])}. Creative brief sent to design. Audience size: {len(treatment)}."
    elif channel == "sales_task":
        result = salesforce_task.send(campaign_id, treatment, campaign)
        confirmation = f"✅ Salesforce tasks created for {result.get('tasks_created', 0)} CSMs. Due in {campaign.get('task_template', {}).get('due_date_offset_days', 2)} days."
    else:
        result = {"ok": False, "reason": f"unsupported_channel:{channel}"}
        confirmation = f"⚠️ Channel `{channel}` not implemented — campaign saved as draft only."

    state_manager.save_decision(campaign_id, decided_by="agent_pipeline", decision="launched")

    return {
        "campaign_id": campaign_id,
        "channel": channel,
        "audience_table": table_id,
        "treatment_size": len(treatment),
        "control_size": len(control),
        "result": result,
        "confirmation": confirmation,
    }


def execute_from_campaign_id(campaign_id: str) -> dict:
    """Called by the Slack webhook on approve. Looks up everything from BigQuery state."""
    sql = f"""
    SELECT campaign_id, cohort_id, channel, variants
    FROM `{_PROJECT}.{_STATE}.campaigns`
    WHERE campaign_id = '{campaign_id}'
    LIMIT 1
    """
    df = bigquery_tool.query_to_dataframe(sql)
    if df.empty:
        return {"ok": False, "reason": "campaign_not_found", "campaign_id": campaign_id}
    row = df.iloc[0]
    campaign = json.loads(row["variants"]) if isinstance(row["variants"], str) else row["variants"]

    cohort_sql = f"""
    SELECT cohort_sql FROM `{_PROJECT}.{_STATE}.cohorts`
    WHERE cohort_id = '{row['cohort_id']}' LIMIT 1
    """
    cdf = bigquery_tool.query_to_dataframe(cohort_sql)
    if cdf.empty:
        return {"ok": False, "reason": "cohort_not_found", "campaign_id": campaign_id}

    audience_df = bigquery_tool.query_to_dataframe(cdf.iloc[0]["cohort_sql"])
    return execute(campaign_id, audience_df, channel=row["channel"], campaign=campaign)
