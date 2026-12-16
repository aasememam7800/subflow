@echo off
setlocal EnableExtensions
REM SubFlow - build a standalone SubFlow.exe + Setup installer. Run on Windows 10/11 (64-bit).
REM Needs: Python 3.11 (64-bit). NSIS (makensis) is optional: without it you still get dist\SubFlow\SubFlow.exe.
cd /d "%~dp0"

set "VER="
for /f "tokens=3" %%V in ('findstr /b /c:"APP_VERSION = " "video_clean.py" 2^>nul') do set "VER=%%~V"
if not defined VER ( echo ERROR: APP_VERSION not found in video_clean.py & exit /b 1 )
echo === SubFlow %VER% : building the exe ===

set "PY="
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY ( echo ERROR: Python 3.11 was not found. Install it from python.org first. & exit /b 1 )

if not exist ".venv-build\Scripts\python.exe" (
    echo Creating the build environment...
    %PY% -m venv .venv-build || exit /b 1
)
set "VPY=.venv-build\Scripts\python.exe"
"%VPY%" -m pip install --disable-pip-version-check -r requirements.txt -r requirements-build.txt || ( echo ERROR: pip install failed & exit /b 1 )

if not exist "build\tools\ffmpeg.exe" (
    echo Downloading ffmpeg ^(gyan.dev release essentials^)...
    if not exist build mkdir build
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $m=Get-Content 'ffmpeg.json' -Raw | ConvertFrom-Json; Invoke-WebRequest $m.url -OutFile 'build\ffmpeg.zip'; $h=(Get-FileHash 'build\ffmpeg.zip' -Algorithm SHA256).Hash.ToLower(); if ($h -ne $m.sha256) { Write-Error \"ffmpeg sha256 $h != pinned $($m.sha256)\"; exit 1 }; Expand-Archive 'build\ffmpeg.zip' -DestinationPath 'build\ffmpeg-unzipped' -Force; New-Item -ItemType Directory -Force 'build\tools' | Out-Null; Get-ChildItem 'build\ffmpeg-unzipped' -Recurse -Include ffmpeg.exe,ffprobe.exe,LICENSE,README.txt | Copy-Item -Destination 'build\tools' -Force"
)
if not exist "build\tools\ffmpeg.exe" ( echo ERROR: put ffmpeg.exe and ffprobe.exe in build\tools and run again. & exit /b 1 )
if not exist "build\tools\ffprobe.exe" ( echo ERROR: put ffprobe.exe in build\tools and run again. & exit /b 1 )
if not exist "build\tools\LICENSE" ( echo ERROR: ffmpeg LICENSE missing in build\tools - delete build\tools and rerun to fetch the pinned build. & exit /b 1 )
if not exist "build\tools\README.txt" ( echo ERROR: ffmpeg README.txt missing in build\tools - delete build\tools and rerun. & exit /b 1 )

echo Running the unit tests...
"%VPY%" -m unittest discover -s tests || ( echo ERROR: tests failed, not building. & exit /b 1 )

"%VPY%" -m PyInstaller --noconfirm --clean subflow.spec || ( echo ERROR: PyInstaller failed & exit /b 1 )
if not exist "dist\SubFlow\SubFlow.exe" ( echo ERROR: dist\SubFlow\SubFlow.exe was not produced & exit /b 1 )

where makensis >nul 2>nul
if errorlevel 1 (
    echo NSIS not found: skipping the installer. The app folder is dist\SubFlow
    exit /b 0
)
makensis /DVERSION=%VER% installer.nsi || ( echo ERROR: makensis failed & exit /b 1 )
echo.
echo DONE: dist\SubFlow_Setup_v%VER%.exe
echo Next: sign it ^(signtool^), then test on a clean Windows VM with no Python installed.
exit /b 0
