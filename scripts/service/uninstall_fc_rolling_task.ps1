# Removes the "iLitFcRolling" scheduled task. Data already pulled is left alone
# (to remove one night's rows: scripts\fc_activity_rolling.py undo <run_id>).
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$taskName = "iLitFcRolling"
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "Removed scheduled task '$taskName' (if it existed)."
