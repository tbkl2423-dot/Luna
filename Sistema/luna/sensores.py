"""Sensores e inventario, SOLO LECTURA, sin instalar drivers.

descubrir() prueba en ESTA PC qué fuentes existen (nvidia-smi, zona térmica de Windows, temperaturas de
Linux, SMART con o sin admin) y arma el inventario de hardware. Con eso la IA (hardware.py) decide cómo
medir y qué perfiles crear. leer() toma una muestra solo de las fuentes que funcionan.
Nunca se instala un driver de kernel para leer temperaturas (p. ej. WinRing0: Defender lo marca como
vulnerable). Sin fuente de temperatura del CPU, se registra su uso.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil

SIN_VENTANA = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: la vigía no hace parpadear consolas

INVENTARIO_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = @{}
$r.cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1 Name, NumberOfCores, NumberOfLogicalProcessors)
$r.ram = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity, ConfiguredClockSpeed)
$r.gpus = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion)
$letras = @{}
Get-Partition | Where-Object DriveLetter | ForEach-Object { $letras["$($_.DiskNumber)"] += "$($_.DriveLetter):" }
$r.discos = @(Get-PhysicalDisk | ForEach-Object { [pscustomobject]@{ numero = $_.DeviceId; nombre = $_.FriendlyName;
  tipo = "$($_.MediaType)"; bus = "$($_.BusType)"; salud = "$($_.HealthStatus)"; gb = [math]::Round($_.Size / 1GB);
  letras = $letras["$($_.DeviceId)"] } })
$r.zona_termica = [bool](Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation)
try { Get-PhysicalDisk | Select-Object -First 1 | Get-StorageReliabilityCounter -ErrorAction Stop | Out-Null; $r.smart = 'sin_admin' }
catch { $r.smart = 'admin' }
$v = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
# El registro dice "Windows 10" también en Windows 11; el número de build es lo fiable (>= 22000 = 11).
$nombre = if ([int]$v.CurrentBuildNumber -ge 22000) { $v.ProductName -replace 'Windows 10', 'Windows 11' } else { $v.ProductName }
$r.windows = "$nombre $($v.DisplayVersion) build $($v.CurrentBuildNumber).$($v.UBR)"
$r | ConvertTo-Json -Depth 4 -Compress
"""


def _nvidia():
    """GPU NVIDIA por nvidia-smi (viene con el driver; no instala nada). None si no hay."""
    if not shutil.which("nvidia-smi"):
        return None
    campos = "name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,fan.speed"
    try:
        r = subprocess.run(["nvidia-smi", f"--query-gpu={campos}", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=SIN_VENTANA)
        nombre, temp, uso, usada, total, w, fan = [x.strip() for x in r.stdout.splitlines()[0].split(",")]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    num = lambda x: float(x) if x.replace(".", "", 1).isdigit() else None  # "[N/A]" en algunos modelos
    return {"nombre": nombre, "temp_c": num(temp), "uso_pct": num(uso), "vram_mb": num(usada),
            "vram_total_mb": num(total), "watts": num(w), "ventilador_pct": num(fan)}


def _temp_cpu_linux():
    """En Linux (Kali) el kernel ya expone la temperatura del CPU (k10temp/coretemp), sin drivers extra."""
    leer = getattr(psutil, "sensors_temperatures", None)
    if leer is None:
        return None
    for chip in ("k10temp", "coretemp", "zenpower", "cpu_thermal"):
        lecturas = (leer() or {}).get(chip)
        if lecturas:
            return max(t.current for t in lecturas)
    return None


def _temp_cpu_windows():
    """Zona térmica ACPI de Windows (contador de rendimiento, sin admin). Muchas placas no la exponen."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation | "
                        "Measure-Object HighPrecisionTemperature -Maximum).Maximum"],
                       capture_output=True, text=True, timeout=20, creationflags=SIN_VENTANA)
    try:
        return round(float(r.stdout.strip()) / 10 - 273.15, 1)  # décimas de Kelvin -> °C
    except ValueError:
        return None


def _temp_cpu_lhm(cfg=None, vigencia_s=60):
    """Última lectura del CSV de LibreHardwareMonitor (lo escribe cada 10 s). None si no hay una reciente.
    Se toma "Core (Tctl/Tdie)" (AMD) o "CPU Package" (Intel). Borra sus CSV de más de 2 días (son nuestros)."""
    import time
    from . import nucleo
    cfg = cfg or nucleo.cargar_config()
    carpeta = Path(os.path.expandvars(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"]))
    logs = sorted(carpeta.glob("**/LibreHardwareMonitorLog-*.csv"), key=lambda f: f.stat().st_mtime)
    for viejo in logs[:-1]:
        if time.time() - viejo.stat().st_mtime > 2 * 86400:
            viejo.unlink(missing_ok=True)
    if not logs or time.time() - logs[-1].stat().st_mtime > vigencia_s:
        return None
    with open(logs[-1], "rb") as f:
        nombres = [f.readline(), f.readline()][1].decode("utf-8", "replace").strip().split(",")
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 8192))
        ultima = f.read().decode("utf-8", "replace").strip().splitlines()[-1].split(",")
    limpiar = lambda x: x.strip().strip('"')
    nombres = [limpiar(n) for n in nombres]
    for buscado in ("Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)", "Core Average"):
        if buscado in nombres:
            i = nombres.index(buscado)
            try:
                return round(float(limpiar(ultima[i])), 1)
            except (ValueError, IndexError):
                return None
    return None


def descubrir():
    """Inventario + qué fuentes funcionan aquí. Tarda unos segundos (solo se usa al planear)."""
    inv = {"so": "windows" if os.name == "nt" else "linux", "gpu_nvidia": _nvidia(),
           "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1),
           "nucleos": psutil.cpu_count(logical=False), "hilos": psutil.cpu_count()}
    if os.name == "nt":
        r = subprocess.run(["powershell", "-NoProfile", "-Command", INVENTARIO_PS], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=SIN_VENTANA)
        w = json.loads(r.stdout)
        inv.update(cpu=w["cpu"]["Name"].strip(), windows=w["windows"], discos=w["discos"], smart=w["smart"],
                   ram_mhz=max((m["ConfiguredClockSpeed"] or 0) for m in w["ram"]) if w["ram"] else None,
                   gpus=[g["Name"] for g in w["gpus"]])
        inv["temp_cpu"] = ("lhm" if _temp_cpu_lhm() is not None else
                           "zona_termica" if w["zona_termica"] and _temp_cpu_windows() is not None else None)
    else:
        import platform
        inv.update(cpu=platform.processor() or platform.machine(), windows=None, smart="admin", discos=[],
                   gpus=[inv["gpu_nvidia"]["nombre"]] if inv["gpu_nvidia"] else [])
        inv["temp_cpu"] = "kernel" if _temp_cpu_linux() is not None else None
    return inv


def huella(inv):
    """Identifica el hardware (no el estado): si cambia, los perfiles se deben volver a generar."""
    fijo = [inv.get("cpu"), inv.get("ram_gb"), inv.get("gpus"),
            sorted((d.get("nombre"), d.get("gb")) for d in inv.get("discos", []))]
    return hashlib.sha1(json.dumps(fijo, sort_keys=True, default=str).encode()).hexdigest()[:12]


def leer(inv=None):
    """Una muestra. Solo usa fuentes que existen (inv = resultado de descubrir, si ya se tiene)."""
    g = _nvidia()
    m = {"fecha": datetime.now().isoformat(timespec="seconds"), "cpu_pct": psutil.cpu_percent(interval=1),
         "ram_pct": psutil.virtual_memory().percent, "gpu_temp_c": g and g["temp_c"], "gpu_uso_pct": g and g["uso_pct"],
         "gpu_watts": g and g["watts"], "vram_mb": g and g["vram_mb"], "cpu_temp_c": None}
    fuente = (inv or {}).get("temp_cpu")
    if fuente == "kernel":
        m["cpu_temp_c"] = _temp_cpu_linux()
    elif fuente == "zona_termica":
        m["cpu_temp_c"] = _temp_cpu_windows()
    elif fuente == "lhm":
        m["cpu_temp_c"] = _temp_cpu_lhm()
        # 2026-12-27, usuario: "los sensores no le deben preguntar a windows": el uso sale de los contadores del procesador.
        from . import nucleo, pruebas_reales
        uso = pruebas_reales.uso_cpu(pruebas_reales.chips(nucleo.cargar_config()))
        m["cpu_pct"] = m["cpu_pct"] if uso is None else uso
    return m


def procesos(n=5):
    """Los que más RAM y CPU usan ahora (para "¿qué se come la RAM?"). Solo lee: no mata ni cambia nada."""
    # 2026-12-27: psutil comparte los Process entre hilos y otro process_iter cambia p.info durante la espera; se guarda antes.
    ps = [(p, p.info) for p in psutil.process_iter(["name", "memory_info"])]
    for p, _ in ps:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(1)
    filas = []
    for p, info in ps:
        if p.pid in (0, 4):  # "System Idle Process" (tiempo libre, no un proceso) y System
            continue
        try:
            filas.append({"nombre": info["name"], "ram_mb": round(info["memory_info"].rss / 2 ** 20),
                          "cpu_pct": round(p.cpu_percent(None) / psutil.cpu_count(), 1)})
        except (psutil.Error, TypeError, AttributeError):
            continue
    por_ram = sorted(filas, key=lambda f: -f["ram_mb"])[:n]
    por_cpu = sorted(filas, key=lambda f: -f["cpu_pct"])[:n]
    return por_ram, por_cpu


GPU_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
(Get-Counter '\GPU Engine(*)\Utilization Percentage').CounterSamples |
  Where-Object { $_.CookedValue -ge 1 } | ForEach-Object { "$($_.InstanceName)|$([math]::Round($_.CookedValue, 1))" }
"""

# Programas que gastan GPU/CPU "sin que se note": el nombre del proceso no dice qué es.
QUE_ES = {"mpv.exe": "video del fondo animado", "lively.exe": "fondo animado de Lively",
          "wallpaper32.exe": "Wallpaper Engine", "wallpaper64.exe": "Wallpaper Engine",
          "webwallpaper32.exe": "Wallpaper Engine", "ollama.exe": "modelo de IA de MiSistema (normal mientras responde)",
          "ollama_llama_server.exe": "modelo de IA de MiSistema (normal mientras responde)",
          "dwm.exe": "dibujo de ventanas de Windows", "rainmeter.exe": "panel de widgets"}


def que_es(nombre, pid=None):
    """Nombre legible: mpv.exe lanzado por Lively es el fondo animado de Lively."""
    n = (nombre or "").lower()
    if pid:
        try:
            padre = psutil.Process(pid).parent()
            if padre and padre.name().lower() == "lively.exe":
                return "fondo animado de Lively"
        except psutil.Error:
            pass
    return QUE_ES.get(n)


def procesos_gpu(n=3, salida=None):
    """Los que más usan la tarjeta de video ahora (contadores "GPU Engine" de Windows, lo mismo que el
    Administrador de tareas: el motor más ocupado de cada proceso). Solo lee. [] si no hay contadores.
    salida: texto ya leído (para pruebas)."""
    if salida is None:
        if os.name != "nt":
            return []
        try:
            salida = subprocess.run(["powershell", "-NoProfile", "-Command", GPU_PS], capture_output=True,
                                    text=True, timeout=15, creationflags=SIN_VENTANA).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    por_pid = {}
    for linea in salida.splitlines():
        inst, _, valor = linea.strip().rpartition("|")
        if not inst.startswith("pid_"):
            continue
        try:
            pid, pct = int(inst.split("_")[1]), float(valor.replace(",", "."))
        except (ValueError, IndexError):
            continue
        motor = inst.rsplit("engtype_", 1)[-1] if "engtype_" in inst else "?"
        if pct > por_pid.get(pid, (0, ""))[0]:
            por_pid[pid] = (pct, motor)
    filas = []
    for pid, (pct, motor) in sorted(por_pid.items(), key=lambda x: -x[1][0])[:n]:
        try:
            nombre = psutil.Process(pid).name()
        except psutil.Error:
            nombre = f"pid {pid}"
        filas.append({"nombre": nombre, "pid": pid, "gpu_pct": round(min(pct, 100), 1), "motor": motor,
                      "que_es": que_es(nombre, pid)})
    return filas


def _carpetas_lively():
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    return [p / "LocalCache" / "Local" / "Lively Wallpaper" for p in base.glob("Packages/*LivelyWallpaper*")] + \
           [base / "Lively Wallpaper"]


def fondo_animado(log=None, ajustes=None):
    """Revisa el video de Lively aunque esté en pausa (Lively se pausa cuando hay una ventana al frente, justo
    cuando preguntas desde la terminal): resolución y cuadros del video contra la pantalla, y si se pausa en
    pantalla completa. Devuelve una lista de avisos en español ([] si no hay Lively o todo está bien).
    log / ajustes: texto ya leído (para pruebas)."""
    import re
    if log is None:
        for c in _carpetas_lively():
            logs = sorted((c / "logs").glob("*.txt"), key=lambda f: f.stat().st_mtime) if (c / "logs").is_dir() else []
            if logs:
                log = logs[-1].read_text(encoding="utf-8", errors="replace")
                try:
                    ajustes = json.loads((c / "Settings.json").read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    ajustes = {}
                break
    if not log:
        return []
    avisos = []
    videos = re.findall(r"Video .*?\((\w+) (\d+)x(\d+) ([\d.]+) fps\)", log)
    pantallas = re.findall(r"Sending wallpaper\(Screen\).*?Width=(\d+),Height=(\d+)", log)
    if videos:
        codec, w, h, fps = videos[-1]
        w, h, fps = int(w), int(h), float(fps)
        pw, ph = (int(x) for x in pantallas[-1]) if pantallas else (1920, 1080)
        if w * h > pw * ph * 1.5 or fps > 31:
            avisos.append(f"El fondo animado de Lively es un video de {w}x{h} a {round(fps)} cuadros por segundo y tu "
                          f"pantalla es de {pw}x{ph}: la tarjeta de video trabaja de más en cada cuadro. Cámbialo por una versión de {pw}x{ph} a 30 cuadros por segundo.")
    if (ajustes or {}).get("AppFullscreenPause", 0) == 0:
        avisos.append("Lively sigue reproduciendo el fondo debajo de juegos y videos en pantalla completa: en Lively > "
                      "Ajustes > Rendimiento pon \"Aplicación en pantalla completa\" en Pausar.")
    return avisos


CONSUMO = re.compile(
    r"recursos|se come|consum|gast(a|ando)|jal(a|ando)|chupa|por qu[eé] .*\blent[ao]|va lent[ao]|anda lent[ao]",
    re.I)


def reporte_consumo(cfg):
    """Respuesta directa (sin IA) a "¿qué está jalando recursos?": los que más gastan CPU, RAM y tarjeta de video,
    el fondo animado y qué cambiar. El modelo de 9B, con la misma pregunta, escribía un script en vez de contestar."""
    m = leer({"temp_cpu": cfg.get("sensores", {}).get("temp_cpu")})
    por_ram, por_cpu = procesos(3)
    por_gpu = procesos_gpu(3)
    for p in por_ram + por_cpu:
        p["que_es"] = que_es(p["nombre"])
    t = [f"Ahora: CPU {m['cpu_pct']} %, RAM {m['ram_pct']} %"
         + (f", tarjeta de video {m['gpu_uso_pct']} % ({m['gpu_temp_c']} °C)" if m["gpu_uso_pct"] is not None else "") + ".",
         "Más CPU: " + ", ".join(_fila(p, "cpu_pct", " %") for p in por_cpu) + ".",
         "Más RAM: " + ", ".join(_fila(p, "ram_mb", " MB") for p in por_ram) + "."]
    if por_gpu:
        t.append("Más tarjeta de video: " + ", ".join(_fila(p, "gpu_pct", " %") for p in por_gpu) + ".")
    cambia = []
    for p in por_gpu:
        if p["gpu_pct"] >= 25 and not (p["que_es"] or "").startswith("modelo de IA"):
            cambia.append(f"{_fila(p, 'gpu_pct', ' %')} de la tarjeta de video: si no lo estás usando, ciérralo o bájale calidad.")
    for p in por_cpu:
        if p["cpu_pct"] >= 25:
            cambia.append(f"{_fila(p, 'cpu_pct', ' %')} del CPU" + (": es el antivirus de Windows escaneando, se calma solo."
                          if p["nombre"].lower() == "msmpeng.exe" else ": si no lo estás usando, ciérralo."))
    u = cfg.get("sensores", {}).get("umbrales") or {}
    if m["ram_pct"] >= u.get("ram_pct", 90):
        cambia.append(f"La RAM está al {m['ram_pct']} %: cierra {por_ram[0]['nombre']} si no lo ocupas.")
    cambia += fondo_animado()
    t.append("\nQué cambiar:\n" + ("\n".join(f"- {c}" for c in cambia) if cambia else
                                   "- Nada: ningún programa está gastando de más ahora."))
    return "\n".join(t)


def _fila(p, campo, unidad):
    return f"{p['nombre']}" + (f" ({p['que_es']})" if p.get("que_es") else "") + f" {p[campo]}{unidad}"


def espacio():
    """% libre de cada unidad. Solo en el informe diario: consultarlo seguido podría despertar el HDD."""
    r = {}
    for part in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(part.mountpoint)
            r[part.mountpoint] = {"libre_gb": round(u.free / 2 ** 30), "libre_pct": round(100 - u.percent, 1)}
        except (PermissionError, OSError):
            continue
    return r


def carpeta(cfg):
    c = Path(cfg["sensores"]["carpeta"])
    c.mkdir(parents=True, exist_ok=True)
    return c


# ---------------- Red: ícono de internet del panel (pedido 2026-12-08: "si tiene internet o está por cable") ----
# Glifos de Segoe Fluent Icons (revisados dibujándolos): cable, Wi-Fi, cable con ×, Wi-Fi con ×, globo tachado.
GLIFO_RED = {("cable", True): "", ("wifi", True): "", ("cable", False): "",
             ("wifi", False): "", (None, False): ""}


def estado_red():
    """(tipo, internet): tipo = "cable" | "wifi" | None (sin red). Sin admin ni PowerShell: barato para la vigía."""
    import re
    import socket
    try:  # UDP no manda nada: solo pregunta a Windows qué IP local usaría para salir
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))
            ip = s.getsockname()[0]
    except OSError:
        return None, False
    tipo = None
    for nombre, dirs in psutil.net_if_addrs().items():
        if any(a.address == ip for a in dirs):
            tipo = "wifi" if re.search(r"wi-?fi|wlan|wireless|inal[aá]mbric", nombre, re.I) else "cable"
            break
    if tipo is None:
        return None, False
    for destino in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            socket.create_connection(destino, timeout=1.5).close()
            return tipo, True
        except OSError:
            continue
    return tipo, False


def latencia(destino=("1.1.1.1", 443), veces=10):
    """Latencia por TCP (sin admin, sin ping ICMP): {ms, jitter_ms, perdida_pct}. ~1 s."""
    import socket
    import statistics
    tiempos, perdidos = [], 0
    for _ in range(veces):
        t = time.perf_counter()
        try:
            socket.create_connection(destino, timeout=1.5).close()
            tiempos.append((time.perf_counter() - t) * 1000)
        except OSError:
            perdidos += 1
    if not tiempos:
        return {"ms": None, "jitter_ms": None, "perdida_pct": 100}
    saltos = [abs(a - b) for a, b in zip(tiempos, tiempos[1:])]
    return {"ms": round(statistics.median(tiempos), 1), "jitter_ms": round(statistics.mean(saltos), 1) if saltos else 0.0,
            "perdida_pct": round(perdidos * 100 / veces)}


def enlace():
    """(adaptador, Mbps negociados) del que sale a internet."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))
            ip = s.getsockname()[0]
    except OSError:
        return None, None
    for nombre, dirs in psutil.net_if_addrs().items():
        if any(a.address == ip for a in dirs):
            st = psutil.net_if_stats().get(nombre)
            return nombre, (st.speed if st else None)
    return None, None


def velocidad_guardada(cfg, vigencia_h=24):
    if not cfg.get("sensores", {}).get("carpeta"):
        return {}
    try:
        v = json.loads((carpeta(cfg) / "red_velocidad.json").read_text(encoding="utf-8"))
        return v if time.time() - v["t"] < vigencia_h * 3600 else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def velocidad(cfg, forzar=False, vigencia_h=24, durante=None):
    """Bajada y subida reales (Mbps) con speed.cloudflare.com (datos al azar, nada del usuario). Se guarda en
    red_velocidad.json y se reutiliza 24 h: la prueba tarda ~10-20 s y gasta ~70 MB (2026-12-08)."""
    import urllib.request
    f = carpeta(cfg) / "red_velocidad.json"
    if not forzar and (guardada := velocidad_guardada(cfg, vigencia_h)):
        return guardada

    def medir(hacer, n=None):
        mejor = 0.0
        for _ in range(2):
            t = time.time()
            try:
                leidos = len(urllib.request.urlopen(hacer(), timeout=60).read())
            except Exception:
                continue
            mejor = max(mejor, (n or leidos) * 8 / (time.time() - t) / 1e6)
        return round(mejor, 1)

    ua = {"User-Agent": "MiSistema"}
    datos = os.urandom(8 * 1024 * 1024)
    def transferencia(sentido, hacer):
        return durante(sentido, hacer) if durante else hacer()

    bajada = transferencia("bajada", lambda: medir(
        lambda: urllib.request.Request("https://speed.cloudflare.com/__down?bytes=25000000", headers=ua)))
    subida = transferencia("subida", lambda: medir(
        lambda: urllib.request.Request("https://speed.cloudflare.com/__up", data=datos, method="POST",
                                       headers={**ua, "Content-Type": "application/octet-stream"}), len(datos)))
    v = {"t": time.time(), "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "bajada_mbps": bajada, "subida_mbps": subida}
    if bajada or subida:
        f.write_text(json.dumps(v), encoding="utf-8")
    return v


def red_ia(cfg, medir_velocidad=False):
    """Una línea con la red para la IA: tipo, enlace, latencia/jitter/pérdida y la última prueba de velocidad."""
    from . import red_router

    muestra = red_router.ultima(cfg)
    tipo = muestra.get("tipo")
    nombre, mbps = enlace()
    l = muestra.get("wan") or {}
    probar = medir_velocidad and not red_router.en_partida_o_directo(cfg)
    v = velocidad(cfg) if probar else velocidad_guardada(cfg)
    enlace_tipo = {"cable": "cable", "wifi": "Wi-Fi"}.get(tipo, "tipo sin confirmar")
    t = f"Red: {enlace_tipo} ({nombre}, enlace {mbps} Mbps); {red_router.texto_juego(muestra)}"
    if medir_velocidad and not probar:
        t += " Prueba de velocidad omitida durante el juego o directo."
    t += (f"; velocidad medida {v['fecha']}: bajada {v['bajada_mbps']} Mbps, subida {v['subida_mbps']} Mbps" if v
          else "; bajada/subida sin medir todavía")
    ojo = []
    if tipo == "wifi":
        ojo.append("va por Wi-Fi: para jugar y transmitir conviene cable")
    if l.get("ms") and l["ms"] > 60:
        ojo.append("latencia alta")
    if l.get("jitter_ms") and l["jitter_ms"] > 15:
        ojo.append("jitter alto (cortes en llamadas y stream)")
    if l.get("perdida_pct"):
        ojo.append("algunas conexiones de prueba no respondieron")
    return t + "." + (f" Ojo: {', '.join(ojo)}." if ojo else "")


def escribir_red(cfg):
    tipo, internet = estado_red()
    (carpeta(cfg) / "red.txt").write_text(GLIFO_RED.get((tipo, internet), GLIFO_RED[(None, False)]), encoding="utf-8")
    return tipo, internet


_contexto = {}  # {"t": time.time(), "texto": ...}: el especialista y su verificador ven LA MISMA lectura


def contexto_ia(cfg, vigencia_s=120):
    """Sensores reales en pocas líneas para que la IA decida con datos: lectura de ahora, últimos 7 días
    (muestras de la vigía), umbrales del plan y lo que más consume. Solo lee; ~2 s. "" si algo falla
    (sin sensores la IA sigue funcionando, solo sin estos datos)."""
    if _contexto and time.time() - _contexto["t"] < vigencia_s:
        return _contexto["texto"]
    try:
        m = leer({"temp_cpu": cfg["sensores"].get("temp_cpu")})
        ahora = [f"CPU {m['cpu_pct']} % de uso", f"RAM {m['ram_pct']} %"]
        if m["cpu_temp_c"] is not None:
            ahora.append(f"CPU {m['cpu_temp_c']} °C")
        if m["gpu_temp_c"] is not None:
            # El modelo de IA que está respondiendo ocupa VRAM ahora: no es uso normal del equipo.
            ahora.append(f"GPU {m['gpu_temp_c']} °C, {m['gpu_uso_pct']} % de uso, {m['gpu_watts']} W, "
                         f"VRAM {m['vram_mb']:.0f} MB (incluye el modelo de IA cargado ahora)")
        g = _nvidia()
        t = [("Equipo de escritorio, sin batería" if psutil.sensors_battery() is None else "Equipo con batería (laptop)")
             + (f"; GPU {g['nombre']}" if g else "") + f"; {round(psutil.virtual_memory().total / 2 ** 30)} GB de RAM.",
             "Ahora: " + ", ".join(ahora) + "."]
        try:  # 2026-12-08 (usuario: "dale sensores de red a la IA"): latencia ~1 s; velocidad solo la guardada
            t.append(red_ia(cfg))
        except Exception:
            pass
        if cfg["sensores"].get("temp_cpu") is None:
            t.append("La temperatura del CPU NO se puede leer en esta PC (no supongas valores).")
        from . import vigia  # import tardío: vigia importa este módulo
        e = vigia.estadisticas(cfg, (datetime.now() - timedelta(days=7)).isoformat())
        if e:
            t.append(f"Últimos 7 días ({e['muestras']} muestras, {e['en_juego'] or 0} jugando): GPU máx {e['gpu_temp_max']} °C "
                     f"(prom {e['gpu_temp_prom']}), CPU uso máx {e['cpu_max']} %, RAM prom {e['ram_prom']} % (máx "
                     f"{e['ram_max']} %), VRAM máx {e['vram_max']} MB"
                     + (f", CPU máx {e['cpu_temp_max']} °C" if e["cpu_temp_max"] else "") + ".")
        else:
            t.append("Historial: aún no hay muestras guardadas.")
        u = cfg["sensores"].get("umbrales")
        if u:
            t.append(f"Umbrales de alerta del plan de hardware: GPU {u['gpu_temp_c']} °C, RAM {u['ram_pct']} %, "
                     f"disco libre {u['disco_libre_pct']} %.")
        por_ram, por_cpu = procesos(3)
        for p in por_ram + por_cpu:
            p["que_es"] = que_es(p["nombre"])
        t.append("Lo que más RAM usa ahora: " + ", ".join(_fila(p, "ram_mb", " MB") for p in por_ram) + ".")
        t.append("Lo que más CPU usa ahora: " + ", ".join(_fila(p, "cpu_pct", " %") for p in por_cpu) + ".")
        por_gpu = procesos_gpu(3)
        if por_gpu:
            t.append("Lo que más usa la tarjeta de video ahora: " + ", ".join(_fila(p, "gpu_pct", " %") for p in por_gpu) + ".")
        t.append("Si el usuario pregunta qué consume recursos o por qué va lento: nombra el programa que más gasta "
                 "(CPU, RAM o tarjeta de video) y dile cómo bajarlo, sin cerrar nada tú. Un fondo animado (Lively, "
                 "Wallpaper Engine) gastando mucha tarjeta de video se baja con un video de la resolución del monitor a 30 "
                 "cuadros por segundo, o pausándolo en pantalla completa.")
        texto = "\n".join(t)
    except Exception as ex:  # sin nvidia-smi, base de datos bloqueada, etc.
        texto = ""
        print(f"  [sensores] sin lectura para la IA: {type(ex).__name__}: {ex}")
    _contexto.update(t=time.time(), texto=texto)
    return texto


def bloque_ia(cfg):
    """Texto listo para pegar en un prompt ("" si no hay lectura)."""
    s = contexto_ia(cfg)
    return (f"\n\nSensores reales de esta PC (úsalos para decidir la mejor configuración; no inventes otros datos):\n{s}"
            if s else "")


def texto_inventario(inv):
    g = inv.get("gpu_nvidia") or {}
    discos = "; ".join(f"{d['nombre']} {d['tipo']} {d['bus']} {d['gb']} GB {d.get('letras') or ''} ({d['salud']})"
                       for d in inv.get("discos", []))
    return (f"Sistema: {inv.get('windows') or inv['so']}\nCPU: {inv['cpu']} ({inv['nucleos']} núcleos/{inv['hilos']} hilos)\n"
            f"RAM: {inv['ram_gb']} GB a {inv.get('ram_mhz') or '?'} MHz\n"
            f"GPU: {', '.join(inv.get('gpus') or []) or 'ninguna'}"
            + (f" — {g['vram_total_mb']:.0f} MB VRAM, {g['temp_c']} °C ahora" if g else "") + "\n"
            f"Discos: {discos or 'sin datos'}\n"
            f"Fuentes que funcionan sin drivers: GPU={'nvidia-smi' if g else 'no'}, temperatura CPU="
            f"{inv.get('temp_cpu') or 'no disponible (solo uso %)'}, SMART={inv.get('smart')}")
