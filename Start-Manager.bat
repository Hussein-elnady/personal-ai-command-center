@echo off
title Personal AI Intelligence — Command Center v7 (React + LangGraph + MCP)
cd /d "%~dp0"

if exist "web\package.json" (
    where npm >nul 2>nul
    if %errorlevel%==0 (
        echo Building latest React UI into dashboard\ ...
        call npm --prefix web run build
    )
)

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo Starting Personal AI Command Center v7 on http://127.0.0.1:8765 (using %PY%) ...
start "" http://127.0.0.1:8765
"%PY%" scripts\serve_dashboard.py
pause
