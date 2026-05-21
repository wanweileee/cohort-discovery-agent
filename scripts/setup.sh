#!/usr/bin/env bash
# Phase 0 setup script — run from Google Cloud Shell.
#
# Pre-requisites:
#   - GCP project gc-rapid-agent exists and has billing enabled (already done).
#   - You are logged in as the project owner.
#
# What this does:
#   0.2  Enable 7 required APIs
#   0.3  Create cohort-agent service account + 7 IAM bindings + JSON key
#   0.4  Create 4 placeholder secrets in Secret Manager (you fill values after)
#   0.6  Create Cloud Storage bucket for HTML detail pages
#
# After this finishes:
#   - Click three-dot menu in Cloud Shell → Download → service-account.json
#   - Move that file into the project root locally
#   - Update each secret with its real value:
#       echo -n "xoxb-REAL-VALUE" | gcloud secrets versions add slack-bot-token --data-file=-

set -euo pipefail

PROJECT_ID="gc-rapid-agent"
REGION="us-central1"
SA_NAME="cohort-agent"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
BUCKET="cohort-detail-pages"

echo "==> Configuring gcloud to use ${PROJECT_ID}"
gcloud config set project "${PROJECT_ID}"

echo "==> 0.2  Enabling APIs"
gcloud services enable \
  aiplatform.googleapis.com \
  bigquery.googleapis.com \
  run.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  storage.googleapis.com \
  cloudbuild.googleapis.com

echo "==> Verifying APIs enabled"
ENABLED_COUNT=$(gcloud services list --enabled \
  --filter="aiplatform OR bigquery OR run OR firestore OR secretmanager OR storage OR cloudbuild" \
  --format="value(NAME)" | wc -l)
echo "    ${ENABLED_COUNT} of 7 APIs enabled"

echo "==> 0.3  Creating service account ${SA_NAME}"
if ! gcloud iam service-accounts describe "${SA_EMAIL}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="Cohort Discovery Agent" \
    --project="${PROJECT_ID}"
else
  echo "    Service account already exists, skipping."
fi

echo "==> 0.3  Granting 7 IAM roles"
for role in \
  roles/bigquery.dataEditor \
  roles/bigquery.jobUser \
  roles/aiplatform.user \
  roles/datastore.user \
  roles/secretmanager.secretAccessor \
  roles/storage.objectAdmin \
  roles/run.invoker
do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="${role}" \
    --condition=None \
    --quiet >/dev/null
  echo "    granted ${role}"
done

echo "==> 0.3  Creating service-account.json key"
gcloud iam service-accounts keys create ~/service-account.json \
  --iam-account="${SA_EMAIL}"
echo "    Key written to ~/service-account.json"
echo "    Download via Cloud Shell three-dot menu → Download → service-account.json"

echo "==> 0.4  Creating placeholder secrets (you will set values next)"
for secret in slack-bot-token slack-signing-secret fivetran-api-key fivetran-api-secret; do
  if ! gcloud secrets describe "${secret}" >/dev/null 2>&1; then
    echo -n "PLACEHOLDER_REPLACE_ME" | gcloud secrets create "${secret}" --data-file=- --quiet
    echo "    created ${secret}"
  else
    echo "    ${secret} already exists, skipping create"
  fi
done

echo ""
echo "==> 0.4  Set real secret values now — example:"
echo "    echo -n 'xoxb-YOUR-BOT-TOKEN'    | gcloud secrets versions add slack-bot-token --data-file=-"
echo "    echo -n 'YOUR-SIGNING-SECRET'    | gcloud secrets versions add slack-signing-secret --data-file=-"
echo "    echo -n 'YOUR-FIVETRAN-KEY'      | gcloud secrets versions add fivetran-api-key --data-file=-"
echo "    echo -n 'YOUR-FIVETRAN-SECRET'   | gcloud secrets versions add fivetran-api-secret --data-file=-"

echo ""
echo "==> 0.6  Creating Cloud Storage bucket for detail pages"
if ! gsutil ls -b "gs://${BUCKET}" >/dev/null 2>&1; then
  gsutil mb -l "${REGION}" "gs://${BUCKET}"
  gsutil iam ch allUsers:objectViewer "gs://${BUCKET}"
  echo "    Bucket gs://${BUCKET} created and made publicly readable."
else
  echo "    Bucket gs://${BUCKET} already exists, skipping."
fi

echo ""
echo "==> Firestore: initialize Native-mode database (one-time, idempotent attempt)"
gcloud firestore databases create --location="${REGION}" --type=firestore-native --quiet 2>/dev/null \
  || echo "    Firestore database already exists (or another type) — that's fine."

echo ""
echo "==================================================================="
echo "  Phase 0 setup complete."
echo "==================================================================="
echo ""
echo "Next steps (local machine):"
echo "  1. Download service-account.json from Cloud Shell to project root."
echo "  2. Add to your shell profile:"
echo "       export GOOGLE_APPLICATION_CREDENTIALS=\"\$(pwd)/service-account.json\""
echo "  3. Add real values to the 4 secrets via the commands above."
echo "  4. Run: pip install -r requirements.txt"
echo "  5. Run: python scripts/generate_synthetic_data.py"
echo "  6. Run: python scripts/build_marts.py"
