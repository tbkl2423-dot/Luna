"""Efectos de luces que elige el usuario (2026-12-21) y Construir sin que Luna le mueva el escritorio."""
import json
import os

import pytest

from luna import luces, luces_efectos, panel_luna, vigia
from luna.herramientas import HERRAMIENTAS, norbanner, widgets_luna

PALETA = [(255.0, 0.0, 0.0), (0.0, 255.0, 0.0), (0.0, 0.0, 255.0)]


@pytest.mark.parametrize("efecto", luces_efectos.EFECTOS)
def test_cada_efecto_da_colores_validos_y_se_mueve_si_lo_dice(efecto):
    for n in (0, 1, 4, 6, 60):
        for colores in (PALETA[:1], PALETA):
            for paso in range(12):
                r = luces_efectos.pintar(efecto, n, paso / 7, colores, 0.8, paso % 2, paso / 12)
                assert len(r) == n and all(len(c) == 3 and all(isinstance(v, int) and 0 <= v <= 204 for v in c) for c in r)
    cuadros = {tuple(luces_efectos.pintar(efecto, 12, p / 40, PALETA, sonido=p / 40)) for p in range(80)}
    assert (len(cuadros) > 1) == luces_efectos.EFECTOS[efecto][4]
    assert any(max(c) > 150 for cuadro in cuadros for c in cuadro)  # en algún momento sí alumbra


def test_cada_ventilador_lleva_su_efecto_o_uno_solo_entre_todos():
    vent = {"zona": "JRAINBOW1", "cantidad": 3, "leds": 6}
    a = {**luces.AJUSTES_BASE, "efecto": "degradado"}
    r = luces.colores_efecto(["JRAINBOW1", "ONBOARD"], [24, 2], a, vent, 0, 1.0, 0)
    assert len(r) == 26 and r[:6] == r[6:12] == r[12:18]
    r = luces.colores_efecto(["JRAINBOW1"], [18], {**a, "juntos": 1}, vent, 0, 1.0, 0)
    assert len(r) == 18 and r[:6] != r[6:12]
    assert len(luces.colores_efecto(["JRAINBOW1"], [4], a, vent, 0, 1.0, 0)) == 4  # tira más corta que un ventilador


def test_ajustes_de_efecto():
    assert luces.validar_ajustes({"efecto": "fuego", "paleta": ["#FF0000"], "al_reves": 1}) is None
    for malo in ({"efecto": "disco"}, {"paleta": []}, {"paleta": ["rojo"]}, {"paleta": ["#FF0000"] * 7}, {"juntos": 2}):
        assert luces.validar_ajustes(malo)
    assert HERRAMIENTAS["luces"]["args"]
    assert all(e in HERRAMIENTAS["ajustar_luces"]["descripcion"] for e in luces_efectos.EFECTOS)


def test_el_panel_cambia_de_efecto_sin_apagar_las_luces(tmp_path, monkeypatch):
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "a.json")
    estado, hecho = {}, []
    monkeypatch.setattr(luces, "leer_estado", lambda: estado)
    monkeypatch.setattr(luces, "corriendo", lambda: bool(estado))
    monkeypatch.setattr(luces, "iniciar", lambda modo, color=None: hecho.append(modo) or estado.update(modo=modo) or "ok")
    r = panel_luna.luces_panel(["modo", "efecto", "cometa"])
    assert r["modo"] == "efecto" and r["ajustes"]["efecto"] == "cometa" and {"id", "nombre", "dice"} <= set(r["efectos"][0])
    assert panel_luna.luces_panel(["modo", "efecto", "fuego"])["ajustes"]["efecto"] == "fuego" and hecho == ["efecto"]


def test_efecto_elegido_manda_colores_y_se_apaga_en_limpio(tmp_path, monkeypatch):
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "a.json")
    monkeypatch.setattr(luces, "PULSO_LED", tmp_path / "pulso.json")
    monkeypatch.setattr(luces, "RUTA_VENTILADORES", tmp_path / "v.json")
    monkeypatch.setattr(luces.time, "sleep", lambda s: None)
    limpio = [False]
    monkeypatch.setattr(luces, "escritorio_limpio", lambda: limpio[0])

    class Cliente:
        leds, zonas, nombres, vistos, apagado = [20], [[18, 2]], [["JRAINBOW1", "ONBOARD"]], [], 0

        def colores(self, f):
            self.vistos.append(f(0, 20))

        def color(self, rgb):
            self.apagado += rgb == (0, 0, 0)

    c, veces = Cliente(), iter([False] * 3 + [True])
    luces.efecto_elegido(c, parar=lambda: next(veces))
    assert len(c.vistos) == 3 and all(len(v) == 20 for v in c.vistos) and not c.apagado
    assert json.loads((tmp_path / "pulso.json").read_text())["origen"] == "efecto ola"
    limpio[0], veces = True, iter([False, True])
    luces.efecto_elegido(c, parar=lambda: next(veces))
    assert c.apagado == 1


def test_el_escritorio_puesto_es_el_que_dice_moon():
    w = [{"kind": "clock"}]
    desk = {"widgets": w, "themes": [{"name": "A", "widgets": w}, {"name": "B", "widgets": w}, {"name": "C", "widgets": []}]}
    assert luces.nombre_puesto(desk) == "A"
    assert luces.nombre_puesto({**desk, "current": "B"}) == "B"
    assert luces.nombre_puesto({**desk, "current": "C"}) == "A"  # se ve otro: manda lo que se ve
    assert luces.nombre_puesto({**desk, "current": "B", "widgets": [{"kind": "notes"}]}) == "B"  # lo está cambiando


def test_mientras_se_construye_luna_no_toca_el_escritorio(tmp_path, monkeypatch):
    marca = tmp_path / "en_obra.json"
    monkeypatch.setattr(norbanner, "EN_OBRA", marca)
    assert not norbanner.en_obra()
    marca.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    assert not norbanner.en_obra()  # ese proceso no es Moon (Windows reusa los números)

    class Proceso:
        def __init__(self, pid):
            pass

        def name(self):
            return "norbanner-settings.exe"
    import psutil
    monkeypatch.setattr(psutil, "Process", Proceso)
    assert norbanner.en_obra() and norbanner.cambiados({}) == {}
    monkeypatch.setattr(norbanner, "aplicar_escritorio", lambda n: pytest.fail("cambió el escritorio"))
    monkeypatch.setitem(vigia._escritorio_auto, "objetivo", None)
    vigia.seguir_escritorio(True, False)
    assert widgets_luna.encimados({"desktop": {"widgets": [{"kind": "luna_chat"}]}}) is None


def test_lo_fijo_no_se_reacomoda(monkeypatch):
    monkeypatch.setattr(norbanner, "en_obra", lambda ruta=None: False)
    w = {"screen": 0, "x": 0.0, "y": 0.0, "width": 460.0, "height": 450.0}
    d = {"desktop": {"widgets": [{"kind": "luna_chat", **w}, {"kind": "luna_apps", **w}], "themes": []}}
    assert widgets_luna.encimados(d, (1920, 1080))
    d["desktop"]["locked"] = True
    assert widgets_luna.encimados(d, (1920, 1080)) is None


def test_un_color_de_la_pantalla_respeta_brillo_y_limpio(monkeypatch):
    from luna import luces
    puestos = []

    class Cliente:
        def color(self, c):
            puestos.append(tuple(c))
    monkeypatch.setattr(luces, "captura", lambda: None)
    monkeypatch.setattr(luces, "color_dominante", lambda _: (200, 100, 50))
    monkeypatch.setattr(luces, "leer_ajustes", lambda: {**luces.AJUSTES_BASE, "brillo": 50, "apagar_limpio": 1})
    monkeypatch.setattr(luces.time, "sleep", lambda _: None)
    for limpio, esperado in ((False, (100, 50, 25)), (True, (0, 0, 0))):
        monkeypatch.setattr(luces, "escritorio_limpio", lambda: limpio)
        vueltas = iter([False, True])
        luces.seguir_pantalla(Cliente(), parar=lambda: next(vueltas))
        assert puestos.pop() == esperado


def test_espejo_cada_led_su_parte_de_la_pantalla():
    from PIL import Image
    from luna import luces
    zonas, nombres = [[4], [1, 1, 60, 60, 6]], [["Unknown"], ["JRGB1", "JRGB2", "JRAINBOW1", "JRAINBOW2", "ONBOARD"]]
    lugares = luces.lugares_espejo(zonas, nombres, luces.VENTILADORES)
    assert [len(x) for x in lugares] == [4, 128]
    todos = [p for x in lugares for p in x]
    assert len(set(todos)) == len(todos) and all(0 <= x < 1 and 0 <= y < 1 for x, y in todos)
    fans = lugares[1][2:20]
    assert min(x for x, _ in fans) < 0.1 and max(x for x, _ in fans) > 0.9
    img = Image.new("RGB", luces.ESPEJO, (200, 30, 30))
    img.paste((20, 40, 200), (48, 0, 96, 54))
    r, g, b = luces.colores_espejo(img, [[(0.1, 0.5), (0.9, 0.5)]])[0][0]
    assert r > 150 and b < 60
    r, g, b = luces.colores_espejo(img, [[(0.1, 0.5), (0.9, 0.5)]])[0][1]
    assert b > 150 and r < 60
    # dos verdes parecidos se distinguen, y lo negro se queda apagado
    img = Image.new("RGB", luces.ESPEJO, (90, 160, 60))
    img.paste((60, 160, 90), (48, 0, 96, 54))
    p, q = luces.colores_espejo(img, [[(0.1, 0.5), (0.9, 0.5)]])[0]
    assert abs(p[0] - q[0]) + abs(p[2] - q[2]) > 120
    assert set(luces.colores_espejo(Image.new("RGB", luces.ESPEJO), [[(0.5, 0.5)]])[0]) == {(0, 0, 0)}
