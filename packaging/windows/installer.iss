; =============================================================================
; Trading Matrix Pro — Inno Setup 6 Windows Installer Script
; Produces: dist\installers\TradingMatrixPro-Setup-Windows-x64.exe
; =============================================================================

#define MyAppName "Trading Matrix Pro"
#define MyAppSlug "TradingMatrixPro"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Trading Matrix Pro"
#define MyAppExeName "TradingMatrixPro.exe"

[Setup]
AppId={{8F4B9A3E-5C71-4D92-B84A-7E21D6C90412}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Install cleanly for standard non-admin users without UAC prompts by default,
; while still offering an Admin/All-Users override dialog if desired.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist\installers
OutputBaseFilename=TradingMatrixPro-Setup-Windows-x64
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoDescription={#MyAppName} Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\TradingMatrixPro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Always clean up ephemeral caches, logs, and WebView cache on uninstall
Type: filesandordirs; Name: "{localappdata}\{#MyAppSlug}\cache"
Type: filesandordirs; Name: "{localappdata}\{#MyAppSlug}\logs"
Type: filesandordirs; Name: "{localappdata}\{#MyAppSlug}\webview"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent()) then
  begin
    DataDir := ExpandConstant('{localappdata}\{#MyAppSlug}\data');
    if DirExists(DataDir) then
    begin
      if MsgBox('Do you also want to remove your saved watchlist, thesis journal, trade history, and AI settings?',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(ExpandConstant('{localappdata}\{#MyAppSlug}'), True, True, True);
      end;
    end
    else
    begin
      RemoveDir(ExpandConstant('{localappdata}\{#MyAppSlug}'));
    end;
  end;
end;
