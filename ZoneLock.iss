#define MyAppName "ZoneLock"
#define MyAppVersion "3.2"
#define MyAppExeName "ZoneLock.exe"
#ifndef SourceDir
  #define SourceDir "dist\ZoneLock"
#endif
#ifndef OutputDirPath
  #define OutputDirPath "..\Setup\App\ZoneLock"
#endif

[Setup]
AppId={{7B4E2D91-8A4C-4F6E-9B12-5D3A8C1E9042}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir={#OutputDirPath}
OutputBaseFilename=ZoneLock_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
AppMutex=ZoneLock_SingleInstance_Mutex_v1
#ifexist "app.ico"
SetupIconFile=app.ico
#endif
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"
Name: "autostart"; Description: "Start ZoneLock minimized with Windows"; GroupDescription: "Startup:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "ZoneLock"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--install-autostart"; Flags: runhidden waituntilterminated shellexec; Tasks: autostart
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent shellexec runascurrentuser

[UninstallRun]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--uninstall-autostart"; Flags: runhidden waituntilterminated shellexec; RunOnceId: "RemoveZoneLockAutostart"
