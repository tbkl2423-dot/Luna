"""Los tres diseños de Música y la conexión con Sona (2026-12-23). Sin tocar Moon ni Sona de verdad."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from luna import estilo_musica as em
from luna import herramientas, mando, sona
from luna.herramientas import norbanner_update

PANEL = Path(em.__file__).parent / "norbanner_panel"
RS = (PANEL / "luna_vitrina.rs").read_text(encoding="utf-8")
H = herramientas.HERRAMIENTAS["estilo_musica"]


@pytest.fixture
def archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(em, "ARCHIVO", tmp_path / "luna_musica.json")
    monkeypatch.setattr(em, "soportado", lambda exe=None: True)
    return em.ARCHIVO


def test_luna_y_el_panel_hablan_de_lo_mismo():
    for nombre, valores in (("ESTILOS", em.ESTILOS), ("FONDOS", em.FONDOS), ("COLORES", em.COLORES)):
        lista = re.search(rf"const {nombre}: .*?= \[(.*?)\];", RS, re.S).group(1)
        assert tuple(re.findall(r'\("(\w+)",', lista)) == valores
    ramas = re.findall(r'^            ("\w+"(?: \| "\w+")*) =>', RS[RS.index("fn cambiar(mut self"):], re.M)
    claves = set(re.findall(r'"(\w+)"', " ".join(ramas)))
    assert claves - {"sona_en_su_lugar"} <= {*em.BASE, *em.PROPIOS} and {"estilo", "borde", "centro"} <= claves
    lugares = re.search(r"const LUGARES: .*?= \[(.*?)\];", RS, re.S).group(1)
    assert re.findall(r'"(\w+)"', lugares) == list(em.LUGARES)
    assert em.MARCA.decode() in RS and len(em.letras()) == 33
    assert norbanner_update.NUEVOS_SHELL["apps/shell/src/modules/luna_vitrina.rs"] == "luna_vitrina.rs"
    assert "estilo_musica" in mando.MANDOS and "estilo_musica" in herramientas.DOMINIO["diseno"]


def test_cambia_un_diseno_sin_tocar_los_otros_y_se_deshace(archivo):
    args = {"estilo": "vitrina", "fondo": "album", "letra": "Neón", "color": "verde", "reloj": False}
    assert H["validar"](args, None, {}) is None
    _, antes = H["ejecutar"](None, {}, **args)
    d = json.loads(archivo.read_text(encoding="utf-8"))
    assert d["vitrina"] == {"fondo": "album", "letra": "Neón", "color": "verde", "oscuro": 15, **em.LUGARES} and d["reloj"] is False
    assert d["disco"] == em.BASE["disco"] and d["sona"] == em.BASE["sona"]
    H["deshacer"](None, antes)
    assert em.leer() == em.BASE


@pytest.mark.parametrize("args", [{}, {"estilo": "x"}, {"oscuro": 200}, {"oscuro": True}, {"reloj": "si"},
                                  {"inventado": 1}, {"estilo": "sona", "reloj": False},
                                  {"estilo": "vitrina", "onda": "quieta"}, {"estilo": "sona", "letra": "Neón"},
                                  {"estilo": "sona", "fondo": "edits"}, {"estilo": "vitrina", "letra": "centro"}, {"estilo": "disco", "color": "azul"}, {"estilo": "disco", "letra": "sube"}, {"estilo": "disco", "letra": "pez"},
                                  {"estilo": "vitrina", "centro": "x"}, {"estilo": "sona", "centro": "letra"}])
def test_rechaza_lo_que_moon_no_entiende(archivo, args):
    assert H["validar"](args, None, {})


def test_sona_tiene_su_propia_letra_y_su_video(archivo):
    archivo.write_text('{"estilo": "sona", "sona": {"fondo": "edits", "letra": "sube"}}', encoding="utf-8")
    assert (em.leer()["sona"]["fondo"], em.leer()["sona"]["letra"]) == ("videos", "izquierda")
    assert H["validar"]({"letra": "centro", "fondo": "album"}, None, {}) is None
    assert re.findall(r'\("(\w+)", "', re.search(r"const LETRAS_SONA.*?;\n", RS).group(0)) == [*em.DE_SONA["letra"]]


def test_no_dice_que_lo_hizo_si_moon_no_lo_sabe_dibujar(archivo, monkeypatch):
    monkeypatch.setattr(em, "soportado", lambda exe=None: False)
    with pytest.raises(RuntimeError, match="actualizar_norbanner"):
        H["ejecutar"](None, {}, estilo="sona")
    assert not archivo.exists()


@pytest.fixture
def biblioteca(tmp_path, monkeypatch):
    base = tmp_path / "ytmusic.db"
    db = sqlite3.connect(base)
    db.executescript("""
        CREATE TABLE tracks(video_id TEXT, title TEXT, artists_json TEXT, duration_ms INTEGER);
        CREATE TABLE downloads(video_id TEXT, state TEXT, file_path TEXT, title_snapshot TEXT, artist_snapshot TEXT,
                               deleted INTEGER);
        CREATE TABLE lyrics_cache(video_id TEXT, provider TEXT, synced INTEGER, instrumental INTEGER, lrc TEXT,
                                  fetched_at_ms INTEGER);""")
    db.execute("INSERT INTO tracks VALUES('a', 'Mi Canción', ?, 200400)", (json.dumps([{"name": "Uno"}, {"name": "Dos"}]),))
    (tmp_path / "a.m4a").touch()
    (tmp_path / "a.video.mp4").touch()
    db.execute("INSERT INTO downloads VALUES('a', 'completed', ?, 'Mi Canción', 'Uno', 0)", (str(tmp_path / "a.m4a"),))
    db.execute("INSERT INTO downloads VALUES('b', 'ready', ?, 'Sin video', 'Uno', 0)", (str(tmp_path / "b.m4a"),))
    db.execute("INSERT INTO lyrics_cache VALUES('a', 'lrclib', 1, 0, '[00:01.00]Hola', 5)")
    db.commit()
    db.close()
    monkeypatch.setattr(sona, "BASE", base)
    monkeypatch.setattr(sona, "VIDEOS", tmp_path / "videos.json")
    monkeypatch.setattr(sona, "LETRAS", tmp_path / "letras.json")
    monkeypatch.setattr(sona, "_estado", {"revisado": -1e9, "sello": None})
    return tmp_path


def test_publica_los_videos_y_las_letras_de_sona_sin_escribir_en_su_base(biblioteca):
    antes, dicho = sona.BASE.read_bytes(), []
    sona.tick(dicho.append, lambda: 0)
    sona.tick(dicho.append, lambda: 100)  # nada cambió: no repite el trabajo
    assert dicho == ["Sona: 1 videos y 2 letras listos para Música"]
    videos = json.loads(sona.VIDEOS.read_text(encoding="utf-8"))
    assert videos == dict.fromkeys(("micanción\tuno", "micanción\tunodos"), str(biblioteca / "a.video.mp4"))
    letra = json.loads(sona.LETRAS.read_text(encoding="utf-8"))["micanción\tuno"]
    assert letra == {"segundos": 200.4, "lrc": "[00:01.00]Hola"}
    assert sona.BASE.read_bytes() == antes


def test_sin_sona_o_con_otra_base_no_truena(tmp_path, monkeypatch):
    monkeypatch.setattr(sona, "BASE", tmp_path / "no.db")
    monkeypatch.setattr(sona, "_estado", {"revisado": -1e9, "sello": None})
    dicho = []
    sona.tick(dicho.append, lambda: 0)
    assert not dicho and not sona.BASE.exists()
    sona.BASE.write_bytes(b"esto no es una base")
    sona.tick(dicho.append, lambda: 100)
    assert "no pude leer" in dicho[0]


def test_construir_ofrece_las_mismas_letras_y_ajustes():
    """2026-12-23: "me deben dejar modificar su diseño con Construir de Moon". El panel de Construir y el engrane cambian el mismo archivo."""
    from luna.herramientas import widgets_luna as wl
    tsx = (norbanner_update.PANEL / "MusicaMoon.tsx").read_text(encoding="utf-8") if hasattr(norbanner_update, "PANEL") else \
        (em._RS.parent / "MusicaMoon.tsx").read_text(encoding="utf-8")
    suyas = re.findall(r'"([^"]+)"', re.search(r"export const LETRAS = \[(.*?)\];", tsx, re.S).group(1))
    assert suyas == [x for x in em.letras() if x not in ("auto", "sube", "pez")]
    assert {"pestana", "onda", "centro", "luces", "uso", "barra", "sona_opaco", "sona_menu"} <= {k for k in em.BASE if re.search(rf"\b{k}\b", tsx)}
    suelta = {"kind": "music", "style": "luna_disco", "x": 0, "y": 0, "width": 1920, "height": 1080, "options": {"piezas": "sueltas"}}
    d = lambda *w: {"desktop": {"themes": [{"name": "Música", "widgets": list(w)}], "widgets": []}}
    assert "Construir" in wl.validar({"escritorio": "Música", "poner": ["lista"]}, d({**suelta, "options": {}}))
    assert not wl.reacomodar([suelta, {"kind": "clock", "style": "luna_vitrina", "x": .3, "y": .1, "width": 800, "height": 306}], (1916, 1076), "Música")
