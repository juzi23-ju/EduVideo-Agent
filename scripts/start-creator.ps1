param([switch]$WaitForServer)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$base = 'http://127.0.0.1:8765'
function Test-CreatorReady {
    try {
        return (Invoke-RestMethod "$base/health" -TimeoutSec 2).service -eq 'eduvideo-agent'
    } catch { return $false }
}
if ($WaitForServer) {
    foreach ($attempt in 1..30) {
        Start-Sleep -Seconds 1
        if (Test-CreatorReady) {
            Start-Process "$base/demo"
            exit 0
        }
    }
    exit 1
}
if (Test-CreatorReady) {
    Start-Process "$base/demo"
    exit 0
}
. ./scripts/env.ps1
Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File "./scripts/start-creator.ps1" -WaitForServer'
& ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
exit $LASTEXITCODE
