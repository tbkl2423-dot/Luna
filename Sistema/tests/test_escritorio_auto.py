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
    assert puesto["aplicados"] == ["Limpio", "vuelta"]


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
