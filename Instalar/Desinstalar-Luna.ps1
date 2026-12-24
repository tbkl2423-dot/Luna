# Desinstala Luna de esta computadora (2026-12-21: "las personas que lo quieran desinstalar, que tengan un código para
# una desinstalación fácil y efectiva"). Desde GitHub (README.md) o:
#   powershell -ExecutionPolicy Bypass -File <disco>:\Luna\Instalar\Desinstalar-Luna.ps1
#
# Qué quita: las tareas de Luna, sus procesos, los comandos luna/ia, sus variables de entorno, Moon (el escritorio de
# Luna) y la carpeta de Luna. Opcional: los programas que Luna instala (Ollama, OBS...) y tus datos de Luna.
# Los ajustes de Windows se regresan con el punto de restauración que Luna creó al instalarse (se ofrece abrirlo).
#
# Opciones: -Carpeta <ruta de Luna>  -Todo (también los programas que instaló Luna)  -BorrarDatos  -Si (sin preguntar)
param(
    [string]$Carpeta,
    [switch]$Todo,
    [switch]$BorrarDatos,
    [switch]$Si
)
$ErrorActionPreference = 'Continue'
$Host.UI.RawUI.WindowTitle = 'Desinstalar Luna'

function Write-Paso([string]$t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }
function Write-Ok([string]$t) { Write-Host "   $t" -ForegroundColor Green }
function Write-Aviso([string]$t) { Write-Host "   $t" -ForegroundColor Yellow }
function Read-SiNo([string]$Pregunta, [bool]$Defecto) {
    if ($Si) { return $Defecto }
    $op = if ($Defecto) { 'S/n' } else { 's/N' }
    $r = Read-Host "$Pregunta ($op)"
    if (-not $r) { return $Defecto }
    return $r.Trim().ToLower().StartsWith('s')
}

# ---------------------------------------------------------------- dónde está Luna
function Find-Luna {
    $candidatos = @()
    if ($Carpeta) { $candidatos += $Carpeta }
    $cmd = Join-Path $env:USERPROFILE '.local\bin\luna.cmd'
    if (Test-Path -LiteralPath $cmd) {
        $m = Select-String -LiteralPath $cmd -Pattern '^set PYTHONPATH=(.+)\\Sistema\s*$' | Select-Object -First 1
        if ($m) { $candidatos += $m.Matches[0].Groups[1].Value }
    }
    if ($PSScriptRoot -and (Split-Path -Leaf $PSScriptRoot) -eq 'Instalar') { $candidatos += (Split-Path -Parent $PSScriptRoot) }
    foreach ($c in $candidatos) {
        if (-not $c) { continue }
        $c = $c.TrimEnd('\')
        $esRaiz = ($c.Length -le 3) -or ($c -ieq $env:USERPROFILE) -or ($c -ieq $env:SystemRoot)
        if (-not $esRaiz -and (Test-Path -LiteralPath (Join-Path $c 'Sistema\luna\__main__.py'))) { return (Resolve-Path -LiteralPath $c).ProviderPath }
    }
    return $null
}

# ---------------------------------------------------------------- administrador (y fuera de la carpeta de Luna)
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
$L = Find-Luna
$dentro = $PSCommandPath -and $L -and $PSCommandPath.StartsWith($L, [StringComparison]::OrdinalIgnoreCase)
if (-not $admin -or $dentro) {
    # Una copia en TEMP: el script no puede borrar la carpeta desde la que corre.
    $copia = Join-Path $env:TEMP 'Desinstalar-Luna.ps1'
    if ($PSCommandPath -and $PSCommandPath -ne $copia) { Copy-Item -LiteralPath $PSCommandPath $copia -Force }
    $argumentos = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$copia`"")
    if ($L) { $argumentos += @('-Carpeta', "`"$L`"") }
    if ($Todo) { $argumentos += '-Todo' }
    if ($BorrarDatos) { $argumentos += '-BorrarDatos' }
    if ($Si) { $argumentos += '-Si' }
    try {
        Start-Process powershell.exe -ArgumentList $argumentos -Verb RunAs -ErrorAction Stop | Out-Null
    } catch {
        Write-Host 'Para desinstalar Luna hay que aceptar el aviso de administrador de Windows.' -ForegroundColor Red
    }
    exit
}

Write-Host ''
Write-Host '  Desinstalar Luna' -ForegroundColor White
Write-Host '  ----------------'
if (-not $L) {
    Write-Aviso 'No encontré la carpeta de Luna (busqué el comando luna y la carpeta de este script).'
    if (-not $Si) { $L = Read-Host '   Escribe la ruta de la carpeta Luna (o Enter para quitar solo lo demás)' }
    if ($L -and -not (Test-Path -LiteralPath (Join-Path $L 'Sistema\luna\__main__.py'))) {
        Write-Aviso "Eso no parece la carpeta de Luna: no borro ninguna carpeta."
        $L = $null
    }
}
if ($L) { Write-Host "   Carpeta de Luna: $L" }

# Programas que Luna instala (los que puede bajar el instalador). Moon siempre se quita: es el escritorio de Luna.
$programas = @(
    @{ nombre = 'Ollama (la IA local)'; patron = '^Ollama' },
    @{ nombre = 'OBS Studio'; patron = '^OBS Studio' },
    @{ nombre = 'Lively Wallpaper'; patron = '^Lively Wallpaper' },
    @{ nombre = 'Windhawk'; patron = '^Windhawk' },
    @{ nombre = 'TranslucentTB'; patron = '^TranslucentTB' },
    @{ nombre = 'PawnIO (lectura de sensores)'; patron = '^PawnIO' },
    @{ nombre = 'Intel Driver & Support Assistant'; patron = '^Intel.*Driver.*Support Assistant' },
    @{ nombre = 'Node.js'; patron = '^Node\.js' }
)
function Get-Desinstalables([string]$patron) {
    $claves = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
              'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
              'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
    Get-ItemProperty $claves -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match $patron -and $_.UninstallString }
}
$hay = @($programas | Where-Object { Get-Desinstalables $_.patron })

Write-Host ''
Write-Host '   Se quitará: las tareas y procesos de Luna, los comandos luna e ia, Moon (su escritorio) y la carpeta de Luna.'
if ($hay.Count -and -not $Todo) {
    Write-Host '   Luna también instala programas que quizá usas para otras cosas:'
    foreach ($p in $hay) { Write-Host "     - $($p.nombre)" }
    $Todo = Read-SiNo '   ¿Desinstalar también esos programas?' $false
}
$conservarDatos = -not $BorrarDatos
if ($L -and (Test-Path -LiteralPath (Join-Path $L 'Datos')) -and -not $BorrarDatos) {
    $conservarDatos = -not (Read-SiNo '   ¿Borrar también tus datos de Luna (memoria, notas, fondos, respaldos)?' $false)
}
$deshacer = $L -and (Read-SiNo '   ¿Regresar los programas de inicio y los archivos que Luna ordenó a como estaban?' $true)
if (-not (Read-SiNo '   ¿Desinstalar Luna ahora?' $true)) { Write-Host 'No cambié nada.'; exit }

# ---------------------------------------------------------------- 1. deshacer lo reversible (con Luna aún instalada)
$py = if ($L) { Join-Path $L 'Sistema\.venv\Scripts\python.exe' } else { $null }
if ($deshacer -and $py -and (Test-Path -LiteralPath $py)) {
    Write-Paso 'Regresando el inicio de Windows y los archivos ordenados'
    Push-Location (Join-Path $L 'Sistema')
    $env:PYTHONPATH = Join-Path $L 'Sistema'
    & $py -m luna.primer_arranque deshacer 2>&1 | ForEach-Object { Write-Host "   $_" }
    Pop-Location
}

# Luna apartó los motores de Ollama que esta PC no usa: se regresan para que Ollama quede como lo hizo su autor.
if ($py -and (Test-Path -LiteralPath $py)) {
    Push-Location (Join-Path $L 'Sistema')
    $env:PYTHONPATH = Join-Path $L 'Sistema'
    & $py -c 'from luna import motor, nucleo; print(motor.restaurar(nucleo.cargar_config(), lambda: True)[0])' 2>&1 | ForEach-Object { Write-Host "   $_" }
    Pop-Location
}

# ---------------------------------------------------------------- 2. tareas programadas
Write-Paso 'Quitando las tareas de Luna'
$tareas = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
    $accion = (@($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments) $($_.WorkingDirectory)" }) -join ' ')
    $_.TaskPath -in '\MiSistema\', '\Luna\' -or ($L -and $accion.IndexOf($L, [StringComparison]::OrdinalIgnoreCase) -ge 0)
})
foreach ($t in $tareas) {
    Stop-ScheduledTask -TaskPath $t.TaskPath -TaskName $t.TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskPath $t.TaskPath -TaskName $t.TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Ok "$($t.TaskPath)$($t.TaskName)"
}
if (-not $tareas.Count) { Write-Ok 'No había tareas de Luna.' }
foreach ($ruta in '\MiSistema\', '\Luna\') {  # la carpeta vacía del Programador de tareas
    try {
        $svc = New-Object -ComObject Schedule.Service; $svc.Connect()
        $svc.GetFolder('\').DeleteFolder($ruta.Trim('\'), 0)
    } catch { }
}

# El permiso para medir FPS, solo si lo puso Luna.
$marcaFps = Join-Path $env:LOCALAPPDATA 'Luna\presentmon\grupo_puesto.txt'
if (Test-Path -LiteralPath $marcaFps) {
    try {
        Remove-LocalGroupMember -SID 'S-1-5-32-559' -Member ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -ErrorAction Stop
        Write-Ok 'Permiso para medir FPS'
    } catch { }
}

# ---------------------------------------------------------------- 3. procesos
Write-Paso 'Cerrando los procesos de Luna'
$cerrados = 0
if ($L) {
    foreach ($p in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
        $ruta = "$($p.ExecutablePath) $($p.CommandLine)"
        if ($p.ProcessId -ne $PID -and $ruta.IndexOf($L, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; $cerrados++
        }
    }
}
foreach ($n in 'Norbanner', 'norbanner-settings', 'Moon') { Get-Process -Name $n -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
if ($Todo) { Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
Write-Ok "$cerrados proceso(s) cerrados."

# ---------------------------------------------------------------- 4. desinstalar programas
function Uninstall-Programa([string]$nombre, [string]$patron) {
    foreach ($e in @(Get-Desinstalables $patron)) {
        $cmd = if ($e.QuietUninstallString) { $e.QuietUninstallString } else { $e.UninstallString }
        if ($cmd -match 'msiexec' -and $cmd -match '\{[0-9A-F-]+\}') {
            $p = Start-Process msiexec.exe -ArgumentList "/x $($Matches[0]) /qn /norestart" -Wait -PassThru
        } else {
            if ($cmd -match '^"([^"]+)"\s*(.*)$') { $exe, $resto = $Matches[1], $Matches[2] }
            else { $exe, $resto = ($cmd -split ' ', 2)[0], (($cmd -split ' ', 2) + '')[1] }
            if (-not $e.QuietUninstallString) {  # sin modo silencioso declarado: Inno (unins000.exe) o NSIS
                $silencio = if ((Split-Path -Leaf $exe) -match '^unins\d+\.exe$') { '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' } else { '/S' }
                $resto = "$resto $silencio".Trim()
            }
            $p = Start-Process -FilePath $exe -ArgumentList $resto -Wait -PassThru -ErrorAction SilentlyContinue
        }
        if ($p -and $p.ExitCode -in 0, 3010) { Write-Ok "$($e.DisplayName) desinstalado." }
        else { Write-Aviso "$($e.DisplayName): el desinstalador terminó con $(if ($p) { $p.ExitCode } else { 'error' }); quítalo desde Configuración → Aplicaciones." }
    }
}
Write-Paso 'Desinstalando Moon (el escritorio de Luna)'
Uninstall-Programa 'Moon' '^(Moon|Norbanner)\b'
# Los datos del motor de música (Luna Musica) llevan la sesión de la cuenta: no se dejan atrás.
foreach ($c in "$env:APPDATA\Norbanner", "$env:LOCALAPPDATA\Norbanner",
              "$env:LOCALAPPDATA\luna_musica", "$env:LOCALAPPDATA\LunaMusica",
              "$env:APPDATA\Luna (basado en Sona, Sona Contributors)",
              "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Moon.lnk",
              "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Norbanner.lnk") {
    if (Test-Path -LiteralPath $c) { Remove-Item -LiteralPath $c -Recurse -Force -ErrorAction SilentlyContinue }
}
if ($Todo) {
    Write-Paso 'Desinstalando los programas que instala Luna'
    foreach ($p in $hay) { Uninstall-Programa $p.nombre $p.patron }
}

# ---------------------------------------------------------------- 5. comandos y variables de entorno
Write-Paso 'Quitando los comandos luna e ia'
$bin = Join-Path $env:USERPROFILE '.local\bin'
foreach ($n in 'luna.cmd', 'ia.cmd') { Remove-Item -LiteralPath (Join-Path $bin $n) -Force -ErrorAction SilentlyContinue }
if ((Test-Path -LiteralPath $bin) -and -not (Get-ChildItem -LiteralPath $bin -Force)) {
    Remove-Item -LiteralPath $bin -Force -ErrorAction SilentlyContinue
    $path = [Environment]::GetEnvironmentVariable('Path', 'User')
    $nuevo = (@($path -split ';' | Where-Object { $_ -and $_.TrimEnd('\') -ine $bin }) -join ';')
    [Environment]::SetEnvironmentVariable('Path', $nuevo, 'User')
}
$modelos = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User')
if ($modelos -and ($Todo -or ($L -and $modelos.StartsWith($L, [StringComparison]::OrdinalIgnoreCase)))) {
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $null, 'User')
}
Write-Ok 'Listo.'

# ---------------------------------------------------------------- 6. archivos de Luna
Write-Paso 'Borrando los archivos de Luna'
Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'Luna') -Recurse -Force -ErrorAction SilentlyContinue
$quedan = @()
if ($L) {
    Start-Sleep -Seconds 2  # que Windows suelte los archivos de los procesos recién cerrados
    foreach ($h in @(Get-ChildItem -LiteralPath $L -Force)) {
        if ($conservarDatos -and $h.Name -eq 'Datos') { continue }
        Remove-Item -LiteralPath $h.FullName -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $h.FullName) {
            & cmd.exe /c "rd /s /q `"$($h.FullName)`"" 2>$null
            if (Test-Path -LiteralPath $h.FullName) { $quedan += $h.FullName }
        }
    }
    if (-not $conservarDatos -and -not $quedan.Count) { Remove-Item -LiteralPath $L -Force -ErrorAction SilentlyContinue }
    if ($quedan.Count) {
        Write-Aviso 'Algunos archivos estaban en uso; se borran al reiniciar:'
        foreach ($q in $quedan) { Write-Aviso "  $q" }
        # MoveFileEx(MOVEFILE_DELAY_UNTIL_REBOOT) no borra carpetas con contenido: una tarea de una sola vez sí.
        $rd = (@($quedan | ForEach-Object { "rd /s /q `"$_`"" }) -join ' & ')
        if (-not $conservarDatos) { $rd += " & rd /q `"$L`"" }
        $accion = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c $rd & schtasks /delete /tn LunaBorrarRestos /f"
        Register-ScheduledTask -TaskName 'LunaBorrarRestos' -Action $accion -Trigger (New-ScheduledTaskTrigger -AtStartup) `
            -User 'SYSTEM' -RunLevel Highest -Force -ErrorAction SilentlyContinue | Out-Null
    }
    if ($conservarDatos -and (Test-Path -LiteralPath (Join-Path $L 'Datos'))) { Write-Ok "Tus datos se quedaron en $(Join-Path $L 'Datos')." }
    else { Write-Ok 'Carpeta de Luna borrada.' }
}

# ---------------------------------------------------------------- 7. escritorio de Windows de vuelta
Write-Paso 'Regresando el escritorio de Windows'
Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer.exe }
Write-Ok 'Listo.'

Write-Host ''
Write-Host '  Luna se desinstaló. Gracias por probarla.' -ForegroundColor Green
Write-Host '  Los ajustes de Windows que hizo (servicios, energía, drivers) se regresan con el punto de restauración'
Write-Host '  que Luna creó al instalarse.'
if (Read-SiNo '  ¿Abrir Restaurar sistema para elegir ese punto?' $false) { Start-Process rstrui.exe }
if (-not $Si) { Read-Host '  Enter para cerrar' | Out-Null }
