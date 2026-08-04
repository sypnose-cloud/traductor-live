# build.ps1 - TraductorLive (Sypnose)
# Venv limpio + pip install + PyInstaller onedir + verificacion de los 3 exes.
# Uso:  powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

$VenvDir = Join-Path $PSScriptRoot '.venv-build'
$DistDir = Join-Path $PSScriptRoot 'dist\TraductorLive'

Write-Host '=== TraductorLive build ===' -ForegroundColor Cyan

# --- 1. Venv limpio ---
if (Test-Path $VenvDir) {
    Write-Host '[1/5] Eliminando venv anterior...' -ForegroundColor Yellow
    Remove-Item -Recurse -Force $VenvDir
}

Write-Host '[1/5] Creando venv limpio (.venv-build)...' -ForegroundColor Cyan
$pyLauncher = Get-Command 'py' -ErrorAction SilentlyContinue
if ($pyLauncher) {
    & py -3.13 -m venv $VenvDir
} else {
    Write-Host 'Launcher "py" no encontrado - usando "python" del PATH.' -ForegroundColor Yellow
    & python -m venv $VenvDir
}
if ($LASTEXITCODE -ne 0) {
    Write-Host 'ERROR: no se pudo crear el venv (se requiere Python 3.13).' -ForegroundColor Red
    exit 1
}

$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: no existe $VenvPython tras crear el venv." -ForegroundColor Red
    exit 1
}

& $VenvPython --version

# --- 2. Dependencias ---
Write-Host '[2/5] Actualizando pip...' -ForegroundColor Cyan
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { Write-Host 'ERROR: fallo actualizando pip.' -ForegroundColor Red; exit 1 }

Write-Host '[3/5] Instalando requirements.txt + pyinstaller...' -ForegroundColor Cyan
& $VenvPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt') pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Host 'ERROR: fallo pip install.' -ForegroundColor Red; exit 1 }

# --- 3. Build PyInstaller (onedir, NUNCA onefile) ---
Write-Host '[4/5] Ejecutando PyInstaller (traductor.spec)...' -ForegroundColor Cyan
& $VenvPython -m PyInstaller (Join-Path $PSScriptRoot 'traductor.spec') --noconfirm
if ($LASTEXITCODE -ne 0) { Write-Host 'ERROR: fallo PyInstaller.' -ForegroundColor Red; exit 1 }

# --- 4. Verificacion: los 3 exes deben existir ---
Write-Host '[5/5] Verificando exes en dist\TraductorLive...' -ForegroundColor Cyan
$RequiredExes = @('TraductorLive.exe', 'ChannelA.exe', 'ChannelB.exe')
$Missing = @()

foreach ($exe in $RequiredExes) {
    $exePath = Join-Path $DistDir $exe
    if (Test-Path $exePath) {
        $sizeMB = [math]::Round((Get-Item $exePath).Length / 1MB, 2)
        Write-Host ("  OK  {0,-20} {1,8} MB" -f $exe, $sizeMB) -ForegroundColor Green
    } else {
        $Missing += $exe
        Write-Host ("  FALTA  {0}" -f $exe) -ForegroundColor Red
    }
}

if ($Missing.Count -gt 0) {
    Write-Host ("ERROR: faltan exes: {0}" -f ($Missing -join ', ')) -ForegroundColor Red
    exit 1
}

$totalMB = [math]::Round(((Get-ChildItem -Recurse $DistDir | Measure-Object Length -Sum).Sum) / 1MB, 2)
Write-Host ("BUILD OK - dist\TraductorLive completo ({0} MB total)." -f $totalMB) -ForegroundColor Green
exit 0
