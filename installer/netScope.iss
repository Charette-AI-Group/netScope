; Installer for NetScope. Built with Inno Setup 6:
;
;     ISCC.exe installer\netScope.iss
;
; It expects dist\NetScope\ to exist - the folder bundle, not the one-file
; exe. tools\buildInstaller.py builds that, self-tests it, and passes the
; version in from appConfig, so the installer, the About box and the wheel
; cannot disagree about what this is; the default below is only what a bare
; ISCC run would use.
;
; Why an installer at all, when NetScope.exe already runs on its own: a
; single file has no Start menu entry, no way to remove it from Add or Remove
; Programs, and unpacks itself to a temp folder on every launch. The one-file
; exe stays on the release for anyone who prefers it - a copy on a USB stick
; is a real use.
;
; Per-user by design: installing needs no administrator rights. The optional
; "Detailed Speeds (Admin)" feature asks for permission by itself.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#define AppName "NetScope"
#define Publisher "Charette AI Group, LLC"
#define RepoUrl "https://github.com/Charette-AI-Group/netScope"
#define ExeName "NetScope.exe"
#define BundleDir "..\dist\NetScope"

[Setup]
; Fixed for the life of the application: this is what lets an upgrade replace
; an install rather than sit beside it, and what the uninstaller is found by.
; Never regenerate it.
AppId={{6D2F4B8E-3C1A-4E7B-9A55-2F8C7E1D4B63}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher={#Publisher}
AppPublisherURL={#RepoUrl}
AppSupportURL={#RepoUrl}/issues
AppUpdatesURL={#RepoUrl}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
SetupIconFile=..\src\netScope\resources\netScope.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
OutputDir=..\dist
OutputBaseFilename=NetScopeSetup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Per-user, so there is no UAC prompt and no Program Files. With
; PrivilegesRequired=lowest, {autopf} resolves to the user's own programs
; folder rather than C:\Program Files.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Shown on the first page, so the licence is read before anything is written.
LicenseFile=..\LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The bundle only. Settings and the log files in Documents\NetScope are kept.
Type: filesandordirs; Name: "{app}\_internal"

[Code]
{ A running copy holds its own files open, so replacing them mid-upgrade
  fails. Ask first, in words that name the application.

  SuppressibleMsgBox, not MsgBox: a plain MsgBox still appears under
  /SUPPRESSMSGBOXES and would hang a silent install. Silently, the answer is
  No - abort cleanly rather than fail halfway on a file in use. }
function InitializeSetup(): Boolean;
var
  WindowHandle: HWND;
begin
  Result := True;
  WindowHandle := FindWindowByWindowName('NetScope – PC Network Activity Monitor');
  if WindowHandle <> 0 then
    Result := SuppressibleMsgBox(
      '{#AppName} appears to be running.' + #13#10#13#10 +
      'Close it before continuing, or setup cannot replace its files.' + #13#10#13#10 +
      'Continue anyway?',
      mbConfirmation, MB_YESNO, IDNO) = IDYES;
end;
