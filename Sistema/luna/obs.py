"""`luna configura mi OBS ...` (2026-12-08): dos perfiles de OBS (Stream y Grabar) + una colección de escenas con el
audio separado por pistas, según los sensores de la PC y de la red.

1. MiSistema reúne GPU, CPU, RAM, espacio de grabación, micrófono, red y plataforma configurada.
2. Calcula dos perfiles. Para emitir reserva ancho de banda. Para grabar elige calidad según el hardware y el disco.
3. Respalda y actualiza los perfiles. Conserva las escenas y sesiones de plataforma que ya existen.

Pistas de audio (iguales en los dos perfiles):
  1 Mezcla (lo que va al stream)  2 Juego  3 Micrófono  4 Discord  5 Brave  6 Escritorio (todo, de respaldo)
"""
import configparser
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

import psutil
from pydantic import BaseModel, Field

from . import sensores
from .herramientas.sistema import bitacora

OBS = Path(os.environ.get("APPDATA", "")) / "obs-studio"
PISTAS = {1: "Mezcla (stream)", 2: "Juego", 3: "Micrófono", 4: "Discord", 5: "Brave", 6: "Escritorio (todo)"}
RESOLUCIONES = {"1080p": (1920, 1080), "936p": (1664, 936), "720p": (1280, 720)}
ENCODERS = {"h264": "obs_nvenc_h264_tex", "hevc": "obs_nvenc_hevc_tex", "av1": "obs_nvenc_av1_tex"}
TOPE_PLATAFORMA = {"YouTube": 12000, "Twitch": 6000}  # kbps máximos razonables de cada servicio
PERFILES = {"stream": ("MiSistema Stream", "MiSistema_Stream"), "grabar": ("MiSistema Grabar", "MiSistema_Grabar")}
COLECCION = "MiSistema"


class Stream(BaseModel):
    resolucion: Literal["1080p", "936p", "720p"]
    fps: Literal[30, 60]
    bitrate_kbps: int = Field(ge=1500, le=12000)
    codec: Literal["h264", "hevc", "av1"]


class Grabar(BaseModel):
    resolucion: Literal["1080p", "936p", "720p"]
    fps: Literal[30, 60]
    codec: Literal["h264", "hevc", "av1"]
    calidad_cq: int = Field(ge=14, le=28, description="CQP de NVENC: menor = mejor calidad y archivos más grandes")


class Plan(BaseModel):
    stream: Stream | None
    grabar: Grabar
    motivo: str = Field(min_length=60, max_length=900)


# ---------------- Datos (código, sin IA) ----------------

def _ps_json(script):
    import subprocess
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + script], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=60).stdout.strip()
    return json.loads(out) if out else []


def microfonos():
    """[(nombre, device_id de OBS)] de los micrófonos activos."""
    r = _ps_json("Get-PnpDevice -Class AudioEndpoint -PresentOnly | Where-Object { $_.Status -eq 'OK' -and "
                 "$_.InstanceId -like 'SWD\\MMDEVAPI\\{0.0.1.*' } | ForEach-Object { @{n=$_.FriendlyName; "
                 "id=$_.InstanceId.Substring(13).ToLower()} } | ConvertTo-Json -Compress")
    r = r if isinstance(r, list) else [r]
    return [(m["n"], m["id"]) for m in r]


def elegir_micro(cfg, micros):
    """Preferido en config obs.microfono (texto en el nombre); si no, el primero."""
    pref = (cfg.get("obs") or {}).get("microfono", "Maono")
    return next((m for m in micros if pref.lower() in m[0].lower()), micros[0] if micros else ("", "default"))


def plataforma():
    perfiles = OBS / "basic" / "profiles"
    for carpeta in (PERFILES["stream"][1], _perfil_actual()):
        try:
            s = json.loads((perfiles / carpeta / "service.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        nombre = (s.get("settings") or {}).get("service", "")
        if nombre:
            return "YouTube" if "youtube" in nombre.lower() else "Twitch" if "twitch" in nombre.lower() else nombre
    return "Sin plataforma identificada"


def _escenas_al_aire(texto, modo_estudio_guardado=False):
    eventos = re.finditer(
        r"^(?:\d{2}:\d{2}:\d{2}\.\d+: )?(?:Switched to (?P<modo>Preview/Program|regular Preview) mode|"
        r"(?P<cambio>User switched Program to scene|User switched to scene|Switched to scene) '(?P<escena>.+)')$",
        texto, re.M,
    )
    eventos = list(eventos)
    modo_estudio = modo_estudio_guardado and not any(e["modo"] for e in eventos)
    programa = previa = None
    for evento in eventos:
        if evento["modo"]:
            modo_estudio = evento["modo"] == "Preview/Program"
            previa = programa if modo_estudio else None
        elif evento["cambio"] == "User switched Program to scene":
            programa = evento["escena"]
        elif modo_estudio:
            previa = evento["escena"]
        else:
            programa = evento["escena"]
    return programa, previa, modo_estudio


def auditar_directo(*, medir_red=True, cfg=None):
    """Contrasta lo que OBS cargó con el estado grabado de la escena y con los sensores."""
    logs = sorted((OBS / "logs").glob("*.txt"))
    texto = logs[-1].read_text(encoding="utf-8", errors="replace") if logs else ""
    eventos = list(re.finditer(r"==== Streaming (Start|Stop)\b", texto))
    emite = bool(eventos and eventos[-1][1] == "Start")
    tramo = texto[eventos[-1].start():] if emite else texto
    ajustes = _ini(_ini_activo())
    en_programa, previa, modo_estudio = _escenas_al_aire(
        texto, ajustes.getboolean("BasicWindow", "PreviewProgramMode", fallback=False),
    )
    carpeta = ajustes.get("Basic", "ProfileDir", fallback="")
    archivo = ajustes.get("Basic", "SceneCollectionFile", fallback="MiSistema.json")
    ruta = OBS / "basic" / "scenes" / Path(archivo).with_suffix(".json")
    try:
        coleccion = json.loads(ruta.read_text(encoding="utf-8"))
        fuentes = coleccion["sources"]
        if modo_estudio and en_programa is None:
            en_programa = coleccion.get("current_program_scene") or None
    except (OSError, ValueError, KeyError):
        fuentes = []
    escena = next((f for f in fuentes if f.get("id") == "scene" and f.get("name") == en_programa), {})
    visibles = {item["name"] for item in escena.get("settings", {}).get("items", []) if item.get("visible", True)}
    perfil = _ini(OBS / "basic" / "profiles" / carpeta / "basic.ini")
    pista = min(6, max(1, perfil.getint("AdvOut", "TrackIndex", fallback=1)))
    salida = OBS / "basic" / "profiles" / carpeta / "streamEncoder.json"
    try:
        bitrate = json.loads(salida.read_text(encoding="utf-8")).get("bitrate")
    except (OSError, ValueError):
        bitrate = None
    audio = [{"fuente": f["name"], "en_escena": f["name"] in visibles, "silenciada": f.get("muted", False),
              "pista_directo_asignada": bool(f.get("mixers", 0) & (1 << (pista - 1)))}
             for f in fuentes if str(f.get("id", "")).startswith("wasapi_") or f.get("settings", {}).get("capture_audio")]
    gpu_capture = any(f.get("id") in {"game_capture", "window_capture"} and f.get("name") in visibles for f in fuentes)
    captura = re.findall(r"\[game-capture: '[^']+'\].*(shared texture capture successful|capture stopped|capture window no longer exists)", texto, re.I)
    redes = re.findall(r"^.*(?:reconnecting|disconnected|connection stalls|dropped frames).*$", tramo, re.I | re.M)
    red = None
    if medir_red:
        from . import nucleo, red_router

        cfg = cfg or nucleo.cargar_config()
        muestra = red_router.ultima(cfg)
        guardada = sensores.velocidad_guardada(cfg)
        red = {"latencia_tcp_cloudflare": muestra.get("wan", {}), "sensor": muestra,
               "ultima_subida_mbps": guardada.get("subida_mbps"), "fecha_velocidad": guardada.get("fecha")}
    avisos = []
    if en_programa and not gpu_capture:
        avisos.append(f"La escena al aire es {en_programa}; no tiene una fuente dedicada de captura del juego visible.")
    if any(a["en_escena"] and a["pista_directo_asignada"] and not a["silenciada"]
           for a in audio if a["fuente"] == "Escritorio (todo)"):
        avisos.append("Escritorio entra en la mezcla del directo; revisa duplicación con las fuentes por aplicación.")
    return {"en_directo": emite, "escena_programa": en_programa, "escena_vista_previa": previa,
            "modo_estudio": modo_estudio, "fuentes_visibles": sorted(visibles),
            "captura_juego_en_escena": gpu_capture, "ultimo_evento_captura": captura[-1] if captura else None,
            "video": {k: perfil.get("Video", k, fallback=None) for k in ("OutputCX", "OutputCY", "FPSCommon")},
            "codificador": perfil.get("AdvOut", "Encoder", fallback=None), "bitrate_configurado_kbps": bitrate,
            "pista_directo": pista, "audio_fuentes": audio, "red": red,
            "avisos_red_obs": len(redes), "hallazgos": avisos}


def _ini_activo():
    """OBS 31+ guarda el perfil/escenas activos en user.ini; los anteriores, en global.ini."""
    return OBS / "user.ini" if (OBS / "user.ini").exists() else OBS / "global.ini"


def _perfil_actual():
    """Perfil del usuario del que se copian los nuevos (nunca uno de MiSistema: se borraría a sí mismo)."""
    g = configparser.ConfigParser(interpolation=None, strict=False)
    g.optionxform = str
    g.read(_ini_activo(), encoding="utf-8-sig")
    d = g.get("Basic", "ProfileDir", fallback=None)
    if d and not d.startswith("MiSistema") and (OBS / "basic" / "profiles" / d).exists():
        return d
    carpeta = OBS / "basic" / "profiles"
    return next((p.name for p in carpeta.glob("*") if p.is_dir() and not p.name.startswith("MiSistema")), d or "")


def monitor():
    v = _ps_json("Get-CimInstance Win32_VideoController | Where-Object CurrentHorizontalResolution | Select-Object -First 1 "
                 "Name, CurrentHorizontalResolution, CurrentVerticalResolution, CurrentRefreshRate | ConvertTo-Json -Compress")
    return v[0] if isinstance(v, list) else v


def datos(cfg):
    from . import red_router

    print("  [obs] consultando el sensor continuo y la velocidad guardada...")
    muestra = red_router.ultima(cfg)
    tipo = muestra.get("tipo")
    v = sensores.velocidad_guardada(cfg)
    m = monitor()
    micros = microfonos()
    gpu = m.get("Name", "")
    cpu = _ps_json("Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name | ConvertTo-Json")
    ruta = Path(_carpeta_grabar(cfg))
    volumen = next((p for p in (ruta, *ruta.parents) if p.exists()), None)
    libre = shutil.disk_usage(volumen).free / 2**30 if volumen else 0
    logs = sorted((OBS / "logs").glob("*.txt"), key=lambda f: f.stat().st_mtime, reverse=True)
    reciente = logs[0].read_text(encoding="utf-8", errors="replace") if logs else ""
    nvenc = "NVIDIA" in gpu and ("obs_nvenc_h264_tex (" in reciente or "RTX" in gpu)
    av1 = nvenc and ("obs_nvenc_av1_tex (" in reciente or any(x in gpu for x in ("RTX 40", "RTX 50")))
    return {"subida_mbps": v.get("subida_mbps") or 0.0, "red": tipo or "sin red", "gpu": gpu,
            "latencia": muestra.get("wan", {}), "cpu": cpu, "nucleos": psutil.cpu_count(logical=False),
            "ram_gib": round(psutil.virtual_memory().total / 2**30, 1), "libre_gib": round(libre, 1),
            "ancho": m.get("CurrentHorizontalResolution") or 1920, "nvenc": nvenc, "av1": av1,
            "monitor": f"{m.get('CurrentHorizontalResolution')}x{m.get('CurrentVerticalResolution')} a "
                       f"{m.get('CurrentRefreshRate')} Hz", "micros": micros, "micro": elegir_micro(cfg, micros),
            "plataforma": plataforma(), "carpeta_grabar": str(ruta)}


def _carpeta_grabar(cfg):
    # D: tiene sectores dañados (2026-12-08): las grabaciones van a E:, que está sano.
    return (cfg.get("obs") or {}).get("carpeta_grabaciones", r"E:\Videos\OBS")


def ultima_grabacion(cfg):
    """Encuentra la grabación OBS más reciente en la carpeta configurada."""
    carpeta = Path(_carpeta_grabar(cfg))
    candidatos = [p for p in carpeta.glob("*") if p.is_file() and p.suffix.lower() in
                  {".mkv", ".mp4", ".mov", ".flv", ".webm"}]
    if not candidatos:
        raise FileNotFoundError(f"No encontré grabaciones en {carpeta}")
    return max(candidatos, key=lambda p: p.stat().st_mtime)


def analizar_audio(ruta, ffmpeg=None, ffprobe="ffprobe"):
    """Mide pico, RMS y muestras a escala completa por pista de audio de una grabación."""
    archivo = Path(ruta).expanduser()
    if not archivo.is_file():
        raise FileNotFoundError(f"No encuentro la grabación: {archivo}")
    if ffmpeg is None:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    if shutil.which(ffprobe):
        probe = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-of", "json", str(archivo)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        streams = json.loads(probe.stdout).get("streams", []) if probe.returncode == 0 else []
        audio = [s for s in streams if s.get("codec_type") == "audio"]
    else:
        probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(archivo)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
        audio = [{"index": int(match[1])} for match in re.finditer(r"Stream #\d+:(\d+).*Audio:", probe.stderr)]
    if not audio:
        raise ValueError("La grabación no contiene pistas de audio legibles.")
    resultados = []
    for i, stream in enumerate(audio):
        proceso = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", str(archivo), "-map",
                                  f"0:{stream['index']}", "-af", "volumedetect", "-f", "null", "NUL"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        texto = proceso.stderr
        pico = re.search(r"max_volume:\s*(-?inf|-?[\d.]+) dB", texto)
        rms = re.search(r"mean_volume:\s*(-?inf|-?[\d.]+) dB", texto)
        if proceso.returncode or not pico or not rms:
            raise RuntimeError(f"Falló el análisis de la pista de audio {i + 1}.")
        pico_db = float(pico[1]) if pico[1] != "-inf" else None
        rms_db = float(rms[1]) if rms[1] != "-inf" else None
        nombre = PISTAS.get(i + 1, f"Pista {i + 1}")
        # Mantiene margen para picos transitorios y no sube ninguna ganancia automáticamente.
        reduccion = min(18.0, max(0.0, pico_db + 6.0)) if pico_db is not None else 0.0
        sin_senal = rms_db is None or rms_db <= -80.0
        resultados.append({"pista": i + 1, "nombre": nombre, "stream": stream["index"],
                           "pico_dbfs": pico_db, "promedio_dbfs": rms_db,
                           "clipping": pico_db is not None and pico_db >= -0.1, "sin_senal": sin_senal,
                           "reducir_db": round(reduccion, 1)})
    hallazgos = []
    for pista in resultados:
        if pista["sin_senal"]:
            hallazgos.append(f"{pista['nombre']}: sin señal útil (promedio {pista['promedio_dbfs']} dBFS); revisa la captura de esa fuente.")
        else:
            hallazgos.append(f"{pista['nombre']}: pico {pista['pico_dbfs']} dBFS, promedio {pista['promedio_dbfs']} dBFS"
                             + ("; clipping detectado" if pista["clipping"] else ""))
    return {"archivo": str(archivo), "pistas": resultados, "hallazgos": hallazgos}


def aplicar_niveles_audio(analisis):
    """Guarda reducciones medidas en la colección de escenas, conservando un respaldo y evitando pisar OBS abierto."""
    if any((p.info["name"] or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"])):
        raise RuntimeError("Cierra OBS antes de aplicar los niveles. El análisis no cambia el mezclador por sí solo.")
    ruta = OBS / "basic" / "scenes" / f"{COLECCION}.json"
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    bajadas = {p["nombre"]: p["reducir_db"] for p in analisis["pistas"] if p["reducir_db"] > 0}
    if not bajadas:
        return "Ninguna pista supera el objetivo de pico de -6 dBFS. No cambié niveles."
    respaldo = ruta.with_name(f"{ruta.stem}.antes-audio-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(ruta, respaldo)
    cambios = []
    for fuente in datos.get("sources", []):
        reduccion = bajadas.get(fuente.get("name"))
        if reduccion is None or fuente.get("id") == "scene":
            continue
        volumen = float(fuente.get("volume", 1.0))
        fuente["volume"] = volumen * (10 ** (-reduccion / 20))
        cambios.append(f"{fuente['name']}: -{reduccion:g} dB")
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    json.loads(temporal.read_text(encoding="utf-8"))
    temporal.replace(ruta)
    return "Niveles guardados para el próximo inicio de OBS: " + ", ".join(cambios) + f". Respaldo: {respaldo}"


# ---------------- Selección desde los sensores ----------------


# CATÁLOGO CERRADO de perfiles probados para RTX 4060 Ti 8 GB + Ryzen 7 5800X + 16 GB (NVENC p5/hq, keyframe 2 s,
# 2 B-frames). Luna solo ELIGE de aquí; nunca inventa valores. Un perfil nuevo = una entrada en
# config.json -> obs.catalogo (mismo formato); estos son los de fábrica. La grabación va a más calidad que el stream:
# no la limita la subida, solo el disco.
CATALOGO = {
    "stream": [  # del mejor al más ligero; se toma el primero que cabe (Twitch topa en 6000, YouTube no)
        {"nombre": "1080p60-9000", "resolucion": "1080p", "fps": 60, "bitrate_kbps": 9000, "codec": "h264", "nvenc": True},
        {"nombre": "1080p60-8000", "resolucion": "1080p", "fps": 60, "bitrate_kbps": 8000, "codec": "h264", "nvenc": True},
        {"nombre": "1080p60-6000", "resolucion": "1080p", "fps": 60, "bitrate_kbps": 6000, "codec": "h264", "nvenc": True},
        {"nombre": "936p60-6000", "resolucion": "936p", "fps": 60, "bitrate_kbps": 6000, "codec": "h264", "nvenc": True},
        {"nombre": "720p60-4500", "resolucion": "720p", "fps": 60, "bitrate_kbps": 4500, "codec": "h264", "nvenc": True},
        {"nombre": "720p30-3000", "resolucion": "720p", "fps": 30, "bitrate_kbps": 3000, "codec": "h264", "nvenc": False},
        {"nombre": "720p30-2000", "resolucion": "720p", "fps": 30, "bitrate_kbps": 2000, "codec": "h264", "nvenc": False},
    ],
    "grabar": [
        {"nombre": "calidad-av1-cq18", "resolucion": "1080p", "fps": 60, "codec": "av1", "calidad_cq": 18, "min_libre_gib": 150},
        {"nombre": "equilibrado-av1-cq20", "resolucion": "1080p", "fps": 60, "codec": "av1", "calidad_cq": 20, "min_libre_gib": 40},
        {"nombre": "equilibrado-h264-cq20", "resolucion": "1080p", "fps": 60, "codec": "h264", "calidad_cq": 20, "min_libre_gib": 60},
        {"nombre": "ligero-h264-cq23", "resolucion": "720p", "fps": 30, "codec": "h264", "calidad_cq": 23, "min_libre_gib": 2},
    ],
}


def catalogo(cfg=None):
    """El catálogo de config.json (si lo hay), validado con los mismos esquemas y rangos seguros; si una entrada no
    pasa, no se usa (un perfil mal escrito nunca llega a OBS)."""
    c = ((cfg or {}).get("obs") or {}).get("catalogo") or CATALOGO
    bueno = {"stream": [], "grabar": []}
    for clave, modelo in (("stream", Stream), ("grabar", Grabar)):
        for p in c.get(clave, []):
            try:
                modelo.model_validate({k: v for k, v in p.items() if k in modelo.model_fields})
                bueno[clave].append(p)
            except (ValueError, TypeError):
                continue
    return bueno


def calcular_plan(d, cat=None):
    """Elige del catálogo el MEJOR perfil que cabe en lo medido (subida, red, disco, NVENC/AV1). Código, sin IA."""
    cat = cat or catalogo()
    latencia = d["latencia"]
    inestable = (latencia.get("perdida_pct") or 0) > 0 or (latencia.get("jitter_ms") or 0) > 15
    margen = 0.65 if d["red"] == "cable" else 0.50
    if inestable:
        margen = min(margen, 0.45)
    presupuesto = d["subida_mbps"] * 1000 * margen - 160  # 160 kbps de audio
    tope = TOPE_PLATAFORMA.get(d["plataforma"], 6000)
    full_hd = d["ancho"] >= 1920
    avisos = []
    elegido = next((p for p in cat["stream"] if p["bitrate_kbps"] <= min(presupuesto, tope)
                    and (d["nvenc"] or not p.get("nvenc")) and (full_hd or p["resolucion"] != "1080p")), None)
    stream = Stream(**{k: elegido[k] for k in Stream.model_fields}) if elegido else None
    if not elegido:
        avisos.append("La subida medida no alcanza ningún perfil de directo del catálogo. Se prepara solo la grabación.")
    grab = next((p for p in cat["grabar"] if d["libre_gib"] >= p.get("min_libre_gib", 0)
                 and (p["codec"] != "av1" or d["av1"]) and (d["nvenc"] or p["codec"] == "h264")
                 and (full_hd or p["resolucion"] != "1080p")), cat["grabar"][-1])
    grabar = Grabar(**{k: grab[k] for k in Grabar.model_fields})
    if d["libre_gib"] < 25:
        avisos.append(f"Solo hay {d['libre_gib']} GiB libres para grabar: perfil de grabación ligero.")
    motor = "NVENC de la GPU" if d["nvenc"] else "x264 por CPU"
    motivo = (f"Del catálogo: stream «{elegido['nombre'] if elegido else 'ninguno'}» y grabación «{grab['nombre']}». "
              f"Subida medida {d['subida_mbps']} Mbps por {d['red']} (se reserva margen para el juego), {motor}, "
              f"{d['libre_gib']} GiB libres en la unidad de grabación.")
    return Plan(stream=stream, grabar=grabar, motivo=motivo), avisos


# ---------------- En vivo y medición antes/después (código) ----------------

def _abierto():
    return any((p.info["name"] or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"]))


def en_vivo():
    """None si OBS no está transmitiendo ni grabando; si no, "transmitiendo" o "grabando". Mientras esté en vivo,
    Luna NO toca OBS."""
    if not _abierto():
        return None
    logs = sorted((OBS / "logs").glob("*.txt"), key=lambda f: f.stat().st_mtime)
    if not logs:
        return None
    texto = logs[-1].read_text(encoding="utf-8", errors="replace")
    for tipo, nombre in (("Streaming", "transmitiendo"), ("Recording", "grabando")):
        eventos = re.findall(rf"==== {tipo} (Start|Stop) ", texto + " ")
        if eventos and eventos[-1] == "Start":
            return nombre
    return None


def metricas_log(texto):
    """Fotogramas perdidos de una sesión de OBS, leídos de su registro: por codificación (retraso de NVENC/x264),
    por render y por red. None en lo que la sesión no tuvo."""
    def pct(patron):
        m = re.findall(patron, texto, re.I)
        if not m:
            return None
        malos, total = (int(x) for x in m[-1][:2])
        return round(100 * malos / total, 2) if total else 0.0
    red = re.findall(r"dropped frames due to insufficient bandwidth/connection stalls:\s*\d+\s*(?:/\s*\d+\s*)?\(([\d.]+)%\)",
                     texto, re.I)
    return {"codificacion_pct": pct(r"skipped frames due to encoding lag:\s*(\d+)\s*/\s*(\d+)"),
            "render_pct": pct(r"lagged frames due to rendering lag/stalls:\s*(\d+)\s*/\s*(\d+)"),
            "red_pct": float(red[-1]) if red else None,
            "stream": "==== Streaming Start" in texto, "grabacion": "==== Recording Start" in texto}


def _sesiones():
    """[(fecha_fin, archivo, métricas)] de los registros de OBS con una sesión terminada, del más viejo al más nuevo."""
    r = []
    for f in sorted((OBS / "logs").glob("*.txt"), key=lambda x: x.stat().st_mtime):
        texto = f.read_text(encoding="utf-8", errors="replace")
        if "skipped frames due to encoding lag" in texto:
            r.append((datetime.fromtimestamp(f.stat().st_mtime), f, metricas_log(texto)))
    return r


def _ultimo_cambio():
    from .herramientas.sistema import leer_bitacora
    cambios = [e for e in leer_bitacora(500) if e["herramienta"] == "obs_perfiles" and e["estado"] == "aplicado"]
    return (datetime.fromisoformat(cambios[-1]["fecha"]), cambios[-1]) if cambios else (None, None)


def _sensores_entre(cfg, inicio, fin):
    """GPU/CPU promedio y máximo de la Vigía durante la sesión (la base de medición es la misma 24/7)."""
    import sqlite3
    try:
        con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db")
        fila = con.execute("SELECT COUNT(*), AVG(gpu_uso_pct), MAX(gpu_uso_pct), AVG(cpu_pct), MAX(cpu_pct) "
                           "FROM muestras WHERE fecha BETWEEN ? AND ?", (inicio.isoformat(), fin.isoformat())).fetchone()
        con.close()
    except sqlite3.Error:
        return None
    if not fila or not fila[0]:
        return None
    return {"muestras": fila[0], "gpu_prom": round(fila[1] or 0, 1), "gpu_max": fila[2], "cpu_prom": round(fila[3] or 0, 1),
            "cpu_max": fila[4]}


def _inicio_sesion(archivo):
    m = re.match(r"(\d{4}-\d{2}-\d{2}) (\d{2})-(\d{2})-(\d{2})", archivo.stem)
    return datetime.fromisoformat(f"{m[1]}T{m[2]}:{m[3]}:{m[4]}") if m else None


def comparar_sesiones(cfg):
    """MEDIR, NO OPINAR: la última sesión de OBS contra la última ANTES del último cambio de perfil. Si se perdieron
    más fotogramas, eso no es mejora: se dice y se ofrece revertir (`luna obs revertir`)."""
    sesiones = _sesiones()
    if not sesiones:
        return "Todavía no hay una sesión terminada de OBS para medir (transmite o graba y cierra OBS)."
    cambio, entrada = _ultimo_cambio()
    antes = [s for s in sesiones if cambio and s[0] < cambio]
    despues = [s for s in sesiones if not cambio or s[0] >= cambio]

    def linea(nombre, s):
        fin, archivo, m = s
        inicio = _inicio_sesion(archivo)
        uso = _sensores_entre(cfg, inicio, fin) if inicio else None
        partes = [f"{nombre_m} {m[k]} %" for k, nombre_m in
                  (("codificacion_pct", "codificación"), ("render_pct", "render"), ("red_pct", "red")) if m[k] is not None]
        if uso:
            partes.append(f"GPU prom {uso['gpu_prom']} % (máx {uso['gpu_max']}), CPU prom {uso['cpu_prom']} %")
        return f"{nombre} ({fin:%Y-%m-%d %H:%M}): fotogramas perdidos por " + ", ".join(partes)

    if not despues:
        return ("No hay sesiones de OBS después del último cambio de perfil. La última antes del cambio:\n"
                + linea("Antes", antes[-1]))
    texto = [linea("Después del cambio" if cambio else "Última sesión", despues[-1])]
    if not antes:
        return "\n".join(texto + ["No hay una sesión anterior al cambio para comparar."])
    texto.insert(0, linea("Antes del cambio", antes[-1]))
    a, d = antes[-1][2], despues[-1][2]
    peor = [k for k in ("codificacion_pct", "render_pct", "red_pct")
            if a.get(k) is not None and d.get(k) is not None and d[k] > a[k] + 0.5]
    if peor:
        texto.append("RESULTADO: EMPEORÓ (" + ", ".join(k.replace("_pct", "") for k in peor) + "). Más calidad con "
                     "fotogramas perdidos NO es mejora. Revierte con `luna obs revertir`.")
    else:
        texto.append("RESULTADO: sin más fotogramas perdidos que antes. El cambio se queda.")
    return "\n".join(texto)


def revertir(cfg, confirmar):
    """Devuelve los perfiles al respaldo del último cambio de Luna (anotado en la bitácora con su valor anterior)."""
    estado = en_vivo()
    if estado:
        return f"OBS está {estado}: no lo toco en vivo. Vuelve a pedirlo al terminar."
    _, entrada = _ultimo_cambio()
    if not entrada or not (entrada.get("antes") or {}).get("respaldo"):
        return "No hay un cambio de perfiles de OBS con respaldo en la bitácora."
    respaldo = Path(entrada["antes"]["respaldo"])
    if not respaldo.is_dir():
        return f"No encuentro el respaldo {respaldo}."
    archivos = [f for f in respaldo.rglob("*") if f.is_file()]
    print(f"Voy a restaurar {len(archivos)} archivo(s) de perfil de OBS desde {respaldo}.")
    if not confirmar("¿Revertir? (s/N): "):
        return "No revertí nada."
    if _abierto():
        return "Cierra OBS primero: si está abierto, sobrescribe los perfiles al salir."
    for f in archivos:
        destino = OBS / "basic" / "profiles" / f.relative_to(respaldo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, destino)
    bitacora("obs_perfiles", "deshecho", {"respaldo": str(respaldo)}, None,
             f"{len(archivos)} archivos restaurados", origen="obs")
    return f"Perfiles de OBS restaurados desde {respaldo}."


def describir(plan, d):
    s, g = plan.stream, plan.grabar
    motor = "NVENC" if d["nvenc"] else "x264"
    return "\n".join([
        (f"Stream ({d['plataforma']}): {s.resolucion} a {s.fps} fps, {s.bitrate_kbps} kbps, {s.codec.upper()} con {motor}."
         if s else "Stream: pendiente de una medición de subida suficiente."),
        f"Grabar: {g.resolucion} a {g.fps} fps, {g.codec.upper()} con {motor}, calidad {g.calidad_cq}, MKV, "
        f"6 pistas de audio, en {d['carpeta_grabar']}.",
        f"Micrófono: {d['micro'][0]} (con compresor y limitador para que no sature).",
        "Audio separado: " + ", ".join(f"pista {n} = {t}" for n, t in PISTAS.items()) + ".",
        "Al stream va la pista 1: juego + micrófono + Discord + Brave. El escritorio completo solo va a la pista 6 "
        "de la grabación.",
        plan.motivo])


# ---------------- Escribir (código) ----------------

def _fuente(nombre, id_, settings, mixers, filtros=()):
    return {"name": nombre, "uuid": str(uuid.uuid4()), "id": id_, "versioned_id": id_, "settings": settings,
            "mixers": mixers, "sync": 0, "flags": 0, "volume": 1.0, "balance": 0.5, "enabled": True, "muted": False,
            "monitoring_type": 0, "hotkeys": {}, "filters": list(filtros), "private_settings": {}}


def _filtro(nombre, id_, settings):
    f = _fuente(nombre, id_, settings, 0)
    f.pop("filters")
    return f


def _escena(nombre, fuentes):
    items = [{"name": f["name"], "source_uuid": f["uuid"], "visible": True, "locked": False, "id": i + 1,
              "pos": {"x": 0.0, "y": 0.0}, "scale": {"x": 1.0, "y": 1.0}, "rot": 0.0, "align": 5,
              "bounds_type": 2 if f["id"] in ("game_capture", "monitor_capture") else 0, "bounds_align": 0,
              "bounds": {"x": 1920.0, "y": 1080.0}, "crop_left": 0, "crop_top": 0, "crop_right": 0, "crop_bottom": 0}
             for i, f in enumerate(fuentes)]
    e = _fuente(nombre, "scene", {"id_counter": len(items), "custom_size": False, "items": items}, 0)
    e["hotkeys"] = {"OBSBasic.SelectScene": []}
    return e


def coleccion(d):
    m = lambda *pistas: sum(1 << (p - 1) for p in pistas)  # noqa: E731  bits de las pistas de audio
    # nunca el mismo nombre que una escena: OBS se queda sin escena al aire y obs-websocket se cae (2026-12-21)
    juego = _fuente("Captura de juego", "game_capture", {"capture_mode": "any_fullscreen", "capture_audio": True,
                                              "capture_cursor": False, "allow_transparency": False}, m(1, 2))
    pantalla = _fuente("Pantalla", "monitor_capture", {"method": 0, "capture_cursor": True}, 0)
    micro = _fuente("Micrófono", "wasapi_input_capture", {"device_id": d["micro"][1]}, m(1, 3), [
        _filtro("Compresor", "compressor_filter", {"ratio": 4.0, "threshold": -18.0, "attack_time": 6,
                                                  "release_time": 60, "output_gain": 0.0}),
        _filtro("Limitador", "limiter_filter", {"threshold": -3.0, "release_time": 60})])
    discord = _fuente("Discord", "wasapi_process_output_capture",
                      {"window": "Discord:Chrome_WidgetWin_1:Discord.exe", "priority": 2}, m(1, 4))
    brave = _fuente("Brave", "wasapi_process_output_capture",
                    {"window": "Brave:Chrome_WidgetWin_1:brave.exe", "priority": 2}, m(1, 5))
    escritorio = _fuente("Escritorio (todo)", "wasapi_output_capture", {"device_id": "default"}, m(6))
    audio = [micro, discord, brave, escritorio]
    escenas = [_escena("Juego", [juego] + audio), _escena("Escritorio", [pantalla] + audio)]
    return {"name": COLECCION, "sources": [juego, pantalla] + audio + escenas, "groups": [],
            "scene_order": [{"name": "Juego"}, {"name": "Escritorio"}], "current_scene": "Juego",
            "current_program_scene": "Juego", "current_transition": "Desvanecimiento", "transition_duration": 300,
            "transitions": [], "quick_transitions": [], "saved_projectors": [], "preview_locked": False,
            "scaling_enabled": False, "modules": {}, "version": 2}


def _ini(ruta):
    c = configparser.ConfigParser(interpolation=None, strict=False)
    c.optionxform = str  # OBS distingue mayúsculas en las claves
    c.read(ruta, encoding="utf-8-sig")
    return c


def _poner(c, seccion, valores):
    if not c.has_section(seccion):
        c.add_section(seccion)
    for k, v in valores.items():
        c.set(seccion, k, str(v))


def _perfil(origen, clave, plan, d):
    nombre, carpeta = PERFILES[clave]
    destino = OBS / "basic" / "profiles" / carpeta
    if not destino.exists():
        if origen.is_dir() and (origen / "basic.ini").exists():
            shutil.copytree(origen, destino)
        else:
            destino.mkdir(parents=True)
    p = plan.stream if clave == "stream" else plan.grabar
    ancho, alto = RESOLUCIONES[p.resolucion]
    c = _ini(destino / "basic.ini")
    _poner(c, "General", {"Name": nombre})
    _poner(c, "Video", {"BaseCX": 1920, "BaseCY": 1080, "OutputCX": ancho, "OutputCY": alto, "FPSType": 0,
                        "FPSCommon": p.fps, "ScaleType": "lanczos"})
    _poner(c, "Audio", {"SampleRate": 48000, "ChannelSetup": "Stereo"})
    salida = {"Mode": "Advanced"}
    _poner(c, "Output", salida)
    stream_encoder = ENCODERS["h264"] if d["nvenc"] else "obs_x264"
    rec_encoder = ENCODERS[plan.grabar.codec] if d["nvenc"] else "obs_x264"
    adv = {"TrackIndex": 1, "RecType": "Standard",
           "RecFilePath": d["carpeta_grabar"], "RecFormat2": "mkv", "RecEncoder": rec_encoder,
           "RecTracks": 1 if clave == "stream" else 63, "RecUseRescale": "false", "UseRescale": "false",
           "Track1Bitrate": 160, "Track2Bitrate": 160, "Track3Bitrate": 160, "Track4Bitrate": 160,
           "Track5Bitrate": 160, "Track6Bitrate": 160}
    if plan.stream:
        adv["Encoder"] = stream_encoder
    adv.update({f"Track{n}Name": t for n, t in PISTAS.items()})
    _poner(c, "AdvOut", adv)
    with open(destino / "basic.ini", "w", encoding="utf-8-sig") as f:
        c.write(f, space_around_delimiters=False)
    comun = {"keyint_sec": 2, "bf": 2}
    if d["nvenc"]:
        comun.update(preset2="p5", tune="hq", multipass="qres", lookahead=False, aq=True)
    else:
        comun.update(preset="veryfast")
    if plan.stream:
        directo = {**comun, "rate_control": "CBR", "bitrate": plan.stream.bitrate_kbps, "profile": "high"}
        (destino / "streamEncoder.json").write_text(json.dumps(directo), encoding="utf-8")
    grabacion = ({**comun, "rate_control": "CQP", "cqp": plan.grabar.calidad_cq,
                  "profile": "high" if plan.grabar.codec == "h264" else "main"} if d["nvenc"] else
                 {**comun, "rate_control": "CRF", "crf": plan.grabar.calidad_cq, "profile": "high"})
    (destino / "recordEncoder.json").write_text(json.dumps(grabacion), encoding="utf-8")
    guardado = _ini(destino / "basic.ini")
    if (guardado.get("Video", "FPSCommon") != str(p.fps) or guardado.get("AdvOut", "RecEncoder") != rec_encoder
            or guardado.get("Video", "OutputCX") != str(ancho) or guardado.get("Video", "OutputCY") != str(alto)):
        raise RuntimeError(f"OBS no conservó los ajustes escritos de {nombre}.")
    return nombre


def valores_perfil(carpeta):
    """Lo que hoy tiene un perfil (resolución, FPS, bitrate, encoder...), para anotar el valor ANTERIOR en la bitácora."""
    r = {}
    ini = OBS / "basic" / "profiles" / carpeta / "basic.ini"
    if ini.exists():
        p = configparser.ConfigParser(interpolation=None, strict=False)
        p.optionxform = str
        p.read(ini, encoding="utf-8-sig")
        for seccion, claves in (("Video", ("OutputCX", "OutputCY", "FPSCommon")),
                                ("AdvOut", ("Encoder", "RecEncoder", "RecFormat2", "RecTracks")),
                                ("SimpleOutput", ("VBitrate", "RecQuality"))):
            for k in claves:
                if p.has_option(seccion, k):
                    r[f"{seccion}.{k}"] = p.get(seccion, k)
    for nombre in ("streamEncoder.json", "recordEncoder.json"):
        f = OBS / "basic" / "profiles" / carpeta / nombre
        if f.exists():
            try:
                r[nombre] = {k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items()
                             if k in ("bitrate", "rate_control", "cqp", "preset2", "keyint_sec", "bf")}
            except ValueError:
                r[nombre] = "ilegible"
    return r


def aplicar(cfg, plan, d):
    estado = en_vivo()
    if estado:  # regla: nunca tocar OBS en vivo
        raise RuntimeError(f"OBS está {estado}: no lo toco en vivo. Vuelve a pedirlo al terminar.")
    abierto = _abierto()
    activo = _ini_activo()
    g = _ini(activo)
    claves = ("stream", "grabar") if plan.stream else ("grabar",)
    perfiles = OBS / "basic" / "profiles"
    perfil_activo = g.get("Basic", "ProfileDir", fallback="")
    if abierto and (not perfil_activo or perfil_activo in {PERFILES[k][1] for k in claves}):
        raise RuntimeError("OBS está usando uno de los perfiles que voy a ajustar. Cambia de perfil o cierra OBS.")
    if d["libre_gib"] < 2:
        raise RuntimeError("La unidad de grabación tiene menos de 2 GiB libres. Hace falta espacio para guardar el video.")
    antes = {PERFILES[k][1]: valores_perfil(PERFILES[k][1]) for k in claves}
    respaldo = OBS / f"misistema-respaldo-{datetime.now():%Y-%m-%d_%H%M%S_%f}"
    respaldo.mkdir(parents=True)
    for clave in claves:
        carpeta = PERFILES[clave][1]
        for archivo in ("basic.ini", "streamEncoder.json", "recordEncoder.json"):
            original = perfiles / carpeta / archivo
            if original.exists():
                (respaldo / carpeta).mkdir(exist_ok=True)
                shutil.copy2(original, respaldo / carpeta / archivo)
    Path(d["carpeta_grabar"]).mkdir(parents=True, exist_ok=True)
    origen = perfiles / _perfil_actual()
    hechos = [_perfil(origen, k, plan, d) for k in claves]
    escena = OBS / "basic" / "scenes" / f"{COLECCION}.json"
    if not escena.exists():
        escena.parent.mkdir(parents=True, exist_ok=True)
        escena.write_text(json.dumps(coleccion(d), ensure_ascii=False, indent=2), encoding="utf-8")
    texto = f"Perfiles guardados: {', '.join(hechos)}. Respaldo: {respaldo}"
    bitacora("obs_perfiles", "aplicado", {**plan.model_dump(exclude={'motivo'}),
                                         "micro": d["micro"][0]}, {"respaldo": str(respaldo), "valores": antes},
             texto, origen="obs")
    return texto


EXE = Path(r"C:\Program Files\obs-studio\bin\64bit\obs64.exe")


def cerrar_obs(pid, espera_s=20):
    """Cierra OBS como si se pulsara la X (WM_CLOSE a sus ventanas, también ocultas en la bandeja): sale limpio y
    guarda la colección. `taskkill` sin /F no basta con --minimize-to-tray (2026-12-21) y /F deja el aviso de modo
    seguro en el próximo arranque, así que /F solo es el último recurso. True si cerró."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cerrar(hwnd, _):
        dueño = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(dueño))
        if dueño.value == pid:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True
    try:
        proceso = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    # recién abierto, OBS aún no tiene su ventana principal: se repite hasta que la tenga y cierre
    limite = time.time() + espera_s
    while time.time() < limite:
        user32.EnumWindows(_cerrar, 0)
        try:
            proceso.wait(timeout=2)
            return True
        except psutil.NoSuchProcess:
            return True
        except psutil.TimeoutExpired:
            continue
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    return False


def verificar(perfil, esperado, espera_s=25):
    """Abre OBS minimizado, lee su registro y lo cierra: ¿cargó de verdad lo que se escribió? (2026-12-08)

    Así se encontró el error de user.ini: los archivos estaban bien escritos, pero OBS abría con el perfil viejo.
    Escribir no basta: hay que ver qué carga OBS. Devuelve (ok, [líneas de resultado]).
    """
    import subprocess
    if not EXE.exists():
        return False, [f"No encuentro OBS en {EXE}: no pude comprobar."]
    inicio = time.time()
    proceso = subprocess.Popen([str(EXE), "--profile", perfil, "--collection", COLECCION,
                                "--minimize-to-tray", "--disable-shutdown-check"], cwd=str(EXE.parent))
    log, texto = None, ""
    while time.time() - inicio < espera_s:
        time.sleep(2)
        nuevos = [f for f in (OBS / "logs").glob("*.txt") if f.stat().st_mtime >= inicio - 1]
        if nuevos:
            log = max(nuevos, key=lambda f: f.stat().st_mtime)
            texto = log.read_text(encoding="utf-8", errors="replace")
            if "Loaded scenes:" in texto:
                time.sleep(3)  # los dispositivos de audio se inician justo después
                texto = log.read_text(encoding="utf-8", errors="replace")
                break
    if proceso.poll() is None:
        cerrado = cerrar_obs(proceso.pid)
        # la instancia de comprobación deja su marca de «no se cerró bien» (con --disable-shutdown-check no la borra):
        # sin quitarla, el usuario vería el aviso de modo seguro al abrir OBS. Solo las creadas por ESTA instancia.
        for marca in (OBS / ".sentinel").glob("run_*"):
            try:
                if marca.stat().st_mtime >= inicio - 1:
                    marca.unlink()
            except OSError:
                pass
        if not cerrado:
            return False, ["No se pudo cerrar la instancia de OBS usada para comprobar el perfil."]
    if not texto:
        return False, ["OBS no escribió su registro a tiempo: no pude comprobar."]
    r, ok = [], True
    escenas = [l.split("'")[1] for l in texto.splitlines() if "- scene '" in l]
    if escenas[:2] != ["Juego", "Escritorio"]:
        ok = False
        r.append(f"OBS cargó otras escenas ({', '.join(escenas) or 'ninguna'}), no las de MiSistema: revisa "
                 f"{_ini_activo().name} (OBS 31+ usa user.ini).")
    else:
        r.append("OBS cargó las escenas de MiSistema (Juego y Escritorio).")
    if "[Loaded global audio device]" in texto:
        ok = False
        r.append("OBS cargó audio global además del de las escenas: el sonido se oiría doble.")
    for fuente in ("Micrófono", "Brave", "Discord", "Juego (Audio)", "Escritorio (todo)"):
        if f"initialized (source: {fuente})" in texto:
            r.append(f"{fuente}: conectado.")
        elif f"failed to start (source: {fuente})" in texto:
            r.append(f"{fuente}: espera a que abras el programa (normal si estaba cerrado).")
    ancho, alto = RESOLUCIONES[esperado.resolucion]
    salida_video = [l.split(":", 2)[-1].strip() for l in texto.splitlines() if "output resolution:" in l or "\tfps:" in l]
    if not any(f"{ancho}x{alto}" in l for l in salida_video) or not any(f"{esperado.fps}/1" in l for l in salida_video):
        ok = False
        r.append(f"OBS no confirmó {ancho}×{alto} a {esperado.fps} FPS en {perfil}.")
    else:
        r.append(f"{perfil}: OBS cargó {ancho}×{alto} a {esperado.fps} FPS.")
    return ok, r


def _arreglos_a_mano(cfg):
    """En vivo Luna no escribe en OBS; dice lo que el test vio y cómo arreglarlo tú en OBS (solo lee)."""
    try:
        a = auditar_directo(medir_red=False, cfg=cfg)
    except Exception:  # noqa: BLE001 - sin auditoría basta el aviso de arriba
        return ""
    pasos = []
    escena = a.get("escena_programa")
    if escena and not a.get("captura_juego_en_escena"):
        pasos.append(f"La escena al aire «{escena}» no tiene captura del juego: en OBS haz clic en la escena del "
                     "juego (o agrega «Captura de juego» a esta escena).")
    for fuente in a.get("audio_fuentes") or []:
        if fuente.get("en_escena") and fuente.get("silenciada"):
            pasos.append(f"El audio «{fuente['fuente']}» está silenciado: en el Mezclador de audio de OBS haz clic "
                         "en su bocina para activarlo.")
    if a.get("avisos_red_obs"):
        pasos.append(f"OBS registró {a['avisos_red_obs']} avisos de red: si siguen subiendo, baja el bitrate.")
    if not pasos:
        return "\nEl test no vio nada que arreglar en este directo."
    return "\n\nLo que vi y cómo arreglarlo tú ahora en OBS:\n" + "\n".join(f"- {p}" for p in pasos)


def configurar(cfg, confirmar):
    estado = en_vivo()
    if estado:
        # 2026-12-20: en vivo los perfiles no se tocan, pero escena/audios/fuentes sí, por obs-websocket y según
        # los registros del directo (luna/obs_vivo.py).
        from . import obs_vivo
        texto = obs_vivo.atender("arregla obs", cfg, confirmar)
        if texto:
            return (f"OBS está {estado}: el codificador y el bitrate no se cambian en vivo.\n" + texto
                    + ("" if obs_vivo.disponible() else _arreglos_a_mano(cfg))), False
        return f"OBS está {estado}: no lo toco en vivo. Vuelve a pedirlo al terminar." + _arreglos_a_mano(cfg), False
    d = datos(cfg)
    print(f"  [obs] subida {d['subida_mbps']} Mbps por {d['red']}, {d['gpu']}, monitor {d['monitor']}, "
          f"plataforma {d['plataforma']}, micrófono {d['micro'][0]}")
    print(f"  [obs] {d['cpu']}, {d['ram_gib']} GiB de RAM y {d['libre_gib']} GiB libres para grabar")
    cat = catalogo(cfg)
    plan, avisos = calcular_plan(d, cat)
    # 2026-12-21: Luna escanea OBS y los directos del usuario y ajusta el plan a SU contenido y SU PC.
    from . import obs_escaneo
    print("  [obs] escaneando OBS y tus directos (registros de OBS + sensores de la Vigía)...")
    lista = obs_escaneo.directos(cfg)
    estado_obs = obs_escaneo.escena_actual()
    print("\nEscaneo:\n" + obs_escaneo.informe(estado_obs, lista))
    plan, motivos = obs_escaneo.ajustar(plan, d, lista, cat)
    if plan.stream:
        avisos = [a for a in avisos if "subida medida no alcanza" not in a]
    capturas = obs_escaneo.capturas_a_crear(lista, estado_obs)
    print("\nPlan para OBS:\n" + describir(plan, d) + ("\n" + "\n".join(avisos) if avisos else ""))
    print("Según tus directos:\n" + "\n".join(f"- {m}" for m in motivos))
    for fuente, exe in capturas:
        print(f"- {fuente}: la captura de juego nunca enganchó con {exe}; añado una captura de ventana debajo de la "
              "de juego en la escena Juego (se ve sola cuando la de juego no puede).")
    print("Se guarda un respaldo de los archivos de perfil que se actualizan.")
    if not confirmar():
        return "No cambié nada en OBS.", False
    extra = ""
    if capturas:
        try:
            hecho, nombres = obs_escaneo.crear_capturas(capturas)
            bitacora("obs_capturas", "aplicado", {"capturas": nombres}, None, hecho, origen="obs")
            extra = "\n" + hecho
        except Exception as error:  # noqa: BLE001  OBS cerrado o sin websocket: se intenta la próxima vez
            extra = f"\nNo pude añadir las capturas de ventana ahora ({error}); abre OBS y vuelve a pedirlo."
    try:
        texto = aplicar(cfg, plan, d) + extra
    except (OSError, RuntimeError, ValueError) as error:
        return str(error) + extra, bool(extra and "añadidas" in extra)
    if any((p.info["name"] or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"])):
        return texto + "\nPerfiles comprobados en disco. La sesión de OBS que ya estaba abierta sigue activa.", True
    clave = "stream" if plan.stream else "grabar"
    print("  [obs] comprobando el perfil en OBS...")
    ok, lineas = verificar(PERFILES[clave][0], plan.stream or plan.grabar)
    texto += "\n\nComprobación en OBS (" + ("bien" if ok else "FALLÓ") + "):\n" + "\n".join(f"- {x}" for x in lineas)
    bitacora("obs_verificar", "aplicado" if ok else "falló", {}, None, "; ".join(lineas), origen="obs")
    return texto, ok

# audio diagnostics capability placeholder

