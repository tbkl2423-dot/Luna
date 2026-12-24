# Compila Luna Musica (la copia modificada de Sona). Necesita en el PATH: git, Flutter 3.50.4 y Rust; y Visual Studio
# Build Tools 2022 con "Desarrollo para el escritorio con C++". Uso: powershell -ExecutionPolicy Bypass -File compilar.ps1
# Pon la carpeta en una ruta corta (por ejemplo D:\Musica): con una larga, Visual Studio pasa de 260 caracteres y falla.
# No hace falta ATL ni el modo de desarrollador de Windows: los plugins se enlazan con "junctions" y no con enlaces simbólicos.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$enlaces = Join-Path $PSScriptRoot 'windows\flutter\ephemeral\.plugin_symlinks'
New-Item -ItemType Directory -Force $enlaces | Out-Null
function Join-Plugins {
    $lista = Join-Path $PSScriptRoot '.flutter-plugins-dependencies'
    if (-not (Test-Path -LiteralPath $lista)) { return }
    foreach ($p in (Get-Content -LiteralPath $lista -Raw | ConvertFrom-Json).plugins.windows) {
        $donde = Join-Path $enlaces $p.name
        if (-not (Test-Path -LiteralPath $donde)) { New-Item -ItemType Junction -Path $donde -Target $p.path.TrimEnd('\') | Out-Null }
    }
}
$ErrorActionPreference = 'Continue'  # Flutter escribe avisos en la salida de errores
flutter pub get          # la primera vez puede quejarse de los enlaces: por eso se hacen aquí abajo
Join-Plugins
flutter build windows --release
$codigo = $LASTEXITCODE
if ($codigo -eq 0) { Write-Host "Listo: $PSScriptRoot\build\windows\x64\runner\Release (cópialo a <Luna>\Programas\LunaMusica)" }
exit $codigo
