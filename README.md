# Cohort Discovery Agent

An autonomous agent that reads a Fivetran-loaded BigQuery warehouse, discovers statistically significant customer cohorts using Gemini 3 + classical stats, picks the right activation channel per cohort, and routes drafts to humans for one-click approval in Slack.

Built for the **Google Cloud Rapid Agent Hackathon** (Fivetran partner track).

---

## What it does

```
Fivetran ──► BigQuery (raw → marts) ──► Agent (Cloud Run + Gemini 3)
                                            │
                                            ├──► HTML detail page (GCS, 3 tabs)
                                            └──► Slack approval message
                                                       │ on approve
                                                       ▼
                                            Fivetran Activations
                                            → Braze / OneSignal / Meta / SFDC
                                              (mocked for demo)
```

Each cycle:
1. **Hypothesis generation** (Gemini 3) — 8 behavioral hypotheses about a target outcome.
2. **Cohort query** — translates each hypothesis into validated BigQuery SQL.
3. **Statistical evaluation** — two-proportion z-test, lift CI, n ≥ 200 gate. Pure Python, no LLM.
4. **Business scoring** — projected ARR + composite ranking.
5. **Channel selection** — deterministic rules pick email, in-app, push, paid ads, or sales task per cohort.
6. **Campaign drafting** (Gemini 3) — channel-specific copy (variant A/B for email, headline+CTA for in-app, etc.).
7. **Approval routing** — Slack message with Approve / Reject / View details. Detail page is a three-tab HTML doc (Marketing / Data / Compliance) hosted on Cloud Storage.
8. **Activation** — on approve, audience writes to BigQuery + mocked destination API call (real payload, fake send).

## The 9 modules

| Module | Role |
|---|---|
| [`hypothesis_generator.py`](agent/hypothesis_generator.py) | Gemini → behavioral hypotheses about an outcome |
| [`cohort_query_builder.py`](agent/cohort_query_builder.py) | Hypothesis → validated BigQuery SELECT (templates + LLM fallback) |
| [`statistical_evaluator.py`](agent/statistical_evaluator.py) | z-test, lift CI, gate decision — pure Python |
| [`business_scorer.py`](agent/business_scorer.py) | Projected ARR + composite ranking |
| [`channel_selector.py`](agent/channel_selector.py) | Deterministic rules → email / in-app / push / ads / sales task |
| [`campaign_drafter.py`](agent/campaign_drafter.py) | Gemini → channel-specific campaign JSON |
| [`approval_router.py`](agent/approval_router.py) | Slack message with Approve / Reject buttons |
| [`activation_executor.py`](agent/activation_executor.py) | On approve → audience table + mocked destination API |
| [`state_manager.py`](agent/state_manager.py) | BigQuery `agent_state.*` + Firestore for short-lived state |

## Why Vertex AI Python SDK over Agent Builder

This agent has 9 custom modules with statistical evaluation, multi-channel reasoning, and procedural orchestration. Agent Builder's low-code UI optimizes for conversational/RAG patterns; for a structured discovery pipeline the SDK gives full control over Gemini's safety settings, function calling, and structured output.

## Setup

### Phase 0 (one-time)

Open [Cloud Shell](https://console.cloud.google.com/cloudshell) and:

```bash
git clone <this-repo>
cd rapid-agent
bash scripts/setup.sh
```

This enables 7 GCP APIs, creates the `cohort-agent` service account with 7 IAM roles, downloads a JSON key, creates 4 Secret Manager placeholders, and creates the `cohort-detail-pages` Cloud Storage bucket. It is idempotent.

Then download `~/service-account.json` from Cloud Shell to your project root, and set:

```bash
export GOOGLE_APPLICATION_CREDENTIALS="$(pwd)/service-account.json"   # bash/zsh
# or
$env:GOOGLE_APPLICATION_CREDENTIALS = "$pwd\service-account.json"      # PowerShell
```

Populate the real secret values:

```bash
echo -n 'xoxb-…'  | gcloud secrets versions add slack-bot-token       --data-file=-
echo -n '…'        | gcloud secrets versions add slack-signing-secret  --data-file=-
echo -n '…'        | gcloud secrets versions add fivetran-api-key      --data-file=-
echo -n '…'        | gcloud secrets versions add fivetran-api-secret   --data-file=-
```

> The Fivetran secrets are optional. If they're absent, [`agent/tools/fivetran_tool.py`](agent/tools/fivetran_tool.py) returns a hardcoded demo snapshot so the demo still works.

### Install + seed

```bash
pip install -r requirements.txt
python scripts/seed_state.py                # ensures datasets + tables exist
python scripts/generate_synthetic_data.py   # ~5000 fake users into raw.*
python scripts/build_marts.py               # raw → marts
```

### Run the agent locally

```bash
python demo.py                              # the 3-minute demo flow
# or
python -m agent.main                        # single cycle, more verbose
```

### Deploy

**Slack approval webhook (Cloud Run):**

```bash
gcloud run deploy cohort-agent-slack \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --command "uvicorn" --args "slack_app.app:app,--host,0.0.0.0,--port,8080"
```

Set your Slack app's "Interactivity & Shortcuts" request URL to `https://<cloud-run-url>/slack/events`.

**Landing page (canonical Hosted Project URL):**

```bash
gcloud builds submit --tag gcr.io/gc-rapid-agent/cohort-agent-landing -f landing/Dockerfile .
gcloud run deploy cohort-agent-landing \
  --image gcr.io/gc-rapid-agent/cohort-agent-landing \
  --region us-central1 \
  --allow-unauthenticated
```

The resulting URL is what goes in the Devpost "Hosted Project URL" field.

## Tests

```bash
pytest tests/                                # ~10 tests, no GCP required
```

Only the two trust-critical modules are unit-tested:

- [`tests/test_evaluator.py`](tests/test_evaluator.py) — the stats gate
- [`tests/test_channel_selector.py`](tests/test_channel_selector.py) — the channel rules

End-to-end correctness is checked by running `demo.py` against synthetic data with known seeded patterns.

## Safety

- Every Gemini call goes through [`agent/tools/gemini_client.py`](agent/tools/gemini_client.py) with `BLOCK_LOW_AND_ABOVE` on hate, dangerous, harassment, sexually explicit. No module instantiates `GenerativeModel` directly.
- All secrets in Google Secret Manager via [`agent/tools/secrets.py`](agent/tools/secrets.py). Never in env vars, never in config files, never in `.env`.
- LLM-generated SQL goes through [`agent/tools/bigquery_tool.py:validate_select_only`](agent/tools/bigquery_tool.py) — SELECT-only, `marts.*` allowlist, ≤ 1 GB scan, must include outcome column. Template fallback if validation fails.
- Three-layer architecture: deterministic (stats, channel rules) → LLM with verification (drafting, with safety filters) → human-only (approval).
- 10% control holdout enforced in every approved campaign by [`agent/activation_executor.py:_split_holdout`](agent/activation_executor.py).

## Mocked vs real

| Real | Mocked |
|---|---|
| BigQuery, Vertex AI, Gemini 3 | Braze / OneSignal / Meta / Salesforce API calls (real payloads in `logs/*.jsonl`) |
| Statistical evaluation, business scoring, channel selection | Fivetran Activations sync (audience table is real; the sync wire call is logged) |
| Slack approval webhook | Live email/push delivery |
| Cloud Storage hosting for detail pages | Outcome measurement (14-day window — out of scope for hackathon) |
| Fivetran MCP read calls (real if creds present) | |

## License

MIT — see [LICENSE](LICENSE).
