"""Luna escanea OBS y los directos del usuario para configurar OBS según SU contenido y SU PC (2026-12-21).

Usuario: "tiene que escanear OBS y mis streams para configurar obs de acuerdo a mi contenido y a mi pc" y
"todo ese escáner lo debe hacer luna". Código, sin IA: lee los registros de OBS, la colección de escenas, el perfil
y la base de sensores de la Vigía. Lo que encuentra ajusta el plan de obs.configurar con pruebas:
- Si los directos perdieron fotogramas (red / codificación / render), el plan no sube de calidad: baja un escalón.
- Si un juego nunca se dejó capturar con «Captura de juego» (p. ej. el anticheat de Roblox), propone una captura
  de ventana para ese juego debajo de la captura de juego (se ve sola cuando la de juego no engancha).
"""
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import obs, sensores

# Lo que se sabe del contenido de cada juego. El nombre visible y el tipo; lo demás se MIDE en los registros.
JUEGOS = {
    "javaw.exe": ("Minecraft", "detalle"), "Minecraft.exe": ("Minecraft", "detalle"),
    "Minecraft.Windows.exe": ("Minecraft", "detalle"),
    "FortniteClient-Win64-Shipping.exe": ("Fortnite", "accion"),
    "RobloxPlayerBeta.exe": ("Roblox", "variado"),
}
TIPOS = {"detalle": "mucho detalle fino (bloques, texturas): agradece bitrate alto",
         "accion": "acción rápida: los 60 FPS importan más que la resolución",
         "variado": "contenido variado"}
NO_JUEGOS = {"obs64.exe", "brave.exe", "warp.exe", "discord.exe", "explorer.exe", "juego.exe",
             "FortniteBootstrapper.exe"}
UMBRAL_PCT = 1.0  # % de fotogramas perdidos a partir del cual algo NO va bien

_HORA = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\.\d+: ?(.*)$")


def _lineas(archivo):
    """[(datetime, texto)] de un registro de OBS, con el día sacado del nombre (cruza medianoche)."""
    m = re.match(r"(\d{4}-\d{2}-\d{2}) (\d{2})-(\d{2})-(\d{2})", archivo.stem)
    if not m:
        return []
    dia = datetime.fromisoformat(m[1])
    r, previo = [], None
    for linea in archivo.read_text(encoding="utf-8", errors="replace").splitlines():
        h = _HORA.match(linea)
        if not h:
            continue
        t = dia + timedelta(hours=int(h[1]), minutes=int(h[2]), seconds=int(h[3]))
        if previo and t < previo - timedelta(hours=1):
            dia += timedelta(days=1)
            t += timedelta(days=1)
        previo = t
        r.append((t, h[4]))
    return r


def _sensores(cfg, inicio, fin):
    try:
        con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db")
        fila = con.execute("SELECT COUNT(*), AVG(gpu_uso_pct), MAX(gpu_uso_pct), AVG(cpu_pct), MAX(cpu_pct), "
                           "MAX(gpu_temp_c) FROM muestras WHERE fecha BETWEEN ? AND ?",
                           (inicio.isoformat(), fin.isoformat())).fetchone()
        juegos = dict(con.execute("SELECT juego, COUNT(*) FROM muestras WHERE fecha BETWEEN ? AND ? AND juego IS NOT "
                                  "NULL GROUP BY juego", (inicio.isoformat(), fin.isoformat())).fetchall())
        con.close()
    except (sqlite3.Error, OSError, KeyError, TypeError):
        return None, {}
    if not fila or not fila[0]:
        return None, {k: v for k, v in juegos.items() if k not in NO_JUEGOS}
    return ({"muestras": fila[0], "gpu_prom": round(fila[1] or 0), "gpu_max": fila[2],
             "cpu_prom": round(fila[3] or 0), "cpu_max": fila[4], "gpu_temp_max": fila[5]},
            {k: v for k, v in juegos.items() if k not in NO_JUEGOS})


def directo(archivo, cfg=None, escenas_juego=("Juego",)):
    """Lo que pasó en UN registro de OBS con directo; None si no transmitió."""
    lineas = _lineas(archivo)
    i0 = next((i for i, (_, l) in enumerate(lineas) if l.startswith("==== Streaming Start")), None)
    if i0 is None:
        return None
    i1 = next((i for i, (_, l) in enumerate(lineas) if i > i0 and l.startswith("==== Streaming Stop")), len(lineas) - 1)
    inicio, fin = lineas[i0][0], lineas[i1][0]
    antes = [l for _, l in lineas[:i0]]
    valor = lambda patron: next((m[1] for l in reversed(antes) if (m := re.search(patron, l))), None)  # noqa: E731
    estudio = any("Preview/Program mode" in l or "User switched Program to scene" in l for _, l in lineas)
    programa, _, _ = obs._escenas_al_aire("\n".join(antes), estudio)
    al_aire, desde = {}, inicio
    intentos, enganchados, ultimo = {}, set(), None
    # «se ve»: tiempo al aire en una escena de juego mientras la captura de juego NO tenía imagen
    enganchado, negro, marca = False, 0.0, inicio

    def _sumar_negro(hasta):
        return (hasta - marca).total_seconds() if programa in escenas_juego and not enganchado else 0.0

    for t, l in lineas[i0:i1 + 1]:
        m = re.match(r"(User switched Program to scene|User switched to scene|Switched to scene) '(.+)'", l)
        if m and (not estudio or m[1] == "User switched Program to scene"):
            negro, marca = negro + _sumar_negro(t), t
            if programa:
                al_aire[programa] = al_aire.get(programa, 0) + (t - desde).total_seconds()
            programa, desde = m[2], t
        h = re.search(r"attempting to hook process: (\S+)", l)
        if h:
            ultimo = h[1]
            intentos[ultimo] = intentos.get(ultimo, 0) + 1
        elif "shared texture capture successful" in l and ultimo:
            enganchados.add(ultimo)
        if "shared texture capture successful" in l or "capture stopped" in l:
            negro, marca = negro + _sumar_negro(t), t
            enganchado = "successful" in l
    negro += _sumar_negro(fin)
    if programa:
        al_aire[programa] = al_aire.get(programa, 0) + (fin - desde).total_seconds()
    texto = "\n".join(l for _, l in lineas[i0:i1 + 1])
    uso, juegos_vigia = _sensores(cfg, inicio, fin) if cfg is not None else (None, {})
    juegos = {p for p in intentos if p not in NO_JUEGOS} | set(juegos_vigia)
    return {"archivo": archivo.name, "inicio": inicio, "minutos": round((fin - inicio).total_seconds() / 60),
            "resolucion": valor(r"output resolution:\s*(\d+x\d+)"), "fps": valor(r"fps:\s*(\d+)/1"),
            "bitrate": int(b) if (b := valor(r"^\s*bitrate:\s*(\d+)")) else None,
            "perdidos": obs.metricas_log(texto), "modo_estudio": estudio,
            "al_aire_min": {k: round(v / 60) for k, v in al_aire.items()},
            "sin_imagen_min": round(negro / 60),
            "juegos": sorted(juegos), "captura_ok": sorted(enganchados - NO_JUEGOS),
            "captura_falla": sorted(p for p in intentos if p not in enganchados and p not in NO_JUEGOS
                                    and intentos[p] >= 5),
            "uso": uso}


def directos(cfg=None):
    return [d for f in sorted((obs.OBS / "logs").glob("*.txt"), key=lambda x: x.stat().st_mtime)
            if (d := directo(f, cfg))]


def escena_actual():
    """Cómo está OBS en disco: perfil activo (video/encoder/bitrate), escenas y sus fuentes, plataforma."""
    g = obs._ini(obs._ini_activo())
    carpeta = g.get("Basic", "ProfileDir", fallback="")
    archivo = g.get("Basic", "SceneCollectionFile", fallback=obs.COLECCION)
    try:
        col = json.loads((obs.OBS / "basic" / "scenes" / f"{Path(archivo).stem}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        col = {"sources": []}
    tipos = {f.get("name"): f.get("id") for f in col.get("sources", []) if f.get("id") != "scene"}
    escenas = {f["name"]: [(i.get("name"), tipos.get(i.get("name"))) for i in f.get("settings", {}).get("items", [])]
               for f in col.get("sources", []) if f.get("id") == "scene"}
    return {"perfil": carpeta, "valores": obs.valores_perfil(carpeta), "coleccion": Path(archivo).stem,
            "escenas": escenas, "plataforma": obs.plataforma(),
            "modo_estudio": g.getboolean("BasicWindow", "PreviewProgramMode", fallback=False)}


def contenido(lista):
    """Por juego: minutos de directo en que estuvo abierto y si la captura de juego funcionó alguna vez."""
    r = {}
    for d in lista:
        for exe in d["juegos"]:
            nombre, tipo = JUEGOS.get(exe, (exe.removesuffix(".exe"), "variado"))
            j = r.setdefault(nombre, {"exe": exe, "tipo": tipo, "directos": 0, "captura_ok": False, "falla": 0})
            j["directos"] += 1
            j["captura_ok"] |= exe in d["captura_ok"]
            j["falla"] += exe in d["captura_falla"]
    return r


def _escalon(cat, actual, pasos):
    """Perfil de stream del catálogo `pasos` escalones más ligero que `actual` (por bitrate)."""
    orden = cat["stream"]
    i = next((k for k, p in enumerate(orden) if p["bitrate_kbps"] <= actual), len(orden) - 1)
    return orden[min(len(orden) - 1, i + pasos)]


def ajustar(plan, d, lista, cat):
    """Ajusta el plan de obs.calcular_plan con lo MEDIDO en los directos. Devuelve (plan, [motivos])."""
    motivos = []
    recientes = lista[-3:]
    limpios = [x for x in recientes if x.get("bitrate") and (x["perdidos"].get("red_pct") or 0) <= 0.5]
    if not plan.stream and limpios:
        # sin velocidad de subida medida, los directos sin pérdidas por red SON la medición (2026-12-21)
        probado = max(x["bitrate"] for x in limpios)
        full_hd = d.get("ancho", 1920) >= 1920
        p = next((s for s in cat["stream"] if s["bitrate_kbps"] <= probado and (d.get("nvenc", True) or not s.get("nvenc"))
                  and (full_hd or s["resolucion"] != "1080p")), None)
        if p:
            plan = plan.model_copy(update={
                "stream": obs.Stream(**{k: p[k] for k in obs.Stream.model_fields}),
                "motivo": plan.motivo.replace("stream «ninguno»", f"stream «{p['nombre']}» (probado en tus directos)")})
            motivos.append(f"No hay una medición de subida guardada, pero {len(limpios)} directo(s) tuyos a "
                           f"{probado} kbps salieron sin pérdidas por red: esa subida está probada.")
    if not plan.stream or not recientes:
        if not recientes:
            motivos.append("Aún no hay directos en los registros de OBS: el plan sale solo de la PC y la red.")
        return plan, motivos
    peor = lambda k: max((x["perdidos"].get(k) or 0) for x in recientes)  # noqa: E731
    red, cod, ren = peor("red_pct"), peor("codificacion_pct"), peor("render_pct")
    gpu = max((x["uso"] or {}).get("gpu_prom") or 0 for x in recientes)
    probado = max((x["bitrate"] or 0) for x in recientes)
    elegido = next((p for p in cat["stream"] if p["bitrate_kbps"] == plan.stream.bitrate_kbps
                    and p["resolucion"] == plan.stream.resolucion and p["fps"] == plan.stream.fps), None)
    nuevo = elegido
    if red > UMBRAL_PCT:
        nuevo = _escalon(cat, min(plan.stream.bitrate_kbps, probado or plan.stream.bitrate_kbps), 1)
        motivos.append(f"En tus últimos directos se perdió hasta {red} % por red: bajo un escalón el bitrate.")
    elif cod > UMBRAL_PCT or ren > UMBRAL_PCT or gpu > 90:
        nuevo = _escalon(cat, plan.stream.bitrate_kbps, 1)
        motivos.append(f"Tu PC se quedó corta en directo (codificación {cod} %, render {ren} %, GPU prom {gpu} %): "
                       "perfil un escalón más ligero.")
    else:
        motivos.append(f"Tus últimos {len(recientes)} directos salieron limpios (red ≤ {red} %, codificación ≤ {cod} %, "
                       f"render ≤ {ren} %, GPU prom ≤ {gpu} %): tu PC y tu red aguantan "
                       f"{recientes[-1]['resolucion']} a {recientes[-1]['fps']} FPS y {probado} kbps.")
        if probado and plan.stream.bitrate_kbps > probado + 1000:
            # subir sí, pero de a poco: un escalón por encima de lo ya probado, y se mide con «luna obs medir»
            nuevo = next((p for p in reversed(cat["stream"]) if p["bitrate_kbps"] > probado
                          and p["bitrate_kbps"] <= plan.stream.bitrate_kbps), elegido)
            motivos.append(f"Subo solo un escalón sobre lo probado ({probado} → {nuevo['bitrate_kbps']} kbps); "
                           "después de transmitir, «luna obs medir» dice si se queda.")
    tipos = {j["tipo"] for j in contenido(recientes).values()}
    if "detalle" in tipos and nuevo and nuevo["resolucion"] == "1080p":
        motivos.append("Minecraft tiene mucho detalle fino: se mantiene 1080p con el bitrate más alto que aguantas.")
    if "accion" in tipos and nuevo and nuevo["fps"] != 60:
        mejor60 = next((p for p in cat["stream"] if p["fps"] == 60 and p["bitrate_kbps"] <= nuevo["bitrate_kbps"]),
                       None)
        if mejor60:
            nuevo = mejor60
            motivos.append("Juegos de acción (Fortnite): prioridad a 60 FPS sobre la resolución.")
    if nuevo and nuevo is not elegido:
        plan = plan.model_copy(update={"stream": obs.Stream(**{k: nuevo[k] for k in obs.Stream.model_fields})})
    return plan, motivos


def capturas_a_crear(lista, estado_obs):
    """Juegos cuya «Captura de juego» nunca enganchó: [(nombre fuente, exe)] que aún no tienen captura de ventana."""
    existentes = {n for items in estado_obs["escenas"].values() for n, t in items if t == "window_capture"}
    r = []
    for nombre, j in contenido(lista).items():
        fuente = f"Ventana de {nombre}"
        if not j["captura_ok"] and j["falla"] and fuente not in existentes:
            r.append((fuente, j["exe"]))
    return r


def crear_capturas(capturas, escena="Juego"):
    """Por obs-websocket (OBS abierto): captura de ventana (WGC) DEBAJO de la de juego, siempre visible: si la de
    juego no engancha (anticheat), se ve esta; si engancha, la tapa. Devuelve (texto, previo para deshacer)."""
    from . import obs_vivo
    hechas = []
    with obs_vivo.conectar() as c:
        for fuente, exe in capturas:
            r = c.pedir("CreateInput", {"sceneName": escena, "inputName": fuente, "inputKind": "window_capture",
                                        "inputSettings": {"window": f"{exe.removesuffix('.exe')}::{exe}",
                                                          "priority": 2, "method": 2, "cursor": False},
                                        "sceneItemEnabled": True})
            c.pedir("SetSceneItemIndex", {"sceneName": escena, "sceneItemId": r["sceneItemId"], "sceneItemIndex": 0})
            c.pedir("SetSceneItemTransform", {"sceneName": escena, "sceneItemId": r["sceneItemId"],
                                              "sceneItemTransform": {"boundsType": "OBS_BOUNDS_SCALE_INNER",
                                                                     "boundsWidth": 1920, "boundsHeight": 1080,
                                                                     "positionX": 0, "positionY": 0}})
            hechas.append(fuente)
    return ("Capturas de ventana añadidas a la escena " + escena + ": " + ", ".join(hechas) + "."), hechas


def borrar_capturas(nombres):
    from . import obs_vivo
    with obs_vivo.conectar() as c:
        for n in nombres:
            c.pedir("RemoveInput", {"inputName": n})
    return "Capturas de ventana quitadas: " + ", ".join(nombres) + "."


def informe(estado_obs, lista):
    """Texto del escaneo para el usuario: OBS hoy, cada directo y el contenido."""
    v = estado_obs["valores"]
    enc = v.get("streamEncoder.json") or {}
    t = [f"OBS hoy: perfil «{estado_obs['perfil']}», {v.get('Video.OutputCX')}x{v.get('Video.OutputCY')} a "
         f"{v.get('Video.FPSCommon')} FPS, {v.get('AdvOut.Encoder')} {enc.get('bitrate')} kbps "
         f"({enc.get('rate_control')}, preset {enc.get('preset2')}), plataforma {estado_obs['plataforma']}"
         + (", modo estudio" if estado_obs["modo_estudio"] else "") + ".",
         "Escenas: " + "; ".join(f"{e} ({', '.join(n for n, _ in items)})" for e, items in estado_obs["escenas"].items())
         + "."]
    t.append(f"\nDirectos encontrados: {len(lista)}.")
    for d in lista:
        p, u = d["perdidos"], d["uso"] or {}
        perdidos = ", ".join(f"{n} {p[k]} %" for k, n in (("red_pct", "red"), ("codificacion_pct", "codificación"),
                                                         ("render_pct", "render")) if p.get(k) is not None)
        aire = ", ".join(f"{e} {m} min" for e, m in sorted(d["al_aire_min"].items(), key=lambda x: -x[1]))
        t.append(f"- {d['inicio']:%d/%m %H:%M}, {d['minutos']} min, {d['resolucion']}@{d['fps']} {d['bitrate']} kbps. "
                 f"Al aire: {aire or '?'}. "
                 f"Juegos: {', '.join(dict.fromkeys(JUEGOS.get(j, (j,))[0] for j in d['juegos'])) or '—'}. "
                 + (f"SIN IMAGEN DEL JUEGO al aire {d['sin_imagen_min']} min (escena de juego sin captura). "
                    if d["sin_imagen_min"] >= 1 else "") +
                 f""
                 f"Perdidos: {perdidos or 'sin datos'}."
                 + (f" GPU prom {u['gpu_prom']} % (máx {u['gpu_max']}), CPU prom {u['cpu_prom']} %." if u else "")
                 + (f" La captura de juego NO enganchó: {', '.join(JUEGOS.get(j, (j,))[0] for j in d['captura_falla'])}."
                    if d["captura_falla"] else ""))
    c = contenido(lista)
    if c:
        t.append("\nTu contenido: " + "; ".join(
            f"{n} en {j['directos']} directo(s), {TIPOS[j['tipo']]}"
            + ("" if j["captura_ok"] else (", la captura de juego nunca funcionó (anticheat): sale por la escena "
                                           "Escritorio" if j["falla"] else "")) for n, j in c.items()) + ".")
    return "\n".join(t)
