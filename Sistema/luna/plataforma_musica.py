"""De dónde sale la música del escritorio Música (2026-12-23): siempre de Sona.

Usuario: "elimina eso de abrir otro entorno: solo debe estar Sona" y "lo único que hay que hacer es que Sona lea otra cuenta".
Las demás plataformas (musica_web.py) solo le pasan sus listas. Las cuentas son de cada plataforma: aquí no se toca ninguna sesión."""
import os
import subprocess
import time
from pathlib import Path

from . import genero

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 2026-12-23, usuario: "Sona se hace el motor musical de Luna" y "conéctala con Moon": nuestra copia, que pone sus propias
# piezas en el escritorio. La abre Moon y le habla directo (Moon/apps/shell/src/modules/luna_motor.rs); Luna solo lee cómo va.
PROPIA = Path(__file__).resolve().parents[2] / "Programas" / "LunaMusica" / "LunaMusica.exe"
CANDADO = "Local\\LunaAbrirMusica"
SONA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Sona" / "Sona.exe"
SESIONES = genero.NORBANNER / "luna_sesiones.json"


def lista():
    """Las cuentas que Sona puede leer en esta PC: [{id, nombre, sesion}]."""
    from . import musica_web
    from .explorar_musica import leer_json
    r = [{"id": "sona", "nombre": "Sona (YouTube Music)"}] if instalada() else []
    s = leer_json(SESIONES)
    return r + ([{"id": k, "nombre": p["nombre"], "sesion": s.get(k) is True} for k, p in musica_web.PLATAFORMAS.items()] if propia() and musica_web.edge() else [])


def anotar_sesion(cual, si):
    """Solo si hay o no cuenta puesta, para que el botón diga «Iniciar sesión» o «Cambiar cuenta»."""
    from .explorar_musica import escribir, leer_json
    s = leer_json(SESIONES)
    if s.get(cual) is not si:
        escribir(SESIONES, {**s, cual: si})


def es_sona(fuente):
    """¿Lo que Windows anuncia como `fuente` es el motor de Música?"""
    f = (fuente or "").casefold()
    return f.endswith("lunamusica.exe") if propia() else f.endswith("sona.exe") and not f.endswith("persona.exe")


def propia():
    """¿Esta PC tiene nuestra Sona? Entonces la otra ya no se abre ni se maneja desde fuera."""
    return PROPIA.is_file()


def instalada():
    return propia() or SONA.is_file()


def abierta():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Sona.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       timeout=10, creationflags=SIN_VENTANA)
    return '"sona.exe"' in r.stdout.lower()


def _lanzar():
    os.startfile(str(SONA), "open", "", str(SONA.parent), 7)  # minimizada: no se asoma al abrir


def abrir(espera=8.0):
    """Abre Sona si está cerrada. Dos clics seguidos no la abren dos veces."""
    import ctypes
    if propia():
        return "La abre Moon."  # luna_motor.rs
    if not instalada():
        return "Sona no está instalada."
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    candado = k.CreateMutexW(None, False, CANDADO)
    try:
        if ctypes.get_last_error() == 183:
            return "Ya se está abriendo."
        if abierta():
            return "Sona ya está abierta."
        _lanzar()
        limite = time.monotonic() + espera
        while time.monotonic() < limite and not abierta():
            time.sleep(0.5)
        return "Abrí Sona."
    finally:
        if candado:
            k.CloseHandle(ctypes.c_void_p(candado))
