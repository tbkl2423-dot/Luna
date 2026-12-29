"""Tareas automáticas (Programador de tareas, carpeta \\MiSistema\\). Ninguna usa IA.

- Vigia   : al iniciar sesión; proceso pequeño residente (modo juego automático + muestras de sensores).
- Informe : al iniciar sesión (+3 min, para no competir con el arranque) y a las 9:00; uno por día.
- SMART   : solo si la IA lo decidió en `luna hardware` (smart_diario). Pide admin UNA vez para crearla.
            Su script va DENTRO de la tarea (protegida por Windows), no en un archivo que se pueda editar:
            así no queda una puerta para correr código cualquiera como administrador.
`luna automaticos instalar | quitar | estado`. Las tareas de recordatorios del asistente no se tocan.
"""
import base64
import sys
from pathlib import Path

from .herramientas.sistema import bitacora, como_admin, datos_ps, ps

RAIZ = Path(__file__).resolve().parent.parent
TAREAS_USUARIO = ("Vigia", "Informe")

USUARIO_PS = r"""
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
     -MultipleInstances IgnoreNew -Priority 7
# Vigía: sin límite de tiempo y se relanza si se cae.
$sv = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -Priority 7
$a = New-ScheduledTaskAction -Execute $datos.pythonw -Argument '-m luna vigia' -WorkingDirectory $datos.dir
# Al iniciar sesión y, cada 5 min, si no está corriendo (IgnoreNew: nunca hay dos). RestartCount solo la levantaba 3 veces.
$tv = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$tv.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition
Register-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'Vigia' -Action $a -Settings $sv -Force `
  -Trigger $tv | Out-Null
$t1 = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; $t1.Delay = 'PT3M'
$a = New-ScheduledTaskAction -Execute $datos.pythonw -Argument '-m luna informe --notificar' -WorkingDirectory $datos.dir
Register-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'Informe' -Action $a -Settings $s -Force `
  -Trigger @($t1, (New-ScheduledTaskTrigger -Daily -At 9:00)) | Out-Null
Start-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'Vigia'
'Tareas Vigia e Informe creadas; vigía iniciada.'
"""

# 2026-12-27: Windows daba 0 % de desgaste en discos con 22 % y 12 %. Se leen los datos crudos de cada disco (la librería de
# LibreHardwareMonitor) y los juzga Luna (informe.smart). Lo de Windows queda solo si la librería no está.
SMART_LECTURA = r"""
$f = '{archivo}'; $lib = '{libreria}'; $d = @()
try {{
  Get-ChildItem -LiteralPath $lib -Filter *.dll -ErrorAction Stop | ForEach-Object {{ try {{ [void][Reflection.Assembly]::LoadFrom($_.FullName) }} catch {{}} }}
  $m = [DiskInfoToolkit.StorageManager]; $m::ReloadStorages()
  $d = @($m::Storages | Where-Object {{ $_.Smart }} | ForEach-Object {{ $_.Update(); $s = $_.Smart
    [pscustomobject]@{{ fuente = 'disco'; nombre = "$($_.Model)".Trim(); ssd = [bool]$_.IsSSD; nvme = [bool]$_.IsNVMe; estado = "$($s.DiskStatus)";
      vida = $s.Life; temp = $s.Temperature; horas = $s.MeasuredPowerOnHours; horas2 = $s.DetectedPowerOnHours
      atributos = @($s.SmartAttributes | ForEach-Object {{ [pscustomobject]@{{ id = [int]$_.Info.ID; nombre = "$($_.Info.Name)";
        actual = [int]$_.Attribute.CurrentValue; peor = [int]$_.Attribute.WorstValue; umbral = [int]$_.Attribute.Threshold; crudo = [uint64]$_.Attribute.RawValueULong }} }}) }} }})
}} catch {{ $falla = "$_" }}
if (-not $d.Count) {{
  $d = @(Get-PhysicalDisk | ForEach-Object {{ $c = $_ | Get-StorageReliabilityCounter
    [pscustomobject]@{{ fuente = 'windows'; falla = $falla; nombre = $_.FriendlyName; tipo = "$($_.MediaType)"; salud = "$($_.HealthStatus)";
      Temperature = $c.Temperature; Wear = $c.Wear; PowerOnHours = $c.PowerOnHours;
      ReadErrorsUncorrected = $c.ReadErrorsUncorrected; ReadErrorsTotal = $c.ReadErrorsTotal }} }}) }}
if (Test-Path $f) {{ Remove-Item $f -Force }}  # borrar antes de escribir: si alguien dejó un enlace en su lugar, no se sigue
ConvertTo-Json -InputObject $d -Depth 5 | Out-File -Encoding utf8 $f
# Espacio libre contado en el mapa de cada disco; el de Windows solo se anota al lado para compararlos.
$g = '{espacio}'; $e = @()
try {{ Add-Type -TypeDefinition ([IO.File]::ReadAllText('{contador}'))
  $e = @([IO.DriveInfo]::GetDrives() | Where-Object {{ $_.DriveType -eq 'Fixed' -and $_.IsReady }} | ForEach-Object {{ $l = $_.Name.Substring(0,1); $n = $null; $m = ''
    try {{ $n = [Espacio]::Libre($l) }} catch {{ $m = "$($_.Exception.GetBaseException().Message)" }}
    [pscustomobject]@{{ letra = $l; libre = $n; windows = $_.TotalFreeSpace; total = $_.TotalSize; falla = $m }} }})
}} catch {{ $e = @([pscustomobject]@{{ letra = ''; libre = $null; falla = "$_" }}) }}
if (Test-Path $g) {{ Remove-Item $g -Force }}
ConvertTo-Json -InputObject $e | Out-File -Encoding utf8 $g
"""

SMART_PS = r"""
$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless powershell -NoProfile -EncodedCommand $($datos.codificado)"
$t1 = New-ScheduledTaskTrigger -AtLogOn -User $datos.usuario; $t1.Delay = 'PT1M'
$p = New-ScheduledTaskPrincipal -UserId $datos.usuario -LogonType Interactive -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'SMART' -Action $a -Principal $p -Settings $s -Force `
  -Trigger @($t1, (New-ScheduledTaskTrigger -Daily -At 8:58)) | Out-Null
Start-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'SMART'
'Tarea SMART creada (lee la salud de los discos una vez al día).'
"""


def instalar_smart(cfg):
    """La tarea diaria que lee los discos. Se rehace si Luna cambia de carpeta: la vieja seguía escribiendo en la anterior."""
    import os
    from . import sensores
    q = lambda x: str(x).replace("'", "''")  # noqa: E731
    lib = os.path.expandvars(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"])
    script = SMART_LECTURA.format(archivo=q((sensores.carpeta(cfg) / "smart.json").resolve()), libreria=q(lib),
                                  espacio=q((sensores.carpeta(cfg) / "espacio_disco.json").resolve()),
                                  contador=q(Path(__file__).with_name("contar_espacio.cs")))
    datos = {"codificado": base64.b64encode(script.encode("utf-16-le")).decode(),
             "usuario": f"{os.environ.get('USERDOMAIN', '')}\\{os.environ['USERNAME']}".lstrip("\\")}
    return como_admin(datos_ps(datos) + SMART_PS)[0]


def instalar(cfg, con_smart=True):
    from . import sensores
    log = []
    texto, _ = ps(datos_ps({"pythonw": str(Path(sys.executable).with_name("pythonw.exe")), "dir": str(RAIZ)}) + USUARIO_PS)
    log.append(texto)
    from . import red_router
    try:  # 2026-12-22: solo existía en la PC donde se puso a mano; en las demás no se medía la latencia
        log.append(f"Sensor de red: {red_router.instalar().strip()}")
    except Exception as e:  # noqa: BLE001 - lo demás queda instalado; `luna salud` lo marca
        log.append(f"Sensor de red: no quedó ({e})")
    if con_smart and cfg["sensores"].get("smart_diario") and cfg["sensores"].get("smart") == "admin":
        try:
            log.append(instalar_smart(cfg))
        except PermissionError:
            log.append("SMART: cancelaste el permiso de administrador; lo demás quedó instalado.")
    resultado = "\n".join(log)
    bitacora("automaticos", "aplicado", {"tareas": [*TAREAS_USUARIO, "SMART"] if con_smart else list(TAREAS_USUARIO)},
             None, resultado, origen="automaticos")
    return resultado


def quitar(cfg):
    from . import vigia
    vigia.desactivar_juego(cfg)  # si estaba en modo juego, deja todo como estaba
    texto, _ = ps("foreach ($n in 'Vigia','Informe') { Stop-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName $n "
                  "-ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName $n "
                  "-Confirm:$false -ErrorAction SilentlyContinue; \"Quitada: $n\" }")
    existe, _ = ps("if (Get-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'SMART' -ErrorAction SilentlyContinue) { 'si' }")
    if existe.strip() == "si":
        try:
            texto += "\n" + como_admin("Unregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'SMART' -Confirm:$false; "
                                       "'Quitada: SMART'")[0]
        except PermissionError:
            texto += "\nSMART sigue (cancelaste el permiso de administrador)."
    bitacora("automaticos", "deshecho", {}, None, texto, origen="automaticos")
    return texto


def estado(cfg):
    from . import sensores, vigia
    texto, _ = ps("Get-ScheduledTask -TaskPath '\\MiSistema\\' -ErrorAction SilentlyContinue | "
                  "Where-Object TaskName -in 'Vigia','Informe','SMART','Optimizar' | ForEach-Object { $i = $_ | Get-ScheduledTaskInfo; "
                  "\"$($_.TaskName): $($_.State), última vez $($i.LastRunTime), resultado $($i.LastTaskResult)\" }")
    e = vigia.estadisticas(cfg, "0")
    juego = (sensores.carpeta(cfg) / "vigia_estado.json").exists()
    return ((texto or "No hay tareas automáticas instaladas (`luna automaticos instalar`).")
            + f"\nMuestras guardadas: {e['muestras'] if e else 0}. Modo juego automático: "
            + ("ACTIVO ahora" if juego else "en espera"))
