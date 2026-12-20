import time
from types import SimpleNamespace

from luna import prueba_stream, red_router as red


def test_lee_puerta_activa_y_ping_de_windows(monkeypatch):
    rutas = """
    0.0.0.0 0.0.0.0 192.168.2.1 192.168.2.40 2
    0.0.0.0 0.0.0.0 192.168.0.1 192.168.0.7 25
    """
    assert red.puerta_en_rutas(rutas, "192.168.0.7") == "192.168.0.1"
    monkeypatch.setattr(red.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="Respuesta: tiempo=1ms TTL=64\nRespuesta: tiempo<1m TTL=64\nRequest timed out.\n"
    ))
    assert red.ping_router("192.168.0.1", veces=3) == {"ms": 0.8, "perdida_pct": 33}


def test_recomendacion_solo_si_hay_latencia_bajo_carga():
    muestra = {"lan": {"ms": 1, "perdida_pct": 0}, "wan": {}, "tipo": "cable"}
    prueba = {"base": 25, "fases": {"subida": {"ms": 78, "muestras": 4, "mbps": 15},
                                   "bajada": {"ms": 29, "muestras": 4, "mbps": 80}}}
    plan = " ".join(red._plan(muestra, prueba))
    assert "SQM" in plan and "subida 13.5 Mbps" in plan
    assert "con tráfico de subida." in plan
    muestra["lan"]["perdida_pct"] = 10
    assert "cable Ethernet" in red._plan(muestra, prueba)[0]
    muestra["lan"]["perdida_pct"] = 0
    assert "prueba router bajo carga" in red._plan(muestra, {})[0]


def test_comando_guarda_muestras_y_describe_router(tmp_path, monkeypatch):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    muestra = {"t": time.time(), "puerta": "192.168.0.1", "tipo": "cable",
               "lan": {"ms": 0.5, "perdida_pct": 0},
               "wan": {"ms": 52, "jitter_ms": 3, "perdida_pct": 0}}
    red.guardar(cfg, muestra)
    monkeypatch.setattr(red, "medir", lambda: (_ for _ in ()).throw(AssertionError("solo leer sensor")))
    texto = prueba_stream.atajo("configura mi router", cfg)
    assert "192.168.0.1" in texto and "52 ms" in texto and "0.5 ms" in texto
    assert "marca, el modelo y el firmware" in texto
    assert red.ultima(cfg) == muestra


def test_no_se_hace_prueba_bajo_carga_durante_el_juego(tmp_path, monkeypatch):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    monkeypatch.setattr(red, "en_partida_o_directo", lambda _: True)
    monkeypatch.setattr(red, "_medir_carga", lambda _: (_ for _ in ()).throw(AssertionError("no medir")))
    avisos = []
    texto = red.atajo("prueba router bajo carga", cfg, avisar=avisos.append)
    assert "queda pendiente" in texto and not avisos
