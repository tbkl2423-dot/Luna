"""Luna se actualiza sola desde GitHub (2026-12-28, usuario: "que esta actualización se pueda hacer sin necesidad de instalar
todo Luna otra vez, sino que Luna detecte la actualización y borre todo lo que no usa y se instale la nueva").

GitHub da la huella (sha) de cada archivo de la versión publicada. Con eso:
  1. Se baja SOLO lo que cambió, y cada archivo se comprueba con su huella.
  2. Lo que la versión nueva ya no trae se quita, si de verdad era de Luna (su huella es la de una versión publicada).
  3. Antes se guarda todo en Respaldos\\Luna; si Luna no abre con lo nuevo, se regresa sola. `luna actualizar deshacer`.
  4. Si cambió Moon o el motor de música se ponen también, y la vigía se reinicia con el código nuevo.
Nunca toca Datos, Modelos, Respaldos ni config.json (solo le agrega ajustes que nacieron con la versión nueva). Un archivo que
cambió en ESTA PC (p. ej. lo arregló la autorreparación) no se pisa sin preguntar.

La vigía revisa una vez al día y la pone cuando nadie usa la PC. Se apaga con config vigia.actualizar_luna = false.
"""
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from . import rutas

REPO = "tbkl2423-dot/Luna"
API, CRUDO = f"https://api.github.com/repos/{REPO}", f"https://raw.githubusercontent.com/{REPO}"
CODIGO = ("Sistema", "Moon", "Musica", "Instalar")  # lo único de Luna que se reemplaza (y los textos sueltos de su carpeta)
CONFIG = "Sistema/config.json"
OPCIONAL = ("Musica",)  # código que no hace falta para usar Luna: si no está en esta PC, no se baja
TEXTOS = (".md", ".txt")  # si los cambiaste tú, se quedan los tuyos
SIN_VENTANA = 0x08000000 if os.name == "nt" else 0
RESPALDOS_QUE_QUEDAN = 3
TITULO = "Luna: actualización"


# ---------------------------------------------------------------- estado
def _estado():
    from .herramientas import sistema
    return sistema.CARPETA / "luna_version.json"


def leer_estado():
    try:
        return json.loads(_estado().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_estado(est):
    f = _estado()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.with_suffix(".tmp").write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    f.with_suffix(".tmp").replace(f)


def version(base=None):
    try:
        return ((base or rutas.BASE) / "Sistema" / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "desconocida"


# ---------------------------------------------------------------- GitHub
def _abrir(url, tiempo=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Luna"}), timeout=tiempo) as r:
        return r.read()


def _api(ruta):
    try:
        return json.loads(_abrir(f"{API}/{ruta}"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise RuntimeError("GitHub pide esperar un rato (demasiadas consultas desde esta red). No cambié nada.") from e
        raise


def maneja(ruta):
    """¿Es un archivo del código de Luna? Nada de Datos, config.json ni rutas que salgan de su carpeta."""
    p = PurePosixPath(ruta)
    if p.is_absolute() or ".." in p.parts or "\\" in ruta or ":" in ruta or ruta == CONFIG:
        return False
    return p.parts[0] in CODIGO if len(p.parts) > 1 else p.suffix in TEXTOS


def _arbol(sha):
    d = _api(f"git/trees/{sha}?recursive=1")
    if d.get("truncated"):
        raise RuntimeError("GitHub no mandó la lista completa de archivos. No cambié nada.")
    return {x["path"]: x["sha"] for x in d["tree"] if x["type"] == "blob" and maneja(x["path"])}


def ultimo_commit():
    return _api("commits/main")["sha"]


def _historia(maximo=45):
    """{ruta: huellas que tuvo en versiones publicadas}. Solo la primera vez: esta PC todavía no anotó qué versión tiene."""
    todas = {}
    for c in _api(f"commits?per_page={maximo}"):
        for r, s in _arbol(c["sha"]).items():
            todas.setdefault(r, set()).add(s)
    return todas


# ---------------------------------------------------------------- comparar
def huella(datos):
    return hashlib.sha1(b"blob %d\0" % len(datos) + datos).hexdigest()


def _es(archivo, huellas):
    """¿El archivo es una de esas versiones? Los renglones de Windows (CRLF) y los de GitHub (LF) cuentan igual."""
    d = archivo.read_bytes()
    if huella(d) in huellas:
        return True
    if b"\0" in d[:8000]:
        return False
    lf = d.replace(b"\r\n", b"\n")
    return huella(lf) in huellas or huella(lf.replace(b"\n", b"\r\n")) in huellas


def comparar(nuevos, conocidos, base=None):
    """Qué poner, qué quitar y qué cambió en esta PC. conocidos = {ruta: huellas publicadas que pudo tener aquí}."""
    base = Path(base or rutas.BASE)
    p = {"poner": [], "quitar": [], "tuyos": []}
    for r, sha in sorted(nuevos.items()):
        if r.split("/")[0] in OPCIONAL and not (base / r.split("/")[0]).is_dir():
            continue
        f, antes = base / r, conocidos.get(r, set())
        if not f.is_file():
            p["poner"].append(r)
        elif _es(f, {sha}):
            continue
        elif _es(f, antes):
            p["poner"].append(r)
        elif antes != {sha} and f.suffix not in TEXTOS:  # si la versión nueva no lo cambió, se queda como lo tienes
            p["tuyos"].append(r)
    for r, antes in sorted(conocidos.items()):
        f = base / r
        if r not in nuevos and f.is_file():
            if _es(f, antes):
                p["quitar"].append(r)
            elif f.suffix not in TEXTOS:
                p["tuyos"].append(r)
    return p


def revisar():
    """Mira GitHub. None si ya está al día; si no, el plan."""
    est, commit = leer_estado(), ultimo_commit()
    if est.get("commit") == commit:
        return None
    nuevos = _arbol(commit)
    conocidos = {r: {s} for r, s in est["archivos"].items()} if est.get("archivos") else _historia()
    p = {"commit": commit, "antes": est.get("commit"), "archivos": nuevos, **comparar(nuevos, conocidos)}
    if not (p["poner"] or p["quitar"] or p["tuyos"]):
        guardar_estado({**{k: v for k, v in est.items() if k not in ("pendiente", "fallo")}, "commit": commit, "archivos": nuevos})
        return None
    return p


def texto_plan(p):
    t = f"Hay una versión nueva de Luna: {len(p['poner'])} archivo(s) por poner y {len(p['quitar'])} que ya no se usan y se quitan."
    if p["tuyos"]:
        t += ("\nEstos cambiaron en esta PC; si aceptas, queda la versión nueva y los tuyos en el respaldo:\n"
              + "\n".join(f"- {r}" for r in p["tuyos"][:15]) + (f"\n- y {len(p['tuyos']) - 15} más" if len(p["tuyos"]) > 15 else ""))
    return t


# ---------------------------------------------------------------- bajar y poner
def _bajar(p, r, destino):
    """Un archivo comprobado con su huella. El motor de música ya instalado se copia de Programas en vez de bajarlo."""
    f = destino / r
    f.parent.mkdir(parents=True, exist_ok=True)
    if r.startswith("Instalar/LunaMusica/"):
        aqui = rutas.PROGRAMAS / "LunaMusica" / r.removeprefix("Instalar/LunaMusica/")
        if aqui.is_file() and huella(aqui.read_bytes()) == p["archivos"][r]:
            shutil.copy2(aqui, f)
            return
    error = None
    for intento in range(3):
        try:
            d = _abrir(f"{CRUDO}/{p['commit']}/{urllib.parse.quote(r)}", 300)
            if huella(d) == p["archivos"][r]:
                f.write_bytes(d)
                return
            error = "llegó incompleto o distinto"
        except OSError as e:
            error = e
        time.sleep(intento + 1)
    raise RuntimeError(f"No pude bajar {r}: {error}. No cambié nada.")


def _librerias(p, nuevo, log):
    """Las librerías de Python, solo si su lista cambió. Va antes de tocar el código: si falla, todo sigue igual."""
    for lista, entorno, hace_falta in (("Sistema/requirements.txt", ".venv", True), ("Instalar/requirements-extras.txt", ".venv-extras", False)):
        python = rutas.SISTEMA / entorno / "Scripts" / "python.exe"
        if lista not in p["poner"] or not python.is_file():
            continue
        log(f"Poniendo las librerías nuevas ({entorno})")
        r = subprocess.run([str(python), "-m", "pip", "install", "-q", "-r", str(nuevo / lista)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", creationflags=SIN_VENTANA, timeout=3600)
        if r.returncode and hace_falta:
            raise RuntimeError(f"No pude poner las librerías nuevas: {r.stderr[-300:]}. No cambié el código.")


def _poner(origen, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    t = destino.with_name(destino.name + ".luna-nuevo")
    shutil.copyfile(origen, t)
    os.replace(t, destino)


def _quitar(f, base):
    f.unlink(missing_ok=True)
    if f.suffix == ".py":
        for c in (f.parent / "__pycache__").glob(f"{f.stem}.*.pyc"):
            c.unlink(missing_ok=True)
    for d in f.parents:  # carpetas que quedaron vacías
        if d == base or d.parent == base:
            break
        try:
            if [x.name for x in d.iterdir()] == ["__pycache__"]:
                shutil.rmtree(d / "__pycache__", ignore_errors=True)
            d.rmdir()
        except OSError:
            break


def _abre():
    """None si Luna abre con el código que hay ahora; si no, por qué. En otro proceso: este ya tiene cargado el de antes."""
    r = subprocess.run([sys.executable, "-c", "import luna.__main__, luna.vigia, luna.nucleo, luna.cerebro, luna.panel_luna, luna.herramientas, "
                        "luna.primer_arranque, luna.actualizar_luna; luna.nucleo.cargar_config()"],
                       cwd=rutas.SISTEMA, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=SIN_VENTANA, timeout=180)
    return None if r.returncode == 0 else (r.stderr.strip().splitlines() or ["no abrió"])[-1]


def _config_nuevo(p):
    """Ajustes que nacieron con esta versión: se agregan a config.json. Los que ya tienes no se tocan."""
    if not p["antes"]:
        return None
    try:
        viejo, nuevo = (json.loads(_abrir(f"{CRUDO}/{c}/{CONFIG}")) for c in (p["antes"], p["commit"]))
        mio = json.loads((rutas.BASE / CONFIG).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None

    def agrega(v, n, m):
        hubo = False
        for k, x in n.items():
            if k not in v and k not in m:
                m[k] = x
                hubo = True
            elif all(isinstance(d.get(k), dict) for d in (v, n, m)):
                hubo |= agrega(v[k], x, m[k])
        return hubo
    return mio if agrega(viejo, nuevo, mio) else None


def _regresar(respaldo, datos, base):
    for r in datos["agregados"]:
        _quitar(base / r, base)
    for r in datos["guardados"]:
        _poner(respaldo / r, base / r)


def aplicar(p, log=print, abre=None, terminar_fn=None):
    """Pone la versión nueva. Si algo falla, regresa todo. Devuelve el texto de lo que hizo."""
    base, trabajo = rutas.BASE, rutas.DATOS / "Actualizacion"
    shutil.rmtree(trabajo, ignore_errors=True)
    poner = [*p["poner"], *(r for r in p["tuyos"] if r in p["archivos"])]
    quitar = [*p["quitar"], *(r for r in p["tuyos"] if r not in p["archivos"])]
    try:
        log(f"Bajando {len(poner)} archivo(s)")
        with ThreadPoolExecutor(6) as varios:
            list(varios.map(lambda r: _bajar(p, r, trabajo), poner))
        for r in poner:
            if r.endswith(".py"):
                ast.parse((trabajo / r).read_bytes(), r)
        _librerias({**p, "poner": poner}, trabajo, log)
        config = _config_nuevo(p)
        cambian = [r for r in [*poner, *quitar] if (base / r).is_file()] + ([CONFIG] if config else [])
        respaldo = rutas.RESPALDOS / "Luna" / f"{datetime.now():%Y%m%d-%H%M%S}-{p['commit'][:7]}"
        for r in cambian:
            (respaldo / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base / r, respaldo / r)
        respaldo.mkdir(parents=True, exist_ok=True)
        antes = leer_estado()
        datos = {"commit": p["commit"], "estado": antes, "guardados": cambian, "agregados": [r for r in poner if r not in cambian],
                 "puestos": poner, "quitados": quitar}
        (respaldo / "datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        log("Poniendo lo nuevo y quitando lo que ya no se usa")
        try:
            for r in poner:
                _poner(trabajo / r, base / r)
            for r in quitar:
                _quitar(base / r, base)
            if config:
                (base / CONFIG).write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if falla := (abre or _abre)():
                raise RuntimeError(f"Luna no abre con la versión nueva ({falla})")
        except BaseException as e:
            _regresar(respaldo, datos, base)
            raise RuntimeError(f"{e}. Regresé todo como estaba.") from e
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)
    guardar_estado({**{k: v for k, v in antes.items() if k not in ("pendiente", "fallo")}, "commit": p["commit"], "archivos": p["archivos"],
                    "aplicado": f"{datetime.now():%Y-%m-%d %H:%M:%S}"})
    hecho = f"Luna quedó en la versión {version()}: puse {len(poner)} archivo(s) y quité {len(quitar)} que ya no se usan."
    hecho += " " + (terminar_fn or _terminar_aparte)(respaldo)
    viejos = sorted(d for d in respaldo.parent.iterdir() if (d / "datos.json").is_file())
    for d in viejos[:-RESPALDOS_QUE_QUEDAN]:
        shutil.rmtree(d, ignore_errors=True)
    from .herramientas import sistema
    sistema.bitacora("actualizar_luna", "aplicado", {"commit": p["commit"]}, {"respaldo": str(respaldo)}, hecho, origen="luna")
    return hecho.strip()


# ---------------------------------------------------------------- Moon, música y vigía (con el código nuevo)
def _terminar_aparte(respaldo):
    r = subprocess.run([sys.executable, "-m", "luna.actualizar_luna", str(respaldo)], cwd=rutas.SISTEMA, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=SIN_VENTANA, timeout=1800)
    return r.stdout.strip() if r.returncode == 0 else f"El código ya es el nuevo, pero algo quedó pendiente: {(r.stderr.strip().splitlines() or ['?'])[-1]}"


def _moon(datos, respaldo):
    """El Moon ya compilado que trae el repositorio, solo si cambió y no es el que ya está puesto."""
    exes = [r for r in datos["puestos"] if r.startswith("Instalar/Norbanner/") and r.endswith(".exe")]
    if not exes:
        return ""
    from . import nucleo
    from .herramientas import norbanner, norbanner_update as nu
    if not norbanner.EXE.is_file():
        return ""
    carpeta = (rutas.BASE / exes[0]).parent
    exe, panel = (carpeta / n for n in nu.INSTALADOS)
    if norbanner._sha(exe) == norbanner._sha(norbanner.EXE) and norbanner._sha(panel) == norbanner._sha(norbanner.PANEL):
        return "Moon ya estaba al día."
    texto, prev = nu._instalar(nucleo.cargar_config(), exe, panel, nu.instalada(), carpeta.name)
    datos["moon"] = prev
    (respaldo / "datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return texto


def _fuentes(datos, respaldo):
    """La copia de Moon que Luna compila en esta PC. Si Ollama ya la cambió, no se mezcla: se queda como está."""
    from .herramientas import norbanner_update as nu
    suyos = [r for r in [*datos["puestos"], *datos["quitados"]] if r.startswith("Moon/")]
    v = nu.version_codigo(rutas.MOON) if suyos else None
    copia = nu.carpeta(v) if v else None
    if not copia or not copia.is_dir():
        return ""
    for r in suyos:
        f, antes, ahora = copia / r.removeprefix("Moon/"), respaldo / r, rutas.BASE / r
        if f.is_file() and not any(x.is_file() and _es(f, {huella(y) for y in (x.read_bytes(), x.read_bytes().replace(b"\r\n", b"\n"))})
                                   for x in (antes, ahora)):
            return "El código de Moon que se compila aquí tiene cambios propios: lo dejé como está."
    for r in suyos:
        f, ahora = copia / r.removeprefix("Moon/"), rutas.BASE / r
        _poner(ahora, f) if ahora.is_file() else _quitar(f, copia)
    return ""


def _musica(datos):
    cambios = [r for r in datos["puestos"] if r.startswith("Instalar/LunaMusica/")]
    fuera = [r.removeprefix("Instalar/LunaMusica/") for r in datos["quitados"] if r.startswith("Instalar/LunaMusica/")]
    puesto = rutas.PROGRAMAS / "LunaMusica"
    if not puesto.is_dir() or all((puesto / r.removeprefix("Instalar/LunaMusica/")).is_file() and huella(
            (puesto / r.removeprefix("Instalar/LunaMusica/")).read_bytes()) == huella((rutas.BASE / r).read_bytes()) for r in cambios) and not fuera:
        return ""
    from . import primer_arranque
    texto = primer_arranque._luna_musica()
    for r in fuera:
        _quitar(puesto / r, puesto)
    return texto.strip()


def _vigia_viva():
    import ctypes
    k = ctypes.windll.kernel32
    m = k.OpenMutexW(0x00100000, False, "Local\\MiSistemaVigia")
    if m:
        k.CloseHandle(m)
    return bool(m)


def _reiniciar_vigia(espera=90):
    """La vigía ve que cambió el código y se cierra sola (hay_codigo_nuevo); aquí se vuelve a abrir."""
    from .herramientas.sistema import ps
    limite = time.monotonic() + espera
    while _vigia_viva() and time.monotonic() < limite:
        time.sleep(2)
    parar = "Stop-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'Vigia'; Start-Sleep 2; " if _vigia_viva() else ""  # la de antes de esta función
    ps(f"if (Get-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'Vigia' -ErrorAction SilentlyContinue) {{ {parar}"
       "Start-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'Vigia' }")


def terminar(respaldo):
    respaldo = Path(respaldo)
    datos, partes = json.loads((respaldo / "datos.json").read_text(encoding="utf-8")), []
    for que, hacer in (("Moon", lambda: _moon(datos, respaldo)), ("el código de Moon", lambda: _fuentes(datos, respaldo)),
                       ("la música", lambda: _musica(datos)), ("la vigía", _reiniciar_vigia)):
        try:
            partes.append(hacer() or "")
        except Exception as e:  # noqa: BLE001 - lo demás sí se termina, y se dice qué faltó
            partes.append(f"No pude con {que}: {e}")
    return " ".join(x for x in partes if x)


def deshacer(log=print):
    """Regresa a la versión de antes, y no vuelve a poner sola la que quitaste."""
    hechos = sorted((rutas.RESPALDOS / "Luna").glob("*/datos.json"))
    if not hechos:
        return "No hay ninguna actualización de Luna que deshacer."
    respaldo = hechos[-1].parent
    datos = json.loads(hechos[-1].read_text(encoding="utf-8"))
    if datos.get("moon"):
        from . import nucleo
        from .herramientas import norbanner_update as nu
        nu.deshacer(nucleo.cargar_config(), datos["moon"])
    _regresar(respaldo, datos, rutas.BASE)
    guardar_estado({**datos["estado"], "saltada": datos["commit"], "aplicado": f"{datetime.now():%Y-%m-%d %H:%M:%S}"})
    shutil.rmtree(respaldo, ignore_errors=True)
    _reiniciar_vigia()
    from .herramientas import sistema
    sistema.bitacora("actualizar_luna", "deshecho", {"commit": datos["commit"]}, None, "", origen="luna")
    return f"Regresé Luna a la versión {version()}. Esa actualización no se vuelve a poner sola; con `luna actualizar` sí."


# ---------------------------------------------------------------- la vigía
_hilo = {"t": None, "hilo": None, "aplicado": None}


def hay_codigo_nuevo():
    """¿Se actualizó Luna desde que esta vigía abrió? Entonces se cierra y la tarea la abre con el código nuevo."""
    ahora = leer_estado().get("aplicado") or ""
    if _hilo["aplicado"] is None:
        _hilo["aplicado"] = ahora
    return ahora != _hilo["aplicado"]


def _avisar(texto):
    from . import centinela
    centinela.notificar(texto, TITULO)


def _lanzar():
    from .herramientas import sistema
    with (sistema.CARPETA / "actualizar_luna.log").open("a", encoding="utf-8") as f:
        subprocess.Popen([sys.executable, "-m", "luna", "actualizar", "--solo"], cwd=rutas.SISTEMA, stdin=subprocess.DEVNULL, stdout=f, stderr=f,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=SIN_VENTANA)


def paso(libre, log, ahora=None, aviso=_avisar, lanzar=_lanzar):
    """Una revisión de la vigía: 'al_dia' | 'esperando' | 'lanzada' | 'cambios_tuyos'."""
    ahora, est = ahora or datetime.now(), leer_estado()
    leida = est.get("revision")
    if not est.get("pendiente"):
        if leida and ahora - datetime.fromisoformat(leida) < timedelta(days=1):
            return "al_dia"
        p = revisar()
        est = {**leer_estado(), "revision": ahora.isoformat(timespec="seconds")}
        if p and p["commit"] != est.get("saltada"):
            est["pendiente"] = {"commit": p["commit"], "desde": est["revision"], "tuyos": p["tuyos"]}
            log(f"actualización de Luna: {len(p['poner'])} archivos nuevos, {len(p['quitar'])} por quitar")
            if p["tuyos"]:
                aviso(f"Hay una versión nueva de Luna, pero {len(p['tuyos'])} archivo(s) cambiaron en esta PC. Para verla y ponerla: luna actualizar")
        guardar_estado(est)
    pend = est.get("pendiente")
    if not pend:
        return "al_dia"
    if pend["tuyos"]:
        if ahora - datetime.fromisoformat(pend["desde"]) >= timedelta(days=7):  # quizá ya salió otra versión: se vuelve a mirar
            guardar_estado({k: v for k, v in est.items() if k not in ("pendiente", "revision")})
        return "cambios_tuyos"
    # Cuando nadie usa la PC; si en un día no hubo ese rato, en cuanto no estés jugando ni en stream.
    if not libre and ahora - datetime.fromisoformat(pend["desde"]) < timedelta(days=1):
        return "esperando"
    guardar_estado({k: v for k, v in est.items() if k != "pendiente"})  # si falla, se vuelve a mirar mañana
    lanzar()
    return "lanzada"


def tick(cfg, ocupado, libre, log):
    """La llama la vigía en cada vuelta. ocupado = jugando o en stream; libre = nadie usa la PC."""
    if ocupado or not cfg.get("vigia", {}).get("actualizar_luna", True):
        return
    ahora = time.monotonic()
    if _hilo["t"] is None:  # 5 min de gracia para no cargar el inicio de sesión
        _hilo["t"] = ahora - 300
    if (_hilo["hilo"] and _hilo["hilo"].is_alive()) or ahora - _hilo["t"] < 600:
        return
    _hilo["t"] = ahora

    def trabajo():
        try:
            paso(libre, log)
        except Exception as e:  # noqa: BLE001 - sin internet o GitHub caído: se reintenta en la próxima vuelta
            log(f"actualización de Luna: no pude revisar ({type(e).__name__}: {e})")
    _hilo["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _hilo["hilo"].start()


# ---------------------------------------------------------------- `luna actualizar`
def _solo_una():
    if os.name != "nt":
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    global _mutex
    _mutex = k.CreateMutexW(None, False, "Local\\LunaActualizar")
    k.SetThreadExecutionState(0x80000001)  # que la PC no se suspenda a la mitad
    return ctypes.get_last_error() != 183


def main(args, confirmar):
    if not _solo_una():
        return "Luna ya se está actualizando."
    if args == ["deshacer"]:
        return deshacer()
    solo = args == ["--solo"]
    try:
        p = revisar()
        if not p:
            return f"Luna ya está al día (versión {version()})."
        if args == ["revisar"]:
            return texto_plan(p) + "\nPara ponerla: luna actualizar"
        if solo and p["tuyos"]:
            return texto_plan(p)
        if not solo:
            print(texto_plan(p))
            if not confirmar("¿La pongo? (s/N): "):
                return "No cambié nada."
        hecho = aplicar(p)
    except Exception as e:  # noqa: BLE001 - se dice completo y Luna queda como estaba
        if solo:
            print(f"{datetime.now():%Y-%m-%d %H:%M} {type(e).__name__}: {e}")
            _avisar(f"No pude poner la versión nueva de Luna: {e}")
            return "Luna sigue como estaba."
        return f"No pude actualizar Luna: {e}"
    if solo:
        _avisar(hecho)
    return hecho


if __name__ == "__main__":  # segunda parte, ya con el código nuevo
    print(terminar(sys.argv[1]))
