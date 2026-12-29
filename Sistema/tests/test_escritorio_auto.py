"""Escritorio automático (2026-12-19): Juego también es stream, Música, y Limpio si no hay actividad."""
from luna import vigia
from luna.herramientas import norbanner


def _preparar(monkeypatch, tema="Juego"):
    puesto = {"tema": tema, "aplicados": []}
    vigia._escritorio_auto.update(foto=None, objetivo=None)
    monkeypatch.setattr(vigia, "_tema_puesto", lambda: puesto["tema"])
    monkeypatch.setattr(vigia, "_musica_suena", lambda: puesto.get("musica", False))
    monkeypatch.setattr(norbanner, "temas", lambda d=None: ["Música", "Juego", "Limpio", "Home"])
    monkeypatch.setattr(norbanner, "foto_escritorio", lambda d=None: {"widgets": [{"kind": "luna_chat"}], "arrange": "free"})

    def aplicar(nombre):
        puesto["tema"] = nombre
        puesto["aplicados"].append(nombre)
        return nombre

    def foto(estado):
        puesto["tema"] = "vuelta"
        puesto["aplicados"].append("vuelta")

    monkeypatch.setattr(norbanner, "aplicar_escritorio", aplicar)
    monkeypatch.setattr(norbanner, "aplicar_foto", foto)
    return puesto


def test_juego_y_obs_ponen_el_escritorio_juego(monkeypatch):
    puesto = _preparar(monkeypatch, "Música")
    vigia.seguir_escritorio(None, "obs64.exe", log=lambda t: None, inactivo=0)
    assert puesto["aplicados"] == ["Juego"]
    vigia.seguir_escritorio("RobloxPlayerBeta.exe", None, log=lambda t: None, inactivo=0)
    assert puesto["aplicados"] == ["Juego"]


def test_sin_actividad_pone_limpio_y_al_volver_regresa(monkeypatch):
    puesto = _preparar(monkeypatch, "Juego")
    vigia.seguir_escritorio(None, None, log=lambda t: None, inactivo=10)
    assert puesto["aplicados"] == []
    vigia.seguir_escritorio(None, None, log=lambda t: None, inactivo=vigia.INACTIVIDAD_S)
    assert puesto["aplicados"] == ["Limpio"]
    vigia.seguir_escritorio(None, None, log=lambda t: None, inactivo=0)
    assert puesto["aplicados"] == ["Limpio", "Home"]


def test_la_musica_gana_al_reposo_y_el_juego_gana_a_la_musica(monkeypatch):
    puesto = _preparar(monkeypatch, "Juego")
    puesto["musica"] = True
    vigia.seguir_escritorio(None, None, log=lambda t: None, inactivo=999)
    assert puesto["aplicados"] == ["Música"]
    vigia.seguir_escritorio("juego.exe", None, log=lambda t: None, inactivo=0)
    assert puesto["aplicados"] == ["Música", "Juego"]


def test_el_pedido_del_escritorio_de_juego_y_stream_esta_ensenado():
    import json
    from pathlib import Path
    pedidos = json.loads(Path(vigia.__file__).parent.joinpath("conocimiento", "pedidos_escritorio.json").read_text(encoding="utf-8"))
    frases = [p["frase"] for p in pedidos["pedidos"]]
    assert any("el escritorio de juego es el de stream" in f for f in frases)
    assert any("las luces led en el escritorio limpio" in f for f in frases)
    assert any("el escritoriuo de limpio debe de apagar todo" in f for f in frases)
    assert any("luna debe bajar ese instalador y configurarlo sola" in f for f in frases)


SIN = {"log": lambda t: None}


def test_home_es_el_de_siempre_y_cada_cosa_abre_el_suyo(monkeypatch):
    """2026-12-27, usuario: "por defecto en home; si abro un juego se quita home y se abre juegos; si quito el juego se regresa"."""
    puesto = _preparar(monkeypatch, "Juego")
    monkeypatch.setitem(vigia._escritorio_auto, "objetivo", "arranque")  # Luna se reinició con Juego puesto
    dicho = []
    vigia.seguir_escritorio(None, None, log=dicho.append, inactivo=0)
    vigia.seguir_escritorio("RobloxPlayerBeta.exe", None, log=dicho.append, inactivo=0)
    assert puesto["aplicados"] == ["Home", "Juego"] and "porque está abierto RobloxPlayerBeta.exe" in dicho[-1]
    vigia.seguir_escritorio(None, None, log=dicho.append, inactivo=0)
    assert puesto["tema"] == "vuelta" and "Home de vuelta, porque se cerró el juego" in dicho[-1]  # con los widgets que tenías


def test_entre_canciones_no_se_sale_de_musica(monkeypatch):
    puesto = _preparar(monkeypatch, "Home")
    puesto["musica"] = True
    vigia.seguir_escritorio(None, None, **SIN, inactivo=0)
    puesto["musica"] = False
    vigia.seguir_escritorio(None, None, **SIN, inactivo=0)
    assert puesto["tema"] == "Música"
    vigia._escritorio_auto["musica"] -= vigia.MUSICA_GRACIA_S + 1
    vigia.seguir_escritorio(None, None, **SIN, inactivo=0)
    assert puesto["tema"] == "vuelta"


def test_solo_cuenta_la_actividad_de_verdad(monkeypatch):
    from collections import deque

    from luna import actividad as ac
    monkeypatch.setattr(ac, "_e", {"pos": None, "real": None, "chicos": deque(), "visto": None})
    ac.notar(False, (100, 100), 0)
    y = 100
    for i in range(1, 60):  # un píxel cada 20 s, siempre para el mismo lado; Windows además recibe señales de un aparato
        y -= 1
        ac.notar(False, (100, y), i * 20)
    assert ac._e["real"] == 0
    ac.notar(True, (100, y), 1181)  # una tecla
    assert ac._e["real"] == 1181
    ac.notar(False, (140, y), 1190)  # movió el ratón
    assert ac._e["real"] == 1190
    for i in range(4):  # moverlo despacito también cuenta
        ac.notar(False, (141 + i, y), 1195 + i * 0.3)
    assert ac._e["real"] > 1195
    ac.notar(False, None, 1200)  # bloqueada: no se ve el cursor
    ac.notar(False, (144, y), 9000)  # despertó de la suspensión
    assert ac._e["real"] == 9000


def test_suspende_solo_cuando_toca(monkeypatch):
    from luna import actividad, semana_uso
    hecho, pide = [], {"x": 2}
    monkeypatch.setattr(actividad, "suspender", lambda: hecho.append(1))
    monkeypatch.setattr(actividad, "piden_despierta", lambda: pide["x"])
    monkeypatch.setattr(semana_uso, "activo", lambda cfg: True)
    assert vigia.segundos_para_suspender({"vigia": {}}) is None  # semana de uso y sin tiempo elegido: como la tenga Windows
    assert vigia.segundos_para_suspender({"vigia": {"suspender_min": 15}}) == 900
    assert vigia.segundos_para_suspender({"vigia": {"suspender_min": 0}}) is None
    assert not vigia.suspender_si_toca(899, 900, lambda t: None)
    assert not vigia.suspender_si_toca(99999, 900, lambda t: None)  # un video
    pide["x"] = 1  # un programa pide que no se duerma: se le espera más, no para siempre
    assert not vigia.suspender_si_toca(3599, 900, lambda t: None) and hecho == []
    assert vigia.suspender_si_toca(3600, 900, lambda t: None) and hecho.pop()
    pide["x"] = 0
    assert not vigia.suspender_si_toca(9999, None, lambda t: None) and hecho == []
    assert vigia.suspender_si_toca(901, 900, lambda t: None) and hecho == [1]
