[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$KeyFile,[ValidateSet("Daily","Weekly")][string]$Frequency="Daily",[string]$DayOfWeek="Sunday",[string]$StartTime="02:17",[string]$Python="python",[string]$BackupRoot=(Join-Path $HOME "RescueIQBackups"),[string]$EncryptedRoot=(Join-Path $HOME "RescueIQEncryptedBackups"),[string]$StateRoot="",[string]$TaskName="RescueIQ-Encrypted-Database-Backup")
$ErrorActionPreference="Stop"
$repo=Split-Path -Parent $PSScriptRoot
$key=[IO.Path]::GetFullPath($KeyFile)
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "Protected key file not found." }
if ($StartTime -notmatch '^(?:[01]\d|2[0-3]):[0-5]\d$') { throw "StartTime must use HH:mm." }
if ($BackupRoot -eq $EncryptedRoot) { throw "Backup roots must differ." }
if ([string]::IsNullOrWhiteSpace($StateRoot)) { $StateRoot=Join-Path $BackupRoot ".rescueiq-state" }
New-Item -ItemType Directory -Force -Path $BackupRoot,$EncryptedRoot,$StateRoot | Out-Null
$identity="$($env:USERDOMAIN)\$($env:USERNAME)"
function Set-RestrictedAcl([string]$Path,[bool]$Directory) {
    if ($Directory) { $userGrant=("{0}:(OI)(CI)F" -f $identity); $systemGrant="SYSTEM:(OI)(CI)F" }
    else { $userGrant=("{0}:F" -f $identity); $systemGrant="SYSTEM:F" }
    & icacls.exe $Path /inheritance:r /grant:r $userGrant $systemGrant | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Failed to restrict ACL on $Path" }
}
Set-RestrictedAcl $key $false
Set-RestrictedAcl ([IO.Path]::GetFullPath($BackupRoot)) $true
Set-RestrictedAcl ([IO.Path]::GetFullPath($EncryptedRoot)) $true
Set-RestrictedAcl ([IO.Path]::GetFullPath($StateRoot)) $true
# The backup entry point may read DB configuration from the repository-local
# .env when Task Scheduler starts without an interactive shell environment.
$envFile=Join-Path $repo ".env"
if (Test-Path -LiteralPath $envFile -PathType Leaf) {
    $envItem=Get-Item -LiteralPath $envFile -Force
    if (($envItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Repository .env must be a regular file, not a reparse point."
    }
    Set-RestrictedAcl ([IO.Path]::GetFullPath($envFile)) $false
}
$script=Join-Path $repo "scripts\backup_orchestrator.py"
$q=[string][char]34
$argument=$q+$script+$q+" --backup-dir "+$q+$BackupRoot+$q+" --encrypted-dir "+$q+$EncryptedRoot+$q+" --key-file "+$q+$key+$q+" --state-dir "+$q+$StateRoot+$q
$action=New-ScheduledTaskAction -Execute $Python -Argument $argument -WorkingDirectory $repo
$time=[DateTime]::ParseExact($StartTime,"HH:mm",[Globalization.CultureInfo]::InvariantCulture)
if ($Frequency -eq "Daily") { $trigger=New-ScheduledTaskTrigger -Daily -At $time } else { $day=[Enum]::Parse([DayOfWeek],$DayOfWeek); $trigger=New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At $time }
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "RescueIQ authenticated encrypted backup" -Force | Out-Null
Write-Output "Registered $Frequency Task Scheduler task $TaskName."
Write-Warning "Apply and inspect restrictive NTFS ACLs for the key and backup roots before relying on this schedule."
