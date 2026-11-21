# Registers the "iLitFcRolling" scheduled task: every night at 23:00 it runs the rolling FC Activity task
# (new IMM numbers, then due re-pulls of not-closed files). Runs hidden at low priority, no admin rights.
# Registering it needs Daniel's own typed OK (scheduled task rule).
# Run once:  powershell -ExecutionPolicy Bypass -File scripts\service\install_fc_rolling_task.ps1 [-At "23:00"] [-RunArgs "..."]
# To remove: powershell -ExecutionPolicy Bypass -File scripts\service\uninstall_fc_rolling_task.ps1
param(
    [string]$At = "23:00",
    [string]$RunArgs = "--step-up 1500,3000,5000 --new-cap 500 --max-minutes 420"
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$taskName = "iLitFcRolling"
$script = (Resolve-Path (Join-Path $PSScriptRoot "run_fc_rolling.ps1")).Path
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" $RunArgs" `
    -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $At
# No StartWhenAvailable: a missed night is skipped, never run late in the daytime.
# The script itself stops at the 06:00 window end; the 7.5 h limit is only a safety net.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 7 -Minutes 30) -MultipleInstances IgnoreNew
# S4U: runs whether or not anyone is signed in, as the same user as iLitSite, without storing a password.
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "Installed scheduled task '$taskName' (daily at $At, args: $RunArgs). It has NOT been run yet."
Write-Host "Logs: $repoRoot\logs\fc_rolling\rolling-YYYYMMDD.log   Night summaries: $repoRoot\data\fc_activity_rolling\"
Write-Host "Stop or pause: create $repoRoot\data\fc_activity_rolling\stop.txt (delete it to resume)"
