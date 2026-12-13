; Istege bagli: Inno Setup ile tek dosyalik SARI_Setup.exe uretmek icin (https://jrsoftware.org/isinfo.php)
; Derleme: iscc kurulum\SARI.iss   (proje kokunden)
[Setup]
AppName=SARI
AppVersion=3.0 PRO
AppPublisher=ERHAN YAMAN
DefaultDirName={localappdata}\Programs\SARI
DefaultGroupName=SARI
PrivilegesRequired=lowest
OutputBaseFilename=SARI_Setup
SetupIconFile=sari.ico
UninstallDisplayIcon={app}\kurulum\sari.ico
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\*"; DestDir: "{app}"; Excludes: "__pycache__,.venv,ui_profile,ui_custom,_yedekler,tests,*.pyc,erhan_desktop.db,sari_settings.json,api_keys.json,.env,*.iss"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\SARI"; Filename: "{app}\BASLAT.bat"; IconFilename: "{app}\kurulum\sari.ico"; WorkingDir: "{app}"; Flags: runminimized
Name: "{userdesktop}\SARI"; Filename: "{app}\BASLAT.bat"; IconFilename: "{app}\kurulum\sari.ico"; WorkingDir: "{app}"; Flags: runminimized

[Run]
Filename: "{app}\BASLAT.bat"; Description: "SARI'yi baslat"; Flags: postinstall nowait skipifsilent
