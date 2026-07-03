@echo off
title Log Download Assistant

echo ========================================
echo   Log Download Assistant
echo ========================================
echo.

cd /d "%~dp0"

:: Activate virtual environment
set VENV_PYTHON=%~dp0.venv\Scripts\python.exe
if not exist "%VENV_PYTHON%" (
    echo [ERROR] Virtual environment not found: .venv
    echo Please run "install_deps.bat" first.
    pause
    exit /b 1
)

:: Verify dependencies
"%VENV_PYTHON%" -c "import fastapi, plotly, pandas" >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARNING] Missing dependencies, installing...
    "%VENV_PYTHON%" -m pip install -r requirements.txt -q
)

echo Python: %VENV_PYTHON%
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

"%VENV_PYTHON%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000

pause
