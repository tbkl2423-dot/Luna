"""Monitoreo de juegos de Luna, independiente de la ventana que lo inició."""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import psutil
from filelock import FileLock

from . import chat_registros, fps, sensores, vigia

INTERVALO = 30
INTERVALO_STREAM = 60
FINAL = {"terminada", "interrumpida"}
# 2026-12-20: «javaw.exe» confundió al usuario («el juego es minecraft»).
NOMBRES = {"javaw.exe": "Minecraft"}
PEDIDO_ESTADO = re.compile(
    r"\b(?:sigues? corriendo|sigue (?:activo|corriendo|capturando)|est[aá]s? (?:corriendo|capturando)"
    r"|estado|progreso|termin[oó]|acab[oó]|c[oó]mo va|qu[eé] tal va)\b.*\b(?:test|prueba|monitoreo)\b"
    r"|\b(?:test|prueba|monitoreo)\b.*\b(?:sigue|en curso|termin[oó]|acab[oó])\b", re.I)
PEDIDO_PARAR = re.compile(
    r"^\W*(?:(?:ya )?(?:para|pare|deten|detén|cancela|termina|acaba)(?:\s+(?:el|la))?"
    r"(?:\s+(?:test|prueba|monitoreo)(?:\s+(?:de\s+)?juegos?)?)?|(?:ya )?p[aá]ralo)\W*$", re.I)


def _rutas(cfg):
    carpeta = sensores.carpeta(cfg)
    return carpeta / "monitoreo-juegos.json", carpeta / "monitoreo-juegos.lock"


def _registro():
    return chat_registros.carpeta_compartida() / "monitoreo-juegos.txt"


def _leer(ruta):
    try:
        estado = json.loads(ruta.read_text(encoding="utf-8"))
        return estado if isinstance(estado, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar(ruta, estado):
    chat_registros.publicar(ruta, json.dumps(estado, ensure_ascii=False))


def _vivo(estado):
    if not estado.get("pid") or estado.get("fase") in FINAL:
        return False
    try:
        proceso = psutil.Process(estado["pid"])
        return not estado.get("inicio_pid") or abs(proceso.create_time() - estado["inicio_pid"]) < 1
    except psutil.AccessDenied:
        return psutil.pid_exists(estado["pid"])
    except psutil.NoSuchProcess:
        return False


def _proceso(estado, pid):
    estado["pid"] = pid
    try:
        estado["inicio_pid"] = psutil.Process(pid).create_time()
    except psutil.Error:
        estado["inicio_pid"] = None


def _resumen(estado):
    return "\n".join(r["texto"] for r in estado.get("informes", {}).values())


def estado(cfg):
    if not cfg.get("sensores", {}).get("carpeta"):
        return "No tengo el estado de un test de juegos."
    ruta, _ = _rutas(cfg)
    datos = _leer(ruta)
    previo = _resumen(datos)
    if _vivo(datos) and datos.get("fase") == "deteniendo":
        texto = "El test se está deteniendo."
    elif _vivo(datos):
        texto = "Sí, el test de juegos sigue activo. " + datos.get("detalle", "")
        abiertos = datos.get("abiertos") or []
        texto += ("\nJuego abierto ahora: " + ", ".join(abiertos) + "." if abiertos
                  else "\nAhora no hay ningún juego abierto.")
    elif datos:
        texto = "No hay un test de juegos activo."
        if datos.get("fase") in FINAL:
            texto += " " + datos.get("detalle", "")
        elif datos.get("fase") == "permiso":
            texto += " La confirmación de Windows se cerró sin iniciar la captura."
    else:
        texto = "No hay un test de juegos activo."
    return texto + ("\n\nÚltimo informe por juego:\n" + previo if previo else "")


def activo(cfg):
    if not cfg.get("sensores", {}).get("carpeta"):
        return False
    return _vivo(_leer(_rutas(cfg)[0]))


def detener(cfg):
    ruta, candado = _rutas(cfg)
    with FileLock(str(candado), timeout=10):
        datos = _leer(ruta)
        if not _vivo(datos):
            return estado(cfg)
        (ruta.parent / f"monitoreo-juegos-{datos['id']}.parar").touch()
        datos.update(fase="deteniendo", detalle="Pedí detener el test y cerrar la captura.")
        _guardar(ruta, datos)
    return estado(cfg)


def _lanzar(identificador):
    raiz = Path(__file__).resolve().parents[1]
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else Path(sys.executable))
    argumentos = ["-B", "-m", "luna.monitoreo_juegos", identificador]
    return subprocess.Popen([exe, *argumentos], cwd=raiz, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid


def iniciar(cfg):
    ruta, candado = _rutas(cfg)
    with FileLock(str(candado), timeout=10):
        if _vivo(_leer(ruta)):
            return estado(cfg)
        identificador = uuid4().hex
        datos = {"id": identificador, "fase": "permiso", "detalle": "Esperando a que se inicie el monitor.",
                 "informes": {}}
        try:
            fps.preparar_captura()
            _proceso(datos, _lanzar(identificador))
        except OSError as error:
            return f"No pude iniciar el test de juegos: {error}"
        _guardar(ruta, datos)
    return ("Test continuo de juegos solicitado. Si Windows pide permiso, acéptalo una vez. "
            "Seguiré aunque cierres un juego o abras otro. Mientras OBS esté abierto también reviso el stream "
            "cada minuto. Escribe «para el test» para detenerlo.")


def visible(nombre):
    """«Minecraft (javaw.exe)» en lugar de solo «javaw.exe»."""
    amable = NOMBRES.get((nombre or "").casefold())
    return f"{amable} ({nombre})" if amable else nombre


def _stream(cfg, avisos_previos):
    """Una muestra del stream para el test continuo, o None si OBS no está abierto. Solo lee."""
    if not cfg.get("vigia") or not vigia.detectar_stream(cfg):
        return None
    from . import obs as obs_mod, red_router

    a = obs_mod.auditar_directo(medir_red=False, cfg=cfg)
    piezas = ["al aire" if a.get("en_directo") else "OBS abierto, sin transmitir"]
    if a.get("escena_programa"):
        piezas.append(f"escena «{a['escena_programa']}»")
    total = a.get("avisos_red_obs") or 0
    if a.get("en_directo") and avisos_previos is None:
        piezas.append(f"{total} avisos de red en OBS desde que empezó el directo")
    elif a.get("en_directo"):
        nuevos = total - avisos_previos
        piezas.append(f"{nuevos} avisos de red nuevos en OBS" if nuevos > 0 else "sin avisos de red nuevos en OBS")
    for fuente in a.get("audio_fuentes") or []:
        if fuente.get("en_escena") and fuente.get("silenciada"):
            piezas.append(f"audio «{fuente['fuente']}» silenciado")
    red = red_router.resumen_reciente(cfg, 180)
    if red:
        piezas.append(f"internet {red['ms']} ms de mediana (pico {red['pico_ms']} ms)")
    return "Stream: " + ", ".join(piezas) + ".", a.get("avisos_red_obs") or 0


def juegos_abiertos(cfg):
    ventanas = vigia._pids_con_ventana()
    juegos = {}
    for p in psutil.process_iter(["name", "exe"]):
        nombre = p.info.get("name")
        if (ventanas is None or p.pid in ventanas) and vigia.es_juego(cfg, nombre, p.info.get("exe"), p.pid):
            juegos[p.pid] = nombre
    return juegos


def _mismo_proceso(pid, nombre):
    try:
        return psutil.Process(pid).name().casefold() == nombre.casefold()
    except psutil.AccessDenied:
        return psutil.pid_exists(pid)
    except psutil.NoSuchProcess:
        return False


def _latencia(cfg):
    from . import red_router

    return red_router.texto_juego(red_router.ultima(cfg))


def _informar(nombre, muestras, sin_fps):
    validas = [m for m, _ in muestras if m]
    latencia = next((lat for _, lat in reversed(muestras) if lat), "sin medir")
    if not validas:
        return f"{nombre}: {sin_fps or 'sin cuadros registrados'}. Internet: {latencia}."
    cantidad = sum(m["cuadros"] for m in validas)
    segundos = sum(m.get("duracion_ms", m["cuadros"] * 1000 / m["fps"]) for m in validas) / 1000
    ultima = validas[-1]
    return (f"{nombre}: {cantidad} cuadros en {len(validas)} capturas ({segundos:.1f} s medidos), "
            f"{cantidad / segundos:.1f} FPS de promedio; 1 % bajo de {ultima['fps_1pc_bajo']} FPS en la última "
            f"captura. Última medición de internet: {latencia}.")


def _anotar(mensaje):
    ruta = _registro()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8") as archivo:
        archivo.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {mensaje}\n")


def trabajar(cfg, identificador, esperar=time.sleep):
    ruta, candado = _rutas(cfg)
    parar = ruta.parent / f"monitoreo-juegos-{identificador}.parar"
    with FileLock(str(candado), timeout=10):
        datos = _leer(ruta)
        if datos.get("id") != identificador:
            return
        _proceso(datos, os.getpid())
        _guardar(ruta, datos)

    def actualizar(fase, detalle, anotar=True):
        with FileLock(str(candado), timeout=10):
            if parar.exists() and fase not in FINAL:
                return
            datos.update(fase=fase, detalle=detalle)
            _guardar(ruta, datos)
        if anotar:
            _anotar(detalle)

    abiertos = {}
    ultima = {}
    muestras = {}
    sin_fps = {}
    stream = {"t": float("-inf"), "texto": None, "avisos": None}

    def revisar_stream():
        if time.monotonic() - stream["t"] < INTERVALO_STREAM:
            return
        stream["t"] = time.monotonic()
        try:
            res = _stream(cfg, stream["avisos"])
        except Exception as error:  # noqa: BLE001 - el stream no debe tumbar el test de juegos
            res = (f"Stream: no pude leer OBS ({error}).", stream["avisos"])
        if not res:
            if stream["texto"]:
                _anotar("Stream: OBS se cerró.")
                datos["informes"].pop("Stream (OBS)", None)
            stream.update(texto=None, avisos=None)
            return
        texto, stream["avisos"] = res
        datos["informes"]["Stream (OBS)"] = {"texto": texto}
        if texto != stream["texto"]:
            _anotar(texto)
        stream["texto"] = texto

    try:
        actualizar("esperando", "Test activo. Esperando que abras un juego.")
        while not parar.exists():
            revisar_stream()
            actuales = juegos_abiertos(cfg)
            for pid, nombre in abiertos.items() - actuales.items():
                if _mismo_proceso(pid, nombre):
                    continue  # una ventana oculta no equivale a que el proceso haya terminado
                informe = _informar(visible(nombre), muestras.pop(pid, []), sin_fps.pop(pid, ""))
                mensaje = f"Juego cerrado: {visible(nombre)}. Resumen de lo capturado: {informe}"
                datos["informes"][visible(nombre)] = {"texto": mensaje}
                ultima.pop(pid, None)
                abiertos.pop(pid, None)
                datos["abiertos"] = sorted(map(visible, abiertos.values()))
                actualizar("entre_capturas", mensaje)
            for pid, nombre in actuales.items() - abiertos.items():
                _anotar(f"Juego detectado: {visible(nombre)}.")
                muestras[pid] = []
            abiertos.update(actuales)
            datos["abiertos"] = sorted(map(visible, abiertos.values()))
            if not actuales:
                if datos["fase"] != "esperando":
                    actualizar("esperando", "Test activo. Esperando el siguiente juego.")
                esperar(1)
                continue

            pid = min(actuales, key=lambda p: ultima.get(p, float("-inf")))
            if time.monotonic() - ultima.get(pid, float("-inf")) < INTERVALO:
                if datos["fase"] != "entre_capturas":
                    actualizar("entre_capturas", "Test activo. Esperando la siguiente muestra.", anotar=False)
                esperar(1)
                continue

            nombre = abiertos[pid]

            def avance(texto):
                actualizar("capturando", texto)

            fps_actual, motivo = fps.medir_actual(nombre, avisar=avance, pid=pid, detener=parar.exists)
            if parar.exists():
                break
            latencia = _latencia(cfg)
            muestras[pid].append((fps_actual, latencia))
            if not fps_actual and motivo:
                sin_fps[pid] = f"FPS sin medir: {motivo.rstrip('.')}"
            informe = _informar(visible(nombre), muestras[pid], sin_fps.get(pid, ""))
            datos["informes"][visible(nombre)] = {"texto": informe}
            ultima[pid] = time.monotonic()
            actualizar("entre_capturas", informe)

        actualizar("terminada", "Test detenido.")
    except Exception as error:
        actualizar("interrumpida", f"El test se interrumpió: {error}")
    finally:
        parar.unlink(missing_ok=True)


def avisos_consola():
    """Muestra nuevas líneas del monitor sin bloquear la entrada de Luna."""
    ruta = _registro()

    def seguir():
        posicion = ruta.stat().st_size if ruta.exists() else 0
        while True:
            time.sleep(0.5)
            try:
                with ruta.open("rb") as archivo:
                    archivo.seek(posicion)
                    datos = archivo.read()
                ultima_linea = datos.rfind(b"\n")
                if ultima_linea < 0:
                    continue
                posicion += ultima_linea + 1
                for linea in datos[:ultima_linea + 1].decode("utf-8", errors="replace").splitlines():
                    print(f"\n[Luna] {linea}", flush=True)
            except OSError:
                continue

    threading.Thread(target=seguir, daemon=True).start()


if __name__ == "__main__":
    from . import nucleo

    trabajar(nucleo.cargar_config(), sys.argv[1])
