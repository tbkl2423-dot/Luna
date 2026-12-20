"""Caché de fuentes HTML con validación condicional y huella del contenido."""
from datetime import datetime, timezone
import hashlib
import subprocess

from . import extras, registro_luna


def extraer(url, cfg):
    with registro_luna.abrir(cfg) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS cache_web_luna (
            url TEXT PRIMARY KEY, destino TEXT, etag TEXT, modificado TEXT,
            texto TEXT, sha256 TEXT, fecha TEXT)""")
        fila = con.execute("SELECT * FROM cache_web_luna WHERE url=?", (url,)).fetchone()
    if fila and hashlib.sha256(fila["texto"].encode()).hexdigest() != fila["sha256"]:
        fila = None
    try:
        datos = extras._procesar("web_condicional", {
            "url": url, "destino_anterior": fila["destino"] if fila else None,
            "etag": fila["etag"] if fila else None,
            "modificado": fila["modificado"] if fila else None,
        })
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return None
    if not datos:
        return None
    if datos["estado"] == 304:
        return (fila["destino"], fila["texto"], "cache_304") if fila else None
    texto = datos["texto"]
    if not texto.strip():
        return None
    huella = hashlib.sha256(texto.encode()).hexdigest()
    with registro_luna.abrir(cfg) as con:
        con.execute("INSERT OR REPLACE INTO cache_web_luna VALUES (?,?,?,?,?,?,?)", (
            url, datos["destino"], datos.get("etag"), datos.get("modificado"), texto, huella,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ))
    return datos["destino"], texto, "html"
