"""Diseño de la interfaz: UN archivo JSON (config/windows/diseno.json) es la fuente de verdad.

De él se generan:
  - barra    -> settings.json de TranslucentTB (cristal/acrylic; se recarga solo al cambiar el archivo)
  - widgets  -> un skin .ini de Rainmeter por widget (reloj, cpu, ram, disco, clima, texto)
  - windhawk -> mods (de la lista permitida) y sus ajustes, con windhawk-cli
  - fondo    -> imagen de fondo de pantalla
  - animaciones -> true/false: efectos de animación de Windows (null = no tocar)
  - bordes -> "#RRGGBB": color de énfasis de Windows en bordes y barras de título; false = sin color (null = no tocar)
La IA no escribe .ini a mano: cambia el JSON ("cambia el color", "quita ese widget", "muévelo")
y aquí se regenera y recarga. Así cada valor se valida y nada raro llega a un .ini.
"""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
import winreg
from pathlib import Path

from .sistema import carpeta_temporal
from . import programas, revisar
from .revisar import EFECTOS, HEX
from .sistema import CARPETA, como_admin, datos_ps, escritorio

VACIO = {"barra": None, "widgets": [], "windhawk": {"mods": {}}, "fondo": None, "recetas": {}, "animaciones": None,
         "bordes": None}
TIPOS = ("reloj", "cpu", "ram", "disco", "clima", "texto", "pendientes", "habitos", "dock", "panel")
SEGURO = re.compile(r"[^\r\n\[\]#]*")  # sin saltos de línea ni corchetes: nada puede colarse en el .ini


def actual():
    f = CARPETA / "diseno.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else copy.deepcopy(VACIO)


def validar(d, cfg):
    """None si el diseño es válido; si no, el motivo concreto (se le devuelve a la IA para que corrija)."""
    if not isinstance(d, dict) or set(d) - set(VACIO):
        return f"El diseño debe ser un objeto con las claves {list(VACIO)}."
    barra = d.get("barra")
    if barra is not None and not isinstance(barra, dict):
        return 'barra debe ser null o un objeto {"efecto": ..., "color": ...}.'
    if not isinstance(d.get("widgets", []), list) or not all(isinstance(w, dict) for w in d.get("widgets", [])):
        return "widgets debe ser una lista de objetos."
    wh = d.get("windhawk") or {}
    if not isinstance(wh, dict) or not isinstance(wh.get("mods", {}), dict) or \
            not all(isinstance(v, dict) for v in wh.get("mods", {}).values()):
        return 'windhawk debe ser {"mods": {"<id>": {"ajustes": {...}}}}.'
    if barra is not None:
        for parte in (barra, barra.get("maximizada")):
            if parte is None:
                continue
            if not isinstance(parte, dict):
                return "barra.maximizada debe ser null o un objeto como barra."
            if parte.get("efecto") not in EFECTOS:
                return f"barra.efecto debe ser uno de {EFECTOS}."
            if not HEX.fullmatch(str(parte.get("color", "#00000000"))):
                return "barra.color debe ser #RRGGBB o #RRGGBBAA."
    ids = set()
    x0, y0, ancho, alto = escritorio()
    for w in d.get("widgets", []):
        if w.get("tipo") not in TIPOS:
            return f"widget.tipo debe ser uno de {TIPOS}."
        if not re.fullmatch(r"[a-z0-9_]{1,20}", str(w.get("id", ""))) or w["id"] in ids:
            return "Cada widget necesita un id único con minúsculas, números o _ (máx. 20)."
        ids.add(w["id"])
        if not (isinstance(w.get("x"), int) and isinstance(w.get("y"), int)
                and x0 <= w["x"] <= x0 + ancho - 40 and y0 <= w["y"] <= y0 + alto - 20):
            return (f"widget {w['id']}: x e y deben ser enteros dentro de tus pantallas "
                    f"(x {x0}..{x0 + ancho - 40}, y {y0}..{y0 + alto - 20}).")
        if not HEX.fullmatch(str(w.get("color", "#FFFFFF"))):
            return f"widget {w['id']}: color debe ser #RRGGBB o #RRGGBBAA."
        if not (isinstance(w.get("tamano", 20), int) and 6 <= w.get("tamano", 20) <= 200):
            return f"widget {w['id']}: tamano debe ser un entero de 6 a 200."
        for k in ("fuente", "formato", "texto", "etiqueta", "ciudad"):
            if k in w and not (isinstance(w[k], str) and len(w[k]) <= 120 and SEGURO.fullmatch(w[k])):
                return f"widget {w['id']}: '{k}' debe ser texto corto sin saltos de línea, # ni corchetes."
        if w["tipo"] == "dock" and revisar_dock(w):
            return revisar_dock(w)
        if w["tipo"] == "panel" and revisar_panel(w):
            return revisar_panel(w)
        if w["tipo"] == "disco" and not re.fullmatch(r"[A-Z]:", w.get("unidad", "C:")):
            return f"widget {w['id']}: unidad debe ser como C:."
    if len(ids) > 15:
        return "Máximo 15 widgets."
    permitidos = cfg["windows"]["windhawk_mods_permitidos"]
    for mod, datos in (d.get("windhawk") or {}).get("mods", {}).items():
        if mod not in permitidos:
            return f"El mod de Windhawk '{mod}' no está en la lista permitida: {list(permitidos)}."
        if not isinstance(datos.get("ajustes", {}), dict):
            return f"windhawk.mods.{mod}.ajustes debe ser un objeto de claves planas (ej. controlStyles[0].target)."
    fondo = d.get("fondo")
    if fondo is not None and not (Path(fondo).is_file() and Path(fondo).suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp")):
        return "fondo debe ser la ruta de una imagen que exista."
    if d.get("animaciones") not in (None, True, False):
        return "animaciones debe ser true, false o null."
    b = d.get("bordes")
    if not (b is None or b is False or (isinstance(b, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", b))):
        return 'bordes debe ser null (no tocar), false (sin color) o "#RRGGBB".'
    return revisar_recetas(d) or revisar_archivos(d, cfg)


def revisar_archivos(d, cfg):
    """Genera los archivos finales en memoria y los revisa con esquema y rangos (revisar.py)."""
    for w in d.get("widgets", []):
        if w.get("tipo") == "panel":  # tarjetas de lista cerrada (TARJETAS)
            error = revisar_panel(w)
            if error:
                return error
            continue
        if w.get("tipo") == "dock":  # se genera solo de listas cerradas (BOTONES); su revisión es revisar_dock
            error = revisar_dock(w)
            if error:
                return error
            continue
        error = revisar.revisar_ini(skin_ini(w), cfg)
        if error:
            return f"widget {w['id']}: {error}"
    if d.get("barra"):
        error = revisar.revisar_ttb(ttb_settings(d["barra"]))
        if error:
            return error
    for mod, datos in expandir(d)["windhawk"]["mods"].items():
        error = revisar.revisar_windhawk(mod, datos.get("ajustes", {}))
        if error:
            return error
    return None


# ---------------- Recetas: mods de Windhawk ya probados ----------------
# La IA solo elige el nombre (y a lo sumo un lado o un color); aquí se convierten en los ajustes exactos del mod.

RECETAS = {
    "barra_lateral": "barra de tareas vertical en un lado (opciones: lado izquierda|derecha)",
    "sin_bandeja": "quita de la barra el reloj, la bandeja y los iconos del sistema",
    "inicio_compacto": "menú Inicio más pequeño y sin 'Recomendaciones'",
    "paneles_oscuros": "ajustes rápidos, notificaciones y calendario negros y redondeados (opciones: acento #RRGGBB)",
    "paneles_derecha": "ajustes rápidos y notificaciones se abren a la derecha aunque la barra esté a la izquierda",
}
MOD_RECETA = {"barra_lateral": "taskbar-vertical", "sin_bandeja": "windows-11-taskbar-styler",
              "inicio_compacto": "windows-11-start-menu-styler",
              "paneles_oscuros": "windows-11-notification-center-styler", "paneles_derecha": "shell-flyout-positions"}


def _mezcla(hexa, otro, t):
    a = [int(hexa[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(otro[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def receta(nombre, opciones=None):
    """(mod, ajustes) de una receta."""
    o = opciones or {}
    if nombre == "barra_lateral":
        return MOD_RECETA[nombre], {"taskbarLocation": "right" if o.get("lado") == "derecha" else "left",
                                    "TaskbarWidth": 48}
    if nombre == "sin_bandeja":
        return MOD_RECETA[nombre], {"controlStyles[0].target": "SystemTray.SystemTrayFrame",
                                    "controlStyles[0].styles[0]": "Visibility=Collapsed"}
    if nombre == "inicio_compacto":
        return MOD_RECETA[nombre], {"controlStyles[0].target": "Grid#TopLevelSuggestionsRoot",
                                    "controlStyles[0].styles[0]": "Visibility=Collapsed",
                                    "controlStyles[1].target": "Grid#MainMenu", "controlStyles[1].styles[0]": "Width=480",
                                    "controlStyles[2].target": "Grid#FrameRoot", "controlStyles[2].styles[0]": "Height=700"}
    if nombre == "paneles_oscuros":
        c = str(o.get("acento") or "#8B5CF6").upper()[:7]
        aj = {"controlStyles[0].target": "Grid#ControlCenterRegion, Grid#NotificationCenterGrid, Grid#CalendarCenterGrid",
              "controlStyles[0].styles[0]": "Background=#0B0B0C", "controlStyles[0].styles[1]": "CornerRadius=26",
              "controlStyles[0].styles[2]": "BorderBrush=#303038", "controlStyles[0].styles[3]": "BorderThickness=1",
              "controlStyles[1].target": "Grid#L1Grid > Border", "controlStyles[1].styles[0]": "Background=Transparent",
              "controlStyles[2].target": "ScrollViewer#CalendarControlScrollViewer",
              "controlStyles[2].styles[0]": "Background=Transparent"}
        tonos = [("SystemAccentColor", c)] \
            + [(f"SystemAccentColorLight{i}", _mezcla(c, "#FFFFFF", 0.15 * i)) for i in (1, 2, 3)] \
            + [(f"SystemAccentColorDark{i}", _mezcla(c, "#000000", 0.12 * i)) for i in (1, 2, 3)]
        for i, (k, v) in enumerate(tonos):
            aj[f"themeResourceVariables[{i}]"] = f"{k}={v}"
        return MOD_RECETA[nombre], aj
    if nombre == "paneles_derecha":
        return MOD_RECETA[nombre], {"notificationCenter.horizontalAlignment": "right",
                                    "notificationCenter.horizontalShift": -16, "actionCenter.horizontalAlignment": "same"}
    raise ValueError(f"Receta desconocida: {nombre}")


def revisar_recetas(d):
    r = d.get("recetas")
    if r is None:
        return None
    if not isinstance(r, dict):
        return 'recetas debe ser un objeto: {"nombre": {opciones}}.'
    for n, o in r.items():
        if n not in RECETAS:
            return f"Receta '{n}' no existe. Hay: {list(RECETAS)}."
        if not isinstance(o, dict):
            return f"recetas.{n} debe ser un objeto ({{}} si no lleva opciones)."
        if n == "barra_lateral" and o.get("lado", "izquierda") not in ("izquierda", "derecha"):
            return "recetas.barra_lateral.lado debe ser izquierda o derecha."
        if n == "paneles_oscuros" and o.get("acento") is not None and not HEX.fullmatch(str(o["acento"])):
            return "recetas.paneles_oscuros.acento debe ser #RRGGBB."
    return None


def expandir(d):
    """Copia del diseño con las recetas convertidas en mods. Si el mismo mod también está escrito a mano, sus
    ajustes se SUMAN a los de la receta (la mano gana solo en la misma clave). Antes el de mano reemplazaba todo:
    poner theme=TranslucentStartMenu borraba los controlStyles de inicio_compacto (2026-12-08)."""
    d = copy.deepcopy(d or {})
    if not isinstance(d.get("windhawk"), dict):
        d["windhawk"] = {"mods": {}}
    mods = d["windhawk"].setdefault("mods", {})
    for n, o in (d.get("recetas") or {}).items():
        mod, aj = receta(n, o)
        propio = mods.setdefault(mod, {"ajustes": {}})
        if isinstance(propio, dict):
            propio["ajustes"] = {**aj, **(propio.get("ajustes") or {})}
    for mod in STYLERS_EXPLORADOR & set(mods):  # bloquear solo a otros consumidores de XAML Diagnostics
        if isinstance(mods[mod], dict):
            aj = mods[mod].setdefault("ajustes", {})
            if not isinstance(aj, dict):
                aj = mods[mod]["ajustes"] = {}
            aj.setdefault(AJUSTE_XAML, "block")
    if barra_por_styler(d):  # el fondo de la barra lo pinta el Taskbar Styler (ver barra_por_styler)
        aj = mods.setdefault(STYLER_BARRA, {"ajustes": {}}).setdefault("ajustes", {})
        usados = [int(m.group(1)) for k in aj for m in [re.match(r"controlStyles\[(\d+)\]", k)] if m]
        i = max(usados, default=-1) + 1
        for objetivo, estilo in zip(FONDO_BARRA, estilos_barra(d.get("barra") or {})):
            ya = next((k for k, v in aj.items() if v == objetivo and k.endswith(".target")), None)
            if ya:  # el objetivo ya está: se actualiza su estilo (p. ej. de clear a acrylic)
                aj[ya.replace(".target", ".styles[0]")] = estilo
            else:
                aj[f"controlStyles[{i}].target"] = objetivo
                aj[f"controlStyles[{i}].styles[0]"] = estilo
                i += 1
    return d


def estilos_barra(b):
    """Estilo del Taskbar Styler para [fondo, borde] según el efecto. Color del diseño: #RRGGBBAA (como TranslucentTB)."""
    efecto = b.get("efecto")
    c = (b.get("color") or "#00000000").lstrip("#")
    c = (c + "FF")[:8] if len(c) in (6, 8) else "00000000"
    rgb, alfa = c[:6], int(c[6:8], 16)
    if efecto in ("acrylic", "blur"):
        tinte = round(alfa / 255, 2) if efecto == "acrylic" else 0.0
        fondo = (f'Fill:=<AcrylicBrush BackgroundSource="HostBackdrop" TintColor="#{rgb}" '
                 f'TintOpacity="{tinte}" FallbackColor="#{c[6:8]}{rgb}" />')
    elif efecto == "opaque":
        fondo = f"Fill=#FF{rgb}"
    else:  # clear (y cualquier otro): transparente
        fondo = "Fill=Transparent"
    return [fondo, "Fill=Transparent"]


STYLER_BARRA = "windows-11-taskbar-styler"
FONDO_BARRA = ["Taskbar.TaskbarBackground > Grid > Rectangle#BackgroundFill",
               "Taskbar.TaskbarBackground > Grid > Rectangle#BackgroundStroke"]


# Mods que se enganchan al Explorador con XAML Diagnostics: con cualquiera de ellos TranslucentTB ya no se puede
# enganchar ("Explorer XAML Diagnostics initialization timed out") y la barra se queda con fondo aunque la IA lo
# reinicie (2026-12-07; volvió el 2026-12-09 con acrylic + sin_bandeja + Translucent Explorer11).
STYLERS_EXPLORADOR = {"windows-11-taskbar-styler", "windows-11-file-explorer-styler"}
# Con "alert" (lo de fábrica) Windhawk saca un mensaje "The following module is trying to use XAML diagnostics:
# ...TranslucentTB\ExplorerTAP.dll ... Do you want to block it?" cada vez que algo lo intenta (2026-12-09).
# "block" lo bloquea en silencio: la barra y el Explorador los pintan estos mods, no otro programa.
AJUSTE_XAML = "xamlDiagnosticsHandling"


def xaml_sin_bloquear():
    """Mods del Explorador instalados con xamlDiagnosticsHandling distinto de 'block' (los que sacan el mensaje)."""
    import winreg
    malos = []
    for mod in sorted(STYLERS_EXPLORADOR):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Windhawk\Engine\Mods\{mod}\Settings") as k:
                valor = winreg.QueryValueEx(k, AJUSTE_XAML)[0]
        except OSError:
            continue  # mod no instalado (o Windhawk sin ese ajuste): no saca el mensaje
        if valor != "block":
            malos.append(mod)
    return malos


def barra_por_styler(d):
    """¿El fondo de la barra lo pinta el Taskbar Styler de Windhawk en vez de TranslucentTB? Sí si el efecto es
    'clear', o si hay un styler enganchado al Explorador (entonces TranslucentTB no puede). Solo 'maximizada'
    (otro aspecto al maximizar) necesita TranslucentTB; 'normal' no necesita a ninguno."""
    b = d.get("barra") or {}
    if not b or b.get("maximizada") or b.get("efecto") in (None, "normal"):
        return False
    if b.get("efecto") == "clear":
        return True
    mods = set(((d.get("windhawk") or {}).get("mods") or {}))
    mods |= {MOD_RECETA[r] for r in (d.get("recetas") or {}) if r in MOD_RECETA}
    return bool(mods & STYLERS_EXPLORADOR)


def faltan_programas(d):
    """Qué programas necesita este diseño."""
    d = expandir(d)
    falta = []
    b = d.get("barra") or {}
    if b and not (b.get("efecto") == "normal" and not b.get("maximizada")) and not barra_por_styler(d):
        # solo "ocultar" no necesita TranslucentTB, y "clear" lo hace el styler de Windhawk
        falta.append("translucenttb")
    if d.get("widgets"):
        falta.append("rainmeter")
    if (d.get("windhawk") or {}).get("mods"):
        falta.append("windhawk")
    return falta


# ---------------- Rainmeter ----------------

def _rgba(hexa):
    h = hexa.lstrip("#")
    return ",".join(str(int(h[i:i + 2], 16)) for i in range(0, len(h), 2)) + ("" if len(h) == 8 else ",255")


def _archivo_asistente(nombre):
    from .. import nucleo
    ruta = Path(nucleo.cargar_config()["asistente"]["carpeta"]) / f"{nombre}.txt"
    return (f"Measure=WebParser\nURL=file://{ruta.as_posix()}\nCodePage=65001\n"
            "RegExp=(?s)^(.*)$\nStringIndex=1\nUpdateRate=30")


def _capa_botones(w):
    """Con la barra de Windows dentro de la muesca, los botones van en otro skin ENCIMA de ella."""
    return w["tipo"] == "dock" and bool(w.get("barra_dentro")) and bool(w["botones"] or w.get("botones_abajo") or w.get("reloj"))


def skin_ini(w):
    """Texto del skin .ini de un widget. Solo medidas de Rainmeter sin plugins ni comandos."""
    if w["tipo"] == "panel":
        from .sistema import pantalla
        return panel_ini({"tarjetas": ["hora"], **w}, pantalla()[1])
    if w["tipo"] == "dock":
        from .sistema import pantalla
        w = {"botones": [] if w.get("barra_dentro") else ["explorador"], **w,
             "ancho_alto": w.get("ancho_alto") or pantalla()}
        return dock_ini(w, "forma" if _capa_botones(w) else "todo")
    medida = {
        "reloj": f"Measure=Time\nFormat={w.get('formato', '%H:%M')}",
        "cpu": "Measure=CPU",
        "ram": "Measure=PhysicalMemory",
        "disco": f"Measure=FreeDiskSpace\nDrive={w.get('unidad', 'C:')}\nInvertMeasure=1",
        # wttr.in no pide clave. UpdateRate=1800 con Update=1000 -> cada 30 min.
        "clima": (f"Measure=WebParser\nURL=https://wttr.in/{w.get('ciudad', 'Toluca').replace(' ', '+')}?format=%t+%C&lang=es\n"
                  "RegExp=(?siU)^(.*)$\nStringIndex=1\nUpdateRate=1800"),
        "texto": None,
        # Del asistente: lee el .txt que él actualiza (cada 30 s). La IA no corre para esto.
        "pendientes": _archivo_asistente("pendientes"),
        "habitos": _archivo_asistente("habitos"),
    }[w["tipo"]]
    etiqueta = w.get("etiqueta", {"cpu": "CPU ", "ram": "RAM ", "disco": f"{w.get('unidad', 'C:')} "}.get(w["tipo"], ""))
    texto = {"cpu": f"{etiqueta}%1%", "ram": f"{etiqueta}%1%", "disco": f"{etiqueta}%1%",
             "texto": w.get("texto", "")}.get(w["tipo"], "%1")
    lineas = ["[Rainmeter]", "Update=1000", "AccurateText=1", "",
              "[Metadata]", f"Name=MiSistema {w['id']}", "Information=Generado por MiSistema desde config/windows/diseno.json", ""]
    if medida:
        lineas += ["[Medida]", medida, ""]
    lineas += ["[Texto]", "Meter=String", *(["MeasureName=Medida"] if medida else []),
               f"FontFace={w.get('fuente', 'Segoe UI')}", f"FontSize={w.get('tamano', 20)}",
               f"FontColor={_rgba(w.get('color', '#FFFFFF'))}", "AntiAlias=1",
               "SolidColor=0,0,0,1",  # casi transparente pero se puede arrastrar con el mouse
               *(["Percentual=1"] if w["tipo"] in ("ram", "disco") else []), f"Text={texto}", ""]
    return "\n".join(lineas)


def _carpeta_skins():
    ini = Path(os.path.expandvars(r"%APPDATA%\Rainmeter\Rainmeter.ini"))
    if ini.exists():
        m = re.search(r"^SkinPath=(.+)$", ini.read_text(encoding="utf-16", errors="ignore"), flags=re.M)
        if m:
            return Path(m.group(1).strip())
    # Sin ajuste propio, Rainmeter usa Documentos (en esta PC está redirigido a F:\Documentos).
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
    return Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0])) / "Rainmeter" / "Skins"


def bang(cfg, *args):
    exe = programas.exe(cfg, "rainmeter")
    subprocess.run([str(exe), *args], timeout=30)


def _aplicar_widgets(d, cfg):
    if not d["widgets"] and not programas.instalado(cfg, "rainmeter"):
        return []
    base = _carpeta_skins() / "MiSistema"
    nuevos = {w["id"]: w for w in d["widgets"]}
    log = []
    if not programas.corriendo("Rainmeter.exe"):
        subprocess.Popen([str(programas.exe(cfg, "rainmeter"))])
        time.sleep(3)
    capas = {f"{wid}_botones" for wid, w in nuevos.items() if _capa_botones(w)}
    for viejo in (base.iterdir() if base.exists() else []):
        if viejo.name not in nuevos and viejo.name not in capas:
            bang(cfg, "!DeactivateConfig", f"MiSistema\\{viejo.name}")
            shutil.rmtree(viejo)
            log.append(f"Widget quitado: {viejo.name}")
    for wid, w in nuevos.items():
        (base / wid).mkdir(parents=True, exist_ok=True)
        (base / wid / f"{wid}.ini").write_text(skin_ini(w), encoding="utf-16")  # UTF-16: acentos en Rainmeter
        entrada = base / wid / "habitos_entrada.ini"  # !WriteKeyValue no crea el archivo: tiene que existir
        if w["tipo"] == "panel" and not entrada.exists():
            entrada.write_text("[Nuevo]\nNombre=\n", encoding="utf-16")
        if _capa_botones(w):
            from .sistema import pantalla
            capa = base / f"{wid}_botones"
            capa.mkdir(parents=True, exist_ok=True)
            (capa / f"{wid}_botones.ini").write_text(dock_ini({**w, "ancho_alto": pantalla()}, "botones"), encoding="utf-16")
    bang(cfg, "!RefreshApp")
    time.sleep(2)
    for wid, w in nuevos.items():
        bang(cfg, "!ActivateConfig", f"MiSistema\\{wid}", f"{wid}.ini")
        bang(cfg, "!Refresh", f"MiSistema\\{wid}")
        if w["tipo"] == "dock":  # pegado al borde, a todo lo alto de la pantalla principal
            from .sistema import pantalla
            ancho_p, alto_p = pantalla()
            a = (int(w.get("ancho_barra", 48)) + 8) if w.get("barra_dentro") else 46
            w = {**w, "y": 0, "x": 0 if w.get("lado", "izquierda") == "izquierda" else ancho_p - round(a * alto_p / 1080) - 2}
            if w.get("barra_dentro"):  # el fondo detrás de todo (la barra transparente se dibuja encima)...
                # Con la barra oculta, las ventanas llegan al borde: el fondo va "encima" y la vigía (dock_sync)
                # sube la barra de Windows sobre él cada vez que aparece.
                oculta = bool((d.get("barra") or {}).get("ocultar"))
                bang(cfg, "!ZPos", "1" if oculta else "-2", f"MiSistema\\{wid}")
            if _capa_botones(w):  # ...y los botones y la hora en otro skin, ENCIMA de la barra
                capa = f"MiSistema\\{wid}_botones"
                bang(cfg, "!ActivateConfig", capa, f"{wid}_botones.ini")
                bang(cfg, "!Refresh", capa)
                bang(cfg, "!ZPos", "2", capa)
                bang(cfg, "!Move", str(w["x"]), "0", capa)
        if w["tipo"] == "panel":  # arriba a la derecha, como las tarjetas de un teléfono
            from .sistema import pantalla
            ancho_p, alto_p = pantalla()
            m = round(16 * alto_p / 1080)
            w = {**w, "x": ancho_p - tamano_panel(w, alto_p) - m, "y": 0}  # pegado arriba: la rayita queda en el borde, como en un teléfono
            bang(cfg, "!ZPos", CAPAS[w.get("capa", "encima")], f"MiSistema\\{wid}")
        bang(cfg, "!Move", str(w["x"]), str(w["y"]), f"MiSistema\\{wid}")
        log.append(f"Widget {w['tipo']} '{wid}' en ({w['x']}, {w['y']})")
    return log


# ---------------- TranslucentTB ----------------

def ttb_settings(barra):
    def aspecto(b):
        return {"accent": b["efecto"], "color": b.get("color", "#00000000"), "show_peek": True, "show_line": False}
    s = {"desktop_appearance": aspecto(barra), "visible_window_appearance": {"enabled": False},
         # disable_saving: el menú de TranslucentTB no sobreescribe nuestro archivo (diseno.json manda)
         "disable_saving": True, "verbosity": "warn"}
    s["maximized_window_appearance"] = ({"enabled": True, **aspecto(barra["maximizada"])}
                                        if barra.get("maximizada") else {"enabled": False})
    return s


def _aplicar_barra(d, cfg):
    ocultar = bool((d.get("barra") or {}).get("ocultar"))
    _ocultar_barra(ocultar)
    log = ["Barra de Windows: se oculta sola (aparece al llevar el mouse a su borde; si está dentro de la muesca, "
           "la muesca aparece y se esconde junto con ella)."] if ocultar else []
    if (d.get("barra") or {}).get("efecto") == "normal" and not (d.get("barra") or {}).get("maximizada"):
        return log
    if barra_por_styler(d):
        if programas.corriendo("TranslucentTB.exe"):  # dos programas peleando por la barra: se cierra el viejo
            subprocess.run(["taskkill", "/IM", "TranslucentTB.exe", "/F"], capture_output=True)
        return log + ["Barra transparente con Windhawk (Taskbar Styler); TranslucentTB no hace falta."]
    return log + _aplicar_barra_ttb(d, cfg)


def _aplicar_barra_ttb(d, cfg, reiniciar=False):
    """reiniciar=True: cierra y vuelve a abrir TranslucentTB. Hace falta cuando está abierto pero no se enganchó
    al Explorador ("XAML Diagnostics initialization timed out" en su log): la barra se queda con fondo (2026-12-07)."""
    exe = programas.exe(cfg, "translucenttb")
    if exe is None:
        return []
    if d["barra"] is None:  # sin barra en el diseño: se cierra TranslucentTB y la barra vuelve a ser la normal
        subprocess.run(["taskkill", "/IM", "TranslucentTB.exe", "/F"], capture_output=True)
        return ["Barra de tareas normal (TranslucentTB cerrado)."]
    (exe.parent / "settings.json").write_text(json.dumps(ttb_settings(d["barra"]), indent=2), encoding="utf-8")
    if reiniciar and programas.corriendo("TranslucentTB.exe"):
        subprocess.run(["taskkill", "/IM", "TranslucentTB.exe", "/F"], capture_output=True)
        import time
        time.sleep(1.5)
    if not programas.corriendo("TranslucentTB.exe"):
        subprocess.Popen([str(exe)], cwd=exe.parent)
    return [f"Barra: {d['barra']['efecto']} {d['barra'].get('color', '')}"]


# ---------------- Windhawk ----------------

WINDHAWK_PS = r"""
$cli = $datos.cli
foreach ($id in $datos.instalar) { "Instalando mod $id..."; & $cli mod install $id
  & $cli mod enable $id }  # reinstalar uno que se había desactivado lo dejaba desactivado (2026-12-07)
foreach ($m in $datos.ajustes) {
  # `set` cambia SOLO estas claves (valida cada una); `write` exigía TODAS las del mod y fallaba (2026-12-07).
  $pares = @($m.ajustes.PSObject.Properties | ForEach-Object {
    $v = if ($_.Value -is [bool]) { "$($_.Value)".ToLower() } else { "$($_.Value)" }
    # PowerShell 5.1 borra las comillas al pasar argumentos a un .exe (el XAML las necesita): se escapan.
    "$($_.Name)=$v" -replace '"', '\"' })
  "Ajustes de $($m.id): $($pares -join ', ')"; & $cli mod settings set $m.id @pares
}
foreach ($id in $datos.desactivar) { "Desactivando mod $id"; & $cli mod disable $id }
"""


def _aplicar_windhawk(d, previo, cfg):
    nuevos = (d.get("windhawk") or {}).get("mods", {})
    viejos = (previo.get("windhawk") or {}).get("mods", {})
    if nuevos == viejos:  # mods y ajustes iguales: nada que hacer (y no se pide permiso de administrador)
        return []
    cli = programas.exe(cfg, "windhawk_cli")
    if cli is None:
        raise RuntimeError("No encuentro windhawk-cli.exe (viene con Windhawk 2.0). ¿Está instalado Windhawk?")
    datos = {"cli": str(cli), "instalar": [m for m in nuevos if m not in viejos],
             "ajustes": [{"id": m, "ajustes": v.get("ajustes", {})} for m, v in nuevos.items() if v.get("ajustes")],
             "desactivar": [m for m in viejos if m not in nuevos]}
    texto, _ = como_admin(datos_ps(datos) + WINDHAWK_PS)
    return [texto]


# ---------------- Fondo ----------------

def _fondo_actual():
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop")
    return winreg.QueryValueEx(k, "WallPaper")[0] or None


def _aplicar_fondo(d, previo):
    if d.get("fondo") == previo.get("fondo") or not d.get("fondo"):
        return []
    import ctypes
    ctypes.windll.user32.SystemParametersInfoW(20, 0, str(d["fondo"]), 3)  # 20 = SPI_SETDESKWALLPAPER
    return [f"Fondo: {d['fondo']}"]


def _animaciones_actuales():
    import ctypes
    v = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(v.value)


def _aplicar_animaciones(d, previo):
    """Efectos de animación de Windows (Accesibilidad > Efectos visuales). Sin ellos los paneles aparecen
    directamente, sin deslizarse desde el lado de la barra de tareas."""
    quiero = d.get("animaciones")
    if quiero is None or quiero == _animaciones_actuales():
        return []
    import ctypes
    ctypes.windll.user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(int(quiero)), 3)  # SPI_SETCLIENTAREAANIMATION
    return [f"Animaciones de Windows: {'activadas' if quiero else 'desactivadas'}"]


# ---------------- Bordes: color de énfasis de Windows en bordes y barras de título ----------------
# "bordes": null = no tocar | false = sin color en bordes | "#RRGGBB" = ese color como énfasis de Windows y en bordes.
# Windows ya tenía ColorPrevalence=1, pero su énfasis era gris (#484A4C): el verde solo vivía en los mods (2026-12-08).
DWM = r"Software\Microsoft\Windows\DWM"
ACENTO = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"


def _rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _abgr(c):
    r, g, b = _rgb(c)
    return 0xFF000000 | (b << 16) | (g << 8) | r


def _bordes_actuales():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DWM) as k:
            if not winreg.QueryValueEx(k, "ColorPrevalence")[0]:
                return False
            v = winreg.QueryValueEx(k, "AccentColor")[0]
    except OSError:
        return False
    return f"#{v & 0xFF:02X}{(v >> 8) & 0xFF:02X}{(v >> 16) & 0xFF:02X}"


def _aplicar_bordes(d, previo):
    quiero = d.get("bordes")
    if quiero is None or quiero == _bordes_actuales():
        return []
    import ctypes
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, DWM) as k:
        winreg.SetValueEx(k, "ColorPrevalence", 0, winreg.REG_DWORD, 0 if quiero is False else 1)
        if quiero is not False:
            c = quiero.upper()
            r, g, b = _rgb(c)
            argb = 0xC4000000 | (r << 16) | (g << 8) | b
            winreg.SetValueEx(k, "AccentColor", 0, winreg.REG_DWORD, _abgr(c))
            winreg.SetValueEx(k, "ColorizationColor", 0, winreg.REG_DWORD, argb)
            winreg.SetValueEx(k, "ColorizationAfterglow", 0, winreg.REG_DWORD, argb)
    if quiero is not False:
        # Paleta de Windows (8 colores RGBA): claro3, claro2, claro1, base, oscuro1, oscuro2, oscuro3, oscuro3.
        tonos = [_mezcla(c, "#FFFFFF", 0.15 * i) for i in (3, 2, 1)] + [c] + \
                [_mezcla(c, "#000000", 0.12 * i) for i in (1, 2, 3, 3)]
        paleta = b"".join(bytes(_rgb(t)) + b"\x00" for t in tonos)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ACENTO) as k:
            winreg.SetValueEx(k, "AccentPalette", 0, winreg.REG_BINARY, paleta)
            winreg.SetValueEx(k, "AccentColorMenu", 0, winreg.REG_DWORD, _abgr(c))
            winreg.SetValueEx(k, "StartColorMenu", 0, winreg.REG_DWORD, _abgr(tonos[5]))
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 3000, None)
    return [f"Bordes de ventanas: {'sin color' if quiero is False else quiero + ' (también es el color de énfasis de Windows)'}"]


def aplicar(d, cfg, previo=None):
    """Aplica el diseño completo y lo guarda. Devuelve (texto, deshacer = el diseño anterior).

    previo=VACIO (al reaplicar en un Windows nuevo) hace que todo se trate como nuevo, mods incluidos.
    """
    error = revisar_archivos(d, cfg)
    if error:
        raise ValueError(f"No escribí nada: {error}")
    previo = copy.deepcopy(previo) if previo is not None else actual()
    if previo.get("fondo") is None:
        previo["fondo"] = _fondo_actual()  # para poder volver a tu fondo de antes
    if previo.get("animaciones") is None:
        previo["animaciones"] = _animaciones_actuales()
    if previo.get("bordes") is None:
        previo["bordes"] = _bordes_actuales()  # para volver a tu color de antes
    log = _aplicar_barra(d, cfg) + _aplicar_widgets(d, cfg) + _aplicar_windhawk(expandir(d), expandir(previo), cfg) + _aplicar_fondo(d, previo)
    log += _aplicar_animaciones(d, previo) + _aplicar_bordes(d, previo)
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / "diseno.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    log.append(f"Guardado en {CARPETA / 'diseno.json'} (edítalo o pídeme cambios).")
    return "\n".join(log), {"diseno": previo}


# ---------------- Tema oscuro / claro ----------------

TEMA = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def tema_actual():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEMA) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in ("AppsUseLightTheme", "SystemUsesLightTheme")}
    except OSError:
        return {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}  # sin valores = claro (el de fábrica)


def poner_tema(valores):
    """Escribe los dos valores (1 = claro, 0 = oscuro) y avisa a Windows para que lo aplique sin reiniciar."""
    import ctypes
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, TEMA) as k:
        for n, v in valores.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, int(v))
    # WM_SETTINGCHANGE "ImmersiveColorSet": barra, Explorador y apps cambian al momento.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 3000, None)


def tema(modo):
    """Modo de Windows y de las apps. Solo tu usuario (HKCU): sin admin. Devuelve (texto, valores de antes)."""
    previo = tema_actual()
    claro = 0 if modo == "oscuro" else 1
    if set(previo.values()) == {claro}:
        return f"Ya estaba en tema {modo}; no cambié nada.", previo
    poner_tema({"AppsUseLightTheme": claro, "SystemUsesLightTheme": claro})
    return f"Tema {modo} puesto (Windows y apps).", previo


# ---------------- Modo juego ----------------

def modo_juego(cfg, activar, pausar_widgets=False):
    from .. import acciones, nucleo
    log = []
    if activar:
        for m in nucleo.modelos_en_vram(cfg):  # la IA suelta la VRAM para el juego
            nucleo.descargar_de_vram(cfg, m)
            log.append(f"Modelo {m} descargado de la VRAM.")
        if pausar_widgets and programas.corriendo("Rainmeter.exe"):
            bang(cfg, "!Quit")
            log.append("Rainmeter pausado (vuelve con 'quita el modo juego' o al reiniciar).")
    elif programas.instalado(cfg, "rainmeter") and not programas.corriendo("Rainmeter.exe"):
        subprocess.Popen([str(programas.exe(cfg, "rainmeter"))])
        log.append("Rainmeter reanudado.")
    log.append(acciones.perfil_juego(cfg, activar))
    return "\n".join(log)


def instalar_skin(cfg, url):
    """Camino 1 de replicar: descarga el .rmskin original y lo abre con el instalador de Rainmeter."""
    import tempfile
    from .sistema import descargar
    archivo = descargar(url, carpeta_temporal() / (url.rsplit("/", 1)[1].split("?")[0] or "skin.rmskin"))
    instalador = programas.exe(cfg, "rainmeter").parent / "SkinInstaller.exe"
    subprocess.run([str(instalador), str(archivo)])  # muestra su ventana: ahí ves qué trae y confirmas
    return f"Se abrió el instalador de Rainmeter con {archivo.name}."


# ---------------- Dock lateral (barra estilo "muesca" a un lado, como en la imagen del usuario 2026-12-07) ----------------
# Lista CERRADA: la IA elige botones por nombre; el ícono y el comando los pone el código (no puede inventar comandos).
BOTONES = {
    "usuario": ("\ue77b", '["ms-settings:yourinfo"]'),
    "buscar": ("\ue721", '["explorer.exe" "shell:::{2559a1f8-21d7-11d4-bdaf-00c04f60b9f0}"]'),
    "inicio": ("\ue80f", '["powershell.exe" "-NoProfile -WindowStyle Hidden -Command (New-Object -ComObject WScript.Shell).SendKeys(\'^{ESC}\')"]'),
    "escritorio": ("\ue7f4", '["explorer.exe" "shell:::{3080F90D-D7AD-11D9-BD98-0000947B0257}"]'),
    "explorador": ("\ue8b7", '["explorer.exe"]'),
    "configuracion": ("\ue713", '["ms-settings:"]'),
    "steam": ("\ue7fc", '["steam://open/main"]'),
    "discord": ("\ue8bd", '["discord://"]'),
    "ajustes_rapidos": ("\ue701", '["ms-actioncenter:controlcenter/"]'),  # red, volumen, brillo (los de la bandeja)
    "volumen": ("\ue767", '["ms-actioncenter:controlcenter/"]'),
    "notificaciones": ("\uea8f", '["ms-actioncenter:"]'),
}


def _geometria_dock(w):
    """Medidas del dock (las comparten el skin de la forma y el de los botones)."""
    _, alto = w["ancho_alto"]
    f = alto / 1080
    g = {"f": f, "alto": alto, "t": round(6 * f), "ancho": round(46 * f), "paso": round(44 * f), "r": round(40 * f)}
    reloj_h = round(52 * f) if w.get("reloj") else 0
    abajo = w.get("botones_abajo", [])
    h = (len(w["botones"]) + len(abajo)) * g["paso"] + round(16 * f) + reloj_h
    if w.get("barra_dentro"):  # la barra REAL de Windows (vertical, transparente) va dentro de la muesca
        g["ancho"] = round((int(w.get("ancho_barra", 48)) + 8) * f)
        h = max(h + 4 * g["paso"], round(alto * int(w.get("alto_muesca_pct", 60)) / 100))
    yc = alto // 2
    g["y1"], g["y2"] = yc - h // 2, yc + h // 2
    g["W"] = g["ancho"] + 2
    g["der"] = w.get("lado") == "derecha"
    if w.get("barra_dentro"):  # centrados con los íconos de la barra de Windows
        c = round(int(w.get("ancho_barra", 48)) / 2 * f)
        g["cx"] = g["W"] - c if g["der"] else c
    else:
        g["cx"] = g["W"] - g["ancho"] // 2 - 1 if g["der"] else g["ancho"] // 2 + 1
    g["reloj_h"] = reloj_h
    return g


def _boton_ini(i, b, x, y, f, icono):
    glifo, accion = BOTONES[b]
    return [f"[Boton{i}]", "Meter=String", f"Text={glifo}", "FontFace=Segoe Fluent Icons",
            f"FontSize={round(13 * f)}", f"FontColor={icono}", "AntiAlias=1", "StringAlign=CenterCenter",
            f"X={x}", f"Y={y}", "SolidColor=0,0,0,1", f"LeftMouseUpAction={accion}",
            f"MouseOverAction=[!SetOption Boton{i} FontColor 255,255,255][!UpdateMeter Boton{i}][!Redraw]",
            f"MouseLeaveAction=[!SetOption Boton{i} FontColor {icono}][!UpdateMeter Boton{i}][!Redraw]", ""]


def dock_ini(w, parte="todo"):
    """Skin del dock: una franja delgada a todo lo alto del borde y, a media altura, la "muesca".
    parte="forma": solo el fondo (va DETRÁS de la barra de Windows); "botones": solo botones y reloj (van ENCIMA);
    "todo": ambos en un solo skin (dock sin la barra de Windows dentro)."""
    g = _geometria_dock(w)
    f, alto, t, ancho, paso, r, y1, y2, W, cx = (g[k] for k in ("f", "alto", "t", "ancho", "paso", "r", "y1", "y2", "W", "cx"))
    X = (lambda x: W - x) if g["der"] else (lambda x: x)  # espejo para el lado derecho
    color, icono = _rgba(w.get("color", "#1E1E22")), _rgba(w.get("color_iconos", "#C8C8D0"))
    lineas = ["[Rainmeter]", "Update=1000" if (w.get("reloj") and parte != "forma") else "Update=-1", "AccurateText=1", "",
              "[Metadata]", f"Name=MiSistema {w['id']}", "Information=Dock generado por MiSistema", ""]
    if parte != "botones":
        camino = (f"{X(0)},0 | LineTo {X(t)},0 | LineTo {X(t)},{y1 - r} | "
                  f"CurveTo {X(ancho)},{y1},{X(t)},{y1 - round(r * .35)},{X(ancho)},{y1 - round(r * .65)} | "
                  f"LineTo {X(ancho)},{y2} | CurveTo {X(t)},{y2 + r},{X(ancho)},{y2 + round(r * .65)},{X(t)},{y2 + round(r * .35)} | "
                  f"LineTo {X(t)},{alto} | LineTo {X(0)},{alto} | ClosePath 1")
        lineas += ["[Forma]", "Meter=Shape", f"Shape=Path Dock | Fill Color {color} | StrokeWidth 0", f"Dock={camino}", ""]
    if parte == "forma":
        return "\n".join(lineas)
    # Botones de arriba desde el borde superior de la muesca; los de abajo y el reloj, pegados al borde inferior
    # (con la barra de Windows dentro, el centro queda libre para sus íconos).
    y = y1 + round(8 * f)
    for i, b in enumerate(w["botones"], 1):
        lineas += _boton_ini(i, b, cx, y + paso * (i - 1) + paso // 2, f, icono)
    abajo = w.get("botones_abajo", [])
    yb = (y2 - round(8 * f) - g["reloj_h"] - paso * len(abajo)) if w.get("barra_dentro") else y + paso * len(w["botones"])
    for j, b in enumerate(abajo):
        lineas += _boton_ini(len(w["botones"]) + j + 1, b, cx, yb + paso * j + paso // 2, f, icono)
    if w.get("reloj"):
        yr = yb + paso * len(abajo) + round(4 * f)
        lineas += ["[Hora]", "Measure=Time", "Format=%H:%M", "", "[Fecha]", "Measure=Time", "Format=%d/%m", "",
                   "[TextoHora]", "Meter=String", "MeasureName=Hora", "FontFace=Segoe UI Semibold",
                   f"FontSize={round(10 * f)}", f"FontColor={icono}", "AntiAlias=1", "StringAlign=CenterCenter",
                   f"X={cx}", f"Y={yr + round(12 * f)}", "SolidColor=0,0,0,1",
                   'LeftMouseUpAction=["ms-actioncenter:"]', "",  # clic en la hora: calendario y notificaciones
                   "[TextoFecha]", "Meter=String", "MeasureName=Fecha", "FontFace=Segoe UI",
                   f"FontSize={round(8 * f)}", f"FontColor={icono}", "AntiAlias=1", "StringAlign=CenterCenter",
                   f"X={cx}", f"Y={yr + round(32 * f)}", ""]
    return "\n".join(lineas)


def revisar_dock(w):
    if w.get("barra_dentro") and not (isinstance(w.get("alto_muesca_pct", 60), int) and 20 <= w.get("alto_muesca_pct", 60) <= 95
                                      and isinstance(w.get("ancho_barra", 48), int) and 32 <= w.get("ancho_barra", 48) <= 120):
        return f"dock {w.get('id')}: alto_muesca_pct 20-95 y ancho_barra 32-120 (enteros)."
    minimo = 0 if w.get("barra_dentro") else 1  # con la barra real dentro, los botones sobran (ya tiene Inicio y buscar)
    arriba, abajo = w.get("botones"), w.get("botones_abajo", [])
    if not (isinstance(arriba, list) and isinstance(abajo, list) and minimo <= len(arriba) + len(abajo) <= 8
            and all(b in BOTONES for b in arriba + abajo) and len(set(arriba + abajo)) == len(arriba + abajo)):
        return (f"dock {w.get('id')}: botones (arriba) y botones_abajo: entre los dos de {minimo} a 8 sin repetir, "
                f"de {list(BOTONES)}.")
    if w.get("lado", "izquierda") not in ("izquierda", "derecha"):
        return f"dock {w.get('id')}: lado debe ser izquierda o derecha."
    if not isinstance(w.get("reloj", False), bool):
        return f"dock {w.get('id')}: reloj debe ser true o false."
    for k in ("color", "color_iconos"):
        if k in w and not HEX.fullmatch(str(w[k])):
            return f"dock {w.get('id')}: {k} debe ser #RRGGBB o #RRGGBBAA."
    return None


def _ocultar_barra(ocultar):
    """Ocultar automáticamente la barra de Windows (lo mismo que el ajuste de Windows). Sin reiniciar el Explorador."""
    import ctypes

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("hWnd", ctypes.c_void_p), ("uCallbackMessage", ctypes.c_uint32),
                    ("uEdge", ctypes.c_uint32), ("rc", ctypes.c_long * 4), ("lParam", ctypes.c_ssize_t)]
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(abd)
    abd.hWnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    abd.lParam = 1 if ocultar else 2  # ABS_AUTOHIDE / ABS_ALWAYSONTOP
    ctypes.windll.shell32.SHAppBarMessage(10, ctypes.byref(abd))  # ABM_SETSTATE


# ---------------- Panel tipo teléfono (tarjetas) ----------------
# Pedido 2026-12-07: "la hora y demás configuraciones del lado derecho arriba, como un teléfono" (imagen de tarjetas
# redondeadas negro/blanco con acento rojo-naranja). Tarjetas de lista CERRADA; el código pone medidas y comandos.
TARJETAS = ("hora", "ajustes", "sistema")  # tarjetas ya hechas; las demás las diseña la IA (objetos, ver DATOS)
AJUSTES_PANEL = ("ajustes_rapidos", "volumen", "notificaciones", "configuracion")

# Tarjetas que inventa la IA: {"titulo": "...", "dato": <DATOS>, "forma": <FORMAS>, "ancha": true|false, "color": "#RRGGBB"}.
# Ella decide qué mostrar y cómo; el DATO sale de esta lista cerrada (nada de comandos ni rutas inventadas) y el
# código dibuja la forma. Pedido 2026-12-07: "esas tarjetas las debe generar la IA, no tú".
DATOS = {
    "cpu": {"desc": "uso del CPU %", "medida": "mCPU", "texto": "%1%", "extra": ("NumOfDecimals=0",),
            "proporcion": "[mCPU]/100"},
    "ram": {"desc": "RAM usada %", "medida": "mRAM", "texto": "%1%", "extra": ("Percentual=1", "NumOfDecimals=0"),
            "proporcion": "[mRAM:%]/100"},
    "disco_c": {"desc": "disco C: usado %", "medida": "mDisco", "texto": "%1%",
                "extra": ("Percentual=1", "NumOfDecimals=0"), "proporcion": "[mDisco:%]/100"},
    "temperatura_cpu": {"desc": "temperatura del CPU en °C (muestra -- si los sensores no tienen de dónde leerla)",
                        "grupo": "temp", "medida": "mCPUt", "texto": "%1°", "proporcion": "Clamp([mCPUt],0,100)/100",
                        "color": "#ColTempCPU#"},
    "temperatura_gpu": {"desc": "temperatura de la tarjeta gráfica (GPU) en °C", "grupo": "temp",
                        "medida": "mGPU", "texto": "%1°", "proporcion": "Clamp([mGPU],0,100)/100", "color": "#ColTemp#"},
    "uso_gpu": {"desc": "uso de la GPU %", "grupo": "temp", "medida": "mGPUuso", "texto": "%1%",
                "proporcion": "Clamp([mGPUuso],0,100)/100"},
    "habitos_hoy": {"desc": "hábitos hechos hoy / total", "grupo": "habitos", "medida": ("mHechos", "mTotal"),
                    "texto": "%1/%2", "proporcion": "[mHabPct]"},
    "habitos_lista": {"desc": "lista de hábitos para palomear los de hoy y agregar nuevos (forma lista)",
                      "grupo": "habitos", "medida": "mHechos", "texto": "%1", "lista": True},
    "habitos_semana": {"desc": "hábitos hechos cada día de los últimos 7 días", "grupo": "habitos", "medida": "mD6",
                       "texto": "%1 hoy", "serie": True},
    "avance_dia": {"desc": "cuánto va del día %", "medida": "mAvance", "texto": "%1%",
                   "extra": ("Percentual=1", "NumOfDecimals=0"), "proporcion": "[mAvance]"},
    "hora": {"desc": "hora HH:MM", "medida": "mHora", "texto": "%1"},
    "fecha": {"desc": "día y mes", "medida": "mFecha", "texto": "%1"},
    "pendientes": {"desc": "lista de pendientes del asistente", "grupo": "pendientes", "medida": "mPend", "texto": "%1"},
    "clima": {"desc": "temperatura y clima de afuera", "grupo": "clima", "medida": "mClima", "texto": "%1"},
    "programas_abiertos": {"desc": "íconos (solo imágenes) de los programas de la bandeja de Windows que están "
                                   "corriendo; nombre al pasar el mouse, clic abre y clic derecho da un menú Abrir/Cerrar/"
                                   "Ubicación (ya viene así; "
                                   "forma texto, ancha)",
                           "grupo": "programas", "medida": "mProg1", "texto": "%1", "solo_texto": True},
}
FORMAS = {"numero": "valor grande", "barra": "valor grande y una barra de avance (datos con %)",
          "grafica": "barras por día (solo habitos_semana)",
          "lista": "casillas para palomear y botón Agregar (solo habitos_lista)",
          "barras": "2 o 3 valores en la misma tarjeta, cada uno con su nombre y su barra (lleva datos: [...] en vez de dato)", "texto": "texto chico de varias líneas (pendientes, clima)"}
PROGRAMAS_TARJETA = 10  # = uso.PROGRAMAS_TARJETA
TITULO = re.compile(r"[\w áéíóúñÁÉÍÓÚÑüÜ·.,:()/+-]{1,24}")


def _ancha(t):
    # Una gráfica de 7 días no cabe en una cuadrada (el 9B la pedía cuadrada, 2026-12-07): siempre ancha.
    return t == "hora" or (isinstance(t, dict) and (bool(t.get("ancha")) or t.get("forma") in ("grafica", "lista")))


def _sin_huecos(tarjetas):
    """Una cuadrada de la IA que queda sola en su fila (le sigue una ancha o es la última) se estira a lo ancho:
    así no queda un hueco a su lado (pasó con Temperatura, 2026-12-07)."""
    out, run = [], []
    for t in list(tarjetas) + [None]:
        if t is not None and not _ancha(t):
            run.append(t)
            continue
        if len(run) % 2 and isinstance(run[-1], dict):
            run[-1] = {**run[-1], "ancha": True}
        out += run + ([t] if t is not None else [])
        run = []
    return out


# Nombre corto de cada dato en una tarjeta "barras" (pedido 2026-12-07: CPU y gráfica en un solo widget).
CORTO = {"temperatura_cpu": "CPU", "temperatura_gpu": "GPU", "uso_gpu": "GPU uso", "cpu": "CPU", "ram": "RAM",
         "disco_c": "Disco C:", "habitos_hoy": "Hábitos", "avance_dia": "Día"}


def _datos_de(t):
    return [t["dato"]] if t.get("dato") else list(t.get("datos") or [])


def revisar_tarjeta(t):
    if not isinstance(t, dict):
        return f"cada tarjeta es una de {list(TARJETAS)} o un objeto {{titulo, dato, forma, ancha}}."
    if set(t) - {"titulo", "dato", "datos", "forma", "ancha", "color"}:
        return "una tarjeta solo lleva titulo, dato (o datos), forma, ancha y color."
    if t.get("forma") == "barras":
        ds = t.get("datos")
        if "dato" in t or not (isinstance(ds, list) and 2 <= len(ds) <= 3 and len(set(map(str, ds))) == len(ds)):
            return 'tarjeta barras: lleva "datos" con 2 o 3 datos distintos (no "dato").'
        for x in ds:
            if x not in DATOS or "proporcion" not in DATOS[x]:
                return f"tarjeta barras: {x} no sirve; usa datos con %: {[k for k, v in DATOS.items() if 'proporcion' in v]}."
        if not TITULO.fullmatch(str(t.get("titulo", ""))):
            return "tarjeta: titulo de 1 a 24 letras (sin % ni corchetes)."
        if "color" in t and not HEX.fullmatch(str(t["color"])):
            return "tarjeta: color debe ser #RRGGBB."
        return None if isinstance(t.get("ancha", False), bool) else "tarjeta: ancha debe ser true o false."
    if "datos" in t:
        return 'tarjeta: "datos" solo va con la forma barras; las demás llevan un solo "dato".'
    d = DATOS.get(t.get("dato"))
    if d is None:
        return f"tarjeta: dato debe ser uno de {list(DATOS)}."
    if not TITULO.fullmatch(str(t.get("titulo", ""))):
        return "tarjeta: titulo de 1 a 24 letras (sin % ni corchetes)."
    forma = t.get("forma")
    if forma not in FORMAS:
        return f"tarjeta: forma debe ser una de {list(FORMAS)}."
    if forma == "barra" and "proporcion" not in d:
        return f"tarjeta: el dato {t['dato']} no tiene barra (no es un %); usa numero o texto."
    if d.get("solo_texto") and forma != "texto":
        return f"tarjeta: el dato {t['dato']} es una lista de nombres; usa la forma texto."
    if forma == "grafica" and not d.get("serie"):
        return "tarjeta: la forma grafica solo sirve con habitos_semana."
    if (forma == "lista") != bool(d.get("lista")):
        return "tarjeta: la forma lista va solo con el dato habitos_lista (y ese dato solo con la forma lista)."
    if not isinstance(t.get("ancha", False), bool):
        return "tarjeta: ancha debe ser true o false."
    if "color" in t and not HEX.fullmatch(str(t["color"])):
        return "tarjeta: color debe ser #RRGGBB."
    return None


def _medidas_tarjetas(tarjetas, acento):
    """Medidas que leen los archivos que escribe la vigía (temperatura) y el asistente (hábitos, pendientes)."""
    from .. import nucleo
    grupos = {DATOS[x].get("grupo") for t in tarjetas if isinstance(t, dict) for x in _datos_de(t)}
    if not grupos - {None}:
        return []
    cfg = nucleo.cargar_config()
    L = []
    if "temp" in grupos:
        ruta = (Path(cfg["sensores"]["carpeta"]) / "temperatura.txt").as_posix()
        L += ["[mTempArch]", "Measure=WebParser", f"URL=file://{ruta}", "CodePage=65001",
              "RegExp=(?s)^(\\d*)\\|(\\d*)\\|?(\\d*)", "UpdateRate=15", "",
              "[mGPU]", "Measure=WebParser", "URL=[mTempArch]", "StringIndex=1", "RegExpSubstitute=1",
              'Substitute="^$":"--"',
              # Roja desde 80 °C (los actions corren solo al cruzar el umbral)
              "IfCondition=mGPU >= 80", "IfTrueAction=[!SetVariable ColTemp \"239,68,68,255\"]",
              f"IfFalseAction=[!SetVariable ColTemp \"{acento}\"]", "",
              "[mGPUuso]", "Measure=WebParser", "URL=[mTempArch]", "StringIndex=2", "RegExpSubstitute=1",
              'Substitute="^$":"--"', "",
              "[mCPUt]", "Measure=WebParser", "URL=[mTempArch]", "StringIndex=3", "RegExpSubstitute=1",
              'Substitute="^$":"--"', "IfCondition=mCPUt >= 85",
              'IfTrueAction=[!SetVariable ColTempCPU "239,68,68,255"]',
              f'IfFalseAction=[!SetVariable ColTempCPU "{acento}"]', ""]
    if "habitos" in grupos:
        ruta = (Path(cfg["asistente"]["carpeta"]) / "habitos_panel.txt").as_posix()
        L += ["[mHabArch]", "Measure=WebParser", f"URL=file://{ruta}", "CodePage=65001",
              "RegExp=(?s)^" + "\\|".join(["(\\d+)"] * 9 + ["(.)"] * 7), "UpdateRate=30", ""]
        hijos = [("mHechos", 1), ("mTotal", 2)] + [(f"mD{j}", 3 + j) for j in range(7)] + [(f"mL{j}", 10 + j) for j in range(7)]
        for n, i in hijos:
            L += [f"[{n}]", "Measure=WebParser", "URL=[mHabArch]", f"StringIndex={i}", ""]
        L += ["[mHabPct]", "Measure=Calc", "Formula=(mTotal > 0 ? mHechos / mTotal : 0)", "MinValue=0", "MaxValue=1", "",
              "[mHabMax]", "Measure=Calc", "Formula=Max(mTotal, 1)", ""]
    if any(isinstance(t, dict) and t.get("forma") == "lista" for t in tarjetas):
        from .. import asistente
        # Rainmeter solo deja escribir dentro de su carpeta de skins: el archivo va junto al .ini del panel.
        entrada = "#CURRENTPATH#habitos_entrada.ini"
        pyw = Path(sys.executable).with_name("pythonw.exe")
        script = Path(asistente.__file__).with_name("habitos_panel.py")
        L += ["[mNuevoHab]", "Measure=Plugin", "Plugin=InputText", "SolidColor=24,24,28,255", "FontColor=255,255,255,255",
              "FontFace=Segoe UI", "FontSize=11", "StringAlign=Left", "FocusDismiss=1", "DefaultValue=",
              "X=#NuevoX#", "Y=#NuevoY#", "W=#NuevoW#", "H=#NuevoH#",
              # Lo escrito va a un archivo; el script solo recibe la palabra "agregar".
              f'Command1=[!WriteKeyValue Nuevo Nombre "$UserInput$" "{entrada}"]["{pyw}" "{script}" agregar]'
              "[!SetVariable Escribiendo 0][!ShowMeterGroup Tarjetas][!Redraw]",
              "OnDismissAction=[!SetVariable Escribiendo 0][!ShowMeterGroup Tarjetas][!Redraw]", ""]
    if "pendientes" in grupos:
        L += ["[mPend]", _archivo_asistente("pendientes"), ""]
    if "programas" in grupos:  # lo escribe la vigía cada pocos segundos (uso.escribir_programas_abiertos)
        ruta = (Path(cfg["sensores"]["carpeta"]) / "programas_panel.txt").as_posix()
        L += ["[mProgArch]", "Measure=WebParser", f"URL=file://{ruta}", "CodePage=65001",
              r"RegExp=(?s)^(\d*)" + r"\|([^|]*)" * PROGRAMAS_TARJETA, "UpdateRate=2", "",
              "[mProgVer]", "Measure=WebParser", "URL=[mProgArch]", "StringIndex=1", ""]
        for i in range(1, PROGRAMAS_TARJETA + 1):
            L += [f"[mProg{i}]", "Measure=WebParser", "URL=[mProgArch]", f"StringIndex={i + 1}", "",
                  # la × solo aparece donde hay un programa
                  f"[mProgX{i}]", "Measure=WebParser", "URL=[mProgArch]", f"StringIndex={i + 1}",
                  "RegExpSubstitute=1", 'Substitute="^.+$":"×"', ""]
        # Ícono real de cada programa (pedido 2026-12-08): rutas de .png en el mismo orden (uso.iconos_de).
        ruta = (Path(cfg["sensores"]["carpeta"]) / "programas_iconos.txt").as_posix()
        L += ["[mIcoArch]", "Measure=WebParser", f"URL=file://{ruta}", "CodePage=65001",
              r"RegExp=(?s)^(\d*)" + r"\|([^|]*)" * PROGRAMAS_TARJETA, "UpdateRate=2", ""]
        for i in range(1, PROGRAMAS_TARJETA + 1):
            L += [f"[mIco{i}]", "Measure=WebParser", "URL=[mIcoArch]", f"StringIndex={i + 1}", ""]
    if "clima" in grupos:
        L += ["[mClima]", "Measure=WebParser", "URL=https://wttr.in/Toluca?format=%t+%C&lang=es",
              "RegExp=(?siU)^(.*)$", "StringIndex=1", "UpdateRate=1800", ""]
    return L


def _variables_lista(w, f):
    """Si hay tarjeta lista: incluye habitos_lista.inc y dice dónde aparece el cuadro para escribir un hábito."""
    if not any(isinstance(t, dict) and t.get("forma") == "lista" for t in w.get("tarjetas", [])):
        return []
    from .. import asistente, nucleo
    cfg = nucleo.cargar_config()
    asistente.lista_al_panel(cfg)  # deja listo habitos_lista.inc
    # La lista siempre es ancha: el cuadro va sobre su título. Se calcula su "y" repitiendo el acomodo.
    S, gap, y, col = round(150 * f), round(12 * f), round(26 * f), 0
    for t in _sin_huecos(w["tarjetas"]):
        if _ancha(t):
            if col:
                y, col = y + S + gap, 0
            if isinstance(t, dict) and t.get("forma") == "lista":
                break
            y += (round(150 * f) if t == "hora" or isinstance(t, dict) else S) + gap
        else:
            if col == 1:
                y += S + gap
            col = 1 - col
    m = round(16 * f)
    return [f"@IncludeHabitos={(asistente.carpeta(cfg) / 'habitos_lista.inc')}",
            f"NuevoX={m}", f"NuevoY={y + round(8 * f)}", f"NuevoW={2 * S + gap - 2 * m}", f"NuevoH={round(30 * f)}"]


def _tarjeta_barras(P, t, x, y, w, h, f, negro, borde, rad, color, blanco, texto):
    """Varios valores en una tarjeta: por fila, su nombre, su valor a la derecha y su barra."""
    m, gris = round(16 * f), "200,200,204,255"
    L = [f"[{P}Fondo]", "Meter=Shape", f"Shape=Rectangle {x},{y},{w},{h},{rad} | Fill Color {negro} {borde}", ""]
    L += texto(f"{P}Titulo", t["titulo"], x + m, y + round(14 * f), 11, blanco, negrita=True,
               extra=(f"W={w - 2 * m}", "ClipString=1"))
    filas = t["datos"]
    alto = (h - round(44 * f) - round(10 * f)) // len(filas)
    for j, dato in enumerate(filas):
        d = DATOS[dato]
        fy = y + round(42 * f) + j * alto
        L += texto(f"{P}Nombre{j}", CORTO.get(dato, dato), x + m, fy, 9, gris)
        L += [f"[{P}Valor{j}]", "Meter=String", f"MeasureName={d['medida']}", f"Text={d['texto']}", "FontFace=Segoe UI",
              "StringStyle=Bold", f"FontSize={round(12 * f)}", f"FontColor={blanco}", "AntiAlias=1", "StringAlign=Right",
              f"X={x + w - m}", f"Y={fy - round(3 * f)}", *d.get("extra", ()), ""]
        bx, bw, by = x + m, w - 2 * m, fy + round(20 * f)
        relleno = color if t.get("color") else d.get("color", color)
        L += [f"[{P}Barra{j}]", "Meter=Shape", "DynamicVariables=1",
              f"Shape=Rectangle {bx},{by},{bw},{round(7 * f)},{round(4 * f)} | Fill Color 60,60,64,255 | StrokeWidth 0",
              f"Shape2=Rectangle {bx},{by},(Clamp({d['proporcion']},0,1)*{bw}),{round(7 * f)},{round(4 * f)} "
              f"| Fill Color {relleno} | StrokeWidth 0", ""]
    return L


def _tarjeta_libre(n, t, x, y, w, h, f, negro, borde, rad, acento, blanco, gruesa, texto):
    """Dibuja una tarjeta diseñada por la IA. n hace únicos los nombres de sus medidores."""
    P = f"T{n}"
    color = _rgba(t["color"]) if t.get("color") else acento
    if t["forma"] == "barras":
        return _tarjeta_barras(P, t, x, y, w, h, f, negro, borde, rad, color, blanco, texto)
    d = DATOS[t["dato"]]
    m = round(16 * f)
    gris = "200,200,204,255"
    L = [f"[{P}Fondo]", "Meter=Shape", f"Shape=Rectangle {x},{y},{w},{h},{rad} | Fill Color {negro} {borde}", ""]
    L += texto(f"{P}Titulo", t["titulo"], x + m, y + round(14 * f), 11, blanco, negrita=True,
               extra=(f"W={w - 2 * m}", "ClipString=1"))  # un título largo no se sale de la tarjeta
    medidas = d["medida"] if isinstance(d["medida"], tuple) else (d["medida"],)

    def valor(tam, yv):
        nombres = [f"MeasureName={medidas[0]}"] + [f"MeasureName{i + 2}={v}" for i, v in enumerate(medidas[1:])]
        return [f"[{P}Valor]", "Meter=String", *nombres, f"Text={d['texto']}", f"FontFace={gruesa}",
                f"FontSize={round(tam * f)}", f"FontColor={blanco}", "AntiAlias=1", f"X={x + m}", f"Y={yv}",
                *d.get("extra", ()), ""]

    forma = t["forma"]
    if forma == "numero":
        L += valor(36 if w > h else 30, y + round(40 * f))
    elif forma == "barra":
        L += valor(30, y + round(36 * f))
        bx, bw, by = x + m, w - 2 * m, y + h - round(30 * f)
        relleno = d.get("color", color) if not t.get("color") else color
        L += [f"[{P}Barra]", "Meter=Shape", "DynamicVariables=1",
              f"Shape=Rectangle {bx},{by},{bw},{round(10 * f)},{round(5 * f)} | Fill Color 60,60,64,255 | StrokeWidth 0",
              f"Shape2=Rectangle {bx},{by},(Clamp({d['proporcion']},0,1)*{bw}),{round(10 * f)},{round(5 * f)} "
              f"| Fill Color {relleno} | StrokeWidth 0", ""]
    elif forma == "grafica":
        bw = round(22 * f) if w > h else round(12 * f)
        bh, by = h - round(80 * f), y + round(44 * f)
        paso = (w - 2 * m - bw) / 6
        tenue = ",".join(color.split(",")[:3]) + ",110"
        for j in range(7):
            bx = round(x + m + j * paso)
            L += [f"[{P}Dia{j}]", "Meter=Shape", "DynamicVariables=1",
                  f"Shape=Rectangle {bx},{by},{bw},{bh},{round(6 * f)} | Fill Color 40,40,44,255 | StrokeWidth 0",
                  f"Shape2=Rectangle {bx},({by}+{bh}-[mD{j}]/[mHabMax]*{bh}),{bw},([mD{j}]/[mHabMax]*{bh}),{round(6 * f)} "
                  f"| Fill Color {color if j == 6 else tenue} | StrokeWidth 0", ""]
            L += texto(f"{P}Letra{j}", "%1", bx + bw // 2, by + bh + round(6 * f), 8, blanco if j == 6 else gris,
                       alinear="Center", medida=f"mL{j}")
    elif forma == "lista":  # casillas: clic = palomear/despalomear hoy; "+ Agregar" abre un cuadro para escribir
        pyw = Path(sys.executable).with_name("pythonw.exe")
        script = Path(__file__).resolve().parent.parent / "habitos_panel.py"
        L += texto(f"{P}Agregar", "+ Agregar", x + w - m, y + round(14 * f), 10, color, alinear="Right",
                   extra=("SolidColor=0,0,0,1", "LeftMouseUpAction=[!SetVariable Escribiendo 1][!CommandMeasure mNuevoHab \"ExecuteBatch 1\"]"))
        L += [f"[{P}Vacio]", "Meter=String", "Group=ListaHab", "DynamicVariables=1", "Text=#HabVacio#",
              "FontFace=Segoe UI", f"FontSize={round(10 * f)}", f"FontColor={gris}", "AntiAlias=1",
              f"X={x + m}", f"Y={y + round(48 * f)}", ""]
        from .. import asistente
        r = round(10 * f)
        filas = asistente.FILAS_LISTA
        colw = (w - 2 * m) // 2  # 2 columnas: caben MAX_LISTA hábitos sin que la tarjeta crezca (2026-12-08)
        for i in range(1, asistente.MAX_LISTA + 1):
            col, fila = (i - 1) // filas, (i - 1) % filas
            fy = y + round(44 * f) + fila * round(30 * f)
            cx, cy = x + m + col * colw + r, fy + r + round(2 * f)
            accion = f'LeftMouseUpAction=["{pyw}" "{script}" marcar {i}]'
            L += [f"[{P}Casilla{i}]", "Meter=Shape", "Group=ListaHab", "DynamicVariables=1",
                  f"Shape=Ellipse {cx},{cy},{r} | Fill Color #HabCol{i}# | StrokeWidth 0", accion, ""]
            L += texto(f"{P}Marca{i}", f"#HabMarca{i}#", cx, cy, 9, blanco, "Segoe Fluent Icons", "CenterCenter",
                       extra=("Group=ListaHab", "DynamicVariables=1"))
            L += texto(f"{P}Nombre{i}", f"#Hab{i}#", cx + r + round(10 * f), fy + round(2 * f), 11, blanco,
                       extra=("Group=ListaHab", "DynamicVariables=1", "SolidColor=0,0,0,1",
                              f"W={colw - 2 * r - round(16 * f)}", "ClipString=1", accion))
    elif t["dato"] == "programas_abiertos":
        # Solo los íconos de la bandeja, sin nombres (pedido 2026-12-08). Nombre al pasar el mouse; clic izquierdo
        # abre el programa y clic derecho da un menú Abrir/Cerrar/Ubicación (uso.abrir_programa / uso.menu_programa).
        pyw = Path(sys.executable).with_name("pythonw.exe")
        script = Path(__file__).resolve().parent.parent / "programas_panel.py"
        ico, sep = round(22 * f), round(10 * f)  # 30 px se veían grandes (pedido 2026-12-08)
        por_fila = max(1, (w - 2 * m + sep) // (ico + sep))
        for i in range(1, PROGRAMAS_TARJETA + 1):
            c, r = (i - 1) % por_fila, (i - 1) // por_fila
            cx, fy = x + m + c * (ico + sep), y + round(42 * f) + r * (ico + sep)
            if fy + ico > y + h - round(8 * f):
                break  # no cabe otra fila en la tarjeta
            L += [f"[{P}Ico{i}]", "Meter=Image", f"MeasureName=mIco{i}", f"X={cx}", f"Y={fy}", f"W={ico}", f"H={ico}",
                  "PreserveAspectRatio=1", "DynamicVariables=1", "SolidColor=0,0,0,1", f"ToolTipText=[mProg{i}]",
                  f'LeftMouseUpAction=["{pyw}" "{script}" abrir {i} [mProgVer]]',
                  # Escribiendo=1: el menú le quita el foco al panel y este se escondía (2026-12-08); el script
                  # lo regresa a 0 al cerrar el menú (uso.menu_programa).
                  f'RightMouseUpAction=[!SetVariable Escribiendo 1]["{pyw}" "{script}" menu {i} [mProgVer]]',
                  f"MouseOverAction=[!SetOption {P}Ico{i} SolidColor 255,255,255,40][!UpdateMeter {P}Ico{i}][!Redraw]",
                  f"MouseLeaveAction=[!SetOption {P}Ico{i} SolidColor 0,0,0,1][!UpdateMeter {P}Ico{i}][!Redraw]", ""]
    else:  # texto
        nombres = [f"MeasureName={medidas[0]}"] + [f"MeasureName{i + 2}={v}" for i, v in enumerate(medidas[1:])]
        L += [f"[{P}Texto]", "Meter=String", *nombres, f"Text={d['texto']}", *d.get("extra", ()), "FontFace=Segoe UI",
              f"FontSize={round(10 * f)}", f"FontColor={gris}", "AntiAlias=1", f"X={x + m}", f"Y={y + round(40 * f)}",
              f"W={w - 2 * m}", f"H={h - round(52 * f)}", "ClipString=1", ""]
    return L


def panel_ini(w, alto_pantalla=1080):
    doce = w.get("hora") == "12h"
    f = alto_pantalla / 1080
    S, gap, rad = round(150 * f), round(12 * f), round(26 * f)
    W = 2 * S + gap
    negro, blanco = _rgba(w.get("color_oscuro", "#0B0B0C")), _rgba(w.get("color_claro", "#0B0B0C"))
    acento = _rgba(w.get("color", "#8B5CF6"))
    tx_os = tx_cl = "255,255,255,255"  # letras y números blancos (pedido 2026-12-07)
    borde = "| StrokeWidth 1 | Stroke Color 48,48,56,255"  # tarjetas negras sobre fondo negro: un borde fino
    if w.get("vidrio"):  # "widgets en glass" (2026-12-08): tarjetas translúcidas teñidas del acento + borde claro
        def _translucido(k):
            c = w.get(k) or _mezcla(str(w.get("color", "#8B5CF6"))[:7], "#000000", 0.82)
            return _rgba(c if len(c) == 9 else c[:7] + "8C")  # sin alfa: ~55 % opaco
        negro, blanco = _translucido("color_oscuro"), _translucido("color_claro")
        borde = "| StrokeWidth 1 | Stroke Color 255,255,255,46"
    claro = ",".join(str(min(255, int(c) + 60)) for c in acento.split(",")[:3]) + ",255"  # acento al pasar el mouse
    fuente, gruesa = "Segoe UI", "Segoe UI Black"
    L = ["[Rainmeter]", "Update=1000", "AccurateText=1", "",
         "[Metadata]", f"Name=MiSistema {w['id']}", "Information=Panel tipo teléfono generado por MiSistema", "",
         "[Variables]", "Acento=" + acento, "ColTemp=" + acento, "ColTempCPU=" + acento, "Escribiendo=0",
         *_variables_lista(w, f), "",
         "[mHora]", "Measure=Time", "Format=" + ("%#I:%M" if doce else "%H:%M"), "",
         "[mAmPm]", "Measure=Time", "Format=%p", "FormatLocale=es-MX", "",
         "[mDia]", "Measure=Time", "Format=%A", "FormatLocale=es-MX", "",
         "[mFecha]", "Measure=Time", "Format=%d %b", "FormatLocale=es-MX", "",
         "[mH]", "Measure=Time", "Format=%H", "", "[mM]", "Measure=Time", "Format=%M", "",
         "[mAvance]", "Measure=Calc", "Formula=(mH*60+mM)/1440", "MinValue=0", "MaxValue=1", "",
         "[mCPU]", "Measure=CPU", "", "[mRAM]", "Measure=PhysicalMemory", "UpdateDivider=5", "",
         "[mDisco]", "Measure=FreeDiskSpace", "Drive=C:", "InvertMeasure=1", "UpdateDivider=60", ""]
    L[1:1] = ["OnUnfocusAction=[!UpdateMeasure mOcultar]"]  # clic en otro lado: se esconde (ver mOcultar)
    L += ["[mOcultar]", "Measure=Calc", "Formula=#Escribiendo#", "DynamicVariables=1", "UpdateDivider=-1",
          "IfCondition=mOcultar = 0", "IfTrueAction=[!HideMeterGroup Tarjetas][!Redraw]", "IfConditionMode=1", ""]
    L += _medidas_tarjetas(w["tarjetas"], acento)
    if "ajustes" in w["tarjetas"]:  # ícono de red: la vigía escribe el glifo en red.txt cada 10 s
        from .. import nucleo
        red = (Path(nucleo.cargar_config()["sensores"]["carpeta"]) / "red.txt").as_posix()
        L += ["[mRed]", "Measure=WebParser", f"URL=file://{red}", "CodePage=65001", "RegExp=(?s)^(.+)$",
              "StringIndex=1", "UpdateRate=5", ""]
    ini = len(L)

    def texto(n, t, x, y, tam, color, fuente_=fuente, alinear="Left", negrita=False, medida=None, extra=()):
        return ([f"[{n}]", "Meter=String"] + ([f"MeasureName={medida}"] if medida else []) +
                [f"Text={t}", f"FontFace={fuente_}", f"FontSize={round(tam * f)}", f"FontColor={color}",
                 "AntiAlias=1", f"StringAlign={alinear}", f"X={x}", f"Y={y}"] +
                (["StringStyle=Bold"] if negrita else []) + list(extra) + [""])

    # Arriba, una rayita (como la de un teléfono): clic = desplegar/esconder; clic fuera = esconder.
    H0 = round(26 * f)
    y, col = H0, 0  # las anchas ocupan su fila; las cuadradas van de dos en dos, en el orden pedido
    for t in _sin_huecos(w["tarjetas"]):
        if _ancha(t):
            if col:
                y, col = y + S + gap, 0
        else:
            x = 0 if col == 0 else S + gap
        if t == "hora":  # ancha y negra: día, hora grande, fecha y una barra con lo que va del día
            h = round(150 * f)
            L += [f"[FondoHora]", "Meter=Shape", f"Shape=Rectangle 0,{y},{W},{h},{rad} | Fill Color {negro} {borde}", ""]
            L += texto("Dia", "Hoy · %1", round(20 * f), y + round(18 * f), 10, "200,200,204,255", medida="mDia")
            L += texto("Hora", "%1", round(16 * f), y + round(34 * f), 46, tx_os, gruesa, medida="mHora")
            if doce:  # "a. m." / "p. m." chico, pegado a la derecha de la hora
                L += texto("AmPm", "%1", f"{round(8 * f)}R", y + round(80 * f), 13, "200,200,204,255",
                           medida="mAmPm")  # X "nR" = n píxeles a la derecha del medidor anterior (la hora)
            L += texto("Fecha", "%1", W - round(20 * f), y + round(18 * f), 10, "200,200,204,255", alinear="Right", medida="mFecha")
            yb, wb = y + h - round(22 * f), W - round(40 * f)
            L += ["[BarraDia]", "Meter=Shape", "DynamicVariables=1",
                  f"Shape=Rectangle {round(20 * f)},{yb},{wb},{round(6 * f)},{round(3 * f)} | Fill Color 60,60,64,255 | StrokeWidth 0",
                  f"Shape2=Rectangle {round(20 * f)},{yb},([mAvance]*{wb}),{round(6 * f)},{round(3 * f)} | Fill Color {acento} | StrokeWidth 0",
                  "LeftMouseUpAction=[\"ms-actioncenter:\"]", ""]
            y += h + gap
        elif isinstance(t, dict):  # tarjeta que diseñó la IA: el código solo la dibuja
            h = round((60 + 30 * 6) * f) if t.get("forma") == "lista" else (round(150 * f) if _ancha(t) else S)
            L += _tarjeta_libre(len(L), t, 0 if _ancha(t) else x, y, W if _ancha(t) else S, h, f, negro, borde,
                                rad, acento, tx_os, gruesa, texto)
            if _ancha(t):
                y += h + gap
        elif t == "ajustes":  # blanca con 4 botones redondos del color de acento (como los días de la racha)
            L += [f"[FondoAjustes]", "Meter=Shape", f"Shape=Rectangle {x},{y},{S},{S},{rad} | Fill Color {blanco} {borde}", ""]
            L += texto("TituloAjustes", "Ajustes", x + round(16 * f), y + round(14 * f), 11, tx_cl, negrita=True)
            r = round(20 * f)
            for j, b in enumerate(AJUSTES_PANEL):
                cx = x + round(16 * f) + r + (j % 2) * (2 * r + round(18 * f))
                cy = y + round(44 * f) + r + (j // 2) * (2 * r + round(6 * f))
                glifo, accion = BOTONES[b]
                # El de red cambia: cable / Wi-Fi / sin internet (lo escribe la vigía en red.txt, pedido 2026-12-08)
                red = b == "ajustes_rapidos"
                L += [f"[Circulo{j}]", "Meter=Shape", f"Shape=Ellipse {cx},{cy},{r} | Fill Color {acento} | StrokeWidth 0", ""]
                L += texto(f"Aj{j}", "%1" if red else glifo, cx, cy, 12, tx_os, "Segoe Fluent Icons", "CenterCenter",
                           medida="mRed" if red else None,
                           extra=("SolidColor=0,0,0,1", f"LeftMouseUpAction={accion}",
                                  f"MouseOverAction=[!SetOption Circulo{j} Shape \"Ellipse {cx},{cy},{r} | Fill Color {claro} | StrokeWidth 0\"][!UpdateMeter Circulo{j}][!Redraw]",
                                  f"MouseLeaveAction=[!SetOption Circulo{j} Shape \"Ellipse {cx},{cy},{r} | Fill Color {acento} | StrokeWidth 0\"][!UpdateMeter Circulo{j}][!Redraw]"))
        elif t == "sistema":  # negra, % de CPU grande y tres barras (CPU, RAM, disco C:) como la tarjeta del 57 %
            L += [f"[FondoSistema]", "Meter=Shape", f"Shape=Rectangle {x},{y},{S},{S},{rad} | Fill Color {negro} {borde}", ""]
            L += texto("CPUTexto", "%1%", x + round(16 * f), y + round(10 * f), 24, tx_os, gruesa, medida="mCPU",
                       extra=("Percentual=1", "NumOfDecimals=0"))
            bw, bh, by = round(34 * f), round(54 * f), y + round(60 * f)
            for j, (m, nombre) in enumerate((("mCPU", "CPU"), ("mRAM", "RAM"), ("mDisco", "C:"))):
                bx = x + round(16 * f) + j * (bw + round(8 * f))
                L += [f"[Barra{j}]", "Meter=Shape", "DynamicVariables=1",
                      f"Shape=Rectangle {bx},{by},{bw},{bh},{round(12 * f)} | Fill Color 60,60,64,255 | StrokeWidth 0",
                      f"Shape2=Rectangle {bx},({by}+{bh}-[{m}:%]/100*{bh}),{bw},([{m}:%]/100*{bh}),{round(12 * f)} | Fill Color {acento} | StrokeWidth 0", ""]
                L += texto(f"Nombre{j}", nombre, bx + bw // 2, by + bh + round(6 * f), 8, "200,200,204,255", alinear="Center")
        if not _ancha(t):  # cuadrada dibujada: la siguiente va a su lado o empieza otra fila
            if col == 1:
                y += S + gap
            col = 1 - col
    tarjetas = "\n".join(L[ini:])
    # Todas las tarjetas en un grupo, escondidas al empezar (solo se ve la rayita).
    # Image también: los íconos de programas se quedaban flotando con el panel cerrado (2026-12-08).
    tarjetas = tarjetas.replace("Meter=Shape", "Meter=Shape\nGroup=Tarjetas\nHidden=1").replace(
        "Meter=String", "Meter=String\nGroup=Tarjetas\nHidden=1").replace(
        "Meter=Image", "Meter=Image\nGroup=Tarjetas\nHidden=1")
    pw = round(44 * f)
    forma = f"Rectangle {W - round(16 * f) - pw},{round(9 * f)},{pw},{round(5 * f)},{round(3 * f)}"
    rayita = ["[ZonaRayita]", "Meter=Image", f"X={W - round(120 * f)}", "Y=0", f"W={round(120 * f)}", f"H={H0}",
              "SolidColor=0,0,0,1", "LeftMouseUpAction=[!ToggleMeterGroup Tarjetas][!Redraw]",
              f'MouseOverAction=[!SetOption Rayita Shape "{forma} | Fill Color 255,255,255,255 | StrokeWidth 0"][!UpdateMeter Rayita][!Redraw]',
              f'MouseLeaveAction=[!SetOption Rayita Shape "{forma} | Fill Color {acento} | StrokeWidth 0"][!UpdateMeter Rayita][!Redraw]', "",
              "[Rayita]", "Meter=Shape", f"Shape={forma} | Fill Color {acento} | StrokeWidth 0", ""]
    return "\n".join(L[:ini] + rayita) + "\n" + tarjetas


def tamano_panel(w, alto_pantalla=1080):
    f = alto_pantalla / 1080
    S, gap = round(150 * f), round(12 * f)
    return 2 * S + gap


def _es(t, nombre):
    """¿La tarjeta t es la que el modelo nombró (nombre de una fija, su título o su dato)?"""
    n = str(nombre).strip().lower()
    if isinstance(t, str):
        return t == n
    return n in (str(t.get("titulo", "")).lower(), str(t.get("dato", "")).lower())


def editar_panel(d, cambios):
    """Diseño nuevo = el actual con SOLO estos cambios de tarjetas. El 9B, al reescribir el diseño entero para
    cambiar una tarjeta, borraba o cambiaba otras (2026-12-07); aquí solo dice qué cambia."""
    d = copy.deepcopy(d)
    paneles = [w for w in d.get("widgets", []) if w.get("tipo") == "panel"]
    if not paneles:
        raise ValueError("No hay panel en el diseño: pide primero un panel.")
    pid = cambios.get("panel")
    w = next((x for x in paneles if x["id"] == pid), paneles[0])
    lista = w["tarjetas"]
    for r in cambios.get("reemplazar", []):
        r["poner"] = normalizar_tarjeta(r.get("poner"))
    cambios["agregar"] = [normalizar_tarjeta(t) for t in cambios.get("agregar", [])]
    for r in cambios.get("reemplazar", []):
        if not r.get("quitar"):
            cambios["agregar"].append(r.get("poner"))
            continue
        if not isinstance(r.get("poner"), dict) or not (r["poner"].get("dato") or r["poner"].get("datos")):
            r["poner"] = None  # "poner": {"titulo": "(ya incluido arriba)"} = quitarla
        i = next((k for k, t in enumerate(lista) if _es(t, r.get("quitar"))), None)
        if i is None:
            continue  # ya no está (p. ej. se juntó con otra): nada que reemplazar
        if r["poner"] is None:
            lista.pop(i)
        else:
            lista[i] = r["poner"]
    for nombre in cambios.get("quitar", []):
        i = next((k for k, t in enumerate(lista) if _es(t, nombre)), None)
        if i is None:
            continue
        lista.pop(i)
    lista += list(cambios.get("agregar", []))
    w["tarjetas"] = juntar(lista)
    if "color" in cambios:
        w["color"] = cambios["color"]
    if "capa" in cambios:
        w["capa"] = cambios["capa"]
    if "hora" in cambios:  # formato del reloj del panel: "12h" o "24h" (pedido 2026-12-07)
        w["hora"] = cambios["hora"]
    if "vidrio" in cambios:  # tarjetas translúcidas tipo glass (2026-12-08)
        w["vidrio"] = cambios["vidrio"]
    return d


def juntar(lista):
    """Limpia las tarjetas y deja una sola de cada cosa: una tarjeta barras reemplaza a las sueltas de sus datos
    ("junta X y Y en un widget") y una tarjeta repetida (mismos datos) queda una vez."""
    lista = [normalizar_tarjeta(t) for t in lista]
    juntos = {x for t in lista if isinstance(t, dict) and t.get("forma") == "barras" for x in t.get("datos") or []}
    vistas, out = set(), []
    for t in lista:
        if isinstance(t, dict) and isinstance(t.get("dato"), str) and t["dato"] in juntos:
            continue
        clave = t if isinstance(t, str) else (t.get("dato") or "+".join(map(str, t.get("datos") or [])))
        if clave in vistas:
            continue
        vistas.add(clave)
        out.append(t)
    return out


def normalizar_tarjeta(t):
    """Arreglos que no necesitan a la IA: una tarjeta barras no lleva "dato" (el 9B le ponía "dato": "barras")."""
    if isinstance(t, dict) and isinstance(t.get("dato"), list):  # "dato": [a, b] = varios datos en una tarjeta
        t = {**{k: v for k, v in t.items() if k != "dato"}, "datos": t["dato"]}
        if len(t["datos"]) > 1:
            t["forma"] = "barras"
        else:
            t = {**{k: v for k, v in t.items() if k != "datos"}, "dato": t["datos"][0]}
    if isinstance(t, dict) and t.get("forma") == "barras" and t.get("datos"):
        t = {k: v for k, v in t.items() if k != "dato"}
    return t


# Dónde queda el panel respecto a las ventanas (pedido 2026-12-07: "el botón abajo de las ventanas", porque encima
# tapaba los botones de las ventanas maximizadas). ZPos de Rainmeter.
CAPAS = {"encima": "1",   # siempre sobre las ventanas
         "normal": "0",   # debajo de las ventanas; al tocarlo sube y se ve completo
         "debajo": "-1"}  # siempre debajo de las ventanas (solo se usa con el escritorio a la vista)


def revisar_panel(w):
    if w.get("capa", "encima") not in CAPAS:
        return f"panel {w.get('id')}: capa debe ser una de {list(CAPAS)}."
    if w.get("hora", "24h") not in ("12h", "24h"):
        return f"panel {w.get('id')}: hora debe ser 12h o 24h."
    t = w.get("tarjetas")
    if not (isinstance(t, list) and 1 <= len(t) <= 8):
        return f"panel {w.get('id')}: tarjetas debe ser una lista de 1 a 8 tarjetas."
    fijas = [x for x in t if isinstance(x, str)]
    if len(set(fijas)) != len(fijas) or set(fijas) - set(TARJETAS):
        return f"panel {w.get('id')}: las tarjetas ya hechas son {list(TARJETAS)} (sin repetir); las demás son objetos."
    for x in t:
        if not isinstance(x, str):
            error = revisar_tarjeta(x)
            if error:
                return f"panel {w.get('id')}: {error}"
    for k in ("color", "color_oscuro", "color_claro"):
        if k in w and not HEX.fullmatch(str(w[k])):
            return f"panel {w.get('id')}: {k} debe ser #RRGGBB."
    if w.get("vidrio", False) not in (True, False):
        return f"panel {w.get('id')}: vidrio debe ser true o false."
    return None
