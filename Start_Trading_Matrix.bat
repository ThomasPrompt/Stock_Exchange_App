@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Trading Matrix Pro — Developer Launcher
cd /d "%~dp0"

echo ============================================================
echo   TRADING MATRIX PRO - Windows Developer Launcher
echo ============================================================

REM 1. Guard against running directly inside an unextracted ZIP preview
if not exist "%~dp0dashboard\server.py" (
    echo [ERROR] Application files were not found next to this script.
    echo Please EXTRACT the entire ZIP folder first before running, or use
    echo the official Windows Installer ^(TradingMatrixPro-Setup-x64.exe^).
    pause
    exit /b 1
)

REM 2. Verify a real Python 3.9+ interpreter (bypassing WindowsApps\python.exe Microsoft Store stub!)
set "PY_CMD="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if !ERRORLEVEL! EQU 0 (
    set "PY_CMD=py -3"
)

if not defined PY_CMD (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" (
            "%%~fD\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
            if !ERRORLEVEL! EQU 0 set "PY_CMD="%%~fD\python.exe""
        )
    )
)

if not defined PY_CMD (
    echo [ERROR] A working Python 3.9+ runtime was not found on this PC.
    echo ^(Note: For zero-setup installation without Python, run TradingMatrixPro-Setup-x64.exe^)
    echo Or install Python 3.12 from: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM 3. Create virtual environment and verify dependency installation with a sentinel marker
if not exist ".venv\Scripts\python.exe" (
    echo Creating isolated Python virtual environment...
    !PY_CMD! -m venv ".venv"
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Failed to create .venv virtual environment.
        pause
        exit /b 1
    )
)

if not exist ".venv\.deps_installed_v2" (
    echo Installing / verifying required packages...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Failed to upgrade pip inside .venv.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r "requirements.txt"
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Failed to install packages from requirements.txt.
        echo Check your internet connection and re-run this script.
        pause
        exit /b 1
    )
    echo ok> ".venv\.deps_installed_v2"
    echo Setup complete!
)

echo Launching Trading Matrix Pro...
".venv\Scripts\python.exe" "desktop_app.py" %*
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Trading Matrix Pro exited with an error. Check %%LOCALAPPDATA%%\TradingMatrixPro\logs\trading_matrix.log
    pause
    exit /b 1
)
