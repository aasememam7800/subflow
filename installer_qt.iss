; Sardoon installer (Qt UI) for the one-folder build in dist\Sardoon.
; Build: ISCC.exe /DMyAppVersion=4.1.0 installer_qt.iss
;
; NOT VERIFIED ON WINDOWS. It is written to match installer.nsi (the Tk one) step for step,
; but nobody has run makensis on it yet, and the installer has never been installed on a
; clean Windows machine. Treat the first run as a test, not a release.
;
; Three values below keep the old name on purpose. Each one is what an existing installation
; is recognised by, so changing it turns an upgrade into a second, separate installation:
;
;   AppId              Setup's identity for the installed product. A new GUID installs
;                      beside the old copy instead of replacing it, and leaves two entries
;                      in Settings > Apps.
;   AppMutex           The mutex the running app holds (subflow_update.INSTALL_MUTEX). A
;                      different name means Setup cannot see the app that is already open.
;   DefaultDirName     is NOT kept either: the folder carries the name, and nobody has
;                      an older copy installed, so there is nothing to stay beside.
;   OutputBaseFilename is NOT kept: the installer's file name is the first thing a
;                      person sees, so it carries the new name, and it is the only
;                      name a release carries (see docs/windows-updates.md).
;
; %LOCALAPPDATA%\<product> (settings, presets, models, output) is user data. This installer
; never touches it.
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
DefaultDirName={localappdata}\Programs\{#ProductName}
DefaultGroupName={#ProductName} 4
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename={#ProductName}_Setup_v{#MyAppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#ProductName}.exe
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
Type: files; Name: "{app}\Mihbar4.exe"
; الاختصارات مش هنا: القسم ده بيحاول وما بيقولش لو فشل، والاختصار اللي
; بيفضل بيبقى بيشاور على exe اتشال. المسح بقى في كود المثبّت بمحاولة واحدة
; بتقول بالاسم اتمسح إيه وفشل إيه.
; ومجلد البرنامج الداخلي بيتشال كله: البناء الجديد بيجي بمجموعته، وأي باكدج من
; النسخة القديمة ما بيتشالش بيفضل جنبه بـdist-info بتاعته - والتطبيق بيستورد من
; مجلد مش مطابق للبناء. اتشاف ده على ترقية حقيقية من v4.0.0: httpcore2 وhttpx2
; فضلوا في _internal بعد الترقية. الثمن: لو النسخ وقف في نصه، التطبيق ما بيشتغلش
; لحد ما الإعداد يتشغّل تاني - وده أهون من مجلد نصه من نسختين.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\{#ProductName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#ProductName} 4"; Filename: "{app}\{#ProductName}.exe"
Name: "{autodesktop}\{#ProductName} 4"; Filename: "{app}\{#ProductName}.exe"; Tasks: desktopicon

[Run]
; The right-click entry writes itself through the program, so the registry values
; live in one file (explorer_menu.py) and not in a second copy here.
; --product subflow4: this program owns its own key, so the Tk SubFlow uninstaller
; cannot remove this menu entry and this uninstaller cannot remove the Tk one.
Filename: "{app}\{#ProductName}.exe"; Parameters: "--register-shell --product subflow4"; Flags: runhidden
Filename: "{app}\{#ProductName}.exe"; Description: "{cm:LaunchProgram,{#ProductName} 4}"; Flags: nowait postinstall skipifsilent unchecked; Check: not IsUpgrade

[Code]
{ Three things this installer does that the old one did not, all learned from a
  failed upgrade on 26 December: the previous build's installer launched the old
  exe as its last act, so a second copy started at the user while Setup was
  replacing its files; the old desktop shortcut outlived the exe it points at;
  and the removal of that shortcut was left to the installer's delete list,
  which is best effort and does not log a miss. Stopping the running copy first, removing the
  previous build's shortcuts here where a failure is named, and not launching
  the app during an upgrade are the three halves of that. }

function IsUpgrade(): Boolean;
var
  Previous: String;
begin
  { An installed copy is one whose uninstall key exists, whatever it is called. }
  Result :=
    RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#SetupSetting("AppId")}_is1', 'DisplayVersion', Previous) or
    DirExists(ExpandConstant('{localappdata}\Programs\SubFlow4')) or
    DirExists(ExpandConstant('{localappdata}\Programs\Mihbar4'));
end;

function StopRunningCopies(): String;
var
  ResultCode: Integer;
begin
  Result := '';
  { taskkill is present on every supported Windows and does not need a handle to
    the process. /F because an upgrade must not wait for a window to close, and
    the three names cover the shipped build and both names this one has carried. }
  Exec(ExpandConstant('{sys}\taskkill.exe'),
       '/F /IM Sardoon.exe /IM Mihbar4.exe /IM SubFlow4.exe',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  { 128 means "no such process", which is the normal case and not a failure. }
  if (ResultCode <> 0) and (ResultCode <> 128) then
    Result := 'a running copy could not be closed (taskkill exit code ' + IntToStr(ResultCode) + ')';
end;

function RemoveOldShortcuts(): String;
var
  Folders: TArrayOfString;
  Names: TArrayOfString;
  Folder: String;
  Shortcut: String;
  Removed: String;
  i, j: Integer;
begin
  { The installer's delete list is best effort: Inno does not abort on a delete it could not
    make and does not record one, so a shortcut that survived the upgrade looked
    exactly like one that was removed. This deletes each previous build's
    shortcut once, names the ones it removed in the log, and returns a sentence
    for every one it could not remove - so the install log says what happened
    instead of leaving it to be inferred from what is left on the desktop. }
  SetArrayLength(Folders, 2);
  Folders[0] := ExpandConstant('{autoprograms}');
  Folders[1] := ExpandConstant('{autodesktop}');
  SetArrayLength(Names, 4);
  Names[0] := 'SubFlow 4.lnk';
  Names[1] := 'SubFlow.lnk';
  Names[2] := 'Mihbar 4.lnk';
  Names[3] := 'Mihbar.lnk';
  Removed := '';
  Result := '';
  { بلا Continue: Pascal Script في Inno ما بيعرفهاش في كل النسخ المدعومة،
    والشرط المتداخل بيشتغل في كلها. }
  for i := 0 to GetArrayLength(Folders) - 1 do
  begin
    Folder := Folders[i];
    if Folder <> '' then
    begin
      for j := 0 to GetArrayLength(Names) - 1 do
      begin
        Shortcut := AddBackslash(Folder) + Names[j];
        if FileExists(Shortcut) then
        begin
          if DeleteFile(Shortcut) then
          begin
            if Removed <> '' then
              Removed := Removed + ', ';
            Removed := Removed + Shortcut;
          end
          else
          begin
            if Result <> '' then
              Result := Result + '; ';
            Result := Result + 'the previous build''s shortcut could not be removed: ' + Shortcut;
          end;
        end;
      end;
    end;
  end;
  if Removed <> '' then
    Log('removed the previous build''s shortcuts: ' + Removed)
  else
    Log('no shortcut from a previous build was there to remove');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ShortcutProblem: String;
begin
  Result := StopRunningCopies();
  ShortcutProblem := RemoveOldShortcuts();
  if ShortcutProblem <> '' then
  begin
    if Result <> '' then
      Result := Result + '; ';
    Result := Result + ShortcutProblem;
  end;
end;

[UninstallRun]
Filename: "{app}\{#ProductName}.exe"; Parameters: "--unregister-shell --product subflow4"; Flags: runhidden
