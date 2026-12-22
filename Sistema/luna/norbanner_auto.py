"""Revisión automática de Norbanner (2026-12-16).

Primero el usuario pidió: "cada vez que haya una actualización nueva de norbanner Luna debe escanearlo y instalarlo;
al final una notificación de lo nuevo". Luego aclaró: "tenemos Norbanner en Luna, reescribimos su código; las
actualizaciones son solo para ayudar a Luna a corregir errores" y eligió tomar arreglos + optimizaciones, sola y
con candados. Así que la versión del autor NUNCA se instala: norbanner_luna.detectar separa sus arreglos y
optimizaciones del diseño. Luego: "que las actualizaciones se generen cada mes y Luna debe leer el código sin tu
ayuda, porque no todas las computadoras tienen Claude" → con norbanner_ia.meter_sola, Luna elige ella misma el
código de cada arreglo (norbanner_luna.tomar_solo) y lo mete con candados; lo que no separa con seguridad queda
pendiente.

La vigía llama a `tick`: una vez al mes (vigia.norbanner_auto_dias, contado desde la última revisión guardada), en
un hilo, nunca jugando ni en stream. Si falla, avisa UNA vez por versión y reintenta al día siguiente. Se apaga con
config vigia.norbanner_auto = false.
"""
import json
import threading
import time
from datetime import datetime, timedelta

ESTADO = "norbanner_auto.json"
NOVEDADES = "norbanner_novedades.txt"
TITULO_OK = "Norbanner de Luna: arreglos disponibles"
TITULO_ERROR = "Norbanner: no se pudieron tomar los arreglos"
TITULO_NUEVA = "Moon: actualización lista"


def _carpeta():
    from .herramientas import sistema
    return sistema.CARPETA


def leer_estado():
    try:
        return json.loads((_carpeta() / ESTADO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_estado(est):
    _carpeta().mkdir(parents=True, exist_ok=True)
    (_carpeta() / ESTADO).write_text(json.dumps(est, ensure_ascii=False, indent=2), encoding="utf-8")


def resumen_aviso(resumen, maximo=4):
    """Texto de la notificación: los arreglos que el autor publicó y Luna dejó pendientes para meter."""
    p = resumen["pendientes"]
    lineas = [f"Norbanner {resumen['version']} del autor trae {len(p)} arreglo(s) para el Norbanner de Luna:"]
    lineas += [f"• {t['punto'][:90]}" for t in p[:maximo]]
    if len(p) > maximo:
        lineas.append(f"+{len(p) - maximo} más (norbanner_novedades.txt)")
    lineas.append(f"Diseño dejado fuera: {resumen['diseno']}. Quedan pendientes para meter en el código de Luna.")
    return "\n".join(lineas)


def notificar(texto, titulo):
    from . import centinela
    centinela.notificar(texto, titulo)


def _escribir_en_moon(cfg, log, aviso, ahora, est, nueva, preparar=None):
    """2026-12-21, usuario: "que lea el código de las actualizaciones y las escriba en Moon". Ollama revisa y escribe en una copia,
    la compila y avisa. Se instala cuando el usuario lo pide: Moon no cambia solo."""
    from . import moon_actualizar, nucleo
    from .herramientas import norbanner_adaptar

    def turno():
        norbanner_adaptar._esperar_sin_juego(cfg, log)
        return nucleo.turno_ollama(timeout=3600)
    ficha = moon_actualizar._turno.set(turno)
    try:
        r = (preparar or moon_actualizar.dejar_lista)(cfg, nueva, log)
        error = None if r["compila"] else moon_actualizar.texto(r)
    except Exception as e:  # noqa: BLE001 - Moon sigue igual
        r, error = None, f"{type(e).__name__}: {e}"
    finally:
        moon_actualizar._turno.reset(ficha)
    if error:
        log(f"moon: no quedó lista la {nueva}: {error[:300]}")
        avisar = (est.get("fallo") or {}).get("version") != nueva
        est["fallo"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "error": error[:500]}
        guardar_estado(est)
        if avisar and aviso:
            aviso(f"El autor publicó la {nueva}, pero no la pude escribir completa en Moon. Tu Moon sigue igual.\n{error[:200]}", TITULO_ERROR)
        return "fallo"
    est.pop("fallo", None)
    est["ultima"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "lista": True}
    guardar_estado(est)
    completo = moon_actualizar.texto(r) + "\n\nQué trae:\n" + "\n".join(f"• {t}" for t in r["trae"])
    (_carpeta() / NOVEDADES).write_text(completo + "\n", encoding="utf-8")
    log(f"moon: la {nueva} quedó escrita y compilada; falta tu «sí»")
    if aviso:
        aviso(f"Ya escribí en Moon lo nuevo del autor ({nueva}) y compila"
              + (f"; hay {len(r['avisos'])} cosa(s) que debes ver" if r["avisos"] else "")
              + ". Para instalarlo dime «actualiza norbanner».", TITULO_NUEVA)
    return "lista"


def revisar(cfg, log=print, aviso=notificar, ahora=None, tomar=None, meter=None, preparar=None):
    """Una revisión. Devuelve 'al_dia' | 'pendientes' | 'tomados' | 'sin_arreglos' | 'fallo' | 'esperando'."""
    from .herramientas import norbanner, norbanner_luna, norbanner_update as nu, sistema
    tomar = tomar or norbanner_luna.detectar
    ahora = ahora or datetime.now()
    est = leer_estado()
    est["ultima_revision"] = ahora.isoformat(timespec="seconds")
    if not norbanner.instalado():
        guardar_estado(est)
        return "al_dia"
    if not nu.CARGO.is_file():
        # 2026-12-20: en una PC sin Rust cada intento fallaba ("no pude instalar 0.2.12") y se reintentaba a diario.
        # Sin compilador no se puede poner el parche de Luna a otra versión: se queda el Norbanner de Luna que hay.
        if not est.get("sin_compilador"):
            log("norbanner: no hay Rust (cargo) en esta PC; me quedo con el Norbanner de Luna instalado.")
        est["sin_compilador"] = True
        guardar_estado(est)
        return "al_dia"
    revisada, nueva = norbanner_luna.leer_estado()["revisada"], nu.ultima()
    if norbanner._v(nueva) <= norbanner._v(revisada):
        guardar_estado(est)
        return "al_dia"
    fallo = est.get("fallo") or {}
    if fallo.get("version") == nueva and ahora < datetime.fromisoformat(fallo["fecha"]) + timedelta(days=1):
        guardar_estado(est)
        return "esperando"
    args = {"version": nueva}
    if cfg.get("norbanner_ia", {}).get("diseno_autor"):
        log(f"moon: el autor publicó {nueva}; reviso su código y lo escribo en Moon")
        return _escribir_en_moon(cfg, log, aviso, ahora, est, nueva, preparar)
    log(f"norbanner: el autor publicó {nueva} (revisado hasta {revisada}); busco sus arreglos")
    try:
        texto, resumen = tomar(cfg, log)
        prev = None  # 2026-12-16: Luna solo detecta; el código lo mete Claude (norbanner_luna.meter)
    except Exception as e:  # noqa: BLE001
        sistema.bitacora("actualizar_norbanner", "falló", args, None, str(e), origen="norbanner_auto")
        log(f"norbanner: no pude tomar los arreglos de {nueva}: {e}")
        avisar = fallo.get("version") != nueva
        est["fallo"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "error": str(e)[:500]}
        guardar_estado(est)
        if avisar and aviso:
            aviso(f"El autor publicó Norbanner {nueva}, pero no pude meter sus arreglos; tu Norbanner de Luna "
                  f"sigue igual.\n{str(e)[:200]}", TITULO_ERROR)
        return "fallo"
    est.pop("fallo", None)
    pendientes = (resumen or {}).get("pendientes", [])
    if resumen:
        (_carpeta() / NOVEDADES).write_text(norbanner_luna.novedades_texto(resumen) + "\n", encoding="utf-8")
    sistema.bitacora("actualizar_norbanner", "revisado", args, prev, texto, origen="norbanner_auto")
    est["ultima"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "pendientes": len(pendientes)}
    guardar_estado(est)
    log("norbanner: " + texto[:300])
    if pendientes and cfg.get("norbanner_ia", {}).get("meter_sola"):
        return _meter_sola(cfg, log, aviso, meter, args)
    if pendientes and aviso:
        aviso(resumen_aviso(resumen), TITULO_OK)
    return "pendientes" if pendientes else "sin_arreglos"


def _meter_sola(cfg, log, aviso, meter, args):
    """2026-12-16, usuario: "Luna debe leer el código sin tu ayuda porque no todas las computadoras tienen Claude".
    Luna elige el código de cada arreglo (con los filtros de norbanner_luna.elegir_local) y lo mete con los
    candados: compila por arreglo, prueba de humo, deshacer. Lo que no separa con seguridad queda pendiente."""
    from .herramientas import norbanner_luna, sistema
    meter = meter or norbanner_luna.tomar_solo
    try:
        texto, prev, resumen = meter(cfg, log)
    except Exception as e:  # noqa: BLE001 - p. ej. se cerró en la prueba de humo: ya se deshizo solo
        sistema.bitacora("actualizar_norbanner", "falló", args, None, str(e), origen="norbanner_auto")
        if aviso:
            aviso(f"Luna intentó meter los arreglos del autor pero algo falló y lo regresó como estaba.\n"
                  f"{str(e)[:200]}", TITULO_ERROR)
        return "fallo"
    sistema.bitacora("actualizar_norbanner", "aplicado" if prev else "revisado", args, prev, texto,
                     origen="norbanner_auto")
    if prev:
        sistema.anotar("actualizar_norbanner", args, prev, texto)  # para `ia deshacer`
    (_carpeta() / NOVEDADES).write_text(norbanner_luna.novedades_texto(resumen) + "\n", encoding="utf-8")
    log("norbanner: " + texto[:300])
    tomados, quedan = resumen.get("tomados", []), resumen.get("no_entraron", [])
    if aviso and (tomados or quedan):
        lineas = [f"Luna metió {len(tomados)} arreglo(s) del autor en tu Norbanner:"] if tomados else \
                 ["Luna revisó los arreglos del autor, pero no pudo separarlos con seguridad:"]
        lineas += [f"• {t['punto'][:90]}" for t in tomados[:4]]
        no_conv = [q for q in quedan if q["por"].startswith("no le conviene")]
        if no_conv:
            lineas.append(f"No le convenían a esta PC: {len(no_conv)} ({no_conv[0]['por'][22:80]}).")
        if len(quedan) > len(no_conv):
            lineas.append(f"Quedan pendientes {len(quedan) - len(no_conv)} (no se separaban limpio del diseño).")
        aviso("\n".join(lineas), TITULO_OK)
    return "tomados" if tomados else "pendientes"


# ---------------- Enganche con la vigía ----------------

_hilo = {"t": None, "hilo": None}


def toca_revisar(cfg, ahora=None):
    """2026-12-16, usuario: "que las actualizaciones se generen cada mes". Cuenta desde la última revisión GUARDADA
    (norbanner_auto.json), así un reinicio no adelanta la revisión."""
    ahora = ahora or datetime.now()
    est = leer_estado()
    ultima = est.get("ultima_revision")
    if not ultima:
        return True
    dias = 1 if est.get("fallo") else cfg.get("vigia", {}).get("norbanner_auto_dias", 30)  # si falló: al otro día
    try:
        return ahora - datetime.fromisoformat(ultima) >= timedelta(days=dias)
    except ValueError:
        return True


def tick(cfg, juego_en_curso, log):
    v = cfg.get("vigia", {})
    if not v.get("norbanner_auto", True) or juego_en_curso:
        return  # jugando o en stream no se compila (tarda minutos y usa todo el procesador)
    ahora = time.monotonic()
    if _hilo["t"] is None:  # primera vuelta: 10 min de gracia para no cargar el inicio de sesión
        _hilo["t"] = ahora - 3600 + 600
    h = _hilo["hilo"]
    if (h and h.is_alive()) or ahora - _hilo["t"] < 3600:  # se mira la fecha a lo más cada hora
        return
    _hilo["t"] = ahora
    if not toca_revisar(cfg):
        return

    def trabajo():
        try:
            revisar(cfg, log)
        except Exception as ex:  # noqa: BLE001 - sin internet, GitHub caído, etc.: se reintenta en la próxima vuelta
            log(f"norbanner_auto falló: {type(ex).__name__}: {ex}")

    _hilo["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _hilo["hilo"].start()
