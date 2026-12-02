; 衡鉴 Windows 安装包配置，由 制作安装包.py 调用。
#define AppName "衡鉴 · 合同审查与法律咨询辅助系统"
#define AppPublisher "衡鉴"
#define VersionLabel "v1.1.0"
#define SourceDir "..\..\.build-tools\app"

[Setup]
AppId={{8C0A1D7E-6F42-4B8A-9C31-5D2E7A4B1F60}
AppName={#AppName}
AppVersion={#VersionLabel}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\衡鉴
DefaultGroupName=衡鉴
OutputBaseFilename=HengJian-{#VersionLabel}-Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
UninstallDisplayIcon={app}\assets\衡鉴.ico
SetupIconFile={#SourceDir}\assets\衡鉴.ico
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DirExistsWarning=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked

[Files]
Source: "{#SourceDir}\backend\*"; DestDir: "{app}\backend"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\frontend\dist\*"; DestDir: "{app}\frontend\dist"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\scripts\*"; DestDir: "{app}\scripts"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\examples\*"; DestDir: "{app}\examples"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\衡鉴"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\scripts\windows\desktop.py"""; IconFilename: "{app}\assets\衡鉴.ico"
Name: "{group}\卸载 衡鉴"; Filename: "{uninstallexe}"
Name: "{autodesktop}\衡鉴"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\scripts\windows\desktop.py"""; IconFilename: "{app}\assets\衡鉴.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\pythonw.exe"; Description: "立即启动衡鉴"; Parameters: """{app}\scripts\windows\desktop.py"""; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\backend\data\chroma"
Type: filesandordirs; Name: "{app}\backend\data\embedding_models"
Type: filesandordirs; Name: "{app}\backend\config"
Type: filesandordirs; Name: "{localappdata}\Hengjian"
Type: filesandordirs; Name: "{localappdata}\LegalAssistant"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DbPath: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    DbPath := ExpandConstant('{app}\backend\data\legal_assistant.db');
    if FileExists(DbPath) then
    begin
      if UninstallSilent or (MsgBox('是否同时删除已有的审查记录与咨询记录？' + #13#10 + '选择“否”将保留记录文件。', mbConfirmation, MB_YESNO) = IDYES) then
        DeleteFile(DbPath);
    end;
  end;
end;
