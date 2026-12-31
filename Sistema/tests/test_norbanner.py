"""Norbanner (2026-12-15): ajustes generales, escritorios guardados, deshacer y el widget claude prohibido.
Sin tocar el Norbanner real: shell.json va a una carpeta temporal y no se cierra ni se abre nada."""
import json

import pytest

from luna import herramientas
from luna.herramientas import norbanner, reparar
from luna.nucleo import cargar_config

CFG = cargar_config()


def _w(kind):
    return {"kind": kind, "style": "", "x": 0.1, "y": 0.1, "width": 300.0, "height": 150.0}


BASE = {
    "appearance": {"neonFrame": True},
    "border": {"thickness": 10.0, "rounding": 25.0, "smoothing": 20.0},
    "bar": {"side": "left", "centered": False, "entries": [
        {"id": i, "enabled": True} for i in ("logo", "workspaces", "spacer", "activeWindow", "music", "tray",
                                              "weather", "clock", "statusIcons", "power")]},
    "services": {"weatherLocation": ""},
    "general": {"checkUpdates": False, "autoUpdate": False},
    "desktop": {"icons": True, "arrange": "free", "hoverEffect": "lift", "layoutKey": "1920x1080",
                "widgets": [_w("clock"), _w("music")], "layouts": {"1920x1080": [_w("clock"), _w("music")]},
                "themes": [{"name": "Juego", "arrange": "free", "hoverEffect": "glow", "widgets": [_w("system")]},
                           {"name": "Música", "arrange": "free", "hoverEffect": "lift", "widgets": [_w("lyrics")]},
                           {"name": "Cyber", "arrange": "free", "hoverEffect": "lift", "widgets": [_w("claude")]}]},
}


@pytest.fixture
def nb(tmp_path, monkeypatch):
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "norbanner_fijos.json")
    monkeypatch.setattr(norbanner, "_ruta_parche", lambda: tmp_path / "norbanner_parche.json")
    ruta = tmp_path / "shell.json"
    ruta.write_text(json.dumps(BASE, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", ruta)
    monkeypatch.setattr(norbanner, "cerrar", lambda: None)
    monkeypatch.setattr(norbanner, "abrir", lambda: None)
    monkeypatch.setattr(norbanner, "instalado", lambda: True)
    return ruta


def test_validar_general():
    v = norbanner.validar_general
    assert v({"mostrar": ["apps", "usuario"], "centrada": True}) is None
    assert v({"marco": False, "iconos": False, "widgets": False, "ciudad": "Ciudad de México"}) is None
    assert v({"lado": "abajo"}) is None and v({"ciudad": ""}) is None
    for malo in ({}, {"lado": "centro"}, {"centrada": "si"}, {"mostrar": []}, {"mostrar": ["claude"]},
                 {"widgets": True}, {"ciudad": "a\nb"}, {"otra": 1}):
        assert v(malo), malo


def test_general_solo_apps_centrado_sin_marco():
    d = norbanner.con_general(BASE, {"mostrar": ["apps", "usuario"], "centrada": True, "marco": False,
                                     "iconos": False, "widgets": False, "ciudad": "Ciudad de México"})
    assert [e["id"] for e in d["bar"]["entries"] if e["enabled"]] == ["workspaces", "power"]
    assert d["bar"]["centered"] is True
    assert d["border"]["thickness"] == 0 and d["border"]["rounding"] == 0 and d["appearance"]["neonFrame"] is False
    assert d["desktop"]["icons"] is False
    assert d["desktop"]["widgets"] == [] and d["desktop"]["layouts"] == {"1920x1080": []}
    assert d["services"]["weatherLocation"] == "Ciudad de México"
    assert len(d["desktop"]["themes"]) == 3  # los escritorios guardados no se tocan
    assert BASE["bar"]["centered"] is False  # función pura: no cambia la original


def test_escritorio_y_claude_prohibido(nb):
    assert norbanner.temas() == ["Juego", "Música", "Cyber"]
    assert norbanner.validar_escritorio({"nombre": "juego"}) is None
    assert norbanner.validar_escritorio({"nombre": "musica"}) is None  # sin acento también
    assert "claude" in norbanner.validar_escritorio({"nombre": "Cyber"})
    assert norbanner.validar_escritorio({"nombre": "Oficina"})
    d = norbanner.con_escritorio(norbanner.leer(), "Juego")
    assert [w["kind"] for w in d["desktop"]["widgets"]] == ["system"]
    assert d["desktop"]["layouts"]["1920x1080"] == d["desktop"]["widgets"]
    assert d["desktop"]["hoverEffect"] == "glow"


def test_herramientas_aplican_y_se_deshacen(nb, monkeypatch):
    h = herramientas.HERRAMIENTAS
    assert h["norbanner"]["validar"]({"mostrar": ["apps", "usuario"]}, CFG, {}) is None
    texto, prev = h["norbanner"]["ejecutar"](CFG, {}, mostrar=["apps", "usuario"], centrada=True)
    assert "apps, usuario" in texto
    assert json.loads(nb.read_text(encoding="utf-8"))["bar"]["centered"] is True
    assert h["norbanner"]["deshacer"](CFG, prev)
    assert json.loads(nb.read_text(encoding="utf-8"))["bar"]["centered"] is False
    texto, prev = h["escritorio"]["ejecutar"](CFG, {}, nombre="Juego")
    assert "Juego" in texto and json.loads(nb.read_text(encoding="utf-8"))["desktop"]["widgets"][0]["kind"] == "system"
    assert "norbanner" in herramientas.DOMINIO["diseno"] and "escritorio" in herramientas.DOMINIO["diseno"]


def test_reparar_quita_claude(nb):
    assert norbanner.con_claude(norbanner.leer()) == ["tema Cyber"]
    reparar.reparar(CFG, ["norbanner"])
    assert norbanner.con_claude(norbanner.leer()) == []
    assert "norbanner" in herramientas.CLAVES_REPARAR


def test_ajustes_fijos_en_todos_los_escritorios(nb):
    """2026-12-15: lo que Luna pone queda fijo; el centinela lo regresa si algo lo cambia (widgets aparte)."""
    h = herramientas.HERRAMIENTAS
    assert norbanner.fijos() == {} and norbanner.cambiados(norbanner.leer()) == {}  # sin fijar: nada que sostener
    h["norbanner"]["ejecutar"](CFG, {}, mostrar=["apps", "usuario"], centrada=True, marco=False, iconos=False)
    assert norbanner.fijos()["mostrar"] == ["apps", "usuario"] and norbanner.fijos()["marco"] is False
    h["escritorio"]["ejecutar"](CFG, {}, nombre="Juego")  # cambiar de escritorio no rompe lo fijo
    assert norbanner.cambiados(norbanner.leer()) == {}
    d = norbanner.leer()  # algo (el menú de Norbanner, un preset) lo cambia
    d["bar"]["centered"], d["desktop"]["icons"], d["border"]["thickness"] = False, True, 10.0
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert set(norbanner.cambiados(d)) == {"centrada", "iconos", "marco"}
    reparar.reparar(CFG, ["norbanner"])
    d = norbanner.leer()
    assert norbanner.cambiados(d) == {} and d["bar"]["centered"] is True and d["desktop"]["icons"] is False
    assert [w["kind"] for w in d["desktop"]["widgets"]] == ["system"]  # los widgets del escritorio se quedan
    texto, prev = h["norbanner"]["ejecutar"](CFG, {}, lado="abajo")
    h["norbanner"]["deshacer"](CFG, prev)  # deshacer suelta también lo fijado
    assert norbanner.fijos()["lado"] == "izquierda" and norbanner.cambiados(norbanner.leer()) == {}


def test_sin_fondo_menu_izquierda_usuario_abre_menu(nb, monkeypatch, tmp_path):
    """2026-12-15: solo los óvalos (sin franja), el menú sale por la izquierda y el botón de usuario lo abre."""
    foto = str(tmp_path / "usuario_redondo.png")
    monkeypatch.setattr(norbanner, "_foto_usuario", lambda: foto)
    v = norbanner.validar_general
    assert v({"fondo": False, "menu": "izquierda", "usuario_abre": "menu"}) is None
    for malo in ({"fondo": "no"}, {"menu": "centro"}, {"usuario_abre": "inicio"},
                 {"usuario_abre": "menu", "mostrar": ["logo", "apps"]}):
        assert v(malo), malo
    d = norbanner.con_general(norbanner.leer(), {"mostrar": ["apps", "usuario"]})
    d = norbanner.con_general(d, {"fondo": False, "menu": "izquierda", "usuario_abre": "menu"})
    assert d["appearance"]["transparency"] == {"enabled": True, "base": 0.0}
    assert d["appearance"]["performance"] == "max"  # sin vidrio: si no, la franja sale opaca (difuminada)
    d_vidrio = json.loads(json.dumps(d))
    d_vidrio["appearance"]["performance"] = "balanced"
    assert norbanner.estado(d_vidrio)["fondo"] is True  # con vidrio la franja SÍ se ve
    assert d["launcher"]["side"] == "left"
    assert v({"tema": "claro"}) is None and v({"tema": "azul"})
    claro = norbanner.con_general(d, {"tema": "claro"})
    assert claro["theme"]["mode"] == "light" and norbanner.estado(claro)["tema"] == "claro"
    assert norbanner.estado(d)["tema"] == "oscuro"
    activos = [e["id"] for e in d["bar"]["entries"] if e["enabled"]]
    assert activos == ["workspaces", "logo"] and d["bar"]["logo"] == foto  # la foto abajo, donde estaba el botón
    e = norbanner.estado(d)
    assert e["mostrar"] == ["apps", "usuario"] and e["fondo"] is False and e["usuario_abre"] == "menu"
    d2 = norbanner.con_general(d, {"mostrar": ["apps", "reloj", "usuario"]})  # sigue siendo el logo con la foto
    assert [x["id"] for x in d2["bar"]["entries"] if x["enabled"]] == ["workspaces", "clock", "logo"]
    d3 = norbanner.con_general(d, {"usuario_abre": "sesion", "fondo": True})  # de vuelta a como era
    assert [x["id"] for x in d3["bar"]["entries"] if x["enabled"]] == ["workspaces", "power"]
    assert d3["bar"]["entries"][0]["id"] == "logo" and d3["bar"]["logo"] == ""
    assert d3["appearance"]["transparency"]["enabled"] is False
    # fijo: si algo lo regresa a "sesion", el centinela vuelve a poner la foto que abre el menú
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    norbanner.fijar(d)
    nb.write_text(json.dumps(d3, ensure_ascii=False), encoding="utf-8")
    assert set(norbanner.cambiados(d3)) == {"fondo", "usuario_abre"}
    reparar.reparar(CFG, ["norbanner"])
    assert norbanner.cambiados(norbanner.leer()) == {}


def test_parche_sin_linea(nb, monkeypatch, tmp_path):
    """2026-12-15: Norbanner parchado (sin la línea del borde). Si una actualización lo pisa, Luna lo nota."""
    parche, exe = tmp_path / "parche.exe", tmp_path / "norbanner.exe"
    parche.write_bytes(b"parchado")
    exe.write_bytes(b"original")
    monkeypatch.setattr(norbanner, "PARCHE", parche)
    monkeypatch.setattr(norbanner, "EXE", exe)
    monkeypatch.setattr(norbanner, "_version", lambda p: "0.1.88")
    monkeypatch.setattr(norbanner, "PANEL", tmp_path / "norbanner-settings.exe")
    from luna.herramientas import norbanner_update as nu
    windows = []
    monkeypatch.setattr(nu, "registrar_moon", lambda v, **k: windows.append(v))
    monkeypatch.setattr(nu, "marca_windows", lambda: "")
    d = norbanner.leer()
    assert norbanner.estado(d)["fondo"] and "reemplazó a Moon" in norbanner.sin_parche(d)  # con fondo también se nota
    assert "Claude" not in norbanner.sin_parche(d)
    assert "volví a poner" in norbanner.poner_parche() and exe.read_bytes() == b"parchado"
    assert norbanner.sin_parche(d) is None
    # 2026-12-22: "se descargó tal cual y quitó moon": el original de OTRA versión tampoco se queda
    exe.write_bytes(b"nueva")
    monkeypatch.setattr(norbanner, "_version", lambda p: "0.1.95")
    assert "0.1.95" in norbanner.sin_parche(d) and "actualiza Moon" in norbanner.sin_parche(d)
    assert "volví a poner" in norbanner.poner_parche() and exe.read_bytes() == b"parchado"
    assert windows == ["0.1.88", "0.1.88"]  # Programas e Inicio vuelven a decir Moon
    nuevo = tmp_path / "parche-090.exe"  # actualizar_norbanner guarda el parche nuevo: desde ahí ese es el bueno
    nuevo.write_bytes(b"parchado 090")
    norbanner.guardar_parche(nuevo, "0.1.90")
    assert "volví a poner" in norbanner.poner_parche() and exe.read_bytes() == b"parchado 090"
    assert "norbanner_parche" in herramientas.CLAVES_REPARAR


@pytest.mark.parametrize("general", [{"checkUpdates": True}, {"checkUpdates": False, "autoUpdate": True}, {}, None])
def test_apaga_el_actualizador_del_autor(nb, monkeypatch, general):
    """De fábrica venía encendido: en una PC nueva salía «Actualizar ahora» y bajaba el original."""
    monkeypatch.setattr(norbanner, "es_original", lambda: False)
    monkeypatch.setattr(norbanner, "recargar", lambda d: nb.write_text(json.dumps(d), encoding="utf-8"))
    d = {**norbanner.leer(), "general": general}
    if general is None:
        del d["general"]
    nb.write_text(json.dumps(d), encoding="utf-8")
    assert "actualizador del autor" in norbanner.sin_parche(norbanner.leer())
    assert "apagué" in norbanner.poner_parche()
    assert norbanner.leer()["general"] == {"checkUpdates": False, "autoUpdate": False}
    assert norbanner.sin_parche(norbanner.leer()) is None


def test_hueco_pantalla(nb, monkeypatch, tmp_path):
    """2026-12-15 ("la pantalla completa no me da pantalla completa"): Norbanner había guardado como 'área original'
    una con 50 px apartados a la izquierda y la regresaba en cada reinicio."""
    monitor = (0, 0, 1920, 1080)
    d = {"bar": {"persistent": False}, "border": {"thickness": 0.0}, "general": {"reserveSpace": True}}
    assert "50/2/2/2" in norbanner.hueco_pantalla(d, (monitor, (50, 2, 1918, 1078)))
    assert norbanner.hueco_pantalla(d, (monitor, (1, 1, 1919, 1079))) is None
    assert norbanner.hueco_pantalla({**d, "bar": {"persistent": True}}, (monitor, (50, 2, 1918, 1078))) is None
    assert norbanner.hueco_pantalla({**d, "border": {"thickness": 10.0}}, (monitor, (20, 20, 1900, 1060))) is None
    original = tmp_path / "workarea-original"
    original.write_text("0 0 1920 1080 50 2 1920 1080", encoding="utf-8")
    monkeypatch.setattr(norbanner, "ORIGINAL_AREA", original)
    monkeypatch.setattr(norbanner, "_pantalla", lambda: (monitor, (50, 2, 1918, 1078)))
    puesta = []
    monkeypatch.setattr(norbanner, "_poner_area", puesta.append)
    monkeypatch.setattr(norbanner.time, "sleep", lambda s: None)
    reinicios = []
    monkeypatch.setattr(norbanner, "_autohide_en_registro", lambda: reinicios.append("registro"))
    monkeypatch.setattr(norbanner, "reiniciar_explorador", lambda: reinicios.append("explorador"))
    monkeypatch.setattr(norbanner, "barra_windows_aparta", lambda: False)
    assert "toda la pantalla" in norbanner.quitar_hueco() and reinicios == []  # sin necesidad, no lo reinicia
    assert original.read_text(encoding="utf-8") == "0 0 1920 1080 0 0 1920 1080" and puesta == [monitor]
    monkeypatch.setattr(norbanner, "barra_windows_aparta", lambda: True)  # el Explorador ignora 'ocultar'
    assert "reinicié el Explorador" in norbanner.quitar_hueco() and reinicios == ["registro", "explorador"]
    assert "hueco_pantalla" in herramientas.CLAVES_REPARAR
    from luna import dominios
    assert dominios.clasificar("la pantalla completa no me da pantalla completa, arreglalo") == "diseno"


def test_todo_modificable(nb):
    """2026-12-15 ("haz que todo sea modificable"): cualquier ajuste por su ruta, mismo tipo, y queda fijo."""
    d = norbanner.leer()
    d["bar"]["clock"] = {"showSeconds": False}
    d["launcher"] = {"maxShown": 7, "side": "bottom", "hotkey": "super"}
    d["theme"] = {"mode": "dark", "sourceColor": "#9ccbfb"}
    d["paths"] = {"wallpaperDir": "C:\\x"}
    d["version"] = 1
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    v = norbanner.validar_general
    assert v({"ajustes": {"bar.clock.showSeconds": True, "launcher.maxShown": 10}}) is None
    assert v({"ajustes": {"theme.sourceColor": "#ff00aa", "launcher.hotkey": "alt+space"}}) is None
    for malo in ({"bar.clock.showSeconds": "si"}, {"launcher.maxShown": -1}, {"launcher.maxShown": 2.5},
                 {"launcher.hotkey": "f1"}, {"theme.sourceColor": "rojo"}, {"paths.wallpaperDir": "D:\\"},
                 {"version": 2}, {"bar.logo": "x.png"}, {"no.existe": 1}, {"launcher": {}}):
        assert v({"ajustes": malo}), malo
    lista = norbanner.lista_ajustes()
    assert "launcher: " in lista and "hotkey=super(super|alt+space|ctrl+space|none)" in lista
    assert "paths" not in lista and "version" not in lista
    h = herramientas.HERRAMIENTAS
    h["norbanner"]["ejecutar"](CFG, {}, ajustes={"bar.clock.showSeconds": True})
    assert norbanner.leer()["bar"]["clock"]["showSeconds"] is True
    assert norbanner.fijos()["ajustes"] == {"bar.clock.showSeconds": True}
    h["norbanner"]["ejecutar"](CFG, {}, ajustes={"launcher.maxShown": 9})  # se suma a lo fijo, no lo reemplaza
    assert norbanner.fijos()["ajustes"] == {"bar.clock.showSeconds": True, "launcher.maxShown": 9}
    d = norbanner.leer()
    d["bar"]["clock"]["showSeconds"] = False  # algo lo cambia
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert norbanner.cambiados(d) == {"ajustes": {"bar.clock.showSeconds": True}}
    reparar.reparar(CFG, ["norbanner"])
    assert norbanner.leer()["bar"]["clock"]["showSeconds"] is True


def test_verificador_ve_lo_que_hace_deshacer(nb, monkeypatch):
    """2026-12-15: el verificador rechazó 3 veces "deshaz ... regresa al tema oscuro" porque solo veía 'índice 49'.
    Ahora la nota le dice qué acción se deshace y qué cambia de verdad."""
    from luna.agentes import windows as disenador
    oscuro = norbanner.leer()
    oscuro["theme"] = {"mode": "dark"}
    claro = json.loads(json.dumps(oscuro))
    claro["theme"]["mode"] = "light"
    nb.write_text(json.dumps(claro, ensure_ascii=False), encoding="utf-8")
    hist = [{"fecha": "2026-12-15 20:10", "herramienta": "norbanner", "args": {"tema": "claro"},
             "deshacer": {"config": oscuro}, "resumen": "Norbanner: tema claro.", "deshecho": False}]
    monkeypatch.setattr(disenador.sistema, "historial", lambda: hist)
    monkeypatch.setitem(disenador._ctx, "plan_listo",
                        ("x", {"acciones": [{"herramienta": "deshacer", "args": {"indice": 0}}]}))
    nota = disenador._resultado_deshacer()
    assert "deshacer #0" in nota and "tema claro" in nota and "COMPLETA" in nota
    assert 'tema: "claro" -> "oscuro"' in nota
    monkeypatch.setitem(disenador._ctx, "plan_listo", ("x", {"acciones": []}))
    assert disenador._resultado_deshacer() == ""


def test_ocultar_y_ajustes_anidados(nb):
    """2026-12-15 "quiero que se oculte la barra de tareas": falló 3 veces porque el modelo escribió
    {"bar": {"persistent": false}} y el error con TODA la lista llenó su contexto."""
    d = norbanner.leer()
    d["bar"]["persistent"], d["bar"]["showOnHover"] = True, False
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    v = norbanner.validar_general
    assert v({"ocultar": True}) is None and v({"ocultar": "si"})
    o = norbanner.con_general(d, {"ocultar": True})
    assert o["bar"]["persistent"] is False and o["bar"]["showOnHover"] is True
    assert norbanner.estado(o)["ocultar"] is True and norbanner.estado(d)["ocultar"] is False
    assert v({"ajustes": {"bar": {"persistent": False}}}) is None  # anidado también vale
    assert norbanner.con_general(d, {"ajustes": {"bar": {"persistent": False}}})["bar"]["persistent"] is False
    error = v({"ajustes": {"bar": False}})
    assert "bar.persistent" in error and len(error) < 600  # corto: solo los parecidos


def test_plan_sin_repetidos(nb):
    """2026-12-15: el 9B metió centrada/marco/fondo (ya puestos) junto a ocultar y el verificador lo rechazó."""
    from luna.agentes import windows as disenador
    d = norbanner.con_general(norbanner.leer(), {"centrada": True, "marco": False})
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    plan = {"acciones": [{"herramienta": "norbanner", "args": {
        "ocultar": True, "centrada": True, "marco": False, "lado": "izquierda",
        "ajustes": {"bar": {"centered": True, "persistent": False}}}}]}
    plan = disenador.norbanner_sin_repetidos(plan)
    assert plan["acciones"][0]["args"] == {"ocultar": True, "ajustes": {"bar.persistent": False}}
    vacio = disenador.norbanner_sin_repetidos({"acciones": [{"herramienta": "norbanner", "args": {"centrada": True}}]})
    assert vacio["acciones"] == []


def test_verificador_ve_resultado_norbanner(nb, monkeypatch):
    """2026-12-15: el verificador dijo que 'ocultar' no existe. Ahora ve el cambio calculado y que ya se validó."""
    from luna.agentes import windows as disenador
    d = norbanner.leer()
    d["bar"]["persistent"] = True
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setitem(disenador._ctx, "plan_listo",
                        ("x", {"acciones": [{"herramienta": "norbanner", "args": {"ocultar": True}}]}))
    nota = disenador._resultado_norbanner()
    assert "ocultar: false -> true" in nota and "YA fueron validados" in nota
    assert "centrada" not in nota  # solo lo que cambia
    assert json.loads(disenador.para_verificar("x")) == {"acciones": [{"herramienta": "norbanner",
                                                                       "args": {"ocultar": True}}]}
    assert disenador.para_verificar("otra") == "otra"
    monkeypatch.setitem(disenador._ctx, "plan_listo", ("x", {"acciones": []}))
    assert disenador._resultado_norbanner() == ""


def test_atajo_ocultar_barra(nb):
    """2026-12-15: "quiero que se oculte la barra de tareas" lo resuelve el código, sin el 9B."""
    from luna.agentes import windows as disenador
    d = norbanner.leer()
    d["bar"]["persistent"] = True
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    a = disenador.norbanner_atajo
    for frase in ("quiero que se oculte la barra de tareas", "esconde la barra",
                  "quiero que la barra de tareas se oculte sola y aparezca al pasar el mouse por el borde"):
        assert a(frase)["acciones"] == [{"herramienta": "norbanner", "args": {"ocultar": True}}], frase
    assert "ya está siempre visible" in a("deja la barra siempre visible")
    for nada in ("pon el escritorio de juego", "oculta los iconos del escritorio", "la barra no se oculta",
                 "pon la barra transparente"):
        assert a(nada) is None, nada
    d["bar"]["persistent"] = False
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert a("que ya no se oculte la barra")["acciones"][0]["args"] == {"ocultar": False}
    assert "ya se oculta sola" in a("oculta la barra de tareas")


def test_enrutamiento(nb, monkeypatch):
    from luna.agentes import windows as disenador
    monkeypatch.setattr(disenador, "_hay_panel", lambda: False)
    p = lambda texto: disenador._herr_diseno(texto)
    from luna import dominios
    assert dominios.clasificar("en norbanner haz que el menú de apps muestre 9 resultados") == "diseno"
    assert p("en norbanner haz que el menú de apps muestre 9 resultados") == disenador.HERR_NORBANNER
    assert p("pon el escritorio de juego") == disenador.HERR_ESCRITORIO
    assert p("quita los bordes de la pantalla") == disenador.HERR_NORBANNER
    assert p("en la barra de tareas solo quiero ver las apps abiertas") == disenador.HERR_NORBANNER
    assert p("quita el reloj del escritorio y los iconos de los programas") == disenador.HERR_NORBANNER
    assert p("pon los bordes de las ventanas en azul") == disenador.HERR_BORDES
    monkeypatch.setattr(norbanner, "instalado", lambda: False)  # sin Norbanner: como antes
    assert p("deja la barra de tareas oculta") == disenador.HERR_BARRA


def test_un_solo_boton_en_la_barra(nb):
    """2026-12-22, usuario: "estos dos botones deben ser uno solo". Lo fijado con los dos no los vuelve a separar."""
    d = norbanner.leer()
    d["bar"]["logo"] = "C:/usuario_redondo.png"
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    norbanner.fijar(d, ["bar.entries"])
    dos = norbanner.fijos()["ajustes"]["bar.entries"]
    assert {"logo", "power"} <= {e["id"] for e in dos}
    d["bar"]["entries"] = norbanner._juntas(d["bar"]["entries"])  # así lo guarda Moon
    d["bar"]["userButton"] = {"picture": "power", "click": "menu", "shape": "soft"}
    nb.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert [e["id"] for e in d["bar"]["entries"]].count("power") == 1 and "logo" not in [e["id"] for e in d["bar"]["entries"]]
    assert norbanner.cambiados(d) == {}
    e = norbanner.estado(d)
    assert "usuario" in e["mostrar"] and "logo" not in e["mostrar"] and e["usuario_abre"] == "menu"
    d2 = norbanner.con_general(d, {"mostrar": ["apps"], "usuario_abre": "sesion"})
    assert [x["id"] for x in d2["bar"]["entries"] if x["enabled"]] == ["workspaces"]
    assert d2["bar"]["userButton"] == {"picture": "power", "click": "session", "shape": "soft"}  # el diseño no se toca
    solo_logo = [{"id": "logo", "enabled": True}, {"id": "clock", "enabled": True}, {"id": "power", "enabled": False}]
    assert [e["id"] for e in norbanner._juntas(solo_logo)] == ["power", "clock"]
    assert norbanner._validar_ajustes({"bar.userButton.shape": "square"}, d) is None
    assert norbanner._validar_ajustes({"bar.userButton.shape": "triangulo"}, d)


def test_cambiar_de_escritorio_no_choca_con_lo_fijo(nb):
    """2026-12-31: Limpio traía otro efecto de los iconos, el centinela regresaba el fijo y reiniciaba Moon."""
    d = norbanner.leer()
    norbanner.fijar(d, ["desktop.hoverEffect", "desktop.arrange", "bar.side"])
    assert set(norbanner.fijos()["ajustes"]) == {"bar.side"}
    viejo = norbanner.fijos()  # lo que ya quedó fijo en una PC con la 1.5 tampoco cuenta
    viejo["ajustes"].update({"desktop.hoverEffect": "none", "desktop.arrange": "categories"})
    norbanner._ruta_fijos().write_text(json.dumps(viejo), encoding="utf-8")
    for nombre in norbanner.temas(d):
        assert norbanner.cambiados(norbanner.con_escritorio(d, nombre)) == {}


def test_el_registro_dice_que_ajuste_cambio(nb):
    d = norbanner.leer()
    norbanner.fijar(d, ["border.rounding"])
    d["border"]["rounding"], d["bar"]["centered"] = 3.0, True
    assert norbanner.nombres(norbanner.cambiados(d)) == "centrada, border.rounding"
