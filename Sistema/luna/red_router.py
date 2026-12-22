"""Medición continua de red y recomendaciones para el router local."""
import ipaddress
import json
import re
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from filelock import FileLock, Timeout

from . import sensores

INTERVALO = 60
RETENCION = 7 * 86400
PEDIDO = re.compile(
    r"\b(?:mide|medir|checa|revisa|diagnostica|prueba|configura|configurar|optimiza|estado)\b"
    r".*\b(?:latencia|bufferbloat|router|sensor de internet)\b", re.I)
BAJO_CARGA = re.compile(r"\b(?:bajo carga|con carga|bufferbloat)\b", re.I)


def puerta_en_rutas(texto, ip_local=""):
    rutas = []
    for linea in texto.splitlines():
        campos = linea.split()
        if len(campos) != 5 or campos[:2] != ["0.0.0.0", "0.0.0.0"]:
            continue
        try:
            puerta = str(ipaddress.IPv4Address(campos[2]))
            metrica = int(campos[4])
        except ValueError:
            continue
        if puerta != "0.0.0.0":
            rutas.append((campos[3] != ip_local, metrica, puerta))
    return min(rutas)[2] if rutas else ""


def puerta_enlace():
    ip_local = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))
            ip_local = s.getsockname()[0]
        r = subprocess.run(["route.exe", "print", "-4"], capture_output=True, text=True, errors="replace", timeout=5)
        return puerta_en_rutas(r.stdout, ip_local)
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ping_router(puerta, veces=4):
    if not puerta:
        return {}
    try:
        r = subprocess.run(["ping.exe", "-4", "-n", str(veces), "-w", "450", puerta],
                           capture_output=True, text=True, errors="replace", timeout=veces + 4)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    valores = [
        float(n.replace(",", ".")) for n in
        re.findall(r"(?i)\b(?:time|tiempo)\s*=\s*([\d.,]+)\s*m", r.stdout)
    ]
    valores += [0.5] * len(re.findall(r"(?i)\b(?:time|tiempo)\s*<\s*1\s*m", r.stdout))
    if not valores:
        return {"ms": None, "perdida_pct": 100}
    return {"ms": round(statistics.median(valores), 1), "perdida_pct": round(100 * (veces - len(valores)) / veces)}


def medir():
    puerta = puerta_enlace()
    with ThreadPoolExecutor(max_workers=2) as pool:
        lan = pool.submit(ping_router, puerta)
        tipo, internet = sensores.estado_red()
        wan = sensores.latencia(veces=5) if internet else {}
        return {"t": time.time(), "puerta": puerta, "tipo": tipo, "lan": lan.result(), "wan": wan}


def _base(cfg):
    return sensores.carpeta(cfg) / "latencia_red.sqlite"


def _con(cfg):
    con = sqlite3.connect(_base(cfg), timeout=7)
    con.execute("CREATE TABLE IF NOT EXISTS muestras (t REAL PRIMARY KEY, datos TEXT NOT NULL)")
    return con


def guardar(cfg, muestra):
    with _con(cfg) as con:
        con.execute("INSERT OR REPLACE INTO muestras VALUES (?, ?)", (muestra["t"], json.dumps(muestra)))
        con.execute("DELETE FROM muestras WHERE t < ?", (muestra["t"] - RETENCION,))


def recientes(cfg, segundos=3600):
    with _con(cfg) as con:
        filas = con.execute("SELECT datos FROM muestras WHERE t >= ? ORDER BY t DESC",
                            (time.time() - segundos,)).fetchall()
    return [json.loads(fila[0]) for fila in filas]


def ultima(cfg):
    if not cfg.get("sensores", {}).get("carpeta"):
        return {}
    try:
        muestras = recientes(cfg, INTERVALO + 30)
        return muestras[0] if muestras else {}
    except sqlite3.Error:
        return {}


def resumen_reciente(cfg, segundos=300):
    """Internet (TCP) de los últimos minutos: mediana, pico y cuántas muestras. 2026-12-20: el test de stream tomó
    una sola muestra con un pico de 290 ms (justo al abrir OBS) cuando el resto rondaba 50 ms."""
    if not cfg.get("sensores", {}).get("carpeta"):
        return {}
    try:
        muestras = [m["wan"] for m in recientes(cfg, segundos) if m.get("wan", {}).get("ms") is not None]
    except sqlite3.Error:
        return {}
    if not muestras:
        return {}
    valores = [m["ms"] for m in muestras]
    variaciones = [m["jitter_ms"] for m in muestras if m.get("jitter_ms") is not None]
    return {"ms": round(statistics.median(valores), 1),
            "jitter_ms": round(statistics.median(variaciones), 1) if variaciones else None,
            "perdida_pct": max(m.get("perdida_pct") or 0 for m in muestras),
            "pico_ms": max(valores), "muestras": len(valores), "minutos": round(segundos / 60)}


def en_partida_o_directo(cfg):
    from . import obs, vigia

    if cfg.get("vigia") and vigia.detectar_juego(cfg):
        return True
    try:
        return bool(obs.auditar_directo(medir_red=False).get("en_directo"))
    except (OSError, ValueError, KeyError):
        return bool(cfg.get("vigia") and vigia.detectar_stream(cfg))


def vigilar(cfg, esperar=time.sleep):
    ruta = _base(cfg)
    try:
        with FileLock(str(ruta.with_suffix(".lock")), timeout=0):
            while True:
                inicio = time.monotonic()
                guardar(cfg, medir())
                esperar(max(1, INTERVALO - (time.monotonic() - inicio)))
    except Timeout:
        return


def _linea(destino, datos):
    if datos.get("ms") is None:
        return f"{destino}: sin respuesta medible."
    variacion = f", variación {datos['jitter_ms']} ms" if datos.get("jitter_ms") is not None else ""
    return f"{destino}: {datos['ms']} ms{variacion}, {datos['perdida_pct']} % sin respuesta."


def texto_juego(muestra):
    if not muestra:
        return "sin una muestra reciente del sensor continuo"
    wan, lan = muestra["wan"], muestra["lan"]
    piezas = [_linea("TCP a internet (1.1.1.1)", wan), _linea("ICMP al router", lan)]
    return " ".join(piezas)


def _medir_carga(cfg):
    base = medir()
    guardar(cfg, base)
    fases = {}

    def durante(nombre, transferir):
        with ThreadPoolExecutor(max_workers=1) as pool:
            tarea = pool.submit(transferir)
            muestras = []
            while not tarea.done():
                muestra = sensores.latencia(veces=3)
                if not tarea.done():
                    muestras.append(muestra)
                    time.sleep(0.05)
            valor = tarea.result()
        exitosas = [m["ms"] for m in muestras if m.get("ms") is not None]
        fases[nombre] = {"ms": round(statistics.median(exitosas), 1) if exitosas else None,
                         "muestras": len(exitosas), "mbps": valor}
        return valor

    sensores.velocidad(cfg, forzar=True, durante=durante)
    datos = {"t": time.time(), "puerta": base["puerta"], "base": base["wan"].get("ms"), "fases": fases}
    from .chat_registros import publicar
    publicar(_base(cfg).with_name("latencia_carga.json"), json.dumps(datos))
    return datos


def _carga_guardada(cfg, puerta):
    try:
        datos = json.loads(_base(cfg).with_name("latencia_carga.json").read_text(encoding="utf-8"))
        if puerta and datos["puerta"] == puerta and time.time() - datos["t"] < 86400:
            return datos
    except (OSError, ValueError, KeyError):
        pass
    return {}


def _plan(muestra, carga):
    lan, wan = muestra["lan"], muestra["wan"]
    if lan.get("ms") is not None and (lan["ms"] > 8 or lan["perdida_pct"] > 0):
        medio = "señal y canal de Wi-Fi" if muestra["tipo"] == "wifi" else "cable Ethernet y el puerto LAN"
        return [f"Primero revisa {medio} y repite la medición local antes de ajustar las colas del router."]
    if not carga or carga.get("base") is None:
        return ["Para decidir si conviene SQM o QoS, compara con «prueba router bajo carga» fuera del directo."]
    saturadas = []
    for sentido, datos in carga["fases"].items():
        if datos["muestras"] >= 3 and datos["ms"] - carga["base"] >= 20:
            saturadas.append(sentido)
    if not saturadas:
        suficientes = any(f["muestras"] >= 3 for f in carga["fases"].values())
        return ["No hay evidencia suficiente de congestión bajo carga para recomendar un cambio de QoS."
                if suficientes else "Hay pocas muestras bajo carga. Repite «prueba router bajo carga»."]
    ajustes = [f"{sentido} {datos['mbps'] * 0.90:.1f} Mbps" for sentido, datos in carga["fases"].items()
               if datos["mbps"] > 0]
    lineas = [f"La latencia subió con tráfico de {' y '.join(saturadas)}.",
              "Si el router admite SQM, prueba CAKE o fq_codel según su manual. Revisa los valores actuales antes de aplicar."]
    if ajustes:
        lineas.append(f"Valores iniciales de prueba al 90 % de la velocidad medida: {', '.join(ajustes)}.")
    lineas.append("Repite la prueba después de cada cambio y revierte si aumenta la latencia o pierdes demasiado caudal.")
    return lineas


def informe(cfg, carga=False, router=False, avisar=None):
    if carga and en_partida_o_directo(cfg):
        return ("La prueba bajo carga queda pendiente mientras haya un juego abierto o un directo.\n"
                + informe(cfg, router=True))
    if carga and avisar:
        avisar("Midiendo en reposo y durante descarga y subida. La prueba usa temporalmente tu conexión.")
    muestra = ultima(cfg)
    if not muestra:
        return "El sensor continuo todavía no tiene una muestra reciente."
    historial = recientes(cfg)
    wan = [m["wan"]["ms"] for m in historial if m["puerta"] == muestra["puerta"] and m["wan"].get("ms") is not None]
    lineas = ["Diagnóstico de red", _linea(f"Router ({muestra['puerta'] or 'puerta no detectada'}) por ICMP", muestra["lan"]),
              _linea("Internet (Cloudflare 1.1.1.1:443) por TCP", muestra["wan"])]
    if wan:
        p95 = statistics.quantiles(wan, n=20, method="inclusive")[-1] if len(wan) > 1 else wan[0]
        lineas.append(f"Última hora: {len(wan)} muestras de internet, mediana {statistics.median(wan):.1f} ms y p95 {p95:.1f} ms.")
    if carga or router:
        prueba = _medir_carga(cfg) if carga else _carga_guardada(cfg, muestra["puerta"])
        for sentido, datos in prueba.get("fases", {}).items():
            latencia = f"{datos['ms']} ms" if datos["ms"] is not None else "sin latencia medible"
            lineas.append(f"Bajo carga de {sentido}: {latencia}, {datos['muestras']} muestras y {datos['mbps']} Mbps.")
        lineas += _plan(muestra, prueba)
        lineas.append("Para ubicar las opciones del panel necesito la marca, el modelo y el firmware del router.")
    return "\n".join(lineas)


def atajo(peticion, cfg, avisar=None):
    if not cfg.get("sensores", {}).get("carpeta") or not PEDIDO.search(peticion):
        return None
    carga = bool(BAJO_CARGA.search(peticion))
    return informe(cfg, carga, router=bool(re.search(r"\brouter\b", peticion, re.I)), avisar=avisar)


def instalar():
    from .herramientas.sistema import datos_ps, ps

    raiz = Path(__file__).resolve().parents[1]
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    texto, _ = ps(datos_ps({"pythonw": str(pythonw), "raiz": str(raiz)}) + r"""
$ErrorActionPreference = 'Stop'
$usuario = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$ruta = '\MiSistema\'
$nombre = 'SensorRed'
$accion = New-ScheduledTaskAction -Execute $datos.pythonw -Argument '-B -m luna.red_router' -WorkingDirectory $datos.raiz
$inicio = New-ScheduledTaskTrigger -AtLogOn -User $usuario
$inicio.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition
$principal = New-ScheduledTaskPrincipal -UserId $usuario -LogonType Interactive -RunLevel Limited
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskPath $ruta -TaskName $nombre -Action $accion -Trigger $inicio -Principal $principal -Settings $ajustes -Force | Out-Null
Start-ScheduledTask -TaskPath $ruta -TaskName $nombre
(Get-ScheduledTask -TaskPath $ruta -TaskName $nombre).State
""")
    return texto


if __name__ == "__main__":
    from . import nucleo

    vigilar(nucleo.cargar_config())
