@echo off
setlocal
for /f "delims=" %%D in ('python -c "import brand; print(brand.PRODUCT_NAME)" 2^>nul') do set "NAME=%%D"
if not defined NAME ( echo ERROR: the product name could not be read & exit /b 1 )
set "DEST=%LOCALAPPDATA%\%NAME%"

echo ==============================================
echo   uninstall
echo ==============================================
echo This removes the program from: "%DEST%"
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "foreach($p in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))){ if($p){ $f=Join-Path $p 'Mihbar.lnk'; if(Test-Path $f){ Remove-Item $f -Force; Write-Host ('Removed shortcut: ' + $f) } } }"
REM The old NSIS installer put its shortcuts inside a SubFlow folder, so remove that too,
REM and the shortcut the previous build created under the old name.
REM The Start Menu folder is ours, so it goes. A folder called SubFlow on the
REM Desktop may be the user's own, so only our shortcut is deleted there.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[Environment]::GetFolderPath('Programs'); if($s){ $sub=Join-Path $s 'SubFlow'; if(Test-Path $sub){ Remove-Item $sub -Recurse -Force -ErrorAction SilentlyContinue; Write-Host ('Removed start-menu folder: ' + $sub) } }"

REM قايمة كليك يمين بتاعتنا، فبتمشي مع البرنامج: خيار ميت على كل ملف أسوأ من مفيش خيار
REM المفتاح ده بتاع SubFlow (Tk) وبس. SubFlow 4 بيكتب مفتاحه هو (SubFlow4) وبيمسحه
REM uninstaller بتاعه، فالبرنامجين مش بيشيلوا قايمة بعض.
REM وPYEXE مش موجود هنا: setup.bat بيحطه في العملية بتاعته بس. من غير ما ندوّر عليه
REM هنا، السطر بيتحوّل لـ"" "..." --unregister-shell وبيموت في صمت - والمفتاح بيفضل
REM في الريجستري وهو بيشاور على برنامج اتشال.
REM كل سطر لوحده، ومفيش قوسين حواليهم: cmd.exe بيوسّع %PYEXE% و%PYARGS% و
REM %errorlevel% وقت ما بيقرا البلوك، قبل ما call :find_python تشتغل. جوّه بلوك
REM واحد، الشرط بيبقى صح والتنفيذ اتبنى بمتغير فاضي - وده اللي كان بيخلي المفتاح
REM يفضل في الريجستري والرسالة تقول إنه اتشال.
if not exist "%DEST%\explorer_menu.py" goto :menu_done
call :find_python
if not defined PYEXE goto :menu_no_python
"%PYEXE%" %PYARGS% "%DEST%\explorer_menu.py" --unregister-shell
echo Removed the right-click menu entry (exit code %errorlevel%)
goto :menu_done
:menu_no_python
echo WARNING: Python was not found, so the right-click menu entry could not be removed.
echo If it is still there, remove it by hand: HKEY_CURRENT_USER\Software\Classes\*\shell
:menu_done

if not exist "%DEST%" (
    echo The program folder was not found. Nothing to remove.
    pause
    exit /b 0
)

if not exist "%DEST%\output" goto removeall
choice /c yn /n /m "Keep your output files (subtitles and videos)? [y/n] "
if errorlevel 2 goto removeall

set "KEEP=%USERPROFILE%\Desktop\output"
if exist "%KEEP%" set "KEEP=%USERPROFILE%\Desktop\output-%RANDOM%"
echo Moving your files to: "%KEEP%"
move "%DEST%\output" "%KEEP%" >nul
echo move exit code: %errorlevel%
if exist "%DEST%\output" (
    echo.
    echo WARNING: could not move the output folder, so nothing was deleted.
    echo Close any program using those files, then run uninstall.bat again.
    pause
    exit /b 1
)
echo Your files are safe in: "%KEEP%"

:removeall
cd /d "%TEMP%"
REM Files are deleted one by one like the installer does it, never the whole
REM folder in one blow: settings.json, the models and the logs may matter to the user.
set "DELFAIL=0"
if exist "%DEST%\subflow_qt" rmdir /s /q "%DEST%\subflow_qt"
for %%F in (video_clean.py brand.py ui.py i18n.py exports.py subtitles.py ass_writer.py translate.py editor_document.py firstrun.py bootstrap.py musicpack.py childproc.py lastrun.py diag.py events.py engine.py engine_resilience.py hymt3.py qc.py report.py tm.py glossary_tm.py updates.py subflow_update.py explorer_menu.py engine_api.py job_queue.py project_controller.py project_session.py project_store.py project_writer.py tk_project_adapter.py translation_qa.py delivery_qa.py vertical_output.py memory_io.py atomic_write.py export_destination.py project_memory.py project_translation_memory.py documents.py text_translate.py tighten.py project.py langs.py filestate.py lang.json run.bat setup.bat app.ico Sardoon.vbs Sardoon.bat subflow_qt_main.py fix-console-shortcut.bat check-tools.bat check-release.bat check_release.py selftest.py e2e_smoke.py README.txt setup-log.txt startup-error.txt Uninstall.exe resume_marker.py requirements-win-py311.txt hymt3.json) do (
    if exist "%DEST%\%%F" (
        del /q "%DEST%\%%F" >nul 2>nul
        if exist "%DEST%\%%F" (
            echo   COULD NOT DELETE: %%F
            set "DELFAIL=1"
        )
    )
)
if exist "%DEST%\__pycache__" rmdir /s /q "%DEST%\__pycache__" >nul 2>nul

echo.
echo Your models, settings and logs are in "%DEST%".
choice /c yn /n /m "Delete them too? Press y to delete, n to keep. Nothing is deleted without y. [y/n] "
if errorlevel 2 goto keep_data
if errorlevel 1 goto delete_data
goto keep_data

:delete_data
rmdir /s /q "%DEST%\models" >nul 2>nul
rmdir /s /q "%DEST%\packages" >nul 2>nul
rmdir /s /q "%DEST%\work" >nul 2>nul
rmdir /s /q "%DEST%\logs" >nul 2>nul
del /q "%DEST%\settings.json" >nul 2>nul
echo Your models, settings and logs were deleted.
set "DELETED_DATA=1"
goto after_data

:keep_data
echo Your models, settings and logs were kept in "%DEST%".
set "DELETED_DATA=0"

:after_data
REM The folder goes only if it is empty at the end (we never delete the user's files).
REM If the user asked for their data to go and something is still here, say so and
REM name it: a script that prints "removed" over a folder it left behind is worse
REM than one that fails loudly. uninstall.bat itself is excluded - it deletes
REM itself below, after this line.
rmdir "%DEST%" >nul 2>nul
if "%DELETED_DATA%"=="1" if exist "%DEST%" (
    echo.
    echo WARNING: these files are still in "%DEST%":
    for %%F in ("%DEST%\*") do if /i not "%%~nxF"=="uninstall.bat" echo   %%~nxF
)
REM Without this a dead entry stays in Settings > Apps
reg delete "HKCU\Software\SubFlow" /f >nul 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\SubFlow" /f >nul 2>nul
if "%DELFAIL%"=="1" (
    echo.
    echo WARNING: some program files could not be deleted. Close the program and try again.
    pause
    exit /b 1
)
echo.
if exist "%DEST%\output" (
    echo Done. The program was removed, and your output folder was kept here:
    echo   "%DEST%\output"
    echo You can move it wherever you like and delete this folder yourself.
) else (
    echo Done. The program was removed.
)
pause
REM The script deletes itself last, after everything else is done
(goto) 2>nul & del "%~f0"

REM ------------------------------------------------------------
:find_python
REM نفس اللي في setup.bat: الإزالة بتشتغل لوحدها، فبتدوّر على البايثون بنفسها بدل
REM ما تعتمد على متغير من عملية تانية.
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
    exit /b 0
)
if exist "%ProgramFiles%\Python311\python.exe" (
    set "PYEXE=%ProgramFiles%\Python311\python.exe"
    exit /b 0
)
exit /b 0
