# Instala Luna en esta computadora (2026-12-16). Clic derecho -> "Ejecutar con PowerShell", o:
#   powershell -ExecutionPolicy Bypass -File <disco>:\Luna\Instalar\Instalar-Luna.ps1
# Funciona desde cualquier letra de disco: todo sale de dónde está esta carpeta. Se puede repetir sin dañar nada.
param([switch]$DesdeGitHub)

$ErrorActionPreference = 'Stop'

if ($DesdeGitHub) {
    $repo = 'tbkl2423-dot/Luna'
    $carpetaActual = (Get-Location).ProviderPath
    $destino = Join-Path $carpetaActual 'Luna'
    if (Test-Path -LiteralPath $destino) {
        throw 'Ya existe una carpeta Luna. Abre PowerShell en otra carpeta para instalar.'
    }

    $token = & gh auth token --hostname github.com
    if ($LASTEXITCODE -ne 0 -or -not $token) {
        throw 'Inicia sesión en GitHub CLI con la cuenta que aceptó la invitación.'
    }

    $temporal = Join-Path $carpetaActual ('Luna-descarga-' + [guid]::NewGuid().ToString('N'))
    $zip = Join-Path $temporal 'Luna.zip'
    $archivos = Join-Path $temporal 'archivos'
    New-Item -ItemType Directory -Path $temporal | Out-Null
    $progresoAnterior = $ProgressPreference
    try {
        Write-Host 'Descargando Luna desde GitHub...'
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri "https://api.github.com/repos/$repo/zipball/main" `
            -Headers @{ Authorization = "Bearer $token"; Accept = 'application/vnd.github+json' } -OutFile $zip
        New-Item -ItemType Directory -Path $archivos | Out-Null
        & tar.exe -xf $zip -C $archivos --strip-components 1
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $archivos 'Instalar\Instalar-Luna.ps1'))) {
            throw 'La descarga de GitHub no contiene el instalador de Luna.'
        }
        $origen = (Resolve-Path -LiteralPath $archivos).ProviderPath
        if ($origen -ne $archivos -or (Split-Path -Parent $origen) -ne $temporal -or
            (Split-Path -Parent $destino) -ne $carpetaActual) {
            throw 'La carpeta extraída o el destino están fuera de la ubicación de instalación.'
        }
        [IO.Directory]::Move($origen, $destino)
    } finally {
        $token = $null
        $ProgressPreference = $progresoAnterior
        $rutaTemporal = (Resolve-Path -LiteralPath $temporal).ProviderPath
        if ($rutaTemporal -eq $temporal -and (Split-Path -Parent $rutaTemporal) -eq $carpetaActual) {
            Remove-Item -LiteralPath $rutaTemporal -Recurse -Force
        }
    }

    $instalador = Join-Path $destino 'Instalar\Instalar-Luna.ps1'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $instalador
    return
}

# Un solo aviso de administrador para todo (tareas con permisos altos, driver PawnIO).
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit',
        '-File', "`"$PSCommandPath`""
    exit
}

$L = Split-Path -Parent $PSScriptRoot           # ...\Luna
$S = Join-Path $L 'Sistema'
Write-Host "Luna en $L" -ForegroundColor Cyan

# 1. Python 3.12.
function Find-Python {
    foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", 'C:\Program Files\Python312\python.exe')) {
        if (Test-Path $c) { return $c }
    }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) { $r = & py.exe -3.12 -c 'import sys; print(sys.executable)' 2>$null; if ($LASTEXITCODE -eq 0) { return $r.Trim() } }
    return $null
}
$python = Find-Python
if (-not $python) {
    Write-Host 'Instalando Python 3.12 (winget)...'
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $python = Find-Python
    if (-not $python) { throw 'No pude instalar Python 3.12. Instálalo de python.org y vuelve a correr esto.' }
}

# 2. Entornos de Luna: se usan los que vienen en la carpeta; si no sirven en esta PC, se crean de nuevo.
function Repair-Venv($carpeta, $requisitos, $prueba) {
    $exe = Join-Path $carpeta 'Scripts\python.exe'
    if (Test-Path $exe) {
        & $exe -c $prueba 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Host "  $carpeta sirve."; return }
    }
    Write-Host "  Creando $carpeta (unos minutos)..."
    & $python -m venv --clear $carpeta
    if ($LASTEXITCODE -ne 0) { throw "No pude crear $carpeta." }
    & $exe -m pip install --upgrade pip -q
    & $exe -m pip install -r $requisitos -q
    if ($LASTEXITCODE -ne 0) { throw "No pude instalar las dependencias de $carpeta." }
}
$env:PYTHONPATH = $S
Push-Location $S
Repair-Venv (Join-Path $S '.venv') (Join-Path $S 'requirements.txt') 'import luna.nucleo, psutil, filelock'
$extras = Join-Path $S '.venv-extras'
try { Repair-Venv $extras (Join-Path $PSScriptRoot 'requirements-extras.txt') 'import docling, crawl4ai' }
catch { Write-Host "  .venv-extras (luna lee / luna investiga) no se pudo preparar: $_" -ForegroundColor Yellow }
Pop-Location

# 3. Comandos `luna` e `ia` en la consola.
$bin = Join-Path $env:USERPROFILE '.local\bin'
New-Item -ItemType Directory -Force $bin | Out-Null
$cmd = "@echo off`r`nset PYTHONIOENCODING=utf-8`r`nset PYTHONPATH=$S`r`nif `"%~1`"==`"`" goto consola`r`n" +
       "`"$S\.venv\Scripts\python.exe`" -m luna %*`r`nexit /b %errorlevel%`r`n:consola`r`n" +
       "`"$S\.venv\Scripts\python.exe`" -m luna consola`r`n"
foreach ($n in 'luna', 'ia') { [IO.File]::WriteAllText((Join-Path $bin "$n.cmd"), $cmd) }

# 4. Prepara las rutas. La pantalla de carga instala Ollama si falta.
$modelos = Join-Path $L 'Modelos'
if (Test-Path (Join-Path $modelos 'manifests')) {
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $modelos, 'User')
    $env:OLLAMA_MODELS = $modelos
}
$path = [Environment]::GetEnvironmentVariable('Path', 'User')
$partes = @($path -split ';' | Where-Object { $_ })
if ($partes -notcontains $bin) { $partes += $bin }
[Environment]::SetEnvironmentVariable('Path', ($partes -join ';'), 'User')

# 5. Lo demás lo hace Luna: tareas, driver PawnIO, sensores, ventiladores y Norbanner.
Push-Location $S
# 6. Primer arranque (2026-12-16): pantalla de carga con porcentaje y tiempo; escanea el equipo (laptop o
#    escritorio), drivers oficiales (NVIDIA de nvidia.com tras investigarlos), apps de Luna, optimiza, ordena la
#    carpeta del usuario y al final pregunta qué duplicados y programas quitar. Se puede repetir.
& (Join-Path $S '.venv\Scripts\python.exe') -m luna.primer_arranque
$resultado = $LASTEXITCODE
Pop-Location
if ($resultado -ne 0) { throw 'No se completó la preparación de Ollama, los modelos o Norbanner. Revisa el informe y vuelve a ejecutar el instalador.' }
Write-Host "`nListo. Abre una consola nueva y escribe: luna" -ForegroundColor Green
