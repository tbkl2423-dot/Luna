"""La tarjeta de video (2026-12-22, usuario: "vi que no hace modificaciones en la tarjeta de video para un mejor uso").

Junta tres cosas: el Panel de control de NVIDIA (nvidia_panel.py), el límite de watts (nvidia-smi, pide administrador) y las
«Optimizaciones para juegos en ventana» de Windows. Nada de voltajes ni relojes: solo lo que el fabricante permite."""
import json
import re
import sqlite3
import winreg

from . import fabricantes, nvidia_panel, sensores
from .herramientas.sistema import como_admin

DIRECTX = r"Software\Microsoft\DirectX\UserGpuPreferences"
VENTANAS = "SwapEffectUpgradeEnable"
TAREA = "Grafica"
CLAVES = {"panel", "juego", "potencia_w", "ventanas"}


def juegos(cfg):
    """Los juegos que Luna de verdad ha visto correr aquí, del más jugado al menos."""
    ruta = sensores.carpeta(cfg) / "sensores.db"
    if not ruta.is_file():
        return []
    con = sqlite3.connect(f"file:{ruta.as_posix()}?mode=ro", uri=True)
    try:
        filas = con.execute("SELECT juego FROM muestras WHERE juego IS NOT NULL GROUP BY juego ORDER BY count(*) DESC").fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    fuera = {x.lower() for x in cfg.get("vigia", {}).get("exes_stream", [])} | {"obs64.exe", "juego.exe"}
    return [f[0] for f in filas if nvidia_panel.exe_valido(f[0]) and f[0].lower() not in fuera
            and not re.search(r"bootstrapper|launcher|setup", f[0], re.I)]


def consumo(cfg):
    """[(juego, uso máx. %, watts máx.)] medidos por la vigía."""
    ruta = sensores.carpeta(cfg) / "sensores.db"
    vistos = juegos(cfg)
    if not vistos:
        return []
    con = sqlite3.connect(f"file:{ruta.as_posix()}?mode=ro", uri=True)
    try:
        filas = con.execute("SELECT juego, max(gpu_uso_pct), max(gpu_watts), count(*) FROM muestras GROUP BY juego").fetchall()
    finally:
        con.close()
    return [f for f in filas if f[0] in vistos and f[2] is not None]


def hay_nvidia():
    """¿Se puede manejar ya su panel? (recién instalado el driver, a veces no hasta reiniciar)"""
    try:
        with nvidia_panel.abrir():
            return True
    except nvidia_panel.ErrorNvidia:
        return False


def limites():
    try:
        v = fabricantes._smi("power.limit,power.default_limit,power.min_limit,power.max_limit")
        ahora, fabrica, minimo, maximo = (float(x) for x in v)
    except (ValueError, OSError, IndexError):  # laptops: «[N/A]»; sin NVIDIA no hay nvidia-smi
        return None
    return {"ahora": ahora, "fabrica": fabrica, "min": minimo, "max": maximo}


def hz_monitor():
    import win32api
    try:
        return win32api.EnumDisplaySettings(None, -1).DisplayFrequency
    except win32api.error:
        return None


def _directx():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DIRECTX) as k:
            return winreg.QueryValueEx(k, "DirectXUserGlobalSettings")[0]
    except OSError:
        return None


def ventanas():
    return bool(re.search(rf"{VENTANAS}=1", _directx() or ""))


def _poner_directx(texto):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, DIRECTX) as k:
        if texto is None:
            try:
                winreg.DeleteValue(k, "DirectXUserGlobalSettings")
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, texto)


def _con_ventanas(texto, activo):
    """Cambia solo esa parte: el resto (VRR, HDR) queda igual."""
    partes = [p for p in (texto or "").split(";") if p and not p.startswith(VENTANAS + "=")]
    return ";".join([*partes, f"{VENTANAS}={int(activo)}"]) + ";"


def _guardada(cfg):
    try:
        return json.loads((sensores.carpeta(cfg) / "grafica.json").read_text(encoding="utf-8")).get("potencia_w")
    except (OSError, ValueError):
        return None


def _potencia(cfg, watts, fijar):
    """fijar = la deja también al reiniciar (el driver la olvida). El comando va dentro de la tarea, no en un archivo."""
    smi = r"$env:SystemRoot\System32\nvidia-smi.exe"
    script = f"& \"{smi}\" -pl {int(watts)}\nif ($LASTEXITCODE) {{ 'ERROR nvidia-smi' ; return }}\n"
    if fijar:
        script += (f"$a = New-ScheduledTaskAction -Execute \"{smi}\" -Argument '-pl {int(watts)}'\n"
                   "$t = New-ScheduledTaskTrigger -AtStartup\n"
                   "$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest\n"
                   f"Register-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA}' -Action $a -Trigger $t -Principal $p -Force | Out-Null\n")
    else:
        script += f"Unregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA}' -Confirm:$false -ErrorAction SilentlyContinue\n"
    texto, _ = como_admin(script)
    quedo = limites()
    if not quedo or abs(quedo["ahora"] - watts) > 1:
        raise RuntimeError(f"la tarjeta no aceptó {watts:.0f} W: {texto[-200:]}")
    ruta = sensores.carpeta(cfg) / "grafica.json"
    ruta.write_text(json.dumps({"potencia_w": watts if fijar else None}), encoding="utf-8")


def _juegos_de(args, cfg):
    j = args.get("juego")
    return juegos(cfg) if j == "todos" else [j] if j else []


def validar(args, cfg):
    if not args or set(args) - CLAVES:
        return f"grafica lleva solo: {', '.join(sorted(CLAVES))}."
    panel = args.get("panel")
    if panel is not None:
        if not isinstance(panel, dict) or not panel:
            return f"panel es un objeto con uno o varios de: {', '.join(nvidia_panel.AJUSTES)}."
        try:
            for k, v in panel.items():
                nvidia_panel.valor(k, v)
        except ValueError as e:
            return f"panel: {e}."
    if (j := args.get("juego")) is not None:
        if panel is None:
            return "juego solo sirve junto con panel."
        if j != "todos" and not nvidia_panel.exe_valido(j):
            return "juego debe ser el nombre del programa (\"javaw.exe\") o \"todos\"."
        if j == "todos" and not juegos(cfg):
            return "todavía no he visto juegos en esta PC: quita juego para cambiar lo global."
    if "ventanas" in args and not isinstance(args["ventanas"], bool):
        return "ventanas debe ser true o false."
    if "potencia_w" in args:
        w, lim = args["potencia_w"], limites()
        if not lim:
            return "esta tarjeta no deja cambiar su límite de watts: quita potencia_w."
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not lim["min"] <= w <= lim["max"]:
            return f"potencia_w debe ir de {lim['min']:.0f} a {lim['max']:.0f} (fábrica {lim['fabrica']:.0f})."
    return None


def aplicar(cfg, args):
    prev, hecho = {}, []
    try:
        if "potencia_w" in args:  # primero lo que pide permiso: si lo cancelas, no queda nada a medias
            lim = limites()
            antes = {"ahora": lim["ahora"], "fija": _guardada(cfg)}
            if abs(lim["ahora"] - args["potencia_w"]) > 0.5:
                _potencia(cfg, args["potencia_w"], fijar=args["potencia_w"] != lim["fabrica"])
                prev["potencia"] = antes
                hecho.append(f"límite de {lim['ahora']:.0f} a {args['potencia_w']:.0f} W")
            else:
                hecho.append(f"el límite ya era de {lim['ahora']:.0f} W")
        if "panel" in args:
            js = _juegos_de(args, cfg)
            prev["panel"] = nvidia_panel.aplicar(args["panel"], js)
            hecho.append("Panel de NVIDIA (" + (", ".join(js) if js else "global") + "): " + ", ".join(
                f"{nvidia_panel.NOMBRE_DE[k]} = {nvidia_panel.legible(k, nvidia_panel.valor(k, v))}" for k, v in args["panel"].items()))
        if "ventanas" in args:
            prev["directx"] = {"texto": _directx()}
            _poner_directx(_con_ventanas(prev["directx"]["texto"], args["ventanas"]))
            hecho.append("optimización de juegos en ventana " + ("activada" if args["ventanas"] else "apagada"))
    except Exception:
        if prev:
            deshacer(cfg, prev)
        raise
    return "Listo: " + "; ".join(hecho) + ". Los juegos abiertos lo toman al reiniciarlos.", prev


def deshacer(cfg, prev):
    if "directx" in prev:
        _poner_directx(prev["directx"]["texto"])
    if prev.get("panel"):
        nvidia_panel.deshacer(prev["panel"])
    if "potencia" in prev:
        p = prev["potencia"]
        _potencia(cfg, p["ahora"], fijar=p["fija"] is not None)
    return "La tarjeta de video volvió a como estaba."


def resumen(cfg):
    """Cómo está ahora, para el manual del mando: con esto elige Ollama."""
    try:
        globales = nvidia_panel.estado()
    except nvidia_panel.ErrorNvidia as e:
        return f"Sin acceso al panel de NVIDIA: {e}."
    lim = limites()
    lineas = ["Panel global: " + ", ".join(f"{k}={nvidia_panel.legible(k, v)}" for k, v in globales.items())]
    for j in juegos(cfg)[:6]:
        propios = {k: v for k, v in nvidia_panel.estado(j).items() if v is not None}
        lineas.append(f"{j}: " + (", ".join(f"{k}={nvidia_panel.legible(k, v)}" for k, v in propios.items()) or "usa lo global"))
    if hz := hz_monitor():
        lineas.append(f"Monitor principal: {hz} Hz")
    if lim:
        lineas.append(f"Watts: límite {lim['ahora']:.0f} (fábrica {lim['fabrica']:.0f}, permitido {lim['min']:.0f}-{lim['max']:.0f})")
        for j, uso, w, n in consumo(cfg):
            tope = w >= 0.95 * lim["ahora"]
            lineas.append(f"  {j}: máximo {w:.0f} W y {uso:.0f} % de uso en {n} muestras" + (" -> SÍ llega al límite" if tope else ""))
    lineas.append("Juegos en ventana optimizados: " + ("sí" if ventanas() else "no"))
    return "\n".join(lineas)

