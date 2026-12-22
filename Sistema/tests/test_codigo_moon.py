"""Ollama consulta cómo está hecho Moon y sus parches (2026-12-21). Fuente de mentira; los parches son los de verdad."""
import pytest

from luna import cerebro, codigo_moon as c, registros_ia
from luna.herramientas import norbanner_update as nu


@pytest.fixture
def fuente(tmp_path, monkeypatch):
    archivo, _, nuevo = nu.PARCHES_MENU[0]
    (tmp_path / archivo).parent.mkdir(parents=True)
    (tmp_path / archivo).write_text("//! The app launcher menu.\n" + nuevo + "\npub fn draw_launcher() {}\n", encoding="utf-8")
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "launcher.rs").write_text("launcher basura", encoding="utf-8")
    monkeypatch.setattr(c, "_raiz", lambda: tmp_path)
    monkeypatch.setattr(c, "_version", lambda: "0.1.94")
    return tmp_path


def test_todos_los_parches_estan_en_un_grupo_y_sin_repetir():
    juntos = [p for _, _, ps in c.grupos() for p in ps]
    assert len(juntos) == len(set(juntos)) and set(nu.PARCHES) <= set(juntos)
    assert any("vidrio" in m.lower() or len(m) > 40 for _, m, _ in c.grupos())  # trae el porqué


def test_sin_tema_explica_como_se_parcha(fuente):
    texto = registros_ia.leer({}, "codigo_moon")
    assert "código principal" in texto and "shell.json" in texto and str(len(nu.TODOS)) in texto and len(texto) <= registros_ia.MAX
    assert "Cortado: faltan" in registros_ia.leer({}, "codigo_moon", "widget musica")  # sin completo, avisa


def test_busca_en_parches_y_codigo_y_dice_si_esta_puesto(fuente):
    texto = registros_ia.leer({}, "codigo_moon", "menu launcher", completo=True)
    assert "launcher.rs (puesto)" in texto and "draw_launcher" in texto and "basura" not in texto
    assert "No encontré" in c.buscar("zzzqqq")


def test_ensena_solo_lo_que_cambio():
    assert c._cambio("a\nb\n", "a\nc\n") == ("b", "c")
    assert c._cambio("x\ny", "y\nx") == ("x / y", "y / x")  # reordenar no es quitar
    assert c._cambio("a", "a\nb")[0] == "(no quita nada)" and c._cambio("a", "")[1] == "(solo lo quita)"


def test_el_modelo_puede_pedirlo():
    lee = next(h["function"] for h in cerebro._herramientas({}) if h["function"]["name"] == "leer_registros")
    assert "codigo_moon" in lee["parameters"]["properties"]["cual"]["enum"]
