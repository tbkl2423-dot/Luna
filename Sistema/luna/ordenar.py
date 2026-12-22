"""Ordenar la carpeta del usuario y encontrar archivos duplicados (2026-12-16, primer arranque).

Usuario: "reorganizar los archivos" en TODA la carpeta del usuario; lo que borra (duplicados) se aprueba al final.
- plan_ordenar(): solo los archivos SUELTOS (no subcarpetas) de Escritorio, Descargas, Documentos, Imágenes, Videos
  y Música van a la biblioteca de su tipo. Instaladores y comprimidos solo se ordenan dentro de Descargas (en el
  Escritorio o Documentos un .exe puede ser un programa portátil). Accesos directos, ocultos, de sistema y lo
  modificado hace menos de 10 min no se tocan.
- mover(plan): mueve y anota cada movimiento en ordenado.json; deshacer() los regresa.
- duplicados(): mismo contenido (tamaño → primeros 64 KB → archivo completo). Propone cuál quitar; no borra nada.
"""
import ctypes
import hashlib
import json
import os
import shutil
import time
import uuid
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from .herramientas.sistema import CARPETA

CARPETAS = {  # Known Folders de Windows: respeta si el usuario las movió (OneDrive, otro disco)
    "escritorio": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "descargas": "374DE290-123F-4565-9164-39C4925E467B",
    "documentos": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "imagenes": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
    "musica": "4BD8D571-6D19-48D3-BE97-422220080E43",
}
TIPOS = {
    "imagenes": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".svg", ".avif"},
    "videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"},
    "musica": {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"},
    "documentos": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".ods", ".odp",
                   ".rtf", ".csv", ".epub"},
    "instaladores": {".exe", ".msi", ".msix", ".msixbundle", ".appx", ".appxbundle"},
    "comprimidos": {".zip", ".rar", ".7z", ".tar", ".gz", ".iso"},
}
SOLO_EN_DESCARGAS = {"instaladores": "Instaladores", "comprimidos": "Comprimidos"}
NO_TOCAR = {"desktop.ini", "thumbs.db"}
SALTAR_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "appdata", "$recycle.bin", "steamapps",
               "my games", "wsl"}
REGISTRO = CARPETA / "ordenado.json"


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


def _carpeta_conocida(guid):
    u = uuid.UUID(guid)
    g = _GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    ruta = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(ruta)) != 0:
        return None
    try:
        return Path(ruta.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ruta)


def carpetas():
    """{clave: Path} de las carpetas del usuario que existen."""
    r = {}
    for k, g in CARPETAS.items():
        p = _carpeta_conocida(g)
        if p and p.is_dir():
            r[k] = p
    return r


def tipo_de(nombre):
    ext = Path(nombre).suffix.lower()
    return next((t for t, exts in TIPOS.items() if ext in exts), None)


def _se_puede_mover(f, ahora):
    if f.name.lower() in NO_TOCAR or f.name.startswith(("~$", ".")) or f.suffix.lower() in (".lnk", ".url", ".tmp",
                                                                                              ".crdownload", ".part"):
        return False
    try:
        st = f.stat()
    except OSError:
        return False
    if st.st_file_attributes & 0x6:  # oculto (2) o de sistema (4)
        return False
    return ahora - st.st_mtime > 600


def plan_ordenar(cs=None, ahora=None):
    """[{de, a, tipo}] de lo que se movería. Solo lee."""
    cs = cs if cs is not None else carpetas()
    ahora = ahora or time.time()
    plan = []
    for origen, carpeta in cs.items():
        try:
            archivos = [f for f in carpeta.iterdir() if f.is_file()]
        except OSError:
            continue
        for f in archivos:
            t = tipo_de(f.name)
            if not t or not _se_puede_mover(f, ahora):
                continue
            if t in SOLO_EN_DESCARGAS:
                if origen != "descargas":
                    continue
                destino = carpeta / SOLO_EN_DESCARGAS[t]
            else:
                if t not in cs or cs[t] == carpeta:
                    continue
                destino = cs[t]
            plan.append({"de": str(f), "a": str(destino / f.name), "tipo": t})
    return plan


def _libre(destino):
    """Si ya existe un archivo con ese nombre: 'nombre (2).ext', 'nombre (3).ext'..."""
    d = Path(destino)
    n = 2
    while d.exists():
        d = d.with_name(f"{Path(destino).stem} ({n}){Path(destino).suffix}")
        n += 1
    return d


def _registro():
    try:
        return json.loads(REGISTRO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def mover(plan, progreso=None):
    """Mueve lo del plan; devuelve (movidos, fallidos). Cada movimiento queda en ordenado.json."""
    reg = _registro()
    movidos, fallidos = [], []
    for i, m in enumerate(plan):
        if not Path(m["de"]).exists():  # lo borraron o lo movieron mientras tanto: no es un error
            continue
        try:
            destino = _libre(m["a"])
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(m["de"], destino)
            hecho = {"de": m["de"], "a": str(destino), "fecha": f"{datetime.now():%Y-%m-%d %H:%M}"}
            reg.append(hecho)
            movidos.append(hecho)
        except OSError as e:  # en uso, sin permiso: se queda donde estaba
            fallidos.append({**m, "error": str(e)})
        if progreso:
            progreso((i + 1) / max(1, len(plan)))
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    return movidos, fallidos


def deshacer():
    """Regresa todo lo que Luna movió (lo más reciente primero)."""
    reg = _registro()
    quedan, regresados = [], 0
    for m in reversed(reg):
        try:
            if Path(m["a"]).exists() and not Path(m["de"]).exists():
                shutil.move(m["a"], m["de"])
                regresados += 1
            continue
        except OSError:
            quedan.append(m)
    REGISTRO.write_text(json.dumps(list(reversed(quedan)), ensure_ascii=False, indent=1), encoding="utf-8")
    return f"Regresé {regresados} archivo(s) a donde estaban." + (f" {len(quedan)} no se pudieron." if quedan else "")


def _recorrer(raices):
    vistos = set()
    for raiz in raices:
        for d, subdirs, archivos in os.walk(raiz):
            subdirs[:] = [s for s in subdirs if s.lower() not in SALTAR_DIRS and not s.startswith(".")]
            for a in archivos:
                p = os.path.join(d, a)
                clave = os.path.normcase(p)
                if clave not in vistos:
                    vistos.add(clave)
                    yield p


def _hash(ruta, limite=None):
    h = hashlib.blake2b(digest_size=20)
    with open(ruta, "rb") as f:
        if limite:
            h.update(f.read(limite))
        else:
            for bloque in iter(lambda: f.read(1 << 20), b""):
                h.update(bloque)
    return h.hexdigest()


def _cual_queda(grupo, cs):
    """El que se queda: el que está en la biblioteca de su tipo, luego el más viejo, luego la ruta más corta."""
    def clave(p):
        t = tipo_de(p)
        en_su_lugar = bool(t and t in cs and Path(p).parent == cs[t])
        try:
            antiguedad = os.stat(p).st_mtime
        except OSError:
            antiguedad = float("inf")
        return (not en_su_lugar, antiguedad, len(p))
    return sorted(grupo, key=clave)


def duplicados(cs=None, minimo=256 * 1024, progreso=None, limite_s=1200):
    """[{queda, quitar: [rutas], bytes}] ordenado por lo que se libera. Solo lee."""
    cs = cs if cs is not None else carpetas()
    por_tamano = {}
    for p in _recorrer(list(dict.fromkeys(cs.values()))):
        try:
            if p.lower().endswith((".lnk", ".url")):
                continue
            t = os.path.getsize(p)
        except OSError:
            continue
        if t >= minimo:
            por_tamano.setdefault(t, []).append(p)
    candidatos = {t: ps for t, ps in por_tamano.items() if len(ps) > 1}
    total = sum(t * len(ps) for t, ps in candidatos.items()) or 1
    hecho, inicio, grupos = 0, time.monotonic(), []
    for tamano, rutas in sorted(candidatos.items(), reverse=True):
        if time.monotonic() - inicio > limite_s:
            break
        por_inicio = {}
        for p in rutas:
            try:
                por_inicio.setdefault(_hash(p, 64 * 1024), []).append(p)
            except OSError:
                pass
        for mismos in por_inicio.values():
            if len(mismos) < 2:
                continue
            completos = {}
            for p in mismos:
                try:
                    completos.setdefault(_hash(p), []).append(p)
                except OSError:
                    pass
            for iguales in completos.values():
                if len(iguales) > 1:
                    orden = _cual_queda(iguales, cs)
                    grupos.append({"queda": orden[0], "quitar": orden[1:], "bytes": tamano * (len(orden) - 1)})
        hecho += tamano * len(rutas)
        if progreso:
            progreso(min(1.0, hecho / total))
    return sorted(grupos, key=lambda g: -g["bytes"])


def tamano(b):
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB":
            return f"{b:.0f} {u}" if u in ("B", "KB") else f"{b:.1f} {u}"
        b /= 1024
