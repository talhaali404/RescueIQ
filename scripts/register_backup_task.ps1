[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$KeyFile,
    [Parameter(Mandatory=$true)][string]$RunAsUser,
    [switch]$ManagedServiceAccount,
    [switch]$ReplaceExisting,
    [ValidateSet("Daily","Weekly")][string]$Frequency="Daily",
    [string]$DayOfWeek="Sunday",
    [string]$StartTime="02:17",
    [string]$Python="python",
    [string]$BackupRoot=(Join-Path $HOME "RescueIQBackups"),
    [string]$EncryptedRoot=(Join-Path $HOME "RescueIQEncryptedBackups"),
    [string]$StateRoot="",
    [string]$TaskName="RescueIQ-Encrypted-Database-Backup"
)
$ErrorActionPreference="Stop"
$repo=Split-Path -Parent $PSScriptRoot
$key=[IO.Path]::GetFullPath($KeyFile)
$RunAsUser=$RunAsUser.Trim()
if ([string]::IsNullOrWhiteSpace($RunAsUser)) { throw "RunAsUser must identify the approved dedicated backup account." }
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "Protected key file not found." }
$keyItem=Get-Item -LiteralPath $key -Force
if (($keyItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Encryption key must be a regular file, not a reparse point." }
if ($StartTime -notmatch '^(?:[01]\d|2[0-3]):[0-5]\d$') { throw "StartTime must use HH:mm." }
if ([IO.Path]::GetFullPath($BackupRoot) -eq [IO.Path]::GetFullPath($EncryptedRoot)) { throw "Backup roots must differ." }
if ([string]::IsNullOrWhiteSpace($StateRoot)) { $StateRoot=Join-Path $BackupRoot ".rescueiq-state" }
$existing=Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -ne $existing -and -not $ReplaceExisting) { throw "Task already exists. Inspect it first; pass -ReplaceExisting only when an intentional replacement is approved." }
$credential=$null
$password=$null
if ($ManagedServiceAccount) {
    if ($RunAsUser -notmatch '\\[^\\]+\$$') { throw "Managed service account must use DOMAIN\account$ format." }
} else {
    $credential=Get-Credential -UserName $RunAsUser -Message "Enter credentials for the dedicated RescueIQ backup task account."
    if ($null -eq $credential -or $credential.UserName -ne $RunAsUser) { throw "Credential identity does not match RunAsUser." }
}
New-Item -ItemType Directory -Force -Path $BackupRoot,$EncryptedRoot,$StateRoot | Out-Null
function Set-RestrictedAcl([string]$Path,[bool]$Directory) {
    if ($Directory) {
        $item=Get-Item -LiteralPath $Path -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Sensitive directory must not be a reparse point: $Path"
        }
        $linked=Get-ChildItem -LiteralPath $Path -Force -Recurse -ErrorAction Stop |
            Where-Object { ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 } |
            Select-Object -First 1
        if ($null -ne $linked) { throw "Sensitive directory contains a reparse point; inspect it before ACL changes: $($linked.FullName)" }
        $accountGrant=("{0}:(OI)(CI)F" -f $RunAsUser)
        $systemGrant="SYSTEM:(OI)(CI)F"
        # Reset old explicit ACEs first, then remove inherited ACEs and grant
        # only the task identity and SYSTEM throughout this dedicated tree.
        & icacls.exe $Path /reset /T /C | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to reset existing ACL entries under $Path" }
        & icacls.exe $Path /inheritance:r /grant:r $accountGrant $systemGrant /T /C | Out-Null
    } else {
        $accountGrant=("{0}:F" -f $RunAsUser)
        $systemGrant="SYSTEM:F"
        & icacls.exe $Path /reset | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to reset existing ACL entries on $Path" }
        & icacls.exe $Path /inheritance:r /grant:r $accountGrant $systemGrant | Out-Null
    }
    if ($LASTEXITCODE -ne 0) { throw "Failed to restrict ACL on $Path" }
}
Set-RestrictedAcl $key $false
Set-RestrictedAcl ([IO.Path]::GetFullPath($BackupRoot)) $true
Set-RestrictedAcl ([IO.Path]::GetFullPath($EncryptedRoot)) $true
Set-RestrictedAcl ([IO.Path]::GetFullPath($StateRoot)) $true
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
if ($Frequency -eq "Daily") {
    $trigger=New-ScheduledTaskTrigger -Daily -At $time
} else {
    $day=[Enum]::Parse([DayOfWeek],$DayOfWeek)
    $trigger=New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At $time
}
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 15)
try {
    if ($ManagedServiceAccount) {
        $principal=New-ScheduledTaskPrincipal -UserId $RunAsUser -LogonType ServiceAccount -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description "RescueIQ authenticated encrypted backup" -Force:$ReplaceExisting | Out-Null
    } else {
        $password=$credential.GetNetworkCredential().Password
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -User $RunAsUser -Password $password -RunLevel Limited -Description "RescueIQ authenticated encrypted backup" -Force:$ReplaceExisting | Out-Null
    }
} finally {
    $password=$null
    $credential=$null
    Remove-Variable password,credential -ErrorAction SilentlyContinue
}
Write-Output "Registered $Frequency Task Scheduler task $TaskName for $RunAsUser."
Write-Warning "This script sets ACLs on the named roots and key; inspect effective ACLs on existing descendants and verify the task's actual logon/last-run state on the staging host."
