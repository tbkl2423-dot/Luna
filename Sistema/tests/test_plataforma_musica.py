"""Sona, el motor de Música (2026-12-23). No abre ninguna app ni toca los ajustes reales."""
import pytest

from luna import rutas
from luna import estilo_musica, plataforma_musica as pm


@pytest.fixture
def pc(monkeypatch):
    estado = {"instalada": True, "abierta": False, "lanzadas": 0}
    monkeypatch.setattr(pm, "propia", lambda: False)
    monkeypatch.setattr(pm, "CANDADO", "Local\\LunaAbrirMusicaPrueba")
    monkeypatch.setattr(pm, "instalada", lambda: estado["instalada"])
    monkeypatch.setattr(pm, "abierta", lambda: estado["abierta"])
    monkeypatch.setattr(pm, "_lanzar", lambda: estado.update(abierta=True, lanzadas=estado["lanzadas"] + 1))
    return estado


def test_abre_sona_una_sola_vez(pc):
    assert pm.abrir() == "Abrí Sona."
    assert "ya está abierta" in pm.abrir()
    assert pc["lanzadas"] == 1


def test_si_no_esta_instalada_lo_dice(pc):
    pc["instalada"] = False
    assert "no está instalada" in pm.abrir() and pc["lanzadas"] == 0


def test_no_queda_nada_que_dependa_de_apple():
    """Usuario: "desconecta Apple, todas las conexiones deben venir de Sona"."""
    luna = estilo_musica.Path(estilo_musica.__file__).parent
    for nombre in ("luna_widgets.rs", "luna_vitrina.rs"):
        rs = (rutas.MOON / "apps/shell/src/modules" / nombre).read_text(encoding="utf-8")
        assert "es_apple" not in rs and "seek_apple" not in rs and "saltar_apple" not in rs
    for nombre in ("fila_musica", "genero", "widgets_accion", "luces", "vigia_musica", "diagnostico_musica", "letra_motion"):
        py = (luna / f"{nombre}.py").read_text(encoding="utf-8")
        assert "_apple" not in py and "AppleMusic" not in py, nombre


def test_mover_y_agrandar_es_de_sona_y_vitrina():
    antes = estilo_musica.leer(estilo_musica.Path("no-existe.json"))
    assert "plataforma" not in antes
    assert estilo_musica.validar({"estilo": "vitrina", "letra_y": 8, "controles_tam": 120}) is None
    assert "disco" in estilo_musica.validar({"estilo": "disco", "letra_y": 8})
    assert estilo_musica.validar({"estilo": "vitrina", "letra_tam": 900})
    d = estilo_musica.con_cambios(antes, {"estilo": "vitrina", "letra_y": 8})
    assert d["vitrina"]["letra_y"] == 8 and d["sona"]["letra_y"] == 0
