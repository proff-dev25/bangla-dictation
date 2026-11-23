[Setup]
AppName=Bangla Voice
AppVersion=1.0
DefaultDirName={autopf}\BanglaVoice
DefaultGroupName=Bangla Voice
OutputBaseFilename=BanglaVoice-Setup
OutputDir=Output
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"
Name: autostart; Description: "Start automatically when Windows starts"

[Files]
Source: "dist\BanglaVoice\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Bangla Voice"; Filename: "{app}\BanglaVoice.exe"
Name: "{autodesktop}\Bangla Voice"; Filename: "{app}\BanglaVoice.exe"; Tasks: desktopicon
Name: "{userstartup}\Bangla Voice"; Filename: "{app}\BanglaVoice.exe"; Tasks: autostart

[Run]
Filename: "{app}\BanglaVoice.exe"; Description: "Launch Bangla Voice"; Flags: nowait postinstall skipifsilent
