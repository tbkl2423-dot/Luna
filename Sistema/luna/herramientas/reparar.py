"""Solución de errores del diseño: compara lo que DEBERÍA estar (config/windows/diseno.json) con lo que hay
de verdad en Windows y arregla las diferencias.

Son los fallos que aparecieron al personalizar el escritorio (2026-12-07) y que antes se arreglaban a mano:
  - un mod de Windhawk que quedó desactivado, sin instalar o con ajustes viejos (p. ej. se canceló el permiso
    de administrador a la mitad);
  - widgets de MiSistema apagados, Rainmeter cerrado, o los skins de ejemplo (illustro) que reaparecen;
  - TranslucentTB cerrado, con ajustes distintos al diseño, o abierto pero sin engancharse al Explorador
    (su log dice "XAML Diagnostics initialization timed out"): la barra pierde la transparencia;
  - la barra no se oculta sola aunque el diseño lo pide (o al revés);
  - las animaciones de Windows no coinciden con el diseño;
  - la vigía detenida (sin ella la barra y el dock no se sincronizan y los paneles no se acomodan).
La IA no improvisa arreglos: cada problema tiene su arreglo programado aquí.
"""
import ctypes
import json
import os
import subprocess
from pathlib import Path

from . import diseno, norbanner, programas

CLI = Path(r"C:\Program Files\Windhawk\windhawk-cli.exe")


def _panel_pausado_por_juego(cfg):
    """El modo juego cerró Rainmeter a propósito (vigia_estado.json panel_pausado): no es una falla. Antes salía
    'Rainmeter está cerrado' y arreglarlo lo abría en plena partida (2026-12-09, con Fortnite)."""
    try:
        from .. import sensores
        f = sensores.carpeta(cfg) / "vigia_estado.json"
        return f.exists() and bool(json.loads(f.read_text(encoding="utf-8")).get("panel_pausado"))
    except (OSError, ValueError):
        return False


def _cli_json(*args):
    if not CLI.exists():
        return None
    r = subprocess.run([str(CLI), "--json", *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
    try:
        datos = json.loads(r.stdout)
    except ValueError:
        return None
    return datos.get("data") if datos.get("success") else None


def _rainmeter_activos():
    ini = Path(os.environ["APPDATA"]) / "Rainmeter" / "Rainmeter.ini"
    if not ini.exists():
        return {}
    activos, seccion = {}, None
    for linea in ini.read_text(encoding="utf-16", errors="replace").splitlines():
        if linea.startswith("[") and linea.endswith("]"):
            seccion = linea[1:-1]
        elif seccion and linea.startswith("Active="):
            activos[seccion] = linea[7:].strip() != "0"
    return activos


def _norbanner_reemplaza_barra():
    """Norbanner esconde la barra de Windows: esa barra TIENE que ocultarse sola. El diseño viejo no aplica."""
    try:
        if not norbanner.instalado() or not norbanner.RUTA.is_file():
            return False
        return bool((norbanner.leer().get("general") or {}).get("replaceTaskbar"))
    except (OSError, ValueError):
        return False


def _problema_ocultar(d):
    if _norbanner_reemplaza_barra():
        return None
    ocultar = bool((d.get("barra") or {}).get("ocultar"))
    if _barra_oculta() == ocultar:
        return None
    return {"clave": "ocultar", "texto": "La barra " + ("no se oculta sola aunque el diseño lo pide."
                                                        if ocultar else "se oculta sola y el diseño no lo pide.")}


def _barra_oculta():
    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("hWnd", ctypes.c_void_p), ("uCallbackMessage", ctypes.c_uint32),
                    ("uEdge", ctypes.c_uint32), ("rc", ctypes.c_long * 4), ("lParam", ctypes.c_ssize_t)]
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(abd)
    return bool(ctypes.windll.shell32.SHAppBarMessage(4, ctypes.byref(abd)) & 1)  # ABM_GETSTATE & ABS_AUTOHIDE


def _vigia_corriendo():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "@(Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
                        "Where-Object { $_.CommandLine -like '*luna vigia*' }).Count"],
                       capture_output=True, text=True, timeout=60)
    return r.stdout.strip() not in ("", "0")


def _mods_mal(d, cfg):
    """{mod: motivo} de los mods del diseño que no están como deberían, y los permitidos que sobran encendidos."""
    lista = _cli_json("mod", "list")
    if lista is None:
        return {}
    instalados = {m["id"]: m for m in lista.get("mods", [])}
    quiero = diseno.expandir(d)["windhawk"]["mods"]
    mal = {}
    for mod, datos in quiero.items():
        if mod not in instalados:
            mal[mod] = "no está instalado"
        elif not instalados[mod].get("enabled"):
            mal[mod] = "está desactivado"
        else:
            actuales = (_cli_json("mod", "settings", "get", mod) or {}).get("settings", {})
            distintos = [k for k, v in (datos.get("ajustes") or {}).items()
                         if str(actuales.get(k)).lower() != str(v).lower()]
            if distintos:
                mal[mod] = f"tiene ajustes distintos al diseño ({', '.join(distintos[:3])})"
    for mod, m in instalados.items():
        if m.get("enabled") and mod not in quiero and mod in cfg["windows"]["windhawk_mods_permitidos"]:
            mal[mod] = "está encendido pero ya no es parte del diseño"
    return mal


def _ttb_problema(d, cfg):
    """Por qué TranslucentTB, aunque esté abierto, no deja la barra como dice el diseño. None = bien."""
    exe = programas.exe(cfg, "translucenttb")
    if exe is None:
        return None
    try:
        actual = json.loads((exe.parent / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        actual = None
    if actual != diseno.ttb_settings(d["barra"]):
        return "TranslucentTB tiene ajustes distintos al diseño: la barra no tiene el efecto pedido."
    import psutil
    inicio = min((p.info["create_time"] for p in psutil.process_iter(["name", "create_time"])
                  if (p.info["name"] or "").lower() == "translucenttb.exe"), default=None)
    if inicio is None:
        return None
    # Solo el log del TranslucentTB que corre ahora (uno viejo de antes de reiniciarlo no cuenta).
    logs = sorted((f for f in Path(os.environ.get("TEMP", "")).joinpath("TranslucentTB").glob("*.log")
                   if f.stat().st_ctime >= inicio - 2), key=lambda f: f.stat().st_mtime)
    if logs:
        try:
            lineas = [l for l in logs[-1].read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        except OSError:
            lineas = []
        if lineas and "initialization timed out" in lineas[-1]:
            causa = ""
            if diseno.STYLERS_EXPLORADOR & set(diseno.expandir(d)["windhawk"]["mods"]):
                # 2026-12-09: reiniciarlo no sirve; un styler de Windhawk ya ocupa el enganche del Explorador.
                causa = (" Causa: un styler de Windhawk ya está enganchado al Explorador; solo pasa con "
                         "'maximizada' (lo demás lo pinta el Taskbar Styler). Quita 'maximizada' de la barra.")
            return ("TranslucentTB está abierto pero no se enganchó al Explorador (XAML Diagnostics timed out): "
                    "la barra se ve con fondo." + causa)
    return None


VIDRIO = "translucent-windows"
# 2026-12-08: con Lively + su reproductor (mpv) abiertos sale un recuadro de vidrio de ~160x28 px arriba a la
# izquierda, encima de todo; cerrándolos por completo se va (confirmado). Prueba: sacarlos del mod de vidrio.
SIN_VIDRIO = ("Lively.exe", "mpv.exe")


def _recuadro():
    """(texto, faltan) si Lively está instalado y el mod de vidrio todavía se le aplica. None = bien."""
    if not list(Path(os.environ.get("LOCALAPPDATA", "")).joinpath("Packages").glob("*LivelyWallpaper*")) and \
            not Path(os.environ.get("LOCALAPPDATA", ""), "Lively Wallpaper").exists():
        return None
    conf = (_cli_json("mod", "config", "get", VIDRIO) or {}).get("config")
    if not conf or conf.get("disabled"):
        return None
    excluidos = {x.lower() for x in (conf.get("exclude") or []) + (conf.get("excludeCustom") or [])}
    faltan = [e for e in SIN_VIDRIO if e.lower() not in excluidos]
    if not faltan:
        return None
    return (f"El mod de vidrio '{VIDRIO}' se aplica también a {', '.join(faltan)} (Lively y su video): es la causa "
            "probable del recuadro de vidrio arriba a la izquierda. Se arregla sacando solo esos programas del mod.", faltan)


def dialogos_trabados(exes=("norbanner.exe",)):
    """2026-12-18 ("se trabo el escritorio"): un aviso de Windows (#32770) que abrió Norbanner (p. ej. "Problema con
    el acceso directo" cuando Roblox se actualiza y mueve RobloxPlayerBeta.exe) deja su menú pegado en pantalla
    hasta que alguien contesta. [(hwnd, título, texto, {botón: hwnd})]."""
    if os.name != "nt":
        return []
    import ctypes
    import ctypes.wintypes as w
    u = ctypes.windll.user32
    salida = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    pids = set()
    for linea in salida.splitlines():
        partes = [p.strip('"') for p in linea.split('","')]
        if len(partes) > 1 and partes[0].lower() in exes and partes[1].isdigit():
            pids.add(int(partes[1]))
    hallados = []

    def texto(h):
        b = ctypes.create_unicode_buffer(2048)
        u.GetWindowTextW(h, b, 2048)
        return b.value

    def clase(h):
        b = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, b, 64)
        return b.value

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def ventana(h, _):
        pid = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) and clase(h) == "#32770":
            hijos = {"textos": [], "botones": {}}

            @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
            def hijo(c, _):
                t = texto(c)
                if t and clase(c) == "Button":
                    hijos["botones"][t.replace("&", "")] = c
                elif t and clase(c) == "Static":
                    hijos["textos"].append(t)
                return True
            u.EnumChildWindows(h, hijo, 0)
            if hijos["textos"] and 0 < len(hijos["botones"]) <= 3:  # un aviso (MessageBox), no una ventana de ajustes
                hallados.append((h, texto(h), " ".join(hijos["textos"]), hijos["botones"]))
        return True
    u.EnumWindows(ventana, 0)
    return hallados


_VISTOS = {}  # hwnd -> cuándo lo vio la vigía por primera vez


def vigilar_dialogos(gracia_s=30.0, ahora=None, exes=("norbanner.exe",)):
    """La vigía, cada vuelta (también jugando): un aviso de Norbanner que lleva `gracia_s` sin contestar (tiempo para
    que lo contestes tú) se cierra con No. Devuelve el texto de lo hecho o ''."""
    import time
    ahora = time.monotonic() if ahora is None else ahora
    abiertos = dialogos_trabados(exes)
    vivos = {d[0] for d in abiertos}
    for h in list(_VISTOS):
        if h not in vivos:
            del _VISTOS[h]
    viejos = [d for d in abiertos if ahora - _VISTOS.setdefault(d[0], ahora) >= gracia_s]
    return " ".join(cerrar_dialogos(exes, viejos)) if viejos else ""


def cerrar_dialogos(exes=("norbanner.exe",), dialogos=None):
    """Contesta cada aviso con la opción que NO borra ni cambia nada (No / Cancelar / Aceptar)."""
    import ctypes
    u = ctypes.windll.user32
    log = []
    for h, titulo, texto, botones in (dialogos if dialogos is not None else dialogos_trabados(exes)):
        boton = next((botones[b] for b in ("No", "Cancelar", "Cancel", "Aceptar", "OK") if b in botones), None)
        if boton:
            u.SendMessageW(boton, 0x00F5, 0, 0)  # BM_CLICK
        else:
            u.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
        log.append(f"Cerré el aviso «{titulo}» ({texto[:120]}) sin borrar nada.")
    return log


def diagnosticar(cfg):
    """Lista de {clave, texto} con lo que no cuadra. Vacía = todo bien."""
    d = diseno.actual()
    problemas = []
    try:
        for _, titulo, texto, _ in dialogos_trabados():
            problemas.append({"clave": "dialogo_trabado", "texto": f"El escritorio está trabado por un aviso de "
                                                                   f"Windows sin contestar: «{titulo}»: {texto[:160]}"})
    except Exception as ex:  # noqa: BLE001
        print(f"  [reparar] no pude revisar avisos abiertos: {ex}")
    error = diseno.validar(d, cfg)
    if error:
        problemas.append({"clave": "diseno_invalido", "texto": f"El diseño guardado tiene un error: {error}"})
        return problemas  # sin un diseño válido no hay contra qué comparar

    for mod, motivo in _mods_mal(d, cfg).items():
        problemas.append({"clave": "windhawk", "texto": f"Mod de Windhawk '{mod}' {motivo}."})

    if d.get("widgets"):
        if not programas.corriendo("Rainmeter.exe") and not _panel_pausado_por_juego(cfg):
            problemas.append({"clave": "widgets", "texto": "Rainmeter está cerrado: no se ven los widgets."})
        else:
            activos = _rainmeter_activos()
            for w in d["widgets"]:
                ids = [w["id"]] + ([f"{w['id']}_botones"] if diseno._capa_botones(w) else [])
                for i in ids:
                    if not activos.get(f"MiSistema\\{i}"):
                        problemas.append({"clave": "widgets", "texto": f"El widget '{i}' está apagado."})
                # Skin escrito por una versión vieja de MiSistema (p. ej. sin los íconos de programas ni el de red,
                # 2026-12-08): se regenera con el código actual.
                ini = diseno._carpeta_skins() / "MiSistema" / w["id"] / f"{w['id']}.ini"
                try:
                    viejo = ini.read_text(encoding="utf-16")
                except OSError:
                    viejo = None
                if viejo is not None and viejo != diseno.skin_ini(w):
                    problemas.append({"clave": "widgets", "texto": f"El widget '{w['id']}' es de una versión vieja de "
                                                                    "MiSistema: hay que regenerarlo."})
    activos = _rainmeter_activos()
    sobran = [s for s, a in activos.items() if a and s.lower().startswith("illustro\\")]
    if sobran:
        problemas.append({"clave": "illustro", "texto": f"Skins de ejemplo de Rainmeter encendidos: {', '.join(sobran)}."})

    if "translucenttb" in diseno.faltan_programas(d) and programas.instalado(cfg, "translucenttb") \
            and not programas.corriendo("TranslucentTB.exe"):
        problemas.append({"clave": "barra", "texto": "TranslucentTB está cerrado: la barra perdió su efecto."})
    elif "translucenttb" in diseno.faltan_programas(d) and programas.instalado(cfg, "translucenttb"):
        texto = _ttb_problema(d, cfg)
        if texto:
            problemas.append({"clave": "barra", "texto": texto})

    if diseno.barra_por_styler(d) and programas.corriendo("TranslucentTB.exe"):
        problemas.append({"clave": "barra", "texto": "TranslucentTB sigue abierto aunque la transparencia la hace "
                                                     "Windhawk: los dos pelean por la barra."})
    if "translucenttb" not in diseno.faltan_programas(d) and programas.instalado(cfg, "translucenttb"):
        # 2026-12-09 (usuario: "la barra es transparente, desinstala TranslucentTB"): Windhawk la pinta; sobra.
        problemas.append({"clave": "sobra_ttb", "texto": "TranslucentTB está instalado pero ya no hace falta (la "
                                                         "barra la pinta Windhawk): se puede desinstalar."})

    sin_bloqueo = diseno.xaml_sin_bloquear()
    restos = Path(os.environ.get("TEMP", "")) / "TranslucentTB"
    if sin_bloqueo or (restos.exists() and not programas.instalado(cfg, "translucenttb")):
        # 2026-12-09: "Windows 11 Taskbar Styler - Windhawk: ... TranslucentTB\ExplorerTAP.dll ... Do you want to
        # block it?" salía cada rato. Arreglo: esos mods en "block" + borrar los restos de TranslucentTB en TEMP.
        problemas.append({"clave": "aviso_xaml", "texto": "Windhawk pregunta a cada rato si bloquea a otro programa "
                          "(XAML diagnostics)" + (f": {', '.join(sin_bloqueo)} en 'preguntar'" if sin_bloqueo else "")
                          + (" y quedan restos de TranslucentTB" if restos.exists() else "") + "."})

    aviso_ocultar = _problema_ocultar(d)
    if aviso_ocultar:
        problemas.append(aviso_ocultar)

    if d.get("animaciones") is not None and diseno._animaciones_actuales() != d["animaciones"]:
        problemas.append({"clave": "animaciones", "texto": "Las animaciones de Windows no coinciden con el diseño."})

    try:  # Norbanner: el widget claude le hace leer ~/.claude (p. ej. el tema "Cyber" que trae de fábrica)
        if norbanner.RUTA.is_file():
            nb = norbanner.leer()
            donde = norbanner.con_claude(nb)
            if donde:
                problemas.append({"clave": "norbanner", "texto": "Norbanner tiene el widget de Claude (lee tu carpeta "
                                                                 f".claude) en: {', '.join(donde)}."})
            from . import fondo
            if fondo.tapado(nb):  # 2026-12-15: Lively ponía el video y Norbanner lo tapaba con su propio fondo
                problemas.append({"clave": "fondo_tapado", "texto": "Lively reproduce tu fondo de video, pero "
                                                                    "Norbanner dibuja su propio fondo encima: no se ve."})
            from . import widgets_luna
            encima = widgets_luna.encimados(nb)
            if encima:  # 2026-12-16: la barra apareció abajo, el área bajó a 1018 px y Sistema tapó a Hábitos
                problemas.append({"clave": "widgets_encimados", "texto": encima})
            colores = fondo.colores_de_pantalla(nb)
            if colores:  # 2026-12-16: los colores salían de la pantalla (y los widgets parpadeaban cada 10 s)
                problemas.append({"clave": "colores_fondo", "texto": colores})
            video = fondo.perdido()
            if video:  # 2026-12-15: reiniciar el Explorador cerró el reproductor de Lively
                problemas.append({"clave": "fondo_perdido", "texto": video})
            hueco = norbanner.corriendo() and norbanner.hueco_pantalla(nb)
            if hueco:  # 2026-12-15: "la pantalla completa no me da pantalla completa"
                problemas.append({"clave": "hueco_pantalla", "texto": hueco})
            parche = norbanner.sin_parche(nb)
            if parche:
                problemas.append({"clave": "norbanner_parche", "texto": parche})
            cambio = norbanner.cambiados(nb)  # los ajustes fijos valen en todos los escritorios
            if cambio:
                problemas.append({"clave": "norbanner", "texto": "Norbanner ya no está como Luna lo dejó: "
                                                                 f"cambió {norbanner.nombres(cambio)}."})
    except Exception as ex:
        print(f"  [reparar] no pude revisar Norbanner: {ex}")

    if not _vigia_corriendo():
        problemas.append({"clave": "vigia", "texto": "La vigía de MiSistema está detenida (sincroniza barra, dock y paneles)."})
    try:
        r = _recuadro()
        if r:
            problemas.append({"clave": "recuadro", "texto": r[0]})
    except Exception as ex:
        print(f"  [reparar] no pude revisar el mod de vidrio para Lively: {ex}")
    return problemas


def reparar(cfg, claves):
    """Arregla los problemas de esas claves. Devuelve el texto de lo hecho."""
    d = diseno.actual()
    claves = set(claves)
    log = []
    if "dialogo_trabado" in claves:  # primero: mientras el aviso esté abierto, Norbanner no responde
        log += cerrar_dialogos()
    if "windhawk" in claves:
        mal = _mods_mal(d, cfg)
        quiero = diseno.expandir(d)["windhawk"]["mods"]
        # "Como estaba antes" = lo que está bien; lo que falla se trata como nuevo (instalar + activar + ajustes)
        # y lo que sobra encendido se desactiva. Un solo permiso de administrador.
        previo = {"windhawk": {"mods": {m: v for m, v in quiero.items() if m not in mal}}}
        previo["windhawk"]["mods"].update({m: {} for m, motivo in mal.items() if m not in quiero})
        log += diseno._aplicar_windhawk({"windhawk": {"mods": quiero}}, previo, cfg)
    if "widgets" in claves:
        log += diseno._aplicar_widgets(d, cfg)
    if "illustro" in claves or "widgets" in claves:
        for s, a in _rainmeter_activos().items():
            if a and s.lower().startswith("illustro\\"):
                diseno.bang(cfg, "!DeactivateConfig", s)
                log.append(f"Apagado el skin de ejemplo {s}")
    if "barra" in claves:
        if diseno.barra_por_styler(d):
            log += diseno._aplicar_barra(d, cfg)
        else:
            log += diseno._aplicar_barra_ttb(d, cfg, reiniciar=True)
            log.append("TranslucentTB reiniciado para que vuelva a engancharse a la barra.")
    if "norbanner" in claves:
        nb = norbanner.leer()
        if norbanner.con_claude(nb):
            log.append("Norbanner: quité el widget de Claude (ya no lee tu carpeta .claude).")
        if cambio := norbanner.cambiados(nb):
            log.append(f"Norbanner: volví a poner {norbanner.nombres(cambio)} como Luna lo dejó.")
        norbanner.guardar(norbanner.sostener(nb))
    if "fondo_tapado" in claves:
        from . import fondo
        log.append(fondo.destapar(cfg))
    if "widgets_encimados" in claves:
        from . import widgets_luna
        log.append(widgets_luna.desencimar(cfg))
    if "colores_fondo" in claves:
        from . import fondo
        log.append(fondo.colores_del_fondo(cfg))
    if "hueco_pantalla" in claves:
        log.append(norbanner.quitar_hueco())
        from . import fondo
        if fondo.perdido():  # reiniciar el Explorador cierra el video de Lively: se vuelve a poner
            log.append(fondo.volver_a_poner(cfg))
    if "fondo_perdido" in claves:
        from . import fondo
        if fondo.perdido():
            log.append(fondo.volver_a_poner(cfg))
    if "norbanner_parche" in claves:
        log.append(norbanner.poner_parche())
    if "ocultar" in claves:
        if _norbanner_reemplaza_barra():
            log.append("Norbanner reemplaza la barra: la de Windows se queda oculta sola.")
        else:
            diseno._ocultar_barra(bool((d.get("barra") or {}).get("ocultar")))
            log.append("Barra: ocultar automáticamente corregido.")
    if "animaciones" in claves:
        log += diseno._aplicar_animaciones(d, {})
    if "vigia" in claves:
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Start-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName Vigia"], capture_output=True, timeout=60)
        log.append("Vigía reiniciada.")
    if "recuadro" in claves:
        r = _recuadro()
        if r:
            from .sistema import bitacora, como_admin, datos_ps
            conf = (_cli_json("mod", "config", "get", VIDRIO) or {}).get("config") or {}
            antes = conf.get("excludeCustom") or []
            nuevos = list(dict.fromkeys(antes + r[1]))
            cli = programas.exe(cfg, "windhawk_cli") or CLI
            texto, _ = como_admin(datos_ps({"cli": str(cli), "mod": VIDRIO, "excluir": nuevos}) +
                                  "& $datos.cli mod config set $datos.mod excludeCustom @($datos.excluir)\n"
                                  "\"Sin vidrio: $($datos.excluir -join ', ')\"")
            bitacora("excluir_vidrio", "aplicado", {"mod": VIDRIO, "excludeCustom": nuevos}, {"excludeCustom": antes},
                     texto, origen="reparar")
            log.append((texto or "").strip() or f"Sin vidrio: {', '.join(nuevos)}")
            log.append("Cierra y vuelve a abrir Lively (con su video) para que tome el cambio.")
    if "sobra_ttb" in claves:  # nunca automático: borra un programa (el centinela solo lo avisa)
        from .sistema import bitacora
        texto = programas.desinstalar(cfg, {"programa": "translucenttb"})
        bitacora("desinstalar_programa", "aplicado", {"programa": "translucenttb"}, None, texto, origen="reparar")
        log.append(texto)
    if "aviso_xaml" in claves:  # pide administrador (windhawk-cli): el centinela lo avisa, no lo hace solo
        from .sistema import bitacora, como_admin, datos_ps
        mods = diseno.xaml_sin_bloquear()
        if mods:
            cli = programas.exe(cfg, "windhawk_cli") or CLI
            texto, _ = como_admin(datos_ps({"cli": str(cli), "mods": mods}) +
                                  "foreach ($m in $datos.mods) { & $datos.cli mod settings set $m "
                                  f"{diseno.AJUSTE_XAML}=block; \"$m -> block\" }}\n")
            bitacora("bloquear_xaml", "aplicado", {"mods": mods, diseno.AJUSTE_XAML: "block"},
                     {diseno.AJUSTE_XAML: "alert"}, texto, origen="reparar")
            log.append((texto or "").strip() or f"Windhawk ya no pregunta: {', '.join(mods)} en block.")
        restos = Path(os.environ.get("TEMP", "")) / "TranslucentTB"
        if restos.exists() and not programas.instalado(cfg, "translucenttb"):
            import shutil
            shutil.rmtree(restos, ignore_errors=True)  # si un DLL sigue cargado, se queda; el resto se borra
            log.append("Restos de TranslucentTB borrados de TEMP." if not restos.exists()
                       else "Restos de TranslucentTB: quedó algo en uso; se borra al reiniciar.")
    if "diseno_invalido" in claves:
        log.append("El diseño guardado tiene un error: pídeme el diseño de nuevo (o deshaz el último cambio).")
    quedan = [p["texto"] for p in diagnosticar(cfg) if p["clave"] in claves]
    log.append("Revisado otra vez: " + ("todo bien." if not quedan else "sigue fallando: " + " ".join(quedan)))
    return "\n".join(log)
