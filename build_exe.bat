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

if not exist "ffmpeg.json" (
    echo ERROR: ffmpeg.json pin manifest is missing.
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$pin=Get-Content 'ffmpeg.json' -Raw | ConvertFrom-Json; $marker='build\tools\ffmpeg.pin'; if ((Test-Path 'build\tools\ffmpeg.exe') -and (Test-Path 'build\tools\ffprobe.exe') -and (Test-Path 'build\tools\LICENSE') -and (Test-Path 'build\tools\README.txt') -and (Test-Path $marker) -and ((Get-Content $marker -Raw).Trim().ToLower() -eq ([string]$pin.sha256).ToLower())) { exit 0 } else { exit 1 }"
if not errorlevel 1 goto ffmpeg_ready
(
    echo Downloading pinned ffmpeg ^(gyan.dev 9.1 essentials^)...
    if not exist build mkdir build
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $pin=Get-Content 'ffmpeg.json' -Raw | ConvertFrom-Json; if (-not $pin.version -or -not $pin.sha256 -or $pin.sha256 -notmatch '^[0-9a-fA-F]{64}$') { Write-Error 'ffmpeg.json is missing a valid version or SHA-256'; exit 1 }; $url='https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-' + [string]$pin.version + '-essentials_build.zip'; $archive='build\ffmpeg.zip'; $extract='build\ffmpeg-unzipped'; Invoke-WebRequest -Uri $url -OutFile $archive -UseBasicParsing; $actual=(Get-FileHash $archive -Algorithm SHA256).Hash.ToLower(); if ($actual -ne ([string]$pin.sha256).ToLower()) { Write-Error 'ffmpeg sha256 mismatch'; exit 1 }; if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }; Expand-Archive -Path $archive -DestinationPath $extract -Force; $ffmpeg=Get-ChildItem $extract -Recurse -Filter ffmpeg.exe | Select-Object -First 1; $ffprobe=Get-ChildItem $extract -Recurse -Filter ffprobe.exe | Select-Object -First 1; $license=Get-ChildItem $extract -Recurse -Filter LICENSE | Select-Object -First 1; $readme=Get-ChildItem $extract -Recurse -Filter README.txt | Select-Object -First 1; if (-not $ffmpeg -or -not $ffprobe -or -not $license -or -not $readme) { Write-Error 'ffmpeg archive missing ffmpeg.exe/ffprobe.exe/LICENSE/README.txt'; exit 1 }; New-Item -ItemType Directory -Force -Path 'build\tools' | Out-Null; Copy-Item $ffmpeg.FullName 'build\tools\ffmpeg.exe' -Force; Copy-Item $ffprobe.FullName 'build\tools\ffprobe.exe' -Force; Copy-Item $license.FullName 'build\tools\LICENSE' -Force; Copy-Item $readme.FullName 'build\tools\README.txt' -Force; Set-Content -Path 'build\tools\ffmpeg.pin' -Value ([string]$pin.sha256).ToLower() -NoNewline; Remove-Item $archive,$extract -Recurse -Force"
    if errorlevel 1 ( echo ERROR: ffmpeg download, SHA-256 check or extraction failed. & exit /b 1 )
)
:ffmpeg_ready
if not exist "build\tools\ffmpeg.exe" ( echo ERROR: put ffmpeg.exe and ffprobe.exe in build\tools and run again. & exit /b 1 )
if not exist "build\tools\ffprobe.exe" ( echo ERROR: put ffprobe.exe in build\tools and run again. & exit /b 1 )
if not exist "build\tools\LICENSE" ( echo ERROR: FFmpeg LICENSE is missing in build\tools. & exit /b 1 )
if not exist "build\tools\README.txt" ( echo ERROR: FFmpeg README.txt is missing in build\tools. & exit /b 1 )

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
