"""Build marts.* tables from raw.* — simulates what dbt would do.

Idempotent: every statement uses CREATE OR REPLACE TABLE.

Tables built:
  - marts.user_360         (the wide table the agent queries most)
  - marts.event_timeline   (passthrough from raw.events)
  - marts.user_outcomes    (long-format outcome labels)
"""
from __future__ import annotations

from google.cloud import bigquery

from agent.tools.config_loader import load_config

CFG = load_config()
PROJECT = CFG["gcp"]["project_id"]
RAW = CFG["gcp"]["bigquery_dataset_raw"]
MARTS = CFG["gcp"]["bigquery_dataset_marts"]


def build():
    client = bigquery.Client(project=PROJECT)

    sql_event_timeline = f"""
    CREATE OR REPLACE TABLE `{PROJECT}.{MARTS}.event_timeline`
    PARTITION BY DATE(event_timestamp) AS
    SELECT
      user_id,
      event_timestamp,
      event_name,
      event_properties,
      session_id
    FROM `{PROJECT}.{RAW}.events`
    """

    sql_user_360 = f"""
    CREATE OR REPLACE TABLE `{PROJECT}.{MARTS}.user_360` AS
    WITH e AS (
      SELECT
        user_id,
        event_name,
        event_timestamp,
        session_id,
        MIN(event_timestamp) OVER (PARTITION BY user_id) AS first_event_ts,
        MIN(session_id) OVER (PARTITION BY user_id) AS first_session_id
      FROM `{PROJECT}.{RAW}.events`
    ),
    agg AS (
      SELECT
        user_id,
        COUNTIF(event_name = 'export_completed' AND DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS feature_exports_30d,
        COUNTIF(event_name = 'export_completed' AND session_id = first_session_id) AS feature_exports_first_session,
        COUNTIF(event_name = 'team_invite_sent' AND DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS feature_invites_30d,
        COUNTIF(event_name = 'team_invite_accepted' AND DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS invites_accepted_30d,
        COUNTIF(event_name = 'brand_asset_imported' AND TIMESTAMP_DIFF(event_timestamp, first_event_ts, HOUR) <= 24) AS brand_assets_imported_first_24h,
        COUNTIF(event_name = 'soft_limit_hit' AND DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS soft_limits_hit_30d,
        COUNTIF(DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)) AS events_last_7d,
        COUNTIF(DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS events_last_30d,
        COUNT(DISTINCT DATE(event_timestamp)) AS active_days_total,
        COUNT(DISTINCT IF(DATE(event_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY), DATE(event_timestamp), NULL)) AS active_days_last_30d,
        DATE_DIFF(CURRENT_DATE(), MAX(DATE(event_timestamp)), DAY) AS days_since_last_active
      FROM e
      GROUP BY user_id
    ),
    em AS (
      SELECT
        c.email,
        COUNTIF(h.opened_at IS NOT NULL AND DATE(h.sent_at) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS email_opens_30d,
        COUNTIF(h.clicked_at IS NOT NULL AND DATE(h.sent_at) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)) AS email_clicks_30d,
        SAFE_DIVIDE(
          COUNTIF(h.opened_at IS NOT NULL AND DATE(h.sent_at) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)),
          NULLIF(COUNTIF(DATE(h.sent_at) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)), 0)
        ) AS email_opens_pct_30d,
        DATE_DIFF(CURRENT_DATE(), MAX(DATE(h.opened_at)), DAY) AS days_since_last_email_open
      FROM `{PROJECT}.{RAW}.hubspot_contacts` c
      LEFT JOIN `{PROJECT}.{RAW}.hubspot_emails` h ON h.contact_id = c.contact_id
      GROUP BY c.email
    )
    SELECT
      s.user_id,
      s.email,
      DATE(s.signup_date) AS signup_date,
      s.plan_tier,
      DATE(s.first_paid_date) AS first_paid_date,
      s.current_mrr,
      CAST(s.current_mrr * 12 AS NUMERIC) AS lifetime_revenue,
      COALESCE(agg.events_last_7d, 0) AS events_last_7d,
      COALESCE(agg.events_last_30d, 0) AS events_last_30d,
      COALESCE(agg.active_days_last_30d, 0) AS active_days_last_30d,
      COALESCE(agg.days_since_last_active, 999) AS days_since_last_active,
      COALESCE(agg.feature_exports_30d, 0) AS feature_exports_30d,
      COALESCE(agg.feature_exports_first_session, 0) AS feature_exports_first_session,
      COALESCE(agg.feature_invites_30d, 0) AS feature_invites_30d,
      COALESCE(agg.invites_accepted_30d, 0) AS invites_accepted_30d,
      COALESCE(agg.brand_assets_imported_first_24h, 0) AS brand_assets_imported_first_24h,
      COALESCE(agg.soft_limits_hit_30d, 0) AS soft_limits_hit_30d,
      COALESCE(em.email_opens_30d, 0) AS email_opens_30d,
      COALESCE(em.email_clicks_30d, 0) AS email_clicks_30d,
      COALESCE(em.email_opens_pct_30d, 0.0) AS email_opens_pct_30d,
      COALESCE(em.days_since_last_email_open, 999) AS days_since_last_email_open,
      CASE
        WHEN s.plan_tier = 'enterprise' THEN 'enterprise'
        WHEN s.plan_tier = 'business' THEN 'business'
        WHEN s.plan_tier = 'pro' THEN 'pro'
        ELSE 'free'
      END AS user_value_tier,
      s.upgraded_within_14d,
      CURRENT_TIMESTAMP() AS _updated_at
    FROM `{PROJECT}.{RAW}.users_seed` s
    LEFT JOIN agg ON agg.user_id = s.user_id
    LEFT JOIN em  ON em.email   = s.email
    """

    sql_outcomes = f"""
    CREATE OR REPLACE TABLE `{PROJECT}.{MARTS}.user_outcomes` AS
    SELECT
      user_id,
      'free_to_paid_14d' AS outcome_name,
      upgraded_within_14d AS outcome_value,
      CAST(first_paid_date AS TIMESTAMP) AS outcome_at,
      CURRENT_TIMESTAMP() AS measured_at
    FROM `{PROJECT}.{MARTS}.user_360`
    """

    for label, sql in [
        ("event_timeline", sql_event_timeline),
        ("user_360", sql_user_360),
        ("user_outcomes", sql_outcomes),
    ]:
        print(f"Building marts.{label}…")
        client.query(sql).result()
    print("Marts ready.")

    # Print baseline for verification.
    base = client.query(
        f"SELECT AVG(IF(upgraded_within_14d, 1, 0)) AS baseline FROM `{PROJECT}.{MARTS}.user_360`"
    ).result().to_dataframe()
    print(f"Observed baseline upgrade rate: {base.iloc[0]['baseline']:.4f}")


if __name__ == "__main__":
    build()
