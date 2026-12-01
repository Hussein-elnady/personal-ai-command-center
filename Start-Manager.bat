@echo off
title Personal AI Intelligence — Command Center v6 (LangGraph + MCP)
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo Starting Personal AI Command Center v6 on http://127.0.0.1:8765 (using %PY%) ...
start "" http://127.0.0.1:8765
"%PY%" scripts\serve_dashboard.py
pause
