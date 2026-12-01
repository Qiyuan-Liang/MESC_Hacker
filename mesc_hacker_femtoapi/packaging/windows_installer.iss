; Build Windows.bat supplies the shared software name and release version.
#ifndef AppName
  #error Supply AppName through Build Windows.bat
#endif
#ifndef AppVersion
  #error Supply AppVersion through Build Windows.bat
#endif
#define AppStem AppName + " v" + AppVersion
#define AppExe AppStem + ".exe"

[Setup]
AppId={{B672FCBD-C232-4C4A-A35E-18480A1C3AE7}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\MESC Hacker
DefaultGroupName=MESC Hacker
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist\installer
OutputBaseFilename={#AppStem} Setup
SetupIconFile=..\src\mesc_reader_app\assets\smile.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\{#AppStem}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MESC Hacker"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\MESC Hacker"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch MESC Hacker"; Flags: nowait postinstall skipifsilent
