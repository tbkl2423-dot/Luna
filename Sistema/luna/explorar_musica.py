"""Buscar, abrir playlists, dar play y continuar desde el escritorio Música (2026-12-23).

Usuario: "el escritorio es el entorno de Sona: si quiero buscar una canción, escoger una playlist, ponerle play o continuar
escuchando debe ser desde el escritorio, no la app". Esto es para las PC que tienen la Sona de siempre: Moon (luna_explorar.rs) deja
lo que pides en luna_explorar_orden.json y dibuja lo que esto publica en luna_explorar.json. Se atiende en el mismo proceso que ya
cuida la ventana escondida (sona_video.py). Con nuestra Sona (LunaMusica) lo hace ella sola, con sus propias piezas."""
import hashlib
from contextlib import contextmanager
import json
import os
import re
import threading
import time

from . import genero

ESTADO = genero.NORBANNER / "luna_explorar.json"
ORDEN = genero.NORBANNER / "luna_explorar_orden.json"
PORTADAS = genero.NORBANNER / "portadas_explorar"
MAX_PORTADAS = 400
TIPOS = {"song": "Canción", "video": "Video", "album": "Álbum", "single": "Sencillo", "ep": "EP", "artist": "Artista", "playlist": "Playlist",
         "episode": "Episodio", "podcast": "Podcast", "profile": "Perfil", "station": "Radio"}
SUENAN = {"Canción", "Video", "Episodio"}
FILTROS = {"todo": "All", "canciones": "Songs", "videos": "Videos", "albumes": "Albums", "artistas": "Artists", "playlists": "Playlists"}


def escribir(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, ruta)
            return
        except OSError:  # Moon la está leyendo justo ahora
            time.sleep(0.02)


def leer_json(ruta):
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_portada(img, caja, clave):
    """El recorte de la portada (de la imagen de la ventana) en un jpg; '' si ahí no hay nada pintado."""
    x, y, an, al = (int(v) for v in caja)
    if img is None or an < 20 or al < 20 or x < 0 or y < 0 or y + al > img.shape[0] or x + an > img.shape[1]:
        return ""
    recorte = img[y:y + al, x:x + an]
    if recorte.std() < 4:
        return ""  # todavía no carga
    from PIL import Image
    ruta = PORTADAS / f"{hashlib.sha1(f'{clave}|{an}'.encode()).hexdigest()[:20]}.jpg"
    if not ruta.exists():
        PORTADAS.mkdir(parents=True, exist_ok=True)
        Image.fromarray(recorte[:, :, ::-1]).save(ruta, quality=88)
    return str(ruta)


def limpiar_portadas():
    """Solo las que hizo esto, las más viejas."""
    try:
        fotos = sorted(PORTADAS.glob("*.jpg"), key=lambda f: f.stat().st_mtime)
        for f in fotos[:-MAX_PORTADAS]:
            f.unlink()
    except OSError:
        pass


# ---------------------------------------------------------------- Sona

DURACION = re.compile(r"\d{1,2}(:\d\d){1,2}")
TRAMO, ALTO_MAXIMO = 1800, 8000  # cuánto crece con cada «más» (unas 30 canciones)
VISTA = (128, 985)  # de dónde a dónde se ve el contenido en su ventana de 1920x1080
CUERPO = (270, 1890)
DE_FILTRO = {"canciones": "Canción", "videos": "Video", "albumes": "Álbum", "artistas": "Artista", "playlists": "Playlist"}
MINIMIZAR = (1870, 69)  # la flecha que baja la canción en grande y deja ver Inicio


# El menú de cada canción es el de Sona, tal cual: aquí solo se traduce. Lo que no esté sale con el nombre que le da Sona.
OPCIONES = {"Start mix": "Iniciar una mezcla", "Start radio": "Iniciar radio", "Play next": "Reproducir después", "Add to queue": "Agregar a la fila",
            "Download": "Descargar", "Save to playlist": "Agregar a una playlist", "Remove from queue": "Quitar de la fila",
            "Open album": "Ver el álbum", "Go to album": "Ver el álbum", "Open artist": "Ver al artista", "Go to artist": "Ver al artista",
            "Copy link": "Copiar enlace", 'Pin to "Listen again"': "Fijar en «Escuchar de nuevo»", "Dismiss queue": "Vaciar la fila",
            "New playlist": "Nueva playlist", "Like": "Me gusta", "Play": "Reproducir", "Shuffle": "Mezclar", "Delete": "Borrar",
            "Remove from playlist": "Quitar de la playlist", "Delete playlist": "Borrar la playlist", "Edit playlist": "Editar la playlist"}
PERFIL = "?"  # la página de un artista: ahí Sona no dice qué es cada cosa, pero cada una tiene su forma


def _tipo_en_perfil(p, numerada):
    """«1 · título · Nirvana · 3.1B plays», «Nevermind · 1991», «Come As You Are · Nirvana • 754M views», «Deftones · 21.6M monthly audience»."""
    fin = p[-1].lower()
    if numerada and fin.endswith("plays"):
        return "Canción"
    if re.fullmatch(r"(19|20)\d\d", fin):
        return "Álbum"
    if re.search(r"(monthly audience|subscribers?)$", fin):
        return "Artista"
    return "Video" if fin.endswith("views") else ""


def entender(nombre, defecto=""):
    """(título, detalle, tipo, duración) de lo que Sona anuncia de una canción, playlist, álbum o artista; None si es otra cosa.
    `defecto`: lo que se está filtrando, porque ahí Sona ya no dice de qué tipo es cada uno."""
    p = [t.strip() for t in nombre.split("\n") if t.strip()]
    numerada = len(p) >= 3 and p[0].isdigit()
    if numerada:
        p = p[1:]  # el número de la canción en su playlist
    if len(p) < 2:
        return None
    dura = p.pop() if DURACION.fullmatch(p[-1]) else ""
    tipo, detalle = "", ""
    if len(p) > 1:
        primero, _, resto = p[1].partition(" • ")
        if tipo := TIPOS.get(primero.strip().lower(), ""):
            detalle = " · ".join(x for x in [resto, *p[2:]] if x)
        else:
            detalle = " · ".join(p[1:])
    if not tipo and dura:
        tipo = "Canción"
    if not tipo:
        tipo = _tipo_en_perfil(p, numerada) if defecto == PERFIL else defecto
    if not tipo:
        return None
    if dura and detalle.startswith(dura):
        detalle = detalle[len(dura):].strip(" ·•")
    return p[0], detalle.strip(" ·•"), tipo, dura


def caja_portada(x, y, an, al):
    """Dónde está la portada dentro de cada forma en que Sona dibuja algo."""
    if al >= 180:
        return x + 10, y + 10, an - 20, min(an - 20, al - 70)
    if al >= 120:  # el mejor resultado
        return x + 18, y + 20, 86, 86
    if an < 600:
        return x, y, al, al
    if 62 <= al < 67:  # las canciones de un artista
        return x + 45, y + 9, 46, 46
    return (x + 10, y + 10, 48, 48) if al >= 64 else (x + 38, y + 7, 44, 44)


def en_cuerpo(e):
    """Del contenido, no de la fila de lo que suena (a la derecha: título, artista y duración)."""
    if not CUERPO[0] <= e[2] <= CUERPO[1] - e[4]:
        return False
    p = [t for t in e[1].split("\n") if t.strip()]
    return not (e[2] >= 1300 and len(p) == 3 and DURACION.fullmatch(p[2].strip()))


class EnSona:
    """Lo que se puede hacer con Sona escondida."""
    nombre = "Sona (YouTube Music)"

    def __init__(self, v, dormir=time.sleep):
        self.v, self.dormir, self.alto, self.tipo, self.pila = v, dormir, 0, "", []

    def entrar(self):
        """La enseña para que la persona inicie sesión en su cuenta de Google; al pasar a otra cosa se esconde."""
        from . import sona_video
        sona_video.mostrar()

    def _elems(self):
        from . import sona_panel
        return sona_panel.elementos(self.v)

    def _activar(self, *nombres, alto=(0, 1080), falta=None):
        """Aprieta el botón o texto de Sona que se llame así."""
        from . import sona_panel
        for e in sona_panel.elementos(self.v, con_nodo=True):
            if e[1].split("\n")[0].strip() in nombres and e[4] < 700 and alto[0] <= e[3] < alto[1]:
                sona_panel.activar(e[6])
                return True
        if falta:
            raise RuntimeError(falta)
        return False

    def _a_inicio(self):
        """Baja la canción que esté en grande, para ver Inicio, la búsqueda y las listas."""
        from .sona_video import pantalla
        self.v.preparar()
        for _ in range(14):
            if pantalla(self.v.foto()) == "inicio":
                e = self._elems()
                if any(x[0] == "Edit" for x in e):
                    return e
            else:
                self.v.tocar(*MINIMIZAR)
            self.dormir(0.7)
        raise RuntimeError("Sona no enseñó su pantalla de inicio")

    def _firma(self, e):
        return [x[1] for x in e if en_cuerpo(x) and x[3] > 190]

    def _espera_cambio(self, antes, limite=9.0, lista=lambda e: True):
        """Hasta que la página cambie y deje de moverse."""
        t, previa = 0.0, None
        while t < limite:
            self.dormir(0.35)
            t += 0.35
            e = self._elems()
            f = self._firma(e)
            if f != antes and f == previa and lista(e) and self._items(e):
                return e
            previa = f
        return self._elems()

    def _items(self, e):
        """[(id, título, detalle, tipo, duración, x, y, ancho, alto)] como los informa Sona, sin repetir."""
        vistos = {}
        for tipo, nombre, x, y, an, al in e:
            if tipo not in ("Text", "Group") or not en_cuerpo((tipo, nombre, x, y, an, al)) or y < VISTA[0] or an < 150 or al > 300:
                continue
            if self.tipo == PERFIL and an > 1000 and al > 180:
                continue  # el encabezado del artista
            d = entender(nombre, self.tipo)
            if not d or d[0] == "Library":  # el encabezado de la biblioteca
                continue
            clave = f"{d[0]}|{d[2]}|{d[1]}"
            if clave not in vistos or (an < 600 and al > vistos[clave][8]):  # en Inicio salen dos veces: la portada grande
                vistos[clave] = (clave, *d, x, y, an, al)
        return sorted(vistos.values(), key=lambda i: (i[6], i[5]))

    def _pagina(self, e, vista, titulo=""):
        p = self._leer_pagina(e, vista, titulo)
        for _ in range(3):  # las portadas llegan un poco después
            if sum(bool(i["portada"]) for i in p["items"]) >= len(p["items"]) * 0.8:
                break
            self.dormir(0.4)
            p = self._leer_pagina(e, vista, titulo)
        return p

    def _leer_pagina(self, e, vista, titulo):
        from .sona_video import ALTO
        img = self.v.foto()
        abajo = VISTA[1] + max(0, img.shape[0] - ALTO)
        items = []
        for clave, t, detalle, tipo, dura, x, y, an, al in self._items(e):
            if y < VISTA[0] or al < 30 or y + al * 0.8 > abajo:  # Sona recorta la que queda a medias
                continue
            items.append({"id": clave, "titulo": t, "detalle": detalle, "tipo": tipo, "dura": dura,
                          "portada": guardar_portada(img, caja_portada(x, y, an, al), clave), "donde": [x, y, an, al]})
        todos = self._items(e)
        return {"vista": vista, "titulo": titulo, "items": items, "todo": self.tipo == PERFIL or any(x[1].strip() == "Play All" for x in e),
                "mas": bool(todos) and todos[-1][6] + todos[-1][8] > abajo - 10}

    def inicio(self):
        self._a_inicio()
        self._activar("Home")
        self.tipo, self.pila = "", []
        self.alto = 0
        self.dormir(0.8)
        e = self._elems()
        if not self._items(e):
            e = self._espera_cambio(None)
        return self._pagina(e, "inicio", "Para ti")

    def biblioteca(self):
        self._a_inicio()
        self._activar("Library")
        self.tipo, self.pila = "Playlist", []
        self.alto = 0
        self.dormir(1.6)
        return self._pagina(self._elems(), "biblioteca", "Tu biblioteca")

    def _campo(self):
        from pywinauto.uia_defines import IUIA
        k = IUIA().UIA_dll
        e = IUIA().iuia.ElementFromHandle(self.v.h).FindFirst(
            k.TreeScope_Descendants, IUIA().iuia.CreatePropertyCondition(k.UIA_ControlTypePropertyId, 50004))
        return e.GetCurrentPattern(k.UIA_ValuePatternId).QueryInterface(k.IUIAutomationValuePattern)

    def buscar(self, texto):
        e = self._a_inicio()
        antes = self._firma(e)
        campo = next(x for x in e if x[0] == "Edit")
        self.v.tocar(campo[2] + 250, campo[3] + campo[5] // 2)
        self.dormir(0.3)
        valor = self._campo()
        self.v.tecla(0x23, extendida=True)  # Fin
        for _ in range(len(valor.CurrentValue or "")):
            self.v.tecla(0x08)
        self.v.escribir(texto)
        for _ in range(15):
            if (valor.CurrentValue or "") == texto:
                break
            self.dormir(0.1)
        else:
            raise RuntimeError("Sona no recibió el texto")
        self.v.tecla(0x0D)
        self.alto, self.tipo, self.pila = 0, "", []
        chips = lambda e: any(x[1].strip() == "Songs" and x[3] < 260 for x in e)  # noqa: E731
        for _ in range(20):
            self.dormir(0.2)
            e = self._elems()
            if chips(e) and self._firma(e) != antes:
                break
        self._activar("All", alto=(190, 260))  # Sona recuerda el filtro de la búsqueda anterior
        e = self._espera_cambio(antes, lista=chips)
        return {**self._pagina(e, "buscar", texto), "filtros": list(FILTROS)}

    def filtro(self, cual, texto=""):
        e = self._a_inicio()
        antes = self._firma(e)
        self._activar(FILTROS[cual], alto=(190, 260), falta="Primero busca algo")
        self.alto, self.tipo = 0, DE_FILTRO.get(cual, "")
        return {**self._pagina(self._espera_cambio(antes), "buscar", texto), "filtros": list(FILTROS), "filtro": cual}

    def _nodo(self, item):
        """El elemento de Sona que corresponde a lo que se eligió, esté donde esté."""
        from . import sona_panel
        for e in sona_panel.elementos(self.v, con_nodo=True):
            if en_cuerpo(e) and (d := entender(e[1], self.tipo)) and f"{d[0]}|{d[2]}|{d[1]}" == item["id"]:
                return e
        raise RuntimeError("Eso ya no está en pantalla; búscalo otra vez")

    def abrir(self, item):
        antes = self._firma(self._a_inicio())
        if not (120 <= item["donde"][3] < 180 and self._activar("Go to artist")):  # el mejor resultado trae sus propios botones
            self._aprieta(item)
        self.pila.append(self.tipo)
        self.alto, self.tipo = 0, PERFIL if item["tipo"] == "Artista" else ""
        p = self._pagina(self._espera_cambio(antes, 14), "lista", item["titulo"])
        if not p["items"]:
            self.tipo = self.pila.pop()
            self._activar("Back")  # que Sona y el panel sigan en la misma lista
            raise RuntimeError("Está vacía o Sona no terminó de cargarla; vuelve a abrirla")
        return self._completa(p)

    # --- el menú de Sona, visto desde el escritorio

    def _emergente(self):
        """Lo que hay en el menú o aviso que Sona tenga abierto (el de más arriba); [] si no hay."""
        from . import sona_panel
        e = [x for x in sona_panel.elementos(self.v, con_nodo=True) if x[1].strip()]
        marcos = [x for x in e if x[0] == "Group" and x[1].split("\n")[0] in ("Popup menu", "Alert")]
        if not marcos:
            return []
        _, _, x, y, an, al, *_ = m = marcos[-1]
        return [q for q in e if q is not m and q[2] >= x and q[3] >= y and q[2] + q[4] <= x + an and q[3] + q[5] <= y + al]

    def _pagina_menu(self, e, titulo):
        """Para Moon: cada botón de ese menú, con su nombre de Sona como id."""
        letrero = "" if any(x[1] in ("Play next", "Add to queue") for x in e) else next((x[1] for x in e if x[0] == "Text"), "")
        return {"vista": "menu", "titulo": titulo, "nota": OPCIONES.get(letrero, letrero), "todo": False, "mas": False,
                "items": [{"id": x[1], "titulo": OPCIONES.get(x[1], " · ".join(x[1].split("\n"))), "tipo": "", "detalle": "", "dura": "", "portada": ""}
                          for x in e if x[0] in ("Button", "CheckBox", "ListItem") and x[1] not in ("Cancel", "Create", "Choose cover")]}

    def _abre_menu(self, item):
        n = self._nodo(item)
        self.v.derecho(n[2] + n[4] // 2, n[3] + n[5] // 2)
        for _ in range(12):
            self.dormir(0.2)
            if e := self._emergente():
                return e
        raise RuntimeError("Sona no abrió sus opciones; inténtalo otra vez")

    def menu(self, item):
        self.cerrar_menu()
        self._a_inicio()
        try:
            abajo = not VISTA[0] <= (n := self._nodo(item))[3] + n[5] / 2 <= VISTA[1]
        except RuntimeError:
            if not self.alto:
                raise
            abajo = True
        if abajo:
            with self._alta(max(self.alto, 3400)):
                self.dormir(1.2)
                e = self._abre_menu(item)
        else:
            e = self._abre_menu(item)
        self.titulo_menu = item["titulo"]
        return self._pagina_menu(e, item["titulo"])

    def opcion(self, nombre):
        """Aprieta esa opción de Sona. Devuelve lo que sigue (otro menú o la página a la que llevó) o None si ya quedó."""
        from . import sona_panel
        e = self._emergente()
        if not (boton := next((x for x in e if x[1] == nombre), None)):
            raise RuntimeError("Ese menú ya se cerró; ábrelo otra vez")
        antes, habia = self._firma(self._elems()), [x[1] for x in e]
        sona_panel.activar(boton[6])
        if re.match(r"(open|go to|view)\b", nombre, re.I):
            self.pila.append(self.tipo)
            self.alto, self.tipo = 0, PERFIL if "artist" in nombre.lower() else ""
            return self._completa(self._pagina(self._espera_cambio(antes, 12), "lista", ""))
        for _ in range(8):
            self.dormir(0.25)
            e = self._emergente()
            if not {x[1] for x in e} <= set(habia):  # algo nuevo, no el mismo menú terminando de cerrarse
                self.dormir(0.5)  # las playlists llegan un poco después
                return self._pagina_menu(self._emergente() or e, self.titulo_menu)
        return None

    def cerrar_menu(self):
        for _ in range(3):
            if not self._emergente():
                return
            self.v.tecla(0x1B)
            self.dormir(0.35)

    def crear(self, nombre):
        """Una playlist nueva (privada, como la propone Sona); si se venía de una canción, Sona la mete ahí."""
        from pywinauto.uia_defines import IUIA
        from . import sona_panel
        e = self._emergente()
        if boton := next((x for x in e if x[1] == "New playlist"), None):
            sona_panel.activar(boton[6])
        elif not any(x[0] == "Edit" for x in e):
            self.cerrar_menu()
            self._a_inicio()
            self._activar("New playlist", falta="Sona no enseñó «New playlist»")
        k = IUIA().UIA_dll
        for _ in range(20):
            self.dormir(0.2)
            e = self._emergente()
            if campo := next((x for x in e if x[0] == "Edit"), None):
                break
        else:
            raise RuntimeError("Sona no abrió la playlist nueva")
        self.v.tocar(campo[2] + 60, campo[3] + 28)
        self.dormir(0.2)
        self.v.escribir(nombre)
        valor = campo[6].GetCurrentPattern(k.UIA_ValuePatternId).QueryInterface(k.IUIAutomationValuePattern)
        for _ in range(15):
            if (valor.CurrentValue or "") == nombre:
                break
            self.dormir(0.1)
        else:
            self.cerrar_menu()
            raise RuntimeError("Sona no recibió el nombre")
        self._confirma_playlist(sona_panel)

    def _confirma_playlist(self, sona_panel):
        sona_panel.activar(next(x for x in self._emergente() if x[1] == "Create")[6])
        for _ in range(40):
            self.dormir(0.25)
            if not any(x[0] == "Edit" for x in self._emergente()):
                return
        self.cerrar_menu()
        raise RuntimeError("Sona no confirmó la playlist; revisa tu Biblioteca")

    def _completa(self, p):
        """La página de un artista de una vez: también sus álbumes, sencillos y videos, que están más abajo."""
        if self.tipo != PERFIL or not p["items"]:
            return p
        self.alto = 3400 - TRAMO
        return self.mas(p)

    def tocar(self, item):
        self.v.preparar()
        if 120 <= item["donde"][3] < 180 and self._activar("Play"):
            return
        try:
            self._aprieta(item)
        except RuntimeError:  # la lista de Sona cambió: se busca por su nombre
            quien = re.split(r" [·•] ", item.get("detalle") or "")[0]
            self.continuar((item["titulo"], "" if re.search(r"\d.*(plays|views)$", quien) else quien))

    def todo(self, mezclar=False):
        self._activar("Shuffle" if mezclar else "Play" if self.tipo == PERFIL else "Play All", alto=(0, 990), falta="Abre primero una playlist o un álbum")

    def atras(self):
        e = self._a_inicio()
        antes = self._firma(e)
        self._activar("Back")
        self.alto, self.tipo = 0, self.pila.pop() if self.pila else ""
        e = self._espera_cambio(antes, 4)
        buscando = any(x[1].strip() == "Songs" and 190 < x[3] < 260 for x in e)
        return {**self._completa(self._pagina(e, "buscar" if buscando else "lista" if self.tipo == PERFIL else "inicio")), **({"filtros": list(FILTROS)} if buscando else {})}

    @contextmanager
    def _alta(self, alto):
        """Un momento con la ventana escondida más alta que la pantalla: Sona dibuja la lista completa y no hay que bajarla.
        Con el teclado no: si la lista no tiene el foco, las flechas le bajan el volumen (medido 2026-12-23)."""
        from .sona_video import ALTO, ANCHO
        self.v.u.SetWindowPos(self.v.h, None, self.v.x, 0, ANCHO, alto, 0x14 | 0x400)
        try:
            yield
        finally:
            self.v.u.SetWindowPos(self.v.h, None, self.v.x, 0, ANCHO, ALTO, 0x14)

    def mas(self, pagina):
        """La misma lista con las que siguen."""
        self._a_inicio()
        habia, self.alto = len(self._items(self._elems())), min((self.alto or 1080) + TRAMO, ALTO_MAXIMO)
        with self._alta(self.alto):
            e = self._espera_cambio(None, 4, lista=lambda e: len(self._items(e)) > habia)
            nueva = self._pagina(e, pagina["vista"], pagina["titulo"])
        if len(nueva["items"]) <= len(pagina["items"]):
            return pagina if self.tipo == PERFIL else {**pagina, "mas": False}
        return {**pagina, "items": nueva["items"], "mas": nueva["mas"] and self.alto < ALTO_MAXIMO}

    def _aprieta(self, item):
        """Lo activa esté donde esté; si quedó más abajo de lo que Sona dibuja, con la ventana alta."""
        from . import sona_panel
        try:
            sona_panel.activar(self._nodo(item)[6])
        except RuntimeError:
            if not self.alto:
                raise
            with self._alta(self.alto):
                for _ in range(10):
                    self.dormir(0.3)
                    try:
                        sona_panel.activar(self._nodo(item)[6])
                        break
                    except RuntimeError:
                        pass
                else:
                    raise
                self.dormir(0.3)

    def continuar(self, ultima):
        """Una canción por su nombre (la última que sonó, o una que ya no está en la fila): se busca y se pone."""
        if not ultima:
            raise RuntimeError("Todavía no has escuchado nada aquí")
        p = self.buscar(f"{ultima[0]} {ultima[1]}")
        canciones = [i for i in p["items"] if i["tipo"] in SUENAN]
        if not canciones:
            raise RuntimeError(f"No encontré «{ultima[0]}»")
        igual = [i for i in canciones if i["titulo"].casefold() == ultima[0].casefold()]
        self.tocar((igual or canciones)[0])

    poner = continuar


# ---------------------------------------------------------------- las órdenes

def ultima_cancion():
    """(título, artista) de lo último que sonó en Sona."""
    from . import plataforma_musica
    try:
        historial = json.loads((genero.NORBANNER / "luna_historial_musica.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for e in reversed(historial if isinstance(historial, list) else []):
        if e.get("title") and plataforma_musica.es_sona(e.get("app", "")):
            return e["title"], (e.get("artist") or "").split(" — ")[0].strip()
    return None


def pedir(orden, dato=""):
    """La misma nota que deja Moon, para quien la atiende."""
    escribir(ORDEN, {"n": round(time.time() * 1000), "orden": orden, "dato": dato})


class Explorador:
    """Atiende las órdenes de Moon, una a la vez. `ocupado` = hay una ventana buscando: que nadie más la toque."""

    def __init__(self, manos, suena=None, dormir=time.sleep):
        self.manos, self.dormir = manos, dormir
        self.suena = suena or (lambda: None)
        self.ocupado = threading.Event()
        self.pagina, self.perfiles, self.debajo = {"vista": "", "titulo": "", "items": []}, [], None
        o = leer_json(ORDEN)
        # La orden que hizo falta para arrancar esto todavía vale; una vieja, no.
        self.n = None if time.time() * 1000 - (o.get("n") or 0) < 30_000 else o.get("n")
        self.publicar("listo")

    def publicar(self, estado, mensaje=""):
        from . import plataforma_musica
        ultima = ultima_cancion()
        escribir(ESTADO, {"plataforma": "sona", "plataformas": plataforma_musica.lista(), "estado": estado, "mensaje": mensaje,
                          "n": self.n, "ultima": " · ".join(x for x in ultima if x) if ultima else "", **self.pagina})

    def paso(self):
        """Atiende lo que haya pedido Moon."""
        o = leer_json(ORDEN)
        if not o or o.get("n") == self.n:
            return None
        self.n = o.get("n")
        orden, dato = str(o.get("orden", "")), str(o.get("dato", ""))
        if orden == "cerrar":
            try:
                self._quita_menu()
            except Exception:  # noqa: BLE001 - Sona cerrándose
                pass
            self.ocupado.clear()
            return None
        self.ocupado.set()
        self.publicar("cargando")
        try:
            aviso = self._hacer(orden, dato)
            self.publicar("listo", aviso or "")
        except Exception as e:  # noqa: BLE001 - se dice en el panel y queda como error para Ollama
            from . import sona_salud
            sona_salud.anotar("explorar", False, f"{orden}: {e}")
            self.publicar("error", str(e) if isinstance(e, RuntimeError) else "No se pudo; inténtalo otra vez")
        return None

    def _quita_menu(self):
        if self.debajo:
            self.pagina, self.debajo = self.debajo, None
            self.manos.cerrar_menu()

    def _sono(self, antes, limite=10.0, pedida=None, cualquiera=False):
        """Espera a que de verdad empiece otra canción (o la misma, si estaba en pausa)."""
        t = 0.0
        while t < limite:
            p = self.suena()
            if p and (p != antes or p[0] == pedida or (cualquiera and t >= 2.5)):  # tocar la que ya suena no es un fallo
                self.ocupado.clear()
                return
            self.dormir(0.25)
            t += 0.25
        raise RuntimeError("No empezó a sonar; inténtalo otra vez")

    def _menu(self, orden, dato):
        """Las opciones de una canción son las de Sona: Moon las enseña y Sona las hace."""
        m = self.manos
        if orden == "menu":
            self._quita_menu()
            item = next((i for i in self.pagina["items"] if i["id"] == dato), None)
            if not item:
                raise RuntimeError("Eso ya no está en la lista")
            self.pagina, self.debajo = m.menu(item), self.pagina
            return ""
        debajo = self.debajo or self.pagina
        if orden == "crear":
            m.crear(dato.strip()[:100])
            self.pagina, self.debajo = debajo, None
            if debajo.get("vista") == "biblioteca":
                self.pagina = m.biblioteca()
            return f"Playlist «{dato.strip()[:100]}» creada"
        sigue = m.opcion(dato)
        if sigue and sigue["vista"] == "menu":
            self.pagina, self.debajo = sigue, debajo
            return ""
        self.pagina, self.debajo = sigue or debajo, None
        if sigue:
            self.perfiles.append(debajo.get("perfil"))
            return ""
        return "Listo"

    def _hacer(self, orden, dato):
        m = self.manos
        if orden in ("menu", "opcion") or (orden == "crear" and dato.strip()):
            return self._menu(orden, dato)
        if self.debajo:
            self._quita_menu()
            if orden == "atras":
                return ""
        if orden in ("inicio", "biblioteca"):
            self.pagina, self.perfiles = getattr(m, orden)(), []
        elif orden == "buscar" and dato.strip():
            self.pagina, self.perfiles = m.buscar(dato.strip()[:120]), []
        elif orden == "filtro" and dato in FILTROS:
            self.pagina = m.filtro(dato, self.pagina.get("titulo", ""))
        elif orden == "atras":
            perfil = self.perfiles.pop() if self.perfiles else None
            self.pagina = {**m.atras(), **({"perfil": perfil} if perfil else {})}
        elif orden == "mas":
            self.pagina = m.mas(self.pagina)
        elif orden in ("todo", "mezclar", "continuar", "poner"):
            antes, pagina = self.suena(), self.pagina
            if orden == "continuar":
                m.continuar(ultima_cancion())
            elif orden == "poner":
                m.poner(tuple(dato.partition("\t")[::2]))
            else:
                m.todo(orden == "mezclar")
            self.pagina = pagina
            self._sono(antes, cualquiera=orden in ("todo", "mezclar"))  # una mezcla puede empezar por la que ya sonaba
        elif orden == "item":
            item = next((i for i in self.pagina["items"] if i["id"] == dato), None)
            if not item:
                raise RuntimeError("Eso ya no está en la lista")
            if item["tipo"] in SUENAN:
                antes = self.suena()
                m.tocar(item)
                self._sono(antes, pedida=item["titulo"])
            else:
                pagina = m.abrir(item)
                if pagina:
                    self.perfiles.append(self.pagina.get("perfil"))
                    # arriba va su foto, su nombre y qué es
                    self.pagina = {**pagina, "perfil": {k: item.get(k, "") for k in ("titulo", "tipo", "detalle", "portada")}}
