[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$KeyFile,[ValidateSet("Daily","Weekly")][string]$Frequency="Daily",[string]$DayOfWeek="Sunday",[string]$StartTime="02:17",[string]$Python="python",[string]$BackupRoot=(Join-Path $HOME "RescueIQBackups"),[string]$EncryptedRoot=(Join-Path $HOME "RescueIQEncryptedBackups"),[string]$TaskName="RescueIQ-Encrypted-Database-Backup")
$ErrorActionPreference="Stop"
$repo=Split-Path -Parent $PSScriptRoot
$key=[IO.Path]::GetFullPath($KeyFile)
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "Protected key file not found." }
if ($StartTime -notmatch '^(?:[01]\d|2[0-3]):[0-5]\d$') { throw "StartTime must use HH:mm." }
if ($BackupRoot -eq $EncryptedRoot) { throw "Backup roots must differ." }
New-Item -ItemType Directory -Force -Path $BackupRoot,$EncryptedRoot | Out-Null
$script=Join-Path $repo "scripts\backup_orchestrator.py"
$q=[string][char]34
$argument=$q+$script+$q+" --backup-dir "+$q+$BackupRoot+$q+" --encrypted-dir "+$q+$EncryptedRoot+$q+" --key-file "+$q+$key+$q
$action=New-ScheduledTaskAction -Execute $Python -Argument $argument -WorkingDirectory $repo
$time=[DateTime]::ParseExact($StartTime,"HH:mm",[Globalization.CultureInfo]::InvariantCulture)
if ($Frequency -eq "Daily") { $trigger=New-ScheduledTaskTrigger -Daily -At $time } else { $day=[Enum]::Parse([DayOfWeek],$DayOfWeek); $trigger=New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At $time }
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "RescueIQ authenticated encrypted backup" -Force | Out-Null
Write-Output "Registered $Frequency Task Scheduler task $TaskName."
Write-Warning "Apply and inspect restrictive NTFS ACLs for the key and backup roots before relying on this schedule."
