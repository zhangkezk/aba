@echo off
title Log Download Assistant

echo ========================================
echo   Log Download Assistant
echo ========================================
echo.

cd /d "%~dp0"

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found.
    echo Please run "??????.bat" first to install Python and dependencies.
    pause
    exit /b 1
)

echo Database: aba.db (auto-created)
echo Downloads: downloads\ (auto-created)
echo Port: 8000
echo.
echo Starting service...
echo.
echo   Local:    http://localhost:8000
echo   LAN:      http://YOUR_IP:8000
echo.
echo Press Ctrl+C to stop.
echo ========================================
echo.

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

pause
