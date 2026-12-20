"""Bloquea la tecla Windows SOLO mientras un juego está al frente (usuario 2026-12-09: "lo tiene que hacer la IA al
detectar un juego abierto"; la partida de Competitivo terminó con un "Conmutación de tareas" por la tecla Windows).

Lo lanza la vigía al entrar al modo juego y se cierra solo cuando ya no hay juego. Es un proceso aparte, en prioridad
alta: un gancho de teclado de Windows (WH_KEYBOARD_LL) atiende CADA tecla, y si el proceso que lo atiende se queda
esperando CPU, todo el teclado se retrasa. Por eso no va dentro de la vigía (que corre en prioridad mínima) y el
gancho solo hace trabajo cuando la tecla es Windows; con cualquier otra tecla regresa al instante.

No toca al juego (no inyecta nada ni lee su memoria): solo decide si Windows recibe la tecla. Fuera del juego
(Alt+Tab al escritorio) la tecla funciona normal.
"""
import ctypes
import os
import threading
import time
from ctypes import wintypes

WH_KEYBOARD_LL, WM_QUIT, HC_ACTION = 13, 0x0012, 0
VK_LWIN, VK_RWIN = 0x5B, 0x5C
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


def _nombre_proceso(pid):
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return "", ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value), buf.value
        return "", ""
    finally:
        kernel32.CloseHandle(h)


def juego_al_frente(es_juego, cache):
    """¿La ventana al frente es de un juego? (caché por pid: la primera vez ~1 ms, después nada)."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    if pid.value not in cache:
        cache[pid.value] = es_juego(*_nombre_proceso(pid.value), pid.value)
    return cache[pid.value]


def decidir(vk, abajo, al_frente, bloqueadas):
    """True = tragarse la tecla. Si se bloqueó al bajar, también se bloquea al soltar (si no, Windows abre Inicio
    al soltar); si se apretó fuera del juego, se deja soltar normal aunque ya estés en el juego."""
    if vk not in (VK_LWIN, VK_RWIN):
        return False
    if abajo:
        if al_frente():
            bloqueadas.add(vk)
            return True
        return False
    if vk in bloqueadas:
        bloqueadas.discard(vk)
        return True
    return False


def correr(cfg):
    import psutil
    from . import vigia
    if os.name != "nt":
        return
    try:
        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except psutil.Error:
        pass
    cache, bloqueadas = {}, set()
    es_juego = lambda nombre, exe, pid: vigia.es_juego(cfg, nombre, exe, pid)  # noqa: E731
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                   ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    @HOOKPROC
    def gancho(n, wparam, lparam):
        if n == HC_ACTION:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if k.vkCode in (VK_LWIN, VK_RWIN):
                abajo = wparam in (0x0100, 0x0104)  # WM_KEYDOWN / WM_SYSKEYDOWN
                if decidir(k.vkCode, abajo, lambda: juego_al_frente(es_juego, cache), bloqueadas):
                    return 1
        return user32.CallNextHookEx(None, n, wparam, lparam)

    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
    user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, gancho, None, 0)
    if not hook:
        vigia._log(cfg, f"Windows no activó el bloqueo de la tecla Inicio: error {ctypes.get_last_error()}")
        return
    vigia._log(cfg, "Bloqueo de tecla Inicio listo para juegos en primer plano")
    hilo_id = kernel32.GetCurrentThreadId()

    def vigilar():  # se cierra solo cuando ya no hay juego (o si la vigía no lo cerró)
        while True:
            time.sleep(5)
            if not vigia.detectar_juego(cfg):
                user32.PostThreadMessageW(hilo_id, WM_QUIT, 0, 0)
                return
            cache.clear() if len(cache) > 200 else None

    threading.Thread(target=vigilar, daemon=True).start()
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
    finally:
        user32.UnhookWindowsHookEx(hook)
