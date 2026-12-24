"""Motion graphics de la letra según las Favoritas de Apple Music (2026-12-18)."""
import json
import re
from pathlib import Path

from luna import letra_motion as lm

RS = Path(__file__).resolve().parents[1] / "luna" / "norbanner_panel" / "luna_letra_motion.rs"


def test_la_clave_coincide_con_rust():
    assert lm.clave("Can’t Stop") == "cantstop"
    assert lm.clave("Chop Suey!") == "chopsuey"
    assert lm.clave("Ex;Curse Velvet (2026 Ver)") == "excursevelvet2026ver"
    assert lm.artista_limpio("Zoé — MTV Unplugged") == "Zoé"


def test_el_indice_publica_por_titulo_y_artista_y_por_titulo_solo(tmp_path):
    salida = tmp_path / "motion.json"
    ed = {"unravel\ttkfromlingtositesigure": {"video": "u.mp4"}, "noir\tanoufie": {"video": "n.mp4"},
          "noir\totro": {"video": "o.mp4"}}
    d = lm.publicar(ed, salida)
    assert d["ediciones"]["unravel"]["video"] == "u.mp4"  # título solo: no se repite
    assert "noir" not in d["ediciones"]  # se repite: solo con artista
    assert json.loads(salida.read_text(encoding="utf-8")) == d


def test_actualizar_suma_y_no_pierde_las_que_ya_no_se_ven(tmp_path):
    favs, salida = tmp_path / "favoritas.json", tmp_path / "motion.json"
    pedidas = []
    kw = {"genero_de": lambda t, a: "", "ruta_favs": favs, "salida": salida,
          "indice": lambda: {"noir\tanoufie": {"video": "n.mp4"}}, "nuevas_recetas": lambda n, g: pedidas.extend(n)}
    lm.actualizar(lambda: [("Noir", "anoufie")], **kw)
    total, nuevas = lm.actualizar(lambda: [("Echoes", "Pink Floyd"), ("Noir", "anoufie")], **kw)
    assert total == 2 and nuevas == [("Echoes", "Pink Floyd")]
    total, nuevas = lm.actualizar(lambda: None, **kw)  # Apple Music cerrado
    assert total == 2 and nuevas == []
    assert pedidas == [("Noir", "anoufie"), ("Echoes", "Pink Floyd")]  # a las nuevas se les arma receta
    assert json.loads(salida.read_text(encoding="utf-8"))["ediciones"]["noir"]["video"] == "n.mp4"


def test_las_favoritas_ya_no_usan_el_motion_en_vivo_y_las_demas_quedan_igual():
    rs = (RS.parent / "luna_widgets.rs").read_text(encoding="utf-8")
    assert "luna_letra_motion::elegir" not in rs and "luna_letra_motion::dibujar" not in rs
    anillo = rs.split("fn anillo_letra(", 1)[1].split("\n}\n", 1)[0]
    assert "if edit_sonando()" in anillo  # con el edit de fondo no se dibuja otra letra encima
    assert "luna_letra_estilos::dibujar" in anillo  # las demás: el estilo de siempre
    liquido = rs.split("pub fn liquido(", 1)[1].split("\n}\n", 1)[0]
    assert "if edit_sonando()" in liquido  # ni ondas ni oscurecido sobre el edit
    vinilo = rs.split("fn dibujar_vinilo(", 1)[1].split("\n}\n", 1)[0]
    assert "luna_letra_motion::reaccion" in vinilo  # el disco reacciona al edit
    assert "buscar_video(track, fondo)" in rs.split("fn video_musica(", 1)[1].split("\n}\n", 1)[0]
    video = rs.split("fn buscar_video(", 1)[1].split("\n}\n", 1)[0]
    assert "luna_letra_motion::video(" in video


def test_la_marca_del_exe_coincide():
    from luna.herramientas import widgets_luna
    rs = (RS.parent / "luna_widgets.rs").read_text(encoding="utf-8")
    marca = re.search(r'pub const MUSICA2: &str = "(\w+)"', rs).group(1)
    assert widgets_luna.MARCAS["lyrics"] == marca.encode()


def test_solo_cuentan_los_renglones_favoritos():
    assert lm.es_favorita("Pista 1 Black Catcher ビッケブランカ Se agregó a Favoritos 3 minutos")
    assert not lm.es_favorita("Pista 2 Otra Artista Álbum 3 minutos")


PEDIDO_MSI = ("cuando no suena nada de musica conserca el wallpaper que tengo no dejes una pantalla en nehro y hay "
              "un error con las lyces led  creo que biene de MSI Center")


def test_msi_apaga_los_dos_servicios_de_mystic_light(monkeypatch):
    from luna.agentes import windows
    from luna.herramientas import optimizacion
    from luna import nucleo
    corriendo = {"LightKeeperService"}
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: n in corriendo)
    monkeypatch.setattr(windows, "_ledkeeper_corriendo", lambda: False)
    plan = windows.msi_luces_atajo("hay un error con las luces led creo que viene de MSI Center")
    assert plan["acciones"][0] == {"herramienta": "servicios", "args": {"servicios": ["LightKeeperService"]}}
    assert plan["acciones"][-1] == {"herramienta": "luces", "args": {"modo": "vivo"}}
    assert set(optimizacion.SERVICIOS_LUCES_MSI) <= set(nucleo.cargar_config()["windows"]["servicios_opcionales"])
    assert all("LEDKeeper2" in optimizacion.EXTRA_SERVICIO[s] for s in optimizacion.SERVICIOS_LUCES_MSI)
    corriendo.clear()
    assert [a["herramienta"] for a in windows.msi_luces_atajo("luces led de msi")["acciones"]] == ["luces"]
    assert windows.msi_luces_atajo("pon el fondo azul") is None


def test_el_pedido_del_wallpaper_y_msi_va_al_atajo_de_musica(monkeypatch):
    from luna.agentes import windows
    from luna.herramientas import fondo, norbanner, widgets_luna
    from luna import luces
    monkeypatch.setattr(norbanner, "leer", lambda: {"desktop": {"themes": [{"name": "Música", "widgets": []}]}})
    monkeypatch.setattr(norbanner, "_buscar_tema", lambda d, n: {"name": "Música"})
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda *a, **k: None)
    monkeypatch.setattr(widgets_luna, "soporta", lambda exe=None, kinds=(): False)
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: n == "LightKeeperService")
    monkeypatch.setattr(luces, "leer_estado", lambda: {"modo": "vivo"})
    plan = windows.musica_estilo_atajo(PEDIDO_MSI)
    herr = [a["herramienta"] for a in plan["acciones"]]
    assert herr[0] == "actualizar_norbanner" and "servicios" in herr
    assert {"servicios": ["LightKeeperService"]} in [a["args"] for a in plan["acciones"]]


def test_sin_musica_no_se_tapa_el_wallpaper():
    rs = (RS.parent / "luna_widgets.rs").read_text(encoding="utf-8")
    cuerpo = rs.split("pub fn liquido(", 1)[1].split("SIN_PALETA.store(false", 1)[0]
    assert "if VIDEO_MUSICA.load(" in cuerpo  # el rectángulo oscuro solo tapa el video de la canción


def test_el_atajo_arma_el_plan_sin_ia(monkeypatch):
    from luna.agentes import windows
    from luna.herramientas import HERRAMIENTAS, widgets_luna
    monkeypatch.setattr(widgets_luna, "soporta", lambda exe=None, kinds=(): True)
    plan = windows.letra_motion_atajo("es generar 1 efecto de moutuion graphicks por cancion osea hacer 63 "
                                      "ediciones como unravel")
    assert [a["herramienta"] for a in plan["acciones"]] == ["letra_motion"]
    assert HERRAMIENTAS["letra_motion"]["validar"]({}, {}, {}) is None
    monkeypatch.setattr(widgets_luna, "soporta", lambda exe=None, kinds=(): False)
    plan = windows.letra_motion_atajo("efectos visuales en los subtítulos")
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner", "letra_motion"]
    assert windows.letra_motion_atajo("pon el fondo azul") is None
