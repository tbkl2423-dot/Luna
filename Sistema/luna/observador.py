"""Observador de la partida: qué pasa en la PC mientras se juega (2026-12-09).

Usuario, a mitad de la partida de prueba: "estoy abriendo programas, presionando teclas, etc.; lleva registro de
todo y capturas de lo que pasa". Corre al lado de partida.registrar (no lo interrumpe) y para con el mismo
archivo DETENER (`luna termina partida`).

Guarda en E:\\Luna\\Datos\\Sensores\\partidas\\<sesión>-actividad.csv (cada segundo: teclas, clics, ventana al frente) y
<sesión>-eventos.jsonl (programas que se abren/cierran, cambios de ventana, capturas) + carpeta <sesión>-capturas.
PRIVACIDAD: de teclado y mouse solo CUENTA pulsaciones por segundo; nunca guarda QUÉ tecla (ni contraseñas ni texto).
Capturas: cada `cada_s` segundos y al cambiar de ventana o abrirse un programa (mín. 3 s entre una y otra), JPEG
1280 px de ancho. Cada captura cuesta unos ms de CPU: va anotado en el resumen por si se nota en los FPS.
"""
import csv
import ctypes
import ctypes.wintypes
import json
import time
from datetime import datetime
from pathlib import Path

import psutil

from . import nucleo, partida

u32 = ctypes.windll.user32
TECLAS = [v for v in range(8, 256) if v not in (0x10, 0x11, 0x12)]  # sin Shift/Ctrl/Alt genéricos (doble conteo)
CLICS = [1, 2, 4, 5, 6]


def ventana_al_frente():
    hwnd = u32.GetForegroundWindow()
    n = u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, buf, n + 1)
    pid = ctypes.wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        proc = psutil.Process(pid.value).name()
    except psutil.Error:
        proc = "?"
    return proc, buf.value


def sesion_actual(cfg, etiqueta=None, desde=0):
    """El registro de partida más reciente que sigue abierto (su .json de resumen aún no existe)."""
    c = partida.carpeta(cfg)
    patron = f"*-{etiqueta}.csv" if etiqueta else "*-*_ia.csv"
    for f in sorted(c.glob(patron), reverse=True):
        if f.stat().st_mtime >= desde and not f.with_suffix(".json").exists():
            return f.stem
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-suelto"


def observar(cfg=None, cada_s=15, avisar=print, *, etiqueta=None):
    from PIL import ImageGrab
    cfg = cfg or nucleo.cargar_config()
    c = partida.carpeta(cfg)
    desde = time.time()
    fin = time.monotonic() + 25 * 60  # se puede pedir antes que el registro arranque: espera su archivo
    patron = f"*-{etiqueta}.csv" if etiqueta else "*_ia.csv"
    while time.monotonic() < fin and not any(
        f.stat().st_mtime >= desde - 5 and not f.with_suffix(".json").exists() for f in c.glob(patron)
    ):
        if (c / "DETENER").exists():
            return
        time.sleep(3)
    sesion = sesion_actual(cfg, etiqueta, desde - 5)
    if etiqueta and sesion.endswith("-suelto"):
        return
    capturas = c / f"{sesion}-capturas"
    capturas.mkdir(exist_ok=True)
    eventos = open(c / f"{sesion}-eventos.jsonl", "a", encoding="utf-8")
    act = open(c / f"{sesion}-actividad.csv", "a", newline="", encoding="utf-8")
    w = csv.writer(act)
    if act.tell() == 0:
        w.writerow(["hora", "teclas", "clics", "proceso_al_frente", "ventana_al_frente"])

    def evento(tipo, **datos):
        eventos.write(json.dumps({"hora": datetime.now().isoformat(timespec="seconds"), "tipo": tipo, **datos},
                                 ensure_ascii=False) + "\n")
        eventos.flush()

    ultima_cap = [0.0]
    n_caps = [0]

    def capturar(motivo):
        if time.monotonic() - ultima_cap[0] < 3:
            return
        ultima_cap[0] = time.monotonic()
        t0 = time.perf_counter()
        try:
            img = ImageGrab.grab()
            img = img.resize((1280, round(img.height * 1280 / img.width)))
            nombre = f"{datetime.now():%H%M%S}-{motivo}.jpg"
            img.convert("RGB").save(capturas / nombre, quality=70)
            n_caps[0] += 1
            evento("captura", archivo=nombre, motivo=motivo, ms=round(1000 * (time.perf_counter() - t0)))
        except Exception as e:  # noqa: BLE001 - p. ej. escritorio seguro (UAC): se anota y sigue
            evento("captura_fallo", motivo=motivo, error=f"{type(e).__name__}: {e}")

    psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)  # que el observador nunca le quite CPU al juego
    avisar(f"Observando (sesión {sesion}): programas, ventana al frente, teclas/clics por segundo y capturas.")
    evento("inicio", sesion=sesion)
    vivos = {p.pid: p.info["name"] for p in psutil.process_iter(["name"])}
    abajo = {v: False for v in TECLAS + CLICS}
    frente = ventana_al_frente()
    evento("ventana", proceso=frente[0], titulo=frente[1])
    capturar("inicio")
    ultima_periodica, total_teclas, total_clics = time.monotonic(), 0, 0
    try:
        while not (c / "DETENER").exists():
            teclas = clics = 0
            fin = time.monotonic() + 1.0
            while time.monotonic() < fin:  # ~25 lecturas por segundo: cuenta pulsaciones nuevas, no cuáles
                for v in abajo:
                    d = bool(u32.GetAsyncKeyState(v) & 0x8000)
                    if d and not abajo[v]:
                        if v in CLICS:
                            clics += 1
                        else:
                            teclas += 1
                    abajo[v] = d
                time.sleep(0.04)
            total_teclas += teclas
            total_clics += clics
            ahora = ventana_al_frente()
            w.writerow([datetime.now().isoformat(timespec="seconds"), teclas, clics, ahora[0], ahora[1]])
            act.flush()
            if ahora != frente:
                evento("ventana", proceso=ahora[0], titulo=ahora[1], antes=frente[0])
                if ahora[0] != frente[0]:
                    capturar("ventana-" + Path(ahora[0]).stem[:30])
                frente = ahora
            actuales = {p.pid: p.info["name"] for p in psutil.process_iter(["name"])}
            for pid in actuales.keys() - vivos.keys():
                try:
                    exe = psutil.Process(pid).exe()
                except psutil.Error:
                    exe = ""
                evento("programa_abierto", nombre=actuales[pid], pid=pid, exe=exe)
            nuevos_visibles = [actuales[p] for p in actuales.keys() - vivos.keys()
                               if not actuales[p].lower().startswith(("conhost", "svchost", "backgroundtask",
                                                                       "runtimebroker", "dllhost", "nvidia-smi",
                                                                       "powershell", "python", "wmiprvse"))]
            for pid in vivos.keys() - actuales.keys():
                evento("programa_cerrado", nombre=vivos[pid], pid=pid)
            vivos = actuales
            if nuevos_visibles:
                capturar("abrio-" + Path(nuevos_visibles[0]).stem[:30])
            if time.monotonic() - ultima_periodica >= cada_s:
                ultima_periodica = time.monotonic()
                capturar("cada-15s")
    finally:
        evento("fin", capturas=n_caps[0], teclas=total_teclas, clics=total_clics)
        eventos.close()
        act.close()
    return (f"Observación terminada: {n_caps[0]} capturas, {total_teclas} teclas y {total_clics} clics contados. "
            f"Archivos en {c} (sesión {sesion}).")
