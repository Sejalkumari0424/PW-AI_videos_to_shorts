# Run FastAPI backend (UTF-8 safe on Windows)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = $root
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^[ \t]*API_PORT[ \t]*=[ \t]*(.+?)[ \t]*$' -and -not $env:API_PORT) {
            $env:API_PORT = $matches[1]
        }
        if ($_ -match '^[ \t]*API_HOST[ \t]*=[ \t]*(.+?)[ \t]*$' -and -not $env:API_HOST) {
            $env:API_HOST = $matches[1]
        }
    }
}

$port = if ($env:API_PORT) { $env:API_PORT } else { "8080" }

try { chcp 65001 | Out-Null } catch { }

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
$venvPip = Join-Path $root ".venv\Scripts\pip.exe"

function Test-VenvPython {
    param([string]$PythonPath)
    if (-not (Test-Path $PythonPath)) { return $false }
    & $PythonPath -c "import sys" 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

if (-not (Test-VenvPython $venvPython) -or -not (Test-Path $venvPip)) {
    if (Test-Path (Join-Path $root ".venv")) {
        Write-Host "Broken virtual environment detected (missing Python). Rebuilding..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force (Join-Path $root ".venv")
    }
    & "$root\setup.ps1"
}

$redis = redis-cli ping 2>&1
if ($redis -ne "PONG") {
    Write-Host "ERROR: Redis is not running (redis-cli ping must return PONG)" -ForegroundColor Red
    exit 1
}

# Free port if a previous API instance is still running
$onPort = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $onPort) {
    $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($p -and ($p.ProcessName -match "python")) {
        Write-Host "Stopping old API on port $port (PID $procId)..." -ForegroundColor Yellow
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
    }
}

$still = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($still) {
    Write-Host "ERROR: Port $port is still in use. Close the other app or run:" -ForegroundColor Red
    Write-Host "  `$env:API_PORT=8000; .\run-api.ps1" -ForegroundColor Yellow
    exit 1
}

Write-Host "API: http://127.0.0.1:$port/docs" -ForegroundColor Green
& $venvPython run_server.py
