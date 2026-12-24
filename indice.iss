; Inno Setup script for the Indice Windows installer.
;   iscc /DAppVersion=0.3.6 indice.iss   ->   dist\Indice-Setup.exe
; Per-user install (no admin). The user's own data lives in Documents\Indice and is
; never written to or removed by the installer or uninstaller.

#ifndef AppVersion
#define AppVersion "0.0.0"
#endif

[Setup]
AppName=Indice
AppVersion={#AppVersion}
AppPublisher=The Day Info
DefaultDirName={localappdata}\Programs\Indice
DefaultGroupName=Indice
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Indice-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The PyInstaller onedir output (dist\Indice\) goes under {app}.
Source: "dist\Indice\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Indice"; Filename: "{app}\Indice.exe"
Name: "{autodesktop}\Indice"; Filename: "{app}\Indice.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Indice.exe"; Description: "{cm:LaunchProgram,Indice}"; Flags: nowait postinstall skipifsilent

; No [UninstallDelete]: uninstall removes only {app}, never the user's Documents\Indice data.
