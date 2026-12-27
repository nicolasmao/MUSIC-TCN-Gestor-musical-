@echo off
title MUSICTCN - Winamp Sync Edition
cd /d "%~dp0"

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw musictcn_ui.py
    exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
    python musictcn_ui.py
    if %errorlevel% neq 0 pause
    exit /b 0
)

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 musictcn_ui.py
    if %errorlevel% neq 0 pause
    exit /b 0
)

echo [ERROR] No se encontro Python 3 en este equipo.
echo Instalalo desde https://www.python.org/downloads/ (marcando "Add Python to PATH")
echo o descarga el ejecutable MUSICTCN.exe desde la pestana Releases en GitHub.
pause
exit /b 1
