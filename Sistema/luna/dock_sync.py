"""La muesca (skins de Rainmeter) aparece y se esconde JUNTO con la barra de Windows oculta.

Pedido del usuario (2026-12-07): "que esté todo junto y que se oculte". Windows solo oculta SU barra; este hilo
de la vigía mira cada 50 ms si la barra está a la vista y muestra/oculta la muesca al mismo tiempo. Al mostrarla,
vuelve a subir la barra de Windows encima del fondo (sus apps se ven dentro de la muesca) y los botones encima de
todo.
"""
import ctypes
import ctypes.wintypes as wt
import json
import threading
import time

user32 = ctypes.windll.user32
# Tipos de 64 bits: sin esto, HWND_TOPMOST (-1) llegaba como 0xFFFFFFFF y la barra no subía (2026-12-07).
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.FindWindowW.restype = wt.HWND
user32.SendMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, ctypes.c_void_p]
HWND_TOPMOST = -1
SWP = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE


class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wt.DWORD), ("lpData", ctypes.c_void_p)]


def _bangs(texto):
    """Manda bangs a Rainmeter por WM_COPYDATA (lo mismo que `Rainmeter.exe !bang`, sin abrir un proceso)."""
    hwnd = user32.FindWindowW("DummyRainWClass", None)
    if not hwnd:
        return False
    buf = ctypes.create_unicode_buffer(texto)
    cds = COPYDATASTRUCT(1, ctypes.sizeof(buf), ctypes.cast(buf, ctypes.c_void_p))
    user32.SendMessageW(hwnd, 0x004A, 0, ctypes.byref(cds))  # WM_COPYDATA
    return True


def _barra_visible(lado):
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if not tray:
        return None
    r = wt.RECT()
    user32.GetWindowRect(tray, ctypes.byref(r))
    ancho_p = user32.GetSystemMetrics(0)
    # Oculta, la barra queda casi toda fuera de la pantalla (solo asoman 2 px en el borde).
    return (r.right > 4) if lado != "derecha" else (r.left < ancho_p - 4)


def _dock_oculto():
    """El dock con la barra dentro, si el diseño actual lo pide oculto; si no, None."""
    from .herramientas import diseno
    d = diseno.actual() or {}
    if not (d.get("barra") or {}).get("ocultar"):
        return None
    return next((w for w in d.get("widgets", []) if w.get("tipo") == "dock" and w.get("barra_dentro")), None)


def _mostrar(w, ver):
    capas = [f"MiSistema\\{w['id']}", f"MiSistema\\{w['id']}_botones"]
    if ver:
        _bangs(f'[!Show "{capas[0]}"][!ZPos 1 "{capas[0]}"]')
        tray = user32.FindWindowW("Shell_TrayWnd", None)
        # Rainmeter sube el fondo un momento DESPUÉS del bang: se vuelve a subir la barra varias veces
        # (una sola vez dejaba el fondo tapando los íconos de las apps, 2026-12-07).
        for espera in (0, 0.08, 0.25, 0.6):
            time.sleep(espera)
            user32.SetWindowPos(tray, HWND_TOPMOST, 0, 0, 0, 0, SWP)  # la barra encima del fondo de la muesca
            if espera == 0:
                _bangs(f'[!Show "{capas[1]}"][!ZPos 2 "{capas[1]}"]')
        _bangs(f'[!ZPos 2 "{capas[1]}"]')  # los botones, encima de la barra
    else:
        _bangs("".join(f'[!Hide "{c}"]' for c in capas))


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, ctypes.c_uint]
user32.GetAncestor.restype = wt.HWND
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
# Ventanas de Windows que se abren pegadas a la barra (ajustes rápidos, notificaciones).
FLYOUTS = ("ControlCenterWindow",)
TITULOS_FLYOUT = ("notificaciones", "notification")


def _raiz_en(x, y):
    h = user32.WindowFromPoint(POINT(x, y))
    return user32.GetAncestor(h, 2) if h else None  # GA_ROOT


def _es_flyout(h):
    if not h:
        return False
    c, t = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(h, c, 128)
    user32.GetWindowTextW(h, t, 128)
    return c.value in FLYOUTS or any(x in t.value.lower() for x in TITULOS_FLYOUT)


def _mover_flyouts(movidas):
    """Con la barra a la izquierda, Windows abre ajustes rápidos y notificaciones abajo a la IZQUIERDA; el panel
    que los abre está arriba a la DERECHA ("salen al lado contrario", 2026-12-07). Se mueven bajo el panel.
    La ventana es tan alta como la pantalla y su contenido va pegado abajo: la parte de arriba es transparente a
    los clics, así que WindowFromPoint encuentra dónde empieza el contenido."""
    ancho_p, alto_p = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    margen = round(16 * alto_p / 1080)
    # Desde 2026-12-07 el mod shell-flyout-positions ya las abre a la derecha (sin el salto desde la izquierda);
    # esto queda de respaldo y para cerrar los ajustes rápidos con clic fuera.
    for x, y in ((160, alto_p - 120), (160, alto_p // 2), (ancho_p - 160, alto_p - 120),
                 (ancho_p - 200, round(400 * alto_p / 1080))):
        h = _raiz_en(x, y)
        if not _es_flyout(h):
            continue
        r = wt.RECT()
        user32.GetWindowRect(h, ctypes.byref(r))
        alto_v = r.bottom - r.top
        if r.left > ancho_p // 2:
            if _clase(h) == "ControlCenterWindow" and h not in ABIERTAS:
                ABIERTAS[h] = (x, y)
            # Ya está a la derecha. Si quedó cortada abajo (Windows recuerda donde se dejó), se sube lo justo.
            if r.bottom > alto_p and alto_v <= alto_p:
                user32.SetWindowPos(h, None, r.left, alto_p - alto_v, 0, 0, 0x0001 | 0x0004 | 0x0010)
            continue
        cx = (r.left + r.right) // 2
        arriba = next((yy for yy in range(max(r.top, 0), alto_p, 6) if _raiz_en(cx, yy) == h), r.top)
        # Justo debajo del panel de tarjetas; si es más alta (notificaciones + calendario), lo que quepa sin cortarse.
        destino = min(round(330 * alto_p / 1080), arriba)
        nuevo_y = min(r.top + destino - arriba, alto_p - alto_v)
        nuevo_x = ancho_p - (r.right - r.left) - margen
        user32.SetWindowPos(h, None, nuevo_x, nuevo_y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # NOSIZE|NOZORDER|NOACTIVATE
        movidas.add(h)
        if _clase(h) == "ControlCenterWindow":  # abierta desde el panel no tiene el foco: se cierra con clic fuera
            ABIERTAS[h] = (nuevo_x + (r.right - r.left) // 2, nuevo_y + (arriba - r.top) + 30)


def _clase(h):
    c = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(h, c, 128)
    return c.value


ABIERTAS = {}  # ajustes rápidos movidos -> un punto de su contenido
_boton_antes = [False]


def _cerrar_con_clic_fuera(movidas):
    """Los ajustes rápidos abiertos desde el panel no reciben el foco y no se cierran al dar clic en otro lado
    (2026-12-07). Si das clic fuera de ellos (y fuera del panel), se cierran con Win+A (lo mismo que su tecla)."""
    abajo = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    nuevo_clic = abajo and not _boton_antes[0]
    _boton_antes[0] = abajo
    for h, (x, y) in list(ABIERTAS.items()):
        if _raiz_en(x, y) != h:  # ya se cerró
            del ABIERTAS[h]
    if not nuevo_clic or not ABIERTAS:
        return
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    raiz = _raiz_en(p.x, p.y)
    if raiz in ABIERTAS or _clase(raiz) == "RainmeterMeterWindow":
        return
    for tecla, f in ((0x5B, 0), (0x41, 0), (0x41, 2), (0x5B, 2)):  # Win+A
        user32.keybd_event(tecla, 0, f, 0)
    ABIERTAS.clear()
    # Al cerrarse, Windows la vuelve a crear en su lugar: se olvida para moverla otra vez la próxima.
    for h in list(movidas):
        if not user32.IsWindowVisible(h):
            movidas.discard(h)


def _bucle(log):
    # Hilo de máxima prioridad: la vigía corre en prioridad "inactiva" y, si no, la muesca llegaría tarde.
    ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), 15)
    w, revisado, visible = None, 0.0, None
    movidas = set()
    while True:
        try:
            _mover_flyouts(movidas)
            _cerrar_con_clic_fuera(movidas)
            if time.monotonic() - revisado > 5:  # el diseño puede cambiar mientras la vigía corre
                nuevo = _dock_oculto()
                if json.dumps(nuevo, sort_keys=True) != json.dumps(w, sort_keys=True):
                    w, visible = nuevo, None
                revisado = time.monotonic()
            if w:
                v = _barra_visible(w.get("lado", "izquierda"))
                if v is not None and v != visible:
                    _mostrar(w, v)
                    visible = v
        except Exception as e:  # nunca tumba la vigía
            log(f"dock_sync: {type(e).__name__}: {e}")
            time.sleep(5)
        time.sleep(0.05)


def iniciar(log):
    threading.Thread(target=_bucle, args=(log,), daemon=True, name="dock_sync").start()
