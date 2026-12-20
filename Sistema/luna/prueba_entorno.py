"""Prueba profunda del entorno de Luna (2026-12-19).

SOLO LEE. No cambia la PC, no mueve el mouse y no pide administrador.
Mide con números:
  - VIDEO: captura la pantalla y saca cuadros por segundo, tiempo de cada captura,
    cambio medio entre cuadros y tramos quietos.
  - AUDIO: pico de las bocinas (medidor de Windows) y si hay sonido o silencio.
  - LED: colores de OpenRGB y cuántas veces cambian.
  - EQUIPO: CPU, RAM, GPU, temperaturas, red, discos y procesos de Luna.
  - JUEGO: si hay un juego abierto, si tiene ventana visible y si la vigía entró en modo juego.
  - MÚSICA: si el reloj de la letra está al día cuando suena algo.
  - NORBANNER: barra, escritorio, widgets, archivos luna_* que dibuja, guardia, fondo Lively/mpv.
  - RUTAS: frases que Luna debe reconocer sin el modelo.

  python -m luna.prueba_entorno [--segundos 75]
  Para antes: crea parar.txt en la carpeta de la prueba.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import rutas

CARPETA = rutas.DATOS / "Pruebas" / "Entorno"
NORBANNER = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
PEDIDO = re.compile(
    r"\b(test|testea|testeo|prueba|probar|revisa|mide)\w*\b.*\b(entorno|profundo|profunda)\b"
    r"|\b(testeo|prueba) profundo\b"
    r"|\btodo el entorno\b",
    re.I)
PEDIDO_RESULTADOS = re.compile(
    r"\b(resultados?|como (va|fue|salio)|informe)\b.*\b(entorno|profundo|profunda)\b"
    r"|\b(para|det[eé]n|termina)\w*\b.*\b(test|prueba|testeo)\b.*\b(entorno|profundo|profunda)\b",
    re.I)
FPS_VIDEO = 12
ANCHO, ALTO = 320, 180


def es_pedido(texto):
    t = texto or ""
    if re.search(r"\b(m[uú]sica|letras?|disco|stream|directo|juegos?)\b", t, re.I) and not re.search(
            r"\b(entorno|profundo|profunda)\b", t, re.I):
        return False
    return bool(PEDIDO.search(t))


def percentil(valores, p):
    if not valores:
        return None
    orden = sorted(valores)
    if len(orden) == 1:
        return orden[0]
    k = (len(orden) - 1) * p
    i = int(k)
    f = k - i
    if i + 1 >= len(orden):
        return orden[-1]
    return orden[i] * (1 - f) + orden[i + 1] * f


def fps_de(tiempos):
    if len(tiempos) < 2:
        return 0.0
    dt = tiempos[-1] - tiempos[0]
    return round((len(tiempos) - 1) / dt, 2) if dt > 0 else 0.0


def tramos_quietos(serie, umbral=0.12, min_s=2.5):
    """serie = [(t, diferencia)]. Tramos quietos [(inicio, fin, segundos)]."""
    tramos, inicio = [], None
    for t, d in serie:
        if d < umbral:
            if inicio is None:
                inicio = t
        elif inicio is not None:
            if t - inicio >= min_s:
                tramos.append((inicio, t, round(t - inicio, 2)))
            inicio = None
    if inicio is not None and serie and serie[-1][0] - inicio >= min_s:
        tramos.append((inicio, serie[-1][0], round(serie[-1][0] - inicio, 2)))
    return tramos


def cambios_led(muestras):
    """muestras = [(t, [(r,g,b), ...])]. Cuántas lecturas cambiaron respecto a la anterior."""
    cambios = 0
    antes = None
    for _, colores in muestras:
        clave = tuple(colores)
        if antes is not None and clave != antes:
            cambios += 1
        antes = clave
    return cambios


def resumen_audio(picos):
    if not picos:
        return {"muestras": 0}
    vals = [p for _, p in picos]
    sonido = sum(1 for p in vals if p >= 0.02)
    return {
        "muestras": len(vals),
        "hz": round(fps_de([t for t, _ in picos]), 1),
        "pico_mediana": round(statistics.median(vals), 4),
        "pico_p95": round(percentil(vals, 0.95), 4),
        "pico_max": round(max(vals), 4),
        "fraccion_con_sonido": round(sonido / len(vals), 3),
    }


def procesos_luna():
    """Procesos vivos del entorno. El pythonw del venv lanza un hijo: se cuenta el comando, no el par."""
    import psutil
    hallados = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline"]):
        try:
            cmd = " ".join(p.info.get("cmdline") or [])
        except (psutil.Error, TypeError):
            continue
        nombre = (p.info.get("name") or "").lower()
        if nombre in {"norbanner.exe", "lively.exe", "mpv.exe", "openrgb.exe", "fancontrol.exe",
                      "librehardwaremonitor.exe", "ollama.exe", "robloxplayerbeta.exe", "obs64.exe",
                      "obs.exe"} or "luna" in cmd.lower():
            hallados.append({"pid": p.info["pid"], "ppid": p.info["ppid"], "nombre": p.info.get("name"),
                             "cmd": cmd[:180]})
    return hallados


def _ollama(cfg):
    url = (cfg.get("ollama_url") or "http://localhost:11434").rstrip("/") + "/api/tags"
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            datos = json.loads(r.read().decode("utf-8", "replace"))
        modelos = [m.get("name") for m in datos.get("models") or []]
        return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1), "modelos": modelos}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "ms": round((time.perf_counter() - t0) * 1000, 1), "error": str(e)[:160]}


def _edad(ruta):
    try:
        return round(time.time() - Path(ruta).stat().st_mtime, 1)
    except OSError:
        return None


def _juego(cfg):
    import psutil
    from . import vigia
    visibles = vigia._pids_con_ventana() or set()
    juegos = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        try:
            if vigia.es_juego(cfg, p.info.get("name"), p.info.get("exe"), p.info.get("pid")):
                juegos.append({"pid": p.info["pid"], "nombre": p.info.get("name"),
                               "ventana_visible": p.info["pid"] in visibles})
        except (psutil.Error, TypeError):
            continue
    estado = vigia._estado(cfg)
    return {
        "procesos": juegos,
        "detectado": vigia.detectar_juego(cfg),
        "modo_juego": estado.exists(),
        "estado": str(estado),
    }


def _musica():
    pos = NORBANNER / "luna_posicion_apple.json"
    notas = NORBANNER / "luna_notas.txt"
    voz = NORBANNER / "luna_voz.txt"
    datos = {}
    try:
        datos = json.loads(pos.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    return {
        "suena": bool(datos.get("suena")),
        "pista": datos.get("pista"),
        "edad_reloj_s": _edad(pos),
        "edad_notas_s": _edad(notas),
        "edad_voz_s": _edad(voz),
    }


SHELL = Path(os.environ.get("APPDATA", "")) / "Norbanner" / "shell.json"
ARCHIVO_WIDGET = {
    "luna_sistema": "luna_sistema.json",
    "luna_habitos": "luna_habitos.json",
    "luna_chat": "luna_chat.json",
    "luna_apps": "luna_apps.json",
}
MUSICA_KINDS = {"music", "lyrics", "visualizer"}


def _json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None


def escritorio_de(d):
    """Nombre del tema en pantalla. movido=True si los kinds coinciden pero los widgets se arrastraron."""
    desk = (d or {}).get("desktop") or {}
    widgets = desk.get("widgets") or []
    temas = desk.get("themes") or []
    for t in temas:
        if t.get("widgets") == widgets:
            return t.get("name"), False
    kinds = [w.get("kind") for w in widgets]
    for t in temas:
        if [w.get("kind") for w in t.get("widgets") or []] == kinds:
            return t.get("name"), True
    if any(w.get("kind") == "lyrics" for w in widgets):
        return "Música", True
    return None, False


def widgets_actuales(d=None):
    if d is None:
        d = _json(SHELL) or {}
    return list(((d.get("desktop") or {}).get("widgets")) or [])


def _claude_en(d):
    desk = (d or {}).get("desktop") or {}
    todos = list(desk.get("widgets") or [])
    for t in desk.get("themes") or []:
        todos.extend(t.get("widgets") or [])
    return any((w.get("kind") or "") == "claude" for w in todos)


def comparar_sistema(widget, sens):
    """Diferencias entre luna_sistema.json y una lectura viva. Lista de textos; vacía = cuadra."""
    if not isinstance(widget, dict) or not isinstance(sens, dict):
        return ["luna_sistema.json no se pudo comparar con los sensores."]
    avisos = []
    series = widget.get("series") or {}
    for clave in ("cpu", "gpu", "ram", "vram"):
        if len(series.get(clave) or []) < 10:
            avisos.append(f"La serie {clave} del widget de sistema tiene menos de 10 muestras.")
    ram = series.get("ram") or []
    if ram and sens.get("ram_pct") is not None and abs(ram[-1] - sens["ram_pct"]) > 8:
        avisos.append(f"El widget marca RAM {ram[-1]} % y los sensores {sens['ram_pct']} %.")
    if widget.get("gpu_temp") is not None and sens.get("gpu_temp_c") is not None:
        if abs(float(widget["gpu_temp"]) - float(sens["gpu_temp_c"])) > 8:
            avisos.append(f"El widget marca GPU {widget['gpu_temp']} °C y los sensores {sens['gpu_temp_c']} °C.")
    if widget.get("cpu_temp") is not None and sens.get("cpu_temp_c") is not None:
        if abs(float(widget["cpu_temp"]) - float(sens["cpu_temp_c"])) > 12:
            avisos.append(f"El widget marca CPU {widget['cpu_temp']} °C y los sensores {sens['cpu_temp_c']} °C.")
    nombres = " ".join((x.get("nombre") or "") for x in widget.get("discos") or [])
    for letra in ("C:", "D:", "E:"):
        if letra not in nombres:
            avisos.append(f"El widget de sistema no trae el disco {letra}.")
    if not widget.get("ventiladores"):
        avisos.append("El widget de sistema no trae ventiladores.")
    return avisos


def _log_escritorio():
    ruta = NORBANNER / "norbanner.log"
    try:
        lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"tapado": None, "ultima": None}
    ultima = None
    for linea in reversed(lineas):
        if "desktop: covered" in linea or "desktop: shows again" in linea:
            ultima = linea
            break
    tapado = bool(ultima and "desktop: covered" in ultima)
    return {"tapado": tapado, "ultima": ultima}


def _ventanas_ajenas():
    """Rectángulos de ventanas visibles que no son el escritorio ni Norbanner. Solo lee."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    rects = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cada(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        clase = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, clase, 256)
        if clase.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
            return True
        cloaked = ctypes.c_int()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        if cloaked.value:
            return True
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = k.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        nombre = ""
        if h:
            buf = ctypes.create_unicode_buffer(260)
            n = ctypes.c_uint(260)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                nombre = buf.value.lower()
            k.CloseHandle(h)
        if nombre.endswith("norbanner.exe"):
            return True
        rect = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        if rect.right > rect.left and rect.bottom > rect.top:
            rects.append((rect.left, rect.top, rect.right, rect.bottom))
        return True

    u.EnumWindows(cada, 0)
    return rects


def _solapa(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0, x2 - x1) * max(0, y2 - y1)


def rectangulo_tapado(x, y, ancho, alto, ventanas=None):
    """True si otra ventana cubre más de la mitad del rectángulo."""
    area = max(1, ancho * alto)
    caja = (x, y, x + ancho, y + alto)
    for v in ventanas if ventanas is not None else _ventanas_ajenas():
        if _solapa(caja, v) >= 0.5 * area:
            return True
    return False


def ventana_cubre():
    """True si la ventana al frente tapa casi toda la pantalla. Solo lee."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return False
    clase = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, clase, 256)
    if clase.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
        return False
    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    ancho, alto = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
    return bool(ancho and alto and area >= 0.8 * ancho * alto)


def revisar_norbanner(cfg, sens=None):
    """Lee Norbanner y los archivos que dibuja. No escribe ni reinicia nada."""
    fallos, mejoras, metricas = [], [], {}
    d = _json(SHELL)
    if not d:
        fallos.append("No pude leer shell.json de Norbanner.")
        return {"fallos": fallos, "mejoras": mejoras, "metricas": {"shell": False}}
    bar, desk, gen = d.get("bar") or {}, d.get("desktop") or {}, d.get("general") or {}
    nombre, movido = escritorio_de(d)
    widgets = widgets_actuales(d)
    kinds = [w.get("kind") for w in widgets]
    metricas["shell"] = True
    metricas["barra"] = {
        "lado": bar.get("side"), "centrada": bar.get("centered"), "fija": bar.get("persistent"),
        "al_pasar": bar.get("showOnHover"),
        "entradas": [e.get("id") for e in bar.get("entries") or [] if e.get("enabled")],
    }
    metricas["escritorio"] = {
        "nombre": nombre, "movido": movido, "widgets": kinds,
        "fondo_norbanner": desk.get("wallpaper"), "sampleScreen": desk.get("sampleScreen"),
        "iconos": desk.get("icons"), "activo": desk.get("enabled"),
        "temas": [t.get("name") for t in desk.get("themes") or []],
    }
    metricas["general"] = {
        "replaceTaskbar": gen.get("replaceTaskbar"), "checkUpdates": gen.get("checkUpdates"),
        "autoUpdate": gen.get("autoUpdate"),
    }
    if gen.get("checkUpdates") or gen.get("autoUpdate"):
        fallos.append("Norbanner tiene la actualización automática encendida: puede pisar el parche de Luna.")
    if not gen.get("replaceTaskbar"):
        fallos.append("Norbanner no está reemplazando la barra de Windows.")
    if desk.get("wallpaper") or desk.get("sampleScreen"):
        fallos.append("Norbanner tiene fondo o sampleScreen: pelea con el video de Lively.")
    if desk.get("icons"):
        mejoras.append("Los iconos del escritorio de Norbanner están visibles.")
    if _claude_en(d):
        fallos.append("Hay un widget claude en Norbanner.")
    if nombre is None:
        mejoras.append("El escritorio actual no coincide con ningún tema guardado.")
    elif movido:
        mejoras.append(f"El escritorio {nombre} tiene los widgets movidos respecto al tema guardado.")

    procs = procesos_luna()
    cmds = [p.get("cmd") or "" for p in procs]
    nombres = {(p.get("nombre") or "").lower() for p in procs}
    guardia = any("--guard" in c for c in cmds)
    metricas["guardia"] = guardia
    metricas["lively"] = "lively.exe" in nombres
    metricas["mpv"] = "mpv.exe" in nombres
    if "norbanner.exe" in nombres and not guardia:
        fallos.append("Norbanner está abierto y no tiene su proceso de guardia.")
    if "lively.exe" in nombres and "mpv.exe" not in nombres:
        fallos.append("Lively está abierto y mpv no: el fondo de video no se está reproduciendo.")
    if "luna_sistema" in kinds and "librehardwaremonitor.exe" not in nombres:
        fallos.append("El widget de sistema está en pantalla y LibreHardwareMonitor no está abierto.")
    if "luna_sistema" in kinds and "fancontrol.exe" not in nombres:
        mejoras.append("FanControl no está abierto: los ventiladores del widget pueden quedar vacíos.")

    puente = _json(NORBANNER / "luna.json") or {}
    metricas["luna_json"] = puente
    py = Path(puente.get("python") or "")
    if not py.is_file():
        fallos.append("luna.json de Norbanner no apunta a un Python que exista.")
    sensores_txt = NORBANNER / "luna_sensores.txt"
    try:
        carpeta_lhm = sensores_txt.read_text(encoding="utf-8").strip()
    except OSError:
        carpeta_lhm = ""
    metricas["luna_sensores"] = carpeta_lhm
    if "luna_sistema" in kinds or "luna_habitos" in kinds:
        if not carpeta_lhm or not Path(carpeta_lhm).is_dir():
            fallos.append("luna_sensores.txt no apunta a la carpeta de LibreHardwareMonitor.")

    archivos = {}
    for kind, nombre_arch in ARCHIVO_WIDGET.items():
        if kind not in kinds:
            continue
        ruta = NORBANNER / nombre_arch
        archivos[nombre_arch] = {"edad_s": _edad(ruta), "bytes": ruta.stat().st_size if ruta.is_file() else 0}
    metricas["archivos"] = archivos
    if "luna_sistema" in kinds:
        edad = (archivos.get("luna_sistema.json") or {}).get("edad_s")
        widget = _json(NORBANNER / "luna_sistema.json")
        metricas["sistema_widget"] = {
            "edad_s": edad,
            "cpu": ((widget or {}).get("series") or {}).get("cpu", [None])[-1] if widget else None,
            "ram": ((widget or {}).get("series") or {}).get("ram", [None])[-1] if widget else None,
            "gpu_temp": (widget or {}).get("gpu_temp"),
            "cpu_temp": (widget or {}).get("cpu_temp"),
            "discos": [x.get("nombre") for x in (widget or {}).get("discos") or []],
            "ventiladores": (widget or {}).get("ventiladores"),
        }
        if edad is None:
            fallos.append("Falta luna_sistema.json y el widget de sistema está en pantalla.")
        elif edad > 6:
            fallos.append(f"luna_sistema.json lleva {edad} s sin actualizarse.")
        elif widget and sens:
            for aviso in comparar_sistema(widget, sens):
                (fallos if "no trae" in aviso or "no se pudo" in aviso else mejoras).append(aviso)
    if "luna_habitos" in kinds:
        hab = _json(NORBANNER / "luna_habitos.json") or {}
        from datetime import date
        if hab.get("fecha") != date.today().isoformat():
            fallos.append("luna_habitos.json no es de hoy.")
        if not (NORBANNER / "luna_habitos.txt").is_file():
            fallos.append("Falta luna_habitos.txt, el tablero de hábitos de Norbanner.")
    if "luna_chat" in kinds:
        chat = _json(NORBANNER / "luna_chat.json")
        if not chat or not chat.get("mensajes"):
            fallos.append("El widget de chat está en pantalla y luna_chat.json no tiene mensajes.")
        elif not Path(((chat.get("accion") or {}).get("python") or "")).is_file():
            fallos.append("luna_chat.json no apunta al Python de Luna.")
    if "luna_apps" in kinds:
        apps = _json(NORBANNER / "luna_apps.json") or {}
        if not apps.get("categorias"):
            fallos.append("El widget de apps está en pantalla y luna_apps.json no tiene categorías.")

    musica_en_pantalla = bool(MUSICA_KINDS.intersection(kinds))
    metricas["musica_en_pantalla"] = musica_en_pantalla
    log = _log_escritorio()
    metricas["log"] = log
    metricas["ventana_cubre"] = ventana_cubre()
    if log.get("tapado") or metricas["ventana_cubre"]:
        mejoras.append("Una ventana tapa el escritorio: Norbanner pausa los widgets mientras eso pasa.")
    return {"fallos": fallos, "mejoras": mejoras, "metricas": metricas}


def _rutas_chat():
    from . import monitoreo_juegos, prueba_musica, prueba_stream
    casos = [
        ("test de juegos", lambda: bool(prueba_stream.PEDIDO.search("test de juegos"))),
        ("sigues corriendo el test?", lambda: bool(monitoreo_juegos.PEDIDO_ESTADO.search("sigues corriendo el test?"))),
        ("haz un test del escritorio de musica", lambda: prueba_musica.es_pedido("haz un test del escritorio de musica")),
        ("test profundo del entorno", lambda: es_pedido("haz un test profundo del entorno de luna")),
        ("test de musica no es entorno", lambda: not es_pedido("haz un test del escritorio de musica")),
    ]
    return [{"frase": f, "ok": bool(fn())} for f, fn in casos]


def revisar_base(cfg):
    """Comprobaciones instantáneas. No captura video."""
    from . import red_router, sensores
    fallos, mejoras, metricas = [], [], {}
    procs = procesos_luna()
    metricas["procesos"] = procs
    nombres = {(p.get("nombre") or "").lower() for p in procs}
    cmds = " ".join(p.get("cmd") or "" for p in procs).lower()
    for falta, ok in (
        ("vigía", "luna vigia" in cmds or "-m luna vigia" in cmds),
        ("luces", "luna.luces" in cmds),
        ("sensor de red", "luna.red_router" in cmds),
        ("Norbanner", "norbanner.exe" in nombres),
        ("Ollama", "ollama.exe" in nombres),
        ("OpenRGB", "openrgb.exe" in nombres),
        ("Lively", "lively.exe" in nombres),
    ):
        if not ok:
            fallos.append(f"No está corriendo {falta}.")

    ollama = _ollama(cfg)
    metricas["ollama"] = ollama
    if not ollama["ok"]:
        fallos.append(f"Ollama no responde ({ollama.get('error')}).")
    elif ollama["ms"] > 500:
        mejoras.append(f"Ollama tardó {ollama['ms']} ms en listar modelos.")

    try:
        sens = sensores.leer(cfg.get("sensores"))
    except Exception as e:  # noqa: BLE001
        sens = {"error": str(e)}
        fallos.append(f"No pude leer sensores: {e}")
    metricas["sensores"] = sens
    if (sens.get("ram_pct") or 0) >= 90:
        fallos.append(f"RAM al {sens['ram_pct']} %.")
    elif (sens.get("ram_pct") or 0) >= 80:
        mejoras.append(f"RAM al {sens['ram_pct']} %.")
    if (sens.get("gpu_temp_c") or 0) >= 80:
        fallos.append(f"GPU a {sens['gpu_temp_c']} °C.")
    if (sens.get("cpu_temp_c") or 0) >= 85:
        fallos.append(f"CPU a {sens['cpu_temp_c']} °C.")

    red = red_router.ultima(cfg)
    metricas["red"] = red
    wan = (red or {}).get("wan") or {}
    if wan.get("ms") is None:
        fallos.append("El sensor de red no tiene una muestra reciente de internet.")
    else:
        if wan["ms"] > 80 or (wan.get("jitter_ms") or 0) > 20 or (wan.get("perdida_pct") or 0) > 0:
            mejoras.append(
                f"Red: {wan['ms']} ms, variación {wan.get('jitter_ms')} ms, pérdida {wan.get('perdida_pct')} %.")

    try:
        anomalias = json.loads((sensores.carpeta(cfg) / "centinela.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        anomalias = {}
    actuales = anomalias.get("actuales") or []
    metricas["centinela"] = [{"clave": a.get("clave"), "texto": a.get("texto"), "grave": a.get("grave")}
                             for a in actuales]
    for a in actuales:
        (fallos if a.get("grave") else mejoras).append(a.get("texto") or a.get("clave"))

    juego = _juego(cfg)
    metricas["juego"] = juego
    if juego["procesos"] and not juego["detectado"]:
        sin_ventana = [j["nombre"] for j in juego["procesos"] if not j["ventana_visible"]]
        fallos.append(
            "Hay un juego abierto que la vigía no detecta"
            + (f" porque no tiene ventana visible: {', '.join(sin_ventana)}." if sin_ventana else "."))
    if juego["detectado"] and not juego["modo_juego"]:
        fallos.append(f"La vigía ve {juego['detectado']} y el modo juego no está activo.")

    musica = _musica()
    metricas["musica"] = musica
    if musica["suena"] and (musica["edad_reloj_s"] or 0) > 2:
        fallos.append(f"Suena música y el reloj de la letra lleva {musica['edad_reloj_s']} s sin actualizarse.")
    if musica["suena"] and (musica["edad_notas_s"] or 99) > 2:
        fallos.append(f"Suena música y las notas de ondas/LED llevan {musica['edad_notas_s']} s quietas.")

    rutas_ok = _rutas_chat()
    metricas["rutas"] = rutas_ok
    for r in rutas_ok:
        if not r["ok"]:
            fallos.append(f"Luna no reconoce la frase «{r['frase']}».")

    ayuda = (rutas.SISTEMA / "luna" / "__main__.py").read_text(encoding="utf-8", errors="replace")[:2500]
    if "test profundo" not in ayuda and "test de juegos" not in ayuda:
        mejoras.append("La ayuda de Luna no menciona los tests de juegos, música ni el test profundo.")

    libre = {}
    for letra in "CDE":
        try:
            import shutil
            u = shutil.disk_usage(f"{letra}:\\")
            libre[letra] = round(u.free / 2**30, 1)
            if u.free / u.total < 0.08:
                fallos.append(f"El disco {letra}: tiene solo {libre[letra]} GB libres.")
        except OSError:
            pass
    metricas["disco_libre_gb"] = libre
    nb = revisar_norbanner(cfg, sens if isinstance(sens, dict) else None)
    fallos.extend(nb["fallos"])
    mejoras.extend(nb["mejoras"])
    metricas["norbanner"] = nb["metricas"]
    return {"fallos": fallos, "mejoras": mejoras, "metricas": metricas}


class Captura:
    def __init__(self, carpeta):
        self.carpeta = carpeta
        self.parar = threading.Event()
        self.video_t = []
        self.captura_ms = []
        self.dif = []
        self.audio = []
        self.leds = []
        self.cpu = []
        self.anillos = []
        self._ultimo_anillo = 0.0
        self.error_video = None
        self.error_audio = None
        self.widgets = widgets_actuales()
        self.region_dif = {w.get("kind") or f"w{i}": [] for i, w in enumerate(self.widgets)}
        self.sistema_mtime = []
        self.tapado = []
        self.widget_tapado = {w.get("kind") or f"w{i}": 0 for i, w in enumerate(self.widgets)}
        self.widget_visto = {w.get("kind") or f"w{i}": 0 for i, w in enumerate(self.widgets)}

    def _video(self):
        import numpy as np
        from PIL import Image, ImageGrab
        antes = None
        antes_reg = {}
        intervalo = 1 / FPS_VIDEO
        while not self.parar.is_set():
            t0 = time.perf_counter()
            try:
                img = ImageGrab.grab()
                gris_img = img.convert("L")
                gris = np.asarray(gris_img.resize((ANCHO, ALTO), Image.BILINEAR), dtype=np.int16)
            except OSError as e:
                self.error_video = str(e)
                time.sleep(0.2)
                continue
            ahora = time.time()
            self.video_t.append(ahora)
            self.captura_ms.append((time.perf_counter() - t0) * 1000)
            if antes is not None:
                self.dif.append((ahora, float(np.abs(gris - antes).mean())))
            antes = gris
            ancho, alto = gris_img.size
            self.tapado.append(ventana_cubre())
            ajenas = _ventanas_ajenas()
            for i, w in enumerate(self.widgets):
                clave = w.get("kind") or f"w{i}"
                x = max(0, int(float(w.get("x") or 0) * ancho))
                y = max(0, int(float(w.get("y") or 0) * alto))
                ww = max(8, int(float(w.get("width") or 0)))
                hh = max(8, int(float(w.get("height") or 0)))
                if rectangulo_tapado(x, y, ww, hh, ajenas):
                    self.widget_tapado[clave] = self.widget_tapado.get(clave, 0) + 1
                    continue
                self.widget_visto[clave] = self.widget_visto.get(clave, 0) + 1
                recorte = np.asarray(gris_img.crop((x, y, min(ancho, x + ww), min(alto, y + hh)))
                                     .resize((48, 32), Image.BILINEAR), dtype=np.int16)
                previo = antes_reg.get(clave)
                if previo is not None and previo.shape == recorte.shape:
                    self.region_dif.setdefault(clave, []).append(float(np.abs(recorte - previo).mean()))
                antes_reg[clave] = recorte
            # Un cuadro por segundo durante toda la prueba: el video cubre el tramo completo, no solo el inicio.
            if ahora - self._ultimo_anillo >= 1.0:
                self.anillos.append(np.asarray(img.resize((480, 270), Image.BILINEAR)))
                self._ultimo_anillo = ahora
            resto = intervalo - (time.perf_counter() - t0)
            if resto > 0:
                time.sleep(resto)

    def _audio(self):
        from . import luces
        try:
            pico = luces.medidor_audio()
        except Exception as e:  # noqa: BLE001
            self.error_audio = str(e)
            return
        while not self.parar.is_set():
            t = time.time()
            try:
                self.audio.append((t, float(pico())))
            except Exception as e:  # noqa: BLE001
                self.error_audio = str(e)
                return
            time.sleep(0.02)

    def _lento(self):
        import psutil
        from . import prueba_musica
        nombres = {"norbanner.exe", "lively.exe", "mpv.exe", "robloxplayerbeta.exe"}
        while not self.parar.is_set():
            leds = prueba_musica.leer_leds()
            if leds is not None:
                self.leds.append((time.time(), leds))
            uso = {}
            for p in psutil.process_iter(["name"]):
                n = (p.info.get("name") or "").lower()
                if n in nombres or n in {"pythonw.exe", "python.exe"}:
                    try:
                        uso[n] = round(uso.get(n, 0) + p.cpu_percent(None), 1)
                    except psutil.Error:
                        pass
            self.cpu.append((time.time(), uso))
            try:
                self.sistema_mtime.append((time.time(), (NORBANNER / "luna_sistema.json").stat().st_mtime))
            except OSError:
                self.sistema_mtime.append((time.time(), None))
            time.sleep(0.5)

    def correr(self, segundos):
        hilos = [threading.Thread(target=f, daemon=True) for f in (self._video, self._audio, self._lento)]
        for h in hilos:
            h.start()
        fin = time.time() + segundos
        parar = self.carpeta / "parar.txt"
        while time.time() < fin and not parar.exists():
            time.sleep(0.2)
        self.parar.set()
        for h in hilos:
            h.join(timeout=3)


def _guardar_video(carpeta, cuadros):
    if len(cuadros) < 4:
        return None
    try:
        import imageio_ffmpeg
        ruta = carpeta / "captura.mp4"
        w = imageio_ffmpeg.write_frames(str(ruta), (480, 270), fps=1, quality=7, macro_block_size=1)
        w.send(None)
        for c in cuadros:
            w.send(c.tobytes())
        w.close()
        return ruta.name
    except Exception:
        return None


def evaluar_vivo(cap, base):
    fallos, mejoras = list(base["fallos"]), list(base["mejoras"])
    m = dict(base["metricas"])
    video = {
        "cuadros": len(cap.video_t),
        "fps": fps_de(cap.video_t),
        "captura_ms_mediana": round(statistics.median(cap.captura_ms), 1) if cap.captura_ms else None,
        "captura_ms_p95": round(percentil(cap.captura_ms, 0.95), 1) if cap.captura_ms else None,
        "cambio_mediana": round(statistics.median(d for _, d in cap.dif), 2) if cap.dif else None,
        "quietos": tramos_quietos(cap.dif),
    }
    m["video"] = video
    if cap.error_video:
        fallos.append(f"No pude capturar la pantalla: {cap.error_video}")
    elif video["fps"] < 8:
        fallos.append(f"La captura de pantalla solo llegó a {video['fps']} cuadros/s.")
    elif video["fps"] < 10:
        mejoras.append(f"La captura de pantalla fue a {video['fps']} cuadros/s.")
    if video["captura_ms_p95"] and video["captura_ms_p95"] > 80:
        mejoras.append(f"Capturar un cuadro tardó hasta {video['captura_ms_p95']} ms (p95).")

    audio = resumen_audio(cap.audio)
    m["audio"] = audio
    if cap.error_audio:
        fallos.append(f"No pude leer el audio de las bocinas: {cap.error_audio}")
    elif audio.get("muestras", 0) < 20:
        fallos.append("Casi no hubo muestras de audio.")
    elif audio.get("hz", 0) < 30:
        mejoras.append(f"El medidor de audio muestreó a {audio['hz']} Hz.")

    leds = {
        "lecturas": len(cap.leds),
        "luces": len(cap.leds[-1][1]) if cap.leds else 0,
        "cambios": cambios_led(cap.leds),
    }
    m["leds"] = leds
    if not cap.leds:
        fallos.append("OpenRGB no entregó colores de los LED.")
    elif leds["luces"] < 100:
        mejoras.append(f"OpenRGB leyó {leds['luces']} LED; en esta PC se esperaban 132.")

    juego = m.get("juego") or {}
    musica = m.get("musica") or {}
    if juego.get("procesos") and not juego.get("detectado"):
        aviso = "Hay un juego abierto que la vigía no detecta"
        if not any(aviso in f for f in fallos):
            sin_ventana = [j["nombre"] for j in juego["procesos"] if not j.get("ventana_visible")]
            fallos.append(aviso + (f" porque no tiene ventana visible: {', '.join(sin_ventana)}." if sin_ventana else "."))
    if musica.get("suena") and (musica.get("edad_reloj_s") or 0) > 2:
        aviso = "Suena música y el reloj de la letra"
        if not any(aviso in f for f in fallos):
            fallos.append(f"{aviso} lleva {musica['edad_reloj_s']} s sin actualizarse.")
    hay_movimiento = bool(juego.get("procesos") or musica.get("suena") or (audio.get("fraccion_con_sonido") or 0) > 0.15)
    quietos_largos = [q for q in video["quietos"] if q[2] >= 4.0]
    pantalla_debe_moverse = bool(juego.get("detectado") or musica.get("suena"))
    if pantalla_debe_moverse and quietos_largos:
        peor = max(quietos_largos, key=lambda q: q[2])
        fallos.append(f"La pantalla se quedó quieta {peor[2]} s con el juego o la música a la vista.")
    elif quietos_largos and (video.get("cambio_mediana") or 0) < 0.12:
        mejoras.append("La pantalla casi no cambió: el fondo de video puede estar en pausa.")
    if (audio.get("fraccion_con_sonido") or 0) > 0.2 and cap.leds and leds["cambios"] == 0:
        fallos.append("Había sonido y los LED no cambiaron de color.")
    if juego.get("procesos") and not juego.get("modo_juego"):
        # ya anotado en la base si no hay ventana; si hay ventana y aun así no hay modo, se refuerza
        if juego.get("detectado") and f"modo juego no está activo" not in " ".join(fallos):
            fallos.append("El juego está visible y la vigía no activó el modo juego.")

    if cap.cpu:
        norb = [u.get("norbanner.exe", 0) for _, u in cap.cpu]
        lively = [u.get("lively.exe", 0) + u.get("mpv.exe", 0) for _, u in cap.cpu]
        m["cpu_norbanner_mediana"] = round(statistics.median(norb), 1)
        m["cpu_lively_mediana"] = round(statistics.median(lively), 1)
        if m["cpu_norbanner_mediana"] > 250:
            mejoras.append(f"Norbanner usó {m['cpu_norbanner_mediana']} % de CPU (mediana, suma de sus procesos).")
        if m["cpu_lively_mediana"] > 80:
            mejoras.append(f"Lively y mpv usaron {m['cpu_lively_mediana']} % de CPU (mediana).")

    nb = m.get("norbanner") or {}
    kinds = ((nb.get("escritorio") or {}).get("widgets")) or []
    regiones, regiones_max = {}, {}
    for kind, serie in (cap.region_dif or {}).items():
        regiones[kind] = round(statistics.median(serie), 2) if serie else None
        regiones_max[kind] = round(max(serie), 2) if serie else None
    m["regiones_norbanner"] = regiones
    m["regiones_norbanner_max"] = regiones_max
    tapados = sum(1 for t in cap.tapado if t)
    m["fraccion_tapado"] = round(tapados / len(cap.tapado), 3) if cap.tapado else None
    escritorio_visto = (m.get("fraccion_tapado") or 0) < 0.5

    mtimes = [mt for _, mt in cap.sistema_mtime if mt]
    cambios_sis = 0
    huecos = []
    antes_mt = None
    antes_t = None
    for t, mt in cap.sistema_mtime:
        if mt is None:
            continue
        if antes_mt is not None and mt != antes_mt:
            cambios_sis += 1
            huecos.append(t - antes_t)
        if antes_mt is None or mt != antes_mt:
            antes_t = t
        antes_mt = mt
    m["sistema_vivo"] = {
        "muestras": len(cap.sistema_mtime),
        "actualizaciones": cambios_sis,
        "hueco_max_s": round(max(huecos), 2) if huecos else None,
    }
    if "luna_sistema" in kinds:
        if cambios_sis < 8:
            fallos.append(f"El widget de sistema solo se actualizó {cambios_sis} veces durante la prueba.")
        elif m["sistema_vivo"]["hueco_max_s"] and m["sistema_vivo"]["hueco_max_s"] > 8:
            fallos.append(f"luna_sistema.json se quedó {m['sistema_vivo']['hueco_max_s']} s sin cambiar.")
        cambio_sis = regiones.get("luna_sistema")
        if escritorio_visto and cambio_sis is not None and cambio_sis < 0.05 and (video.get("cambio_mediana") or 0) >= 0.12:
            mejoras.append("El widget de sistema casi no cambió en pantalla aunque el fondo sí se movía.")

    # El reloj de Luna muestra hora y minuto, sin segundos: la mediana casi no se mueve. Cuenta el cambio máximo
    # y solo si otra ventana no lo tapó (si no, el recorte es de esa ventana, no del reloj).
    visto = cap.widget_visto.get("luna_reloj", 0)
    tapado_reloj = cap.widget_tapado.get("luna_reloj", 0)
    m["reloj_tapado"] = tapado_reloj > visto
    if "luna_reloj" in kinds and not m["reloj_tapado"] and len(cap.video_t) >= 2:
        duro = cap.video_t[-1] - cap.video_t[0]
        cambio_reloj = regiones_max.get("luna_reloj")
        if duro >= 70 and cambio_reloj is not None and cambio_reloj < 0.05:
            mejoras.append("El reloj de Luna no cambió de minuto en pantalla durante la prueba.")

    lively_vivo = bool(nb.get("lively") and nb.get("mpv"))
    if lively_vivo and escritorio_visto and (video.get("cambio_mediana") or 0) < 0.12:
        fallos.append("Lively y mpv están abiertos y el fondo casi no se movió en pantalla.")
    if musica.get("suena") and nb.get("musica_en_pantalla"):
        if (musica.get("edad_reloj_s") or 0) > 2:
            aviso = "Suena música y el reloj de la letra"
            if not any(aviso in f for f in fallos):
                fallos.append(f"{aviso} lleva {musica['edad_reloj_s']} s sin actualizarse.")
    return fallos, mejoras, m


def texto_informe(inicio, fin, fallos, mejoras, metricas, carpeta, video_nombre):
    v, a, l = metricas.get("video") or {}, metricas.get("audio") or {}, metricas.get("leds") or {}
    s, red = metricas.get("sensores") or {}, ((metricas.get("red") or {}).get("wan") or {})
    j, mu = metricas.get("juego") or {}, metricas.get("musica") or {}
    nb = metricas.get("norbanner") or {}
    barra, esc = nb.get("barra") or {}, nb.get("escritorio") or {}
    sisw = nb.get("sistema_widget") or {}
    vivo = metricas.get("sistema_vivo") or {}
    regiones = metricas.get("regiones_norbanner") or {}
    lineas = [
        f"Prueba profunda del entorno de Luna {inicio}–{fin}.",
        "Solo lectura: video, audio, LED, sensores, juego, música, Norbanner (barra, widgets, archivos) y rutas del chat.",
        "",
        "Métricas:",
        f"  Video: {v.get('cuadros', 0)} cuadros, {v.get('fps')} cuadros/s, "
        f"captura mediana {v.get('captura_ms_mediana')} ms, p95 {v.get('captura_ms_p95')} ms, "
        f"cambio mediano {v.get('cambio_mediana')}.",
        f"  Audio: {a.get('muestras', 0)} muestras a {a.get('hz')} Hz, pico mediana {a.get('pico_mediana')}, "
        f"p95 {a.get('pico_p95')}, máximo {a.get('pico_max')}, con sonido {a.get('fraccion_con_sonido')}.",
        f"  LED: {l.get('luces', 0)} luces, {l.get('lecturas', 0)} lecturas, {l.get('cambios', 0)} cambios de color.",
        f"  Equipo: CPU {s.get('cpu_pct')} %, RAM {s.get('ram_pct')} %, GPU {s.get('gpu_temp_c')} °C "
        f"uso {s.get('gpu_uso_pct')} %, CPU temp {s.get('cpu_temp_c')}.",
        f"  Red: {red.get('ms')} ms, variación {red.get('jitter_ms')} ms, pérdida {red.get('perdida_pct')} %.",
        f"  Juego: detectado={j.get('detectado')}, modo juego={j.get('modo_juego')}, procesos={j.get('procesos')}.",
        f"  Música: suena={mu.get('suena')}, reloj hace {mu.get('edad_reloj_s')} s, notas hace {mu.get('edad_notas_s')} s.",
        f"  Norbanner: escritorio {esc.get('nombre') or 'sin tema'}"
        f"{' (widgets movidos)' if esc.get('movido') else ''}, widgets {esc.get('widgets')}, "
        f"barra {barra.get('lado')} centrada={barra.get('centrada')} fija={barra.get('fija')}, "
        f"guardia={nb.get('guardia')}, Lively={nb.get('lively')} mpv={nb.get('mpv')}.",
        f"  Widget sistema: edad {sisw.get('edad_s')} s, CPU {sisw.get('cpu')} %, RAM {sisw.get('ram')} %, "
        f"GPU {sisw.get('gpu_temp')} °C, CPU temp {sisw.get('cpu_temp')}, "
        f"actualizaciones {vivo.get('actualizaciones')}, hueco máx {vivo.get('hueco_max_s')} s.",
        f"  Regiones: {regiones}. Máximo: {metricas.get('regiones_norbanner_max')}. Tapado {metricas.get('fraccion_tapado')}."
        f"{' Reloj tapado por otra ventana.' if metricas.get('reloj_tapado') else ''} "
        f"CPU Norbanner {metricas.get('cpu_norbanner_mediana')} %, Lively+mpv {metricas.get('cpu_lively_mediana')} %.",
        f"  Ollama: {'responde en ' + str((metricas.get('ollama') or {}).get('ms')) + ' ms' if (metricas.get('ollama') or {}).get('ok') else 'no responde'}.",
        "",
        "Fallos:" if fallos else "Fallos: ninguno en esta corrida.",
    ]
    lineas += [f"  - {f}" for f in fallos]
    lineas.append("")
    lineas.append("Mejoras:" if mejoras else "Mejoras: ninguna nueva en esta corrida.")
    lineas += [f"  - {f}" for f in mejoras]
    if video_nombre:
        lineas.append(f"Video: {carpeta / video_nombre}")
    lineas.append(f"Carpeta: {carpeta}")
    return "\n".join(lineas)


def correr(cfg, segundos=75):
    inicio = datetime.now()
    carpeta = CARPETA / inicio.strftime("%Y-%m-%d_%H%M")
    carpeta.mkdir(parents=True, exist_ok=True)
    base = revisar_base(cfg)
    cap = Captura(carpeta)
    cap.correr(max(8, int(segundos)))
    # segunda lectura de juego/música al terminar: el estado pudo cambiar
    base["metricas"]["juego"] = _juego(cfg)
    base["metricas"]["musica"] = _musica()
    try:
        from . import sensores
        sens_fin = sensores.leer(cfg.get("sensores"))
    except Exception:  # noqa: BLE001
        sens_fin = base["metricas"].get("sensores")
    nb_fin = revisar_norbanner(cfg, sens_fin if isinstance(sens_fin, dict) else None)
    base["metricas"]["norbanner"] = nb_fin["metricas"]
    for aviso in nb_fin["fallos"]:
        if aviso not in base["fallos"]:
            base["fallos"].append(aviso)
    for aviso in nb_fin["mejoras"]:
        if aviso not in base["mejoras"]:
            base["mejoras"].append(aviso)
    fallos, mejoras, metricas = evaluar_vivo(cap, base)
    video_nombre = _guardar_video(carpeta, cap.anillos)
    fin = datetime.now()
    texto = texto_informe(inicio.strftime("%H:%M:%S"), fin.strftime("%H:%M:%S"),
                          fallos, mejoras, metricas, carpeta, video_nombre)
    informe = {"inicio": inicio.isoformat(timespec="seconds"), "fin": fin.isoformat(timespec="seconds"),
               "fallos": fallos, "mejoras": mejoras, "metricas": metricas, "texto": texto}
    (carpeta / "informe.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (carpeta / "informe.txt").write_text(texto, encoding="utf-8")
    return texto


def ultima_carpeta():
    carpetas = sorted(p for p in CARPETA.glob("*") if p.is_dir()) if CARPETA.is_dir() else []
    return carpetas[-1] if carpetas else None


def corriendo():
    try:
        import psutil
        return any("luna.prueba_entorno" in " ".join(p.info.get("cmdline") or [])
                   for p in psutil.process_iter(["cmdline"]))
    except Exception:  # noqa: BLE001
        return False


def atajo(peticion, cfg=None):
    if PEDIDO_RESULTADOS.search(peticion or ""):
        carpeta = ultima_carpeta()
        if re.search(r"\b(para|det[eé]n|termina)", peticion or "", re.I) and carpeta:
            (carpeta / "parar.txt").write_text("", encoding="utf-8")
            for _ in range(40):
                time.sleep(0.25)
                if not corriendo():
                    break
        try:
            return (carpeta / "informe.txt").read_text(encoding="utf-8") + (
                "\n(La prueba sigue corriendo.)" if corriendo() else "")
        except (OSError, TypeError):
            return "Todavía no hay resultados del test profundo."
    if not es_pedido(peticion):
        return None
    if corriendo():
        return "El test profundo ya está corriendo. Pide «resultados del test profundo» cuando quieras."
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), "-m", "luna.prueba_entorno",
                      "--segundos", "75"], cwd=rutas.SISTEMA,
                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    return ("Empecé el test profundo del entorno (solo lee, unos 75 s): video de la pantalla, audio de las bocinas, "
            "LED, sensores, Norbanner (barra, widgets y archivos), fondo Lively, juego, música y las frases del chat. "
            "Pide «resultados del test profundo» o «para el test profundo».")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--segundos", type=int, default=75)
    args = p.parse_args()
    from . import nucleo
    print(correr(nucleo.cargar_config(), args.segundos), flush=True)


if __name__ == "__main__":
    main()
