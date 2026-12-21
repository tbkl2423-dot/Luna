"""Prueba de stream y juegos (2026-12-18): solo lee y dice qué revisar."""
from luna import prueba_stream


def test_reconoce_el_pedido_del_usuario():
    assert prueba_stream.PEDIDO.search("voy a estar en stream dile a luna q aga un test de stream y de juegos en general")
    assert prueba_stream.PEDIDO.search("prueba el directo")
    assert not prueba_stream.PEDIDO.search("pon el escritorio de juegos")


def test_separa_los_dos_pedidos(monkeypatch):
    monkeypatch.setattr(prueba_stream, "correr", lambda cfg: "STREAM")
    monkeypatch.setattr(prueba_stream, "correr_juegos", lambda cfg: "JUEGOS")
    assert prueba_stream.atajo("haz un test de juegos", {}) == "JUEGOS"
    assert prueba_stream.atajo("voy a estar en stream, haz un test de juegos", {}) == "JUEGOS"
    assert prueba_stream.atajo("haz un test de stream", {}) == "STREAM"
    assert prueba_stream.atajo("haz un test de stream y juegos", {}) == "STREAM\n\nJUEGOS"


def test_juegos_mide_fps_reales_y_latencia_por_defecto(tmp_path, monkeypatch):
    from luna import fps, red_router, sensores, vigia

    muestra = {"wan": {"ms": 31.0, "jitter_ms": 2.1, "perdida_pct": 0}, "lan": {}}
    monkeypatch.setattr(red_router, "ultima", lambda cfg: muestra)
    monkeypatch.setattr(sensores, "latencia", lambda: (_ for _ in ()).throw(AssertionError("solo leer sensor")))
    monkeypatch.setattr(sensores, "leer", lambda inv: {"ram_pct": 40})
    monkeypatch.setattr(vigia, "detectar_juego", lambda cfg: "juego.exe")
    monkeypatch.setattr(vigia, "_estado", lambda cfg: tmp_path / "vigia_estado.json")
    mediciones = []

    def medir(juego):
        mediciones.append(juego)
        return {"fps": 72.5, "fps_1pc_bajo": 51.0, "cuadros": 850}, ""

    monkeypatch.setattr(fps, "medir_actual", medir)
    texto = prueba_stream.atajo("test de juegos", {})
    assert mediciones == ["juego.exe"]
    assert "1.1.1.1): 31.0 ms" in texto and "FPS reales: 72.5" in texto
    assert "Bitrate" not in texto and "OBS" not in texto
    monkeypatch.setattr(vigia, "detectar_juego", lambda cfg, procesos=None: None)
    assert "FPS sin medir" in prueba_stream.atajo("test de juegos", {})
    assert mediciones == ["juego.exe"]


def test_detecta_y_captura_roblox_aunque_no_reporte_ventana(tmp_path, monkeypatch):
    import psutil
    from types import SimpleNamespace

    from luna import fps, red_router, sensores, vigia

    ventana_invisible = SimpleNamespace(info={"name": "RobloxPlayerBeta.exe"})
    monkeypatch.setattr(psutil, "process_iter", lambda _: iter([ventana_invisible]))
    monkeypatch.setattr(vigia, "detectar_juego", lambda cfg, procesos=None: next(
        (p.info["name"] for p in procesos), None) if procesos is not None else None)
    monkeypatch.setattr(red_router, "ultima", lambda cfg: {"wan": {"ms": 17, "jitter_ms": 1, "perdida_pct": 0},
                                                           "lan": {}})
    monkeypatch.setattr(sensores, "leer", lambda inv: {})
    monkeypatch.setattr(vigia, "_estado", lambda cfg: tmp_path / "vigia.json")

    mensajes = []
    llamadas = []

    def capturar(juego, avisar):
        llamadas.append(juego)
        avisar(f"Captura confirmada: cuadros de {juego}.")
        return {"fps": 60, "fps_1pc_bajo": 47, "cuadros": 650}, ""

    monkeypatch.setattr(fps, "medir_actual", capturar)
    texto = prueba_stream.atajo("ya esta roblox puedes verlo", {}, avisar=mensajes.append)
    assert llamadas == ["RobloxPlayerBeta.exe"]
    assert "Test de juegos en curso" in mensajes[0]
    assert any("Captura confirmada" in mensaje for mensaje in mensajes)
    assert "Proceso de juego detectado: RobloxPlayerBeta.exe" in texto
    assert "FPS reales: 60" in texto


def test_directo_le_solo_el_sensor_y_no_inicia_comprobacion_externa(monkeypatch):
    from luna import obs, red_router, sensores

    medicion = {"tipo": "cable", "wan": {"ms": 42.0, "jitter_ms": 1, "perdida_pct": 0}, "lan": {}}
    monkeypatch.setattr(red_router, "ultima", lambda cfg: medicion)
    monkeypatch.setattr(sensores, "velocidad_guardada", lambda cfg: {})
    def nunca(*a, **k):
        raise AssertionError("no se esperan pruebas adicionales de internet")
    monkeypatch.setattr(sensores, "latencia", nunca)
    monkeypatch.setattr(sensores, "velocidad", nunca)
    monkeypatch.setattr(prueba_stream, "revisar_youtube", nunca)
    monkeypatch.setattr(sensores, "leer", lambda cfg: {})
    monkeypatch.setattr(obs, "auditar_directo", lambda cfg: {
        "en_directo": True, "red": {"sensor": medicion, "latencia_tcp_cloudflare": medicion["wan"]},
        "bitrate_configurado_kbps": 7000,
    })
    assert "latencia 42.0 ms" in prueba_stream.atajo("test de stream", {})


def test_avisa_bitrate_alto_audio_silenciado_y_wifi():
    obs = {"codificador": "obs_x264", "bitrate_configurado_kbps": 9000, "escena_programa": "Juego",
           "captura_juego_en_escena": True, "audio_fuentes": [{"fuente": "Micrófono", "en_escena": True,
                                                               "silenciada": True}], "red": {}}
    bien, revisar = prueba_stream._evaluar(obs, ("wifi", True), {"subida_mbps": 10}, {"ram_pct": 40})
    texto = " ".join(revisar)
    assert "wifi" in texto and "bájalo" in texto and "Micrófono" in texto and "NVENC" in texto


def test_youtube_encuentra_el_directo_del_canal():
    html = '<link rel="canonical" href="https://www.youtube.com/watch?v=abcDEF12345">'
    urls = []
    assert prueba_stream.id_directo("@micanal", abrir=lambda u: urls.append(u) or html) == "abcDEF12345"
    assert urls == ["https://www.youtube.com/@micanal/live"]
    assert prueba_stream._canal_de("revisa youtube https://www.youtube.com/@mi.canal-1/live") == "@mi.canal-1"
    assert prueba_stream.PEDIDO_YT.search("debe revisar el stream de YT")


def test_youtube_avisa_si_recibe_menos_calidad():
    yt = {"en_directo": True, "titulo": "x", "altura_anunciada": 720, "fps_anunciados": 30,
          "acceso_medios": {"video": {"http": 206, "bytes_recibidos": 2048}, "audio": {"http": 500, "bytes_recibidos": 0}}}
    bien, revisar = prueba_stream._evaluar_yt(yt, {"video": {"OutputCY": "1080", "FPSCommon": "60"}})
    assert any("en directo" in b for b in bien) and any("video del directo carga" in b for b in bien)
    assert any("720p" in r for r in revisar) and any("audio" in r for r in revisar)


def test_youtube_403_no_es_falla_del_directo():
    yt = {"en_directo": True, "titulo": "x", "acceso_medios": {"video": {"http": 403, "bytes_recibidos": 0},
                                                               "audio": "sin segmento accesible"}}
    _, revisar = prueba_stream._evaluar_yt(yt, {})
    assert revisar == []


def test_resultados_del_directo_desde_el_log_de_obs():
    log = ("18:59:44.423: ==== Streaming Start ====\n"
           "22:51:49.470: Output 'adv_stream': Total frames output: 834921 (835490 attempted)\n"
           "22:51:49.470: Output 'adv_stream': Number of lagged frames due to rendering lag/stalls: 121 (0.0%)\n"
           "22:51:49.470: Output 'adv_stream': Number of dropped frames due to insufficient bandwidth/connection stalls: 569 (0.1%)\n"
           "22:51:49.470: Video stopped, number of skipped frames due to encoding lag: 151/835502 (0.0%)\n"
           "22:51:49.473: ==== Streaming Stop ====\n")
    r = prueba_stream.resultados_obs(log)
    assert r == {"inicio": "18:59:44", "fin": "22:51:49", "enviados": (834921, 835490), "red": 569, "render": 121,
                 "codificacion": (151, 835502), "reconexiones": 0}
    assert prueba_stream.PEDIDO_RESULTADOS.search("termine el stream dime los resultados")


def test_todo_bien():
    obs = {"codificador": "obs_nvenc_h264_tex", "bitrate_configurado_kbps": 6000, "escena_programa": "Juego",
           "captura_juego_en_escena": True, "audio_fuentes": [], "red": {}}
    _, revisar = prueba_stream._evaluar(obs, ("cable", True), {"subida_mbps": 20},
                                        {"gpu_temp_c": 60, "cpu_temp_c": 60, "ram_pct": 40})
    assert revisar == []


def test_arregla_obs_en_vivo_va_a_obs_y_da_pasos_a_mano(monkeypatch):
    """2026-12-20: «arregla obs para el stream» caía en el agente de diseño."""
    from luna import cadena, obs, obs_vivo

    monkeypatch.setattr(obs_vivo, "_obs_abierto", lambda: False)  # sin obs-websocket: pasos a mano
    monkeypatch.setattr(obs, "en_vivo", lambda: "transmitiendo")
    monkeypatch.setattr(obs, "auditar_directo", lambda **k: {
        "escena_programa": "Escritorio", "captura_juego_en_escena": False, "avisos_red_obs": 0,
        "audio_fuentes": [{"fuente": "Escritorio (todo)", "en_escena": True, "silenciada": True}]})
    r = cadena.respuesta_directa("arregla obs para el stream", {}, lambda *a, **k: False)
    assert r["agente"] == "optimizacion" and "no lo toco en vivo" in r["respuesta"]
    assert "«Escritorio» no tiene captura" in r["respuesta"] and "bocina" in r["respuesta"]
