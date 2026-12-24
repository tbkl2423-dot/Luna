#ifndef MyAppVersion
  #define MyAppVersion "1.1.1"
#endif

[Setup]
AppId={{8B58AFD3-2BD8-4B03-AEB7-16EF5B4C5B54}
AppName=Sona
AppVersion={#MyAppVersion}
AppPublisher=Sona
DefaultDirName={autopf}\Sona
PrivilegesRequired=lowest
DefaultGroupName=Sona
SetupIconFile=..\windows\runner\resources\app_icon.ico
UninstallDisplayIcon={app}\Sona.exe
OutputDir=..\dist
OutputBaseFilename=Sona-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
CloseApplications=yes
RestartApplications=yes
UsePreviousAppDir=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Test launches can create a private WebView2 profile beside the executable.
Source: "..\build\windows\x64\runner\Release\*"; DestDir: "{app}"; Excludes: "\Sona.exe.WebView2,\Sona.exe.WebView2\*,\ytmusic_client.exe,\ytmusic_client.exe.WebView2,\ytmusic_client.exe.WebView2\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Sona"; Filename: "{app}\Sona.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Sona"; Filename: "{app}\Sona.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Sona.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Sona}"; Flags: nowait postinstall skipifsilent
; The updater has already exited, so Restart Manager cannot relaunch it.
Filename: "{app}\Sona.exe"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent; Check: IsSonaUpdate

[Code]
function IsSonaUpdate: Boolean;
begin
  Result := ExpandConstant('{param:SONAUPDATE|0}') = '1';
end;
