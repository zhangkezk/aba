@echo off
title Log Download Assistant - Install Dependencies

echo ========================================
echo   Log Download Assistant
echo   Offline Dependencies Install
echo ========================================
echo.

cd /d "%~dp0"

:: Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Python not found, attempting to install...

    :: Find Python installer
    for %%f in (python-3.*-amd64.exe) do (
        echo Found: %%f
        echo Installing Python (this may take 1-2 minutes)...
        %%f /quiet InstallAllUsers=1 PrependPath=1
        if %errorlevel% equ 0 (
            echo Python installed successfully!
            echo Please re-open Command Prompt and run this script again.
        ) else (
            echo [ERROR] Python installation failed. Please install manually.
        )
        pause
        exit /b
    )

    echo [ERROR] Python installer not found.
    echo Please download python-3.10.11-amd64.exe from python.org
    echo and place it in the same folder as this script.
    pause
    exit /b 1
)

:install_deps

:: Show Python version
echo.
echo Python version:
python --version
echo.

:: Install dependencies from local wheels
echo Installing Python packages (offline)...
pip install --no-index --find-links=.\wheels -r requirements.txt

if %errorlevel% equ 0 (
    echo.
    echo ========================================
    echo   Installation complete!
    echo ========================================
    echo.
    echo Run "??????.bat" to start the service.
) else (
    echo.
    echo [ERROR] Package installation failed.
    echo Please check that the wheels folder is intact.
)

pause
