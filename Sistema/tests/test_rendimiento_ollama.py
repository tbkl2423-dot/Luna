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
    monkeypatch.setitem(ro._nivel, "carga", None)
    ro._turno.update(hilo=None, desde=None)
    monkeypatch.setattr(ro, "ENTRE_PREGUNTAS_S", 0)
    e = {"apps": ["Brave"], "perfil": "visual", "preguntas": [], "falla": None}

    def preguntar(cfg, s, elegidas=()):
        e["preguntas"].append((s, list(elegidas)))
        if e["falla"]:
            raise e["falla"]
        return {"perfil": e["perfil"], "motivo": "por lo que hay abierto", "por": "ollama", "situacion": s, "fecha": "x"}
    monkeypatch.setattr(ro, "preguntar", preguntar)
    monkeypatch.setattr(ro, "preguntar_niveles", lambda cfg, s, elegidas=(): {
        n: {**x, "perfil": e.get(n) or x["perfil"]} for x in [preguntar(cfg, s, elegidas)] for n in ("baja", "media", "alta")})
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


def test_luna_dice_por_que_con_lo_de_ahora(ollama):
    """2026-12-27, usuario: "luna debe decir por que hace esos cambios"."""
    ollama["alta"] = "max"
    _vueltas(CALMA, 0)
    texto = _vueltas({**CALMA, "cpu_pct": 95}, 200, 20)
    assert len(ollama["preguntas"]) == 1  # los tres niveles se deciden de una vez
    assert "la carga subió de baja a alta" in texto and "blender.exe (61 %)" in texto
    assert "Máximo rendimiento, porque va junto con el perfil" in texto
    assert "la carga subió" in pl._quien_decide(CON, pl.leer_estado())  # el panel y el chat leen esto


def test_no_repite_cifras_viejas(ollama):
    s = {"juego": None, "stream": None, "carga": "alta", "caliente": False}
    ro._guardar({"decisiones": {"k": {"perfil": "max", "motivo": "Carga del 76% detectada", "por": "ollama"}}, "pendientes": {}})
    assert "76" not in ro.decidir(CON, "k", s, 0)[1]


def test_explica_el_escritorio_y_lo_que_abriste(monkeypatch):
    monkeypatch.setattr(pl, "_quien_carga", lambda: None)
    antes = {"juego": None, "stream": None, "carga": "media", "caliente": False, "apps": ["Warp"]}
    ahora = {**antes, "carga": "baja", "apps": ["Brave", "Warp"], "promedio": 14, "escritorio": "max"}
    assert pl.explicar(ahora, antes, "Juego") == ("la carga bajó de media a baja; abriste Brave; CPU o GPU al 14 % de promedio; "
                                                  "el escritorio Juego pide Rendimiento máximo")


def test_los_niveles_tienen_margen():
    """2026-12-27: la carga rondaba el 40 % y el 75 %, y el perfil cambió 68 veces en un día."""
    visto, antes = [], None
    for x in (20, 41, 38, 42, 31, 29, 38, 76, 70, 74, 66, 64, 76):
        antes = ro.nivel(x, antes)
        visto.append(antes)
    assert visto == ["baja", "media", "media", "media", "media", "baja", "baja", "alta", "alta", "alta", "alta", "media", "alta"]


def test_con_mas_carga_no_puede_haber_menos_fuerza():
    m = {f"motivo_{n}": "un motivo cualquiera" for n in ("baja", "media", "alta")}
    assert ro.PorCarga(**m, baja="balanced", media="balanced", alta="max").alta == "max"
    with pytest.raises(ValueError, match="se contradice"):
        ro.PorCarga(**m, baja="max", media="balanced", alta="max")


def test_lo_decidido_por_separado_se_vuelve_a_decidir(ollama):
    vieja = {"perfil": "max", "motivo": "x", "por": "ollama"}
    ro._ruta().write_text(json.dumps({"decisiones": {"apps=warp|baja||max": vieja, "juego=a.exe|stream=": vieja,
                                                     "apps=paint|baja||": {**vieja, "por": "usuario"}}}), encoding="utf-8")
    assert set(ro.leer()["decisiones"]) == {"juego=a.exe|stream=", "apps=paint|baja||"}
