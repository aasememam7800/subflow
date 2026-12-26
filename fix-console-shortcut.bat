@echo off
setlocal EnableExtensions
title fix the console window
echo ==================================================
echo   Fix the shortcut that opens a black window
echo ==================================================
echo.
for /f "usebackq delims=" %%N in (`python -c "import brand; print(brand.PRODUCT_NAME)"`) do set "APPNAME=%%N"
if not defined APPNAME (
    echo ERROR: could not read the product name from brand.py.
    echo Python 3 is needed: run this from the folder that holds brand.py, with python on PATH.
    exit /b 1
)
set "DEST=%LOCALAPPDATA%\%APPNAME%"
set "VBS=%DEST%\Sardoon.vbs"
if exist "%VBS%" goto usevbs

set "PYW="
for /f "delims=" %%P in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%P"
if defined PYW goto found
for %%D in ("%LOCALAPPDATA%\Programs\Python\Python311" "%LOCALAPPDATA%\Programs\Python\Python312" "%LOCALAPPDATA%\Programs\Python\Python313" "C:\Program Files\Python311" "C:\Python311") do (
  if exist "%%~D\pythonw.exe" set "PYW=%%~D\pythonw.exe"
)
if defined PYW goto found

echo   pythonw.exe was not found on this PC.
echo   Open the folder where python.exe is installed and look for pythonw.exe.
echo.
pause
exit /b 1

:usevbs
echo   Using the silent launcher: %VBS%
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; $dest=Join-Path $env:LOCALAPPDATA $env:APPNAME; $vbs=Join-Path $dest 'Sardoon.vbs'; $dirs=@([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')); foreach($p in $dirs){ if($p){ Get-ChildItem -LiteralPath $p -Filter *.lnk -File -Recurse -ErrorAction SilentlyContinue | ForEach-Object { try { $s=$w.CreateShortcut($_.FullName); $t=$s.TargetPath; $a=$s.Arguments; if(($t -and ($t -like '*SubFlow*' -or $t -like '*VideoClean*')) -or ($a -and $a -like '*SubFlow*')){ Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue } } catch {} } } }; foreach($p in $dirs){ if($p){ $s=$w.CreateShortcut((Join-Path $p ($env:APPNAME + '.lnk'))); $s.TargetPath=(Join-Path $env:SystemRoot 'System32\wscript.exe'); $s.Arguments='"' + $vbs + '"'; $s.WorkingDirectory=$dest; $icon=Join-Path $dest 'app.ico'; if(Test-Path $icon){ $s.IconLocation=$icon }; $s.Save(); Write-Host ('Fixed: ' + (Join-Path $p ($env:APPNAME + '.lnk')) + ' -> wscript.exe') } }"
goto done

:found
echo   Using: %PYW%
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; $dest=Join-Path $env:LOCALAPPDATA $env:APPNAME; $pyw='%PYW%'; $script=Join-Path $dest 'video_clean.py'; $dirs=@([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')); foreach($p in $dirs){ if($p){ Get-ChildItem -LiteralPath $p -Filter *.lnk -File -Recurse -ErrorAction SilentlyContinue | ForEach-Object { try { $s=$w.CreateShortcut($_.FullName); $t=$s.TargetPath; $a=$s.Arguments; if(($t -and ($t -like '*SubFlow*' -or $t -like '*VideoClean*')) -or ($a -and $a -like '*SubFlow*')){ Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue } } catch {} } } }; foreach($p in $dirs){ if($p){ $s=$w.CreateShortcut((Join-Path $p ($env:APPNAME + '.lnk'))); $s.TargetPath=$pyw; $s.Arguments='"' + $script + '"'; $s.WorkingDirectory=$dest; $icon=Join-Path $dest 'app.ico'; if(Test-Path $icon){ $s.IconLocation=$icon }; $s.Save(); Write-Host ('Fixed: ' + (Join-Path $p ($env:APPNAME + '.lnk')) + ' -> ' + $pyw) } }"

:done
echo.
echo   Done. Close this window and open the app from the shortcut.
echo   The shortcut now opens the program with no console window.
echo.
pause
