from luna import obs
from unittest.mock import patch


def _equipo():
    return {"red": "cable", "subida_mbps": 13.9, "latencia": {"perdida_pct": 0, "jitter_ms": 6.9},
            "plataforma": "YouTube", "ancho": 1920, "nucleos": 8, "nvenc": True, "av1": True, "libre_gib": 845}


def test_obs_calcula_directo_y_grabacion_por_separado():
    datos = _equipo()
    plan, avisos = obs.calcular_plan(datos)
    # 13.9 Mbps * 0.65 - audio = 8875 kbps: el mejor del catálogo que cabe es 1080p60 a 8000.
    assert plan.stream.model_dump() == {"resolucion": "1080p", "fps": 60, "bitrate_kbps": 8000, "codec": "h264"}
    assert plan.grabar.model_dump() == {"resolucion": "1080p", "fps": 60, "codec": "av1", "calidad_cq": 18}
    assert not avisos
    datos.update(subida_mbps=0.0)
    offline, avisos = obs.calcular_plan(datos)
    assert offline.stream is None and avisos
    assert offline.grabar == plan.grabar


def test_obs_respeta_limite_plataforma_y_reduce_con_mala_red():
    datos = {**_equipo(), "plataforma": "Twitch", "subida_mbps": 25.0}
    plan, _ = obs.calcular_plan(datos)
    assert plan.stream.bitrate_kbps == 6000
    datos.update(subida_mbps=9.0, red="wifi", latencia={"perdida_pct": 10, "jitter_ms": 18})
    plan, _ = obs.calcular_plan(datos)
    assert (plan.stream.resolucion, plan.stream.fps, plan.stream.bitrate_kbps) == ("720p", 30, 3000)


def test_obs_solo_elige_del_catalogo():
    """Regla: catálogo cerrado. Cualquier subida da un perfil que EXISTE en el catálogo (o ninguno)."""
    validos = {(p["resolucion"], p["fps"], p["bitrate_kbps"]) for p in obs.CATALOGO["stream"]}
    for subida in (0.5, 2, 3.7, 5, 8, 11, 13.9, 40, 500):
        plan, _ = obs.calcular_plan({**_equipo(), "subida_mbps": subida})
        assert plan.stream is None or (plan.stream.resolucion, plan.stream.fps, plan.stream.bitrate_kbps) in validos


def test_obs_catalogo_de_config_invalido_se_ignora():
    cfg = {"obs": {"catalogo": {"stream": [{"nombre": "loco", "resolucion": "4k", "fps": 240, "bitrate_kbps": 90000,
                                            "codec": "h264"}],
                                "grabar": obs.CATALOGO["grabar"]}}}
    assert obs.catalogo(cfg)["stream"] == []  # fuera de esquema/rango: no llega a OBS


def _log_obs(carpeta, nombre, texto):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / nombre).write_text(texto, encoding="utf-8")


def test_obs_no_se_toca_en_vivo(tmp_path, monkeypatch):
    """Regla: nunca tocar OBS mientras transmite o graba."""
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs, "_abierto", lambda: True)
    _log_obs(tmp_path / "logs", "2026-12-14 20-00-00.txt", "==== Streaming Start ===============\n")
    assert obs.en_vivo() == "transmitiendo"
    texto, ok = obs.configurar({}, lambda *a: True)
    assert not ok and "en vivo" in texto
    import pytest
    with pytest.raises(RuntimeError, match="en vivo"):
        obs.aplicar({}, None, {})
    _log_obs(tmp_path / "logs", "2026-12-14 20-00-00.txt",
             "==== Streaming Start ====\n==== Streaming Stop ====\n==== Recording Start ====\n")
    assert obs.en_vivo() == "grabando"
    assert "en vivo" in obs.revertir({}, lambda *a: True)
    _log_obs(tmp_path / "logs", "2026-12-14 20-00-00.txt", "==== Recording Start ====\n==== Recording Stop ====\n")
    assert obs.en_vivo() is None


def test_obs_escena_de_programa_y_vista_previa():
    texto = (
        "20:59:10.773: Switched to Preview/Program mode\n"
        "21:48:29.472: User switched Program to scene 'Juego'\n"
        "21:51:33.048: User switched Program to scene 'Escritorio'\n"
        "21:51:33.373: User switched to scene 'Juego'\n"
    )
    assert obs._escenas_al_aire(texto) == ("Escritorio", "Juego", True)
    regular = "21:53:00.000: Switched to regular Preview mode\n"
    cambio = "21:53:03.000: User switched to scene 'Pausa'\n"
    assert obs._escenas_al_aire(texto + regular + cambio) == ("Pausa", None, False)
    assert obs._escenas_al_aire(cambio, True) == (None, "Pausa", True)


def test_obs_metricas_del_log():
    texto = ("Output 'adv_stream': Number of skipped frames due to encoding lag: 30/3000 (1.0%)\n"
             "Video stopped, number of skipped frames due to encoding lag: 30/3000 (1.0%)\n"
             "Number of lagged frames due to rendering lag/stalls: 6/3000 (0.2%)\n"
             "Output 'adv_stream': Number of dropped frames due to insufficient bandwidth/connection stalls: 45 (1.5%)\n"
             "==== Streaming Start ====\n")
    m = obs.metricas_log(texto)
    assert m["codificacion_pct"] == 1.0 and m["render_pct"] == 0.2 and m["red_pct"] == 1.5 and m["stream"]


def test_obs_comparar_detecta_que_empeoro(tmp_path, monkeypatch):
    """Medir, no opinar: si tras el cambio se pierden más fotogramas, se dice y se ofrece revertir."""
    import os
    from datetime import datetime
    logs = tmp_path / "logs"
    bueno = "Video stopped, number of skipped frames due to encoding lag: 0/3000 (0.0%)\nNumber of lagged frames due to rendering lag/stalls: 0/3000 (0.0%)\n"
    malo = "Video stopped, number of skipped frames due to encoding lag: 300/3000 (10.0%)\nNumber of lagged frames due to rendering lag/stalls: 0/3000 (0.0%)\n"
    _log_obs(logs, "2026-12-13 20-00-00.txt", bueno)
    _log_obs(logs, "2026-12-14 21-00-00.txt", malo)
    os.utime(logs / "2026-12-13 20-00-00.txt", (datetime(2026, 12, 13, 21).timestamp(),) * 2)
    os.utime(logs / "2026-12-14 21-00-00.txt", (datetime(2026, 12, 14, 22).timestamp(),) * 2)
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs, "_ultimo_cambio", lambda: (datetime(2026, 12, 14, 12), {"antes": {}}))
    monkeypatch.setattr(obs, "_sensores_entre", lambda *a: None)
    r = obs.comparar_sesiones({})
    assert "EMPEORÓ" in r and "luna obs revertir" in r


def test_analizar_audio_mide_picos_y_detecta_clipping(tmp_path):
    archivo = tmp_path / "prueba.mkv"
    archivo.write_bytes(b"mkv")
    probe = '{"streams":[{"index":1,"codec_type":"audio"},{"index":2,"codec_type":"audio"}]}'
    salida = [
        type("Result", (), {"returncode": 1, "stdout": "", "stderr":
                                 "Stream #0:1: Audio: aac\nStream #0:2: Audio: aac"})(),
        type("Result", (), {"returncode": 0, "stdout": "", "stderr": "mean_volume: -14.0 dB\\nmax_volume: 0.0 dB"})(),
        type("Result", (), {"returncode": 0, "stdout": "", "stderr": "mean_volume: -24.0 dB\\nmax_volume: -12.0 dB"})(),
    ]
    with patch.object(obs.subprocess, "run", side_effect=salida):
        analisis = obs.analizar_audio(archivo)
    assert analisis["pistas"][0]["clipping"] is True
    assert analisis["pistas"][0]["reducir_db"] == 6.0
    assert analisis["pistas"][1]["clipping"] is False
    assert analisis["pistas"][1]["reducir_db"] == 0


def test_aplicar_niveles_audio_respalda_y_reduce_solo_pistas_necesarias(tmp_path, monkeypatch):
    import json

    escena = tmp_path / "basic" / "scenes" / "MiSistema.json"
    escena.parent.mkdir(parents=True)
    escena.write_text(json.dumps({"sources": [
        {"name": "Micrófono", "id": "wasapi_input_capture", "volume": 1.0},
        {"name": "Discord", "id": "wasapi_process_output_capture", "volume": 1.0},
        {"name": "Juego", "id": "game_capture", "volume": 1.0},
    ]}), encoding="utf-8")
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs.psutil, "process_iter", lambda *_: [])
    resultado = obs.aplicar_niveles_audio({"pistas": [
        {"nombre": "Micrófono", "reducir_db": 6.0}, {"nombre": "Discord", "reducir_db": 0.0}]})
    guardada = json.loads(escena.read_text(encoding="utf-8"))
    assert guardada["sources"][0]["volume"] == 10 ** (-6 / 20)
    assert guardada["sources"][1]["volume"] == 1.0
    assert "próximo inicio de OBS" in resultado
    assert list(escena.parent.glob("MiSistema.antes-audio-*.bak"))
