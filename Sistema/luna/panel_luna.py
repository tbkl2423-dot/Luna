"""Luna System (2026-12-15): el panel de Ajustes de Norbanner, parchado, trabaja con Luna.

Pedidos del usuario:
  - "la página de rendimiento de Norbanner la debe usar Luna para que se ajusten sus configuraciones y también
    poder diseñar el escritorio" → rendimiento en ambos sentidos + página "Luna" en el panel (plan → Aplicar).
  - "como Luna tiene sensores y registros, que use un sistema de rendimiento AUTOMÁTICO; esos sistemas deben
    adaptarse a Luna" → modo automático (encendido de fábrica): Luna elige el perfil con sus sensores.

Rendimiento automático: desde el 2026-12-22 lo decide Ollama según las apps abiertas y las estadísticas, una vez por
situación (rendimiento_ollama.py). Mientras no ha decidido, o sin Ollama, valen estas reglas:
  - juego o stream abiertos (los detecta la vigía)            → "max"
  - carga alta sostenida (CPU o GPU, promedio de ~1 min)       → "max"
  - temperatura alta sin juego (CPU ≥ 90 °C o GPU ≥ 85 °C)     → "balanced" (menos efectos, menos calor)
  - uso normal                                                  → tu perfil base (el último que elegiste a mano)
  Un cambio solo se aplica si la decisión se sostiene ESTABLE_S segundos (sin parpadeos), se anota en la bitácora
  (registro) y Norbanner lo relee sin reiniciarse. El plan de energía de Windows va con el perfil
  (max = Máximo rendimiento; los demás = tu plan normal), salvo en juego/stream, que ya lo maneja la vigía.
Si eliges un perfil a mano en la página Rendimiento, ése pasa a ser tu perfil base.
Con el automático apagado: sincronización simple en ambos sentidos (perfil ↔ plan de energía).

Página "Luna" del panel (luna.rs llama a `python -m luna panel-luna ...`):
  plan <petición>  → Luna arma el plan (validado y revisado por el verificador) SIN aplicar nada; lo guarda.
  aplicar <id>     → el usuario le dio Aplicar: se vuelve a validar y se aplica (historial y deshacer normales).
  estado | auto on|off
La última línea de salida empieza con MARCA y trae la respuesta en JSON.
"""
import json
import re
import secrets
import time
from collections import deque
from datetime import datetime
from pathlib import Path

MARCA = "@@LUNA@@"
PERFILES = ("max", "balanced", "visual")
NOMBRES = {"max": "Rendimiento máximo", "balanced": "Equilibrado", "visual": "Visual"}
PERFIL_A_PLAN = {"max": "juego", "balanced": "normal", "visual": "normal"}
CARGA_ALTA = 75  # % de CPU o GPU (promedio)
CPU_CALIENTE, GPU_CALIENTE = 90, 85  # °C
ESTABLE_S = 30
VENTANA = 12  # lecturas que se promedian (la vigía da una cada ~5 s: ~1 min)
CADUCA_S = 15 * 60  # un plan del panel sin aplicar caduca

REPOSO, REPOSO_PICO = 10, 40  # % promedio y pico máximo de carga para considerar la PC "sin hacer nada"
REPOSO_LECTURAS = 40  # ~10 min con la vigía cada 15 s
PLANES = {"juego": "Máximo rendimiento", "normal": "Equilibrado", "ahorro": "Economizador", "otro": "otro plan"}

_cargas = deque(maxlen=VENTANA)
_largas = deque(maxlen=REPOSO_LECTURAS)
_candidato = {"perfil": None, "desde": 0.0}
_plan_candidato = {"plan": None, "desde": 0.0}


def _carpeta():
    from .herramientas import diseno
    return diseno.CARPETA


def _ruta_estado():
    return _carpeta() / "rendimiento_luna.json"


def _ruta_pendiente():
    return _carpeta() / "panel_pendiente.json"


def leer_estado():
    try:
        return json.loads(_ruta_estado().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"automatico": True, "perfil_base": "balanced"}


def guardar_estado(est):
    _ruta_estado().parent.mkdir(parents=True, exist_ok=True)
    _ruta_estado().write_text(json.dumps(est, ensure_ascii=False, indent=2), encoding="utf-8")


def perfil_norbanner():
    from .herramientas import norbanner
    try:
        p = norbanner.leer().get("appearance", {}).get("performance", "balanced")
    except (OSError, ValueError):
        return None
    return p if p in PERFILES else "balanced"


def modo_plan(cfg):
    """'juego' (Máximo rendimiento), 'normal' o 'otro', según el plan de energía activo."""
    from .herramientas import optimizacion
    c = cfg["acciones"]["perfil_juego"]
    guid = (optimizacion.plan_activo() or "").lower()
    if guid == c["plan_juego"].lower():
        return "juego"
    if guid == c["plan_normal"].lower():
        return "normal"
    return "ahorro" if guid == (c.get("plan_ahorro") or "").lower() else "otro"


def decidir_plan(lectura, perfil, largas):
    """El plan de energía de Windows con el automático (2026-12-16, "si la computadora no esta recibiendo trabajos
    fuertes su uso de energia debe ser bajo o equilibrado"). None = no tocarlo (juego/stream: lo maneja la vigía).
    largas = cargas de los últimos ~10 min."""
    if lectura.get("juego") or lectura.get("stream"):
        return None
    if perfil == "max":
        return "juego"
    serie = list(largas)
    if len(serie) >= REPOSO_LECTURAS and sum(serie) / len(serie) < REPOSO and max(serie) < REPOSO_PICO:
        return "ahorro"
    return "normal"


def decidir(lectura, perfil_base, cargas=None):
    """(perfil, motivo) con los sensores. lectura: juego, stream, cpu_pct, gpu_pct, cpu_c, gpu_c (None = sin dato).
    cargas = lecturas recientes de max(CPU, GPU) % para el promedio (registro de ~1 min)."""
    if lectura.get("juego") or lectura.get("stream"):
        return "max", f"{'juego' if lectura.get('juego') else 'stream'} abierto ({lectura.get('juego') or lectura.get('stream')})"
    serie = list(cargas) if cargas else [max(lectura.get("cpu_pct") or 0, lectura.get("gpu_pct") or 0)]
    promedio = sum(serie) / len(serie)
    if len(serie) >= 3 and promedio >= CARGA_ALTA:
        return "max", f"carga alta sostenida ({promedio:.0f} %)"
    if (lectura.get("cpu_c") or 0) >= CPU_CALIENTE or (lectura.get("gpu_c") or 0) >= GPU_CALIENTE:
        return "balanced", f"temperatura alta (CPU {lectura.get('cpu_c')} °C, GPU {lectura.get('gpu_c')} °C)"
    return perfil_base, "uso normal"


def _quien_carga():
    """El programa que más procesador usa ahora, o None. Tarda ~1 s: solo se llama cuando hubo un cambio."""
    from . import sensores
    try:
        p = sensores.procesos(1)[1]
    except Exception as e:  # noqa: BLE001 - explicar no puede impedir el cambio
        from . import autoreparar
        autoreparar.anotar(e)
        return None
    return p[0] if p and p[0]["cpu_pct"] >= 5 else None


def explicar(s, antes, escritorio=None):
    """Por qué cambió AHORA, con lo medido en este momento (2026-12-27, usuario: "luna debe decir por qué hace esos cambios").
    s y antes = situaciones de rendimiento_ollama; antes = la del cambio anterior."""
    partes = []
    if antes:
        for clave, que in (("juego", "juego"), ("stream", "programa de transmitir")):
            if s[clave] != antes.get(clave):
                partes.append(f"abriste un {que} ({s[clave]})" if s[clave] else f"cerraste el {que} ({antes[clave]})")
        if s["carga"] != antes["carga"]:
            niveles = ("baja", "media", "alta")
            sube = niveles.index(s["carga"]) > niveles.index(antes["carga"])
            partes.append(f"la carga {'subió' if sube else 'bajó'} de {antes['carga']} a {s['carga']}")
        if s["caliente"] != antes["caliente"]:
            partes.append("la PC se calentó" if s["caliente"] else "la PC ya se enfrió")
        for que, apps in (("abriste", set(s["apps"]) - set(antes["apps"])), ("cerraste", set(antes["apps"]) - set(s["apps"]))):
            if apps:
                partes.append(f"{que} {', '.join(sorted(apps)[:3])}")
    partes.append(f"CPU o GPU al {s['promedio']} % de promedio")
    if quien := _quien_carga():
        partes.append(f"el programa que más procesador usa es {quien['nombre']} ({quien['cpu_pct']:.0f} %)")
    if s.get("escritorio"):
        partes.append(f"el escritorio {escritorio or 'actual'} pide {NOMBRES[s['escritorio']]}")
    return "; ".join(partes)


def _porque_plan(quiere, hoy):
    if quiere == "juego":
        return "va junto con el perfil Rendimiento máximo"
    if quiere == "ahorro":
        return "la PC lleva unos 10 minutos casi sin uso"
    return "la PC volvió a tener uso" if hoy == "ahorro" else "el perfil ya no es Rendimiento máximo"


def poner_perfil(perfil):
    from .herramientas import norbanner
    d = norbanner.leer()
    d.setdefault("appearance", {})["performance"] = perfil
    norbanner.recargar(d)


def _poner_plan(cfg, modo, origen, al_cambiar_plan):
    from . import herramientas
    herramientas.ejecutar(cfg, {}, {"herramienta": "plan_energia", "args": {"modo": modo}}, origen=origen)
    if al_cambiar_plan is not None:
        al_cambiar_plan(cfg["acciones"]["perfil_juego"][f"plan_{modo}"])


def tick(cfg, lectura, avisar=print, ahora=None, *, al_cambiar_plan=None):
    """Una vuelta de la vigía. Devuelve el texto de lo que cambió, o None."""
    from .herramientas import norbanner, sistema
    if not norbanner.RUTA.is_file():
        return None
    from . import luces
    if luces.escritorio_limpio():  # Limpio ya dejó plan, ventiladores y pantalla en bajo
        return None
    ahora = time.monotonic() if ahora is None else ahora
    est = leer_estado()
    perfil = perfil_norbanner()
    if perfil is None:
        return None
    from . import cerebro, escritorio_uso, rendimiento_ollama
    escritorio, propios = escritorio_uso.ajustes_puestos()  # lo que el usuario le puso a este escritorio en Construir
    texto = None
    caso = None  # la situación que ve Ollama: apps abiertas, juego, stream, carga y temperatura
    if est.get("automatico", True) and cerebro.activo(cfg):
        caso = rendimiento_ollama.situacion(lectura, _cargas, rendimiento_ollama.apps_abiertas(), propios.get("rendimiento"))
    if est.get("visto") and perfil != est["visto"]:
        # Lo cambiaste tú (página Rendimiento del panel): ése es tu perfil base.
        est["perfil_base"] = perfil
        if caso:  # Ollama lo aprende para cuando estés en lo mismo
            rendimiento_ollama.elegido_por_usuario(*caso, perfil)
        texto = f"Elegiste {NOMBRES[perfil]} en el panel."
        if not (lectura.get("juego") or lectura.get("stream")):
            plan = PERFIL_A_PLAN[perfil]
            if modo_plan(cfg) != plan:
                _poner_plan(cfg, plan, "Luna System (perfil elegido)", al_cambiar_plan)
                texto += f" Puse el plan de energía {plan}."
        sistema.bitacora("rendimiento", "aplicado", {"perfil": perfil, "por": "usuario"}, None, texto, "Luna System")
        _candidato.update(perfil=None, desde=0.0)
    elif est.get("automatico", True):
        carga = max(lectura.get("cpu_pct") or 0, lectura.get("gpu_pct") or 0)
        _cargas.append(carga)
        _largas.append(carga)
        quiere, motivo = decidir(lectura, propios.get("rendimiento") or est.get("perfil_base", "balanced"), _cargas)
        if caso:
            quiere, motivo = rendimiento_ollama.decidir(cfg, *caso, ahora, avisar) or (quiere, motivo)
        if quiere == perfil:
            _candidato.update(perfil=None, desde=0.0)
        elif _candidato["perfil"] != quiere:
            _candidato.update(perfil=quiere, desde=ahora)
        elif ahora - _candidato["desde"] >= ESTABLE_S:
            poner_perfil(quiere)
            texto = f"Rendimiento automático: {NOMBRES[perfil]} → {NOMBRES[quiere]} ({motivo})."
            s = caso[1] if caso else rendimiento_ollama.situacion(lectura, _cargas, [], propios.get("rendimiento"))[1]
            porque = explicar(s, est.get("situacion"), escritorio)
            texto += f" Por qué ahora: {porque}."
            est["situacion"] = {k: s[k] for k in ("juego", "stream", "carga", "caliente", "apps")}
            est["ultimo_cambio"] = f"{datetime.now():%d/%m %H:%M}, {texto}"
            sistema.bitacora("rendimiento", "aplicado", {"perfil": quiere, "antes": perfil, "motivo": motivo, "porque": porque},
                             None, texto, "Luna System (automático)")
            perfil = quiere
            _candidato.update(perfil=None, desde=0.0)
        # El plan de energía va por su lado: Equilibrado normalmente, Economizador tras ~10 min casi sin uso,
        # Máximo rendimiento solo con trabajo fuerte. Salir del ahorro es inmediato (vuelves a usar la PC).
        plan_quiere = decidir_plan(lectura, perfil, _largas)
        plan_hoy = modo_plan(cfg)
        if plan_quiere is None or plan_quiere == plan_hoy:
            _plan_candidato.update(plan=None, desde=0.0)
        elif _plan_candidato["plan"] != plan_quiere:
            _plan_candidato.update(plan=plan_quiere, desde=ahora)
        if (plan_quiere and plan_quiere != plan_hoy and _plan_candidato["plan"] == plan_quiere
                and (plan_hoy == "ahorro" or ahora - _plan_candidato["desde"] >= ESTABLE_S)):
            _poner_plan(cfg, plan_quiere, "Luna System (automático)", al_cambiar_plan)
            aviso = f"Plan de energía: {PLANES[plan_hoy]} → {PLANES[plan_quiere]}, porque {_porque_plan(plan_quiere, plan_hoy)}."
            sistema.bitacora("energia", "aplicado", {"plan": plan_quiere, "antes": plan_hoy}, None, aviso,
                             "Luna System (automático)")
            texto = f"{texto} {aviso}" if texto else aviso
            _plan_candidato.update(plan=None, desde=0.0)
    else:
        # Sin automático: si Luna (u otro) cambió el plan de energía, el perfil lo sigue.
        plan = modo_plan(cfg)
        if est.get("plan") and plan != est["plan"] and plan != "otro":
            quiere = "max" if plan == "juego" else est.get("perfil_base", "balanced")
            if quiere != perfil:
                poner_perfil(quiere)
                texto = f"Cambió el plan de energía a {plan}: Norbanner pasa a {NOMBRES[quiere]}."
                perfil = quiere
        est["plan"] = plan
    # Ventiladores: siempre según lo que haces (aunque el rendimiento automático esté apagado).
    aviso = _ventiladores(est, lectura, perfil, modo_plan(cfg), ahora, propios.get("ventiladores"))
    if aviso:
        texto = f"{texto} {aviso}" if texto else aviso
    est["visto"] = perfil
    guardar_estado(est)
    if texto:
        avisar(texto)
    return texto


_fan_candidato = {"perfil": None, "desde": 0.0}
_fan_config = {"visto": float("-inf")}


def _fanctrl_corriendo():
    import subprocess
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq FanControl.exe", "/NH"], capture_output=True)
    return r.returncode == 0 and b"fancontrol.exe" in r.stdout.lower()


def _completar_ventiladores(est, ahora):
    """2026-12-22, otra PC: FanControl guardó su configuración al terminar su asistente, después de instalar Luna, y los
    ventiladores se quedaron sin perfiles para siempre. Se intenta cada minuto; cada motivo se dice una vez."""
    from . import centinela, ventiladores
    from .herramientas import sistema
    if ahora - _fan_config["visto"] < 60:
        return None
    _fan_config["visto"] = ahora
    if not ventiladores.BASE.is_file() and not _fanctrl_corriendo():
        return None
    try:
        texto = f"Ventiladores: {ventiladores.configurar(abrir=False)}."
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        motivo = str(e)
        if motivo == est.get("ventiladores_espera"):
            return None
        est["ventiladores_espera"] = motivo
        if not ventiladores.BASE.is_file():
            centinela.notificar("Termina el asistente de FanControl y Luna configura tus ventiladores sola.",
                                "Luna: ventiladores")
        return f"Ventiladores sin configurar todavía: {motivo}"
    for clave in ("ventiladores_espera", "ventiladores_falla", "ventiladores"):
        est.pop(clave, None)
    sistema.bitacora("ventiladores", "aplicado", {"configurar": True}, None, texto, "Luna System (automático)")
    return texto


def _ventiladores(est, lectura, perfil, plan, ahora, propio=None):
    """Ventiladores (2026-12-16, "la velocidad de los ventiladores que la determine luna"): Juego al instante con
    juego/stream o trabajo fuerte; Silencio con el Economizador; Normal el resto (30 s estable). Solo si FanControl
    corre y las tareas de Luna existen. Devuelve el aviso o None."""
    from . import ventiladores
    from .herramientas import sistema
    if not ventiladores.EXE.is_file() or est.get("ventiladores_fijo"):  # fijo: lo pediste tú (herramienta)
        return None
    if ventiladores.pendiente():
        return _completar_ventiladores(est, ahora)
    quiere = ventiladores.decidir(lectura, perfil, plan)
    if propio and not (lectura.get("juego") or lectura.get("stream")):  # todas las curvas suben si algo se calienta
        quiere = propio
    if quiere == est.get("ventiladores") or quiere == est.get("ventiladores_falla"):
        _fan_candidato.update(perfil=None, desde=0.0)
        return None
    if _fan_candidato["perfil"] != quiere:
        _fan_candidato.update(perfil=quiere, desde=ahora)
    if quiere != "juego" and ahora - _fan_candidato["desde"] < ESTABLE_S:
        return None
    if not _fanctrl_corriendo():
        return None
    try:
        aviso = ventiladores.cambiar(quiere)
    except (RuntimeError, OSError) as e:
        est["ventiladores_falla"] = quiere  # avisa una vez, no cada vuelta
        return f"No pude cambiar los ventiladores: {e}"
    antes = est.get("ventiladores")
    est["ventiladores"] = quiere
    est.pop("ventiladores_falla", None)
    _fan_candidato.update(perfil=None, desde=0.0)
    sistema.bitacora("ventiladores", "aplicado", {"perfil": quiere, "antes": antes}, None, aviso,
                     "Luna System (automático)")
    return aviso


def _quien_decide(cfg, est):
    from . import cerebro, rendimiento_ollama
    ultimo = f" Último cambio: {est['ultimo_cambio']}" if est.get("ultimo_cambio") else ""
    if not cerebro.activo(cfg):
        return ("Automático: Luna lo ajusta con sus sensores (juego, carga, temperatura): Equilibrado en uso normal, "
                "Economizador tras ~10 min sin uso, Máximo rendimiento con juego o trabajo fuerte; tu perfil base es "
                f"{NOMBRES[est.get('perfil_base', 'balanced')]}.{ultimo}")
    x = rendimiento_ollama.ultima()
    return ("Automático: Ollama lo decide según las apps que abres y las estadísticas de la PC."
            + (ultimo or (f" Su última decisión: {NOMBRES[x['perfil']]} ({x['motivo']})." if x else "")))


def estado(cfg):
    est = leer_estado()
    perfil = perfil_norbanner() or "balanced"
    plan = modo_plan(cfg)
    auto = est.get("automatico", True)
    texto = (f"Perfil {NOMBRES[perfil]} · plan de energía {PLANES[plan]}. "
             + (_quien_decide(cfg, est) if auto else "Automático apagado: sincronización simple."))
    from . import motor
    m = motor.linea(cfg)
    return {"perfil": perfil, "plan": plan, "automatico": auto, "motor": m, "texto": f"{texto} {m}"}


# ---------------- Página "Luna" del panel: plan → Aplicar ----------------

class _Capturado(Exception):
    pass


def _acciones_para_mostrar(plan):
    from . import herramientas
    salida = []
    for a in plan.get("acciones", []):
        h = herramientas.HERRAMIENTAS.get(a.get("herramienta"), {})
        salida.append({"herramienta": a.get("herramienta"), "args": a.get("args") or {},
                       "descripcion": h.get("descripcion", ""), "revertir": h.get("revertir", "")})
    return salida


def planear(cfg, peticion):
    from . import chat_registros, prueba_entorno, prueba_escritorios, prueba_musica, prueba_stream

    from . import cerebro
    diagnostico = None if cerebro.activo(cfg) else (prueba_entorno.atajo(peticion, cfg) or prueba_escritorios.atajo(peticion, cfg)
                   or prueba_musica.atajo(peticion) or prueba_stream.atajo(peticion, cfg))
    respuesta = {"tipo": "respuesta", "texto": diagnostico} if diagnostico else _planear(cfg, peticion)
    texto = respuesta.get("texto") or respuesta.get("explicacion") or ""
    if texto:
        try:
            chat_registros.anexar_luna(chat_registros.carpeta_compartida() / "panel-Luna.txt", peticion, texto)
        except (OSError, TimeoutError):
            pass
    return respuesta


def _planear(cfg, peticion):
    """Corre la petición como siempre, pero en el primer '¿Ejecutar esta acción?' se detiene: nada se aplica."""
    from . import dominios
    from .agentes import windows
    from .cadena import atender
    windows._ctx.pop("entregando", None)
    capturado = {}

    def confirmar(*_):
        capturado["plan"] = windows._ctx.get("entregando")
        capturado["solo"] = windows._ctx.get("solo")
        raise _Capturado

    try:
        r = atender(peticion, cfg, confirmar)
    except _Capturado:
        plan = capturado.get("plan")
        if not plan or not plan.get("acciones"):
            return {"tipo": "respuesta", "texto": "Esto necesita confirmarse paso a paso: pídeselo a Luna en la terminal."}
        pendiente = {"id": secrets.token_hex(8), "peticion": peticion, "dominio": dominios.clasificar(peticion) or "diseno",
                     "plan": plan, "solo": list(capturado["solo"]) if capturado.get("solo") else None,
                     "hora": time.time()}
        _ruta_pendiente().parent.mkdir(parents=True, exist_ok=True)
        _ruta_pendiente().write_text(json.dumps(pendiente, ensure_ascii=False), encoding="utf-8")
        return {"tipo": "plan", "id": pendiente["id"], "explicacion": plan.get("explicacion", ""),
                "acciones": _acciones_para_mostrar(plan)}
    texto = r.get("respuesta", "")
    if not r.get("aprobado") and r.get("intentos"):
        texto = "El verificador no aprobó la propuesta. No se aplicó nada.\n" + texto
    return {"tipo": "respuesta", "texto": texto}


def aplicar(cfg, ident):
    from . import nucleo
    from .agentes import windows
    try:
        p = json.loads(_ruta_pendiente().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        p = None
    if not p or not isinstance(ident, str) or p.get("id") != ident:
        return {"tipo": "error", "texto": "Ese plan ya no existe: vuelve a preguntarle a Luna."}
    if time.time() - p.get("hora", 0) > CADUCA_S:
        return {"tipo": "error", "texto": "Ese plan caducó (más de 15 minutos): vuelve a preguntarle a Luna."}
    _ruta_pendiente().unlink(missing_ok=True)  # un plan se aplica una sola vez
    with nucleo.turno_ollama():
        windows._ctx.clear()
        windows._ctx.update(windows.preparar(p["peticion"], cfg, p["dominio"]))
        if p.get("solo"):
            windows._ctx["solo"] = tuple(p["solo"])
        respuesta = json.dumps(p["plan"], ensure_ascii=False)
        error = windows.validar(respuesta, cfg)  # se vuelve a validar con el estado de AHORA
        if error:
            return {"tipo": "error", "texto": f"No lo apliqué: {error}"}
        texto = windows.entregar(respuesta, cfg, lambda *_: True, origen="Luna System (panel)")
    return {"tipo": "aplicado", "texto": texto}


def luces_panel(args):
    """Tarjeta Luces del panel (2026-12-16, "agrega la configuracion de luces en el panel de luna"). Son los botones y
    deslizadores del usuario: se aplican directo, sin IA.
      luces                      -> estado
      luces modo diseno|espejo|vivo|pantalla|apagar|soltar
      luces modo fijo #RRGGBB
      luces modo efecto [cuál]
      luces ajustes {"silencio": 8, ...}
      luces estilos [mas]        -> los que Ollama pensó para el fondo, por partes
      luces combinar {parte: luz}"""
    from . import luces
    if args[:1] in (["estilos"], ["combinar"]):
        from .herramientas import estilos
        try:
            if args[0] == "combinar" and len(args) == 2:
                estilos.combinar(json.loads(args[1]))
            elif args == ["estilos", "mas"]:
                from . import nucleo
                return estilos.generar_luces(nucleo.cargar_config())
        except (OSError, ValueError, RuntimeError) as error:
            return {"tipo": "error", "texto": str(error)}
        return estilos.ver_luces()
    texto = ""
    if args[:1] == ["modo"] and len(args) >= 2:
        modo = args[1]
        if modo == "soltar":
            texto = luces.detener()
        elif modo == "fijo" and len(args) == 3:
            luces.guardar_ajustes({"color": args[2]})
            texto = luces.iniciar("fijo", args[2])
        elif modo == "efecto":
            if len(args) == 3:
                luces.guardar_ajustes({"efecto": args[2]})
            # Si ya corre, toma el efecto nuevo solo: reiniciarlo apagaría las luces unos segundos.
            if not (luces.leer_estado().get("modo") == "efecto" and luces.corriendo()):
                texto = luces.iniciar("efecto")
        elif modo in ("diseno", "espejo", "vivo", "pantalla", "apagar"):
            texto = luces.iniciar(modo)
        else:
            return {"tipo": "error", "texto": "Modo de luces desconocido."}
    elif args[:1] == ["ajustes"] and len(args) == 2:
        luces.guardar_ajustes(json.loads(args[1]))
        texto = "Ajustes guardados."
    elif args:
        return {"tipo": "error", "texto": "Uso: luces | luces modo <modo> [#color] | luces ajustes <json>"}
    est = luces.leer_estado()
    vivo = luces.corriendo()
    return {"tipo": "luces", "texto": texto, "modo": est.get("modo") if vivo else "ninguno",
            "openrgb": luces.OPENRGB.is_file(), "ajustes": luces.leer_ajustes(), "rangos": luces.RANGOS,
            "efectos": luces.luces_efectos.catalogo()}


def _gpu_ventilador():
    """Temperatura y ventilador de la RTX (nvidia-smi, un instante). None si no se puede."""
    import subprocess
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,fan.speed", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5, creationflags=0x08000000)
        temp, fan = (x.strip() for x in r.stdout.splitlines()[0].split(","))
        return {"temp": int(temp), "fan": int(fan) if fan.isdigit() else None}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def ventiladores_panel(args):
    """Tarjeta Ventiladores del panel (2026-12-16, "agrega los ventiladores al panel de luna").
      ventiladores                               -> estado
      ventiladores modo auto|silencio|normal|juego"""
    from . import ventiladores
    from .herramientas import _ventiladores
    texto = ""
    if args[:1] == ["modo"] and len(args) == 2:
        if args[1] not in ("auto",) + ventiladores.PERFILES:
            return {"tipo": "error", "texto": "Modo de ventiladores desconocido."}
        texto, _ = _ventiladores(args[1])
    elif args:
        return {"tipo": "error", "texto": "Uso: ventiladores | ventiladores modo auto|silencio|normal|juego"}
    est = leer_estado()
    return {"tipo": "ventiladores", "texto": texto, "modo": est.get("ventiladores_fijo") or "auto",
            "activo": est.get("ventiladores"), "fancontrol": ventiladores.EXE.is_file() and _fanctrl_corriendo(),
            "gpu": _gpu_ventilador(),
            "curvas": {p: {k: (v[1] if isinstance(v, tuple) else v) for k, v in c.items()}
                       for p, c in ventiladores.CURVAS.items()}}


def responder(datos):
    print(MARCA + json.dumps(datos, ensure_ascii=False), flush=True)


# Registro de agentes (2026-12-20, usuario: "agrega el registro de agentes para usar un solo chat"): las
# conversaciones que Luna guarda en RegistrosChat (terminales abiertas desde el chat, el chat grupal, el panel) y en
# RegistrosChat\Historial (sesiones de Claude Code, Codex y Grok, si el usuario permitió la memoria compartida) se
# ven dentro del chat de Moon. Solo se leen.
AGENTES_REGISTRO = ("Luna", "Claude Code", "Codex", "Grok", "OpenCode", "Gemini")
_PROVEEDOR = {"claude": "Claude Code", "codex": "Codex", "grok": "Grok"}
_TURNO = re.compile(r"^(Tú|" + "|".join(map(re.escape, AGENTES_REGISTRO)) + r"):\s*$")


def _carpeta_registros():
    from . import chat_registros
    return chat_registros.carpeta_compartida()


def _agente_de(ruta):
    nombre = ruta.stem
    if nombre == "chat-grupal":
        return "Chat grupal"
    if nombre == "panel-Luna":
        return "Luna (panel)"
    if ruta.parent.name == "Historial":
        return _PROVEEDOR.get(nombre.split("-", 1)[0], "Agente")
    return next((a for a in AGENTES_REGISTRO if f"-{a}-" in nombre), None)


def _turnos(texto):
    """[{de, texto}] de un registro: bloques "Tú:" / "<agente>:" (como los escribe chat_registros)."""
    turnos = []
    for linea in texto.splitlines():
        m = _TURNO.match(linea)
        if m:
            turnos.append({"de": m[1], "texto": ""})
        elif turnos:
            turnos[-1]["texto"] += linea + "\n"
        elif linea.strip() and not linea.startswith("Registro de conversación"):
            turnos.append({"de": "", "texto": linea + "\n"})
    for t in turnos:
        t["texto"] = t["texto"].strip()
    return [t for t in turnos if t["texto"]]


def registros_agentes(carpeta=None, maximo=80):
    """Los registros más recientes primero: {archivo, agente, fecha, titulo}. archivo es relativo a RegistrosChat."""
    carpeta = Path(carpeta or _carpeta_registros())
    rutas = [*carpeta.glob("*.txt"), *(carpeta / "Historial").glob("*.txt")]
    lista = []
    for ruta in sorted(rutas, key=lambda r: r.stat().st_mtime, reverse=True):
        agente = _agente_de(ruta)
        if not agente:
            continue  # p. ej. monitoreo-juegos.txt: no es una conversación
        try:
            with ruta.open("rb") as f:
                inicio = f.read(4000).decode("utf-8", errors="replace")
        except OSError:
            continue
        primera = next((t["texto"] for t in _turnos(inicio) if t["de"] == "Tú"), "")
        primera = re.sub(r"<(\w+)>[\s\S]*?</\1>", " ", primera)  # p. ej. el <timestamp> que antepone Grok
        lista.append({"archivo": ruta.relative_to(carpeta).as_posix(), "agente": agente,
                      "fecha": datetime.fromtimestamp(ruta.stat().st_mtime).strftime("%d/%m %H:%M"),
                      "titulo": " ".join(primera.split())[:90] or agente})
        if len(lista) >= maximo:
            break
    return lista


def leer_registro(archivo, carpeta=None, maximo=60000):
    """Los turnos de UN registro. Solo archivos .txt de RegistrosChat (o su Historial), nunca otra ruta."""
    carpeta = Path(carpeta or _carpeta_registros()).resolve()
    ruta = (carpeta / archivo).resolve()
    if ruta.suffix != ".txt" or ruta.parent not in (carpeta, carpeta / "Historial") or not ruta.is_file():
        return {"tipo": "error", "texto": "Ese registro no existe."}
    with ruta.open("rb") as f:
        f.seek(max(0, ruta.stat().st_size - maximo))
        texto = f.read().decode("utf-8", errors="replace")
    return {"tipo": "registro", "archivo": archivo, "agente": _agente_de(ruta) or "Agente", "mensajes": _turnos(texto)}


def chat_panel(cfg, resto, enviar=None, elegir=None):
    """Chat de Moon (2026-12-20, usuario: "moon es una IA, así que el panel debe ser solo un chat, estadísticas del
    equipo, etc."). Es el MISMO chat que el widget del escritorio (chat_agentes): Luna + los agentes instalados, y
    Luna solo cambia algo después de tu «sí». El panel lee luna_chat.json directo; esto solo manda y elige."""
    from . import chat_agentes
    enviar = enviar or chat_agentes.enviar
    elegir = elegir or chat_agentes.elegir
    orden, *texto = resto or ["leer"]
    if orden == "registros":
        return {"tipo": "registros", "registros": registros_agentes()}
    if orden == "registro" and texto:
        return leer_registro(texto[0])
    if orden == "enviar" and texto and " ".join(texto).strip():
        h = enviar(cfg, " ".join(texto))
    elif orden == "para" and texto:
        h = elegir(texto[0])
    elif orden == "leer":
        chat_agentes.preparar()
        h = chat_agentes._leer()
    else:
        return {"tipo": "error", "texto": "Uso: panel-luna chat enviar <texto> | para <nombre> | leer"}
    return {"tipo": "chat", "para": h.get("para", "Luna"), "agentes": h.get("agentes") or chat_agentes.agentes(),
            "mensajes": h.get("mensajes", [])[-chat_agentes.MOSTRAR:]}


def construir(cfg, args):
    """Construir (2026-12-21): fijar <json {ajuste: valor}> | fondos | subir <archivo> | quitar <archivo> | fondo <archivo>."""
    if args == ["fondos"]:
        from .herramientas import fondo
        return {"tipo": "construir", "fondos": fondo.galeria()}
    if len(args) == 2 and args[0] in ("subir", "quitar"):
        from .herramientas import fondo
        (fondo.subir if args[0] == "subir" else fondo.quitar_mio)(args[1])
        return {"tipo": "construir", "fondos": fondo.galeria()}
    if len(args) == 2 and args[0] == "mini":
        from .herramientas import fondo
        return {"tipo": "construir", "fondos": [{"nombre": Path(args[1]).stem, "ruta": args[1], "mini": fondo.miniatura(args[1]),
                                                 "tipo": "video" if Path(args[1]).suffix.lower() in fondo.VIDEO else "imagen"}]}
    if len(args) == 2 and args[0] == "fondo":
        from .herramientas import fondo, sistema
        texto, antes, video = fondo.cambiar(cfg, args[1])
        sistema.bitacora("construir", "aplicado", {"fondo": args[1]}, {"fondo": antes}, texto)
        return {"tipo": "construir", "texto": texto, "antes": antes, "video": video}
    if args and args[0] in ("disenos", "proponer") or len(args) == 2 and args[0] == "diseno":
        # Diseños (2026-12-30, usuario: "que Moon me dé varias opciones de diseño"): los que Ollama pensó para este fondo.
        from .herramientas import sistema, widgets_fondo
        if args[0] == "proponer":
            widgets_fondo.proponer(cfg, de_nuevo=args[1:] == ["otras"])
        elif args[0] == "diseno":
            texto, prev = widgets_fondo.poner(cfg, opcion=args[1], en_construir=True)
            if not prev:
                return {"tipo": "error", "texto": texto}
            sistema.bitacora("adaptar_widgets", "aplicado", {"opcion": args[1]}, prev, texto, origen="construir")
        return {"tipo": "construir", **widgets_fondo.propuestas()}
    if len(args) == 2 and args[0] == "estilos" or len(args) == 3 and args[0] == "mas_estilos":
        # Varios estilos de una sola pieza, para combinarlos (2026-12-30).
        from .herramientas import estilos
        try:
            return {"tipo": "construir", **(estilos.ver(args[1]) if args[0] == "estilos" else estilos.generar(cfg, args[1], json.loads(args[2])))}
        except (OSError, ValueError, RuntimeError) as error:
            return {"tipo": "error", "texto": str(error)}
    if len(args) == 2 and args[0] == "fijar":
        return _construir_fijar(args[1])
    return {"tipo": "error", "texto": "Uso: panel-luna construir fijar <json> | fondos | subir <archivo> | quitar <archivo> | fondo <archivo>"}


def _construir_fijar(texto):
    """Usuario (2026-12-21): "la idea es que al terminar de construir se fije". Los ajustes de lo construido son los nuevos
    fijos. Se llama ANTES de que Moon los ponga; si no, la vigía regresaría los de antes. Solo acepta ajustes que ya existen."""
    from .herramientas import norbanner
    d = norbanner.leer()
    nuevos = json.loads(texto)
    for ruta, valor in nuevos.items():
        actual = d
        for k in ruta.split("."):
            if not isinstance(actual, dict) or k not in actual:
                return {"tipo": "error", "texto": f"No conozco el ajuste {ruta}."}
            actual = actual[k]
        numeros = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (actual, valor))
        if not numeros and type(actual) is not type(valor):
            return {"tipo": "error", "texto": f"El valor de {ruta} no es válido."}
        if ruta in norbanner.OPCIONES and valor not in norbanner.OPCIONES[ruta]:
            return {"tipo": "error", "texto": f"{valor} no es una opción de {ruta}."}
        norbanner._poner(d, ruta, valor)
    antes = norbanner.fijos()
    norbanner.fijar(d, nuevos)
    from .herramientas import sistema, widgets_fondo
    widgets_fondo.aprender(d, nuevos)  # lo que acomodó a mano, los próximos diseños lo respetan
    sistema.bitacora("construir", "aplicado", {"ajustes": nuevos}, {"fijos": antes}, "Escritorio construido por el usuario; quedó fijo.")
    return {"tipo": "construir", "texto": f"Fijé {len(nuevos)} ajustes."}


def main(args, cfg):
    orden, *resto = args or ["estado"]
    try:
        if orden == "chat":
            return responder(chat_panel(cfg, resto))
        if orden == "plan" and resto:
            return responder(planear(cfg, " ".join(resto)))
        if orden == "aplicar" and len(resto) == 1:
            return responder(aplicar(cfg, resto[0]))
        if orden == "estado":
            return responder(estado(cfg))
        if orden == "luces":
            return responder(luces_panel(resto))
        if orden == "construir":
            return responder(construir(cfg, resto))
        if orden == "ventiladores":
            return responder(ventiladores_panel(resto))
        if orden == "auto" and resto[:1] in (["on"], ["off"]):
            est = leer_estado()
            est["automatico"] = resto[0] == "on"
            guardar_estado(est)
            return responder(estado(cfg))
        return responder({"tipo": "error", "texto": "Uso: panel-luna chat ... | plan <petición> | aplicar <id> | estado | "
                                                    "auto on|off"})
    except Exception as e:  # noqa: BLE001 - el panel siempre recibe una respuesta, nunca un silencio
        return responder({"tipo": "error", "texto": f"{type(e).__name__}: {e}"})
