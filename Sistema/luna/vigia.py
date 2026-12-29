"""Vigía: proceso pequeño SIN IA (~25 MB, prioridad mínima) que arranca al iniciar sesión.

- Modo juego automático: si detecta un juego (rutas de Steam/Epic/... o exes de config "vigia"), saca los
  modelos de IA de la VRAM, pone el plan Máximo rendimiento y pausa Rainmeter; al cerrar el juego restaura
  TU plan anterior y Rainmeter. Pide dos lecturas seguidas para no saltar por un proceso de un segundo.
- Rastreo 24/7 (base del diagnóstico: sin historial no se puede responder "por qué va lenta"): cada
  `sensores.muestreo_min` guarda CPU/GPU/RAM/VRAM/temperaturas y los procesos más pesados; además anota eventos
  (programa abierto, modo juego/stream, cierre inesperado). Todo en E:\\Luna\\Datos\\Sensores\\sensores.db.
  Rotación: `rastreo.dias_historial` para la base y `rastreo.log_max_kb`/`log_copias` para vigia.log.
  Todo es código: nunca llama al modelo para registrar.
Todo queda en la bitácora con origen "automático". Se quita con `luna automaticos quitar`.
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import psutil
from filelock import Timeout as TurnoOcupado

from . import nucleo, sensores

_mutex = None  # se guarda para que el mutex viva mientras viva el proceso


def _unica():
    """Solo una vigía a la vez (la tarea puede relanzarla)."""
    global _mutex
    if os.name != "nt":
        return True
    import ctypes
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MiSistemaVigia")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


# ---------------- Muestras ----------------

def _rastreo(cfg):
    """Cuánto historial se guarda (config.json -> rastreo). Todo es CÓDIGO: nunca se llama al modelo para registrar."""
    r = cfg.get("rastreo") or {}
    return {"dias": int(r.get("dias_historial", 90)), "log_kb": int(r.get("log_max_kb", 512)),
            "log_copias": int(r.get("log_copias", 5)), "procesos": int(r.get("procesos_por_muestra", 3))}


def _db(cfg):
    con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db")
    con.execute("CREATE TABLE IF NOT EXISTS muestras (fecha TEXT, cpu_pct REAL, ram_pct REAL, gpu_temp_c REAL, "
                "gpu_uso_pct REAL, gpu_watts REAL, vram_mb REAL, cpu_temp_c REAL, juego TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS procesos_pesados (fecha TEXT, nombre TEXT, cpu_pct REAL, ram_mb REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS eventos (fecha TEXT, tipo TEXT, detalle TEXT)")
    return con


def guardar_muestra(cfg, juego=None, con_procesos=True):
    """Línea base: CPU/GPU/RAM/VRAM/temperaturas + los procesos que más gastan, con fecha. Sirve para medir antes y
    después de cada cambio y para contestar "¿por qué va lenta?" con historia, no con la foto de ahora."""
    m = sensores.leer(cfg["sensores"])
    n = _rastreo(cfg)["procesos"] if con_procesos else 0
    pesados = []
    if n:
        try:
            por_ram, por_cpu = sensores.procesos(n)
            vistos = set()
            for p in por_cpu + por_ram:
                if p["nombre"] not in vistos:
                    vistos.add(p["nombre"])
                    pesados.append((m["fecha"], p["nombre"], p["cpu_pct"], p["ram_mb"]))
        except Exception:  # noqa: BLE001 - un proceso que se cierra a media lectura no tumba la muestra
            pass
    with _db(cfg) as con:
        con.execute("INSERT INTO muestras VALUES (?,?,?,?,?,?,?,?,?)",
                    (m["fecha"], m["cpu_pct"], m["ram_pct"], m["gpu_temp_c"], m["gpu_uso_pct"], m["gpu_watts"],
                     m["vram_mb"], m["cpu_temp_c"], juego))
        con.executemany("INSERT INTO procesos_pesados VALUES (?,?,?,?)", pesados)
    return m


def evento(cfg, tipo, detalle=""):
    """Qué pasó y cuándo: programa abierto, modo juego/stream, cierre inesperado..."""
    with _db(cfg) as con:
        con.execute("INSERT INTO eventos VALUES (?,?,?)", (datetime.now().isoformat(timespec="seconds"), tipo, detalle))


def limpiar_historial(cfg):
    """Rota el historial por días (config rastreo.dias_historial): nunca llena el disco."""
    limite = (datetime.now() - timedelta(days=_rastreo(cfg)["dias"])).isoformat()
    with _db(cfg) as con:
        for tabla in ("muestras", "procesos_pesados", "eventos"):
            con.execute(f"DELETE FROM {tabla} WHERE fecha < ?", (limite,))
    from . import registro
    registro.limpiar(cfg, limite)


def eventos_recientes(cfg, horas=24, maximo=30):
    desde = (datetime.now() - timedelta(hours=horas)).isoformat()
    with _db(cfg) as con:
        return con.execute("SELECT fecha, tipo, detalle FROM eventos WHERE fecha >= ? ORDER BY fecha DESC LIMIT ?",
                           (desde, maximo)).fetchall()


def pesados_recientes(cfg, horas=24, maximo=5):
    """Los procesos que más veces aparecieron entre los pesados en las últimas horas."""
    desde = (datetime.now() - timedelta(hours=horas)).isoformat()
    with _db(cfg) as con:
        return con.execute("SELECT nombre, COUNT(*), ROUND(MAX(cpu_pct), 1), ROUND(MAX(ram_mb)) FROM procesos_pesados "
                           "WHERE fecha >= ? GROUP BY nombre ORDER BY COUNT(*) DESC LIMIT ?", (desde, maximo)).fetchall()


def historial_texto(cfg, horas=24):
    """Lo que pasó en las últimas horas, para "¿por qué va lenta?": muestras, procesos que más pesaron y eventos."""
    partes = []
    e = estadisticas(cfg, (datetime.now() - timedelta(hours=horas)).isoformat())
    if e:
        partes.append(f"Últimas {horas} h ({e['muestras']} muestras): GPU máx {e['gpu_temp_max']} °C, CPU uso máx "
                      f"{e['cpu_max']} %, RAM prom {e['ram_prom']} % (máx {e['ram_max']} %), VRAM máx {e['vram_max']} MB"
                      + (f", CPU máx {e['cpu_temp_max']} °C" if e["cpu_temp_max"] else "") + ".")
    pesados = pesados_recientes(cfg, horas)
    if pesados:
        partes.append("Los que más veces estuvieron entre los pesados: " + ", ".join(
            f"{n} ({veces} muestras, CPU máx {cpu} %, RAM máx {ram:.0f} MB)" for n, veces, cpu, ram in pesados) + ".")
    ev = eventos_recientes(cfg, horas)
    if ev:
        partes.append("Eventos: " + "; ".join(f"{f[11:16]} {t} {d}".strip() for f, t, d in reversed(ev)) + ".")
    return "\n".join(partes)


def revisar_cierre_inesperado(cfg):
    """Al arrancar la vigía: ¿Windows anotó un apagado sin cerrar bien (Kernel-Power 41) desde el último arranque?"""
    if os.name != "nt":
        return None
    ps = ("$e = Get-WinEvent -FilterHashtable @{LogName='System'; Id=41; StartTime=(Get-Date).AddDays(-2)} "
          "-MaxEvents 1 -ErrorAction SilentlyContinue; if ($e) { $e.TimeCreated.ToString('s') }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
                       creationflags=sensores.SIN_VENTANA)
    fecha = r.stdout.strip()
    if not fecha:
        return None
    with _db(cfg) as con:
        ya = con.execute("SELECT 1 FROM eventos WHERE tipo = 'cierre_inesperado' AND detalle = ?", (fecha,)).fetchone()
    if ya:
        return None
    evento(cfg, "cierre_inesperado", fecha)
    return fecha


def estadisticas(cfg, desde):
    """Resumen de las muestras desde una fecha (ISO). None si no hay."""
    with _db(cfg) as con:
        r = con.execute("SELECT COUNT(*), MAX(gpu_temp_c), AVG(gpu_temp_c), MAX(cpu_pct), AVG(ram_pct), MAX(ram_pct), "
                        "MAX(vram_mb), MAX(cpu_temp_c), SUM(juego IS NOT NULL) FROM muestras WHERE fecha >= ?",
                        (desde,)).fetchone()
    if not r[0]:
        return None
    claves = ("muestras", "gpu_temp_max", "gpu_temp_prom", "cpu_max", "ram_prom", "ram_max", "vram_max", "cpu_temp_max",
              "en_juego")
    return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in zip(claves, r)}


def resumen_muestras(cfg, dias=7):
    e = estadisticas(cfg, (datetime.now() - timedelta(days=dias)).isoformat())
    if not e:
        return ""
    return (f"últimos {dias} días, {e['muestras']} muestras: GPU máx {e['gpu_temp_max']} °C (prom {e['gpu_temp_prom']}), "
            f"CPU uso máx {e['cpu_max']} %, RAM prom {e['ram_prom']} % (máx {e['ram_max']} %), VRAM máx {e['vram_max']} MB"
            + (f", CPU máx {e['cpu_temp_max']} °C" if e["cpu_temp_max"] else ""))


# ---------------- Modo juego automático ----------------

def es_juego(cfg, nombre, exe, pid=None):
    """¿Este proceso es parte de un juego? Por ruta (bibliotecas de juegos) o por nombre de exe; nunca lo de excluir
    (launchers, anticheat, redistribuibles). Lo usan detectar_juego y procesos.ajustar."""
    v = cfg["vigia"]
    nombre, exe = (nombre or "").lower(), (exe or "").lower()
    if not nombre or any(x.lower() in exe or x.lower() == nombre for x in v["excluir"]):
        return False
    if nombre in {x.lower() for x in v["exes_juego"]} or any(r.lower() in exe for r in v["rutas_juego"]):
        return True
    if nombre == "javaw.exe" and pid:
        from .optimizar_minecraft import es_cliente_java

        try:
            return es_cliente_java(psutil.Process(pid).cmdline())
        except psutil.Error:
            return False
    return False


def _pids_con_ventana():
    """Procesos con al menos una ventana visible (minimizada cuenta). 2026-12-10: al cerrar Roblox quedó un
    RobloxPlayerBeta.exe SIN ventana; la vigía lo tomó como juego abierto y dejó el panel (Rainmeter) cerrado."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    pids = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cada(hwnd, _):
        if u.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    u.EnumWindows(cada, 0)
    return pids


def detectar_juego(cfg, procesos=None):
    """Nombre del juego que corre, o None. Si hay varios procesos del juego (lanzador + juego, p. ej.
    FortniteBootstrapper + FortniteClient-Win64-Shipping), da el que más memoria usa: ése es el juego de verdad.
    Un proceso de juego sin ninguna ventana visible no cuenta (se quedó en segundo plano tras cerrar el juego)."""
    mejor, mem = None, -1
    con_ventana = _pids_con_ventana() if procesos is None else None
    for p in procesos if procesos is not None else psutil.process_iter(["name", "exe", "memory_info"]):
        if es_juego(cfg, p.info["name"], p.info["exe"], getattr(p, "pid", None)):
            if con_ventana is not None and p.pid not in con_ventana:
                continue
            m = getattr(p.info.get("memory_info"), "rss", 0) or 0
            if m > mem:
                mejor, mem = p.info["name"], m
    return mejor


def detectar_stream(cfg, procesos=None):
    """Nombre del proceso de OBS (u otro de vigia.exes_stream) si está abierto, o None."""
    exes = {x.lower() for x in cfg["vigia"]["exes_stream"]}
    for p in procesos if procesos is not None else psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in exes:
            return p.info["name"]
    return None


def _estado(cfg):
    return sensores.carpeta(cfg) / "vigia_estado.json"


def ajustar_procesos(cfg, juego, stream):
    """Mientras dura el modo: sube juego/OBS y baja lo de fondo que eligió la IA (`luna procesos`). Cada vuelta, para
    que también se ajusten los procesos que se abren después (p. ej. OBS a mitad de partida)."""
    from . import procesos
    f = _estado(cfg)
    if not f.exists():
        return []
    e = json.loads(f.read_text(encoding="utf-8"))
    cambios = procesos.ajustar(cfg, e.setdefault("prioridades", {}), juego, stream)
    if cambios:
        e["stream"] = e.get("stream") or stream
        f.write_text(json.dumps(e), encoding="utf-8")
    return cambios


def activar_juego(cfg, juego, stream=None):
    from .herramientas import diseno, optimizacion, programas
    from .herramientas.sistema import bitacora
    antes = {"plan_energia": optimizacion.plan_activo(), "rainmeter_corriendo": programas.corriendo("Rainmeter.exe")}
    hecho = []
    try:
        with nucleo.turno_ollama(timeout=0):
            for m in nucleo.modelos_en_vram(cfg):
                nucleo.descargar_de_vram(cfg, m)
                hecho.append(f"descargué {m}")
    except TurnoOcupado:
        hecho.append("Ollama está atendiendo otra solicitud")
    except (urllib.error.URLError, OSError):
        pass  # Ollama apagado: no hay nada en VRAM
    objetivo = cfg["acciones"]["perfil_juego"]["plan_juego"]
    cambio = subprocess.run(["powercfg", "/setactive", objetivo], capture_output=True,
                            creationflags=sensores.SIN_VENTANA)
    energia_ok = cambio.returncode == 0 and (optimizacion.plan_activo() or "").lower() == objetivo.lower()
    hecho.append("plan Máximo rendimiento" if energia_ok else "Windows no confirmó el cambio del plan de energía")
    # Solo con un juego: con OBS solo (stream) el panel se queda, el usuario lo usa mientras transmite.
    if juego and cfg["vigia"]["pausar_widgets"] and antes["rainmeter_corriendo"]:
        diseno.bang(cfg, "!Quit")
        hecho.append("Rainmeter pausado")
    _estado(cfg).write_text(json.dumps({"juego": juego or stream, "stream": stream, "antes": antes, "prioridades": {},
                                        "panel_pausado": "Rainmeter pausado" in hecho}), encoding="utf-8")
    cambios = ajustar_procesos(cfg, juego, stream)
    if cambios:
        hecho.append("prioridades: " + ", ".join(cambios))
    if juego and bloquear_tecla_windows(cfg):
        hecho.append("tecla Windows bloqueada con el juego al frente")
    if juego:
        from . import prueba_fortnite
        if prueba_fortnite.lanzar_si_pendiente(cfg, juego):
            hecho.append("prueba de perfil de Fortnite grabando")
    bitacora("modo_juego_auto", "aplicado" if energia_ok else "parcial",
             {"juego": juego, "stream": stream}, antes, ", ".join(hecho), origen="automático")


def bloquear_tecla_windows(cfg):
    """Arranca `luna tecla-windows` (proceso aparte en prioridad alta; se cierra solo sin juego). Una sola copia.
    Se apaga con vigia.bloquear_tecla_windows = false en la config."""
    if os.name != "nt" or not cfg["vigia"].get("bloquear_tecla_windows", True):
        return False
    for p in psutil.process_iter(["name", "cmdline"]):
        if "tecla-windows" in " ".join(p.info.get("cmdline") or []):
            return True
    raiz = Path(__file__).resolve().parent.parent
    pyw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pyw if pyw.exists() else sys.executable), "-m", "luna", "tecla-windows"], cwd=raiz,
                     creationflags=sensores.SIN_VENTANA)
    return True


def cambio_dentro_del_modo(cfg, juego):
    """El modo ya está activo y un juego aparece o se va (p. ej. stream con OBS y luego abres un juego, o cierras el
    juego pero sigues transmitiendo). Con juego: pausa el panel; sin juego (queda solo stream): lo regresa.
    Devuelve lo hecho ("" si nada)."""
    from .herramientas import diseno, programas
    f = _estado(cfg)
    if not f.exists():
        return ""
    e = json.loads(f.read_text(encoding="utf-8"))
    hecho = ""
    if juego and not e.get("panel_pausado") and cfg["vigia"]["pausar_widgets"] and programas.corriendo("Rainmeter.exe"):
        diseno.bang(cfg, "!Quit")
        e["panel_pausado"], hecho = True, f"entró {juego}: Rainmeter pausado"
    elif not juego and e.get("panel_pausado"):
        if e["antes"].get("rainmeter_corriendo") and not programas.corriendo("Rainmeter.exe"):
            subprocess.Popen([str(programas.exe(cfg, "rainmeter"))], creationflags=sensores.SIN_VENTANA)
        e["panel_pausado"], hecho = False, "se cerró el juego (sigue el stream): Rainmeter reanudado"
    if hecho:
        f.write_text(json.dumps(e), encoding="utf-8")
    return hecho


def desactivar_juego(cfg):
    from .herramientas import optimizacion, programas
    from .herramientas.sistema import bitacora
    f = _estado(cfg)
    if not f.exists():
        return True
    e = json.loads(f.read_text(encoding="utf-8"))
    hecho = []
    if e.get("prioridades"):
        from . import procesos
        hecho.append(f"{procesos.restaurar(e['prioridades'])} procesos a su prioridad anterior")
    anterior = e["antes"]["plan_energia"]
    energia_ok = True
    if anterior:
        cambio = subprocess.run(["powercfg", "/setactive", anterior], capture_output=True,
                                creationflags=sensores.SIN_VENTANA)
        energia_ok = cambio.returncode == 0 and (optimizacion.plan_activo() or "").lower() == anterior.lower()
        hecho.append("plan de energía restaurado" if energia_ok else "Windows no confirmó la restauración del plan")
    if e["antes"]["rainmeter_corriendo"] and not programas.corriendo("Rainmeter.exe"):
        subprocess.Popen([str(programas.exe(cfg, "rainmeter"))], creationflags=sensores.SIN_VENTANA)
        hecho.append("Rainmeter reanudado")
    if energia_ok:
        f.unlink()
    else:
        e.update(prioridades={}, panel_pausado=False)
        f.write_text(json.dumps(e), encoding="utf-8")
    bitacora("modo_juego_auto", "deshecho" if energia_ok else "parcial",
             {"juego": e["juego"]}, e["antes"], ", ".join(hecho), origen="automático")
    return energia_ok


def rotar_log(f, max_kb, copias):
    """vigia.log -> vigia.log.1 -> ... -> vigia.log.<copias> (el más viejo se borra). Por tamaño; configurable."""
    if not f.exists() or f.stat().st_size <= max_kb * 1024:
        return
    for i in range(copias, 0, -1):
        viejo = f.with_name(f"{f.name}.{i}")
        if i == copias:
            viejo.unlink(missing_ok=True)
        elif viejo.exists():
            viejo.replace(f.with_name(f"{f.name}.{i + 1}"))
    if copias:
        f.replace(f.with_name(f"{f.name}.1"))
    else:
        f.unlink()


def _log(cfg, texto):
    f = sensores.carpeta(cfg) / "vigia.log"
    r = _rastreo(cfg)
    rotar_log(f, r["log_kb"], r["log_copias"])  # tope: el log nunca crece sin límite
    with open(f, "a", encoding="utf-8") as h:
        h.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {texto}\n")


_abiertos = {"nombres": None}


def _programas_con_ventana():
    pids = _pids_con_ventana() or set()
    nombres = set()
    for pid in pids:
        try:
            nombres.add(psutil.Process(pid).name())
        except psutil.Error:
            continue
    return nombres


def registrar_aperturas(cfg):
    """Evento por cada programa con ventana que se abrió desde la vuelta anterior (la primera vuelta solo mira)."""
    ahora = _programas_con_ventana()
    antes = _abiertos["nombres"]
    _abiertos["nombres"] = ahora
    if antes is None:
        return []
    nuevos = sorted(ahora - antes)
    for n in nuevos:
        evento(cfg, "abrio", n)
    return nuevos


_tarjeta = {"t": 0.0, "hay": False}
_ia_programas = {"t": -1e9, "hilo": None}


def _tarjeta_programas():
    """¿El panel tiene la tarjeta programas_abiertos? (se relee el diseño cada minuto, no cada vuelta)."""
    if time.monotonic() - _tarjeta["t"] >= 60:
        _tarjeta["t"] = time.monotonic()
        try:
            from .herramientas import diseno
            _tarjeta["hay"] = "programas_abiertos" in json.dumps(diseno.actual().get("widgets") or [])
        except Exception:  # noqa: BLE001 - sin diseño legible no hay tarjeta
            _tarjeta["hay"] = False
    return _tarjeta["hay"]


def _revisar_programas_nuevos(cfg, uso, grupos, juego_en_curso):
    """Programas que la IA aún no revisó -> ella decide si salen en la tarjeta y su nombre. En un hilo, a lo más
    cada 10 min, nunca jugando ni con otro modelo en la VRAM (una GPU de 8 GB, un modelo a la vez)."""
    import threading
    nuevos = uso.sin_decidir(cfg, grupos)
    hilo = _ia_programas["hilo"]
    if not nuevos or juego_en_curso or (hilo and hilo.is_alive()) or time.monotonic() - _ia_programas["t"] < 600:
        return
    try:
        if nucleo.modelos_en_vram(cfg):
            return
    except Exception:  # noqa: BLE001 - Ollama apagado: se intenta más tarde
        return
    _ia_programas["t"] = time.monotonic()

    def trabajo():
        # 2026-12-09 18:36: el modo juego descargó la IA y 10 s después este hilo la volvió a cargar con Fortnite
        # abierto (juego_en_curso aún era None: el modo espera dos lecturas). Se mira el proceso del juego directo,
        # y si un juego se abrió mientras la IA pensaba, se saca de la VRAM al terminar.
        if detectar_juego(cfg) or detectar_stream(cfg):
            return
        try:
            with nucleo.turno_ollama(timeout=0):
                if detectar_juego(cfg) or detectar_stream(cfg):
                    return
                uso.decidir_programas(cfg, nuevos)
                _log(cfg, "IA revisó programas para el panel: " + ", ".join(Path(g["exe"]).name for g in nuevos))
        except TurnoOcupado:
            _ia_programas["t"] = time.monotonic() - 540  # vuelve a intentar en un minuto
        except Exception as e:
            _log(cfg, f"IA de programas falló: {type(e).__name__}: {e}")

    _ia_programas["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _ia_programas["hilo"].start()


def _tema_puesto():
    from .herramientas import norbanner
    try:
        d = norbanner.leer()
    except (OSError, ValueError):
        return None
    from . import luces
    return luces.nombre_puesto(d.get("desktop", {}))


def _musica_suena():
    from . import genero
    return bool(genero.sonando())


# Sin teclado ni mouse este tiempo, y sin juego, OBS ni música, el escritorio pasa a Limpio.
INACTIVIDAD_S = 180
MUSICA_GRACIA_S = 45  # entre canción y canción no se sale de Música
BASE, AUTOMATICOS = "Home", ("Juego", "Música", "Limpio")
_escritorio_auto = {"foto": None, "objetivo": "arranque", "musica": None}


def segundos_sin_actividad():
    """Segundos desde el último teclado o mouse. Si Windows no lo dice, se toma como actividad."""
    if os.name != "nt":
        return 0.0
    from . import actividad
    if (real := actividad.segundos()) is not None:  # sin los temblores del ratón
        return real
    import ctypes

    class _Ultima(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = _Ultima()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    tick = ctypes.windll.kernel32.GetTickCount()
    return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0


def segundos_suspendido():
    import ctypes

    kernel = ctypes.windll.kernel32
    despierto = ctypes.c_ulonglong()
    if not kernel.QueryUnbiasedInterruptTime(ctypes.byref(despierto)):
        return None
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel.GetTickCount64() / 1000 - despierto.value / 10_000_000


def seguir_escritorio(juego, stream, log=print, inactivo=None):
    """Juego u OBS -> Juego. Música -> Música. Sin actividad -> Limpio. Si no hay nada de eso, Home (2026-12-27, usuario: "los
    escritorios son diseñados para que carguen en la ejecución, no para que yo los cambie; por defecto en home")."""
    from .herramientas import norbanner
    if norbanner.en_obra():  # el usuario está construyendo: el escritorio no se le cambia de las manos
        return
    ahora = time.monotonic()
    if suena := _musica_suena():
        _escritorio_auto["musica"] = ahora
    elif _escritorio_auto["objetivo"] == "Música" and _escritorio_auto.get("musica") is not None:
        suena = ahora - _escritorio_auto["musica"] < MUSICA_GRACIA_S
    if juego or stream:
        objetivo, porque = "Juego", f"está abierto {juego or stream}"
    elif suena:
        objetivo, porque = "Música", "está sonando música"
    elif (segundos_sin_actividad() if inactivo is None else inactivo) >= INACTIVIDAD_S:
        objetivo, porque = "Limpio", f"nadie usa la PC desde hace {INACTIVIDAD_S // 60} minutos"
    else:
        objetivo = None
        porque = {"Juego": "se cerró el juego", "Música": "ya no suena música", "Limpio": "volviste a usar la PC"}.get(
            _escritorio_auto["objetivo"], "no hay juego ni música")
    if objetivo == _escritorio_auto["objetivo"]:
        return
    actual = _tema_puesto()
    if objetivo:
        if objetivo not in norbanner.temas():
            return
        if _escritorio_auto["foto"] is None:
            try:
                _escritorio_auto["foto"] = {**norbanner.foto_escritorio(), "tema": actual}
            except (OSError, ValueError):
                _escritorio_auto["foto"] = {"tema": actual}
        if actual != objetivo:
            norbanner.aplicar_escritorio(objetivo)
            log(f"Escritorio {objetivo} puesto, porque {porque}.")
        _escritorio_auto["objetivo"] = objetivo
        return
    foto = _escritorio_auto["foto"]
    _escritorio_auto.update(foto=None, objetivo=None)
    if (not foto or foto.get("tema") in AUTOMATICOS) and BASE in norbanner.temas():
        # Antes se regresaba a "lo que estaba": si Luna se reiniciaba con Juego puesto, Juego se quedaba para siempre.
        if actual in AUTOMATICOS:
            norbanner.aplicar_escritorio(BASE)
            log(f"Escritorio {BASE} puesto, porque {porque}.")
        return
    if not foto:
        return
    if foto.get("widgets") is not None:
        norbanner.aplicar_foto(foto)
        log(f"Escritorio {foto.get('tema') or 'de antes'} de vuelta, porque {porque}.")
    elif foto.get("tema") and foto["tema"] != actual and foto["tema"] in norbanner.temas():
        norbanner.aplicar_escritorio(foto["tema"])
        log(f"Escritorio {foto['tema']} de vuelta.")


_ram_aviso = {"t": 0.0}


def avisar_ram(juego, log=print):
    if not juego or psutil.virtual_memory().percent < 90:
        return
    if time.monotonic() - _ram_aviso["t"] < 60:
        return
    _ram_aviso["t"] = time.monotonic()
    pesados = []
    for proceso in psutil.process_iter(["name", "memory_info"]):
        try:
            pesados.append((proceso.info["memory_info"].rss, proceso.info["name"]))
        except (psutil.Error, AttributeError, TypeError):
            continue
    pesados.sort(reverse=True)
    if not pesados:
        return
    rss, nombre = pesados[0]
    log(f"RAM al {psutil.virtual_memory().percent:.0f} %. El que más usa es {nombre} ({rss / 1e9:.1f} GB). "
        "Si quieres que lo cierre, dímelo y lo hago con tu sí.")


ESPERA_SI_PIDEN = 4  # si un programa pide que no se duerma, se le espera 4 veces ese tiempo; con un video, siempre
SUSPENDER_MIN = 15  # sin nadie este tiempo, ya en Limpio, la PC se suspende (config: vigia.suspender_min; 0 = nunca)
_carga = {"cpu": None, "gpu": None, "ocupada_hasta": 0.0}
_suspension = {"dicho": None}


def _trabajo_pesado(ahora):
    """Un trabajo largo sin nadie enfrente (la IA pensando, exportar un video) no se corta."""
    t = psutil.cpu_times()
    total, libre = sum(t), t.idle
    antes, _carga["cpu"] = _carga["cpu"], (total, libre)
    cpu = 100 * (1 - (libre - antes[1]) / (total - antes[0])) if antes and total > antes[0] else 0
    if cpu >= 30 or (_carga["gpu"] or 0) >= 60:
        _carga["ocupada_hasta"] = ahora + 120
    return ahora < _carga["ocupada_hasta"]


def segundos_para_suspender(cfg):
    """None = la suspensión se queda como la tenga Windows (semana de uso, si no se eligió un tiempo)."""
    from . import semana_uso
    minutos = cfg["vigia"].get("suspender_min")
    if minutos is None:
        return None if semana_uso.activo(cfg) else SUSPENDER_MIN * 60
    return int(max(minutos * 60, INACTIVIDAD_S + 30)) if minutos else None


def suspender_si_toca(inactivo, tras_s, log=print):
    """Ya en Limpio y sin trabajo. Lo hace Luna porque a Windows un aparato USB le reinicia la cuenta (actividad.py)."""
    from . import actividad
    if tras_s is None or inactivo < tras_s:
        _suspension["dicho"] = None
        return False
    piden = actividad.piden_despierta()
    if piden & 2 or piden and inactivo < tras_s * ESPERA_SI_PIDEN:
        if _suspension["dicho"] is None:
            log("No suspendo la PC, porque un programa le pidió a Windows que no se duerma.")
            _suspension["dicho"] = True
        return False
    log(f"Suspendo la PC, porque nadie la usa desde hace {inactivo / 60:.0f} minutos.")
    actividad.suspender()
    return True


_red = {"t": 0.0, "bytes": 0, "ocupada_hasta": 0.0, "dicho": False}


def trabajando(log=print, umbral_mb_s=1.0):
    """¿Se está instalando Luna o la PC está descargando? Entonces NO se pone el ahorro de Limpio (Economizador y
    suspender a los 3,5 min). 2026-12-20, prueba en otra PC: mientras bajaba 20 GB de modelos nadie tocaba el
    teclado, el escritorio pasó a Limpio y Luna puso el Economizador tres veces en una PC de escritorio."""
    import psutil
    from . import rutas
    from .herramientas.sistema import CARPETA
    ocupado = ""
    for avance in (rutas.INSTALACION / "avance.json", CARPETA / "primer_arranque_avance.json"):
        try:
            if time.time() - avance.stat().st_mtime < 900 and not json.loads(
                    avance.read_text(encoding="utf-8")).get("fin"):
                ocupado = "se está instalando Luna"
        except (OSError, ValueError):
            continue
    ahora, recibido = time.monotonic(), psutil.net_io_counters().bytes_recv
    if _red["t"]:
        vel = (recibido - _red["bytes"]) / max(1.0, ahora - _red["t"]) / 2 ** 20
        if vel >= umbral_mb_s:
            _red["ocupada_hasta"] = ahora + 120  # una pausa corta en la descarga no cuenta como "terminó"
    _red["t"], _red["bytes"] = ahora, recibido
    if not ocupado and ahora < _red["ocupada_hasta"]:
        ocupado = "hay una descarga en curso"
    if _trabajo_pesado(ahora) and not ocupado:
        ocupado = "la PC está haciendo un trabajo pesado"
    if ocupado and not _red["dicho"]:
        log(f"Limpio: no pongo el ahorro de energía porque {ocupado}.")
    _red["dicho"] = bool(ocupado)
    return bool(ocupado)


_viva = {"t": time.monotonic()}


def sigo_viva(juego=None, log=print, cada_s=3600):
    """Una línea por hora en vigia.log (2026-12-20: el log quedaba callado horas y no se sabía si trabajaba)."""
    if time.monotonic() - _viva["t"] < cada_s:
        return
    _viva["t"] = time.monotonic()
    m = psutil.virtual_memory().percent
    log(f"vigía: sigo trabajando (RAM {m:.0f} %" + (f", juego: {juego}" if juego else "") + ").")


_ollama_visto = {"t": 0.0, "aviso": "", "aviso_t": 0.0}


def cuidar_ollama(cfg, log=print):
    if time.monotonic() - _ollama_visto["t"] < 120:
        return
    _ollama_visto["t"] = time.monotonic()
    from . import centinela, ollama_vida, salud
    if ollama_vida.al_pedir(cfg):  # apagado es lo normal: se enciende al pedirle algo a Luna
        ollama_vida.descansar(cfg, log)
        return
    ok, texto = salud.ollama(cfg)
    if ok:
        _ollama_visto["aviso"] = ""
        return
    bien, detalle = centinela._accion_ollama(cfg, [])
    mensaje = detalle if bien else f"Ollama no responde: {texto}. {detalle}"
    # 2026-12-20: el mismo aviso cada 2 min llenaba vigia.log; el mismo texto se repite a lo más cada hora.
    if bien or mensaje != _ollama_visto["aviso"] or time.monotonic() - _ollama_visto["aviso_t"] > 3600:
        log(mensaje)
        _ollama_visto["aviso"], _ollama_visto["aviso_t"] = ("" if bien else mensaje), time.monotonic()


_plan_visto = {"plan": None}


def recordar_plan_luna(plan):
    _plan_visto["plan"] = plan


def cuidar_plan_msi(log=print):
    from .herramientas import optimizacion
    plan = optimizacion.plan_activo()
    previo = _plan_visto["plan"]
    _plan_visto["plan"] = plan
    if not previo or not plan or plan.lower() == previo.lower():
        return
    msi = any((p.info.get("name") or "").lower().startswith(("msi.", "msi_"))
              for p in psutil.process_iter(["name"]))
    if not msi:
        return
    resultado = subprocess.run(["powercfg", "/setactive", previo], capture_output=True,
                               creationflags=sensores.SIN_VENTANA)
    _plan_visto["plan"] = previo
    if resultado.returncode:
        log(f"Windows rechazó restaurar el plan de energía de Luna (código {resultado.returncode}).")
        return
    log("MSI Center cambió el plan de energía; lo regresé al que tenía Luna.")


def bucle(cfg=None):
    cfg = cfg or nucleo.cargar_config()
    if not _unica():
        return
    psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS if os.name == "nt" else 19)
    _log(cfg, "vigía iniciada")
    try:
        cuidar_ollama(cfg, lambda t: _log(cfg, t))
    except Exception as e:  # noqa: BLE001
        _log(cfg, f"Ollama: no pude revisarlo al arrancar ({e})")
    evento(cfg, "vigia", "iniciada")
    try:
        cierre = revisar_cierre_inesperado(cfg)
        if cierre:
            _log(cfg, f"Windows anotó un cierre inesperado (Kernel-Power 41) el {cierre}")
    except Exception as e:  # noqa: BLE001
        _log(cfg, f"no pude revisar cierres inesperados: {e}")
    ultima_limpieza = 0.0
    ultima_sync_chat = time.monotonic() - 60
    juego_en_curso = None
    if _estado(cfg).exists():  # la vigía se cerró a mitad de un juego: se retoma el estado guardado
        juego_en_curso = json.loads(_estado(cfg).read_text(encoding="utf-8"))["juego"]
    seguidas, ultima_muestra, ultimo_uso, ultima_red = 0, 0.0, time.monotonic(), 0.0
    ultimos_procesos = 0.0
    reintentar_restauracion = 0.0
    ultima_luz = 0.0
    habia_juego = False
    habia_bloqueo = False
    suspension_previa, ultima_reanudacion = None, time.monotonic()
    if os.name == "nt":  # la muesca de Rainmeter aparece/se oculta junto con la barra de Windows
        from . import dock_sync
        dock_sync.iniciar(lambda t: _log(cfg, t))
        from . import vhub_teclado
        vhub_teclado.iniciar(lambda t: _log(cfg, t))
    if os.name == "nt":  # widgets de Luna en el escritorio de Norbanner (2026-12-16): gráficas, chat, apps
        try:
            from . import chat_agentes, widgets_datos
            widgets_datos.hilo(cfg)
            chat_agentes.preparar()
        except Exception as e:  # noqa: BLE001
            _log(cfg, f"widgets: no pude prepararlos ({e})")
    while True:
        try:
            cfg = nucleo.cargar_config()  # toma cambios de config sin reiniciar
            if os.name == "nt" and not juego_en_curso:  # 2026-12-28: Luna se actualiza sola desde GitHub
                from . import actualizar_luna, luces
                if actualizar_luna.hay_codigo_nuevo():
                    _log(cfg, "Luna se actualizó: la vigía se cierra y vuelve a abrir con el código nuevo")
                    return
                actualizar_luna.tick(cfg, False, luces.escritorio_limpio(), lambda t: _log(cfg, t))
            if os.name == "nt":  # semana de uso: FPS, red, calor, bajones y subidas, minuto a minuto (2026-12-22)
                from . import registro
                registro.asegurar(lambda t: _log(cfg, t))
            v = cfg["vigia"]
            auto = v["modo_juego_auto"] and os.name == "nt"
            juego = detectar_juego(cfg) if auto else None
            stream = detectar_stream(cfg) if auto else None  # OBS abierto = modo stream (con o sin juego)
            activo = juego or stream
            if os.name == "nt":
                from . import actividad, ahorro_limpio, luces
                actividad.asegurar()
                inactivo = 0.0
                log = lambda t: _log(cfg, t)
                try:
                    suspendido = segundos_suspendido()
                    if suspendido is not None:
                        if suspension_previa is not None and suspendido - suspension_previa > 1:
                            ultima_reanudacion = time.monotonic()
                            ultima_muestra = float("-inf")
                        suspension_previa = suspendido
                    inactivo = segundos_sin_actividad()
                    inactivo = min(inactivo, time.monotonic() - ultima_reanudacion)
                    seguir_escritorio(juego, stream, log, inactivo=inactivo)
                except (OSError, RuntimeError, ValueError) as e:
                    log(f"Escritorio automático: {e}")
                try:
                    limpio = (not activo and not juego_en_curso and luces.escritorio_limpio()
                              and not trabajando(log))
                    if limpio or ahorro_limpio.puesto():
                        _plan_visto["plan"] = None
                        tras_s = segundos_para_suspender(cfg)
                        ahorro_limpio.seguir(cfg, limpio, log, suspender_s=tras_s)
                        if limpio:
                            suspender_si_toca(inactivo, tras_s, log)
                    elif not activo and not juego_en_curso:
                        cuidar_plan_msi(log)
                    else:
                        _plan_visto["plan"] = None
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                    log(f"Ahorro de Limpio: {e}")
                if not stream:  # obs-websocket se enciende con OBS cerrado, si se pidió OBS en vivo
                    try:
                        from . import obs_vivo
                        obs_vivo.activar_si_pendiente(cfg, log)
                        from . import obs_cuentas  # OBS + la plataforma que marcó al instalar (2026-12-21)
                        obs_cuentas.aplicar_si_pendiente(cfg, log)
                    except Exception as e:  # noqa: BLE001 - nunca tumba la vigía
                        log(f"OBS en vivo: {e}")
            # Dos lecturas seguidas antes de cambiar nada: un proceso de paso no activa ni corta el modo.
            cambio = (activo is not None) != (juego_en_curso is not None)
            seguidas = seguidas + 1 if cambio else 0
            if seguidas >= 2 and (activo or time.monotonic() >= reintentar_restauracion):
                if activo:
                    activar_juego(cfg, juego, stream)
                    modo = f"{'juego' if juego else ''}{'+' if juego and stream else ''}{'stream' if stream else ''}"
                    _log(cfg, f"modo {modo} ON ({activo})")
                    evento(cfg, f"modo_{modo.replace('+', '_')}_on", str(activo))
                else:
                    if desactivar_juego(cfg):
                        _log(cfg, f"modo juego/stream OFF ({juego_en_curso} se cerró)")
                        evento(cfg, "modo_off", str(juego_en_curso))
                    else:
                        reintentar_restauracion = time.monotonic() + 60
                        activo = juego_en_curso  # conserva el estado y sigue tomando muestras mientras se reintenta
                juego_en_curso, seguidas = activo, 0
            elif juego_en_curso and activo:  # sigue activo: ajusta procesos nuevos (OBS a mitad de partida, etc.)
                if bool(juego) != habia_juego:  # el juego entró o salió con el stream abierto
                    t = cambio_dentro_del_modo(cfg, juego)
                    if t:
                        _log(cfg, t)
                    if juego:
                        bloquear_tecla_windows(cfg)
                elif juego and not habia_bloqueo:  # vigía reiniciada a mitad de un juego
                    bloquear_tecla_windows(cfg)
                    from . import prueba_fortnite
                    prueba_fortnite.lanzar_si_pendiente(cfg, juego)
                habia_bloqueo = bool(juego)
                cambios = ajustar_procesos(cfg, juego, stream)
                if cambios:
                    _log(cfg, "prioridades: " + ", ".join(cambios))
            # 2026-12-18 ("debe guardar mas muestras para un resultado exacto"): jugando o en stream, una muestra cada
            # muestreo_juego_s (16 muestras en un directo de 4 h no alcanzaban); los procesos, cada 5 min.
            cada = (cfg["sensores"].get("muestreo_juego_s", 15) if juego_en_curso
                    else cfg["sensores"].get("muestreo_min", 10) * 60)
            if time.monotonic() - ultima_muestra >= cada:
                procesos_ok = not juego_en_curso or time.monotonic() - ultimos_procesos >= 300
                guardar_muestra(cfg, juego_en_curso, con_procesos=procesos_ok)
                ultima_muestra = time.monotonic()
                if procesos_ok:
                    ultimos_procesos = ultima_muestra
            if os.name == "nt":
                registrar_aperturas(cfg)
                ahora_chat = time.monotonic()
                if ahora_chat - ultima_sync_chat >= 60:
                    ultima_sync_chat = ahora_chat
                    from . import chat_registros

                    try:
                        chat_registros.actualizar_historial(chat_registros.carpeta_compartida())
                    except (OSError, TimeoutError) as error:
                        _log(cfg, f"No pude actualizar los registros del chat: {error}")
            if time.monotonic() - ultima_limpieza >= 6 * 3600:  # rota el historial por días
                limpiar_historial(cfg)
                ultima_limpieza = time.monotonic()
            # Tarjetas temperatura_gpu / uso_gpu / temperatura_cpu del panel: Rainmeter solo lee este archivo
            # ("GPU °C|GPU uso %|CPU °C"). El CPU solo si los sensores encontraron una fuente (sensores.temp_cpu).
            g = sensores._nvidia() if os.name == "nt" else None
            _carga["gpu"] = g and g.get("uso_pct")
            num = lambda k: "" if not g or g[k] is None else str(round(g[k]))
            fuente = cfg["sensores"].get("temp_cpu")
            cpu = sensores._temp_cpu_lhm(cfg) if os.name == "nt" else None  # LibreHardwareMonitor, si está
            if cpu is None:
                cpu = (sensores._temp_cpu_windows() if fuente == "zona_termica" else
                       sensores._temp_cpu_linux() if fuente == "kernel" else None)
            (sensores.carpeta(cfg) / "temperatura.txt").write_text(
                f"{num('temp_c')}|{num('uso_pct')}|{'' if cpu is None else round(cpu)}", encoding="utf-8")
            if os.name == "nt":  # Luna System: rendimiento automático con los sensores (2026-12-15, panel_luna.py)
                from . import panel_luna
                panel_luna.tick(cfg, {"juego": juego, "stream": stream, "cpu_pct": psutil.cpu_percent(None),
                                      "gpu_pct": g and g.get("uso_pct"), "cpu_c": cpu,
                                      "gpu_c": g and g.get("temp_c")}, lambda t: _log(cfg, t),
                                al_cambiar_plan=recordar_plan_luna)
            if _tarjeta_programas():  # tarjeta programas_abiertos del panel (Rainmeter solo lee el archivo)
                from . import uso as _uso
                grupos = _uso.programas_abiertos()
                _uso.escribir_programas_abiertos(cfg, grupos)
                _revisar_programas_nuevos(cfg, _uso, grupos, juego_en_curso)
            habia_juego = bool(juego)
            # Centinela (2026-12-09): escaneo permanente de anomalías y arreglo de lo seguro, en un hilo. También
            # jugando (el calor importa más ahí), pero en modo ligero: sin tocar el panel ni el disco.
            from . import centinela
            centinela.tick(cfg, juego_en_curso, lambda t: _log(cfg, t))
            if os.name == "nt":  # 2026-12-18 "se trabo el escritorio": aviso de Norbanner sin contestar -> No
                try:
                    from .herramientas import reparar as _rep
                    hecho = _rep.vigilar_dialogos(cfg["vigia"].get("dialogo_gracia_s", 30))
                    if hecho:
                        from .herramientas.sistema import bitacora
                        bitacora("dialogo_trabado", "aplicado", {}, None, hecho, origen="automático")
                        _log(cfg, hecho)
                except Exception as e:  # noqa: BLE001
                    _log(cfg, f"avisos de Norbanner: no pude revisar ({e})")
            if os.name == "nt":  # 2026-12-16: versión nueva de Norbanner -> se instala con los parches y avisa
                from . import luces
                # Limpio es ahorro: se deja el wallpaper y se pausa lo del escritorio hasta que haya actividad.
                limpio = luces.escritorio_limpio()
                musica = False if limpio else luces.escritorio_musica()
                if not limpio:
                    from . import norbanner_auto
                    norbanner_auto.tick(cfg, juego_en_curso, lambda t: _log(cfg, t))
                    from . import widgets_datos  # menú de apps del escritorio: lo nuevo se acomoda cada hora
                    widgets_datos.tick(cfg, juego_en_curso, lambda t: _log(cfg, t))
                    from . import genero  # 2026-12-17: el género de lo que suena -> estilo de la letra (escritorio Música)
                    genero.tick(cfg, juego_en_curso, lambda t: _log(cfg, t))
                from . import vigia_musica
                if musica:  # la fila la publica sona_video.py, que vive mientras se está en Música
                    from . import letra_motion  # 2026-12-18: favoritas nuevas -> su motion graphics en la letra
                    letra_motion.tick(cfg, juego_en_curso, lambda t: _log(cfg, t))
                    # 2026-12-19: el oído de la letra (aprende dónde entra la voz de cada renglón)
                    from . import letra_oido
                    letra_oido.asegurar_hilo(luces.escritorio_musica, lambda t: _log(cfg, t))
                vigia_musica.tick(musica, lambda t: _log(cfg, t))
            if time.monotonic() - ultima_red >= 10:  # ícono de internet del panel (cable / Wi-Fi / sin internet)
                sensores.escribir_red(cfg)
                ultima_red = time.monotonic()
            if os.name == "nt":
                try:
                    from . import escritorio_uso
                    escritorio_uso.asegurar_hilo(lambda t: _log(cfg, t))
                    escritorio_uso.tick(lambda t: _log(cfg, t))
                except Exception as e:  # noqa: BLE001 - p. ej. OpenRGB tarda: se reintenta en la siguiente vuelta
                    _log(cfg, f"luces del escritorio: {e}")
            if os.name == "nt" and time.monotonic() - ultima_luz >= 60:  # luces LED: el modo guardado tras reiniciar
                ultima_luz = time.monotonic()
                try:
                    from . import luces
                    t = luces.restaurar() if not (musica and luces.leer_estado().get("modo") == "vivo") else None
                    if t:
                        _log(cfg, t)
                except Exception as e:  # noqa: BLE001 - p. ej. OpenRGB tarda: se reintenta al minuto
                    _log(cfg, f"luces: no pude ponerlas ({e})")
            if os.name == "nt":
                try:
                    avisar_ram(juego, lambda t: _log(cfg, t))
                    cuidar_ollama(cfg, lambda t: _log(cfg, t))
                    if not juego:  # las vigías que creó Luna (Ollama); jugando descansan
                        from . import taller
                        taller.tick_vigias(lambda t: _log(cfg, t))
                    sigo_viva(juego, lambda t: _log(cfg, t))
                except Exception as e:  # noqa: BLE001
                    _log(cfg, f"cuidado automático: {type(e).__name__}: {e}")
            if time.monotonic() - ultimo_uso >= 60:  # qué programas usas (para que la IA decida qué desinstalar)
                from . import asistente  # tarjetas de hábitos: se reescribe cada minuto (cambia el día a medianoche)
                asistente.actualizar_widget(cfg)
                from . import uso
                uso.registrar(cfg, (time.monotonic() - ultimo_uso) / 60)
                try:  # test de una semana de uso (2026-12-21): cómo usas la PC, por día, hora y categoría
                    from . import semana_uso
                    semana_uso.tick(cfg, stream, (time.monotonic() - ultimo_uso) / 60, lambda t: _log(cfg, t))
                except Exception as e:  # noqa: BLE001
                    _log(cfg, f"test de una semana: {type(e).__name__}: {e}")
                ultimo_uso = time.monotonic()
        except Exception as e:  # la vigía no se cae por un error raro: lo anota y sigue
            _log(cfg, f"error: {type(e).__name__}: {e}")
        time.sleep(cfg["vigia"]["cada_s"])
