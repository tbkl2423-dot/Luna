"""Letras sincronizadas para los edits (2026-12-18).

Las mismas que usa Norbanner (lrclib.net), así el video queda al tiempo con lo que suena en Apple Music. Se guardan
en Datos\\Musica\\Ediciones\\letras\\<clave>.json para no volver a pedirlas.
"""
import json
import re

from .. import rutas

CARPETA = rutas.DATOS / "Musica" / "Ediciones"
LETRAS = CARPETA / "letras"
API = "https://lrclib.net/api"
AGENTE = "Luna-ediciones/1.0 (lyric videos de escritorio)"

_TIEMPO = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_PALABRA = re.compile(r"<(\d+):(\d+(?:\.\d+)?)>")


def clave(texto):
    return "".join(c for c in (texto or "").lower() if c.isalnum())


def nombre(titulo, artista):
    return f"{clave(artista)}_{clave(titulo)}"[:120] or "sin_nombre"


def parsear_lrc(texto):
    """[(segundos, texto, [(segundos, palabra)] o [])] ordenado. Las líneas vacías marcan silencios."""
    lineas = []
    for renglon in (texto or "").splitlines():
        tiempos = _TIEMPO.findall(renglon)
        if not tiempos:
            continue
        cuerpo = _TIEMPO.sub("", renglon)
        palabras = []
        if _PALABRA.search(cuerpo):
            partes = _PALABRA.split(cuerpo)  # texto, m, s, texto, m, s, texto...
            for k in range(1, len(partes) - 2, 3):
                t = int(partes[k]) * 60 + float(partes[k + 1])
                for p in partes[k + 2].split():
                    palabras.append((t, p))
            cuerpo = _PALABRA.sub("", cuerpo)
        cuerpo = " ".join(cuerpo.split())
        for m, s in tiempos:
            lineas.append((int(m) * 60 + float(s), cuerpo, palabras))
    return sorted(lineas, key=lambda x: x[0])


def _elegir(resultados, titulo, artista, duracion=None):
    def puntos(r):
        p = 0.0
        if r.get("syncedLyrics"):
            p += 100
        elif r.get("instrumental"):
            p += 40
        if clave(r.get("trackName")) == clave(titulo):
            p += 30
        if clave(artista) and clave(artista).split()[0][:5] in clave(r.get("artistName")):
            p += 20
        if duracion and r.get("duration"):
            p -= min(30.0, abs(r["duration"] - duracion))
        return p
    buenos = sorted(resultados or [], key=puntos, reverse=True)
    return buenos[0] if buenos and puntos(buenos[0]) >= 60 else None


def bajar(titulo, artista, duracion=None, sesion=None):
    """{"titulo", "artista", "duracion", "instrumental", "lineas": [[t, texto, [[t, palabra]]]]} o None."""
    import requests
    s = sesion or requests.Session()
    s.headers["User-Agent"] = AGENTE
    principal = artista.split(" & ")[0].split(",")[0].strip()
    intentos = [{"track_name": titulo, "artist_name": artista}, {"track_name": titulo, "artist_name": principal},
                {"q": f"{titulo} {principal}"}]
    for params in intentos:
        try:
            r = s.get(f"{API}/search", params=params, timeout=20)
            r.raise_for_status()
            elegido = _elegir(r.json(), titulo, artista, duracion)
        except (requests.RequestException, ValueError):
            elegido = None
        if elegido:
            return {"titulo": titulo, "artista": artista, "duracion": elegido.get("duration"),
                    "instrumental": bool(elegido.get("instrumental")),
                    "fuente": f"lrclib {elegido.get('id')}: {elegido.get('artistName')} - {elegido.get('trackName')}",
                    "lineas": [[t, x, [list(w) for w in ws]] for t, x, ws in
                               parsear_lrc(elegido.get("syncedLyrics") or "")],
                    "plana": elegido.get("plainLyrics") or ""}
    return None


def bajar_netease(titulo, artista, sesion=None):
    """Segunda fuente (2026-12-18, usuario: "saca las letras de otro lado"): NetEase Cloud Music, que tiene LRC de
    mucho J-pop y underground que lrclib no tiene. Prefiere la versión con más líneas del mismo artista."""
    import requests
    s = sesion or requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"})
    base = titulo.split(" (")[0]
    try:
        r = s.post("https://music.163.com/api/cloudsearch/pc", data={"s": f"{base} {artista}", "type": 1,
                                                                    "limit": 10}, timeout=20).json()
    except (requests.RequestException, ValueError):
        return None
    mejor = None
    for c in (r.get("result") or {}).get("songs") or []:
        artistas = clave(" ".join(x.get("name", "") for x in c.get("ar", [])))
        # el nombre base igual ("Tbilisi" no es "Tbilisian Tragedy"; "ex;curse velvet" sí es "... (2026 Ver)")
        if clave((c.get("name") or "").split("(")[0]) != clave(base) or clave(artista)[:4] not in artistas:
            continue
        try:
            ly = s.get("https://music.163.com/api/song/lyric", params={"id": c["id"], "lv": 1, "kv": 1, "tv": -1},
                       timeout=20).json()
        except (requests.RequestException, ValueError):
            continue
        lineas = [x for x in parsear_lrc((ly.get("lrc") or {}).get("lyric") or "")
                  if not re.match(r"^(作词|作曲|编曲|制作|混音|母带|词|曲)\s*[:：]", x[1])]
        if len(lineas) >= 5 and (mejor is None or len(lineas) > len(mejor[1])):
            mejor = (c, lineas)
    if not mejor:
        return None
    c, lineas = mejor
    return {"titulo": titulo, "artista": artista, "duracion": (c.get("dt") or 0) / 1000 or None,
            "instrumental": False, "fuente": f"netease {c['id']}: {c.get('name')}",
            "lineas": [[t, x, [list(w) for w in ws]] for t, x, ws in lineas], "plana": ""}


def ruta(titulo, artista):
    return LETRAS / f"{nombre(titulo, artista)}.json"


def leer(titulo, artista):
    try:
        return json.loads(ruta(titulo, artista).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def asegurar(titulo, artista, duracion=None):
    """La letra guardada; si no está, la baja y la guarda. None si lrclib no la tiene."""
    if (d := leer(titulo, artista)) is not None and (d.get("lineas") or d.get("instrumental")):
        return d
    d = bajar(titulo, artista, duracion)
    if d is None or not (d["lineas"] or d["instrumental"]):
        d = bajar_netease(titulo, artista) or d
    if d is not None:
        LETRAS.mkdir(parents=True, exist_ok=True)
        ruta(titulo, artista).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d
