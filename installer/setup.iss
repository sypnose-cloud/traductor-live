; ============================================================================
;  TraductorLive - Instalador Inno Setup 6 / Inno Setup 6 installer
;  Compilar / Build:  ISCC.exe setup.iss  [/DMyAppVersion=x.y.z]
;  Requiere Inno Setup >= 6.3 (usa CreateDownloadPage 6.1+ y "x64compatible" 6.3+)
; ============================================================================

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#define MyAppName       "TraductorLive"
#define MyAppPublisher  "Sypnose"
#define MyAppURL        "https://github.com/sypnose-cloud/traductor-live"
#define MyAppExeName    "TraductorLive.exe"

; URL oficial vigente del paquete VB-CABLE (verificada en vb-audio.com/Cable/ :
; "VBCABLE_Driver_Pack45.zip", Pack45). Si VB-Audio publica un pack nuevo,
; actualizar SOLO estas dos lineas.
#define VBCableZipUrl   "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip"
#define VBCableZipName  "VBCABLE_Driver_Pack45.zip"

[Setup]
; AppId fijo: NO cambiar entre versiones (identifica la app para upgrades/uninstall)
AppId={{8F2B7C1D-4E5A-4B9C-9D3E-6A1F0C2D7E48}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Muestra la licencia MIT del proyecto durante la instalacion
LicenseFile=..\LICENSE
; Instalar driver VB-CABLE requiere admin; ademas escribimos en Program Files
PrivilegesRequired=admin
OutputDir=..\dist\installer
OutputBaseFilename={#MyAppName}-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
; Espanol primero (idioma principal de la app), ingles como alternativa
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; Icono de escritorio: opcional via checkbox (marcado por defecto; el usuario puede desmarcarlo)
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Toma el build onedir de PyInstaller: dist\TraductorLive\ (contiene TraductorLive.exe,
; ChannelA.exe, ChannelB.exe y el runtime compartido _internal)
Source: "..\dist\TraductorLive\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Menu inicio (siempre) + escritorio (segun task opcional)
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; (Vacio a proposito) NO se desinstala VB-CABLE al desinstalar TraductorLive:
; el driver es del USUARIO (donationware de VB-Audio, puede usarlo con otras
; apps: OBS, Discord, Voicemeeter...). Quitarselo silenciosamente seria hostil.

[Code]
// ===========================================================================
// Pagina custom "Requisito: VB-Cable (microfono virtual)"
// - Se muestra ANTES de instalar (tras la pagina de tareas).
// - Detecta si VB-CABLE ya esta instalado (registry + carpeta tipica).
// - Checkbox "Descargar e instalar VB-CABLE ahora": marcado por defecto solo
//   si NO se detecta instalado. La deteccion NUNCA bloquea la instalacion.
// - Descarga el ZIP oficial a {tmp}, lo descomprime y ejecuta el setup de
//   VB-Audio VISIBLE (sin -h / sin modo silencioso).
//
// POR QUE NO SILENT: VB-CABLE es donationware de VB-Audio. Su instalador
// muestra la marca, el aviso de donacion y el dialogo de confianza del driver
// de Windows. Instalarlo oculto (-h) escondera al autor y su peticion de
// donacion, y ademas el dialogo de Windows para drivers puede requerir
// interaccion del usuario. El usuario DEBE ver el instalador de VB-Audio.
// ===========================================================================

var
  VBCablePage: TWizardPage;
  VBCableCheckBox: TNewCheckBox;
  DownloadPage: TDownloadWizardPage;
  VBCableDownloaded: Boolean;

// ---------------------------------------------------------------------------
// Deteccion: busca en HKLM ...\Uninstall (vistas 64 y 32 bits) una clave cuyo
// DisplayName contenga "VB-Audio" y "Cable" (evita falso positivo con
// Voicemeeter, tambien de VB-Audio). Fallback: carpeta de instalacion tipica
// C:\Program Files\VB\CABLE. Si nada coincide devuelve False y NO bloquea.
// ---------------------------------------------------------------------------
function UninstallKeyHasVBCable(const RootKey: Integer; const SubKeyPath: String): Boolean;
var
  Names: TArrayOfString;
  DisplayName: String;
  I: Integer;
begin
  Result := False;
  if RegGetSubkeyNames(RootKey, SubKeyPath, Names) then
    for I := 0 to GetArrayLength(Names) - 1 do
      if RegQueryStringValue(RootKey, SubKeyPath + '\' + Names[I], 'DisplayName', DisplayName) then
        if (Pos('VB-AUDIO', Uppercase(DisplayName)) > 0) and
           (Pos('CABLE', Uppercase(DisplayName)) > 0) then
        begin
          Log('VB-CABLE detectado en registry: ' + DisplayName);
          Result := True;
          exit;
        end;
end;

function IsVBCableInstalled(): Boolean;
var
  UNINST: String;
begin
  // PascalScript de Inno no admite const local en funciones
  UNINST := 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall';
  Result := False;
  // Vista 64-bit del registry (donde escribe VBCABLE_Setup_x64.exe)
  if IsWin64 and UninstallKeyHasVBCable(HKLM64, UNINST) then
  begin
    Result := True;
    exit;
  end;
  // Vista 32-bit (HKLM32 == HKLM en Windows de 32 bits)
  if UninstallKeyHasVBCable(HKLM32, UNINST) then
  begin
    Result := True;
    exit;
  end;
  // Fallback: carpeta tipica del driver
  if DirExists(ExpandConstant('{commonpf64}\VB\CABLE')) or
     DirExists(ExpandConstant('{commonpf32}\VB\CABLE')) then
  begin
    Log('VB-CABLE detectado por carpeta VB\CABLE en Program Files');
    Result := True;
  end;
end;

// ---------------------------------------------------------------------------
// Wizard: pagina custom + pagina de descarga
// ---------------------------------------------------------------------------
function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  if Progress = ProgressMax then
    Log(Format('Descarga completada: %s', [FileName]));
  Result := True; // permitir continuar
end;

procedure InitializeWizard();
var
  InfoLabel: TNewStaticText;
  Detected: Boolean;
begin
  VBCableDownloaded := False;
  Detected := IsVBCableInstalled();

  VBCablePage := CreateCustomPage(wpSelectTasks,
    'Requisito: VB-Cable (micrófono virtual)',
    'Driver de audio virtual necesario / Required virtual audio driver');

  InfoLabel := TNewStaticText.Create(VBCablePage);
  InfoLabel.Parent := VBCablePage.Surface;
  InfoLabel.Left := 0;
  InfoLabel.Top := 0;
  InfoLabel.Width := VBCablePage.SurfaceWidth;
  InfoLabel.AutoSize := False;
  InfoLabel.WordWrap := True;
  InfoLabel.Height := ScaleY(120);
  InfoLabel.Caption :=
    'TraductorLive necesita el driver gratuito VB-CABLE de VB-Audio para ' +
    'enviar tu voz traducida a Google Meet como micrófono virtual.' + #13#10 + #13#10 +
    'VB-CABLE es donationware — www.vb-cable.com — si te resulta útil, ' +
    'considera donar a su autor.' + #13#10 + #13#10 +
    '(EN) TraductorLive needs the free VB-CABLE driver from VB-Audio. ' +
    'It is donationware — if you find it useful, please consider donating.';

  VBCableCheckBox := TNewCheckBox.Create(VBCablePage);
  VBCableCheckBox.Parent := VBCablePage.Surface;
  VBCableCheckBox.Left := 0;
  VBCableCheckBox.Top := InfoLabel.Top + InfoLabel.Height + ScaleY(12);
  VBCableCheckBox.Width := VBCablePage.SurfaceWidth;
  VBCableCheckBox.Height := ScaleY(20);
  VBCableCheckBox.Caption := 'Descargar e instalar VB-CABLE ahora (recomendado) / Download && install now';
  // Marcado por defecto SOLO si no se detecto ya instalado
  VBCableCheckBox.Checked := not Detected;

  if Detected then
  begin
    InfoLabel.Caption := InfoLabel.Caption + #13#10 + #13#10 +
      'Se detectó VB-CABLE ya instalado en este equipo. / VB-CABLE was detected on this PC.';
  end;

  // Pagina de descarga nativa de Inno 6.1+ (muestra progreso al usuario)
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing),
    SetupMessage(msgPreparingDesc), @OnDownloadProgress);
end;

// Descarga el ZIP al pulsar "Instalar" (wpReady -> siguiente). Si la descarga
// falla o el usuario la cancela, TraductorLive se instala igual (no bloquea).
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  // En instalacion silenciosa (/SILENT, /VERYSILENT) NO tocar VB-Cable: su
  // instalador es interactivo a proposito (donationware) y colgaria un
  // despliegue desatendido. El admin lo instala aparte.
  if WizardSilent then
    exit;
  if (CurPageID = wpReady) and (VBCableCheckBox <> nil) and VBCableCheckBox.Checked then
  begin
    DownloadPage.Clear;
    // Sin hash SHA256: VB-Audio puede republicar el Pack45 con firma nueva;
    // fijar un hash romperia el instalador. La URL es HTTPS del dominio oficial.
    DownloadPage.Add('{#VBCableZipUrl}', '{#VBCableZipName}', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
        VBCableDownloaded := True;
      except
        if DownloadPage.AbortedByUser then
          Log('Descarga de VB-CABLE cancelada por el usuario.')
        else
          SuppressibleMsgBox(
            'No se pudo descargar VB-CABLE (' + GetExceptionMessage + ').' + #13#10 +
            'TraductorLive se instalará igualmente. Puedes instalar VB-CABLE ' +
            'después desde www.vb-cable.com.',
            mbError, MB_OK, IDOK);
        VBCableDownloaded := False;
        // Result sigue True: NO bloqueamos la instalacion de TraductorLive
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

// ---------------------------------------------------------------------------
// Post-instalacion: descomprimir el ZIP y ejecutar el setup de VB-Audio
// VISIBLE (SW_SHOWNORMAL, sin argumentos de silencio).
// ---------------------------------------------------------------------------
function ExtractZip(const ZipPath, DestPath: String): Boolean;
var
  ResultCode: Integer;
  Args: String;
begin
  ForceDirectories(DestPath);
  // Expand-Archive existe en todo Windows 10/11 (PowerShell 5.1)
  Args := '-NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''' +
          ZipPath + ''' -DestinationPath ''' + DestPath + ''' -Force"';
  Result := Exec('powershell.exe', Args, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and
            (ResultCode = 0);
  if not Result then
    Log(Format('Expand-Archive fallo con codigo %d', [ResultCode]));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ZipPath, ExtractDir, SetupExe: String;
  ResultCode: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  if WizardSilent then
    exit;
  if (VBCableCheckBox = nil) or (not VBCableCheckBox.Checked) or (not VBCableDownloaded) then
    exit;

  ZipPath := ExpandConstant('{tmp}\{#VBCableZipName}');
  if not FileExists(ZipPath) then
  begin
    Log('ZIP de VB-CABLE no encontrado en {tmp}; se omite la instalacion del driver.');
    exit;
  end;

  ExtractDir := ExpandConstant('{tmp}\vbcable');
  if not ExtractZip(ZipPath, ExtractDir) then
  begin
    SuppressibleMsgBox(
      'No se pudo descomprimir el paquete de VB-CABLE. ' +
      'Instálalo manualmente desde www.vb-cable.com.',
      mbError, MB_OK, IDOK);
    exit;
  end;

  // x64 en Windows de 64 bits; fallback al setup de 32 bits
  SetupExe := ExtractDir + '\VBCABLE_Setup_x64.exe';
  if (not IsWin64) or (not FileExists(SetupExe)) then
    SetupExe := ExtractDir + '\VBCABLE_Setup.exe';

  if not FileExists(SetupExe) then
  begin
    Log('No se encontro VBCABLE_Setup*.exe tras descomprimir: ' + ExtractDir);
    SuppressibleMsgBox(
      'El paquete de VB-CABLE no contiene el instalador esperado. ' +
      'Instálalo manualmente desde www.vb-cable.com.',
      mbError, MB_OK, IDOK);
    exit;
  end;

  // VISIBLE a proposito (sin "-h"): el instalador de VB-Audio es donationware;
  // el usuario debe ver su ventana, el aviso de donacion y el dialogo de
  // confianza de driver de Windows. Esperamos a que termine para que {tmp}
  // no se borre antes de tiempo.
  Log('Lanzando instalador VB-CABLE visible: ' + SetupExe);
  if Exec(SetupExe, '', ExtractDir, SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) then
    Log(Format('Instalador VB-CABLE termino con codigo %d', [ResultCode]))
  else
    SuppressibleMsgBox(
      'No se pudo ejecutar el instalador de VB-CABLE. ' +
      'Instálalo manualmente desde www.vb-cable.com.',
      mbError, MB_OK, IDOK);
end;
