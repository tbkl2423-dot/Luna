"""2026-12-09: "pon la barra transparente" -> el 9B respondió acrylic y el verificador lo aprobó. La palabra manda."""
import pytest

from luna.agentes import windows as disenador


def _plan(args, herramienta="barra"):
    return {"acciones": [{"herramienta": herramienta, "args": args}]}


@pytest.mark.parametrize("peticion, efecto", [
    ("pon la barra de tareas transparente, que se siga ocultando sola", "clear"),
    ("barra de tareas con vidrio verde", "acrylic"),
    ("la barra de tareas opaca", "opaque"),
    ("barra de tareas desenfocada", "blur"),
])
def test_la_palabra_decide_el_efecto(peticion, efecto):
    p = disenador.efecto_pedido(_plan({"ocultar": True, "efecto": "acrylic", "color": "#0E1F1A99"}), peticion)
    assert p["acciones"][0]["args"]["efecto"] == efecto
    assert p["acciones"][0]["args"]["ocultar"] is True


def test_sin_palabra_de_efecto_no_toca():
    p = disenador.efecto_pedido(_plan({"ocultar": True, "efecto": "acrylic"}), "oculta la barra de tareas")
    assert p["acciones"][0]["args"]["efecto"] == "acrylic"


def test_pone_el_efecto_aunque_el_modelo_no_lo_diera_y_en_diseno():
    assert disenador.efecto_pedido(_plan({"ocultar": True}), "barra de tareas transparente")["acciones"][0]["args"] \
        == {"ocultar": True, "efecto": "clear"}
    p = disenador.efecto_pedido(_plan({"barra": {"efecto": "acrylic"}}, "diseno"), "pon la barra transparente")
    assert p["acciones"][0]["args"]["barra"]["efecto"] == "clear"


def test_no_aplica_si_no_habla_de_la_barra():
    p = disenador.efecto_pedido(_plan({"efecto": "acrylic"}), "ventanas transparentes")
    assert p["acciones"][0]["args"]["efecto"] == "acrylic"
