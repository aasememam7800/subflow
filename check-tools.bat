@echo off
setlocal EnableExtensions
REM SubFlow - check the tools only. This does not reinstall anything.
set "DEST=%~dp0"
if "%DEST:~-1%"=="\" set "DEST=%DEST:~0,-1%"
set "PYEXE="
set "PYARGS="

REM PYEXE is the program, PYARGS is what goes before the script, kept apart
REM so both "py -3.11" and "C:\Program Files\Python311\python.exe" work.
where py >nul 2>nul
if not errorlevel 1 (
    py -3.11 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        set "PYEXE=py"
        set "PYARGS=-3.11"
    )
)
if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYEXE if exist "%ProgramFiles%\Python311\python.exe" set "PYEXE=%ProgramFiles%\Python311\python.exe"

if not defined PYEXE (
    echo.
    echo   Python 3.11 was not found. Run setup.bat first.
    echo.
    pause
    exit /b 1
)

if not exist "%DEST%\bootstrap.py" (
    echo.
    echo   bootstrap.py was not found next to this file.
    echo.
    pause
    exit /b 1
)

echo Checking the tools (this only reads, it installs nothing)...
"%PYEXE%" %PYARGS% "%DEST%\bootstrap.py" --check
echo.
pause
exit /b 0
