"""Piezas comunes de las herramientas de Windows: PowerShell normal y como administrador (UAC),
descargas de GitHub y el historial de lo aplicado (config/windows/, en el HDD F:), que permite deshacer y reaplicar.
"""
import json
import re
import subprocess
import tempfile
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

def config():
    from .. import nucleo  # con las rutas {luna} ya cambiadas por la carpeta real
    return nucleo.cargar_config()


def _carpeta_config():
    """La "receta" (config/windows) va en el HDD de datos (especificación §3): sobrevive a reinstalar Windows."""
    return Path(config()["windows"]["carpeta_config"])


CARPETA = _carpeta_config()

# Punto de restauración antes de cambiar Windows (obligatorio por la especificación). Va dentro de
# cada script elevado para no pedir dos UAC. Windows crea como máximo uno cada 24 h: si ya hay uno
# reciente, lo dice y sigue.
# 2026-12-20: si ya hay uno de las últimas 24 h se usa ese (antes salía el error largo de Windows "ya se creó uno
# en los últimos 1440 minutos" y luego "Punto de restauración creado", que era falso).
PUNTO_PS = r"""
try {
  $reciente = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Where-Object {
    $_.ConvertToDateTime($_.CreationTime) -gt (Get-Date).AddHours(-24) })
  if ($reciente.Count) {
    "Punto de restauración: ya hay uno de las últimas 24 h ($($reciente[-1].Description)); sirve para regresar."
  } else {
    if (-not (Get-ComputerRestorePoint -ErrorAction SilentlyContinue)) { Enable-ComputerRestore -Drive "$env:SystemDrive\" }
    Checkpoint-Computer -Description 'Luna antes de cambios' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop
    'Punto de restauración creado.'
  }
} catch { "Punto de restauración: $($_.Exception.Message)" }
"""


def ps(script):
    """Corre PowerShell sin elevar. Devuelve (salida, json_o_None): el script puede dejar JSON en $SalidaJson."""
    return _correr(script, admin=False)


def como_admin(script):
    """Igual que ps() pero con permiso de administrador: Windows muestra el aviso UAC.

    Si cancelas el UAC no se ejecuta nada y lanza PermissionError.
    """
    return _correr(script, admin=True)


def _correr(script, admin):
    # NO tempfile.mkdtemp: en Python 3.12 crea la carpeta con permisos solo para el token normal, y lo que escribe el
    # proceso elevado queda ilegible (Permission denied; pasó el 2026-12-07 y se perdieron los valores anteriores).
    # mkdir normal hereda los permisos de %TEMP%, que incluyen a tu usuario.
    carpeta = Path(tempfile.gettempdir()) / f"misistema_{uuid.uuid4().hex}"
    carpeta.mkdir()
    log, salida = carpeta / "log.txt", carpeta / "salida.json"
    archivo = carpeta / "script.ps1"
    # Todo lo que imprime el script va al log: un proceso elevado no puede devolvernos su salida.
    archivo.write_text(f"$ErrorActionPreference = 'Continue'\n$SalidaJson = '{salida}'\n& {{\n{script}\n}} *>&1 | "
                       f"ForEach-Object {{ \"$_\" }} | Out-File -FilePath '{log}' -Encoding utf8 -Width 400\n",
                       encoding="utf-8-sig")  # con BOM: PowerShell 5.1 lee bien los acentos
    args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(archivo)]
    sin_ventana = 0x08000000  # CREATE_NO_WINDOW
    if admin:
        # conhost --headless: en Windows 11 la terminal por defecto es Windows Terminal, que IGNORA -WindowStyle
        # Hidden; se abría una ventana encima del juego y Fortnite bajaba a 30 FPS (2026-12-09, PresentMon).
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Start-Process conhost.exe -Verb RunAs -Wait -WindowStyle Hidden "
                        f"-ArgumentList '--headless powershell -NoProfile -ExecutionPolicy Bypass -File \"{archivo}\"'"],
                       capture_output=True, timeout=3600, creationflags=sin_ventana)
        if not log.exists():
            raise PermissionError("No se ejecutó: se canceló el permiso de administrador (UAC).")
    else:
        subprocess.run(["powershell", *args], capture_output=True, timeout=3600, creationflags=sin_ventana)
    texto = log.read_text(encoding="utf-8-sig", errors="replace").strip() if log.exists() else ""
    datos = json.loads(salida.read_text(encoding="utf-8-sig")) if salida.exists() else None
    return texto, datos


def datos_ps(obj):
    """Mete datos de Python en un script de PowerShell como $datos (JSON en un here-string)."""
    return f"$datos = @'\n{json.dumps(obj, ensure_ascii=False)}\n'@ | ConvertFrom-Json\n"


def carpeta_temporal(prefijo="luna-"):
    """Carpeta nueva con los permisos normales de %TEMP%. 2026-12-21, PC de prueba: tempfile.mkdtemp (Python 3.12) la deja
    solo para el administrador, y un instalador que se reabre como el usuario no puede leer su propio archivo."""
    import tempfile
    import uuid
    d = Path(tempfile.gettempdir()) / f"{prefijo}{uuid.uuid4().hex[:12]}"
    d.mkdir()
    return d


def descargar(url, destino):
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "MiSistema"})
    with urllib.request.urlopen(req, timeout=120) as r, open(destino, "wb") as f:
        f.write(r.read())
    return destino


def ultima_release(repo, patron, prerelease=False):
    """URL del archivo de la última versión en GitHub cuyo nombre cumple el patrón."""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases?per_page=10",
                                 headers={"User-Agent": "MiSistema"})
    with urllib.request.urlopen(req, timeout=30) as r:
        for rel in json.loads(r.read()):
            if rel["prerelease"] and not prerelease:
                continue
            for a in rel["assets"]:
                if re.fullmatch(patron, a["name"]):
                    return a["browser_download_url"], rel["tag_name"]
    raise RuntimeError(f"No encontré {patron} en las versiones de {repo}.")


def pantalla():
    """Resolución real en píxeles (Rainmeter usa píxeles físicos)."""
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
    return ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)


def escritorio():
    """(x, y, ancho, alto) del escritorio virtual: todas las pantallas juntas, en píxeles físicos."""
    import ctypes
    u = ctypes.windll.user32
    u.SetProcessDPIAware()
    return tuple(u.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # SM_X/YVIRTUALSCREEN, SM_CX/CYVIRTUALSCREEN


# ---------- Bitácora: TODO lo que se hace, con el valor anterior (solo se agrega, nunca se reescribe) ----------

def bitacora(herramienta, estado, args=None, antes=None, resultado="", origen="disenador"):
    """estado: aplicado | cancelado | falló | deshecho. antes = el valor previo (para saber qué cambió)."""
    CARPETA.mkdir(parents=True, exist_ok=True)
    with open(CARPETA / "bitacora.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"fecha": datetime.now().isoformat(timespec="seconds"), "origen": origen,
                            "herramienta": herramienta, "estado": estado, "args": args or {}, "antes": antes,
                            "resultado": str(resultado)[:2000]}, ensure_ascii=False, default=str) + "\n")


def leer_bitacora(n=20):
    f = CARPETA / "bitacora.jsonl"
    lineas = f.read_text(encoding="utf-8").splitlines()[-n:] if f.exists() else []
    return [json.loads(x) for x in lineas]


# ---------- Historial de lo aplicado (para deshacer y para reaplicar en otra instalación) ----------

def historial():
    f = CARPETA / "historial.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def guardar_historial(h):
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / "historial.json").write_text(json.dumps(h, ensure_ascii=False, indent=2), encoding="utf-8")


def anotar(herramienta, args, deshacer, resumen):
    h = historial()
    h.append({"fecha": f"{datetime.now():%Y-%m-%d %H:%M}", "herramienta": herramienta, "args": args,
              "deshacer": deshacer, "resumen": resumen[:200], "deshecho": False})
    guardar_historial(h)
