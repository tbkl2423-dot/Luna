"""Prueba de los escritorios de Norbanner, con el área de música aparte (2026-12-19).

SOLO LEE. No cambia de escritorio, no reinicia Norbanner y no mueve el mouse.
Revisa cada escritorio guardado (Música, Juego, Home, Limpio) y, en Música, el
visualizador, el disco, la letra, los controles y los archivos que Norbanner dibuja.
Mide unos 20 s de pantalla y de audio del escritorio que está puesto.

  python -m luna.prueba_escritorios
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import rutas

NORBANNER = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
SHELL = Path(os.environ.get("APPDATA", "")) / "Norbanner" / "shell.json"
CARPETA = rutas.DATOS / "Pruebas" / "Escritorios"
PEDIDO = re.compile(
    r"\b(test|testea|prueba|probar|revisa|mide)\w*\b.*\bescritorios\b"
    r"|\b(test|testea|prueba|probar|revisa|mide)\w*\b.*\b[aá]rea de m[uú]sica\b"
    r"|\bescritorios\b.*\b(m[uú]sica|musica)\b",
    re.I)
PEDIDO_RESULTADOS = re.compile(
    r"\b(resultados?|como (va|fue|salio)|informe)\b.*\bescritorios\b"
    r"|\b(resultados?|informe)\b.*\b[aá]rea de m[uú]sica\b",
    re.I)
ESPERADO = {
    "Música": {"visualizer", "music", "lyrics", "luna_control"},
    "Juego": {"music", "luna_reloj", "luna_sistema", "luna_control", "luna_chat"},
    "Home": {"luna_habitos", "luna_sistema", "luna_chat", "luna_apps", "luna_reloj", "calendar", "luna_control"},
    "Limpio": set(),
}
ESTILO_MUSICA = {
    "visualizer": "liquido",
    "music": "luna_disco",
    "lyrics": "luna_genero",
    "luna_control": "luna_cajon",
}
ARCHIVOS_MUSICA = (
    "luna_posicion_apple.json", "luna_notas.txt", "luna_voz.txt", "luna_genero.txt",
    "luna_letra_actual.json", "luna_letra_estado.json", "luna_letra_motion.json",
    "luna_vinilo.txt", "luna_color_ondas.txt",
)
SEGUNDOS = 20


def es_pedido(texto):
    t = texto or ""
    if re.search(r"\b(entorno|profundo|profunda|stream|directo)\b", t, re.I):
        return False
    if re.search(r"\bescritorio de m[uú]sica\b", t, re.I) and not re.search(r"\bescritorios\b|\b[aá]rea de m[uú]sica\b", t, re.I):
        return False
    return bool(PEDIDO.search(t))


def _json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None


def _edad(ruta):
    try:
        return round(time.time() - Path(ruta).stat().st_mtime, 1)
    except OSError:
        return None


def kinds(widgets):
    return [w.get("kind") for w in widgets or []]


def revisar_tema(nombre, widgets):
    """Fallos y mejoras de un escritorio guardado. No lee la pantalla."""
    fallos, mejoras = [], []
    tiene = set(kinds(widgets))
    if any(k == "claude" for k in tiene):
        fallos.append(f"El escritorio {nombre} trae el widget claude.")
    esperado = ESPERADO.get(nombre)
    if esperado is not None:
        faltan = sorted(esperado - tiene)
        sobran = sorted(tiene - esperado)
        if faltan:
            fallos.append(f"Al escritorio {nombre} le faltan widgets: {', '.join(faltan)}.")
        if sobran:
            mejoras.append(f"El escritorio {nombre} tiene widgets de más: {', '.join(sobran)}.")
    if nombre == "Música":
        por_kind = {w.get("kind"): w for w in widgets or []}
        for kind, estilo in ESTILO_MUSICA.items():
            w = por_kind.get(kind) or {}
            if w and w.get("style") != estilo:
                fallos.append(f"En Música, {kind} está en estilo {w.get('style') or 'vacío'} y se pidió {estilo}.")
            if w and w.get("background") not in (None, "none"):
                mejoras.append(f"En Música, {kind} no está transparente.")
        disco = por_kind.get("music") or {}
        partes = set(disco.get("parts") or [])
        faltan = [p for p in ("cover", "title", "artist", "controls") if p not in partes]
        if disco and faltan:
            fallos.append(f"Al disco de Música le faltan partes: {', '.join(faltan)}.")
        vis = por_kind.get("visualizer") or {}
        if vis and (float(vis.get("width") or 0) < 1600 or float(vis.get("height") or 0) < 900):
            mejoras.append("El visualizador de Música no cubre casi toda la pantalla.")
        if "luna_reloj" in tiene:
            mejoras.append("El escritorio Música todavía tiene el reloj; en el modo disco se pidió quitarlo.")
    return fallos, mejoras


def revisar(cfg=None):
    fallos, mejoras, metricas = [], [], {}
    d = _json(SHELL)
    if not d:
        return {"fallos": ["No pude leer shell.json de Norbanner."], "mejoras": [], "metricas": {}}
    desk = d.get("desktop") or {}
    temas = desk.get("themes") or []
    metricas["temas"] = []
    for t in temas:
        nombre = t.get("name")
        widgets = t.get("widgets") or []
        f, m = revisar_tema(nombre, widgets)
        fallos.extend(f)
        mejoras.extend(m)
        metricas["temas"].append({
            "nombre": nombre,
            "widgets": kinds(widgets),
            "estilos": {w.get("kind"): w.get("style") for w in widgets},
        })
    nombres = [t.get("name") for t in temas]
    for falta in ESPERADO:
        if falta not in nombres:
            fallos.append(f"No está guardado el escritorio {falta}.")

    actuales = desk.get("widgets") or []
    puesto = next((t.get("name") for t in temas if t.get("widgets") == actuales), None)
    movido = False
    if puesto is None:
        puesto = next((t.get("name") for t in temas if kinds(t.get("widgets")) == kinds(actuales)), None)
        movido = puesto is not None
    metricas["puesto"] = puesto
    metricas["movido"] = movido
    metricas["actual"] = kinds(actuales)
    if puesto is None:
        mejoras.append("El escritorio en pantalla no coincide con ninguno guardado.")
    elif movido:
        mejoras.append(f"El escritorio {puesto} tiene los widgets movidos respecto al tema guardado.")

    musica_puesta = "lyrics" in kinds(actuales) or "visualizer" in kinds(actuales)
    metricas["musica_en_pantalla"] = musica_puesta
    pos = _json(NORBANNER / "luna_posicion_apple.json") or {}
    suena = bool(pos.get("suena"))
    metricas["musica"] = {"suena": suena, "pista": pos.get("pista"), "edad_reloj_s": _edad(NORBANNER / "luna_posicion_apple.json")}
    archivos = {}
    for nombre in ARCHIVOS_MUSICA:
        ruta = NORBANNER / nombre
        archivos[nombre] = {"existe": ruta.is_file(), "edad_s": _edad(ruta),
                            "bytes": ruta.stat().st_size if ruta.is_file() else 0}
        if not ruta.is_file():
            # Los escribe la música mientras suena: en una PC donde todavía no ha sonado nada no es un fallo
            # (2026-12-20, prueba en una instalación nueva: 9 "fallos" que no lo eran).
            (fallos if suena else mejoras).append(
                f"Falta {nombre}, que usa el área de música" + ("." if suena else " (se crea al sonar música)."))
    metricas["archivos_musica"] = archivos
    if suena and musica_puesta:
        if (metricas["musica"]["edad_reloj_s"] or 0) > 2:
            fallos.append(f"Suena música y el reloj de la letra lleva {metricas['musica']['edad_reloj_s']} s quieto.")
        if (archivos["luna_notas.txt"]["edad_s"] or 99) > 2:
            fallos.append(f"Suena música en el escritorio Música y las notas llevan {archivos['luna_notas.txt']['edad_s']} s quietas.")
    elif not musica_puesta:
        mejoras.append("El escritorio Música no está en pantalla: el visualizador, el disco y la letra no se pudieron medir a la vista.")
    if not suena:
        mejoras.append("No suena música: no se midió el desfase de la letra ni las notas al ritmo de la canción.")
    return {"fallos": fallos, "mejoras": mejoras, "metricas": metricas}


def medir_pantalla(segundos=SEGUNDOS):
    import numpy as np
    from PIL import Image, ImageGrab
    from . import luces
    tiempos, difs, capturas = [], [], []
    antes = None
    try:
        pico = luces.medidor_audio()
    except Exception as e:  # noqa: BLE001
        pico = None
        error_audio = str(e)
    else:
        error_audio = None
    picos = []
    fin = time.time() + segundos
    while time.time() < fin:
        t0 = time.perf_counter()
        img = ImageGrab.grab()
        gris = np.asarray(img.convert("L").resize((320, 180), Image.BILINEAR), dtype=np.int16)
        ahora = time.time()
        tiempos.append(ahora)
        capturas.append((time.perf_counter() - t0) * 1000)
        if antes is not None:
            difs.append(float(np.abs(gris - antes).mean()))
        antes = gris
        if pico:
            try:
                picos.append(float(pico()))
            except Exception as e:  # noqa: BLE001
                error_audio = str(e)
                pico = None
        resto = 1 / 12 - (time.perf_counter() - t0)
        if resto > 0:
            time.sleep(resto)
    fps = round((len(tiempos) - 1) / (tiempos[-1] - tiempos[0]), 2) if len(tiempos) > 1 else 0
    return {
        "cuadros": len(tiempos),
        "fps": fps,
        "captura_ms_mediana": round(statistics.median(capturas), 1) if capturas else None,
        "cambio_mediana": round(statistics.median(difs), 2) if difs else None,
        "audio_muestras": len(picos),
        "audio_pico_max": round(max(picos), 4) if picos else None,
        "error_audio": error_audio,
    }


def texto_informe(inicio, fin, base, vivo):
    m = base["metricas"]
    lineas = [
        f"Prueba de los escritorios {inicio}–{fin}.",
        "Solo lectura: escritorios guardados, área de música, pantalla y audio. No cambia de escritorio.",
        "",
        "Métricas:",
        f"  En pantalla: {m.get('puesto') or 'sin tema'}"
        f"{' (widgets movidos)' if m.get('movido') else ''}, widgets {m.get('actual')}.",
        f"  Música en pantalla: {m.get('musica_en_pantalla')}. Suena: {(m.get('musica') or {}).get('suena')}. "
        f"Pista: {(m.get('musica') or {}).get('pista')}.",
        f"  Video: {vivo.get('cuadros')} cuadros, {vivo.get('fps')} cuadros/s, "
        f"captura mediana {vivo.get('captura_ms_mediana')} ms, cambio mediano {vivo.get('cambio_mediana')}.",
        f"  Audio: {vivo.get('audio_muestras')} muestras, pico máximo {vivo.get('audio_pico_max')}.",
    ]
    for t in m.get("temas") or []:
        lineas.append(f"  {t.get('nombre')}: {t.get('widgets')} estilos {t.get('estilos')}.")
    lineas.append("")
    lineas.append("Fallos:" if base["fallos"] else "Fallos: ninguno en esta corrida.")
    lineas += [f"  - {f}" for f in base["fallos"]]
    lineas.append("")
    lineas.append("Mejoras:" if base["mejoras"] else "Mejoras: ninguna nueva en esta corrida.")
    lineas += [f"  - {f}" for f in base["mejoras"]]
    lineas.append(f"Carpeta: {CARPETA}")
    return "\n".join(lineas)


def correr(cfg=None, segundos=SEGUNDOS):
    inicio = datetime.now()
    carpeta = CARPETA / inicio.strftime("%Y-%m-%d_%H%M")
    carpeta.mkdir(parents=True, exist_ok=True)
    base = revisar(cfg)
    vivo = medir_pantalla(segundos)
    if vivo.get("error_audio"):
        base["fallos"].append(f"No pude leer el audio: {vivo['error_audio']}")
    if vivo.get("fps", 0) < 8:
        base["fallos"].append(f"La captura de pantalla solo llegó a {vivo.get('fps')} cuadros/s.")
    if base["metricas"].get("musica_en_pantalla") and (vivo.get("cambio_mediana") or 0) < 0.12:
        base["mejoras"].append("El escritorio Música casi no cambió en pantalla.")
    fin = datetime.now()
    texto = texto_informe(inicio.strftime("%H:%M:%S"), fin.strftime("%H:%M:%S"), base, vivo)
    informe = {"inicio": inicio.isoformat(timespec="seconds"), "fin": fin.isoformat(timespec="seconds"),
               "fallos": base["fallos"], "mejoras": base["mejoras"], "metricas": {**base["metricas"], "vivo": vivo},
               "texto": texto}
    (carpeta / "informe.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (carpeta / "informe.txt").write_text(texto, encoding="utf-8")
    global ULTIMA
    ULTIMA = carpeta
    return texto


ULTIMA = None


def ultima_carpeta():
    carpetas = sorted(p for p in CARPETA.glob("*") if p.is_dir()) if CARPETA.is_dir() else []
    return carpetas[-1] if carpetas else None


def corriendo():
    try:
        import psutil
        yo = os.getpid()
        return any(p.info["pid"] != yo and "luna.prueba_escritorios" in " ".join(p.info.get("cmdline") or [])
                   for p in psutil.process_iter(["pid", "cmdline"]))
    except Exception:  # noqa: BLE001
        return False


def resultados():
    carpeta = ultima_carpeta()
    try:
        return (carpeta / "informe.txt").read_text(encoding="utf-8") + (
            "\n(La prueba sigue corriendo.)" if corriendo() else "")
    except (OSError, TypeError):
        return "Todavía no hay resultados del test de los escritorios."


def atajo(peticion, cfg=None):
    """Solo con el cerebro apagado."""
    if PEDIDO_RESULTADOS.search(peticion or ""):
        return resultados()
    return empezar() if es_pedido(peticion) else None


def empezar():
    if corriendo():
        return "El test de los escritorios ya está corriendo. Pide «resultados del test de los escritorios»."
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), "-m", "luna.prueba_escritorios"],
                     cwd=rutas.SISTEMA, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    return ("Empecé el test de los escritorios (solo lee, unos 20 s), con el área de música aparte. "
            "No cambia de escritorio. Pide «resultados del test de los escritorios».")


def main():
    from . import nucleo
    print(correr(nucleo.cargar_config()), flush=True)


if __name__ == "__main__":
    main()
