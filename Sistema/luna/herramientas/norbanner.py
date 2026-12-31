"""Norbanner (github.com/NobodyNot543/Norbanner): barra, marco y escritorio que reemplazan a la barra de Windows.

Desde el 2026-12-15 Norbanner reemplaza a Rainmeter y Windhawk. Su configuración es un JSON (%APPDATA%\\Norbanner\\
shell.json); Luna lo edita y reinicia Norbanner para que lo lea (probado a mano el 2026-12-15).

Dos herramientas:
  norbanner   -> ajustes GENERALES, iguales en todos los escritorios: lado de la barra, centrada, qué se ve en la
                 barra, marco de la pantalla, iconos del escritorio, quitar los widgets, ciudad del clima.
  escritorio  -> pone uno de los escritorios guardados (temas de Norbanner: Música, Juego, OBS, Limpio...).

NUNCA el widget "claude": hace que Norbanner lea ~/.claude (los registros de Claude Code). Se rechaza al aplicar
y el centinela lo quita si aparece (p. ej. con el tema "Cyber" que trae Norbanner).
"""
import copy
import json
import os
import re
import subprocess
import time
from pathlib import Path
from .. import rutas

RUTA = Path(os.environ.get("APPDATA", "")) / "Norbanner" / "shell.json"
EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Norbanner" / "norbanner.exe"
PANEL = EXE.with_name("norbanner-settings.exe")  # su panel de Ajustes; parchado = "Luna System" (2026-12-15)

# Nombre en español (lo que usa la IA) -> id de la entrada de la barra en shell.json
BARRA = {"logo": "logo", "apps": "workspaces", "ventana": "activeWindow", "musica": "music", "bandeja": "tray",
         "clima": "weather", "reloj": "clock", "estado": "statusIcons", "usuario": "power"}
LADOS = {"izquierda": "left", "derecha": "right", "arriba": "top", "abajo": "bottom"}
PROHIBIDO = "claude"
CIUDAD = re.compile(r"[^\r\n\"\\{}\[\]<>]{0,80}")  # "" = Norbanner la ubica solo por la IP
GENERALES = {"lado", "centrada", "mostrar", "marco", "iconos", "widgets", "ciudad", "fondo", "menu", "usuario_abre", "tema", "ajustes",
              "ocultar"}
# "ajustes" (2026-12-15, usuario: "haz que todo sea modificable"): cualquier otro ajuste de shell.json por su ruta
# ("bar.clock.showSeconds": true), con el mismo tipo de valor que ya tiene. Fuera: lo que pone rutas de archivos, la
# versión, la actualización automática (pisaría el parche) y lo que ya tiene su propio ajuste seguro.
NO_TOCAR = ("version", "paths.", "bar.logo", "general.autoUpdate", "desktop.layoutKey", "desktop.widgets",
            "desktop.layouts", "desktop.themes", "bar.entries",
            "dashboard.mascot")  # 0.1.90: imagen local o URL https (Norbanner la descargaría): solo si el usuario la da
# Textos que solo aceptan ciertas palabras (fuente v0.1.88, norbanner-config/src/lib.rs). Un valor desconocido en un
# enum hace que Norbanner NO lea todo shell.json (arranca con lo de fábrica), así que se validan aquí.
_LADOS4 = ["left", "right", "top", "bottom"]
OPCIONES = {"theme.source": ["wallpaper", "accent", "custom"], "theme.mode": ["dark", "light", "system"],
            "theme.variant": ["tonalSpot", "vibrant", "expressive", "neutral", "monochrome", "fidelity", "content",
                              "rainbow", "fruitSalad", "llamativos"],
            "bar.side": _LADOS4, "launcher.side": _LADOS4, "dashboard.side": _LADOS4,
            "launcher.galleryStyle": ["cinematic", "minimal", "neon"],
            "general.language": ["system", "en", "es", "fr", "pt", "zh", "hi", "ar", "bn"],
            "launcher.hotkey": ["super", "alt+space", "ctrl+space", "none"],
            "dashboard.mediaStyle": ["front", "classic"],
            "dashboard.performanceStyle": ["rings", "tiles", "caelestia"],  # desde 0.1.90
            "bar.userButton.picture": ["photo", "logo", "image", "power"],
            "bar.userButton.shape": ["round", "soft", "square", "none"],
            "bar.userButton.click": ["menu", "session"],
            "desktop.hoverEffect": ["lift", "glow", "tile", "none"],
            "desktop.arrange": ["free", "categories"], "appearance.performance": ["max", "balanced", "visual"]}
COLOR = re.compile(r"#?[0-9A-Fa-f]{6}")
RUTA_AJUSTE = re.compile(r"[A-Za-z][A-Za-z0-9]*(\.[A-Za-z][A-Za-z0-9]*){1,3}")
TEMAS = {"oscuro": "dark", "claro": "light", "sistema": "system"}  # theme.mode; con oscuro sale una línea en el borde
ABRE = ("menu", "sesion")  # qué abre el botón de usuario: el menú de apps (launcher) o la burbuja de apagar/salir
MARCO_MINIMO = 2.0
MARCO = {"thickness": 10.0, "rounding": 25.0}  # valores de fábrica de Norbanner


# Parche (2026-12-15): Norbanner oscuro dibuja una línea y una sombra en el borde del marco aunque sea transparente.
# El usuario pidió quitarla a la fuerza: se compiló v0.1.88 con screen.rs cambiado (sin línea ni sombra cuando
# transparency.base = 0). El original está en E:\Respaldos\Norbanner-original-0.1.88.
PARCHE = rutas.FUENTES / "Norbanner" / "Norbanner-0.1.88" / "target" / "release" / "norbanner.exe"
PARCHE_VERSION = "0.1.88"


def _sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _version(p):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Item -LiteralPath '{p}').VersionInfo.FileVersion"],
                       capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


def _ruta_parche():
    from . import diseno
    return diseno.CARPETA / "norbanner_parche.json"


def parche_actual():
    """{'exe': ruta del norbanner.exe parchado, 'version': '0.1.88'}; lo cambia actualizar_norbanner."""
    try:
        return json.loads(_ruta_parche().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"exe": str(PARCHE), "version": PARCHE_VERSION}


def guardar_parche(exe, version, panel=None, vidrio=False):
    """panel = norbanner-settings.exe parchado (Luna System); vidrio = el marco transparente no pinta vidrio."""
    _ruta_parche().parent.mkdir(parents=True, exist_ok=True)
    datos = {"exe": str(exe), "version": version, "panel": str(panel) if panel else None, "vidrio": vidrio}
    _ruta_parche().write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def vidrio_parchado():
    return bool(parche_actual().get("vidrio"))


def recargar(d):
    """Escribe shell.json y avisa a Norbanner (mensaje Norbanner.ConfigChanged, lo mismo que hace su panel de
    Ajustes): lo relee SIN reiniciarse. Para cambios frecuentes, como el perfil de rendimiento automático."""
    import ctypes
    RUTA.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    u = ctypes.windll.user32
    ventana = u.FindWindowW("NorbannerShellControl", None)
    if ventana:
        u.PostMessageW(ventana, u.RegisterWindowMessageW("Norbanner.ConfigChanged"), 0, 0)
    return bool(ventana)


def corriendo():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq norbanner.exe", "/NH"], capture_output=True)
    return r.returncode == 0 and b"norbanner.exe" in r.stdout.lower()


def es_original():
    """¿Lo instalado NO es el Moon que puso Luna? Se compara el archivo mismo, sin importar versión ni diseño."""
    p = parche_actual()
    return any(bueno and Path(bueno).is_file() and puesto.is_file() and _sha(bueno) != _sha(puesto)
               for bueno, puesto in ((p["exe"], EXE), (p.get("panel"), PANEL)))


def busca_original(d):
    """¿Moon tiene encendido el actualizador del autor? De fábrica venía encendido (sin el ajuste también cuenta)."""
    g = d.get("general") or {}
    return bool(g.get("checkUpdates", True) or g.get("autoUpdate", False))


def apagar_original():
    """Los Moon de antes del 2026-12-22 traen el actualizador del autor: apagado no ofrece ni baja Norbanner."""
    try:
        d = leer()
    except (OSError, ValueError):  # ajustes ilegibles: no impiden regresar Moon
        return False
    if not busca_original(d):
        return False
    d.setdefault("general", {}).update(checkUpdates=False, autoUpdate=False)
    recargar(d)
    return True


def sin_parche(d):
    """Texto si el Norbanner del autor reemplazó a Moon, o si Moon todavía puede bajarlo.
    2026-12-22, usuario: "al actualizar norbanner se descargó tal cual y quitó moon". Antes solo se notaba con la barra sin
    fondo, y si el original traía otra versión Luna se negaba a regresar Moon."""
    if es_original():
        return (f"El Norbanner original ({_version(EXE)}) reemplazó a Moon. Regreso Moon {parche_actual()['version']}; lo nuevo del "
                "autor primero lo escribe Ollama en Moon: pide «actualiza Moon».")
    if busca_original(d):
        return "Moon tiene encendido el actualizador del autor, que instalaría Norbanner encima."
    return None


def poner_parche():
    """Regresa Moon (de la versión que sea) y apaga el actualizador del autor."""
    import shutil
    from . import norbanner_update
    apagado = RUTA.is_file() and apagar_original()
    if not es_original():
        return "Moon: apagué el actualizador del autor." if apagado else "Moon ya estaba bien."
    p, quitado = parche_actual(), _version(EXE)
    cerrar()
    if Path(p["exe"]).is_file():
        shutil.copy2(p["exe"], EXE)
    if p.get("panel") and Path(p["panel"]).is_file():
        subprocess.run(["taskkill", "/IM", PANEL.name, "/F"], capture_output=True)
        shutil.copy2(p["panel"], PANEL)
    norbanner_update.registrar_moon(p["version"])  # el instalador del autor dejó su nombre y su acceso en Windows
    norbanner_update.marca_windows()
    abrir()
    return f"Moon: volví a poner Moon {p['version']} (lo había reemplazado el Norbanner original {quitado})."


# ---- novedades de una versión nueva (2026-12-15, usuario: "ve qué tiene de nuevo o qué agrega") ----
# Todo con código: las notas de Norbanner ya traen su parte en español (no se traduce ni se resume con IA, que
# inventa), y el impacto en ESTA PC (parche de la línea, ajustes nuevos) se calcula del código fuente.
REPO = "NobodyNot543/Norbanner"
ANCLAS_PARCHE = ("let surface = palette.surface.with_alpha(surface_alpha);", "shadow_alpha: 0.55 * (1.0 - fs),",
                 "outline: if is_dark(palette) {")


def _api(ruta):
    import urllib.request
    req = urllib.request.Request(f"https://api.github.com{ruta}", headers={"User-Agent": "Luna"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _crudo(tag, archivo):
    import urllib.request
    req = urllib.request.Request(f"https://raw.githubusercontent.com/{REPO}/{tag}/{archivo}",
                                 headers={"User-Agent": "Luna"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def _v(texto):
    return tuple(int(x) for x in re.findall(r"\d+", str(texto))[:4]) or (0,)


def notas_en_espanol(cuerpo):
    """Los puntos de la sección '### Español' de las notas de una versión, sin el markdown."""
    m = re.search(r"^###\s*Espa[ñn]ol\s*$(.*?)(?=^###\s|\Z)", cuerpo or "", re.M | re.S)
    lineas = (m.group(1) if m else "").splitlines()
    return [re.sub(r"\*\*(.+?)\*\*", r"\1", l.strip()[2:]).strip() for l in lineas if l.strip().startswith("- ")]


def _camel(nombre):
    a, *resto = nombre.split("_")
    return a + "".join(p.title() for p in resto)


def ajustes_nuevos(parche_lib):
    """Ajustes que agrega la versión nueva, leídos del diff de norbanner-config/src/lib.rs: ['dashboard.mascot', ...]."""
    seccion, nuevos = None, []
    for linea in (parche_lib or "").splitlines():
        s = re.match(r"^[ +-]\s*(\w+)\s*\{\s*$", linea)
        if s and s.group(1)[0].isupper():
            seccion = s.group(1)[0].lower() + s.group(1)[1:]
        f = re.match(r"^\+\s+(\w+):\s*[^=]+=", linea)
        if f and seccion and not f.group(1).startswith("pub"):
            nuevos.append(f"{seccion}.{_camel(f.group(1))}")
    return nuevos


def novedades():
    """Texto para el usuario: qué traen las versiones de Norbanner más nuevas que la instalada y qué significa aquí."""
    instalada = _version(EXE) if EXE.is_file() else ""
    if not instalada:
        return "No encontré Norbanner instalado."
    versiones = sorted((r for r in _api(f"/repos/{REPO}/releases?per_page=20")
                        if not r.get("prerelease") and _v(r["tag_name"]) > _v(instalada)),
                       key=lambda r: _v(r["tag_name"]))
    if not versiones:
        return f"Tienes Norbanner {instalada}, que es la versión más nueva: no hay novedades."
    ultima = versiones[-1]["tag_name"]
    salida = [f"Tienes Norbanner {instalada}. Hay {len(versiones)} versión(es) nueva(s); la más nueva es {ultima}.", ""]
    for r in versiones:
        puntos = notas_en_espanol(r.get("body"))
        salida.append(f"Novedades de {r['tag_name']}:")
        salida += [f"  - {p}" for p in puntos] or ["  (sus notas no traen sección en español)"]
        salida.append("")
    salida.append("Qué significa para tu escritorio (revisado en el código fuente):")
    try:
        comp = _api(f"/repos/{REPO}/compare/v{instalada}...{ultima}")
        archivos = {f["filename"]: f for f in comp.get("files", [])}
        pantalla = _crudo(ultima, "apps/shell/src/screen.rs")
        if all(pantalla.count(a) == 1 for a in ANCLAS_PARCHE):
            salida.append("  - El parche que quita la línea del borde se puede volver a poner igual en la versión nueva.")
        else:
            salida.append("  - La versión nueva cambió justo donde va el parche de la línea del borde: Claude tiene que "
                          "revisarlo antes de actualizar.")
        nuevos = ajustes_nuevos(archivos.get("crates/norbanner-config/src/lib.rs", {}).get("patch"))
        if nuevos:
            salida.append(f"  - Ajustes nuevos: {', '.join(nuevos)}.")
    except Exception as e:  # noqa: BLE001 - las notas ya sirven aunque falle la revisión del código
        salida.append(f"  - No pude revisar el código fuente ({e}).")
    salida.append("  - No instales el Norbanner del autor: reemplaza a Moon. Pídele a Luna «actualiza Moon»: Ollama lee el código "
                  "nuevo, lo escribe en Moon y eso es lo que se instala.")
    return "\n".join(salida)


def instalado():
    return EXE.is_file()


def leer():
    return json.loads(RUTA.read_text(encoding="utf-8"))


# ---- área de trabajo (2026-12-15: "la pantalla completa no me da pantalla completa") ----
# Norbanner guarda en workarea-original el área de trabajo de "antes" para regresarla. Ese archivo quedó guardado
# cuando la barra fija apartaba 50 px a la izquierda, así que cada reinicio regresaba ese hueco. Con la barra
# escondida y sin marco, Norbanner solo aparta ~1 px por orilla.
ORIGINAL_AREA = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "workarea-original"
TOLERANCIA_PX = 4


def _pantalla():
    """(rectángulo del monitor principal, área de trabajo actual) en píxeles físicos."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    r = wintypes.RECT()
    u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
    return (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)), (r.left, r.top, r.right, r.bottom)


def _poner_area(area):
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT(*area)
    ctypes.windll.user32.SystemParametersInfoW(0x2F, 0, ctypes.byref(r), 0x2)  # SPI_SETWORKAREA, avisando


def hueco_pantalla(d, pantalla=None):
    """Texto si las ventanas maximizadas no llenan la pantalla aunque la barra esté escondida, o None."""
    if d.get("bar", {}).get("persistent", True) or not d.get("general", {}).get("reserveSpace", True):
        return None  # barra fija: su espacio sí se aparta a propósito
    monitor, area = pantalla or _pantalla()
    margen = [area[0] - monitor[0], area[1] - monitor[1], monitor[2] - area[2], monitor[3] - area[3]]
    borde = float(d.get("border", {}).get("thickness", 0) or 0)
    if max(margen) <= borde * 2 + TOLERANCIA_PX:  # *2: escala de pantalla hasta 200 %
        return None
    return (f"Las ventanas maximizadas no llenan la pantalla: Windows aparta {margen[0]}/{margen[1]}/{margen[2]}/"
            f"{margen[3]} px (izq/arriba/der/abajo) aunque la barra está escondida. Para arreglarlo puede que "
            "reinicie el Explorador (se cierran las ventanas de carpetas abiertas).")


STUCK = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3"


def barra_windows_aparta():
    """True si la barra de Windows (escondida por Norbanner) NO está en ocultar automáticamente: Windows le sigue
    apartando su espacio. 2026-12-15: el registro decía 'ocultar' pero el Explorador en marcha lo ignoraba, y
    Norbanner pedía ocultar (ABM_SETSTATE) sin efecto."""
    from .reparar import _barra_oculta
    return not _barra_oculta()


def _autohide_en_registro():
    """Pone 'ocultar automáticamente' y la barra de Windows ABAJO en StuckRects3 (lo lee el Explorador al arrancar).
    2026-12-15: el diseño viejo de MiSistema la había dejado a la IZQUIERDA (byte 12 = 0), que Windows 11 no
    soporta: el Explorador quitaba 'ocultar' al arrancar (byte 8 volvía a 2) y apartaba 48 px. Norbanner la tiene
    invisible, así que su lado no se ve."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STUCK.split("\\", 1)[1], 0,
                        winreg.KEY_READ | winreg.KEY_WRITE) as k:
        datos, tipo = winreg.QueryValueEx(k, "Settings")
        nuevos = bytearray(datos)
        nuevos[8] |= 0x01  # ocultar automáticamente
        nuevos[12] = 3  # abajo
        if bytes(nuevos) != bytes(datos):
            winreg.SetValueEx(k, "Settings", 0, tipo, bytes(nuevos))


def reiniciar_explorador():
    subprocess.run(["taskkill", "/IM", "explorer.exe", "/F"], capture_output=True)
    time.sleep(2)
    subprocess.Popen(["explorer.exe"], cwd=os.environ.get("WINDIR", r"C:\Windows"))
    time.sleep(8)


def quitar_hueco():
    """Cierra Norbanner, corrige su 'área original' a la pantalla completa, hace que la barra de Windows deje de
    apartar su lugar (reinicia el Explorador si hace falta), devuelve toda la pantalla y abre Norbanner."""
    monitor, _ = _pantalla()
    cerrar()  # también cierra su guardián, que regresaría el área original equivocada
    ORIGINAL_AREA.parent.mkdir(parents=True, exist_ok=True)
    ORIGINAL_AREA.write_text(" ".join(str(v) for v in (*monitor, *monitor)), encoding="utf-8")
    explorador = barra_windows_aparta()
    if explorador:
        _autohide_en_registro()
        reiniciar_explorador()
    _poner_area(monitor)
    abrir()
    time.sleep(4)
    return ("Norbanner ya no aparta espacio de más: las ventanas maximizadas usan toda la pantalla"
            + (" (reinicié el Explorador para que la barra de Windows deje de apartar su lugar)." if explorador
               else "."))


def cerrar():
    subprocess.run(["taskkill", "/IM", "norbanner.exe", "/F"], capture_output=True)
    time.sleep(1.5)


LIVELY_GRACIA = 31.0


def _ruta_abierto():
    from . import diseno
    return diseno.CARPETA / "norbanner_abierto.txt"


def abrir():
    """Abre Norbanner, nunca dos veces en menos de 31 s. 2026-12-16: al arrancar, Norbanner crea su propia
    'barra de tareas' (para los iconos del sistema) y Lively lo toma por un Explorador que se cayó; si pasa dos
    veces en 30 s, Lively da un "error fatal" y cierra el video de fondo."""
    ruta = _ruta_abierto()
    try:
        falta = LIVELY_GRACIA - (time.time() - float(ruta.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        falta = 0
    if 0 < falta <= LIVELY_GRACIA:
        time.sleep(falta)
    subprocess.Popen([str(EXE)], cwd=EXE.parent)
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


def guardar(d):
    """Norbanner lee shell.json al arrancar: se cierra ANTES de escribir (al salir podría pisar el archivo) y se
    vuelve a abrir para que lo lea."""
    cerrar()
    RUTA.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    if instalado():
        abrir()


# ---- ajustes fijos (2026-12-15, usuario: "en todas las partes del escritorio debe estar así la configuración") ----
# Lo último que Luna puso con la herramienta norbanner queda FIJO: el centinela lo vuelve a poner si algo lo cambia
# (el menú de Norbanner, un preset, otro programa). Los widgets no son fijos: cada escritorio trae los suyos.

def _ruta_fijos():
    from .diseno import CARPETA
    return CARPETA / "norbanner_fijos.json"


def estado(d):
    """Los ajustes generales tal como están en esa config (mismas claves que la herramienta, sin widgets)."""
    bar, desk = d.get("bar", {}), d.get("desktop", {})
    activos = {e.get("id") for e in bar.get("entries", []) if e.get("enabled")}
    modo = _modo_usuario(d)
    if "logo" in activos and (modo == "menu" or _un_boton(d)):  # el logo con la foto ES el botón de usuario
        activos = (activos - {"logo"}) | {"power"}
    ap = d.get("appearance", {})
    t = ap.get("transparency", {})
    return {"lado": next((k for k, v in LADOS.items() if v == bar.get("side")), "izquierda"),
            "centrada": bool(bar.get("centered")),
            "ocultar": not bar.get("persistent", True),
            "fondo": not (t.get("enabled") and t.get("base", 1) <= 0
                          and (vidrio_parchado() or ap.get("performance") == "max")),
            "menu": next((k for k, v in LADOS.items() if v == d.get("launcher", {}).get("side")), "abajo"),
            "usuario_abre": modo,
            "tema": next((k for k, v in TEMAS.items() if v == d.get("theme", {}).get("mode")), "oscuro"),
            "mostrar": [k for k, v in BARRA.items() if v in activos],
            "marco": d.get("border", {}).get("thickness", 0) > 0,
            "iconos": bool(desk.get("icons")),
            "ciudad": d.get("services", {}).get("weatherLocation", "")}


def hojas(d, prefijo=""):
    """(ruta, valor) de cada ajuste simple (sí/no, número o texto) de la config."""
    for k, v in d.items():
        ruta = prefijo + k
        if isinstance(v, dict):
            yield from hojas(v, ruta + ".")
        elif isinstance(v, (bool, int, float, str)):
            yield ruta, v


def modificables(d):
    return {r: v for r, v in hojas(d) if not any(r == x or r.startswith(x if x.endswith(".") else x + ".")
                                                   for x in NO_TOCAR)}


# Lo que el modelo no debe tocar con 'ajustes', pero el usuario sí elige al construir su escritorio: también se queda fijo.
CONSTRUIDOS = ("bar.logo", "bar.entries", "bar.statusIcons", "dashboard.sections", "paths.wallpaperDir")


# Usuario (2026-12-22): "el rendimiento lo decide ollama". Construir lo dejó fijo en max y la vigía y el centinela se peleaban.
# Los de desktop los trae cada escritorio (con_escritorio): fijos, el centinela reiniciaba Moon al entrar a Limpio (2026-12-31).
NO_FIJAR = ("appearance.performance", "desktop.current", "desktop.arrange", "desktop.hoverEffect")


def fijables(d):
    salida = {r: v for r, v in modificables(d).items() if r not in NO_FIJAR}
    for r in CONSTRUIDOS:
        seccion, clave = r.split(".")
        if clave in d.get(seccion, {}):
            salida[r] = d[seccion][clave]
    return salida


def lista_ajustes(d=None):
    """Para la IA: cada ajuste que puede cambiar con 'ajustes', con su valor actual (y opciones si las hay)."""
    try:
        d = d if d is not None else leer()
    except (OSError, ValueError):
        return "Ajustes de Norbanner: no pude leerlos."
    # Compacta (el modelo tiene 4096 tokens): por sección, sin repetir el prefijo; valor actual solo de los textos.
    grupos = {}
    for r, v in modificables(d).items():
        seccion, _, resto = r.partition(".")
        if isinstance(v, str):
            resto += f"={v}" + (f"({'|'.join(OPCIONES[r])})" if r in OPCIONES else "")
        elif isinstance(v, bool):
            resto += "?"
        grupos.setdefault(seccion, []).append(resto)
    return ("Ajustes de Norbanner (ruta = seccion.clave; ? = true/false; sin marca = número):\n"
            + "\n".join(f"{s}: {', '.join(c)}" for s, c in grupos.items()))


def _poner(d, ruta, valor):
    *camino, ultima = ruta.split(".")
    for k in camino:
        d = d[k]
    d[ultima] = valor


def fijos():
    """Los ajustes que deben quedarse ({} = Luna todavía no ha fijado nada)."""
    try:
        return json.loads(_ruta_fijos().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fijar(d, nuevos=()):
    """Guarda los ajustes de esa config como fijos; de los 'ajustes' por ruta, los que ya estaban más los nuevos."""
    rutas = [*fijos().get("ajustes", {}), *nuevos]
    e = estado(d)
    m = fijables(d)
    e["ajustes"] = {r: m[r] for r in dict.fromkeys(rutas) if r in m}
    f = _ruta_fijos()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(e, ensure_ascii=False, indent=2), encoding="utf-8")


EN_OBRA = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "en_obra.json"


def en_obra(ruta=None):
    """¿El usuario tiene abierto Construir? (2026-12-21) Moon deja ahí el proceso; si se cerró de golpe, ya no cuenta."""
    import psutil
    try:
        pid = int(json.loads((ruta or EN_OBRA).read_text(encoding="utf-8"))["pid"])
        return "norbanner" in psutil.Process(pid).name().lower()
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        return False


def cambiados(d):
    """{ajuste: valor fijo} de lo que ya no está como Luna lo dejó. Mientras el usuario construye, nada."""
    if en_obra():
        return {}
    ahora, quiero = estado(d), fijos()
    # Moon guarda 2 aunque se le pida un marco más delgado (moon-config: clamp): 0 y 2 son lo mismo. Sin esto, el centinela lo
    # "arreglaba" reiniciando Moon una y otra vez (2026-12-30).
    grosor = (d.get("border") or {}).get("thickness") or 0
    if quiero.get("marco") is False and grosor <= MARCO_MINIMO:
        ahora["marco"] = False
    if _un_boton(d):  # lo fijado cuando eran dos botones vale igual para el que quedó
        if "mostrar" in quiero:
            quiero["mostrar"] = list(dict.fromkeys("usuario" if m == "logo" else m for m in quiero["mostrar"]))
        if "bar.entries" in quiero.get("ajustes", {}):
            quiero["ajustes"]["bar.entries"] = _juntas(quiero["ajustes"]["bar.entries"])
    salida = {k: v for k, v in quiero.items() if k != "ajustes" and k in ahora
              and (set(ahora[k]) != set(v) if k == "mostrar" else ahora[k] != v)}
    m = fijables(d)
    otros = {r: v for r, v in quiero.get("ajustes", {}).items() if r in m and m[r] != v
             and not (r == "border.thickness" and max(m[r], v) <= MARCO_MINIMO)}
    if otros:
        salida["ajustes"] = otros
    return salida


def nombres(cambio):
    """Qué cambió, con el nombre exacto de cada ajuste: decir solo «ajustes» no dejaba saber cuál fue."""
    return ", ".join([*(k for k in cambio if k != "ajustes"), *cambio.get("ajustes", {})])


def con_claude(d):
    """Dónde hay un widget claude (no debe haber ninguno)."""
    desk = d.get("desktop", {})
    donde = ["escritorio actual"] if any(w.get("kind") == PROHIBIDO for w in desk.get("widgets", [])) else []
    donde += [f"tema {t.get('name')}" for t in desk.get("themes", [])
              if any(w.get("kind") == PROHIBIDO for w in t.get("widgets", []))]
    return donde


def sin_claude(d):
    d = copy.deepcopy(d)
    desk = d.get("desktop", {})
    desk["widgets"] = [w for w in desk.get("widgets", []) if w.get("kind") != PROHIBIDO]
    for k, lista in desk.get("layouts", {}).items():
        desk["layouts"][k] = [w for w in lista if w.get("kind") != PROHIBIDO]
    for t in desk.get("themes", []):
        t["widgets"] = [w for w in t.get("widgets", []) if w.get("kind") != PROHIBIDO]
    return d


def temas(d=None):
    try:
        d = d if d is not None else leer()
    except (OSError, ValueError):
        return []
    return [t.get("name") for t in d.get("desktop", {}).get("themes", []) if t.get("name")]


def _buscar_tema(d, nombre):
    from ..dominios import normal
    return next((t for t in d.get("desktop", {}).get("themes", []) if normal(t.get("name")) == normal(nombre)), None)


# ---- validación (sin tocar nada) ----

def validar_general(args):
    if not args or set(args) - GENERALES:
        return f"norbanner lleva solo lo que cambia de: {sorted(GENERALES)}."
    if "lado" in args and args["lado"] not in LADOS:
        return f"lado debe ser uno de {list(LADOS)}."
    for k in ("centrada", "marco", "iconos", "ocultar"):
        if k in args and not isinstance(args[k], bool):
            return f"{k} debe ser true o false."
    if "widgets" in args and args["widgets"] is not False:
        return "widgets solo puede ser false (quita los widgets del escritorio; para ponerlos usa escritorio)."
    if "mostrar" in args:
        m = args["mostrar"]
        if not isinstance(m, list) or not m or set(m) - set(BARRA):
            return f"mostrar = lista no vacía con elementos de {list(BARRA)}."
    if "ciudad" in args and not (isinstance(args["ciudad"], str) and CIUDAD.fullmatch(args["ciudad"])):
        return "ciudad = nombre de la ciudad (texto corto), o \"\" para que la ubique sola por la IP."
    if "fondo" in args and not isinstance(args["fondo"], bool):
        return "fondo debe ser true o false."
    if "menu" in args and args["menu"] not in LADOS:
        return f"menu (lado del que sale el menú de apps) debe ser uno de {list(LADOS)}."
    if "ajustes" in args:
        error = _validar_ajustes(args["ajustes"])
        if error:
            return error
    if "tema" in args and args["tema"] not in TEMAS:
        return f"tema debe ser uno de {list(TEMAS)}."
    if "usuario_abre" in args and args["usuario_abre"] not in ABRE:
        return f"usuario_abre debe ser uno de {list(ABRE)}."
    if args.get("usuario_abre") == "menu" and "logo" in args.get("mostrar", []):
        return "con usuario_abre=menu el botón de usuario ocupa el lugar del logo: quita logo de mostrar."
    return None


def _plano(ajustes, prefijo=""):
    """{"bar": {"persistent": false}} -> {"bar.persistent": false}: el modelo a veces lo escribe anidado (2026-12-15,
    "que se oculte la barra" falló 3 veces por eso)."""
    if not isinstance(ajustes, dict):
        return ajustes
    plano = {}
    for k, v in ajustes.items():
        ruta = f"{prefijo}{k}"
        if isinstance(v, dict) and v:
            plano.update(_plano(v, ruta + "."))
        else:
            plano[ruta] = v
    return plano


def _validar_ajustes(ajustes, d=None):
    ajustes = _plano(ajustes)
    if not isinstance(ajustes, dict) or not 0 < len(ajustes) <= 20:
        return 'ajustes = {"seccion.clave": valor} (de 1 a 20).'
    try:
        m = modificables(d if d is not None else leer())
    except (OSError, ValueError) as e:
        return f"no pude leer la configuración de Norbanner ({e})."
    for ruta, valor in ajustes.items():
        if not (isinstance(ruta, str) and RUTA_AJUSTE.fullmatch(ruta)) or ruta not in m:
            # Solo los parecidos: la lista entera llenaba el contexto del modelo en el siguiente intento.
            import difflib
            ultima = str(ruta).split(".")[-1]
            parecidos = [r for r in m if r.startswith(f"{str(ruta).split('.')[0]}.")
                         or r.split(".")[-1].lower() == ultima.lower()]
            parecidos = (parecidos or difflib.get_close_matches(str(ruta), list(m), n=8, cutoff=0.4))[:12]
            return (f"ajustes: '{ruta}' no es un ajuste. La ruta va completa con puntos, p. ej. "
                    f'{{"bar.persistent": false}}. Parecidos: {", ".join(parecidos) or "ninguno"}.')
        actual = m[ruta]
        if isinstance(actual, bool):
            ok = isinstance(valor, bool)
        elif isinstance(actual, int):  # enteros sin signo en Norbanner: un negativo o decimal rompe toda la config
            ok = isinstance(valor, int) and not isinstance(valor, bool) and 0 <= valor <= 100000
        elif isinstance(actual, float):
            ok = isinstance(valor, (int, float)) and not isinstance(valor, bool) and 0 <= valor <= 100000
        elif ruta in OPCIONES:
            if valor not in OPCIONES[ruta]:
                return f"ajustes: '{ruta}' debe ser uno de {OPCIONES[ruta]}."
            ok = True
        elif ruta == "theme.sourceColor":
            ok = isinstance(valor, str) and COLOR.fullmatch(valor) is not None
        else:
            ok = isinstance(valor, str) and len(valor) <= 80 and CIUDAD.fullmatch(valor) is not None
        if not ok:
            return f"ajustes: '{ruta}' lleva un valor como {json.dumps(actual, ensure_ascii=False)} (mismo tipo)."
    return None


def validar_escritorio(args, d=None):
    if set(args) != {"nombre"} or not isinstance(args["nombre"], str):
        return 'escritorio lleva solo {"nombre": "<uno de los escritorios guardados>"}.'
    try:
        d = d if d is not None else leer()
    except (OSError, ValueError) as e:
        return f"no pude leer la configuración de Norbanner ({e})."
    t = _buscar_tema(d, args["nombre"])
    if not t:
        return f"nombre debe ser uno de: {temas(d)}."
    if any(w.get("kind") == PROHIBIDO for w in t.get("widgets", [])):
        return f"el escritorio {t['name']} trae el widget claude (lee ~/.claude): no se aplica."
    return None


# ---- cambios (funciones puras: reciben la config y devuelven otra) ----

def con_general(d, args):
    d = copy.deepcopy(d)
    modo_previo = _modo_usuario(d)
    bar, desk = d.setdefault("bar", {}), d.setdefault("desktop", {})
    if "lado" in args:
        bar["side"] = LADOS[args["lado"]]
    if "centrada" in args:
        bar["centered"] = args["centrada"]
    if "mostrar" in args:
        ids = {BARRA[m] for m in args["mostrar"]}
        for e in bar.get("entries", []):
            e["enabled"] = e.get("id") in ids
    if "marco" in args:
        borde = d.setdefault("border", {})
        borde.update(MARCO if args["marco"] else {"thickness": 0.0, "rounding": 0.0})
        d.setdefault("appearance", {})["neonFrame"] = args["marco"]
    if "iconos" in args:
        desk["icons"] = args["iconos"]
    if args.get("widgets") is False:
        desk["widgets"] = []
        for k in desk.get("layouts", {}):
            desk["layouts"][k] = []
    if "ciudad" in args:
        d.setdefault("services", {})["weatherLocation"] = args["ciudad"].strip()
    if "fondo" in args:
        # Norbanner no tiene opción para quitar la franja de la barra: con transparencia base 0 la franja no se ve y
        # quedan los óvalos (isla centrada, apps, usuario), que llevan su propio fondo (fuente v0.1.88, screen.rs).
        # OJO: con el vidrio (appearance.performance distinto de "max") el shader pinta la franja OPACA con el fondo de
        # pantalla difuminado y no hace caso a base (blob.hlsl). Para que se vaya de verdad: performance "max".
        ap = d.setdefault("appearance", {})
        t = ap.setdefault("transparency", {})
        t.update({"enabled": False, "base": 0.85} if args["fondo"] else {"enabled": True, "base": 0.0})
        # 2026-12-15: con el parche del vidrio (Luna System) el marco transparente tampoco pinta vidrio: el perfil de
        # rendimiento queda libre (lo maneja el rendimiento automático de Luna, panel_luna.py).
        if not vidrio_parchado():
            ap["performance"] = "balanced" if args["fondo"] else "max"
    if "menu" in args:
        d.setdefault("launcher", {})["side"] = LADOS[args["menu"]]
    if "tema" in args:  # claro quita la línea del borde: screen.rs solo la pinta si la paleta es oscura
        d.setdefault("theme", {})["mode"] = TEMAS[args["tema"]]
    if "mostrar" in args or "usuario_abre" in args:
        _boton_usuario(d, args, modo_previo)
    if "ocultar" in args:  # la barra se esconde y sale al pasar el mouse por el borde
        bar["persistent"] = not args["ocultar"]
        if args["ocultar"]:
            bar["showOnHover"] = True
    for ruta, valor in _plano(args.get("ajustes", {})).items():  # ya validados (rutas que existen, mismo tipo)
        _poner(d, ruta, valor)
    return d


def _foto_usuario():
    """La foto de la cuenta de Windows, recortada en círculo (PNG) para el botón. None si no hay."""
    try:
        import winreg
        from .diseno import CARPETA
        sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True,
                             text=True).stdout.strip().split(",")[-1].strip('"')
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\AccountPicture"
                                                       rf"\Users\{sid}") as k:
            jpg = Path(winreg.QueryValueEx(k, "Image192")[0])
        png = CARPETA / "usuario_redondo.png"
        if not png.exists() or png.stat().st_mtime < jpg.stat().st_mtime:
            from PIL import Image, ImageDraw
            img = Image.open(jpg).convert("RGBA")
            mascara = Image.new("L", img.size, 0)
            ImageDraw.Draw(mascara).ellipse((0, 0, *img.size), fill=255)
            img.putalpha(mascara)
            png.parent.mkdir(parents=True, exist_ok=True)
            img.save(png)
        return str(png)
    except Exception:
        return None


def _un_boton(d):
    """2026-12-22, usuario: "estos dos botones deben ser uno solo". Moon ya juntó 'logo' y 'power' en 'power'; su diseño
    y lo que abre están en bar.userButton."""
    return bool(d.get("bar", {}).get("userButton", {}).get("picture"))


def _juntas(entradas):
    """La lista de la barra con los dos botones de antes hechos uno, como la deja Moon (Bar::join_buttons)."""
    entradas = [dict(e) for e in entradas]
    ve = {e.get("id") for e in entradas if e.get("enabled", True)}
    if "logo" in ve and "power" not in ve:
        entradas = [e for e in entradas if e.get("id") != "power"]
        for e in entradas:
            if e.get("id") == "logo":
                e["id"] = "power"
    entradas = [e for e in entradas if e.get("id") != "logo"]
    if not any(e.get("id") == "power" for e in entradas):
        entradas.append({"id": "power", "enabled": False})
    return entradas


def _modo_usuario(d):
    """menu = el logo (que abre el menú de apps) lleva la foto del usuario y hace de botón de usuario."""
    if _un_boton(d):
        return "sesion" if d["bar"]["userButton"].get("click") == "session" else "menu"
    return "menu" if d.get("bar", {}).get("logo", "").endswith("usuario_redondo.png") else "sesion"


def _boton_usuario(d, args, modo_previo):
    """El botón 'power' de Norbanner abre apagar/salir y su lugar no se configura; el 'logo' abre el menú de apps y
    acepta una imagen. Para que el usuario abra el menú: el logo lleva la foto y ocupa el lugar del botón."""
    bar = d["bar"]
    if _un_boton(d):  # uno solo: se prende o se apaga donde está, con el diseño que el usuario le puso
        bar["entries"] = _juntas(bar.get("entries", []))
        if "mostrar" in args:
            for e in bar["entries"]:
                if e["id"] == "power":
                    e["enabled"] = bool({"usuario", "logo"} & set(args["mostrar"]))
        if "usuario_abre" in args:
            bar["userButton"]["click"] = "menu" if args["usuario_abre"] == "menu" else "session"
        return
    ents = bar.setdefault("entries", [])
    logo = next((e for e in ents if e.get("id") == "logo"), None) or {"id": "logo", "enabled": False}
    power = next((e for e in ents if e.get("id") == "power"), None) or {"id": "power", "enabled": False}
    if "mostrar" in args:
        ver = "usuario" in args["mostrar"]
        logo_propio = "logo" in args["mostrar"]
    else:
        ver = power.get("enabled") or (modo_previo == "menu" and logo.get("enabled"))
        logo_propio = logo.get("enabled") and modo_previo != "menu"
    modo = args.get("usuario_abre", modo_previo)
    for e in (logo, power):
        if e in ents:
            ents.remove(e)
    if modo == "menu":
        foto = _foto_usuario()
        bar["logo"] = foto or ""
        logo["enabled"], power["enabled"] = bool(ver), False
        ents += [logo, power]  # el logo con la foto queda abajo, donde estaba el botón de usuario
    else:
        if modo_previo == "menu":
            bar["logo"] = ""
        logo["enabled"], power["enabled"] = bool(logo_propio), bool(ver)
        ents.insert(0, logo)
        ents.append(power)


def con_escritorio(d, nombre):
    d = copy.deepcopy(d)
    t = _buscar_tema(d, nombre)
    desk = d["desktop"]
    desk["widgets"] = copy.deepcopy(t.get("widgets", []))
    desk["current"] = t.get("name", "")
    desk["layouts"][desk.get("layoutKey") or "1920x1080"] = copy.deepcopy(desk["widgets"])
    desk["arrange"] = t.get("arrange", desk.get("arrange", "free"))
    desk["hoverEffect"] = t.get("hoverEffect", desk.get("hoverEffect", "lift"))
    return d


def resumen(d=None):
    """Una línea para la IA: cómo está Norbanner ahora."""
    try:
        d = d if d is not None else leer()
    except (OSError, ValueError):
        return "Norbanner: sin configuración."
    bar, desk = d.get("bar", {}), d.get("desktop", {})
    lado = next((k for k, v in LADOS.items() if v == bar.get("side")), bar.get("side"))
    ve = estado(d)["mostrar"]  # mismos nombres que la herramienta: el logo con foto es el botón "usuario"
    return (f"Norbanner: barra a la {lado}, centrada={bar.get('centered')}, se ve {ve}; "
            f"marco={d.get('border', {}).get('thickness', 0) > 0}; iconos={desk.get('icons')}; "
            f"widgets={[w.get('kind') for w in desk.get('widgets', [])]}; "
            f"ciudad={d.get('services', {}).get('weatherLocation') or 'automática por IP'}; "
            f"fondo de la barra={estado(d)['fondo']}; menú por la {estado(d)['menu']}; "
            f"botón de usuario abre={estado(d)['usuario_abre']}; escritorios={temas(d)}.")


# ---- herramientas (devuelven texto, previo para deshacer) ----

def _texto_general(args):
    partes = []
    if "lado" in args:
        partes.append(f"barra a la {args['lado']}")
    if "centrada" in args:
        partes.append("barra centrada" if args["centrada"] else "barra sin centrar")
    if "mostrar" in args:
        partes.append(f"en la barra solo {', '.join(args['mostrar'])}")
    if "marco" in args:
        partes.append("con marco" if args["marco"] else "sin marco en la pantalla")
    if "iconos" in args:
        partes.append("con iconos en el escritorio" if args["iconos"] else "sin iconos en el escritorio")
    if args.get("widgets") is False:
        partes.append("sin widgets en el escritorio")
    if "ciudad" in args:
        partes.append(f"clima de {args['ciudad']}" if args["ciudad"] else "clima por la IP")
    if "fondo" in args:
        partes.append("barra con fondo" if args["fondo"] else "barra sin fondo (solo los óvalos)")
    if "menu" in args:
        partes.append(f"el menú sale por la {args['menu']}")
    if "ocultar" in args:
        partes.append("la barra se oculta y sale al pasar el mouse por el borde" if args["ocultar"]
                      else "la barra siempre visible")
    if "ajustes" in args:
        partes.append(", ".join(f"{r} = {json.dumps(v, ensure_ascii=False)}"
                                for r, v in _plano(args["ajustes"]).items()))
    if "tema" in args:
        partes.append(f"tema {args['tema']}" + (" (sin la línea del borde)" if args["tema"] == "claro" else ""))
    if "usuario_abre" in args:
        partes.append("el botón de usuario abre el menú" if args["usuario_abre"] == "menu"
                      else "el botón de usuario abre apagar/salir")
    return "Norbanner: " + "; ".join(partes) + "."


def general(cfg, **args):
    previo = leer()
    nuevo = con_general(previo, args)
    guardar(nuevo)
    from . import widgets_fondo
    antes = dict(hojas(previo))
    widgets_fondo.aprender(nuevo, [r for r, v in hojas(nuevo) if antes.get(r) != v])  # su gusto: los próximos diseños lo respetan
    fijar(nuevo, _plano(args.get("ajustes", {})))  # queda fijo en todos los escritorios: el centinela lo sostiene
    return _texto_general(args), {"config": previo}


def escritorio(cfg, nombre):
    previo = leer()
    guardar(con_escritorio(previo, nombre))
    return f"Escritorio {_buscar_tema(previo, nombre)['name']} puesto.", {"config": previo}


def aplicar_vivo(d):
    """Escribe shell.json sin reiniciar Norbanner. Él lo relee solo cuando cambia la fecha del archivo."""
    RUTA.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def aplicar_escritorio(nombre):
    """Pone un escritorio guardado y deja que Norbanner lo relea, sin cerrarlo."""
    previo = leer()
    tema = _buscar_tema(previo, nombre)
    if tema is None:
        raise ValueError(f"No hay un escritorio guardado llamado {nombre}.")
    aplicar_vivo(con_escritorio(previo, nombre))
    return tema["name"]


def foto_escritorio(d=None):
    """Los widgets que están en pantalla, para devolverlos tal cual después de un cambio automático."""
    d = d if d is not None else leer()
    desk = d.get("desktop", {})
    return {
        "widgets": copy.deepcopy(desk.get("widgets") or []),
        "arrange": desk.get("arrange"),
        "hoverEffect": desk.get("hoverEffect"),
        "current": desk.get("current") or "",
    }


def aplicar_foto(foto):
    """Devuelve los widgets que había, sin reiniciar Norbanner."""
    d = leer()
    desk = d["desktop"]
    desk["widgets"] = copy.deepcopy(foto.get("widgets") or [])
    if foto.get("arrange"):
        desk["arrange"] = foto["arrange"]
    if foto.get("hoverEffect"):
        desk["hoverEffect"] = foto["hoverEffect"]
    desk["current"] = foto.get("current") or ""
    clave = desk.get("layoutKey") or "1920x1080"
    desk.setdefault("layouts", {})[clave] = copy.deepcopy(desk["widgets"])
    aplicar_vivo(d)


def deshacer(cfg, prev):
    guardar(prev["config"])
    fijar(prev["config"])  # deshacer también suelta lo fijado: si no, el centinela lo volvería a poner
    return "Norbanner volvió a como estaba."


def sostener(d):
    """La config con los ajustes fijos de vuelta y sin el widget claude (lo usa el centinela)."""
    return con_general(sin_claude(d), cambiados(d))
