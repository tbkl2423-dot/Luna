"""Registro de una partida completa, segundo a segundo (2026-12-09).

Usuario: "primero juego una partida así sin la IA y que vaya registrando todo; yo te digo cuando termine".
Para comparar después una partida SIN la IA (modo juego automático apagado: PC en su estado normal) contra una
CON la IA (modo juego), con los mismos datos.

`luna registra partida sin ia` / `luna registra partida con ia`; termina con `luna termina partida` (o al cerrarse el
juego más de 60 s). Guarda E:\\Luna\\Datos\\Sensores\\partidas\\<fecha>-<etiqueta>.csv y un resumen .json.
"Sin IA": pone vigia.modo_juego_auto=false mientras dura (la vigía deshace el modo juego en ~2 vueltas) y lo
REGRESA como estaba al terminar, pase lo que pase. No carga ni descarga la IA: queda como esté.
Si PresentMon está instalado, también cuenta los FPS (ver fps.py); si no, la tabla va sin FPS.
"""
import csv
import json
import os
import statistics
import subprocess
import time
from datetime import datetime

import psutil

from . import nucleo, sensores, vigia

CAMPOS = ["hora", "gpu_uso_pct", "gpu_temp_c", "vram_mb", "gpu_w", "gpu_mhz", "cpu_pct", "ram_pct",
          "juego_cpu_pct", "juego_prioridad", "modo_juego", "panel_abierto", "ia_en_vram", "medicion_cpu_pct", "otros_cpu_pct", "otros_top"]


def _fondo(cache, juego_pid=None):
    """Lo que corre en segundo plano además del juego (usuario 2026-12-10: "dile a la IA que hay ventanas en
    segundo plano para sacar mejor el promedio"): (CPU de la medición, CPU de lo demás, los 3 que más gastan).
    % del procesador total. Sin contar el juego ni el proceso inactivo del sistema."""
    med, otros, por = 0.0, 0.0, {}
    for p in psutil.process_iter(["name", "cmdline"]):
        if p.pid in (0, juego_pid):
            continue
        n = p.info["name"] or ""
        q = cache.setdefault(p.pid, p)
        try:
            c = q.cpu_percent(None)
        except psutil.Error:
            cache.pop(p.pid, None)
            continue
        if n.lower().startswith("presentmon") or ("python" in n.lower()
                                                   and "-m luna" in " ".join(p.info.get("cmdline") or [])):
            med += c
        else:
            otros += c
            por[n] = por.get(n, 0.0) + c
    k = psutil.cpu_count()
    top = sorted(por.items(), key=lambda x: -x[1])[:3]
    return round(med / k, 2), round(otros / k, 2), "; ".join(f"{n} {c / k:.1f}" for n, c in top if c > 0)


def _herramientas(cache):
    """CPU (% del total) de lo que usa la propia medición: PresentMon, el observador, este registro y la vigía.
    Usuario (2026-12-09): "con IA estábamos usando de segundo plano la IA, así que los FPS subirían en teoría"."""
    total = 0.0
    for p in psutil.process_iter(["name", "cmdline"]):
        n = (p.info["name"] or "").lower()
        if n.startswith("presentmon") or ("python" in n and "-m luna" in " ".join(p.info.get("cmdline") or [])):
            q = cache.setdefault(p.pid, p)
            try:
                total += q.cpu_percent(None)
            except psutil.Error:
                cache.pop(p.pid, None)
    return round(total / psutil.cpu_count(), 2)


def carpeta(cfg):
    c = sensores.carpeta(cfg) / "partidas"
    c.mkdir(parents=True, exist_ok=True)
    return c


def detener(cfg=None):
    cfg = cfg or nucleo.cargar_config()
    (carpeta(cfg) / "DETENER").write_text(datetime.now().isoformat(), encoding="utf-8")
    return "Listo: el registro de la partida termina en unos segundos y deja el resumen."


def _gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,memory.used,power.draw,"
                            "clocks.gr", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=5, creationflags=sensores.SIN_VENTANA)
        return [float(x) if x.strip().replace(".", "", 1).isdigit() else None
                for x in r.stdout.splitlines()[0].split(",")]
    except (OSError, subprocess.SubprocessError, IndexError):
        return [None] * 5


def _proceso_juego(cfg, nombre=None):
    nombre = nombre or vigia.detectar_juego(cfg)
    if not nombre:
        return None
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == nombre.lower():
            return p
    return None


def _ia_en_vram(cfg):
    try:
        return bool(nucleo.modelos_en_vram(cfg))
    except Exception:  # noqa: BLE001 - Ollama apagado = no está en la VRAM
        return False


def resumir(filas):
    def col(k):
        return [f[k] for f in filas if isinstance(f.get(k), (int, float))]

    def r(k):
        v = col(k)
        return {"prom": round(statistics.mean(v), 1), "max": round(max(v), 1)} if v else None

    return {"segundos": len(filas), **{k: r(k) for k in CAMPOS[1:9]},
            "modo_juego_pct": round(100 * sum(1 for f in filas if f["modo_juego"]) / max(1, len(filas))),
            "ia_en_vram_pct": round(100 * sum(1 for f in filas if f["ia_en_vram"]) / max(1, len(filas)))}


PM_PS = r"""
# Elevado (un solo UAC): corre PresentMon hasta que aparezca el archivo DETENER o se cierre el juego, y lo para
# cerrando su sesión de ETW (así escribe todo el CSV; matarlo podía perder lo último).
$a = @('--no_console_stats', '--session_name', $datos.sesion, '--terminate_on_proc_exit')
if ($datos.solo_presentados) { $a += @('--no_track_display', '--no_track_gpu', '--no_track_input') }
[DateTime]::Now.ToString('yyyy-MM-ddTHH:mm:ss.ffffff') | Set-Content -LiteralPath ($datos.csv + '.inicio') -Encoding ASCII
if ($datos.pid) {
  $a += @('--process_id', [string]$datos.pid, '--output_stdout', '--set_circular_buffer_size', '32768')
  $p = Start-Process -FilePath $datos.pm -ArgumentList $a -PassThru -WindowStyle Hidden `
       -RedirectStandardOutput $datos.csv -RedirectStandardError ($datos.csv + '.errores')
} else {
  $a += @('--process_name', $datos.proc, '--output_file', ('"' + $datos.csv + '"'))
  $p = Start-Process -FilePath $datos.pm -ArgumentList $a -PassThru -WindowStyle Hidden
}
while (-not $p.HasExited -and -not (Test-Path $datos.stop)) { Start-Sleep -Seconds 1 }
if (-not $p.HasExited) {
  & $datos.pm --terminate_existing_session --session_name $datos.sesion | Out-Null
  if (-not $p.WaitForExit(10000)) { Stop-Process -Id $p.Id -Force }
}
"PresentMon terminó"
"""


def iniciar_fps(cfg, juego, csv_out, stop, *, pid=None, solo_presentados=False):
    """PresentMon en un hilo (como_admin espera a que termine). Devuelve el hilo o None si no está instalado."""
    import threading
    from uuid import uuid4
    from . import fps
    from .herramientas.sistema import como_admin, datos_ps
    pm = fps.presentmon()
    if pm is None or not juego:
        return None
    estado = {}
    sesion = "MiSistemaPartida-" + uuid4().hex

    def correr():
        try:
            estado["texto"], _ = como_admin(datos_ps({"pm": str(pm), "proc": juego, "csv": str(csv_out),
                                                      "stop": str(stop), "pid": pid, "sesion": sesion,
                                                      "solo_presentados": solo_presentados}) + PM_PS)
        except Exception as e:  # noqa: BLE001 - UAC cancelado: la partida se registra sin FPS
            estado["error"] = f"{type(e).__name__}: {e}"

    hilo = threading.Thread(target=correr, daemon=True)
    hilo.estado = estado
    hilo.start()
    return hilo


def resumen_fps(csv_pm, juego):
    """FPS de toda la partida + por minuto, del CSV de PresentMon (CPUStartTime = segundos desde que empezó)."""
    from . import fps
    if not csv_pm.exists():
        return None
    cuadros = fps.leer_cuadros(csv_pm, juego)
    if not cuadros:
        return None
    res = fps.resumen([ms for _, ms in cuadros])
    minutos = {}
    for t, ms in cuadros:
        minutos.setdefault(int(t // 60), []).append(ms)
    res["por_minuto"] = [{"minuto": m, **fps.resumen(v)} for m, v in sorted(minutos.items())]
    return res


META_MIN = 10  # usuario 2026-12-10: "que el testeo dure 10 min y me avise la IA cuando termine"


def _validos_de(juego):
    """Función que dice qué segundos son de partida (sin cargas ni menú) para ese juego."""
    j = (juego or "").lower()
    if j.startswith("fortnite"):
        from .optimizar_juego import segundos_validos
        return segundos_validos
    if j.startswith("roblox"):
        from .medir_roblox import segundos_validos
        return segundos_validos
    return lambda inicio, segs, desde, hasta: set()


def _jugado_seg(juego, inicio, actividad=None):
    """Segundos EN PARTIDA desde `inicio` según el log del juego. Sin respaldo de "todo menos 3 min": antes del
    primer autobús/ronda el log no tiene tramos y la sala no debe contar como jugado."""
    ahora = datetime.now()
    j = (juego or "").lower()
    try:
        if j.startswith("fortnite"):
            from .optimizar_juego import tramos_en_partida
            tr = tramos_en_partida(inicio, ahora)
        elif j.startswith("roblox"):
            from .medir_roblox import tramos
            tr = [(a, b) for a, b, _ in tramos(inicio, ahora)]
            if actividad is not None:
                if not actividad.exists():
                    return 0
                with actividad.open(encoding="utf-8", newline="") as archivo:
                    frente = {datetime.fromisoformat(fila["hora"]) for fila in csv.DictReader(archivo)
                              if (fila.get("proceso_al_frente") or "").lower() == j}
                return sum(any(a <= hora < b for a, b in tr) for hora in frente)
        else:
            return 0  # sin marcadores del juego no se puede confirmar tiempo efectivo
        return int(sum((b - a).total_seconds() for a, b in tr))
    except Exception:  # noqa: BLE001 - si el log no se puede leer, no se corta la prueba
        return 0


def registrar(etiqueta="sin_ia", cfg=None, avisar=print, meta_min=META_MIN, *, config_juego=None, proceso_objetivo=None):
    cfg = cfg or nucleo.cargar_config()
    if not vigia.detectar_juego(cfg):  # se puede pedir antes de abrir el juego: espera hasta 20 min
        avisar("Esperando a que abras el juego (hasta 20 min)...")
        fin = time.monotonic() + 20 * 60
        while not vigia.detectar_juego(cfg) and time.monotonic() < fin:
            time.sleep(3)
        if not vigia.detectar_juego(cfg):
            return "No se abrió ningún juego en 20 min; no registré nada."
        time.sleep(20)  # que el juego termine de arrancar (y el modo juego, si va, se active)
    sin_ia = etiqueta.startswith("sin")
    c = carpeta(cfg)
    (c / "DETENER").unlink(missing_ok=True)
    marca = f"{datetime.now():%Y%m%d-%H%M%S}"
    archivo = c / f"{marca}-{etiqueta}.csv"
    auto_antes = cfg["vigia"]["modo_juego_auto"]
    if sin_ia and auto_antes:
        cfg["vigia"]["modo_juego_auto"] = False
        nucleo.guardar_config(cfg)
        avisar("Modo juego automático APAGADO mientras dura la partida (la vigía regresa la PC a lo normal).")
    filas, sin_juego_desde, ultimo_ia = [], None, (0.0, False)
    herr_cache, herr = {}, (0.0, (None, None, ""))
    inicio_reg, ultimo_conteo, completo = datetime.now(), time.monotonic(), False
    psutil.cpu_percent(None)
    csv_pm = archivo.with_name(archivo.stem + "-fps.csv")
    nombre_juego = proceso_objetivo or vigia.detectar_juego(cfg)
    from .herramientas.optimizacion import plan_activo
    plan_inicio = plan_activo() if os.name == "nt" else None
    if meta_min and nombre_juego and not nombre_juego.lower().startswith(("fortnite", "roblox")):
        avisar("Este juego no expone marcadores de partida a Luna. Termina el registro manualmente.")
    hilo_pm = iniciar_fps(cfg, nombre_juego, csv_pm, c / "DETENER")
    avisar("FPS: PresentMon " + ("arrancando (acepta el permiso de administrador)." if hilo_pm else
                                 "no disponible (no está instalado o no hay juego abierto): va sin FPS."))
    avisar(f"Registrando cada segundo en {archivo}. Termina con: ia termina partida")
    try:
        with open(archivo, "w", newline="", encoding="utf-8") as h:
            w = csv.DictWriter(h, CAMPOS)
            w.writeheader()
            juego_p = None
            while not (c / "DETENER").exists():
                t0 = time.monotonic()
                if juego_p is None or not juego_p.is_running():
                    juego_p = _proceso_juego(cfg, proceso_objetivo)
                    if juego_p:
                        juego_p.cpu_percent(None)
                if juego_p is None:
                    sin_juego_desde = sin_juego_desde or time.monotonic()
                    if time.monotonic() - sin_juego_desde > 60 and filas:
                        avisar("El juego se cerró: termino el registro.")
                        break
                else:
                    sin_juego_desde = None
                if time.monotonic() - ultimo_ia[0] > 10:  # la API de Ollama cada 10 s basta
                    ultimo_ia = (time.monotonic(), _ia_en_vram(cfg))
                if meta_min and juego_p and time.monotonic() - ultimo_conteo > 30:
                    ultimo_conteo = time.monotonic()
                    inicio_con_fps, actividad = inicio_reg, None
                    if nombre_juego.lower().startswith("roblox"):
                        actividad = archivo.with_name(archivo.stem + "-actividad.csv")
                        marca_pm = csv_pm.with_suffix(".csv.inicio")
                        if not marca_pm.exists():
                            inicio_con_fps = datetime.now()
                        else:
                            try:
                                inicio_con_fps = datetime.fromisoformat(marca_pm.read_text(encoding="ascii").strip())
                            except (OSError, ValueError):
                                inicio_con_fps = datetime.now()
                    # El primer y el último segundo del CSV pueden contener cuadros parciales.
                    meta_segundos = meta_min * 60 + (2 if actividad else 0)
                    if _jugado_seg(nombre_juego, inicio_con_fps, actividad) >= meta_segundos:
                        completo = True
                        try:
                            from .centinela import notificar
                            notificar(f"Ya van {meta_min} min jugando (sin contar cargas ni menú). Puedes salir: "
                                      "la IA está sacando el resultado.", titulo="Prueba terminada")
                        except Exception:  # noqa: BLE001
                            pass
                        avisar(f"Prueba completa: {meta_min} min en partida.")
                        break
                if time.monotonic() - herr[0] > 10:
                    herr = (time.monotonic(), _fondo(herr_cache, juego_p.pid if juego_p else None))
                uso, temp, vram, w_gpu, mhz = _gpu()
                try:
                    jcpu = round(juego_p.cpu_percent(None) / psutil.cpu_count(), 1) if juego_p else None
                    prio = juego_p.nice() if juego_p else None
                except psutil.Error:
                    jcpu, prio, juego_p = None, None, None
                fila = {"hora": datetime.now().isoformat(timespec="seconds"), "gpu_uso_pct": uso, "gpu_temp_c": temp,
                        "vram_mb": vram, "gpu_w": w_gpu, "gpu_mhz": mhz, "cpu_pct": psutil.cpu_percent(None),
                        "ram_pct": psutil.virtual_memory().percent, "juego_cpu_pct": jcpu, "juego_prioridad": prio,
                        "modo_juego": vigia._estado(cfg).exists(),
                        "panel_abierto": any(p.info["name"] == "Rainmeter.exe" for p in psutil.process_iter(["name"])),
                        "ia_en_vram": ultimo_ia[1], "medicion_cpu_pct": herr[1][0], "otros_cpu_pct": herr[1][1],
                        "otros_top": herr[1][2]}
                if juego_p:  # solo cuenta el tiempo con el juego abierto
                    filas.append(fila)
                    w.writerow(fila)
                    h.flush()
                time.sleep(max(0.0, 1.0 - (time.monotonic() - t0)))
    finally:
        if hilo_pm:
            (c / "DETENER").write_text("fin", encoding="utf-8")  # también si se cerró el juego: PresentMon para
            hilo_pm.join(timeout=30)
        if sin_ia and auto_antes:
            cfg = nucleo.cargar_config()
            cfg["vigia"]["modo_juego_auto"] = auto_antes
            nucleo.guardar_config(cfg)
            avisar("Modo juego automático REGRESADO a como estaba.")
        (c / "DETENER").unlink(missing_ok=True)
    res = {"etiqueta": etiqueta, "completa": completo, "meta_min": meta_min, "config_juego": config_juego,
           "plan_energia_inicio": plan_inicio, "plan_energia_fin": plan_activo() if os.name == "nt" else None,
           "inicio": filas[0]["hora"] if filas else None,
           "fin": filas[-1]["hora"] if filas else None, "csv": str(archivo), **resumir(filas),
           "fps": resumen_fps(csv_pm, nombre_juego) if hilo_pm else None,
           "fps_nota": (hilo_pm.estado.get("error") if hilo_pm else "sin PresentMon")}
    archivo.with_suffix(".json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    from .herramientas.sistema import bitacora
    bitacora("registro_partida", "aplicado", {"etiqueta": etiqueta}, {"modo_juego_auto": auto_antes},
             json.dumps(res, ensure_ascii=False)[:1500], origen="prueba")
    return json.dumps(res, indent=2, ensure_ascii=False)
