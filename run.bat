@echo off
REM ============================================================
REM FALLBACK LAUNCHER ONLY.
REM The normal SubFlow shortcut opens the app with pythonw.exe and
REM shows no console window. Use this file only if the shortcut is
REM missing or broken.
REM ============================================================
cd /d "%~dp0"
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3.11 "video_clean.py"
    exit /b 0
)
where pythonw >nul 2>nul
if errorlevel 1 (
    echo.
    echo   SubFlow needs Python 3.11, and pythonw was not found.
    echo   Install Python 3.11 from python.org, tick "Add python.exe to PATH",
    echo   then run setup.bat again.
    echo.
    pause
    exit /b 1
)
start "" pythonw "video_clean.py"
exit /b 0
