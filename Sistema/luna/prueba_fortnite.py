"""Prueba de perfiles de Fortnite hecha por la IA, de principio a fin (usuario 2026-12-09: "todo este test lo debe
poder hacer la IA también").

`luna prueba fortnite <perfil>`:
  1. Aplica el perfil (con Fortnite cerrado) y deja una prueba pendiente.
  2. La vigía, al detectar Fortnite, lanza `luna prueba-auto` (sin ventana): observador + registro.
  3. Al cerrar Fortnite: mide SOLO los tramos en partida (el log dice cuándo sale el autobús y cuándo vuelve al menú;
     sin cargas ni sala), guarda la experiencia, compara con las demás y avisa con una notificación.
El usuario solo juega. Lo que la IA no puede escribir (modo daltónico, audio) lo dice en el aviso del perfil.
"""
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from filelock import FileLock, Timeout

from . import nucleo, sensores
from .optimizar_roblox import PERFILES_ROBLOX

RAIZ = Path(__file__).resolve().parent.parent
CONTROLES_ROBLOX = ("MouseSensitivity", "MouseSensitivityFirstPerson", "MouseSensitivityThirdPerson", "MasterVolume")


def _pendiente(cfg):
    return sensores.carpeta(cfg) / "fortnite" / "prueba-pendiente.json"


def _guardar_pendiente(cfg, prueba):
    p = _pendiente(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    temporal = p.with_suffix(".tmp")
    with FileLock(str(p) + ".lock"):
        temporal.write_text(json.dumps(prueba, ensure_ascii=False), encoding="utf-8")
        temporal.replace(p)


def _tomar_pendiente(cfg):
    p = _pendiente(cfg)
    if not p.exists():
        return None
    with FileLock(str(p) + ".lock"):
        if not p.exists():
            return None
        prueba = json.loads(p.read_text(encoding="utf-8"))
        p.unlink()
        return prueba


def _perfil(texto):
    from . import optimizar_juego as o
    t = texto.lower().replace("á", "a")
    for i, n in enumerate(o.PERFILES):
        if n.split()[0].lower().replace("á", "a") in t:
            return i, n
    return None, None


def preparar(peticion, cfg=None, *, campana=None):
    from . import optimizar_juego as o
    cfg = cfg or nucleo.cargar_config()
    i, nombre = _perfil(peticion)
    if nombre is None:
        return preparar_registro(cfg)
    if o._abierto():
        return "Cierra Fortnite primero: el perfil solo se puede aplicar con el juego cerrado."
    texto = o.correr(cfg, elegir=lambda _: str(i + 1), avisar=lambda *_: None, calibracion=True)
    if "aplicado" not in texto and "igual a lo que ya tienes" not in texto:
        return texto
    _guardar_pendiente(cfg, {"perfil": nombre, "pedida": datetime.now().isoformat(timespec="seconds"),
                             "campana": campana})
    return (texto.split("\nPara medirlo")[0]
            + f"\n\nPrueba de {nombre} lista: abre Fortnite y juega normal (una o varias partidas, ideal 10+ min). "
              "La IA graba sola, no cuenta las cargas ni la sala, y al cerrar Fortnite te avisa con el resultado.")


def preparar_registro(cfg=None):
    from . import optimizar_juego as o
    cfg = cfg or nucleo.cargar_config()
    p = _pendiente(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(p) + ".captura.lock", timeout=0):
            if p.exists():
                return "Ya hay una prueba de juego pendiente. Usa el juego y el perfil de esa prueba."
            _guardar_pendiente(cfg, {"perfil": "Configuración actual", "juego": "fortnite",
                                     "registro_actual": True, "pedida": datetime.now().isoformat(timespec="seconds")})
    except Timeout:
        return "Ya hay una captura de juego en curso."
    if o._abierto():
        lanzar_si_pendiente(cfg, "fortnite")
        return "Registro solicitado con el Fortnite abierto y sus ajustes actuales. Acepta el permiso de PresentMon si aparece."
    return "Registro pendiente con los ajustes actuales. Abre Fortnite y juega para que la vigía inicie la captura."


def lanzar_si_pendiente(cfg, juego=None):
    """Lo llama la vigía al detectar un juego. Arranca la prueba (una sola copia) si hay una pendiente PARA ESE
    juego (una prueba de Roblox no graba Fortnite ni al revés)."""
    if not _pendiente(cfg).exists():
        return False
    try:
        para = json.loads(_pendiente(cfg).read_text(encoding="utf-8")).get("juego", "fortnite")
    except (OSError, ValueError):
        return False
    if juego and not juego.lower().startswith(para):
        return False
    import psutil
    for p in psutil.process_iter(["cmdline"]):
        if "prueba-auto" in " ".join(p.info.get("cmdline") or []):
            return True
    pyw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pyw if pyw.exists() else sys.executable), "-m", "luna", "prueba-auto"], cwd=RAIZ,
                     creationflags=sensores.SIN_VENTANA)
    return True


def resumen_texto(nombre, m, otras):
    lineas = [f"{nombre}: {m['fps_promedio']} FPS promedio, 1 % bajo {m['fps_1pc_bajo']}, mínimo jugable "
              f"{m.get('fps_minimo_jugable')}, máximo {m.get('fps_maximo_seg')}, estables {m.get('fps_estables_pct')} %, "
              f"tirones {m.get('tirones_25ms_por_min')}/min, tarjeta {m.get('gpu_uso_pct_prom')} %, "
              f"{m['minutos_al_frente']} min en partida."]
    if m["minutos_al_frente"] < 8:
        lineas.append("Ojo: menos de 8 min en partida; conviene jugar más para que el dato sea confiable.")
    for n, x in otras:
        lineas.append(f"  vs {n}: {x['fps_promedio']} FPS, 1 % bajo {x['fps_1pc_bajo']}, tirones "
                      f"{x.get('tirones_25ms_por_min')}/min")
    return "\n".join(lineas)


def correr_auto(cfg=None):
    """Proceso de la prueba (lo lanza la vigía). Graba hasta que se cierra Fortnite y analiza."""
    cfg = cfg or nucleo.cargar_config()
    try:
        with FileLock(str(_pendiente(cfg)) + ".captura.lock", timeout=0):
            return _correr_pendiente(cfg)
    except Timeout:
        return


def _correr_pendiente(cfg):
    from . import optimizar_juego as o, partida
    prueba = _tomar_pendiente(cfg)
    if prueba is None:
        return
    nombre = prueba["perfil"]
    if prueba.get("juego") == "roblox":
        return _correr_roblox(cfg, prueba)
    actual = prueba.get("registro_actual", False)
    etiqueta = "fortnite_actual" if actual else nombre.split()[0].lower().replace("á", "a") + "_ia"
    observador = None
    if not actual:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        observador = subprocess.Popen([str(pyw if pyw.exists() else sys.executable), "-m", "luna",
                                       "observa-sesion", etiqueta], cwd=RAIZ, creationflags=sensores.SIN_VENTANA)
    try:
        registro = json.loads(partida.registrar(etiqueta, cfg, avisar=lambda *_: None,
                                               config_juego=o.leer_ini(), proceso_objetivo=o.PROCESO))
    finally:
        if observador and observador.poll() is None:
            observador.terminate()  # el observador que lanzó esta prueba (no otro)
    medidas = o.partidas_medidas(cfg)
    if not actual:
        o.guardar_experiencias(cfg, medidas, o.equipo())
    captura = Path(registro["csv"]).stem
    propia = medidas.get(captura)
    if not propia or not registro.get("completa"):
        texto = f"Prueba de {nombre} incompleta: no hubo 10 minutos confirmados en partida con datos de FPS."
    else:
        m = propia["medicion"]
        otras = []
        for p in (() if actual else o.PERFILES):  # la última partida de cada OTRO perfil
            et = p.split()[0].lower().replace("á", "a") + "_ia"
            ult = [(n, d["medicion"]) for n, d in medidas.items() if n.split("-", 2)[-1] == et]
            if ult and et != etiqueta:
                otras.append((p, ult[-1][1]))
        texto = resumen_texto(nombre, m, otras)
    if actual:
        texto += f"\nRegistro de rendimiento: {registro['csv']}"
        if registro.get("fps_nota"):
            texto += f"\nPresentMon: {registro['fps_nota']}"
    informe = sensores.carpeta(cfg) / "fortnite" / f"prueba-{datetime.now():%Y%m%d-%H%M%S}-{etiqueta}.txt"
    informe.write_text(texto, encoding="utf-8")
    try:
        from .centinela import notificar
        notificar(texto.splitlines()[0][:200], titulo=f"Prueba de {nombre} terminada")
    except Exception:  # noqa: BLE001 - sin notificación queda el informe
        pass
    from .herramientas.sistema import bitacora
    valida = bool(propia and registro.get("completa"))
    bitacora("prueba_fortnite", "aplicado" if valida else "parcial", {"perfil": nombre}, {},
             texto[:1500], origen="automático")
    if prueba.get("campana"):
        seguir_campana(cfg, nombre, prueba["campana"], captura if valida else None)


# ---------------- Campaña: todos los perfiles seguidos, sin ayuda (usuario 2026-12-10) ----------------
# "déjale el test que hicimos en Fortnite para que lo pueda hacer sin problema, con lo de 10 min, probar cada
# perfil y sacar un estimado sin tu ayuda". `luna prueba fortnite todos`: aplica el 1.º perfil; la vigía graba al
# abrir Fortnite; a los 10 min en partida avisa "sal"; al cerrar Fortnite aplica el siguiente y avisa "abre";
# al final escribe el informe con el estimado de cada perfil y avisa.

def _campana(cfg):
    return sensores.carpeta(cfg) / "fortnite" / "campana.json"


def _notificar(texto, titulo):
    try:
        from .centinela import notificar
        notificar(texto[:250], titulo=titulo)
    except Exception:  # noqa: BLE001
        pass


def preparar_campana(cfg=None, objetivo="ambos", juego="fortnite"):
    from . import optimizar_juego as o, optimizar_roblox as rb
    cfg = cfg or nucleo.cargar_config()
    es_roblox = juego == "roblox"
    abierto = rb.abierto if es_roblox else o._abierto
    if abierto():
        return f"Cierra {juego.title()} primero: cada perfil se aplica con el juego cerrado."
    perfiles = {
        "competitivo": ("Competitivo", "Rendimiento", "Máximo rendimiento"),
        "entretenimiento": ("Equilibrado", "Calidad", "Rendimiento"),
        "ambos": o.PERFILES,
    }[objetivo]
    if es_roblox:
        perfiles = tuple(p for p in perfiles if p in PERFILES_ROBLOX)
        if "Máximo rendimiento" in perfiles:
            perfiles = ("Máximo rendimiento", *(p for p in perfiles if p != "Máximo rendimiento"))
    inicio = datetime.now().isoformat(timespec="microseconds")
    f = _campana(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    estado = {"cola": list(perfiles), "hechos": [], "capturas": {},
              "inicio": inicio, "objetivo": objetivo, "juego": juego}
    f.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    preparar_perfil = _preparar_perfil_roblox if es_roblox else preparar
    primero = preparar_perfil(perfiles[0], cfg, campana=inicio)
    if "Prueba de " not in primero:
        f.unlink(missing_ok=True)
        return primero
    return (f"Calibración de {juego.title()} para {objetivo}: {', '.join(perfiles)}.\n{primero}\n\n"
            f"Te aviso después de 10 minutos efectivos por perfil. Cierra {juego.title()} entre perfiles. "
            "Al terminar guardo la recomendación y desactivo la medición automática de esta calibración.")


def seguir_campana(cfg, nombre_hecho, inicio, captura, esperar_cierre_h=6):
    import time
    from . import optimizar_juego as o, optimizar_roblox as rb
    f = _campana(cfg)
    if not f.exists():
        return
    c = json.loads(f.read_text(encoding="utf-8"))
    if c["inicio"] != inicio or not c["cola"] or c["cola"][0] != nombre_hecho:
        return
    juego = c.get("juego", "fortnite")
    abierto = rb.abierto if juego == "roblox" else o._abierto
    preparar_perfil = _preparar_perfil_roblox if juego == "roblox" else preparar
    reintentar = juego == "roblox" and not captura
    if not reintentar:
        c["hechos"].append(c["cola"].pop(0))
        if captura:
            c["capturas"][nombre_hecho] = captura
        f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    if not c["cola"]:
        texto = informe_campana(cfg, c["hechos"], c["capturas"], c["objetivo"], juego=juego)
        f.unlink(missing_ok=True)
        _notificar(texto.splitlines()[2] if len(texto.splitlines()) > 2 else texto, f"Calibración de {juego.title()} terminada")
        return
    siguiente = c["cola"][0]
    if abierto():
        mensaje = (f"Cierra Roblox para volver a preparar {siguiente}." if reintentar else
                   f"{nombre_hecho} listo. Cierra {juego.title()} para poner {siguiente}.")
        _notificar(mensaje, "Prueba de perfiles")
    fin = time.monotonic() + esperar_cierre_h * 3600
    while abierto() and time.monotonic() < fin:
        time.sleep(10)
    if abierto():
        return
    time.sleep(15)  # el juego guarda sus archivos al salir
    if not f.exists() or json.loads(f.read_text(encoding="utf-8"))["inicio"] != inicio:
        return
    r = preparar_perfil(siguiente, cfg, campana=inicio)
    if "Prueba de" in r:
        _notificar(f"{siguiente} aplicado. Abre {juego.title()} y juega 10 min.", "Prueba de perfiles")
    else:
        _notificar(f"No pude aplicar {siguiente}: {r[:150]}", "Prueba de perfiles")


def elegir_recomendacion(filas, objetivo, hz):
    def estabilidad(fila):
        _, m = fila
        tirones = m.get("tirones_25ms_por_min")
        return m["fps_1pc_bajo"], -(tirones if tirones is not None else float("inf")), m["fps_promedio"]

    if objetivo == "competitivo":
        compatibles = [fila for fila in filas if fila[0] in ("Competitivo", "Rendimiento", "Máximo rendimiento")]
        return max(compatibles or filas, key=lambda fila: (*estabilidad(fila), fila[0] == "Competitivo"))
    calidad = {"Calidad": 3, "Equilibrado": 2, "Rendimiento": 1}
    visuales = [fila for fila in filas if fila[0] in calidad] or filas
    estables = [fila for fila in visuales if fila[1]["fps_1pc_bajo"] >= min(hz, 60)]
    if estables:
        return max(estables, key=lambda fila: (calidad.get(fila[0], 0), *estabilidad(fila)))
    return max(visuales, key=estabilidad)


def informe_campana(cfg, perfiles, capturas, objetivo, *, juego="fortnite"):
    """Compara las capturas válidas de esta calibración y guarda los ajustes medidos ganadores."""
    from . import optimizar_juego as o
    if juego == "roblox":
        directorio = sensores.carpeta(cfg) / "partidas"
        medidas = {n: json.loads((directorio / f"{n}-calibracion.json").read_text(encoding="utf-8"))
                   for n in capturas.values() if (directorio / f"{n}-calibracion.json").exists()}
    else:
        medidas = o.partidas_medidas(cfg)
        o.guardar_experiencias(cfg, medidas, o.equipo())
    filas = []
    for perfil in perfiles:
        datos = medidas.get(capturas.get(perfil))
        if datos and datos["medicion"].get("fps_1pc_bajo") is not None:
            filas.append((perfil, datos["medicion"]))
    l = [f"# Campaña de perfiles de {juego.title()} ({datetime.now():%Y-%m-%d %H:%M})", ""]
    if not filas:
        l.append("No hubo mediciones suficientes.")
    else:
        objetivos = ("competitivo", "entretenimiento") if objetivo == "ambos" else (objetivo,)
        nombre = "recomendacion-calibrada-roblox.json" if juego == "roblox" else "recomendacion-calibrada.json"
        salida = _campana(cfg).with_name(nombre)
        guardado = json.loads(salida.read_text(encoding="utf-8")) if salida.exists() else {}
        recomendaciones = guardado.get("recomendaciones", {})
        fecha = datetime.now().isoformat(timespec="seconds")
        hz = o.hz_pantalla() or 60
        for uso in objetivos:
            perfil, medicion = elegir_recomendacion(filas, uso, hz)
            captura = capturas[perfil]
            recomendaciones[uso] = {"fecha": fecha, "perfil": perfil, "captura": captura, "medicion": medicion,
                                     "config": medidas[captura]["config"]}
            l.append(f"Para {uso}: {perfil} · {medicion['fps_promedio']} FPS · "
                     f"1 % bajo {medicion['fps_1pc_bajo']} FPS.")
        l.append("")
        salida.write_text(json.dumps({"fecha": fecha,
                                      "recomendaciones": recomendaciones}, ensure_ascii=False, indent=2), encoding="utf-8")
        mejor_fps = max(filas, key=lambda x: x[1]["fps_promedio"])[0]
        mejor_estable = min(filas, key=lambda x: x[1]["fps_variacion_pct"] if x[1].get("fps_variacion_pct") is not None else float("inf"))[0]
        menos_tirones = min(filas, key=lambda x: x[1]["tirones_25ms_por_min"] if x[1].get("tirones_25ms_por_min") is not None else float("inf"))[0]
        l.append(f"Más FPS: {mejor_fps} · Más parejo: {mejor_estable} · Menos tirones: {menos_tirones}")
        l.append("")
        l.append("| Perfil | Min | FPS | Estimado sin fondo (techo) | 1 % bajo | Mín. jugable | Estables | Variación | "
                 "Tirones/min | Tarjeta | Fondo CPU |")
        l.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for p, m in filas:
            fondo = (m.get("segundo_plano_cpu_pct_prom") or 0) + (m.get("medicion_cpu_pct_prom") or 0
                                                                   if isinstance(m.get("medicion_cpu_pct_prom"), float) else 0)
            est = m.get("fps_estimado_sin_fondo_techo") or round(m["fps_promedio"] * (1 + fondo / 100), 1)
            l.append(f"| {p} | {m['minutos_al_frente']} | {m['fps_promedio']} | {est} | {m['fps_1pc_bajo']} | "
                     f"{m.get('fps_minimo_jugable')} | {m.get('fps_estables_pct')} % | {m.get('fps_variacion_pct')} % | "
                     f"{m.get('tirones_25ms_por_min')} | {m.get('gpu_uso_pct_prom')} % | "
                     + (f"{round(fondo, 1)} % |" if fondo else "no medido |"))
        if juego == "roblox":
            l.append("")
            for p, m in filas:
                apps = ", ".join(m.get("segundo_plano_programas", ())) or "sin datos por aplicación"
                l.append(f"- {p}, principales apps en segundo plano: {apps}.")
        cortas = [p for p, m in filas if m["minutos_al_frente"] < 8]
        if cortas:
            l += ["", f"Ojo: menos de 8 min en partida en {', '.join(cortas)}: dato poco confiable."]
    faltan = [perfil for perfil in perfiles if perfil not in capturas]
    if faltan:
        l += ["", "Perfiles sin medición completa: " + ", ".join(faltan)]
    sufijo = "-roblox" if juego == "roblox" else ""
    out = sensores.carpeta(cfg) / "fortnite" / f"campana-{datetime.now():%Y%m%d-%H%M%S}{sufijo}.md"
    out.write_text("\n".join(l), encoding="utf-8")
    return "\n".join(l)


def _preparar_perfil_roblox(perfil, cfg, *, campana):
    from . import optimizar_roblox as rb
    try:
        archivo = _campana(cfg)
        estado = json.loads(archivo.read_text(encoding="utf-8"))
        if estado["inicio"] != campana:
            return "La calibración de Roblox cambió mientras se preparaba el perfil."
        if "controles" not in estado:
            actuales = rb.leer()
            estado["controles"] = {clave: actuales[clave] for clave in CONTROLES_ROBLOX if clave in actuales}
            archivo.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
        cambios = {**rb.ajustes_perfil(perfil, fps=rb.FPS_SIN_TOPE), **estado["controles"]}
        _, aplicado = rb.aplicar(cambios)
    except (OSError, RuntimeError, ValueError) as error:
        return f"No pude preparar Roblox: {error}"
    if not aplicado:
        return "Roblox no confirmó los ajustes del perfil."
    return preparar_roblox(perfil, cfg, campana=campana)


def preparar_roblox(etiqueta, cfg=None, *, campana=None):
    """Prueba de Roblox (2026-12-10). etiqueta p. ej. "rivals-ilimitado". La vigía la arranca al abrir Roblox."""
    cfg = cfg or nucleo.cargar_config()
    _guardar_pendiente(cfg, {"perfil": etiqueta, "juego": "roblox", "campana": campana,
                             "pedida": datetime.now().isoformat(timespec="seconds")})
    return f"Prueba de Roblox '{etiqueta}' lista: abre Roblox y juega; a los 10 min en partida te aviso."


def _correr_roblox(cfg, prueba):
    from . import medir_roblox, optimizar_roblox, partida
    nombre = prueba["perfil"]
    etiqueta = nombre.lower().replace(" ", "-")
    pyw = Path(sys.executable).with_name("pythonw.exe")
    observador = subprocess.Popen([str(pyw if pyw.exists() else sys.executable),  "-m", "luna",
                                    "observa-sesion", etiqueta], cwd=RAIZ, creationflags=sensores.SIN_VENTANA)
    try:
        config = optimizar_roblox.leer() if optimizar_roblox.XML.exists() else {}
        res = json.loads(partida.registrar(etiqueta, cfg, avisar=lambda *_: None,
                                          config_juego=config, proceso_objetivo=medir_roblox.PROCESO))
    finally:
        if observador.poll() is None:
            observador.terminate()
    return _informar_roblox(cfg, prueba, res, config)


def _informar_roblox(cfg, prueba, res, config):
    from . import medir_roblox, optimizar_roblox
    nombre = prueba["perfil"]
    etiqueta = nombre.lower().replace(" ", "-")
    base = Path(res["csv"]).with_suffix("")
    m = medir_roblox.medir(cfg, base) if res.get("inicio") else None
    detalle = res.get("fps_nota") or f"{m['segundos_medidos'] if m else 0} segundos válidos con FPS"
    fps_sin_tope = (not prueba.get("campana") or
                    config.get("FramerateCap") == str(optimizar_roblox.FPS_SIN_TOPE))
    calidad = str(PERFILES_ROBLOX[nombre]) if prueba.get("campana") else None
    calidad_correcta = calidad is None or config.get("SavedQualityLevel") == calidad
    valida = bool(m and res.get("completa") and m["segundos_medidos"] >= res["meta_min"] * 60
                  and fps_sin_tope and calidad_correcta)
    if not valida:
        if not fps_sin_tope:
            detalle = "el cliente no conservó el ajuste de FPS sin tope"
        elif not calidad_correcta:
            detalle = f"el cliente no conservó la calidad gráfica {calidad}/10"
        texto = f"Prueba de Roblox {etiqueta} incompleta: {detalle}."
    else:
        texto = (f"Roblox {etiqueta}: {m['fps_promedio']} FPS promedio, 1 % bajo {m['fps_1pc_bajo']}, mínimo jugable "
                 f"{m.get('fps_minimo_jugable')}, máximo {m.get('fps_maximo_seg')}, estables {m.get('fps_estables_pct')} %, "
                 f"tarjeta {m['gpu_uso_pct_prom']} %, procesador {m['cpu_total_pct_prom']} %, "
                 f"{m['minutos_al_frente']} min en partida.")
        apps = ", ".join(m.get("segundo_plano_programas", ())) or "sin datos por aplicación"
        texto += f"\nPrincipales apps en segundo plano: {apps}."
        base.with_name(base.name + "-medicion.json").write_text(json.dumps(m, ensure_ascii=False, indent=1),
                                                                encoding="utf-8")
        base.with_name(base.name + "-calibracion.json").write_text(
            json.dumps({"medicion": m, "config": config}, ensure_ascii=False, indent=2), encoding="utf-8")
    informe = sensores.carpeta(cfg) / "fortnite" / f"prueba-{datetime.now():%Y%m%d-%H%M%S}-roblox-{etiqueta}.txt"
    informe.write_text(texto, encoding="utf-8")
    try:
        from .centinela import notificar
        notificar(texto[:200], titulo="Resultado de la prueba de Roblox")
    except Exception:  # noqa: BLE001
        pass
    if prueba.get("campana"):
        seguir_campana(cfg, nombre, prueba["campana"], base.name if valida else None)


def ultimo_informe(cfg=None, *, juego="fortnite"):
    cfg = cfg or nucleo.cargar_config()
    carpeta = sensores.carpeta(cfg) / "fortnite"
    fs = sorted([*carpeta.glob("prueba-2*.txt"), *carpeta.glob("campana-2*.md")], key=lambda p: p.stat().st_mtime)
    fs = [f for f in fs if ("-roblox" in f.stem) == (juego == "roblox")]
    return fs[-1].read_text(encoding="utf-8") if fs else "Todavía no hay pruebas automáticas terminadas."


PEDIDO = re.compile(r"\b(?:prueba|calibra|test(?:ea)?)\w*\s+(de\s+)?(fortnite|roblox|perfil)\b")
PEDIDO_REGISTRO = re.compile(
    r"(?=.*\bfortnite\b)(?=.*\b(?:registra|registro|monitorea|captura|mide|graba)\b)"
    r"(?=.*\b(?:fps|rendimiento|partida)\b)", re.I | re.S)
