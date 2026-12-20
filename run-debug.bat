@echo off
rem Start JobQuest with a console so you can see logs. Ctrl+C to stop.
cd /d "%~dp0"
.venv\Scripts\python.exe -m jobquest
