"""Limpieza con IA, SIEMPRE con tu aprobación:

- programas(): lo que hay instalado de verdad (registro de desinstalación + apps de la tienda).
- limpiar_programas(): la IA revisa lo instalado (y la memoria: tus proyectos) y clasifica cada programa en
  juego / streaming / necesario / sobra. Solo se ofrecen los "sobra", uno por uno. Red de seguridad en CÓDIGO:
  los de windows.programas_protegidos (Python, Ollama, drivers, runtimes...) nunca se ofrecen, diga lo que diga la IA.
- limpiar_restos(): carpetas en AppData / ProgramData / Archivos de programa que no pertenecen a nada instalado,
  ni en uso, ni tocadas en 30 días. La IA las revisa; las que marca como resto se mandan a la PAPELERA (restaurables).
Todo queda en la bitácora.
"""
from datetime import datetime
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Literal

import psutil
from pydantic import BaseModel, Field

from . import memoria, nucleo
from .herramientas.sistema import bitacora, como_admin, datos_ps, ps
from .consola import entrada  # input() que no truena sin terminal

PROGRAMAS_PS = r"""
$k = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
     'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
$w = @(Get-ItemProperty $k -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -and -not $_.SystemComponent -and -not $_.ParentKeyName } |
  ForEach-Object { [pscustomobject]@{ tipo = 'programa'; nombre = $_.DisplayName.Trim(); editor = "$($_.Publisher)";
    ubicacion = "$($_.InstallLocation)"; desinstalar = "$($_.UninstallString)"; silencioso = "$($_.QuietUninstallString)" } })
$a = @(Get-AppxPackage | Where-Object { -not $_.IsFramework -and $_.SignatureKind -ne 'System' -and -not $_.NonRemovable } |
  ForEach-Object { [pscustomobject]@{ tipo = 'app'; nombre = $_.Name; editor = "$($_.Publisher)"; ubicacion = "$($_.InstallLocation)";
    desinstalar = $_.PackageFullName; silencioso = '' } })
ConvertTo-Json -InputObject @($w + $a) -Depth 3 -Compress | Set-Content -Encoding utf8 $SalidaJson
"""


def programas():
    _, datos = ps(PROGRAMAS_PS)
    vistos, r = set(), []
    for p in datos or []:
        if p["nombre"].lower() not in vistos:
            vistos.add(p["nombre"].lower())
            r.append(p)
    return r


# Lo que instala Luna (2026-12-22, N8: en una PC nueva la IA propuso quitar Node.js y Moon, recién instalados). Va en
# código para que valga también con un config.json de antes.
DE_LUNA = ("node.js", "qwen code", "pawnio", "librehardwaremonitor", "libre hardware monitor", "fancontrol", "fan control",
           "openrgb", "presentmon", "norbanner", "ollama", "intel driver", "intel® driver", "dell command",
           "lenovo system update", "hp support assistant")
NOMBRES_DE_LUNA = {"moon", "luna"}  # exactos: "moon" también está en Moonlight


def de_luna(nombre, texto="", cfg=None):
    from . import rutas
    nombre, texto = (nombre or "").strip().lower(), f"{nombre} {texto}".lower()
    if nombre in NOMBRES_DE_LUNA or any(x in texto for x in DE_LUNA) or f"{rutas.BASE}\\".lower() in texto:
        return True
    usos = ((cfg or {}).get("uso_equipo") or {})
    return "obs studio" in texto and isinstance(usos, dict) and "stream" in (usos.get("usos") or [])


def protegido(p, cfg):
    texto = f"{p['nombre']} {p['editor']}".lower()
    return de_luna(p["nombre"], p.get("ubicacion") or "", cfg) or any(x in texto for x in cfg["windows"]["programas_protegidos"]["contiene"])


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# ---------------- Programas ----------------

class Item(BaseModel):
    n: int
    categoria: Literal["juego", "streaming", "necesario", "sobra"]
    motivo: str = Field(max_length=160)


class Clasificacion(BaseModel):
    items: list[Item]


_NO_QUITAR_POR_USO = (("creacion", "de Adobe"), ("oficina", "de oficina"), ("programacion", "de programación"))


def uso_del_usuario(cfg):
    """(texto del uso, ", aunque sea de ...") para la IA que revisa programas. Primero lo que el usuario eligió al
    instalar (cfg["uso_equipo"]["usos"]); si no, la nota de windows.uso_equipo; si no, jugar y stream (lo de siempre).
    2026-12-20: el instalador guardaba la respuesta pero la limpieza leía otra clave, y a alguien de oficina le habría
    propuesto quitar sus programas de oficina."""
    elegido = cfg.get("uso_equipo")
    usos = set(elegido.get("usos") or []) if isinstance(elegido, dict) else set()
    if usos:
        from .primer_arranque import texto_usos
        texto = f"El usuario usa este equipo para: {texto_usos(usos)}."
        otros = [nombre for clave, nombre in _NO_QUITAR_POR_USO if clave not in usos]
    else:  # como era antes: la nota del usuario, o jugar y stream
        texto = cfg.get("windows", {}).get("uso_equipo") or "Quiere el equipo para JUGAR y HACER STREAMS."
        otros = [nombre for _, nombre in _NO_QUITAR_POR_USO]
    if not otros:
        return texto, ""
    return texto, ", aunque sea " + (f"{', '.join(otros[:-1])} o {otros[-1]}" if len(otros) > 1 else otros[0])


def clasificar(cfg, progs, lote=25, usos=None):
    """{indice: (categoria, motivo)}. Lo protegido o lo que la IA no clasifica queda como 'necesario'.
    usos = {indice: texto de uso medido} (uso.py): la IA decide con lo que de verdad se usa."""
    usos = usos or {}
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    recuerdos = memoria.contexto("programas que uso proyectos escuela trabajo stream juegos", cfg)[:900]
    r = {}
    try:
        for ini in range(0, len(progs), lote):
            parte = progs[ini:ini + lote]
            lista = "\n".join(f"{ini + i}. {p['nombre']} ({p['editor'] or 'sin editor'}; {p['tipo']})"
                              + (f" || USO: {usos[ini + i]}" if ini + i in usos else "") for i, p in enumerate(parte))
            uso_equipo, aunque = uso_del_usuario(cfg)
            prompt = (f"Revisa estos programas INSTALADOS en la PC del usuario. {uso_equipo} Hay que quitar lo que no sirve "
                      f"para eso{aunque}.\n"
                      "Tras 'USO:' va lo que se MIDIÓ en esta PC (historial de Windows + vigía): úsalo, no supongas. Lo que "
                      "lleva mucho sin usarse o no tiene uso y no es de juegos/stream/drivers/Windows, sobra. Lo que se usa a "
                      "diario (navegador, chat) no sobra aunque no sea de juegos.\n"
                      "Clasifica cada uno:\n- juego: un juego o su launcher/tienda (Steam, Epic...).\n"
                      "- streaming: para transmitir o comunicarse al jugar (OBS, Discord, micrófono, audio...).\n"
                      "- necesario: lo usa Windows, un driver, un periférico, un runtime (Visual C++, .NET, DirectX) o "
                      "MiSistema (Python, Ollama, Claude, Git).\n- sobra: no sirve para nada de lo anterior.\n"
                      "Si de verdad dudas, es 'necesario'. motivo: una frase corta que diga el uso medido; si hay "
                      "'INVESTIGADO EN INTERNET', di también QUÉ ES y para qué sirve según eso.\n"
                      + (f"\nLo que sabes del usuario (memoria; si choca con lo de arriba, manda lo de arriba):\n{recuerdos}\n"
                         if recuerdos else "")
                      + f"\nProgramas:\n{lista}\n\nResponde con un item por cada número de la lista.")
            c = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Clasificacion, temperatura=0)
            for it in c.items:
                if ini <= it.n < ini + len(parte):
                    r[it.n] = (it.categoria, it.motivo)
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    for i, p in enumerate(progs):
        if protegido(p, cfg):
            r[i] = ("necesario", "protegido: lo necesita Windows, un driver o MiSistema")
        r.setdefault(i, ("necesario", "la IA no lo clasificó; no se toca"))
    return r


def desinstalar(p):
    if p["tipo"] == "app":
        texto, _ = ps(datos_ps(p["desinstalar"]) + "Remove-AppxPackage -Package $datos; 'Quitada.'")
        return texto
    cadena = p["silencioso"] or p["desinstalar"]
    if not cadena:
        return "No tiene desinstalador registrado; no hice nada."
    # El desinstalador del propio programa (puede abrir su ventana o pedir UAC: es el normal de Windows).
    r = subprocess.run(cadena, shell=True, timeout=1800)
    return f"Desinstalador terminó con código {r.returncode}."


def limpiar_programas(cfg, preguntar=entrada):
    sobran, grupos = sobrantes(cfg)
    for cat in ("juego", "streaming", "necesario"):
        print(f"\n{cat.upper()} ({len(grupos.get(cat, []))}): " + ", ".join(grupos.get(cat, [])))
    return _proponer_sobrantes(cfg, sobran, preguntar)


def sobrantes(cfg):
    """[(programa, motivo, uso)] que la IA (con reglas en código encima) dice que sobran, y {categoría: [nombres]}.
    Solo lee: lo usa limpiar_programas (pregunta) y el primer arranque (lo deja para aprobar al final)."""
    print("  [limpieza] revisando lo instalado...")
    progs = programas()
    from . import uso
    hist, reg = uso.historial_windows(), uso.registrado(cfg)
    medidos = {i: uso.uso_de(p, hist, reg) for i, p in enumerate(progs)}
    usos = {i: uso.texto_uso(u) for i, u in medidos.items()}
    print(f"  [limpieza] {len(progs)} programas y apps; uso medido con {len(hist)} entradas del historial de Windows y "
          f"{len(reg)} programas vistos por la vigía. La IA los clasifica...")
    clas = clasificar(cfg, progs, usos=usos)
    # Reglas en CÓDIGO sobre lo que diga la IA (2026-12-07 propuso quitar Counter-Strike 2 y lo usado hoy):
    rutas_juego = [r.lower() for r in cfg["vigia"]["rutas_juego"]] + ["steamapps", "epic games", "elamigos", "\\games\\"]
    for i, p in enumerate(progs):
        u, ubic = medidos[i], (p.get("ubicacion") or "").lower()
        if ubic and any(r in ubic for r in rutas_juego):
            clas[i] = ("juego", "está en una carpeta de juegos")
        elif (motivo := _conservar(p, cfg)):
            clas[i] = ("necesario", motivo)
        # 90 días: uTorrent (59 días) y WinRAR (50) SÍ los usa; se abren por archivos/enlaces y casi no dejan historial.
        elif clas[i][0] == "sobra" and (u["veces"] or u["foco_min"]) and u["ultima"] and \
                (datetime.now() - u["ultima"]).days <= 90:
            clas[i] = ("necesario", f"lo usas: {usos[i]}")
    clas = investigar(cfg, progs, clas, usos)
    grupos = {}
    for i, (cat, _) in clas.items():
        grupos.setdefault(cat, []).append(progs[i]["nombre"])
    return [(progs[i], m, usos[i]) for i, (cat, m) in sorted(clas.items()) if cat == "sobra"], grupos


def _proponer_sobrantes(cfg, sobran, preguntar):
    if not sobran:
        return "\nLa IA no encontró programas que sobren."
    print(f"\nSOBRAN según la IA ({len(sobran)}). Te pregunto uno por uno:")
    hechos = []
    for p, motivo, u in sobran:
        aviso = " OJO: es app de la tienda y este Windows LTSC no tiene Store; quitarla no tiene vuelta." if p["tipo"] == "app" else ""
        if preguntar(f"\n¿Desinstalar {p['nombre']}? [{u}] ({motivo}){aviso} (s/N): ").strip().lower() != "s":
            bitacora("desinstalar", "cancelado", {"programa": p["nombre"]}, None, motivo, origen="limpieza")
            continue
        try:
            res = desinstalar(p)
            bitacora("desinstalar", "aplicado", {"programa": p["nombre"]}, p, res, origen="limpieza")
            hechos.append(p["nombre"])
            print(f"  {res}")
            print(limpiar_archivos_de(cfg, p, preguntar))
        except Exception as e:
            bitacora("desinstalar", "falló", {"programa": p["nombre"]}, p, f"{type(e).__name__}: {e}", origen="limpieza")
            print(f"  Falló: {e}")
    return f"\nDesinstalados: {', '.join(hechos) or 'ninguno'}." + (" `luna limpiar-restos` busca más restos viejos." if hechos else "")


def _conservar(p, cfg):
    """Motivo si el USUARIO dijo que lo conserva (windows.programas_conservar), si no ""."""
    nombre = p["nombre"].lower()
    return next((f"lo dijiste: {m}" for k, m in cfg["windows"].get("programas_conservar", {}).items()
                 if k != "nota" and k in nombre), "")


def investigar(cfg, progs, clas, usos):
    """Lo que la IA marcó 'sobra' lo INVESTIGA en internet (qué es y para qué sirve) y lo vuelve a decidir con eso.
    Sin internet, no se propone (mejor no quitar algo desconocido)."""
    from . import web
    sobra = [i for i, (c, _) in clas.items() if c == "sobra"]
    if not sobra:
        return clas
    print(f"  [limpieza] la IA investiga en internet {len(sobra)} programa(s) antes de proponerlos...")
    info = {}
    for i in sobra:
        p = progs[i]
        try:
            r = web.buscar(f"{p['nombre'].split('_')[0]} {p['editor'][:40]} qué es para qué sirve", cfg)
        except Exception:
            r = ""
        info[i] = r[:700]
        print(f"    - {p['nombre']}: {'encontrado' if r else 'sin resultados'}")
    con_info = [i for i in sobra if info[i]]
    sub = [progs[i] for i in con_info]
    sub_usos = {k: f"{usos[i]} || INVESTIGADO EN INTERNET: {info[i]}" for k, i in enumerate(con_info)}
    nueva = clasificar(cfg, sub, usos=sub_usos) if sub else {}
    for k, i in enumerate(con_info):
        cat, m = nueva.get(k, ("necesario", "no se pudo decidir"))
        clas[i] = (cat, m)
    for i in sobra:
        if not info[i]:
            clas[i] = ("necesario", "no encontré qué es en internet; no se toca")
    return clas


def archivos_de(p):
    """Carpetas que dejó ESE programa: su carpeta de instalación y las de AppData/ProgramData con su nombre.
    [(ruta, mb, admin)]. Nunca carpetas de sistema (SISTEMA) ni las que usan procesos que corren."""
    from . import uso
    ubic, claves = uso._claves(p)
    claves = [c for c in claves if c and len(c) >= 4 and c not in SISTEMA]
    en_uso = _en_uso_rutas()
    r, vistos = [], set()
    candidatos = [(Path(ubic), True)] if ubic and Path(ubic).is_dir() else []
    for raiz, admin in _raices():
        try:
            candidatos += [(c, admin) for c in raiz.iterdir() if c.is_dir() and _norm(c.name) in claves]
        except OSError:
            continue
    for c, admin in candidatos:
        k = str(c).lower()
        if k in vistos or _norm(c.name) in SISTEMA or len(c.parts) < 3 or any(x.startswith(k + "\\") for x in en_uso):
            continue
        vistos.add(k)
        r.append((str(c), _medir(c)[0], admin or str(c).lower().startswith(os.environ.get("ProgramFiles", "c:\\program files").lower())))
    return r


def limpiar_archivos_de(cfg, p, preguntar=entrada):
    arch = archivos_de(p)
    if not arch:
        return "  No dejó carpetas."
    print(f"  Dejó {len(arch)} carpeta(s):")
    for ruta, mb, _ in arch:
        print(f"    - {ruta} ({mb} MB)")
    if preguntar("  ¿Mandarlas a la Papelera? (s/N): ").strip().lower() != "s":
        return "  Las dejé."
    hechas = []
    for admin in (False, True):
        rutas = [x[0] for x in arch if x[2] == admin]
        if rutas:
            hechas.append(a_papelera(rutas, admin))
    bitacora("archivos_programa", "aplicado", {"programa": p["nombre"], "rutas": [x[0] for x in arch]}, None,
             " ".join(map(str, hechas)), origen="limpieza")
    return f"  A la Papelera ({sum(x[1] for x in arch)} MB). Si algo faltara, se restaura desde la Papelera."


# ---------------- Restos de programas que ya no existen ----------------

# Carpetas de Windows y de drivers que nunca son "restos" aunque no haya un programa con ese nombre.
SISTEMA = ("microsoft", "windows", "packages", "temp", "programs", "packagecache", "commonfiles", "internetexplorer",
           "modifiablewindowsapps", "referenceassemblies", "msbuild", "dotnet", "crashdumps", "d3dscache", "connecteddevicesplatform",
           "comms", "peerdistrepub", "ssh", "regid", "usoshared", "usoprivate", "nvidia", "amd", "ati", "intel", "realtek",
           "msi", "python", "pip", "ollama", "misistema", "luna", "desktop", "virtualstore", "history", "publisher", "fontcache",
           "iconcache", "gamedvr", "steam", "epic", "uwp", "applicationdata", "softwaredistribution", "ssh", "elevateddiagnostics",
           "placeholdertilelogofolder", "sentry", "crashpad", "mozilla", "google", "nuget", "npm", "pnpm", "yarn", "gradle", "jetbrains",
           "uninstallinformation", "installshield", "common", "whesvc", "toastnotificationmanagercompat", "speech", "cache",
           # 2026-12-20: componentes que comparten muchas apps (CEF lo usan Discord, Brave, Epic...): nunca son resto.
           "cef", "chromium", "electron", "webview", "vcredist", "directx", "java", "nodejs", "openal", "physx")
# "MinecraftInstaller" es de Minecraft aunque el instalado se llame "Minecraft Launcher": se compara sin estas colas.
COLAS = ("installer", "install", "setup", "updater", "update", "launcher", "helper", "crashhandler", "service",
         "bootstrapper", "data", "cache", "x64", "x86")


def _raiz_nombre(n):
    for cola in COLAS:
        if n.endswith(cola) and len(n) - len(cola) >= 4:
            return n[:-len(cola)]
    return n


def _raices():
    e = os.environ
    usuario = [e.get("APPDATA"), e.get("LOCALAPPDATA"), os.path.join(e.get("LOCALAPPDATA", ""), "Programs"),
               os.path.join(e.get("USERPROFILE", ""), "AppData", "LocalLow")]
    admin = [e.get("ProgramData"), e.get("ProgramFiles"), e.get("ProgramFiles(x86)")]
    return [(Path(r), False) for r in usuario if r] + [(Path(r), True) for r in admin if r]


def _en_uso_rutas():
    """Rutas de procesos corriendo, servicios y carpetas del PATH (herramientas como ffmpeg o node no se
    registran como instaladas pero sí se usan)."""
    rutas = []
    for p in psutil.process_iter(["exe"]):
        if p.info["exe"]:
            rutas.append(p.info["exe"].lower())
    rutas += [x.lower().rstrip("\\") + "\\" for x in os.environ.get("PATH", "").split(";") if x]
    texto, datos = ps("ConvertTo-Json -InputObject @(Get-CimInstance Win32_Service | ForEach-Object { \"$($_.PathName)\" }) "
                      "-Compress | Set-Content -Encoding utf8 $SalidaJson")
    rutas += [str(x).lower().strip('"') for x in datos or []]
    _, drv = ps("ConvertTo-Json -InputObject @(Get-CimInstance Win32_SystemDriver | ForEach-Object { \"$($_.PathName)\" }) "
                "-Compress | Set-Content -Encoding utf8 $SalidaJson")
    rutas += [str(x).lower().strip('"') for x in drv or []]  # drivers (luces RGB, periféricos) también cuentan
    return rutas


def _medir(carpeta, limite=5000):
    """(MB, días desde el último cambio, completo). Recorre como mucho `limite` archivos."""
    total, ultimo, n = 0, 0.0, 0
    for raiz, _, archivos in os.walk(carpeta, onerror=lambda e: None):
        for a in archivos:
            try:
                st = os.stat(os.path.join(raiz, a))
            except OSError:
                continue
            total += st.st_size
            ultimo = max(ultimo, st.st_mtime)
            n += 1
            if n >= limite:
                return round(total / 2 ** 20), (time.time() - ultimo) / 86400, False
    try:
        ultimo = max(ultimo, os.stat(carpeta).st_mtime)
    except OSError:
        pass
    return round(total / 2 ** 20), (time.time() - ultimo) / 86400 if ultimo else 9999, True


def candidatos_restos(progs, dias_sin_uso=30, cfg=None):
    """Carpetas que NO coinciden con nada instalado, ni en uso, ni tocadas en `dias_sin_uso` días. Solo lee."""
    nombres = [_norm(x) for p in progs for x in (p["nombre"], p["editor"], Path(p["ubicacion"]).name if p["ubicacion"] else "")]
    en_uso = _en_uso_rutas()
    # Nombres de los programas corriendo ahora (p. ej. claude.exe protege Claude, Claude-3p, Claude-Data).
    nombres += [_norm(Path(r).stem) for r in en_uso if r.endswith(".exe")]
    # Lo que el USUARIO dijo que conserva (y sus ayudantes: BitTorrentHelper es de uTorrent Web) nunca es resto.
    nombres += [_norm(k) for k in ((cfg or {}).get("windows", {}).get("programas_conservar", {})) if k != "nota"]
    # Carpetas que ya se intentó mover y estaban EN USO por un servicio o driver (aprendido): no se vuelven a proponer.
    en_uso_aprendido = [x.lower() for x in (cfg or {}).get("windows", {}).get("restos_en_uso", [])]
    nombres = [x for x in nombres if len(x) >= 3]
    ubicaciones = [p["ubicacion"].lower().rstrip("\\") for p in progs if p["ubicacion"]]
    r = []
    for raiz, admin in _raices():
        if not raiz.is_dir():
            continue
        for c in raiz.iterdir():
            try:
                # Fuera enlaces y junctions: Windows tiene "Menú Inicio", "Documentos", "Historial"... que apuntan a
                # carpetas reales del sistema. Nunca son restos.
                if not c.is_dir() or c.is_symlink() or os.lstat(c).st_file_attributes & 0x400:  # REPARSE_POINT
                    continue
            except (OSError, AttributeError):
                continue
            n, ruta = _norm(c.name), str(c).lower()
            if len(n) < 3 or any(n.startswith(s) for s in SISTEMA) or ruta in en_uso_aprendido:
                continue
            raiz_n = _raiz_nombre(n)
            if any(n in x or x in n or raiz_n in _raiz_nombre(x) or _raiz_nombre(x) in raiz_n
                   for x in nombres):  # pertenece a algo instalado (nombre o editor)
                continue
            if any(u.startswith(ruta) or ruta.startswith(u) for u in ubicaciones) or any(u.startswith(ruta + "\\") for u in en_uso):
                continue
            mb, dias, completo = _medir(c)
            if dias < dias_sin_uso:
                continue
            r.append({"ruta": str(c), "admin": admin, "mb": mb, "dias": round(dias), "completo": completo})
    return r


class Resto(BaseModel):
    n: int
    veredicto: Literal["resto", "dudoso"]
    motivo: str = Field(max_length=160)


class Restos(BaseModel):
    items: list[Resto]


def revisar_restos(cfg, cands, progs, lote=20, info=None):
    info = info or {}
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    instalados = ", ".join(p["nombre"] for p in progs)[:1800]
    r = {}
    try:
        for ini in range(0, len(cands), lote):
            parte = cands[ini:ini + lote]
            lista = "\n".join(f"{ini + i}. {c['ruta']} ({c['mb']} MB, sin cambios hace {c['dias']} días)"
                              + (f" || INVESTIGADO EN INTERNET: {info[ini + i]}" if info.get(ini + i) else "")
                              for i, c in enumerate(parte))
            prompt = ("Estas carpetas de Windows no coinciden con ningún programa instalado. Di de cada una si es un RESTO de "
                      "un programa que ya se desinstaló (seguro) o DUDOSO (de Windows, de un driver, de un programa que sí está "
                      "instalado con otro nombre, o no sabes qué es). Si dudas, es dudoso. Si parecen partidas guardadas de "
                      "un juego que ya no está, es resto pero dilo en el motivo. motivo: una frase corta (si hay "
                      "'INVESTIGADO EN INTERNET', di qué es según eso).\n"
                      f"El usuario: {uso_del_usuario(cfg)[0]} Los restos de Adobe, edición de video o "
                      "programación que ya no están instalados son resto.\n\n"
                      f"Instalados ahora: {instalados}\n\nCarpetas:\n{lista}\n\nResponde con un item por cada número.")
            res = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Restos, temperatura=0)
            for it in res.items:
                if ini <= it.n < ini + len(parte):
                    veredicto = it.veredicto
                    # 2026-12-20: la IA decía "lo usan muchas apps instaladas" y aun así lo marcaba resto.
                    if veredicto == "resto" and re.search(r"\b(lo usan?|usad[oa]s? por|comparten?|todav[ií]a instalad|"
                                                          r"sigue instalad|est[aá] instalad)", it.motivo, re.I):
                        veredicto = "dudoso"
                    r[it.n] = (veredicto, it.motivo)
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    return r


PAPELERA_PS = r"""
Add-Type -AssemblyName Microsoft.VisualBasic
foreach ($r in @($datos)) {
  try {
    # 2026-12-20: con un ARCHIVO, DeleteDirectory falla ("No se pudo encontrar el directorio"): los duplicados nunca se
    # borraban.
    if (Test-Path -LiteralPath $r -PathType Container) {
      [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($r, 'OnlyErrorDialogs', 'SendToRecycleBin')
    } else {
      [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($r, 'OnlyErrorDialogs', 'SendToRecycleBin')
    }
    "A la Papelera: $r"
  }
  catch {
    $m = $_.Exception.Message
    if ($m -match 'nivel de llamada|being used|en uso|another process|otro proceso') {
      "No se pudo: $r (EN USO: un servicio o driver tiene abiertos sus archivos, p. ej. el de luces RGB; no se fuerza para no romperlo)"
    } else { "No se pudo: $r ($m)" }
  }
}
"""


def a_papelera(rutas, admin):
    if not rutas:
        return ""
    script = datos_ps(rutas) + PAPELERA_PS
    return (como_admin(script) if admin else ps(script))[0]


def limpiar_restos(cfg, preguntar=entrada, progs=None):
    print("  [limpieza] buscando carpetas de programas que ya no existen (solo lectura)...")
    progs = progs or programas()
    cands = candidatos_restos(progs, cfg=cfg)
    if not cands:
        return "No encontré restos de programas desinstalados."
    print(f"  [limpieza] {len(cands)} candidatas; la IA las revisa...")
    ver = revisar_restos(cfg, cands, progs)
    # Lo dudoso la IA lo INVESTIGA en internet y lo vuelve a decidir (antes lo explicaba Claude a mano).
    dud = [i for i in range(len(cands)) if ver.get(i, ("dudoso",))[0] != "resto"]
    if dud:
        from . import web
        print(f"  [limpieza] la IA investiga en internet {len(dud)} carpeta(s) dudosa(s)...")
        info = {}
        for k, i in enumerate(dud):
            ruta = Path(cands[i]["ruta"])
            try:
                info[k] = web.buscar(f"{ruta.name} carpeta {ruta.parent.name} Windows qué programa es", cfg)[:600]
            except Exception:
                info[k] = ""
        otra = revisar_restos(cfg, [cands[i] for i in dud], progs, info=info)
        for k, i in enumerate(dud):
            if info[k] and k in otra:
                ver[i] = otra[k]
    restos =[(c, ver[i][1]) for i, c in enumerate(cands) if ver.get(i, ("dudoso",))[0] == "resto"]
    dudosas = [c["ruta"] for i, c in enumerate(cands) if ver.get(i, ("dudoso",))[0] != "resto"]
    if dudosas:
        print("\nNo se tocan (la IA duda): " + "; ".join(dudosas))
    if not restos:
        return "\nNinguna carpeta es un resto seguro según la IA."
    print("\nRestos de programas que ya no existen:")
    for c, m in restos:
        print(f"  {c['ruta']}  {'≥' if not c['completo'] else ''}{c['mb']} MB, sin uso hace {c['dias']} días — {m}")
    total = sum(c["mb"] for c, _ in restos)
    op = preguntar(f"\n¿Mandarlas a la Papelera ({total} MB; se pueden restaurar)? t = todas, e = elegir una por una, N = ninguna: ")
    op = op.strip().lower()
    if op == "e":
        elegidas = [c for c, _ in restos if preguntar(f"  ¿{c['ruta']}? (s/N): ").strip().lower() == "s"]
    elif op == "t":
        elegidas = [c for c, _ in restos]
    else:
        elegidas = []
    if not elegidas:
        bitacora("limpiar_restos", "cancelado", {"rutas": [c["ruta"] for c, _ in restos]}, None, "", origen="limpieza")
        return "No borré nada."
    texto = "\n".join(filter(None, [a_papelera([c["ruta"] for c in elegidas if not c["admin"]], False)]))
    try:
        texto += "\n" + a_papelera([c["ruta"] for c in elegidas if c["admin"]], True)
    except PermissionError:
        texto += "\nLas de ProgramData/Archivos de programa no se movieron: cancelaste el permiso de administrador."
    bitacora("limpiar_restos", "aplicado", {"rutas": [c["ruta"] for c in elegidas]}, None, texto, origen="limpieza")
    aprender_en_uso(cfg, texto)
    return texto.strip()


def aprender_en_uso(cfg, texto):
    """Lo que no se pudo mover porque estaba EN USO queda anotado: la próxima vez no se propone."""
    nuevas = re.findall(r"No se pudo: (.+?) \(EN USO", texto)
    if nuevas:
        lista = cfg["windows"].setdefault("restos_en_uso", [])
        lista += [x for x in nuevas if x not in lista]
        nucleo.guardar_config(cfg)


# ---------------- Quitar una marca entera ("desinstala todo lo de Adobe y DaVinci") ----------------

class Terminos(BaseModel):
    terminos: list[str] = Field(min_length=1)  # sin máximo: con max_length=12 el modelo se pasaba y fallaba el JSON


GENERICOS = {"windows", "microsoft", "update", "updater", "service", "program", "files", "common", "local", "roaming",
             "system", "audio", "video", "driver", "drivers", "app", "apps", "software", "studio", "cloud", "creative",
             "media", "sync", "core", "light", "color", "raw", "desktop", "player", "reader", "genuine", "todo", "tenga",
             "desinstala", "quita", "borra", "elimina", "relacionado"}


def terminos_de(cfg, peticion):
    """La IA saca de la petición cómo reconocer la marca en Windows: marca, empresa, productos y ayudantes."""
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    prompt = ("El usuario pide desinstalar TODO lo relacionado con una o varias marcas/programas. Petición: "
              f"\"{peticion}\"\nDa los términos para reconocer en Windows sus programas, carpetas y tareas: la marca, su "
              "empresa y sus productos y ayudantes. Ej.: DaVinci -> davinci, blackmagic, fairlight, resolve; Adobe -> "
              "adobe, creative cloud, acrobat, photoshop, premiere, softlanding, ccxprocess, coresync, genuine. "
              "Minúsculas, sin palabras genéricas (windows, update, audio...).")
    # Las marcas que el usuario nombró siempre entran (aunque la IA falle).
    t = [w for w in re.findall(r"[a-záéíóúñ]{4,}", peticion.lower().split("que ver con")[-1].split(" de ")[-1])
         if w not in GENERICOS]
    try:
        t += nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Terminos, temperatura=0).terminos
    except ValueError:
        pass
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    # Las palabras del usuario van primero (antes el corte alfabético a 20 dejaba fuera "davinci" y "fairlight").
    vistos, r = set(), []
    for x in t:
        x = x.strip().lower()
        if len(x) >= 4 and x not in GENERICOS and x not in vistos:
            vistos.add(x)
            r.append(x)
    return r[:30]


def _carpetas_de(terminos, cfg):
    e = os.environ
    raices = _raices() + [(Path(r), True) for r in (e.get("CommonProgramFiles"), e.get("CommonProgramFiles(x86)")) if r]
    raices += [(Path(e.get("USERPROFILE", "")) / "Documents", False)]
    en_uso = _en_uso_rutas()
    aprendido = [x.lower() for x in cfg["windows"].get("restos_en_uso", [])]
    protegidos = cfg["windows"]["programas_protegidos"]["contiene"] + [
        k for k in cfg["windows"].get("programas_conservar", {}) if k != "nota"]
    r = []
    for raiz, admin in raices:
        try:
            hijos = [c for c in raiz.iterdir() if c.is_dir() and not c.is_symlink()]
        except OSError:
            continue
        for c in hijos:
            n, ruta = c.name.lower(), str(c).lower()
            if any(x in n for x in protegidos):
                continue
            if any(t in n for t in terminos) and ruta not in aprendido and \
                    not any(u.startswith(ruta + "\\") for u in en_uso):
                r.append({"ruta": str(c), "admin": admin, "mb": _medir(c)[0]})
    return r


# Solo LISTA (sin admin): lo que se mostrará antes de preguntar.
BUSCAR_TAREAS_PS = r"""
$r = @(foreach ($t in Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\Microsoft\*' -and $_.TaskPath -notlike '\MiSistema\*' }) {
  $texto = ("$($t.TaskPath)$($t.TaskName) " + (@($t.Actions | ForEach-Object { "$($_.Execute)" }) -join ' ')).ToLower()
  if ($datos | Where-Object { $texto.Contains($_) }) { [pscustomobject]@{ ruta = $t.TaskPath; nombre = $t.TaskName } }
})
ConvertTo-Json -InputObject $r -Compress | Set-Content -Encoding utf8 $SalidaJson
"""

# Quita EXACTAMENTE las tareas que se mostraron y aprobaste (antes buscaba otra vez por términos).
QUITAR_TAREAS_PS = r"""
foreach ($t in $datos) {
  try { Unregister-ScheduledTask -TaskName $t.nombre -TaskPath $t.ruta -Confirm:$false -ErrorAction Stop; "Tarea quitada: $($t.ruta)$($t.nombre)" }
  catch { "Tarea no se pudo (es de otra cuenta): $($t.ruta)$($t.nombre)" }
}
"""


def _tareas_de(terminos):
    _, datos = ps(datos_ps(terminos) + BUSCAR_TAREAS_PS)
    return datos or []


def quitar_marca(cfg, peticion, preguntar=None):
    """Busca lo de la marca, te lo MUESTRA y solo lo quita si confirmas. Lo protegido y lo que conservas no se toca.

    Antes la petición contaba como aprobación y borraba sin preguntar: un pedido de diseño ("...sin quitar sus
    ajustes... todo lo demás igual") llegó aquí y quitó tareas de SoftLanding y AppData\\Roaming\\Adobe (2026-12-08).
    Sin `preguntar` no se hace nada."""
    terminos = terminos_de(cfg, peticion)
    print(f"  [marca] la IA busca todo lo relacionado con: {', '.join(terminos)}")
    progs = [p for p in programas() if any(t in f"{p['nombre']} {p['editor']}".lower() for t in terminos)]
    quedan = [p for p in progs if protegido(p, cfg) or _conservar(p, cfg)]
    progs = [p for p in progs if p not in quedan]
    tareas = _tareas_de(terminos)
    mostradas = {c["ruta"].lower() for c in _carpetas_de(terminos, cfg)}
    if not progs and not tareas and not mostradas:
        return "\nNo encontré programas, tareas ni carpetas de eso. No hice nada."
    print("\nEncontré esto (no he tocado nada todavía):")
    for p in progs:
        print(f"  - Desinstalar programa: {p['nombre']} ({p['editor']})")
    for t in tareas:
        print(f"  - Quitar tarea programada: {t['ruta']}{t['nombre']}")
    for c in sorted(mostradas):
        print(f"  - Mandar a la Papelera: {c}")
    for p in quedan:
        print(f"  - Se queda (protegido o lo conservas): {p['nombre']}")
    if preguntar is None or not preguntar():
        return "\nCancelado: no quité nada."
    hecho = [f"{p['nombre']}: se queda (protegido o lo conservas)" for p in quedan]
    for p in progs:
        try:
            res = desinstalar(p)
            bitacora("desinstalar", "aplicado", {"programa": p["nombre"], "peticion": peticion}, p, res, origen="marca")
            hecho.append(f"Desinstalado {p['nombre']}: {res}")
        except Exception as ex:
            hecho.append(f"{p['nombre']}: falló ({type(ex).__name__}: {ex})")
        print("  " + hecho[-1])
    if tareas:
        try:
            t, _ = como_admin(datos_ps(tareas) + QUITAR_TAREAS_PS)
            hecho += [x for x in t.splitlines() if x.strip()]
        except PermissionError:
            hecho.append("Tareas programadas: no se quitaron (cancelaste el permiso de administrador)")
    # Después de desinstalar: lo que quedó, pero SOLO de las carpetas que viste y aprobaste.
    carpetas = [c for c in _carpetas_de(terminos, cfg) if c["ruta"].lower() in mostradas]
    texto = a_papelera([c["ruta"] for c in carpetas if not c["admin"]], False)
    try:
        texto += "\n" + a_papelera([c["ruta"] for c in carpetas if c["admin"]], True)
    except PermissionError:
        texto += "\nCarpetas de sistema: no se movieron (cancelaste el permiso de administrador)."
    aprender_en_uso(cfg, texto)
    hecho += [x for x in texto.splitlines() if x.strip()]
    bitacora("quitar_marca", "aplicado", {"terminos": terminos, "carpetas": [c["ruta"] for c in carpetas]}, None,
             "\n".join(hecho)[-3000:], origen="marca")
    print("\n".join(hecho[len(progs):]))
    from .optimizar import resumen
    if not progs and not carpetas:
        hecho.append("No había programas ni carpetas de eso.")
    return "\n" + resumen(cfg, [f"Quitar todo lo de {', '.join(terminos)}: " + " | ".join(hecho)[-1800:]])


# ---------------- Forzar lo que estaba EN USO ("fuerza lo de Adobe") ----------------
# Borra de verdad (no Papelera): solo con la petición explícita del usuario y solo carpetas que él nombró y que antes
# fallaron por estar en uso (windows.restos_en_uso). Lo bloqueado se programa para borrarse al reiniciar.
FORZAR_PS = r"""
Add-Type -Namespace MiSis -Name K -MemberDefinition '[DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)] public static extern bool MoveFileEx(string a, string b, int f);'
foreach ($dir in @($datos)) {
  if (-not (Test-Path $dir)) { "Ya no existe: $dir"; continue }
  $quien = @(Get-Process | ForEach-Object { $p = $_; try { $p.Modules | Where-Object { $_.FileName -like "$dir\*" } |
    ForEach-Object { "$($p.ProcessName)" } } catch {} } | Sort-Object -Unique)
  "Lo tenía abierto: " + $(if ($quien) { $quien -join ', ' } else { 'ningún proceso visible' }) + " ($dir)"
  $pend = @()
  foreach ($f in Get-ChildItem $dir -Recurse -Force -File -ErrorAction SilentlyContinue) {
    try { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop } catch { $pend += $f.FullName }
  }
  # Solo carpetas VACÍAS y con -Confirm:$false: con hijos, Remove-Item preguntaba "¿continuar?" en la ventana oculta
  # y se quedaba esperando para siempre (2026-12-07).
  foreach ($d in Get-ChildItem $dir -Recurse -Force -Directory -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending) {
    if (-not (Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue)) {
      Remove-Item -LiteralPath $d.FullName -Force -Confirm:$false -ErrorAction SilentlyContinue
    }
  }
  if (-not $pend) { Remove-Item -LiteralPath $dir -Force -Recurse -Confirm:$false -ErrorAction SilentlyContinue }
  if (Test-Path $dir) {
    foreach ($f in $pend) { [void][MiSis.K]::MoveFileEx($f, $null, 4) }  # 4 = borrar al reiniciar
    foreach ($d in @(Get-ChildItem $dir -Recurse -Force -Directory -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending) + @(Get-Item $dir)) {
      [void][MiSis.K]::MoveFileEx($d.FullName, $null, 4)
    }
    "Borrado lo que se pudo; $($pend.Count) archivo(s) en uso se borran AL REINICIAR: $dir"
  } else { "Borrado por completo: $dir" }
}
"""


def forzar(cfg, peticion):
    palabras = [w for w in re.findall(r"[a-z0-9áéíóúñ]{4,}", peticion.lower()) if w not in GENERICOS
                and w not in ("fuerza", "fuerze", "forzar", "fuerce", "limpia", "limpie", "todo", "dile", "también")]
    from difflib import SequenceMatcher

    def parecido(w, ruta):  # tolera errores de dedo ("adobbe" -> Adobe)
        return any(w in parte or SequenceMatcher(None, w, parte).ratio() >= 0.8
                   for parte in re.split(r"[\\ ()]+", ruta.lower()) if len(parte) >= 3)
    rutas = [r for r in cfg["windows"].get("restos_en_uso", []) if any(parecido(w, r) for w in palabras)]
    if not rutas:
        return ""
    print("  [forzar] carpetas en uso que pediste forzar: " + "; ".join(rutas))
    try:
        texto, _ = como_admin(datos_ps(rutas) + FORZAR_PS)
    except PermissionError:
        return "Forzar: cancelaste el permiso de administrador; no se borró nada."
    hechas = [r for r in rutas if f"Borrado por completo: {r}" in texto or f"Ya no existe: {r}" in texto
              or f"AL REINICIAR: {r}" in texto]
    cfg["windows"]["restos_en_uso"] = [r for r in cfg["windows"]["restos_en_uso"] if r not in hechas]
    nucleo.guardar_config(cfg)
    bitacora("forzar_borrado", "aplicado", {"rutas": rutas, "peticion": peticion}, None, texto, origen="forzar")
    return texto.strip()
