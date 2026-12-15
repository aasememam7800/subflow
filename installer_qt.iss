; Inno Setup script for the SubFlow 4 (Qt UI) one-folder build in dist\SubFlow4.
; Build: ISCC.exe /DMyAppVersion=3.4.36 installer_qt.iss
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
; صفحة الرخصة بتتعرض قبل التسطيب، والنص من LICENSE في الريبو.
LicenseFile=LICENSE
UninstallDisplayIcon={app}\SubFlow4.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\SubFlow4\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; الإشعارات ورخص المكتبات بتتشحن جوّه فولدر البرنامج، جانب التطبيق.
Source: "THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\SubFlow 4"; Filename: "{app}\SubFlow4.exe"
Name: "{autodesktop}\SubFlow 4"; Filename: "{app}\SubFlow4.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SubFlow4.exe"; Description: "{cm:LaunchProgram,SubFlow 4}"; Flags: nowait postinstall skipifsilent
