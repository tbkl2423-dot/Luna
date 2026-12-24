"""El video de Sona, en vivo, en los diseños de Música (2026-12-23).

Usuario: "quiero poner en Sona el video pero no sale" y "conectar todos sus diseños a Moon". Sona pasa el video por
internet dentro de su ventana, sin archivo. Medido: aunque la ventana esté fuera de la pantalla se sigue moviendo a unos
30 cuadros por segundo (minimizada no). Mientras se está en Música, esto la deja fuera de la vista a 1920x1080, vuelve a
elegir «Video» en cada canción (Sona regresa a «Song») y publica en luna_sona_video.json cuándo hay video y de qué
canción. Moon (live_wallpaper.rs) captura ese recuadro con la tarjeta gráfica. No descarga ni guarda nada.

2026-12-23, usuario: "la idea es que el panel de Sona sea el escritorio, sin necesidad de usar una app": en Música la
ventana queda siempre fuera de la vista, de la barra de tareas y de Alt+Tab, y también se publica su fila. Solo se ve si
se pide con «Elegir música en Sona» (mostrar), y se vuelve a esconder al pasar a otra cosa. Antes bastaba con que Windows
le diera el foco (al cerrar otra ventana) para que se asomara. Al salir de Música o jugar regresa a su lugar, minimizada. Lo arranca Moon (luna.widgets_accion sona_video) y termina solo."""
import ctypes as c
import json
import os
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

from . import estilo_musica, genero

ESTADO = genero.NORBANNER / "luna_sona_video.json"
LUGAR = genero.NORBANNER / "luna_sona_lugar.json"  # dónde estaba la ventana, por si esto se corta a medias
CANCION = genero.NORBANNER / "luna_cancion.txt"
CANDADO = "Local\\LunaSonaVideo"
ANCHO, ALTO = 1920, 1080
RECORTE = (139, 220, 1198, 672)  # x, y, ancho y alto del video en esa ventana (el mismo de live_wallpaper.rs)
BOTON_VIDEO, BOTON_ABRIR = (718, 245), (1881, 1035)
LATIDO = 2.0
REVISA = 3.0  # con el video puesto, cada cuánto se comprueba que sigue ahí
ESCONDIDA = 0x08000080  # no se activa sola ni sale en la barra de tareas o Alt+Tab
PEDIDA = "LunaVerSona"
INTENTOS = 3


# ---------------------------------------------------------------- qué pantalla de Sona es

def pantalla(img):
    """«video», «cancion» (hay botón de video), «sin_video» o «inicio», según la imagen (alto x ancho x BGR) de la ventana."""
    if img is None or img.shape[:2] != (ALTO, ANCHO):
        return None
    claro = lambda x, y: int(img[y - 2:y + 3, x - 1:x + 2].min()) > 205  # noqa: E731
    oscuro = lambda x, y: int(img[y - 2:y + 3, x - 1:x + 2].max()) < 120  # noqa: E731
    if claro(742, 188) and claro(801, 188) and oscuro(673, 188):
        return "video"
    if claro(624, 245) and claro(680, 245) and oscuro(745, 245):
        return "cancion"
    # La barra de la izquierda (Home, Explore…) solo está cuando la canción no se ve en grande.
    return "inicio" if (img[60:760, 20:130].min(axis=2) > 170).sum() > 200 else "sin_video"


class Decidir:
    """Qué botón tocar. Pocos intentos por canción: si Sona cambia de aspecto, se queda quieto."""

    def __init__(self):
        self.pista, self.toques, self.ultimo = None, {}, -1e9

    def __call__(self, pista, vista, ahora):
        if pista != self.pista:
            self.pista, self.toques = pista, {}
        boton = {"cancion": BOTON_VIDEO, "inicio": BOTON_ABRIR}.get(vista)
        if not boton or ahora - self.ultimo < 2.0 or self.toques.get(vista, 0) >= INTENTOS:
            return None
        self.toques[vista] = self.toques.get(vista, 0) + 1
        self.ultimo = ahora
        return boton


# ---------------------------------------------------------------- la ventana

class Lugar(c.Structure):
    _fields_ = [("length", w.UINT), ("flags", w.UINT), ("showCmd", w.UINT), ("min", w.POINT), ("max", w.POINT), ("normal", w.RECT)]


class Ventana:
    def __init__(self):
        self.u, self.g = c.WinDLL("user32"), c.WinDLL("gdi32")
        u, g = self.u, self.g
        u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
        for f, r, a in ((u.FindWindowW, w.HWND, [w.LPCWSTR, w.LPCWSTR]), (u.GetForegroundWindow, w.HWND, []),
                        (u.FindWindowExW, w.HWND, [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]), (u.IsWindow, w.BOOL, [w.HWND]),
                        (u.IsIconic, w.BOOL, [w.HWND]), (u.GetWindowRect, w.BOOL, [w.HWND, c.POINTER(w.RECT)]),
                        (u.GetWindowPlacement, w.BOOL, [w.HWND, c.POINTER(Lugar)]),
                        (u.SetWindowPlacement, w.BOOL, [w.HWND, c.POINTER(Lugar)]),
                        (u.SetWindowPos, w.BOOL, [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]),
                        (u.PostMessageW, w.BOOL, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
                        (u.ShowWindow, w.BOOL, [w.HWND, c.c_int]),
                        (u.GetWindowLongPtrW, c.c_ssize_t, [w.HWND, c.c_int]),
                        (u.SetWindowLongPtrW, c.c_ssize_t, [w.HWND, c.c_int, c.c_ssize_t]),
                        (u.SetPropW, w.BOOL, [w.HWND, w.LPCWSTR, w.HANDLE]), (u.GetPropW, w.HANDLE, [w.HWND, w.LPCWSTR]),
                        (u.RemovePropW, w.HANDLE, [w.HWND, w.LPCWSTR]),
                        (u.SetLayeredWindowAttributes, w.BOOL, [w.HWND, w.DWORD, w.BYTE, w.DWORD]),
                        (u.ScreenToClient, w.BOOL, [w.HWND, c.POINTER(w.POINT)]), (u.GetWindowDC, w.HDC, [w.HWND]),
                        (u.ReleaseDC, c.c_int, [w.HWND, w.HDC]), (u.PrintWindow, w.BOOL, [w.HWND, w.HDC, w.UINT]),
                        (g.CreateCompatibleDC, w.HDC, [w.HDC]), (g.CreateCompatibleBitmap, w.HBITMAP, [w.HDC, c.c_int, c.c_int]),
                        (g.SelectObject, w.HGDIOBJ, [w.HDC, w.HGDIOBJ]), (g.DeleteObject, w.BOOL, [w.HGDIOBJ]), (g.DeleteDC, w.BOOL, [w.HDC]),
                        (g.GetDIBits, c.c_int, [w.HDC, w.HBITMAP, w.UINT, w.UINT, c.c_void_p, c.c_void_p, w.UINT])):
            f.restype, f.argtypes = r, a
        self.h = u.FindWindowW("FLUTTER_RUNNER_WIN32_WINDOW", "Sona") or u.FindWindowW(None, "Sona")
        self.x = u.GetSystemMetrics(76) - ANCHO - 400  # a la izquierda de todas las pantallas

    def viva(self):
        return bool(self.h and self.u.IsWindow(self.h))

    def al_frente(self):
        return self.u.GetForegroundWindow() == self.h

    def pid(self):
        n = w.DWORD()
        self.u.GetWindowThreadProcessId(self.h, c.byref(n))
        return n.value

    def colgada(self):
        return bool(self.u.IsHungAppWindow(self.h))

    def _rect(self):
        r = w.RECT()
        self.u.GetWindowRect(self.h, c.byref(r))
        return r

    def _estilo(self, poner=0, quitar=0):
        antes = self.u.GetWindowLongPtrW(self.h, -20)
        nuevo = (antes | poner) & ~quitar
        if nuevo != antes:
            self.u.SetWindowLongPtrW(self.h, -20, nuevo)

    def pedida(self):
        """¿Pidieron verla? Es una marca en la ventana: la pone otro proceso (mostrar)."""
        return bool(self.u.GetPropW(self.h, PEDIDA))

    def pedir(self, si):
        self.u.SetPropW(self.h, PEDIDA, 1) if si else self.u.RemovePropW(self.h, PEDIDA)

    def fuera(self):
        return (not self.u.IsIconic(self.h) and self._rect().left == self.x
                and self.u.GetWindowLongPtrW(self.h, -20) & ESCONDIDA == ESCONDIDA)

    def esconder(self):
        """Fuera de la pantalla, sin quitarle el foco a nadie. Antes anota dónde estaba."""
        if self.fuera():
            return
        p = Lugar(length=c.sizeof(Lugar))
        self.u.GetWindowPlacement(self.h, c.byref(p))
        if p.normal.right - p.normal.left > 100 and p.normal.left > self.x + 200:
            _escribir(LUGAR, {"normal": [p.normal.left, p.normal.top, p.normal.right, p.normal.bottom],
                              "maximizada": p.showCmd == 3 or bool(p.flags & 2)})
        if self.al_frente():
            self.u.ShowWindow(self.h, 6)  # suelta el foco: lo recibe la ventana que sigue
        self.u.ShowWindow(self.h, 0)  # la barra de tareas solo se entera si se oculta un instante
        self._estilo(poner=ESCONDIDA | 0x80000)
        self.u.SetLayeredWindowAttributes(self.h, 0, 0, 2)  # transparente mientras se mueve: no se ve pasar
        self.u.ShowWindow(self.h, 4)  # normal sin activar: minimizada o maximizada no se puede mover
        self.u.SetWindowPos(self.h, None, self.x, 0, ANCHO, ALTO, 0x14)
        self._estilo(quitar=0x80000)

    def preparar(self):
        """Minimizada no se le puede tocar nada."""
        if self.u.IsIconic(self.h):
            self.esconder()
            time.sleep(0.5)

    def regresar(self, al_frente=False):
        """A su lugar: a la vista si la pidieron; si no, minimizada para que no tape el escritorio."""
        if not self.viva() or not self.fuera():
            return
        try:
            d = json.loads(LUGAR.read_text(encoding="utf-8"))
            normal, maxi = [int(v) for v in d["normal"]], bool(d.get("maximizada"))
        except (OSError, ValueError, KeyError, TypeError):
            normal, maxi = [80, 80, 1360, 800], False
        self.u.ShowWindow(self.h, 0)
        self._estilo(quitar=ESCONDIDA)
        p = Lugar(length=c.sizeof(Lugar))
        self.u.GetWindowPlacement(self.h, c.byref(p))
        p.normal = w.RECT(*normal)
        p.showCmd = (3 if maxi else 1) if al_frente else 7
        p.flags = 2 if maxi and not al_frente else 0  # al restaurarla vuelve maximizada
        self.u.SetWindowPlacement(self.h, c.byref(p))

    def foto(self):
        import numpy as np
        r = self._rect()
        an, al = r.right - r.left, r.bottom - r.top
        dc = self.u.GetWindowDC(self.h)
        mem, mapa = self.g.CreateCompatibleDC(dc), self.g.CreateCompatibleBitmap(dc, an, al)
        antes = self.g.SelectObject(mem, mapa)
        try:
            self.u.PrintWindow(self.h, mem, 2)
            buf = np.empty((al, an, 4), np.uint8)
            cab = (c.c_int32 * 10)(40, an, -al, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
            self.g.GetDIBits(mem, mapa, 0, al, buf.ctypes.data, cab, 0)
            return buf[:, :, :3]
        finally:
            self.g.SelectObject(mem, antes)
            self.g.DeleteObject(mapa)
            self.g.DeleteDC(mem)
            self.u.ReleaseDC(self.h, dc)

    def _punto(self, x, y):
        v = self.u.FindWindowExW(self.h, None, "FLUTTERVIEW", None)
        r = self._rect()
        p = w.POINT(r.left + x, r.top + y)
        if not v or not self.u.ScreenToClient(v, c.byref(p)):
            return None
        return v, ((p.y & 0xFFFF) << 16) | (p.x & 0xFFFF)

    def tocar(self, x, y, reposo=0.0):
        """Un clic solo para esa ventana: el mouse no se mueve y Sona no salta al frente (escondida no se puede activar).
        `reposo`: cuánto se queda encima antes del clic (la barra de la lista aparece al pasar)."""
        if not (donde := self._punto(x, y)):
            return
        v, punto = donde
        self.u.PostMessageW(v, 0x200, 0, punto)
        time.sleep(0.06 + reposo)
        for mensaje, tecla in ((0x200, 0), (0x201, 1), (0x202, 0)):
            self.u.PostMessageW(v, mensaje, tecla, punto)
            time.sleep(0.06)

    def derecho(self, x, y):
        """Clic derecho: el menú de Sona para esa canción."""
        if donde := self._punto(x, y):
            for mensaje, tecla in ((0x200, 0), (0x204, 2), (0x205, 0)):
                self.u.PostMessageW(donde[0], mensaje, tecla, donde[1])
                time.sleep(0.07)

    def tecla(self, vk, extendida=False):
        v = self.u.FindWindowExW(self.h, None, "FLUTTERVIEW", None)
        datos = 1 | self.u.MapVirtualKeyW(vk, 0) << 16 | (1 << 24 if extendida else 0)
        self.u.PostMessageW(v, 0x100, vk, datos)
        time.sleep(0.015)
        self.u.PostMessageW(v, 0x101, vk, datos | 0xC0000000)
        time.sleep(0.015)

    def escribir(self, texto):
        v = self.u.FindWindowExW(self.h, None, "FLUTTERVIEW", None)
        crudo = texto.encode("utf-16-le")
        for i in range(0, len(crudo), 2):
            self.u.PostMessageW(v, 0x102, int.from_bytes(crudo[i:i + 2], "little"), 1)
            time.sleep(0.01)


def negro_a_los_lados(img):
    """(franja a los lados, franja arriba y abajo) del video, en partes de su tamaño; None si está casi todo negro."""
    x, y, an, al = RECORTE
    v = img[y + 4:y + al - 4, x + 4:x + an - 4].max(axis=2)
    columnas, filas = (v[::6].max(axis=0) > 26).nonzero()[0], (v[:, ::6].max(axis=1) > 26).nonzero()[0]
    if len(columnas) < v.shape[1] * 0.35 or len(filas) < v.shape[0] * 0.35:
        return None
    return (min(columnas[0], v.shape[1] - 1 - columnas[-1]) / v.shape[1], min(filas[0], v.shape[0] - 1 - filas[-1]) / v.shape[0])


class Franjas:
    """Cuánto agrandar el video para que sus franjas negras queden fuera de la pantalla. De cada canción cuenta la franja
    más angosta que se haya visto: una escena oscura no es una franja."""

    def __init__(self):
        self.titulo, self.menor = None, None

    def __call__(self, titulo, img):
        if titulo != self.titulo:
            self.titulo, self.menor = titulo, None
        if n := negro_a_los_lados(img):
            self.menor = n if self.menor is None else tuple(map(min, n, self.menor))
        lados, alto = self.menor or (0, 0)
        return round(min(1.0 / (1.0 - 2.0 * max(lados, alto)), 1.6), 3)


# ---------------------------------------------------------------- el ciclo

def _escribir(ruta, datos):
    tmp = ruta.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ruta)
    except OSError:
        pass  # Moon puede tenerlo abierto un instante; se repite en el siguiente latido


def pista():
    """(título, artista) si lo que suena es de Sona."""
    try:
        r = CANCION.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return (r[0], r[1]) if len(r) >= 5 and r[4].lower().endswith("sona.exe") else None


def hace_falta(escritorio, jugando, cancion):
    """En Música siempre; en otro escritorio mientras haya una canción de la plataforma elegida (la barra musical)."""
    return not jugando and (escritorio == "Música" or bool(cancion))


def con_video(ajustes):
    """Sona siempre (para poder pasar de Canción a Video); los demás, si su fondo es el video."""
    return ajustes["estilo"] == "sona" or ajustes.get(ajustes["estilo"], {}).get("fondo") == "videos"


def _toca():
    from . import luces
    from .agentes.windows import escritorio_puesto
    return hace_falta(escritorio_puesto(), luces.en_juego(), genero.leer_reproduccion_sona())


def _fila():
    """La fila de Sona, con su portada y su estilo de letra (fila_musica.py)."""
    from . import fila_musica, nucleo, sona
    cfg = nucleo.cargar_config()

    def paso():
        fila_musica.tick(cfg, None, lambda t: None)
        sona.tick(lambda t: None)
    return paso


def _fila_ok():
    """¿Hay canciones leídas de la fila de Sona?"""
    from . import fila_musica
    try:
        return fila_musica.FILA.stat().st_size > 0
    except OSError:
        return False


def ciclo(v, toca=_toca, cual=pista, ahora=time.monotonic, dormir=time.sleep, video=lambda: con_video(estilo_musica.leer()),
          fila=lambda: None, salud=None, explorador=None, perfil=None):
    """Devuelve «reiniciar_sona» si hay que cerrarla y abrirla; «cerrada» si se cerró sola; None si ya no toca."""
    decidir, franjas, vista, sigue, a_la_vista = Decidir(), Franjas(), None, True, -1e9
    dicho, latido, visto, revisado, zoom, listo, de = None, -1e9, False, -1e9, 1.0, False, None
    try:
        while v.viva() and (sigue := toca()):
            p, orden = cual(), None
            if perfil:
                perfil.mira()
            if v.pedida():
                listo, frente, a_la_vista = False, v.al_frente(), ahora()
                if visto and not frente:  # ya pasaste a otra cosa
                    v.pedir(False)
                visto = frente
            else:
                visto = False
                quiere = video() and (not perfil or perfil.con_video())
                colgada = salud and v.colgada()  # colgada, pedirle su imagen también colgaría a este ayudante
                if not colgada:
                    v.esconder()
                if explorador and explorador.ocupado.is_set():
                    quiere = False  # se está buscando: la pantalla de Sona es del explorador
                if colgada or not p or not quiere:
                    listo = False
                elif not listo or p != de or ahora() - revisado >= REVISA:  # mirar la ventana cuesta: lo menos posible
                    img = v.foto()
                    vista, revisado, de = pantalla(img), ahora(), p
                    listo = vista == "video"
                    if listo:
                        zoom = franjas(p[0], img)
                    if boton := decidir(p, vista, ahora()):
                        v.tocar(*boton)
                if salud:
                    orden = salud.mira(v, p, quiere, vista, listo, _fila_ok())
                if orden == "reiniciar_sona":
                    return orden
                if orden == "repetir_video":
                    decidir, revisado, listo = Decidir(), -1e9, False
                elif orden == "reacomodar_ventana":
                    v.regresar()
                    dormir(0.5)
                    v.esconder()
                    decidir, revisado = Decidir(), -1e9
                elif orden == "releer_fila":
                    from . import fila_musica
                    fila_musica._estado["ultima"] = 0.0
            fila()
            datos = {"listo": listo, "titulo": p[0] if p else "", "zoom": zoom if listo else 1.0}
            if datos != dicho or ahora() - latido >= LATIDO:
                _escribir(ESTADO, datos)
                dicho, latido = datos, ahora()
            dormir(0.4)
        # Al cerrarla con la X pierde el foco un instante antes de irse: si estaba a la vista, la cerraste tú.
        return "cerrada" if sigue and not v.viva() and ahora() - a_la_vista > 10 else None
    finally:
        _escribir(ESTADO, {"listo": False, "titulo": "", "zoom": 1.0})
        v.pedir(False)
        if not (salud and v.colgada()):
            v.regresar()


def mostrar():
    """La ventana de Sona a la vista (para elegir música o iniciar sesión)."""
    v = Ventana()
    if v.viva():
        v.pedir(True)
        v.esconder()  # si estaba minimizada, para que regresar la acomode
        v.regresar(al_frente=True)
        v.u.SwitchToThisWindow(v.h, True)


def main():
    k = c.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = k.OpenProcess.restype = c.c_void_p
    _candado = k.CreateMutexW(None, False, CANDADO)  # noqa: F841 - vive lo que dure
    if c.get_last_error() == 183:
        return
    from . import luces, nucleo, perfil_musica, sona_salud
    # Si Luna se actualiza, este ayudante termina y Moon pide uno nuevo: nunca queda uno viejo trabajando a la par.
    codigo = [Path(__file__).with_name(n) for n in ("sona_video.py", "explorar_musica.py", "musica_web.py", "sona_salud.py", "sona_panel.py", "perfil_musica.py")]
    nacio = [f.stat().st_mtime for f in codigo]
    toca = lambda: [f.stat().st_mtime for f in codigo] == nacio and _toca()  # noqa: E731
    salud, reabiertas = sona_salud.Salud(nucleo.cargar_config()), []
    perfil = perfil_musica.Perfil(nucleo.cargar_config())
    try:
        _cuidar(k, toca, salud, perfil, reabiertas)
    finally:
        perfil.mira(jugando=luces.en_juego())  # si fue por un juego, que Moon se entere


def _cuidar(k, toca, salud, perfil, reabiertas):
    from . import plataforma_musica, sona_salud
    while True:
        if plataforma_musica.propia():
            return acompanar(toca, _fila(), perfil)
        v, limite = Ventana(), time.monotonic() + 10
        while not v.viva() and time.monotonic() < limite:  # Sona apenas está abriendo
            time.sleep(0.05)
            v = Ventana()
        if not v.viva():
            return
        pid, vive = v.pid(), [True]
        proceso = k.OpenProcess(0x1000, False, pid)  # para saber después cómo terminó
        try:
            motivo = ciclo(v, toca=toca, fila=_fila(), salud=salud,
                           explorador=_explorar(v, lambda: vive[0]), perfil=perfil)  # noqa: B023
        except Exception as e:
            sona_salud.anotar("ayudante", False, f"{type(e).__name__}: {e}")
            raise
        vive[0] = False
        if motivo == "cerrada" and _salio_bien(k, proceso):
            return  # alguien la cerró a propósito: no se cayó
        if motivo is None or len([t for t in reabiertas if time.monotonic() - t < 900]) >= 2:
            return  # ya no toca, o se cierra una y otra vez: insistir no la arregla
        reabiertas.append(time.monotonic())
        sona_salud.anotar("cerrada" if motivo == "cerrada" else "reinicio", False, "Sona se cerró sola" if motivo == "cerrada" else "la reinicié")
        if motivo == "reiniciar_sona":
            _cerrar(v, pid)
        salud.proceso = None
        plataforma_musica.abrir()


def acompanar(toca, fila, perfil, dormir=time.sleep):
    """Con nuestra Sona no hay ventana que cuidar: ella toca, y Moon le habla directo. Aquí solo se mira el perfil de uso, se
    ponen portadas a la fila y, si en su menú se elige otra cuenta de música, se copian sus listas (musica_web.Lectura)."""
    from . import explorar_musica as em, fila_musica, musica_web, plataforma_musica
    visto = em.leer_json(em.ORDEN).get("n")
    if time.time() * 1000 - (visto or 0) < 30_000:
        visto = None  # la pidieron mientras esto arrancaba: todavía vale
    sello = dicho = lectura = None
    try:
        while toca():
            latir()
            perfil.mira()
            if (cuentas := plataforma_musica.lista()) != dicho:  # el menú de cuentas de Sona lee de aquí cuáles hay
                dicho = cuentas
                em.escribir(em.ESTADO, {"plataforma": "sona", "plataformas": cuentas, "estado": "listo", "mensaje": "", "n": visto,
                                        "ultima": "", "vista": "", "titulo": "", "items": []})
            try:
                nuevo = fila_musica.FILA.with_name("luna_musica_cola.json").stat().st_mtime
            except OSError:
                nuevo = None
            if nuevo != sello:  # Sona avisa cuando cambia la fila: no hay que esperar a la siguiente vuelta
                sello, fila_musica._estado["ultima"] = nuevo, -1e9
            fila()
            o = em.leer_json(em.ORDEN)
            if o.get("n") != visto:
                visto = o.get("n")
                if o.get("orden") in ("plataforma", "cuenta") and o.get("dato") in musica_web.PLATAFORMAS:
                    lectura = musica_web.Lectura(o["dato"], o["orden"] == "cuenta", lectura)
                    lectura.start()
            dormir(0.5)
    finally:
        if lectura:
            lectura.parar()
            lectura.join(20)  # que cierre su página


def latir():
    """Sin ventana que mirar: Moon sabe que hay alguien al pendiente."""
    try:
        if time.time() - ESTADO.stat().st_mtime < LATIDO:
            return
    except OSError:
        pass
    _escribir(ESTADO, {"listo": False, "titulo": "", "zoom": 1.0})


def _explorar(v, sigue):
    """El hilo que atiende lo que se pide desde el escritorio mientras Sona esté viva."""
    from .explorar_musica import EnSona, Explorador, limpiar_portadas
    limpiar_portadas()
    ex = Explorador(EnSona(v), suena=lambda: pista() if genero.sonando() else None)

    def hilo():
        while sigue() and v.viva():
            if v.pedida():
                time.sleep(0.3)
                continue
            ex.paso()
            time.sleep(0.12)
    threading.Thread(target=hilo, name="explorar-musica", daemon=True).start()
    return ex


def _salio_bien(k, proceso):
    """¿Terminó con un cierre normal (código 0)? Una caída deja otro código."""
    codigo, limite = w.DWORD(1), time.monotonic() + 5
    while proceso and time.monotonic() < limite:
        if not k.GetExitCodeProcess(c.c_void_p(proceso), c.byref(codigo)):
            return False
        if codigo.value != 259:  # 259 = todavía está terminando
            return codigo.value == 0
        time.sleep(0.1)
    return False


def _cerrar(v, pid):
    """Cierra Sona: primero por las buenas."""
    import psutil
    try:
        p = psutil.Process(pid)
        if p.name().lower() != "sona.exe":
            return
        v.u.PostMessageW(v.h, 0x10, 0, 0)
        try:
            p.wait(5)
        except psutil.TimeoutExpired:
            p.kill()
            p.wait(5)
    except psutil.Error:
        pass


if __name__ == "__main__":
    main()
