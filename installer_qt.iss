; Mihbar 4 installer (Qt UI) for the one-folder build in dist\Mihbar4.
; Build: ISCC.exe /DMyAppVersion=4.1.0 installer_qt.iss
;
; NOT VERIFIED ON WINDOWS. It is written to match installer.nsi (the Tk one) step for step,
; but nobody has run makensis on it yet, and the installer has never been installed on a
; clean Windows machine. Treat the first run as a test, not a release.
;
; Four values below keep the old name on purpose. Each one is what an existing installation
; is recognised by, so changing it turns an upgrade into a second, separate installation:
;
;   AppId              Setup's identity for the installed product. A new GUID installs
;                      beside the old copy instead of replacing it, and leaves two entries
;                      in Settings > Apps.
;   AppMutex           The mutex the running app holds (subflow_update.INSTALL_MUTEX). A
;                      different name means Setup cannot see the app that is already open.
;   DefaultDirName     Where the previous build already put the program files. Setup reuses
;                      the existing folder on upgrade, so renaming this would only move new
;                      installs away from upgraded ones.
;   OutputBaseFilename is NOT kept: the installer's file name is the first thing a
;                      person sees, so it carries the new name. An existing copy's
;                      updater only knows the old one, so the transition release also
;                      ships the same bytes as SubFlow4_Setup_vX.Y.Z.exe (see
;                      subflow_update.LEGACY_ASSET_NAMES and docs/windows-updates.md).
;
; %LOCALAPPDATA%\SubFlow (settings, presets, models, output) is user data. This installer
; never touches it, under either name.
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#ifndef ProductName
  #error ProductName is not defined: build with /DProductName=<brand.PRODUCT_NAME>
#endif

[Setup]
AppId={{9C1B4A2E-5D7F-4E3B-8A61-2F0C7D5B1E44}
AppName={#ProductName} 4
AppVersion={#MyAppVersion}
; The installer exe's own version resource. Inno writes 0.0.0.0 when these are
; not set, so the version read back out of the installer is a constant that says
; nothing about the build - and a check that only asks "is it empty?" passes on
; it. Both fields, because they are the same omission one line apart.
VersionInfoVersion={#MyAppVersion}
VersionInfoProductVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\SubFlow4
DefaultGroupName={#ProductName} 4
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Mihbar4_Setup_v{#MyAppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\Mihbar4.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
; Protect current builds via the mutex and older builds via Restart Manager.
; Never force-close an app or restart apps at the end of Setup.
AppMutex=SubFlow4_Running_9C1B4A2E
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; An upgrade installs in place (the AppId and the folder are unchanged), so anything the
; previous build left has to be removed here or it outlives the exe it points at.
;
; Setup does replay the previous uninstall log, which removes what that log recorded. This
; does not rely on it: a lost or partial log, or an installation made by the NSIS script,
; would leave the old exe and both old shortcuts behind, and the shortcuts would open
; nothing because the exe is deleted on the next line.
Type: files; Name: "{app}\SubFlow4.exe"
Type: files; Name: "{autoprograms}\SubFlow 4.lnk"
Type: files; Name: "{autodesktop}\SubFlow 4.lnk"
Type: files; Name: "{autoprograms}\Mihbar 4.lnk"
Type: files; Name: "{autodesktop}\Mihbar 4.lnk"
Type: files; Name: "{autodesktop}\SubFlow 4.lnk"
; ومجلد البرنامج الداخلي بيتشال كله: البناء الجديد بيجي بمجموعته، وأي باكدج من
; النسخة القديمة ما بيتشالش بيفضل جنبه بـdist-info بتاعته - والتطبيق بيستورد من
; مجلد مش مطابق للبناء. اتشاف ده على ترقية حقيقية من v4.0.0: httpcore2 وhttpx2
; فضلوا في _internal بعد الترقية. الثمن: لو النسخ وقف في نصه، التطبيق ما بيشتغلش
; لحد ما الإعداد يتشغّل تاني - وده أهون من مجلد نصه من نسختين.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Mihbar4\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#ProductName} 4"; Filename: "{app}\Mihbar4.exe"
Name: "{autodesktop}\{#ProductName} 4"; Filename: "{app}\Mihbar4.exe"; Tasks: desktopicon

[Run]
; The right-click entry writes itself through the program, so the registry values
; live in one file (explorer_menu.py) and not in a second copy here.
; --product subflow4: this program owns its own key, so the Tk SubFlow uninstaller
; cannot remove this menu entry and this uninstaller cannot remove the Tk one.
Filename: "{app}\Mihbar4.exe"; Parameters: "--register-shell --product subflow4"; Flags: runhidden
Filename: "{app}\Mihbar4.exe"; Description: "{cm:LaunchProgram,{#ProductName} 4}"; Flags: nowait postinstall skipifsilent unchecked

[UninstallRun]
Filename: "{app}\Mihbar4.exe"; Parameters: "--unregister-shell --product subflow4"; Flags: runhidden
