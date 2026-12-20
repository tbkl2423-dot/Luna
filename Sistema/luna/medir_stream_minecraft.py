"""Mide Minecraft Java mientras OBS emite, sin cambiar el directo."""
import csv
import json
import re
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import psutil
from filelock import FileLock, Timeout

from . import fps, nucleo, obs, optimizar_minecraft, partida, sensores, vigia

META = 600
JAVA = "javaw.exe"
ESTADO_DIRECTO = re.compile(r"==== Streaming (Start|Stop)\b")
FALLO_OBS = re.compile(r"disconnect|reconnect|dropped frames|encoder overload|encoding lag|rendering lag|WASAPI.*failed", re.I)
CONTADORES_OBS = {
    "red": re.compile(r"dropped frames due to insufficient bandwidth/connection stalls:\s*(\d+)", re.I),
    "renderizado": re.compile(r"lagged frames due to rendering lag/stalls:\s*(\d+)", re.I),
    "codificacion": re.compile(r"skipped frames due to encoding lag:\s*(\d+)", re.I),
}


def _directo():
    logs = list((obs.OBS / "logs").glob("*.txt"))
    if not logs:
        return None, False
    ruta = max(logs, key=lambda p: p.name)
    texto = ruta.read_text(encoding="utf-8", errors="replace")
    eventos = ESTADO_DIRECTO.findall(texto)
    return ruta, bool(eventos and eventos[-1] == "Start")


def _java_al_frente():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    hwnd = u.GetForegroundWindow()
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    titulo = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd, titulo, len(titulo))
    if not titulo.value.lower().startswith("minecraft"):
        return None
    try:
        return pid.value if psutil.Process(pid.value).name().lower() == JAVA else None
    except psutil.Error:
        return None


def _java_en_mundo(pid):
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    ventana_mundo = re.compile(r"\bminecraft.*\s[-–]\s.*\b(singleplayer|multiplayer|multijugador|un jugador|realms)\b", re.I)
    encontrado = False

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def buscar(hwnd, _):
        nonlocal encontrado
        candidato = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(candidato))
        if candidato.value != pid or not u.IsWindowVisible(hwnd):
            return True
        titulo = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, titulo, len(titulo))
        encontrado = bool(ventana_mundo.search(titulo.value))
        return not encontrado

    u.EnumWindows(buscar, 0)
    if encontrado:
        return True
    log = optimizar_minecraft.OPCIONES.parent / "logs" / "latest.log"
    try:
        if log.stat().st_mtime < psutil.Process(pid).create_time():
            return False
        with log.open("rb") as archivo:
            archivo.seek(max(0, log.stat().st_size - 65536))
            datos = archivo.read()
    except (OSError, psutil.Error):
        return False
    return any(marca in datos for marca in (b"Starting integrated minecraft server", b"Connecting to ",
                                            b"Logged in with entity id", b"logged in with entity id"))


def _carga_gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,utilization.encoder",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=1,
                           creationflags=sensores.SIN_VENTANA)
        gpu, encoder = r.stdout.splitlines()[0].split(",")
        return float(gpu), float(encoder)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None, None


def _medidor_micro():
    try:
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        coleccion = obs._ini(obs._ini_activo()).get("Basic", "SceneCollectionFile", fallback="MiSistema.json")
        ruta = obs.OBS / "basic" / "scenes" / Path(coleccion).with_suffix(".json")
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        fuente = next(f for f in datos["sources"] if f["id"] == "wasapi_input_capture" and f["mixers"] & 1)
        dispositivo = fuente["settings"]["device_id"]
        if dispositivo == "default":
            dispositivo = AudioUtilities.GetMicrophone().GetId()
        a = next(a for a in AudioUtilities.GetAllDevices() if a.state.name == "Active"
                 and a.id.lower() == dispositivo.lower())
        meter = a._dev.Activate(IAudioMeterInformation._iid_, 23, None).QueryInterface(IAudioMeterInformation)
        return meter, a.FriendlyName, fuente.get("muted", False)
    except Exception:  # La ausencia del sensor nunca equivale a silencio.
        return None, None, None


def _guardar(ruta, valores):
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(valores, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


def _youtube(video_id, probar_medios):
    url = f"https://www.youtube.com/watch?v={video_id}"
    cabecera = {"User-Agent": "Mozilla/5.0"}
    with urlopen(Request(url, headers=cabecera), timeout=8) as respuesta:
        html = respuesta.read().decode("utf-8", errors="replace")
    inicio = re.search(r"ytInitialPlayerResponse\s*=\s*", html)
    if not inicio:
        return {"estado_reproductor": None, "en_directo": None, "motivo": "YouTube no devolvió estado del reproductor"}
    datos, _ = json.JSONDecoder().raw_decode(html[inicio.end():])
    formatos = datos.get("streamingData", {}).get("adaptiveFormats", [])
    video = max((f for f in formatos if f.get("mimeType", "").startswith("video/")),
                key=lambda f: (f.get("height", 0), f.get("fps", 0)), default={})
    estado = {"estado_reproductor": datos.get("playabilityStatus", {}).get("status"),
              "en_directo": bool(datos.get("videoDetails", {}).get("isLive")),
              "titulo": datos.get("videoDetails", {}).get("title"),
              "altura_anunciada": video.get("height"), "fps_anunciados": video.get("fps")}
    if probar_medios:
        medios = {}
        for tipo in ("audio", "video"):
            formato = min((f for f in formatos if f.get("mimeType", "").startswith(tipo + "/") and f.get("url")),
                          key=lambda f: f.get("bitrate", 0), default={})
            enlace = formato.get("url", "")
            destino = urlsplit(enlace)
            if destino.scheme != "https" or not (destino.hostname or "").endswith(".googlevideo.com"):
                medios[tipo] = "sin segmento accesible"
                continue
            try:
                solicitud = Request(enlace, headers={**cabecera, "Range": "bytes=0-2047"})
                with urlopen(solicitud, timeout=8) as respuesta:
                    medios[tipo] = {"http": respuesta.status, "bytes_recibidos": len(respuesta.read(2048))}
            except HTTPError as error:
                medios[tipo] = {"http": error.code, "bytes_recibidos": 0}
            except OSError:
                medios[tipo] = "falló el acceso al segmento"
        estado["acceso_medios"] = medios
    return estado


def observar_youtube(video_id, cfg=None):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return "Usa el identificador de 11 caracteres del directo de YouTube."
    cfg = cfg or nucleo.cargar_config()
    carpeta = partida.carpeta(cfg)
    progreso = carpeta / "minecraft-java-stream-estado.json"
    salida = carpeta / f"youtube-{video_id}-verificacion.json"
    if salida.exists():
        salida = carpeta / f"youtube-{video_id}-{datetime.now():%Y%m%d-%H%M%S}-verificacion.json"
    informe = {"video_id": video_id, "muestras": []}
    limite = time.monotonic() + 25 * 60
    while time.monotonic() < limite:
        comprobar_medios = not informe["muestras"]
        try:
            estado = _youtube(video_id, comprobar_medios)
        except HTTPError as error:
            estado = {"estado_reproductor": None, "en_directo": None, "http": error.code}
        except (OSError, ValueError):
            estado = {"estado_reproductor": None, "en_directo": None, "motivo": "sin respuesta verificable de YouTube"}
        try:
            estado["obs"] = obs.auditar_directo(medir_red=comprobar_medios)
        except (OSError, ValueError) as error:
            estado["obs"] = {"error": type(error).__name__}
        informe["muestras"].append({"hora": datetime.now().isoformat(timespec="seconds"), **estado})
        captura = json.loads(progreso.read_text(encoding="utf-8")) if progreso.exists() else {}
        informe["captura"] = captura.get("captura")
        _guardar(salida, informe)
        if captura.get("estado") in {"completa", "incompleta"}:
            return f"Verificación de YouTube guardada en {salida}."
        time.sleep(30)


def _leer_fps(csv_fps, pid, segundos):
    if not csv_fps.exists():
        return {}, 0
    with csv_fps.open(encoding=fps.codificacion_csv(csv_fps), errors="replace", newline="") as archivo:
        cadenas = Counter(r.get("SwapChainAddress") for r in csv.DictReader(archivo)
                          if r.get("ProcessID") == str(pid))
    if not cadenas:
        return {}, 0
    cadena = cadenas.most_common(1)[0][0]
    grupos = {}
    for t, ms in fps.leer_cuadros(csv_fps, JAVA, pid=pid, cadena=cadena):
        if int(t) in segundos:
            grupos.setdefault(int(t), []).append(ms)
    if not grupos:
        return {}, 0
    tasas = [1000 * len(v) / sum(v) for v in grupos.values()]
    return {**fps.resumen([ms for v in grupos.values() for ms in v]), "minimo_segundo": round(min(tasas), 1),
            "maximo_segundo": round(max(tasas), 1), "mediana_segundo": round(statistics.median(tasas), 1)}, len(grupos)


def correr(cfg=None, espera_min=20, *, perfil=None):
    cfg = cfg or nucleo.cargar_config()
    ruta = partida.carpeta(cfg) / "minecraft-java-stream.lock"
    try:
        with FileLock(str(ruta), timeout=0):
            return _medir(cfg, espera_min, perfil)
    except Timeout:
        return "MiSistema ya tiene una medición de Minecraft Java abierta."


def _medir(cfg, espera_min, perfil):
    from .centinela import notificar

    carpeta = partida.carpeta(cfg)
    progreso = carpeta / "minecraft-java-stream-estado.json"
    _guardar(progreso, {"estado": "esperando directo y mundo de Minecraft", "segundos": 0, "perfil": perfil})
    limite = time.monotonic() + espera_min * 60
    while time.monotonic() < limite:
        ruta_obs, emite = _directo()
        proceso = optimizar_minecraft.proceso_minecraft() if emite else None
        pid = proceso.pid if proceso else None
        if pid and (perfil is None or _java_en_mundo(pid)):
            break
        time.sleep(2)
    else:
        _guardar(progreso, {"estado": "no empezó el directo con Minecraft en primer plano", "segundos": 0})
        return

    if any((p.info["name"] or "").lower() == "presentmon.exe" for p in psutil.process_iter(["name"])):
        _guardar(progreso, {"estado": "PresentMon ya está ocupado", "segundos": 0})
        return
    token = datetime.now().strftime("%Y%m%d-%H%M%S")
    etiqueta = f"{perfil}-sin-ia" if perfil else "sin-ia"
    base = carpeta / f"{token}-minecraft-java-stream-{etiqueta}"
    csv_fps = base.with_name(base.name + "-fps.csv")
    marca = csv_fps.with_suffix(".csv.inicio")
    stop = base.with_suffix(".detener")
    automatico = cfg["vigia"]["modo_juego_auto"]
    if automatico:
        cfg["vigia"]["modo_juego_auto"] = False
        nucleo.guardar_config(cfg)
    hilo = None
    segundos = set()
    muestras = []
    errores = []
    configuracion = optimizar_minecraft.leer() if optimizar_minecraft.OPCIONES.exists() else {}
    esperado = optimizar_minecraft.PERFILES.get(perfil, {})
    claves = (*(esperado or optimizar_minecraft.MAXIMO), "preferredGraphicsBackend", "fullscreen")
    resultado = {"inicio": None, "meta_segundos": META, "pid_java": pid, "perfil": perfil,
                 "ajustes_guardados": {k: configuracion[k] for k in claves if k in configuracion}}
    if esperado:
        resultado["diferencias_perfil"] = {k: {"guardado": configuracion.get(k), "esperado": valor}
                                           for k, valor in esperado.items()
                                           if configuracion.get(k) != valor}
    try:
        # El bloqueo de Inicio evita interrupciones incluso en una línea base sin optimización.
        resultado["bloqueo_inicio_solicitado"] = vigia.bloquear_tecla_windows(cfg)
        espera = time.monotonic() + 45
        while vigia._estado(cfg).exists() and time.monotonic() < espera:
            time.sleep(1)
        resultado["optimizacion_pausada"] = not vigia._estado(cfg).exists()
        if not resultado["optimizacion_pausada"]:
            errores.append("La vigía no confirmó la restauración del modo juego. La línea base sin optimización quedó sin verificar.")
        try:
            resultado["modelos_ollama"] = nucleo.modelos_en_vram(cfg)
        except OSError:
            resultado["modelos_ollama"] = None
        obs_offset = ruta_obs.stat().st_size
        medidor, micro, micro_muted = _medidor_micro()
        # PresentMon #748: el seguimiento hasta pantalla puede dejar el CSV sin filas en Windows 11 build 26300.
        # La prueba usa intervalos entre presentaciones. Los datos de GPU y OBS se leen por separado.
        version_windows = getattr(sys, "getwindowsversion", lambda: None)()
        solo_presentados = getattr(version_windows, "build", None) == 26300
        resultado["presentmon_solo_presentados"] = solo_presentados
        hilo = partida.iniciar_fps(cfg, JAVA, csv_fps, stop, pid=pid, solo_presentados=solo_presentados)
        limite = time.monotonic() + 90
        while hilo and hilo.is_alive() and not marca.exists() and time.monotonic() < limite:
            time.sleep(0.25)
        if not marca.exists():
            errores.append((hilo.estado.get("error") if hilo else None) or "PresentMon no confirmó el inicio.")
        else:
            inicio = datetime.fromisoformat(marca.read_text(encoding="ascii").strip())
            resultado["inicio"] = inicio.isoformat()
            ultimo = -1
            p = psutil.Process(pid)
            obs_proceso = next((p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "obs64.exe"), None)
            if obs_proceso:
                obs_proceso.cpu_percent(None)
            ultimo_hardware = -5
            bytes_fps = None
            ultimo_avance_fps = 0
            limite = time.monotonic() + 25 * 60
            psutil.cpu_percent(None)
            while time.monotonic() < limite and len(segundos) < META:
                t = time.monotonic()
                segundo = int((datetime.now() - inicio).total_seconds())
                if segundo >= 0 and segundo > ultimo:
                    if _directo() != (ruta_obs, True) or not p.is_running() or not hilo.is_alive():
                        errores.append("La emisión, Minecraft o PresentMon se detuvieron antes de completar el tiempo solicitado.")
                        break
                    ultimo = segundo
                    frente = _java_al_frente() == pid
                    pico = None
                    if medidor:
                        try:
                            pico = medidor.GetPeakValue()
                        except Exception:
                            medidor = None
                    if frente:
                        segundos.add(segundo)
                    obs_cpu = obs_proceso.cpu_percent(None) / psutil.cpu_count() if obs_proceso and obs_proceso.is_running() else None
                    gpu = encoder = None
                    if segundo - ultimo_hardware >= 5:
                        ultimo_hardware = segundo
                        gpu, encoder = _carga_gpu() if perfil else (None, None)
                    muestras.append({"segundo": segundo, "minecraft_al_frente": frente, "mic_pico": pico,
                                     "cpu_pct": psutil.cpu_percent(None), "ram_pct": psutil.virtual_memory().percent,
                                     "obs_cpu_pct": obs_cpu, "gpu_pct": gpu, "encoder_gpu_pct": encoder})
                    if segundo % 10 == 0:
                        try:
                            with csv_fps.open("rb") as datos_fps:
                                nuevos_bytes = datos_fps.seek(0, 2)
                            if bytes_fps is None or nuevos_bytes > bytes_fps:
                                ultimo_avance_fps = len(segundos)
                            bytes_fps = nuevos_bytes
                        except OSError:
                            bytes_fps = None
                        _guardar(progreso, {"estado": "midiendo", "segundos": len(segundos), "captura": base.name,
                                            "perfil": perfil, "bytes_fps": bytes_fps,
                                            "sin_avance_fps": (len(segundos) - ultimo_avance_fps) if bytes_fps is not None else None})
                time.sleep(max(0, 0.25 - (time.monotonic() - t)))
        if muestras:
            with base.with_suffix(".csv").open("w", encoding="utf-8", newline="") as archivo:
                w = csv.DictWriter(archivo, fieldnames=muestras[0])
                w.writeheader()
                w.writerows(muestras)
        with ruta_obs.open("rb") as archivo:
            archivo.seek(obs_offset)
            eventos = archivo.read().decode("utf-8", errors="replace").splitlines()
        avisos_obs = [re.sub(r"rtmps?://\S+", "[servidor]", l) for l in eventos if FALLO_OBS.search(l)]
        picos = [m["mic_pico"] for m in muestras if m["mic_pico"] is not None]
        contadores = {clave: int(m[-1]) for clave, patron in CONTADORES_OBS.items()
                      if (m := patron.findall("\n".join(eventos)))}
        resultado.update(obs_log=ruta_obs.name, avisos_obs=avisos_obs, obs_contadores_de_salida=contadores or None,
                         microfono=micro, microfono_silenciado_obs=micro_muted,
                         microfono_muestras=len(picos), microfono_pico=max(picos) if picos else None,
                         microfono_muestras_con_senal=sum(p > 0.001 for p in picos) if picos else None)
    finally:
        try:
            if hilo:
                stop.write_text("fin", encoding="utf-8")
                hilo.join(timeout=45)
                if not hilo.is_alive():
                    stop.unlink(missing_ok=True)
        finally:
            if automatico:
                actual = nucleo.cargar_config()
                actual["vigia"]["modo_juego_auto"] = True
                nucleo.guardar_config(actual)
    try:
        m, cubiertos = _leer_fps(csv_fps, pid, segundos)
    except OSError as error:
        errores.append(f"No se pudo leer la captura de PresentMon: {error}")
        m, cubiertos = {}, 0
    perdidos_presentmon = _desbordamientos_presentmon(csv_fps)
    cobertura_valida = len(segundos) == META and cubiertos >= META * 0.95 and not perdidos_presentmon
    if perdidos_presentmon:
        errores.append(f"PresentMon descartó {perdidos_presentmon} eventos por saturación del búfer de medición.")
    if not cobertura_valida and cubiertos < len(segundos):
        errores.append(f"PresentMon aportó FPS en {cubiertos} de {len(segundos)} segundos jugados.")
    resultado.update(segundos_en_primer_plano=len(segundos), segundos_con_fps=cubiertos,
                     fps=(m or None) if cobertura_valida else None, fps_parciales=(m or None) if not cobertura_valida else None,
                     eventos_perdidos_presentmon=perdidos_presentmon,
                     errores=errores, fin=datetime.now().isoformat(), estado="completa" if cobertura_valida else "incompleta")
    mediciones = [m for m in muestras if m["minecraft_al_frente"]]
    resultado["recursos"] = {}
    for campo in ("cpu_pct", "ram_pct", "obs_cpu_pct", "gpu_pct", "encoder_gpu_pct"):
        valores = [m[campo] for m in mediciones if m[campo] is not None]
        if valores:
            resultado["recursos"][campo] = {"promedio": round(statistics.mean(valores), 1), "maximo": round(max(valores), 1)}
    _guardar(base.with_suffix(".json"), resultado)
    _guardar(progreso, {**resultado, "captura": base.name})
    notificar(f"Minecraft Java: {len(segundos)} segundos en primer plano, {cubiertos} con datos de FPS. "
              "MiSistema guardó el informe.", titulo="Prueba terminada")


def _desbordamientos_presentmon(csv_fps):
    ruta = csv_fps.with_suffix(".csv.errores")
    if not ruta.exists():
        return None
    texto = ruta.read_text(encoding=fps.codificacion_csv(ruta), errors="replace")
    return sum(int(n) for n in re.findall(r"(\d+) overflowed present events", texto, re.I))
