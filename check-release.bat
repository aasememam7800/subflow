@echo off
setlocal EnableExtensions
REM SubFlow - release check. Reads only, changes nothing.
cd /d "%~dp0"
set "PYEXE="
set "PYARGS="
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
echo ==============================================
echo   SubFlow - release check
echo ==============================================
"%PYEXE%" %PYARGS% "%~dp0check_release.py" --selftest
set "CODE=%errorlevel%"
echo.
if "%CODE%"=="0" (
    echo RESULT: everything passed.
) else (
    echo RESULT: something failed. See the lines marked FAIL above.
)
echo.
pause
exit /b %CODE%
