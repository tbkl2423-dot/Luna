"""Procesos: la IA decide, la vigía aplica (sin IA, para no ocupar la VRAM mientras juegas).

- `luna procesos` (también lo ofrece `luna optimizar`): la IA revisa lo que corre AHORA y elige qué procesos de fondo
  pueden bajar de prioridad mientras juegas o haces stream. Se guarda en config vigia.bajar_prioridad si confirmas.
- La vigía, con un juego u OBS abierto, sube el juego y OBS y baja esos procesos; al cerrar, todo vuelve a su
  prioridad anterior. NUNCA se cierra ni se suspende un proceso (podrías perder trabajo).
Red de seguridad en CÓDIGO: nada de C:\\Windows, nada de vigia.procesos_protegidos (audio, Discord, OBS, drivers,
Ollama, MiSistema), nada que no se pueda leer (procesos del sistema o de otros usuarios).
"""
import os
from typing import Literal

import psutil
from pydantic import BaseModel

from . import nucleo
from .herramientas.sistema import bitacora
from .consola import entrada  # input() que no truena sin terminal

if os.name == "nt":
    PRIORIDAD = {"alta": psutil.HIGH_PRIORITY_CLASS, "sobre_normal": psutil.ABOVE_NORMAL_PRIORITY_CLASS,
                 "normal": psutil.NORMAL_PRIORITY_CLASS, "baja": psutil.BELOW_NORMAL_PRIORITY_CLASS}
else:  # Kali: valores nice
    PRIORIDAD = {"alta": -5, "sobre_normal": -2, "normal": 0, "baja": 10}
WINDIR = os.environ.get("WINDIR", r"C:\Windows").lower() + "\\"


SISTEMA = ("memcompression", "registry", "system", "idle", "secure system")
DEPENDENCIAS = frozenset({
    "rainmeter.exe", "windhawk.exe", "translucenttb.exe", "widgets.exe", "widgetservice.exe",
    "msedgewebview2.exe", "obs-browser-page.exe", "librehardwaremonitor.exe", "powermodewatcher.exe",
    "gamingservices.exe", "gamingservicesnet.exe", "xboxpcappft.exe", "xboxservice.exe",
    "codex.exe", "codex-code-mode-host.exe", "codex-windows-sandbox-service.exe",
    "node.exe", "node_repl.exe", "tabtip.exe",
})
# 2026-12-20 (prueba en otra PC): la IA proponía bajar llama-server.exe (el Ollama de Luna) y claude.exe.
PROPIOS = frozenset({"llama-server.exe", "ollama_llama_server.exe", "ollama.exe", "ollama app.exe", "claude.exe"})


def _de_luna(exe):
    from . import rutas
    return exe.startswith(str(rutas.BASE).lower() + "\\") or "\\programs\\ollama\\" in exe


def intocable(nombre, exe, cfg):
    """Nunca se toca: Windows, Defender, lo protegido, Luna y su Ollama, OBS y los juegos."""
    v = cfg["vigia"]
    nombre, exe = (nombre or "").lower(), (exe or "").lower()
    return (not exe or exe.startswith(WINDIR) or "\\windows defender\\" in exe or nombre in SISTEMA
            or nombre in DEPENDENCIAS or nombre in PROPIOS or _de_luna(exe)
            or nombre in [x.lower() for x in v["procesos_protegidos"] + v["exes_stream"] + v["exes_juego"]]
            or any(r.lower() in exe for r in v["rutas_juego"]))


def corriendo(cfg, maximo=60):
    """Procesos de fondo que se podrían tocar, agrupados por nombre, los que más RAM usan primero."""
    grupos = {}
    for p in psutil.process_iter(["name", "exe", "memory_info"]):
        try:
            n, exe = p.info["name"], p.info["exe"]
            if intocable(n, exe, cfg) or p.info["memory_info"] is None:
                continue
            g = grupos.setdefault(n.lower(), {"nombre": n, "exe": exe, "ram_mb": 0, "n": 0})
            g["ram_mb"] += p.info["memory_info"].rss // 2 ** 20
            g["n"] += 1
        except (psutil.Error, TypeError, AttributeError):
            continue
    return sorted(grupos.values(), key=lambda g: -g["ram_mb"])[:maximo]


class Item(BaseModel):
    n: int
    nombre: str
    decision: Literal["ceder_cpu", "sin_cambio"]


class Decisiones(BaseModel):
    items: list[Item]


def clasificar(cfg, procs, lote=30):
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    r = {}
    try:
        for ini in range(0, len(procs), lote):
            parte = procs[ini:ini + lote]
            lista = "\n".join(f"{ini + i}. {p['nombre']} ({p['ram_mb']} MB, {p['n']} proceso(s)) en {p['exe']}"
                              for i, p in enumerate(parte))
            # Antes decía "bajar de prioridad" y el modelo lo entendía como DETENER: no marcaba nada (probado 2026-12-07).
            prompt = ("El usuario JUEGA y hace STREAMS con OBS. Mientras juega, Windows puede dar PRIORIDAD a unos procesos "
                      "sobre otros. Decide para cada proceso:\n"
                      "- ceder_cpu: SIGUE ABIERTO Y FUNCIONANDO IGUAL (no se detiene, no se cierra, no pierde nada); solo "
                      "cuando el juego y él compiten por la CPU, el juego va primero. Ideal para lo que no tiene que "
                      "reaccionar en milisegundos: navegadores, terminales, editores, chats de texto, reproductores, fondos de "
                      "pantalla animados, software de luces RGB, launchers y actualizadores, Office, ayudantes de errores.\n"
                      "- sin_cambio: lo que procesa audio o video EN VIVO para el stream (micrófono con efectos, cámara, "
                      "capturadoras) o lo que el juego necesita al instante (anticheat, entrada del mando).\n\n"
                      f"Procesos:\n{lista}\n\nResponde con un item por cada número. Copia el nombre exacto del ejecutable. "
                      "Si con el nombre y la ruta no puedes identificar el proceso, elige sin_cambio.")
            res = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Decisiones, temperatura=0)
            por_numero = {}
            for it in res.items:
                por_numero.setdefault(it.n, []).append(it)
            for i, proceso in enumerate(parte, ini):
                items = por_numero.get(i, [])
                if len(items) == 1 and items[0].nombre.casefold() == proceso["nombre"].casefold():
                    r[i] = items[0].decision
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    return r


def correr(cfg, preguntar=entrada):
    print("  [procesos] revisando lo que corre ahora (solo lectura)...")
    procs = corriendo(cfg)
    print(f"  [procesos] {len(procs)} procesos que se podrían tocar; la IA decide...")
    dec = clasificar(cfg, procs)
    bajar = [procs[i] for i, d in sorted(dec.items()) if d == "ceder_cpu"]
    if not bajar:
        return "La IA no encontró procesos de fondo que convenga bajar."
    print("\nMientras juegues o hagas stream, bajarán de prioridad (no se cierran; al terminar vuelven a la normal):")
    for p in bajar:
        print(f"  - {p['nombre']} ({p['ram_mb']} MB) · {p['exe']}")
    prioridades = cfg["vigia"]["prioridades"]
    print(f"Prioridad del juego: {prioridades['juego']}. Prioridad de OBS: {prioridades['stream']}.")
    if preguntar("\n¿Guardar esta lista para la vigía? (s/N): ").strip().lower() != "s":
        bitacora("procesos_fondo", "cancelado", {"bajar": [p["nombre"] for p in bajar]}, None, "", origen="procesos")
        return "No guardé nada."
    antes = list(cfg["vigia"]["bajar_prioridad"])
    cfg["vigia"]["bajar_prioridad"] = sorted({p["nombre"] for p in bajar}, key=str.casefold)
    nucleo.guardar_config(cfg)
    bitacora("procesos_fondo", "aplicado", {"bajar": cfg["vigia"]["bajar_prioridad"]}, antes, "Lista guardada en config",
             origen="procesos")
    return "Guardado. La vigía lo aplica sola cada vez que detecte un juego u OBS."


# ---------------- Lo que usa la vigía (sin IA) ----------------

def ajustar(cfg, guardadas, juego=None, stream=None):
    """Sube juego/OBS y baja lo de fondo. guardadas = {pid: [nombre, prioridad_anterior]} (se actualiza).
    Solo toca cada proceso una vez; los que abras después también se ajustan. Devuelve lo cambiado."""
    from . import vigia
    v, pr = cfg["vigia"], cfg["vigia"]["prioridades"]
    meta = {x.lower(): pr["fondo"] for x in v["bajar_prioridad"]}
    if juego:
        meta[juego.lower()] = pr["juego"]
    if stream:
        meta[stream.lower()] = pr["stream"]
    cambios = []
    for p in psutil.process_iter(["name", "exe"]):
        n = (p.info["name"] or "")
        objetivo = meta.get(n.lower())
        # 2026-12-09: con Fortnite solo subía FortniteBootstrapper (el primero que vio); el juego de verdad
        # (FortniteClient-Win64-Shipping) se quedaba normal. Ahora sube TODO proceso que sea del juego.
        de_juego = bool(juego) and vigia.es_juego(cfg, n, p.info["exe"], getattr(p, "pid", None))
        if de_juego:
            objetivo = pr["juego"]
        pid = str(p.pid)
        es_principal = de_juego or n.lower() in ((juego or "").lower(), (stream or "").lower())
        if not es_principal and intocable(n, p.info["exe"], cfg):
            objetivo = None
        if pid in guardadas:
            nombre_anterior, prioridad_anterior = guardadas[pid]
            if nombre_anterior != n:
                del guardadas[pid]
                cambios.append(f"PID {pid}: referencia anterior descartada")
            elif not objetivo:
                try:
                    p.nice(prioridad_anterior)
                except (psutil.Error, OSError):
                    continue
                del guardadas[pid]
                cambios.append(f"{n} -> prioridad anterior restaurada")
        if not objetivo or pid in guardadas:
            continue
        try:
            antes = p.nice()
            p.nice(PRIORIDAD[objetivo])
            guardadas[pid] = [n, antes]
            cambios.append(f"{n} -> {objetivo}")
        except (psutil.Error, OSError):
            continue
    return cambios


def restaurar(guardadas):
    hecho = 0
    for pid, (nombre, antes) in guardadas.items():
        try:
            p = psutil.Process(int(pid))
            if p.name() == nombre:
                p.nice(antes)
                hecho += 1
        except (psutil.Error, OSError, ValueError):
            continue  # ya se cerró: no hay nada que restaurar
    return hecho
