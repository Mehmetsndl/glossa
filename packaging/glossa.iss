; Glossa kurulum betiği (Inno Setup 6)
; Derleme: iscc /DMyAppVersion=0.3.0 packaging\glossa.iss   (önce PyInstaller çalışmış olmalı)

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#define MyAppName "Glossa"
#define MyAppExe "Glossa.exe"
#define MyDev "Mehmet"
#define MyInsta "https://instagram.com/mehmet__sndl"
#define MyGithub "https://github.com/Mehmetsndl"
#define MyRepo "https://github.com/Mehmetsndl/glossa"
#define MyMail "lidnesdev@gmail.com"

[Setup]
AppId={{6E4B2C1A-8F3D-4B7E-9A51-0C2D7E8F9A13}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyDev} (@mehmet__sndl)
AppPublisherURL={#MyInsta}
AppSupportURL={#MyRepo}/issues
AppUpdatesURL={#MyRepo}/releases
AppContact={#MyMail}
AppComments=Oyunları Türkçe oyna. Geliştirici: {#MyDev} · Instagram @mehmet__sndl · {#MyMail}
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyDev}
VersionInfoDescription={#MyAppName} kurulumu
; Yönetici izni istemez; kullanıcının kendi klasörüne kurulur, böylece güncellemeler sessizce kurulabilir
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Glossa
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
OutputDir=..\dist
OutputBaseFilename=Glossa-Setup-{#MyAppVersion}
SetupIconFile=glossa.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
WizardImageFile=sihirbaz.bmp
WizardSmallImageFile=sihirbaz_kucuk.bmp
Compression=lzma2/max
LZMAUseSeparateProcess=yes
LZMADictionarySize=65536
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Messages]
turkish.WelcomeLabel2=Bu sihirbaz [name/ver] programını bilgisayarına kuracak.%n%nGlossa oyunların altyazılarını, menülerini ve ekrandaki yazılarını yapay zekâ ile Türkçeye çevirir.%n%nGeliştirici: {#MyDev}%nInstagram: @mehmet__sndl%nGitHub: github.com/Mehmetsndl%nE-posta: {#MyMail}
turkish.FinishedLabel=[name] kuruldu. Program yeni sürümleri kendiliğinden haber verir.%n%nGeliştirmeyi desteklemek için Instagram'da @mehmet__sndl hesabını takip edebilir, öneri ve hataları {#MyMail} adresine yazabilirsin.

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne kısayol oluştur"; GroupDescription: "Kısayollar:"

[Files]
Source: "..\dist\Glossa\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; eski sürümden kalan kütüphane dosyaları çakışmasın
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\Geliştirici - Instagram"; Filename: "{#MyInsta}"
Name: "{group}\Glossa - GitHub"; Filename: "{#MyRepo}"
Name: "{group}\{#MyAppName} kaldır"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
; Etkileşimli kurulumda onay kutusu; sessiz güncellemede (/SILENT) programı doğrudan yeniden açar
Filename: "{app}\{#MyAppExe}"; Description: "Glossa'yı başlat"; Flags: nowait postinstall
Filename: "{#MyInsta}"; Description: "Geliştiriciyi Instagram'da takip et (@mehmet__sndl)"; Flags: shellexec postinstall skipifsilent unchecked nowait

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\Glossa');
    if DirExists(DataDir) and not UninstallSilent then
      if MsgBox('Ayarların, API anahtarın ve yaptığın çeviriler de silinsin mi?' + #13#10 + #13#10 +
                'Hayır dersen Glossa''yı tekrar kurduğunda kaldığın yerden devam edersin.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
