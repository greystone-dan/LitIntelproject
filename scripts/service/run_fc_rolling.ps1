# Runs one night of the rolling FC Activity task (scripts\fc_activity_rolling.py run).
# Launched by the "iLitFcRolling" scheduled task (see install_fc_rolling_task.ps1); safe to run by hand.
# Arguments are passed through, e.g.:  run_fc_rolling.ps1 --step-up 1500,3000,5000 --new-cap 500 --max-minutes 420
# The collection is insert-only; afterwards the files that changed are read again and their stored readings replaced.
# Stops by itself at the window end (06:00 Eastern by default), on a 403 or challenge page,
# or when throttled too often. To stop or pause it: create data\fc_activity_rolling\stop.txt in the repo folder
# (a running night stops within one file; later nights do nothing until the file is deleted).
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$logDir = Join-Path $repoRoot "logs\fc_rolling"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$logFile = Join-Path $logDir ("rolling-{0}.log" -f (Get-Date -Format "yyyyMMdd"))
$pythonExe = Join-Path $repoRoot "venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) { throw "Missing $pythonExe" }

Set-Location $repoRoot
# Stay out of the live site's way.
(Get-Process -Id $PID).PriorityClass = "BelowNormal"
"{0}  starting rolling FC Activity run {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), ($args -join " ") | Add-Content -Path $logFile

$env:PYTHONIOENCODING = "utf-8"
# Windows PowerShell 5.1 turns the child's stderr lines into errors under "Stop"; keep going and use the exit code.
$ErrorActionPreference = "Continue"
& $pythonExe "scripts\fc_activity_rolling.py" "run" @args 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $logFile
$code = $LASTEXITCODE
# Read the files that changed tonight again, so their outcome, stage and dates on the site are current.
& $pythonExe "scripts\classify_fc_activity.py" "--changed" "--write" 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $logFile
if ($code -eq 0) { $code = $LASTEXITCODE }
$ErrorActionPreference = "Stop"
"{0}  finished with exit code {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $code | Add-Content -Path $logFile
exit $code
