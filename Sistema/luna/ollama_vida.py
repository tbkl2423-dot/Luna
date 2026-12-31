"""Ollama prende solo cuando se le pide algo a Luna y descansa después (2026-12-21, usuario: "si ollama está apagado es
porque no ocupa estar activado hasta que el usuario le pida algo").

Solo se apaga el Ollama que encendió Luna; si lo abriste tú, no se toca."""
import json
import os
import subprocess
import time
import urllib.error
from datetime import datetime

import psutil

from .herramientas import sistema

DESCANSO_S = 600
_quieto = {"desde": None, "visto": 0.0}


def _archivo():
    return sistema.CARPETA / "ollama_de_luna.json"


def _uso():
    return _archivo().with_name("ollama_en_uso.txt")


def anotar_uso():
    """Al empezar y al terminar de pensar, desde cualquier proceso de Luna."""
    try:
        _uso().write_text(f"{datetime.now():%Y-%m-%d %H:%M:%S}", encoding="utf-8")
    except OSError:
        pass


def recien_usado():
    try:
        return time.time() - _uso().stat().st_mtime < DESCANSO_S
    except OSError:
        return False


def al_pedir(cfg):
    from . import equipo_ia
    return bool(equipo_ia.ajustes(cfg).get("ollama_solo_al_pedir"))


def _local(cfg):
    return any(h in cfg.get("ollama_url", "") for h in ("localhost", "127.0.0.1"))


def apagado(error):
    return isinstance(getattr(error, "reason", error), ConnectionRefusedError)


def encender(cfg, esperar_s=40):
    """Arranca `ollama serve` y espera a que conteste. True si quedó listo."""
    from . import apps_luna, nucleo
    exe = apps_luna.ollama_exe(cfg)
    if not exe or not _local(cfg):
        return False
    print("  [Luna] Ollama estaba descansando: lo enciendo...")
    # 2026-12-22: nunca con DETACHED_PROCESS: Windows ignora «sin ventana» y Ollama abre ~9 terminales al cargar un modelo
    # 2026-12-30, medido en la RTX 4060 Ti: con el contexto comprimido, 8192 ocupa lo mismo que 4096 y cabe entero en la tarjeta.
    entorno = {"OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0", **os.environ}
    p = subprocess.Popen([str(exe), "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env=entorno,
                         stderr=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
    _archivo().write_text(json.dumps({"pid": p.pid, "creado": psutil.Process(p.pid).create_time(),
                                      "fecha": f"{datetime.now():%Y-%m-%d %H:%M}"}), encoding="utf-8")
    fin = time.monotonic() + esperar_s
    while time.monotonic() < fin and p.poll() is None:
        try:
            nucleo._ollama(cfg, "/api/version", timeout=3)
            return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)
    return False


def _el_de_luna():
    try:
        d = json.loads(_archivo().read_text(encoding="utf-8"))
        p = psutil.Process(d["pid"])
        if abs(p.create_time() - d["creado"]) < 1 and p.name().lower().startswith("ollama"):
            return p
    except (OSError, ValueError, KeyError, psutil.Error):
        pass
    return None


def descansar(cfg, log=print, ahora=None):
    """La vigía lo llama seguido: apaga el Ollama que prendió Luna tras 10 min sin modelos cargados."""
    from . import nucleo
    ahora = time.monotonic() if ahora is None else ahora
    if ahora - _quieto["visto"] < 60:
        return False
    _quieto["visto"] = ahora
    p = _el_de_luna()
    if not p:
        _quieto["desde"] = None
        return False
    # 2026-12-29: un modelo que se está cargando no sale en /api/ps; la vigía apagó Ollama a media respuesta.
    if recien_usado():
        _quieto["desde"] = None
        return False
    try:
        if nucleo._ollama(cfg, "/api/ps", timeout=5).get("models"):
            _quieto["desde"] = None
            return False
    except (urllib.error.URLError, OSError):
        return False
    if _quieto["desde"] is None:
        _quieto["desde"] = ahora
    if ahora - _quieto["desde"] < DESCANSO_S:
        return False
    for q in [*p.children(recursive=True), p]:
        try:
            q.terminate()
        except psutil.Error:
            pass
    _archivo().unlink(missing_ok=True)
    _quieto["desde"] = None
    log("Ollama: nadie lo necesita, lo puse a descansar")
    return True
