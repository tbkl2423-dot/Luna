"""Verificación DURA de los archivos que se van a escribir (no de lo que dice la IA, sino del resultado final).

El verificador IA lee el plan; esto revisa con código el .ini, el settings.json y los ajustes de Windhawk
YA GENERADOS: solo claves de una lista cerrada, tipos correctos y valores en rangos seguros. Se corre dos
veces: al validar el plan (el error vuelve a la IA para que corrija) y justo antes de escribir el archivo.
Devuelven None si todo está bien, o el motivo.
"""
import configparser
import re

EFECTOS = ("normal", "opaque", "clear", "blur", "acrylic")
HEX = re.compile(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?")
TEXTO = re.compile(r"[^\r\n\[\]#]{0,300}")  # sin saltos, corchetes ni # (variables y secciones de Rainmeter)


def _rango(a, b):
    def ok(v):
        return re.fullmatch(r"-?\d+", v) is not None and a <= int(v) <= b
    ok.desc = f"un entero de {a} a {b}"
    return ok


def _uno_de(*opciones):
    def ok(v):
        return v in opciones
    ok.desc = f"uno de {opciones}"
    return ok


def _texto(v):
    return TEXTO.fullmatch(v) is not None
_texto.desc = "texto de una línea sin [ ] ni #"


def _rgba(v):
    partes = v.split(",")
    return len(partes) in (3, 4) and all(re.fullmatch(r"\d{1,3}", p) and int(p) <= 255 for p in partes)
_rgba.desc = "R,G,B o R,G,B,A (0-255)"


def _url(carpeta_asistente):
    base = carpeta_asistente.replace("\\", "/")
    permitidas = [r"https://wttr\.in/[\w+%.,\-]{1,60}\?format=%t\+%C&lang=es",
                  rf"file://{re.escape(base)}/(pendientes|habitos)\.txt"]
    def ok(v):
        return any(re.fullmatch(p, v) for p in permitidas)
    ok.desc = "solo wttr.in (clima) o los .txt del asistente"
    return ok


def _esquema_ini(cfg):
    """Secciones y claves permitidas en un skin de MiSistema. Nada de acciones (LeftMouseUpAction...),
    plugins (RunCommand...) ni bangs: con esto, un .ini no puede ejecutar nada."""
    return {
        "Rainmeter": {"Update": _rango(100, 60000), "AccurateText": _rango(0, 1)},
        "Metadata": {"Name": _texto, "Information": _texto},
        "Medida": {"Measure": _uno_de("Time", "CPU", "PhysicalMemory", "FreeDiskSpace", "WebParser"),
                   "Format": _texto, "Drive": lambda v: re.fullmatch(r"[A-Z]:", v) is not None,
                   "InvertMeasure": _rango(0, 1), "URL": _url(cfg["asistente"]["carpeta"]),
                   "RegExp": _uno_de("(?siU)^(.*)$", "(?s)^(.*)$"), "StringIndex": _rango(1, 1),
                   "UpdateRate": _rango(1, 86400), "CodePage": _uno_de("65001")},
        "Texto": {"Meter": _uno_de("String"), "MeasureName": _uno_de("Medida"), "FontFace": _texto,
                  "FontSize": _rango(6, 200), "FontColor": _rgba, "AntiAlias": _rango(0, 1), "SolidColor": _rgba,
                  "Percentual": _rango(1, 1), "Text": _texto},
    }


def revisar_ini(texto, cfg):
    p = configparser.ConfigParser(strict=True, interpolation=None, delimiters=("=",))
    p.optionxform = str  # Rainmeter distingue la forma de las claves que generamos
    try:
        p.read_string(texto)
    except configparser.Error as e:
        return f".ini mal formado: {str(e).splitlines()[0]}"
    esquema = _esquema_ini(cfg)
    if not {"Rainmeter", "Texto"} <= set(p.sections()):
        return ".ini sin las secciones [Rainmeter] y [Texto]."
    for seccion in p.sections():
        if seccion not in esquema:
            return f".ini: sección [{seccion}] no permitida."
        for clave, valor in p[seccion].items():
            ok = esquema[seccion].get(clave)
            if ok is None:
                return f".ini: clave {seccion}.{clave} no permitida (solo {list(esquema[seccion])})."
            if not ok(valor):
                return f".ini: {seccion}.{clave}={valor[:40]!r} fuera de rango; debe ser {getattr(ok, 'desc', 'válido')}."
    return None


def revisar_ttb(s):
    """settings.json de TranslucentTB: estructura exacta y valores de la lista."""
    if set(s) != {"desktop_appearance", "visible_window_appearance", "maximized_window_appearance",
                  "disable_saving", "verbosity"}:
        return "settings.json de TranslucentTB con claves inesperadas."
    if s["disable_saving"] is not True or s["verbosity"] not in ("warn", "error", "info"):
        return "settings.json: disable_saving debe ser true y verbosity warn/error/info."
    if s["visible_window_appearance"] != {"enabled": False}:
        return "settings.json: visible_window_appearance debe quedar desactivado."
    for nombre in ("desktop_appearance", "maximized_window_appearance"):
        a = s[nombre]
        if a == {"enabled": False} and nombre != "desktop_appearance":
            continue
        claves = {"accent", "color", "show_peek", "show_line"} | ({"enabled"} if nombre != "desktop_appearance" else set())
        if set(a) != claves:
            return f"settings.json: {nombre} con claves inesperadas."
        if a["accent"] not in EFECTOS or not HEX.fullmatch(str(a["color"])) or \
                not all(isinstance(a[k], bool) for k in claves - {"accent", "color"}):
            return f"settings.json: {nombre} fuera de rango (efecto {EFECTOS}, color #RRGGBB(AA), banderas true/false)."
    return None


def revisar_windhawk(mod, ajustes):
    """Ajustes de un mod: claves planas y valores simples y acotados.
    shortcut: no conoce los rangos propios de cada mod (p. ej. tamaño de íconos); si se aplican mods con
    valores numéricos delicados, agregar aquí sus rangos por mod."""
    if not isinstance(ajustes, dict) or len(ajustes) > 100:
        return f"windhawk {mod}: ajustes debe ser un objeto de máximo 100 claves."
    for k, v in ajustes.items():
        if not re.fullmatch(r"[A-Za-z0-9_.\[\]]{1,80}", str(k)):
            return f"windhawk {mod}: clave {str(k)[:40]!r} no válida (solo letras, números, _ . [ ])."
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            if not -100000 <= v <= 100000:
                return f"windhawk {mod}: {k}={v} fuera de rango (-100000 a 100000)."
        elif isinstance(v, str):
            if len(v) > 300 or "\n" in v or "\r" in v:
                return f"windhawk {mod}: {k} debe ser texto de una línea (máx. 300)."
        else:
            return f"windhawk {mod}: {k} debe ser texto, número o true/false."
    return None
