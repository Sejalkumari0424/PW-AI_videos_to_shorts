# Run Streamlit UI (recommended — no npm)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = $root
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
try { chcp 65001 | Out-Null } catch { }

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
$venvPip = Join-Path $root ".venv\Scripts\pip.exe"

Write-Host ""
Write-Host "=== YouTube Shorts Generator ===" -ForegroundColor Cyan
Write-Host ""

if (-not (Test-Path ".env")) {
    Write-Host "ERROR: .env missing. Run: .\setup.ps1" -ForegroundColor Red
    exit 1
}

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
    Write-Host "Virtual env not ready. Running setup first..." -ForegroundColor Yellow
    & "$root\setup.ps1"
}

$redis = redis-cli ping 2>&1
if ($redis -ne "PONG") {
    Write-Host "ERROR: Redis is not running." -ForegroundColor Red
    Write-Host "  Start Redis Desktop, or run: docker run -d -p 6379:6379 redis" -ForegroundColor Yellow
    exit 1
}

Write-Host "Redis OK" -ForegroundColor Green
Write-Host "Opening Streamlit at http://localhost:8501" -ForegroundColor Green
Write-Host "Press Ctrl+C to stop" -ForegroundColor Gray
Write-Host ""

& $venvPython -m streamlit run streamlit_app.py
