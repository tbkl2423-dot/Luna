"""Buscar y elegir música desde el escritorio (2026-12-23), sin tocar Sona ni el navegador."""
import json

import pytest

from luna import explorar_musica as xm, musica_web as mw, plataforma_musica as pm


@pytest.mark.parametrize("nombre, defecto, sale", [
    ("Viento\nSong\nCaifanes • Caifanes\n3:57", "", ("Viento", "Caifanes • Caifanes", "Canción", "3:57")),
    ("3\nAfuera\nCaifanes · El Nervio\n4:49", "", ("Afuera", "Caifanes · El Nervio", "Canción", "4:49")),
    ("Lunes\nPlaylist", "", ("Lunes", "", "Playlist", "")),
    ("CAIFANES EXITOS\nMane • 31M views", "Playlist", ("CAIFANES EXITOS", "Mane • 31M views", "Playlist", "")),
    ("CAIFANES EXITOS\nMane • 31M views", "", None), ("Home", "", None),
])
def test_entiende_lo_que_anuncia_sona(nombre, defecto, sale):
    assert xm.entender(nombre, defecto) == sale


def test_la_fila_de_lo_que_suena_no_es_un_resultado():
    assert not xm.en_cuerpo(("Text", "Afuera\nCaifanes\n4:49", 1360, 197, 520, 58))
    assert xm.en_cuerpo(("Text", "A\nPlaylist", 1123, 543, 412, 60)) and xm.en_cuerpo(("Text", "A\nX • 2 views", 281, 299, 1602, 68))
    assert not xm.en_cuerpo(("Text", "Library", 21, 187, 200, 30))


class Manos:
    def __init__(self):
        self.hizo, self.suena = [], None

    def buscar(self, t):
        self.hizo.append(("buscar", t))
        return {"vista": "buscar", "titulo": t, "items": [{"id": "1", "titulo": "A", "tipo": "Canción"}, {"id": "2", "titulo": "L", "tipo": "Playlist"}]}

    def tocar(self, item):
        self.hizo.append(("tocar", item["id"]))
        self.suena = item["titulo"]

    def abrir(self, item):
        self.hizo.append(("abrir", item["id"]))
        return {"vista": "lista", "titulo": item["titulo"], "items": []}

    def poner(self, cancion):
        self.hizo.append(("poner", cancion))
        self.suena = cancion[0]


@pytest.fixture
def ex(tmp_path, monkeypatch):
    monkeypatch.setattr(xm, "ESTADO", tmp_path / "e.json")
    monkeypatch.setattr(xm, "ORDEN", tmp_path / "o.json")
    monkeypatch.setattr(xm, "ultima_cancion", lambda: ("Eres", "Café"))
    monkeypatch.setattr(pm, "lista", lambda: [{"id": "sona", "nombre": "Sona"}])
    monkeypatch.setattr("luna.sona_salud.anotar", lambda *a: None)
    m, n = Manos(), iter(range(1, 99))
    e = xm.Explorador(m, suena=lambda: m.suena, dormir=lambda s: None)
    e.manda = lambda orden, dato="": (xm.escribir(xm.ORDEN, {"n": next(n), "orden": orden, "dato": dato}), e.paso())[1]
    e.dice = lambda: json.loads(xm.ESTADO.read_text(encoding="utf-8"))
    return e


def test_busca_pone_y_abre(ex):
    ex.manda("buscar", " caifanes ")
    assert ex.dice()["estado"] == "listo" and len(ex.dice()["items"]) == 2 and ex.ocupado.is_set()
    ex.manda("item", "1")
    assert ex.manos.hizo == [("buscar", "caifanes"), ("tocar", "1")] and not ex.ocupado.is_set()  # ya suena: Sona vuelve al video
    ex.manda("item", "2")
    assert ex.manos.hizo[-1] == ("abrir", "2") and ex.dice()["vista"] == "lista"
    ex.paso()
    assert len(ex.manos.hizo) == 3  # la misma orden no se repite


def test_una_que_ya_no_esta_en_la_fila_se_busca_y_se_pone(ex):
    ex.manda("poner", "Eres\tCafé Tacvba")
    assert ex.manos.hizo == [("poner", ("Eres", "Café Tacvba"))] and ex.dice()["estado"] == "listo"


def test_un_fallo_se_dice_y_no_tumba_al_ayudante(ex):
    ex.manda("item", "no-existe")
    assert ex.dice()["estado"] == "error" and "lista" in ex.dice()["mensaje"]
    ex.manos.tocar = lambda item: None  # no empezó a sonar
    ex.manda("buscar", "x")
    ex.manda("item", "1")
    assert "No empezó" in ex.dice()["mensaje"]


def test_cerrar(ex):
    ex.manda("buscar", "x")
    ex.manda("cerrar")
    assert not ex.ocupado.is_set()


def test_lee_los_botones_de_cada_plataforma_y_si_falta_entrar():
    c = {k: p["cancion"] for k, p in mw.PLATAFORMAS.items()}
    assert c["spotify"].match("Reproducir Viento, de Caifanes").groups() == ("Viento", "Caifanes")
    assert c["deezer"].match("Reproducir Wonderwall de Oasis").groups() == ("Wonderwall", "Oasis")
    assert c["apple"].match("Reproducir “Nubes”de Caifanes").groups() == ("Nubes", "Caifanes")
    assert not c["spotify"].match("Reproducir This Is Caifanes")
    assert all(mw.SIN_SESION.match(t) for t in ("Iniciar sesión", "Acceder", "Log in", "Regístrate")) and not mw.SIN_SESION.match("Inicio")


def test_con_cuenta_puesta_no_se_esconde_hasta_cambiarla(monkeypatch):
    web = mw.Web.__new__(mw.Web)
    e = {"sitio": True, "sesion": True}
    monkeypatch.setattr(web, "leer", lambda: [], raising=False)
    monkeypatch.setattr(web, "en_sitio", lambda _: e["sitio"], raising=False)
    monkeypatch.setattr(web, "con_sesion", lambda _=None: e["sesion"], raising=False)
    web.cambiando = True
    assert not web.ya_entro()
    e["sitio"] = False  # la página donde se escribe la cuenta
    assert not web.ya_entro()
    e["sitio"] = True
    assert web.ya_entro()


def test_nunca_se_leen_contrasenas():
    """Las cuentas las pone la persona en la página oficial."""
    for f in ("musica_web", "explorar_musica", "plataforma_musica"):
        codigo = (xm.genero.Path(xm.__file__).with_name(f + ".py")).read_text(encoding="utf-8").lower()
        assert "remote-debugging" not in codigo and "login data" not in codigo and "cookies" not in codigo


def test_lee_el_ano_que_cuenta_apple():
    """2026-12-23: «las estadísticas se deben de ver también de Apple». Solo lo que la página dice, sin mezclar estaciones ni meses."""
    x = lambda tipo, nombre, valor="": (tipo, nombre, 0, 0, 9, 9, None, valor)
    cabeza = lambda t: [x(50026, t), x(50020, t), x(50005, t)]
    e = [x(50003, "Selecciona un año", "2026"), *cabeza("Tus top artistas de 2026"), x(50007, "1Lacrimosa2,097 minutos"), x(50020, "1"),
         x(50005, "Lacrimosa", "https://music.apple.com/mx/artist/lacrimosa/8"), x(50020, "Lacrimosa"), x(50020, "2,097 minutos"),
         *cabeza("Tus top canciones de 2026"), x(50000, "Reproducir 00:00 1 00:00 Siddhartha · 32 reproducciones"), x(50000, "Reproducir 00:00"),
         x(50000, "Reproducir 00:00"), x(50007, "00:00"), x(50020, "00:00"),
         x(50000, "Explícita y Reproducir pockets 7 pockets Explícita hard life · 26 reproducciones"), x(50000, "Explícita y Reproducir pockets"),
         x(50007, "pockets"), x(50020, "pockets"),
         *cabeza("Tus top playlists de 2026"), x(50020, "1"), x(50020, "Favorite Songs"), x(50020, "Yo"), x(50020, "1,050 minutos"),
         *cabeza("Tus top estaciones de 2026"), x(50020, "1"), x(50020, "Metallica"), x(50020, "Estación de radio"), x(50020, "54 minutos"),
         *cabeza("Tus top géneros de 2026")[:2], x(50007, "Metal"), x(50020, "Metal"), x(50007, "Rock"), x(50020, "Rock"),
         *cabeza("Tus top artistas por mes"), x(50005, "MAYO Lacrimosa", "https://music.apple.com/mx/artist/lacrimosa/8"), x(50020, "Lacrimosa")]
    r = mw.repaso_de(e)
    assert r["anio"] == "2026" and r["artistas"] == [["Lacrimosa", 2097]] and r["playlists"] == [["Favorite Songs", 1050]]
    assert r["canciones"] == [["00:00", "Siddhartha", 32], ["pockets", "hard life", 26]] and r["generos"] == ["Metal", "Rock"]
    assert mw.repaso_de([x(50003, "Selecciona un año", "2027")]) == {}


class Ventana:
    """Sona de mentira: solo enseña las canciones que caben en el alto de su ventana."""
    h, x = 1, -2000

    def __init__(self, cuantas):
        from types import SimpleNamespace
        self.alto, self.cuantas, self.altos, self.teclas = 1080, cuantas, [], []
        self.u = SimpleNamespace(SetWindowPos=lambda h, z, x, y, an, al, b: (self.altos.append(al), setattr(self, "alto", al)))

    def tecla(self, *a, **k):
        self.teclas.append(a)

    def foto(self):
        import numpy as np
        return np.zeros((self.alto, 1920, 3), np.uint8)


def test_mas_crece_la_ventana_escondida_sin_tocar_el_volumen(monkeypatch):
    v = Ventana(23)
    m = xm.EnSona(v, dormir=lambda s: None)
    elems = lambda: [("Text", f"{i}\nTema {i}\nX · Y\n3:00", 281, 400 + 58 * i, 1602, 58) for i in range(v.cuantas) if 400 + 58 * i < v.alto - 100]  # noqa: E731
    monkeypatch.setattr(m, "_elems", elems)
    monkeypatch.setattr(m, "_a_inicio", elems)
    monkeypatch.setattr(xm, "guardar_portada", lambda *a: "p.png")
    p = m._pagina(elems(), "lista", "L")
    assert len(p["items"]) < 12 and p["mas"]
    p = m.mas(p)
    assert len(p["items"]) == 23 and not p["mas"] and v.altos[-1] == 1080 and not v.teclas


def test_el_encabezado_de_la_biblioteca_no_es_una_playlist(monkeypatch):
    m = xm.EnSona(Ventana(0), dormir=lambda s: None)
    m.tipo = "Playlist"
    assert m._items([("Group", "Library\nYour saved playlists, liked tracks, and library.\nNew playlist", 281, 196, 1602, 60)]) == []


def test_tocar_la_que_ya_suena_no_es_un_fallo(ex):
    ex.manos.suena = ("A", "X")
    ex.manos.tocar = lambda item: None
    ex.manda("buscar", "x")
    ex.manda("item", "1")
    assert ex.dice()["estado"] == "listo"


def test_abrir_un_artista_trae_su_perfil(ex):
    ex.pagina = {"vista": "buscar", "titulo": "", "items": [{"id": "9", "titulo": "Nirvana", "tipo": "Artista", "detalle": "", "portada": "n.jpg"}]}
    ex.manda("item", "9")
    assert ex.dice()["perfil"] == {"titulo": "Nirvana", "tipo": "Artista", "detalle": "", "portada": "n.jpg"}
    ex.manda("buscar", "x")
    assert "perfil" not in ex.dice()


def test_si_pregunta_al_cerrar_se_le_dice_que_si(monkeypatch):
    """2026-12-23: Edge preguntaba «¿Salir de la aplicación?» y la plataforma anterior seguía tocando escondida."""
    web = mw.Web.__new__(mw.Web)
    abierta = [True]
    web.dormir = lambda s: None
    web.u = type("U", (), {"PostMessageW": lambda *a: None, "IsWindow": lambda self, h: abierta[0]})()
    monkeypatch.setattr(web, "leer", lambda h: [(50032, "¿Salir de la aplicación?", 0, 0, 9, 9, None, ""), (50000, "Salir", 0, 0, 9, 9, "si", "")], raising=False)
    monkeypatch.setattr(web, "pulsar", lambda b: abierta.__setitem__(0, b != "si"), raising=False)
    web._cierra(1)
    assert not abierta[0]


@pytest.mark.parametrize("nombre, sale", [  # medido en la página de Nirvana en Sona, 2026-12-23
    ("1\nSmells Like Teen Spirit\nNirvana · 3.1B plays", ("Smells Like Teen Spirit", "Nirvana · 3.1B plays", "Canción", "")),
    ("Nevermind\n1991", ("Nevermind", "1991", "Álbum", "")), ("In Bloom\nSingle • 2021", ("In Bloom", "2021", "Sencillo", "")),
    ("Come As You Are\nNirvana • 754M views", ("Come As You Are", "Nirvana • 754M views", "Video", "")),
    ("Deftones\n21.6M monthly audience", ("Deftones", "21.6M monthly audience", "Artista", "")),
    ("Misfits\n243K subscribers", ("Misfits", "243K subscribers", "Artista", "")), ("Top Songs", None),
])
def test_entiende_la_pagina_de_un_artista(nombre, sale):
    assert xm.entender(nombre, xm.PERFIL) == sale


def test_volver_de_un_album_regresa_al_perfil_del_artista(ex):
    ex.manos.atras = lambda: {"vista": "lista", "titulo": "", "items": []}
    artista, album = ({"id": i, "titulo": t, "tipo": k, "detalle": "", "portada": ""} for i, t, k in (("1", "Nirvana", "Artista"), ("2", "Nevermind", "Álbum")))
    ex.manos.abrir = lambda item: {"vista": "lista", "titulo": item["titulo"], "items": [album]}
    ex.pagina = {"vista": "buscar", "titulo": "", "items": [artista]}
    ex.manda("item", "1")
    ex.manda("item", "2")
    assert ex.dice()["perfil"]["titulo"] == "Nevermind"
    ex.manda("atras")
    assert ex.dice()["perfil"]["titulo"] == "Nirvana"
    ex.manda("atras")
    assert "perfil" not in ex.dice()


def test_si_la_cancion_ya_no_esta_a_la_vista_se_busca(monkeypatch):
    from types import SimpleNamespace
    m, pedidas = xm.EnSona(SimpleNamespace(preparar=lambda: None), dormir=lambda s: None), []

    def ya_no(item):
        raise RuntimeError("ya no está")
    monkeypatch.setattr(m, "_aprieta", ya_no)
    monkeypatch.setattr(m, "continuar", pedidas.append)
    m.tocar({"titulo": "Lithium", "detalle": "Nirvana · 564M plays", "donde": [0, 0, 9, 68]})
    m.tocar({"titulo": "Love Buzz", "detalle": "33M plays", "donde": [0, 0, 9, 68]})
    assert pedidas == [("Lithium", "Nirvana"), ("Love Buzz", "")]


def test_las_opciones_de_una_cancion_son_las_de_sona(ex):
    """2026-12-23, usuario: «la conexión es entre Moon y Sona». Moon enseña el menú de Sona y Sona hace lo que se toque."""
    hecho = []
    cancion = {"id": "1", "titulo": "Lithium", "tipo": "Canción", "detalle": "", "portada": ""}
    menu = lambda ids: {"vista": "menu", "titulo": "Lithium", "items": [{"id": i} for i in ids]}  # noqa: E731
    ex.manos.menu = lambda item: menu(["Play next", "Save to playlist"])
    ex.manos.opcion = lambda n: hecho.append(n) or (menu(["New playlist"]) if n == "Save to playlist" else None)
    ex.manos.crear = lambda n: hecho.append(("crear", n))
    ex.manos.cerrar_menu = lambda: hecho.append("cerrar")
    ex.pagina = {"vista": "buscar", "titulo": "nirvana", "items": [cancion]}
    ex.manda("menu", "1")
    assert ex.dice()["vista"] == "menu"
    ex.manda("opcion", "Play next")
    assert ex.dice()["vista"] == "buscar" and ex.dice()["mensaje"] == "Listo" and hecho == ["Play next"]
    ex.manda("menu", "1")
    ex.manda("opcion", "Save to playlist")
    assert ex.dice()["items"][0]["id"] == "New playlist"
    ex.manda("crear", "Mi rock")
    assert ex.dice()["vista"] == "buscar" and hecho[-1] == ("crear", "Mi rock") and "Mi rock" in ex.dice()["mensaje"]
    ex.manda("menu", "1")
    ex.manda("atras")
    assert ex.dice()["vista"] == "buscar" and hecho[-1] == "cerrar"


def test_mezclar_puede_empezar_por_la_que_ya_sonaba(ex):
    ex.suena = lambda: ("Lithium", "Nirvana")
    ex.manos.todo = lambda mezclar: None
    ex.pagina = {"vista": "lista", "titulo": "", "items": []}
    ex.manda("mezclar")
    assert ex.dice()["estado"] == "listo"


def test_sona_es_la_unica_que_suena():
    """Usuario: «elimina eso de abrir otro entorno: solo debe estar Sona»."""
    assert pm.es_sona("Sona.exe") and not pm.es_sona("Persona.exe") and not pm.es_sona("MSEdge.music.appl/mx/search.PerfilWeb.Default")
    assert not any(hasattr(mw.Web, x) for x in ("tocar", "buscar", "poner", "continuar", "todo")) and not hasattr(mw, "ciclo")


def test_solo_cuentan_las_listas_que_se_pueden_abrir():
    x = lambda tipo, nombre, url="": (tipo, nombre, 0, 0, 9, 9, nombre, url)  # noqa: E731
    e = [x(mw.BOTON, "Reproducir Gym"), x(mw.ENLACE, "Gym", "https://music.apple.com/mx/library/playlist/p.1"), x(mw.BOTON, "Reproducir Nevermind"),
         x(mw.ENLACE, "Nevermind", "https://music.apple.com/mx/album/x/1"), x(mw.BOTON, "Reproducir “Dumb”de Nirvana"), x(mw.BOTON, "Reproducir")]
    assert [n for n, _ in mw.listas_de(e, mw.PLATAFORMAS["apple"]["cancion"])] == ["Gym"]


class Pagina:
    nombre, cual = "Apple Music", "apple"

    def __init__(self, sesion):
        self.sesion, self.hizo, self.dormir = sesion, [], lambda s: None

    def __getattr__(self, x):
        return lambda *a: self.hizo.append(x)

    def con_sesion(self):
        return self.sesion

    def entrar(self):
        self.hizo.append("entrar")
        self.sesion = True

    def ya_entro(self):
        return self.sesion

    def viva(self):
        return True

    def _biblioteca(self):
        return [("Gym", None), ("Vacía", None)]

    def repaso(self):
        return {"anio": "2026"}

    def inicio(self):
        return [["Rock", ["70"]]]

    def _abre_lista(self, n):
        self.abierta = n
        return True

    def _canciones(self, sigue):
        return [["Dumb", "Nirvana"]] if self.abierta == "Gym" else []


@pytest.mark.parametrize("sesion, cambiar, entra", [(True, False, False), (False, False, True), (True, True, True)])
def test_leer_una_cuenta_deja_sus_listas_y_cierra_la_pagina(tmp_path, monkeypatch, sesion, cambiar, entra):
    monkeypatch.setattr(mw, "CUENTAS", tmp_path / "c.json")
    monkeypatch.setattr(pm, "SESIONES", tmp_path / "s.json")
    p = Pagina(sesion)
    mw.Lectura("apple", cambiar, web=p).run()
    queda = xm.leer_json(mw.CUENTAS)["apple"]
    assert queda.pop("repaso") == {"anio": "2026"} and queda.pop("inicio") == [["Rock", ["70"]]]
    assert queda == {"nombre": "Apple Music", "aviso": "", "listas": [{"nombre": "Gym", "canciones": [["Dumb", "Nirvana"]]}]}
    assert ("entrar" in p.hizo) is entra and p.hizo[-1] == "cerrar" and xm.leer_json(pm.SESIONES) == {"apple": True}


def test_si_la_pagina_falla_se_dice_y_no_se_pierden_las_listas(tmp_path, monkeypatch):
    monkeypatch.setattr(mw, "CUENTAS", tmp_path / "c.json")
    monkeypatch.setattr("luna.sona_salud.anotar", lambda *a: None)
    mw.anotar("apple", listas=[{"nombre": "Gym", "canciones": [["Dumb", "Nirvana"]]}])
    p = Pagina(True)
    p.con_sesion = lambda: 1 / 0
    mw.Lectura("apple", web=p).run()
    d = xm.leer_json(mw.CUENTAS)["apple"]
    assert "no contestó" in d["aviso"] and len(d["listas"]) == 1 and p.hizo[-1] == "cerrar"


def test_inicio_de_apple_trae_los_albumes_de_cada_seccion():
    def x(tipo, nombre, valor=""):
        return (tipo, nombre, 0, 0, 1, 1, None, valor)
    a = "https://music.apple.com/mx/album/"
    e = [x(50026, "Rock"), x(50020, "Rock"), x(50005, "Zoé", "https://music.apple.com/mx/artist/zoe/9"), x(50005, "8.11.14", a + "8-11-14/1443122992"),
         x(50005, "8.11.14 y Zoé", a + "8-11-14/1443122992"), x(50026, "MÁS"), x(50020, "Gym"), x(50005, "Uno", a + "1582283290"),
         x(50026, "Estaciones"), x(50020, "Estaciones"), x(50005, "Estación", "https://music.apple.com/mx/station/ra.1")]
    assert mw.inicio_de(e) == [["Rock", ["1443122992", "1582283290"]]]
    assert mw.inicio_de([]) == []
