[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$EncryptedFile,
    [Parameter(Mandatory = $true)][string]$KeyFile,
    [Parameter(Mandatory = $true)][string]$RestoreDirectory,
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EncryptedFile = [IO.Path]::GetFullPath($EncryptedFile)
$KeyFile = [IO.Path]::GetFullPath($KeyFile)
$RestoreDirectory = [IO.Path]::GetFullPath($RestoreDirectory)

if (-not (Test-Path -LiteralPath $EncryptedFile -PathType Leaf)) { throw "Encrypted backup file not found." }
if (-not (Test-Path -LiteralPath $KeyFile -PathType Leaf)) { throw "Recovery key file not found." }
if (Test-Path -LiteralPath $RestoreDirectory) { throw "Restore destination already exists. Choose a new empty path." }

Push-Location $RepoRoot
try {
    & $Python "scripts/backup_crypto.py" decrypt $EncryptedFile $RestoreDirectory --key-file $KeyFile
    if ($LASTEXITCODE -ne 0) { throw "Authentication, decryption or backup verification failed (exit $LASTEXITCODE)." }
    Write-Output "Authenticated backup restored to isolated directory: $RestoreDirectory"
    Write-Warning "This does not modify a database. Review the manifest and use a separate approved database restore procedure."
}
finally {
    Pop-Location
}
