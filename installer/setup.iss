; This Source Code Form is subject to the terms of the Mozilla Public
; License, v. 2.0. If a copy of the MPL was not distributed with this
; file, You can obtain one at https://mozilla.org/MPL/2.0/.
;
; Inno Setup 7 設定：ISCC.exe installer\setup.iss（請先執行 PyInstaller）

#define AppName "Whisper 語音辨識"
; 與 core/__init__.py 的 VERSION 相同
#define AppVersion "1.0"
#define AppExe "WhisperDesktopNext.exe"

[Setup]
AppId={{FE3FF1DD-EF97-49CC-98D1-3D32A5138799}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName=D:\ai\apps\WhisperDesktopNext
DisableProgramGroupPage=yes
; 只為目前使用者安裝，不需要系統管理員權限
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=WhisperDesktopNext-Setup
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
Compression=lzma2/normal
SolidCompression=yes
LZMANumBlockThreads=6

[Languages]
Name: "zh_TW"; MessagesFile: "compiler:Default.isl,ChineseTraditional.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

; 模型、成品（output）與使用者設定（settings.json）不屬於安裝內容，解除安裝時也不會刪除
[Files]
Source: "..\dist\WhisperDesktopNext\*"; DestDir: "{app}"; Excludes: "\output,\settings.json"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
