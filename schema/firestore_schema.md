# Firestore schema

Firestore holds short-lived agent state — pending approvals, cycle snapshots, ephemeral context. Long-lived state goes to BigQuery `agent_state.*`.

## Collections

### `cycles/{cycle_id}`
A single discovery run. Created at the top of `agent/main.run_cycle()`.

| Field | Type | Notes |
|---|---|---|
| outcome | string | e.g. `free_to_paid_14d` |
| started_at | timestamp | |
| completed_at | timestamp | nullable until run ends |
| hypothesis_count | int | |
| passing_cohorts | int | |
| top_cohort_ids | array<string> | references `agent_state.cohorts.cohort_id` |
| mode | string | `live` or `demo` |

### `pending_approvals/{campaign_id}`
Slack-driven approval records. Slack webhook reads/writes this.

| Field | Type | Notes |
|---|---|---|
| cohort_id | string | |
| channel | string | e.g. `email`, `sales_task` |
| detail_page_url | string | public GCS URL |
| status | string | `pending`, `approved`, `rejected` |
| slack_channel | string | |
| slack_ts | string | message timestamp for thread replies |
| decided_at | timestamp | nullable |
| decided_by | string | Slack user id, nullable |

### `recent_hypotheses_seen/{outcome}/items/{hypothesis_id}`
30-day rolling window of behavioral patterns the agent already tested. Used by the hypothesis generator to avoid repetition.

| Field | Type | Notes |
|---|---|---|
| pattern | string | |
| generated_at | timestamp | TTL: 30 days |
| result_summary | string | e.g. `passed`, `too_small`, `low_lift` |
