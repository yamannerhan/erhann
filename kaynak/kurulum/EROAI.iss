; Istege bagli: Inno Setup ile tek dosyalik EROAI_Setup.exe uretmek icin (https://jrsoftware.org/isinfo.php)
; Derleme: iscc kurulum\EROAI.iss   (proje kokunden)
[Setup]
AppName=EROAI
AppVersion=3.0 PRO
AppPublisher=ERHAN YAMAN
DefaultDirName={localappdata}\Programs\EROAI
DefaultGroupName=EROAI
PrivilegesRequired=lowest
OutputBaseFilename=EROAI_Setup
SetupIconFile=eroai.ico
UninstallDisplayIcon={app}\kurulum\eroai.ico
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\*"; DestDir: "{app}"; Excludes: "__pycache__,.venv,ui_profile,ui_custom,_yedekler,tests,*.pyc,erhan_desktop.db,eroai_settings.json,sari_settings.json,api_keys.json,.env,*.iss"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\EROAI"; Filename: "{app}\BASLAT.bat"; IconFilename: "{app}\kurulum\eroai.ico"; WorkingDir: "{app}"; Flags: runminimized
Name: "{userdesktop}\EROAI"; Filename: "{app}\BASLAT.bat"; IconFilename: "{app}\kurulum\eroai.ico"; WorkingDir: "{app}"; Flags: runminimized

[Run]
Filename: "{app}\BASLAT.bat"; Description: "EROAI'yi baslat"; Flags: postinstall nowait skipifsilent
