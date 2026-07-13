# One-time setup: create venv and install all Python dependencies
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

Write-Host "=== YouTube Shorts Generator - Setup ===" -ForegroundColor Cyan

$py = "py -3.11"
try {
    & py -3.11 -c "import sys" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { $py = "python" }
} catch {
    $py = "python"
}

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
$venvPip = Join-Path $root ".venv\Scripts\pip.exe"

if (Test-Path ".venv") {
    if (-not (Test-Path $venvPip)) {
        Write-Host "Removing broken .venv (no pip)..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force ".venv"
    }
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..." -ForegroundColor Green
    if ($py -eq "py -3.11") {
        py -3.11 -m venv .venv
    } else {
        python -m venv .venv
    }
}

Write-Host "Installing dependencies (may take a few minutes)..." -ForegroundColor Green
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.txt

Write-Host "Ensuring MediaPipe face model..." -ForegroundColor Green
$env:PYTHONPATH = $root
& $venvPython -c "from backend.processing.face_tracker import ensure_face_models; print('Face models:', ensure_face_models())"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env - edit GEMINI_API_KEY and APIFY_API_TOKEN" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Setup complete. Run: .\run.ps1" -ForegroundColor Green
