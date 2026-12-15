@echo off
setlocal EnableExtensions
REM EXPERIMENTAL: builds the PySide6 UI (SubFlow4). The stable Tk build is build_exe.bat.
cd /d "%~dp0"
if not exist ".venv-build\Scripts\python.exe" ( echo Run build_exe.bat once first to create .venv-build & exit /b 1 )
set "VPY=.venv-build\Scripts\python.exe"
"%VPY%" -m pip install --disable-pip-version-check -r requirements-qt.txt -r requirements-build.txt || exit /b 1
if not exist "build\tools\ffmpeg.exe" ( echo ERROR: build\tools\ffmpeg.exe missing - run build_exe.bat first & exit /b 1 )
"%VPY%" -m unittest discover -s tests || ( echo ERROR: tests failed, not building. & exit /b 1 )
"%VPY%" -m PyInstaller --noconfirm --clean subflow_qt.spec || exit /b 1
if not exist "dist\SubFlow4\SubFlow4.exe" ( echo ERROR: dist\SubFlow4\SubFlow4.exe was not produced & exit /b 1 )
echo DONE: dist\SubFlow4\SubFlow4.exe  ^(test on a clean Windows machine before anything else^)
exit /b 0
