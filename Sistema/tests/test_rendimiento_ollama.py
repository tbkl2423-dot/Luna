"""2026-12-22, usuario: "el rendimiento lo decide ollama dependiendo las estadísticas o las apps que abra". Sin Ollama de verdad."""
import json

import pytest

from luna import panel_luna as pl
from luna import rendimiento_ollama as ro
from luna.herramientas import norbanner
from test_panel_luna import CALMA, CFG, _perfil, _registro_pruebas, pc  # noqa: F401

CON = {**CFG, "cerebro": {"activo": True, "modelo": "m"}}


@pytest.fixture
def ollama(pc, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ro, "_ruta", lambda: tmp_path / "rendimiento_ollama.json")
    ro._visto.update(clave=None, desde=0.0)
    ro._turno.update(hilo=None, desde=None)
    monkeypatch.setattr(ro, "ENTRE_PREGUNTAS_S", 0)
    e = {"apps": ["Brave"], "perfil": "visual", "preguntas": [], "falla": None}

    def preguntar(cfg, s, elegidas=()):
        e["preguntas"].append((s, list(elegidas)))
        if e["falla"]:
            raise e["falla"]
        return {"perfil": e["perfil"], "motivo": "por lo que hay abierto", "por": "ollama", "situacion": s, "fecha": "x"}
    monkeypatch.setattr(ro, "preguntar", preguntar)
    monkeypatch.setattr(ro, "apps_abiertas", lambda: list(e["apps"]))
    from luna import cerebro
    monkeypatch.setattr(cerebro.equipo_ia, "ajustes", lambda cfg: {"modelo": "m"})
    return e


def _vueltas(lectura, desde, cuantas=8):
    textos = []
    for i in range(cuantas):
        textos.append(pl.tick(CON, lectura, avisar=lambda t: None, ahora=desde + i * 15) or "")
        if ro._turno["hilo"]:
            ro._turno["hilo"].join(5)
    return " ".join(textos)


def test_ollama_decide_una_vez_por_situacion(ollama):
    texto = _vueltas(CALMA, 0)
    assert _perfil() == "visual" and "Ollama: por lo que hay abierto" in texto
    assert len(ollama["preguntas"]) == 1  # queda guardado: no se despierta en cada vuelta
    ollama.update(apps=["Blender", "Brave"], perfil="max")  # abrió otra app: situación nueva
    _vueltas(CALMA, 200)
    assert _perfil() == "max" and len(ollama["preguntas"]) == 2
    ollama["apps"] = ["Brave"]  # la cerró: ya sabe qué hacer
    _vueltas(CALMA, 400)
    assert _perfil() == "visual" and len(ollama["preguntas"]) == 2


def test_jugando_no_se_piensa_y_se_pregunta_al_cerrar(ollama):
    ollama["perfil"] = "balanced"
    juego = {**CALMA, "juego": "Fortnite"}
    _vueltas(juego, 0)
    assert _perfil() == "max" and ollama["preguntas"] == []  # la regla mientras tanto
    _vueltas(CALMA, 300, 12)
    assert [s["juego"] for s, _ in ollama["preguntas"]].count("Fortnite") == 1 and ro.leer()["pendientes"] == {}
    _vueltas(juego, 900)
    assert _perfil() == "balanced"  # la próxima vez vale lo que decidió


def test_lo_que_eliges_a_mano_se_respeta_y_se_aprende(ollama):
    _vueltas(CALMA, 0)
    d = norbanner.leer()
    d["appearance"]["performance"] = "max"
    norbanner.RUTA.write_text(json.dumps(d), encoding="utf-8")
    _vueltas(CALMA, 200)
    assert _perfil() == "max"
    ollama["apps"] = ["Paint"]
    _vueltas(CALMA, 400)
    assert ollama["preguntas"][-1][1][0]["perfil"] == "max"  # se lo cuentan al modelo


def test_sin_ollama_valen_las_reglas_y_no_insiste(ollama):
    ollama["falla"] = OSError("apagado")
    _vueltas({**CALMA, "cpu_pct": 95}, 0, 10)
    assert _perfil() == "max" and len(ollama["preguntas"]) == 1


def test_caliente_no_sube_aunque_lo_haya_dicho(ollama):
    ollama["perfil"] = "max"
    _vueltas({**CALMA, "gpu_c": 88}, 0)
    assert _perfil() == "balanced"


def test_el_rendimiento_no_queda_fijo(tmp_path, monkeypatch):
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "fijos.json")
    monkeypatch.setattr(norbanner, "en_obra", lambda ruta=None: False)
    d = {"appearance": {"performance": "max", "bounce": True}, "bar": {}, "desktop": {}}
    norbanner.fijar(d, ["appearance.performance", "appearance.bounce"])
    assert norbanner.fijos()["ajustes"] == {"appearance.bounce": True}
    viejo = norbanner.fijos()
    viejo["ajustes"]["appearance.performance"] = "max"  # como lo dejó Construir
    (tmp_path / "fijos.json").write_text(json.dumps(viejo), encoding="utf-8")
    d["appearance"]["performance"] = "balanced"
    assert norbanner.cambiados(d) == {}
