"""Los widgets se adaptan al fondo: lo libre se mide y el diseño lo elige el modelo."""
import numpy as np

from luna.herramientas import widgets_fondo as f


def _fotos():
    """Fondo gris liso con un dibujo negro a la derecha y una hoja que se mueve."""
    fotos = np.full((5, f.ALTO, f.ANCHO, 3), 200, np.uint8)
    fotos[:, 20:100, 110:180] = 10
    for i in range(5):
        fotos[i, 50:54, 10 + i * 12:14 + i * 12] = (220, 30, 30)
    return fotos


def _w(kind, x, y, w, h, **mas):
    return {"kind": kind, "x": x, "y": y, "width": w, "height": h, "screen": 0, "tilt": 0.0, "options": {}, **mas}


def test_el_dibujo_cuenta_y_lo_que_vuela_no():
    m = f.mapa(_fotos())
    assert m[60, 140] > 0 and m[52, 24] == 0 and m[5, 5] == 0


def test_se_van_a_lo_libre_sin_encimarse():
    ws = [_w("luna_apps", 0.6, 0.3, 460.0, 450.0), _w("calendar", 0.7, 0.3, 340.0, 370.0)]
    antes, ahora = f.acomodar(ws, f.mapa(_fotos()), (1920, 1080))
    assert ahora == 0 < antes
    a, b = ((w["x"] * 1920, w["y"] * 1080, w["width"], w["height"]) for w in ws)
    assert not f._choca(a, b)


def test_viste_todo_menos_la_musica():
    ws = [_w("clock", 0.4, 0.4, 720.0, 248.0, style="flip", font="Comic Sans MS"), _w("luna_apps", 0.1, 0.1, 460.0, 450.0),
          _w("lyrics", 0.1, 0.1, 700.0, 392.0, font="")]
    f.vestir(ws, {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "stacked", "acabado": "tinta", "esquinas": "rectas"}, (1920, 1080))
    assert (ws[0]["style"], ws[0]["font"], ws[1]["font"], ws[1]["options"]["esquinas"]) == ("stacked", "Impact", "Rubik", "2")
    assert ws[2]["font"] == "" and 0 <= ws[0]["y"] <= 1 - ws[0]["height"] / 1080


def test_ningun_reloj_lleva_caja():
    assert not {"flip", "lcd", "neon"} & set(f.RELOJES)


def test_lo_que_no_queda_a_la_vista_se_guarda_en_la_orilla():
    ws = [_w("clock", 0.1, 0.1, 700.0, 236.0, style="digital", font=""), _w("calendar", 0.7, 0.3, 340.0, 370.0), _w("luna_sistema", 0.1, 0.5, 460.0, 500.0)]
    s = {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "digital", "acabado": "tinta", "esquinas": "rectas",
         "se_ve": {"Home": ["clock", "luna_sistema"]}, "dentro": {"luna_sistema": ["cpu"], "clock": []}}
    f.vestir(ws, s, (1920, 1080), "Home")
    assert [f.guardado(w) for w in ws[:3]] == [False, True, False] and not any(f.oculto(w) for w in ws)
    # Audio, brillo, iconos y música siempre a la mano, en su orilla.
    assert {w["kind"] for w in ws[3:]} == set(f.DE_ORILLA) and all(f.guardado(w) for w in ws[3:])
    assert ws[2]["parts"] == ["cpu"] and ws[0]["parts"] == ["none"]
    antes = ws[1]["x"], ws[1]["y"]
    f.acomodar(ws, f.mapa(_fotos()), (1920, 1080))
    assert (ws[1]["x"], ws[1]["y"]) == antes
    f.vestir(ws, {**s, "se_ve": {"Home": ["calendar"]}}, (1920, 1080), "Home")  # otro diseño la regresa
    assert not f.guardado(ws[1]) and len(ws) == 5


def test_las_pestanas_no_se_enciman():
    ws = [_w(k, 0.5, 0.5, 300.0, 370.0, options={"orilla": "derecha"}) for k in ("a", "b", "c", "d", "e", "f")]
    f.guardar_en_orillas(ws, (1920, 1080))
    lugares = [float(w["options"]["pestana"]) * 10.8 for w in ws]
    assert all(b - a > 90 for a, b in zip(lugares, lugares[1:]))
    assert all(w["x"] * 1920 + 300 <= 1920 and 0 <= w["y"] * 1080 <= 1080 - 370 for w in ws)


def test_la_barra_del_diseno_y_los_cajones_no_comparten_orilla():
    s = {"acabado": "tinta", "motivo_titulo": "ola", "barra_lado": "abajo", "barra_se_ve": "se esconde", "barra_forma": "isla", "barra_fondo": "propio",
         "marco": "fino"}
    a = f.ajustes_de(s)
    assert a["bar.side"] == a["launcher.side"] == "bottom" and a["bar.persistent"] is False and a["bar.look"] == "obra"
    assert a["bar.options"] == {"acabado": "tinta", "motivo_titulo": "ola"} and f.ajustes_de({"acabado": "tinta"}) == {}
    ws = [_w("clock", 0.1, 0.1, 700.0, 236.0, style="digital", font="")]
    f.vestir(ws, {**s, "letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "digital", "esquinas": "rectas", "guardados": "derecha",
                  "se_ve": {"Home": ["clock"]}}, (1920, 1080), "Home")
    assert {w["kind"]: w["options"].get("orilla") for w in ws} == {"clock": None, "luna_control": "derecha", "luna_musica": "arriba"}


def test_los_simbolos_de_un_diseno_se_van_con_el_siguiente():
    ws = [_w("clock", 0.1, 0.1, 700.0, 236.0, style="digital", font="")]
    s = {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "obra", "acabado": "tinta", "esquinas": "suaves", "obra": "X",
         "motivo_titulo": "ola", "motivo_barra": "venas", "motivo_marca": "ojo", "motivo_emblema": "ojo"}
    f.vestir(ws, s, (1920, 1080), "Home")
    assert ws[0]["style"] == "obra" and ws[0]["options"]["motivo_marca"] == "ojo"
    f.vestir(ws, {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "outline", "acabado": "lineas", "esquinas": "suaves"}, (1920, 1080), "Home")
    assert ws[0]["style"] == "outline" and not [k for k in ws[0]["options"] if k.startswith("motivo_")]


def test_cada_propuesta_estrena_y_el_modelo_decide_que_se_oculta(monkeypatch):
    monkeypatch.setattr(f, "_instaladas", lambda: list(f.LETRAS))
    pedidos = []

    def responde(cfg, pide, esquema, foto=None):
        pedidos.append(pide)
        campos = esquema.model_fields
        if "c0" in campos:
            return {k: "sobra" if "calendar" in linea else "indispensable" for k, linea in
                    ((x[2:].split(":")[0], x) for x in pide.splitlines() if x.startswith("- c") and x[3].isdigit())}
        return {k: (c.annotation.__args__[0] if hasattr(c.annotation, "__args__") else "x") for k, c in campos.items()}
    monkeypatch.setattr(f, "_preguntar", responde)
    mirada = {"que_se_ve": "a", "estilo_del_dibujo": "b", "obra": "X", "rasgos": [{"nombre": "n", "que_forma_tiene": "m"}]}
    casa = {"Home": ["clock", "calendar", "luna_apps", "luna_chat"]}
    ya = []
    for o in f.OPCIONES:
        ya.append(f.disenar({}, mirada, o, casa, list(ya)))
    assert len({s["letra"] for s in ya}) == 4 == len({s["letra_del_reloj"] for s in ya})
    assert all("calendar" not in s["se_ve"]["Home"] and "clock" in s["se_ve"]["Home"] for s in ya)
    assert len(ya[2]["se_ve"]["Home"]) == 2 and ya[1]["reloj"] == ya[3]["reloj"] == "obra"
    assert ya[1]["motivo_titulo"] != ya[3]["motivo_titulo"]


def test_poner_necesita_que_la_propuesta_este_lista(monkeypatch, tmp_path):
    from luna.herramientas import norbanner
    monkeypatch.setattr(f, "PROPUESTAS", tmp_path / "p.json")
    monkeypatch.setattr(f, "ADAPTADO", tmp_path / "a.json")
    monkeypatch.setattr(norbanner, "leer", lambda *a: {"desktop": {"liveWallpaper": "x.mp4", "themes": []}})
    assert f.elegida() == "2" and f.poner({}, opcion="3")[1] is None
    f._escribir(f.PROPUESTAS, {"fondo": "otro.mp4", "propuestas": [{"opcion": "3"}]})
    assert f.propuestas()["propuestas"] == []  # las de otro fondo no sirven


def test_lo_que_no_cabe_o_tapa_el_dibujo_se_va_a_la_orilla(monkeypatch):
    monkeypatch.setattr(f, "cuadros", lambda v: _fotos())
    ws = [_w("clock", 0.1, 0.1, 560.0, 190.0, style="digital", font=""), *[_w(k, 0.3, 0.3, 460.0, 500.0) for k in
          ("luna_habitos", "luna_sistema", "luna_chat", "luna_apps", "calendar")]]
    s = {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "digital", "acabado": "tinta", "esquinas": "rectas", "guardados": "derecha",
         "se_ve": {"Home": [w["kind"] for w in ws]}}
    d, _ = f.adaptar({"desktop": {"current": "Home", "widgets": [], "themes": [{"name": "Home", "widgets": ws}]}}, "x", (1920, 1080), s)
    ws = d["desktop"]["themes"][0]["widgets"]
    vista = [w for w in ws if not f.guardado(w)]
    cajas = [(w["x"] * 1920 + 1, w["y"] * 1080 + 1, w["width"] - 2, w["height"] - 2) for w in vista]  # se guardan redondeadas
    assert not any(f._choca(a, b) for i, a in enumerate(cajas) for b in cajas[:i])
    assert vista[0]["kind"] == "clock" and "luna_habitos" in [w["kind"] for w in vista] and any(f.guardado(w) for w in ws)


def test_solo_lo_que_la_persona_movio_a_mano_es_su_gusto(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "GUSTOS", tmp_path / "gustos.json")
    monkeypatch.setattr(f, "ADAPTADO", tmp_path / "adaptado.json")
    from luna.herramientas import norbanner
    monkeypatch.setattr(norbanner, "leer", lambda: {})
    assert f.gustos() == {}  # recién instalada: Ollama decide todo
    d = {"bar": {"persistent": False, "showOnHover": True, "side": "left", "centered": True, "look": ""}, "general": {"reserveSpace": False}}
    assert f.aprender(d, ["bar.persistent"]) == {"barra_se_ve": "se esconde"} == f.gustos()
    s = {"acabado": "tinta", "barra_lado": "izquierda", "barra_se_ve": "se esconde", "barra_forma": "isla", "barra_fondo": "propio", "marco": "fino"}
    f._escribir(f.ADAPTADO, {"diseno": s})
    assert f.aprender(d, ["bar.side"]) == {}  # ese lado lo puso el diseño
    f._escribir(f.GUSTOS, {"barra_lado": "en medio", "otra": 1})
    assert f.gustos() == {}


def test_la_letra_que_no_existe_o_pesa_de_mas_no_se_instala(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    def nada(ruta, tope):
        raise OSError("404")
    monkeypatch.setattr(f, "_bajar", nada)
    assert f.traer_letra("Letra Inventada") is None and f.traer_letra("...") is None
    ficha = 'name: "Grande"\nfonts {\n  name: "Grande"\n  style: "normal"\n  weight: 400\n  filename: "Grande.ttf"\n}\n'
    assert f._archivo_de(ficha) == ("Grande", "Grande.ttf")

    def pesada(ruta, tope):
        if ruta.endswith(".pb"):
            return ficha.encode()
        raise ValueError("pesa demasiado")
    monkeypatch.setattr(f, "_bajar", pesada)
    assert f.traer_letra("Grande") is None and not list(tmp_path.rglob("*.ttf"))


def test_en_juego_nada_se_mueve_solo_y_nadie_tapa_una_cara():
    import numpy as np
    s = {"letra": "Rubik", "letra_del_reloj": "Impact", "reloj": "digital", "acabado": "tinta", "esquinas": "rectas"}
    for nombre, mueve in (("Juego", False), ("Home", True)):
        ws = [_w("luna_sistema", 0.1, 0.1, 340.0, 400.0, options={"mueve": "desvanecer", "velocidad": "30"})]
        f.vestir(ws, s, (1920, 1080), nombre)
        assert ("mueve" in ws[0]["options"]) is mueve
    m = np.zeros((f.ALTO, f.ANCHO), dtype=np.float32)
    m[: f.ALTO // 8, : f.ANCHO // 8] = 6.0
    ws = [_w("clock", 0.6, 0.6, 300.0, 100.0), _w("luna_apps", 0.02, 0.02, 600.0, 500.0), _w("luna_chat", 0.6, 0.02, 300.0, 300.0)]
    assert f._sobra(ws, m, (1920, 1080), True, ["clock", "luna_chat", "luna_apps"])["kind"] == "luna_apps"
    assert f._sobra([ws[0], ws[2]], m, (1920, 1080), True, []) is None


def test_la_pestana_no_pisa_un_widget_que_esta_a_la_vista():
    ws = [_w("luna_sistema", 0.008, 0.46, 470.0, 570.0), _w("luna_control", 0.5, 0.5, 260.0, 370.0, options={"orilla": "izquierda"})]
    f.guardar_en_orillas(ws, (1920, 1080))
    centro = float(ws[1]["options"]["pestana"]) * 10.8
    assert centro + 39 <= 0.46 * 1080


def test_cancelar_en_construir_no_cambia_el_preferido(tmp_path, monkeypatch):
    from luna.herramientas import norbanner
    monkeypatch.setattr(f, "ADAPTADO", tmp_path / "a.json")
    monkeypatch.setattr(f, "PROPUESTAS", tmp_path / "p.json")
    f._escribir(f.PROPUESTAS, {"fondo": "v", "propuestas": [{"opcion": "1", "diseno": {"x": 1}}, {"opcion": "2", "diseno": {"x": 2}}]})
    f._escribir(f.ADAPTADO, {"fondo": "v", "opcion": "1", "diseno": {"x": 1}})  # probó la 1...
    monkeypatch.setattr(norbanner, "leer", lambda: {"bar": {"options": {"diseno": "2"}}})  # ...y canceló
    assert f.elegida() == "2" and f.puesto()["diseno"] == {"x": 2}
    monkeypatch.setattr(norbanner, "leer", lambda: {"bar": {}})
    assert f.elegida() == "1"


def test_sin_marco_no_pone_a_pelear_al_centinela(tmp_path, monkeypatch):
    from luna.herramientas import norbanner
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "fijos.json")
    monkeypatch.setattr(norbanner, "en_obra", lambda ruta=None: False)
    d = {"bar": {"side": "left"}, "border": {"thickness": 0.0}, "desktop": {}, "general": {}, "launcher": {}}
    norbanner.fijar(d, ["border.thickness"])
    d["border"]["thickness"] = 2.0  # lo que Moon guarda
    assert norbanner.cambiados(d) == {}
    d["border"]["thickness"] = 10.0
    assert norbanner.cambiados(d) == {"marco": False, "ajustes": {"border.thickness": 0.0}}


def test_los_gustos_de_la_barra_musical_y_el_estilo_mandan():
    from luna.herramientas import widgets_fondo as w
    assert w.validar_gustos({"musica_lado": "arriba", "musica_fondo": "transparente", "estilo": "artístico tipo Pinterest"}) is None
    assert w.validar_gustos({"musica_lado": "en medio"}) and w.validar_gustos({}) and w.validar_gustos({"color": "rojo"})
    w._escribir(w.GUSTOS, {"musica_lado": "arriba", "estilo": "artístico tipo Pinterest", "barra_lado": "nada"})
    assert w.gustos() == {"musica_lado": "arriba", "estilo": "artístico tipo Pinterest"}
    mirada = {"que_se_ve": "x", "estilo_del_dibujo": "y", "obra": "z", "rasgos": []}
    assert "tipo Pinterest" in w._ve(mirada)
    d = {"letra": "Rubik", "letra_del_reloj": "Rubik", "reloj": "obra", "esquinas": "suaves", "acabado": "tinta", "fondo_de_los_widgets": "propio",
         "se_ve": {"Home": ["clock"]}, "barra_lado": "izquierda", "guardados": "derecha", "musica_lado": "arriba", "musica_fondo": "transparente"}
    suyos = []
    w.vestir(suyos, d, (1920, 1080), "Home")
    barra = next(x for x in suyos if x["kind"] == "luna_musica")
    assert barra["options"]["orilla"] == "arriba" and barra["background"] == "none"
