"""`luna inicio`: la IA cancela de forma permanente (hasta que lo reviertas) lo que arranca con Windows y no sirve
para jugar ni hacer stream.

- listar(): programas de inicio (Run del registro y carpeta Inicio) y servicios de TERCEROS en automático (fuera de
  C:\\Windows). Solo lee.
- La IA decide quitar / dejar para cada uno; red de seguridad en CÓDIGO: drivers, audio/micrófono, OBS, Discord,
  Ollama, Python, MiSistema, seguridad... nunca se ofrecen (windows.programas_protegidos + vigia.procesos_protegidos).
- aplicar(): programas -> deshabilitados en StartupApproved (lo mismo que "Deshabilitar" del Administrador de tareas)
  y cerrados ahora; servicios -> Manual (no arrancan solos; Windows aún puede iniciarlos si algo los necesita) y
  detenidos. Guarda lo anterior: "deshaz" (herramienta quitar_inicio) lo deja como estaba. No borra nada.
"""
import os
import re
from typing import Literal

import psutil
from pydantic import BaseModel, Field

from . import memoria, nucleo
from .herramientas.sistema import PUNTO_PS, bitacora, como_admin, datos_ps, ps
from .consola import entrada  # input() que no truena sin terminal

WINDIR = os.environ.get("WINDIR", r"C:\Windows").lower() + "\\"
APROBADO = r"\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

LISTAR_PS = r"""
$sh = New-Object -ComObject WScript.Shell
$r = @()
$runs = @(
  @{ k = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'; a = 'HKCU:__AP__\Run'; admin = $false },
  @{ k = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run'; a = 'HKLM:__AP__\Run'; admin = $true },
  @{ k = 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run'; a = 'HKLM:__AP__\Run32'; admin = $true })
$sistema = 'PSPath', 'PSParentPath', 'PSChildName', 'PSDrive', 'PSProvider'
foreach ($x in $runs) {
  $p = Get-ItemProperty $x.k -ErrorAction SilentlyContinue
  if (-not $p) { continue }
  foreach ($n in $p.PSObject.Properties | Where-Object { $sistema -notcontains $_.Name }) {
    $ap = (Get-ItemProperty $x.a -Name $n.Name -ErrorAction SilentlyContinue).($n.Name)
    if ($ap -and ($ap[0] % 2) -eq 1) { continue }  # ya deshabilitado
    $r += [pscustomobject]@{ tipo = 'inicio'; nombre = $n.Name; comando = "$($n.Value)"; aprobado = $x.a; admin = $x.admin }
  }
}
foreach ($x in @(@{ d = [Environment]::GetFolderPath('Startup'); a = 'HKCU:__AP__\StartupFolder'; admin = $false },
                 @{ d = [Environment]::GetFolderPath('CommonStartup'); a = 'HKLM:__AP__\StartupFolder'; admin = $true })) {
  foreach ($f in Get-ChildItem $x.d -File -ErrorAction SilentlyContinue | Where-Object Name -ne 'desktop.ini') {
    $ap = (Get-ItemProperty $x.a -Name $f.Name -ErrorAction SilentlyContinue).($f.Name)
    if ($ap -and ($ap[0] % 2) -eq 1) { continue }
    $destino = if ($f.Extension -eq '.lnk') { $sh.CreateShortcut($f.FullName).TargetPath } else { $f.FullName }
    $r += [pscustomobject]@{ tipo = 'inicio'; nombre = $f.Name; comando = "$destino"; aprobado = $x.a; admin = $x.admin }
  }
}
foreach ($s in Get-CimInstance Win32_Service | Where-Object { $_.StartMode -eq 'Auto' -and $_.PathName -and $_.PathName -notmatch '\\Windows\\' }) {
  $r += [pscustomobject]@{ tipo = 'servicio'; nombre = $s.Name; comando = "$($s.DisplayName) | $($s.PathName)"; aprobado = ''; admin = $true }
}
# Tareas programadas de terceros (actualizadores y ayudantes que abren procesos solos).
$yo = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
foreach ($t in Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\Microsoft\*' -and $_.TaskPath -notlike '\MiSistema\*' -and $_.State -ne 'Disabled' }) {
  # Tareas de OTRAS cuentas (llevan su SID en la ruta): Windows no deja cambiarlas y no corren en tu sesión.
  if ($t.TaskPath -match 'S-1-5-21-[\d-]+' -and $t.TaskPath -notlike "*$yo*") { continue }
  $r += [pscustomobject]@{ tipo = 'tarea'; nombre = "$($t.TaskPath)$($t.TaskName)"; aprobado = ''; admin = $true
    comando = (@($t.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join '; ') }
}
# Servicios PROPIOS de Windows en automático (los revisa la IA; el código filtra los críticos). Solo pueden ir a Manual.
foreach ($s in Get-CimInstance Win32_Service | Where-Object { $_.StartMode -eq 'Auto' -and $_.PathName -match '\\Windows\\' }) {
  if ($datos.PSObject.Properties.Name -contains $s.Name) { continue }
  $dep = @((Get-Service -Name $s.Name -ErrorAction SilentlyContinue).DependentServices | Where-Object Status -eq 'Running').Count
  $r += [pscustomobject]@{ tipo = 'winsistema'; nombre = $s.Name; destino = 'Manual'; aprobado = ''; admin = $true; dependientes = $dep
    comando = "$($s.DisplayName): $("$($s.Description)".Substring(0, [Math]::Min(150, "$($s.Description)".Length))) (ahora: $($s.State))" }
}
# Servicios de Windows de la lista cerrada (windows.servicios_windows_opcionales) que hoy arrancan solos o corren.
foreach ($p in $datos.PSObject.Properties) {
  $s = Get-Service -Name $p.Name -ErrorAction SilentlyContinue
  if (-not $s -or [string]$s.StartType -eq 'Disabled' -or ([string]$s.StartType -eq $p.Value.tipo -and $s.Status -ne 'Running')) { continue }
  $r += [pscustomobject]@{ tipo = 'winservicio'; nombre = $p.Name; destino = $p.Value.tipo; aprobado = ''; admin = $true
    comando = "$($p.Value.descripcion) (ahora: $($s.StartType), $($s.Status))" }
}
ConvertTo-Json -InputObject @($r) -Depth 3 -Compress | Set-Content -Encoding utf8 $SalidaJson
""".replace("__AP__", APROBADO)

# Deshabilitar = 03 + 11 ceros en StartupApproved (lo que escribe el Administrador de tareas). Guarda lo anterior.
APLICAR_PS = r"""
$prev = @()
foreach ($e in @($datos)) {
  if ($e.tipo -in 'servicio', 'winservicio', 'winsistema') {
    $s = Get-Service -Name $e.nombre -ErrorAction SilentlyContinue
    if (-not $s) { "Servicio $($e.nombre): ya no existe."; continue }
    $destino = if ($e.destino) { $e.destino } else { 'Manual' }
    $prev += [pscustomobject]@{ tipo = 'servicio'; nombre = $e.nombre; valor = [string]$s.StartType }
    Set-Service -Name $e.nombre -StartupType $destino
    Stop-Service -Name $e.nombre -Force -ErrorAction SilentlyContinue
    "Servicio $($e.nombre): $($s.StartType) -> $destino y detenido."
  } elseif ($e.tipo -eq 'tarea') {
    $t = Get-ScheduledTask | Where-Object { "$($_.TaskPath)$($_.TaskName)" -eq $e.nombre }
    if (-not $t) { "Tarea $($e.nombre): ya no existe."; continue }
    try {
      $t | Disable-ScheduledTask -ErrorAction Stop | Out-Null
      $prev += [pscustomobject]@{ tipo = 'tarea'; nombre = $e.nombre }
      "Tarea $($e.nombre): desactivada."
    } catch { "Tarea $($e.nombre): NO se pudo (es de otra cuenta de usuario; solo corre cuando esa cuenta inicia sesión)." }
  } else {
    $v = (Get-ItemProperty $e.aprobado -Name $e.nombre -ErrorAction SilentlyContinue).($e.nombre)
    $prev += [pscustomobject]@{ tipo = 'inicio'; nombre = $e.nombre; aprobado = $e.aprobado; valor = $(if ($v) { @($v | ForEach-Object { [int]$_ }) } else { $null }) }
    if (-not (Test-Path $e.aprobado)) { New-Item -Path $e.aprobado -Force | Out-Null }
    New-ItemProperty -Path $e.aprobado -Name $e.nombre -PropertyType Binary -Value ([byte[]](3,0,0,0,0,0,0,0,0,0,0,0)) -Force | Out-Null
    "Inicio: $($e.nombre) ya no arranca con Windows."
    if ($e.exe) {
      foreach ($p in Get-Process | Where-Object { $_.Path -eq $e.exe }) {
        [void]$p.CloseMainWindow(); Start-Sleep -Milliseconds 800
        if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
        "  cerrado ahora: $($p.ProcessName) ($($p.Id))"
      }
    }
  }
}
ConvertTo-Json -InputObject @($prev) -Depth 4 -Compress | Set-Content -Encoding utf8 $SalidaJson
"""

DESHACER_PS = r"""
foreach ($e in @($datos)) {
  if ($e.tipo -eq 'servicio') { Set-Service -Name $e.nombre -StartupType $e.valor; "Servicio $($e.nombre): vuelve a $($e.valor)."; continue }
  if ($e.tipo -eq 'tarea') {
    Get-ScheduledTask | Where-Object { "$($_.TaskPath)$($_.TaskName)" -eq $e.nombre } | Enable-ScheduledTask | Out-Null
    "Tarea $($e.nombre): reactivada."; continue
  }
  if ($null -eq $e.valor) { Remove-ItemProperty -Path $e.aprobado -Name $e.nombre -ErrorAction SilentlyContinue }
  else { New-ItemProperty -Path $e.aprobado -Name $e.nombre -PropertyType Binary -Value ([byte[]]$e.valor) -Force | Out-Null }
  "Inicio: $($e.nombre) vuelve a arrancar con Windows."
}
"""


# Comprobaciones de uso REAL antes de decidir (solo lee). Lo que salga "en uso" lo deja el CÓDIGO, diga lo que diga la IA.
COMPROBAR_PS = r"""
$bt = @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices' -ErrorAction SilentlyContinue |
  ForEach-Object { $n = (Get-ItemProperty $_.PSPath).Name; if ($n) { [Text.Encoding]::UTF8.GetString($n).Trim([char]0) } })
$bt += @((Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'BTHLE\DEV_*' -or $_.InstanceId -like 'BTHENUM\DEV_*' }).FriendlyName)
$virtuales = 'PDF|OneNote|XPS|Fax|Send To'
[pscustomobject]@{
  bluetooth = @($bt | Where-Object { $_ } | Sort-Object -Unique)
  impresoras = @((Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $virtuales }).Name)
  escaneres = @((Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.Class -in 'Image', 'Camera' }).FriendlyName)
  tactil = @((Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'touch screen|pantalla táctil|HID-compliant pen|lápiz' }).FriendlyName)
  hdd = @(Get-PhysicalDisk | Where-Object MediaType -eq 'HDD' | ForEach-Object FriendlyName)
  xbox = @((Get-AppxPackage -ErrorAction SilentlyContinue | Where-Object Name -match 'GamingApp|Minecraft|XboxApp|Forza|Halo|SeaOfThieves|FlightSimulator').Name)
  telefono = @((Get-AppxPackage -ErrorAction SilentlyContinue | Where-Object Name -match 'YourPhone|CrossDevice').Name)
} | ConvertTo-Json -Depth 3 -Compress | Set-Content -Encoding utf8 $SalidaJson
"""

# servicio de Windows -> (dato que lo pone en uso, cómo se explica)
USO_WINDOWS = {
    "bthserv": ("bluetooth", "dispositivos Bluetooth emparejados"), "BTAGService": ("bluetooth", "audífonos Bluetooth emparejados"),
    "BthAvctpSvc": ("bluetooth", "audífonos Bluetooth emparejados"), "Spooler": ("impresoras", "impresoras reales"),
    "stisvc": ("escaneres", "escáneres/cámaras"), "TabletInputService": ("tactil", "pantalla táctil o lápiz"),
    "SysMain": ("hdd", "discos duros mecánicos (SysMain sí ayuda ahí)"),
    "iphlpsvc": ("xbox", "juegos/apps de Xbox con multijugador en línea"),
    "PhoneSvc": ("telefono", "Vincular teléfono"), "CDPSvc": ("telefono", "Vincular teléfono"),
}


def comprobar(todos):
    """Revisa el uso real de cada cosa. Devuelve {id: (en_uso, evidencia)}."""
    _, d = ps(COMPROBAR_PS)
    d = d or {}
    corriendo = {(p.info["exe"] or "").lower() for p in psutil.process_iter(["exe"])}
    r = {}
    for e in todos:
        if e["tipo"] in ("winservicio", "winsistema") and e["nombre"] in USO_WINDOWS:
            clave, que = USO_WINDOWS[e["nombre"]]
            hay = [x for x in (d.get(clave) or []) if x]
            r[e["id"]] = (bool(hay), f"DETECTADO: {que}: {', '.join(hay[:4])}" if hay
                           else f"el inventario no detectó {que}")
        elif e["tipo"] == "inicio":
            r[e["id"]] = (False, "abierto ahora" if e["exe"] and e["exe"].lower() in corriendo else "no está abierto ahora")
    return r


def _exe(comando):
    """Ruta del .exe dentro de un comando de inicio ("C:\\x\\a.exe" --min -> C:\\x\\a.exe)."""
    m = re.match(r'\s*"([^"]+\.exe)"', comando, re.I) or re.match(r"\s*(\S.*?\.exe)\b", comando, re.I)
    return m.group(1) if m else ""


def medir():
    """La IA mide los procesos antes de decidir (y después, para el antes/después). Solo lee."""
    total, windows, svchost, sin_ruta, terceros = 0, 0, 0, 0, {}
    for p in psutil.process_iter(["name", "exe"]):
        total += 1
        n, exe = p.info["name"] or "?", (p.info["exe"] or "").lower()
        if exe.startswith(WINDIR) or "\\windows defender\\" in exe or n.lower() in ("registry", "memcompression"):
            windows += 1
            svchost += n.lower() == "svchost.exe"
        elif not exe:
            sin_ruta += 1
        else:
            terceros[n] = terceros.get(n, 0) + 1
    top = ", ".join(f"{n} x{c}" for n, c in sorted(terceros.items(), key=lambda x: -x[1])[:20])
    return {"total": total, "windows": windows, "svchost": svchost, "sin_ruta": sin_ruta,
            "terceros": sum(terceros.values()),
            "texto": f"{total} procesos: {windows} identificados como Windows ({svchost} instancias de svchost), "
                     f"{sin_ruta} sin ruta disponible y {sum(terceros.values())} de terceros ({top})."}


def listar(cfg):
    cat = {k: v for k, v in cfg["windows"]["servicios_windows_opcionales"].items() if k != "nota"}
    _, datos = ps(datos_ps(cat) + LISTAR_PS)
    r = []
    for i, e in enumerate(datos or []):
        e["id"] = f"{e['tipo']}:{e['nombre']}"
        e["exe"] = _exe(e["comando"]) if e["tipo"] == "inicio" else ""
        r.append(e)
    return r


# Servicios de Windows que NUNCA se tocan (arranque, sesión, red, audio, seguridad, actualizaciones, tienda, Xbox, entrada).
CRITICOS = {x.lower() for x in """
RpcSs RpcEptMapper DcomLaunch LSM BrokerInfrastructure SystemEventsBroker TimeBrokerSvc Schedule EventLog PlugPlay Power
ProfSvc UserManager CoreMessagingRegistrar StateRepository AppXSvc ClipSVC camsvc Winmgmt CryptSvc KeyIso SamSs VaultSvc
BFE mpssvc WinDefend WdNisSvc SecurityHealthService wscsvc Sense webthreatdefsvc webthreatdefusersvc SgrmBroker EventSystem
SENS nsi Dhcp Dnscache NlaSvc netprofm LanmanWorkstation WlanSvc Wcmsvc WinHttpAutoProxySvc Netman RasMan PolicyAgent
Audiosrv AudioEndpointBuilder Themes FontCache ShellHWDetection DispBrokerDesktopSvc DisplayEnhancementService gpsvc
TrustedInstaller wuauserv UsoSvc BITS DoSvc WaaSMedicSvc msiserver Appinfo AppIDSvc seclogon TokenBroker WpnService
TextInputManagementService hidserv DeviceAssociationService DeviceInstall DsmSvc NcbService DusmSvc LicenseManager
InstallService sppsvc NgcSvc NgcCtnrSvc StorSvc W32Time tzautoupdate KtmRm XboxGipSvc XblAuthManager XblGameSave
XboxNetApiSvc GamingServices GamingServicesNet BcastDVRUserService CDPUserSvc WpnUserService OneSyncSvc cbdhsvc UdkUserSvc
DevicesFlowUserSvc PimIndexMaintenanceSvc UnistoreSvc UserDataSvc MDCoreSvc AppReadiness EntAppSvc FDResPub
""".split()}


def protegido(e, cfg):
    texto = f"{e['nombre']} {e['comando']}".lower()
    if any(x in texto for x in ("rainmeter", "windhawk", "translucenttb", "widget", "platformexperienceshelper", "softlanding")):
        return True
    from . import limpieza
    if limpieza.de_luna(e["nombre"], e["comando"], cfg):  # Moon, FanControl, sensores...: Luna los necesita al entrar
        return True
    if e["tipo"] in ("winsistema", "winservicio") and e["nombre"].lower() in {
        "lanmanserver", "cdpsvc", "dps", "wdisystemhost", "pcasvc", "wsearch",
    }:
        return True
    # Lo que el USUARIO dijo que conserva (Office, uTorrent, WinRAR, VGN...) tampoco se quita del inicio.
    if any(k in texto for k in cfg["windows"].get("programas_conservar", {}) if k != "nota"):
        return True
    if e["tipo"] == "winsistema":  # críticos, servicios por usuario (Nombre_abc12) y los que otros servicios necesitan
        return e["nombre"].split("_")[0].lower() in CRITICOS or e.get("dependientes", 0) > 0
    if e["tipo"] == "winservicio":  # vienen de una lista cerrada ya revisada
        return False
    if e["tipo"] == "tarea":  # actualizadores (NVIDIA, Equalizer APO...) sí se pueden apagar; MiSistema y seguridad no
        return any(x in texto for x in ("misistema", "\\ia\\luna", "defender", "antivirus", "firewall"))
    nombres = [x.lower().removesuffix(".exe") for x in cfg["vigia"]["procesos_protegidos"] + cfg["vigia"]["exes_stream"]]
    return (any(x in texto for x in cfg["windows"]["programas_protegidos"]["contiene"])
            or any(re.search(rf"\b{re.escape(n)}\b", texto) for n in nombres)
            or any(x in texto for x in ("misistema", "\\ia\\luna", "obs-studio", "\\obs", "defender", "antivirus", "firewall")))


class Item(BaseModel):
    n: int
    decision: Literal["quitar", "dejar"]
    motivo: str = Field(max_length=160)


class Decisiones(BaseModel):
    items: list[Item]


def clasificar(cfg, elementos, medicion="", evidencia=None, lote=25):
    evidencia = evidencia or {}
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    recuerdos = memoria.contexto("programas que uso al iniciar windows stream juegos", cfg)[:700]
    r = {}
    try:
        for ini in range(0, len(elementos), lote):
            parte = elementos[ini:ini + lote]
            lista = "\n".join(f"{ini + i}. [{e['tipo']}] {e['nombre']} -> {e['comando'][:140]}"
                              + (f" || {evidencia[e['id']][1]}" if e["id"] in evidencia else "") for i, e in enumerate(parte))
            prompt = ("Estos programas, servicios y tareas ARRANCAN SOLOS en la PC del usuario, que la quiere para JUGAR y "
                      "HACER STREAMS con el menor número de procesos posible. Tipos: [inicio] programa al iniciar sesión, "
                      "[servicio] servicio de un programa, [tarea] tarea programada (casi siempre actualizadores), "
                      "[winservicio] servicio de Windows opcional (su descripción dice para qué sirve).\n"
                      "Para cada uno decide:\n- quitar: no hace falta que arranque solo (se puede abrir a mano; nada se "
                      "desinstala). Ej.: actualizadores, launchers, apps de chat, nube, ayudantes, servicios de Windows de "
                      "hardware que esta PC no usa (impresora, Bluetooth, táctil, NFC...).\n"
                      "- dejar: drivers y su panel, audio y micrófono, control de ventiladores/temperatura, seguridad, "
                      "periféricos que dejan de funcionar sin su programa, lo que el usuario necesite desde el inicio.\n"
                      "Tras '||' van observaciones del inventario. Que algo no aparezca no demuestra que no se use. "
                      "Si dudas, dejar. motivo: una frase corta basada en los datos.\n"
                      + (f"\nMedición de procesos ahora: {medicion}\n" if medicion else "")
                      + (f"\nLo que sabes del usuario (memoria):\n{recuerdos}\n" if recuerdos else "")
                      + f"\nArrancan con Windows:\n{lista}\n\nResponde con un item por cada número.")
            res = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Decisiones, temperatura=0)
            for it in res.items:
                if ini <= it.n < ini + len(parte):
                    r[it.n] = (it.decision, it.motivo)
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    return r


def aplicar(elementos):
    """Devuelve (texto, prev). Pide admin si alguno es de HKLM, de la carpeta Inicio común o un servicio."""
    script = datos_ps(elementos) + APLICAR_PS
    if any(e["tipo"] in ("winservicio", "winsistema") for e in elementos):
        script = PUNTO_PS + script  # punto de restauración antes de tocar servicios de Windows
    texto, prev = (como_admin(script) if any(e["admin"] for e in elementos) else ps(script))
    prev = prev or []
    return texto, [prev] if isinstance(prev, dict) else prev


def deshacer(prev):
    script = datos_ps(prev) + DESHACER_PS
    admin = any(p["tipo"] in ("servicio", "tarea") or str(p.get("aprobado", "")).startswith("HKLM") for p in prev)
    return (como_admin(script) if admin else ps(script))[0]


def correr(cfg, preguntar=entrada):
    from . import herramientas
    antes = medir()
    print(f"  [inicio] medición: {antes['texto']}")
    print("  [inicio] revisando lo que arranca solo: inicio, servicios, tareas (solo lectura)...")
    todos = listar(cfg)
    print("  [inicio] comprobando qué se usa de verdad: Bluetooth, impresoras, escáneres, táctil, discos, Xbox, teléfono...")
    evid = comprobar(todos)
    en_uso = [e for e in todos if evid.get(e["id"], (False,))[0]]
    for e in en_uso:
        print(f"    se queda {e['nombre']}: {evid[e['id']][1]}")
    candidatos = [e for e in todos if not protegido(e, cfg) and e not in en_uso]
    print(f"  [inicio] {len(todos)} cosas arrancan solas; {len(todos) - len(candidatos)} protegidas o en uso. La IA revisa el resto...")
    dec = clasificar(cfg, candidatos, antes["texto"], evid)
    quitar = [(candidatos[i], m) for i, (d, m) in sorted(dec.items()) if d == "quitar"]
    quitables = {e["id"] for e, _ in quitar}
    print("\nSe quedan: " + ", ".join(e["nombre"] for e in todos if e["id"] not in quitables))
    if not quitar:
        return "\nLa IA no encontró nada que convenga quitar del inicio."
    print("\nLa IA propone que DEJEN de arrancar con Windows (no se desinstalan; los abres a mano si los necesitas):")
    for i, (e, m) in enumerate(quitar, 1):
        print(f"  {i}. [{e['tipo']}] {e['nombre']}: {m}")
    op = preguntar("\n¿Cuáles cancelo? t = todos, números separados por coma (p. ej. 1,3), N = ninguno: ").strip().lower()
    if op == "t":
        elegidos = [e for e, _ in quitar]
    else:
        nums = {int(x) for x in re.findall(r"\d+", op)}
        elegidos = [e for i, (e, _) in enumerate(quitar, 1) if i in nums]
    if not elegidos:
        bitacora("quitar_inicio", "cancelado", {"propuestos": [e["id"] for e, _ in quitar]}, None, "", origen="inicio")
        return "No cancelé nada."
    ctx = {"inicio": todos, "en_uso": {k: v[0] for k, v in evid.items()}}
    try:
        texto = herramientas.ejecutar(cfg, ctx, {"herramienta": "quitar_inicio",
                                                 "args": {"elementos": [e["id"] for e in elegidos]}}, origen="inicio")
    except PermissionError as ex:
        return str(ex)
    despues = medir()
    return (f"{texto}\n\nAntes: {antes['total']} procesos ({antes['svchost']} svchost, {antes['terceros']} de terceros). "
            f"Ahora: {despues['total']} ({despues['svchost']} svchost, {despues['terceros']} de terceros). "
            "Lo que se apagó al iniciar Windows se nota más después de reiniciar.")
