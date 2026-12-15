; 춥채팅 설치 프로그램 (Inno Setup)
; 빌드: ISCC.exe installer.iss (/DAppVersion=X.Y.Z로 버전 지정, 안 주면 기본값 사용)
; PyInstaller --onedir 결과물(dist\FriendChat_GUI\)이 미리 만들어져 있어야 함
#define AppName "춥채팅"
#define AppExeName "FriendChat_GUI.exe"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{88F53095-0ABC-4EC3-A353-F16DBE62EB53}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; 관리자 권한 없이 현재 사용자 계정에만 설치 - 친구들에게 나눠주는 프로그램이라
; UAC 승인창 없이 바로 설치되게 하는 게 사용성이 훨씬 좋음
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=FriendChat_Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExeName}
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Files]
Source: "dist\FriendChat_GUI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{#AppName} 제거"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "지금 실행하기"; Flags: nowait postinstall skipifsilent unchecked


; Windows Defender 예외 등록 권유는 뺐다(R-07, 12-15). 설치 폴더 통째로 검사에서 빼면
; 그 폴더에 들어오는 것(업데이트 파일 포함)을 백신이 아예 안 본다 - 그 폴더가 사용자
; 권한으로 쓰기 가능한 곳(%LOCALAPPDATA%)이라 다른 프로그램도 거기 넣을 수 있다.
; 이미 예외를 넣은 사람은 직접 지워야 한다(안내문: 점검 문서 05 의 R-07 절).
