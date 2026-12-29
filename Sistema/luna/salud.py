"""Salud del sistema para la IA (2026-12-08, pedido del usuario: "la IA tiene que checar todos los drivers y el
bienestar del sistema por si hay algo que arruine la autonomía o la optimización").

El CÓDIGO solo lee (nada cambia); la IA interpreta. Revisa:
  - Autonomía de MiSistema: tareas \\MiSistema\\ (Vigia, Informe, SMART, Optimizar, Sensores CPU), vigía viva, Ollama.
  - Optimización: informe.auditar (ajustes/servicios/diseño que alguien cambió).
  - Windows: errores críticos de 7 días (pantallazos, apagones, GPU reiniciada, hardware WHEA, disco, servicios caídos).
  - Todos los drivers: sin firma válida y dispositivos con problema (éstos vienen del escaneo de drivers).
  - Espacio libre en discos.
Cada punto devuelve una línea corta: el contexto del modelo es de 4096 tokens.
"""
import json
import os
import re
import subprocess
import urllib.request

from . import sensores

_EQUIPO = r"(?:mi\s+|la\s+|el\s+)?(?:pc|equipo|sistema|computadora|ordenador)"
PEDIDO_DIAGNOSTICO = re.compile(
    r"(?:(?:oye\s+)?luna[\s,:]+)?"
    r"(?:"
    r"(?:diagn[oó]stica(?:r)?|diagnost[ií]came|(?:(?:haz|has|as|dame|realiza)\s+(?:un\s+)?)?diagn[oó]stico)"
    rf"(?:\s+(?:(?:de|para)\s+)?{_EQUIPO})?"
    r"|"
    r"(?:testea|prueba|revisa|checa|comprueba|verifica|analiza|escanea|eval[uú]a|pon\s+a\s+prueba)"
    rf"\s+(?:la\s+salud\s+de\s+)?{_EQUIPO}"
    r")(?:[,\s]+por favor)?[.!?]?", re.I,
)

TAREAS = {"Vigia": "modo juego automático, sensores y panel", "Informe": "auditor + informe diario",
          "SensorRed": "latencia de internet y del router",
          "SMART": "salud de discos", "Optimizar": "reaplica la optimización al iniciar sesión",
          "Sensores CPU": "temperatura del CPU (LibreHardwareMonitor)"}

# Eventos del registro System que importan para estabilidad (proveedor, id) -> qué significa
EVENTOS = {
    ("Microsoft-Windows-Kernel-Power", 41): "la PC se apagó o reinició sin apagarse bien",
    ("Microsoft-Windows-WER-SystemErrorReporting", 1001): "pantallazo azul (BSOD)",
    ("BugCheck", 1001): "pantallazo azul (BSOD)",
    ("Microsoft-Windows-WHEA-Logger", None): "error de hardware (CPU/RAM/PCIe)",
    ("Display", 4101): "el driver de video dejó de responder y se recuperó",
    ("nvlddmkm", None): "error del driver NVIDIA",
    ("disk", None): "error de disco",
    ("Ntfs", None): "error del sistema de archivos",
    ("Microsoft-Windows-Ntfs", None): "error del sistema de archivos",
    ("stornvme", None): "error del NVMe",
    ("Service Control Manager", 7031): "un servicio se cayó",
    ("Service Control Manager", 7034): "un servicio se cayó",
    ("Service Control Manager", 7000): "un servicio no pudo iniciar",
    ("Service Control Manager", 7009): "un servicio tardó demasiado en iniciar",
    ("Service Control Manager", 7023): "un servicio terminó con error",
    # 2026-12-08: los audífonos Bluetooth se cortaban; el adaptador RZ616 (MediaTek) dejaba de responder (BTHUSB 17).
    ("BTHUSB", 17): "el adaptador Bluetooth dejó de responder y Windows lo apagó (se corta el audio Bluetooth)",
    ("BTHUSB", 16): None,  # 2026-12-27: solo falló emparejar un aparato; el adaptador está bien
    ("BTHUSB", None): "el adaptador Bluetooth reportó un error",
}

# 2026-12-08 (usuario: "dale los sensores que ocupa para un diagnóstico mejor"): Bluetooth y dispositivos
# que deben estar apagados. Solo lee.
BLUETOOTH_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$pm = @(Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable)
$r = @(Get-PnpDevice -Class Bluetooth -PresentOnly | Where-Object { $_.InstanceId -match '^(USB|PCI)\\' } | ForEach-Object {
  $id = $_.InstanceId; $p = $pm | Where-Object { $_.InstanceName -like "$id*" } | Select-Object -First 1
  @{nombre=$_.FriendlyName; estado="$($_.Status)"; ahorro=$(if ($p) { [bool]$p.Enable } else { $null })} })
ConvertTo-Json -InputObject $r -Compress
"""

APAGADOS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$n = @({nombres})
$r = @(Get-PnpDevice -PresentOnly | Where-Object {{ $n -contains $_.FriendlyName }} | ForEach-Object {{
  @{{nombre=$_.FriendlyName; estado="$($_.Status)"}} }})
ConvertTo-Json -InputObject $r -Compress
"""

# 2026-12-27 (informe de la PC de prueba): Luna apaga la grabación de Xbox (sin_grabacion_xbox), así que si su servicio
# no arranca (7000/7009) no es una falla. Se quita ANTES de agrupar: el mismo id de otro servicio sí debe salir.
SIN_RUIDO_PS = r"""$ev = @($ev | Where-Object { -not ($_.ProviderName -eq 'Service Control Manager' -and $_.Id -in 7000, 7009 -and $_.Message -match 'GameDVR|BcastDVRUserService') })
"""

EVENTOS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ev = Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2; StartTime=(Get-Date).AddDays(-7)} -MaxEvents 400
""" + SIN_RUIDO_PS + r"""$ev | Group-Object ProviderName, Id | Sort-Object Count -Descending | Select-Object -First 25 | ForEach-Object {
  $e = $_.Group[0]
  $m = ($e.Message -split "`n")[0]; if ($m.Length -gt 100) { $m = $m.Substring(0,100) }
  @{prov=$e.ProviderName; id=$e.Id; n=$_.Count; ultimo=$e.TimeCreated.ToString('yyyy-MM-dd HH:mm'); msg=$m}
} | ConvertTo-Json -Compress
"""

TAREAS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-ScheduledTask -TaskPath '\MiSistema\' | ForEach-Object { $i = $_ | Get-ScheduledTaskInfo
  @{nombre=$_.TaskName; estado="$($_.State)"; resultado=$i.LastTaskResult;
    ultima=$(if ($i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToString('yyyy-MM-dd HH:mm') } else { 'nunca' })} } | ConvertTo-Json -Compress
"""

FIRMAS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$d = Get-CimInstance Win32_PnPSignedDriver | Where-Object DeviceName
@{total=@($d).Count; sin_firma=@($d | Where-Object { $_.IsSigned -eq $false } | ForEach-Object { "$($_.DeviceName) ($($_.Manufacturer))" } | Select-Object -Unique)} | ConvertTo-Json -Compress
"""

DISPOSITIVOS_PS = r"""
$ErrorActionPreference = 'Stop'
$errores = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -notin 0, $null } |
  Select-Object Name, ConfigManagerErrorCode)
$graficos = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion)
@{errores=$errores; graficos=$graficos} | ConvertTo-Json -Depth 3 -Compress
"""


# 2026-12-27: el Bluetooth (RZ616) se trabó y Windows lo mostraba como "Dispositivo USB desconocido" (43). Luna leía las
# dos cosas y no las unía. Lo ausente solo se consulta si hay algo fallando (es lento).
APARATOS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
function Rutas($id) { @((Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_LocationPaths).Data | Where-Object { $_ }) }
$todos = @(Get-PnpDevice)
$mal = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -notin 0, 22, 45, $null } | ForEach-Object {
  @{id="$($_.PNPDeviceID)"; nombre="$($_.Name)"; codigo=[int]$_.ConfigManagerErrorCode; rutas=@(Rutas $_.PNPDeviceID)} })
$antes = @()
if ($mal.Count) { $antes = @($todos | Where-Object { -not $_.Present -and $_.InstanceId -match '^(USB|PCI)\\' } | ForEach-Object {
  $f = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_LastArrivalDate).Data
  @{nombre="$($_.FriendlyName)"; clase="$($_.Class)"; visto=$(if ($f) { $f.ToString('yyyy-MM-dd HH:mm') } else { '' }); rutas=@(Rutas $_.InstanceId)} }) }
$internos = @($todos | Where-Object { $_.Present -and $_.FriendlyName -and (($_.InstanceId -like 'PCI\*' -and
  $_.Class -in 'Display', 'Net', 'MEDIA', 'Bluetooth', 'SCSIAdapter') -or ($_.InstanceId -like 'USB\*' -and $_.Class -eq 'Bluetooth')) } |
  ForEach-Object { "$($_.FriendlyName)" } | Select-Object -Unique)
@{mal=$mal; antes=$antes; internos=$internos} | ConvertTo-Json -Depth 4 -Compress
"""
REVIVIR = ("apaga la PC por completo (Shift + Apagar), quítale la corriente 1 minuto y enciéndela; si sigue igual, "
           "actualiza su controlador y la BIOS")
OLVIDAR_DIAS = 7  # si quitaste la pieza tú, deja de mencionarse


def _era(rutas, antes):
    """Qué aparato conocido estaba en ese mismo puerto. Prefiere el nombre útil al genérico de Windows, y el más reciente."""
    mismos = [a for a in antes if any(x == r or x.startswith(r + "#") for r in rutas for x in a["rutas"])]
    return max(mismos, key=lambda a: (a["clase"] not in ("USB", "HIDClass"), a["visto"]), default=None)


def aparatos(estado=None, ahora=None, leer=None):
    """Aparatos que fallan (con el nombre de lo que había en su puerto) y piezas internas que desaparecieron.
    Devuelve [(clave, texto, grave)]. `estado` recuerda las piezas internas vistas."""
    from datetime import datetime, timedelta
    ahora = ahora or datetime.now()
    d = leer() if leer else (_ps(APARATOS_PS) or [None])[0]
    if not d:
        raise RuntimeError("Windows no devolvió la lista de aparatos")
    r, nombrados = [], set()
    for m in d["mal"]:
        era = _era(m["rutas"], d["antes"])
        if era:
            nombrados.add(era["nombre"])
            r.append((f"aparato:{era['nombre']}", f"{era['nombre']} no funciona: en su mismo puerto Windows ve ahora "
                      f"«{m['nombre']}» (código {m['codigo']}). La última vez que Windows lo reconoció ahí fue "
                      f"{era['visto'] or 'en fecha desconocida'}. Qué hacer: {REVIVIR}.", True))
        else:
            r.append((f"aparato:{m['nombre']}", f"{m['nombre']}: Windows reporta el código {m['codigo']} (no funciona bien).",
                      False))
    vistos = estado.setdefault("internos", {}) if estado is not None else {}
    for n in d["internos"]:
        vistos[n] = ahora.isoformat(timespec="seconds")
    for n, t in list(vistos.items()):
        if datetime.fromisoformat(t) < ahora - timedelta(days=OLVIDAR_DIAS):
            del vistos[n]
        elif n not in d["internos"] and n not in nombrados:
            r.append((f"aparato:{n}", f"{n} ya no aparece en Windows (visto por última vez {t[:16].replace('T', ' ')}). "
                      f"Si no lo quitaste ni lo desactivaste tú: {REVIVIR}.", True))
    return r


def _ps(script, timeout=120, *, estricto=False):
    prefijo = "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n"
    proceso = subprocess.run(["powershell", "-NoProfile", "-Command", prefijo + script], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if estricto and proceso.returncode:
        raise RuntimeError(proceso.stderr.strip() or f"PowerShell salió con código {proceso.returncode}.")
    out = proceso.stdout.strip()
    if not out:
        return []
    datos = json.loads(out)
    return datos if isinstance(datos, list) else [datos]


def _significado(prov, id_):
    return EVENTOS[(prov, id_)] if (prov, id_) in EVENTOS else EVENTOS.get((prov, None))


def eventos():
    """Solo los que afectan estabilidad (lista EVENTOS); el resto del ruido de Windows no entra."""
    r = []
    for e in _ps(EVENTOS_PS):
        s = _significado(e["prov"], e["id"])
        if s:
            r.append(f"{s}: {e['n']} vez/veces en 7 días, última {e['ultimo']} ({e['prov']} {e['id']}: {e['msg']})")
    return r


def arreglo_tarea(n):
    """El comando que de verdad crea esa tarea (2026-12-20: se daban dos arreglos distintos para lo mismo, y
    `luna automaticos instalar` no crea la tarea Optimizar)."""
    return {"Optimizar": "`luna optimiza mi computadora`",
            "Sensores CPU": "`luna instala LibreHardwareMonitor` (lo instala el diseñador con su tarea)"
            }.get(n, "`luna automaticos instalar`")


def tareas():
    hay = {t["nombre"]: t for t in _ps(TAREAS_PS)}
    r = []
    for n, para in TAREAS.items():
        t = hay.get(n)
        if not t:
            r.append((False, f"Tarea {n} NO EXISTE ({para} no corre solo). Se arregla con {arreglo_tarea(n)}."))
        elif t["estado"] == "Disabled":
            r.append((False, f"Tarea {n} está DESACTIVADA ({para})."))
        elif t["estado"] == "Running":
            # 2026-12-20: la vigía corría y salía como PROBLEMA por un resultado viejo (0x800710E0).
            r.append((True, f"Tarea {n}: corriendo ahora."))
        elif t["ultima"] == "nunca":
            # Recién instalada es normal: corre al iniciar sesión (antes salía como anomalía en una PC nueva).
            r.append((True, f"Tarea {n}: lista; todavía no le ha tocado correr ({para}, al iniciar sesión)."))
        elif t["resultado"] not in (0, 267009):  # 267009 = está corriendo ahora
            r.append((False, f"Tarea {n}: la última vez ({t['ultima']}) terminó con error {t['resultado']}."))
        else:
            r.append((True, f"Tarea {n}: bien (última {t['ultima']})."))
    return r


def ollama(cfg):
    url = (cfg.get("ollama_url") or cfg.get("ollama", {}).get("url") or "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(url + "/api/version", timeout=5) as r:
            return True, f"Ollama responde (versión {json.loads(r.read()).get('version')})."
    except Exception as ex:
        return False, f"Ollama NO responde ({ex}): sin él Luna no puede pensar."


def firmas():
    d = (_ps(FIRMAS_PS) or [{}])[0]
    sin = d.get("sin_firma") or []
    if isinstance(sin, str):
        sin = [sin]
    return d.get("total", 0), sin


def dispositivos():
    inventario, = _ps(DISPOSITIVOS_PS, estricto=True)
    for gpu in inventario["graficos"]:
        yield gpu["Name"], f"controlador instalado {gpu['DriverVersion'] or 'sin versión en el inventario'}"
    for dispositivo in inventario["errores"]:
        codigo = dispositivo["ConfigManagerErrorCode"]
        estado = "deshabilitado" if codigo == 22 else f"código {codigo} del Administrador de dispositivos"
        yield dispositivo["Name"], estado


def discos_smart(cfg):
    """SMART que escribe la tarea diaria (con admin). Antes solo lo veía el informe diario, no la IA."""
    from . import informe
    from datetime import datetime, timedelta
    discos, fecha = informe.smart(cfg)
    if not discos:
        return [(False, "No hay lectura SMART de los discos (la tarea SMART no ha corrido): no se sabe si alguno está fallando.")]
    tope = cfg.get("salud", {}).get("temp_disco_max_c", 60)
    r = []
    if fecha < datetime.now() - timedelta(days=2):
        r.append((False, f"La lectura SMART es vieja ({fecha:%Y-%m-%d}): la tarea SMART no está corriendo a diario."))
    for d in discos:
        n = f"Disco {d.get('nombre')} ({d.get('tipo')})"
        malos = []
        if (d.get("salud") or "Healthy") != "Healthy":
            malos.append(d["salud"] if d.get("fuente") == "disco" else f"Windows dice salud '{d['salud']}'")
        malos += d.get("avisos") or []
        if (d.get("ReadErrorsUncorrected") or 0) > 0:
            malos.append(f"{d['ReadErrorsUncorrected']} errores de lectura SIN corregir (sectores dañados: puede perder "
                         "archivos; respalda lo importante y planea cambiarlo)")
        if (d.get("Wear") or 0) >= 80:
            malos.append(f"desgaste {d['Wear']} %")
        if (d.get("Temperature") or 0) > tope:
            malos.append(f"temperatura {d['Temperature']} °C (límite {tope})")
        horas = f", {d['PowerOnHours']} h encendido" if d.get("PowerOnHours") else ""
        r.append((False, f"{n}: " + "; ".join(malos) + horas + ".") if malos else
                 (True, f"{n} sano según sus propios datos ({d.get('Temperature')} °C, desgaste {d.get('Wear')} %{horas}).") if d.get("fuente") == "disco" else
                 (None, f"{n}: Windows dice que está sano, pero no pude leer los datos del disco para comprobarlo."))
    return r


def temperaturas(cfg):
    """Ahora + máximos de 7 días (muestras de la vigía) contra los umbrales del plan de hardware."""
    from datetime import datetime, timedelta
    from . import vigia
    u = cfg["sensores"].get("umbrales", {})
    tope_cpu = cfg.get("salud", {}).get("temp_cpu_max_c", 90)
    r = []
    m = sensores.leer({"temp_cpu": cfg["sensores"].get("temp_cpu")})
    ahora = [f"CPU {m['cpu_pct']} % uso", f"RAM {m['ram_pct']} %"]
    if m.get("cpu_temp_c") is not None:
        ahora.append(f"CPU {m['cpu_temp_c']} °C")
    if m.get("gpu_temp_c") is not None:
        ahora.append(f"GPU {m['gpu_temp_c']} °C")
    r.append((True, "Sensores ahora: " + ", ".join(ahora) + "."))
    e = vigia.estadisticas(cfg, (datetime.now() - timedelta(days=7)).isoformat())
    if not e or not e.get("muestras"):
        return r + [(False, "La vigía no ha guardado muestras de sensores en 7 días: no hay historial de temperaturas.")]
    g, c = e.get("gpu_temp_max"), e.get("cpu_temp_max")
    if g is not None:
        ok = g < u.get("gpu_temp_c", 85)
        r.append((ok, f"GPU máx {g} °C en 7 días (límite {u.get('gpu_temp_c', 85)})" +
                  ("." if ok else ": se está calentando de más; limpia polvo/revisa ventiladores.")))
    if c:
        ok = c < tope_cpu
        r.append((ok, f"CPU máx {c} °C en 7 días (límite {tope_cpu})" +
                  ("." if ok else ": se está calentando de más; revisa el disipador y la pasta térmica.")))
    if e.get("ram_prom") is not None:
        ok = e["ram_prom"] < u.get("ram_pct", 90)
        r.append((ok, f"RAM promedio {e['ram_prom']} % en 7 días (máx {e.get('ram_max')} %, límite {u.get('ram_pct', 90)})" +
                  ("." if ok else ": casi siempre llena; cierra programas en segundo plano o agrega RAM.")))
    return r


def bluetooth():
    r = []
    for a in _ps(BLUETOOTH_PS):
        if a.get("estado") != "OK":
            r.append((False, f"Adaptador Bluetooth {a['nombre']}: estado {a['estado']} (no funciona bien)."))
        if a.get("ahorro"):
            r.append((False, f"Adaptador Bluetooth {a['nombre']}: Windows puede apagarlo para ahorrar energía; con "
                             "este chip provoca que se trabe y se corte el audio. Quitar en Administrador de dispositivos "
                             "> Bluetooth > Propiedades > Administración de energía (pide admin)."))
        elif a.get("ahorro") is False:
            r.append((True, f"Adaptador Bluetooth {a['nombre']}: sin ahorro de energía."))
    return r


def apagados(cfg):
    quiere = cfg.get("salud", {}).get("deben_estar_apagados", {})
    if not quiere:
        return []
    nombres = ",".join("'" + n.replace("'", "''") + "'" for n in quiere)
    r = []
    for d in _ps(APAGADOS_PS.format(nombres=nombres)):
        if d.get("estado") == "OK":
            r.append((False, f"{d['nombre']} está ENCENDIDO y lo querías apagado: {quiere[d['nombre']]}. Se apaga en "
                             "Administrador de dispositivos (clic derecho > Deshabilitar, pide admin)."))
        else:
            r.append((True, f"{d['nombre']} apagado, como lo querías."))
    return r


def _aparatos_revisar(cfg):
    from . import centinela
    r = [(False, t) for _, t, _ in aparatos(centinela.cargar_estado(cfg))]
    from . import luces, pruebas_reales
    # 2026-12-27: aquí decía "todos los aparatos que ve Windows funcionan". Que Windows diga OK no prueba nada.
    if luces.en_juego():
        return r + [(True, "Prueba real de aparatos: pendiente, no la corro mientras juegas.")]
    for v, linea in zip((p := pruebas_reales.correr(cfg)).values(), pruebas_reales.lineas(p)):
        r.append((v["ok"] is True, "Prueba real de Luna. " + linea))
    return r + [(True, f"Sin probar: {pruebas_reales.NO_PROBADO}.")]


def revisar(cfg):
    """Texto compacto para la IA: primero lo que está mal."""
    from . import informe
    from .herramientas import reparar
    mal, bien = [], []

    def poner(ok, texto):
        (bien if ok else mal).append(texto)

    try:
        for ok, t in tareas():
            poner(ok, t)
    except Exception as ex:
        mal.append(f"No se pudieron consultar las tareas: {ex}")
    try:
        vivo = reparar._vigia_corriendo()
        poner(vivo, "La vigía está corriendo." if vivo else
              "La vigía NO está corriendo (no hay modo juego automático ni sensores). Se arregla con `luna automaticos instalar`.")
    except Exception:
        pass
    poner(*ollama(cfg))
    try:
        for ok, t in informe.auditar(cfg, {}):  # estado vacío: no toca el estado del informe diario
            # Solo si el aviso no trae ya su comando (2026-12-20: "corre `luna hardware`... Se arregla con `luna
            # arregla el diseño`" daba dos arreglos distintos).
            if not ok and "`" not in t and "reaplicar_todo" not in t:
                t += " Se arregla con `luna arregla el diseño`."
            poner(ok, "Optimización/diseño: " + t)
    except Exception as ex:
        mal.append(f"No se pudo auditar la optimización: {ex}")
    try:
        for t in eventos():
            mal.append("Windows: " + t)
    except Exception as ex:
        mal.append(f"No se pudieron consultar los eventos de Windows: {ex}")
    if cfg.get("sensores", {}).get("temp_cpu") == "lhm":  # Ryzen: sin PawnIO no hay temperatura del CPU
        hay = subprocess.run(["sc.exe", "query", "PawnIO"], capture_output=True, text=True).returncode == 0
        poner(hay, "Driver PawnIO instalado (temperatura del CPU)." if hay else
              "FALTA el driver PawnIO: LibreHardwareMonitor no puede leer la temperatura del CPU. Se arregla con "
              "`luna instala LibreHardwareMonitor` (al abrirse ofrece instalar PawnIO: acéptalo).")
    for nombre, f in (("los aparatos", lambda: _aparatos_revisar(cfg)), ("los discos (SMART)", lambda: discos_smart(cfg)), ("las temperaturas", lambda: temperaturas(cfg)),
                      ("el Bluetooth", bluetooth), ("los dispositivos apagados", lambda: apagados(cfg))):
        try:
            for ok, t in f():
                poner(ok, t)
        except Exception as ex:
            mal.append(f"No se pudo revisar {nombre}: {type(ex).__name__}: {ex}")
    from . import informe as _inf
    for ok, t, _ in _inf.espacio_disco(cfg):
        poner(ok, t)
    try:
        total, sin = firmas()
        if not total:
            mal.append("El inventario de firmas de controladores no devolvió datos.")
        elif sin:
            mal.append("Controladores sin firma según el inventario de Windows: " + "; ".join(sin))
        else:
            bien.append(f"Windows reporta los {total} controladores del inventario como firmados.")
    except Exception as ex:
        mal.append(f"No se pudo consultar la firma de los controladores: {ex}")
    try:
        u = cfg["sensores"].get("umbrales", {}).get("disco_libre_pct", 10)
        for unidad, e in sensores.espacio().items():
            poner(e["libre_pct"] > u, f"Disco {unidad} {e['libre_gb']} GB libres ({e['libre_pct']} %).")
    except Exception:
        pass
    return (["PROBLEMAS:"] + [f"- {x}" for x in mal] if mal else ["PROBLEMAS: ninguno"]) + \
        ["BIEN:"] + [f"- {x}" for x in bien]


def minidumps(carpeta=None, maximo=5):
    """Volcados de pantallazos (C:\\Windows\\Minidump): cuántos hay y de cuándo. Solo lectura. La carpeta suele
    pedir admin: si no se puede leer, se dice (el código del pantallazo igual sale del evento BugCheck 1001)."""
    from datetime import datetime
    from pathlib import Path
    carpeta = Path(carpeta or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump")
    try:
        dumps = sorted(carpeta.glob("*.dmp"), key=lambda f: f.stat().st_mtime, reverse=True)
    except PermissionError:
        return ["Minidumps: la carpeta pide permiso de administrador; el código de cada pantallazo sale de los "
                "eventos de Windows (BugCheck 1001) de arriba."]
    if not carpeta.exists() or not dumps:
        return ["Minidumps: no hay volcados de pantallazos."]
    return [f"Minidumps: {len(dumps)} volcado(s) de pantallazos; los más recientes:"] + [
        f"  - {d.name} ({datetime.fromtimestamp(d.stat().st_mtime):%Y-%m-%d %H:%M}, {d.stat().st_size // 1024} KB)"
        for d in dumps[:maximo]]


def diagnostico(cfg):
    """Entrega las comprobaciones completas sin pasar por la generación de recomendaciones de drivers."""
    lineas = revisar(cfg)
    try:
        lineas += ["", *minidumps()]
    except OSError as ex:
        lineas += ["", f"Minidumps: no se pudieron leer ({ex})."]
    try:
        estado = [f"- {nombre}: {detalle}." for nombre, detalle in dispositivos()]
    except Exception as ex:
        estado = [f"- No se pudo consultar el inventario: {ex}"]
    return "\n".join(["Diagnóstico de la PC (solo lectura)", "", *lineas, "", "Dispositivos de Windows",
                      *(estado or ["- El inventario no reportó dispositivos con códigos de problema."])])


def para_ia(lineas, tope=2400):  # 1800 -> 2400 (2026-12-08): con SMART/Bluetooth/temperaturas no cabían los problemas
    """Los problemas completos; de lo que está bien, solo una línea (no cabe todo en 4096 tokens)."""
    i = lineas.index("BIEN:")
    bien = [x[2:] for x in lineas[i + 1:]]
    return "\n".join(lineas[:i] + [f"BIEN ({len(bien)}): " + " | ".join(bien)])[:tope]


def no_mencionados(lineas, respuesta):
    """Problemas que la IA (9B) se saltó: se agregan tal cual para que no se pierdan."""
    import re
    import unicodedata

    def plano(s):
        return unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()

    i = lineas.index("BIEN:") if "BIEN:" in lineas else len(lineas)
    r, resp = [], plano(respuesta)
    for x in lineas[1:i]:
        x = x[2:]
        if x.startswith("Tarea "):
            claves = [plano(x.split(" NO EXISTE")[0].split(" existe")[0].split(":")[0][6:])]  # el nombre de la tarea
        elif x.startswith("Windows: "):
            claves = [w for w in re.findall(r"[a-z]{6,}", plano(x.split("(", 1)[-1]))][3:6]  # palabras del mensaje
        else:  # sin el prefijo: 'optimizacion' sale en casi cualquier respuesta y escondería el problema
            claves = re.findall(r"[a-z]{7,}", plano(x.split("Optimización/diseño: ")[-1]))[:3]
        if claves and not any(c in resp for c in claves):
            r.append(x)
    return r


def faltan_automaticos(lineas):
    return any(("Tarea Vigia" in x or "Tarea Informe" in x or "Tarea SMART" in x) and "NO EXISTE" in x for x in lineas)
