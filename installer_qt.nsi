; Sardoon installer (Qt UI) for the onedir build in dist\Sardoon\*.
; Build: makensis /DVERSION=4.0.0 installer_qt.nsi   (after build_qt_exe.bat)
;
; NOT VERIFIED ON WINDOWS. It is written to match installer.nsi (the Tk one) step for step,
; but nobody has run makensis on it yet, and the installer has never been installed on a
; clean Windows machine. Treat the first run as a test, not a release.
;
; Separate install folder and separate uninstall key on purpose: this build and the stable
; the Tk build can sit side by side. Only one of them runs at a time, because the engine
; takes the same single-instance lock.
Unicode true
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!ifndef PRODUCTNAME
  !error "PRODUCTNAME is not defined: build with /DPRODUCTNAME=<brand.PRODUCT_NAME>"
!endif
!define APPNAME "${PRODUCTNAME} 4"
!define EXENAME "${PRODUCTNAME}.exe"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SubFlow4"

Name "${APPNAME} ${VERSION}"
OutFile "dist\${PRODUCTNAME}_Setup_v${VERSION}.exe"
; Per-user install: no admin prompt, and the folder is fixed on purpose (no directory page),
; so the uninstaller can never be pointed at a folder that is not ours.
InstallDir "$LOCALAPPDATA\Programs\${PRODUCTNAME}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show

!include "MUI2.nsh"
!define MUI_ICON "app.ico"
!define MUI_UNICON "app.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXENAME}"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Arabic"
!insertmacro MUI_LANGUAGE "English"

Function CheckRunning
  retry:
  nsExec::ExecToStack 'cmd /c tasklist /fi "imagename eq ${EXENAME}" | find /i "${EXENAME}"'
  Pop $0
  ${If} $0 == 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${APPNAME} is running. Close it, then press Retry." IDRETRY retry
    Abort
  ${EndIf}
FunctionEnd

Section "Install"
  Call CheckRunning
  SetOutPath "$INSTDIR"
  ; the previous build's exe, in the same folder
  Delete "$INSTDIR\SubFlow4.exe"
  File /r "dist\${PRODUCTNAME}\*.*"

  ; The right-click entry writes itself through the program, so the registry
  ; values live in one file (explorer_menu.py) and not in a second copy here.
  ; --product subflow4: this program owns its own key, so uninstalling the Tk
  ; SubFlow never removes this menu entry and the other way round.
  ExecWait '"$INSTDIR\${EXENAME}" --register-shell --product subflow4'

  ; The previous build's shortcuts point at the exe deleted a few lines up. NSIS does not
  ; track them across versions, so they are removed here rather than only in Uninstall.
  ; كل جيل قبل الحالي، عند التركيب: الاختصار القديم بيشاور على exe اتمسح.
  Delete "$DESKTOP\SubFlow 4.lnk"
  Delete "$DESKTOP\Mihbar 4.lnk"
  Delete "$SMPROGRAMS\SubFlow 4.lnk"
  Delete "$SMPROGRAMS\Mihbar 4.lnk"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXENAME}" "" "$INSTDIR\${EXENAME}" 0
  CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\${EXENAME}" "" "$INSTDIR\${EXENAME}" 0

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\${EXENAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\${EXENAME}" --unregister-shell --product subflow4'
  Delete "$DESKTOP\SubFlow 4.lnk"
  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\SubFlow 4.lnk"
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  DeleteRegKey HKCU "${UNINSTKEY}"
  RMDir /r "$INSTDIR"
  ; %LOCALAPPDATA%\SubFlow is NOT touched from here: it holds the Tk app's models, settings and
  ; output too. Uninstalling this build must never offer to delete the other app's data.
  ; The Tk uninstaller (uninstall.bat) asks about that folder; this one leaves it alone.
SectionEnd
