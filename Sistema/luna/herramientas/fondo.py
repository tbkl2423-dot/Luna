"""Fondo de pantalla de VIDEO (2026-12-15, usuario: "pon el wallpaper que está en videos
minecraft_misty_forest_1920x1080_60fps").

Norbanner no reproduce videos. Lo hace Lively Wallpaper (github.com/lively-community/lively) y Norbanner, con
desktop.wallpaper = false, deja ver el fondo real y toma los colores de la pantalla (desktop.sampleScreen).
Lively pausa el video solo cuando hay un juego o una ventana a pantalla completa.
"""
import glob
import json
import os
import re
import subprocess
import time
from pathlib import Path

from .sistema import carpeta_temporal
from . import norbanner
from .. import rutas

VIDEO = {".mp4", ".m4v", ".webm", ".mkv", ".mov", ".avi", ".wmv", ".gif"}
MAX_BYTES = 4 * 1024 ** 3


CLI_CARPETA = rutas.PROGRAMAS / "Lively-cli"  # la línea de comandos descargada aparte (para el Lively de la Store)


def _cli():
    """Livelycu.exe: la línea de comandos de Lively. El instalador de GitHub la trae; el de la Microsoft Store NO
    (2026-12-15 el usuario lo instaló de la Store): entonces se usa la descargada en CLI_CARPETA."""
    for base in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Lively Wallpaper", CLI_CARPETA):
        hallados = glob.glob(str(base / "**" / "Livelycu.exe"), recursive=True)
        if hallados:
            return Path(hallados[0])
    return None


def _bajar_cli():
    """Baja lively_command_utility.zip del GitHub oficial de Lively a CLI_CARPETA."""
    import tempfile
    import zipfile
    from .sistema import descargar, ultima_release
    url, _ = ultima_release("lively-community/lively", r"lively_command_utility\.zip")
    archivo = descargar(url, carpeta_temporal() / "lively_command_utility.zip")
    CLI_CARPETA.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archivo) as z:
        z.extractall(CLI_CARPETA)
    return _cli()


def lively_store():
    """Ruta de Lively.exe si está instalado desde la Microsoft Store, o None."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-AppxPackage -Name '*LivelyWallpaper*' | Select-Object -First 1).InstallLocation"],
                       capture_output=True, text=True, timeout=60)
    base = r.stdout.strip()
    exe = Path(base) / "Build" / "Lively.exe" if base else None
    return exe if exe and exe.exists() else None


def lively_instalado(cfg):
    from . import programas
    return programas.instalado(cfg, "lively") or lively_store() is not None


def video_de_lively():
    """El video que Lively está reproduciendo ahora (su reproductor mpv), o None."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-CimInstance Win32_Process -Filter \"Name='mpv.exe'\" | Where-Object { $_.CommandLine "
                        "-like '*Lively*' } | Select-Object -First 1).CommandLine"],
                       capture_output=True, text=True, timeout=60)
    m = re.search(r'"([^"]+\.(?:mp4|webm|mkv|mov|avi|wmv|gif))"\s*$', r.stdout.strip(), re.I)
    return m.group(1) if m else None


def tapado(d=None):
    """True si Lively pone un video de fondo pero Norbanner dibuja su propio fondo encima (no se ve el video)."""
    try:
        d = d if d is not None else norbanner.leer()
    except (OSError, ValueError):
        return False
    desk = d.get("desktop", {})
    return bool(desk.get("enabled", True) and desk.get("wallpaper", True) and video_de_lively())


def destapar(cfg):
    norbanner.general(cfg, ajustes={"desktop.wallpaper": False})
    return "Norbanner ya no tapa el fondo: se ve el video de Lively. " + colores_del_fondo(cfg)


# ---- colores del FONDO, no de la pantalla (2026-12-16, usuario: "el color en los widgets del escritorio debe
# cambiar por el fondo de pantalla, no por lo que esté viendo"). Con desktop.sampleScreen, Norbanner esconde sus
# widgets ~170 ms cada 10 s para fotografiar la pantalla (parpadeo) y la foto trae las ventanas abiertas. En su lugar:
# un cuadro del video de Lively queda como fondo de Windows (Lively lo tapa) y Norbanner saca de ahí sus colores.
def _cuadro_ruta():
    from . import diseno
    return diseno.CARPETA / "fondo_cuadro.jpg"


def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def ruta_real(ruta, local=None, paquetes=None):
    """El Lively de la Store ve %LOCALAPPDATA% virtualizado: su "AppData\\Local\\Lively Wallpaper\\..." vive de
    verdad en Packages\\<Lively>\\LocalCache\\Local\\... (2026-12-16)."""
    ruta = Path(ruta)
    if ruta.is_file():
        return ruta
    local = Path(local or os.environ.get("LOCALAPPDATA", ""))
    try:
        resto = ruta.relative_to(local)
    except ValueError:
        return ruta
    for paquete in Path(paquetes or local / "Packages").glob("*LivelyWallpaper*"):
        candidata = paquete / "LocalCache" / "Local" / resto
        if candidata.is_file():
            return candidata
    return ruta


def cuadro_de(video, destino=None, segundo=3, correr=subprocess.run):
    """Un cuadro del video (a su tamaño) como JPG. Devuelve la ruta."""
    video = ruta_real(video)
    destino = Path(destino or _cuadro_ruta())
    destino.parent.mkdir(parents=True, exist_ok=True)
    r = correr([_ffmpeg(), "-v", "error", "-ss", str(segundo), "-i", str(video), "-frames:v", "1", "-q:v", "2",
                "-y", str(destino)], capture_output=True, text=True, timeout=120,
               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not destino.is_file():
        raise RuntimeError(f"No pude sacar un cuadro del video: {(r.stderr or '').strip()[:200]}")
    return destino


def fondo_windows():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as k:
        return winreg.QueryValueEx(k, "WallPaper")[0]


def poner_fondo_windows(ruta):
    import ctypes
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, str(ruta), 3):  # SPI_SETDESKWALLPAPER, guardar+avisar
        raise RuntimeError("Windows no aceptó el fondo.")


def _estado_cuadro():
    try:
        return json.loads(_ruta_video().read_text(encoding="utf-8")).get("cuadro_de")
    except (OSError, ValueError):
        return None


def colores_de_pantalla(d=None, video=None):
    """Texto si los colores de Norbanner salen de la pantalla (o de un fondo viejo) en vez del video de fondo."""
    try:
        d = d if d is not None else norbanner.leer()
    except (OSError, ValueError):
        return None
    desk = d.get("desktop", {})
    if not desk.get("enabled", True) or desk.get("wallpaper", True):
        return None  # Norbanner dibuja su propio fondo: sus colores ya salen de él
    video = video if video is not None else video_de_lively()
    if not video:
        return None
    if desk.get("sampleScreen", False):
        return ("Los colores de los widgets salen de lo que hay en pantalla (y parpadean cada 10 s al tomar la foto), "
                "no de tu fondo de video.")
    if _estado_cuadro() != video or not _cuadro_ruta().is_file() or \
            os.path.normcase(fondo_windows()) != os.path.normcase(str(_cuadro_ruta())):
        return "Los colores de los widgets no salen del video de fondo que tienes ahora."
    return None


def colores_del_fondo(cfg, video=None):
    video = video or video_de_lively()
    if not video:
        return "No hay video de Lively: Norbanner toma los colores de tu fondo normal."
    ruta = cuadro_de(video)
    poner_fondo_windows(ruta)
    try:  # los LED del escritorio Música toman estos colores (una vez, sin escanear la pantalla)
        from .. import luces
        luces.guardar_paleta_fondo(ruta)
    except Exception:  # noqa: BLE001
        pass
    estado = {"archivo": video_guardado(), "cuadro_de": video}
    _ruta_video().write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    norbanner.general(cfg, ajustes={"desktop.sampleScreen": False})
    return (f"Los colores de los widgets ahora salen de tu fondo ({Path(video).name}), no de lo que hay en pantalla; "
            "cambian solo cuando cambias de fondo.")


def carpetas_usuario():
    """Videos, Imágenes, Descargas y Escritorio del usuario (donde suele estar un fondo)."""
    import winreg
    nombres = {"My Video": "Videos", "My Pictures": "Pictures", "{374DE290-123F-4565-9164-39C4925E467B}": "Downloads",
               "Desktop": "Desktop"}
    salida = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for clave in nombres:
                try:
                    salida.append(Path(os.path.expandvars(winreg.QueryValueEx(k, clave)[0])))
                except OSError:
                    pass
    except OSError:
        pass
    return [p for p in dict.fromkeys(salida) if p.is_dir()]


def buscar(nombre, carpetas=None):
    """Videos cuyo nombre contiene el texto pedido (sin importar mayúsculas ni extensión)."""
    t = Path(nombre.strip().strip('"')).stem.lower() if nombre else ""
    if len(t) < 3:
        return []
    hallados = []
    for c in carpetas if carpetas is not None else carpetas_usuario():
        for f in c.rglob("*"):
            if f.suffix.lower() in VIDEO and t in f.stem.lower():
                hallados.append(f)
    return sorted(dict.fromkeys(hallados))


IMAGEN = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _ruta_mini(archivo, destino=None):
    import hashlib
    f = Path(archivo)
    destino = Path(destino or Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "construir_fondos")
    return destino / (hashlib.sha1(f"{f}|{f.stat().st_mtime}".encode()).hexdigest()[:20] + ".jpg")


def miniatura(archivo, destino=None):
    """Una imagen chica de esa foto o video ("" si no se puede leer)."""
    f, m = Path(archivo), _ruta_mini(archivo, destino)
    m.parent.mkdir(parents=True, exist_ok=True)
    if not m.is_file():
        for salto in (["-ss", "3"], []) if f.suffix.lower() in VIDEO else ([],):  # un video de menos de 3 s no tiene ese cuadro
            subprocess.run([_ffmpeg(), "-v", "error", *salto, "-i", str(f), "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "5", "-y", str(m)],
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if m.is_file():
                break
    return str(m) if m.is_file() else ""


def _ruta_mios():
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "mis_fondos.json"  # también lo lee el menú de Moon


def mis_fondos():
    """Los fondos que subió el usuario, el más nuevo primero. Mientras no suba ninguno, solo el que ya tiene puesto en Moon."""
    try:
        return [x for x in json.loads(_ruta_mios().read_text(encoding="utf-8")) if isinstance(x, str)]
    except FileNotFoundError:
        try:
            puesto = norbanner.leer().get("desktop", {}).get("liveWallpaper", "")
        except (OSError, ValueError):
            puesto = ""
        return [puesto] if puesto else []


def _guardar_mios(lista):
    _ruta_mios().parent.mkdir(parents=True, exist_ok=True)
    _ruta_mios().write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")


def _sin(archivo):
    return [x for x in mis_fondos() if os.path.normcase(x) != os.path.normcase(str(archivo))]


def subir(archivo):
    """Agrega un archivo elegido por el usuario a sus fondos (el archivo se queda donde está)."""
    error = validar({"archivo": str(archivo)})
    if error:
        raise RuntimeError(error)
    _guardar_mios([str(archivo), *_sin(archivo)])


def quitar_mio(archivo):
    """Lo quita de la lista, con su miniatura; el archivo no se borra."""
    _guardar_mios(_sin(archivo))
    if Path(archivo).is_file():
        _ruta_mini(archivo).unlink(missing_ok=True)


def galeria(destino=None):
    """Para Construir: SOLO los fondos que subió el usuario (2026-12-22: "los fondos de pantalla los debo de subir yo, moon no
    debe escanear todo"). Nunca recorre carpetas."""
    return [{"nombre": f.stem, "ruta": str(f), "tipo": "video" if f.suffix.lower() in VIDEO else "imagen",
              "mini": miniatura(f, destino)} for f in map(Path, mis_fondos()) if f.is_file()]


def _soltar_lively():
    """Quita el video de Lively y lo cierra: con el fondo en Moon, tenerlo abierto solo gasta memoria."""
    if video_de_lively():
        cli = lively_store() or _cli()
        if cli:
            subprocess.run([str(cli), "closewp", "--monitor", "-1"], capture_output=True, text=True, timeout=60)
    if _lively_corriendo():  # taskkill sin /F no le hace nada (vive en la bandeja): su propia orden de apagado
        cli = lively_store() or _cli()
        if cli:
            subprocess.run([str(cli), "app", "--shutdown", "true"], capture_output=True, text=True, timeout=60)


def cambiar(cfg, archivo):
    """(texto, archivo que había, video que debe reproducir Moon o ""). Una imagen queda como fondo de Windows. Un video lo reproduce
    Moon (2026-12-21, usuario: "que lo haga Moon para consumir menos"); un cuadro suyo queda como fondo de Windows para los colores."""
    f = Path(archivo)
    if not f.is_file() or f.suffix.lower() not in VIDEO | IMAGEN:
        raise RuntimeError(f"No puedo usar {f.name} como fondo.")
    video = f.suffix.lower() in VIDEO
    de_moon = norbanner.leer().get("desktop", {}).get("liveWallpaper", "")
    antes = de_moon or (video_guardado() if video_de_lively() else "") or fondo_windows()
    imagen = cuadro_de(f) if video else f
    poner_fondo_windows(imagen)
    try:  # los LED del escritorio Música toman estos colores
        from .. import luces
        luces.guardar_paleta_fondo(imagen)
    except Exception:  # noqa: BLE001
        pass
    guardar_video(None)  # antes de cerrar Lively: si no, el centinela lo volvería a poner
    _soltar_lively()
    return (f"Fondo animado con Moon: {f.name}." if video else f"Fondo puesto: {f.name}."), antes, str(f) if video else ""


def poner_en_moon(cfg, archivo):
    """La herramienta fondo_video: lo mismo desde el chat."""
    previo = norbanner.leer()
    antes_lively = video_guardado()
    texto, antes, video = cambiar(cfg, archivo)
    d = norbanner.leer()
    d.setdefault("desktop", {}).update(liveWallpaper=video, sampleScreen=False)
    norbanner.guardar(d)
    return texto, {"config": previo, "moon": True, "antes": antes, "lively": antes_lively}


def quitar_de_moon(cfg, prev):
    if not (prev or {}).get("moon"):
        return quitar(cfg, prev)
    norbanner.guardar(prev["config"])
    if prev.get("lively"):
        return poner(cfg, prev["lively"])[0]
    if prev.get("antes") and Path(prev["antes"]).suffix.lower() in IMAGEN and Path(prev["antes"]).is_file():
        poner_fondo_windows(prev["antes"])
    return "Regresé el fondo de antes."


def validar(args):
    if set(args) != {"archivo"} or not isinstance(args["archivo"], str):
        return 'fondo_video lleva solo {"archivo": "ruta completa del video o imagen"}.'
    f = Path(args["archivo"])
    if f.suffix.lower() not in VIDEO | IMAGEN:
        return f"el fondo debe ser uno de {sorted(VIDEO | IMAGEN)}."
    if not f.is_file():
        return f"no existe el archivo {f}."
    if f.stat().st_size > MAX_BYTES:
        return "el video pesa más de 4 GB."
    return None


def _lively_corriendo():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Lively.exe", "/NH"], capture_output=True)
    return r.returncode == 0 and b"lively.exe" in r.stdout.lower()


def poner(cfg, archivo):
    from . import programas
    if not lively_instalado(cfg):
        raise RuntimeError("Lively no está instalado (instalar_programa lively).")
    cli = _comando()
    if cli is None:
        raise RuntimeError("No pude conseguir la línea de comandos de Lively (Livelycu.exe).")
    if not _lively_corriendo():
        lively = programas.exe(cfg, "lively") or lively_store()
        if lively:
            subprocess.Popen([str(lively)], cwd=lively.parent)
            time.sleep(8)
    previo = norbanner.leer() if norbanner.RUTA.is_file() else None
    r = subprocess.run([str(cli), "setwp", "--file", str(archivo)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"Lively no pudo poner el video: {(r.stderr or r.stdout).strip()[:300]}")
    guardar_video(archivo)
    if previo is not None and previo.get("desktop", {}).get("wallpaper", True):
        # Norbanner dibuja su propio fondo encima: se apaga para que se vea el video (queda fijo).
        norbanner.general(cfg, ajustes={"desktop.wallpaper": False})
    colores = colores_del_fondo(cfg, str(archivo))
    return (f"Fondo de video puesto con Lively: {Path(archivo).name}. Norbanner ahora deja ver el fondo real. "
            f"{colores}"), {"config": previo}


# ---- el video se pierde (2026-12-15): al reiniciar el Explorador, Lively cerró su reproductor y quedó el fondo gris.
def _ruta_video():
    from . import diseno
    return diseno.CARPETA / "fondo_video.json"


def video_guardado():
    try:
        return json.loads(_ruta_video().read_text(encoding="utf-8")).get("archivo")
    except (OSError, ValueError):
        return None


def guardar_video(archivo):
    _ruta_video().parent.mkdir(parents=True, exist_ok=True)
    _ruta_video().write_text(json.dumps({"archivo": str(archivo) if archivo else None}, ensure_ascii=False),
                             encoding="utf-8")


def perdido():
    """Texto si Luna puso un video de fondo y ya no se está reproduciendo, o None."""
    archivo = video_guardado()
    if not archivo or not Path(archivo).is_file() or video_de_lively():
        return None
    return f"El fondo de video ({Path(archivo).name}) ya no se reproduce: se ve el fondo liso."


def volver_a_poner(cfg):
    archivo = video_guardado()
    texto, _ = poner(cfg, archivo)
    for _ in range(10):
        if video_de_lively():
            return f"Volví a poner el fondo de video ({Path(archivo).name})."
        time.sleep(1)
    raise RuntimeError("Le pedí a Lively el video otra vez, pero no empezó a reproducirse.")


def _comando():
    """Qué recibe las órdenes setwp/closewp. 2026-12-15: el Livelycu.exe de GitHub (v2.2.1) truena con el Lively de
    la Microsoft Store ("SetWallpaperOptions appears to be immutable"); el propio Lively.exe de la Store acepta las
    mismas órdenes y se las pasa al Lively abierto."""
    return lively_store() or _cli() or _bajar_cli()


def quitar(cfg, prev):
    guardar_video(None)  # ya no se debe volver a poner solo
    cli = lively_store() or _cli()
    if cli:
        subprocess.run([str(cli), "closewp", "--monitor", "-1"], capture_output=True, text=True, timeout=60)
    if prev and prev.get("config") is not None:
        norbanner.deshacer(cfg, {"config": prev["config"]})
    return "Quité el fondo de video y Norbanner volvió a dibujar su fondo."


# Frases claras: "pon el wallpaper que está en videos minecraft_misty_forest_1920x1080_60fps".
PIDE = re.compile(r"\b(wallpaper|fondo( de pantalla)?|fondo animado|video de fondo)\b", re.I)
NOMBRE = re.compile(r"(?:videos?|im[aá]genes|descargas|escritorio)\s+(?:llamad[oa]\s+)?[\"']?([\w .()\-]{3,120}?)[\"']?\s*$"
                    r"|[\"']([^\"']{3,160})[\"']|([A-Za-z]:\\[^\n\"']+\.\w{2,4})", re.I)


def pedido(peticion):
    """El nombre (o ruta) del video que pide la frase, o None."""
    if not PIDE.search(peticion):
        return None
    m = NOMBRE.search(peticion.strip())
    if not m:
        return None
    return next(g for g in m.groups() if g).strip()
