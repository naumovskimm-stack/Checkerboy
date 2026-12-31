; The installer (Inno Setup 6.6 or newer). Made by: python app\build.py "<new folder>" setup
; It puts Checkerboy into C:\Program Files\Checkerboy, with an icon in the Start menu and, if wanted, on the Desktop.
; Checkerboy-Setup-5.1.exe /CURRENTUSER installs it for one user only, without administrator rights.

[Setup]
AppId={{5D1C7C0A-3B0E-4C57-9E3B-6A1F0C2D8B51}
AppName=Checkerboy
AppVersion={#Version}
AppVerName=Checkerboy {#Version}
AppPublisher=Checkerboy
AppPublisherURL=https://github.com/naumovskimm-stack/Checkerboy
AppSupportURL=https://github.com/naumovskimm-stack/Checkerboy
VersionInfoVersion={#Version}
VersionInfoDescription=Checkerboy Setup
VersionInfoProductName=Checkerboy
DefaultDirName={autopf}\Checkerboy
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Setup and Uninstall wait until Checkerboy is closed (the same name as in launcher.cs and main.py)
AppMutex=Checkerboy open
OutputDir={#Output}
OutputBaseFilename=Checkerboy-Setup-{#Version}
SetupIconFile={#Program}\code\app\checkerboy.ico
UninstallDisplayIcon={app}\Checkerboy.exe
UninstallDisplayName=Checkerboy
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dark windows11 hidebevels
WizardBackImageFile={#Pictures}\back_*.png
WizardImageFile={#Pictures}\side_*.png
WizardSmallImageFile={#Pictures}\small_*.png
WizardImageBackColor=none
WizardSmallImageBackColor=none

[Messages]
WelcomeLabel1=Welcome to Checkerboy
WelcomeLabel2=This puts [name/ver] on your computer.%n%nCheckerboy sorts the OMF or AAF from a video editor onto your Pro Tools template.
FinishedHeadingLabel=Checkerboy is ready
FinishedLabelNoIcons=Checkerboy is installed on your computer.
FinishedLabel=Checkerboy is installed. You find it in the Start menu.
ClickFinish=
WizardSelectTasks=Desktop icon
SelectTasksDesc=You can always start Checkerboy from the Start menu.
SelectTasksLabel2=Do you want an icon on the Desktop too?

[Tasks]
Name: desktopicon; Description: "Put a Checkerboy icon on the Desktop"

[InstallDelete]
; parts of an older version, and an old icon that would stand beside the new one
Type: filesandordirs; Name: "{app}\code"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\runtime"; Check: IsUpdate
Type: files; Name: "{userdesktop}\Checkerboy.lnk"

[Files]
Source: "{#Program}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; the same ID as in main.py, so the taskbar shows Checkerboy, also when it is pinned
Name: "{autoprograms}\Checkerboy"; Filename: "{app}\Checkerboy.exe"; AppUserModelID: "Checkerboy.App"; Comment: "Sorts OMF and AAF files onto your Pro Tools template"
Name: "{autodesktop}\Checkerboy"; Filename: "{app}\Checkerboy.exe"; AppUserModelID: "Checkerboy.App"; Comment: "Sorts OMF and AAF files onto your Pro Tools template"; Tasks: desktopicon

[Run]
Filename: "{app}\Checkerboy.exe"; Description: "Open Checkerboy"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurPageChanged(Page: Integer);
begin
  if Page = wpSelectTasks then WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
end;

function IsUpdate: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\Checkerboy.exe'));
end;
