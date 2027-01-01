# Supervisor for the dev copy of the site: app only, on port 8002, no tunnel, below normal priority.
# Run from the dev folder (its own venv and .env). Launched by the "iLitDev" scheduled task.
# The tunnel belongs to the live site's task; this script never touches it or the live site.
param([int]$LocalPort = 8002)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($LocalPort -eq 8001) { throw "Port 8001 is the live site." }
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$logDir = Join-Path $repoRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$logFile = Join-Path $logDir "dev-service.log"

function Write-Log([string]$msg) {
    Add-Content -Path $logFile -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg)
}

$pythonExe = Join-Path $repoRoot "venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) { throw "Missing $pythonExe" }
if (-not (Select-String -Path (Join-Path $repoRoot ".env") -Pattern "^ILIT_DEV_COPY='?1" -Quiet)) {
    throw "This folder's .env is not a dev copy (ILIT_DEV_COPY=1 missing). Refusing to start."
}

function Stop-Stale {
    Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
        Where-Object { $_.CommandLine -match "uvicorn\s+backend\.main:app" -and $_.CommandLine -match "--port\s+$LocalPort(\s|$)" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Test-Health {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$LocalPort/health" -UseBasicParsing -TimeoutSec 10
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

Set-Location $repoRoot
(Get-Process -Id $PID).PriorityClass = "BelowNormal"   # the app inherits it: the live site comes first
while ($true) {
    Stop-Stale
    Write-Log "Starting dev app on port $LocalPort"
    $app = Start-Process -FilePath $pythonExe -WindowStyle Hidden -PassThru -WorkingDirectory $repoRoot `
        -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", $LocalPort, "--no-access-log" `
        -RedirectStandardOutput (Join-Path $logDir "app.out.log") -RedirectStandardError (Join-Path $logDir "app.err.log")
    $app.PriorityClass = "BelowNormal"
    $failures = 0
    Start-Sleep -Seconds 45
    while ($true) {
        if ($app.HasExited) { Write-Log "App exited (code $($app.ExitCode))"; break }
        if (Test-Health) { $failures = 0 } else { $failures++ }
        if ($failures -ge 3) { Write-Log "Health check failed 3 times in a row"; break }
        Start-Sleep -Seconds 30
    }
    Write-Log "Restarting in 10 seconds"
    Start-Sleep -Seconds 10
}
