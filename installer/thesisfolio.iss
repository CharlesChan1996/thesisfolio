#define MyAppName "thesisfolio"
#define MyAppVersion "0.2.0"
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
Name: "{group}\数据导入向导"; Filename: "{app}\数据导入向导.cmd"; WorkingDir: "{app}"
Name: "{group}\启动量化工作台 (pi-web)"; Filename: "{app}\启动量化工作台.cmd"; WorkingDir: "{app}"
Name: "{group}\停止量化工作台"; Filename: "{app}\停止量化工作台.cmd"; WorkingDir: "{app}"
Name: "{group}\更新数据"; Filename: "{app}\更新数据.cmd"; WorkingDir: "{app}"
Name: "{group}\运行回测"; Filename: "{app}\运行回测.cmd"; WorkingDir: "{app}"
Name: "{group}\首次运行向导"; Filename: "{app}\首次运行向导.cmd"; WorkingDir: "{app}"
Name: "{group}\环境自检"; Filename: "{app}\环境自检.cmd"; WorkingDir: "{app}"
Name: "{group}\信任自签名证书"; Filename: "{app}\信任证书.cmd"; WorkingDir: "{app}"
Name: "{group}\打开数据目录"; Filename: "{app}\data"; WorkingDir: "{app}"
Name: "{group}\卸载 thesisfolio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\thesisfolio 工作台"; Filename: "{app}\启动量化工作台.cmd"; WorkingDir: "{app}"; Comment: "一键启动并打开量化工作台界面"
Name: "{autodesktop}\thesisfolio 数据导入向导"; Filename: "{app}\数据导入向导.cmd"; WorkingDir: "{app}"; Comment: "选择市场/品种下载行情数据（AKShare 免 Key）"
Name: "{autodesktop}\thesisfolio 首次运行向导"; Filename: "{app}\首次运行向导.cmd"; WorkingDir: "{app}"
Name: "{autodesktop}\thesisfolio 运行回测"; Filename: "{app}\运行回测.cmd"; WorkingDir: "{app}"
Name: "{autodesktop}\thesisfolio 停止工作台"; Filename: "{app}\停止量化工作台.cmd"; WorkingDir: "{app}"
