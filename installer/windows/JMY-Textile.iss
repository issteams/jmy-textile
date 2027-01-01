#define MyAppName "JMY Textile OS"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "JMY Textile"

[Setup]
AppId={{A1E5A7F8-39D7-4D84-A7A1-1C4D4B18C4A1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\JMY Textile OS
DefaultGroupName=JMY Textile OS
OutputDir=..\..\release
OutputBaseFilename=JMY-Textile-OS-Setup-Windows-x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\..\server.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\sync_engine.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\*"; DestDir: "{app}\dist"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\windows\Start-JMY-Textile.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\windows\Run-JMY-Textile-Service.ps1"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\..\windows\Stop-JMY-Textile.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\windows\Stop-JMY-Textile.ps1"; DestDir: "{app}\windows"; Flags: ignoreversion
Source: "..\..\windows\README-WINDOWS.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\JMY Textile OS"; Filename: "{app}\Start-JMY-Textile.bat"; WorkingDir: "{app}"
Name: "{group}\Stop JMY Textile OS"; Filename: "{app}\Stop-JMY-Textile.bat"; WorkingDir: "{app}"
Name: "{autodesktop}\JMY Textile OS"; Filename: "{app}\Start-JMY-Textile.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Run]
Filename: "{app}\Start-JMY-Textile.bat"; Description: "Launch JMY Textile OS"; Flags: postinstall shellexec skipifsilent

[Code]
function InitializeSetup(): Boolean;
var
  ResultCode: Integer;
begin
  if Exec('cmd.exe', '/C where py.exe >nul 2>&1', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0) then
  begin
    Result := True;
    exit;
  end;
  if Exec('cmd.exe', '/C where python.exe >nul 2>&1', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0) then
  begin
    Result := True;
    exit;
  end;
  MsgBox('Python 3.10 or newer is required. Install it from https://www.python.org/downloads/windows/ and run this setup again.', mbError, MB_OK);
  Result := False;
end;
