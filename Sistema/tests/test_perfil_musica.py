"""Cuánto gasta la música según lo que haces (2026-12-23): sin ventanas reales ni Ollama."""
import pytest

from luna import equipo_ia, estilo_musica, perfil_musica as pm


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "PUBLICO", tmp_path / "perfil.json")
    monkeypatch.setattr(pm, "_guardado", lambda: tmp_path / "decidido.json")
    monkeypatch.setattr(equipo_ia, "_huella", lambda: "16GB-16")
    e = {"t": 100.0, "ve": "musica", "cpu": 10, "uso": "auto", "pedidos": []}
    monkeypatch.setattr(estilo_musica, "leer", lambda: {"uso": e["uso"]})

    def decide(cfg, saturada):
        e["pedidos"].append(saturada)
        return {"video": True, "cuadros": 30 if saturada else 60, "motivo": "medido", "huella": "16GB-16"}
    x = pm.Perfil({}, enfrente=lambda: e["ve"], decidir=decide, ahora=lambda: e["t"], cpu=lambda: e["cpu"], aparte=False)

    def pasa(s, **cambios):
        e.update(cambios)
        for _ in range(int(s)):
            e["t"] += 1
            r = x.mira(jugando=e.get("juego", False))
        return r
    x.pasa, x.e = pasa, e
    return x


def test_aligera_al_trabajar_y_vuelve_al_mirar_el_escritorio(p):
    assert p.pasa(2) == "completo" and p.con_video()
    assert p.pasa(2, ve="otra") == "completo"  # asomarse a otra ventana un momento no lo quita
    assert p.pasa(4) == "audio" and not p.con_video()
    assert p.pasa(3, ve=None) == "audio"  # el menú Inicio o la barra musical no cambian lo que haces
    assert p.pasa(1, ve="musica") == "completo"


def test_jugando_siempre_solo_audio_y_se_puede_mandar_a_mano(p):
    assert p.pasa(1, juego=True) == "audio"
    assert p.pasa(1, juego=False, uso="audio") == "audio" and p.pasa(9, uso="completo", ve="otra") == "completo"


def test_ollama_decide_una_vez_por_equipo_y_otra_si_se_satura(p):
    p.pasa(200)
    assert p.e["pedidos"] == [None] and p.decision["cuadros"] == 60
    p.pasa(70, cpu=95)
    assert p.e["pedidos"] == [None] and p.actual == "completo"  # recién decidió: no insiste
    p.pasa(1900)
    assert p.e["pedidos"][:2] == [None, 95] and p.decision["cuadros"] == 30


def test_jugando_no_se_despierta_a_ollama(p):
    p.pasa(300, juego=True)
    assert p.e["pedidos"] == []


def test_cuenta_lo_que_se_ve_no_quien_tiene_el_foco():
    assert pm.clasificar("Progman", "") == pm.clasificar("Clase", "Moon Desktop") == "musica"
    assert pm.clasificar("Chrome_WidgetWin_1", "Correo") == "otra" and pm.clasificar("Chrome_WidgetWin_1", "Spotify", web=True) is None
    assert pm.clasificar("Clase", pm.BARRA) is None
    assert pm.resumir(["musica"] * 25 + ["otra"] * 15) == "musica" and pm.resumir(["musica"] * 15 + ["otra"] * 25) == "otra"
    assert pm.resumir([None] * 40) is None


def test_saturada_nunca_se_queda_igual(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "_guardado", lambda: tmp_path / "d.json")
    monkeypatch.setattr("luna.equipo.leer", lambda: {})
    monkeypatch.setattr("luna.equipo.resumen", lambda e: "PC de prueba")
    monkeypatch.setattr("luna.herramientas.sistema.bitacora", lambda *a, **k: None)
    monkeypatch.setattr("luna.cerebro._modelo", lambda cfg: "m")
    monkeypatch.setattr("luna.nucleo.chat_json", lambda *a, **k: pm.Decision(video=True, cuadros=60, motivo="Aguanta todo sin problema."))
    from contextlib import nullcontext
    monkeypatch.setattr("luna.nucleo.turno_ollama", lambda timeout=0: nullcontext())
    (tmp_path / "d.json").write_text('{"video": true, "cuadros": 60, "motivo": "x"}')
    assert pm.decidir({}, saturada=92)["cuadros"] == 30
    assert pm.decidir({}, saturada=92)["cuadros"] == 20
