#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
echo "Starting Personal AI Command Center on http://127.0.0.1:8765 ..."
if command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:8765" &
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:8765" &
fi
python3 scripts/serve_dashboard.py
