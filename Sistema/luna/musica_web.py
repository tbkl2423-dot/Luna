"""Lee tus listas de otra cuenta de música (Apple Music, Spotify, Deezer, Amazon) para que las toque Sona (2026-12-23).

Usuario: "Apple debe usar la tecnología de Sona, no hacer un entorno nuevo", "todas las cuentas de streaming deben usar el
entorno de Sona" y "elimina eso de abrir otro entorno". Aquí no se reproduce ni se busca nada: se abre la página oficial en Edge
(viene con Windows) con un perfil aparte, se copian los nombres de las listas, canciones y artistas, y se cierra. La sesión la
inicia la persona en esa página, una vez; Luna no lee ni guarda contraseñas. Lo copiado queda en luna_cuentas_musica.json: Sona lo
enseña en su Biblioteca y lo toca con lo suyo (cuentas_luna.dart). Se lee como lo haría un lector de pantalla, sin puertos de
depuración que otro programa pudiera usar."""
import ctypes as c
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

from . import genero, plataforma_musica, rutas
from .explorar_musica import escribir, leer_json



def pais():
    """«mx» según Windows: la tienda de Apple Music es por país."""
    b = c.create_unicode_buffer(90)
    c.windll.kernel32.GetUserDefaultLocaleName(b, 90)
    p = b.value.rpartition("-")[2].lower()
    return p if re.fullmatch("[a-z]{2}", p) else "us"


CUENTAS = genero.NORBANNER / "luna_cuentas_musica.json"
PERFIL = rutas.DATOS / "Musica" / "PerfilWeb"
ANCHO, ALTO = 1400, 1000
ESCONDIDA = 0x08000080
MARCA = "LunaMusicaWeb"
R = r"^(?:Reproducir|Play) "
# cancion: cómo nombra cada plataforma el botón de una canción (título, artista).
PLATAFORMAS = {
    "spotify": {"nombre": "Spotify", "url": "https://open.spotify.com/", "sitio": "open.spotify.com",
                "cancion": re.compile(R + r"(.+), (?:de|by) (.+)$")},
    "deezer": {"nombre": "Deezer", "url": "https://www.deezer.com/", "sitio": "deezer.com",
               "cancion": re.compile(R + r"(.+) (?:de|by) (.+)$")},
    "amazon": {"nombre": "Amazon Music", "url": "https://music.amazon.com/", "sitio": "music.amazon",
               "cancion": re.compile(R + r"(.+)()$")},
    "apple": {"nombre": "Apple Music", "url": f"https://music.apple.com/{pais()}/new", "sitio": "music.apple.com",
              "cancion": re.compile(R + r"[“\"«](.+)[”\"»] ?(?:de|by) (.+)$")},
}
COLECCION = re.compile(R + r"(.+)$")
OTRA_COSA = re.compile(r"/(artists?|channel|albums?|track|song)/|/watch\?v=", re.I)
SIN_SESION = re.compile(r"^(iniciar sesión|inicia sesión|acceder|identif[ií]cate|log ?in|sign ?in|regístrate|registrarse|sign up)\b", re.I)
ENTRAR = re.compile(r"^(iniciar sesión|inicia sesión|acceder|identif[ií]cate|log ?in|sign ?in)\b", re.I)
BOTON, ENLACE = 50000, 50005
# 2026-12-23, usuario: "las estadísticas se deben de ver también de Apple". Su página Replay trae el año: minutos y reproducciones.
REPASO = {"apple": f"https://music.apple.com/{pais()}/replay"}
# 2026-12-23, usuario: "deben sacar las canciones de Apple Music, no de YT": lo que Apple te recomienda en su Inicio.
INICIO = {"apple": f"https://music.apple.com/{pais()}/home"}
ALBUM = re.compile(r"/album/(?:[^/?#]+/)?(\d+)")
CIFRA = re.compile(r"^([\d.,\s]+) \w+$")
VECES = re.compile(r"^(.+) · ([\d.,]+) \w+$")


def edge():
    for raiz in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        exe = Path(raiz or "") / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if raiz and exe.is_file():
            return exe
    return None


def procesos():
    """Los de nuestro perfil: nunca los del Edge de la persona."""
    import psutil
    r = set()
    for p in psutil.process_iter(["name", "cmdline"]):
        if (p.info["name"] or "").lower() == "msedge.exe" and any(str(PERFIL).lower() in a.lower() for a in p.info["cmdline"] or []):
            r.add(p.pid)
    return r


class Web:
    """Una plataforma en su ventana escondida."""

    def __init__(self, cual, dormir=time.sleep):
        from .sona_video import Ventana
        self.cual, self.p, self.dormir = cual, PLATAFORMAS[cual], dormir
        self.base = Ventana()  # sus funciones de Windows ya tienen los tipos puestos
        self.u, self.h, self.antes = self.base.u, None, None
        self.x = self.base.u.GetSystemMetrics(76) - ANCHO - 500
        self.nombre = self.p["nombre"]
        self.a_la_vista = self.cambiando = False

    # -------------------------------------------------------- la ventana

    def _ventanas(self):
        pids, r = procesos(), []

        @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def una(h, _):
            n, clase = w.DWORD(), c.create_unicode_buffer(80)
            self.u.GetWindowThreadProcessId(h, c.byref(n))
            self.u.GetClassNameW(h, clase, 80)
            if n.value in pids and clase.value.startswith("Chrome_WidgetWin") and self.u.GetWindowTextLengthW(h) and self.u.IsWindowVisible(h):
                r.append(h)
            return True
        self.u.EnumWindows(una, 0)
        return r

    def viva(self):
        return bool(self.h and self.u.IsWindow(self.h))

    def _soltar_foco(self):
        """Si la página se quedó con el teclado, se lo regresa a lo que estabas usando."""
        f = self.u.GetForegroundWindow()
        if f != self.h:
            self.antes = f
        elif not self.a_la_vista:
            self.u.GetShellWindow.restype = w.HWND
            self.u.SwitchToThisWindow.argtypes = [w.HWND, w.BOOL]
            self.u.SwitchToThisWindow(self.antes if self.antes and self.u.IsWindow(self.antes) else self.u.GetShellWindow(), True)

    def abrir(self, espera=20):
        """La encuentra si ya estaba abierta o la abre fuera de la pantalla."""
        if self.viva():
            return True
        self._soltar_foco()
        marcas = {h: self.u.GetPropW(h, MARCA) for h in self._ventanas()}
        mio = list(PLATAFORMAS).index(self.cual) + 1
        self.h = next((h for h, m in marcas.items() if m == mio), None)
        for h, m in marcas.items():
            if m and m != mio:
                self._cierra(h)
        if self.h:
            self.a_la_vista = self.u.GetWindowLongPtrW(self.h, -20) & ESCONDIDA != ESCONDIDA  # la dejó abierta el ayudante anterior
            return True
        exe = edge()
        if not exe:
            raise RuntimeError("Hace falta Microsoft Edge para esta plataforma")
        PERFIL.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([str(exe), f"--app={self.p['url']}", f"--user-data-dir={PERFIL}", "--no-first-run", "--no-default-browser-check",
                          f"--window-position={self.x},0", f"--window-size={ANCHO},{ALTO}", "--force-renderer-accessibility",
                          "--disable-features=CalculateNativeWinOcclusion", "--disable-backgrounding-occluded-windows"])
        limite = time.monotonic() + espera
        while time.monotonic() < limite:
            nuevas = [h for h in self._ventanas() if h not in marcas]
            if nuevas:
                self.h = nuevas[0]
                self.u.SetPropW(self.h, MARCA, mio)
                self.esconder()
                self._listo()
                self._soltar_foco()
                return True
            self.dormir(0.2)
        raise RuntimeError(f"{self.nombre} no abrió")

    def esconder(self):
        self.a_la_vista = False
        ex = self.u.GetWindowLongPtrW(self.h, -20)
        if ex & ESCONDIDA != ESCONDIDA:
            self.u.ShowWindow(self.h, 0)
            self.u.SetWindowLongPtrW(self.h, -20, ex | ESCONDIDA)
            self.u.ShowWindow(self.h, 4)
        self.u.SetWindowPos(self.h, None, self.x, 0, ANCHO, ALTO, 0x14)

    def entrar(self):
        """La enseña para que la persona inicie sesión ella misma."""
        self.abrir()
        ex = self.u.GetWindowLongPtrW(self.h, -20)
        self.u.ShowWindow(self.h, 0)
        self.u.SetWindowLongPtrW(self.h, -20, ex & ~ESCONDIDA)
        an, al = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        ancho, alto = min(ANCHO, an - 80), min(ALTO, al - 80)
        self.u.SetWindowPos(self.h, None, (an - ancho) // 2, (al - alto) // 2, ancho, alto, 0x40)
        self.u.ShowWindow(self.h, 5)
        self.u.SwitchToThisWindow(self.h, True)
        self.a_la_vista = True
        e = self.leer()
        self.cambiando = self.con_sesion(e)  # ya hay cuenta: es para cambiarla, no se esconde hasta que salgas y entres
        boton = next((x for x in e if x[0] in (BOTON, ENLACE) and ENTRAR.match(x[1])), None)
        if boton:
            self.pulsar(boton[6])

    def _cierra(self, h):
        """La cierra de verdad: a veces Edge pregunta «¿Salir de la aplicación?» y se quedaba abierta, escondida."""
        self.u.PostMessageW(h, 0x10, 0, 0)
        for _ in range(12):
            self.dormir(0.25)
            if not self.u.IsWindow(h):
                return
            try:
                e = self.leer(h)
                if any(x[0] == 50032 for x in e) and (b := next((x for x in e if x[0] == BOTON and x[1] in ("Salir", "Leave", "Close")), None)):
                    self.pulsar(b[6])
            except Exception:  # noqa: BLE001 - se cerró mientras se leía
                pass

    def cerrar(self):
        if self.viva():
            self._cierra(self.h)

    # -------------------------------------------------------- leer

    def leer(self, h=None):
        """[(tipo, nombre, x, y, ancho, alto, elemento, dirección o valor)] de la página."""
        import comtypes
        from pywinauto.uia_defines import IUIA
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass
        uia, k = IUIA().iuia, IUIA().UIA_dll
        pedido = uia.CreateCacheRequest()
        for x in (k.UIA_NamePropertyId, k.UIA_ControlTypePropertyId, k.UIA_BoundingRectanglePropertyId, k.UIA_ValueValuePropertyId):
            pedido.AddProperty(x)
        todos = uia.ElementFromHandle(h or self.h).FindAllBuildCache(k.TreeScope_Descendants, uia.CreateTrueCondition(), pedido)
        r = w.RECT()
        self.u.GetWindowRect(h or self.h, c.byref(r))
        salida = []
        for i in range(todos.Length):
            try:
                e = todos.GetElement(i)
                q = e.CachedBoundingRectangle
                salida.append((e.CachedControlType, (e.CachedName or "").strip(), q.left - r.left, q.top - r.top, q.right - q.left,
                               q.bottom - q.top, e, str(e.GetCachedPropertyValue(k.UIA_ValueValuePropertyId) or "")))
            except comtypes.COMError:
                continue  # la página lo quitó mientras se leía
        return salida

    def _listo(self, limite=15):
        """Espera a que la página termine de armarse."""
        t, antes = 0.0, -1
        while t < limite:
            self._soltar_foco()
            n = len(self.leer())
            if n > 60 and n == antes:
                return
            antes = n
            self.dormir(0.5)
            t += 0.5

    def con_sesion(self, e=None):
        e = e or self.leer()
        return len(e) > 60 and not any(x[0] in (BOTON, ENLACE) and SIN_SESION.match(x[1]) for x in e)

    def en_sitio(self, e):
        """¿Sigue en la plataforma? Las páginas para iniciar sesión son de otro sitio y tampoco dicen «Iniciar sesión»."""
        from pywinauto.uia_defines import IUIA
        k = IUIA().UIA_dll
        for x in e:
            if x[0] == 50004 and ("irecciones" in x[1] or "ddress" in x[1]):
                try:
                    v = x[6].GetCurrentPattern(k.UIA_ValuePatternId).QueryInterface(k.IUIAutomationValuePattern).CurrentValue or ""
                except Exception:  # noqa: BLE001 - sin dirección no se sabe
                    return False
                return self.p["sitio"] in v.partition("://")[2].partition("/")[0]
        return False

    def ya_entro(self):
        """Con la ventana a la vista: ¿ya terminó la persona? Si vino a cambiar de cuenta, primero tiene que haber salido."""
        e = self.leer()
        if not self.en_sitio(e) or not self.con_sesion(e):
            self.cambiando = False
            return False
        return not self.cambiando

    @staticmethod
    def pulsar(elemento):
        from pywinauto.uia_defines import IUIA
        k = IUIA().UIA_dll
        elemento.GetCurrentPattern(k.UIA_InvokePatternId).QueryInterface(k.IUIAutomationInvokePattern).Invoke()

    def _pulsa_nombre(self, *nombres, e=None):
        for x in e or self.leer():
            if x[0] in (BOTON, ENLACE) and x[1].casefold() in {n.casefold() for n in nombres}:
                try:
                    self.pulsar(x[6])
                except Exception:  # noqa: BLE001 - el menú de Apple con cuenta no se deja apretar así (2026-12-23)
                    self._clic(x)
                return True
        return False

    def _clic(self, x):
        """Un clic mandado solo a esa página, sin mover el ratón de la persona."""
        u = self.u
        u.FindWindowExW.restype = w.HWND
        u.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
        pagina = u.FindWindowExW(self.h, None, "Chrome_RenderWidgetHostHWND", None)
        if not pagina:
            raise RuntimeError(f"{self.nombre} no contesta; inténtalo otra vez")
        fuera, dentro = w.RECT(), w.RECT()
        u.GetWindowRect(self.h, c.byref(fuera))
        u.GetWindowRect(pagina, c.byref(dentro))
        px, py = int(x[2] + x[4] / 2 - dentro.left + fuera.left), int(x[3] + x[5] / 2 - dentro.top + fuera.top)
        for mensaje, boton in ((0x200, 0), (0x201, 1), (0x202, 0)):
            u.PostMessageW(pagina, mensaje, boton, (py << 16) | (px & 0xFFFF))
            self.dormir(0.06)

    def _biblioteca(self):
        """Las listas de la cuenta: [(nombre, enlace)]. Solo las que se pueden abrir sin ponerlas a sonar."""
        self._pulsa_nombre("Tu biblioteca", "Biblioteca", "Library", "Favoritos", "Your Library", "Todas las playlists", "All Playlists")
        antes = None
        for _ in range(12):  # hasta que la página deje de cambiar
            self.dormir(0.7)
            r = listas_de(self.leer(), self.p["cancion"])
            if r and [n for n, _ in r] == antes:
                return r
            antes = [n for n, _ in r]
        return r

    def _abre_lista(self, nombre):
        x = next((x for n, x in self._biblioteca() if n == nombre), None)
        if x is None:
            return False
        try:
            self.pulsar(x[6])
        except Exception:  # noqa: BLE001 - no se deja apretar así
            self._clic(x)
        return True

    def _pagina(self, url, saca):
        """Abre otra página de la plataforma y espera a que esté entera: (lo leído, lo que `saca` encontró)."""
        self.p = {**self.p, "url": url}
        self.cerrar()
        self.h = None
        self.abrir()
        self.esconder()
        r, antes, fin = {}, 0, time.monotonic() + 60
        while time.monotonic() < fin:  # se arma por partes, y con la PC ocupada tarda
            self.dormir(0.8)
            e = self.leer()
            r = saca(e)
            if r and len(e) == antes:
                break
            antes = len(e)
        return e, r

    def repaso(self):
        """Lo que la plataforma cuenta de tu año, si tiene una página para eso."""
        e, r = self._pagina(REPASO[self.cual], repaso_de)
        return self._mas_artistas(e, r) if r else r

    def inicio(self):
        """Lo que la plataforma te recomienda en su Inicio."""
        return self._pagina(INICIO[self.cual], inicio_de)[1]

    def _mas_artistas(self, e, r, veces=3):
        """Apple enseña cuatro artistas y guarda los demás tras «Siguiente página»."""
        for _ in range(veces):
            desde = next((i for i, x in enumerate(e) if x[0] == 50026 and re.search("artist", x[1], re.I)), None)
            fin = next((i for i, x in enumerate(e) if desde is not None and i > desde and x[0] == 50026), len(e))
            boton = next((x for x in e[desde or 0:fin] if x[0] == BOTON and x[1].casefold() in ("siguiente página", "next page")), None)
            if desde is None or boton is None:
                break
            try:
                self.pulsar(boton[6])
            except Exception:  # noqa: BLE001 - ya no hay más
                break
            self.dormir(1.2)
            e = self.leer()
            hay = {n for n, _ in r["artistas"]}
            nuevos = [a for a in repaso_de(e).get("artistas", []) if a[0] not in hay]
            if not nuevos:
                break
            r["artistas"] = sorted(r["artistas"] + nuevos, key=lambda a: -a[1])
        return r

    def _canciones(self, sigue=lambda: True, limite=150):
        """[[título, artista]] de la lista abierta. La página solo arma las que se ven: se baja hasta que ya no salen más."""
        from pywinauto.uia_defines import IUIA
        k = IUIA().UIA_dll
        vistas, quietas, fin = {}, 0, time.monotonic() + limite
        while quietas < (4 if vistas else 16) and sigue() and time.monotonic() < fin:
            self.dormir(0.45)
            filas = [(m.groups(), x) for x in self.leer() if x[0] == BOTON and (m := self.p["cancion"].match(x[1]))]
            antes = len(vistas)
            vistas.update((g, None) for g, _ in filas)
            quietas = quietas + 1 if len(vistas) == antes else 0
            if filas:
                try:
                    filas[-1][1][6].GetCurrentPattern(k.UIA_ScrollItemPatternId).QueryInterface(k.IUIAutomationScrollItemPattern).ScrollIntoView()
                except Exception:  # noqa: BLE001 - esa fila se quitó mientras se bajaba: la siguiente vuelta usa otra
                    pass
        return [list(g) for g in vistas]


def listas_de(e, cancion):
    """[(nombre, su enlace)]: lo que tiene botón «Reproducir …» y no es canción, artista ni álbum."""
    enlaces, r = [x for x in e if x[0] == ENLACE and x[1]], {}
    for x in e:
        m = COLECCION.match(x[1]) if x[0] == BOTON and not cancion.match(x[1]) else None
        if not m or m.group(1) in r:
            continue
        t = m.group(1).casefold()
        enlace = next((y for y in enlaces if y[1].casefold() == t), None) or next((y for y in enlaces if y[1].casefold().startswith(t + " ")), None)
        if enlace and not OTRA_COSA.search(enlace[7]):
            r[m.group(1)] = enlace
    return list(r.items())


def _numero(t):
    return int(re.sub(r"\D", "", t) or 0)


def repaso_de(e):
    """El año según la página Replay: {anio, artistas: [[nombre, minutos]], canciones: [[título, artista, veces]], playlists:
    [[nombre, minutos]], generos: [nombre]}. Solo lo que la página dice; {} si todavía no trae nada."""
    e = [(x[0], " ".join(x[1].split()), *x[2:]) for x in e]  # Apple usa espacios que no se cortan
    r, seccion = {"artistas": [], "canciones": [], "playlists": [], "generos": []}, ""
    anio = next((x[7] for x in e if x[0] == 50003 and re.fullmatch(r"20\d\d", x[7])), None)
    def junta(donde, fila):
        if all(f[0] != fila[0] or f[1:-1] != fila[1:-1] for f in r[donde]):
            r[donde].append(fila)
    for i, x in enumerate(e):
        tipo, nombre = x[0], x[1]
        if tipo == 50026 and i + 1 < len(e) and e[i + 1][0] == 50020 and e[i + 1][1] == nombre:
            seccion = nombre.casefold()
            continue
        textos = [y[1] for y in e[i + 1:i + 5] if y[0] == 50020]
        if tipo == ENLACE and "/artist/" in x[7] and len(textos) > 1 and textos[0] == nombre and (m := CIFRA.match(textos[1])):
            junta("artistas", [nombre, _numero(m.group(1))])
        elif tipo == BOTON and (m := VECES.match(nombre)):
            titulo = next((y[1] for y in e[i + 1:i + 6] if y[0] == 50007), "")
            suya = titulo and re.search(rf"\s\d+ {re.escape(titulo)} (?:Explícita |Explicit )?(.+)$", m.group(1))
            if suya:
                junta("canciones", [titulo, suya.group(1), _numero(m.group(2))])
        elif tipo == 50020 and "playlist" in seccion and nombre.isdigit() and len(textos) > 2 and (m := CIFRA.match(textos[2])):
            junta("playlists", [textos[0], _numero(m.group(1))])
        elif tipo == 50020 and re.search("género|genre", seccion) and len(nombre) > 1 and nombre.casefold() != seccion:
            r["generos"].append(nombre)
    return {"anio": anio, "leido": time.strftime("%d/%m/%Y"), **r} if anio and (r["artistas"] or r["canciones"]) else {}


def inicio_de(e):
    """[[sección, [id de álbum]]] de la página de Inicio de Apple; con el id, Sona pide el álbum al catálogo público."""
    r = []
    for x, sigue in zip(e, e[1:]):
        if x[0] == 50026 and sigue[0] == 50020 and sigue[1] == x[1]:
            r.append([" ".join(x[1].split()), []])
        elif r and x[0] == ENLACE and (m := ALBUM.search(x[7])) and m.group(1) not in r[-1][1]:
            r[-1][1].append(m.group(1))
    return [s for s in r if s[1]]


def anotar(cual, **cambios):
    """Lo que Sona lee de esa cuenta: {nombre, aviso, listas: [{nombre, canciones: [[título, artista]]}], repaso: repaso_de()}."""
    d = leer_json(CUENTAS)
    escribir(CUENTAS, {**d, cual: {"nombre": PLATAFORMAS[cual]["nombre"], "aviso": "", "listas": [], **d.get(cual, {}), **cambios}})


class Lectura(threading.Thread):
    """Entra (si hace falta) y copia las listas, sin estorbar a la música. Una a la vez: la nueva espera a que cierre la otra."""

    def __init__(self, cual, cambiar=False, anterior=None, web=None):
        super().__init__(name="leer-cuenta", daemon=True)
        self.cual, self.cambiar, self.anterior, self.vive, self.web = cual, cambiar, anterior, True, web

    def parar(self):
        self.vive = False

    def run(self):
        if self.anterior and self.anterior.is_alive():
            self.anterior.parar()
            self.anterior.join(30)
        web = self.web = self.web or Web(self.cual)
        try:
            anotar(self.cual, aviso="Conectando con tu cuenta…")
            anotar(self.cual, aviso=self._lee(web))
        except Exception as e:  # noqa: BLE001 - sin internet, sin Edge o la página cambió: se dice en la Biblioteca
            from . import sona_salud
            sona_salud.anotar("cuentas", False, f"{self.cual}: {type(e).__name__}: {e}")
            anotar(self.cual, aviso=str(e) if isinstance(e, RuntimeError) else f"{web.nombre} no contestó; toca «Actualizar» en tu cuenta")
        finally:
            web.cerrar()

    def _entra(self, web, espera=900):
        """Con la página a la vista, la persona entra ella misma. La X también vale: se revisa cómo quedó."""
        anotar(self.cual, aviso=f"Entra a tu cuenta en la ventana de {web.nombre}")
        web.entrar()
        fin = time.monotonic() + espera
        while self.vive and web.viva() and time.monotonic() < fin:
            web.dormir(2)
            try:
                if web.ya_entro():
                    web.dormir(1.5)
                    if web.ya_entro():
                        break
            except Exception:  # noqa: BLE001 - la página está cambiando
                pass
        if self.vive:
            web.abrir()
            web.esconder()

    def _con_sesion(self, web):
        # Al abrir, la página enseña «Iniciar sesión» unos segundos aunque la cuenta esté puesta (medido con Apple 2026-12-23).
        for _ in range(12):
            if not self.vive or web.con_sesion():
                break
            web.dormir(0.7)
        return self.vive and web.con_sesion()

    def _ademas(self, que, lee, falta):
        """El año para las Estadísticas y las recomendaciones para Inicio. Si falla, las listas quedan bien de todos modos."""
        try:
            r = lee()
            if not r:
                raise RuntimeError(falta)
            anotar(self.cual, **{que: r})
        except Exception as e:  # noqa: BLE001 - la página cambió o no hay internet: queda lo que ya estaba
            from . import sona_salud
            sona_salud.anotar("cuentas", False, f"{self.cual}, {que}: {type(e).__name__}: {e}")

    def _lee(self, web):
        web.abrir()
        web.esconder()
        if self.cambiar or not self._con_sesion(web):
            self._entra(web)
        si = self._con_sesion(web)
        if not self.vive:
            return ""
        plataforma_musica.anotar_sesion(self.cual, si)
        if not si:
            return f"Falta iniciar sesión en {web.nombre}"
        anotar(self.cual, aviso="Leyendo tus listas…", **({"listas": [], "repaso": {}, "inicio": []} if self.cambiar else {}))
        nombres = [n for n, _ in web._biblioteca()]
        tenia, listas = bool(leer_json(CUENTAS)[self.cual]["listas"]), []
        for n in nombres:
            if not self.vive:
                return ""
            if web._abre_lista(n) and (canciones := web._canciones(lambda: self.vive)):
                listas.append({"nombre": n, "canciones": canciones})
                if not tenia:
                    anotar(self.cual, listas=listas)  # la primera vez van saliendo conforme se leen
        if not self.vive:
            return ""
        if self.cual in INICIO:
            self._ademas("inicio", web.inicio, "la página de Inicio no trajo álbumes")
        if self.cual in REPASO and self.vive:
            self._ademas("repaso", web.repaso, "la página no enseñó el año")
        if not listas:
            return f"No encontré listas en tu cuenta de {web.nombre}"
        anotar(self.cual, listas=listas)
        return ""
