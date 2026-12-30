import json
import re
from pathlib import Path

import pytest

from luna import rutas
from luna import escritorio_uso as eu, luces, panel_luna
from luna.herramientas import norbanner, widgets_luna


def _config(puesto="Juego"):
    temas = [{"name": "Juego", "widgets": [{"kind": "clock"}], "settings": {"luces": "espejo", "ventiladores": "juego"}},
             {"name": "Cine", "widgets": [{"kind": "music"}], "settings": {"luces": "apagar", "rendimiento": "raro"}},
             {"name": "Home", "widgets": [{"kind": "notes"}]}]
    return {"desktop": {"themes": temas, "current": puesto, "widgets": next(t["widgets"] for t in temas if t["name"] == puesto)}}


@pytest.fixture
def pc(monkeypatch, tmp_path):
    hoy = {"d": _config("Home"), "luces": {"modo": "vivo", "color": None}, "obra": False, "puso": []}
    monkeypatch.setattr(eu, "ESTADO", tmp_path / "uso.json")
    monkeypatch.setattr(norbanner, "leer", lambda: hoy["d"])
    monkeypatch.setattr(norbanner, "en_obra", lambda: hoy["obra"])
    monkeypatch.setattr(luces, "leer_estado", lambda: hoy["luces"])

    def iniciar(modo, color=None):
        hoy["luces"] = {"modo": modo, "color": color}
        hoy["puso"].append(modo)
        return modo
    monkeypatch.setattr(luces, "iniciar", iniciar)
    return hoy


def test_luces_al_entrar_y_al_salir(pc):
    def ir(nombre):
        pc["d"] = _config(nombre)
        eu.tick(lambda t: None)
    ir("Home")
    assert pc["puso"] == []
    ir("Juego")
    ir("Juego")
    assert pc["puso"] == ["espejo"]
    ir("Cine")
    ir("Home")
    assert pc["puso"] == ["espejo", "apagar", "vivo"]  # al salir vuelven las de siempre


def test_lo_que_mueves_a_mano_se_respeta_y_en_obra_no_toca(pc):
    pc["d"] = _config("Juego")
    pc["obra"] = True
    eu.tick(lambda t: None)
    assert pc["puso"] == []
    pc["obra"] = False
    eu.tick(lambda t: None)
    pc["luces"] = {"modo": "efecto", "color": None}
    eu.tick(lambda t: None)
    pc["d"] = _config("Home")
    eu.tick(lambda t: None)
    assert pc["puso"] == ["espejo"] and pc["luces"]["modo"] == "efecto"


def test_ajustes_raros_no_pasan():
    assert eu.ajustes_puestos(_config("Cine")) == ("Cine", {"luces": "apagar"})
    assert eu.ajustes_puestos(_config("Home")) == ("Home", {})


def test_luna_dice_para_que_es_un_escritorio(monkeypatch):
    d = _config()

    def v(c):
        return widgets_luna.validar_nombres({"configurar": c}, d)
    assert v({"Home": {"uso": "trabajo"}}) is None
    assert v({"Home": {"uso": "volar"}}) and v({"Nada": {"uso": "jugar"}}) and v({"Home": {"luces": "rosas"}})
    monkeypatch.setattr(eu, "recomendar", lambda uso, cfg=None: {"luces": "apagar"})  # lo escoge Ollama
    n = widgets_luna.con_nombres(d, configurar={"Home": {"uso": "trabajo"}, "Juego": {"luces": ""}})
    temas = {t["name"]: t for t in n["desktop"]["themes"]}
    assert temas["Home"]["purpose"] == "trabajo" and temas["Home"]["settings"] == {"luces": "apagar"}
    assert temas["Juego"]["settings"] == {"ventiladores": "juego"}


def test_ventiladores_del_escritorio_salvo_jugando(monkeypatch):
    from luna import ventiladores
    puestos = []
    monkeypatch.setattr(panel_luna, "_fanctrl_corriendo", lambda: True)
    monkeypatch.setattr(ventiladores, "EXE", Path(__file__))
    monkeypatch.setattr(ventiladores, "pendiente", lambda: False)
    monkeypatch.setattr(ventiladores, "cambiar", lambda p: puestos.append(p) or p)
    monkeypatch.setattr("luna.herramientas.sistema.bitacora", lambda *a, **k: None)
    for lectura in ({}, {"juego": "x"}):
        est = {}
        monkeypatch.setattr(panel_luna, "_fan_candidato", {"perfil": None, "desde": 0.0})
        for ahora in (1000.0, 1000.0 + panel_luna.ESTABLE_S):
            panel_luna._ventiladores(est, lectura, "balanced", "normal", ahora, "silencio")
    assert puestos == ["silencio", "juego"]


def test_sin_ollama_el_escritorio_queda_como_siempre(monkeypatch):
    from luna import nucleo

    def caido(*a, **k):
        raise OSError("apagado")
    monkeypatch.setattr(nucleo, "chat_json", caido)
    assert eu.recomendar("jugar", {}) == {} and eu.recomendar("volar", {}) == {}


def test_construir_y_luna_tienen_los_mismos_usos():
    ts = (rutas.MOON / "apps/settings/src/ConstruirUsos.ts").read_text(encoding="utf-8")
    ts = ts[ts.index("export const USOS"):ts.index("/** Lo que Luna puede poner")]
    ids = re.findall(r'\{ id: "(\w+)"', ts)
    assert set(ids) == set(eu.USOS)
    assert {k: set(v) - {"como_siempre"} for k, v in eu.QUE_HACE.items()} == {k: set(v) for k, v in eu.AJUSTES.items()}


def test_nota_el_cambio_en_cuanto_se_guarda(pc, tmp_path, monkeypatch):
    archivo = tmp_path / "shell.json"
    archivo.write_text("1")
    vueltas, ticks = [], []
    monkeypatch.setattr(eu.time, "sleep", lambda s: None)
    monkeypatch.setattr(eu, "tick", lambda log: ticks.append(len(vueltas)))

    def parar():
        vueltas.append(1)
        if len(vueltas) == 4:
            import os
            os.utime(archivo, ns=(1, 1))
        return len(vueltas) > 6
    eu.mirar(archivo, parar=parar)
    assert ticks == [1, 4]  # al abrir y al cambiar; las demás vueltas no leen nada
