@echo off
rem Runs a JobQuest Realm (the social server) on this PC for testing or a LAN.
rem Data goes to realm-data\ next to this file. Friends on your network connect to http://THIS-PC-IP:8800
rem (set REALM_HOST=0.0.0.0 first to allow that).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m realm
pause
