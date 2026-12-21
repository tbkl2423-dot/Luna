"""Luna escanea OBS, los directos y el canal (2026-12-21)."""
from pathlib import Path

from luna import canal, obs, obs_escaneo as oe

LOG = """\
21:00:00.000: 	output resolution: 1920x1080
21:00:00.000: 	fps:               60/1
21:00:01.000: Switched to scene 'Juego'
21:00:02.000: User switched Program to scene 'Juego'
21:00:05.000: 	bitrate:      8000
21:00:06.000: ==== Streaming Start ===============================================
21:00:10.000: [game-capture: 'Captura de juego'] attempting to hook process: RobloxPlayerBeta.exe
21:00:13.000: [game-capture: 'Captura de juego'] attempting to hook process: RobloxPlayerBeta.exe
21:00:16.000: [game-capture: 'Captura de juego'] attempting to hook process: RobloxPlayerBeta.exe
21:00:19.000: [game-capture: 'Captura de juego'] attempting to hook process: RobloxPlayerBeta.exe
21:00:22.000: [game-capture: 'Captura de juego'] attempting to hook process: RobloxPlayerBeta.exe
21:30:06.000: User switched Program to scene 'Escritorio'
22:00:00.000: [game-capture: 'Captura de juego'] attempting to hook process: javaw.exe
22:00:01.000: [game-capture: 'Captura de juego'] gl shared texture capture successful
22:00:01.000: [game-capture: 'Captura de juego'] shared texture capture successful
22:00:06.000: User switched Program to scene 'Juego'
23:59:00.000: Switched to scene 'Juego'
00:30:06.000: Output 'adv_stream': Number of dropped frames due to insufficient bandwidth/connection stalls: 50 (0.1%)
00:30:06.000: Video stopped, number of skipped frames due to encoding lag: 2/100000 (0.0%)
00:30:06.000: ==== Streaming Stop ================================================
"""


def _registro(tmp_path):
    f = tmp_path / "2026-12-20 21-00-00.txt"
    f.write_text(LOG, encoding="utf-8")
    return f


def test_directo_mide_escenas_juegos_y_tiempo_sin_imagen(tmp_path):
    d = oe.directo(_registro(tmp_path))
    assert d["minutos"] == 210  # cruza medianoche
    assert d["bitrate"] == 8000 and d["resolucion"] == "1920x1080" and d["fps"] == "60"
    assert d["al_aire_min"] == {"Juego": 180, "Escritorio": 30}
    assert d["captura_falla"] == ["RobloxPlayerBeta.exe"] and d["captura_ok"] == ["javaw.exe"]
    assert d["sin_imagen_min"] == 30  # Roblox en la escena Juego sin captura: 21:00 → 21:30
    assert d["perdidos"]["red_pct"] == 0.1


def test_contenido_y_capturas_de_ventana(tmp_path):
    lista = [oe.directo(_registro(tmp_path))]
    c = oe.contenido(lista)
    assert c["Minecraft"]["tipo"] == "detalle" and c["Minecraft"]["captura_ok"]
    assert not c["Roblox"]["captura_ok"]
    estado = {"escenas": {"Juego": [("Captura de juego", "game_capture")]}}
    assert oe.capturas_a_crear(lista, estado) == [("Ventana de Roblox", "RobloxPlayerBeta.exe")]
    estado["escenas"]["Juego"].append(("Ventana de Roblox", "window_capture"))
    assert oe.capturas_a_crear(lista, estado) == []


def _plan(bitrate):
    p = next(x for x in obs.CATALOGO["stream"] if x["bitrate_kbps"] == bitrate)
    return obs.Plan(stream=obs.Stream(**{k: p[k] for k in obs.Stream.model_fields}),
                    grabar=obs.Grabar(resolucion="1080p", fps=60, codec="h264", calidad_cq=20), motivo="x" * 60)


def _directo(red=0.0, cod=0.0, gpu=50, bitrate=8000):
    return {"perdidos": {"red_pct": red, "codificacion_pct": cod, "render_pct": 0.0}, "uso": {"gpu_prom": gpu},
            "bitrate": bitrate, "resolucion": "1920x1080", "fps": "60", "juegos": ["javaw.exe"],
            "captura_ok": ["javaw.exe"], "captura_falla": []}


def test_ajustar_baja_si_se_perdio_por_red_y_no_salta_sin_probar():
    cat = obs.catalogo()
    plan, motivos = oe.ajustar(_plan(9000), {}, [_directo(red=2.5)], cat)
    assert plan.stream.bitrate_kbps < 8000 and "red" in motivos[0]
    plan, motivos = oe.ajustar(_plan(9000), {}, [_directo()], cat)
    assert plan.stream.bitrate_kbps == 9000 and "limpios" in motivos[0]   # un escalón sobre 8000 probado
    plan, _ = oe.ajustar(_plan(9000), {}, [_directo(cod=3.0)], cat)
    assert plan.stream.bitrate_kbps < 9000


def test_sin_subida_medida_usa_los_directos_limpios_como_prueba():
    plan = _plan(9000).model_copy(update={"stream": None, "motivo": "Del catálogo: stream «ninguno» y " + "x" * 60})
    nuevo, motivos = oe.ajustar(plan, {"ancho": 1920, "nvenc": True}, [_directo(bitrate=8000)], obs.catalogo())
    assert nuevo.stream.bitrate_kbps == 8000 and "probada" in motivos[0] and "probado en tus directos" in nuevo.motivo
    sucio, _ = oe.ajustar(plan, {}, [_directo(red=3.0)], obs.catalogo())
    assert sucio.stream is None


def test_canal_detecta_negro_silencio_y_volumen_bajo():
    puntos = [600, 1800, 3000]
    vids = [{"negro_s": 20.0, "congelado_s": 0}, {"negro_s": 0, "congelado_s": 0}, {"negro_s": 0, "congelado_s": 0}]
    auds = [{"lufs": -30.0, "pico_db": -6.0, "silencio_s": 20.0}, {"lufs": -28.0, "pico_db": -3.0, "silencio_s": 0},
            {"lufs": -29.0, "pico_db": -0.1, "silencio_s": 0}]
    r = canal.analizar(puntos, vids, auds)
    texto = " ".join(r["problemas"])
    assert "NO SE VE" in texto and "0:10:00" in texto
    assert "NO SE ESCUCHA" in texto and "BAJO" in texto and "satura" in texto
    bien = canal.analizar(puntos, [{"negro_s": 0, "congelado_s": 0}] * 3,
                          [{"lufs": -15.0, "pico_db": -2.0, "silencio_s": 0}] * 3)
    assert bien["problemas"] == []
    # casi silencio (picos de -66.5 dBFS, -70 LUFS) sin aviso de silencedetect: también es «no se escucha»
    mudo = canal.analizar(puntos, [{"negro_s": 0, "congelado_s": 0}] * 3,
                          [{"lufs": -70.0, "pico_db": -66.5, "silencio_s": 0}] * 3)
    assert "NO SE ESCUCHA" in " ".join(mudo["problemas"]) and "3 de 3" in mudo["problemas"][0]


def test_medir_trozos_lee_ffmpeg():
    assert canal.medir_trozo_video("black_start:0 black_end:12.5 black_duration:12.5\nfreeze_duration: 6")[
        "negro_s"] == 12.5
    a = canal.medir_trozo_audio("  Integrated loudness:\n    I:         -18.3 LUFS\n  True peak:\n    Peak:  -1.2 dBFS\n"
                                "silence_duration: 4.0")
    assert a == {"lufs": -18.3, "pico_db": -1.2, "silencio_s": 4.0}
    # silencio que dura hasta el final del trozo: ffmpeg no da silence_duration y antes se escapaba
    assert canal.medir_trozo_audio("silence_start: 0\n    I: -70.0 LUFS\n    Peak: -66.5 dBFS")["silencio_s"] == 20.0


def test_frases_del_canal(monkeypatch):
    from luna import cadena, nucleo
    guardado = {}
    monkeypatch.setattr(nucleo, "cargar_config", lambda *a: {"obs": {}})
    monkeypatch.setattr(nucleo, "guardar_config", lambda c, *a: guardado.update(c))  # nunca el config real
    cfg = {"obs": {}}
    r = cadena.respuesta_directa("mi canal es https://www.youtube.com/@Im_BKL", cfg, lambda *a: False)
    assert guardado["obs"]["canal"] == "https://www.youtube.com/@Im_BKL" and cfg["obs"]["canal"]
    llamadas = []
    monkeypatch.setattr(canal, "revisar_canal", lambda c, **k: llamadas.append(k) or "Canal x: bien")
    r = cadena.respuesta_directa("revisa mi canal, que se vea y se escuche", cfg, lambda *a: False)
    assert "Canal x" in str(r) and llamadas[-1]["a_fondo"] is False
    r = cadena.respuesta_directa("verifica bien los directos y de paso que mida el volumen de esos directos para "
                                 "ver como configurar el audio", cfg, lambda *a: False)
    assert "Canal x" in str(r) and llamadas[-1]["a_fondo"] is True


FUENTES = {"Captura de juego": {"id": "game_capture", "mixers": 3, "filtros": [], "audio": True, "capture_audio": True},
           "Micrófono": {"id": "wasapi_input_capture", "mixers": 5, "filtros": ["compressor_filter", "limiter_filter"],
                         "audio": True, "capture_audio": False},
           "Escritorio (todo)": {"id": "wasapi_output_capture", "mixers": 32, "filtros": [], "audio": True,
                                 "capture_audio": False},
           "Ventana de Roblox": {"id": "window_capture", "mixers": 255, "filtros": [], "audio": False,
                                 "capture_audio": False}}


def _medido(lufs, pico):
    return {"lufs_muestras": lufs, "pico_max": pico}


def test_plan_audio_limitador_audio_de_ventana_y_volumen():
    acciones, texto = canal.plan_audio([_medido([-15.0, -16.0, -14.0], 0.5)], FUENTES)
    tipos = {(a["tipo"], a["fuente"]) for a in acciones}
    # limitador solo en lo que va al directo (pista 1) y no lo tiene; el micro ya lo tiene, Escritorio va a la 6
    assert ("limitador", "Captura de juego") in tipos and ("limitador", "Micrófono") not in tipos
    assert ("limitador", "Escritorio (todo)") not in tipos and ("audio_ventana", "Ventana de Roblox") in tipos
    assert not any(a["tipo"] == "ganancia_micro" for a in acciones) and "bien para YouTube" in " ".join(texto)
    bajo, _ = canal.plan_audio([_medido([-26.0, -25.0], -8.0)], FUENTES)
    assert any(a["tipo"] == "ganancia_micro" and 0 < a["db"] <= 10 for a in bajo)
    assert not any(a["tipo"] == "limitador" for a in bajo)  # sin picos no hace falta


def test_promedio_lufs_en_energia():
    assert canal.promedio_lufs([-14.0, -14.0]) == -14.0
    assert canal.promedio_lufs([-10.0, -30.0]) > -20.0  # el tramo bajito no hunde la media


def test_calidad_de_video_y_plan():
    salida = ("Stream #0:0: Video: h264 (High), yuv420p, 1920x1080, 4715 kb/s, 60 fps, 60 tbr\n"
              "Spatial Information:\nAverage: nan\nTemporal Information:\nAverage: nan\n"
              "frame=  500 fps=8\n[Parsed_blockdetect_0] block mean: 2.2\nSpatial Information:\nAverage: 117.6\n"
              "Temporal Information:\nAverage: 14.9\nframe= 1148 fps=8.3")
    m = canal.medir_trozo_calidad(salida)
    assert m == {"bloques": 2.2, "si": 117.6, "ti": 14.9, "unicos": 1148, "esperados": 1200, "fps": 60.0}
    datos, linea = canal.resumen_calidad({"alto": 1080, "fps": 60}, [m])
    assert datos["fluidez"] == 0.957 and "limpio" in linea and "TIRONES" not in linea
    texto = " ".join(canal.plan_video([datos], 8000))
    assert "Imagen limpia" in texto and "Fluidez bien" in texto
    malo = dict(m, bloques=6.0, unicos=700)
    datos, linea = canal.resumen_calidad({"alto": 720, "fps": 30}, [malo])
    texto = " ".join(canal.plan_video([datos], 8000))
    assert "TIRONES" in linea and "bloques" in texto and "Tirones" in texto and "por debajo de 1080p60" in texto
    quieto = dict(m, ti=1.0, unicos=200)  # pantalla quieta (programando): repetidos no son tirones
    datos, linea = canal.resumen_calidad({"alto": 1080, "fps": 60}, [quieto])
    assert datos["fluidez"] is None and "no aplica" in linea


def test_aplicar_audio_con_obs_cerrado_edita_la_coleccion(tmp_path, monkeypatch):
    import json
    from luna import obs_vivo
    escenas = tmp_path / "basic" / "scenes"
    escenas.mkdir(parents=True)
    (escenas / "MiSistema.json").write_text(json.dumps({"sources": [
        {"name": "Captura de juego", "id": "game_capture", "settings": {}, "filters": [], "mixers": 3},
        {"name": "Ventana de Roblox", "id": "window_capture", "settings": {}, "mixers": 255}]}), encoding="utf-8")
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs_vivo, "_obs_abierto", lambda: False)
    texto, deshacer = canal.aplicar_audio([{"tipo": "limitador", "fuente": "Captura de juego", "umbral_db": -1.0},
                                           {"tipo": "audio_ventana", "fuente": "Ventana de Roblox"}])
    col = {f["name"]: f for f in json.loads((escenas / "MiSistema.json").read_text(encoding="utf-8"))["sources"]}
    assert col["Captura de juego"]["filters"][0]["id"] == "limiter_filter"
    assert col["Captura de juego"]["filters"][0]["settings"]["threshold"] == -1.0
    assert col["Ventana de Roblox"]["settings"]["capture_audio"] is True and col["Ventana de Roblox"]["mixers"] == 3
    assert "Respaldo" in texto and Path(deshacer["respaldo"]).exists()


def _medida(mudos=()):
    return {"muestras": 2, "lufs_prom": -16.0, "pico_max": -2.0, "video": [], "audio": [{}, {}],
            "problemas": [], "mudos": list(mudos), "negros": [], "lufs_muestras": [-16.0], "puntos": [],
            "puntos_audio": [], "duracion_s": 600, "alto": 1080, "fps": 60}


def test_canal_no_vuelve_a_medir_lo_ya_medido(tmp_path, monkeypatch):
    """2026-12-21: «para evitar que vea directo por directo»: lo medido se guarda; lo casi mudo se vuelve a medir."""
    cfg = {"sensores": {"carpeta": str(tmp_path)}, "obs": {"canal": "https://www.youtube.com/@x"}}
    lista = [{"id": "aaa", "titulo": "Uno", "duracion_s": 600, "vistas": 1, "url": "u-aaa"},
             {"id": "bbb", "titulo": "Dos", "duracion_s": 600, "vistas": 1, "url": "u-bbb"},
             {"id": "ccc", "titulo": "Tres", "duracion_s": 600, "vistas": 1, "url": "u-ccc"}]
    medidos = []

    def revisar(url, muestras):
        medidos.append(url)
        if url == "u-ccc":
            raise RuntimeError("YouTube aún está procesando este directo")
        return _medida(mudos=["0:01:00", "0:02:00"] if url == "u-bbb" else ())
    monkeypatch.setattr(canal, "directos_del_canal", lambda c, m: lista)
    monkeypatch.setattr(canal, "revisar_video", revisar)
    cache, pendientes = canal.cargar_cache(cfg), []
    texto = canal.revisar_canal(cfg, cache=cache, pendientes=pendientes)
    canal.guardar_cache(cfg, cache)
    assert "«Uno»" in texto and "no pude medirlo" in texto
    assert pendientes == ["ccc"] and set(canal.cargar_cache(cfg)) == {"aaa"}
    medidos.clear()
    canal.revisar_canal(cfg, cache=canal.cargar_cache(cfg))
    assert medidos == ["u-bbb", "u-ccc"]  # «Uno» ya estaba medido


def test_test_de_stream_lanza_la_revision_del_canal(tmp_path, monkeypatch):
    from luna import prueba_stream
    cfg = {"sensores": {"carpeta": str(tmp_path)}, "obs": {"canal": "https://www.youtube.com/@x"}}
    monkeypatch.setattr(prueba_stream, "correr", lambda cfg, texto="": "Prueba de stream (solo lectura)")
    monkeypatch.setattr(canal, "lanzar_fondo", lambda cfg: "También reviso tus directos guardados")
    assert "También reviso tus directos" in prueba_stream.atajo("haz un test de stream", cfg)
    sin_canal = {"sensores": {"carpeta": str(tmp_path)}}
    assert "reviso tus directos" not in prueba_stream.atajo("haz un test de stream", sin_canal)


def test_preguntar_por_la_revision_del_canal(tmp_path):
    from luna import prueba_stream
    cfg = {"sensores": {"carpeta": str(tmp_path)}, "obs": {"canal": "https://www.youtube.com/@x"}}
    for frase in ("ya termino la revision de los directos", "resultados del canal"):
        assert "segundo plano" in prueba_stream.atajo(frase, cfg)
    canal._guardar_fondo(cfg, fase="terminada", fin="21/12 13:00")
    canal._rutas_fondo(cfg)[1].write_text("- «Uno»: se ve y se escucha bien", encoding="utf-8")
    assert "se ve y se escucha bien" in prueba_stream.atajo("ya termino la revision de los directos", cfg)
