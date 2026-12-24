"""El género de la canción que suena, para el estilo de la letra del escritorio Música (2026-12-17).

Usuario: "revisa la letra de las canciones, dependiendo el género será el estilo de la letra" y "pero si se usan
programas como Apple Music, Spotify, el género y la letra lo tienen". Norbanner (luna_widgets.rs) escribe lo que
suena en luna_cancion.txt: título, artista, álbum y los géneros que el reproductor le mandó a Windows. Si el
reproductor mandó el género, Norbanner ya eligió el estilo solo. Si no (Spotify casi nunca lo manda), la vigía de
Luna lo averigua aquí: primero lo que ya sabe del artista; si no, le pregunta UNA vez a la IA local y lo guarda.
La respuesta va a luna_genero.txt ("título\\tartista\\testilo") y Norbanner la lee.
"""
import json
import os
import re
import threading
from pathlib import Path

from . import nucleo

NORBANNER = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
CANCION = NORBANNER / "luna_cancion.txt"
GENERO = NORBANNER / "luna_genero.txt"
MEMORIA = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "generos.json"
# 2026-12-17 ("a cada canción agrégale su portada"): el catálogo público de Apple (iTunes Search) da el género real
# y la portada de cada canción; solo se manda título y artista. Se guarda para no volver a preguntar.
CATALOGO = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "catalogo.json"
PORTADAS = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "portadas"

# Los mismos que estilo_por_genero en luna_widgets.rs (en el mismo orden: el primero que cuadra gana).
PALABRAS = [
    ("gigante", ["rap", "hip", "trap", "reggaet", "regueton", "urbano", "drill", "grime"]),
    ("repetido", ["electr", "edm", "house", "techno", "dance", "trance", "dubstep", "drum", "synth"]),
    ("letras", ["rock", "metal", "punk", "grunge", "hardcore", "emo"]),
    ("diagonal", ["balad", "r&b", "rnb", "soul", "jazz", "blues", "bolero", "romant"]),
    ("circulo", ["lo-fi", "lofi", "acous", "acúst", "acust", "folk", "ambient", "classical", "clásic", "clasic",
                 "chill", "piano", "instrumental", "new age", "soundtrack", "tranquil", "reggae", "ska",
                 "dancehall", "dub", "singer"]),
    ("espejo", ["indie", "alternat"]),
    ("escalera", ["pop", "latin", "anime", "j-pop", "k-pop", "cumbia", "salsa", "bachata", "regional",
                  "mexican", "banda", "norteñ", "corrido", "grupero", "ranchera"]),
]
GENEROS_IA = ["rap", "electronica", "rock", "balada", "tranquila", "indie", "pop"]

_estado = {"hecha": None, "hilo": None}


def estilo_por_genero(texto):
    g = (texto or "").lower()
    if not g.strip():
        return None
    for estilo, palabras in PALABRAS:
        if any(p in g for p in palabras):
            return estilo
    return None


def leer_cancion(ruta=None):
    """(título, artista, álbum, géneros) de lo que suena, o None."""
    ruta = ruta or CANCION
    try:
        lineas = ruta.read_text(encoding="utf-8").split("\n")
    except OSError:
        return None
    lineas += [""] * (4 - len(lineas))
    titulo, artista, album, generos = (x.strip() for x in lineas[:4])
    return (titulo, artista, album, generos) if titulo else None


def es_motor(fuente):
    """¿Viene de Sona, el motor de Música?"""
    from . import plataforma_musica
    return plataforma_musica.es_sona(fuente)


def leer_reproduccion_sona():
    """Lee la identidad real y valida que provenga de la plataforma elegida (al principio solo era Sona)."""
    try:
        lineas = CANCION.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if len(lineas) >= 5 and lineas[0].strip() and es_motor(lineas[4].strip()):
        return tuple(x.strip() for x in lineas[:4])
    return None


def sonando(ruta=None):
    """True/False si la canción suena o está en pausa (lo dice Moon en el sexto renglón); None si no hay canción."""
    try:
        lineas = (ruta or CANCION).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return lineas[5].strip() == "1" if len(lineas) >= 6 and lineas[0].strip() else None


def escribir(titulo, artista, estilo, ruta=None):
    ruta = ruta or GENERO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(f"{titulo}\t{artista}\t{estilo}", encoding="utf-8")
    os.replace(tmp, ruta)


def _memoria(ruta=None):
    ruta = ruta or MEMORIA
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def recordar(artista, estilo, ruta=None):
    ruta = ruta or MEMORIA
    m = _memoria(ruta)
    m[artista.lower()] = estilo
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def _bajar(url, timeout=8):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Luna/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _clave_catalogo(titulo, artista):
    return f"{titulo}\t{artista}".lower()


def _leer_catalogo(ruta=None):
    try:
        return json.loads((ruta or CATALOGO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def catalogo(titulo, artista, bajar=None, ruta=None, portadas=None):
    """{"genero": ..., "portada": ruta del jpg o ""} de la canción según el catálogo de Apple (guardado); {} si no
    está o no hay internet (se vuelve a intentar la próxima vez)."""
    import hashlib
    import urllib.parse
    bajar = bajar or _bajar
    ruta, portadas = ruta or CATALOGO, portadas or PORTADAS
    clave = _clave_catalogo(titulo, artista)
    datos = _leer_catalogo(ruta)
    if clave in datos:
        return datos[clave]
    try:
        q = urllib.parse.urlencode({"term": f"{titulo} {artista}", "entity": "song", "limit": 1})
        res = json.loads(bajar("https://itunes.apple.com/search?" + q)).get("results") or []
    except Exception:  # noqa: BLE001 - sin internet: después
        return {}
    info = {"genero": "", "portada": ""}
    if res:
        info["genero"] = res[0].get("primaryGenreName", "")
        url = (res[0].get("artworkUrl100") or "").replace("100x100bb", "300x300bb")
        if url:
            try:
                portadas.mkdir(parents=True, exist_ok=True)
                archivo = portadas / (hashlib.sha1(clave.encode()).hexdigest()[:16] + ".jpg")
                archivo.write_bytes(bajar(url))
                info["portada"] = str(archivo)
            except Exception:  # noqa: BLE001
                pass
    datos[clave] = info
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def preguntar_ia(cfg, titulo, artista, album, chat=None):
    """El estilo según la IA local (una palabra de GENEROS_IA), o None si no contesta algo de la lista."""
    chat = chat or nucleo.chat
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    sistema = ("Eres experto en música. Contesta SOLO una palabra de esta lista, la que mejor describa el género: "
               + ", ".join(GENEROS_IA) + ".")
    usuario = f"Canción: {titulo}\nArtista: {artista}\nÁlbum: {album or '-'}\n¿Género?"
    texto = chat(cfg, modelo, sistema, usuario, temperatura=0, num_predict=10).lower()
    for g in GENEROS_IA:
        if re.search(rf"\b{g}\b", texto):
            return estilo_por_genero(g)
    return None


def tick(cfg, juego=None, log=print, chat=None):
    """En cada vuelta de la vigía: si cambió la canción y el reproductor no mandó género, lo averigua."""
    c = leer_cancion()
    if not c:
        return
    titulo, artista, album, generos = c
    clave = (titulo, artista)
    if _estado["hecha"] == clave:
        return
    estilo = estilo_por_genero(generos) or (_memoria().get(artista.lower()) if artista else None)
    if estilo:
        escribir(titulo, artista, estilo)
        _estado["hecha"] = clave
        return
    hilo = _estado["hilo"]
    if juego or (hilo and hilo.is_alive()):
        return  # jugando no se carga la IA; se intenta en la siguiente canción o vuelta
    _estado["hecha"] = clave

    def trabajo():
        estilo_cat = estilo_por_genero(catalogo(titulo, artista).get("genero", ""))
        if estilo_cat:
            if artista:
                recordar(artista, estilo_cat)
            escribir(titulo, artista, estilo_cat)
            log(f"género de «{titulo}» ({artista}) según el catálogo: letra en estilo {estilo_cat}")
            return
        try:
            with nucleo.turno_ollama(timeout=0):
                estilo_ia = preguntar_ia(cfg, titulo, artista, album, chat)
                nucleo.descargar_de_vram(cfg, cfg["agentes"]["optimizacion"]["modelo"])  # 8 GB: no se queda
        except Exception as e:  # noqa: BLE001 - Ollama ocupado o apagado: la letra queda en escalera
            log(f"género: no pude preguntar a la IA ({type(e).__name__}: {e})")
            _estado["hecha"] = None
            return
        estilo_final = estilo_ia or "escalera"
        if artista and estilo_ia:
            recordar(artista, estilo_ia)
        escribir(titulo, artista, estilo_final)
        log(f"género de «{titulo}» ({artista}): letra en estilo {estilo_final}")

    _estado["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _estado["hilo"].start()
