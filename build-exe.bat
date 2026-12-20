@echo off
rem Package JobQuest into dist\JobQuest\JobQuest.exe (no Python needed on the target PC).
rem For a setup wizard people can install from, use build-installer.bat instead.
cd /d "%~dp0"
pushd web
call npm run build || exit /b 1
popd
.venv\Scripts\python installer\make_assets.py >nul || exit /b 1
.venv\Scripts\pyinstaller --noconfirm --clean JobQuest.spec || exit /b 1
echo.
echo Built: dist\JobQuest\JobQuest.exe
