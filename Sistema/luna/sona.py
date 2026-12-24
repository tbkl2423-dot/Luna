"""Sona conectado con Música (2026-12-23).

Usuario: "lo de Sona podemos conectarlo a Luna para tener mejor las letras y los videos musicales" y "usamos la
tecnología de Sona, que tiene mejor conexión con videos, audio y letra". Sona (github.com/icbelle/sona) es un
reproductor de YouTube Music. Lo que suena, la portada, el tiempo y los botones ya llegan a Moon por Windows, como con
cualquier reproductor. Aquí se le pasa a Moon lo que Sona ya tiene guardado en esta PC:
  * el video musical que acompaña a cada canción descargada (<audio>.video.mp4) → luna_videos_sona.json;
  * la letra sincronizada → luna_letras_sona.json. Es de LRCLIB, donde Moon ya busca (medido con 20 favoritas: los dos
    hallan 18, y Moon además tiene tiempos por palabra), así que lyrics.rs solo la usa de respaldo.

Solo LEE la base de datos de Sona (se abre en modo de solo lectura): ni su cuenta, ni sus sesiones, ni descarga nada.
Sin Sona instalado no hace nada."""
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import genero
from .letra_motion import _escribir_json, clave

CARPETA = Path(os.environ.get("LOCALAPPDATA", "")) / "ytmusic_client"
BASE = CARPETA / "ytmusic.db"
VIDEOS = genero.NORBANNER / "luna_videos_sona.json"
LETRAS = genero.NORBANNER / "luna_letras_sona.json"
MAX_LETRAS = 1500
CADA = 15  # segundos entre revisiones mientras se está en el escritorio Música
_estado = {"revisado": -1e9, "sello": None}


def instalado():
    return BASE.is_file()


def _claves(titulo, artistas):
    """Con todos los artistas y con el primero: cada app manda el artista a su manera."""
    t = clave(titulo)
    return {f"{t}\t{clave(a)}" for a in ("".join(artistas), artistas[0] if artistas else "") if t and clave(a)}


def _artistas(texto):
    try:
        datos = json.loads(texto or "[]")
    except ValueError:
        return []
    nombres = [a.get("name") if isinstance(a, dict) else a for a in (datos if isinstance(datos, list) else [])]
    return [n for n in nombres if isinstance(n, str) and n.strip()]


def video_de(audio):
    """El video que Sona guardó junto al audio, o None."""
    if not audio:
        return None
    audio = Path(audio)
    return next((str(v) for ext in ("mp4", "webm", "ts")
                 if (v := audio.with_name(f"{audio.stem}.video.{ext}")).is_file()), None)


def leer(base=None):
    """(videos, letras) de la base de Sona."""
    videos, letras = {}, {}
    with closing(sqlite3.connect((base or BASE).as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        for titulo, artistas, foto_titulo, foto_artista, ruta in db.execute(
                "SELECT t.title, t.artists_json, d.title_snapshot, d.artist_snapshot, d.file_path FROM downloads d "
                "LEFT JOIN tracks t ON t.video_id = d.video_id "
                "WHERE d.deleted = 0 AND d.state IN ('completed', 'ready')"):
            if video := video_de(ruta):
                nombres = _artistas(artistas) or [foto_artista or ""]
                videos.update(dict.fromkeys(_claves(titulo or foto_titulo, nombres), video))
        for titulo, artistas, ms, lrc in db.execute(
                "SELECT t.title, t.artists_json, t.duration_ms, l.lrc FROM lyrics_cache l "
                "JOIN tracks t ON t.video_id = l.video_id WHERE l.synced = 1 AND l.instrumental = 0 AND l.lrc <> '' "
                "AND t.duration_ms > 0 ORDER BY l.fetched_at_ms DESC LIMIT ?", (MAX_LETRAS,)):
            letra = {"segundos": round(ms / 1000, 1), "lrc": lrc}
            for k in _claves(titulo, _artistas(artistas)):
                letras.setdefault(k, letra)
    return videos, letras


def _sello():
    """Cambia cuando Sona guarda algo (también en su -wal, que es donde escribe mientras está abierto)."""
    sello = []
    for ruta in (BASE, BASE.with_name(BASE.name + "-wal")):
        try:
            s = ruta.stat()
            sello.append((s.st_mtime_ns, s.st_size))
        except OSError:
            sello.append(None)
    return tuple(sello)


def publicar():
    videos, letras = leer()
    for ruta, datos in ((VIDEOS, videos), (LETRAS, letras)):
        try:
            if json.loads(ruta.read_text(encoding="utf-8")) == datos:
                continue
        except (OSError, ValueError):
            pass
        _escribir_json(ruta, datos)
    return len(set(videos.values())), len(letras)


def tick(log=print, ahora=time.monotonic):
    if ahora() - _estado["revisado"] < CADA or not instalado():
        return
    _estado["revisado"] = ahora()
    sello = _sello()
    if sello == _estado["sello"]:
        return
    try:
        videos, letras = publicar()
    except (sqlite3.Error, OSError) as e:  # Sona escribiendo, o una versión con otra base: se conserva lo publicado
        log(f"Sona: no pude leer su biblioteca ({e})")
        return
    _estado["sello"] = sello
    log(f"Sona: {videos} videos y {letras} letras listos para Música")
