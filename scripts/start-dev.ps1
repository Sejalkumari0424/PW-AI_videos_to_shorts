# Development startup (Windows)
$env:PYTHONPATH = (Get-Location).Path

Write-Host "Starting Redis + Postgres via Docker..."
docker compose -f docker/docker-compose.yml up -d redis postgres

Write-Host "Starting API..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PWD'; pip install -r backend/requirements.txt; uvicorn backend.main:app --reload --port 8000"

Write-Host "Starting Celery worker..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PWD'; celery -A workers.celery_worker worker --loglevel=info"

Write-Host "Starting Frontend..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PWD/frontend'; npm install; npm run dev"

Write-Host "Done. API: http://localhost:8000  Frontend: http://localhost:3000"
