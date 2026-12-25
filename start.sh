#!/usr/bin/env sh
# One command: creates a private Python environment, builds the interface once, starts the terminal.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is required"; exit 1; }
[ -d .venv ] || "$PY" -m venv .venv
if [ ! -f .venv/.ok ] || [ backend/requirements.txt -nt .venv/.ok ]; then .venv/bin/python -m pip install -q -r backend/requirements.txt && touch .venv/.ok; fi
if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "Node.js 20 or newer is required to build the interface once"; exit 1; }
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi
echo "IZZAT TERMINAL: open http://127.0.0.1:${IZZAT_PORT:-8400}"
cd backend && exec ../.venv/bin/python -m izzat
