"""Instalar los programas que Luna necesita, con winget o SIN winget (2026-12-20).

Prueba en otra PC (Windows 11 IoT Enterprise LTSC): ese Windows no trae winget y por eso no se instalaron Python,
Ollama, Node.js, Qwen Code, PawnIO ni Intel DSA ("[WinError 2]", sin decir que faltaba winget). Usuario: "Luna debe
ser capaz de descargar todo y configurar todo desde la descarga".

Regla: primero winget (si existe); si no existe o falla, el instalador OFICIAL de la página del fabricante, y solo se
ejecuta si la firma digital es válida y es de quien debe ser. Lo que no tiene firma (OpenRGB, un .zip) solo se baja
de su página oficial por HTTPS.
"""
import contextlib
import html
import ssl
import time
import urllib.error
import urllib.parse
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import rutas

SIN_VENTANA = 0x08000000


class SinWinget(RuntimeError):
    pass


def hay_winget():
    return shutil.which("winget") is not None


def winget_tiene(id_):
    r = subprocess.run(["winget", "list", "--id", id_, "-e", "--accept-source-agreements"], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=SIN_VENTANA)
    return r.returncode == 0 and id_.lower() in r.stdout.lower()


def winget(id_):
    if not hay_winget():
        raise SinWinget("winget no existe en esta PC (Windows LTSC/IoT no lo trae)")
    if winget_tiene(id_):
        return "ya estaba"
    r = subprocess.run(["winget", "install", "--id", id_, "-e", "--silent", "--accept-package-agreements",
                        "--accept-source-agreements", "--disable-interactivity"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800, creationflags=SIN_VENTANA)
    if r.returncode != 0:
        raise RuntimeError(f"winget {id_} terminó con {r.returncode}")
    return "instalada"


def winget_o(id_, directo):
    """winget si hay; si no hay o falla, la descarga directa del fabricante."""
    motivo = "sin winget"
    if hay_winget():
        try:
            return winget(id_)
        except Exception as ex:  # noqa: BLE001 - se intenta la descarga directa
            motivo = f"winget falló: {ex}"
    return f"{directo()} (descarga directa del fabricante; {motivo})"


# ---------------------------------------------------------------- descargas
def _gb(n):
    return f"{n / 2 ** 30:.1f} GB" if n >= 2 ** 30 else f"{n / 2 ** 20:.0f} MB"


def carpeta_temporal():
    from .herramientas.sistema import carpeta_temporal as nueva
    return nueva()


def bajar(url, destino=None, avance=None, texto="Descargando"):
    """Descarga por partes. avance(fracción, texto) muestra cuánto va y a qué velocidad."""
    import time
    destino = Path(destino or carpeta_temporal() / url.rsplit("/", 1)[-1].split("?")[0])
    destino.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Luna"})
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise
        return _bajar_windows(url, destino)  # el servidor de Intel no manda su certificado intermedio (2026-12-21)
    with r, open(destino, "wb") as f:
        total, hecho, inicio, ultimo = int(r.headers.get("Content-Length") or 0), 0, time.monotonic(), 0.0
        while bloque := r.read(1 << 20):
            f.write(bloque)
            hecho += len(bloque)
            ahora = time.monotonic()
            if avance and total and ahora - ultimo > 0.5:
                ultimo = ahora
                vel = hecho / max(0.1, ahora - inicio) / 2 ** 20
                avance(hecho / total, f"{texto}: {_gb(hecho)} de {_gb(total)} · {vel:.1f} MB/s")
    return destino


def _bajar_windows(url, destino):
    """Con los certificados de Windows, que sí busca los intermedios que faltan. La verificación sigue puesta."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "$ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; "
                        "[Net.ServicePointManager]::SecurityProtocol='Tls12'; "
                        "Invoke-WebRequest -Uri $env:LUNA_URL -OutFile $env:LUNA_DESTINO -UseBasicParsing -UserAgent 'Luna'"],
                       env={**os.environ, "LUNA_URL": url, "LUNA_DESTINO": str(destino)}, capture_output=True, text=True,
                       errors="replace", timeout=1800, creationflags=SIN_VENTANA)
    if r.returncode or not Path(destino).is_file():
        raise RuntimeError(f"No pude descargar {url}: {(r.stderr or '').strip()[:300]}")
    return destino


def firma(archivo, quien):
    """Lanza error si la firma no es válida o no es de `quien`."""
    from .agentes import diagnostico
    valido, sujeto = diagnostico._firmado_por(archivo)
    if not valido or (quien and quien.lower() not in sujeto.lower()):
        raise RuntimeError(f"{Path(archivo).name} no trae una firma válida de {quien} ({sujeto or 'sin firma'}); "
                           "no lo ejecuté.")


def _correr(args, codigos=(0,), timeout=1800):
    r = subprocess.run([str(a) for a in args], capture_output=True, timeout=timeout, creationflags=SIN_VENTANA)
    if r.returncode not in codigos:
        raise RuntimeError(f"{Path(str(args[0])).name} terminó con el código {r.returncode}")


def _ultima_release(repo, patron):
    from .herramientas.sistema import ultima_release
    return ultima_release(repo, patron)[0]


# ---------------------------------------------------------------- cada programa
def ollama_exe(cfg=None):
    """Dónde está ollama.exe. La misma lista para el primer arranque, la vigía y el centinela (antes el centinela no
    buscaba en %LOCALAPPDATA%\\Programs\\Ollama, que es donde lo instala Ollama, y decía "no encontré ollama.exe")."""
    candidatos = [(cfg or {}).get("ollama_exe"),
                  rutas.PROGRAMAS / "Ollama" / "ollama.exe",
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Ollama" / "ollama.exe",
                  shutil.which("ollama")]
    return next((Path(c) for c in candidatos if c and Path(c).is_file()), None)


@contextlib.contextmanager
def sin_ventana_ollama(despues_s=20):
    """2026-12-22 (N5): al terminar, el instalador abre la app de Ollama encima de la instalación. Luna usa `ollama serve`,
    así que se cierra solo esa app, mientras se instala y un poco después; la que ya estuviera abierta no se toca."""
    import threading

    import psutil

    def abiertas():
        r = []
        for p in psutil.process_iter(["name", "pid"]):
            if (p.info["name"] or "").lower() == "ollama app.exe":
                r.append(p)
        return r
    antes, fin = {p.pid for p in abiertas()}, threading.Event()
    limite = {"t": None}

    def cuidar():
        while not fin.is_set() or time.monotonic() < limite["t"]:
            for p in abiertas():
                if p.pid not in antes:
                    try:
                        p.terminate()
                    except psutil.Error:
                        pass
            time.sleep(0.5)
    hilo = threading.Thread(target=cuidar, name="sin_ventana_ollama", daemon=True)
    hilo.start()
    try:
        yield hilo
    finally:
        limite["t"] = time.monotonic() + despues_s
        fin.set()


def ollama(avance=None):
    """El instalador oficial (firma "Ollama"). Con /VERYSILENT queda instalado pero NO arranca: Luna arranca
    `ollama serve` (la app de la bandeja falla en algunas PCs con "Acceso denegado")."""
    def directo():
        f = bajar("https://ollama.com/download/OllamaSetup.exe", avance=avance, texto="Descargando Ollama")
        firma(f, "Ollama")
        registro = rutas.DATOS / "Windows" / "instalar_ollama.log"
        registro.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                _correr([f, "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES", f"/LOG={registro}"])
                return "instalado"
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                falla = f"{e}; {final_registro(registro)}"
        return f"{_ollama_portatil(avance)} (el instalador falló: {falla})"
    with sin_ventana_ollama():
        return winget_o("Ollama.Ollama", directo)


def final_registro(registro, lineas=3):
    try:
        texto = Path(registro).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "no dejó registro"
    return " | ".join([x.strip() for x in texto.splitlines() if x.strip()][-lineas:])[-400:]


def _ollama_portatil(avance=None):
    """2026-12-21, PC de prueba: OllamaSetup terminó con el código 1 y Luna se quedó sin IA. El .zip oficial no necesita
    instalador: va a la carpeta Ollama de Programas, donde Luna ya lo busca."""
    destino = rutas.PROGRAMAS / "Ollama"
    z = bajar(_ultima_release("ollama/ollama", r"ollama-windows-amd64\.zip"), avance=avance, texto="Descargando Ollama portátil")
    nuevo = destino.with_name("Ollama.nuevo")
    shutil.rmtree(nuevo, ignore_errors=True)
    with zipfile.ZipFile(z) as f:
        f.extractall(nuevo)
    firma(nuevo / "ollama.exe", "Ollama")
    shutil.copytree(nuevo, destino, dirs_exist_ok=True)
    shutil.rmtree(nuevo, ignore_errors=True)
    Path(z).unlink(missing_ok=True)
    return f"Ollama portátil puesto en {destino}"


def node(avance=None):
    def directo():
        with urllib.request.urlopen(urllib.request.Request("https://nodejs.org/dist/index.json",
                                                           headers={"User-Agent": "Luna"}), timeout=30) as r:
            v = next(x["version"] for x in json.load(r) if x.get("lts"))
        f = bajar(f"https://nodejs.org/dist/{v}/node-{v}-x64.msi", avance=avance, texto=f"Descargando Node.js {v}")
        firma(f, "OpenJS")
        _correr(["msiexec", "/i", f, "/qn", "/norestart"], codigos=(0, 3010))
        return f"Node.js {v} instalado"
    texto = winget_o("OpenJS.NodeJS.LTS", directo)
    carpeta = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs"
    if carpeta.is_dir() and str(carpeta).lower() not in os.environ.get("PATH", "").lower():
        os.environ["PATH"] += os.pathsep + str(carpeta)  # este proceso no ve el PATH nuevo: npm se usa enseguida
    return texto


def pawnio(avance=None):
    def directo():
        f = rutas.PROGRAMAS / "Instaladores" / "PawnIO_setup.exe"
        if not f.is_file():
            f = bajar(_ultima_release("namazso/PawnIO.Setup", r"PawnIO_setup\.exe"), f, avance,
                      "Descargando PawnIO")
        firma(f, "namazso")
        _correr([f, "-install", "-silent"])
        return "instalado"
    return winget_o("namazso.PawnIO", directo)


def presentmon(avance=None):
    """El contador de FPS de Intel (2026-12-22: la semana de uso mide los juegos). Lee eventos de Windows; no toca el juego."""
    from . import fps
    if fps.presentmon():
        texto = "ya estaba"
    else:
        def directo():
            url = _ultima_release("GameTechDev/PresentMon", r"PresentMon-[\d.]+-x64\.exe")
            f = bajar(url, rutas.PROGRAMAS / "PresentMon" / url.rsplit("/", 1)[-1], avance, "Descargando PresentMon")
            try:
                firma(f, "Intel")
            except RuntimeError:
                f.unlink(missing_ok=True)
                raise
            return "instalado"
        texto = winget_o("Intel.PresentMon.Console", directo)
        if not fps.presentmon():
            texto = directo()
    return f"{texto}; permiso para medir FPS: {fps.permitir()}"


def intel_dsa(avance=None):
    def directo():
        f = bajar("https://dsadata.intel.com/installer",
                  carpeta_temporal() / "Intel-Driver-and-Support-Assistant-Installer.exe",
                  avance, "Descargando Intel Driver & Support Assistant")
        firma(f, "Intel")
        _correr([f, "/quiet", "/norestart"], codigos=(0, 3010))
        return "instalado"
    return winget_o("Intel.IntelDriverAndSupportAssistant", directo)


def _enlace_openrgb(pagina):
    """El .zip de Windows de 64 bits. La página ahora enlaza a GitLab (download?job=Windows 64), sin .zip y con un espacio."""
    enlaces = [html.unescape(u) for u in re.findall(r'href="([^"]+)"', pagina)]
    zips = [u for u in enlaces if u.lower().endswith(".zip") and re.search(r"windows.?64", u, re.I)]
    trabajos = [u for u in enlaces if re.search(r"/download\?job=Windows(?: |\+|%20)64$", u, re.I)]
    if not zips + trabajos:
        raise RuntimeError("No encontré la descarga de OpenRGB para Windows en openrgb.org.")
    url = next((u for u in zips if "pawnio" in u.lower()), (zips + trabajos)[0])
    return urllib.parse.urljoin("https://openrgb.org/", url).replace(" ", "%20")


def openrgb(avance=None):
    """OpenRGB no viene por winget en todas las PCs: el .zip portátil de openrgb.org a Programas\\OpenRGB."""
    destino = rutas.PROGRAMAS / "OpenRGB"
    if any(destino.rglob("OpenRGB.exe")) if destino.is_dir() else False:
        return "ya estaba"
    with urllib.request.urlopen(urllib.request.Request("https://openrgb.org/releases.html",
                                                       headers={"User-Agent": "Luna"}), timeout=30) as r:
        pagina = r.read().decode("utf-8", errors="replace")
    url = _enlace_openrgb(pagina)
    if not url.startswith("https://"):
        raise RuntimeError(f"La descarga de OpenRGB no es HTTPS: {url}")
    z = bajar(url, carpeta_temporal() / "OpenRGB.zip", avance, "Descargando OpenRGB")
    destino.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z) as f:
        f.extractall(destino)
    return f"instalado en {destino}"


def obs_exe():
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        f = Path(base) / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        if base and f.is_file():
            return f
    return None


def obs(avance=None):
    """OBS Studio (2026-12-21): SOLO si el usuario es creador de contenido ("de nada sirve que lo descargue y no lo
    use"). winget o el instalador oficial de GitHub (obsproject/obs-studio), firmado por OBS."""
    if obs_exe():
        return "ya estaba"

    def directo():
        url = _ultima_release("obsproject/obs-studio", r"OBS-Studio-[\d.]+-Windows(-x64)?-Installer\.exe")
        f = bajar(url, avance=avance, texto="Descargando OBS Studio")
        firma(f, "OBS")
        _correr([f, "/S"])
        return "instalado"
    return winget_o("OBSProject.OBSStudio", directo)


def actualizador_laptop(id_):
    """Dell/Lenovo/HP solo vienen por winget; sin winget se dice cómo bajarlo (no hay enlace estable)."""
    try:
        return winget(id_)
    except SinWinget:
        return ("sin winget no lo puedo bajar solo: descárgalo de la página de soporte de tu marca "
                "(es la app oficial de drivers de tu laptop)")
