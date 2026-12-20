"""El 9B olvida recetas/mods al reescribir el diseño y escribe mal los temas (2026-12-08)."""
from luna.agentes.windows import conservar_resto
from luna.herramientas import diseno

ACTUAL = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99"}, "widgets": [], "fondo": None, "animaciones": False,
          "windhawk": {"mods": {"translucent-windows": {"ajustes": {"BackgroundEffects.type": "acrylicblur"}}}},
          "recetas": {"barra_lateral": {"lado": "izquierda"}, "inicio_compacto": {},
                      "paneles_oscuros": {"acento": "#7FD13B"}}}

# Lo que mandó el 9B de verdad (resumido): sin recetas y con los temas como claves true.
PLAN_9B = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99"}, "widgets": [],
           "windhawk": {"mods": {"translucent-windows": {"ajustes": {"BackgroundEffects.type": "acrylicblur"}},
                                 "windows-11-start-menu-styler": {"ajustes": {"TranslucentStartMenu": True}},
                                 "windows-11-file-explorer-styler": {"ajustes": {"TranslucentExplorer11": True}}}}}


def _plan(d):
    return {"acciones": [{"herramienta": "diseno", "args": {"diseno": d}}], "explicacion": ""}


def test_recetas_y_temas():
    import copy
    p = conservar_resto(_plan(copy.deepcopy(PLAN_9B)), {"diseno": ACTUAL, "peticion": "pon glass en el menu inicio"})
    d = p["acciones"][0]["args"]["diseno"]
    assert d["recetas"] == ACTUAL["recetas"]
    assert d["animaciones"] is False
    mods = d["windhawk"]["mods"]
    assert mods["windows-11-start-menu-styler"]["ajustes"] == {"theme": "TranslucentStartMenu"}
    assert mods["windows-11-file-explorer-styler"]["ajustes"] == {"theme": "Translucent Explorer11"}


def test_clave_inventada_y_args_sueltos():
    d = {"barra": None, "widgets": [], "recetas": {},
         "windhawk": {"mods": {"windows-11-start-menu-styler": {"ajustes": {"StartMenu.style": "TranslucentStartMenu"}},
                               "windows-11-file-explorer-styler": {"ajustes": {"Explorer.style": "Translucent Explorer11"}}}}}
    plan = {"acciones": [{"herramienta": "diseno", "args": {"diseno": d, "fondo": None, "animaciones": False}}]}
    p = conservar_resto(plan, {"diseno": ACTUAL, "peticion": "glass en inicio y explorador"})
    a = p["acciones"][0]["args"]
    assert list(a) == ["diseno"]
    mods = a["diseno"]["windhawk"]["mods"]
    assert mods["windows-11-start-menu-styler"]["ajustes"] == {"theme": "TranslucentStartMenu"}
    assert mods["windows-11-file-explorer-styler"]["ajustes"] == {"theme": "Translucent Explorer11"}


def test_mod_olvidado_vuelve():
    d = {"barra": None, "widgets": [], "windhawk": {"mods": {}}, "recetas": {}}
    p = conservar_resto(_plan(d), {"diseno": ACTUAL, "peticion": "cambia el color de la barra"})
    assert "translucent-windows" in p["acciones"][0]["args"]["diseno"]["windhawk"]["mods"]


def test_si_pide_quitar_no_se_devuelve():
    d = {"barra": None, "widgets": [], "windhawk": {"mods": {}}, "recetas": {}}
    p = conservar_resto(_plan(d), {"diseno": ACTUAL, "peticion": "quita la barra lateral"})
    assert p["acciones"][0]["args"]["diseno"]["recetas"] == {}


def test_receta_y_mod_a_mano_se_suman():
    d = {"recetas": {"inicio_compacto": {}},
         "windhawk": {"mods": {"windows-11-start-menu-styler": {"ajustes": {"theme": "TranslucentStartMenu"}}}}}
    aj = diseno.expandir(d)["windhawk"]["mods"]["windows-11-start-menu-styler"]["ajustes"]
    assert aj["theme"] == "TranslucentStartMenu"
    assert any(k.startswith("controlStyles[") for k in aj)  # lo de inicio_compacto sigue
