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
; Preserve a verified installation marker and replace the executable last.
Source: "{#Payload}\*"; Excludes: "\Godot-Lantern.exe"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "installation.id"; DestDir: "{app}"; Flags: onlyifdoesntexist
Source: "{#Payload}\Godot-Lantern.exe"; DestDir: "{app}"; Flags: ignoreversion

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

{ Upgrade only the original 0.4.2 installation. Never inherit an uninstall
  log for a known file a user has changed. Custom and missing files stay put. }
type
  TLegacyFileInfo = record
    Attributes: LongWord;
    CreationLow, CreationHigh, AccessLow, AccessHigh, WriteLow, WriteHigh: LongWord;
    VolumeSerial, SizeHigh, SizeLow, LinkCount, IndexHigh, IndexLow: LongWord;
  end;

var
  LegacyDir: String;
  HasLegacyFiles: Boolean;

function FileInfo(H: NativeInt; var Info: TLegacyFileInfo): Boolean;
  external 'GetFileInformationByHandle@kernel32.dll stdcall';
function MarkForDeletion(H: NativeInt; Kind: LongWord; var Flag: LongWord; Bytes: LongWord): Boolean;
  external 'SetFileInformationByHandle@kernel32.dll stdcall';

function LegacyFile(const Path, Digest: String; Commit: Boolean): Boolean;
var
  H: NativeInt;
  Info: TLegacyFileInfo;
  Stream: THandleStream;
  Content: AnsiString;
  Flag: LongWord;
begin
  Result := False;
  if HasLink(Path) then Exit;
  if FileAttributes(Path) = $FFFFFFFF then
  begin
    Result := DLLGetLastError = 2;  { ERROR_FILE_NOT_FOUND }
    Exit;
  end;
  HasLegacyFiles := True;
  { Exclusive read + DELETE, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT.
    Check and retire the same handle so a rename cannot redirect deletion. }
  H := OpenExclusive(Path, $80010000, 0, 0, 3, $00200000, 0);
  if H < 0 then Exit;
  try
    if not FileInfo(H, Info) then Exit;
    if ((Info.Attributes and $411) <> 0) or (Info.LinkCount <> 1) or
       (Info.SizeHigh <> 0) or (Info.SizeLow > 8192) or (Info.SizeLow = 0) then Exit;
    Stream := THandleStream.Create(H);
    try
      SetLength(Content, Info.SizeLow);
      if Stream.Read(Content, Info.SizeLow) <> Info.SizeLow then Exit;
    finally
      Stream.Free;
    end;
    if CompareText(GetSHA256OfString(Content), Digest) <> 0 then Exit;
    if Commit then
    begin
      Flag := 1;
      if not MarkForDeletion(H, 4, Flag, 4) then Exit;  { FileDispositionInfo }
    end;
    Result := True;
  finally
    ReleaseHandle(H);
  end;
end;

function LegacyFiles(const Dir: String; Commit: Boolean): Boolean;
begin
  Result := False;
  if not LegacyFile(Dir + 'LanternProbe.csproj', '410ee72fd11992a6fb36a31ad59e069b3f0d8e3b2fc24fea8abadd2626e5845c', Commit) then Exit;
  if not LegacyFile(Dir + 'LanternProbe.json', '34f991c17d216b52839dcdfe6a12830d989028b6a24e9696b882bcbb2050b819', Commit) then Exit;
  if not LegacyFile(Dir + 'Measure.cs', 'fdc0f4988dc1a6fdb0d757eb2f15a645ed395410abbfbe5c6f84fb73667690de', Commit) then Exit;
  if not LegacyFile(Dir + 'NuGet.Config', 'b8221eac5d99a90cfaf4d71b49c80aee1100f4c7123bdea749d2262cbacf02ab', Commit) then Exit;
  if not LegacyFile(Dir + 'build.ps1', 'e872e1852ca9cc67c17eb7cd48d1bb91e33f3b429f5817ffab61cf138291d4c6', Commit) then Exit;
  if not LegacyFile(Dir + 'global.json', '2693f0081d22422714daa1d306742a5654d9d856ad0a84151b179adac6b789b0', Commit) then Exit;
  Result := True;
end;

function InstalledHere(const Path: String): Boolean;
var
  Mark: AnsiString;
begin
  Result := False;
  if HasLink(Path) or ContainsLink(Path) then Exit;
  if not FileExists(AddBackslash(Path)+'Godot-Lantern.exe') then Exit;
  if not FileExists(AddBackslash(Path)+'unins000.exe') then Exit;
  if not LoadStringFromFile(AddBackslash(Path)+'installation.id', Mark) then Exit;
  Result := Trim(String(Mark)) = 'Lantern-0BB3E4F1-943D-462C-94B9-260258241112';
end;

function CheckLegacy(const Path, Exe: String): Boolean;
var
  Dir: String;
  Err: Integer;
begin
  Result := False;
  Dir := AddBackslash(Path) + 'probes\sts2';
  if FileAttributes(Dir) = $FFFFFFFF then
  begin
    Err := DLLGetLastError;
    Result := (Err = 2) or (Err = 3);
    Exit;
  end;
  if HasLink(Dir) or not DirExists(Dir) then Exit;
  try
    HasLegacyFiles := False;
    if not LegacyFiles(AddBackslash(Dir), False) then Exit;
    if not HasLegacyFiles then
    begin
      Result := True;
      Exit;
    end;
    if CompareText(GetSHA256OfFile(Exe), '958846a99e580556b023dad4d1e472ea81725d17a14737c4c4af538c620d9823') <> 0 then Exit;
    LegacyDir := Dir;
    Result := True;
  except
    Log('Lantern: could not verify the previous installation.');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Path: String;
begin
  { ssDone only runs after installation has completed successfully. }
  if (CurStep <> ssDone) or (LegacyDir = '') then Exit;
  Path := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  try
    if (LegacyDir = AddBackslash(Path) + 'probes\sts2') and InstalledHere(Path)
       and not HasLink(LegacyDir) and LegacyFiles(AddBackslash(LegacyDir), False)
       and LegacyFiles(AddBackslash(LegacyDir), True) then
    begin
      if not HasLink(LegacyDir) then RemoveDir(LegacyDir);  { empty only }
      Log('Lantern: verified original 0.4.2 probe files retired.');
      Exit;
    end;
  except
    Log('Lantern: unable to complete legacy cleanup.');
  end;
  Log('Lantern: retained unverified or busy legacy files.');
  if not WizardSilent then
    MsgBox('旧探针文件已变动或正被占用。请保留原目录，另选空目录安装。', mbInformation, MB_OK);
end;


function ValidateTarget: String;
var
  Path, Exe: String;
  Rec: TFindRec;
  NonEmpty, OnlyData: Boolean;
  F: NativeInt;
begin
  LegacyDir := '';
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
    if not InstalledHere(Path) then Exit;
    Result := '旧探针文件有变更、正被占用或来源无法确认。请保留原目录，另选空目录安装。';
    if not CheckLegacy(Path, Exe) then Exit;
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
