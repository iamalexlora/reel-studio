; Zenda — instalador para Windows (Inno Setup 6)
#ifndef AppVer
  #define AppVer "1.0"
#endif

[Setup]
AppId={{6B1E3F2A-9C4D-4E8B-A7F1-5D2C8E9B0A31}
AppName=Zenda
AppVersion={#AppVer}
AppVerName=Zenda {#AppVer}
AppPublisher=Zenda
DefaultDirName={localappdata}\Programs\Reel Studio
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Zenda-Setup
SetupIconFile=..\assets\ReelStudio.ico
UninstallDisplayIcon={app}\ReelStudio.exe
UninstallDisplayName=Zenda
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[InstallDelete]
; el programa se reemplaza entero; tus proyectos (proyectos\) no se tocan
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\app"

Type: files; Name: "{userprograms}\Reel Studio.lnk"
Type: files; Name: "{userdesktop}\Reel Studio.lnk"

[Files]
Source: "..\build\win\launcher\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\build\win\ReelStudio\*"; DestDir: "{%USERPROFILE}\ReelStudio"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\build\win\config\update.json"; DestDir: "{%USERPROFILE}\ReelStudio\config"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{userprograms}\Zenda"; Filename: "{app}\ReelStudio.exe"
Name: "{userprograms}\Desinstalar Zenda"; Filename: "{uninstallexe}"; Comment: "Quita Zenda de esta computadora. Tus proyectos se conservan."
Name: "{userdesktop}\Zenda"; Filename: "{app}\ReelStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ReelStudio.exe"; Description: "Abrir Zenda"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\runtime"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\app"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\logs"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\assets"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\marca"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\skills"
Type: filesandordirs; Name: "{%USERPROFILE}\ReelStudio\win"

[Code]
function Carpeta(): String;
begin
  Result := GetEnv('USERPROFILE') + '\ReelStudio';
end;

{ Cierra la ventana y el motor de Zenda para que no queden archivos en uso }
procedure CerrarZenda();
var
  R: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM ReelStudio.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -Command "Get-Process | Where-Object { $_.Path -like (Join-Path $env:USERPROFILE ''ReelStudio\runtime\*'') } | Stop-Process -Force"',
    '', SW_HIDE, ewWaitUntilTerminated, R);
  Sleep(800);
end;

procedure CurUninstallStepChanged(Paso: TUninstallStep);
begin
  if Paso = usUninstall then
    CerrarZenda();
  if (Paso = usPostUninstall) and (not UninstallSilent()) then
  begin
    if DirExists(Carpeta() + '\config') then
      if MsgBox('¿Quieres borrar también tus ajustes guardados, incluida la clave de IA si pusiste una?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Carpeta() + '\config', True, True, True);
    if DirExists(Carpeta() + '\proyectos') then
      MsgBox('Zenda se desinstaló. Tus proyectos no se borraron: siguen en' + #13#10 + Carpeta() + '\proyectos', mbInformation, MB_OK);
  end;
end;
