@echo off
setlocal enabledelayedexpansion
cd /d %~dp0
set PYTHONPATH=%CD%
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

if not exist ".env" (
  echo ERROR: .env missing. Run: setup.ps1
  exit /b 1
)

if exist ".venv\Scripts\python.exe" (
  set "PYTHON_EXE=.venv\Scripts\python.exe"
) else (
  echo Virtual env not ready. Running setup first...
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
  if errorlevel 1 exit /b %errorlevel%
  if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Python executable not found after setup.
    exit /b 1
  )
  set "PYTHON_EXE=.venv\Scripts\python.exe"
)

set "API_HOST=127.0.0.1"
set "API_PORT=8080"
for /f "usebackq tokens=1* delims==" %%A in (`type ".env"`) do (
  if /I "%%A"=="API_HOST" set "API_HOST=%%B"
  if /I "%%A"=="API_PORT" set "API_PORT=%%B"
)

set "API_HOST=!API_HOST: =!"
set "API_PORT=!API_PORT: =!"
echo Starting API on http://%API_HOST%:%API_PORT%/docs
set "API_PORT=%API_PORT%"
set "API_HOST=%API_HOST%"

"%PYTHON_EXE%" run_server.py
