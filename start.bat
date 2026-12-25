@echo off
rem One command: creates a private Python environment, builds the interface once, starts the terminal.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" || (echo Python 3.11 or newer is required & pause & exit /b 1)
if not exist .venv %PY% -m venv .venv
if not exist .venv\.ok (.venv\Scripts\python -m pip install -q -r backend\requirements.txt && echo ok> .venv\.ok) || (pause & exit /b 1)
if not exist frontend\dist\index.html (
  where npm >nul 2>nul || (echo Node.js 20 or newer is required to build the interface once & pause & exit /b 1)
  pushd frontend & call npm install --no-audit --no-fund & call npm run build & popd
)
start "" http://127.0.0.1:8400
cd backend
..\.venv\Scripts\python -m izzat
pause
