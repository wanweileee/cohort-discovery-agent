# Autonomous Cohort Discovery Agent — Build Specification

> This document is a complete build specification intended to be fed into **Claude Code**.
> It describes a 3-day MVP build of an autonomous cohort discovery agent for the Google Cloud Rapid Agent Hackathon (Fivetran partner track).

---

## 1. Project Context

You are building a multi-step agentic system that:
1. Reads customer data from a BigQuery warehouse (data is moved there by Fivetran)
2. Autonomously discovers high-value customer cohorts using LLM reasoning + statistics
3. Selects the best channel and drafts personalized campaigns for each cohort across multiple channels (not just email)
4. Surfaces them to a human-in-the-loop UI (Slack for decisions + static HTML detail pages for audit) for approval
5. Executes approved campaigns via Fivetran Activations to the right destination tool

This is being built for a hackathon. **Optimize for a 3-minute demo, not production hardening.**

### Stack
- **Agent runtime:** Google Cloud Agent Builder (Vertex AI Agent Builder) with **Gemini 3** as the reasoning model
- **Data warehouse:** Google BigQuery (free tier sufficient)
- **Data movement:** Fivetran (use a trial account + sandbox connector)
- **Partner MCP:** Fivetran MCP server for connector awareness/management
- **Human UI:** Slack (for approvals) + static HTML detail pages hosted on Cloud Storage (for audit, three-tab view for marketing/data/compliance audiences). **No Notion** — replaced because Notion API rate limits, sync delays, and generic styling were limiting the demo.
- **State store:** Firestore (lightweight, native to GCP)
- **Backend hosting:** Cloud Run (for any custom services)
- **Language:** Python 3.11 (most ergonomic for this stack)

### Success criteria for the MVP
- Live demo where the agent discovers 2-3 cohorts from synthetic data in real time
- Agent selects an appropriate channel per cohort (not just email)
- Slack message with approve/reject buttons that actually trigger downstream actions
- HTML detail page generated per cohort, with three audience-specific tabs
- Mocked but realistic destination-tool API calls shown in the demo (Braze, OneSignal, Salesforce, Meta Ads)
- All code in a public GitHub repo with an MIT license
- Vertex AI safety settings configured on all Gemini calls
- A single canonical "hosted project URL" judges can visit

---

## 1.5. Phase 0 — Google Cloud Foundation (Pre-Build Setup)

This section addresses the hackathon's stated infrastructure expectations. Complete all of Phase 0 *before* starting Day 1 of the build sequence. Most steps are quick (~2 hours total) but several are blocking — you cannot proceed without them.

### Choosing the build path: Vertex AI Python SDK (not Agent Builder)

The hackathon offers two paths: the **low-code Agent Builder** (managed orchestration UI) or the **Vertex AI Python SDK** (custom code via `google-cloud-aiplatform`). This project explicitly uses the **Python SDK path**. Reasoning:

- The agent has 9 custom modules with complex orchestration logic — Agent Builder's low-code UI isn't designed for this kind of pipeline
- The agent needs to call BigQuery, Slack, Fivetran, generate HTML, and orchestrate statistical evaluation — all easier in pure Python
- Agent Builder is optimized for chatbot/RAG/conversational use cases; this is a discovery and orchestration system
- Direct SDK access means full control over Gemini's safety settings, function calling, and structured output

The Python SDK is `google-cloud-aiplatform` (in requirements). Gemini 3 is invoked through `vertexai.generative_models.GenerativeModel`.

**Mention in the submission writeup:** "We chose the Vertex AI Python SDK path over Agent Builder because cohort discovery is fundamentally a structured-orchestration pipeline rather than a conversational interface — the SDK gives us the procedural control needed for statistical evaluation, multi-channel reasoning, and complex tool composition."

### Phase 0 setup tasks

> **Current status of this project:**
> ✅ GCP project created: `gc-rapid-agent` (project number `198844667360`)
> ✅ Billing linked
> ❌ APIs not yet enabled
> ❌ Service account not created
> ❌ Secrets not stored
> ❌ Python tool files not written
>
> Tasks below are the remaining work. Tasks 0.1 (credits), 0.2 (project creation), and the billing step of 0.3 are already done.

#### 0.1: Google Cloud credits — STATUS CHECK

If you haven't already submitted the **$100 hackathon credits form**, do so now. Approval takes 1-5 business days. The trial credits ($300 from `cloud.google.com/free`) are an acceptable fallback if you've already activated them on this project.

If unsure, check `Billing → Credits` in the GCP console.

#### 0.2: Enable required APIs (5 minutes) — REMAINING WORK

The project exists but the APIs needed by the agent are not enabled. Run this from **Cloud Shell** (click the `>_` icon in the GCP console top-right toolbar) — Cloud Shell is pre-authenticated, no local setup needed:

```bash
gcloud config set project gc-rapid-agent

gcloud services enable \
  aiplatform.googleapis.com \
  bigquery.googleapis.com \
  run.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  storage.googleapis.com \
  cloudbuild.googleapis.com
```

**Verify it worked:**
```bash
gcloud services list --enabled --filter="aiplatform OR bigquery OR run OR firestore OR secretmanager OR storage OR cloudbuild" --format="value(NAME)"
```

You should see 7 lines, one per API.

**Alternative (console route, ~10 min):** Navigate to **APIs & Services → Library** in the GCP console. Search for and enable each of these 7 APIs one at a time: Vertex AI API, BigQuery API, Cloud Run Admin API, Cloud Firestore API, Secret Manager API, Cloud Storage API, Cloud Build API.

#### 0.3: Create service account & download key (5 minutes) — REMAINING WORK

The agent runs as a service account (not your personal Google identity) for security and portability. Run from **Cloud Shell**:

```bash
# Create service account
gcloud iam service-accounts create cohort-agent \
  --display-name="Cohort Discovery Agent" \
  --project=gc-rapid-agent

# Grant 7 required IAM roles
for role in \
  roles/bigquery.dataEditor \
  roles/bigquery.jobUser \
  roles/aiplatform.user \
  roles/datastore.user \
  roles/secretmanager.secretAccessor \
  roles/storage.objectAdmin \
  roles/run.invoker
do
  gcloud projects add-iam-policy-binding gc-rapid-agent \
    --member="serviceAccount:cohort-agent@gc-rapid-agent.iam.gserviceaccount.com" \
    --role=$role
done

# Create JSON key file (this is your authentication credential)
gcloud iam service-accounts keys create ~/service-account.json \
  --iam-account=cohort-agent@gc-rapid-agent.iam.gserviceaccount.com
```

**Download the key file to your local machine:**

In Cloud Shell, click the three-dot menu in the top-right of the Cloud Shell panel → **Download** → enter `service-account.json` → file saves to your local downloads folder.

**On your local machine:**

1. Move the downloaded `service-account.json` into your project directory (the folder where the agent code will live).
2. Add to `.gitignore` **before** doing anything else:

```bash
echo "service-account.json" >> .gitignore
echo "*.key" >> .gitignore
echo "*.pem" >> .gitignore
echo ".env" >> .gitignore
```

3. Set the environment variable so Google's Python client libraries find it:

```bash
# macOS / Linux
export GOOGLE_APPLICATION_CREDENTIALS="$(pwd)/service-account.json"

# Windows (PowerShell)
$env:GOOGLE_APPLICATION_CREDENTIALS = "$pwd\service-account.json"
```

Add this to your shell profile (`.bashrc`, `.zshrc`, or PowerShell profile) so it persists across sessions.

**⚠️ Critical:** Never commit `service-account.json` to GitHub. The hackathon submission requires a public repo — if you commit a key, anyone can use it. The `.gitignore` step above is non-negotiable.

**Alternative (console route, ~10 min):** Navigate to **IAM & Admin → Service Accounts → + Create Service Account**. Name it `cohort-agent`. In the "Grant access" step, add the 7 roles listed above (BigQuery Data Editor, BigQuery Job User, Vertex AI User, Cloud Datastore User, Secret Manager Secret Accessor, Storage Object Admin, Cloud Run Invoker). After creation, click the three-dot menu next to your service account → **Manage keys → Add Key → Create new key → JSON**. The JSON file downloads automatically.

#### 0.4: Secret Manager setup (Day 0, 30 min) — **NOT OPTIONAL**

The build spec previously referenced secrets in `config.yaml` without explaining setup. Here is the proper flow:

**Create secrets:**
```bash
# Slack
echo -n "xoxb-YOUR-BOT-TOKEN" | gcloud secrets create slack-bot-token --data-file=-
echo -n "YOUR-SIGNING-SECRET" | gcloud secrets create slack-signing-secret --data-file=-

# Fivetran
echo -n "YOUR-API-KEY" | gcloud secrets create fivetran-api-key --data-file=-
echo -n "YOUR-API-SECRET" | gcloud secrets create fivetran-api-secret --data-file=-
```

**Access in Python (`agent/tools/secrets.py`):**
```python
"""Centralized secret retrieval via Secret Manager.

All API keys, tokens, and signing secrets are stored in Google Secret Manager,
never in environment variables or config files. This module is the single
place where secrets cross the boundary into application code.
"""
from google.cloud import secretmanager
from functools import lru_cache

_client = secretmanager.SecretManagerServiceClient()
PROJECT_ID = "gc-rapid-agent"

@lru_cache(maxsize=32)
def get_secret(secret_id: str, version: str = "latest") -> str:
    """Fetch a secret from Secret Manager. Cached within process lifetime."""
    name = f"projects/{PROJECT_ID}/secrets/{secret_id}/versions/{version}"
    response = _client.access_secret_version(request={"name": name})
    return response.payload.data.decode("UTF-8")
```

**Why this matters for the hackathon:** Judges who skim your code look for hardcoded secrets and `.env` files committed to the repo. Using Secret Manager signals production-grade thinking. It's a 30-minute upgrade that disproportionately improves how the project reads.

**What stays in `.env` / `config.yaml`:** Only non-sensitive references (project ID, bucket names, channel names) and *names of secrets* (e.g., `bot_token_secret: "slack-bot-token"`). Never the actual secret values.

#### 0.5: Vertex AI safety settings — **REQUIRED**

Every Gemini call must specify safety settings. This was missing from the original spec. Add to `agent/tools/gemini_client.py`:

```python
"""Gemini 3 client with safety settings, configured once for the whole agent.

Why centralized: safety configuration is policy, not a per-call decision.
Every reasoning step in the agent uses the same safety filters.
"""
from vertexai.generative_models import (
    GenerativeModel,
    HarmCategory,
    HarmBlockThreshold,
    GenerationConfig,
)
import vertexai

vertexai.init(project="gc-rapid-agent", location="us-central1")

# Safety: marketing content for B2B SaaS doesn't need to generate
# hate, dangerous content, harassment, or sexual content. Block everything
# above LOW for marketing-content safety. This is conservative; loosen
# only with a documented reason.
SAFETY_SETTINGS = {
    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
}

def get_model(temperature: float = 0.7, model_name: str = "gemini-3"):
    """Return a Gemini model with our standard safety + generation config."""
    return GenerativeModel(
        model_name=model_name,
        safety_settings=SAFETY_SETTINGS,
        generation_config=GenerationConfig(
            temperature=temperature,
            top_p=0.95,
            max_output_tokens=2048,
        ),
    )
```

**All other agent modules use `get_model()` instead of instantiating `GenerativeModel` directly.** This ensures safety is enforced everywhere by construction, not by remembering.

Note on safety blocks: if a call's response is blocked by safety filters, Gemini returns an empty response with a `finish_reason`. The hypothesis generator and campaign drafter must handle this gracefully — log the block, skip that hypothesis/draft, continue the cycle. Don't let safety blocks crash the run.

#### 0.6: Hosted project URL — designate the canonical entry point

The hackathon submission asks for a "Hosted Project URL." Currently the project has several public surfaces:

- Slack webhook (internal)
- HTML detail pages on Cloud Storage (per cohort)
- Slack app interface (gated)

None of these is a clean "front door" for a judge to visit. Solution: deploy a simple landing page on Cloud Run that serves as the canonical entry point.

**File: `landing/app.py`** — a minimal FastAPI service that:

```python
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from pathlib import Path

app = FastAPI()

@app.get("/", response_class=HTMLResponse)
def landing():
    """Single landing page for judges. Explains the project, embeds the demo
    video, links to the GitHub repo, and offers a 'run a sample cohort
    discovery' button that triggers a pre-canned demo cycle."""
    return Path("landing/index.html").read_text()

@app.post("/demo/trigger")
def trigger_demo():
    """Triggers a canned cohort-discovery cycle on the sample dataset.
    Returns a JSON response with the resulting cohort detail page URL."""
    from agent.main import run_cycle
    results = run_cycle(outcome="free_to_paid_14d", mode="demo")
    return {"cohort_url": results[0]["detail_page_url"]}

@app.get("/health")
def health():
    return {"status": "ok"}
```

**File: `landing/index.html`** — a clean one-page intro with:
- Project name and one-line value proposition
- Embedded demo video (YouTube iframe)
- Architecture diagram (image)
- "Run a sample discovery cycle" button (calls `/demo/trigger`)
- Links: GitHub repo, Devpost submission, full team

Deploy via:
```bash
gcloud run deploy cohort-agent-landing \
  --source ./landing \
  --region us-central1 \
  --allow-unauthenticated
```

The resulting URL (e.g., `https://cohort-agent-landing-xyz-uc.a.run.app`) is what goes in the Devpost "Hosted Project URL" field.

#### 0.7: Agent Starter Pack (optional accelerator)

Google's [Agent Starter Pack](https://github.com/GoogleCloudPlatform/agent-starter-pack) provides scaffolding for common agent patterns. **Worth a 20-minute review on Day 0** — if any of its templates match your needs (especially around Cloud Run deployment, evaluation harnesses, or terraform setup), use them.

For this project, the starter pack is most useful for:
- Cloud Run deployment manifests
- IAM and Terraform setup (saves time vs. clicking through Console)
- Logging/observability patterns

Don't adopt it wholesale — it imposes opinions that may not match this spec. But borrow useful bits.

### Phase 0 completion checklist

**Already done:**
- [x] GCP project created: `gc-rapid-agent` (number `198844667360`)
- [x] Billing enabled

**Remaining work, in order:**
- [ ] **Task 0.2:** Enable all 7 APIs (5 min in Cloud Shell)
- [ ] **Task 0.3:** Create `cohort-agent` service account with 7 IAM roles (5 min in Cloud Shell)
- [ ] **Task 0.3:** Download `service-account.json` to local project directory
- [ ] **Task 0.3:** Add `service-account.json` to `.gitignore` BEFORE first git commit
- [ ] **Task 0.3:** Set `GOOGLE_APPLICATION_CREDENTIALS` env var in shell profile
- [ ] **Task 0.4:** Populate Secret Manager with `slack-bot-token`, `slack-signing-secret`, `fivetran-api-key`, `fivetran-api-secret`
- [ ] **Task 0.4:** Write `agent/tools/secrets.py` (template provided above) and test it can fetch one secret
- [ ] **Task 0.5:** Write `agent/tools/gemini_client.py` (template provided above)
- [ ] **Task 0.6:** Scaffold `landing/` directory (just folders + empty files; content comes Day 3)
- [ ] **External:** Fivetran trial account active with at least one connector in "synced" state
- [ ] **External:** GitHub repo created public with MIT license file at root, license visible in About section
- [ ] **External:** Cloud Storage bucket created for HTML detail pages: `gsutil mb gs://cohort-detail-pages`

If any of these are blocking, resolve before Day 1 — don't try to do them in parallel with the build.

**Quick verification commands (run after completing tasks):**

```bash
# Verify APIs enabled (should show 7 lines)
gcloud services list --enabled \
  --filter="aiplatform OR bigquery OR run OR firestore OR secretmanager OR storage OR cloudbuild" \
  --format="value(NAME)" | wc -l

# Verify service account exists
gcloud iam service-accounts describe \
  cohort-agent@gc-rapid-agent.iam.gserviceaccount.com

# Verify all 4 secrets stored
gcloud secrets list --filter="name~slack OR name~fivetran" --format="value(name)" | wc -l

# Verify the service account JSON works (should print "PASS")
python3 -c "
from google.cloud import bigquery
try:
    client = bigquery.Client(project='gc-rapid-agent')
    print('PASS')
except Exception as e:
    print(f'FAIL: {e}')
"
```

### How Phase 0 maps to the hackathon's stated phases

For your submission writeup, here's the cross-reference between Phase 0 and the hackathon's required infrastructure phases:

| Hackathon Phase | What this project does |
|----------------|------------------------|
| **Phase 1: Core Frameworks** | Vertex AI Python SDK with Gemini 3 (chosen over low-code Agent Builder for orchestration complexity) |
| **Phase 2: Action Mechanisms & Data** | Direct BigQuery SQL queries (vs. Vertex Data Stores) — chosen because cohort discovery needs structured aggregation, not semantic search. Tool use via Python function calls. |
| **Phase 3: Partner Integration** | Fivetran (load-bearing): ingestion + MCP + Activations |
| **Phase 4: Reasoning, State & Hosting** | Cloud Run for agent runtime + landing page. Firestore for short-term state. BigQuery `agent_state.*` for long-term state. Secret Manager for all credentials. |
| **Phase 5: Deployment & Safety** | Cloud Run for deployment. Vertex AI safety settings on every Gemini call. Three-layer safety architecture (deterministic / LLM-with-verification / human-only) for application logic. |

---

## 2. Architecture

```
                                ┌─────────────────────┐
                                │  Fivetran (real)    │
                                │  + Fivetran MCP     │
                                └──────────┬──────────┘
                                           │ syncs
                                           ▼
┌─────────────────┐              ┌─────────────────────┐
│ Source: Stripe  │ ── Fivetran──▶  BigQuery warehouse │
│ Source: HubSpot │              │  - raw_stripe.*     │
│ (or synthetic)  │              │  - raw_hubspot.*    │
└─────────────────┘              │  - marts.user_360   │
                                 │  - marts.events     │
                                 │  - marts.outcomes   │
                                 └──────────┬──────────┘
                                            │ queried by agent
                                            ▼
                            ┌────────────────────────────┐
                            │  Cohort Discovery Agent    │
                            │  (Cloud Run + Gemini 3)    │
                            │                            │
                            │  Modules:                  │
                            │   - hypothesis_generator   │
                            │   - cohort_query_builder   │
                            │   - statistical_evaluator  │
                            │   - business_scorer        │
                            │   - channel_selector ← NEW │
                            │   - campaign_drafter       │
                            │   - approval_router        │
                            │   - activation_executor    │
                            └────────┬────────┬──────────┘
                                     │        │
                       ┌─────────────▼──┐  ┌──▼─────────────┐
                       │ Static HTML    │  │  Slack         │
                       │ detail pages   │  │  (approvals)   │
                       │ (Cloud Storage)│  │                │
                       │ 3 tabs:        │  └────────────────┘
                       │  - Marketing   │       │ on approve
                       │  - Data        │       ▼
                       │  - Compliance  │  ┌─────────────────────────┐
                       └────────────────┘  │ Fivetran Activations    │
                                           │ → multi-channel routing │
                                           │   • Email (Braze)       │
                                           │   • In-app messages     │
                                           │   • Push notifications  │
                                           │   • Paid ad audiences   │
                                           │   • Sales tasks (SFDC)  │
                                           │   (mocked for demo)     │
                                           └─────────────────────────┘
```

---

## 2.5. Campaign Channels — Multi-Channel Activation

The agent is not an email-only system. Modern lifecycle marketing runs across many channels, and the right channel depends on the cohort. The agent's job is to pick the right channel *and* draft for it.

### Supported channels (by tier)

**Tier 1 — Fully agent-executable (configure end-to-end after approval):**

| Channel | Destination tool (via Fivetran Activations) | Best for |
|---------|---------------------------------------------|----------|
| **Email** | Braze, Customer.io, Iterable, Mailchimp | Re-engagement, nurture, announcements |
| **In-app message** | Braze, Pendo, Appcues, Userflow | Active users, contextual prompts, feature discovery |
| **Push notification** | Braze, OneSignal, Firebase | Mobile-first users, time-sensitive nudges |
| **SMS** | Braze, Twilio, Attentive | High-urgency moments (trial ending, payment issue) |
| **Paid ad audience** | Meta Ads, Google Ads, LinkedIn Ads custom audiences | Retargeting cohort with tailored creative |
| **Suppression list** | Same as ad audiences, inverted | Stop ads to converted users, suppress emails for active sales prospects |
| **Webhook event** | Zapier, n8n, Segment, internal endpoints | Trigger downstream automations |

**Tier 2 — Agent prepares, human executes:**

| Channel | What the agent does | What humans do |
|---------|---------------------|----------------|
| **Sales task** | Creates Salesforce/HubSpot task with full account context, suggested talking points, recommended outreach script | CSM/AE makes the actual call or email |
| **LinkedIn outreach draft** | Drafts personalized DM for ABM cohorts | BDR sends manually (LinkedIn API restrictions) |
| **Sales call prep brief** | Generates one-page brief for upcoming calls with cohort-relevant context | AE reads before the call |
| **Internal community post** | Drafts announcement for public Slack/Discord communities | Community manager posts |

**Tier 3 — Content & configuration changes:**

| Channel | What the agent does |
|---------|---------------------|
| **Personalized landing page** | Push cohort to Mutiny/Intellimize/similar for dynamic page variants |
| **In-product config** | Extend trial, unlock feature for cohort, change default dashboard |
| **Webinar invite list** | Build invite audience from cohort, sync to email tool |
| **Content recommendations** | Surface specific docs/blog posts to cohort in-app |

### Actions that aren't "campaigns" at all

Some valuable agent actions don't fit the campaign frame:

- **Audience-only push** — create the segment in Braze/Mixpanel without sending a message. A human can use it later. Useful when the agent finds something interesting but the action is unclear.
- **Internal alert** — "this cohort is unusually large; something is probably broken" — alert engineering, not marketing.
- **Campaign pause** — agent realizes an active campaign is hitting the wrong cohort and pauses it.
- **CSM ownership rebalance** — high-value cohort identified → suggest workload redistribution.
- **Trigger refund/credit** — for high-value churning users, agent proposes (with approval) a service credit.

### Channel selection logic

The agent picks a channel using these factors, in order:

1. **Cohort recency in product** — if users haven't opened the app in 14+ days, in-app won't work; use email/push/ads instead.
2. **Email engagement health** — if users haven't opened email in 30+ days, email is the wrong channel; try push or ads.
3. **Cohort value tier** — high-value enterprise cohorts get sales tasks; mass-market cohorts get scalable channels.
4. **Cohort size** — small cohorts (<50) get human-mediated channels; large cohorts (200+) get automated channels.
5. **Connected tools** — only suggest channels the customer has integrated; never propose LinkedIn ads if LinkedIn isn't connected.
6. **Frequency caps** — never use a channel that's already hit its cap for this user in the past 7 days.
7. **Time-of-week patterns** — for cohorts with strong day-of-week behavior, the agent factors in optimal channel for that timing.

### What to build for the MVP demo

**Build for real:**
- Email drafting (subject + body + CTA + A/B variants)
- In-app message drafting (headline + body + CTA + targeting rule)
- Push notification drafting (title + body + deep-link)
- Channel selection logic (the agent picks among the three based on cohort signals)

**Build as "demo-visible mock":**
- Paid ad audience push to Meta Ads (write the audience JSON, show the simulated API call)
- Sales task creation in Salesforce (write the task payload, show the simulated API call)

**Mention as roadmap (do not build):**
- SMS, webhooks, microsites, pricing experiments, in-product config changes
- These appear in the README and slide deck as "what's next" but aren't in the MVP

This gives the demo a multi-channel story without requiring 6 separate live integrations.

---

## 3. Build Sequence (3 days)

### Day 1 — Data Foundation

**Goal: warehouse populated with realistic synthetic data.**

#### Task 1.1: GCP setup
- Create a Google Cloud project (`gc-rapid-agent`)
- Enable APIs: BigQuery, Vertex AI, Cloud Run, Firestore, Secret Manager
- Create service account with: BigQuery Data Editor, Vertex AI User, Firestore User
- Save service account JSON key for local development

#### Task 1.2: BigQuery schema
Create three datasets:
- `raw` — landing zone for source data (Fivetran would write here)
- `marts` — modeled/transformed tables that the agent queries
- `agent_state` — agent's persistent state (campaigns, decisions, learning)

Create tables (full DDL is in `schema/bigquery_ddl.sql` — see Section 5):
- `raw.stripe_customers`, `raw.stripe_invoices`, `raw.stripe_subscriptions`
- `raw.hubspot_contacts`, `raw.hubspot_emails`
- `raw.events` (product analytics)
- `marts.user_360` (the wide table the agent queries most)
- `marts.event_timeline`
- `marts.user_outcomes`
- `agent_state.hypotheses`, `agent_state.cohorts`, `agent_state.campaigns`, `agent_state.decisions`

#### Task 1.3: Synthetic data generator
Build `scripts/generate_synthetic_data.py` that creates ~5000 fake users with realistic behavior patterns. Key patterns to seed (these are what the agent should "discover"):

1. **High-export early users** — users who export 3+ items in their first session convert at 4x baseline
2. **Stalled inviters** — users who invite teammates that never accept have 7x higher conversion if the inviter is re-engaged
3. **Brand-asset importers** — users who import brand assets in first 24h convert at 5x baseline
4. **Limit hitters** — users who hit a soft limit have 3x conversion within 7 days
5. **Random noise** — 60% of users should be unremarkable, to make the signal-finding non-trivial

Use `faker` for names/emails. Use NumPy for distributions. Write directly to BigQuery via `google-cloud-bigquery` Python client.

#### Task 1.4: Fivetran setup (optional but ideal for the demo)
- Sign up for Fivetran free trial
- Connect Stripe Sandbox → BigQuery `raw` dataset (this gives you 1 real connector to show)
- Note: synthetic data goes into `raw` directly; Fivetran-managed Stripe data goes into a separate schema
- Confirm at least one connector is in "synced" state for the demo

#### Task 1.5: dbt-equivalent transformations
For MVP speed, skip real dbt. Write `scripts/build_marts.py` that runs SQL to populate `marts.*` tables from `raw.*`. Make it idempotent. This simulates what dbt would do.

#### Day 1 deliverable
A BigQuery instance with:
- ~5000 synthetic users in `marts.user_360`
- ~80,000 events in `marts.event_timeline`
- Outcome labels for users older than 14 days
- Documented seeded patterns the agent should be able to find

---

### Day 2 — The Agent

**Goal: working agent that discovers cohorts and drafts campaigns.**

#### Task 2.1: Project structure

```
/cohort-agent
├── agent/
│   ├── __init__.py
│   ├── main.py                  # entrypoint, orchestration loop
│   ├── hypothesis_generator.py
│   ├── cohort_query_builder.py
│   ├── statistical_evaluator.py
│   ├── business_scorer.py
│   ├── channel_selector.py      # NEW: picks email/in-app/push/ads/sales-task per cohort
│   ├── campaign_drafter.py      # now multi-channel
│   ├── approval_router.py
│   ├── activation_executor.py   # routes to channel-appropriate (mocked) destination
│   ├── state_manager.py
│   ├── prompts/
│   │   ├── hypothesis_gen.txt
│   │   ├── campaign_draft_email.txt
│   │   ├── campaign_draft_inapp.txt
│   │   ├── campaign_draft_push.txt
│   │   ├── campaign_draft_sales_task.txt
│   │   └── sql_builder.txt
│   └── tools/
│       ├── secrets.py              # NEW: centralized Secret Manager access
│       ├── gemini_client.py        # NEW: Gemini factory with safety settings
│       ├── bigquery_tool.py
│       ├── slack_tool.py
│       ├── fivetran_tool.py
│       └── activation_mocks/    # mock destination API logs
│           ├── braze_email.py
│           ├── braze_inapp.py
│           ├── onesignal_push.py
│           ├── meta_ads_audience.py
│           └── salesforce_task.py
├── detail_pages/                # NEW: replaces Notion
│   ├── generator.py             # renders Jinja templates per cohort
│   └── templates/
│       └── cohort_detail.html   # the 3-tab page (marketing/data/compliance)
├── landing/                     # NEW: canonical hosted project URL
│   ├── app.py                   # FastAPI service deployed to Cloud Run
│   ├── index.html               # one-page intro for judges
│   └── Dockerfile
├── scripts/
│   ├── generate_synthetic_data.py
│   ├── build_marts.py
│   └── seed_state.py
├── schema/
│   ├── bigquery_ddl.sql
│   └── firestore_schema.md
├── slack_app/                   # Slack approval webhook
│   └── app.py
├── tests/
│   ├── test_evaluator.py
│   └── test_channel_selector.py
├── config.yaml
├── requirements.txt
├── README.md
├── LICENSE                      # MIT
└── .env.example
```

#### Task 2.2: Hypothesis Generator
File: `agent/hypothesis_generator.py`

Input: outcome to optimize (e.g., "free_to_paid_14d"), context about the product.

Process:
1. Load product context from `config.yaml` (product name, key features, user types, plan structure)
2. Load recent history from Firestore (past hypotheses tried, their outcomes)
3. Call Gemini 3 with structured prompt to generate 8-10 hypotheses
4. Each hypothesis must include: `behavioral_pattern`, `rationale`, `priority_score` (LLM's self-estimate)
5. Persist to BigQuery `agent_state.hypotheses`
6. Return list

Prompt template (store in `agent/prompts/hypothesis_gen.txt`):

```
You are a growth analyst for {{product_description}}.

Your job: generate behavioral hypotheses that might predict {{outcome}}.

Context:
- Available signals in our data: {{schema_summary}}
- Recent hypotheses tested and results:
{{recent_history}}

Generate exactly 8 hypotheses. For each, provide:
1. behavioral_pattern: specific, testable behavior pattern (max 1 sentence)
2. rationale: why this might predict the outcome (max 2 sentences)
3. signals_used: list of data fields needed to test this
4. priority_score: 1-10 (your confidence this is worth testing)

Avoid hypotheses tested in the last 30 days. Favor diverse, non-obvious patterns over generic ones.

Return as JSON array.
```

#### Task 2.3: Cohort Query Builder
File: `agent/cohort_query_builder.py`

Input: a hypothesis with signals_used list.

Process:
1. Load BigQuery schema metadata (table/column info)
2. Call Gemini with hypothesis + schema → get SQL query
3. Validate query:
   - Must be SELECT-only (regex check)
   - Must reference only `marts.*` tables (allowlist)
   - Must include `outcome` column (we need labels)
   - Estimate bytes scanned via `dryRun` → reject if > 1 GB
4. Execute against BigQuery
5. Return dataframe with cohort users + their outcome labels

Include a small library of validated templates as fallback in case LLM-generated SQL fails validation.

#### Task 2.4: Statistical Evaluator
File: `agent/statistical_evaluator.py`

Input: cohort dataframe with `outcome` column + baseline outcome rate.

Process (pure Python, no LLM):
```python
def evaluate_cohort(cohort_df, baseline_rate):
    n = len(cohort_df)
    if n < 200:
        return {"passes": False, "reason": "too_small", "n": n}

    cohort_rate = cohort_df["outcome"].mean()
    lift = cohort_rate / baseline_rate if baseline_rate > 0 else 0

    # Two-proportion z-test
    from statsmodels.stats.proportion import proportions_ztest
    z, p_value = proportions_ztest(
        count=[cohort_df["outcome"].sum(), int(baseline_rate * n * 10)],
        nobs=[n, n * 10]
    )

    # CI for lift via normal approximation
    se = np.sqrt(cohort_rate * (1 - cohort_rate) / n)
    ci_low = (cohort_rate - 1.96 * se) / baseline_rate
    ci_high = (cohort_rate + 1.96 * se) / baseline_rate

    passes = (
        n >= 200
        and lift >= 1.5
        and p_value < 0.01
        and ci_low > 1.0
    )

    return {
        "passes": passes,
        "n": n,
        "cohort_rate": cohort_rate,
        "baseline_rate": baseline_rate,
        "lift": lift,
        "lift_ci_95": [ci_low, ci_high],
        "p_value": p_value
    }
```

#### Task 2.5: Business Scorer
File: `agent/business_scorer.py`

Simple deterministic formula:
```python
projected_incremental_conversions = (
    cohort_size * (cohort_rate - baseline_rate) * 0.3  # 0.3 = intervention effect assumption
)
projected_arr = projected_incremental_conversions * avg_revenue_per_conversion * 12

# Composite score
composite = (
    lift * np.log(cohort_size) * confidence_factor
)
```

#### Task 2.6a: Channel Selector
File: `agent/channel_selector.py`

Input: scored cohort + customer's integrated tools list.

Process:
1. Compute cohort signals: average days since last app open, average days since last email engagement, cohort size, average user value tier (free/pro/business/enterprise).
2. Load connected channels from `config.yaml` (`available_channels` list).
3. Apply selection rules in order (see Section 2.5):
   - If recency in product < 7 days → prefer in-app
   - If email engagement weak → avoid email; try push or ads
   - If high-value enterprise cohort with size < 50 → propose sales task
   - If cohort size > 1000 and broad → consider paid ads
   - If standard cohort → default to email
4. Return one primary channel + 1-2 fallback channels with rationale.

Output:
```json
{
  "primary_channel": "email",
  "fallback_channels": ["in_app_message", "push_notification"],
  "rationale": "Cohort has 7-15 days of product inactivity, email engagement is healthy (last open <14d for 78% of cohort), and size (412) is too large for sales tasks. Email is highest-leverage; in-app message recommended as follow-up for users who re-engage."
}
```

#### Task 2.6b: Campaign Drafter (multi-channel)
File: `agent/campaign_drafter.py`

Input: scored cohort + selected channel + business context.

Process:
1. Load brand voice guidelines from `config.yaml`
2. Load channel-specific copy guidelines (e.g., push notifications need to be under 100 chars, in-app messages have headline + body)
3. Call Gemini with cohort, hypothesis, brand voice, channel constraints → get campaign proposal
4. Output structured JSON varies by channel:

For **email**:
```json
{
  "channel": "email",
  "send_time": "Tuesday 10am user-local",
  "variants": [
    { "id": "a", "subject": "...", "body": "...", "cta": "...", "cta_url": "..." },
    { "id": "b", "subject": "...", "body": "...", "cta": "...", "cta_url": "..." }
  ],
  "ab_split": "50/50",
  "control_holdout_pct": 10
}
```

For **in-app message**:
```json
{
  "channel": "in_app_message",
  "trigger": "on_login OR on_dashboard_view",
  "dismiss_after_seen": true,
  "variants": [
    { "id": "a", "headline": "...", "body": "...", "cta_text": "...", "cta_action": "..." }
  ],
  "targeting_rule": "user_id IN cohort_audience AND not_seen_within_days = 7",
  "control_holdout_pct": 10
}
```

For **push notification**:
```json
{
  "channel": "push_notification",
  "send_time": "Tuesday 10am user-local",
  "variants": [
    { "id": "a", "title": "...", "body": "...", "deep_link": "..." }
  ],
  "control_holdout_pct": 10
}
```

For **paid ad audience (mocked execution)**:
```json
{
  "channel": "paid_ad_audience",
  "destinations": ["meta_ads", "linkedin_ads"],
  "audience_name": "multi_export_free_users_2025_q4",
  "creative_brief": "Headline angle: 'You exported X videos — let's finish what you started.' CTA: 'Try Pro free for 14 days.'",
  "exclusion_audiences": ["already_paid_users", "active_email_recipients"]
}
```

For **sales task (mocked execution)**:
```json
{
  "channel": "sales_task",
  "destination": "salesforce",
  "task_template": {
    "subject": "Re-engage [Account Name] — multi-exporter pattern",
    "due_date_offset_days": 2,
    "assignee_role": "csm",
    "talking_points": ["...", "...", "..."],
    "suggested_outreach": "Hi [first_name], saw you exported [X] videos last month and then went quiet — anything we can help unblock?"
  }
}
```

#### Task 2.7: Approval Router
File: `agent/approval_router.py`

Classify cohorts into tiers (auto/single/dual/council). For MVP, just single-approver tier. Generate Slack message via the slack_tool — the message format adapts to the channel (show subject + body for email; show headline + CTA for in-app; show task summary for sales task).

#### Task 2.8: Activation Executor (multi-channel, mostly mocked)
File: `agent/activation_executor.py`

On approval, behavior depends on channel:

**Email path (mocked):**
1. Write cohort user list to `agent_state.activations.campaign_{id}` table
2. Simulate Fivetran Activations call: write to a log file with audience sync payload
3. Simulate Braze campaign creation: write to a log file with campaign JSON

**In-app message path (mocked):**
1. Write cohort + targeting rule to log file
2. Simulate API call to Braze in-app messaging service

**Push notification path (mocked):**
1. Write cohort + notification payload to log file
2. Simulate API call to push provider (OneSignal/Firebase)

**Paid ad audience path (mocked):**
1. Write audience definition to log file
2. Simulate Fivetran Activation sync to Meta Ads custom audience API

**Sales task path (mocked):**
1. Write task payload to log file
2. Simulate Salesforce REST API call to create Task record

In all paths, return success → Slack notification with channel-specific confirmation language.
4. Return success → Slack notification

#### Task 2.9: Main orchestration loop
File: `agent/main.py`

```python
def run_cycle(outcome="free_to_paid_14d"):
    # 1. Generate hypotheses
    hypotheses = hypothesis_generator.generate(outcome)

    # 2. For each, build cohort and evaluate
    candidates = []
    for h in hypotheses:
        sql = cohort_query_builder.build(h)
        cohort_df = bigquery_tool.execute(sql)
        stats = statistical_evaluator.evaluate(cohort_df, baseline)
        if stats["passes"]:
            score = business_scorer.score(stats, cohort_df)
            candidates.append({
                "hypothesis": h,
                "stats": stats,
                "score": score,
                "users": cohort_df
            })

    # 3. Rank, take top 5
    candidates.sort(key=lambda c: c["score"], reverse=True)
    top = candidates[:5]

    # 4. Select channel + draft campaign for each cohort
    for c in top:
        c["channel_choice"] = channel_selector.select(c)
        c["campaign"] = campaign_drafter.draft(c, channel=c["channel_choice"]["primary_channel"])

    # 5. Route for approval (Slack message format adapts to channel)
    for c in top:
        approval_router.route(c)

    return top
```

#### Day 2 deliverable
Running locally, the agent should:
- Generate hypotheses (visible in terminal logs)
- Find 2-3 statistically significant cohorts
- Print the campaign drafts
- (Slack/Notion not yet wired — that's Day 3)

---

### Day 3 — Human-in-Loop + Demo Polish

**Goal: end-to-end demo flow working.**

#### Task 3.1: Static HTML detail pages (replaces Notion)
File: `detail_pages/generator.py` + `detail_pages/templates/cohort_detail.html`

- Use Jinja2 templating (already in requirements)
- For each proposed cohort, generate one HTML file with three tabs:
  - **Marketing tab** (default) — hero TL;DR, decision buttons, 4 numbers, hypothesis, safety bar, campaign drafts
  - **Data team tab** — statistical evaluation table, cycle health, full SQL, sample users, all 8 hypotheses tested
  - **Compliance tab** — privacy checks, safety validation, decision timeline, approval routing, export buttons
- The HTML template is already designed and ready (see `/mnt/user-data/outputs/cohort_detail_tabbed.html` for the reference design)
- Upload each generated page to a Cloud Storage bucket; return the public URL
- The page must adapt to the campaign's channel — show email subject/body when channel=email, in-app headline when channel=in_app_message, sales task summary when channel=sales_task

Why HTML, not Notion: faster generation, no API rate limits, better styling control, more polished demo, easier audit-trail export to PDF.

#### Task 3.2: Slack integration
File: `slack_app/app.py`

- Build a Bolt-for-Python app
- Single channel: `#cohort-discoveries`
- Bot posts a structured message per cohort with Approve/Reject buttons
- Webhook endpoint handles button clicks → updates Firestore + triggers Activation Executor
- Host on Cloud Run (or ngrok for local demo)

Slack message format (adapts to channel):

```
[block: header] 🎯 New cohort discovered: {{name}}
[block: section]
*Size:* {{n}} users    *Lift:* {{lift}}x baseline
*Projected ARR:* ${{projected_arr}}
*Confidence:* {{p_value}} (CI: [{{ci_low}}, {{ci_high}}])
*Recommended channel:* {{channel}} ({{channel_rationale_short}})

> {{hypothesis_rationale}}

[block: actions]
[button: ✅ Approve & Launch] [button: 📄 View full details] [button: ❌ Reject]
```

The "View full details" button links to the static HTML detail page on Cloud Storage. The "Approve & Launch" button triggers a channel-appropriate Slack response after the activation executor completes:

- **Email approved:** "✅ Audience synced to Braze via Fivetran Activations. Campaign scheduled for Tue 10am."
- **In-app approved:** "✅ In-app message configured. Will display on next login for targeted users."
- **Push approved:** "✅ Push notification scheduled via OneSignal. Sending Tue 10am."
- **Paid ad audience approved:** "✅ Custom audience synced to Meta Ads + LinkedIn Ads. Creative brief sent to design."
- **Sales task approved:** "✅ Salesforce tasks created for 12 CSMs. Due in 2 days."

#### Task 3.3: Fivetran MCP integration (optional but high-value)
File: `agent/tools/fivetran_tool.py`

- Connect to Fivetran's MCP server (per their docs)
- Two functions for demo:
  - `list_connectors()` — shows the connected sources at start of demo
  - `get_sync_status(connector_id)` — shows when each was last synced
- This proves the Fivetran integration is real, not pretend

#### Task 3.4: Demo orchestration
Create a single command `python demo.py` that:
1. Prints architecture diagram banner
2. Calls Fivetran MCP → shows connected sources
3. Triggers `agent.main.run_cycle()`
4. Streams logs as agent works (one log line per module entry)
5. Posts results to Slack + Notion
6. Waits for human approval click
7. Logs the "Fivetran Activations call" and "Braze campaign created" events

Make the logging beautiful — colored terminal output, progress indicators.

#### Task 3.5: README + LICENSE
- `README.md` with: project description, architecture diagram, setup steps, demo command, partner integration explanation
- `LICENSE` — MIT
- Make sure GitHub repo's "About" section is visible

#### Task 3.6: Practice the demo
- Run the demo end-to-end at least 5 times
- Record a backup video in case live demo fails
- Time each segment

#### Day 3 deliverable
- End-to-end working demo (local or cloud)
- GitHub repo: public, MIT-licensed, well-documented
- Backup demo video recorded
- 3-min pitch rehearsed

---

## 4. Configuration Files

### `config.yaml`
```yaml
gcp:
  project_id: gc-rapid-agent
  region: us-central1
  bigquery_dataset_raw: raw
  bigquery_dataset_marts: marts
  bigquery_dataset_state: agent_state

model:
  name: gemini-3
  temperature_hypothesis: 0.8
  temperature_sql: 0.1
  temperature_campaign: 0.7

product:
  name: "VideoForge"
  description: "AI-powered video editing platform for marketing teams"
  plans:
    - { name: free, monthly_price: 0 }
    - { name: pro, monthly_price: 29 }
    - { name: business, monthly_price: 99 }
    - { name: enterprise, monthly_price: 499 }
  brand_voice: "friendly but professional, action-oriented, never pushy"

evaluation:
  min_cohort_size: 200
  min_lift: 1.5
  max_p_value: 0.01
  intervention_effect_assumption: 0.3

slack:
  channel: "#cohort-discoveries"
  bot_token_secret: "slack-bot-token"

# Detail pages (replaces Notion)
detail_pages:
  bucket: "cohort-detail-pages"
  base_url: "https://storage.googleapis.com/cohort-detail-pages"

# Multi-channel activation config
channels:
  available_channels:
    - email
    - in_app_message
    - push_notification
    - paid_ad_audience  # mocked
    - sales_task        # mocked
  destinations:
    email: braze
    in_app_message: braze
    push_notification: onesignal
    paid_ad_audience: [meta_ads, linkedin_ads]
    sales_task: salesforce

  # Channel selection rules
  selection_rules:
    high_value_small_cohort_threshold: 50  # below this, route to sales_task if enterprise
    in_app_recency_max_days: 7             # if user inactive >7d, avoid in_app
    email_engagement_min_30d_open_pct: 0.30 # if cohort email engagement weaker, avoid email
    paid_ads_min_cohort_size: 500          # only use paid ads for cohorts ≥500
    frequency_cap_days: 7                  # no user touched within last N days

fivetran:
  api_key_secret: "fivetran-api-key"
  api_secret_secret: "fivetran-api-secret"
  group_id: "REPLACE_WITH_YOUR_FIVETRAN_GROUP_ID"
```

### `.env.example`
```
GCP_PROJECT_ID=gc-rapid-agent
GOOGLE_APPLICATION_CREDENTIALS=./service-account.json
SLACK_BOT_TOKEN=xoxb-...
SLACK_SIGNING_SECRET=...
FIVETRAN_API_KEY=...
FIVETRAN_API_SECRET=...
DETAIL_PAGES_BUCKET=cohort-detail-pages
```

### `requirements.txt`
```
google-cloud-bigquery==3.27.0
google-cloud-aiplatform==1.71.0
google-cloud-firestore==2.19.0
google-cloud-secret-manager==2.21.0
google-cloud-storage==2.18.0   # for hosting HTML detail pages
slack-bolt==1.21.0
fivetran-api-client==1.0.0  # community
jinja2==3.1.4               # HTML template rendering
pandas==2.2.0
numpy==1.26.0
statsmodels==0.14.0
faker==30.0.0
pyyaml==6.0
python-dotenv==1.0.0
fastapi==0.115.0
uvicorn==0.32.0
rich==13.8.0  # for pretty terminal output
```

---

## 5. BigQuery DDL

See full DDL in `schema/bigquery_ddl.sql`. Key tables:

```sql
-- The main table the agent queries
CREATE TABLE marts.user_360 (
  user_id STRING NOT NULL,
  email STRING,
  signup_date DATE,
  plan_tier STRING,
  first_paid_date DATE,
  current_mrr NUMERIC,
  lifetime_revenue NUMERIC,

  -- Activity windows
  events_last_7d INT64,
  events_last_30d INT64,
  active_days_last_30d INT64,

  -- Feature usage
  feature_exports_30d INT64,
  feature_exports_first_session INT64,
  feature_invites_30d INT64,
  invites_accepted_30d INT64,
  brand_assets_imported_first_24h INT64,
  soft_limits_hit_30d INT64,

  -- Engagement
  email_opens_30d INT64,
  email_clicks_30d INT64,

  -- Outcome labels (for users with >14 days history)
  upgraded_within_14d BOOL,

  _updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE marts.event_timeline (
  user_id STRING NOT NULL,
  event_timestamp TIMESTAMP NOT NULL,
  event_name STRING,
  event_properties JSON,
  session_id STRING
) PARTITION BY DATE(event_timestamp);

CREATE TABLE agent_state.hypotheses (
  hypothesis_id STRING NOT NULL,
  outcome STRING,
  behavioral_pattern STRING,
  rationale STRING,
  signals_used ARRAY<STRING>,
  priority_score FLOAT64,
  generated_at TIMESTAMP,
  status STRING  -- pending, tested, archived
);

CREATE TABLE agent_state.cohorts (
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
  discovered_at TIMESTAMP
);

CREATE TABLE agent_state.campaigns (
  campaign_id STRING NOT NULL,
  cohort_id STRING,
  channel STRING,
  variants JSON,
  status STRING,  -- draft, pending_approval, approved, rejected, launched
  approver_email STRING,
  approved_at TIMESTAMP,
  launched_at TIMESTAMP,
  outcomes JSON  -- measured after 14d
);

CREATE TABLE agent_state.decisions (
  decision_id STRING NOT NULL,
  campaign_id STRING,
  decided_by STRING,
  decision STRING,  -- approve, reject, modify
  reason STRING,
  decided_at TIMESTAMP
);
```

---

## 6. Critical Things Not to Skip

1. **MIT LICENSE file in the repo root.** The hackathon explicitly requires this.
2. **Hidden seeded patterns.** Make sure synthetic data actually contains the patterns; otherwise the agent finds nothing and the demo dies.
3. **Holdout group enforcement.** In every approved campaign, set aside 10% as control. Mention this in the demo.
4. **Public GitHub repo.** Submission requires it. Set repo to public on Day 1 and confirm the "About" section shows the license.
5. **Backup demo video.** Live demos fail. Record a clean 3-minute walkthrough on Day 3 evening as backup.
6. **Demo flow rehearsed.** Time each segment. Total must be ≤ 3 minutes.

---

## 7. Things to Mock vs. Build Real

| Component | Real | Mocked | Why |
|-----------|------|--------|-----|
| Fivetran ingest | ✅ Stripe Sandbox connector | — | Shows the partner integration is real |
| BigQuery | ✅ | — | Cheap, easy, GCP-native |
| Gemini 3 | ✅ | — | The whole point |
| Hypothesis generation | ✅ | — | Core agent capability |
| Statistical evaluation | ✅ | — | Trust-critical, must be real |
| Channel selection | ✅ | — | Differentiator: agent picks the right channel |
| Email drafting | ✅ | — | Demo gold |
| In-app message drafting | ✅ | — | Shows multi-channel capability |
| Push notification drafting | ✅ | — | Shows multi-channel capability |
| Paid ad audience drafting | ✅ (draft only) | ✅ (execution) | Show the audience JSON, mock the Meta API call |
| Sales task drafting | ✅ (draft only) | ✅ (execution) | Show the SFDC task payload, mock the API call |
| SMS / webhooks / microsites / pricing experiments | — | — | Not built; in roadmap only |
| Slack approval | ✅ | — | Demo-critical interactivity |
| HTML detail pages (3-tab) | ✅ | — | Audit trail demo — marketing/data/compliance |
| Fivetran MCP read calls | ✅ | — | Shows MCP usage |
| Fivetran Activations execution | — | ✅ | Avoid the complexity of real Activation setup |
| Braze / OneSignal / Meta / SFDC API calls | — | ✅ | Log the realistic payload, don't actually send |
| Outcome measurement (14-day) | — | ✅ | Time-bound; show structure only |

---

## 8. Demo Script (3 minutes)

**00:00 – 00:25 — The Pain**
- One slide / terminal: "Marketing ops at SaaS companies ship 2-4 personalization campaigns per quarter. Their data has 30+ untapped cohorts. The gap is human cognitive throughput."

**00:25 – 00:40 — Architecture Setup**
- Show terminal: agent connects to Fivetran MCP → lists 3 connected sources
- "Stripe synced 4 minutes ago, HubSpot synced 12 minutes ago" → proves Fivetran is live

**00:40 – 01:30 — Discovery in Real Time**
- Run `python demo.py`
- Terminal streams:
  - "Generating hypotheses... 8 generated"
  - "Testing hypothesis 1: high-export early users... 412 users found, lift 5.9x, p=0.0001 ✓"
  - "Testing hypothesis 2: dormant collaborators... 87 users, lift 2.1x, n too small ✗"
  - "Testing hypothesis 3: stalled inviters... 247 users, lift 4.2x, p=0.003 ✓"
  - "Top cohort: 'High-export early users' — selecting channel..."

**01:30 – 02:00 — Channel Selection (the differentiator)**
- Terminal shows channel selection logic:
  - "Email engagement: 78% opened in last 14d → email viable ✓"
  - "Product activity: avg 11d since last session → in-app not optimal ✗"
  - "Cohort size: 412 → too large for sales tasks ✗"
  - "Selected: email (primary), in-app (fallback for re-engaged users)"
- Note out loud: "The agent picks the right channel per cohort — not every cohort gets email."

**02:00 – 02:35 — Human Approval (with multi-channel visibility)**
- Slack message appears (live, on screen)
- Click "View full details" → HTML detail page opens, scroll briefly across the three tabs (Marketing → Data → Compliance)
- Back to Slack, click "Approve & Launch"
- Slack confirms: "✅ Audience synced to Braze via Fivetran Activations. Campaign live to 412 users via email; 41 held back as control."
- (Optional flourish if time: show second cohort getting a "sales task" approval instead — same flow, different channel)

**02:35 – 02:50 — The Impact**
- Stat callouts: "8 hypotheses tested, 3 cohorts found, 1 campaign launched — total time: 47 seconds"
- "At human pace: 4 campaigns per quarter. At agent pace: 30+. Across email, in-app, push, ads, and sales tasks."

**02:50 – 03:00 — Close**
- "Same architecture as Canva's 260M-user personalization system. Difference: the agent does the discovery and channel selection. Humans approve the launch."

---

## 9. Risk Register

| Risk | Mitigation |
|------|------------|
| Gemini-generated SQL has bugs | Use template library + LLM as fallback; validate every query |
| Gemini safety filter blocks campaign copy | Catch `finish_reason="SAFETY"`, log, skip the variant, continue cycle |
| Cloud credits delay (1-5 day approval) | Submit form Day 0; have free-trial fallback ready |
| Secret Manager API not enabled | Part of Phase 0; verify with `gcloud services list` |
| Service account permissions insufficient | All 7 roles listed in Phase 0 task 0.3; test BigQuery + Vertex AI calls Day 1 |
| Landing page URL not ready by submission | Build landing scaffold on Day 0; fill content Day 3 |
| Synthetic data doesn't trigger discovery | Seed strong patterns; test agent finds them before demo |
| Slack webhook fails live | Have ngrok URL pre-tested; have backup recording |
| BigQuery quota hit | Stay on free tier; monitor scans |
| HTML page generation slow | Pre-generate templates; only fill cohort-specific blocks |
| Channel selection logic feels arbitrary | Document each rule clearly; have at least one demo cohort where channel choice is non-obvious |
| Demo runs too long | Hard-cap each module; pre-compute Day 2 results if needed |
| Fivetran trial expires before submission | Set up Day 1; mock if needed |
| Hardcoded secrets accidentally committed | `.gitignore` includes `service-account.json` and `*.key`; pre-commit hook scans for tokens |

---

## 10. Instructions for Claude Code

When you receive this spec, execute in this order:

1. Read this entire file once. Don't skim.
2. Confirm understanding by listing the 9 agent modules and what each does (hypothesis_generator, cohort_query_builder, statistical_evaluator, business_scorer, **channel_selector**, campaign_drafter, approval_router, activation_executor, state_manager).
3. **Confirm Phase 0 (Section 1.5) is complete** before any code is written — GCP project, service account, Secret Manager, Vertex AI safety setup, landing page scaffold. If any Phase 0 item is missing, surface it before starting Day 1.
4. Create the directory structure from Section 3 Task 2.1.
5. Write `schema/bigquery_ddl.sql` from Section 5.
6. Write `agent/tools/secrets.py` and `agent/tools/gemini_client.py` (templates in Phase 0 Section 1.5).
7. Write `scripts/generate_synthetic_data.py` next — without data, nothing else can be tested.
8. Build the modules in dependency order: state_manager → bigquery_tool → statistical_evaluator → hypothesis_generator → cohort_query_builder → business_scorer → **channel_selector** → campaign_drafter → approval_router → activation_executor → main. Every module that calls Gemini must use `gemini_client.get_model()` — never instantiate `GenerativeModel` directly.
9. Build `slack_app/app.py` and `detail_pages/generator.py` next (Day 3 work). The HTML template already exists — see the reference design at `/mnt/user-data/outputs/cohort_detail_tabbed.html`. Use it as the basis for the Jinja template; just replace static content with template variables.
10. Build `landing/app.py` and `landing/index.html` last — this is the canonical hosted project URL for Devpost submission.
11. Write tests only for `statistical_evaluator.py` and `channel_selector.py` (the two most logic-critical modules).
12. Write the README last, once you know what actually works.
13. At every checkpoint, run end-to-end with synthetic data and verify: (a) the agent discovers the seeded patterns, (b) it picks sensible channels for each cohort, (c) no Gemini calls bypass the safety configuration, (d) no secrets are read from environment variables — only from Secret Manager.

**Quality bar:** code should be readable by a judge in 5 minutes. Comment the *why*, not the *what*. Each module file should have a docstring header explaining its role in the architecture.

**What NOT to do:**
- Don't add features not in this spec
- Don't refactor working code for elegance
- Don't write a custom UI — use Slack + the existing HTML template
- Don't try to integrate Notion — it was deliberately removed in favor of static HTML
- Don't actually send real emails / push notifications / ads — all activations are logged mocks
- Don't store secrets in `.env` files, config files, or environment variables — only via Secret Manager
- Don't bypass `gemini_client.get_model()` — every Gemini call goes through it for safety settings
- Don't try for production-grade error handling — print + log is fine, but handle Gemini safety blocks gracefully
- Don't add user auth / multi-tenant logic — single tenant
- Don't optimize Gemini token usage — burn tokens for the demo
- Don't use Agent Builder's low-code UI — this is a pure SDK build

When in doubt, ask the human before building speculatively.
