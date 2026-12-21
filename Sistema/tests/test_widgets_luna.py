"""Widgets de Luna en el escritorio (2026-12-16): datos, menú de apps, chat de agentes, herramienta y escritorios."""
import json

import pytest
from pathlib import Path
from datetime import date
from types import SimpleNamespace

from luna import apps_menu, chat_agentes, herramientas, widgets_datos
from luna.agentes import windows
from luna.herramientas import widgets_luna as wl

PEDIDO = ("agrega al escritorio graficas de los habitos y para agregar habitos, agrega graficas del sistema Gpu,CPU,"
          "RAM,Los discos,Ventiladores,etc, tambien agrega un chat donde se juntan los agentes incluyendo luna, agrega "
          "un menu de las aplicaciones separado por juegos,internet,redes,etc")


def _config(temas):
    return {"desktop": {"widgets": [], "layouts": {}, "layoutKey": "1920x1080", "arrange": "free",
                        "hoverEffect": "lift", "themes": temas}}


def test_ruta_del_pedido():
    from luna import dominios
    assert dominios.clasificar(PEDIDO) == "diseno"
    assert windows._herr_diseno(PEDIDO) == windows.HERR_WIDGETS
    assert windows._herr_diseno("en norbanner haz que el menú de apps muestre 9 resultados") != windows.HERR_WIDGETS


def test_widgets_no_se_enciman_y_crea_el_escritorio():
    d = _config([{"name": "Home", "widgets": []}])
    nuevo = wl.con_widgets(d, "Home", ["habitos", "sistema", "chat", "apps"])
    ws = nuevo["desktop"]["widgets"]
    assert [w["kind"] for w in ws] == ["luna_habitos", "luna_sistema", "luna_chat", "luna_apps"]
    cajas = [wl._caja(w) for w in ws]
    assert not any(wl._encima(a, b, 0) for i, a in enumerate(cajas) for b in cajas[i + 1:])
    assert all(c[0] + c[2] <= 1920 and c[1] + c[3] <= 1080 for c in cajas)
    otra = wl.con_widgets(d, "Nuevo", ["chat"])
    assert [t["name"] for t in otra["desktop"]["themes"]] == ["Home", "Nuevo"]
    assert wl.validar({"escritorio": "Home", "poner": ["radio"]}, d)
    assert wl.validar({"escritorio": "Home", "poner": ["chat"]}, d) is None


@pytest.mark.parametrize("campo,valor", [("poner", [{}]), ("poner", [["sistema"]]), ("quitar", [None])])
def test_validar_rechaza_elementos_que_no_son_nombres(campo, valor):
    assert "debe ser una lista con nombres" in wl.validar({"escritorio": "Home", campo: valor}, _config([]))


def test_widgets_se_quedan_dentro_del_area_reducida(monkeypatch):
    area = (300, 175)
    monkeypatch.setattr(wl, "pantalla", lambda: area)
    assert "ya no cabe" in wl.validar({"escritorio": "Home", "poner": ["sistema_norbanner"]}, _config([]))
    existentes = [wl._widget("luna_sistema", 0.75, 0.8)]
    assert wl.reacomodar(existentes, area)
    assert wl._caja(existentes[0], area) == (0, 0, 300, 175)
    assert not wl.reacomodar(existentes, area)


def test_columna_central_entre_los_de_las_orillas(monkeypatch):
    """2026-12-16: "el reloj y el clima arriba, abajo el calendario y los ajustes de brillo, sonido y la pestaña de
    los iconos del sistema", en medio de Home (que ya tiene los cuatro de las orillas). Con la barra abajo."""
    monkeypatch.setattr(wl, "pantalla", lambda: (1920.0, 1020.0))  # no depende de dónde esté la barra real
    d = wl.con_widgets(_config([{"name": "Home", "widgets": []}]), "Home", ["habitos", "sistema", "chat", "apps"])
    d = wl.con_widgets(d, "Home", ["reloj", "calendario", "controles"])
    ws = {w["kind"]: wl._caja(w) for w in d["desktop"]["widgets"]}
    assert set(ws) >= {"luna_reloj", "calendar", "luna_control"}
    izquierda = max(ws[k][0] + ws[k][2] for k in ("luna_habitos", "luna_sistema"))
    derecha = min(ws[k][0] for k in ("luna_chat", "luna_apps"))
    for k in ("luna_reloj", "calendar", "luna_control"):
        x, y, w, h = ws[k]
        assert izquierda < x and x + w < derecha  # en la columna del centro
    assert ws["luna_reloj"][1] + ws["luna_reloj"][3] <= ws["calendar"][1]  # el reloj encima del calendario
    assert abs(ws["calendar"][1] + ws["calendar"][3] - ws["luna_control"][1] - ws["luna_control"][3]) < 1  # parejos
    cajas = list(ws.values())
    assert not any(wl._encima(a, b, 0) for i, a in enumerate(cajas) for b in cajas[i + 1:])


def test_con_la_barra_abajo_se_reacomodan():
    """2026-12-16: la barra apareció abajo, el área bajó de 1080 a 1018 px y Sistema tapó el 'Agregar hábito'."""
    d = wl.con_widgets(_config([{"name": "Home", "widgets": []}]), "Home",
                       ["habitos", "sistema", "chat", "apps", "reloj", "calendario", "controles"])
    alto = (1916.0, 1018.0)
    for w in d["desktop"]["widgets"]:  # lo que había: posiciones pensadas para 1080 (Sistema en y=0.4815)
        if w["kind"] == "luna_sistema":
            w.update(y=0.4815, height=540.0)
    assert wl.encimados(d, alto)
    ws = d["desktop"]["widgets"]
    assert wl.reacomodar(ws, alto)
    cajas = [wl._caja(w, alto) for w in ws]
    assert not any(wl._encima(a, b, 0) for i, a in enumerate(cajas) for b in cajas[i + 1:])
    assert all(c[1] + c[3] <= alto[1] for c in cajas)
    assert not wl.encimados({"desktop": {"widgets": ws}}, alto)
    assert "widgets_encimados" in herramientas.CLAVES_REPARAR


def test_pedido_de_widgets_encimados(monkeypatch):
    frase = "los widgets del escritorio quedaron encimados, el de sistema tapa el de habitos"
    monkeypatch.setattr(wl, "encimados", lambda d=None, area=None: "Encimados.")
    plan = windows.fondo_atajo(frase, {})
    assert plan["acciones"] == [{"herramienta": "reparar", "args": {"problemas": ["widgets_encimados"]}}]
    monkeypatch.setattr(wl, "encimados", lambda d=None, area=None: None)
    assert "ninguno se encima" in windows.fondo_atajo(frase, {})
    assert windows.fondo_atajo("pon el escritorio de juego", {}) is None


def test_reloj_al_centro_sin_fondo_y_barra_en_medio_de_abajo():
    """2026-12-16: "el reloj en medio y más grande sin fondo"; abajo la barra en medio, el calendario a su izquierda
    y los controles (verticales) a su derecha."""
    area = (1916.0, 1018.0)
    p = wl.plan(area)
    x, y, w, h = p["luna_reloj"]
    assert abs(x + w / 2 - area[0] / 2) <= 1 and w >= 700
    cal, ctl = p["calendar"], p["luna_control"]
    assert abs((cal[0] + ctl[0] + ctl[2]) / 2 - area[0] / 2) <= 1  # calendario + controles, centrados juntos
    assert ctl[3] > ctl[2]  # vertical
    d = wl.con_widgets(_config([{"name": "Home", "widgets": []}]), "Home", ["reloj"])
    assert d["desktop"]["widgets"][0]["background"] == "none"
    viejo = [{"kind": "luna_reloj", "background": "glass", "x": 0.37, "y": 0.02, "width": 540.0, "height": 210.0,
              "screen": 0}]
    assert wl.reacomodar(viejo, area) and viejo[0]["background"] == "none" and viejo[0]["height"] == float(wl.TAMANOS["luna_reloj"][1])


def test_cuadricula_pareja():
    """2026-12-16: "diseña bien los widgets, se ve un desorden": columnas iguales a la misma distancia de las
    orillas, cortadas a la misma altura y al ras abajo; el reloj en medio de la pantalla."""
    W, H = 1920.0, 1080.0
    p = wl.plan((W, H))
    hab, sis, chat, apps = p["luna_habitos"], p["luna_sistema"], p["luna_chat"], p["luna_apps"]
    assert hab[2] == sis[2] == chat[2] == apps[2]  # mismo ancho
    assert hab[0] == sis[0] and chat[0] == apps[0] and abs(hab[0] - (W - chat[0] - chat[2])) <= 1  # simétricas
    assert hab[1] == apps[1] and sis[1] == chat[1]  # cortadas a la misma altura (el chat abajo, con más alto)
    fondo = {k: c[1] + c[3] for k, c in p.items() if k in ("luna_sistema", "luna_chat", "calendar", "luna_control")}
    assert len(set(fondo.values())) == 1  # todo al ras abajo
    x, y, w, h = p["luna_reloj"]
    assert abs(x + w / 2 - W / 2) <= 1 and abs(y + h / 2 - H / 2) <= 30  # en medio
    cajas = list(p.values())
    assert not any(wl._encima(a, b, 0) for i, a in enumerate(cajas) for b in cajas[i + 1:])
    # Un widget fuera de su lugar (aunque no se encime) vuelve a la cuadrícula.
    ws = [wl._widget(k, *c) for k, c in p.items()]
    for w_ in ws:
        w_.update(x=round(w_["x"] / W, 4), y=round(w_["y"] / H, 4))
    assert not wl.reacomodar(ws, (W, H))
    ws[0]["x"] += 0.05
    assert wl.reacomodar(ws, (W, H)) and abs(ws[0]["x"] * W - p[ws[0]["kind"]][0]) <= 1


MUSICA_PEDIDO = ("continuemos con el diseno del escritorio pasemos al escritorio de musica: minimal abajo, reproductor de "
                 "vidrio, con la letra sincronizada, el visualizador, el reloj y los controles de volumen")


def test_escritorio_musica_vinilo_derecha():
    """Migra el escritorio Música al vinilo lateral con los controles agrupados arriba."""
    assert windows._herr_diseno(MUSICA_PEDIDO) == windows.HERR_WIDGETS
    W, H = 1916.0, 1076.0
    viejo = [{"kind": "music", "style": "vinyl", "background": "glass", "x": 0.04, "y": 0.07, "width": 520.0,
              "height": 210.0, "screen": 0},
             {"kind": "lyrics", "style": "beautiful", "background": "none", "x": 0.04, "y": 0.32, "width": 520.0,
              "height": 320.0, "screen": 0},
             {"kind": "visualizer", "style": "circle", "background": "none", "x": 0.8, "y": 0.08, "width": 240.0,
              "height": 240.0, "screen": 0},
             {"kind": "clock", "style": "digital", "background": "none", "x": 0.78, "y": 0.75, "width": 340.0,
              "height": 160.0, "screen": 0}]
    d = _config([{"name": "Música", "widgets": viejo}, {"name": "Home", "widgets": []}])
    # 2026-12-17 modo disco: el reloj lo dibuja el reproductor (solo sin música), así que se quita el widget.
    args = {"escritorio": "Música", "poner": ["reproductor", "visualizador", "letra", "controles"],
            "quitar": ["reloj_digital", "reloj"]}
    assert wl.validar(args, d) is None
    assert wl.validar({"escritorio": "Home", "poner": ["letra"]}, d)  # la música solo en Música
    assert wl.validar({"escritorio": "Música", "poner": ["chat"]}, d)  # Música queda minimal
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(wl, "pantalla", lambda: (W, H))
    try:
        nuevo = wl.con_widgets(d, "Música", args["poner"], args["quitar"])
    finally:
        mp.undo()
    ws = {w["kind"]: w for w in nuevo["desktop"]["widgets"]}
    assert set(ws) == {"music", "lyrics", "visualizer", "luna_control"}  # sin reloj de Norbanner ni de Luna
    assert ws["music"]["style"] == "luna_disco"  # 2026-12-17: modo disco (el reproductor a pantalla completa)
    # 2026-12-17: "los widgets ponlos en transparente" y la onda "de este estilo" (mármol líquido en semitono)
    assert all(w["background"] == "none" for w in ws.values())
    assert ws["visualizer"]["style"] == "liquido"
    assert ws["lyrics"]["style"] == "luna_genero" and ws["luna_control"]["style"] == "luna_cajon"
    cajas = {k: wl._caja(w, (W, H)) for k, w in ws.items()}
    # 2026-12-17: "el efecto líquido en toda la pantalla": el visualizador es la capa de fondo (primero = detrás)
    vis = cajas.pop("visualizer")
    assert vis == (0.0, 0.0, W, H) and nuevo["desktop"]["widgets"][0]["kind"] == "visualizer"
    # modo disco: el reproductor también ocupa toda la pantalla, justo encima del mármol
    rep = cajas.pop("music")
    assert rep == (0.0, 0.0, W, H) and nuevo["desktop"]["widgets"][1]["kind"] == "music"
    assert next(t for t in nuevo["desktop"]["themes"] if t["name"] == "Música")["hoverEffect"] == "none"
    assert not any(wl._encima(a, b, 0) for i, a in enumerate(cajas.values()) for b in list(cajas.values())[i + 1:])
    let = cajas["lyrics"]
    luna_control = cajas["luna_control"]

    assert abs((luna_control[0] + luna_control[2] / 2) - (W / 2)) <= 1

    assert let[1] + let[3] <= H and let[0] + let[2] <= W
    # Puesto en pantalla, la revisión de encimados usa el plan de Música (no el de Home).
    assert not wl.encimados(nuevo, (W, H))
    # Juego trae su cápsula de música: no se reacomoda con ningún plan.
    juego = {"desktop": {"widgets": [{"kind": "music", "style": "pill", "x": 0.04, "y": 0.88, "width": 360.0,
                                      "height": 84.0, "screen": 0}], "themes": []}}
    assert not wl.encimados(juego, (W, H))


def test_atajo_musica_sin_ia(monkeypatch):
    """El verificador 9B rechazó 6 veces el plan correcto: el código lo arma y quita lo que no se pidió."""
    from luna.herramientas import norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": k, **caja} for k in ("music", "clock", "lyrics")]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    plan = windows.musica_atajo(MUSICA_PEDIDO)
    assert plan["acciones"] == [{"herramienta": "widgets_luna", "args": {
        "escritorio": "Música", "poner": ["reproductor", "visualizador", "letra", "reloj", "controles"],
        "quitar": ["reloj_digital"]}}]
    assert wl.validar(plan["acciones"][0]["args"], d) is None
    assert windows.musica_atajo("pon el escritorio de musica") is None  # solo cambiar de escritorio: otra herramienta
    assert windows.musica_atajo("que las luces se muevan con la musica") is None


ESTILO_PEDIDO = ("los widgets ponlos en transparente y el efecto de ondas de la musica ponlas de este estilo "
                 "[Image #1], el widget de los iconos del sistema no salen todos y no me deja cerrarlos")


def test_atajo_musica_transparente_y_liquido(monkeypatch):
    from luna.herramientas import norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "visualizer", "style": "wave", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    from luna.herramientas import fondo
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    # 2026-12-17: "el efecto liquido en toda la pantalla con los colores del fondo" es de música, no de reparar colores
    assert windows.musica_estilo_atajo("la idea es que el efecto liquido sea en toda la pantalla y que tenga los "
                                       "colores del fondo de pantalla pero en desbancido")
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: "No salen del video.")
    plan = windows.musica_estilo_atajo(ESTILO_PEDIDO)
    assert {"herramienta": "reparar", "args": {"problemas": ["colores_fondo"]}} in plan["acciones"]
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    plan = windows.musica_estilo_atajo(ESTILO_PEDIDO)
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert plan["acciones"][0]["args"] == {"version": "actual"}  # primero el exe que dibuja el líquido
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): True)
    plan = windows.musica_estilo_atajo(ESTILO_PEDIDO)
    assert [a["herramienta"] for a in plan["acciones"]] == ["widgets_luna"]
    assert wl.validar(plan["acciones"][0]["args"], d) is None
    assert windows.musica_estilo_atajo("pon la barra transparente") is None or windows.escritorio_puesto() in (
        "Música", "Musica")


NOTAS_PEDIDO = ("que las luces se vean más fuertes y con más colores que se distingan las ondas tambien hay un error con "
                "msi center y las luces led a hora si quiero que cada color sea una nota musical en este escruitorio "
                "tanto las hondas como las luces led")


def test_atajo_notas_msi_y_leds(monkeypatch):
    from luna import luces
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "visualizer", "style": "liquido", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: n == "Mystic_Light_Service")
    monkeypatch.setattr(luces, "leer_estado", lambda: {"modo": "vivo"})
    plan = windows.musica_estilo_atajo(NOTAS_PEDIDO)
    herr = [a["herramienta"] for a in plan["acciones"]]
    assert herr == ["actualizar_norbanner", "servicios", "luces", "widgets_luna"]
    assert plan["acciones"][1]["args"] == {"servicios": ["Mystic_Light_Service"]}
    assert plan["acciones"][2]["args"] == {"modo": "vivo"}
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)  # ya desactivado: no se repite
    assert "servicios" not in [a["herramienta"] for a in windows.musica_estilo_atajo(NOTAS_PEDIDO)["acciones"]]


def test_atajo_marmol(monkeypatch):
    """2026-12-17: "si cambian los led, hazlas de este estilo [mármol] y con colores del fondo de pantalla"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "visualizer", "style": "liquido", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("si cambian los led, hazlas de este estilo [Image #2] y con colores del fondo "
                                       "de pantalla")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "mármol" in plan["explicacion"]


def test_luces_por_nota(tmp_path):
    """2026-12-17: en el escritorio Música, los LED toman los colores de las notas que suenan (los de la pantalla)."""
    from luna import luces
    f = tmp_path / "luna_notas.txt"
    croma = [0.0] * 12
    croma[9], croma[4] = 1.0, 0.5  # la y mi
    f.write_text("1000 0.5 0.0 " + " ".join(map(str, croma)), encoding="utf-8")
    nivel, golpe, c = luces.leer_notas(f, ahora_ms=1200)
    assert nivel == 0.5 and c[9] == 1.0
    assert luces.leer_notas(f, ahora_ms=5000) is None  # vieja: Norbanner ya no escucha
    pal = luces.paleta_notas(c)
    assert pal[0] == tuple(map(float, luces.COLORES_NOTAS[9])) and pal[1] == tuple(map(float, luces.COLORES_NOTAS[4]))
    assert len(pal) == 4
    import pathlib
    import re
    rs = pathlib.Path(luces.__file__).parent / "norbanner_panel" / "luna_notas.rs"
    rust = [tuple(round(float(x) * 255) for x in m) for m in
            re.findall(r"\((\d\.\d+), (\d\.\d+), (\d\.\d+)\), //", rs.read_text(encoding="utf-8"))]
    assert rust == luces.COLORES_NOTAS  # los mismos colores en la pantalla y en los LED
    shell = tmp_path / "shell.json"
    shell.write_text(json.dumps({"desktop": {"widgets": [{"kind": "visualizer", "style": "liquido"}]}}),
                     encoding="utf-8")
    assert luces.escritorio_musica(shell)
    shell.write_text(json.dumps({"desktop": {"widgets": [{"kind": "luna_chat"}]}}), encoding="utf-8")
    assert not luces.escritorio_musica(shell)


def test_leds_combinan_con_el_fondo(tmp_path):
    """2026-12-17: "las ondas y las luces LED deben combinar con el wallpaper ... para que no esté escaneando
    constantemente": los colores salen UNA vez del cuadro del fondo y las 12 notas son tonos de ellos."""
    from PIL import Image
    from luna import luces
    img = Image.new("RGB", (64, 36), (40, 160, 60))  # fondo verde
    img.paste((20, 90, 30), (0, 0, 32, 36))
    cuadro = tmp_path / "cuadro.jpg"
    img.save(cuadro)
    guardada = tmp_path / "paleta.json"
    pal = luces.paleta_fondo(guardada, cuadro=cuadro)  # no había: la saca una vez y la guarda
    assert pal and len(pal) == 4 and guardada.is_file()
    cuadro.unlink()
    assert luces.paleta_fondo(guardada, cuadro=cuadro) == pal  # luego sale de lo guardado, sin volver a ver la imagen
    notas = luces.notas_del_fondo(pal)
    # 2026-12-17 "los colores de cada nota deben ser diferentes": 12 tonos distintos de la rueda, do = el del fondo.
    import colorsys
    assert len(notas) == 12
    # y luego "los colores deben ser los que están de fondo de pantalla": cada nota = un color del fondo en otra luz.
    tonos_fondo = [colorsys.rgb_to_hls(*(v / 255 for v in c))[0] for c in pal]
    for i, c in enumerate(notas):
        assert abs(colorsys.rgb_to_hls(*(v / 255 for v in c))[0] - tonos_fondo[i % 4]) < 0.01
    assert len({tuple(round(v) for v in c) for c in notas}) == 12  # todas distintas
    assert all(max(c) < 250 and max(c) > 60 for c in notas)  # ni blanco ni negro
    croma = [0.0] * 12
    croma[5] = 1.0
    assert luces.paleta_notas(croma, colores=notas)[0] == notas[5]
    g = luces.degradado_notas(notas[5], notas[9])  # regla del mármol: degradado entre las 2 notas, sin blanco
    assert g[0] == pytest.approx(notas[5], abs=0.01) and g[3] == pytest.approx(notas[9], abs=0.01) and all(min(c) < 250 for c in g)


RELOJ_PEDIDO = ("el relog en todos los escritorios debe ser asi [Image #4], la barra de musica no se debe poder mover y "
                "en un espacio abajo de la line de tiempo ponle el control del volumen, en la parte derecha pon un "
                "widget que se esconda donde este el control de brillo y los iconos del sistema, revisa la letra de "
                "las canciones dependiendo el genero sera el estilo de la letra algo asi [Image #5]")


def test_atajo_reloj_volumen_lateral_y_letra(monkeypatch):
    """2026-12-17: recompila con lo nuevo, acomoda Música y cambia el reloj de Norbanner del Juego por el de Luna."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "visualizer", "style": "liquido", **caja}]},
                 {"name": "Juego", "widgets": [{"kind": "clock", "style": "digital", **caja}]},
                 {"name": "Limpio", "widgets": []}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): "lyrics" not in kinds)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo(RELOJ_PEDIDO)
    acciones = [(a["herramienta"], a["args"].get("escritorio")) for a in plan["acciones"]]
    assert acciones == [("actualizar_norbanner", None), ("widgets_luna", "Juego"), ("widgets_luna", "Música")]
    assert plan["acciones"][1]["args"] == {"escritorio": "Juego", "poner": ["reloj"], "quitar": ["reloj_digital"]}
    assert "iPhone" in plan["explicacion"] and "género" in plan["explicacion"]


def test_parches_de_musica():
    """El visualizador líquido y el menú de la bandeja en el escritorio están en el parche y en luna_widgets.rs."""
    from luna.herramientas import norbanner_update as nu
    assert nu.PARCHES_MUSICA and all(p in nu.PARCHES for p in nu.PARCHES_MUSICA)
    rs = (nu.PANEL_FUENTES / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "pub fn liquido" in rs and wl.MARCAS["visualizer"].decode() in rs
    assert "no salen todos" in rs  # la cuadrícula de iconos


def test_widgets_nuevos_piden_el_norbanner_nuevo(tmp_path):
    exe = tmp_path / "norbanner.exe"
    exe.write_bytes(b"... luna_chat.json ...")
    assert wl.soporta(exe, ["luna_chat"]) and not wl.soporta(exe, ["luna_reloj"])
    exe.write_bytes(b"... luna_chat.json ... Tu monitor no deja cambiar el brillo ...")
    assert wl.soporta(exe, ["luna_reloj", "luna_control", "calendar"])


def test_ruta_de_la_columna_central():
    p = ("a este fondo ocupo que la barra de tareas la pases enmedio del escritorio y el relog y el clima ariva, abajo "
         "pon el calendario y los ajustes de brillo, sonido y la pestana de los iconos del sistema")
    assert windows._herr_diseno(p) == windows.HERR_WIDGETS and "norbanner" in windows.HERR_WIDGETS
    d = _config([{"name": "Home", "widgets": [{"kind": "clock"}]}, {"name": "Juego", "widgets": []}])
    d["desktop"]["widgets"] = [{"kind": "clock"}]
    assert windows.escritorio_puesto(d) == "Home"


def test_renombrar_a_la_vez_y_vaciar():
    """El Limpio se llama Home y el de OBS es el Limpio sin nada (los nombres se cruzan: van a la vez)."""
    d = _config([{"name": "Limpio", "widgets": []}, {"name": "OBS", "widgets": [{"kind": "clock"}]},
                 {"name": "Juego", "widgets": []}])
    args = {"renombrar": {"Limpio": "Home", "OBS": "Limpio"}, "vaciar": ["Limpio"]}
    assert wl.validar_nombres(args, d) is None
    nuevo = wl.con_nombres(d, args["renombrar"], args["vaciar"])
    temas = {t["name"]: t["widgets"] for t in nuevo["desktop"]["themes"]}
    assert set(temas) == {"Home", "Limpio", "Juego"} and temas["Limpio"] == []
    assert wl.validar_nombres({"renombrar": {"Limpio": "Juego"}}, d)  # dos con el mismo nombre
    assert wl.validar_nombres({"renombrar": {"Nada": "X"}}, d)


def test_widgets_conservan_el_norbanner_que_esta_en_uso(tmp_path, monkeypatch):
    import pytest
    from luna.herramientas import norbanner

    exe = tmp_path / "norbanner.exe"
    exe.write_bytes(b"viejo")
    monkeypatch.setattr(norbanner, "EXE", exe)
    guardado = {}
    monkeypatch.setattr(norbanner, "leer", lambda: _config([{"name": "Home", "widgets": []}]))
    monkeypatch.setattr(norbanner, "guardar", lambda d: guardado.update(d))
    monkeypatch.setattr(wl, "_preparar_datos", lambda cfg, poner: None)
    with pytest.raises(RuntimeError, match="todavía no dibuja"):
        wl.ejecutar({}, "Home", ["chat"])
    assert not guardado and exe.read_bytes() == b"viejo"
    exe.write_bytes(b"... luna_chat.json ...")
    wl.ejecutar({}, "Home", ["chat"])
    assert guardado["desktop"]["widgets"][0]["kind"] == "luna_chat"


def test_habitos_semana(monkeypatch, tmp_path):
    from luna import asistente
    cfg = {"asistente": {"carpeta": str(tmp_path)}}
    monkeypatch.setattr(asistente, "carpeta", lambda c: tmp_path)
    asistente.crear_habito(cfg, "Leer")
    hoy = date.today()
    asistente.registrar_habito(cfg, "Leer", "hoy")
    d = widgets_datos.habitos(cfg, hoy)
    assert d["habitos"][0]["nombre"] == "Leer" and d["habitos"][0]["hoy"] and d["habitos"][0]["dias"][-1] == 1
    assert d["semana"][-1] == 1 and len(d["dias"]) == 7 and set(d["accion"]) == {"python", "raiz"}
    # 2026-12-16: "en los hábitos una gráfica por mes, no por semana": un número por día del mes; lo que falta, -1.
    from calendar import monthrange
    assert len(d["mes"]) == monthrange(hoy.year, hoy.month)[1] and d["hoy_dia"] == hoy.day
    assert d["mes"][hoy.day - 1] == 1 and all(v == -1 for v in d["mes"][hoy.day:])
    assert all(v >= 0 for v in d["mes"][:hoy.day]) and d["fecha"] == hoy.isoformat()


def test_ventiladores_en_espanol():
    lhm = {"/lpc/nct/fan/0": ("CPU Fan", 650.0), "/lpc/nct/fan/1": ("Pump Fan", 1400.0),
           "/lpc/nct/fan/2": ("System Fan #2", 0.0), "/amdcpu/0/temperature/2": ("Core (Tctl/Tdie)", 41.0)}
    assert widgets_datos.ventiladores(lhm) == [{"nombre": "CPU", "rpm": 650}, {"nombre": "Bomba", "rpm": 1400}]
    assert widgets_datos.nombre_fan("System Fan #2") == "Gabinete 2"
    assert widgets_datos.temp_cpu(lhm) == 41.0


def test_menu_de_apps(tmp_path, monkeypatch):
    monkeypatch.setattr(apps_menu, "GUARDADAS", tmp_path / "cats.json")
    menu = tmp_path / "menu"
    (menu / "Administrative Tools").mkdir(parents=True)
    for n in ("Discord.lnk", "Brave.lnk", "Uninstall Brave.lnk", "Administrative Tools/Event Viewer.lnk"):
        (menu / n).write_text("x")
    (menu / "Fortnite.url").write_text("[InternetShortcut]\nURL=com.epicgames.launcher://apps/fn?action=launch")
    preguntas = []

    def preguntar(p):
        preguntas.append(p)
        return apps_menu.Clasificacion(items=[apps_menu.Item(n=0, categoria="Internet"),
                                              apps_menu.Item(n=1, categoria="Redes")])
    m = apps_menu.menu({"agentes": {"optimizacion": {"modelo": "x"}}}, preguntar, raices=[menu])
    cats = {c["nombre"]: [a["nombre"] for a in c["apps"]] for c in m["categorias"]}
    assert cats == {"Juegos": ["Fortnite"], "Internet": ["Brave"], "Redes": ["Discord"]}
    assert "Fortnite" not in preguntas[0]  # los juegos por su enlace, sin IA
    apps_menu.menu({}, lambda p: (_ for _ in ()).throw(AssertionError("ya estaban")), raices=[menu])  # sin IA


def test_chat_a_quien_va():
    disp = ["Luna", "Claude Code", "Codex"]
    assert chat_agentes.destinatarios("hola", "Luna", disp) == ["Luna"]
    assert chat_agentes.destinatarios("@codex revisa", "Luna", disp) == ["Codex"]
    assert chat_agentes.destinatarios("hola", "Todos", disp) == disp
    assert chat_agentes.destinatarios("@gemini hola", "Luna", disp) == ["Luna"]  # no instalado
    assert chat_agentes.agentes(lambda c: None) == ["Luna"]  # sin agentes: solo Luna


def test_chat_luna_propone_y_solo_hace_con_si(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_agentes, "HISTORIAL", tmp_path / "h.json")
    monkeypatch.setattr(chat_agentes, "CANDADO", tmp_path / "h.lock")
    monkeypatch.setattr(widgets_datos, "CARPETA", tmp_path)
    monkeypatch.setattr(chat_agentes, "agentes", lambda buscar=None: ["Luna"])
    hechos = []

    def atender(peticion, cfg, confirmar):
        print("Plan: Voy a apagar la telemetría.")
        print("[1/1] telemetria: Apaga la telemetría")
        print("  Argumentos: {}")
        if confirmar():
            hechos.append(peticion)
            return {"respuesta": "Telemetría apagada."}
        return {"respuesta": "cancelado"}

    luna = lambda cfg, h, t: chat_agentes.responder_luna(cfg, h, t, atender=atender)  # noqa: E731
    h = chat_agentes.enviar({}, "apaga la telemetría", luna=luna)
    assert not hechos and "¿Lo hago?" in h["mensajes"][-1]["texto"] and h["pendiente"]
    h = chat_agentes.enviar({}, "sí", luna=luna)
    assert hechos == ["apaga la telemetría"] and h["mensajes"][-1]["texto"] == "Telemetría apagada."
    widget = json.loads((tmp_path / "luna_chat.json").read_text(encoding="utf-8"))
    assert widget["mensajes"][-1]["de"] == "Luna" and widget["escribiendo"] == ""


def test_chat_externo_en_solo_lectura(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_agentes, "CARPETA", tmp_path)
    monkeypatch.setattr(chat_agentes, "_exe", lambda c: f"C:/x/{c}.cmd")
    vistos = []

    def correr(cmd, **k):
        vistos.append(cmd)
        return SimpleNamespace(stdout="Hola, soy Claude.", stderr="", returncode=0)
    h = {"mensajes": [{"de": "Tú", "texto": "hola", "hora": "10:00"}]}
    assert chat_agentes.responder_externo("Claude Code", h, ["Luna"], correr) == "Hola, soy Claude."
    assert "--permission-mode" in vistos[0] and "plan" in vistos[0]
    chat_agentes.responder_externo("Codex", h, ["Luna"], correr)
    assert "read-only" in vistos[1]
    chat_agentes.responder_externo("OpenCode", h, ["Luna"], correr)
    assert "--agent" in vistos[2] and "plan" in vistos[2]


def test_chat_grok_auto_con_respaldo_medio(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_agentes, "CARPETA", tmp_path)
    monkeypatch.setattr(chat_agentes, "_exe", lambda comando: comando)
    assert chat_agentes.agentes(lambda comando: comando == "grok") == ["Luna", "Grok"]
    assert chat_agentes.destinatarios("@grok hola", "Luna", ["Luna", "Grok"]) == ["Grok"]
    comandos = []

    def correr(cmd, **opciones):
        comandos.append(cmd)
        if len(comandos) == 1:
            return SimpleNamespace(stdout="", stderr="Cannot use this model: auto.", returncode=1)
        return SimpleNamespace(stdout="Hola.", stderr="", returncode=0)

    h = {"mensajes": [{"de": "Tú", "texto": "hola"}]}
    assert chat_agentes.responder_externo("Grok", h, ["Luna"], correr) == "Hola."
    assert comandos[0][1:3] == ["--model", "auto"]
    assert comandos[1][1:3] == ["--model", "grok-4.7-medium"]
    assert comandos[0][3:] == comandos[1][3:]
    for cmd in comandos:
        assert cmd[cmd.index("--permission-mode") + 1] == "plan"
        assert cmd[cmd.index("--deny") + 1] == "*"


def test_chat_terminal_separa_comandos_de_la_conversacion(tmp_path, monkeypatch):
    from luna import chat_terminal

    monkeypatch.setattr(chat_agentes, "HISTORIAL", tmp_path / "h.json")
    monkeypatch.setattr(chat_agentes, "CANDADO", tmp_path / "h.lock")
    monkeypatch.setattr(widgets_datos, "CARPETA", tmp_path)
    monkeypatch.setattr(chat_agentes, "agentes", lambda: ["Luna", "Grok"])
    monkeypatch.setattr(chat_agentes, "_exe", lambda nombre: f"{nombre}.exe")
    llamadas = []
    monkeypatch.setattr(chat_terminal, "powershell", lambda orden, cwd: llamadas.append((orden, cwd)) or "Privado")
    monkeypatch.setattr(chat_terminal, "abrir", lambda exe, cwd, args: llamadas.append((exe, cwd, args)))

    chat_agentes.enviar({}, f'/cd "{tmp_path}"')
    h = chat_agentes.enviar({}, "/ps Get-Date | Format-List")
    assert llamadas == [("Get-Date | Format-List", tmp_path)]
    assert h["mensajes"][-1]["texto"] == "Privado"
    assert chat_agentes.conversacion(h) == ""
    monkeypatch.setattr(chat_terminal, "powershell", lambda orden, cwd: "\n".join(map(str, range(10))))
    h = chat_agentes.enviar({}, "/ps 0..9")
    assert h["mensajes"][-1]["texto"].endswith("/salida 2.")
    h = chat_agentes.enviar({}, "/salida 2")
    assert h["mensajes"][-1]["texto"] == "6\n7\n8\n9"
    assert chat_agentes.conversacion(h) == ""
    h = chat_agentes.enviar({}, "/terminal Grok")
    exe, cwd, args = llamadas[-1]
    assert (exe, cwd) == ("grok.exe", tmp_path)
    assert args[:2] == ["--model", "auto"]
    registro = h["registros_terminal"][-1]
    carpeta = tmp_path / "RegistrosChat"
    ruta = carpeta / registro["archivo"]
    assert registro["id"] in args and str(ruta) in args[-1]
    assert ruta.is_file()
    assert h["mensajes"][-1]["texto"] == "Abrí Grok en una terminal con registro TXT."

    monkeypatch.setattr(chat_agentes.chat_registros, "_archivos", lambda *_: [])
    ruta.write_text("Grok: Quedó pendiente revisar el informe.", encoding="utf-8")
    prompts = []

    def siguiente(nombre, h, otros):
        prompts.append(chat_agentes._prompt_externo(nombre, h, otros))
        return "Retomo el informe."

    monkeypatch.setattr(chat_agentes, "agentes", lambda: ["Luna", "Codex", "Grok"])
    chat_agentes.enviar({}, "@codex continúa con el informe", responder_ext=siguiente)
    assert "Quedó pendiente revisar el informe." in prompts[0]
    assert "Privado" not in prompts[0] and "/ps" not in prompts[0]
    assert "Retomo el informe." in (carpeta / "chat-grupal.txt").read_text(encoding="utf-8")


INTERACTUAR_PEDIDO = ("no me deja interactuar con la linea del tiempo y el de volumen, esta muy separado este widget, "
                      "quita esto, aqui debe de decir musica, y no sale la letra de la cancion")


def test_atajo_linea_de_tiempo_y_letra(monkeypatch):
    """2026-12-17: recompila (barras que se arrastran, panel pegado, nombre Música, artista sin el álbum) y
    acomoda Música (reproductor sin su línea de tiempo, franja de 80 px)."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]},
                 {"name": "Limpio", "widgets": []}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo(INTERACTUAR_PEDIDO)
    acciones = [(a["herramienta"], a["args"].get("escritorio")) for a in plan["acciones"]]
    assert acciones == [("actualizar_norbanner", None), ("widgets_luna", "Música")]
    assert "arrastra" in plan["explicacion"] and "Escritorio 1" in plan["explicacion"]


def test_musica_reproductor_sin_su_linea_de_tiempo():
    """La línea de tiempo que se arrastra la dibuja Luna abajo: el reproductor de Música no trae la suya."""
    ws = [wl._widget("music", 0.1, 0.1, nombre="Música")]
    assert ws[0]["parts"] == wl.PARTES_MUSICA["music"] and "progress" not in ws[0]["parts"]
    viejo = [dict(ws[0], parts=[])]
    assert wl.reacomodar(viejo, (1916, 1076), "Música") and viejo[0]["parts"] == wl.PARTES_MUSICA["music"]
    assert wl._widget("music", 0.1, 0.1, nombre="Home")["parts"] == []


def test_parches_barras():
    """Las barras del escritorio se arrastran (desk.rs), la línea de tiempo existe y el artista se separa del álbum."""
    from luna.herramientas import norbanner_update as nu
    assert all(p in nu.PARCHES for p in nu.PARCHES_BARRAS)
    rs = (nu.PANEL_FUENTES / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn deslizando" in rs and "Slider::MediaSeek" in rs and wl.MARCAS["lyrics"].decode() in rs
    assert any("split_once" in nuevo for _, _, nuevo in nu.PARCHES_BARRAS)
    assert nu.ESC_TITULO_VIEJO in nu.MEJORAS
    assert "Juegos" in nu.ESCRITORIOS_RS and "Música" in nu.ESCRITORIOS_RS
    assert "LunaEscritorioNuevo" not in nu.ESCRITORIOS_RS
    assert "Limpio" not in nu.ESCRITORIOS_RS.split("luna_escritorios_draw", 1)[1]


def test_atajo_volumen_boton(monkeypatch):
    """2026-12-17: "que el control de volumen sea un botón": recompila (cápsula que sale al apretar la bocina)."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("tambien as que el control de volumen sea un boton no me des el slider asta "
                                       "que apriete el boton algo asi")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "botón" in plan["explicacion"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "Accion::Volumen" in rs and "VOLUMEN_ABIERTO" in rs


def test_atajo_reproductor_y_vinilo(monkeypatch):
    """2026-12-17: "acomoda bien esta parte, y la lista de canciones ponle este diseño [vinilo]"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("acomoda bien esta parte, y la lista de canciones ponle este diseno")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "vinilo" in plan["explicacion"]
    from luna import dominios
    assert dominios.clasificar("acomoda bien esta parte") == "diseno" if hasattr(dominios, "clasificar") else True


def test_atajo_reproductor_vinilo(monkeypatch):
    """2026-12-17: "a la línea de música ponle un diseño así [dos tarjetas y un vinilo]"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("a la linea de musica ponle un diseno asi adaptado a lo que te e pedido")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "vinilo" in plan["explicacion"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn giro_disco(" in rs and wl.MARCAS["lyrics"].decode() in rs


def test_atajo_lista_arriba_y_portadas(monkeypatch):
    """2026-12-17: "la lista de canciones debe quedar arriba de todo ... a cada canción agrégale su portada"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("la lista de canciones debe quedar arriva de todo, el disco no debe salir del "
                                       "cuadro, a cada cancion agregale su portada y su nombre")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "portada" in plan["explicacion"] and "cola" in plan["explicacion"]


def test_atajo_tarjeta_gif(monkeypatch):
    """2026-12-17: "mejor vamos hacer esto [Player-animation.gif] pero al darle click que salga algo así [vinilo]"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("mejor vamos hacer esto pero al darle click que salga algo asi")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "disco" in plan["explicacion"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn disco(" in rs and "fn con_sombra(" in rs  # 2026-12-17: ahora solo el disco, sin fondos


def test_atajo_solo_el_disco(monkeypatch):
    """2026-12-17: "solo debe salir el disco girando ... al darle clic el disco se hace hacia arriba ... quítale el
    fondo a todo"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("solo debe salir el disco girando y enmedio la portada al darle click el disco "
                                       "se hace hacia arriva, quitale el fondo a todo")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    assert "sin fondo" in plan["explicacion"]


def test_atajo_disco_grande_abajo(monkeypatch):
    """2026-12-17: "el disco debe estar en grande y a la mitad de la parte de abajo"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("el disco debe estar en gande y a la mitad de la parte de abajo")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "let radio = 300.0;" in rs  # modo disco: grande al centro


def test_atajo_canciones_alrededor_del_disco(monkeypatch):
    """2026-12-17: "no sube del todo el disco solo un poco, a su alrededor deben salir las canciones que siguen"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("no sube del todo el disco solo un poco ya que esta grande en su alrededor "
                                       "deben salir las canciones que siguen")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "let orbita = radio + 78.0;" in rs  # (modo disco: el aro de canciones rodea todo el disco)


def test_atajo_mas_canciones(monkeypatch):
    """2026-12-17: "que salgan más canciones a su alrededor del disco": 9 en el arco."""
    from luna.herramientas import fondo, norbanner
    from luna import fila_musica
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("que salgan mas canciones a su alrededor del disco")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn angulo_aro(" in rs and fila_musica.CUANTAS >= 18  # (modo disco: hasta 16 alrededor de todo el disco)


def test_atajo_anteriores_y_siguientes(monkeypatch):
    """2026-12-17: "en medio pon la canción que está, atrás las que ya pasaron, enfrente las que todavía no salen"."""
    from luna.herramientas import fondo, norbanner
    from luna import dominios
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    frase = ("pero enmedio pon la cancion que esta y astras de ella las canciones que ya pasaron enfrente las que "
             "todabia no salen")
    plan = windows.musica_estilo_atajo(frase)
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn recorrido_vinilo(" in rs and "luna_vinilo.txt" in rs and "VK_MEDIA_PREV_TRACK" in rs


def test_atajo_vinilo_bien_ejecutado(monkeypatch):
    """2026-12-17, sobre el vinilo de Codex: "el diseño que hizo está mal / la idea está bien pero la ejecutó mal /
    el disco también está cortado, le dejó un borde / y el reloj no está en medio"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    for frase in ["el diseno que hizo esta mal, la idea esta bien pero la ejecuto mal",
                  "el disco tambien esta cortado le dejo un borde y el relog no esta enmedio"]:
        plan = windows.musica_estilo_atajo(frase)
        assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"], frase
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "Rect::new(cx - etiqueta, cy - etiqueta" in rs and "fn ruta_en_catalogo(" in rs
    assert "ui.pal.surface.with_alpha(0.95)" not in rs and "ui.p.clip(r);\n    ui.p.push_scale" not in rs


def test_musica_modo_disco_plan():
    """2026-12-17 modo disco: el mármol y el reproductor a pantalla completa (en ese orden), sin el widget del reloj."""
    for area in [(1920, 1080), (1916, 1076), (2560, 1440)]:
        p = wl.plan_musica(area)
        assert p["music"] == (0, 0, *area) and p["visualizer"] == (0, 0, *area) and "luna_reloj" not in p
        lx, ly, lw, lh = p["lyrics"]
        assert lx + lw <= area[0] and ly + lh <= area[1]
    ws = [wl._widget("music", 0, 0, 10, 10, nombre="Música"), wl._widget("lyrics", 0, 0, 10, 10, nombre="Música"),
          wl._widget("visualizer", 0, 0, 10, 10, nombre="Música")]
    wl.reacomodar(ws, (1920, 1080), nombre="Música")
    assert [w["kind"] for w in ws][:2] == ["visualizer", "music"] and ws[1]["style"] == "luna_disco"


def test_vinilo_sin_iconos_que_no_existen():
    """La fuente de iconos no trae expand_more (\\u{e5cf}): salía un cuadrito que parecía reloj de arena."""
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "\\u{e5cf}" not in rs


def test_vinilo_controles_con_la_portada(monkeypatch):
    """2026-12-17: "pero está mal puesto esto" (título y botones corridos a la izquierda de la portada)."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("pero esta mal puesto esto")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "Rect::new(cx - ancho / 2.0, y_t, ancho, 24.0)" in rs  # título y botones en la columna de la portada


def test_atajo_flechas(monkeypatch):
    """2026-12-17: "también las flechas arréglalas"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("tambien las flechar arreglalas")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "Accion::GirarVinilo(0)" in rs  # (modo disco: sin flechas, se recorre con la ruedita)


def test_atajo_disco_desliza_a_la_izquierda(monkeypatch):
    """2026-12-17: "la animación del disco ya no debe ser hacia arriba sino salir de la derecha hacia la izquierda"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("la animacion del disco ya no debeser hacia arriva sino salir de la derecha "
                                       "hacia la izquierda")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "let radio = 300.0;" in rs  # modo disco: ya no se desliza; con música va al centro


def test_atajo_medio_disco(monkeypatch):
    """2026-12-17: "pero el disco solo debe asomar la mitad"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("pero el disco solo debe asomar la mitad")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "widgets_luna"]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "let (cx, cy) = r.center();" in rs  # (modo disco: el disco ya no asoma de la orilla)


def test_atajo_notas_distintas_y_titulo_oculto(monkeypatch):
    """2026-12-17: "cuando el disco está oculto no pongas el nombre de la canción, los colores de cada nota deben ser
    diferentes, solo las LED deben tener difuminado"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("cuando el disco esta oculto no pongas el nombre de la cancion, los colores de "
                                       "cada nota deben ser diferentes solo las leds deben tener difuminado")
    nombres = [a["herramienta"] for a in plan["acciones"]]
    assert nombres[0] == "actualizar_norbanner" and nombres[-1] == "widgets_luna"  # (y "luces": toman los colores)
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn color_nota(" in rs and "let objetivo_b = objetivo_a;" in rs


def test_atajo_experiencia_mas_visual(monkeypatch):
    """2026-12-17: "agrégale más cosas a la pantalla para tener una experiencia musical más visual"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("agregale mas cosas a la pantalla para tener una experiencia musical mas visual")
    nombres = [a["herramienta"] for a in plan["acciones"]]
    assert nombres[0] == "actualizar_norbanner" and nombres[-1] == "widgets_luna"
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    # (luego "el disco solo déjale el efecto de slime": sin halo, ecualizador ni chispas)
    assert "fn vinilo_vivo(" not in rs and "fn chispas(" not in rs and "fn disco(" in rs


def test_atajo_colores_del_fondo(monkeypatch):
    """2026-12-17: "los colores deben ser los que están de fondo de pantalla"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("los colores deben ser los que estan de fondo de pantalla")
    nombres = [a["herramienta"] for a in plan["acciones"]]
    assert nombres[0] == "actualizar_norbanner" and nombres[-1] == "widgets_luna"
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn colores_fondo(" in rs and "color_nota(&fondo" in rs


MODO_DISCO = ("cada vez que se reprodusca una cancion de donde sea el disco lo pones a la mitad de pantalla, quitas el "
              "relog, pones del color del albun o el video de la cancion de fondo de pantalla y el disco lo rodeas como "
              "de slime goteando, alrededor del disco pones la letra de la cancion dependiendo del genero, el disco "
              "debe palpitar como corazon y al darle click sale rodeado de las canciones pasadas y de las canciones "
              "que faltan por pasar y  la forma de recorrerlo es con la ruedita del raton y si no se re produce nada "
              "dejas el escritorio como esta a horita, las luces las cambias dependiendo las notas musicales")


def test_atajo_modo_disco(monkeypatch):
    """2026-12-17: el modo disco y "si no se escucha ninguna canción quitas todo menos el disco y abajo el reloj"."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "crystal", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    for frase in [MODO_DISCO, "mejor si no se escucah ninguna cancion quitas todo menos el disco y abajo pones el relog"]:
        plan = windows.musica_estilo_atajo(frase)
        nombres = [a["herramienta"] for a in plan["acciones"]]
        assert nombres[0] == "actualizar_norbanner" and nombres[-1] == "widgets_luna", frase
        assert plan["acciones"][-1]["args"]["quitar"] == ["reloj"]
    assert "luces" in [a["herramienta"] for a in windows.musica_estilo_atajo(MODO_DISCO)["acciones"]]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    for pieza in ["fn zonas_vinilo(", "fn anillo_letra(", "fn album(", "fn musica_activa(",
                  "Accion::GirarVinilo(0)", "Accion::OpcionesVinilo"]:
        assert pieza in rs, pieza
    from luna.herramientas import norbanner_update as nu
    assert any("GirarVinilo(-step)" in nuevo for _, _, nuevo in nu.PARCHES_VINILO)


def test_leds_con_colores_del_album(tmp_path):
    from luna import luces
    f = tmp_path / "luna_paleta_album.txt"
    assert luces.paleta_album(f) is None
    f.write_text("200 10 10;10 200 10;10 10 200;100 100 100", encoding="utf-8")
    assert luces.paleta_album(f)[0] == (200.0, 10.0, 10.0)


ARREGLO_DISCO = ("hay algunos errores el fondo de pantalla debe ser del color del albul o el video pero en pantalla "
                 "completa y las canciones deber rodear todo el disco tambien los botones no funcionan muy bien")


def test_atajo_arreglo_modo_disco(monkeypatch):
    """2026-12-17: fondo del álbum a pantalla completa, canciones en todo el aro y botones con el aro abierto."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "luna_disco", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo(ARREGLO_DISCO)
    assert [a["herramienta"] for a in plan["acciones"]][0] == "actualizar_norbanner"
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    # el fondo cubre la pantalla (no image_fit), la ruedita se registra antes que los botones, el aro da la vuelta
    assert "let lado = r.w.max(r.h);" in rs
    vin = rs[rs.index("fn dibujar_vinilo("):]
    assert vin.index("Accion::GirarVinilo(0)") < vin.index("Action::Media(control)")
    assert "fn angulo_aro(" in rs and "fn titulo_real(" in rs


def test_disco_limpio_y_abre_al_clic(monkeypatch):
    """El disco arranca cerrado, deja la letra visible y abre los controles al hacer clic."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "luna_disco", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("el disco solo dejale el efecto de slime algo asi")
    assert plan["acciones"][0]["herramienta"] == "actualizar_norbanner"
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    vin = rs[rs.index("fn dibujar_vinilo("):]
    assert "fn slime(" not in rs and "brillo_iridiscente(ui" not in vin
    assert vin.index("disco(ui, dx, dy") < vin.index("Accion::OpcionesVinilo") < vin.index("linea_de_tiempo(ui,")
    assert vin.index("    if sonando {") < vin.index("anillo_letra(ui,") < vin.index("    if !opciones {")
    fondo = rs[rs.index("pub fn liquido("):rs.index("fn avisar_ondas(")]
    assert "if !suena_vinilo(ui.state.media.as_ref())" in fondo and "opciones_vinilo()" not in fondo
    assert "FILA_ABIERTA.store(abiertas" in rs


TRES_ARREGLOS = ("la linea del tiempo se traba al adelantar o atrasar no se ve fluido, los colores de las led deben ser "
                 "las mismas que las ondas, falta agregar la letra de lacancion en diferente estilo y ritmo dependiendo "
                 "el genero y cancion")


def test_atajo_tiempo_leds_y_letra(monkeypatch):
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "luna_disco", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    nombres = [a["herramienta"] for a in windows.musica_estilo_atajo(TRES_ARREGLOS)["acciones"]]
    assert nombres[0] == "actualizar_norbanner" and "luces" in nombres
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn tiempo_visto(" in rs and "fn avisar_ondas(" in rs and "luna_color_ondas.txt" in rs
    assert "fn letra_cinetica(" in rs and "let semilla" in rs  # (luego: tipografía de las referencias)


def test_leds_iguales_a_las_ondas(tmp_path):
    from luna import luces
    f = tmp_path / "luna_color_ondas.txt"
    assert luces.leer_ondas(f) is None
    f.write_text("1000 10 10 10;200 0 0;150 50 50;250 200 200", encoding="utf-8")
    ondas = luces.leer_ondas(f, ahora_ms=1200)
    assert ondas[1] == (200.0, 0.0, 0.0)
    assert luces.leds_de_ondas(ondas) == [(200.0, 0.0, 0.0), (150.0, 50.0, 50.0), (200.0, 0.0, 0.0), (250.0, 200.0, 200.0)]
    assert luces.leer_ondas(f, ahora_ms=5000) is None  # vieja: los LED vuelven a lo suyo


def test_atajo_letra_tipografia_y_slime(monkeypatch):
    """2026-12-17: letra como las referencias de Pinterest en 4 lugares alrededor del disco y slime orgánico."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "luna_disco", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    for frase in ["mejora el diseno del slime se ve muy basico aslo como las ondas con curvas",
                  "algo asi me imagino las letras", "tambien usa la parte de arriva y abajo"]:
        assert windows.musica_estilo_atajo(frase)["acciones"][0]["herramienta"] == "actualizar_norbanner", frase
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "fn armar_cartel(" in rs and "fn texto_en_arco(" not in rs
    vin = rs[rs.index("fn dibujar_vinilo("):]
    assert vin.index("disco(ui, dx, dy") < vin.index("anillo_letra(ui,")
    assert "slime(ui," not in vin


def test_atajo_slime_liquido_brillante(monkeypatch):
    """2026-12-17: "el efecto de slime se tiene que ver así" (líquido negro iridiscente con filos de luz)."""
    from luna.herramientas import fondo, norbanner
    caja = {"x": 0.1, "y": 0.1, "width": 100.0, "height": 100.0, "screen": 0}
    d = _config([{"name": "Música", "widgets": [{"kind": "music", "style": "luna_disco", **caja}]}])
    monkeypatch.setattr(norbanner, "leer", lambda: d)
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(wl, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    plan = windows.musica_estilo_atajo("el efecto de slime se tiene que ver asi https://mx.pinterest.com/pin/1/")
    assert plan["acciones"][0]["herramienta"] == "actualizar_norbanner"
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    vin = rs[rs.index("fn dibujar_vinilo("):]
    assert "fn brillo_iridiscente(" not in rs and "const CHORROS: usize" not in rs
    assert "fn zonas_vinilo(" in rs and "ui.click(cola_boton," in vin


def test_reflejos_de_la_luz_de_las_ondas():
    """2026-12-17: "los reflejos deben ser del reflejo que proyecta el efecto de luz"."""
    assert windows._ESTILO_MUSICA.search("los reflejos deben ser del reflejo que proyecta el efecto de luz")
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    letra = rs[rs.index("fn anillo_letra("):rs.index("fn punto_arco_vinilo(")]
    assert "ui.p.arc(cx, cy, radio + 7.0," in letra and "colores_actuales(ui)" in letra
    assert "ui.click(" not in letra and "ui.scroll(" not in letra


def test_salto_directo_y_letra_a_tiempo(monkeypatch, tmp_path):
    """2026-12-17: desfase de letra, saltos que pasan por todas las canciones y calidad del slime."""
    from luna import widgets_accion as wa
    frase = ("el disco sigue teniendo desface de cancion y letra y mejora la calidad del slime, al cambiar cancion "
             "pasa por todas las canciones en lugar de saltarla")
    assert windows._ESTILO_MUSICA.search(frase)
    assert windows._ESTILO_MUSICA.search("lo que me interesa de la letra es que salga justo cuando se escucha")
    renglones = [(["Herbalist", "Alborosie", "Soul Pirate"], "h"), (["Chase The Devil", "Max Romeo & The Upsetters"], "c")]
    assert wa.renglon_de(renglones, "chase the devil", "Max Romeo & The Upsetters — War Ina Babylon") == "c"
    assert wa.renglon_de(renglones, "Otra", "") is None
    # salto callado: mute, siguiente esperando el cambio de canción, y mute otra vez al llegar
    canciones = iter(["Dos", "Tres"])
    actual = {"t": "Uno"}
    teclas = []

    def tecla(c):
        teclas.append(c)
        if c == 0xB0:
            actual["t"] = next(canciones)

    wa.saltar_apple("Tres", "", 2, leer=lambda: actual["t"], tecla=tecla, esperar=0.2)
    assert teclas == [0xAD, 0xB0, 0xB0, 0xAD] and actual["t"] == "Tres"
    teclas.clear()
    wa.saltar_apple("Tres", "", 1, silenciado=True, leer=lambda: "Tres", tecla=teclas.append, esperar=0.1)
    assert teclas == []  # ya estaba ahí y silenciado: no toca nada
    # Una canción homónima de otro artista no confirma el salto.
    assert not wa.saltar_apple("Tres", "Destino", 1, True, leer=lambda: ("Tres", "Otro"),
                              tecla=teclas.append, esperar=0)
    assert teclas == [0xB0]
    rs = (Path(wl.__file__).parent.parent / "norbanner_panel" / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "Accion::SaltarA(salto" in rs and "fn posicion_apple(" in rs and '"posicion_apple"' in rs
    assert "fn saltando(" in rs and "    if sonando {" in rs
    assert "if alfa == 0.0 {" in rs  # la palabra no se ve antes de cantarse


def test_chat_si_aplica_el_plan_mostrado_sin_volver_al_modelo(tmp_path, monkeypatch):
    """2026-12-20: «sí» volvía a preguntar al 9B, salía otro plan y Luna decía «El plan cambió». Ahora se repite
    el plan guardado."""
    monkeypatch.setattr(chat_agentes, "HISTORIAL", tmp_path / "h.json")
    monkeypatch.setattr(chat_agentes, "CANDADO", tmp_path / "h.lock")
    monkeypatch.setattr(widgets_datos, "CARPETA", tmp_path)
    monkeypatch.setattr(chat_agentes, "agentes", lambda buscar=None: ["Luna"])
    hechos, veces = [], []

    def mostrar(args):
        print("Plan: Optimizar para jugar.")
        print("[1/1] ajustes_juego: Optimiza")
        print(f"  Argumentos: {args}")

    def atender(peticion, cfg, confirmar):
        veces.append(peticion)
        mostrar('{"ajustes": ["modo_juego_windows"]}' if len(veces) == 1 else '{"ajustes": ["otro"]}')
        confirmar()
        return {"respuesta": "cancelado", "aprobado": True,
                "plan": {"dominio": "optimizacion", "respuesta": "R1", "peticion": peticion}}

    def repetir(plan, cfg, confirmar):
        assert plan["respuesta"] == "R1"
        mostrar('{"ajustes": ["modo_juego_windows"]}')
        if confirmar():
            hechos.append(plan["respuesta"])
        return {"respuesta": "Listo: modo juego.", "aprobado": True}

    luna = lambda cfg, h, t: chat_agentes.responder_luna(cfg, h, t, atender=atender, repetir=repetir)  # noqa: E731
    chat_agentes.enviar({}, "optimiza para jugar", luna=luna)
    h = chat_agentes.enviar({}, "si", luna=luna)
    assert len(veces) == 1 and hechos == ["R1"] and h["mensajes"][-1]["texto"] == "Listo: modo juego."


def test_repetir_plan_revalida_y_no_aplica_si_ya_no_vale(monkeypatch):
    from luna import cadena
    from luna.agentes import AGENTES

    agente = AGENTES["optimizacion"]
    llamados = []
    monkeypatch.setattr(agente, "prompt", lambda p, c, corr, d: llamados.append(("prompt", p)) or "")
    monkeypatch.setattr(agente, "validar", lambda r, c: "ya no existe esa herramienta")
    monkeypatch.setattr(agente, "entregar", lambda *a, **k: llamados.append("entregar") or "aplicado")
    r = cadena.repetir_plan({"dominio": "optimizacion", "respuesta": "R", "peticion": "pide"}, {}, lambda: True)
    assert not r["aprobado"] and "No se aplicó nada" in r["respuesta"] and "entregar" not in llamados
    monkeypatch.setattr(agente, "validar", lambda r, c: None)
    r = cadena.repetir_plan({"dominio": "optimizacion", "respuesta": "R", "peticion": "pide"}, {}, lambda: True)
    assert r["aprobado"] and r["respuesta"] == "aplicado" and ("prompt", "pide") in llamados
    assert not cadena.repetir_plan({"dominio": "diagnostico", "respuesta": "R"}, {}, lambda: True)["aprobado"]
