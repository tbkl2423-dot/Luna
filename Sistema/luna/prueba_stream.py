"""Pruebas de solo lectura para el directo y para el juego abierto."""
import json
import re

TIPO_STREAM = re.compile(r"\b(stream|directo|transmisi\w*)\b", re.I)
ROBLOX = re.compile(r"\broblox\b", re.I)
VER_JUEGO = re.compile(r"\b(ya est[aá]|abr[ií]|abierto|corriendo|v[eé]lo|puedes verlo|mide|captura|test|prueba)\b", re.I)
TIPO_JUEGOS = re.compile(r"\bjuegos?\b", re.I)
PEDIDO = re.compile(r"\b(test|testea|prueba|revisa|checa|comprueba|corre|sigue)\w*\b.*\b(stream|directo|transmisi\w*|juegos?)\b",
                    re.I)
PEDIDO_CONTINUO = re.compile(r"\b(hasta|asta)\b.*\b(pares|pare|para)\b|\bhasta que\b", re.I)
CONTINUO = re.compile(r"\bcontinu\w*|\bhasta que\b|\btodo el (?:tiempo|directo|stream)\b", re.I)
JUEGO_ES = re.compile(r"^\W*(?:no[,.]?\s*)?(?:el juego es|estoy jugando(?: a)?)\s+\w+(?:\s+\w+)?\W*$", re.I)


def _evaluar(obs, red, velocidad, sens):
    """(bien, revisar): listas de frases. Separado para probarlo sin hardware."""
    bien, revisar = [], []
    # Red
    if red[1] is None:
        revisar.append("Sin muestra reciente de internet en el sensor continuo.")
    elif not red[1]:
        revisar.append("La última muestra del sensor no pudo medir internet.")
    else:
        bien.append(f"Internet por {red[0] or 'red desconocida'}.")
        if red[0] == "wifi":
            revisar.append("Estás por wifi: para stream es mejor cable (menos cortes).")
    lat = (obs.get("red") or {}).get("latencia_tcp_cloudflare") or {}
    if lat.get("ms") is not None:
        txt = f"latencia {lat['ms']} ms, variación {lat.get('jitter_ms')} ms, pérdida {lat.get('perdida_pct')} %"
        if lat.get("muestras"):
            txt = f"mediana de {lat['muestras']} muestras en {lat['minutos']} min: " + txt
        (revisar if lat["ms"] > 60 or (lat.get("perdida_pct") or 0) > 0 or (lat.get("jitter_ms") or 0) > 15
         else bien).append(f"Red: {txt}.")
        if (lat.get("pico_ms") or 0) > max(100, 2 * lat["ms"]):
            revisar.append(f"Hubo un pico aislado de {lat['pico_ms']} ms en esos minutos.")
    subida = velocidad.get("subida_mbps")
    bitrate = obs.get("bitrate_configurado_kbps")
    if subida and bitrate:
        uso = bitrate / 1000 / subida
        (revisar if uso > 0.75 else bien).append(
            f"Bitrate {bitrate} kbps = {uso:.0%} de tu subida ({subida} Mbps)"
            + (": bájalo o habrá cortes (máx. ~75 %)." if uso > 0.75 else "."))
    elif bitrate:
        revisar.append(f"Bitrate {bitrate} kbps, pero no sé tu velocidad de subida.")
    # OBS
    if obs.get("error"):
        revisar.append(f"OBS: {obs['error']}")
    else:
        cod = obs.get("codificador") or ""
        (bien if re.search(r"nvenc|nvidia|jim", cod, re.I) else revisar).append(
            f"Codificador: {cod or 'desconocido'}" + ("" if re.search(r"nvenc|nvidia|jim", cod, re.I)
                                                       else " (con la RTX usa NVENC: no carga la CPU)") + ".")
        v = obs.get("video") or {}
        if v.get("OutputCX"):
            bien.append(f"Salida {v['OutputCX']}x{v['OutputCY']} a {v.get('FPSCommon') or '?'} fps.")
        if obs.get("escena_programa"):
            bien.append(f"Escena al aire: {obs['escena_programa']}.")
        if obs.get("escena_programa") and not obs.get("captura_juego_en_escena"):
            revisar.append("La escena no tiene captura de juego/ventana visible.")
        if obs.get("avisos_red_obs"):
            revisar.append(f"OBS registró {obs['avisos_red_obs']} avisos de red (reconexiones o cuadros perdidos).")
        for a in obs.get("audio_fuentes") or []:
            if a["en_escena"] and a["silenciada"]:
                revisar.append(f"Audio «{a['fuente']}» está en la escena pero silenciado.")
        revisar += obs.get("hallazgos") or []
    _evaluar_equipo(sens, bien, revisar)
    return bien, revisar


def _evaluar_equipo(sens, bien, revisar):
    if sens.get("gpu_temp_c") is not None:
        (revisar if sens["gpu_temp_c"] >= 80 else bien).append(f"GPU {sens['gpu_temp_c']} °C, uso {sens.get('gpu_uso_pct')} %.")
    if sens.get("cpu_temp_c") is not None:
        (revisar if sens["cpu_temp_c"] >= 85 else bien).append(f"CPU {sens['cpu_temp_c']} °C, uso {sens.get('cpu_pct')} %.")
    if sens.get("ram_pct") is not None:
        (revisar if sens["ram_pct"] >= 80 else bien).append(f"RAM al {sens['ram_pct']} %"
                                                           + (": cierra lo que no uses." if sens["ram_pct"] >= 80 else "."))


PEDIDO_YT = re.compile(r"\b(revisa|checa|verifica|comprueba|mira)\w*\b.*\b(youtube|yt)\b", re.I)
_ID = re.compile(r"(?:v=|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{11})")


def _ruta_canal(cfg):
    from . import sensores
    return sensores.carpeta(cfg) / "youtube_canal.txt"


def canal_guardado(cfg):
    try:
        return _ruta_canal(cfg).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _canal_de(texto):
    """@handle, /channel/UC..., o un link de YouTube con el canal."""
    m = re.search(r"(@[\w.\-]{3,})|(channel/UC[\w-]{22})", texto or "")
    return (m[1] or m[2]) if m else None


def id_directo(canal, abrir=None):
    """El ID del directo que el canal tiene al aire (youtube.com/<canal>/live lleva a él), o None."""
    from urllib.request import Request, urlopen
    abrir = abrir or (lambda url: urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0",
                                                                 "Accept-Language": "es"}), timeout=10)
                      .read().decode("utf-8", errors="replace"))
    html = abrir(f"https://www.youtube.com/{canal.lstrip('/')}/live")
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"', html)
    return m[1] if m else None


def _evaluar_yt(yt, obs):
    bien, revisar = [], []
    if yt.get("en_directo"):
        bien.append(f"YouTube: en directo «{yt.get('titulo')}».")
    else:
        revisar.append(f"YouTube no lo muestra en directo (estado {yt.get('estado_reproductor')}"
                       + (f", {yt['motivo']}" if yt.get("motivo") else "") + ").")
    alto, cuadros = yt.get("altura_anunciada"), yt.get("fps_anunciados")
    v = (obs or {}).get("video") or {}
    if alto:
        txt = f"YouTube ofrece hasta {alto}p a {cuadros} fps"
        menos = (v.get("OutputCY") and alto < int(v["OutputCY"])) or (
            v.get("FPSCommon") and cuadros and cuadros < float(str(v["FPSCommon"]).split()[0]))
        (revisar if menos else bien).append(txt + (f" (OBS manda {v.get('OutputCY')}p a {v.get('FPSCommon')} fps: "
                                                   "YouTube recibe menos, revisa red/bitrate)." if menos else "."))
    for tipo, r in (yt.get("acceso_medios") or {}).items():
        if not isinstance(r, dict) or r.get("http") == 403:
            continue  # 2026-12-18: YouTube niega (403) los segmentos fuera de su reproductor: no dice nada del directo
        ok =isinstance(r, dict) and r.get("http") in (200, 206) and r.get("bytes_recibidos")
        (bien if ok else revisar).append(f"El {tipo} del directo " + ("carga desde YouTube." if ok else f"no cargó ({r})."))
    return bien, revisar


def revisar_youtube(cfg, texto="", obs=None):
    """Revisa el directo en YouTube mismo. `texto` puede traer el link del directo o el canal (se guarda)."""
    from . import medir_stream_minecraft
    vid = _ID.search(texto or "")
    canal = _canal_de(texto)
    if canal:
        _ruta_canal(cfg).write_text(canal, encoding="utf-8")
    canal = canal or canal_guardado(cfg)
    if not vid and not canal:
        return None, "No sé tu canal de YouTube: dime tu @canal o pega el link del directo (lo guardo para la próxima)."
    try:
        video = vid[1] if vid else id_directo(canal)
    except OSError as e:
        return None, f"No pude abrir YouTube ({e})."
    if not video:
        return None, f"El canal {canal} no tiene un directo al aire ahora."
    try:
        yt = medir_stream_minecraft._youtube(video, True)
    except (OSError, ValueError) as e:
        return None, f"No pude leer el directo {video} ({e})."
    return _evaluar_yt(yt, obs), f"https://www.youtube.com/watch?v={video}"


PEDIDO_RESULTADOS = re.compile(r"\b(termin\w*|acab\w*|resultados?|como (me )?(fue|salio))\b.*\b(stream|directo)\b"
                               r"|\b(stream|directo)\b.*\b(resultados?|como (me )?(fue|salio))\b", re.I)


# «¿ya terminó la revisión de los directos?» / «resultados del canal» (2026-12-21)
PEDIDO_CANAL = re.compile(
    r"\b(resultados?|termin\w*|acab\w*|c[oó]mo va|c[oó]mo (?:sali[oó]|fue)|encontr\w*)\b.*"
    r"\b(canal|revisi[oó]n (?:de )?(?:los |mis |tus |esos )?(?:directos|streams))\b"
    r"|\b(canal|revisi[oó]n (?:de )?(?:los |mis |tus )?(?:directos|streams))\b.*\b(resultados?|termin\w*|acab\w*)\b",
    re.I)


def _canal_fondo(cfg):
    """Lanza la revisión de los directos guardados del canal en segundo plano (si hay canal guardado)."""
    from . import canal
    if not cfg.get("sensores", {}).get("carpeta") or not canal.url_canal(cfg):
        return None
    try:
        return canal.lanzar_fondo(cfg)
    except Exception as error:  # noqa: BLE001 - el test de stream no depende de esto
        return f"No pude empezar la revisión de tus directos del canal: {error}"


def resultados_obs(texto):
    """Lo que OBS anotó del último directo: inicio, fin y cuadros perdidos por red, render y codificación."""
    ini = list(re.finditer(r"^(\d\d:\d\d:\d\d)\.\d+: ==== Streaming Start", texto, re.M))
    if not ini:
        return None
    tramo = texto[ini[-1].start():]
    fin = re.search(r"^(\d\d:\d\d:\d\d)\.\d+: ==== Streaming Stop", tramo, re.M)
    num = lambda p: (lambda m: (int(m[1]), int(m[2])) if m else None)(re.search(p, tramo))
    return {"inicio": ini[-1][1], "fin": fin[1] if fin else None,
            "enviados": num(r"Total frames output: (\d+) \((\d+) attempted\)"),
            "red": (lambda m: int(m[1]) if m else None)(re.search(r"insufficient bandwidth/connection stalls: (\d+)", tramo)),
            "render": (lambda m: int(m[1]) if m else None)(re.search(r"rendering lag/stalls: (\d+)", tramo)),
            "codificacion": num(r"skipped frames due to encoding lag: (\d+)/(\d+)"),
            "reconexiones": len(re.findall(r"reconnect", tramo, re.I))}


def resultados(cfg):
    """2026-12-18 ("termine el stream dime los resultados"): resumen del último directo, solo lectura."""
    from datetime import datetime, timedelta
    from . import obs as obs_mod, vigia
    logs = sorted((obs_mod.OBS / "logs").glob("*.txt"), key=lambda p: p.stat().st_mtime)
    r, log = None, None
    for log in reversed(logs[-5:]):
        r = resultados_obs(log.read_text(encoding="utf-8", errors="replace"))
        if r:
            break
    if not r:
        return "No encontré un directo en los registros de OBS."
    if not r["fin"]:
        return f"El directo que empezó a las {r['inicio']} sigue al aire."
    dia = datetime.strptime(log.name[:10], "%Y-%m-%d")
    t0 = datetime.combine(dia, datetime.strptime(r["inicio"], "%H:%M:%S").time())
    t1 = datetime.combine(dia, datetime.strptime(r["fin"], "%H:%M:%S").time())
    t1 += timedelta(days=1) if t1 < t0 else timedelta()
    h, m = divmod(int((t1 - t0).total_seconds() // 60), 60)
    env, intento = r["enviados"] or (0, 0)
    pct = lambda n: f"{100 * n / intento:.2f} %" if intento else "?"
    lineas = [f"Directo del {t0:%d/%m} de {r['inicio'][:5]} a {r['fin'][:5]} ({h} h {m} min).",
              f"Cuadros enviados: {env:,} de {intento:,}.",
              f"Perdidos por la red: {r['red']} ({pct(r['red'] or 0)}, ~{(r['red'] or 0) / 60:.0f} s en total).",
              f"Atrasados por el render: {r['render']} ({pct(r['render'] or 0)}).",
              f"Saltados por la codificación: {(r['codificacion'] or (0, 0))[0]} ({pct((r['codificacion'] or (0, 0))[0])}).",
              f"Reconexiones: {r['reconexiones']}."]
    total = (r["red"] or 0) + (r["render"] or 0) + (r["codificacion"] or (0, 0))[0]
    lineas.append("Veredicto: " + ("excelente, menos del 0.5 % perdido." if intento and total / intento < 0.005 else
                                   "hubo pérdidas notables: revisa la red y el bitrate." if intento else "sin datos."))
    lineas.extend(_cierre_directo(cfg))
    if fondo := _canal_fondo(cfg):  # el directo recién guardado en YouTube también se revisa (imagen y sonido)
        lineas.append(fondo)
    try:
        with vigia._db(cfg) as con:
            s = con.execute("SELECT COUNT(*), AVG(cpu_pct), MAX(cpu_pct), MAX(gpu_temp_c), MAX(cpu_temp_c), "
                            "AVG(ram_pct), MAX(ram_pct) FROM muestras WHERE fecha BETWEEN ? AND ?",
                            (t0.isoformat(), t1.isoformat())).fetchone()
        if s and s[0]:
            lineas.append(f"Equipo ({s[0]} muestras): CPU prom {s[1]:.0f} % (máx {s[2]:.0f} %), GPU máx {s[3]} °C, "
                          + (f"CPU máx {s[4]} °C, " if s[4] else "") + f"RAM prom {s[5]:.0f} % (máx {s[6]:.0f} %).")
    except Exception:  # noqa: BLE001 - sin muestras el resumen de OBS basta
        pass
    return "\n".join(lineas)


def _cierre_directo(cfg):
    """Al terminar el directo: lo que quedó mal y el arreglo que Luna puede proponer. Solo lee."""
    from . import obs as obs_mod
    lineas = []
    try:
        actual = obs_mod.auditar_directo(medir_red=False, cfg=cfg)
    except Exception as error:  # noqa: BLE001 - sin OBS el resumen del log basta
        return [f"No pude releer OBS al cerrar: {error}."]
    escena = actual.get("escena_programa")
    if escena and escena.casefold() in ("escritorio", "desktop"):
        lineas.append(f"La escena al aire se quedó en «{escena}». Propongo volver a la escena del juego.")
    for fuente in actual.get("audio_fuentes") or []:
        if fuente.get("silenciada") and "escritorio" in (fuente.get("fuente") or "").casefold():
            lineas.append(f"El audio «{fuente['fuente']}» sigue silenciado. Propongo quitarle el silencio.")
        elif fuente.get("en_escena") and fuente.get("silenciada"):
            lineas.append(f"El audio «{fuente['fuente']}» está en la escena y silenciado. Propongo activarlo.")
    lat = (actual.get("red") or {}).get("latencia_tcp_cloudflare") or {}
    if (lat.get("jitter_ms") or 0) > 15 or (lat.get("ms") or 0) > 80:
        lineas.append(f"La latencia saltó ( {lat.get('ms')} ms, variación {lat.get('jitter_ms')} ms). "
                      "Propongo repetir el test de red antes del siguiente directo.")
    if lineas:
        lineas.append("No cambié nada. Si quieres el arreglo, dímelo y lo hago con tu sí.")
    return lineas


def atajo(peticion, cfg, avisar=None):
    """Los tests sin el 9B, para la terminal y el chat del escritorio (2026-12-18: "el chat de luna para pedirle
    test"). Texto de la respuesta, o None si no es un pedido de test."""
    from . import monitoreo_juegos, red_router

    if respuesta_red := red_router.atajo(peticion, cfg, avisar):
        return respuesta_red
    if monitoreo_juegos.PEDIDO_ESTADO.search(peticion) and (
            not TIPO_STREAM.search(peticion) or monitoreo_juegos.activo(cfg)):
        return monitoreo_juegos.estado(cfg)
    if JUEGO_ES.match(peticion) and monitoreo_juegos.activo(cfg):
        # 2026-12-20: «el juego es minecraft» acabó en un plan del 9B para optimizar. El test detecta solo el juego.
        return ("No hace falta decírmelo: el test detecta solo el juego que tenga ventana abierta.\n\n"
                + monitoreo_juegos.estado(cfg))
    if monitoreo_juegos.PEDIDO_PARAR.fullmatch(peticion.strip()) and cfg.get("sensores", {}).get("carpeta"):
        return monitoreo_juegos.detener(cfg)
    if PEDIDO_CANAL.search(peticion) and cfg.get("sensores", {}).get("carpeta"):
        from . import canal
        return canal.resultado_fondo(cfg)
    if PEDIDO_RESULTADOS.search(peticion):
        return resultados(cfg)
    if PEDIDO_YT.search(peticion) and not re.fullmatch(r"verifica directo youtube \S+", peticion, re.I):
        return correr(cfg, peticion)
    pedido = PEDIDO.search(peticion) or (PEDIDO_CONTINUO.search(peticion) and TIPO_JUEGOS.search(peticion))
    roblox = ROBLOX.search(peticion) and VER_JUEGO.search(peticion)
    if not pedido:
        # Solo lectura: detecta y mide. No pasa a optimización.
        return correr_juegos(cfg, avisar=avisar, objetivo="RobloxPlayerBeta.exe") if roblox else None
    tema = peticion[pedido.start():]
    if re.search(r"\b(minecraft|fortnite|youtube)\b", tema, re.I):
        return None
    secciones = []
    if TIPO_STREAM.search(tema):
        secciones.append(correr(cfg))
        # 2026-12-21: «cuando haga test de directo tiene que hacer eso también para evitar que vea directo por
        # directo»: imagen, sonido, volumen y calidad de los directos guardados, en segundo plano.
        if fondo := _canal_fondo(cfg):
            secciones.append(fondo)
        if CONTINUO.search(peticion) and cfg.get("sensores", {}).get("carpeta") and not TIPO_JUEGOS.search(tema):
            # 2026-12-20: «también un test continuo del Stream» solo hacía la prueba de una vez.
            if monitoreo_juegos.activo(cfg):
                secciones.append("El test continuo ya está activo y revisa el stream cada minuto mientras OBS "
                                 "esté abierto. Pregúntame «cómo va el test» para ver lo último.")
            else:
                secciones.append(monitoreo_juegos.iniciar(cfg))
    if TIPO_JUEGOS.search(tema) or (roblox and not TIPO_STREAM.search(tema)):
        if cfg.get("sensores", {}).get("carpeta"):
            secciones.append(monitoreo_juegos.iniciar(cfg))
        elif avisar or roblox:
            secciones.append(correr_juegos(cfg, avisar=avisar, objetivo="RobloxPlayerBeta.exe" if roblox else None))
        else:
            secciones.append(correr_juegos(cfg))
    return "\n\n".join(secciones) or None


def correr(cfg, texto=""):
    from . import obs as obs_mod, red_router, sensores
    try:
        obs = obs_mod.auditar_directo(cfg=cfg)
    except Exception as e:  # noqa: BLE001 - sin OBS la prueba sigue con lo demás
        muestra = red_router.ultima(cfg)
        obs = {"error": f"no pude leer OBS ({e}).",
               "red": {"sensor": muestra, "latencia_tcp_cloudflare": muestra.get("wan", {})}}
    muestra = (obs.get("red") or {}).get("sensor", {})
    red = (muestra.get("tipo"), muestra.get("wan", {}).get("ms") is not None if muestra else None)
    if obs.get("red") and (resumen := red_router.resumen_reciente(cfg)):
        obs["red"]["latencia_tcp_cloudflare"] = resumen
    velocidad = sensores.velocidad_guardada(cfg)
    sens = sensores.leer(cfg.get("sensores"))
    bien, revisar = _evaluar(obs, red, velocidad, sens)
    extra = []
    if PEDIDO_YT.search(texto) or _ID.search(texto) or _canal_de(texto):
        res, nota = revisar_youtube(cfg, texto, obs)
        if res:
            bien += res[0]
            revisar += res[1]
            extra.append(f"Directo revisado: {nota}")
        else:
            revisar.append(nota)
    lineas = ["Prueba de stream (solo lectura)", *extra, "", "Bien:",
              *[f"  ✓ {b}" for b in bien]]
    lineas += ["", "Revisar:", *[f"  ! {r}" for r in revisar]] if revisar else ["", "Nada que revisar: listo para el directo."]
    return "\n".join(lineas)


def correr_juegos(cfg, avisar=None, objetivo=None):
    import psutil

    from . import fps, red_router, sensores, vigia

    bien, revisar = [], []
    if avisar:
        avisar("Test de juegos en curso. Buscando el proceso y consultando el sensor de red.")
    juego = vigia.detectar_juego(cfg)
    visible = bool(juego and (not objetivo or juego.casefold() == objetivo.casefold()))
    if not visible:
        procesos = psutil.process_iter(["name", "exe", "memory_info"])
        if objetivo:
            procesos = (p for p in procesos if (p.info["name"] or "").casefold() == objetivo.casefold())
        juego = vigia.detectar_juego(cfg, procesos=procesos)
    if juego and avisar:
        estado = "ventana detectada" if visible else "proceso detectado"
        avisar(f"Juego detectado: {juego} ({estado}).")
    muestra = red_router.ultima(cfg)
    if muestra:
        bien.append(red_router.texto_juego(muestra))
    else:
        revisar.append("Sin muestra reciente del sensor continuo de red.")
    _evaluar_equipo(sensores.leer(cfg.get("sensores")), bien, revisar)

    if juego:
        bien.insert(0, f"{'Juego abierto' if visible else 'Proceso de juego detectado'}: {juego}.")
        medicion, motivo = fps.medir_actual(juego, avisar=avisar) if avisar else fps.medir_actual(juego)
        if medicion:
            bien.insert(1, f"FPS reales: {medicion['fps']} promedio, 1 % bajo de {medicion['fps_1pc_bajo']} FPS "
                           f"y {medicion['cuadros']} cuadros medidos.")
        else:
            revisar.append(f"FPS sin medir: {motivo}")
        try:
            estado = json.loads(vigia._estado(cfg).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            estado = {}
        if estado.get("juego") == juego:
            bien.append("Modo juego activo.")
        else:
            revisar.append("El modo juego no figura activo para este juego.")
    else:
        revisar.append(f"FPS sin medir: no detecté {objetivo}." if objetivo else
                       "FPS sin medir: abre un juego para capturar cuadros reales.")

    lineas = ["Prueba de juegos (solo lectura)", "", "Mediciones:", *[f"  ✓ {dato}" for dato in bien]]
    if revisar:
        lineas += ["", "Revisar:", *[f"  ! {dato}" for dato in revisar]]
    return "\n".join(lineas)
