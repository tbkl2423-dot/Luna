"""Luna nota las conexiones nuevas que se pierden aunque el ping salga bien (2026-12-29)."""
import time
from datetime import datetime, timedelta

from luna import centinela, nucleo, red_ia


def _m(jitter=5, perdida=0):
    return {"lan": {"ms": 0.5, "perdida_pct": 0}, "wan": {"ms": 50, "jitter_ms": jitter, "perdida_pct": perdida}}


def _pon(monkeypatch, malas, nuevas=20, abierta=0):
    ahora = time.time()
    monkeypatch.setattr(red_ia, "_muestras", lambda cfg: [(ahora - i * 60, _m(500 if i < malas else 5)) for i in range(50)][::-1])
    pruebas = []
    monkeypatch.setattr(red_ia, "comparar", lambda: pruebas.append(1) or {"nuevas": {"1.1.1.1": nuevas, "8.8.8.8": 15}, "abierta": abierta})
    return pruebas


def test_los_saltos_ya_no_se_esconden_en_la_mediana(monkeypatch):
    _pon(monkeypatch, 10)
    h = red_ia.historial(red_ia._muestras({}))
    assert h["hora"] == 20 and h["router_mal"] == 0


def test_sano_no_prueba_ni_molesta(monkeypatch):
    pruebas = _pon(monkeypatch, 2)
    assert red_ia.revisar({}) == (False, "", None) and not pruebas


def test_la_causa_la_decide_ollama(monkeypatch):
    _pon(monkeypatch, 15)
    preguntas = []

    def chat(cfg, m, mensajes, esquema, **k):
        preguntas.append(mensajes[0]["content"])
        if "respuesta" in esquema.model_fields:
            return esquema(respuesta="tramo_b" if "tramo_b" in mensajes[0]["content"] else "a_varios")
        return esquema(se_nota="Las páginas tardan.", que_hacer="Llama a tu compañía.")
    monkeypatch.setattr(nucleo, "chat_json", chat)
    mal, texto, causa = red_ia.revisar({"cerebro": {"modelo": "x"}})
    assert mal and causa == "proveedor" and "20 %" in texto and "compañía" in texto
    assert "20 de cada 100" in preguntas[0]  # decide con lo medido


def test_sin_ollama_dice_lo_medido_y_no_adivina(monkeypatch):
    _pon(monkeypatch, 15)

    def caido(*a, **k):
        raise OSError("apagado")
    monkeypatch.setattr(nucleo, "chat_json", caido)
    mal, texto, causa = red_ia.revisar({"cerebro": {"modelo": "x"}})
    assert mal and causa is None and "Causa" not in texto


def test_el_centinela_avisa_y_no_prueba_en_cada_vuelta(monkeypatch):
    import contextlib
    veces = []
    monkeypatch.setattr(nucleo, "turno_ollama", lambda timeout=0: contextlib.nullcontext())
    monkeypatch.setattr(red_ia, "revisar", lambda cfg: veces.append(1) or (True, "falla", "proveedor"))
    estado, ahora = {}, datetime(2026, 12, 29, 22)
    for minutos in (0, 10, 20, 70):
        assert centinela.internet({}, estado, ahora + timedelta(minutes=minutos))[0]["grave"]
    assert len(veces) == 2


def test_si_se_contradice_no_culpa_a_nadie(monkeypatch):
    _pon(monkeypatch, 15)
    n = []

    def chat(cfg, m, mensajes, esquema, **k):
        if "respuesta" in esquema.model_fields:
            n.append(1)
            return esquema(respuesta=("tramo_a", "tramo_b")[len(n) % 2])
        return esquema(se_nota="Las páginas tardan.", que_hacer="Avísame si sigue.")
    monkeypatch.setattr(nucleo, "chat_json", chat)
    mal, texto, causa = red_ia.revisar({"cerebro": {"modelo": "x"}})
    assert mal and causa == "no_lo_se" and "Todavía no sé la causa" in texto
