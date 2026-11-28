[Setup]
AppId={{8F4E2A91-6C3D-4B18-9E72-5A1D3F8C0B44}
AppName=SonicBridge Audio Router
AppVersion=1.0.0
AppPublisher=SonicBridge
DefaultDirName={autopf}\SonicBridge
DefaultGroupName=SonicBridge
AllowNoIcons=yes
PrivilegesRequired=admin
OutputDir=installer_output
OutputBaseFilename=SonicBridge_Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\SonicBridge.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "drivers\*"; DestDir: "{app}\drivers"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SonicBridge"; Filename: "{app}\SonicBridge.exe"
Name: "{autodesktop}\SonicBridge"; Filename: "{app}\SonicBridge.exe"; Tasks: desktopicon

[Run]
; Silently install the VB-CABLE virtual audio driver and create the virtual device node
Filename: "{app}\drivers\VBCABLE_Setup_x64.exe"; Parameters: "-i -h"; StatusMsg: "Installing Virtual Audio Cable driver..."; Flags: runhidden waituntilterminated
; Launch SonicBridge after installation finishes
Filename: "{app}\SonicBridge.exe"; Description: "Launch SonicBridge"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Cleanly remove the virtual audio driver if the user uninstalls SonicBridge
Filename: "{app}\drivers\VBCABLE_Setup_x64.exe"; Parameters: "-u -h"; RunOnceId: "RemoveVBCable"; Flags: runhidden waituntilterminated