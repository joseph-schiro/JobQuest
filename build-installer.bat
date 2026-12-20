@echo off
rem Build dist\JobQuest-Setup-<version>.exe: web UI -> artwork -> app bundle -> installer.
rem Needs Inno Setup 6.7+ (one time: winget install JRSoftware.InnoSetup --scope user).
setlocal
cd /d "%~dp0"

set "ISCC="
for %%P in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do (
  if exist %%P set "ISCC=%%~P"
)
if not defined ISCC (
  echo Inno Setup 6 was not found. Install it with: winget install JRSoftware.InnoSetup --scope user
  exit /b 1
)

echo [1/4] Building the web UI...
pushd web
call npm run build || exit /b 1
popd

echo [2/4] Drawing icons and installer artwork...
for /f %%V in ('.venv\Scripts\python installer\make_assets.py') do set "VERSION=%%V"
if not defined VERSION exit /b 1

echo [3/4] Bundling JobQuest %VERSION%...
.venv\Scripts\pyinstaller --noconfirm --clean JobQuest.spec || exit /b 1

echo [4/4] Building the installer...
"%ISCC%" /Q /DAppVersion=%VERSION% installer\JobQuest.iss || exit /b 1

echo.
echo Built: dist\JobQuest-Setup-%VERSION%.exe
