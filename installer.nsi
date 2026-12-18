; SubFlow installer for the standalone exe build (dist\SubFlow\*).
; Build: makensis /DVERSION=3.4.35 installer.nsi   (build_exe.bat does this)
Unicode true
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!define APPNAME "SubFlow"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SubFlow"

Name "${APPNAME} ${VERSION}"
OutFile "dist\SubFlow_Setup_v${VERSION}.exe"
; Per-user install: no admin prompt, and the folder is fixed on purpose (no directory page),
; so the uninstaller can never be pointed at a folder that is not ours.
InstallDir "$LOCALAPPDATA\Programs\SubFlow"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show

!include "MUI2.nsh"
!define MUI_ICON "app.ico"
!define MUI_UNICON "app.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\SubFlow.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Arabic"
!insertmacro MUI_LANGUAGE "English"

Function CheckRunning
  retry:
  nsExec::ExecToStack 'cmd /c tasklist /fi "imagename eq SubFlow.exe" | find /i "SubFlow.exe"'
  Pop $0
  ${If} $0 == 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "SubFlow is running. Close it, then press Retry." IDRETRY retry
    Abort
  ${EndIf}
FunctionEnd

Section "Install"
  Call CheckRunning
  SetOutPath "$INSTDIR"
  File /r "dist\SubFlow\*.*"

  ; Clean up the old source-based install (Python + .py files + VBS launcher). Models,
  ; outputs, logs and settings in that folder are user data and are NOT touched.
  Delete "$DESKTOP\SubFlow.lnk"
  Delete "$SMPROGRAMS\SubFlow.lnk"
  Delete "$SMPROGRAMS\SubFlow\SubFlow.lnk"
  Delete "$SMPROGRAMS\SubFlow\Uninstall.lnk"
  RMDir "$SMPROGRAMS\SubFlow"
  Push "$LOCALAPPDATA\SubFlow"
  Call CleanOldSourceInstall

  ; The right-click entry writes itself through the program, so the registry
  ; values live in one file (explorer_menu.py) and not in a second copy here.
  ExecWait '"$INSTDIR\SubFlow.exe" --register-shell'

  CreateShortcut "$DESKTOP\SubFlow.lnk" "$INSTDIR\SubFlow.exe" "" "$INSTDIR\SubFlow.exe" 0
  CreateShortcut "$SMPROGRAMS\SubFlow.lnk" "$INSTDIR\SubFlow.exe" "" "$INSTDIR\SubFlow.exe" 0

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\SubFlow.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
SectionEnd

Function CleanOldSourceInstall
  Pop $1
  Delete "$1\video_clean.py"
  Delete "$1\ui.py"
  Delete "$1\i18n.py"
  Delete "$1\exports.py"
  Delete "$1\subtitles.py"
  Delete "$1\vertical_output.py"
  Delete "$1\translate.py"
  Delete "$1\firstrun.py"
  Delete "$1\bootstrap.py"
  Delete "$1\musicpack.py"
  Delete "$1\lastrun.py"
  Delete "$1\SubFlow.vbs"
  Delete "$1\run.bat"
  Delete "$1\setup.bat"
  Delete "$1\uninstall.bat"
  Delete "$1\check-tools.bat"
  Delete "$1\fix-console-shortcut.bat"
  ; SubFlow 4 files: leaving them behind makes a half-installed app that cannot run
  Delete "$1\engine.py"
  Delete "$1\diag.py"
  Delete "$1\qc.py"
  Delete "$1\report.py"
  Delete "$1\tm.py"
  Delete "$1\lang.json"
  Delete "$1\SubFlow4.bat"
  Delete "$1\subflow_qt_main.py"
  Delete "$1\README_BUILD.md"
  Delete "$1\DECISIONS.md"
  Delete "$1\UNIFIED.md"
  Delete "$1\check_release.py"
  Delete "$1\selftest.py"
  RMDir /r "$1\subflow_qt"
  RMDir /r "$1\tests"
  RMDir /r "$1\screenshots"
  RMDir /r "$1\__pycache__"
  ; Models, packages, output, logs and settings.json are the user's data and stay
FunctionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\SubFlow.exe" --unregister-shell'
  Delete "$DESKTOP\SubFlow.lnk"
  Delete "$SMPROGRAMS\SubFlow.lnk"
  DeleteRegKey HKCU "${UNINSTKEY}"
  RMDir /r "$INSTDIR"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete downloaded models, outputs, logs and settings ($LOCALAPPDATA\SubFlow)?" IDNO keepdata
  RMDir /r "$LOCALAPPDATA\SubFlow"
  keepdata:
SectionEnd
