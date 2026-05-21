# Phase 0 setup — PowerShell variant for local Windows users who installed gcloud CLI.
# Most users should prefer scripts/setup.sh in Cloud Shell (pre-authenticated, no install required).
# This file exists so you can run it locally if you've already authenticated `gcloud auth login`.

$ErrorActionPreference = "Stop"

$ProjectId = "gc-rapid-agent"
$Region = "us-central1"
$SaName = "cohort-agent"
$SaEmail = "$SaName@$ProjectId.iam.gserviceaccount.com"
$Bucket = "cohort-detail-pages"

Write-Host "==> Configuring gcloud to use $ProjectId"
gcloud config set project $ProjectId

Write-Host "==> 0.2  Enabling APIs"
gcloud services enable `
    aiplatform.googleapis.com `
    bigquery.googleapis.com `
    run.googleapis.com `
    firestore.googleapis.com `
    secretmanager.googleapis.com `
    storage.googleapis.com `
    cloudbuild.googleapis.com

Write-Host "==> 0.3  Creating service account $SaName"
$existing = gcloud iam service-accounts describe $SaEmail 2>$null
if (-not $existing) {
    gcloud iam service-accounts create $SaName `
        --display-name="Cohort Discovery Agent" `
        --project=$ProjectId
} else {
    Write-Host "    Service account already exists, skipping."
}

Write-Host "==> 0.3  Granting 7 IAM roles"
$roles = @(
    "roles/bigquery.dataEditor",
    "roles/bigquery.jobUser",
    "roles/aiplatform.user",
    "roles/datastore.user",
    "roles/secretmanager.secretAccessor",
    "roles/storage.objectAdmin",
    "roles/run.invoker"
)
foreach ($role in $roles) {
    gcloud projects add-iam-policy-binding $ProjectId `
        --member="serviceAccount:$SaEmail" `
        --role=$role `
        --condition=None `
        --quiet | Out-Null
    Write-Host "    granted $role"
}

Write-Host "==> 0.3  Creating service-account.json key in project root"
gcloud iam service-accounts keys create ".\service-account.json" `
    --iam-account=$SaEmail
Write-Host "    Key written. Make sure .gitignore covers it (it should already)."

Write-Host "==> 0.4  Creating placeholder secrets"
foreach ($secret in @("slack-bot-token", "slack-signing-secret", "fivetran-api-key", "fivetran-api-secret")) {
    $exists = gcloud secrets describe $secret 2>$null
    if (-not $exists) {
        "PLACEHOLDER_REPLACE_ME" | gcloud secrets create $secret --data-file=- --quiet
        Write-Host "    created $secret"
    } else {
        Write-Host "    $secret already exists, skipping."
    }
}

Write-Host ""
Write-Host "==> 0.4  Set real values via (example):"
Write-Host "    'xoxb-YOUR-BOT-TOKEN' | gcloud secrets versions add slack-bot-token --data-file=-"

Write-Host ""
Write-Host "==> 0.6  Creating Cloud Storage bucket"
$bucketExists = gsutil ls -b "gs://$Bucket" 2>$null
if (-not $bucketExists) {
    gsutil mb -l $Region "gs://$Bucket"
    gsutil iam ch allUsers:objectViewer "gs://$Bucket"
    Write-Host "    Bucket gs://$Bucket created and made publicly readable."
} else {
    Write-Host "    Bucket gs://$Bucket already exists."
}

Write-Host ""
Write-Host "==> Firestore Native-mode database (idempotent)"
try {
    gcloud firestore databases create --location=$Region --type=firestore-native --quiet
} catch {
    Write-Host "    Firestore database already exists — that's fine."
}

Write-Host ""
Write-Host "==================================================================="
Write-Host "  Phase 0 setup complete."
Write-Host "==================================================================="
Write-Host ""
Write-Host "Next: set `$env:GOOGLE_APPLICATION_CREDENTIALS = `"`$pwd\service-account.json`""
Write-Host "Then: pip install -r requirements.txt"
