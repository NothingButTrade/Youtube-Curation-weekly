<#
.SYNOPSIS
    Deploys the YouTube Monitoring Personal Agent to Google Cloud Platform:
    - GCS bucket for state persistence
    - Secret Manager secrets (GEMINI_API_KEY, TELEGRAM_BOT_TOKEN)
    - Cloud Run Job (containerized Python orchestrator)
    - Cloud Scheduler (runs every hour on Asia/Seoul timezone)

.EXAMPLE
    .\deploy_gcp.ps1 -ProjectId "my-gcp-project" -Region "asia-northeast3" -GeminiApiKey "AIza..."
#>

param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = "asia-northeast3",

    [Parameter(Mandatory = $true)]
    [string]$GeminiApiKey,

    [string]$YouTubeApiKey = "",

    [string]$TelegramBotToken = "9256187868:AAEfam3Vw1OMlSihYNW91woeSS5-YWxlbA8",
    [string]$TelegramBotTokenGeopolitics = "9176916473:AAGgOT9SdnJo_x6gNTBc-AsxDG3RrdVLOKQ",
    [string]$TelegramChatId = "1931232223",
    [string]$JobName = "youtube-monitor-agent",
    [string]$SchedulerName = "youtube-monitor-hourly",
    [string]$ServiceAccountName = "youtube-monitor-sa",
    [string]$GeminiModel = "gemini-2.5-flash"
)

# Windows PowerShell 5.1 treats stderr from native commands (like gcloud) as terminating errors
# when ErrorActionPreference is "Stop". Keep "Continue" and explicitly check $LASTEXITCODE.
$ErrorActionPreference = "Continue"

function Invoke-Gcloud {
    param([string[]]$ArgsList)
    & gcloud @ArgsList
    if ($LASTEXITCODE -ne 0) {
        throw "gcloud command failed (exit code $LASTEXITCODE): gcloud $($ArgsList -join ' ')"
    }
}

$BucketName = "$ProjectId-yt-monitor-state"
$RepoName = "youtube-monitor-repo"
$ImageUri = "$Region-docker.pkg.dev/$ProjectId/$RepoName/${JobName}:latest"
$SaEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"

Write-Host "=== 1. Setting active GCP project: $ProjectId ===" -ForegroundColor Cyan
Invoke-Gcloud @("config", "set", "project", $ProjectId)

Write-Host "=== 2. Enabling required GCP APIs ===" -ForegroundColor Cyan
Invoke-Gcloud @(
    "services", "enable",
    "run.googleapis.com",
    "cloudscheduler.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "youtube.googleapis.com"
)

Write-Host "=== 3. Creating Service Account & IAM roles ===" -ForegroundColor Cyan
$saExists = & gcloud iam service-accounts list --filter="email:$SaEmail" --format="value(email)"
if (-not $saExists) {
    Invoke-Gcloud @(
        "iam", "service-accounts", "create", $ServiceAccountName,
        "--display-name=YouTube Monitor Personal Agent SA"
    )
}

foreach ($role in @("roles/storage.objectAdmin", "roles/secretmanager.secretAccessor", "roles/run.invoker")) {
    Invoke-Gcloud @(
        "projects", "add-iam-policy-binding", $ProjectId,
        "--member=serviceAccount:$SaEmail",
        "--role=$role",
        "--quiet"
    ) | Out-Null
}

Write-Host "=== 4. Creating GCS Bucket for state storage: gs://$BucketName ===" -ForegroundColor Cyan
$existingBuckets = & gcloud storage buckets list --format="value(name)"
if (-not ($existingBuckets -contains $BucketName)) {
    Invoke-Gcloud @(
        "storage", "buckets", "create", "gs://$BucketName",
        "--location=$Region",
        "--uniform-bucket-level-access"
    )
} else {
    Write-Host "Bucket gs://$BucketName already exists. Skipping creation." -ForegroundColor Gray
}

Write-Host "=== 5. Storing secrets in Secret Manager ===" -ForegroundColor Cyan
function Set-GcpSecret($SecretName, $SecretValue) {
    $exists = & gcloud secrets list --filter="name:$SecretName" --format="value(name)"
    if (-not $exists) {
        Invoke-Gcloud @("secrets", "create", $SecretName, "--replication-policy=automatic")
    }
    # Write secret without trailing CR/LF newline
    $tmpFile = [System.IO.Path]::GetTempFileName()
    try {
        [System.IO.File]::WriteAllText($tmpFile, $SecretValue.Trim(), [System.Text.UTF8Encoding]::new($false))
        Invoke-Gcloud @("secrets", "versions", "add", $SecretName, "--data-file=$tmpFile")
    } finally {
        if (Test-Path $tmpFile) { Remove-Item $tmpFile -Force }
    }
}

Set-GcpSecret "GEMINI_API_KEY" $GeminiApiKey
if ($YouTubeApiKey) {
    Set-GcpSecret "YOUTUBE_API_KEY" $YouTubeApiKey
}
Set-GcpSecret "TELEGRAM_BOT_TOKEN" $TelegramBotToken
Set-GcpSecret "TELEGRAM_BOT_TOKEN_GEOPOLITICS" $TelegramBotTokenGeopolitics

Write-Host "=== 6. Creating Artifact Registry & building container image ===" -ForegroundColor Cyan
$repoExists = & gcloud artifacts repositories list --location=$Region --filter="name:$RepoName" --format="value(name)"
if (-not $repoExists) {
    Invoke-Gcloud @(
        "artifacts", "repositories", "create", $RepoName,
        "--repository-format=docker",
        "--location=$Region"
    )
}

Invoke-Gcloud @("builds", "submit", "--tag", $ImageUri, ".")

Write-Host "=== 7. Deploying Cloud Run Job: $JobName ===" -ForegroundColor Cyan
$envVars = "STATE_BACKEND=gcs,GCS_STATE_BUCKET=$BucketName,GCS_STATE_BLOB=state/processed_videos.json,TELEGRAM_CHAT_ID=$TelegramChatId,GEMINI_MODEL=$GeminiModel,SEED_ON_EMPTY_STATE=true,LOOKBACK_HOURS=48,HEARTBEAT_HOUR_KST=8"
$secrets = "GEMINI_API_KEY=GEMINI_API_KEY:latest,TELEGRAM_BOT_TOKEN=TELEGRAM_BOT_TOKEN:latest,TELEGRAM_BOT_TOKEN_GEOPOLITICS=TELEGRAM_BOT_TOKEN_GEOPOLITICS:latest"
if ($YouTubeApiKey) {
    $secrets = "$secrets,YOUTUBE_API_KEY=YOUTUBE_API_KEY:latest"
}

$jobExists = & gcloud run jobs list --region=$Region --filter="metadata.name:$JobName" --format="value(metadata.name)"
if ($jobExists) {
    Invoke-Gcloud @(
        "run", "jobs", "update", $JobName,
        "--image=$ImageUri",
        "--region=$Region",
        "--service-account=$SaEmail",
        "--set-env-vars=$envVars",
        "--set-secrets=$secrets",
        "--task-timeout=600s",
        "--max-retries=1"
    )
} else {
    Invoke-Gcloud @(
        "run", "jobs", "create", $JobName,
        "--image=$ImageUri",
        "--region=$Region",
        "--service-account=$SaEmail",
        "--set-env-vars=$envVars",
        "--set-secrets=$secrets",
        "--task-timeout=600s",
        "--max-retries=1"
    )
}

Write-Host "=== 8. Creating hourly Cloud Scheduler trigger (Asia/Seoul) ===" -ForegroundColor Cyan
$runUri = "https://$Region-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/$ProjectId/jobs/${JobName}:run"
$schedExists = & gcloud scheduler jobs list --location=$Region --filter="name:$SchedulerName" --format="value(name)"
if ($schedExists) {
    Invoke-Gcloud @(
        "scheduler", "jobs", "update", "http", $SchedulerName,
        "--location=$Region",
        "--schedule=10 * * * *",
        "--time-zone=Asia/Seoul",
        "--uri=$runUri",
        "--http-method=POST",
        "--oauth-service-account-email=$SaEmail"
    )
} else {
    Invoke-Gcloud @(
        "scheduler", "jobs", "create", "http", $SchedulerName,
        "--location=$Region",
        "--schedule=10 * * * *",
        "--time-zone=Asia/Seoul",
        "--uri=$runUri",
        "--http-method=POST",
        "--oauth-service-account-email=$SaEmail"
    )
}

Write-Host "=== 9. Running initial seed execution ===" -ForegroundColor Cyan
Invoke-Gcloud @("run", "jobs", "execute", $JobName, "--region=$Region", "--wait")

Write-Host "`nDeployment complete! The agent will now run every hour automatically." -ForegroundColor Green
