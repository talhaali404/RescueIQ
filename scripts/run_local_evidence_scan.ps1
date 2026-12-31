[CmdletBinding()]
param(
    [ValidateRange(1, 500)]
    [int]$Limit = 50
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

if (-not (Test-Path (Join-Path $repoRoot ".env"))) {
    throw "Create the local .env from .env.example and add the Supabase PostgreSQL and private Storage settings first."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop / Docker CLI is required for the local ClamAV scanner."
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python is required. Activate the RescueIQ virtual environment before running this script."
}

$env:RESCUEIQ_CLAMAV_HOST = "127.0.0.1"
$env:RESCUEIQ_CLAMAV_PORT = "3310"
$env:RESCUEIQ_CLAMAV_TIMEOUT = "30"

Write-Host "Starting the local-only ClamAV scanner..."
docker compose -f "deploy/evidence-worker/docker-compose.vercel-local.yml" up -d clamav
if ($LASTEXITCODE -ne 0) {
    throw "ClamAV container could not be started. Evidence will remain blocked."
}

Write-Host "Scanning pending private evidence from Supabase..."
python "scripts/rescan_organization_evidence.py" --limit $Limit --stale-days 0
if ($LASTEXITCODE -ne 0) {
    throw "Evidence scan batch was incomplete. UNKNOWN evidence remains blocked; inspect the local worker output."
}

Write-Host "Scan batch completed. Only verified CLEAN files are promoted from the private pending prefix."
