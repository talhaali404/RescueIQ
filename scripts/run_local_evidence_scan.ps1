[CmdletBinding()]
param(
    [ValidateRange(1, 500)]
    [int]$Limit = 50
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

$envFile = Join-Path $repoRoot ".env"
if (-not (Test-Path $envFile)) {
    throw "Create the local .env from .env.example and add the Supabase PostgreSQL and private Storage settings first."
}
$requiredEnv = @(
    "RESCUEIQ_DATABASE_URL",
    "RESCUEIQ_EVIDENCE_STORAGE_PROVIDER",
    "RESCUEIQ_EVIDENCE_S3_BUCKET",
    "RESCUEIQ_EVIDENCE_S3_REGION",
    "RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL",
    "RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID",
    "RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY"
)
foreach ($name in $requiredEnv) {
    if (-not (Select-String -Path $envFile -Pattern ("^" + [regex]::Escape($name) + "=.+$") -Quiet)) {
        throw "Local .env is missing $name. Worker will not fall back to a local SQLite database or unconfigured storage."
    }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop / Docker CLI is required for the local ClamAV scanner."
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python is required. Activate the RescueIQ virtual environment before running this script."
}

# Run the worker as a local operator process, never as a Vercel invocation.
Remove-Item Env:VERCEL -ErrorAction SilentlyContinue
$env:RESCUEIQ_ENV = "development"
$env:RESCUEIQ_DEMO_MODE = "0"
$env:RESCUEIQ_RATE_LIMIT_STORAGE_URI = "memory://"
$env:RESCUEIQ_CLAMAV_HOST = "127.0.0.1"
$env:RESCUEIQ_CLAMAV_PORT = "3310"
$env:RESCUEIQ_CLAMAV_TIMEOUT = "30"

Write-Host "Starting the local-only ClamAV scanner..."
docker compose -f "deploy/evidence-worker/docker-compose.vercel-local.yml" up -d clamav
if ($LASTEXITCODE -ne 0) {
    throw "ClamAV container could not be started. Evidence will remain blocked."
}

$containerId = (docker compose -f "deploy/evidence-worker/docker-compose.vercel-local.yml" ps -q clamav).Trim()
if (-not $containerId) {
    throw "ClamAV container ID was not returned. Evidence will remain blocked."
}
$deadline = (Get-Date).AddMinutes(30)
$health = "starting"
while ((Get-Date) -lt $deadline) {
    $healthOutput = docker inspect --format='{{.State.Health.Status}}' $containerId 2>$null
    $health = if ($healthOutput) { $healthOutput.Trim() } else { "starting" }
    if ($health -eq "healthy") { break }
    if ($health -eq "unhealthy") {
        throw "ClamAV health check failed. Evidence will remain blocked."
    }
    Start-Sleep -Seconds 10
}
if ($health -ne "healthy") {
    throw "ClamAV did not become healthy within 30 minutes. Evidence will remain blocked."
}

Write-Host "Scanning pending private evidence from Supabase..."
python "scripts/rescan_organization_evidence.py" --limit $Limit --stale-days 0
if ($LASTEXITCODE -ne 0) {
    throw "Evidence scan batch was incomplete. UNKNOWN evidence remains blocked; inspect the local worker output."
}

Write-Host "Scan batch completed. Only verified CLEAN files are promoted from the private pending prefix."
