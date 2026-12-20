@echo off
rem One-time setup: Python environment + web UI build. Needs Python 3.12+ and Node.js 20+.
setlocal
cd /d "%~dp0"
if not exist .venv (
  echo Creating Python virtual environment...
  py -3 -m venv .venv || python -m venv .venv || goto :error
)
echo Installing Python packages...
.venv\Scripts\python -m pip install --upgrade pip -q
.venv\Scripts\python -m pip install -r requirements-dev.txt -q || goto :error
echo Building the web UI...
pushd web
call npm install --no-fund --no-audit || goto :error
call npm run build || goto :error
popd
echo.
echo Setup complete. Start JobQuest with run.bat
exit /b 0
:error
echo Setup failed. See the messages above.
exit /b 1
