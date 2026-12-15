@echo off
setlocal EnableExtensions
REM SubFlow 4 - the Qt interface, running on the same engine as SubFlow (Tk).
REM It needs PySide6 once:  pip install PySide6==6.12.1
cd /d "%~dp0"

set "PY="
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY ( echo Python 3.11 was not found. Install it from python.org first. & pause & exit /b 1 )

%PY% -c "import PySide6" >nul 2>&1
if errorlevel 1 (
    echo.
    echo SubFlow 4 needs PySide6 one time:
    echo     %PY% -m pip install PySide6==6.12.1
    echo.
    echo The normal SubFlow window does not need it and still works.
    pause
    exit /b 1
)

REM نفس المفسّر اللي فحص PySide6 هو اللي بيشغّل البرنامج: pythonw اللي جانب sys.executable.
REM قبل كده كان بيشغّل pythonw.exe من الـPATH، فلو الـPATH بيشاور على نسخة تانية الفحص
REM ينجح والتشغيل يموت من غير أي رسالة (مفيش كونسول تحت pythonw).
set "PYW="
for /f "usebackq delims=" %%P in (`%PY% -c "import os,sys;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"`) do set "PYW=%%P"
if defined PYW if not exist "%PYW%" set "PYW="
if defined PYW (
    start "" "%PYW%" subflow_qt_main.py
) else (
    start "" %PY% subflow_qt_main.py
)
exit /b 0
