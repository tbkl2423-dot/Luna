import os

from luna import monitoreo_juegos as m, prueba_stream


def test_inicio_estado_y_parada_desde_el_chat(tmp_path, monkeypatch):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    llamadas = []
    monkeypatch.setattr(m, "_lanzar", lambda id: llamadas.append(id) or os.getpid())
    monkeypatch.setattr(m.fps, "preparar_captura", lambda *a, **k: True)
    assert "No hay un test" in prueba_stream.atajo("¿sigues corriendo el test?", cfg)
    assert "Test continuo" in prueba_stream.atajo("test de juegos", cfg)
    assert "sigue activo" in prueba_stream.atajo("¿sigues corriendo el test?", cfg)
    assert "sigue activo" in prueba_stream.atajo("test de juegos", cfg)
    assert len(llamadas) == 1
    assert "se está deteniendo" in prueba_stream.atajo("para el test", cfg)
    assert (tmp_path / f"monitoreo-juegos-{llamadas[0]}.parar").exists()


def test_monitoreo_sigue_al_cerrar_y_abrir_otro_juego(tmp_path, monkeypatch):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    ruta, _ = m._rutas(cfg)
    registro = tmp_path / "monitoreo-juegos.txt"
    monkeypatch.setattr(m, "_registro", lambda: registro)
    monkeypatch.setattr(m, "_latencia", lambda cfg: "30 ms de latencia")
    identificador = "sesion-simulada"
    m._guardar(ruta, {"id": identificador, "informes": {}})
    escenario = iter(({10: "RobloxPlayerBeta.exe"}, {}, {20: "otro.exe"}, {}, {}))
    monkeypatch.setattr(m, "juegos_abiertos", lambda cfg: next(escenario))
    monkeypatch.setattr(m, "_mismo_proceso", lambda pid, nombre: False)
    capturas = []

    def medir(nombre, avisar, pid, detener):
        capturas.append((nombre, pid))
        avisar(f"Captura confirmada: {nombre}.")
        assert "sigue activo" in m.estado(cfg)
        assert not detener()
        return {"fps": 60.0, "fps_1pc_bajo": 48.0, "cuadros": 720}, ""

    def esperar(_):
        if len(capturas) == 2:
            m.detener(cfg)

    monkeypatch.setattr(m.fps, "medir_actual", medir)
    m.trabajar(cfg, identificador, esperar=esperar)
    assert capturas == [("RobloxPlayerBeta.exe", 10), ("otro.exe", 20)]
    texto = registro.read_text(encoding="utf-8")
    assert "Juego cerrado: RobloxPlayerBeta.exe" in texto
    assert "Esperando el siguiente juego" in texto
    assert "Juego cerrado: otro.exe" in texto and "Test detenido" in texto
    assert "No hay un test de juegos activo" in m.estado(cfg)
    assert "otro.exe: 720 cuadros" in m.estado(cfg)
    assert "60.0 FPS de promedio" in m.estado(cfg)


def test_cierre_conserva_las_capturas_validas_y_no_confunde_ventana_oculta(tmp_path, monkeypatch):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    ruta, _ = m._rutas(cfg)
    registro = tmp_path / "monitoreo-juegos.txt"
    monkeypatch.setattr(m, "_registro", lambda: registro)
    monkeypatch.setattr(m, "_latencia", lambda cfg: "30 ms")
    monkeypatch.setattr(m, "INTERVALO", 0)
    id_test = "simulada"
    m._guardar(ruta, {"id": id_test, "informes": {}})
    estados = iter(({10: "juego.exe"}, {}, {10: "juego.exe"}, {10: "juego.exe"}, {}))
    monkeypatch.setattr(m, "juegos_abiertos", lambda cfg: next(estados))
    vivo = iter((True, False))
    monkeypatch.setattr(m, "_mismo_proceso", lambda pid, nombre: next(vivo))
    resultados = iter((
        ({"fps": 60.0, "fps_1pc_bajo": 50.0, "cuadros": 600, "duracion_ms": 10000}, ""),
        ({"fps": 30.0, "fps_1pc_bajo": 20.0, "cuadros": 300, "duracion_ms": 10000}, ""),
        (None, "el juego dejó de presentar cuadros"),
    ))
    def medir(*args, **kwargs):
        return next(resultados)
    def esperar(_):
        if "Juego cerrado:" in registro.read_text(encoding="utf-8"):
            m.detener(cfg)
    monkeypatch.setattr(m.fps, "medir_actual", medir)
    m.trabajar(cfg, id_test, esperar=esperar)
    log = registro.read_text(encoding="utf-8")
    assert log.count("Juego cerrado: juego.exe") == 1
    assert "900 cuadros en 2 capturas" in log and "45.0 FPS de promedio" in log
    assert "20.0 FPS en la última captura" in log
