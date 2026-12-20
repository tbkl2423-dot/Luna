"""2026-12-09: con un styler de Windhawk enganchado al Explorador, TranslucentTB no se engancha ("XAML Diagnostics
initialization timed out"): el fondo de la barra lo pinta el Taskbar Styler para cualquier efecto."""
from luna.herramientas import diseno

FONDO, BORDE = diseno.FONDO_BARRA


def test_con_styler_en_explorador_la_barra_va_por_windhawk():
    d = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99", "ocultar": True}, "recetas": {"sin_bandeja": {}}}
    assert diseno.barra_por_styler(d)
    assert "translucenttb" not in diseno.faltan_programas(d)
    d2 = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99"},
          "windhawk": {"mods": {"windows-11-file-explorer-styler": {"ajustes": {}}}}}
    assert diseno.barra_por_styler(d2)


def test_sin_styler_acrylic_sigue_con_translucenttb():
    d = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99"}, "windhawk": {"mods": {}}}
    assert not diseno.barra_por_styler(d) and "translucenttb" in diseno.faltan_programas(d)
    assert diseno.barra_por_styler({"barra": {"efecto": "clear"}})  # clear siempre por el styler
    assert not diseno.barra_por_styler({"barra": {"efecto": "acrylic", "maximizada": {"efecto": "opaque"}},
                                        "recetas": {"sin_bandeja": {}}})  # maximizada: solo TranslucentTB


def test_estilos_por_efecto():
    fondo, borde = diseno.estilos_barra({"efecto": "acrylic", "color": "#0E1F1A99"})
    assert 'TintColor="#0E1F1A"' in fondo and 'TintOpacity="0.6"' in fondo and 'FallbackColor="#990E1F1A"' in fondo
    assert borde == "Fill=Transparent"
    assert diseno.estilos_barra({"efecto": "clear"})[0] == "Fill=Transparent"
    assert diseno.estilos_barra({"efecto": "opaque", "color": "#112233"})[0] == "Fill=#FF112233"


def test_expandir_actualiza_el_estilo_si_ya_estaba():
    d = {"barra": {"efecto": "acrylic", "color": "#0E1F1A99"}, "recetas": {"sin_bandeja": {}},
         "windhawk": {"mods": {"windows-11-taskbar-styler": {"ajustes": {
             "controlStyles[5].target": FONDO, "controlStyles[5].styles[0]": "Fill=Transparent"}}}}}
    aj = diseno.expandir(d)["windhawk"]["mods"]["windows-11-taskbar-styler"]["ajustes"]
    assert aj["controlStyles[5].styles[0]"].startswith("Fill:=<AcrylicBrush")
    assert list(aj.values()).count(FONDO) == 1 and BORDE in aj.values()


def test_stylers_del_explorador_bloquean_a_otros_sin_preguntar():
    """2026-12-09: Windhawk preguntaba cada rato '¿bloqueo TranslucentTB\\ExplorerTAP.dll?' (ajuste en 'alert')."""
    d = {"recetas": {"sin_bandeja": {}},
         "windhawk": {"mods": {"windows-11-file-explorer-styler": {"ajustes": {"theme": "Translucent Explorer11"}},
                               "windows-11-start-menu-styler": {"ajustes": {}}}}}
    mods = diseno.expandir(d)["windhawk"]["mods"]
    assert mods["windows-11-taskbar-styler"]["ajustes"]["xamlDiagnosticsHandling"] == "block"
    assert mods["windows-11-file-explorer-styler"]["ajustes"]["xamlDiagnosticsHandling"] == "block"
    assert "xamlDiagnosticsHandling" not in mods["windows-11-start-menu-styler"]["ajustes"]  # no tiene ese ajuste
    d["windhawk"]["mods"]["windows-11-file-explorer-styler"]["ajustes"]["xamlDiagnosticsHandling"] = "allow"
    assert diseno.expandir(d)["windhawk"]["mods"]["windows-11-file-explorer-styler"]["ajustes"][
        "xamlDiagnosticsHandling"] == "allow"  # si el usuario lo eligió, se respeta
