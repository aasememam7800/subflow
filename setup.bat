@echo off
setlocal EnableExtensions
set "SRC=%~dp0"
for /f "usebackq delims=" %%N in (`python -c "import brand; print(brand.PRODUCT_NAME)" 2^>nul`) do set "APPNAME=%%N"
if not defined APPNAME ( echo ERROR: the product name could not be read from brand.py & exit /b 1 )
set "DEST=%LOCALAPPDATA%\%APPNAME%"
set "INSTLOG=%DEST%\setup-log.txt"
set "PYEXE="
set "PYARGS="
set "PYFULL="

REM The version is read from the program itself, so it can never drift
set "VER="
for /f "tokens=3" %%V in ('findstr /b /c:"APP_VERSION = " "%SRC%video_clean.py" 2^>nul') do set "VER=%%~V"

echo ==============================================
echo   installer v%VER%
echo ==============================================
echo Source: "%SRC%"
echo Target: "%DEST%"
echo.

REM If this file sits inside the installed program folder, there is nothing to do
for %%A in ("%SRC:~0,-1%") do set "SRCDIR=%%~fA"
if /i "%SRCDIR%"=="%DEST%" (
    echo This folder is the installed program itself: "%DEST%"
    echo There is nothing to install here. Use the zip from Google Drive to update.
    echo.
    pause
    exit /b 0
)

if not exist "%SRC%video_clean.py" (
    echo ERROR: video_clean.py was not found next to setup.bat.
    echo Extract the WHOLE zip into an empty folder first, then run setup.bat from that folder.
    echo.
    pause
    exit /b 1
)

REM If the app is running, the copy can fail and leave old files behind
tasklist /fi "imagename eq pythonw.exe" 2>nul | find /i "pythonw.exe" >nul
if not errorlevel 1 (
    echo WARNING: a Python program is running, and it may be this app ^(pythonw.exe^).
    echo If the app is open, close it, otherwise the files may not be replaced.
    choice /c yn /n /m "Continue anyway? [y/n] "
    if errorlevel 2 exit /b 1
)

if not exist "%DEST%" mkdir "%DEST%"
if not exist "%DEST%" (
    echo ERROR: could not create the target folder.
    pause
    exit /b 1
)
echo setup v%VER% started %DATE% %TIME% > "%INSTLOG%"
echo source: %SRC% >> "%INSTLOG%"
echo target: %DEST% >> "%INSTLOG%"

set "COPYFAIL=0"
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py explorer_menu.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat uninstall.bat app.ico Sardoon.vbs fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt Sardoon.bat subflow_qt_main.py resume_marker.py requirements-win-py311.txt hymt3.json) do (
    if exist "%SRC%%%F" (
        copy /y "%SRC%%%F" "%DEST%\%%F" >nul
        if errorlevel 1 (
            echo   COPY FAILED: %%F
            set "COPYFAIL=1"
        )
    )
)
REM The Qt interface is a folder of modules: copy it when it is there.
if exist "%SRC%subflow_qt" (
    if exist "%DEST%\subflow_qt" rmdir /s /q "%DEST%\subflow_qt"
    xcopy /y /i /e /q "%SRC%subflow_qt" "%DEST%\subflow_qt" >nul
    if errorlevel 1 (
        echo   COPY FAILED: subflow_qt
        set "COPYFAIL=1"
    )
)

if "%COPYFAIL%"=="1" (
    echo.
    echo ERROR: one or more files could not be copied. Close the app and run setup.bat again.
    echo ERROR: one or more files could not be copied. >> "%INSTLOG%"
    pause
    exit /b 1
)

echo Removing the "downloaded from the internet" mark from the copied files...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%DEST%' -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue" >nul 2>nul

echo.
echo Checking copied files:
set "COUNT=0"
set "TOTAL=0"
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py explorer_menu.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat uninstall.bat app.ico Sardoon.vbs fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt Sardoon.bat subflow_qt_main.py resume_marker.py requirements-win-py311.txt hymt3.json) do (
    set /a TOTAL+=1
    if exist "%DEST%\%%F" (
        set /a COUNT+=1
        echo   OK  %%F
    ) else (
        echo   MISSING  %%F
    )
)
echo Files verified: %COUNT% of %TOTAL% required
echo files verified: %COUNT% of %TOTAL% >> "%INSTLOG%"
REM A short copy is a broken install: the app will not start without musicpack.py and lastrun.py diag.py
if not "%COUNT%"=="%TOTAL%" (
    echo.
    echo ERROR: %TOTAL% files should be there and only %COUNT% are.
    echo ERROR: the copy is incomplete, so nothing was installed.
    echo ERROR: files verified %COUNT% of %TOTAL% >> "%INSTLOG%"
    pause
    exit /b 1
)
REM Existence is not enough: a zero-byte file, or an older copy under the same
REM name, passes the check above and leaves the app broken. Compare the bytes.
echo.
echo Checking the copied files match the package:
set "BADCOPY="
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py explorer_menu.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat uninstall.bat app.ico Sardoon.vbs fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt Sardoon.bat subflow_qt_main.py resume_marker.py requirements-win-py311.txt hymt3.json) do for %%D in ("%DEST%\%%F") do if exist "%%~fD" if "%%~zD"=="0" (
    echo   EMPTY      %%F
    set "BADCOPY=1"
)
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py explorer_menu.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat uninstall.bat app.ico Sardoon.vbs fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt Sardoon.bat subflow_qt_main.py resume_marker.py requirements-win-py311.txt hymt3.json) do for %%S in ("%SRC%%%F") do for %%D in ("%DEST%\%%F") do if exist "%%~fS" if exist "%%~fD" if not "%%~zS"=="%%~zD" (
    echo   DIFFERENT  %%F  - %%~zS bytes in the package, %%~zD installed
    set "BADCOPY=1"
)
if defined BADCOPY (
    echo.
    echo ERROR: some files do not match the package - see EMPTY / DIFFERENT above.
    echo ERROR: a copy that landed wrong is not an install, so nothing was installed.
    echo ERROR: the copy does not match the package >> "%INSTLOG%"
    pause
    exit /b 1
)

REM This folder is also the app data folder, so a .py here can be the user's
REM own. Report a module this version does not ship; never delete anything.
echo.
echo Checking for modules this version does not ship:
> "%TEMP%\subflow-known.txt" (
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py explorer_menu.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat uninstall.bat app.ico Sardoon.vbs fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt Sardoon.bat subflow_qt_main.py resume_marker.py requirements-win-py311.txt hymt3.json) do (
    echo %%F
)
)
set "LEFTOVER="
if exist "%DEST%\*.py" for %%F in ("%DEST%\*.py") do findstr /i /x /c:"%%~nxF" "%TEMP%\subflow-known.txt" >nul || (
    echo   LEFTOVER   %%~nxF  - not part of this version, left where it is
    echo leftover: %%~nxF >> "%INSTLOG%"
    set "LEFTOVER=1"
)
if defined LEFTOVER (
    echo.
    echo Those files are not part of this version, so they were left where they are.
    echo If you put them there yourself, ignore this. Otherwise they came from an older install.
    echo leftover files were reported >> "%INSTLOG%"
)
del "%TEMP%\subflow-known.txt" >nul 2>nul

for %%F in ("%DEST%\video_clean.py") do echo Installed video_clean.py: %%~zF bytes  %%~tF

if not exist "%DEST%\video_clean.py" (
    echo.
    echo ERROR: the files were not copied. Nothing was installed.
    echo ERROR: the files were not copied. >> "%INSTLOG%"
    pause
    exit /b 1
)

echo.
echo ==============================================
echo   Step 1 of 2: Python 3.11
echo ==============================================
REM PYEXE is the program, PYARGS is what goes before the script.
REM They are kept apart so "py -3.11" and a path with a space both work.
call :find_python
if defined PYEXE goto havepython

echo Python 3.11 is not installed. Trying winget...
where winget >nul 2>nul
if errorlevel 1 goto nowinget
winget install --id Python.Python.3.11 -e --silent --accept-package-agreements --accept-source-agreements
echo winget exit code: %errorlevel% >> "%INSTLOG%"
call :find_python
if defined PYEXE goto havepython

echo.
echo ERROR: Python 3.11 could not be installed automatically.
echo Install it from https://www.python.org/downloads/windows/
echo (tick "Add python.exe to PATH"), then run setup.bat again.
echo ERROR: python 3.11 missing >> "%INSTLOG%"
pause
exit /b 1

:nowinget
echo.
echo winget is not available on this PC.
echo Install Python 3.11 from https://www.python.org/downloads/windows/
echo then run setup.bat again.
echo ERROR: winget missing and python 3.11 missing >> "%INSTLOG%"
pause
exit /b 1

:havepython
echo Using: %PYEXE% %PYARGS%
REM Store the same path the installer writes, so Sardoon.vbs can find Python
"%PYEXE%" %PYARGS% -c "import sys;print(sys.executable)" > "%TEMP%\sf_pyfull.txt" 2>nul
set /p PYFULL=<"%TEMP%\sf_pyfull.txt"
if defined PYFULL (
    reg add "HKCU\Software\%APPNAME%" /v Python /t REG_SZ /d "%PYFULL%" /f >nul 2>nul
    echo Saved the Python path for the launcher: %PYFULL%
    echo python: %PYFULL% >> "%INSTLOG%"
)

REM قايمة كليك يمين: "استخراج" على أي ملف. HKCU بس، فمفيش سؤال أدمن.
REM الموديول هو اللي بيكتب القيم، عشان مكان واحد بس يعرف شكل الريجستري.
"%PYEXE%" %PYARGS% "%DEST%\explorer_menu.py" --register-shell
echo explorer menu exit code: %errorlevel%
echo explorer menu exit code: %errorlevel% >> "%INSTLOG%"

echo.
echo ==============================================
echo   Step 2 of 2: ffmpeg and Python packages
echo ==============================================
"%PYEXE%" %PYARGS% "%DEST%\bootstrap.py"
set "BOOTCODE=%errorlevel%"
echo.
echo bootstrap exit code: %BOOTCODE%
echo bootstrap exit code: %BOOTCODE% >> "%INSTLOG%"
if not "%BOOTCODE%"=="0" (
    echo.
    echo WARNING: the Python packages did not install completely.
    echo The program will open but transcription may not work.
    echo Look at the messages above, then run setup.bat again.
)

echo.
echo Removing old shortcuts and creating new ones...
for /f "usebackq delims=" %%N in (`python -c "import brand; print(brand.PRODUCT_NAME)"`) do set "APPNAME=%%N"
if not defined APPNAME (
    echo ERROR: could not read the product name from brand.py.
    echo Python 3 is needed: run this from the folder that holds brand.py, with python on PATH.
    exit /b 1
)
REM The old shortcuts lived inside a SubFlow folder, so remove that folder too.
REM Only our own shortcut and our own Start Menu folder. A folder the user
REM happens to have named SubFlow on the Desktop is not ours to delete. The
REM folder name stays because it is where an installed copy already keeps its
REM settings, models and output.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); if($d){ $l=Join-Path $d 'SubFlow.lnk'; if(Test-Path $l){ Remove-Item $l -Force -ErrorAction SilentlyContinue; Write-Host ('Removed old shortcut: ' + $l) } }; $s=[Environment]::GetFolderPath('Programs'); if($s){ $sub=Join-Path $s 'SubFlow'; if(Test-Path $sub){ Remove-Item $sub -Recurse -Force -ErrorAction SilentlyContinue; Write-Host ('Removed old start-menu folder: ' + $sub) } }"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; $dest=Join-Path $env:LOCALAPPDATA $env:APPNAME; $vbs=Join-Path $dest 'Sardoon.vbs'; $dirs=@([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')); foreach($p in $dirs){ if($p){ Get-ChildItem -LiteralPath $p -Filter *.lnk -File -Recurse -ErrorAction SilentlyContinue | ForEach-Object { try { $sc=$w.CreateShortcut($_.FullName); $t=$sc.TargetPath; $a=$sc.Arguments; if(($t -and ($t -like '*SubFlow*' -or $t -like '*VideoClean*')) -or ($a -and $a -like '*SubFlow*')){ Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue } } catch {} } } }; foreach($p in $dirs){ if($p){ $sc=$w.CreateShortcut((Join-Path $p ($env:APPNAME + '.lnk'))); if (Test-Path $vbs) { $sc.TargetPath=(Join-Path $env:SystemRoot 'System32\wscript.exe'); $sc.Arguments='"' + $vbs + '"' } else { $sc.TargetPath=(Join-Path $dest 'run.bat') }; $sc.WorkingDirectory=$dest; $icon=Join-Path $dest 'app.ico'; if(Test-Path $icon){ $sc.IconLocation=$icon } else { $sc.IconLocation='%SystemRoot%\System32\shell32.dll,137' }; $sc.Save(); Write-Host ('Shortcut: ' + (Join-Path $p ($env:APPNAME + '.lnk')) + ' -> ' + $sc.TargetPath) } }"

echo.
echo ==============================================
echo   Done
echo ==============================================
echo installed v%VER% in:
echo   "%DEST%"
echo The shortcut runs this file (no black window):
echo   "%DEST%\Sardoon.vbs"
echo Settings, logs and output are saved in the same folder.
echo Full install log: "%INSTLOG%"
echo install finished %DATE% %TIME% >> "%INSTLOG%"
pause
exit /b 0

REM ------------------------------------------------------------
:find_python
set "PYEXE="
set "PYARGS="
where py >nul 2>nul
if not errorlevel 1 (
    py -3.11 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        set "PYEXE=py"
        set "PYARGS=-3.11"
        exit /b 0
    )
)
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    set "PYARGS="
    exit /b 0
)
if exist "%ProgramFiles%\Python311\python.exe" (
    set "PYEXE=%ProgramFiles%\Python311\python.exe"
    set "PYARGS="
    exit /b 0
)
exit /b 0
