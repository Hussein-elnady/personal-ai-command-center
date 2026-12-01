#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PY="python3"
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
fi
echo "Starting Personal AI Command Center v6 on http://127.0.0.1:8765 (using $PY) ..."
if command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:8765" &
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:8765" &
fi
"$PY" scripts/serve_dashboard.py
