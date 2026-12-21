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
TITULO_NUEVA = "Norbanner de Luna: versión nueva"
TITULO_MEJORAS = "Norbanner: lo nuevo del diseño que se puede mejorar"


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


def _version_completa(cfg, log, aviso, ahora, est, revisada, nueva, args, instalar=None, mejorar=None):
    """2026-12-16, usuario: "que el diseño entre, pero copiando el código para no afectar el parche y que sea
    modificable" (eligió: dentro, ya encendido). La versión del autor entra COMPLETA y encima se vuelven a poner
    los parches de Luna (norbanner_adaptar los adapta si ya no caben; el compilador y la prueba de humo deciden;
    si truena, regresa sola a la de antes). Al final, la notificación con lo nuevo."""
    from .herramientas import norbanner_luna, norbanner_update as nu, sistema
    instalar = instalar or nu.actualizar
    try:
        texto, prev = instalar(cfg, nueva)
    except Exception as e:  # noqa: BLE001 - lo instalado sigue igual (o ya se regresó solo)
        sistema.bitacora("actualizar_norbanner", "falló", args, None, str(e), origen="norbanner_auto")
        log(f"norbanner: no pude instalar {nueva}: {e}")
        avisar = (est.get("fallo") or {}).get("version") != nueva
        est["fallo"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "error": str(e)[:500]}
        guardar_estado(est)
        if avisar and aviso:
            aviso(f"El autor publicó Norbanner {nueva}, pero no se pudo instalar con los parches de Luna; tu "
                  f"Norbanner sigue igual.\n{str(e)[:200]}", TITULO_ERROR)
        return "fallo"
    est.pop("fallo", None)
    sistema.bitacora("actualizar_norbanner", "aplicado", args, prev, texto, origen="norbanner_auto")
    sistema.anotar("actualizar_norbanner", args, prev, texto)  # para `ia deshacer`
    try:
        notas = [p for _, p in norbanner_luna._notas(revisada, nueva)]
    except Exception:  # noqa: BLE001 - sin notas, igual quedó instalada
        notas = []
    try:  # "que Luna te diga qué es lo nuevo del diseño, qué se puede mejorar y cómo" (2026-12-16)
        mejoras = (mejorar or norbanner_luna.mejoras_diseno)(cfg, revisada, nueva, log=log)
    except Exception as e:  # noqa: BLE001 - ya quedó instalada; sin sugerencias no se deshace nada
        log(f"norbanner: no pude preparar las mejoras de diseño: {e}")
        mejoras = []
    (_carpeta() / NOVEDADES).write_text(f"Norbanner {revisada} → {nueva} (diseño del autor + parches de Luna)\n\n"
                                        + "\n".join(f"• {n}" for n in notas) + "\n\n"
                                        + norbanner_luna.mejoras_texto(mejoras) + f"\n\n{texto}\n", encoding="utf-8")
    nl = norbanner_luna.leer_estado()  # el código de Luna ya es el de esta versión: nada queda pendiente
    nl.update(revisada=nueva, base_autor=nueva, pendientes=[])
    norbanner_luna.guardar_estado(nl)
    est["ultima"] = {"version": nueva, "fecha": ahora.isoformat(timespec="seconds"), "completa": True}
    guardar_estado(est)
    log("norbanner: " + texto[:300])
    if aviso:
        lineas = [f"Tu Norbanner ya es la {nueva}, con lo nuevo del autor y los parches de Luna:"]
        lineas += [f"• {n[:90]}" for n in notas[:3]]
        if len(notas) > 3:
            lineas.append(f"+{len(notas) - 3} más.")
        aviso("\n".join(lineas), TITULO_NUEVA)
        if mejoras:  # segundo aviso: lo que Luna sugiere mejorar del diseño nuevo, y cómo pedírselo
            aviso("\n".join(f"• {m['mejora'][:80]} → {m['como'][:80]}" for m in mejoras[:3])
                  + "\nTodo en norbanner_novedades.txt", TITULO_MEJORAS)
    return "instalada"


def revisar(cfg, log=print, aviso=notificar, ahora=None, tomar=None, meter=None, instalar=None, mejorar=None):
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
        log(f"norbanner: el autor publicó {nueva}; la instalo completa con los parches de Luna encima")
        return _version_completa(cfg, log, aviso, ahora, est, revisada, nueva, args, instalar, mejorar)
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
