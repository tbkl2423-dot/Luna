"""Datos de los widgets de Luna en el escritorio de Norbanner (2026-12-16, usuario: "agrega al escritorio gráficas
de los hábitos y para agregar hábitos, gráficas del sistema GPU, CPU, RAM, los discos, ventiladores, etc.").

Norbanner (parche luna_widgets.rs) solo DIBUJA: lee estos JSON de %LOCALAPPDATA%\\Norbanner y, al hacer clic o
escribir, corre `pythonw -m luna.widgets_accion ...`. Todo lo que se mide o se decide está aquí.

- luna_sistema.json: cada 2 s (hilo de la vigía): historial de 60 muestras de CPU, GPU, RAM y VRAM, temperaturas,
  cada disco (uso, lectura/escritura) y cada ventilador (RPM, de LibreHardwareMonitor).
- luna_habitos.json: hábitos con los últimos 7 días (para la gráfica) y lo hecho hoy.
"""
import json
import os
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import date, timedelta
from pathlib import Path

import psutil

CARPETA = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
MUESTRAS = 60
DIAS = ("L", "M", "X", "J", "V", "S", "D")
_SIN_VENTANA = 0x08000000


def escribir(nombre, datos):
    """Escribe de golpe (un archivo a medias nunca se lee)."""
    CARPETA.mkdir(parents=True, exist_ok=True)
    destino = CARPETA / nombre
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, destino)
    return destino


def accion():
    """Con qué corre Norbanner `pythonw -m luna.widgets_accion ...` al hacer clic o escribir (sin consola)."""
    raiz = Path(__file__).resolve().parent.parent
    pyw = raiz / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.is_file():
        pyw = Path(sys.executable).with_name("pythonw.exe")
    return {"python": str(pyw), "raiz": str(raiz)}


# ---------------------------------------------------------------- hábitos
def habitos(cfg, hoy=None):
    from . import asistente
    hoy = hoy or date.today()
    dias = [hoy - timedelta(days=6 - k) for k in range(7)]
    with asistente.conectar(cfg) as db:
        filas = db.execute("SELECT id, nombre FROM habitos ORDER BY nombre LIMIT ?", (asistente.MAX_LISTA,)).fetchall()
        lista = []
        for hid, nombre in filas:
            hechos = {f for (f,) in db.execute("SELECT fecha FROM registros WHERE habito = ? AND fecha >= ?",
                                                (hid, dias[0].isoformat()))}
            todas = [f for (f,) in db.execute("SELECT fecha FROM registros WHERE habito = ?", (hid,))]
            racha, _ = asistente.racha(todas, hoy)
            lista.append({"nombre": nombre, "hoy": hoy.isoformat() in hechos, "racha": racha,
                          "dias": [int(d.isoformat() in hechos) for d in dias]})
    semana = [sum(h["dias"][k] for h in lista) for k in range(7)]
    return {"habitos": lista, "semana": semana, "dias": [DIAS[d.weekday()] for d in dias],
            "total": len(lista), "accion": accion(), **_mes(cfg, hoy)}


MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")


def _mes(cfg, hoy):
    """La gráfica del widget va por mes (2026-12-16, usuario: "en los hábitos una gráfica por mes, no por semana"):
    cuántos hábitos hiciste cada día del mes en curso; los días que faltan van en -1 (se dibujan vacíos)."""
    from calendar import monthrange
    from . import asistente
    primero = hoy.replace(day=1)
    largo = monthrange(hoy.year, hoy.month)[1]
    with asistente.conectar(cfg) as db:
        filas = db.execute("SELECT fecha, COUNT(DISTINCT habito) FROM registros WHERE fecha >= ? AND fecha <= ? "
                           "GROUP BY fecha", (primero.isoformat(), hoy.isoformat())).fetchall()
    por_dia = {f: n for f, n in filas}
    mes = [por_dia.get(primero.replace(day=k).isoformat(), 0) if k <= hoy.day else -1 for k in range(1, largo + 1)]
    return {"mes": mes, "mes_nombre": f"{MESES[hoy.month - 1]} {hoy.year}", "hoy_dia": hoy.day,
            "fecha": hoy.isoformat()}


_apps = {"ultima": 0.0, "hilo": None}


def _habitos_al_dia(cfg, log=print):
    """La gráfica del mes avanza aunque no marques nada: al cambiar el día (o si el archivo aún no trae el mes) se
    reescribe."""
    try:
        actual = json.loads((CARPETA / "luna_habitos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        actual = {}
    if actual.get("fecha") == date.today().isoformat() or not _hay_widget("luna_habitos"):
        return
    try:
        escribir("luna_habitos.json", habitos(cfg))
    except Exception as e:  # noqa: BLE001
        log(f"hábitos: {type(e).__name__}: {e}")


def tick(cfg, juego=None, log=print, cada_h=1.0):
    """Desde la vigía: el menú de apps se rearma cada hora (las apps nuevas las clasifica la IA). No jugando."""
    _habitos_al_dia(cfg, log)
    if juego or time.monotonic() - _apps["ultima"] < cada_h * 3600 or not _hay_widget("luna_apps"):
        return
    if _apps["hilo"] and _apps["hilo"].is_alive():
        return
    _apps["ultima"] = time.monotonic()

    def trabajo():
        try:
            from . import apps_menu
            apps_menu.escribir(cfg)
        except Exception as e:  # noqa: BLE001
            log(f"menú de apps: {type(e).__name__}: {e}")

    _apps["hilo"] = threading.Thread(target=trabajo, name="widgets-apps", daemon=True)
    _apps["hilo"].start()


# ---------------------------------------------------------------- sistema
def _nvidia():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                           creationflags=_SIN_VENTANA)
        uso, usada, total, temp = (float(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return {"gpu": uso, "vram": 100 * usada / total if total else 0, "gpu_temp": temp,
                "vram_txt": f"{usada / 1024:.1f}/{total / 1024:.0f} GB"}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


def lhm_ultima(carpeta, vigencia_s=60):
    """{id: (nombre, valor)} de la última fila del CSV de LibreHardwareMonitor (lo escribe cada pocos segundos)."""
    try:
        logs = sorted(Path(carpeta).glob("**/LibreHardwareMonitorLog-*.csv"), key=lambda f: f.stat().st_mtime)
    except OSError:
        return {}
    if not logs or time.time() - logs[-1].stat().st_mtime > vigencia_s:
        return {}
    with open(logs[-1], "rb") as f:
        ids = f.readline().decode("utf-8", "replace").strip().split(",")
        nombres = f.readline().decode("utf-8", "replace").strip().split(",")
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 16384))
        ultima = f.read().decode("utf-8", "replace").strip().splitlines()[-1].split(",")
    limpio = lambda x: x.strip().strip('"')  # noqa: E731
    r = {}
    for i, sid in enumerate(ids):
        try:
            r[limpio(sid)] = (limpio(nombres[i]), float(limpio(ultima[i])))
        except (ValueError, IndexError):
            continue
    return r


NOMBRES_FAN = (("pump", "Bomba"), ("cpu", "CPU"), ("system", "Gabinete"), ("chassis", "Gabinete"),
               ("aio", "Bomba"), ("gpu", "GPU"))


def nombre_fan(nombre):
    """'CPU Fan' -> 'CPU', 'Pump Fan' -> 'Bomba', 'System Fan #2' -> 'Gabinete 2', 'Fan #3' -> 'Ventilador 3'."""
    import re
    n = nombre.lower()
    num = re.search(r"#\s*(\d+)", nombre)
    base = next((es for en, es in NOMBRES_FAN if en in n), "Ventilador")
    return f"{base} {num.group(1)}" if num else base


def ventiladores(lhm):
    """[{nombre, rpm}] de los ventiladores que giran o existen (ids con /fan/)."""
    vistos = []
    for sid, (nombre, valor) in lhm.items():
        if "/fan/" in sid.lower() and valor >= 0:
            vistos.append({"nombre": nombre_fan(nombre), "rpm": int(valor)})
    con_giro = [v for v in vistos if v["rpm"] > 0]
    return (con_giro or vistos)[:6]


def temp_cpu(lhm):
    for sid, (nombre, valor) in lhm.items():
        if nombre in ("Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)") and 0 < valor < 120:
            return valor
    return None


def _gb(b):
    return f"{b / 2 ** 30:.0f} GB" if b < 2 ** 40 else f"{b / 2 ** 40:.1f} TB"


_TIPOS = {"t": -1e9, "letras": {}}

_TIPOS_PS = ("$l=@{}; Get-Partition | Where-Object DriveLetter | ForEach-Object { $l[[string]$_.DiskNumber] += "
             "@([string]$_.DriveLetter + ':') }; @(Get-PhysicalDisk | ForEach-Object { [pscustomobject]@{ "
             "letras = @($l[[string]$_.DeviceId]); tipo = [string]$_.MediaType; bus = [string]$_.BusType } }) "
             "| ConvertTo-Json -Compress -Depth 3")


def tipo_disco(tipo, bus):
    """2026-12-18 ("agrega los distintos tipos de discos"): NVMe / SSD / HDD / USB con lo que dice Windows."""
    bus, tipo = (bus or "").upper(), (tipo or "").upper()
    if bus == "NVME":
        return "NVMe"
    if bus in ("USB", "SD", "MMC"):
        return "USB"
    return {"SSD": "SSD", "HDD": "HDD"}.get(tipo, "")


def tipos_por_letra(correr=None, vigencia_s=3600):
    """{"C:": "NVMe", ...}; se consulta una vez por hora (PowerShell tarda ~1 s)."""
    if time.monotonic() - _TIPOS["t"] < vigencia_s:
        return _TIPOS["letras"]
    _TIPOS["t"] = time.monotonic()
    try:
        salida = (correr or (lambda: subprocess.run(
            ["powershell", "-NoProfile", "-Command", _TIPOS_PS], capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout))()
        datos = json.loads(salida or "[]")
        datos = [datos] if isinstance(datos, dict) else datos
        _TIPOS["letras"] = {letra.upper(): tipo_disco(d.get("tipo"), d.get("bus"))
                            for d in datos for letra in (d.get("letras") or []) if letra}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return _TIPOS["letras"]


class Muestreo:
    """Guarda el historial y mide la velocidad de los discos entre muestras."""

    def __init__(self, cfg=None):
        self.cfg = cfg
        self.hist = {k: deque([0.0] * MUESTRAS, maxlen=MUESTRAS) for k in ("cpu", "gpu", "ram", "vram")}
        self.io = None
        self.t = None
        psutil.cpu_percent(None)

    def _lhm_carpeta(self):
        try:
            return os.path.expandvars(self.cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"])
        except (KeyError, TypeError):
            return None

    def discos(self, ahora):
        io = psutil.disk_io_counters(perdisk=False)
        lee = escribe = 0.0
        if self.io and self.t and io:
            dt = max(0.5, ahora - self.t)
            lee = (io.read_bytes - self.io.read_bytes) / dt / 2 ** 20
            escribe = (io.write_bytes - self.io.write_bytes) / dt / 2 ** 20
        self.io, self.t = io, ahora
        lista = []
        tipos = tipos_por_letra() if os.name == "nt" else {}
        for p in psutil.disk_partitions(all=False):
            if "cdrom" in p.opts or not p.fstype:
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except OSError:
                continue
            letra = p.mountpoint.rstrip("\\")
            tipo = tipos.get(letra.upper(), "")
            lista.append({"nombre": f"{letra} {tipo}".strip(), "tipo": tipo, "uso": round(u.percent / 100, 3),
                          "texto": f"{_gb(u.used)} de {_gb(u.total)}"})
        return lista, max(0.0, lee), max(0.0, escribe)

    def muestra(self):
        ahora = time.monotonic()
        nv = _nvidia()
        cpu = psutil.cpu_percent(None)
        mem = psutil.virtual_memory()
        lhm = lhm_ultima(self._lhm_carpeta()) if self._lhm_carpeta() else {}
        self.hist["cpu"].append(cpu)
        self.hist["ram"].append(mem.percent)
        self.hist["gpu"].append(nv.get("gpu", 0.0))
        self.hist["vram"].append(nv.get("vram", 0.0))
        discos, lee, escribe = self.discos(ahora)
        return {
            "series": {k: [round(v, 1) for v in d] for k, d in self.hist.items()},
            "hay_gpu": bool(nv),
            "cpu_temp": temp_cpu(lhm), "gpu_temp": nv.get("gpu_temp"),
            "ram_txt": f"{mem.used / 2 ** 30:.1f}/{mem.total / 2 ** 30:.0f} GB",
            "vram_txt": nv.get("vram_txt", ""),
            "discos": discos, "lee_mb": round(lee, 1), "escribe_mb": round(escribe, 1),
            "ventiladores": ventiladores(lhm),
        }


def _hay_widget(tipo):
    """¿Algún escritorio de Norbanner tiene un widget de este tipo? (si no, no se mide nada)."""
    try:
        from .herramientas import norbanner
        d = norbanner.leer().get("desktop", {})
        todos = list(d.get("widgets", [])) + [w for t in d.get("themes", []) for w in t.get("widgets", [])]
        return any(w.get("kind") == tipo for w in todos)
    except Exception:  # noqa: BLE001
        return False


PANEL_ABIERTO = CARPETA / "luna_panel_abierto"  # lo toca la página Equipo de Moon mientras está abierta


def panel_abierto(vigencia_s=15, ahora=None):
    try:
        return (ahora or time.time()) - PANEL_ABIERTO.stat().st_mtime < vigencia_s
    except OSError:
        return False


def hilo(cfg, cada_s=2.0, parar=None):
    """Lo arranca la vigía: escribe luna_sistema.json cada 2 s mientras haya un widget de sistema de Luna o la
    página Equipo de Moon esté abierta (2026-12-20)."""
    parar = parar or threading.Event()

    def correr():
        m = Muestreo(cfg)
        revisado, widget = 0.0, False
        while not parar.is_set():
            if time.monotonic() - revisado > 30:
                revisado, widget = time.monotonic(), _hay_widget("luna_sistema")
            activo = widget or panel_abierto()
            if activo:
                try:
                    escribir("luna_sistema.json", m.muestra())
                except Exception:  # noqa: BLE001 - un sensor que falla no tumba a la vigía
                    pass
            parar.wait(cada_s if activo else 3)  # sin nada que mostrar solo mira la hora de un archivo

    t = threading.Thread(target=correr, name="widgets-sistema", daemon=True)
    t.start()
    return parar
