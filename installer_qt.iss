; Inno Setup script for the SubFlow 4 (Qt UI) one-folder build in dist\SubFlow4.
; Build: ISCC.exe /DMyAppVersion=4.0.0 installer_qt.iss
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

[Setup]
AppId={{9C1B4A2E-5D7F-4E3B-8A61-2F0C7D5B1E44}
AppName=SubFlow 4
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\SubFlow4
DefaultGroupName=SubFlow 4
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=SubFlow4_Setup_v{#MyAppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\SubFlow4.exe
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

[Files]
Source: "dist\SubFlow4\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SubFlow 4"; Filename: "{app}\SubFlow4.exe"
Name: "{autodesktop}\SubFlow 4"; Filename: "{app}\SubFlow4.exe"; Tasks: desktopicon

[Run]
; The right-click entry writes itself through the program, so the registry values
; live in one file (explorer_menu.py) and not in a second copy here.
; --product subflow4: this program owns its own key, so the Tk SubFlow uninstaller
; cannot remove this menu entry and this uninstaller cannot remove the Tk one.
Filename: "{app}\SubFlow4.exe"; Parameters: "--register-shell --product subflow4"; Flags: runhidden
Filename: "{app}\SubFlow4.exe"; Description: "{cm:LaunchProgram,SubFlow 4}"; Flags: nowait postinstall skipifsilent unchecked

[UninstallRun]
Filename: "{app}\SubFlow4.exe"; Parameters: "--unregister-shell --product subflow4"; Flags: runhidden
