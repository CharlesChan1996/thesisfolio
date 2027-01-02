#define MyAppName "thesisfolio"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "thesisfolio"
#define MyAppDir "thesisfolio"
#ifndef DistSrc
#define DistSrc "..\dist-src"
#endif

[Setup]
AppId={{6A3C1E9B-7F2D-4B8E-9A51-THESISFOLIO01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppDir}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=thesisfolio-Setup-{#MyAppVersion}-x64
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName} 便携版
DiskSpanning=no
SetupLogging=yes

[Files]
Source: "{#DistSrc}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\data"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\启动 thesisfolio 工作台"; Filename: "{app}\启动量化工作台.cmd"; WorkingDir: "{app}"
Name: "{group}\停止工作台"; Filename: "{app}\停止量化工作台.cmd"; WorkingDir: "{app}"
Name: "{group}\旧版工作台（回退排障）"; Filename: "{app}\启动旧版工作台（回退）.cmd"; WorkingDir: "{app}"
Name: "{group}\运行回测"; Filename: "{app}\运行回测.cmd"; WorkingDir: "{app}"
Name: "{group}\打开数据目录"; Filename: "{app}\data"; WorkingDir: "{app}"
Name: "{group}\卸载 thesisfolio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\thesisfolio 工作台"; Filename: "{app}\启动量化工作台.cmd"; WorkingDir: "{app}"; Comment: "一键启动 thesisfolio 工作台（数据/新闻/行情/研究）"

[UninstallRun]
; uninstall: remove only thesisfolio-tracking-* tasks, keep data/
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Get-ScheduledTask -TaskName 'thesisfolio-tracking-*' -ErrorAction SilentlyContinue | Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue"""; Flags: runhidden; RunOnceId: "RemoveTrackingTasks"
