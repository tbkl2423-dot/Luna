"""Registro continuo de la semana de uso (2026-12-22, usuario: "comprueba que los sensores del test de una semana sigan prendidos
desde que la PC se prende y que estén registrando todo: FPS, red, latencias, procesos, bajones, subidas, calentamientos").

Qué sensores hay y cada cuánto leen lo decide OLLAMA para cada PC ("no todas las PC aguantarían tanto"), con su equipo y lo que cuesta
una lectura ahí: planear(). Aquí solo hay límites, un plan ligero por si no hay IA y un freno si la PC va justa.

La vigía lo arranca al iniciar sesión y vive con ella. Solo código, sin IA; todo queda en sensores.db, un renglón por minuto, así que
apagar la PC pierde a lo más el minuto en curso. Con esto decide Ollama al cumplirse la semana (metricas.de_la_semana)."""
import sqlite3
import statistics
import threading
import time
from collections import deque
from datetime import datetime, timedelta

import psutil
from pydantic import BaseModel, Field

from . import sensores

ESPERA_AVISO = 600  # el mismo aviso no se repite antes
CAMPOS = ("cpu_prom", "cpu_max", "ram_max", "gpu_prom", "gpu_min", "gpu_max", "gpu_temp_max", "gpu_watts_max", "vram_max", "cpu_temp_max",
          "bajada_mb", "subida_mb", "disco_mb", "red_ms", "red_variacion_ms", "red_perdida_pct", "router_ms", "lecturas")
AVISOS = {"calor": "calentamientos", "cpu_llena": "procesador al tope", "ram_llena": "RAM casi llena", "red_pico": "picos de latencia",
          "red_perdida": "pérdidas de internet", "bajon_fps": "bajones de FPS"}


class Plan(BaseModel):
    lectura_s: int = Field(ge=5, le=120, description="segundos entre lecturas en uso normal")
    lectura_jugando_s: int = Field(ge=5, le=120, description="segundos entre lecturas jugando")
    tarjeta: bool = Field(description="true = registrar temperatura, uso y watts de la tarjeta de video; false = quedarse sin saber si se calienta")
    procesos_min: int = Field(ge=2, le=60, description="minutos entre revisiones de todos los programas abiertos (es lo más pesado)")
    fps: bool = Field(description="medir FPS al jugar")
    fps_cada_s: int = Field(ge=45, le=900, description="segundos entre capturas de FPS")
    fps_dura_s: int = Field(ge=5, le=20, description="segundos que dura cada captura")
    por_que: str = Field(max_length=220, description="una frase para el usuario: por qué así en SU equipo")


# Si Ollama no contesta: poca carga para cualquier PC.
LIGERO = Plan(lectura_s=60, lectura_jugando_s=30, tarjeta=True, procesos_min=30, fps=True, fps_cada_s=300, fps_dura_s=8,
              por_que="Registro ligero: Ollama todavía no ha decidido los sensores de esta PC.")
CARGA_MAX = 0.05  # una lectura no puede ocupar más del 5 % del tiempo


def plan_de(cfg):
    try:
        return Plan(**cfg["registro"])
    except (KeyError, TypeError, ValueError):
        return LIGERO


def costo(cfg, veces=3):
    """Lo que cuesta leer en ESTA PC: es el dato con el que decide Ollama."""
    lectura(cfg)
    t = time.perf_counter()
    for _ in range(veces):
        lectura(cfg)
    una = (time.perf_counter() - t) / veces
    t = time.perf_counter()
    g = _gpu(cfg)
    gpu = round((time.perf_counter() - t) * 1000) if g.get("temp_c") is not None else None
    t = time.perf_counter()
    sensores.procesos(1)
    return {"tarjeta_ms": gpu, "lectura_ms": round(una * 1000), "procesos_ms": round((time.perf_counter() - t - 1) * 1000)}  # 1 s es espera, no trabajo


def planear(cfg, equipo="", usos=(), medido=None):
    """Ollama crea los sensores de esta PC. Lo guarda en cfg; quien llama guarda el config."""
    from . import cerebro, nucleo, primer_arranque
    medido = medido or {**costo(cfg), "hilos": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2 ** 30),
                        "ram_usada_pct": psutil.virtual_memory().percent, "cpu_ahora_pct": psutil.cpu_percent(1)}
    try:
        p = nucleo.chat_json(cfg, cerebro._modelo(cfg), [
            {"role": "system", "content":
                "Eres Luna y creas los sensores que medirán esta PC durante una semana: con esos registros configurarás después sus juegos, "
                "su red y sus componentes. Quieres ver FPS, bajones, subidas y calentamientos, pero medir NUNCA debe hacer lenta la PC. Una PC "
                "potente aguanta lecturas de 5 a 15 s y FPS cada minuto. Una con pocos hilos, poca RAM, muy ocupada o donde leer tarda mucho "
                "necesita lecturas de 30 a 120 s, los programas cada 20 a 60 min y FPS cada 5 a 15 min con capturas cortas. Si no juega, fps=false. "
                "Si la tarjeta de video se puede leer, tarjeta=true: es barato y sin eso no verías calentamientos. Decide con los datos de ESTA PC."},
            {"role": "user", "content": f"Equipo: {equipo or 'sin ficha'}\nUso: {primer_arranque.texto_usos(list(usos)) if usos else 'sin respuesta (puede jugar)'}\n"
                                        f"Medido aquí: una lectura tarda {medido['lectura_ms']} ms; revisar los programas, {medido['procesos_ms']} ms de "
                                        f"trabajo; tarjeta de video: " + (f"se puede leer, {medido['tarjeta_ms']} ms" if medido.get("tarjeta_ms") is not None else
                                        "no da lecturas aquí") + f"; {medido['hilos']} hilos; {medido['ram_gb']} GB de RAM, {medido['ram_usada_pct']} % ocupada; procesador al "
                                        f"{medido['cpu_ahora_pct']} % ahora."}],
            Plan, options={**{k: v for k, v in cerebro._opciones(cfg).items() if k != "temperature"}, "num_predict": 300})
    except Exception as e:  # noqa: BLE001 - sin IA la semana empieza igual, con poca carga
        cfg.pop("registro", None)
        return f"{LIGERO.por_que} ({type(e).__name__})"
    cfg["registro"] = p.model_dump()
    return describir(p)


def describir(p):
    return (f"Sensores que creó Ollama para esta PC: lectura cada {p.lectura_s} s (jugando, {p.lectura_jugando_s} s), programas cada {p.procesos_min} min, "
            + (f"FPS cada {p.fps_cada_s} s durante {p.fps_dura_s} s" if p.fps else "sin FPS") + ("" if p.tarjeta else ", sin tarjeta de video") + f". {p.por_que}")


def freno(paso, tardo):
    """Si leer está costando de más (PC ahogada), se espera más, diga lo que diga el plan."""
    return max(paso, min(300, round(tardo / CARGA_MAX)))


def _db(cfg):
    con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db", timeout=15)
    con.execute("CREATE TABLE IF NOT EXISTS registro (fecha TEXT PRIMARY KEY, juego TEXT, " + ", ".join(f"{c} REAL" for c in CAMPOS) + ")")
    con.execute("CREATE TABLE IF NOT EXISTS registro_fps (fecha TEXT, juego TEXT, fps REAL, fps_1pc_bajo REAL, ms_mediana REAL)")
    return con


def limpiar(cfg, limite):
    with _db(cfg) as con:
        for tabla in ("registro", "registro_fps"):
            con.execute(f"DELETE FROM {tabla} WHERE fecha < ?", (limite,))


# ---------------------------------------------------------------- leer
def _gpu(cfg):
    """nvidia-smi; en otras tarjetas, lo que lea LibreHardwareMonitor."""
    g = sensores._nvidia()
    if g:
        return g
    import os

    from . import ventiladores
    try:
        lhm = ventiladores.leer_lhm(os.path.expandvars(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"]))
    except (OSError, KeyError, IndexError):
        return {}
    de = lambda parte, nombres: next((v for k, (n, v) in lhm.items() if k.startswith("/gpu-") and parte in k and n in nombres and v is not None), None)
    return {"temp_c": de("/temperature/", ("GPU Core", "GPU Hot Spot")), "uso_pct": de("/load/", ("GPU Core", "D3D 3D")),
            "watts": de("/power/", ("GPU Package", "GPU Core")), "vram_mb": de("/smalldata/", ("GPU Memory Used", "D3D Dedicated Memory Used"))}


def lectura(cfg, tarjeta=True):
    g = _gpu(cfg) if tarjeta else {}
    red, disco = psutil.net_io_counters(), psutil.disk_io_counters()
    try:
        cpu_c = sensores._temp_cpu_lhm(cfg)
    except (OSError, KeyError, IndexError):
        cpu_c = None
    return {"cpu": psutil.cpu_percent(None), "ram": psutil.virtual_memory().percent, "gpu": g.get("uso_pct"), "gpu_temp": g.get("temp_c"),
            "gpu_watts": g.get("watts"), "vram": g.get("vram_mb"), "cpu_temp": cpu_c, "baja": red.bytes_recv if red else 0,
            "sube": red.bytes_sent if red else 0, "disco": (disco.read_bytes + disco.write_bytes) if disco else 0}


def renglon(lecturas, red):
    """El minuto en un renglón: el promedio y también el pico y el fondo, que en una foto suelta se pierden."""
    v = lambda k: [x[k] for x in lecturas if x.get(k) is not None]
    mayor = lambda k: max(v(k), default=None)
    prom = lambda k: round(statistics.mean(v(k)), 1) if v(k) else None
    mb = lambda k: round(max(0, lecturas[-1][k] - lecturas[0][k]) / 2 ** 20, 2)
    wan, lan = (red or {}).get("wan") or {}, (red or {}).get("lan") or {}
    return {"cpu_prom": prom("cpu"), "cpu_max": mayor("cpu"), "ram_max": mayor("ram"), "gpu_prom": prom("gpu"),
            "gpu_min": min(v("gpu"), default=None), "gpu_max": mayor("gpu"), "gpu_temp_max": mayor("gpu_temp"),
            "gpu_watts_max": mayor("gpu_watts"), "vram_max": mayor("vram"), "cpu_temp_max": mayor("cpu_temp"), "bajada_mb": mb("baja"),
            "subida_mb": mb("sube"), "disco_mb": mb("disco"), "red_ms": wan.get("ms"), "red_variacion_ms": wan.get("jitter_ms"),
            "red_perdida_pct": wan.get("perdida_pct"), "router_ms": lan.get("ms"), "lecturas": len(lecturas)}


def guardar(cfg, r, juego, fecha=None):
    with _db(cfg) as con:
        con.execute(f"INSERT OR REPLACE INTO registro VALUES ({','.join('?' * (len(CAMPOS) + 2))})",
                    (fecha or f"{datetime.now():%Y-%m-%dT%H:%M}", juego, *(r[c] for c in CAMPOS)))


# ---------------------------------------------------------------- lo que salió de lo normal
def raros(r, latencias, umbral_gpu=85):
    """[(tipo, detalle)] de este minuto. `latencias` = las anteriores de esta conexión: un pico se compara con lo suyo."""
    s = []
    if (r["gpu_temp_max"] or 0) >= umbral_gpu:
        s.append(("calor", f"tarjeta de video a {r['gpu_temp_max']:.0f} °C"))
    if (r["cpu_temp_max"] or 0) >= 90:
        s.append(("calor", f"procesador a {r['cpu_temp_max']:.0f} °C"))
    if (r["cpu_prom"] or 0) >= 90:
        s.append(("cpu_llena", f"procesador a {r['cpu_prom']:.0f} % durante el minuto"))
    if (r["ram_max"] or 0) >= 90:
        s.append(("ram_llena", f"RAM a {r['ram_max']:.0f} %"))
    if r["red_ms"] is not None and len(latencias) >= 5 and r["red_ms"] >= max(100, 2.5 * statistics.median(latencias)):
        s.append(("red_pico", f"internet a {r['red_ms']:.0f} ms (lo normal aquí: {statistics.median(latencias):.0f})"))
    if (r["red_perdida_pct"] or 0) >= 20:
        s.append(("red_perdida", f"{r['red_perdida_pct']:.0f} % de internet sin respuesta"))
    return s


def bajon(fps, bajo, anteriores):
    """¿Esta captura va muy por debajo de las del mismo juego, o tiene tirones fuertes?"""
    if len(anteriores) >= 3 and fps < 0.6 * statistics.median(anteriores):
        return f"{fps:.0f} FPS (lo normal: {statistics.median(anteriores):.0f})"
    if bajo < 0.3 * fps:
        return f"tirones: {fps:.0f} FPS de promedio, pero {bajo:.0f} en lo peor"
    return None


class Avisador:
    """Anota lo raro como evento, con el programa que más pesaba, sin repetir lo mismo cada minuto."""

    def __init__(self, cfg, reloj=time.monotonic):
        self.cfg, self.reloj, self.visto = cfg, reloj, {}

    def __call__(self, tipo, detalle, juego=None):
        from . import vigia
        if self.reloj() - self.visto.get(tipo, float("-inf")) < ESPERA_AVISO:
            return False
        self.visto[tipo] = self.reloj()
        try:
            p = sensores.procesos(1)[1]
            culpable = f"; el que más procesador usaba: {p[0]['nombre']} ({p[0]['cpu_pct']} %)" if p else ""
        except Exception:  # noqa: BLE001 - sin el culpable el aviso vale igual
            culpable = ""
        vigia.evento(self.cfg, tipo, (f"{juego}: " if juego else "") + detalle + culpable)
        return True


def _pesados(cfg):
    from . import vigia
    por_ram, por_cpu = sensores.procesos(5)
    filas = {p["nombre"]: (f"{datetime.now():%Y-%m-%dT%H:%M:%S}", p["nombre"], p["cpu_pct"], p["ram_mb"]) for p in por_cpu + por_ram}
    with vigia._db(cfg) as con:
        con.executemany("INSERT INTO procesos_pesados VALUES (?,?,?,?)", list(filas.values()))


# ---------------------------------------------------------------- los dos hilos
_hilos = []


def _anotar_sensores(log, seguir=lambda: True, dormir=time.sleep):
    from . import autoreparar, nucleo, red_router, semana_uso, vigia
    lecturas, latencias, avisador = [], deque(maxlen=60), None
    minuto, procesos_t, error_t, paso, frenado = None, float("-inf"), float("-inf"), 60, False
    while seguir():
        try:
            cfg = nucleo.cargar_config()
            if not semana_uso.activo(cfg):
                lecturas, minuto = [], None
                dormir(60)
                continue
            avisador, plan = avisador or Avisador(cfg), plan_de(cfg)
            juego = vigia.detectar_juego(cfg)
            ahora = f"{datetime.now():%Y-%m-%dT%H:%M}"
            if minuto and ahora != minuto and lecturas:
                red = red_router.ultima(cfg)
                r = renglon(lecturas, red)
                guardar(cfg, r, juego, minuto)
                for tipo, detalle in raros(r, latencias, (cfg["sensores"].get("umbrales") or {}).get("gpu_temp_c", 85)):
                    avisador(tipo, detalle, juego)
                if r["red_ms"] is not None:
                    latencias.append(r["red_ms"])
                lecturas = lecturas[-1:]  # los contadores de red y disco siguen desde aquí
            minuto = ahora
            t = time.perf_counter()
            lecturas.append(lectura(cfg, plan.tarjeta))
            pedido = plan.lectura_jugando_s if juego else plan.lectura_s
            paso = freno(pedido, time.perf_counter() - t)
            if paso > pedido and not frenado:
                log(f"registro de la semana: leer tarda de más en esta PC; bajo de cada {pedido} s a cada {paso} s")
            frenado = paso > pedido
            if time.monotonic() - procesos_t >= plan.procesos_min * 60:
                procesos_t = time.monotonic()
                _pesados(cfg)
        except Exception as e:  # noqa: BLE001 - un error raro no apaga el registro
            autoreparar.anotar(e)
            if time.monotonic() - error_t > 3600:
                error_t = time.monotonic()
                log(f"registro de la semana: {type(e).__name__}: {e}")
            paso = 60
        dormir(paso)


def medir_fps(cfg, avisador, historia):
    """Una captura del juego abierto. Nunca pide permiso a media partida: si falta, lo dice y ya."""
    from . import fps, monitoreo_juegos
    if monitoreo_juegos.activo(cfg):  # ya hay un test a mano midiendo lo mismo
        return None
    for pid, nombre in list(monitoreo_juegos.juegos_abiertos(cfg).items())[:1]:
        r, motivo = fps.medir_actual(nombre, segundos=plan_de(cfg).fps_dura_s, pid=pid, detener=lambda: False)
        if not r:
            return motivo
        with _db(cfg) as con:
            con.execute("INSERT INTO registro_fps VALUES (?,?,?,?,?)", (f"{datetime.now():%Y-%m-%dT%H:%M:%S}", nombre, r["fps"], r["fps_1pc_bajo"], r["ms_mediana"]))
        antes = historia.setdefault(nombre, deque(maxlen=30))
        if t := bajon(r["fps"], r["fps_1pc_bajo"], antes):
            avisador("bajon_fps", t, nombre)
        antes.append(r["fps"])
    return None


def _anotar_fps(log, seguir=lambda: True, dormir=time.sleep):
    from . import autoreparar, nucleo, semana_uso
    historia, avisador, dicho = {}, None, None
    while seguir():
        plan = LIGERO
        try:
            cfg = nucleo.cargar_config()
            plan = plan_de(cfg)
            if semana_uso.activo(cfg) and plan.fps:
                avisador = avisador or Avisador(cfg)
                motivo = medir_fps(cfg, avisador, historia)
                if motivo and motivo != dicho:
                    dicho = motivo
                    log(f"registro de la semana: FPS sin medir: {motivo}")
        except Exception as e:  # noqa: BLE001
            autoreparar.anotar(e)
            if str(e) != dicho:
                dicho = str(e)
                log(f"registro de la semana (FPS): {type(e).__name__}: {e}")
        dormir(max(5, plan.fps_cada_s - plan.fps_dura_s))


def asegurar(log=print):
    """La vigía lo llama en cada vuelta: si un hilo murió, lo levanta."""
    if _hilos and all(h.is_alive() for h in _hilos):
        return False
    vivos = {h.name for h in _hilos if h.is_alive()}
    for f in (_anotar_sensores, _anotar_fps):
        if f.__name__ not in vivos:
            _hilos[:] = [h for h in _hilos if h.name != f.__name__]
            h = threading.Thread(target=f, args=(log,), name=f.__name__, daemon=True)
            h.start()
            _hilos.append(h)
    return True


# ---------------------------------------------------------------- lo que midió
def _p95(v):
    return statistics.quantiles(v, n=20, method="inclusive")[-1] if len(v) > 1 else v[0]


def resumen(cfg, desde):
    """Lo medido, corto: es lo que lee Ollama para decidir y lo que ves en `luna semana`."""
    with _db(cfg) as con:
        n, cpu, gpu = con.execute("SELECT COUNT(*), MAX(cpu_temp_max), MAX(gpu_temp_max) FROM registro WHERE fecha >= ?", (desde[:16],)).fetchone()
        if not n:
            return ""
        red = con.execute("SELECT red_ms, red_perdida_pct, router_ms FROM registro WHERE fecha >= ? AND red_ms IS NOT NULL", (desde[:16],)).fetchall()
        fps = con.execute("SELECT juego, COUNT(*), AVG(fps), MIN(fps), AVG(fps_1pc_bajo) FROM registro_fps WHERE fecha >= ? GROUP BY juego "
                          "ORDER BY COUNT(*) DESC LIMIT 4", (desde,)).fetchall()
        ev = dict(con.execute(f"SELECT tipo, COUNT(*) FROM eventos WHERE fecha >= ? AND tipo IN ({','.join('?' * len(AVISOS))}) GROUP BY tipo",
                              (desde, *AVISOS)).fetchall()) if con.execute("SELECT 1 FROM sqlite_master WHERE name='eventos'").fetchone() else {}
    s = [f"Registro continuo: {n // 60} h {n % 60:02d} min medidos."]
    if fps:
        s.append("FPS: " + "; ".join(f"{j} {p:.0f} de promedio, {b:.0f} en los tirones, mínimo {m:.0f} ({k} capturas)" for j, k, p, m, b in fps) + ".")
    if red:
        ms = [x[0] for x in red]
        router = [x[2] for x in red if x[2] is not None]
        s.append(f"Internet: {statistics.median(ms):.0f} ms, en lo peor {_p95(ms):.0f} ms, {statistics.mean(x[1] or 0 for x in red):.1f} % sin respuesta"
                 + (f"; al router {statistics.median(router):.1f} ms" if router else "") + ".")
    if gpu or cpu:
        s.append("Más caliente: " + ", ".join(f"{q} {t:.0f} °C" for q, t in (("tarjeta", gpu), ("procesador", cpu)) if t) + ".")
    s.append("Avisos: " + (", ".join(f"{v} {AVISOS[k]}" for k, v in ev.items()) or "ninguno") + ".")
    return " ".join(s)


def comprobar(cfg):
    """`luna semana comprobar`: ¿está registrando todo AHORA? Dice qué falta, sin suponer."""
    from . import fps, red_router, semana_uso
    if not semana_uso.activo(cfg):
        return "No hay una semana de uso en curso: no se está registrando. Empieza una con: luna semana iniciar"
    plan = plan_de(cfg)
    desde = (datetime.now() - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
    with _db(cfg) as con:
        con.row_factory = sqlite3.Row
        filas = con.execute("SELECT * FROM registro WHERE fecha >= ? ORDER BY fecha DESC", (desde,)).fetchall()
        ultimo_fps = con.execute("SELECT MAX(fecha) FROM registro_fps").fetchone()[0]
    u = filas[0] if filas else None
    partes = (("Registro por minuto", bool(u)), ("Procesador y RAM", bool(u) and u["cpu_prom"] is not None), ("Tarjeta de video", bool(u) and u["gpu_temp_max"] is not None),
              ("Temperatura del procesador", bool(u) and u["cpu_temp_max"] is not None), ("Red y latencia", bool(red_router.ultima(cfg))),
              *((("Medidor de FPS instalado", fps.presentmon() is not None), ("Permiso para medir FPS", fps.permitido())) if plan.fps else ()))
    return "\n".join([describir(plan)] + [f"[{'ok' if ok else 'FALTA'}] {n}" for n, ok in partes] + [f"Última captura de FPS: {ultimo_fps or 'todavía ninguna (se hace al jugar)'}"])