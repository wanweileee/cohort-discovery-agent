-- BigQuery DDL for the Cohort Discovery Agent.
-- Run via: bq query --use_legacy_sql=false < schema/bigquery_ddl.sql
-- or from Python via scripts/build_marts.py (which first ensures datasets exist).

-- ============================================================
-- Datasets
-- ============================================================
CREATE SCHEMA IF NOT EXISTS `gc-rapid-agent.raw`
  OPTIONS (location = "us-central1", description = "Fivetran landing zone for source systems.");

CREATE SCHEMA IF NOT EXISTS `gc-rapid-agent.marts`
  OPTIONS (location = "us-central1", description = "Modeled tables the agent queries.");

CREATE SCHEMA IF NOT EXISTS `gc-rapid-agent.agent_state`
  OPTIONS (location = "us-central1", description = "Agent's persistent state: hypotheses, cohorts, campaigns, decisions.");

-- ============================================================
-- RAW (Fivetran landing zone — synthetic data writes here too)
-- ============================================================
CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.stripe_customers` (
  customer_id STRING NOT NULL,
  email STRING,
  created_at TIMESTAMP,
  metadata JSON
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.stripe_subscriptions` (
  subscription_id STRING NOT NULL,
  customer_id STRING,
  plan STRING,
  status STRING,
  current_period_start TIMESTAMP,
  current_period_end TIMESTAMP,
  created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.stripe_invoices` (
  invoice_id STRING NOT NULL,
  customer_id STRING,
  amount_paid NUMERIC,
  status STRING,
  created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.hubspot_contacts` (
  contact_id STRING NOT NULL,
  email STRING,
  first_name STRING,
  last_name STRING,
  company STRING,
  created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.hubspot_emails` (
  message_id STRING NOT NULL,
  contact_id STRING,
  sent_at TIMESTAMP,
  opened_at TIMESTAMP,
  clicked_at TIMESTAMP,
  campaign STRING
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.raw.events` (
  user_id STRING NOT NULL,
  event_timestamp TIMESTAMP NOT NULL,
  event_name STRING,
  event_properties JSON,
  session_id STRING
) PARTITION BY DATE(event_timestamp);

-- ============================================================
-- MARTS (what the agent reads)
-- ============================================================
CREATE TABLE IF NOT EXISTS `gc-rapid-agent.marts.user_360` (
  user_id STRING NOT NULL,
  email STRING,
  signup_date DATE,
  plan_tier STRING,
  first_paid_date DATE,
  current_mrr NUMERIC,
  lifetime_revenue NUMERIC,

  events_last_7d INT64,
  events_last_30d INT64,
  active_days_last_30d INT64,
  days_since_last_active INT64,

  feature_exports_30d INT64,
  feature_exports_first_session INT64,
  feature_invites_30d INT64,
  invites_accepted_30d INT64,
  brand_assets_imported_first_24h INT64,
  soft_limits_hit_30d INT64,

  email_opens_30d INT64,
  email_clicks_30d INT64,
  email_opens_pct_30d FLOAT64,
  days_since_last_email_open INT64,

  user_value_tier STRING,  -- free / pro / business / enterprise

  -- Outcome label (truthy only for users with ≥14 days of history)
  upgraded_within_14d BOOL,

  _updated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.marts.event_timeline` (
  user_id STRING NOT NULL,
  event_timestamp TIMESTAMP NOT NULL,
  event_name STRING,
  event_properties JSON,
  session_id STRING
) PARTITION BY DATE(event_timestamp);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.marts.user_outcomes` (
  user_id STRING NOT NULL,
  outcome_name STRING NOT NULL,
  outcome_value BOOL,
  outcome_at TIMESTAMP,
  measured_at TIMESTAMP
);

-- ============================================================
-- AGENT_STATE (the agent's memory)
-- ============================================================
CREATE TABLE IF NOT EXISTS `gc-rapid-agent.agent_state.hypotheses` (
  hypothesis_id STRING NOT NULL,
  outcome STRING,
  behavioral_pattern STRING,
  rationale STRING,
  signals_used ARRAY<STRING>,
  priority_score FLOAT64,
  generated_at TIMESTAMP,
  status STRING  -- pending, tested, archived
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.agent_state.cohorts` (
  cohort_id STRING NOT NULL,
  hypothesis_id STRING,
  n INT64,
  cohort_rate FLOAT64,
  baseline_rate FLOAT64,
  lift FLOAT64,
  lift_ci_low FLOAT64,
  lift_ci_high FLOAT64,
  p_value FLOAT64,
  projected_arr NUMERIC,
  composite_score FLOAT64,
  passes_thresholds BOOL,
  discovered_at TIMESTAMP,
  cohort_sql STRING
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.agent_state.campaigns` (
  campaign_id STRING NOT NULL,
  cohort_id STRING,
  channel STRING,
  variants JSON,
  status STRING,  -- draft, pending_approval, approved, rejected, launched
  approver_email STRING,
  approved_at TIMESTAMP,
  launched_at TIMESTAMP,
  detail_page_url STRING,
  outcomes JSON
);

CREATE TABLE IF NOT EXISTS `gc-rapid-agent.agent_state.decisions` (
  decision_id STRING NOT NULL,
  campaign_id STRING,
  decided_by STRING,
  decision STRING,  -- approve, reject, modify
  reason STRING,
  decided_at TIMESTAMP
);

-- Activation audience tables are created on-demand by activation_executor:
-- `gc-rapid-agent.agent_state.activations_{campaign_id}` with user_id + cohort metadata.
