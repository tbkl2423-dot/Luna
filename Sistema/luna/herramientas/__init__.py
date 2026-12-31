"""Lista CERRADA de herramientas de Windows que el agente de Windows de Luna puede proponer (ver DOMINIO).

La IA solo elige herramientas de aquí y sus argumentos; cada una se valida, se confirma una por
una, se anota en config/windows/historial.json con cómo deshacerla, y la IA se cierra al terminar.
Para agregar una: escribe su función en un módulo de herramientas/ y añádela a HERRAMIENTAS.
"""
import json

from . import diseno, fondo, norbanner, norbanner_luna, norbanner_update, optimizacion, programas, sistema, widgets_fondo
from . import widgets_luna


def _norbanner_ejecutar(cfg, version):
    """'actual' compila el código de Moon. Otra versión: Ollama revisa lo que cambió el autor y lo escribe en Moon
    (moon_actualizar, 2026-12-21). Norbanner nunca se instala."""
    if version == "actual":
        return norbanner_update.actualizar(cfg, "actual")
    if version == "github":
        return norbanner_update.desde_github(cfg)
    from .. import moon_actualizar
    return moon_actualizar.actualizar(cfg, None if version == "ultima" else version)


def _subconjunto(clave, permitidos):
    def validar(args, cfg, ctx):
        v = args.get(clave)
        if not isinstance(v, list) or not v or set(v) - set(permitidos(cfg, ctx)):
            return f"'{clave}' debe ser una lista no vacía con elementos de: {list(permitidos(cfg, ctx))}."
    return validar


def _opcion(clave, opciones):
    def validar(args, cfg, ctx):
        if args.get(clave) not in opciones(cfg, ctx):
            return f"'{clave}' debe ser uno de: {list(opciones(cfg, ctx))}."
    return validar


def _modo_juego_valido(args, cfg, ctx):
    if not isinstance(args.get("activar"), bool) or not isinstance(args.get("pausar_widgets", False), bool):
        return "modo_juego necesita activar (true/false) y opcional pausar_widgets (true/false)."


def _deshacer_valido(args, cfg, ctx):
    pendientes = [i for i, e in enumerate(sistema.historial()) if not e["deshecho"]]
    if args.get("indice") not in pendientes:
        return f"'indice' debe ser uno del historial sin deshacer: {pendientes}."


def _inicio():
    from .. import inicio  # tardío: inicio importa herramientas.sistema
    return inicio


CLAVES_REPARAR = ("windhawk", "widgets", "illustro", "barra", "ocultar", "animaciones", "vigia", "diseno_invalido", "recuadro",
                  "norbanner", "norbanner_parche", "fondo_tapado", "hueco_pantalla", "fondo_perdido",
                  "colores_fondo", "widgets_encimados", "dialogo_trabado")


def _reparar():
    from . import reparar  # tardío: reparar importa diseno y programas
    return reparar


def _sin_args(args, cfg, ctx):
    return None


def _nvidia():
    from .. import nvidia_panel
    return nvidia_panel


def _grafica():
    from .. import grafica
    return grafica


def _red_pc():
    from .. import red_pc
    return red_pc


def _router():
    from .. import router
    return router


def _obs_vivo():
    from .. import obs_vivo
    return obs_vivo


def _obs_vivo_validar(args):
    """Contra el OBS de ahora (nombres reales). Sin obs-websocket se dice cómo activarlo."""
    m = _obs_vivo()
    try:
        return m.validar(args, m.estado())
    except m.NoDisponible as error:
        return f"{error} {m.como_activar()}"


def _ventiladores(modo):
    """Pedido 2026-12-16: Luna decide la velocidad de los ventiladores. auto = según lo que haces; silencio | normal |
    juego = fijo hasta que pidas auto."""
    from .. import panel_luna, ventiladores
    est = panel_luna.leer_estado()
    antes = {"perfil": est.get("ventiladores"), "fijo": est.get("ventiladores_fijo")}
    if modo == "auto":
        est.pop("ventiladores_fijo", None)
        est.pop("ventiladores", None)  # la próxima vuelta de la vigía pone el que toca
        texto = "Ventiladores en automático: Luna los ajusta según lo que haces (juego, uso normal o PC sin uso)."
    else:
        texto = ventiladores.cambiar(modo) + " Se queda así hasta que pidas automático."
        est["ventiladores"] = est["ventiladores_fijo"] = modo
    panel_luna.guardar_estado(est)
    return texto, antes


def _ventiladores_deshacer(prev):
    from .. import panel_luna, ventiladores
    est = panel_luna.leer_estado()
    for k, v in (("ventiladores", prev.get("perfil")), ("ventiladores_fijo", prev.get("fijo"))):
        if v:
            est[k] = v
        else:
            est.pop(k, None)
    panel_luna.guardar_estado(est)
    if prev.get("perfil"):
        ventiladores.cambiar(prev["perfil"])
    return "Ventiladores como estaban."


def _estilo_musica():
    from .. import estilo_musica
    return estilo_musica


def _letra_motion():
    from .. import letra_motion  # tardío: usa pywinauto solo al pedirlo
    return letra_motion


def _efectos_luces():
    from ..luces_efectos import EFECTOS
    return EFECTOS


def _luces_mod():
    from .. import luces  # tardío: solo cuando se usan las luces
    return luces


def _luces_valido(args):
    import re
    modo = args.get("modo")
    if set(args) - {"modo", "color"} or modo not in ("diseno", "espejo", "pantalla", "vivo", "efecto", "fijo", "apagar", "soltar"):
        return "luces lleva modo = diseno|espejo|pantalla|vivo|efecto|fijo|apagar|soltar (y color = \"#RRGGBB\" con fijo)."
    if modo == "fijo" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(args.get("color", ""))):
        return "Con modo fijo, color debe ser como \"#00AAFF\"."
    if not _luces_mod().OPENRGB.is_file():
        return f"No está OpenRGB en {_luces_mod().OPENRGB}."
    return None


def _luces(modo, color=None):
    l = _luces_mod()
    if modo == "soltar":
        return l.detener(), None
    return l.iniciar(modo, color), {"antes": l.leer_estado()}


def _ajustar_luces_valido(args, ctx):
    """Además del rango, que haga lo que se pidió (2026-12-16: el 9B propuso "más lento" con el MISMO valor de
    ahora y su verificador lo aprobó). Revisado en código, no confiado al modelo."""
    import re
    from ..dominios import normal
    if set(args) != {"cambios"}:
        return "ajustar_luces lleva solo cambios = {nombre: valor}."
    c = args["cambios"]
    error = _luces_mod().validar_ajustes(c)
    if error:
        return error
    p = normal((ctx or {}).get("peticion", ""))
    ahora = _luces_mod().leer_ajustes()
    faltan = []  # TODO junto: con un error a la vez, el modelo arreglaba uno y perdía el otro
    if re.search(r"(mas|muy) lent|despacio|lentitud", p) and not c.get("vuelta_s", 0) > ahora["vuelta_s"]:
        faltan.append(f"ciclo más lento: vuelta_s MAYOR que el de ahora ({ahora['vuelta_s']} s), p. ej. "
                      f"{min(120, ahora['vuelta_s'] * 3)}")
    if re.search(r"(mas|muy) rapid", p) and not 0 < c.get("vuelta_s", 10 ** 6) < ahora["vuelta_s"]:
        faltan.append(f"ciclo más rápido: vuelta_s MENOR que el de ahora ({ahora['vuelta_s']} s)")
    if re.search(r"uniforme|parej|todos? (los leds? )?(al|con el) mismo brillo|brillo al 100", p) \
            and c.get("abajo", ahora["abajo"]) != 100:
        faltan.append(f"todos los LEDs al mismo brillo (degradado uniforme): abajo = 100 (ahora {ahora['abajo']})")
    if re.search(r"(cada|todos los) leds? (es |sea |tenga |con )?(de )?(un )?(color )?(diferente|distinto)", p) \
            and c.get("cada_led", ahora["cada_led"]) != 1:
        faltan.append("cada LED de un color diferente: cada_led = 1")
    if faltan:
        return "Para hacer lo pedido, cambios debe llevar a la vez: " + "; ".join(faltan) + "."
    return None


def _ajustar_luces(cambios):
    l = _luces_mod()
    antes = {k: v for k, v in l.leer_ajustes().items() if k in cambios}
    nuevos = l.guardar_ajustes(cambios)
    texto = ", ".join(f"{k}: {antes[k]} → {nuevos[k]}" for k in cambios)
    return f"Luces ajustadas ({texto}).", {"antes": antes}


def _rendimiento_auto(activo):
    from .. import panel_luna  # el mismo estado que el interruptor del panel
    est = panel_luna.leer_estado()
    antes = est.get("automatico", True)
    est["automatico"] = bool(activo)
    panel_luna.guardar_estado(est)
    return (f"Rendimiento automático {'encendido' if activo else 'apagado'}: "
            + ("Luna cambia el perfil según lo que hagas." if activo else "queda el perfil que elijas.")), {"antes": antes}


def _editar_panel_valido(args, cfg, ctx):
    if set(args) - {"agregar", "quitar", "reemplazar", "color", "capa", "hora", "vidrio", "panel"}:
        return "editar_panel solo lleva agregar, quitar, reemplazar, color, capa, hora, vidrio (y panel)."
    if args.get("vidrio", False) not in (True, False):
        return "vidrio debe ser true o false."
    if args.get("hora", "24h") not in ("12h", "24h"):
        return 'hora debe ser "12h" o "24h".' 
    if not (isinstance(args.get("agregar", []), list) and isinstance(args.get("quitar", []), list)
            and isinstance(args.get("reemplazar", []), list)
            and all(isinstance(r, dict) for r in args.get("reemplazar", []))):
        return "agregar y quitar son listas; reemplazar es una lista de {quitar, poner}."
    try:
        nuevo = diseno.editar_panel(diseno.actual(), args)
    except (ValueError, TypeError, KeyError, AttributeError) as e:  # lo que mandó el modelo no encaja: se le dice
        return f"editar_panel: {e}"
    return diseno.validar(nuevo, cfg)


def _bordes_valido(args, cfg, ctx):
    if set(args) != {"color"}:
        return 'bordes lleva solo {"color": "#RRGGBB"} o {"color": false}.'
    return diseno.validar({**diseno.actual(), "bordes": args["color"]}, cfg)


def _con_barra(args):
    return {**(diseno.actual().get("barra") or {}), **args}


def _barra_valido(args, cfg, ctx):
    if not args or set(args) - {"ocultar", "efecto", "color"}:
        return 'barra lleva solo ocultar (true/false), efecto y/o color (lo que cambia).'
    if not isinstance(args.get("ocultar", False), bool):
        return "ocultar debe ser true o false."
    b = _con_barra(args)
    b.setdefault("efecto", "normal")
    return diseno.validar({**diseno.actual(), "barra": b}, cfg)


def _diseno_valido(args, cfg, ctx):
    return diseno.validar(args.get("diseno"), cfg)


# Cada herramienta: qué hace, sus argumentos, si se anota en el historial y cómo se revierte.
HERRAMIENTAS = {
    "telemetria": {
        "descripcion": "Apaga la telemetría y la publicidad de Windows (registro + servicios DiagTrack). Pide admin.",
        "args": "{}", "validar": _sin_args,
        "ejecutar": lambda cfg, ctx: optimizacion.telemetria(cfg),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_cambios(prev),
        "revertir": "Restaura los valores de registro y el tipo de inicio de los servicios que había antes.",
    },
    "servicios": {
        "descripcion": "Desactiva o pone en manual servicios opcionales que no usas. Pide admin.",
        "args": '{"servicios": [...]}', "validar": _subconjunto("servicios", lambda cfg, ctx: cfg["windows"]["servicios_opcionales"]),
        "ejecutar": lambda cfg, ctx, servicios: optimizacion.servicios(cfg, servicios),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_cambios(prev),
        "revertir": "Devuelve a cada servicio su tipo de inicio anterior.",
    },
    "ajustes_juego": {
        "descripcion": "Optimiza para JUGAR y hacer STREAMS (estilo AtlasOS, reversible, sin bajar la seguridad) y los "
                       "mantiene en cada inicio de Windows. Elige los nombres EXACTOS de la lista de args que convengan. Pide admin.",
        # Los nombres exactos en el ejemplo: con "[...]" el modelo de 9B inventaba nombres (probado 2026-12-07).
        "args": json.dumps({"ajustes": list(sistema.config()["windows"]["ajustes_juego"]["catalogo"])}),
        "validar": _subconjunto("ajustes", lambda cfg, ctx: cfg["windows"]["ajustes_juego"]["catalogo"]),
        "ejecutar": lambda cfg, ctx, ajustes: optimizacion.ajustes_juego(cfg, ajustes),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_ajustes(prev),
        "revertir": "Restaura los valores de registro y servicios que había antes y quita la tarea Optimizar.",
    },
    "quitar_ajustes": {
        "descripcion": "Regresa ajustes de Windows que puso Luna a como estaban antes; los demás se quedan. Pide admin.",
        "args": '{"ajustes": ["nombre_exacto"]}',
        "validar": _subconjunto("ajustes", lambda cfg, ctx: cfg["windows"]["ajustes_juego"]["catalogo"]),
        "ejecutar": lambda cfg, ctx, ajustes: optimizacion.quitar_ajustes(cfg, ajustes),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_cambios(prev),
        "revertir": "Vuelve a poner los valores que Luna tenía puestos.",
    },
    "quitar_inicio": {
        "descripcion": "Programas y servicios de terceros dejan de arrancar con Windows (no se desinstalan) y se cierran "
                       "ahora. Solo los que lista `luna inicio`.",
        "args": '{"elementos": ["inicio:Nombre", "servicio:Nombre"]}',
        "validar": _subconjunto("elementos", lambda cfg, ctx: [e["id"] for e in ctx.get("inicio", [])
                                                               if not _inicio().protegido(e, cfg)
                                                               and not ctx.get("en_uso", {}).get(e["id"])]),
        "ejecutar": lambda cfg, ctx, elementos: _inicio().aplicar([e for e in ctx["inicio"] if e["id"] in elementos]),
        "deshacer": lambda cfg, prev: _inicio().deshacer(prev),
        "revertir": "Vuelven a arrancar con Windows y los servicios recuperan su tipo de inicio anterior.",
    },
    "quitar_apps": {
        "descripcion": "Quita apps preinstaladas que no se usan (debloat).",
        "args": '{"apps": [...]}', "validar": _subconjunto("apps", lambda cfg, ctx: ctx["apps_instaladas"]),
        "ejecutar": lambda cfg, ctx, apps: optimizacion.quitar_apps(cfg, apps),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_apps(prev),
        "revertir": "Intenta volver a registrarlas. OJO: sin Microsoft Store (LTSC) puede no ser posible.",
    },
    "plan_energia": {
        "descripcion": "Cambia el plan de energía: juego (Máximo rendimiento), normal (Equilibrado) o ahorro (Economizador).",
        "args": '{"modo": "juego"|"normal"|"ahorro"}', "validar": _opcion("modo", lambda cfg, ctx: ["juego", "normal", "ahorro"]),
        "ejecutar": lambda cfg, ctx, modo: optimizacion.plan_energia(cfg, modo),
        "deshacer": lambda cfg, prev: optimizacion.deshacer_plan(prev),
        "revertir": "Vuelve al plan de energía que estaba activo.",
    },
    "instalar_programa": {
        "descripcion": ("Instala rainmeter (widgets), translucenttb (barra de cristal), windhawk (mods de barra/Inicio) o "
                        "librehardwaremonitor (sensor de temperatura del CPU; pide admin y el driver PawnIO) o lively (fondos de pantalla de video) desde GitHub."),
        "args": '{"programa": "rainmeter"|"translucenttb"|"windhawk"|"librehardwaremonitor"|"lively"}',
        "validar": _opcion("programa", lambda cfg, ctx: ["rainmeter", "translucenttb", "windhawk", "librehardwaremonitor", "lively"]),
        "ejecutar": lambda cfg, ctx, programa: programas.instalar(cfg, programa),
        "deshacer": lambda cfg, prev: programas.desinstalar(cfg, prev),
        "revertir": ("Abre su desinstalador (TranslucentTB y LibreHardwareMonitor: se quita su inicio automático y su "
                     "carpeta va a la Papelera)."),
    },
    "diseno": {
        "descripcion": ("Aplica el diseño COMPLETO (barra, widgets, mods de Windhawk, fondo). Para modificar, "
                        "copia el diseño actual y cambia solo lo pedido."),
        "args": '{"diseno": {...}}', "validar": _diseno_valido,
        "ejecutar": lambda cfg, ctx, diseno: diseno_mod.aplicar(diseno, cfg),
        "deshacer": lambda cfg, prev: diseno_mod.aplicar(prev["diseno"], cfg)[0],
        "revertir": "Vuelve a aplicar el diseño anterior (está guardado en el historial).",
    },
    "editar_panel": {
        "descripcion": ("Cambia SOLO tarjetas del panel tipo teléfono (agregar, quitar, reemplazar en su lugar); lo "
                        "demás queda igual. Úsalo en vez de diseno para cambiar tarjetas. quitar/reemplazar.quitar = "
                        "nombre de una fija (hora|ajustes|sistema) o el título de una tarjeta."),
        "args": ('{"agregar": [{"titulo": "...", "dato": "...", "forma": "...", "ancha": false}], "quitar": ["título"], '
                 '"reemplazar": [{"quitar": "título", "poner": {tarjeta}}], "capa": "encima|normal|debajo", "hora": "12h|24h", "vidrio": true} (todo opcional; hora = formato del reloj del panel; vidrio = true pone las tarjetas/widgets translúcidos tipo glass, false las deja sólidas)'),
        "validar": _editar_panel_valido,
        "ejecutar": lambda cfg, ctx, **cambios: diseno_mod.aplicar(diseno_mod.editar_panel(diseno_mod.actual(), cambios), cfg),
        "deshacer": lambda cfg, prev: diseno_mod.aplicar(prev["diseno"], cfg)[0],
        "revertir": "Vuelve a aplicar el diseño anterior (está guardado en el historial).",
    },
    # Corta como editar_panel: con diseno el 9B reescribía el diseño entero, no cabía en 4096 tokens y salía JSON
    # roto (3 de 3 intentos, 2026-12-08).
    "bordes": {
        "descripcion": ("Color de los bordes y barras de título de TODAS las ventanas; lo demás queda igual. "
                        "\"#RRGGBB\" = ese color (también pasa a ser el color de énfasis de Windows); false = sin "
                        "color (transparentes/glass con el mod translucent-windows). Úsalo en vez de diseno."),
        "args": '{"color": "#RRGGBB"} o {"color": false}',
        "validar": _bordes_valido,
        "ejecutar": lambda cfg, ctx, color: diseno_mod.aplicar({**diseno_mod.actual(), "bordes": color}, cfg),
        "deshacer": lambda cfg, prev: diseno_mod.aplicar(prev["diseno"], cfg)[0],
        "revertir": "Vuelve a aplicar el diseño anterior (está guardado en el historial).",
    },
    # Corta, igual que bordes: cambiar la barra con diseno no cabía en el contexto del 9B (2026-12-08).
    "barra": {
        "descripcion": ("Cambia SOLO la barra de tareas de Windows; lo demás queda igual. ocultar = true (se esconde "
                        "sola y aparece al llevar el mouse a su borde) | false; efecto = normal|opaque|clear|blur|"
                        "acrylic; color = #RRGGBB o #RRGGBBAA. Pon solo lo que cambia. Úsalo en vez de diseno."),
        "args": '{"ocultar": true} (y/o "efecto", "color")',
        "validar": _barra_valido,
        "ejecutar": lambda cfg, ctx, **cambios: diseno_mod.aplicar(
            {**diseno_mod.actual(), "barra": {"efecto": "normal", **_con_barra(cambios)}}, cfg),
        "deshacer": lambda cfg, prev: diseno_mod.aplicar(prev["diseno"], cfg)[0],
        "revertir": "Vuelve a aplicar el diseño anterior (está guardado en el historial).",
    },
    # Norbanner (desde 2026-12-15) reemplaza a Rainmeter y Windhawk: barra, marco y escritorio.
    "norbanner": {
        "descripcion": ("Ajustes GENERALES de Norbanner (la barra y el escritorio), iguales en todos los escritorios; "
                        "pon solo lo que cambia. lado = izquierda|derecha|arriba|abajo; centrada = true pone lo de la "
                        "barra en medio; ocultar = true esconde la barra (sale al pasar el mouse por el borde); mostrar = lo ÚNICO que se ve en la barra, de: " + "|".join(norbanner.BARRA) +
                        " (apps = las apps abiertas; usuario = botón de usuario/apagar); marco = false quita el borde "
                        "de la pantalla; iconos = false oculta los iconos del escritorio; widgets = false quita los "
                        "widgets del escritorio; ciudad = ciudad del clima (\"\" = por la IP); fondo = false quita la "
                        "franja de la barra y deja solo los óvalos; menu = izquierda|derecha|arriba|abajo, lado del "
                        "que sale el menú de apps; usuario_abre = menu (el botón de usuario abre el menú de apps) | "
                        "sesion (abre apagar/salir); tema = oscuro|claro|sistema (con oscuro Norbanner dibuja una "
                        "línea en el borde de la barra; claro la quita); ajustes = {\"seccion.clave\": valor} para "
                        "CUALQUIER otro ajuste de Norbanner de la lista 'Ajustes de Norbanner' (mismo tipo de valor). "
                        "Lo que pones queda FIJO "
                        "en todos los escritorios: el centinela lo regresa si algo lo cambia (los widgets no)."),
        "args": '{"mostrar": ["apps", "usuario"], "centrada": true} (y/o lado, ocultar, marco, iconos, widgets, ciudad, fondo, menu, usuario_abre, tema, ajustes: {\"bar.clock.showSeconds\": true})',
        "validar": lambda args, cfg, ctx: norbanner.validar_general(args),
        "ejecutar": lambda cfg, ctx, **cambios: norbanner.general(cfg, **cambios),
        "deshacer": lambda cfg, prev: norbanner.deshacer(cfg, prev),
        "revertir": "Vuelve a poner la configuración de Norbanner que había (está en el historial).",
    },
    "escritorio": {
        "descripcion": ("Pone uno de los escritorios guardados de Norbanner (sus widgets); los ajustes generales "
                        "no cambian. nombre = uno de los escritorios que lista el estado."),
        "args": '{"nombre": "Juego"}',
        "validar": lambda args, cfg, ctx: norbanner.validar_escritorio(args),
        "ejecutar": lambda cfg, ctx, nombre: norbanner.escritorio(cfg, nombre),
        "deshacer": lambda cfg, prev: norbanner.deshacer(cfg, prev),
        "revertir": "Vuelve a poner la configuración de Norbanner que había (está en el historial).",
    },
    "fondo_video": {
        "descripcion": ("Pone un VIDEO, un GIF o una IMAGEN como fondo de pantalla. Lo animado lo reproduce Moon con la tarjeta gráfica y lo pausa cuando las ventanas "
                        "tapan el escritorio (no necesita Lively). archivo = ruta completa."),
        "args": '{"archivo": "D:\\\\Videos\\\\fondo.mp4"}',
        "validar": lambda args, cfg, ctx: fondo.validar(args),
        "ejecutar": lambda cfg, ctx, archivo: fondo.poner_en_moon(cfg, archivo),
        "deshacer": lambda cfg, prev: fondo.quitar_de_moon(cfg, prev),
        "revertir": "Regresa el fondo que había.",
    },
    "adaptar_widgets": {
        "descripcion": ("Mira el fondo de pantalla y rediseña TODO el escritorio para que combine con él: tipo de letra, estilo del "
                        "reloj, símbolos, fondo de los widgets, barra de tareas, luces LED, qué está a la vista y qué se guarda en las orillas (sin tapar el dibujo). Moon tiene varias propuestas para cada fondo: "
                        "opcion = " + ", ".join(f"{o} ({n.lower()})" for o, (n, _) in widgets_fondo.OPCIONES.items())  + ". Sin opcion diseña otras nuevas. gustos = solo si la persona dice cómo lo quiere SIEMPRE: barra_lado y musica_lado (izquierda | derecha | arriba | abajo), "
                        "barra_se_ve (se esconde | siempre a la vista | debajo de las ventanas), barra_forma, marco (sin marco | fino | grueso), barra_fondo y musica_fondo "
                        "(transparente = sin marco | vidrio | propio), estilo (una frase con el estilo de diseño que le gusta)."),
        "args": '{"opcion": "1|2|3|4"} o {} o {"gustos": {"barra_lado": "izquierda"}}',
        "validar": lambda args, cfg, ctx: (f"adaptar_widgets lleva opcion ({', '.join(widgets_fondo.OPCIONES)}) y gustos."
                                           if set(args) - {"opcion", "gustos"} or str(args.get("opcion", "1")) not in widgets_fondo.OPCIONES
                                           else widgets_fondo.validar_gustos(args["gustos"]) if "gustos" in args else None),
        "ejecutar": lambda cfg, ctx, opcion=None, gustos=None: widgets_fondo.pedir(cfg, opcion and str(opcion), gustos),
        "deshacer": lambda cfg, prev: widgets_fondo.deshacer(cfg, prev),
        "revertir": "Regresa los widgets, la barra y las luces como estaban.",
    },
    "luces": {
        "descripcion": ("Las luces LED de la PC (placa MSI y lo conectado a ella) con OpenRGB. modo = diseno (el que Moon diseñó para tu fondo: cada parte con su efecto) | espejo (cada LED refleja SU "
                        "parte de la pantalla, cada uno un color diferente, siempre lo que se está viendo) | pantalla (TODAS "
                        "del mismo color, el que más se ve) | vivo (con música los colores del álbum que suena; sin música los de la pantalla en arcoíris, cada LED de un color distinto; el brillo pulsa con el sonido; en modo juego copian la pantalla, de izquierda a derecha) | efecto (la animación y los colores que diga ajustar_luces en efecto y paleta) | fijo (un color, con color = "
                        "\"#RRGGBB\") | apagar (las apaga) | soltar (Luna deja de manejarlas)."),
        "args": '{"modo": "pantalla"} o {"modo": "fijo", "color": "#00AAFF"}',
        "validar": lambda args, cfg, ctx: _luces_valido(args),
        "ejecutar": lambda cfg, ctx, modo, color=None: _luces(modo, color),
        "deshacer": lambda cfg, prev: _luces_mod().detener(),
        "revertir": "Luna deja de manejar las luces (OpenRGB las deja en el último color).",
    },
    "rendimiento_automatico": {
        "descripcion": ("Enciende o apaga que Luna cambie SOLA el perfil de rendimiento de Norbanner (y el plan de "
                        "energía): lo decide Ollama según las apps abiertas, la carga, los juegos y el stream; es el interruptor «Automático» del panel Luna "
                        "System. activo = true | false."),
        "args": '{"activo": true}',
        "validar": lambda args, cfg, ctx: (None if set(args) == {"activo"} and isinstance(args["activo"], bool)
                                           else "rendimiento_automatico lleva solo activo = true | false."),
        "ejecutar": lambda cfg, ctx, activo: _rendimiento_auto(activo),
        "deshacer": lambda cfg, prev: _rendimiento_auto(prev["antes"]),
        "revertir": "El interruptor Automático vuelve a como estaba.",
    },
    "ajustar_luces": {
        "descripcion": ("Ajusta cómo se ven las luces del modo vivo, sin reiniciarlas (se nota en 1 segundo). "
                        "cambios = {nombre: valor}, con UNO O VARIOS de estos nombres:\n"
                        "    cada_led: 1 = cada LED del ventilador con un color DIFERENTE (6 colores, degradado más "
                        "uniforme); 0 = los LEDs a la misma altura comparten color (4 colores)\n"
                        "    brillo: brillo máximo de todas las luces, % (10-100)\n"
                        "    abajo: brillo del LED de abajo de cada ventilador, % del de arriba (100 = todos parejos, "
                        "degradado uniforme; 10-100)\n"
                        "    vuelta_s: segundos que tarda el ciclo de colores en dar la vuelta; MÁS = MÁS LENTO (1-120)\n"
                        "    sin_musica: brillo sin música, % (0-100)\n"
                        "    silencio: brillo entre golpes con música, % (0-60)\n"
                        "    destello: blanco en los golpes de la música, % (0-80)\n"
                        "    transicion_s: segundos para pasar al color nuevo de la pantalla (0.5-10)\n"
                        "    color: \"#RRGGBB\" del modo fijo\n"
                        "    Del modo efecto (hay que ponerlo con luces modo = efecto):\n"
                        "    efecto: " + " | ".join(_efectos_luces()) + "\n"
                        "    paleta: de 1 a 6 colores, [\"#RRGGBB\", ...]\n"
                        "    al_reves: 1 = gira al otro lado; juntos: 1 = un solo efecto entre todos los ventiladores; "
                        "con_musica: 1 = el brillo sigue el sonido (0 = no)\n"
                        "    apagar_limpio: 1 = el escritorio Limpio apaga las luces (también en vivo)"),
        "args": '{"cambios": {"brillo": 100, "abajo": 100, "vuelta_s": 20}}',
        "validar": lambda args, cfg, ctx: _ajustar_luces_valido(args, ctx),
        "ejecutar": lambda cfg, ctx, cambios: _ajustar_luces(cambios),
        "deshacer": lambda cfg, prev: _luces_mod().guardar_ajustes(prev["antes"]),
        "revertir": "Las luces vuelven a los ajustes de antes.",
    },
    "ventiladores": {
        "descripcion": ("Velocidad de TODOS los ventiladores (CPU, gabinete y tarjeta de video) con FanControl; siempre "
                        "por temperatura. modo = auto (RECOMENDADO: Luna elige según lo que haces: Juego con juegos/"
                        "stream o trabajo fuerte, Silencio con la PC sin uso, Normal el resto) | silencio | normal | "
                        "juego (fijo hasta pedir auto)."),
        "args": '{"modo": "auto"}',
        "validar": lambda args, cfg, ctx: (None if set(args) == {"modo"} and args["modo"] in
                                           ("auto", "silencio", "normal", "juego")
                                           else "ventiladores lleva modo = auto|silencio|normal|juego."),
        "ejecutar": lambda cfg, ctx, modo: _ventiladores(modo),
        "deshacer": lambda cfg, prev: _ventiladores_deshacer(prev or {}),
        "revertir": "Los ventiladores vuelven al perfil y modo que tenían.",
    },
    # 2026-12-22, "debe cambiar las configuraciones de nvidia panel" y "que se conecte al router": los valores los elige
    # Ollama leyendo el estado medido; estos módulos solo son la mano (límites, comprobar y deshacer).
    "grafica": {
        "descripcion": ("Tarjeta de video: Panel de control de NVIDIA, límite de watts y juegos en ventana. panel = uno o varios de:\n"
                        + "\n".join(f"    {k}: {' | '.join(v[1]) + ' | ' if v[1] else ''}fabrica. {v[2]}"
                                    for k, v in _nvidia().AJUSTES.items())
                        + "\njuego = \"todos\" (sus juegos) o un .exe; sin juego cambia lo global (también el escritorio). "
                          "potencia_w = límite de watts (más calor; solo ayuda si un juego SÍ llega al límite). ventanas = true: "
                          "menos retraso en juegos en ventana."),
        "args": '{"panel": {"energia": "maxima", "baja_latencia": "si"}, "juego": "todos"}',
        "validar": lambda args, cfg, ctx: _grafica().validar(args, cfg),
        "ejecutar": lambda cfg, ctx, **args: _grafica().aplicar(cfg, args),
        "deshacer": lambda cfg, prev: _grafica().deshacer(cfg, prev),
        "revertir": "La tarjeta vuelve a los ajustes y watts que tenía.",
    },
    "red_pc": {
        "descripcion": ("Red de ESTA PC. dns = automatico | cloudflare | google | quad9: pon el que salió más rápido en lo medido, y "
                        "solo si gana por más de 3 ms al de ahora (las páginas abren antes; los megas no cambian). ahorro = false: "
                        "el cable no se duerme entre paquetes; corta la red unos segundos."),
        "args": '{"ahorro": false} (y/o "dns": "google")',
        "validar": lambda args, cfg, ctx: _red_pc().validar(args),
        "ejecutar": lambda cfg, ctx, **args: _red_pc().aplicar(cfg, args),
        "deshacer": lambda cfg, prev: _red_pc().deshacer(cfg, prev),
        "revertir": "La red vuelve al DNS y ahorros que tenía.",
    },
    "router": {
        "descripcion": ("El router del usuario. conectar = true abre una ventana donde ÉL escribe su clave. cambios = ajustes de la "
                        "lista de abajo con uno de sus valores; pueden ser varios. Los de Wi-Fi no aceleran una PC con cable, y nada "
                        "sube los megas contratados: dilo si aplica."),
        "args": '{"cambios": {"<ajuste de la lista>": "<valor>"}} o {"conectar": true}',
        "validar": lambda args, cfg, ctx: _router().validar(args, cfg),
        "ejecutar": lambda cfg, ctx, **args: _router().aplicar(cfg, args),
        "deshacer": lambda cfg, prev: _router().deshacer(cfg, prev),
        "revertir": "El router vuelve a los valores de antes.",
    },
    "obs_vivo": {
        # 2026-12-20: "luna debe ser capaz de configurar obs mientras estoy en stream" (obs-websocket, luna/obs_vivo.py)
        "descripcion": ("Cambia OBS EN VIVO (también transmitiendo): escena al aire, silenciar/activar o volumen (dB) "
                        "de un audio, mostrar u ocultar una fuente de la escena. Nombres EXACTOS del estado de OBS. "
                        "Bitrate y codificador no se cambian en vivo."),
        "args": '{"escena": "Juego", "audio": {"Micrófono": {"silenciar": false, "volumen_db": -3}}, '
                '"fuentes": {"Pantalla": false}}',
        "validar": lambda args, cfg, ctx: _obs_vivo_validar(args),
        "ejecutar": lambda cfg, ctx, **args: _obs_vivo().aplicar(args),
        "deshacer": lambda cfg, prev: _obs_vivo().deshacer(prev),
        "revertir": "OBS vuelve a la escena, audios y fuentes que tenía (desde el historial).",
    },
    "widgets_luna": {
        # 2026-12-16: gráficas de hábitos y del sistema, chat de agentes y menú de apps en el escritorio.
        # 2026-12-17: el verificador 9B rechazó 3 veces 'reproductor'/'visualizador'/'letra' diciendo que solo
        # existen los 7 primeros: la lista COMPLETA va primero, en una sola línea.
        "descripcion": ("Pone o quita widgets en un escritorio de Norbanner. Nombres VÁLIDOS en poner/quitar (son "
                        f"{len(widgets_luna.TIPOS)}): {', '.join(widgets_luna.TIPOS)}. habitos (gráfica del "
                        "mes, palomear y agregar hábitos), sistema (gráficas de CPU, GPU, RAM, VRAM, discos y "
                        "ventiladores), chat (chat donde se juntan Luna y los agentes instalados), apps (menú de "
                        "aplicaciones por categoría: juegos, internet, redes...), reloj (hora grande, fecha y clima; va "
                        "arriba al centro), calendario (el mes; abajo al centro), controles (brillo, sonido y la "
                        "pestaña de los iconos del sistema; abajo al centro). Solo para el escritorio Música "
                        "(minimal abajo): reproductor (tarjeta de vidrio), visualizador (onda con la música), letra "
                        "(letra sincronizada) y reloj_digital (el reloj de Norbanner, para quitarlo). "
                        "escritorio = uno de los escritorios "
                        "guardados o un nombre nuevo (se crea); el lugar y el tamaño los pone el código. "
                        "Para añadir los widgets, el Norbanner activo debe admitirlos."),
        "args": '{"escritorio": "Luna", "poner": ["habitos", "sistema", "chat", "apps"], "quitar": []}',
        "validar": lambda args, cfg, ctx: widgets_luna.validar(args),
        "ejecutar": lambda cfg, ctx, escritorio, poner=(), quitar=(): widgets_luna.ejecutar(cfg, escritorio, poner,
                                                                                            quitar),
        "deshacer": lambda cfg, prev: norbanner.deshacer(cfg, prev),
        "revertir": "Vuelve a poner la configuración de Norbanner que había (escritorios y widgets).",
    },
    "letra_motion": {
        # 2026-12-18: un edit de motion graphics YA RENDERIZADO por favorita de Apple Music (luna/letra_motion.py,
        # luna/ediciones); Norbanner lo pone de fondo sincronizado y el disco reacciona a sus golpes.
        "descripcion": ("Lee las Favoritas de Apple Music y pone de fondo, en el escritorio Música, el edit de motion "
                        "graphics de cada una (video ya renderizado con su letra; el disco reacciona). Renderiza en "
                        "segundo plano los que falten. Las que no son favoritas quedan igual. Sin args."),
        "args": "{}",
        "validar": lambda args, cfg, ctx: None if not args else "letra_motion no lleva args.",
        "ejecutar": lambda cfg, ctx: (_letra_motion().aplicar(cfg), None),
        "deshacer": None,
        "revertir": ("Borra %LOCALAPPDATA%\\Norbanner\\luna_letra_motion.json: las favoritas vuelven a las ondas y "
                     "la letra de siempre (los videos quedan en Datos\\Musica\\Ediciones)."),
    },
    "estilo_musica": {
        # 2026-12-23: tres diseños del escritorio Música (luna_vitrina.rs) y su personalización; lo mismo que el engrane.
        "descripcion": ("Cómo se ve el escritorio Música. estilo: disco (vinilo), sona (portada grande, onda de colores, letra o "
                        "canciones) o vitrina (luz en la orilla, reloj alto, lista inclinada, y letra o portadas en abanico al centro). Del diseño elegido: fondo = "
                        "videos (video musical), edits o album (solo colores); letra = auto (según el género), sube (renglones "
                        "que suben; solo vitrina), pez (ojo de pez: palabras gruesas hinchadas; solo vitrina) o una de: " + ", ".join(_estilo_musica().letras()[3:]) + ". En sona y "
                        "vitrina, color: album, fondo, rosa, rojo, naranja, verde, azul o morado; oscuro 0-80 (oscurece el fondo). Sona "
                        "tiene lo suyo: fondo = videos (el video en el lugar de la portada) o album (la portada); letra = "
                        "izquierda o centro (su lista que se desliza). Solo sona: pestana = letra o cola; controles = normales o centrados; onda = viva o quieta. Solo vitrina: fuerza y grosor de la luz 10-100; centro = letra (sola), portada (junto a la letra) o albumes (en abanico); borde (la luz), reloj y lista "
                        "true/false. De sona y vitrina, dónde van la letra y los controles: letra_x y controles_x (-90 a 90; + derecha), "
                        "letra_y y controles_y (-90 a 90; + abajo; 0 = su lugar de siempre), letra_tam y controles_tam (50-180 %). "
                        "De los tres: luces = musica (los LED toman los colores del diseño y se mueven con las notas en Música) o "
                        "pantalla (espejo); uso = auto (completo al ver Música, solo audio al trabajar o jugar), completo o audio; barra = dónde va la barra musical: abajo, izquierda, derecha, arriba o no. Manda SOLO lo que cambia."),
        "args": '{"estilo": "vitrina", "fondo": "videos", "letra": "sube"}',
        "validar": lambda args, cfg, ctx: _estilo_musica().validar(args),
        "ejecutar": lambda cfg, ctx, **args: _estilo_musica().ejecutar(**args),
        "deshacer": lambda cfg, prev: _estilo_musica().deshacer(prev),
        "revertir": "Música vuelve al diseño, fondo, letra y colores que tenía.",
    },
    "ordenar_escritorios": {
        "descripcion": ("Cambia el NOMBRE de escritorios guardados de Norbanner y/o los deja vacíos (sin widgets). "
                        "renombrar = {nombre actual: nombre nuevo} (todos a la vez); vaciar = nombres (los que "
                        "quedan después de renombrar). configurar = para qué es cada escritorio y qué pone Luna al entrar: "
                        "{nombre: {uso: jugar | musica | diario | trabajo | peliculas | descanso, luces: espejo | vivo | efecto | "
                        "pantalla | apagar, ventiladores: silencio | normal | juego, rendimiento: max | balanced | visual}}; "
                        "solo el uso = con lo recomendado para ese uso; vacío = como siempre."),
        "args": '{"renombrar": {"Limpio": "Home"}, "vaciar": []} o {"configurar": {"Home": {"uso": "trabajo"}}}',
        "validar": lambda args, cfg, ctx: widgets_luna.validar_nombres(args),
        "ejecutar": lambda cfg, ctx, renombrar=None, vaciar=(), configurar=None:
            widgets_luna.ordenar(cfg, renombrar, vaciar, configurar),
        "deshacer": lambda cfg, prev: norbanner.deshacer(cfg, prev),
        "revertir": "Los escritorios vuelven a sus nombres y widgets de antes.",
    },
    "actualizar_norbanner": {
        "descripcion": ("Actualiza Moon: Ollama revisa TODO el código nuevo del autor de Norbanner y lo escribe en Moon, en una copia; "
                        "compila, prueba y regresa sola si truena. version = \"ultima\", \"actual\" (solo recompilar Moon) o \"github\" (poner el Moon ya compilado del repositorio de Luna). NO es "
                        "para cambiar ajustes."),
        "args": '{"version": "ultima"}',
        "validar": lambda args, cfg, ctx: norbanner_update.validar(args),
        "ejecutar": lambda cfg, ctx, version="ultima": _norbanner_ejecutar(cfg, version),
        "deshacer": lambda cfg, prev: (norbanner_luna.deshacer(cfg, prev) if (prev or {}).get("luna")
                                       else norbanner_update.deshacer(cfg, prev)),
        "revertir": "Regresa los programas de Norbanner y el código de Luna como estaban.",
    },
    "instalar_skin": {
        "descripcion": "Camino 1 de replicar: instala tal cual un .rmskin original encontrado (abre el instalador de Rainmeter).",
        "args": '{"url": "<una descarga de la lista de candidatos>"}',
        "validar": _opcion("url", lambda cfg, ctx: [c["descarga"] for c in ctx.get("candidatos", []) if c["descarga"]]),
        "ejecutar": lambda cfg, ctx, url: (diseno_mod.instalar_skin(cfg, url), None),
        "deshacer": None,
        "revertir": "Quítalo desde Rainmeter > Administrar (los skins descargados pueden traer acciones propias: revisa el instalador).",
    },
    "tema": {
        "descripcion": "Modo oscuro o claro de Windows y de las apps (solo tu usuario, sin admin).",
        "args": '{"modo": "oscuro"|"claro"}', "validar": _opcion("modo", lambda cfg, ctx: ["oscuro", "claro"]),
        "ejecutar": lambda cfg, ctx, modo: diseno_mod.tema(modo),
        "deshacer": lambda cfg, prev: (diseno_mod.poner_tema(prev), "Tema anterior restaurado.")[1],
        "revertir": "Vuelve a poner los valores de tema que había (están en el historial).",
    },
    "modo_juego": {
        "descripcion": "Libera recursos para jugar: descarga los modelos de la VRAM, plan Máximo rendimiento y, opcional, pausa Rainmeter. activar=false lo revierte.",
        "args": '{"activar": true|false, "pausar_widgets": true|false}', "validar": _modo_juego_valido,
        "ejecutar": lambda cfg, ctx, activar, pausar_widgets=False: (diseno_mod.modo_juego(cfg, activar, pausar_widgets), None),
        # No se deshace desde el historial, pero la bitácora guarda cómo estaba antes.
        "antes": lambda cfg: {"plan_energia": optimizacion.plan_activo(), "rainmeter_corriendo": programas.corriendo("Rainmeter.exe")},
        "deshacer": None, "revertir": "Pide 'quita el modo juego'.",
    },
    "deshacer": {
        "descripcion": "Deshace una acción del historial por su índice.",
        "args": '{"indice": n}', "validar": _deshacer_valido,
        "ejecutar": lambda cfg, ctx, indice: (deshacer(cfg, indice), None),
        "deshacer": None, "revertir": "Vuelve a pedir la acción original.",
    },
    "reparar": {
        "descripcion": ("Solución de errores del escritorio: arregla lo que no cuadra con el diseño guardado (mods de "
                        "Windhawk desactivados o con ajustes viejos, widgets apagados, skins de ejemplo, TranslucentTB "
                        "cerrado, barra que no se oculta, animaciones, vigía detenida). Úsalo si dicen que algo falla, "
                        "no sale o se ve mal. problemas = claves de la lista de errores encontrados."),
        "args": json.dumps({"problemas": list(CLAVES_REPARAR)}),
        "validar": _subconjunto("problemas", lambda cfg, ctx: CLAVES_REPARAR),
        "ejecutar": lambda cfg, ctx, problemas: (_reparar().reparar(cfg, problemas), None),
        "deshacer": None, "revertir": "Solo deja las cosas como dice el diseño guardado; para otro diseño, pídelo.",
    },
    "reaplicar_todo": {
        "descripcion": "Reaplica todo lo guardado en config/windows (para dejar igual una instalación nueva de Windows).",
        "args": "{}", "validar": _sin_args,
        "ejecutar": lambda cfg, ctx: (reaplicar(cfg), None),
        "deshacer": None, "revertir": "Deshaz cada acción desde el historial.",
    },
}
diseno_mod = diseno

# Tool set de cada dominio. El agente de un dominio NUNCA ve las herramientas del otro (contexto de 4096 tokens y
# menos margen para equivocarse). Una herramienta nueva = una entrada en HERRAMIENTAS + su nombre aquí.
DOMINIO = {
    "optimizacion": ("telemetria", "servicios", "ajustes_juego", "quitar_inicio", "quitar_apps", "plan_energia",
                     "modo_juego", "ventiladores", "rendimiento_automatico", "obs_vivo", "deshacer"),
    "diseno": ("norbanner", "actualizar_norbanner", "escritorio", "fondo_video", "adaptar_widgets", "editar_panel", "bordes", "barra", "diseno", "tema", "reparar",
               "instalar_programa", "instalar_skin", "luces", "ajustar_luces", "widgets_luna", "ordenar_escritorios", "deshacer",
               "reaplicar_todo", "letra_motion", "estilo_musica"),
}
assert all(set(v) <= set(HERRAMIENTAS) for v in DOMINIO.values())


def catalogo(solo=None):
    """solo = nombres a mostrar (el contexto del modelo es de 4096 tokens: no se gastan en herramientas que no vienen al caso)."""
    return "\n".join(f"- {n}: {h['descripcion']} Args: {h['args']}" for n, h in HERRAMIENTAS.items() if not solo or n in solo)


def completar_plan(plan, ctx):
    """Arreglos que no necesitan a la IA (el modelo los olvidaba y gastaba intentos):
    - antes de un diseño, instala los programas que le falten;
    - quita un diseño idéntico al actual (no cambiaría nada) y acciones repetidas;
    - una "acción" explicacion (el modelo la inventa para avisar algo) pasa al texto de la explicación.
    Cualquier otra herramienta desconocida se deja: validar_plan la rechaza."""
    acciones = plan.get("acciones") if isinstance(plan, dict) else None
    if not isinstance(acciones, list):
        return plan
    nuevas, habra, avisos = [], set(ctx.get("instalados", [])), []
    for a in acciones:
        if not isinstance(a, dict):
            nuevas.append(a)
            continue
        args = a.get("args") or {}
        if a.get("herramienta") == "explicacion" and isinstance(args, dict):
            avisos += [str(v) for v in args.values()]
            continue
        if a in nuevas:
            continue
        if a.get("herramienta") == "instalar_programa":
            habra.add(args.get("programa"))
        if a.get("herramienta") == "diseno" and isinstance(args.get("diseno"), dict):
            if "diseno" in ctx and args["diseno"] == ctx["diseno"]:
                continue
            for p in diseno.faltan_programas(args["diseno"]):
                if p not in habra:
                    nuevas.append({"herramienta": "instalar_programa", "args": {"programa": p}})
                    habra.add(p)
        nuevas.append(a)
    explicacion = plan.get("explicacion", "")
    explicacion += "".join(f"\n{t}" for t in avisos if t not in explicacion)
    return {**plan, "acciones": nuevas, "explicacion": explicacion}


def validar_plan(plan, cfg, ctx):
    """None si el plan es válido. Revisa cada acción y que los programas que pide el diseño estén
    instalados o se instalen ANTES en el mismo plan."""
    acciones = plan.get("acciones") if isinstance(plan, dict) else None
    if not isinstance(acciones, list):
        return 'El plan debe ser {"acciones": [{"herramienta": ..., "args": {...}}], "explicacion": "..."}.'
    habra = set(ctx.get("instalados", []))
    for i, a in enumerate(acciones, 1):
        if not isinstance(a, dict) or not isinstance(a.get("args") or {}, dict):
            return f'Acción {i}: debe ser {{"herramienta": "...", "args": {{...}}}}.'
        nombre, args = a.get("herramienta"), a.get("args") or {}
        if nombre not in HERRAMIENTAS or (ctx.get("solo") and nombre not in ctx["solo"]):
            return f"Acción {i}: '{nombre}' no está en la lista permitida."
        motivo = HERRAMIENTAS[nombre]["validar"](args, cfg, ctx)
        if motivo:
            return f"Acción {i} ({nombre}): {motivo}"
        if nombre == "instalar_programa":
            habra.add(args["programa"])
        if nombre == "diseno":
            falta = [p for p in diseno.faltan_programas(args["diseno"]) if p not in habra]
            if falta:
                return f"Acción {i}: el diseño necesita {falta}; agrega antes instalar_programa para cada uno."
    return None


def ejecutar(cfg, ctx, accion, origen="disenador"):
    """Solo llamar tras validar_plan(), el verificador y tu confirmación.
    Anota en el historial (para deshacer) y SIEMPRE en la bitácora (qué, cuándo, valor anterior, resultado)."""
    nombre, args = accion["herramienta"], accion.get("args") or {}
    h = HERRAMIENTAS[nombre]
    antes = h["antes"](cfg) if "antes" in h else None
    try:
        resultado, prev = h["ejecutar"](cfg, ctx, **args)
    except Exception as e:
        sistema.bitacora(nombre, "falló", args, antes, f"{type(e).__name__}: {e}", origen)
        raise
    if h["deshacer"] and prev is not None:
        sistema.anotar(nombre, args, prev, resultado)
    sistema.bitacora(nombre, "aplicado", args, prev if prev is not None else antes, resultado, origen)
    return resultado


def deshacer(cfg, indice):
    hist = sistema.historial()
    e = hist[indice]
    texto = HERRAMIENTAS[e["herramienta"]]["deshacer"](cfg, e["deshacer"])
    e["deshecho"] = True
    sistema.guardar_historial(hist)
    sistema.bitacora(e["herramienta"], "deshecho", e["args"], e["deshacer"], texto, origen=f"deshacer #{indice}")
    return texto


def reaplicar(cfg):
    """Repite en orden lo aplicado y no deshecho; el diseño, solo el último (diseno.json)."""
    log = []
    ctx = {}
    for e in sistema.historial():
        # editar_panel también se salta: sus cambios ya están en diseno.json; repetirlos duplicaba tarjetas
        # ("agregar Programas en Ejecución" otra vez) al reaplicar en el Windows reinstalado (2026-12-08).
        if e["deshecho"] or e["herramienta"] in ("diseno", "editar_panel"):
            continue
        if e["herramienta"] == "quitar_inicio" and "inicio" not in ctx:
            ctx["inicio"] = _inicio().listar(cfg)  # sin la lista, quitar_inicio fallaba con KeyError 'inicio'
        try:  # sin anotar en el historial: ya está ahí (si no, cada reaplicado lo duplicaría)
            texto = HERRAMIENTAS[e["herramienta"]]["ejecutar"](cfg, ctx, **e["args"])[0]
            sistema.bitacora(e["herramienta"], "aplicado", e["args"], None, texto, origen="reaplicar")
            log.append(str(texto))
        except Exception as ex:
            sistema.bitacora(e["herramienta"], "falló", e["args"], None, ex, origen="reaplicar")
            log.append(f"{e['herramienta']}: falló ({ex})")
    actual = diseno.actual()
    if actual != diseno.VACIO:
        texto = diseno.aplicar(actual, cfg, previo=diseno.VACIO)[0]
        sistema.bitacora("diseno", "aplicado", {"diseno": actual}, None, texto, origen="reaplicar")
        log.append(texto)
    return "\n".join(log)
