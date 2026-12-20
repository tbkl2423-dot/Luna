"""Verificador de archivos (esquema + rangos), perfiles predefinidos y bitácora. Sin tocar Windows."""
import copy
import json

import pytest

from luna import herramientas, nucleo, perfiles
from luna.agentes import windows as disenador
from luna.herramientas import diseno, revisar, sistema

CFG = nucleo.cargar_config()
# Perfiles fijos de prueba: los reales los crea la IA (`ia hardware`) y cambian.
CFG["perfiles"] = {
    "gaming": {"descripcion": "jugar", "acciones": [{"herramienta": "modo_juego", "args": {"activar": True, "pausar_widgets": True}}]},
    "trabajo": {"descripcion": "normal", "acciones": [{"herramienta": "modo_juego", "args": {"activar": False}}]},
    "minimalista": {"descripcion": "limpio", "acciones": [{"herramienta": "diseno", "args": {"diseno": {
        "barra": {"efecto": "clear", "color": "#00000000"}, "widgets": []}}}]},
    "maximo_rendimiento": {"descripcion": "una vez", "acciones": [{"herramienta": "telemetria", "args": {}},
                                                                 {"herramienta": "plan_energia", "args": {"modo": "juego"}}]},
}


# ---------------- Verificador de archivos ----------------

@pytest.mark.parametrize("tipo", diseno.TIPOS)
def test_todos_los_widgets_generan_ini_valido(tipo):
    w = {"id": "w1", "tipo": tipo, "x": 10, "y": 10, "color": "#AABBCC80", "tamano": 30, "unidad": "D:", "ciudad": "Ciudad de México"}
    texto = diseno.skin_ini(w)
    if tipo in ("dock", "panel"):
        # Son plantillas internas con su propio esquema; el validador genérico prohíbe acciones.
        w.update(botones=["explorador"], tarjetas=["hora"])
        assert diseno.revisar_archivos({"widgets": [w]}, CFG) is None
        assert "[Rainmeter]" in texto and "Meter=Shape" in texto
    else:
        assert revisar.revisar_ini(texto, CFG) is None


@pytest.mark.parametrize("viejo, nuevo, error", [
    ("[Texto]\n", "[Texto]\nLeftMouseUpAction=[\"cmd.exe\"]\n", "no permitida"),  # acciones: podrían ejecutar programas
    ("[Texto]\n", "[Script]\nMeasure=Plugin\n\n[Texto]\n", "sección"),
    ("Update=1000", "Update=5", "fuera de rango"),                                # refresco absurdo: CPU al 100 %
    ("Update=1000", "Update=1000\nUpdate=1000", "mal formado"),                   # clave repetida
])
def test_revisar_ini_rechaza(viejo, nuevo, error):
    texto = diseno.skin_ini({"id": "r", "tipo": "reloj", "x": 0, "y": 0}).replace(viejo, nuevo)
    assert error in revisar.revisar_ini(texto, CFG)


def test_revisar_ini_urls_y_tamanos():
    clima = diseno.skin_ini({"id": "c", "tipo": "clima", "x": 0, "y": 0})
    assert "solo wttr.in" in revisar.revisar_ini(clima.replace("https://wttr.in/", "https://malo.example/"), CFG)
    grande = diseno.skin_ini({"id": "g", "tipo": "texto", "x": 0, "y": 0, "tamano": 20}).replace("FontSize=20", "FontSize=900")
    assert "6 a 200" in revisar.revisar_ini(grande, CFG)


def test_revisar_ttb_y_windhawk():
    s = diseno.ttb_settings({"efecto": "acrylic", "color": "#10101080"})
    assert revisar.revisar_ttb(s) is None
    for malo in ({**s, "extra": 1}, {**s, "disable_saving": False},
                 {**s, "desktop_appearance": {**s["desktop_appearance"], "accent": "glow"}}):
        assert revisar.revisar_ttb(malo)
    assert revisar.revisar_windhawk("m", {"controlStyles[0].target": "Taskbar", "IconSize": 20, "On": True}) is None
    assert "una línea" in revisar.revisar_windhawk("m", {"a": "x\ny"})
    assert "rango" in revisar.revisar_windhawk("m", {"a": 10 ** 9})
    assert "texto, número" in revisar.revisar_windhawk("m", {"a": {"anidado": 1}})


def test_diseno_fuera_de_pantalla_y_doble_revision():
    d = copy.deepcopy(diseno.VACIO)
    d["widgets"] = [{"id": "r", "tipo": "reloj", "x": 5000, "y": 10}]
    assert "dentro de tus pantallas" in diseno.validar(d, CFG)
    # Aunque alguien se salte validar(), aplicar() revisa otra vez y no escribe nada.
    d["widgets"] = [{"id": "r", "tipo": "texto", "x": 10, "y": 10, "texto": "a#b"}]
    with pytest.raises(ValueError, match="No escribí nada"):
        diseno.aplicar(d, CFG, previo=diseno.VACIO)
    assert not (diseno.CARPETA / "diseno.json").exists()


# ---------------- Bitácora ----------------

def _plan_falso(monkeypatch, falla=False):
    def ejecutar(cfg, ctx, modo):
        if falla:
            raise RuntimeError("powercfg falló")
        return "Plan cambiado", {"plan": "guid-viejo"}
    monkeypatch.setitem(herramientas.HERRAMIENTAS, "plan_energia", {
        **herramientas.HERRAMIENTAS["plan_energia"], "ejecutar": ejecutar, "deshacer": lambda cfg, prev: "restaurado"})


def test_bitacora_registra_todo(monkeypatch):
    _plan_falso(monkeypatch)
    herramientas.ejecutar(CFG, {}, {"herramienta": "plan_energia", "args": {"modo": "juego"}})
    herramientas.deshacer(CFG, 0)
    _plan_falso(monkeypatch, falla=True)
    with pytest.raises(RuntimeError):
        herramientas.ejecutar(CFG, {}, {"herramienta": "plan_energia", "args": {"modo": "juego"}})
    disenador.entregar(json.dumps({"acciones": [{"herramienta": "telemetria", "args": {}}], "explicacion": ""}),
                       CFG, lambda: False)
    b = sistema.leer_bitacora()
    assert [(e["herramienta"], e["estado"]) for e in b] == [
        ("plan_energia", "aplicado"), ("plan_energia", "deshecho"), ("plan_energia", "falló"), ("telemetria", "cancelado")]
    assert b[0]["antes"] == {"plan": "guid-viejo"} and b[0]["args"] == {"modo": "juego"} and "T" in b[0]["fecha"]
    assert "powercfg falló" in b[2]["resultado"]


def test_modo_juego_guarda_estado_anterior(monkeypatch):
    monkeypatch.setitem(herramientas.HERRAMIENTAS, "modo_juego", {
        **herramientas.HERRAMIENTAS["modo_juego"], "ejecutar": lambda cfg, ctx, activar, pausar_widgets=False: ("ok", None),
        "antes": lambda cfg: {"plan_energia": "guid-normal", "rainmeter_corriendo": True}})
    herramientas.ejecutar(CFG, {}, {"herramienta": "modo_juego", "args": {"activar": True}})
    assert sistema.leer_bitacora()[-1]["antes"] == {"plan_energia": "guid-normal", "rainmeter_corriendo": True}
    assert sistema.historial() == []  # no se deshace desde el historial, pero queda registrado


# ---------------- Perfiles ----------------

def _ctx(instalados=("rainmeter", "translucenttb", "windhawk")):
    actual = {"barra": None, "widgets": [{"id": "reloj1", "tipo": "reloj", "x": 10, "y": 10}],
              "windhawk": {"mods": {"taskbar-icon-size": {"ajustes": {"IconSize": 20}}}}, "fondo": None}
    return {"instalados": list(instalados), "apps_instaladas": [], "diseno": actual}


@pytest.mark.parametrize("nombre", list(CFG["perfiles"]))
def test_cada_perfil_pasa_la_validacion(nombre):
    ctx = _ctx()
    assert herramientas.validar_plan(perfiles.plan(nombre, CFG, ctx), CFG, ctx) is None


def test_minimalista_conserva_lo_demas_e_instala_lo_que_falta():
    ctx = _ctx(instalados=())
    p = perfiles.plan("minimalista", CFG, ctx)
    # Windhawk conserva los mods y aplica la barra clear; el perfil deja cero widgets.
    assert [(a["herramienta"], a["args"].get("programa")) for a in p["acciones"]] == [
        ("instalar_programa", "windhawk"), ("diseno", None)]
    d = p["acciones"][-1]["args"]["diseno"]
    assert d["widgets"] == [] and d["barra"]["efecto"] == "clear" and d["windhawk"] == ctx["diseno"]["windhawk"]
    assert ctx["diseno"]["widgets"]  # el diseño actual no se modificó en memoria


def test_perfil_nombrado():
    assert perfiles.nombrado_en("pon el perfil Máximo rendimiento", CFG) == "maximo_rendimiento"
    assert perfiles.nombrado_en("Perfil gaming porfa", CFG) == "gaming"
    assert perfiles.nombrado_en("activa el modo gaming", CFG) is None  # sin "perfil": decide la IA


def test_aplicar_perfil_sin_confirmar_no_cambia_nada(monkeypatch):
    monkeypatch.setattr(disenador, "preparar", lambda peticion, cfg: _ctx())
    r = perfiles.aplicar("gaming", CFG, lambda: False)
    assert "cancelado" in r and sistema.leer_bitacora()[-1]["origen"] == "perfil gaming"
    assert "No existe" in perfiles.aplicar("turbo", CFG, lambda: True)


def test_tema_valida_y_se_deshace(monkeypatch):
    from luna.herramientas import diseno as d
    escritos = []
    monkeypatch.setattr(d, "tema_actual", lambda: {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1})
    monkeypatch.setattr(d, "poner_tema", lambda v: escritos.append(dict(v)))  # no tocar el registro real
    assert herramientas.validar_plan({"acciones": [{"herramienta": "tema", "args": {"modo": "morado"}}]}, CFG, {})
    herramientas.ejecutar(CFG, {}, {"herramienta": "tema", "args": {"modo": "oscuro"}})
    assert escritos[-1] == {"AppsUseLightTheme": 0, "SystemUsesLightTheme": 0}
    assert sistema.leer_bitacora()[-1]["antes"] == {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}
    herramientas.deshacer(CFG, 0)
    assert escritos[-1] == {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}


def test_completar_plan_agrega_instalacion_y_quita_diseno_igual():
    from luna.herramientas import diseno as d
    ctx = {"instalados": [], "diseno": {"barra": None, "widgets": [], "windhawk": {"mods": {}}, "fondo": None}}
    con_widget = {**ctx["diseno"], "widgets": [{"id": "r", "tipo": "reloj", "x": 10, "y": 10, "color": "#FFFFFF", "fuente": "Segoe UI", "tamano": 20, "formato": "%H:%M"}]}
    nuevo = {"herramienta": "diseno", "args": {"diseno": con_widget}}
    p = herramientas.completar_plan({"explicacion": "Listo.", "acciones": [
        {"herramienta": "diseno", "args": {"diseno": ctx["diseno"]}}, nuevo,
        {"herramienta": "explicacion", "args": {"mensaje": "El clic no se puede."}}, nuevo,
        {"herramienta": "borrar_todo", "args": {}}]}, ctx)
    nombres = [a["herramienta"] for a in p["acciones"]]
    assert nombres == ["instalar_programa", "diseno", "borrar_todo"] and d.faltan_programas(con_widget) == ["rainmeter"]
    assert p["explicacion"] == "Listo.\nEl clic no se puede."
    assert "borrar_todo" in herramientas.validar_plan(p, CFG, ctx)  # lo desconocido sigue rechazándose
















