@echo off
rem Start JobQuest in the system tray (no console window).
cd /d "%~dp0"
start "" .venv\Scripts\pythonw.exe JobQuest.pyw
