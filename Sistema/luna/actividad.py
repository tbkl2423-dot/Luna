"""¿Hay alguien usando la PC? (2026-12-27). Windows cuenta como actividad cualquier señal de un aparato: en esta PC el USB
352F:0104 manda unas 16 por segundo sin que nadie lo toque (y el ratón tiembla 1 píxel), y Limpio y la suspensión nunca llegaban.
Aquí solo cuenta una tecla, un clic o mover el ratón de verdad. De las teclas solo se sabe si hubo alguna: no cuál, ni se guarda."""
import ctypes
import os
import threading
import time
from collections import deque
from ctypes import wintypes

MINIMO_PX, JUNTOS_S, CADA_S = 3, 5.0, 0.25
_e = {"pos": None, "real": None, "chicos": deque(), "visto": None}
_hilo = {"t": None}


def notar(tecla, pos, ahora):
    """Una lectura: tecla = ¿hubo tecla o clic?, pos = cursor (None si Windows no deja verlo, p. ej. bloqueada)."""
    donde, _e["pos"] = _e["pos"], pos or _e["pos"]
    if _e["visto"] is None or ahora - _e["visto"] > 30:  # recién arrancó o despertó
        _e["real"] = ahora
    _e["visto"] = ahora
    movio = max(abs(pos[0] - donde[0]), abs(pos[1] - donde[1])) if pos and donde else 0
    if not tecla and not movio:
        return
    if not tecla and movio <= MINIMO_PX:
        _e["chicos"].append((ahora, movio))
        while _e["chicos"] and ahora - _e["chicos"][0][0] > JUNTOS_S:
            _e["chicos"].popleft()
        if sum(m for _, m in _e["chicos"]) <= MINIMO_PX:
            return  # un temblor suelto del sensor
    _e["real"] = ahora


# Botones del ratón y teclado; sin 0xA6-0xB7 y 0xFF (volumen, multimedia: los mandan aparatos solos, como el de esta PC).
TECLAS = [v for v in range(1, 0xFF) if not 0xA6 <= v <= 0xB7]


def _hubo_tecla(u):
    """¿Alguna tecla o botón desde la lectura anterior? Se miran todas (sin cortar) para dejar limpia la siguiente lectura."""
    return any([u.GetAsyncKeyState(v) & 0x8001 for v in TECLAS])


def _mirar():
    u, p = ctypes.WinDLL("user32"), wintypes.POINT()
    while True:
        notar(_hubo_tecla(u), (p.x, p.y) if u.GetCursorPos(ctypes.byref(p)) else None, time.monotonic())
        time.sleep(CADA_S)


def asegurar():
    if os.name == "nt" and (_hilo["t"] is None or not _hilo["t"].is_alive()):
        _hilo["t"] = threading.Thread(target=_mirar, name="actividad", daemon=True)
        _hilo["t"].start()


def segundos():
    """Segundos sin nadie en la PC, o None si no se está midiendo en este proceso."""
    if _e["real"] is None or _hilo["t"] is None or not _hilo["t"].is_alive():
        return None
    return time.monotonic() - _e["real"]


def piden_despierta():
    """0 = nadie pide que la PC siga despierta; 1 = un programa pide que no se duerma (también lo pide un micrófono en uso);
    2 o 3 = además pide la pantalla encendida (un video, una presentación)."""
    estado = ctypes.c_ulong()
    if ctypes.WinDLL("powrprof").CallNtPowerInformation(16, None, 0, ctypes.byref(estado), 4):
        return 3  # sin saberlo, no se suspende
    return estado.value & 3


def suspender():
    """Suspende la PC (no apaga: lo abierto sigue ahí al volver)."""
    if not ctypes.WinDLL("powrprof", use_last_error=True).SetSuspendState(False, False, False):
        raise OSError(f"Windows no quiso suspender (error {ctypes.get_last_error()})")
