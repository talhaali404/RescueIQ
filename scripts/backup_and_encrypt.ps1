[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$KeyFile,
    [string]$Python = "python",
    [string]$BackupRoot = (Join-Path $HOME "RescueIQBackups"),
    [string]$EncryptedRoot = (Join-Path $HOME "RescueIQEncryptedBackups"),
    [switch]$RemovePlaintextAfterEncryption
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$KeyFile = [IO.Path]::GetFullPath($KeyFile)
$BackupRoot = [IO.Path]::GetFullPath($BackupRoot)
$EncryptedRoot = [IO.Path]::GetFullPath($EncryptedRoot)

if (-not (Test-Path -LiteralPath $KeyFile -PathType Leaf)) {
    throw "Recovery key file does not exist. No backup was started."
}
if ($KeyFile -match '[\r\n]') { throw "Invalid key-file path." }
New-Item -ItemType Directory -Force -Path $BackupRoot, $EncryptedRoot | Out-Null

Push-Location $RepoRoot
try {
    & $Python "scripts/backup_databases.py" "--output-dir" $BackupRoot
    if ($LASTEXITCODE -ne 0) { throw "Database backup failed (exit $LASTEXITCODE)." }

    $latest = Get-ChildItem -LiteralPath $BackupRoot -Directory |
        Where-Object { $_.Name -like "rescueiq-*" -and (Test-Path -LiteralPath (Join-Path $_.FullName "manifest.json") -PathType Leaf) } |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $latest) { throw "No completed backup directory was published." }

    & $Python "scripts/verify_backups.py" $latest.FullName
    if ($LASTEXITCODE -ne 0) { throw "Plaintext backup verification failed (exit $LASTEXITCODE)." }

    $encryptedPath = Join-Path $EncryptedRoot ($latest.Name + ".ribk")
    & $Python "scripts/backup_crypto.py" encrypt $latest.FullName $encryptedPath --key-file $KeyFile
    if ($LASTEXITCODE -ne 0) { throw "AES-256-GCM encryption failed (exit $LASTEXITCODE)." }

    # Authenticate and validate a temporary decrypted copy before considering
    # optional plaintext cleanup. This is not a database restore drill.
    $verificationPath = Join-Path ([IO.Path]::GetTempPath()) (".rescueiq-verify-" + [Guid]::NewGuid().ToString("N"))
    try {
        & $Python "scripts/backup_crypto.py" decrypt $encryptedPath $verificationPath --key-file $KeyFile
        if ($LASTEXITCODE -ne 0) { throw "Encrypted archive authentication/verification failed." }
    }
    finally {
        if (Test-Path -LiteralPath $verificationPath) {
            Remove-Item -LiteralPath $verificationPath -Recurse -Force
        }
    }

    if ($RemovePlaintextAfterEncryption) {
        # This removes the ordinary filesystem entry; it is not guaranteed secure
        # erasure on SSDs, snapshots, journals or cloud-synced folders.
        Remove-Item -LiteralPath $latest.FullName -Recurse -Force
        Write-Output "Plaintext backup directory removed after authenticated verification (not secure erasure)."
    } else {
        Write-Warning "Plaintext backup remains at $($latest.FullName). Protect it or rerun with -RemovePlaintextAfterEncryption."
    }
    Write-Output "Encrypted backup ready: $encryptedPath"
}
finally {
    Pop-Location
}
