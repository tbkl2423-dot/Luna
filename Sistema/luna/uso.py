"""Qué programas usa el usuario DE VERDAD (para que la IA decida qué desinstalar con datos, no suponiendo).

Dos fuentes, solo lectura:
- historial_windows(): UserAssist, el historial que Windows ya guarda de lo que abres (veces, último uso, tiempo en
  primer plano). Da datos desde el primer día.
- La vigía llama registrar() cada minuto: qué programas de terceros están abiertos y cuál está al frente. Tabla `uso`
  en sensores.db (minutos abierto, minutos al frente, primera y última vez).
uso_de(programa) junta las dos para un programa instalado (por su carpeta o por su nombre).
"""
import codecs
import json
import ctypes
import os
import re
import sqlite3
import struct
import uuid
import zlib
from datetime import datetime

import psutil
from pathlib import Path

from . import sensores

WINDIR = os.environ.get("WINDIR", r"C:\Windows").lower() + "\\"
UA = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"


# ---------------- Lo que registra la vigía ----------------

def _db(cfg):
    con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db")
    con.execute("CREATE TABLE IF NOT EXISTS uso (exe TEXT PRIMARY KEY, nombre TEXT, primera TEXT, ultima TEXT, "
                "minutos REAL DEFAULT 0, foco_min REAL DEFAULT 0)")
    return con


def _pid_al_frente():
    if os.name != "nt":
        return None
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def registrar(cfg, minutos=1.0):
    """Suma `minutos` a cada programa de terceros abierto (y al frente). Barato: una pasada de psutil."""
    ahora, frente = datetime.now().isoformat(timespec="seconds"), _pid_al_frente()
    abiertos = {}
    for p in psutil.process_iter(["name", "exe"]):
        exe = (p.info["exe"] or "").lower()
        if not exe or exe.startswith(WINDIR):
            continue
        a = abiertos.setdefault(exe, [p.info["name"], False])
        a[1] = a[1] or p.pid == frente
    with _db(cfg) as con:
        for exe, (nombre, al_frente) in abiertos.items():
            con.execute("INSERT INTO uso (exe, nombre, primera, ultima, minutos, foco_min) VALUES (?,?,?,?,?,?) "
                        "ON CONFLICT(exe) DO UPDATE SET ultima=excluded.ultima, minutos=minutos+excluded.minutos, "
                        "foco_min=foco_min+excluded.foco_min",
                        (exe, nombre, ahora, ahora, minutos, minutos if al_frente else 0))


# Lo que MiSistema mismo corre (no es un programa del usuario). Todo lo demás lo decide la IA (decidir_programas).
NO_PROGRAMA = {"pythonw.exe", "python.exe"}


def _nombre_producto(ruta):
    """FileDescription (o ProductName) del .exe: "NVIDIA Container", "MSI Center"... "" si no trae."""
    from ctypes import wintypes
    v = ctypes.windll.version
    n = v.GetFileVersionInfoSizeW(ruta, None)
    if not n:
        return ""
    buf = ctypes.create_string_buffer(n)
    p, largo = ctypes.c_void_p(), wintypes.UINT()
    if not v.GetFileVersionInfoW(ruta, 0, n, buf) or not v.VerQueryValueW(
            buf, r"\VarFileInfo\Translation", ctypes.byref(p), ctypes.byref(largo)) or not largo.value:
        return ""
    idioma, cp = ctypes.cast(p, ctypes.POINTER(ctypes.c_ushort * 2)).contents
    for clave in ("FileDescription", "ProductName"):
        if v.VerQueryValueW(buf, rf"\StringFileInfo\{idioma:04x}{cp:04x}\{clave}", ctypes.byref(p),
                            ctypes.byref(largo)) and largo.value > 1:
            return ctypes.wstring_at(p, largo.value - 1).strip()
    return ""


def programas_abiertos(maximo=10):
    """Programas en ejecución, para la tarjeta del panel: los de ventana visible (el del frente primero) y luego
    los de la bandeja (Maono, NVIDIA, MSI Center... tienen ventana oculta, 2026-12-07). Solo de terceros y de esta
    sesión; un ayudante dentro de la carpeta de otro programa cuenta como ese programa (MSI Center = 1)."""
    if os.name != "nt":
        return []
    u = ctypes.windll.user32
    visibles, con_ventana = set(), set()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cada(hwnd, _):
        h = ctypes.c_void_p(hwnd)  # en 64 bits un HWND no cabe en el int por defecto de ctypes
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        con_ventana.add(pid.value)
        # Visible, con título, sin dueño (no diálogos) y no "tool window" (0x80)
        if u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) and not u.GetWindow(h, 4) \
                and not (u.GetWindowLongW(h, -20) & 0x80):
            visibles.add(pid.value)
        return True

    u.EnumWindows(cada, 0)
    frente, yo = _pid_al_frente(), psutil.Process().username()
    candidatos = {}  # exe -> orden (0 al frente, 1 ventana visible, 2 bandeja/oculta)
    for p in psutil.process_iter(["name", "exe", "username"]):
        exe = p.info["exe"] or ""
        if p.pid not in con_ventana or not exe or exe.lower().startswith(WINDIR) or p.info["username"] != yo \
                or p.info["name"].lower() in NO_PROGRAMA:
            continue
        orden = 0 if p.pid == frente else 1 if p.pid in visibles else 2
        candidatos[exe] = min(orden, candidatos.get(exe, 9))
    # Carpetas cortas primero: así un ayudante (Lively\plugins\mpv, MSI Center\Mystic Light) cae en su programa.
    grupos = {}  # carpeta -> {orden, exe, producto, ayudantes}
    for exe in sorted(candidatos, key=lambda e: len(Path(e).parent.parts)):
        carpeta = Path(exe).parent
        dueño = next((c for c in grupos if carpeta == c or c in carpeta.parents), None)
        if dueño is not None:
            g = grupos[dueño]
            g["orden"] = min(g["orden"], candidatos[exe])
            g["ayudantes"].append(Path(exe).name)
            continue
        grupos[carpeta] = {"clave": str(carpeta).lower(), "orden": candidatos[exe], "exe": exe,
                           "producto": _nombre_producto(exe) or Path(exe).stem, "ayudantes": []}
    return sorted(grupos.values(), key=lambda g: g["orden"])


# Qué grupos mostrar y con qué nombre lo decide la IA (pedido del usuario 2026-12-07: "eso lo tiene que hacer la
# IA"); se guarda por carpeta y solo se le pregunta por los programas nuevos.
def _archivo_ia(cfg):
    return sensores.carpeta(cfg) / "programas_ia.json"


def decisiones_ia(cfg):
    try:
        return json.loads(_archivo_ia(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def sin_decidir(cfg, grupos=None):
    hechas = decisiones_ia(cfg)
    return [g for g in (programas_abiertos() if grupos is None else grupos) if g["clave"] not in hechas]


def decidir_programas(cfg, grupos):
    """La IA decide, de cada programa nuevo, si va en la tarjeta 'programas en ejecución' y cómo llamarlo."""
    from pydantic import BaseModel, Field
    from . import nucleo

    class Item(BaseModel):
        n: int
        mostrar: bool
        nombre: str = Field(max_length=24)

    class Decision(BaseModel):
        items: list[Item]

    if not grupos:
        return {}
    lista = "\n".join(f"{i}. {Path(g['exe']).name} | producto: {g['producto']} | carpeta: {Path(g['exe']).parent}"
                      + (f" | ayudantes: {', '.join(g['ayudantes'][:4])}" if g["ayudantes"] else "")
                      + (" | en la bandeja (sin ventana visible)" if g["orden"] == 2 else " | con ventana abierta")
                      for i, g in enumerate(grupos, 1))
    prompt = ("Estos programas están corriendo en la PC del usuario. Van en la tarjeta 'Programas en ejecución' de su "
              "panel de escritorio.\nEl usuario pidió (2026-12-07) que salgan TAMBIÉN los de segundo plano de las "
              "marcas de su equipo: dijo 'también está Maono, NVIDIA, etc.'. Las apps de marcas de hardware "
              "(micrófono, tarjeta gráfica, placa madre, RGB, periféricos) SIEMPRE van, aunque el proceso se llame "
              "Container, Service o Server.\nPara cada uno decide:\n"
              "- mostrar: true para apps, juegos, launchers y apps de marcas de su equipo. false SOLO para lo que "
              "dibuja el propio escritorio (Rainmeter, TranslucentTB, Windhawk) y piezas sin marca que nadie "
              "reconoce (consolas internas, motores web embebidos). Si dudas, true.\n"
              "- nombre: la marca o el producto como lo dice una persona, máximo 24 letras. Nunca el nombre del .exe "
              "pegado: 'MaonoAiServices' -> 'Maono', 'NVIDIA Container' -> 'NVIDIA', 'Ollama app' -> 'Ollama', "
              "'LibreHardwareMonitor' -> 'Libre Hardware Monitor'.\n"
              f"\nProgramas:\n{lista}\n\nResponde con un item por cada número.")
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    try:
        r = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Decision, temperatura=0)
    finally:
        nucleo.descargar_de_vram(cfg, modelo)  # una GPU de 8 GB: no se queda ocupando VRAM
    hechas = decisiones_ia(cfg)
    for it in r.items:
        if 1 <= it.n <= len(grupos) and it.nombre.strip():
            hechas[grupos[it.n - 1]["clave"]] = {"mostrar": it.mostrar, "nombre": it.nombre.strip(),
                                                 "exe": Path(grupos[it.n - 1]["exe"]).name}
    _archivo_ia(cfg).write_text(json.dumps(hechas, ensure_ascii=False, indent=1), encoding="utf-8")
    return hechas


# Tarjeta = los de "Otros iconos de la bandeja del sistema" de Windows que estén corriendo (pedido 2026-12-08:
# "estos iconos deben estar incluidos, solo las imágenes"). Windows guarda esa lista con la ruta de cada .exe.
BANDEJA = r"Control Panel\NotifyIconSettings"
_CARPETAS_CONOCIDAS = {  # carpetas conocidas con que Windows escribe ExecutablePath
    "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    "{6D809377-6AF0-444B-8957-A3773F02200E}": os.environ.get("ProgramFiles", r"C:\Program Files"),
    "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}": os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
    "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": os.environ.get("SystemRoot", r"C:\Windows"),
}


def _rutas_bandeja():
    """[(exe, texto del ícono)] en el orden de Windows. Sin explorer.exe: son los íconos del sistema (red, volumen)."""
    import winreg
    r = []
    try:
        raiz = winreg.OpenKey(winreg.HKEY_CURRENT_USER, BANDEJA)
    except OSError:
        return r
    with raiz:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(raiz, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(raiz, sub) as k:
                    ruta = winreg.QueryValueEx(k, "ExecutablePath")[0]
                    try:
                        tip = winreg.QueryValueEx(k, "InitialTooltip")[0]
                    except OSError:
                        tip = ""
            except OSError:
                continue
            for guid, carpeta in _CARPETAS_CONOCIDAS.items():
                if ruta.upper().startswith(guid):
                    ruta = carpeta + ruta[len(guid):]
            if Path(ruta).name.lower() != "explorer.exe" and ruta.lower() not in (x.lower() for x, _ in r):
                r.append((ruta, tip))
    return r


def programas_bandeja():
    """Los programas de la bandeja que están corriendo ahora, como grupos de la tarjeta. Se cierran por su .exe
    exacto (no por carpeta: la de Seguridad de Windows es System32 y cerraría todo lo de ahí)."""
    corriendo = set()
    for p in psutil.process_iter(["exe"]):
        if p.info["exe"]:
            corriendo.add(p.info["exe"].lower())
    r = []
    for exe, tip in _rutas_bandeja():
        if exe.lower() in corriendo:
            nombre = tip.split(" - ")[0].strip() or _nombre_producto(exe) or Path(exe).stem
            r.append({"clave": exe.lower(), "exe": exe, "producto": nombre, "orden": 2, "ayudantes": [], "bandeja": True})
    return r


# Íconos de la tarjeta de programas (pedido 2026-12-08): el ícono real de cada .exe, extraído UNA vez a un .png.
ICONOS_PS = r"""
Add-Type -AssemblyName System.Drawing
if (-not (Test-Path $datos.vacio)) { $b = New-Object System.Drawing.Bitmap 1, 1; $b.Save($datos.vacio, [System.Drawing.Imaging.ImageFormat]::Png); $b.Dispose() }
foreach ($p in $datos.iconos) {
  try { $i = [System.Drawing.Icon]::ExtractAssociatedIcon($p.exe); $b = $i.ToBitmap()
        $b.Save($p.png, [System.Drawing.Imaging.ImageFormat]::Png); $b.Dispose(); $i.Dispose() } catch { }
}
"""
_sin_icono = set()  # .exe que no dieron ícono: no se reintenta en cada vuelta de la vigía


def _carpeta_iconos(cfg):
    c = sensores.carpeta(cfg) / "iconos"
    c.mkdir(exist_ok=True)
    return c


def iconos_de(cfg, exes):
    """Ruta del .png de cada .exe ("" si no tiene). Solo los nuevos pasan por PowerShell, todos juntos."""
    c = _carpeta_iconos(cfg)
    png = {e: c / f"{zlib.crc32(e.lower().encode()):08x}.png" for e in exes if e}
    nuevos = [{"exe": e, "png": str(p)} for e, p in png.items() if not p.exists() and e not in _sin_icono
              and os.path.isfile(e)]
    if nuevos or not (c / "vacio.png").exists():
        from .herramientas.sistema import datos_ps, ps
        try:
            ps(datos_ps({"vacio": str(c / "vacio.png"), "iconos": nuevos}) + ICONOS_PS)
        except Exception:  # noqa: BLE001 - sin ícono la tarjeta sigue funcionando con el nombre
            pass
        _sin_icono.update(n["exe"] for n in nuevos if not os.path.exists(n["png"]))
    return [str(png[e]) if e in png and png[e].exists() else "" for e in exes]


def escribir_programas_abiertos(cfg, grupos=None):
    """Lo que lee la tarjeta. Un programa que la IA aún no revisó sale con el nombre de su .exe hasta que lo revise."""
    # La tarjeta muestra solo los de la bandeja (pedido 2026-12-08); `grupos` sigue sirviendo a la vigía para que
    # la IA nombre los programas nuevos, pero aquí ya no decide cuáles salen.
    hechas, nombres, carpetas, exes = decisiones_ia(cfg), [], {}, {}
    for g in programas_bandeja():
        d = hechas.get(str(Path(g["exe"]).parent).lower())
        n = d["nombre"] if d else g["producto"][:1].upper() + g["producto"][1:]
        if n.lower() not in (x.lower() for x in nombres):
            nombres.append(n)
        exes.setdefault(n.lower(), g.get("exe") or "")  # el ícono (y abrir) sale del primer .exe de ese programa
        carpetas.setdefault(n.lower(), []).append(g["exe"])  # se cierran por .exe exacto (ver programas_bandeja)
    nombres = nombres[:PROGRAMAS_TARJETA]
    # Forma texto (vieja): la tarjeta cabe 5 renglones; con más van seguidos con " · ".
    texto = ("\n".join(f"• {n}" for n in nombres) if len(nombres) <= 5 else "  ·  ".join(nombres))
    c = sensores.carpeta(cfg)
    (c / "programas_abiertos.txt").write_text(texto or "Ningún programa abierto", encoding="utf-8")
    # Tarjeta con botón de cerrar: "versión|n1|...|n10". La versión sale del contenido; el clic la manda de vuelta y
    # cerrar_programa no hace nada si la lista cambió entretanto (así nunca cierra otro programa).
    lista = [{"nombre": n, "exes": carpetas[n.lower()], "abrir": exes.get(n.lower(), "")} for n in nombres]
    ver = str(zlib.crc32(json.dumps(lista, sort_keys=True).encode()))
    campos = [n.replace("|", " ") for n in nombres] + [""] * (PROGRAMAS_TARJETA - len(nombres))
    (c / "programas_abiertos.json").write_text(json.dumps({"ver": ver, "programas": lista}, ensure_ascii=False),
                                               encoding="utf-8")
    (c / "programas_panel.txt").write_text("|".join([ver] + campos), encoding="utf-8")
    # Íconos en el mismo orden; un hueco usa vacio.png (Rainmeter no deja una imagen sin ruta).
    vacio = str(_carpeta_iconos(cfg) / "vacio.png")
    rutas = [r or vacio for r in iconos_de(cfg, [exes.get(n.lower(), "") for n in nombres])]
    rutas += [vacio] * (PROGRAMAS_TARJETA - len(rutas))
    (c / "programas_iconos.txt").write_text("|".join([ver] + rutas), encoding="utf-8")


PROGRAMAS_TARJETA = 10  # 2 columnas de 5 en la tarjeta ancha


def _tamano_real(u, h):
    """¿Es una ventana de verdad y no una auxiliar invisible? 2026-12-10: el Epic Games Launcher nuevo deja,
    estando en la bandeja, ventanas "visibles" de 16x16 px con título (com.epicgames.eglv2-siw, Tao Thread Event
    Target); la × del panel creía que había un "¿Guardar cambios?" y no lo cerraba."""
    r = (ctypes.c_long * 4)()
    if not u.GetWindowRect(h, r):
        return False
    return (r[2] - r[0]) >= 80 and (r[3] - r[1]) >= 60


def cerrar_programa(cfg, n, ver):
    """Clic en la × de la tarjeta: cierra el programa n (1..10) de la lista con versión `ver`.
    Primero como su botón X (WM_CLOSE a sus ventanas). Lo que siga vivo sin ventana visible (bandeja: Maono,
    NVIDIA...) se termina. Si sigue con una ventana a la vista (p. ej. "¿Guardar cambios?") no se fuerza."""
    import time
    try:
        datos = json.loads((sensores.carpeta(cfg) / "programas_abiertos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "No encontré la lista de programas."
    if str(datos.get("ver")) != str(ver) or not 1 <= n <= len(datos["programas"]):
        return "La lista cambió justo al dar clic: no cerré nada."
    prog = datos["programas"][n - 1]
    carpetas = [Path(c) for c in prog.get("carpetas", [])]
    exactos = {e.lower() for e in prog.get("exes", [])}  # tarjeta de la bandeja: solo ese .exe, nunca su carpeta
    yo = psutil.Process().username()

    def suyos():
        r = []
        for p in psutil.process_iter(["exe", "username", "name"]):
            exe = (p.info["exe"] or "").lower()
            # username None = corre como administrador (no se puede leer): igual es ese programa (su carpeta)
            if exe and p.info["username"] in (yo, None) and p.info["name"].lower() not in NO_PROGRAMA \
                    and (exe in exactos or any(Path(exe).parent == c or c in Path(exe).parents for c in carpetas)):
                r.append(p)
        return r

    procesos = suyos()
    if not procesos:
        return f"{prog['nombre']} ya estaba cerrado."
    pids = {p.pid for p in procesos}
    u = ctypes.windll.user32
    ventanas = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cada(hwnd, _):
        h = ctypes.c_void_p(hwnd)
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) and not u.GetWindow(h, 4) and _tamano_real(u, h):
            ventanas.append(h)
        return True

    u.EnumWindows(cada, 0)
    for h in ventanas:
        # WM_SYSCOMMAND + SC_CLOSE = exactamente el botón X. Un WM_CLOSE suelto algunos programas lo toman como
        # "cerrar desde el Administrador de tareas" y se saltan el "¿Guardar cambios?" (la prueba lo encontró).
        u.PostMessageW(h, 0x0112, 0xF060, 0)
    fin = time.monotonic() + (5 if ventanas else 0)
    while time.monotonic() < fin and suyos():
        time.sleep(0.3)
    vivos = suyos()
    if vivos:
        visibles = []
        pids = {p.pid for p in vivos}
        ventanas.clear()
        u.EnumWindows(cada, 0)
        visibles = [h for h in ventanas if u.GetWindowTextLengthW(h)]
        if visibles:
            return f"{prog['nombre']} sigue abierto con una ventana (quizá pregunta si guardar): no lo forcé."
        for p in vivos:  # sin ventana a la vista: se fue a la bandeja o vive ahí
            try:
                p.terminate()
            except psutil.Error:
                pass
        psutil.wait_procs(vivos, timeout=5)
        if suyos():  # p. ej. corre como administrador: el panel (sin permisos) no puede terminarlo
            return (f"No pude cerrar {prog['nombre']}: corre como administrador. Ciérralo desde su ícono o el "
                    "Administrador de tareas.")
    from .herramientas import sistema
    sistema.bitacora("cerrar_programa", "aplicado", {"programa": prog["nombre"]}, origen="panel")
    escribir_programas_abiertos(cfg)
    return f"Cerré {prog['nombre']}."


def abrir_programa(cfg, n, ver):
    """Clic izquierdo en un ícono de la tarjeta: abre ese programa (los de la bandeja muestran su ventana)."""
    try:
        datos = json.loads((sensores.carpeta(cfg) / "programas_abiertos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "No encontré la lista de programas."
    if str(datos.get("ver")) != str(ver) or not 1 <= n <= len(datos["programas"]):
        return "La lista cambió justo al dar clic: no abrí nada."
    prog = datos["programas"][n - 1]
    try:
        os.startfile(prog["abrir"])
    except (OSError, KeyError) as e:
        return f"No pude abrir {prog['nombre']}: {e}"
    return f"Abrí {prog['nombre']}."


def menu_programa(cfg, n, ver):
    """Clic derecho en un ícono de la tarjeta: menú junto al mouse con Abrir, Cerrar y Abrir ubicación del archivo
    (pedido 2026-12-08: "el clic derecho debe darme las opciones", no cerrar directo). El menú propio de cada
    programa no se puede: solo existe en la bandeja de Windows, que el diseño oculta."""
    import subprocess
    import tkinter as tk
    try:
        datos = json.loads((sensores.carpeta(cfg) / "programas_abiertos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "No encontré la lista de programas."
    if str(datos.get("ver")) != str(ver) or not 1 <= n <= len(datos["programas"]):
        return "La lista cambió justo al dar clic: no mostré el menú."
    prog = datos["programas"][n - 1]
    eleccion = []
    raiz = tk.Tk()
    raiz.overrideredirect(True)
    raiz.attributes("-alpha", 0.0)
    x, y = raiz.winfo_pointerx(), raiz.winfo_pointery()
    raiz.geometry(f"1x1+{x}+{y}")
    raiz.focus_force()  # sin foco, el menú no se cierra al dar clic afuera
    menu = tk.Menu(raiz, tearoff=0)
    menu.add_command(label=prog["nombre"], state="disabled")
    menu.add_separator()
    for texto, clave in (("Abrir", "abrir"), ("Cerrar", "cerrar"), ("Abrir ubicación del archivo", "ubicacion")):
        menu.add_command(label=texto, command=lambda c=clave: eleccion.append(c))
    try:
        menu.tk_popup(x + 24, y)  # a la derecha: el globo con el nombre (ToolTip) tapaba "Abrir"
    finally:
        menu.grab_release()
    raiz.update()
    raiz.destroy()
    # El panel no se escondió mientras el menú estaba abierto (Escribiendo=1). Cancelar lo deja abierto; elegir
    # algo lo cierra, como cualquier acción del panel.
    from .herramientas import diseno
    for w in diseno.actual().get("widgets", []):
        if w.get("tipo") == "panel":
            skin = f"MiSistema\\{w['id']}"
            diseno.bang(cfg, "!SetVariable", "Escribiendo", "0", skin)
            if eleccion:
                diseno.bang(cfg, "!HideMeterGroup", "Tarjetas", skin)
                diseno.bang(cfg, "!Redraw", skin)
    if not eleccion:
        return f"Menú de {prog['nombre']}: sin elegir nada."
    if eleccion[0] == "abrir":
        return abrir_programa(cfg, n, ver)
    if eleccion[0] == "cerrar":
        return cerrar_programa(cfg, n, ver)
    subprocess.Popen(["explorer.exe", f"/select,{prog.get('abrir', '')}"])
    return f"Abrí la ubicación de {prog['nombre']}."


def registrado(cfg):
    with _db(cfg) as con:
        return [dict(zip(("exe", "nombre", "primera", "ultima", "minutos", "foco_min"), f))
                for f in con.execute("SELECT exe, nombre, primera, ultima, minutos, foco_min FROM uso")]


# ---------------- Historial de Windows (UserAssist) ----------------

def _carpeta_conocida(guid):
    """{6D809377-...} -> C:\\Program Files (SHGetKnownFolderPath)."""
    try:
        g = uuid.UUID(guid).bytes_le
        ruta = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.c_char_p(g), 0, None, ctypes.byref(ruta)) == 0:
            r = ruta.value
            ctypes.windll.ole32.CoTaskMemFree(ruta)
            return r
    except (ValueError, OSError, AttributeError):
        pass
    return "{" + guid + "}"


def historial_windows():
    """[{ruta, veces, foco_min, ultima}] de lo que el usuario abrió (Inicio, Explorador, accesos directos)."""
    if os.name != "nt":
        return []
    import winreg
    r = []
    try:
        raiz = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UA)
    except OSError:
        return r
    for i in range(winreg.QueryInfoKey(raiz)[0]):
        try:
            k = winreg.OpenKey(raiz, winreg.EnumKey(raiz, i) + r"\Count")
        except OSError:
            continue
        for j in range(winreg.QueryInfoKey(k)[1]):
            nombre, datos, _ = winreg.EnumValue(k, j)
            if not isinstance(datos, bytes) or len(datos) < 68:
                continue
            ruta = re.sub(r"\{([0-9A-Fa-f-]{36})\}", lambda m: _carpeta_conocida(m.group(1)), codecs.decode(nombre, "rot_13"))
            veces, foco_ms = struct.unpack_from("<I", datos, 4)[0], struct.unpack_from("<I", datos, 12)[0]
            ft = struct.unpack_from("<Q", datos, 60)[0]
            ultima = datetime.fromtimestamp((ft - 116444736000000000) / 1e7) if ft > 116444736000000000 else None  # UTC -> hora local
            if veces or ultima:
                r.append({"ruta": ruta, "veces": veces, "foco_min": round(foco_ms / 60000), "ultima": ultima})
    return r


# ---------------- Uso de un programa instalado ----------------

def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _claves(p):
    """Cómo reconocer al programa en una ruta: su carpeta de instalación y las palabras largas de su nombre."""
    ubic = (p.get("ubicacion") or "").lower().rstrip("\\")
    # Nombre completo + SOLO la primera palabra si es distintiva ("studio", "player"... confundían Android Studio con OBS Studio).
    palabras = re.split(r"[^a-z0-9]+", p["nombre"].lower().split("_")[0].removeprefix("microsoft."))
    genericas = ("microsoft", "windows", "visual", "studio", "player", "update", "runtime", "driver", "the", "app", "service")
    primera = [palabras[0]] if palabras and len(palabras[0]) >= 5 and palabras[0] not in genericas else []
    return ubic, [_norm(p["nombre"].split("_")[0])] + primera


def uso_de(p, hist, reg):
    """{'ultima': datetime|None, 'veces': int, 'foco_min': int, 'abierto_min': int}"""
    ubic, claves = _claves(p)
    res = {"ultima": None, "veces": 0, "foco_min": 0, "abierto_min": 0}

    def coincide(ruta):
        ruta = (ruta or "").lower()
        if ubic and len(ubic) > 4 and ruta.startswith(ubic):
            return True
        n = _norm(ruta)
        return any(c and len(c) >= 4 and c in n for c in claves)

    for h in hist:
        if coincide(h["ruta"]):
            res["veces"] += h["veces"]
            res["foco_min"] += h["foco_min"]
            if h["ultima"] and (not res["ultima"] or h["ultima"] > res["ultima"]):
                res["ultima"] = h["ultima"]
    for x in reg:
        if coincide(x["exe"]):
            res["abierto_min"] += int(x["minutos"])
            res["foco_min"] += int(x["foco_min"])
            u = datetime.fromisoformat(x["ultima"])
            if not res["ultima"] or u > res["ultima"]:
                res["ultima"] = u
    return res


def texto_uso(u):
    if not u["ultima"] and not u["veces"] and not u["abierto_min"]:
        return "SIN USO registrado"
    dias = (datetime.now() - u["ultima"]).days if u["ultima"] else None
    partes = [f"último uso hace {dias} días" if dias is not None else "fecha de uso desconocida"]
    if u["veces"]:
        partes.append(f"abierto {u['veces']} veces")
    if u["foco_min"]:
        partes.append(f"{u['foco_min']} min al frente")
    return ", ".join(partes)
