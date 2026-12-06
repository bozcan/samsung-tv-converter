; Inno Setup script: turns dist\TVConverter into dist\TVConverter-Setup-<version>.exe
; Built by build.ps1 when Inno Setup 6 is installed (winget install JRSoftware.InnoSetup).

#define AppName "TV Converter"
; build.ps1 -Version 1.2.0 overrides this default
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppExe "TVConverter.exe"

[Setup]
AppId={{6F1C2A7E-3B9D-4E52-9A41-7C0D5E8B2F13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=bozcan
AppComments=Makes video files play on Samsung QE75Q70 (2019) TVs
; Per-user install by default (no admin prompt); the user may choose "all users" instead.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\TV Converter
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=dist
OutputBaseFilename=TVConverter-Setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
; the compiler itself is 32-bit: compress in a separate (64-bit) process to avoid "Out of memory"
LZMAUseSeparateProcess=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
LicenseFile=LICENSE
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\TVConverter\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"

[InstallDelete]
; a new version may ship different Qt/Python files: clear the old runtime first
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
