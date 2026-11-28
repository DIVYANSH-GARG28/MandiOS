@echo off
echo ========================================================
echo Starting MandiFlow OS Frontend (Vite + React)
echo ========================================================
cd /d "%~dp0frontend"
npm run dev -- --host 127.0.0.1 --port 5173
pause
