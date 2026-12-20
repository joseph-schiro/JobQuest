; JobQuest installer (Inno Setup 6.7+). Build with build-installer.bat, which builds the app,
; generates the artwork (make_assets.py) and passes /DAppVersion.
;
; Per-user install: no admin rights, lives in %LOCALAPPDATA%\Programs\JobQuest. User data stays
; in %LOCALAPPDATA%\JobQuest, so upgrades and reinstalls never touch it.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "JobQuest"
#define AppExe "JobQuest.exe"
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"

[Setup]
; Never change AppId: it's how a newer installer recognizes (and upgrades) an existing install.
AppId={{C3158F29-90DA-4D05-B5E1-05B62EB53256}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
AppComments=Your job hunt, as an adventure.
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
; Inno skips the Welcome page by default; JobQuest's has the artwork and the greeting.
DisableWelcomePage=no
DisableDirPage=auto
PrivilegesRequired=lowest
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=JobQuest-Setup-{#AppVersion}
SetupIconFile=assets\jobquest.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
; Upgrading while JobQuest runs: close it first (it's a tray app, so there's no window to close).
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=no
; Dark, to match the app. The artwork comes in several sizes; Setup picks the best one for the
; screen's scaling so nothing looks blurry.
WizardStyle=modern dark includetitlebar hidebevels
WizardImageFile=assets\panel-202x386.png,assets\panel-269x515.png,assets\panel-336x643.png,assets\panel-430x824.png,assets\panel-534x1022.png
WizardSmallImageFile=assets\badge-58.png,assets\badge-77.png,assets\badge-97.png,assets\badge-124.png,assets\badge-159.png
WizardBackImageFile=assets\back-596x432.png,assets\back-796x576.png,assets\back-994x720.png,assets\back-1272x922.png,assets\back-1630x1148.png

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel1=Welcome, adventurer.
WelcomeLabel2=This will install [name/ver] on your computer.%n%nJobQuest quietly scouts job boards from your system tray, checks every posting for fit and legitimacy, and turns the hunt into a game you can actually stick with.%n%nNo administrator rights are needed.
FinishedHeadingLabel=Your quest begins
FinishedLabel=[name] is installed. When it opens, it will help you set up AI on this PC and build your character sheet from your resume.
FinishedLabelNoIcons=[name] is installed. When it opens, it will help you set up AI on this PC and build your character sheet from your resume.
WizardSelectTasks=Your options
SelectTasksDesc=Shortcuts and startup
SelectTasksLabel2=Choose how [name] fits into your day. You can change the startup option later in JobQuest's Settings.

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "&Start JobQuest when I sign in (it runs quietly in the tray)"; GroupDescription: "Startup:"

[InstallDelete]
; Clear out the previous version's bundled libraries so an upgrade never mixes old and new files.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\JobQuest\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "Your job hunt, as an adventure"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "Your job hunt, as an adventure"; Tasks: desktopicon

[Registry]
; Same value the app's own "Start JobQuest when I log in" setting uses, so the two stay in sync.
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"" --no-browser"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName} now"; Flags: nowait postinstall skipifsilent
; An in-app update runs this installer silently: start JobQuest again once it's done.
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser skipifnotsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "StopJobQuest"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  { Unticking "Start when I sign in" on a reinstall should turn it off, not leave the old setting. }
  if (CurStep = ssPostInstall) and not WizardIsTaskSelected('startup') then
    RegDeleteValue(HKEY_CURRENT_USER, '{#RunKey}', '{#AppName}');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { Also covers start-at-login switched on from inside the app rather than by this installer. }
    RegDeleteValue(HKEY_CURRENT_USER, '{#RunKey}', '{#AppName}');
    DataDir := ExpandConstant('{localappdata}\{#AppName}');
    if DirExists(DataDir) and not UninstallSilent then
      if MsgBox('Also delete your JobQuest data?' + #13#10#13#10 +
                'This removes your character sheet, saved jobs, cover letters and progress from this PC. ' +
                'Choose No to keep them in case you reinstall later.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
