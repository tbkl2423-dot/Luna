"""El Neon75 HE se configura con el paquete del driver oficial, sin tocar el teclado."""
from luna import vhub_teclado


def test_juego_usa_rgb_directo_sin_reescribir_el_modo(monkeypatch):
    v = vhub_teclado
    informes, modos = [], []
    monkeypatch.setattr(v, "_mandar_luces", lambda modo: modos.append(modo) or True)
    monkeypatch.setattr(v, "leer_luces", lambda: {"modo": v.MODO_DIRECTO})
    monkeypatch.setattr(v, "_interfaz", lambda: (1, 65))
    monkeypatch.setattr(v, "_enviar", lambda mango, largo, datos: informes.append(datos) or True)
    tiempos = iter((10, 10.3, 10.6, 10.9))
    monkeypatch.setattr(v.time, "monotonic", lambda: next(tiempos))
    directo = v._LuzJuego({"lateral": [136, 4, 0, 3]})
    for rgb in ((15, 60, 100), (15, 60, 100), (150, 20, 80), (150, 20, 80)):
        directo.poner(rgb)
    assert len(modos) == 1 and modos[0]["crudo"][1] == v.MODO_DIRECTO
    assert [p[0] for p in informes] == [v.SET_DIRECT_COLOR, v.SET_SIDE_LIGHT] * 2
    assert list(informes[2][1:8]) == [150, 20, 80, 0, 0, 0, v._crc([14, 150, 20, 80, 0, 0, 0])]


def test_juego_ignora_el_color_de_un_proceso_viejo(monkeypatch, tmp_path):
    import json

    from luna import luces

    pulso = tmp_path / "pulso.json"
    monkeypatch.setattr(luces, "PULSO_LED", pulso)
    monkeypatch.setattr(luces, "leer_estado", lambda: {"modo": "vivo", "token": "nuevo"})
    monkeypatch.setattr(vhub_teclado.time, "time", lambda: 100)
    datos = {"origen": "pantalla juego", "token": "viejo", "escrita": 99000, "rgb_teclado": [15, 60, 100]}
    pulso.write_text(json.dumps(datos), encoding="utf-8")
    assert vhub_teclado._color_juego() is None
    datos["token"] = "nuevo"
    pulso.write_text(json.dumps(datos), encoding="utf-8")
    assert vhub_teclado._color_juego() == (15, 60, 100)


def test_el_paquete_de_lectura_lleva_el_crc_del_driver():
    paquete = vhub_teclado._paquete(vhub_teclado.GET_MAIN_LIGHT)
    assert len(paquete) == 64
    assert paquete[0] == 135
    assert paquete[7] == 255 - (sum(paquete[:7]) & 255)
    assert paquete[8:] == bytes(56)


def test_luna_sabe_bajar_y_configurar_el_instalador():
    import json
    from pathlib import Path
    from luna import vigia
    pedidos = json.loads(Path(vigia.__file__).parent.joinpath("conocimiento", "pedidos_escritorio.json").read_text(encoding="utf-8"))
    assert any(p["frase"] == "luna debe bajar ese instalador y configurarlo sola" for p in pedidos["pedidos"])


def test_apagado_y_restauracion_incluyen_principal_y_laterales(monkeypatch):
    from copy import deepcopy
    v = vhub_teclado
    original = {"abiertas": True, "crudo": [135, 16, 1, 3, 7, 121, 0, 255],
                "lateral": [136, 4, 1, 4, 7, 13, 2, 29]}
    actual = deepcopy(original)

    def escribir(estado):
        actual.update(deepcopy(estado))
        actual["abiertas"] = any(actual[nombre][1] for nombre in ("crudo", "lateral"))
        return True

    monkeypatch.setattr(v, "_mandar_luces", escribir)
    monkeypatch.setattr(v, "leer_luces", lambda: deepcopy(actual))
    assert not v.apagar_luces()["abiertas"]
    assert v.poner_luces(original)
    assert actual == original


def test_poner_luces_rechaza_respuesta_que_no_confirma_el_color(monkeypatch):
    v = vhub_teclado
    original = {"crudo": [135, 16, 1, 3, 7, 121, 0, 255]}
    monkeypatch.setattr(v, "_mandar_luces", lambda estado: True)
    monkeypatch.setattr(v, "leer_luces", lambda: original)
    assert v.poner_luces({"crudo": [135, 1, 1, 3, 7, 17, 136, 255]}) is None
