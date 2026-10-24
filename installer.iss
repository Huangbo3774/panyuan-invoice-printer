; 磐远发票批量打印助手 Inno Setup 安装脚本（可选：需要绿色版直接用 dist 目录即可）
#define MyAppName "磐远发票批量打印助手"
#define MyAppVersion "1.0.0"
#define MyAppExeName "磐远发票批量打印助手.exe"

[Setup]
AppId={{8C4F3A1E-9D52-4B6E-B7A3-REIMPRINT01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=installer
OutputBaseFilename=磐远发票批量打印助手_安装包
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern

[Files]
Source: "dist\{#MyAppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent
