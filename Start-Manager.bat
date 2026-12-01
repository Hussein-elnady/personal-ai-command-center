@echo off
title Personal AI Intelligence — Command Center
cd /d "%~dp0"
echo Starting Personal AI Command Center on http://127.0.0.1:8765 ...
start "" http://127.0.0.1:8765
python scripts\serve_dashboard.py
pause
