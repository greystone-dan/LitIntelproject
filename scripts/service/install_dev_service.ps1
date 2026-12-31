# Registers the "iLitDev" scheduled task (the dev copy of the site). Run from the DEV folder:
#   powershell -ExecutionPolicy Bypass -File scripts\service\install_dev_service.ps1
# Needs Daniel's typed yes. To remove: scripts\service\uninstall_dev_service.ps1
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$taskName = "iLitDev"
$script = (Resolve-Path (Join-Path $PSScriptRoot "run_dev.ps1")).Path
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`"" `
    -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed scheduled task '$taskName'. Logs: $repoRoot\logs\dev-service.log"
