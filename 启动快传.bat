@echo off
setlocal
cd /d "%~dp0"

if not exist ".cache\tmp" mkdir ".cache\tmp" >nul 2>&1
set "TEMP=%CD%\.cache\tmp"
set "TMP=%CD%\.cache\tmp"
set "PYTHONUTF8=1"

if exist "LanDrop.exe" (
    "LanDrop.exe" %*
) else if exist "dist\LanDrop.exe" (
    "dist\LanDrop.exe" %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" server.py %*
) else (
    echo LanDrop.exe was not found.
    echo Run build.ps1 first, or put LanDrop.exe next to this file.
    pause
    exit /b 1
)

if errorlevel 1 pause
