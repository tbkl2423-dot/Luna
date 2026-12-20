from luna import prueba_entorno as pe


def test_pedido_del_entorno_no_roba_los_otros_tests():
    assert pe.es_pedido("haz un test profundo del entorno de luna")
    assert pe.es_pedido("testeo profundo de todo el entorno de luna usa audio y video")
    assert not pe.es_pedido("haz un test del escritorio de musica")
    assert not pe.es_pedido("test de juegos")
    assert not pe.es_pedido("haz un test de stream")


def test_fps_percentil_y_tramos_quietos():
    tiempos = [i / 10 for i in range(21)]
    assert pe.fps_de(tiempos) == 10
    assert pe.percentil([1, 2, 3, 4], 0.5) == 2.5
    quieta = [(i / 10, 0.02) for i in range(40)]
    assert pe.tramos_quietos(quieta)[0][2] >= 2.5
    fondo = [(i / 10, 0.35) for i in range(40)]
    assert pe.tramos_quietos(fondo) == []
    assert pe.cambios_led([(0, [(1, 0, 0)]), (1, [(1, 0, 0)]), (2, [(0, 1, 0)])]) == 1


def test_audio_resume_silencio_y_sonido():
    picos = [(i / 50, 0.0) for i in range(50)] + [(1 + i / 50, 0.4) for i in range(50)]
    r = pe.resumen_audio(picos)
    assert r["muestras"] == 100
    assert r["pico_max"] == 0.4
    assert 0.4 < r["fraccion_con_sonido"] < 0.6


def test_solape_de_ventana_sobre_un_widget():
    caja = (100, 100, 200, 200)
    assert pe._solapa(caja, (0, 0, 50, 50)) == 0
    assert pe._solapa(caja, (150, 150, 400, 400)) == 50 * 50
    assert pe.rectangulo_tapado(100, 100, 100, 100, [(100, 100, 200, 180)])
    assert not pe.rectangulo_tapado(100, 100, 100, 100, [(0, 0, 10, 10)])


def test_escritorio_reconoce_tema_y_widgets_movidos():
    widgets = [{"kind": "music"}, {"kind": "luna_chat"}]
    d = {"desktop": {"widgets": widgets, "themes": [{"name": "Juego", "widgets": widgets}]}}
    assert pe.escritorio_de(d) == ("Juego", False)
    movidos = [{"kind": "music", "x": 0.2}, {"kind": "luna_chat", "x": 0.8}]
    d["desktop"]["widgets"] = movidos
    assert pe.escritorio_de(d) == ("Juego", True)
    d["desktop"]["widgets"] = [{"kind": "lyrics"}]
    assert pe.escritorio_de(d)[0] == "Música"


def test_widget_sistema_cuadra_con_sensores():
    widget = {
        "series": {k: [10.0] * 12 for k in ("cpu", "gpu", "ram", "vram")},
        "gpu_temp": 34.0, "cpu_temp": 40.0,
        "discos": [{"nombre": "C: NVMe"}, {"nombre": "D: HDD"}, {"nombre": "E: SSD"}],
        "ventiladores": [{"nombre": "CPU", "rpm": 600}],
    }
    widget["series"]["ram"] = [35.0] * 12
    assert pe.comparar_sistema(widget, {"ram_pct": 35.2, "gpu_temp_c": 34.0, "cpu_temp_c": 41.0}) == []
    avisos = pe.comparar_sistema(widget, {"ram_pct": 80.0, "gpu_temp_c": 34.0, "cpu_temp_c": 41.0})
    assert any("RAM" in a for a in avisos)
    widget["discos"] = [{"nombre": "C: NVMe"}]
    assert any("D:" in a for a in pe.comparar_sistema(widget, {"ram_pct": 35.0}))
