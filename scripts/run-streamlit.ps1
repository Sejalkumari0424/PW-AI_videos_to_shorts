# One-command UI — no npm needed
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = $root

Write-Host "Checking Redis..."
$ping = redis-cli ping 2>&1
if ($ping -ne "PONG") {
    Write-Host "WARNING: Redis is not running. Start Redis first." -ForegroundColor Yellow
}

Write-Host "Starting Streamlit at http://localhost:8501"
pip install streamlit -q
streamlit run streamlit_app.py
