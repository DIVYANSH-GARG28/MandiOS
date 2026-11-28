@echo off
echo ======================================================================
echo Launching MandiFlow OS - Voice-First Wholesale Sales Platform
echo ======================================================================
start "MandiFlow Backend API (Port 8000)" cmd /k "%~dp0run_backend.bat"
timeout /t 3 /nobreak >nul
start "MandiFlow Frontend UI (Port 5173)" cmd /k "%~dp0run_frontend.bat"
echo.
echo MandiFlow OS is starting!
echo Backend API Docs: http://127.0.0.1:8000/docs
echo Web Application:  http://127.0.0.1:5173
echo.
pause
