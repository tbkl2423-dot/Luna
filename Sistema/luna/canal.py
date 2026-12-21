"""Luna revisa el canal del usuario: ¿sus directos se ven y se escuchan? (2026-12-21)

Usuario: "también debe revisar mi canal y revisar mi contenido para asegurar que se escucha y se ve".
Código, sin IA. yt-dlp lista los directos del canal (config obs.canal) y da las URL de video y audio. ffmpeg NO baja
directos de horas: toma muestras de 20 s repartidas por todo el video y mide:
- Se ve: fotogramas negros (blackdetect) e imagen congelada (freezedetect).
- Se escucha: sonoridad integrada (LUFS; YouTube normaliza a -14), picos (saturación) y silencios largos.
"""
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OBJETIVO_LUFS = -14.0   # YouTube baja lo que pase de aquí; lo que quede muy por debajo se oye bajito
BAJO_LUFS = -24.0       # más bajo que esto: los espectadores tienen que subir el volumen
MUESTRA_S = 20
MUESTRAS = 8


def _ffmpeg():
    """ffmpeg.exe en Luna\\Programas\\ffmpeg: yt-dlp solo lo reconoce con ese nombre (el de imageio se llama distinto)."""
    import shutil

    import imageio_ffmpeg

    from . import rutas
    destino = rutas.PROGRAMAS / "ffmpeg" / "ffmpeg.exe"
    if not destino.exists():
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), destino)
        except OSError:
            return imageio_ffmpeg.get_ffmpeg_exe()
    return str(destino)


def url_canal(cfg):
    return ((cfg or {}).get("obs") or {}).get("canal") or ""


def directos_del_canal(canal, maximo=5):
    """[{id, titulo, duracion_s, vistas, url}] de los directos guardados del canal, del más nuevo al más viejo."""
    import yt_dlp
    base = canal.rstrip("/")
    base = base if re.search(r"/(streams|videos)$", base) else base + "/streams"
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True,
                           "playlistend": maximo}) as y:
        info = y.extract_info(base, download=False)
    r = []
    for e in (info or {}).get("entries") or []:
        if e and e.get("id") and e.get("live_status") not in ("is_live", "is_upcoming"):
            r.append({"id": e["id"], "titulo": e.get("title") or e["id"], "duracion_s": e.get("duration"),
                      "vistas": e.get("view_count"), "url": f"https://www.youtube.com/watch?v={e['id']}"})
    return r[:maximo]


FORMATO = "bv*[height<=240]+ba/b[height<=360]/b"  # para negro y silencio sobra; rápido de bajar
AUDIO_OTRO = "ba[acodec^=opus]/ba[ext=webm]/ba"  # segunda pista de audio para confirmar un silencio


def _info(video_url):
    """(duración s, alto máximo, fps máximos) que YouTube guarda del directo."""
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "format": FORMATO}) as y:
        info = y.extract_info(video_url, download=False)
    videos = [f for f in info.get("formats") or [] if f.get("vcodec") not in (None, "none") and f.get("height")]
    alto = max((f["height"] for f in videos), default=None)
    fps = max((f.get("fps") or 0 for f in videos if f["height"] == alto), default=None)
    return info.get("duration") or 0, alto, fps


def _duracion(video_url):
    return _info(video_url)[0]


CALIDAD = "bv*[height<=1080][height>=720]/bv*[height<=1080]"


def medir_trozo_calidad(texto):
    """blockdetect/blurdetect/siti/mpdecimate de un trozo de 1080p."""
    def ultimo(patron):  # siti imprime un resumen vacío («nan») antes del bueno: vale el último número
        valores = [v for v in re.findall(patron, texto) if v != "nan"]
        return float(valores[-1]) if valores else None
    totales = re.findall(r"frame=\s*(\d+)", texto)
    fps = ultimo(r"Video: h264.*?, ([\d.]+) fps") or ultimo(r", ([\d.]+) fps,")
    return {"bloques": ultimo(r"block mean: ([\d.]+|nan)"),
            "si": ultimo(r"Spatial Information:\s*Average: ([\d.]+|nan)"),
            "ti": ultimo(r"Temporal Information:\s*Average: ([\d.]+|nan)"),
            "unicos": int(totales[-1]) if totales else None,
            "esperados": int(fps * MUESTRA_S) if fps else None, "fps": fps}


def medir_calidad(video_url, puntos):
    """Nitidez y fluidez en la calidad más alta (≤1080p): pocas muestras, son pesadas."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="luna-calidad-") as carpeta:
        archivos = _bajar_muestras(video_url, puntos, carpeta, CALIDAD)
        r = []
        for p in puntos:
            if p not in archivos:
                continue
            # bloques y fotogramas repetidos a resolución completa (en pequeño, diferencias reales parecen repetidos);
            # el movimiento (siti, lentísimo en 1080p) en una copia a 480p que no sale
            args = [_ffmpeg(), "-hide_banner", "-stats_period", "100", "-i", str(archivos[p]), "-t", str(MUESTRA_S),
                    "-filter_complex", "[0:v:0]split[a][b];[a]blockdetect,mpdecimate[o];"
                                       "[b]scale=854:-2,siti=print_summary=1,nullsink",
                    "-map", "[o]", "-f", "null", "-"]
            try:
                salida = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                        timeout=300)
            except subprocess.TimeoutExpired:
                continue
            if salida.returncode == 0:
                m = medir_trozo_calidad(salida.stderr)
                m["punto"] = p
                r.append(m)
        return r


def _bajar_muestras(video_url, puntos, carpeta, formato=FORMATO):
    """Baja SOLO los trozos de MUESTRA_S segundos (360p). yt-dlp entiende también los directos que YouTube aún
    procesa (ffmpeg directo no: «Invalid data», visto 2026-12-21). {inicio: archivo}."""
    import os

    import yt_dlp
    from yt_dlp.utils import download_range_func
    carpeta_ff = str(Path(_ffmpeg()).parent)  # FFmpegFD.available() solo mira el PATH, no ffmpeg_location
    if carpeta_ff not in os.environ.get("PATH", ""):
        os.environ["PATH"] = carpeta_ff + os.pathsep + os.environ.get("PATH", "")
    import time
    rangos = [(int(p), int(p) + MUESTRA_S) for p in puntos]

    def hechos():
        r = {}
        for inicio, _ in rangos:
            f = next((f for f in sorted(Path(carpeta).glob(f"m{inicio}.*"))
                      if f.suffix not in (".part", ".ytdl") and ".f" not in f.stem), None)
            if f:
                r[inicio] = f
        return r
    # Directos recientes: YouTube alterna, petición a petición, entre el formato final y uno temporal que no se
    # puede leer por trozos (2026-12-21). Se reintenta lo que falte, pidiendo los formatos de nuevo cada vez.
    for intento in range(3):
        faltan = [r for r in rangos if r[0] not in hechos()]
        if not faltan:
            break
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noprogress": True, "format": formato,
                               "download_ranges": download_range_func(None, faltan), "ffmpeg_location": _ffmpeg(),
                               "merge_output_format": "mkv", "overwrites": True,
                               "outtmpl": str(Path(carpeta) / "m%(section_start)d.%(ext)s")}) as y:
            try:
                y.download([video_url])
            except yt_dlp.utils.DownloadError:
                time.sleep(3 * (intento + 1))
    r = hechos()
    if not r:
        raise RuntimeError("YouTube aún está procesando este directo; lo mido cuando termine "
                           "(suele tardar horas en directos largos).")
    return r


def _trozo(ruta, filtros, es_audio):
    """Salida de ffmpeg midiendo un trozo; None si ffmpeg no pudo leerlo (la muestra NO cuenta)."""
    args = [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(ruta), "-t", str(MUESTRA_S),
            "-map", "0:a:0" if es_audio else "0:v:0", "-af" if es_audio else "-vf", filtros, "-f", "null", "-"]
    try:
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return None
    return p.stderr if p.returncode == 0 else None


def medir_trozo_video(texto):
    negro = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", texto))
    congelado = sum(float(x) for x in re.findall(r"freeze_duration: ?([\d.]+)", texto))
    return {"negro_s": round(negro, 1), "congelado_s": round(congelado, 1)}


def medir_trozo_audio(texto):
    lufs = re.findall(r"I:\s*(-?[\d.]+|-inf) LUFS", texto)
    pico = re.findall(r"Peak:\s*(-?[\d.]+|-inf) dBFS", texto)
    silencio = sum(float(x) for x in re.findall(r"silence_duration: ?([\d.]+)", texto))
    inicios = re.findall(r"silence_start: ?(-?[\d.]+)", texto)
    if len(inicios) > len(re.findall(r"silence_end:", texto)):
        # silencio hasta el final del trozo: ffmpeg no da silence_duration (2026-12-21: así se escapaba un directo
        # entero sin audio)
        silencio += max(0.0, MUESTRA_S - max(0.0, float(inicios[-1])))
    val = lambda xs: None if not xs or xs[-1] == "-inf" else float(xs[-1])  # noqa: E731
    return {"lufs": val(lufs), "pico_db": val(pico), "silencio_s": round(silencio, 1)}


def _medir_puntos(video_url, puntos, formato=FORMATO, con_video=True):
    import tempfile
    with tempfile.TemporaryDirectory(prefix="luna-canal-") as carpeta:
        archivos = _bajar_muestras(video_url, puntos, carpeta, formato)
        puntos = [p for p in puntos if p in archivos]

        def medir(p):
            tv = (_trozo(archivos[p], "blackdetect=d=1:pix_th=0.10,freezedetect=n=-60dB:d=5", False)
                  if con_video else None)
            ta = _trozo(archivos[p], "ebur128=peak=true,silencedetect=n=-50dB:d=3", True)
            return (medir_trozo_video(tv) if tv is not None else None,
                    medir_trozo_audio(ta) if ta is not None else None)
        with ThreadPoolExecutor(4) as ex:
            medidas = list(ex.map(medir, puntos))
    return puntos, medidas


def revisar_video(video_url, muestras=MUESTRAS):
    """Mide un directo del canal con muestras repartidas. Devuelve lo medido y los problemas encontrados."""
    dur, alto, fps = _info(video_url)
    if not dur:
        raise RuntimeError("YouTube no dio la duración del directo (¿privado?).")
    puntos = [int(dur * (i + 0.5) / muestras) for i in range(muestras)]
    puntos, medidas = _medir_puntos(video_url, puntos)
    pv = [(p, m[0]) for p, m in zip(puntos, medidas) if m[0]]
    pa = [(p, m[1]) for p, m in zip(puntos, medidas) if m[1]]
    if not pv and not pa:
        raise RuntimeError("no pude bajar ni medir ninguna muestra (YouTube puede seguir procesando el directo).")
    r = analizar([p for p, _ in pv], [m for _, m in pv], [m for _, m in pa], [p for p, _ in pa])
    r["duracion_s"], r["alto"], r["fps"] = dur, alto, fps
    if r["mudos"] and len(r["mudos"]) >= len(pa) * 0.75:
        # «no se escucha» es grave: se confirma con OTRA pista de audio de YouTube (opus en vez de AAC) antes de decirlo
        try:
            pc, mc = _medir_puntos(video_url, [p for p, _ in pa][:3], AUDIO_OTRO, con_video=False)
            otra = [m[1] for m in mc if m[1]]
            confirmado = bool(otra) and all(_es_mudo(x) for x in otra)
            r["silencio_confirmado"] = confirmado if otra else None
            r["problemas"].append("Confirmado con otra pista de audio de YouTube: tampoco tiene sonido." if confirmado
                                  else "OJO: otra pista de audio de YouTube SÍ tiene sonido; puede ser un fallo de "
                                       "YouTube y no de tu directo." if otra
                                  else "No pude confirmarlo con otra pista de audio.")
        except Exception:  # noqa: BLE001
            r["silencio_confirmado"] = None
    return r


def analizar(puntos, vids, auds, puntos_audio=None):
    """Problemas concretos (con minuto) a partir de las muestras. Separado para probarlo sin internet."""
    problemas = []
    puntos_audio = puntos if puntos_audio is None else puntos_audio
    minuto = lambda p: f"{int(p // 3600)}:{int(p % 3600 // 60):02d}:{int(p % 60):02d}"  # noqa: E731
    negros = [minuto(p) for p, x in zip(puntos, vids) if x["negro_s"] >= MUESTRA_S * 0.5]
    congelados = [minuto(p) for p, x in zip(puntos, vids) if x["congelado_s"] >= MUESTRA_S * 0.5]
    mudos =[minuto(p) for p, x in zip(puntos_audio, auds) if _es_mudo(x)]
    lufs = [x["lufs"] for x in auds if not _es_mudo(x) and x["lufs"] is not None]
    picos = [x["pico_db"] for x in auds if x["pico_db"] is not None]
    prom = promedio_lufs(lufs)
    if negros:
        problemas.append(f"NO SE VE: pantalla negra en {len(negros)} de {len(vids)} muestras (en {', '.join(negros)}).")
    if congelados:
        problemas.append(f"Imagen congelada en {len(congelados)} muestras (en {', '.join(congelados)}).")
    if mudos:
        problemas.append(f"NO SE ESCUCHA: silencio en {len(mudos)} de {len(auds)} muestras (en {', '.join(mudos)}).")
    if prom is not None and prom < BAJO_LUFS:
        problemas.append(f"Se escucha BAJO: {prom} LUFS de media (YouTube apunta a {OBJETIVO_LUFS}). Sube el micrófono "
                         f"o la mezcla unos {round(OBJETIVO_LUFS - prom)} dB.")
    if picos and max(picos) >= -0.5:
        problemas.append(f"Se satura: picos de {max(picos)} dBFS (deberían quedar por debajo de -1; en OBS solo el "
                         "micrófono tiene limitador, el juego, Discord y Brave no).")
    return {"muestras": max(len(puntos), len(puntos_audio)), "lufs_prom": prom, "pico_max": max(picos) if picos else None,
            "video": vids, "audio": auds, "problemas": problemas, "mudos": mudos, "negros": negros,
            "lufs_muestras": lufs, "puntos": puntos, "puntos_audio": puntos_audio}


def _es_mudo(x):
    """Sin sonido: silencio largo, o nada por encima de -50 dBFS / -70 LUFS (2026-12-21: un directo con picos de
    -66.5 dBFS pasaba por «se escucha bien» porque silencedetect no avisaba)."""
    return (x["silencio_s"] >= MUESTRA_S * 0.8 or (x["pico_db"] is not None and x["pico_db"] < -50)
            or (x["lufs"] is not None and x["lufs"] <= -69.9) or (x["lufs"] is None and x["pico_db"] is None))


def promedio_lufs(valores):
    """Promedio en ENERGÍA (como lo oye YouTube), no aritmético: un tramo bajito no hunde la media."""
    import math
    if not valores:
        return None
    return round(10 * math.log10(sum(10 ** (v / 10) for v in valores) / len(valores)), 1)


def plan_audio(resultados, fuentes):
    """Cómo configurar el audio de OBS según lo MEDIDO en los directos del canal. Código, sin IA.

    resultados: [revisar_video(...)] con sonido. fuentes: {nombre: {"id", "mixers", "filtros": [ids], "audio": bool}}
    de la colección. Devuelve (acciones, explicación). Acción: {"tipo": "limitador"|"audio_ventana"|"ganancia_micro",
    "fuente": ..., ...}.
    """
    acciones, texto = [], []
    lufs = [v for r in resultados for v in r["lufs_muestras"]]
    picos = [r["pico_max"] for r in resultados if r["pico_max"] is not None]
    if not lufs:
        return [], ["No hay muestras con sonido para decidir el volumen."]
    media = promedio_lufs(lufs)
    orden = sorted(lufs)
    bajo, alto = orden[len(orden) // 10], orden[-1 - len(orden) // 10]
    texto.append(f"Volumen medido en {len(lufs)} muestras con sonido: {media} LUFS de media (YouTube apunta a "
                 f"{OBJETIVO_LUFS}); los tramos van de {round(bajo, 1)} a {round(alto, 1)} LUFS; pico máximo "
                 f"{max(picos) if picos else '?'} dBFS.")
    if media < OBJETIVO_LUFS - 4:
        subir = min(10.0, round(OBJETIVO_LUFS - 1 - media, 1))
        acciones.append({"tipo": "ganancia_micro", "fuente": "Micrófono", "db": subir})
        texto.append(f"Se oye bajo: subo {subir} dB la ganancia del micrófono (filtro Ganancia antes del compresor).")
    elif media > OBJETIVO_LUFS + 2:
        texto.append("Se oye fuerte: YouTube lo bajará solo; el limitador evita que sature.")
    else:
        texto.append("El volumen general está bien para YouTube: no lo subo ni lo bajo.")
    if alto - bajo > 12:
        texto.append(f"Hay mucha diferencia entre tramos ({round(alto - bajo)} LU): momentos muy bajos y otros fuertes. "
                     "El compresor del micrófono ya ayuda; si los bajos son el juego, súbelo en el mezclador.")
    if picos and max(picos) > -1.0:
        for nombre, f in fuentes.items():
            if f["audio"] and f["mixers"] & 1 and "limiter_filter" not in f["filtros"]:
                acciones.append({"tipo": "limitador", "fuente": nombre, "umbral_db": -1.0})
        if any(a["tipo"] == "limitador" for a in acciones):
            texto.append("Picos por encima de -1 dBFS: limitador a -1 dB en "
                         + ", ".join(a["fuente"] for a in acciones if a["tipo"] == "limitador")
                         + " (el micrófono ya lo tiene).")
    for nombre, f in fuentes.items():
        if f["id"] == "window_capture" and nombre.startswith("Ventana de") and not f.get("capture_audio"):
            acciones.append({"tipo": "audio_ventana", "fuente": nombre})
            if picos and max(picos) > -1.0 and "limiter_filter" not in f["filtros"]:
                acciones.append({"tipo": "limitador", "fuente": nombre, "umbral_db": -1.0})
            texto.append(f"«{nombre}»: activo su audio y lo mando al directo (pistas 1 y 2). Cuando la captura de juego "
                         "no engancha (anticheat), tampoco capta el sonido del juego: el directo quedaba sin él.")
    return acciones, texto


BLOQUES_MAL = 4.0   # blockdetect medio: ~2 = limpio (medido 2026-12-21 en «Navidad & Martyn», 1080p60 8000 kbps)
MOVIMIENTO = 8.0    # TI medio a 480p: por encima hay movimiento real (juego); debajo, pantalla casi quieta
FLUIDEZ_MIN = 0.85  # fotogramas únicos / esperados con movimiento: menos = tirones


def resumen_calidad(r, calidad):
    """Línea de video de un directo y sus datos agregados (None si no se midió)."""
    if not calidad:
        return None, None
    prom = lambda k: round(sum(c[k] for c in calidad if c[k] is not None)  # noqa: E731
                           / max(1, sum(c[k] is not None for c in calidad)), 2)
    mov = [c for c in calidad if (c["ti"] or 0) >= MOVIMIENTO and c["unicos"] and c["esperados"]]
    fluidez = round(sum(c["unicos"] for c in mov) / sum(c["esperados"] for c in mov), 3) if mov else None
    datos = {"bloques": prom("bloques"), "ti": prom("ti"), "fluidez": fluidez, "alto": r.get("alto"),
             "fps": r.get("fps")}
    texto = (f"Video: YouTube lo guarda en {r.get('alto')}p{int(r.get('fps') or 0)}; nitidez: bloques "
             f"{datos['bloques']} ({'se notan' if datos['bloques'] > BLOQUES_MAL else 'limpio'}), movimiento "
             f"{datos['ti']}" + (f", fluidez {round(fluidez * 100)} % de fotogramas únicos"
                                  + (" (TIRONES)" if fluidez < FLUIDEZ_MIN else "") if fluidez is not None
                                  else ", casi sin movimiento (fluidez no aplica)") + ".")
    return datos, texto


def plan_video(datos, perfil_kbps=None):
    """Cómo configurar el video según lo MEDIDO (texto; los perfiles los cambia «configura obs»)."""
    datos = [d for d in datos if d]
    if not datos:
        return ["No pude medir la calidad de video de ningún directo."]
    t = []
    bajos = [d for d in datos if (d["alto"] or 0) < 1080 or (d["fps"] or 0) < 59]
    if bajos:
        t.append(f"{len(bajos)} directo(s) los guarda YouTube por debajo de 1080p60: si recién terminaron, el HD "
                 "aparece después de procesarse; si no, revisa que OBS emita a 1080p60.")
    bloques = max(d["bloques"] for d in datos)
    if bloques > BLOQUES_MAL:
        t.append(f"Se notan bloques de compresión (hasta {bloques}) en escenas con movimiento: hace falta más "
                 f"bitrate{f' que {perfil_kbps} kbps' if perfil_kbps else ''} (YouTube acepta hasta 12000 a 1080p60; "
                 "mide antes la subida) o bajar a 936p60.")
    else:
        t.append(f"Imagen limpia en todos (bloques ≤ {bloques}): el bitrate actual alcanza para 1080p60; no hace "
                 "falta tocar resolución ni bitrate.")
    tirones = [d for d in datos if d["fluidez"] is not None and d["fluidez"] < FLUIDEZ_MIN]
    if tirones:
        t.append(f"Tirones en {len(tirones)} directo(s) (fluidez mínima {round(min(d['fluidez'] for d in tirones) * 100)} %"
                 "): el juego no llega a 60 FPS mientras transmites. Limita el juego a 60 FPS estables o baja sus "
                 "gráficos; OBS no perdió fotogramas, así que no es la codificación.")
    else:
        t.append("Fluidez bien: con movimiento salen ≥ 85 % de fotogramas únicos a 60 FPS.")
    return t


def _cruce(r, locales):
    """El registro de OBS del mismo directo (por duración, ±3 min): ¿confirma lo que se vio en YouTube?"""
    minutos = (r.get("duracion_s") or 0) / 60
    local = next((x for x in locales if abs(x["minutos"] - minutos) <= 3), None)
    if not local:
        return None, "No encontré su registro de OBS en esta PC para cruzarlo."
    partes = [f"Registro de OBS del {local['inicio']:%d/%m %H:%M}"]
    if local.get("sin_imagen_min"):
        partes.append(f"{local['sin_imagen_min']} min al aire en la escena de juego sin imagen del juego")
    if local.get("captura_falla"):
        partes.append("la captura de juego no enganchó con " + ", ".join(local["captura_falla"]))
    if r["negros"] and local.get("sin_imagen_min"):
        partes.append("COINCIDE con la pantalla negra medida en YouTube")
    elif r["negros"]:
        partes.append("OBS no explica la pantalla negra (¿escena vacía o juego en pantalla de carga?)")
    return local, ": ".join(partes[:1]) + (": " + "; ".join(partes[1:]) if partes[1:] else ": nada raro") + "."


def fuentes_audio():
    """{nombre: {id, mixers, filtros, audio, capture_audio}} de la colección de escenas de MiSistema."""
    import json
    from . import obs
    try:
        col = json.loads((obs.OBS / "basic" / "scenes" / f"{obs.COLECCION}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    r = {}
    for f in col.get("sources", []):
        i = f.get("id", "")
        if i == "scene":
            continue
        ajustes = f.get("settings") or {}
        r[f["name"]] = {"id": i, "mixers": int(f.get("mixers") or 0),
                        "filtros": [x.get("id") for x in f.get("filters") or []],
                        "audio": i.startswith("wasapi_") or (i == "game_capture" and ajustes.get("capture_audio", True)),
                        "capture_audio": bool(ajustes.get("capture_audio"))}
    return r


def aplicar_audio(acciones):
    """Aplica el plan de audio. Con OBS abierto por obs-websocket (al momento); cerrado, en la colección (con
    respaldo). Devuelve (texto, deshacer)."""
    from . import obs, obs_vivo
    hechos = []
    if obs_vivo._obs_abierto():
        with obs_vivo.conectar() as c:
            for a in acciones:
                if a["tipo"] == "limitador":
                    c.pedir("CreateSourceFilter", {"sourceName": a["fuente"], "filterName": "Limitador (Luna)",
                                                   "filterKind": "limiter_filter",
                                                   "filterSettings": {"threshold": a["umbral_db"], "release_time": 60}})
                elif a["tipo"] == "ganancia_micro":
                    c.pedir("CreateSourceFilter", {"sourceName": a["fuente"], "filterName": "Ganancia (Luna)",
                                                   "filterKind": "gain_filter", "filterSettings": {"db": a["db"]}})
                    c.pedir("SetSourceFilterIndex", {"sourceName": a["fuente"], "filterName": "Ganancia (Luna)",
                                                     "filterIndex": 0})
                elif a["tipo"] == "audio_ventana":
                    c.pedir("SetInputSettings", {"inputName": a["fuente"], "inputSettings": {"capture_audio": True}})
                    c.pedir("SetInputAudioTracks", {"inputName": a["fuente"], "inputAudioTracks":
                                                    {str(n): n in (1, 2) for n in range(1, 7)}})
                hechos.append(a)
        return "Audio de OBS ajustado al momento: " + _describir(hechos) + ".", {"websocket": hechos}
    import json
    import shutil
    from datetime import datetime
    ruta = obs.OBS / "basic" / "scenes" / f"{obs.COLECCION}.json"
    respaldo = ruta.with_name(f"{ruta.stem}.antes-audio-luna-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(ruta, respaldo)
    col = json.loads(ruta.read_text(encoding="utf-8"))
    por_nombre = {f["name"]: f for f in col.get("sources", [])}
    for a in acciones:
        f = por_nombre.get(a["fuente"])
        if not f:
            continue
        if a["tipo"] == "limitador":
            f.setdefault("filters", []).append(obs._filtro("Limitador (Luna)", "limiter_filter",
                                                           {"threshold": a["umbral_db"], "release_time": 60}))
        elif a["tipo"] == "ganancia_micro":
            f.setdefault("filters", []).insert(0, obs._filtro("Ganancia (Luna)", "gain_filter", {"db": a["db"]}))
        elif a["tipo"] == "audio_ventana":
            f.setdefault("settings", {})["capture_audio"] = True
            f["mixers"] = 3
        hechos.append(a)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(col, ensure_ascii=False, indent=2), encoding="utf-8")
    json.loads(temporal.read_text(encoding="utf-8"))
    temporal.replace(ruta)
    return (f"Audio guardado para el próximo inicio de OBS: {_describir(hechos)}. Respaldo: {respaldo}",
            {"respaldo": str(respaldo)})


def _describir(acciones):
    nombres = {"limitador": lambda a: f"limitador -1 dB en {a['fuente']}",
               "ganancia_micro": lambda a: f"+{a['db']} dB al {a['fuente']}",
               "audio_ventana": lambda a: f"audio de «{a['fuente']}» al directo"}
    return ", ".join(nombres[a["tipo"]](a) for a in acciones) or "nada"


def _ruta_cache(cfg):
    from . import sensores
    if not ((cfg or {}).get("sensores") or {}).get("carpeta"):
        return None
    return sensores.carpeta(cfg) / "canal-medidos.json"


def cargar_cache(cfg):
    """Directos ya medidos {id: {...}}: un directo guardado no cambia, así que no se vuelve a bajar cada vez
    (2026-12-21, usuario: «para evitar que vea directo por directo»)."""
    import json
    try:
        datos = json.loads(_ruta_cache(cfg).read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def guardar_cache(cfg, cache):
    import json
    try:
        _ruta_cache(cfg).write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except (OSError, AttributeError):
        pass


def _cacheable(r):
    """Un directo casi mudo se vuelve a medir la próxima vez: puede ser YouTube aún procesando el audio."""
    return not (r.get("mudos") and len(r["mudos"]) >= max(1, len(r.get("audio") or [])) * 0.75)


def revisar_canal(cfg, maximo=3, log=print, a_fondo=False, confirmar=None, cache=None, pendientes=None):
    """Texto para el usuario: cada directo del canal, si se ve y si se escucha. a_fondo: todos los directos, más
    muestras, cruce con los registros de OBS y plan de audio según el volumen medido (se aplica solo con «s»).
    cache: {id: medida} (cargar_cache) para no volver a medir lo ya medido; pendientes: lista donde se anotan los
    directos que no se pudieron medir (p. ej. YouTube aún los procesa)."""
    canal = url_canal(cfg)
    if not canal:
        return ("No sé cuál es tu canal. Dímelo así: «mi canal es https://www.youtube.com/@TuCanal» y lo guardo "
                "en config.json (obs.canal).")
    muestras = 16 if a_fondo else MUESTRAS
    try:
        lista = directos_del_canal(canal, 15 if a_fondo else maximo)
    except Exception as error:  # noqa: BLE001  yt-dlp lanza muchos tipos
        return f"No pude leer tu canal {canal}: {error}"
    if not lista:
        return f"No encontré directos guardados en {canal}."
    locales = []
    if a_fondo:
        from . import obs_escaneo
        locales = obs_escaneo.directos(cfg)
    t = [f"Canal {canal}: reviso {'todos tus' if a_fondo else 'tus últimos'} {len(lista)} directos "
         f"({muestras} muestras de {MUESTRA_S} s cada uno)."]
    medidos, calidades = [], []
    for d in lista:
        guardado = (cache or {}).get(d["id"]) or {}
        if (guardado.get("muestras") or 0) >= muestras and guardado.get("r"):  # más muestras también sirven
            r = guardado["r"]
        else:
            log(f"  [canal] midiendo «{d['titulo']}»...")
            try:
                r = revisar_video(d["url"], muestras)
            except Exception as error:  # noqa: BLE001
                t.append(f"- «{d['titulo']}»: no pude medirlo ({error}).")
                if pendientes is not None:
                    pendientes.append(d["id"])
                continue
            guardado = {"muestras": muestras, "r": r}
            if cache is not None and _cacheable(r) and (cache.get(d["id"], {}).get("muestras") or 0) <= muestras:
                cache[d["id"]] = guardado
        estado = "se ve y se escucha bien" if not r["problemas"] else "; ".join(r["problemas"])
        t.append(f"- «{d['titulo']}» ({round((d['duracion_s'] or r['duracion_s'] or 0) / 60)} min, "
                 f"{d['vistas'] or 0} vistas, {r['muestras']} muestras medidas): sonoridad "
                 f"{'sin sonido' if r['lufs_prom'] is None else str(r['lufs_prom']) + ' LUFS'}, pico {r['pico_max']} dBFS. "
                 f"{estado}")
        if a_fondo:
            t.append("    Volumen por tramo: " + ", ".join(
                f"{int(p // 60)}′ {'mudo' if _es_mudo(x) else str(x['lufs'])}"
                for p, x in zip(r["puntos_audio"], r["audio"])))
            _, cruce = _cruce(r, locales)
            t.append("    " + cruce)
            if len(calidades) < 5:
                if "calidad" in guardado:
                    datos, linea = guardado["calidad"], guardado.get("linea_calidad")
                else:
                    log("  [canal]   calidad de video (1080p, 3 muestras)...")
                    try:
                        dur = r["duracion_s"]
                        datos, linea = resumen_calidad(r, medir_calidad(d["url"],
                                                                        [int(dur * f) for f in (.25, .5, .75)]))
                        if datos and cache is not None and d["id"] in cache:
                            cache[d["id"]].update(calidad=datos, linea_calidad=linea)
                    except Exception as error:  # noqa: BLE001
                        datos, linea = None, f"Video: no pude medir la calidad ({error})."
                calidades.append(datos)
                if linea:
                    t.append("    " + linea)
        medidos.append(r)
    if not a_fondo:
        return "\n".join(t)
    from . import obs
    perfil = obs.valores_perfil(obs.PERFILES["stream"][1]).get("streamEncoder.json") or {}
    t.append("\nCómo configurar el video (según lo medido):\n"
             + "\n".join(f"- {x}" for x in plan_video(calidades, perfil.get("bitrate"))))
    con_sonido = [r for r in medidos if r["lufs_muestras"]]
    acciones, explicacion = plan_audio(con_sonido, fuentes_audio())
    t.append("\nCómo configurar el audio (según lo medido):\n" + "\n".join(f"- {x}" for x in explicacion))
    if not acciones:
        return "\n".join(t)
    print("\n".join(t))
    if not confirmar or not confirmar("¿Aplico estos cambios de audio en OBS? (s/N): "):
        return "\n".join(t) + "\n\nNo cambié el audio de OBS."
    try:
        hecho, deshacer = aplicar_audio(acciones)
    except Exception as error:  # noqa: BLE001
        return "\n".join(t) + f"\n\nNo pude aplicar el audio: {error}"
    from .herramientas.sistema import bitacora
    bitacora("obs_audio", "aplicado", {"acciones": acciones}, deshacer, hecho, origen="obs")
    return "\n".join(t) + "\n\n" + hecho


# --- Revisión en segundo plano (2026-12-21, usuario: «cuando haga test de directo tiene que hacer eso también para
# evitar que vea directo por directo»). El test de stream la lanza; corre sin ventana, ESPERA a que OBS se cierre
# (bajar muestras durante el directo le quitaría subida), reintenta lo que YouTube aún procesa y avisa al terminar.
# Solo lee: el plan de audio se aplica cuando el usuario lo pide («revisa a fondo mi canal» → s/N).
ESPERA_OBS_S = 60
REINTENTO_S = 2 * 3600
REINTENTOS = 3


def _rutas_fondo(cfg):
    from . import sensores
    c = sensores.carpeta(cfg)
    return c / "canal-revision.json", c / "canal-revision.txt"


def estado_fondo(cfg):
    import json
    try:
        datos = json.loads(_rutas_fondo(cfg)[0].read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar_fondo(cfg, **datos):
    import json
    ruta = _rutas_fondo(cfg)[0]
    actual = estado_fondo(cfg)
    actual.update(datos)
    ruta.write_text(json.dumps(actual, ensure_ascii=False), encoding="utf-8")


def _vivo(estado):
    import psutil
    if estado.get("fase") in (None, "terminada", "fallo") or not estado.get("pid"):
        return False
    try:
        p = psutil.Process(estado["pid"])
        return not estado.get("inicio_pid") or abs(p.create_time() - estado["inicio_pid"]) < 2
    except psutil.Error:
        return False


def lanzar_fondo(cfg):
    """Arranca la revisión del canal en segundo plano (o dice que ya va). Texto para el usuario."""
    import sys

    import psutil
    if not url_canal(cfg):
        return ("Para revisar también tus directos guardados dime tu canal: «mi canal es "
                "https://www.youtube.com/@TuCanal».")
    if _vivo(estado_fondo(cfg)):
        return "Revisión de tus directos del canal: " + estado_fondo(cfg).get("detalle", "en curso") + "."
    raiz = Path(__file__).resolve().parents[1]
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else sys.executable)
    p = subprocess.Popen([exe, "-B", "-m", "luna.canal", "fondo"], cwd=raiz, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        inicio = psutil.Process(p.pid).create_time()
    except psutil.Error:
        inicio = None
    _guardar_fondo(cfg, fase="esperando", pid=p.pid, inicio_pid=inicio, detalle="empezando")
    return ("También reviso tus directos guardados en YouTube (imagen, sonido, volumen y calidad de video) en "
            "segundo plano. Los ya medidos no se vuelven a bajar. Si OBS está abierto espero a que lo cierres, "
            "para no quitarle internet al directo. Te aviso al terminar; pregúntame «resultados del canal».")


def resultado_fondo(cfg):
    """Lo último que encontró la revisión en segundo plano (o en qué va)."""
    from datetime import datetime
    estado = estado_fondo(cfg)
    if not estado:
        return "Aún no he revisado tus directos en segundo plano. Pídeme un test de stream o «revisa mi canal»."
    try:
        informe = _rutas_fondo(cfg)[1].read_text(encoding="utf-8")
    except OSError:
        informe = ""
    if _vivo(estado):
        texto = f"Todavía no termina la revisión de tus directos: {estado.get('detalle', 'en curso')}."
        return texto + ("\n\nLo último que terminé" + (f" ({estado['fin']})" if estado.get("fin") else "") + ":\n"
                        + informe if informe else "")
    if estado.get("fase") == "fallo":
        return f"La revisión de tus directos falló: {estado.get('detalle')}."
    cuando = estado.get("fin") or datetime.now().strftime("%d/%m %H:%M")
    return f"Revisión de tus directos (terminó {cuando}):\n{informe}" if informe else "No hay informe todavía."


def _correr_fondo():
    """El proceso sin ventana que lanza lanzar_fondo."""
    import os
    import time
    from datetime import datetime

    import psutil

    from . import centinela, nucleo, vigia
    cfg = nucleo.cargar_config()
    _guardar_fondo(cfg, fase="esperando", pid=os.getpid(), inicio_pid=psutil.Process().create_time())
    try:
        while vigia.detectar_stream(cfg):
            _guardar_fondo(cfg, detalle="esperando a que cierres OBS para no quitarle internet al directo")
            time.sleep(ESPERA_OBS_S)
        texto = ""
        for intento in range(REINTENTOS):
            _guardar_fondo(cfg, fase="midiendo", detalle="midiendo tus directos (muestras de imagen y sonido)")
            cache, pendientes = cargar_cache(cfg), []
            log = lambda m: _guardar_fondo(cfg, detalle=m.strip().replace("[canal] ", ""))  # noqa: E731
            texto = revisar_canal(cfg, log=log, a_fondo=True, confirmar=None, cache=cache, pendientes=pendientes)
            guardar_cache(cfg, cache)
            fin = datetime.now().strftime("%d/%m %H:%M")
            _rutas_fondo(cfg)[1].write_text(texto, encoding="utf-8")
            _guardar_fondo(cfg, fin=fin, pendientes=len(pendientes))
            if not pendientes or intento == REINTENTOS - 1:
                break
            _guardar_fondo(cfg, fase="esperando",
                           detalle=f"{len(pendientes)} directo(s) aún en proceso en YouTube; reintento en 2 h")
            time.sleep(REINTENTO_S)
            while vigia.detectar_stream(cfg):
                time.sleep(ESPERA_OBS_S)
        malos = texto.count("NO SE VE") + texto.count("NO SE ESCUCHA")
        _guardar_fondo(cfg, fase="terminada", detalle="terminada")
        try:
            centinela.notificar(("Encontré problemas de imagen o sonido en tus directos. " if malos else
                                 "Tus directos se ven y se escuchan. ") + "Pregúntame «resultados del canal».",
                                "Luna: revisión de tus directos")
        except Exception:  # noqa: BLE001 - sin aviso el informe queda igual
            pass
    except Exception as error:  # noqa: BLE001
        _guardar_fondo(cfg, fase="fallo", detalle=str(error)[:300])


def guardar_canal(cfg, url):
    """«mi canal es <url>»: lo guarda en config.json (obs.canal)."""
    from . import nucleo
    if not re.match(r"https?://(www\.)?(youtube\.com/(@[\w.-]+|channel/UC[\w-]{22}|c/[\w.-]+)|twitch\.tv/\w+)", url):
        return "Esa dirección no parece de un canal de YouTube o Twitch."
    datos = nucleo.cargar_config()
    datos.setdefault("obs", {})["canal"] = url.rstrip("/")
    nucleo.guardar_config(datos)
    cfg.setdefault("obs", {})["canal"] = url.rstrip("/")
    return f"Guardé tu canal: {url.rstrip('/')}."


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["fondo"]:
        _correr_fondo()
