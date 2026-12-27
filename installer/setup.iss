; Godot Lantern per-user installer. The payload is the verified portable tree.
#ifndef Version
  #error Missing Version
#endif
#ifndef Payload
  #error Missing Payload
#endif
[Setup]
AppId={{0BB3E4F1-943D-462C-94B9-260258241112}
AppName=Godot Lantern
AppVersion={#Version} Beta
AppVerName=Godot Lantern · 提灯 {#Version} Beta
AppPublisher=contocon
AppPublisherURL=https://github.com/contocon/Godot-Lantern
VersionInfoVersion={#Version}.0
VersionInfoDescription=Godot Lantern · 提灯 安装程序
VersionInfoCopyright=Copyright (c) 2026 contocon
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Godot Lantern
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=no
UsePreviousTasks=no
CreateUninstallRegKey=no
UninstallDisplayIcon={app}\Godot-Lantern.exe
Uninstallable=yes
UninstallLogMode=append
SetupIconFile=..\build\lantern.ico
WizardStyle=modern dynamic
LicenseFile={#Agreement}
Compression=zip/8
SolidCompression=no
OutputBaseFilename=Godot-Lantern-{#Version}-beta-mitnc-Setup
DisableWelcomePage=no
DisableReadyPage=no
ShowLanguageDialog=no
LanguageDetectionMethod=none
CloseApplications=no
RestartApplications=no
AllowCancelDuringInstall=yes
AllowRootDirectory=no
AllowUNCPath=no
DirExistsWarning=no
SetupMutex=GodotLanternSetup-0BB3E4F1-943D-462C-94B9-260258241112

[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
WelcomeLabel1=安装提灯 · Godot Lantern
WelcomeLabel2=提灯可以在本地分析 Godot 工程、发行包和试玩记录。%n%n程序只为当前用户安装，已包含 Python。安装完成后可直接启动。%n%n更新时，请先关闭提灯，再选择原安装目录。卸载后若只剩含提灯数据库的 data 文件夹，可选回原目录重装并继续使用记录。
FinishedHeadingLabel=提灯已安装
FinishedLabel=打开提灯后，可以将 project.godot 或 PCK 拖入窗口。%n%n卸载时运行安装目录中的 unins000.exe，data 目录会保留。

[Tasks]
Name: "desktopicon"; Description: "在桌面创建提灯快捷方式"; GroupDescription: "快捷方式"; Flags: unchecked; Check: MayCreateShortcut

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "installation.id"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\提灯 - Godot Lantern"; Filename: "{app}\Godot-Lantern.exe"; WorkingDir: "{app}"; Tasks: desktopicon; Check: MayCreateShortcut

[Run]
Filename: "{app}\Godot-Lantern.exe"; Description: "启动提灯"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[Code]
function MayCreateShortcut: Boolean;
begin
  Result := not FileExists(ExpandConstant('{userdesktop}\提灯 - Godot Lantern.lnk'));
end;

function FileAttributes(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function HasLink(const Path: String): Boolean;
var
  Part, Parent: String;
  A: LongWord;
begin
  Result := True;
  Part := RemoveBackslashUnlessRoot(Path);
  repeat
    A := FileAttributes(Part);
    if (A <> $FFFFFFFF) and ((A and $400) <> 0) then Exit;
    Parent := ExtractFileDir(Part);
    if (Parent = Part) or (Length(Parent) < 3) then Break;
    Part := Parent;
  until False;
  Result := False;
end;

function ContainsLink(const Path: String): Boolean;
var
  Rec: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Path) + '*', Rec) then
  try
    repeat
      if (Rec.Name <> '.') and (Rec.Name <> '..') then
      begin
        if (Rec.Attributes and $400) <> 0 then
        begin
          Result := True;
          Exit;
        end;
        if (Rec.Attributes and $10) <> 0 then
          if ContainsLink(AddBackslash(Path) + Rec.Name) then
          begin
            Result := True;
            Exit;
          end;
      end;
    until not FindNext(Rec);
  finally
    FindClose(Rec);
  end;
end;

function OpenExclusive(Name: String; Access, ShareMode: LongWord; Security: NativeUInt;
  Disposition, Attributes: LongWord; Template: NativeUInt): NativeInt;
  external 'CreateFileW@kernel32.dll stdcall';
function ReleaseHandle(F: NativeInt): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
{ An uninstall keeps the database but removes both app executables and the marker.
  Only read the SQLite signature. The installer never opens the user's DB for writing. }
function RetainedHistory(const Path: String): Boolean;
var
  DB: String;
  Header: AnsiString;
  Stream: TFileStream;
begin
  Result := False;
  DB := AddBackslash(Path) + 'data\lantern.db';
  if HasLink(DB) or not FileExists(DB) then Exit;
  try
    Stream := TFileStream.Create(DB, fmOpenRead or fmShareDenyNone);
    try
      SetLength(Header, 16);
      if Stream.Read(Header, 16) = 16 then
        Result := Header = 'SQLite format 3' + #0;
    finally
      Stream.Free;
    end;
  except
    Result := False;
  end;
end;

function ValidateTarget: String;
var
  Path, Exe: String;
  Rec: TFindRec;
  Mark: AnsiString;
  NonEmpty, OnlyData: Boolean;
  F: NativeInt;
begin
  Path := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Result := '请使用较短的本地安装路径，长度最多为 120 个字符。';
  if (Length(Path) > 120) or (Length(Path) < 4) or (Copy(Path,2,2) <> ':\') then Exit;
  Result := '请使用普通目录，避开符号链接和联接目录。';
  if HasLink(Path) then Exit;
  NonEmpty := False;
  OnlyData := True;
  if FindFirst(AddBackslash(Path)+'*', Rec) then
  try
    repeat
      if (Rec.Name <> '.') and (Rec.Name <> '..') then
      begin
        NonEmpty := True;
        if (Rec.Name <> 'data') or ((Rec.Attributes and $10) = 0) or
           ((Rec.Attributes and $400) <> 0) then
        begin
          OnlyData := False;
          Break;
        end;
      end;
    until not FindNext(Rec);
  finally
    FindClose(Rec);
  end;
  if NonEmpty then
  begin
    Result := '此目录含有其他文件。请选择空目录或由本安装程序创建的提灯目录。';
    if OnlyData then
    begin
      Result := '请保留并备份 data，选择空目录安装。若要接回旧记录，请先退出提灯，再将备份的 data 复制到新安装目录。';
      if RetainedHistory(Path) and not ContainsLink(Path) then Result := '';
      Exit;
    end;
    Exe := AddBackslash(Path)+'Godot-Lantern.exe';
    if not FileExists(Exe) or not FileExists(AddBackslash(Path)+'unins000.exe') then Exit;
    if not LoadStringFromFile(AddBackslash(Path)+'installation.id', Mark) then Exit;
    if Trim(String(Mark)) <> 'Lantern-0BB3E4F1-943D-462C-94B9-260258241112' then Exit;
    if ContainsLink(Path) then Exit;
    Result := '请先关闭正在运行的提灯，再重试。';
    F := OpenExclusive(Exe, $40000000, 0, 0, 3, 0, 0);
    if F < 0 then Exit;
    ReleaseHandle(F);
  end;
  Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  S: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    S := ValidateTarget;
    Result := S = '';
    if not Result then
    begin
      Log('Lantern: ' + S);
      if not WizardSilent then MsgBox(S, mbError, MB_OK);
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := ValidateTarget;
  if Result <> '' then Log('Lantern: ' + Result);
end;
