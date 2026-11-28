@echo off
setlocal enabledelayedexpansion
set ROOT=%~dp0
set MODE=%1
if "%MODE%"=="" set MODE=demo

echo ======================================================================
echo  MandiFlow OS - Windows Setup ^& Startup (mode: %MODE%)
echo ======================================================================

if not exist "%ROOT%backend\.venv\Scripts\python.exe" (
    echo [1/4] Creating Python virtual environment...
    python -m venv "%ROOT%backend\.venv"
    "%ROOT%backend\.venv\Scripts\pip.exe" install -r "%ROOT%backend\requirements.txt"
)

if not exist "%ROOT%frontend\node_modules" (
    echo [2/4] Installing frontend dependencies...
    pushd "%ROOT%frontend"
    call npm install
    popd
)

echo [3/4] Running database migrations (%MODE% mode)...
"%ROOT%backend\.venv\Scripts\python.exe" "%ROOT%scripts\mandiflow_cli.py" init-db --mode %MODE%

echo [4/4] Launching Backend (127.0.0.1:8000) and Frontend (127.0.0.1:5173)...
if "%MODE%"=="pilot" (
    set ALLOW_DEMO_SEED=false
) else (
    set ALLOW_DEMO_SEED=true
)

start "MandiFlow Backend API (Port 8000)" cmd /k "%ROOT%run_backend.bat"
timeout /t 3 /nobreak >nul
start "MandiFlow Frontend UI (Port 5173)" cmd /k "%ROOT%run_frontend.bat"
echo MandiFlow OS started: http://127.0.0.1:5173 (API: http://127.0.0.1:8000/docs)
pause
