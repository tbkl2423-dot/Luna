"""Modo juego (2026-12-18, "en modo juego las luces led deben estar deacuerdo a lo que estoy viendo en pantalla"):
las LED copian la pantalla por franjas, en su lugar, y solo mientras la vigía tiene puesto el modo juego."""
import json

from luna import luces


def test_franjas_copian_la_pantalla_de_izquierda_a_derecha():
    colores = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    pixeles = [colores[x * 4 // 32] for _ in range(18) for x in range(32)]
    assert luces.franjas(pixeles) == colores


def test_en_juego_lee_el_estado_de_la_vigia(tmp_path, monkeypatch):
    ruta = tmp_path / "vigia_estado.json"
    monkeypatch.setattr(luces, "_RUTA_VIGIA", [ruta])
    assert luces.en_juego() is False  # sin archivo = sin modo juego
    ruta.write_text(json.dumps({"juego": "Fortnite", "stream": None}), encoding="utf-8")
    assert luces.en_juego() is True
    ruta.write_text(json.dumps({"juego": None}), encoding="utf-8")
    assert luces.en_juego() is False


def test_limpio_apaga_juego_copia_pantalla_y_musica_sigue_en_notas(tmp_path):
    limpio = tmp_path / "limpio.json"
    juego = tmp_path / "juego.json"
    musica = tmp_path / "musica.json"
    limpio.write_text(json.dumps({
        "desktop": {"widgets": [], "themes": [{"name": "Limpio", "widgets": []},
                                              {"name": "Juego", "widgets": [{"kind": "luna_chat"}]}]},
    }), encoding="utf-8")
    juego.write_text(json.dumps({
        "desktop": {"widgets": [{"kind": "luna_chat"}],
                    "themes": [{"name": "Limpio", "widgets": []},
                               {"name": "Juego", "widgets": [{"kind": "luna_chat"}]}]},
    }), encoding="utf-8")
    musica.write_text(json.dumps({
        "desktop": {"widgets": [{"kind": "visualizer", "style": "liquido"}], "themes": []},
    }), encoding="utf-8")
    assert luces.escritorio_limpio(limpio) and not luces.escritorio_juego(limpio)
    assert luces.escritorio_juego(juego) and not luces.escritorio_limpio(juego)
    assert luces.escritorio_musica(musica)
    assert luces.modo_leds(True, False, False) == "apagado"
    assert luces.modo_leds(False, True, False) == "pantalla"
    assert luces.modo_leds(False, False, True) == "notas"


def test_en_juego_los_colores_no_giran():
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    tira = luces.cuartos(paleta, 60, 0.0)
    assert tira[0] != tira[-1]  # izquierda y derecha de la pantalla en extremos distintos


def test_musica_separa_las_notas_y_usa_el_color_que_publica_la_pantalla():
    croma = [0.0, 0.5, 0.0, 1.0] + [0.0] * 8
    ondas = [(0, 0, 0), (210, 120, 90), (230, 160, 140), (250, 180, 170)]
    colores = luces.colores_musicales((0.8, 0.0, croma), luces.COLORES_NOTAS, ondas)
    assert len(colores) == 12
    assert colores[3] == ondas[1]
    assert colores[1] == tuple(c * 0.5 for c in luces.COLORES_NOTAS[1])
    assert colores[0] == colores[2] == (0, 0, 0)
    assert luces.colores_musicales((0.01, 0.0, croma), luces.COLORES_NOTAS, ondas) is None


def test_en_juego_el_gabinete_recibe_la_paleta_de_pantalla_sin_animacion(monkeypatch, tmp_path):
    from luna import genero

    from PIL import Image

    pantalla = Image.new("RGB", (120, 100))
    pantalla.putdata([(x, y, 40) for y in range(100) for x in range(120)])
    cuadros = []

    class Equipo:
        leds = [20]
        zonas = [[18, 2]]
        nombres = [["JRAINBOW1", "ONBOARD"]]

        def colores(self, renderizar):
            cuadros.append(renderizar(0, self.leds[0]))

    monkeypatch.setattr(luces, "captura", lambda: [(50, 50, 50)] * 576)
    monkeypatch.setattr(luces, "captura_juego", lambda: (pantalla, (20, 40, 60)))
    monkeypatch.setattr(luces, "medidor_audio", lambda: lambda: 0)
    monkeypatch.setattr(luces, "escritorio_limpio", lambda: False)
    monkeypatch.setattr(luces, "escritorio_musica", lambda: False)
    monkeypatch.setattr(luces, "escritorio_juego", lambda: True)
    monkeypatch.setattr(luces, "en_juego", lambda: False)
    monkeypatch.setattr(luces, "leer_ajustes", lambda: dict(luces.AJUSTES_BASE))
    monkeypatch.setattr(luces, "PULSO_LED", tmp_path / "pulso.json")
    monkeypatch.setattr(genero, "leer_cancion", lambda: None)
    luces.efecto_vivo(Equipo(), parar=lambda: len(cuadros) >= 2)

    assert cuadros[0] == cuadros[1]
    assert len(cuadros[0]) == len(set(cuadros[0])) == 20
    for i in range(3):
        anillo = cuadros[0][i * 6:(i + 1) * 6]
        assert anillo[0][0] > anillo[1][0] and anillo[0][1] > anillo[1][1]
        assert all(i * 40 <= x < (i + 1) * 40 for x, _, _ in anillo)
    assert cuadros[0][18:] == [(30, 50, 40), (89, 50, 40)]

    cuadros.clear()
    monkeypatch.setattr(luces, "escritorio_juego", lambda: False)
    monkeypatch.setattr(luces, "escritorio_musica", lambda: True)
    monkeypatch.setattr(luces, "en_juego", lambda: True)
    monkeypatch.setattr(luces, "captura_juego", lambda: None)
    monkeypatch.setattr(luces, "leer_notas", lambda: (0.9, 0.0, [1.0] + [0.0] * 11))
    monkeypatch.setattr(luces, "leer_ondas", lambda: None)
    luces.efecto_vivo(Equipo(), parar=lambda: bool(cuadros))

    pulso = json.loads(luces.PULSO_LED.read_text(encoding="utf-8"))
    assert pulso["origen"] == "notas" and "rgb_teclado" not in pulso
