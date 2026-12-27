; اسکریپت Inno Setup برای ساخت نصب‌کننده آفلاین سامانه مدیریت گزارش‌های پشتیبان‌گیری (BKISO)
; AppId کاملاً مستقل از ITServiceLog است تا هر دو برنامه در کنار هم بدون تداخل نصب شوند.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

#define MyAppName "Backup Audit Log (ISO 27001)"
#define MyAppExeName "BKISO.exe"
#define MyAppPublisher "IT Department"

[Setup]
AppId={{4D9A7C2E-6F1B-4A8E-9D3C-7B5E2A1F8C4D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\BKISO
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=release
#ifdef GridView
OutputBaseFilename=BKISO-Grid-Setup-{#MyAppVersion}
#else
OutputBaseFilename=BKISO-Setup-{#MyAppVersion}
#endif
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName} {#MyAppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "ایجاد میانبر روی دسکتاپ"; GroupDescription: "میانبرها:"; Flags: checkedonce

#ifndef GridView
[InstallDelete]
Type: files; Name: "{app}\checklist-grid.flag"
#endif

[Files]
#ifdef GridView
Source: "version.txt"; DestDir: "{app}"; DestName: "checklist-grid.flag"; Flags: ignoreversion
#endif
Source: "dist\BKISO\*"; DestDir: "{app}"; Excludes: "config.json"; Flags: ignoreversion recursesubdirs createallsubdirs
; فایل config.json فقط در صورت نبودن قبلی کپی می‌شود تا تنظیمات ادمین هنگام آپدیت حفظ شود
Source: "dist\BKISO\config.json"; DestDir: "{app}"; Flags: onlyifdoesntexist skipifsourcedoesntexist
Source: "assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "config.example.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"
Name: "{group}\حذف {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\مدیریت گزارش‌های بکاپ"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "اجرای {#MyAppName}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: IsAutoUpdate

[Code]
function IsAutoUpdate: Boolean;
begin
  Result := ExpandConstant('{param:autoupdate|0}') = '1';
end;
