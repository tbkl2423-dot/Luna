"""Campo bordes del diseño: color de énfasis de Windows en bordes y barras de título (2026-12-08)."""
import pytest

from luna.herramientas import diseno
from luna.nucleo import cargar_config

CFG = cargar_config()


def _d(bordes):
    return {**diseno.VACIO, "bordes": bordes}


@pytest.mark.parametrize("b", [None, False, "#7FD13B", "#7fd13b"])
def test_bordes_validos(b):
    assert diseno.validar(_d(b), CFG) is None


@pytest.mark.parametrize("b", [True, "verde", "#7FD13B80", 5])
def test_bordes_invalidos(b):
    assert "bordes" in diseno.validar(_d(b), CFG)


def test_abgr():
    assert diseno._abgr("#7FD13B") == 0xFF3BD17F


def test_panel_vidrio():
    w = {"id": "p1", "tipo": "panel", "x": 0, "y": 0, "tarjetas": ["hora", "ajustes"], "color": "#7FD13B"}
    solido, vidrio = diseno.panel_ini(w), diseno.panel_ini({**w, "vidrio": True})
    assert "Stroke Color 48,48,56,255" in solido
    assert "Stroke Color 255,255,255,46" in vidrio and ",140 |" in vidrio  # relleno con alfa 0x8C
    assert diseno.revisar_panel({**w, "vidrio": "si"})


def test_editar_panel_vidrio():
    d = {**diseno.VACIO, "widgets": [{"id": "p1", "tipo": "panel", "x": 0, "y": 0, "tarjetas": ["hora"]}]}
    assert diseno.editar_panel(d, {"vidrio": True})["widgets"][0]["vidrio"] is True


def test_herramienta_bordes_y_enrutamiento(monkeypatch):
    from luna import herramientas
    from luna.agentes import windows as disenador
    monkeypatch.setattr(disenador, "_hay_panel", lambda: True)
    monkeypatch.setattr(disenador.norbanner, "instalado", lambda: False)  # sin Norbanner (ver test_norbanner)
    v = herramientas.HERRAMIENTAS["bordes"]["validar"]
    assert v({"color": False}, CFG, {}) is None
    assert v({"color": "#7FD13B"}, CFG, {}) is None
    assert v({"color": "verde"}, CFG, {})
    assert v({"color": False, "diseno": {}}, CFG, {})
    assert disenador.preparar("los bordes deben ser transparentes", CFG, "diseno")["solo"] == disenador.HERR_BORDES
    assert disenador.preparar("pon los widgets en glass", CFG, "diseno")["solo"] == disenador.HERR_PANEL


def test_herramienta_barra(monkeypatch):
    from luna import herramientas
    from luna.agentes import windows as disenador
    monkeypatch.setattr(disenador.norbanner, "instalado", lambda: False)  # sin Norbanner (ver test_norbanner)
    monkeypatch.setattr(herramientas.diseno, "actual",
                        lambda: {**diseno.VACIO, "barra": {"efecto": "acrylic", "color": "#0E1F1A99"}})
    v = herramientas.HERRAMIENTAS["barra"]["validar"]
    assert v({"ocultar": True}, CFG, {}) is None
    assert herramientas._con_barra({"ocultar": True}) == {"efecto": "acrylic", "color": "#0E1F1A99", "ocultar": True}
    assert v({}, CFG, {}) and v({"ocultar": "si"}, CFG, {}) and v({"efecto": "rayas"}, CFG, {})
    assert disenador.preparar("deja la barra de tareas oculta", CFG, "diseno")["solo"] == disenador.HERR_BARRA


def test_null_no_toca_el_registro(monkeypatch):
    monkeypatch.setattr(diseno.winreg, "CreateKey", lambda *a: (_ for _ in ()).throw(AssertionError("tocó")))
    assert diseno._aplicar_bordes(_d(None), {}) == []
