"""Ollama escribe código por renglones y no inventa (2026-12-21)."""
from luna import parchador as p, respaldo_ia as r

CFG = {}


# ---------------------------------------------------------------- si no sabe, dice que no sabe
DATOS = "con el marco del todo transparente no se dibuja ni la línea del borde ni la sombra"


def _citas(monkeypatch, *citas):
    monkeypatch.setattr(r.nucleo, "chat_json", lambda *a, **k: r.Citas(citas=[r.Cita(frase=n, cita=c) for n, c in citas]))


def test_se_quita_lo_que_no_esta_en_los_datos(monkeypatch):
    texto = "No se dibuja la línea del borde ni la sombra. El marco también es invisible al ratón."
    _citas(monkeypatch, (1, "no se dibuja ni la línea del borde"), (2, "invisible al ratón"))  # la 2 es una cita inventada
    x = r.aplicar(CFG, "m", texto, DATOS, {})
    assert "borde ni la sombra" in x and "ratón" not in x and "no sé" in x


def test_sin_nada_respaldado_dice_no_lo_se(monkeypatch):
    _citas(monkeypatch, (1, ""))
    assert r.aplicar(CFG, "m", "El marco usa inteligencia artificial cuántica.", DATOS, {}).startswith("No lo sé")


def test_lo_respaldado_queda_igual(monkeypatch):
    texto = "Así funciona:\n- No se dibuja la sombra del marco.\n\n¿Quieres más detalle?"
    _citas(monkeypatch, (2, "ni la sombra"))
    assert r.aplicar(CFG, "m", texto, DATOS, {}) == texto


def test_el_ancla_la_arma_el_codigo():
    texto = "a {\n    x();\n}\nb {\n    x();\n}\n"
    ancla, nuevo = p.armar(texto, 5, 5, "5|     y();")  # x() se repite: toma el renglón de arriba; y quita el número copiado
    assert (ancla, nuevo) == ("b {\n    x();", "b {\n    y();")
    assert p.armar(texto, 9, 99, "z") == ("", "")


def test_sabe_en_que_bloque_esta_cada_renglon():
    lineas = "static EN: T = T {\n    a: 1,\n};\nstatic ES: T = T {\n    a: 1,\n    b: X {\n        c: 2,\n    },\n};".splitlines()
    assert p.dentro(lineas, 2) == "static EN: T = T {" and p.dentro(lineas, 7) == "static ES: T = T { > b: X {"
