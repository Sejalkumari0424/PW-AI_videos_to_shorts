# Start FastAPI backend (run from project root)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = $root

Write-Host "Starting API at http://localhost:8000"
Write-Host "Docs: http://localhost:8000/docs"
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
