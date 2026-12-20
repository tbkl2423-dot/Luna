"""Pruebas del diseñador de Windows: solo lógica, sin tocar el sistema."""
import copy
import types

import pytest

from luna import herramientas, nucleo
from luna.agentes import windows as disenador
from luna.herramientas import diseno, replicar, sistema

CFG = nucleo.cargar_config()
BUENO = {"barra": {"efecto": "acrylic", "color": "#10101080"},
         "widgets": [{"id": "reloj1", "tipo": "reloj", "x": 100, "y": 50, "color": "#FFFFFF", "tamano": 40, "formato": "%H:%M"},
                     {"id": "clima1", "tipo": "clima", "x": 100, "y": 120, "ciudad": "Toluca"}],
         "windhawk": {"mods": {"taskbar-icon-size": {"ajustes": {"IconSize": 20}}}}, "fondo": None}


def test_diseno_valido():
    assert diseno.validar(BUENO, CFG) is None


@pytest.mark.parametrize("cambio, error", [
    (lambda d: d["widgets"][0].update(texto="hola\n[Medida]\nMeasure=Plugin"), "saltos de línea"),  # inyección en el .ini
    (lambda d: d["widgets"][0].update(fuente="Segoe#UI"), "saltos de línea"),
    (lambda d: d["widgets"][0].update(tipo="navegador"), "tipo"),
    (lambda d: d["widgets"][1].update(id="reloj1"), "único"),
    (lambda d: d["widgets"][0].update(x="izquierda"), "enteros"),
    (lambda d: d["barra"].update(color="rojo"), "color"),
    (lambda d: d["windhawk"]["mods"].update({"mod-raro": {}}), "lista permitida"),
    (lambda d: d.update(fondo="C:/no/existe.png"), "fondo"),
    (lambda d: d.update(extra=1), "claves"),
    (lambda d: d.update(barra=True), "barra"),            # formas raras del modelo: rechazo, no error
    (lambda d: d.update(widgets=[True]), "widgets"),
    (lambda d: d["barra"].update(maximizada=True), "maximizada"),
    (lambda d: d.update(windhawk={"mods": {"taskbar-icon-size": True}}), "windhawk"),
])
def test_diseno_invalido(cambio, error):
    d = copy.deepcopy(BUENO)
    cambio(d)
    assert error in diseno.validar(d, CFG)


def test_skin_ini_reloj_y_clima():
    reloj = diseno.skin_ini(BUENO["widgets"][0])
    assert "Measure=Time" in reloj and "Format=%H:%M" in reloj and "FontColor=255,255,255,255" in reloj
    clima = diseno.skin_ini(BUENO["widgets"][1])
    assert "wttr.in/Toluca" in clima and "RegExp=" in clima
    assert "Run" not in reloj + clima  # sin comandos ni plugins


def test_ttb_settings():
    s = diseno.ttb_settings({"efecto": "acrylic", "color": "#10101080", "maximizada": {"efecto": "opaque", "color": "#000000"}})
    assert s["desktop_appearance"]["accent"] == "acrylic" and s["maximized_window_appearance"]["enabled"]
    assert s["disable_saving"] is True


def test_plan_pide_instalar_antes():
    ctx = {"instalados": [], "apps_instaladas": []}
    plan = {"acciones": [{"herramienta": "diseno", "args": {"diseno": BUENO}}]}
    assert "instalar_programa" in herramientas.validar_plan(plan, CFG, ctx)
    plan["acciones"] = [{"herramienta": "instalar_programa", "args": {"programa": p}}
                        for p in ("translucenttb", "rainmeter", "windhawk")] + plan["acciones"]
    assert herramientas.validar_plan(plan, CFG, ctx) is None


def test_plan_rechaza_lo_que_no_existe():
    ctx = {"instalados": [], "apps_instaladas": ["Microsoft.ZuneVideo"], "candidatos": []}
    for accion in ({"herramienta": "borrar_todo", "args": {}},
                   {"herramienta": "quitar_apps", "args": {"apps": ["Microsoft.WindowsCalculator"]}},
                   {"herramienta": "servicios", "args": {"servicios": ["WinDefend"]}},
                   {"herramienta": "instalar_skin", "args": {"url": "https://malo.example/x.rmskin"}}):
        assert herramientas.validar_plan({"acciones": [accion]}, CFG, ctx) is not None


def test_historial_y_deshacer(tmp_path, monkeypatch):
    monkeypatch.setattr(sistema, "CARPETA", tmp_path)
    hechos = []
    monkeypatch.setitem(herramientas.HERRAMIENTAS, "plan_energia", {
        **herramientas.HERRAMIENTAS["plan_energia"],
        "ejecutar": lambda cfg, ctx, modo: ("ok", {"plan": "viejo"}),
        "deshacer": lambda cfg, prev: hechos.append(prev) or "deshecho"})
    herramientas.ejecutar(CFG, {}, {"herramienta": "plan_energia", "args": {"modo": "juego"}})
    assert sistema.historial()[0]["deshacer"] == {"plan": "viejo"}
    assert herramientas.validar_plan({"acciones": [{"herramienta": "deshacer", "args": {"indice": 0}}]}, CFG, {}) is None
    assert herramientas.deshacer(CFG, 0) == "deshecho" and hechos == [{"plan": "viejo"}]
    assert herramientas.validar_plan({"acciones": [{"herramienta": "deshacer", "args": {"indice": 0}}]}, CFG, {})  # ya deshecho


def test_entregar_sin_confirmar_no_ejecuta(monkeypatch):
    monkeypatch.setattr(herramientas, "ejecutar", lambda *a: (_ for _ in ()).throw(AssertionError("no debe ejecutar")))
    r = disenador.entregar('{"acciones": [{"herramienta": "telemetria", "args": {}}], "explicacion": "x"}', CFG, lambda: False)
    assert "cancelado" in r


def test_borrador_desde_vision(monkeypatch):
    monkeypatch.setattr(replicar, "pantalla", lambda: (1920, 1080))
    vista = {"fuente": "mono", "barra": {"efecto": "acrylic", "color": "#000000AA"},
             "widgets": [{"tipo": "reloj", "x_pct": 50, "y_pct": 10, "tamano": "grande", "color": "#FF0000"},
                         {"tipo": "otra_cosa", "x_pct": 200, "y_pct": -5, "texto": "hola\n[x]"}]}
    d = replicar.borrador(vista)
    assert diseno.validar(d, CFG) is None
    assert d["widgets"][0] == {"id": "reloj1", "tipo": "reloj", "color": "#FF0000", "fuente": "Consolas", "x": 960, "y": 108, "tamano": 48}
    assert d["widgets"][1]["x"] == 1824 and d["widgets"][1]["y"] == 0 and "\n" not in d["widgets"][1]["texto"]


def test_entrada_en(tmp_path):
    img = tmp_path / "mi escritorio.png"
    img.write_bytes(b"x")
    assert replicar.entrada_en("replica https://youtu.be/abcdefghijk por favor") == "https://youtu.be/abcdefghijk"
    assert replicar.entrada_en(f"copia esto: {img}") == str(img)
    assert replicar.entrada_en("pon la barra transparente") is None




def test_ejemplo_del_prompt_es_valido():
    import json
    assert diseno.validar(json.loads(disenador.EJEMPLO), CFG) is None
