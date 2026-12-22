"""2026-12-16, usuario: "todo lo que haga el panel lo debe hacer Luna". Cada acción del panel Luna System que cambia
algo tiene su herramienta en Luna (la que el agente de Windows puede proponer). Si el panel gana una acción nueva,
esta prueba falla hasta que Luna tenga la suya."""
import re
from pathlib import Path

from luna import herramientas, luces, panel_luna

# acción del panel (orden de panel_luna.main) -> herramienta de Luna que hace lo mismo
EQUIVALENTES = {"luces modo": "luces", "luces ajustes": "ajustar_luces", "ventiladores modo": "ventiladores",
                "auto": "rendimiento_automatico",
                "construir": "norbanner"}  # sus ajustes; el fondo es fondo_video y los escritorios guardados, escritorio
SOLO_LEER = {"estado", "plan", "aplicar",  # leer, o pedirle a Luna misma
             "chat", "enviar", "para", "leer", "registros", "registro"}  # el chat de Moon ES Luna (2026-12-20)


def test_cada_accion_del_panel_tiene_su_herramienta_en_luna():
    codigo = Path(panel_luna.__file__).read_text(encoding="utf-8")
    ordenes = set(re.findall(r'orden == "(\w+)"', codigo))
    subordenes = {f"luces {s}" for s in re.findall(r'args\[:1\] == \["(\w+)"\]',
                                                   codigo[codigo.index("def luces_panel"):
                                                          codigo.index("def _gpu_ventilador")])}
    assert subordenes == {"luces modo", "luces ajustes"}  # la prueba sí lee el panel
    acciones = (ordenes - SOLO_LEER - {"luces", "ventiladores"}) | subordenes | {"ventiladores modo"}
    faltan = {a for a in acciones if EQUIVALENTES.get(a) not in herramientas.HERRAMIENTAS}
    assert not faltan, f"el panel hace {faltan} y Luna no tiene herramienta para eso"



def test_luna_pone_los_mismos_fondos_que_construir(tmp_path):
    for n in ("a.png", "b.mp4", "c.gif"):
        (tmp_path / n).write_bytes(b"x")
        assert herramientas.HERRAMIENTAS["fondo_video"]["validar"]({"archivo": str(tmp_path / n)}, {}, {}) is None


def test_cada_ajuste_de_luces_del_panel_lo_conoce_luna():
    desc = herramientas.HERRAMIENTAS["ajustar_luces"]["descripcion"]
    assert all(k in desc for k in luces.AJUSTES_BASE)


def test_luna_ajusta_luces_y_lo_deshace(tmp_path, monkeypatch):
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "a.json")
    h = herramientas.HERRAMIENTAS["ajustar_luces"]
    args = {"cambios": {"vuelta_s": 24, "abajo": 100}}
    assert h["validar"](args, {}, {}) is None
    assert h["validar"]({"cambios": {"vuelta_s": 500}}, {}, {})
    texto, prev = h["ejecutar"]({}, {}, **args)
    assert luces.leer_ajustes()["vuelta_s"] == 24 and luces.leer_ajustes()["abajo"] == 100
    h["deshacer"]({}, prev)
    assert luces.leer_ajustes()["vuelta_s"] == 6 and luces.leer_ajustes()["abajo"] == 35


def test_luna_prende_y_apaga_el_rendimiento_automatico(tmp_path, monkeypatch):
    monkeypatch.setattr(panel_luna, "_ruta_estado", lambda: tmp_path / "p.json")
    h = herramientas.HERRAMIENTAS["rendimiento_automatico"]
    texto, prev = h["ejecutar"]({}, {}, activo=False)
    assert panel_luna.leer_estado()["automatico"] is False
    h["deshacer"]({}, prev)
    assert panel_luna.leer_estado()["automatico"] is True


def test_luces_mas_lentas_no_dispara_optimizar_la_pc():
    """2026-12-16: "el ciclo más lento" de los LEDs corría la optimización completa de la PC por la palabra lento."""
    from luna import dominios
    from luna.agentes import windows
    p = "en los leds deja el brillo al 100% pero el ciclo mas lento por eso dividimos los leds para un degradado mas uniforme"
    assert dominios.clasificar(p) == "diseno"
    assert windows._herr_diseno(p) == windows.HERR_LUCES
    assert dominios.clasificar("pon los ventiladores en silencio") == "optimizacion"


def test_ajustar_luces_revisa_que_haga_lo_pedido(tmp_path, monkeypatch):
    """2026-12-16 caso real: pidió "brillo al 100% y el ciclo más lento" y el 9B propuso vuelta_s 6 (el de ahora)."""
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "a.json")
    v = herramientas.HERRAMIENTAS["ajustar_luces"]["validar"]
    ctx = {"peticion": "en los leds deja el brillo al 100% pero el ciclo más lento para un degradado más uniforme"}
    error = v({"cambios": {"brillo": 100, "vuelta_s": 6}}, {}, ctx)
    assert "MAYOR" in error and "abajo = 100" in error  # los dos juntos
    assert "abajo = 100" in v({"cambios": {"brillo": 100, "vuelta_s": 20}}, {}, ctx)
    assert v({"cambios": {"brillo": 100, "abajo": 100, "vuelta_s": 20}}, {}, ctx) is None
    assert "MENOR" in v({"cambios": {"vuelta_s": 8}}, {}, {"peticion": "el ciclo más rápido"})


def test_cada_led_de_un_color_diferente(tmp_path, monkeypatch):
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "a.json")
    v = herramientas.HERRAMIENTAS["ajustar_luces"]["validar"]
    ctx = {"peticion": "dile a luna que cada led es de un color diferente para que el degradado sea mas uniforme"}
    assert "cada_led = 1" in v({"cambios": {"abajo": 100}}, {}, ctx)
    assert v({"cambios": {"cada_led": 1, "abajo": 100}}, {}, ctx) is None


def test_apagar_buscar_actualizaciones_es_un_ajuste_no_actualizar():
    """2026-12-16: el atajo de 'actualiza norbanner' se llevaba un pedido de ajuste."""
    from luna.agentes import windows
    assert not windows.pide_actualizar("apaga buscar actualizaciones en los ajustes de norbanner porque luna ya las "
                                       "busca e instala con sus parches")
    assert windows.pide_actualizar("actualiza norbanner")
