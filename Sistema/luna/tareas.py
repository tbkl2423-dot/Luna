"""Las tareas que Luna (Ollama) puede pedirle al código (2026-12-29, usuario: "esto lo debe hacer Ollama, no un Py").

Antes, cuando el modelo ya había escogido el área, expresiones regulares volvían a leer la frase y decidían qué correr. Ahora el
modelo escoge la tarea y sus datos de una lista cerrada; el código solo la corre, pide el s/N y comprueba los datos.

Una tarea nueva = una entrada en TAREAS. No se agregan frases aquí: las frases se enseñan en aprender.py."""
import json
import re
from importlib import import_module
from typing import Literal

from pydantic import BaseModel, create_model

OTRA = "otra_cosa"
NO_DICE = "no_dice"
CANCELADO = "Cancelado: no cambié nada."


class C:
    """Lo que recibe cada tarea."""

    def __init__(self, cfg, confirmar, pedido, args=None):
        self.cfg, self.confirmar, self.pedido, self.args = cfg, confirmar, pedido, args or {}

    def dato(self, nombre, si_no=None):
        v = self.args.get(nombre)
        return si_no if v in (None, "", NO_DICE) else v

    def permiso(self, que, revertir):
        """Muestra qué va a pasar con el formato de los planes (el chat lo compara antes de aceptar tu «sí»)."""
        print(f"\nPlan: {que}\n\n[1/1] {que}\n  Argumentos: {json.dumps(self.args, ensure_ascii=False)}\n  Cómo revertir: {revertir}")
        return self.confirmar()


def _entrada(texto=""):
    from .consola import entrada
    return entrada(texto).strip().lstrip("\ufeff").lower()


def _si_terminal(texto=""):
    return _entrada(texto) in ("s", "si", "sí")


def _r(texto, bien=True):
    return {"agente": "luna", "respuesta": texto, "aprobado": bien, "intentos": 0}


def _modulo(nombre, funcion, **fijo):
    return lambda c: getattr(import_module(f"luna.{nombre}"), funcion)(**fijo)


def _con_cfg(nombre, funcion, **fijo):
    return lambda c: getattr(import_module(f"luna.{nombre}"), funcion)(c.cfg, **fijo)


# ---------------------------------------------------------------- pruebas (solo miden)
def _stream(c):
    from . import prueba_stream as p
    return "\n\n".join(x for x in (p.correr(c.cfg), p._canal_fondo(c.cfg)) if x)


def _stream_continuo(c):
    from . import monitoreo_juegos as m
    if m.activo(c.cfg):
        return _stream(c) + "\n\nEl test continuo ya está activo y revisa el stream cada minuto mientras OBS esté abierto."
    return _stream(c) + "\n\n" + m.iniciar(c.cfg)


def _juegos_y_stream(c):
    from . import monitoreo_juegos
    return _stream(c) + "\n\n" + monitoreo_juegos.iniciar(c.cfg)


def _parar_test(c):
    """El que esté corriendo: eso se mira, no se adivina por la frase."""
    from . import monitoreo_juegos, prueba_entorno, prueba_musica
    textos = [m.resultados(parar=True) for m in (prueba_musica, prueba_entorno) if m.corriendo()]
    if not textos or monitoreo_juegos.activo(c.cfg):
        textos.append(monitoreo_juegos.detener(c.cfg))
    return "\n\n".join(textos)


def _youtube(c):
    from . import prueba_stream
    return prueba_stream.correr(c.cfg, f"revisa youtube {c.dato('enlace', '')}")


def _router(c):
    from . import red_router
    return red_router.informe(c.cfg, bool(c.dato("con_carga")), router=True, avisar=lambda t: print(t, flush=True))


def _internet(c):
    from . import sensores
    print("  [sensores] red: latencia, jitter, pérdida y prueba de velocidad")
    texto = sensores.red_ia(c.cfg, medir_velocidad=True)
    from . import red_ia
    print("  [sensores] red: abro conexiones nuevas y las comparo con una ya abierta")
    return texto + "\n\n" + red_ia.revisar(c.cfg, forzar=True)[1]


def _partida(c):
    from . import partida
    return partida.registrar(c.dato("etiqueta", "sin_ia"))


def _probar_perfil(c):
    from . import prueba_fortnite as p
    if not c.dato("perfil"):
        return p.preparar_registro(c.cfg)
    if not c.permiso(f"Pongo el perfil {c.args['perfil']} en Fortnite y preparo su prueba", "queda un respaldo de la configuración anterior"):
        return CANCELADO
    return p.preparar(c.args["perfil"], c.cfg)


def _todos_los_perfiles(c):
    from . import prueba_fortnite as p
    juego = c.dato("juego", "fortnite")
    if not c.permiso(f"Pruebo los perfiles de {juego.title()} uno por uno (cambia sus gráficos entre partidas)",
                     "queda un respaldo de cada configuración anterior"):
        return CANCELADO
    return p.preparar_campana(c.cfg, objetivo=c.dato("objetivo", "ambos"), juego=juego)


def _resultado_perfiles(c):
    from . import prueba_fortnite as p
    return p.ultimo_informe(c.cfg, juego=c.dato("juego", "fortnite"))


def _medir_roblox(c):
    from . import prueba_fortnite as p
    return p.preparar_roblox("medicion", c.cfg)


def _probar_panel(c):
    from . import pruebas_panel, pruebas_todo
    parte = c.dato("parte", "todo")
    if parte == "hora":
        return pruebas_panel.probar_hora(c.cfg)
    if not c.permiso("Pruebo el panel con clics de verdad: moveré el mouse unos minutos, no lo uses mientras tanto", "no cambia nada"):
        return "Prueba cancelada."
    return pruebas_todo.probar_todo(c.cfg) if parte == "todo" else pruebas_panel.probar_cierre(c.cfg)


def _fps(c):
    from . import fps
    return fps.correr(confirmar=lambda *a: c.confirmar())


# ---------------------------------------------------------------- OBS
def _configurar_obs(c):
    from . import obs
    return _r(*obs.configurar(c.cfg, c.confirmar))


def _obs_en_vivo(c):
    from . import obs_vivo
    return obs_vivo.arreglar(c.cfg, c.confirmar) or _configurar_obs(c)  # con OBS cerrado se arreglan sus perfiles


def _audio(corregir):
    def correr(c):
        from . import obs
        try:
            analisis = obs.analizar_audio(c.dato("archivo") or obs.ultima_grabacion(c.cfg))
            texto = f"Grabación analizada: {analisis['archivo']}\n" + "\n".join(analisis["hallazgos"])
            if corregir:
                print("\n" + texto)
                if not c.permiso("Ajusto los volúmenes de OBS según esa grabación", "luna obs revertir"):
                    return texto + "\n" + CANCELADO
                texto += "\n" + obs.aplicar_niveles_audio(analisis)
            return texto
        except (OSError, RuntimeError, ValueError) as error:
            return _r(f"No pude analizar o configurar el audio: {error}", False)
    return correr


def _guardar_canal(c):
    from . import canal
    return canal.guardar_canal(c.cfg, c.args["enlace"])


def _revisar_canal(c):
    from . import canal
    print("  [canal] leyendo tus directos del canal y midiendo imagen y sonido (puede tardar)...")
    cache = canal.cargar_cache(c.cfg)
    texto = canal.revisar_canal(c.cfg, a_fondo=bool(c.dato("a_fondo")), confirmar=c.confirmar, cache=cache)
    canal.guardar_cache(c.cfg, cache)
    return texto


def _revertir_obs(c):
    from . import obs
    return obs.revertir(c.cfg, lambda *a: c.confirmar())


# ---------------------------------------------------------------- optimizar
def _limpiar(c):
    from . import optimizar
    if not c.dato("todo") or not _dicho("todo", c.pedido):  # sin preguntar una por una solo si lo escribió
        return optimizar.limpiar(c.cfg)
    if not c.permiso("Desinstalo los programas que no usas y mando a la Papelera los restos de los que ya no están",
                     "los restos quedan en la Papelera; los programas se vuelven a instalar"):
        return CANCELADO
    return optimizar.limpiar(c.cfg, True)


def _quitar_marca(c):
    from . import limpieza
    return limpieza.quitar_marca(c.cfg, c.pedido, lambda *a: c.confirmar())


def _forzar(c):
    from . import limpieza
    if not c.permiso("Borro por completo las carpetas que quedaron en uso de lo que nombras (no van a la Papelera)", "no se puede deshacer"):
        return CANCELADO
    return limpieza.forzar(c.cfg, c.pedido) or "No tengo anotada ninguna carpeta en uso de eso."


def _perfil_windows(c):
    from . import perfiles
    nombre = c.dato("nombre")
    return perfiles.aplicar(nombre, c.cfg, c.confirmar) if nombre else perfiles.listar(c.cfg)


def _fortnite(c):
    from . import optimizar_juego
    perfil = c.dato("perfil")
    if not perfil:
        return optimizar_juego.correr(c.cfg, elegir=lambda p: _entrada(p)[:1])
    if not c.permiso(f"Pongo en Fortnite el perfil {perfil}, armado con tus partidas medidas", "queda un respaldo de la configuración"):
        return CANCELADO
    return optimizar_juego.aplicar_perfil(perfil)


def _fortnite_rehacer(c):
    from . import optimizar_juego
    return optimizar_juego.correr(c.cfg, elegir=lambda p: _entrada(p)[:1], rehacer=True)


def _juego(cual):
    def correr(c):
        from . import juegos_ia
        return juegos_ia.ajustar(cual, c.pedido, c.cfg, c.confirmar)
    return correr


def _prioridad(c):
    from . import prioridad_juegos as p
    if c.dato("accion") == "quitar":
        if not c.permiso("Regreso los juegos a su prioridad normal", "pide otra vez la prioridad alta"):
            return CANCELADO
        return p.quitar([j["exe"] for j in p.buscar()])
    return p.correr(confirmar=lambda *a: c.confirmar())


def _retirar_disco(c):
    from . import retirar_disco
    if not re.search(rf"\b{c.args['letra']}\b", c.pedido, re.I):  # la letra tiene que venir del usuario
        return "¿Qué disco quieres sacar? Dime su letra. No cambié nada."
    return retirar_disco.correr(c.args["letra"], None, _si_terminal)  # va paso por paso: solo en la terminal


# ---------------------------------------------------------------- drivers y piezas
def _consumo(c):
    from . import sensores, vigia
    historial = vigia.historial_texto(c.cfg, horas=24)
    return sensores.reporte_consumo(c.cfg) + (f"\n\nHistorial (Vigía):\n{historial}" if historial else "")


def _mouse(c):
    from . import mouse_fabricante
    return mouse_fabricante.texto(mouse_fabricante.leer())


def _perifericos(c):
    from . import perifericos
    return perifericos.texto(perifericos.detectar())


def _perifericos_apps(c):
    from . import perifericos
    return perifericos.instalar_faltantes(confirmar=lambda p="": "s" if c.confirmar(p) else "n")


def _vhub(c):
    from . import perifericos
    if not c.permiso("Instalo V HUB del fabricante (reviso su firma) y configuro el teclado Neon75", "se desinstala desde Windows"):
        return CANCELADO
    return perifericos.bajar_y_configurar()


def _fabricantes(c):
    from . import fabricantes
    return fabricantes.texto(fabricantes.inventario())


def _inf(c):
    from . import drivers
    if not c.permiso(f"Aplico el controlador {c.args['archivo']} con Windows", "Administrador de dispositivos, controlador anterior"):
        return CANCELADO
    return drivers.instalar_inf(c.args["archivo"])


# ---------------------------------------------------------------- escritorio
def _plan(c, explicacion, acciones):
    from . import herramientas
    from .agentes import windows as w
    w._ctx.clear()
    w._ctx.update({"solo": tuple(dict.fromkeys([a["herramienta"] for a in acciones] + ["deshacer"])), "peticion": c.pedido,
                   "instalados": ["norbanner"], "dominio": "diseno"})
    plan = {"explicacion": explicacion, "acciones": acciones}
    if error := herramientas.validar_plan(plan, c.cfg, w._ctx):
        return _r(f"No pude preparar el cambio. {error}", False)
    return w.entregar(json.dumps(plan, ensure_ascii=False), c.cfg, c.confirmar)


def _moon(version):
    def correr(c):
        from .agentes import windows
        p = windows.plan_actualizar(version)
        return _plan(c, p["explicacion"], p["acciones"])
    return correr


def _novedades(c):
    from .herramientas import norbanner
    try:
        return norbanner.novedades()
    except Exception as e:  # noqa: BLE001 - sin internet o GitHub caído: se dice claro
        return f"No pude revisar las novedades de Norbanner ({e})."


def _reparar(solo=None):
    def correr(c):
        from .herramientas import reparar
        print("  [Luna] reviso el escritorio contra tu diseño...")
        problemas = [p for p in reparar.diagnosticar(c.cfg) if not solo or p["clave"] == solo]
        if not problemas:
            return ("Revisé el escritorio y todo está como dice tu diseño (mods, widgets, barra, vigía). Dime qué ves mal exactamente "
                    "y lo cambio.")
        return _plan(c, "Encontré esto:\n" + "\n".join(f"- {p['texto']}" for p in problemas),
                     [{"herramienta": "reparar", "args": {"problemas": list(dict.fromkeys(p["clave"] for p in problemas))}}])
    return correr


def _musica(reparar):
    def correr(c):
        from . import diagnostico_musica as d
        texto, con_parche = d.revisar()
        if not reparar:
            return texto
        if con_parche:
            return d.reparar_reloj() + "\n" + d.revisar()[0]
        return _plan(c, texto, [{"herramienta": "actualizar_norbanner", "args": {"version": "actual"}}])
    return correr


def _encimados(c):
    from .herramientas import widgets_luna
    texto = widgets_luna.encimados()
    if not texto:
        return "Revisé los widgets del escritorio puesto: ninguno se encima ni se sale de la pantalla."
    return _plan(c, f"{texto} Pongo cada widget de Luna en su lugar, con el tamaño que cabe.",
                 [{"herramienta": "reparar", "args": {"problemas": ["widgets_encimados"]}}])


def _colores(c):
    from .herramientas import fondo
    texto = fondo.colores_de_pantalla()
    if not texto:
        return "Los colores de los widgets ya salen de tu fondo de pantalla."
    return _plan(c, f"{texto} Saco un cuadro de tu fondo para que los colores salgan de él.",
                 [{"herramienta": "reparar", "args": {"problemas": ["colores_fondo"]}}])


def _fondo(c):
    from .agentes import windows
    p = windows.fondo_plan(c.args["nombre"], c.cfg)
    return p if isinstance(p, str) else _plan(c, p["explicacion"], p["acciones"])


def _agente(dominio, grupo=()):
    """El agente del modelo con SOLO esas herramientas (en 4096 tokens no caben todas)."""
    def correr(c):
        from . import cadena
        from .agentes import windows
        marca = windows.GRUPO.set(tuple(grupo))
        try:
            return cadena.con_limpieza(c.pedido, c.cfg, c.confirmar, dominio)
        finally:
            windows.GRUPO.reset(marca)
    return correr


PERFILES_JUEGO = ("Máximo rendimiento", "Competitivo", "Rendimiento", "Equilibrado", "Calidad")
JUEGO = {"juego": (("fortnite", "roblox"), "de qué juego")}
ENLACE = {"enlace": ("texto", "la dirección web o el @canal que escribió")}
ARCHIVO = {"archivo": ("texto", "ruta del archivo que escribió")}

# área -> {tarea: (qué hace, función, datos que lleva, datos obligatorios)}
TAREAS = {
    "pruebas": {
        "juegos_empezar": ("empezar el test de juegos: sigue midiendo hasta que diga que pare", _con_cfg("monitoreo_juegos", "iniciar")),
        "juegos_y_stream": ("test de juegos Y de stream, los dos", _juegos_y_stream),
        "test_como_va": ("cómo va o si sigue corriendo el test que ya empezó", _con_cfg("monitoreo_juegos", "estado")),
        "test_parar": ("PARAR, detener, cancelar o terminar cualquier test que está corriendo: de juegos, stream, música o profundo («para el test»)", _parar_test),
        "juego_abierto": ("avisa que ya abrió un juego y que lo puedes ver: mirarlo y medirlo ahora", _con_cfg("prueba_stream", "correr_juegos")),
        "stream_revisar": ("test de stream: si la PC, OBS y la red están listas para el directo", _stream),
        "stream_continuo": ("test CONTINUO del stream, que no pare", _stream_continuo),
        "stream_resultados": ("ya terminó su directo y quiere los resultados", _con_cfg("prueba_stream", "resultados")),
        "stream_youtube": ("revisar cómo se ve su directo en YouTube", _youtube, ENLACE),
        "musica_empezar": ("test del escritorio de Música: letra, disco, botones", _modulo("prueba_musica", "empezar")),
        "musica_resultados": ("ver qué salió en el test de música, sin pararlo", _modulo("prueba_musica", "resultados")),
        "escritorios_empezar": ("test de los escritorios (incluye el área de música)", _modulo("prueba_escritorios", "empezar")),
        "escritorios_resultados": ("resultados del test de los escritorios", _modulo("prueba_escritorios", "resultados")),
        "entorno_empezar": ("test profundo del entorno: video, audio, luces, sensores", _modulo("prueba_entorno", "empezar")),
        "entorno_resultados": ("ver qué salió en el test profundo, sin pararlo", _modulo("prueba_entorno", "resultados")),
        "router": ("medir el router: respuesta, pérdidas y latencia", _router, {"con_carga": (bool, "pide medir bajo carga")}),
        "internet": ("medir la velocidad, el ping o el estado de internet, o por qué falla o las páginas tardan", _internet),
        "partida_grabar": ("grabar una partida segundo a segundo", _partida, {"etiqueta": (
            ("maximo", "competitivo", "rendimiento", "equilibrado", "calidad", "con_ia"), "con qué perfil juega")}),
        "partida_terminar": ("ya acabó su partida: terminar la grabación", _modulo("partida", "detener")),
        "partida_observar": ("vigilar la PC durante la partida", _modulo("observador", "observar")),
        "fortnite_medir": ("medir los FPS de Fortnite, como está o con un solo perfil", _probar_perfil, {"perfil": (PERFILES_JUEGO, "perfil que nombró")}),
        "roblox_medir": ("preparar una prueba de 10 minutos de Roblox", _medir_roblox),
        "minecraft_medir": ("medir Minecraft Java como está", _modulo("medir_stream_minecraft", "correr")),
        "perfiles_calibrar": ("calibrar un juego: probar sus perfiles y recomendar el mejor", _todos_los_perfiles,
                              {**JUEGO, "objetivo": (("competitivo", "entretenimiento"), "para qué juega")}),
        "perfiles_resultado": ("cómo le fue o qué resultó de una prueba de Fortnite o Roblox que ya hizo", _resultado_perfiles, JUEGO),
        "fps_modo_juego": ("comparar los FPS con y sin el modo juego", _fps),
        "panel": ("probar el panel de tarjetas: reloj, la × de cerrar programas o todo", _probar_panel,
                  {"parte": (("hora", "cerrar_programas", "todo"), "qué parte")}),
    },
    "obs": {
        "configurar_obs": ("configurar o arreglar OBS: resolución, bitrate, grabación", _configurar_obs),
        "arreglar_en_vivo": ("algo se ve o se oye mal en el directo que está haciendo AHORA", _obs_en_vivo),
        "medir_sesion": ("comparar cómo salió el último directo o grabación con los anteriores", _con_cfg("obs", "comparar_sesiones")),
        "medir_audio": ("medir el volumen de una grabación, sin cambiar nada", _audio(False), ARCHIVO),
        "corregir_audio": ("ajustar los volúmenes de OBS según una grabación", _audio(True), ARCHIVO),
        "revertir_obs": ("regresar OBS a como estaba antes de los cambios de Luna", _revertir_obs),
        "guardar_canal": ("dice cuál es la dirección de su canal", _guardar_canal, ENLACE, ("enlace",)),
        "revisar_canal": ("revisar si los directos de su canal se ven y se escuchan bien", _revisar_canal,
                          {"a_fondo": (bool, "pide todos, el volumen, o que lo revise bien")}),
        "resultado_canal": ("cómo va o qué encontró la revisión del canal que ya empezó", _con_cfg("canal", "resultado_fondo")),
        "resultados_directo": ("resultados del directo que acaba de terminar", _con_cfg("prueba_stream", "resultados")),
    },
    "optimizar": {
        "optimizar_todo": ("optimizar o acelerar la PC completa, sin nombrar un juego", _con_cfg("optimizar", "correr")),
        "limpiar": ("limpiar basura, restos y programas que no usa", _limpiar, {"todo": (bool, "dijo que limpie TODO")}),
        "desinstalar": ("quitar un programa o una marca que nombra", _quitar_marca),
        "forzar_borrado": ("forzar el borrado de lo que quedó en uso", _forzar),
        "arranque": ("revisar qué programas arrancan con Windows", _con_cfg("inicio", "correr")),
        "procesos_de_fondo": ("revisar los procesos de fondo al jugar", _con_cfg("procesos", "correr")),
        "perfil_windows": ("poner un perfil de WINDOWS por su nombre, o ver cuáles hay; si nombra un juego no es este", _perfil_windows, {"nombre": ("perfiles", "cuál")}),
        "fortnite": ("ajustar los gráficos de Fortnite", _fortnite, {
            "perfil": (PERFILES_JUEGO, "el que cumple lo que pide: más FPS = Máximo rendimiento; competir = Competitivo; que se vea bien = Calidad")}),
        "fortnite_rehacer": ("volver a crear desde cero los perfiles de Fortnite que Luna ya armó", _fortnite_rehacer),
        "minecraft": ("ajustar los gráficos de Minecraft, también con un perfil", _juego("minecraft")),
        "roblox": ("ajustar los gráficos de Roblox", _juego("roblox")),
        "prioridad_juegos": ("prioridad alta de Windows para los juegos", _prioridad, {"accion": (("poner", "quitar"), "ponerla o quitarla")}),
        "retirar_disco": ("sacar o desconectar un disco pasando antes sus datos", _retirar_disco,
                          {"letra": (tuple("CDEFGHIJKLMNOPQRSTUVWXYZ"), "letra del disco que nombró")}, ("letra",)),
        "servicios_de_windows": ("quitar o apagar servicios de Windows, telemetría o publicidad", _agente("optimizacion")),
        OTRA: ("plan de energía, u otra cosa que no está arriba", _agente("optimizacion")),
    },
    "drivers": {
        "revisar_drivers": ("revisar los drivers y si conviene actualizarlos", _agente("diagnostico")),
        "diagnostico": ("diagnóstico de salud completo de la PC", _con_cfg("salud", "diagnostico")),
        "consumo": ("qué programa está gastando la PC o por qué va lenta", _consumo),
        "mouse": ("medir el mouse: DPI y Hz", _mouse),
        "perifericos": ("ver qué periféricos tiene conectados", _perifericos),
        "programas_de_perifericos": ("instalar los programas oficiales de sus periféricos", _perifericos_apps),
        "teclado_neon75": ("instalar V HUB y configurar el teclado VGN Neon75", _vhub),
        "fabricantes": ("los programas oficiales de sus componentes", _fabricantes),
        "instalar_inf": ("instalar un controlador .inf que tiene en un archivo", _inf, ARCHIVO, ("archivo",)),
    },
    "escritorio": {
        "reparar": ("algo del escritorio, la barra, el menú o los widgets falla, no sale o se quedó pegado", _reparar()),
        "quitar_recuadro": ("salió un recuadro o cuadro raro en el escritorio", _reparar("recuadro")),
        "widgets_encimados": ("los widgets se enciman o se tapan entre sí", _encimados),
        "colores_del_fondo": ("los colores de los widgets no salen del fondo de pantalla", _colores),
        "reparar_musica": ("la letra va atrasada o la música del escritorio falla: arreglarlo", _musica(True)),
        "revisar_musica": ("solo saber si la letra y la música están bien", _musica(False)),
        "vigilancia_musica": ("qué ha hecho la vigilancia de la música y los LED", _modulo("vigia_musica", "informe")),
        "actualizar_moon": ("poner la versión nueva de Moon o Norbanner", _moon("ultima")),
        "recompilar_moon": ("volver a compilar o instalar Moon como está", _moon("actual")),
        "novedades_moon": ("solo saber qué trae de nuevo la actualización", _novedades),
        "poner_fondo": ("poner un video o imagen suyo de fondo", _fondo, {"nombre": ("texto", "nombre o ruta del archivo")}, ("nombre",)),
        "widgets": ("poner, quitar o acomodar widgets: reloj, calendario, gráficas, chat, música", _agente("diseno", ("widgets_luna", "norbanner", "deshacer"))),
        "estilo_musica": ("cómo se ve el escritorio Música: disco, sona o vitrina, tamaño de la letra y controles", _agente("diseno", ("estilo_musica", "deshacer"))),
        "edits_de_musica": ("los videos con la letra de sus canciones favoritas", _agente("diseno", ("letra_motion", "deshacer"))),
        "luces": ("las luces LED de la PC", _agente("diseno", ("luces", "ajustar_luces", "deshacer"))),
        "barra_y_ajustes": ("la barra, el menú de apps, el marco o un ajuste de Moon", _agente("diseno", ("norbanner", "deshacer"))),
        "cambiar_escritorio": ("poner otro escritorio, o cambiarle el nombre", _agente("diseno", ("escritorio", "ordenar_escritorios", "deshacer"))),
        "bordes": ("el color de los bordes de las ventanas", _agente("diseno", ("bordes", "deshacer"))),
        "tema": ("modo oscuro o claro de Windows", _agente("diseno", ("tema", "deshacer"))),
        OTRA: ("copiar un diseño de una imagen o enlace, o algo que no está arriba", _agente("diseno")),
    },
}


def _entradas(area, pedido, cfg):
    """Las tareas del área; en escritorio, también los pedidos parecidos que el usuario ya enseñó (el modelo dice si es ese)."""
    lista = dict(TAREAS[area])
    if area == "escritorio":
        from .agentes import windows
        otra = lista.pop(OTRA)
        for i, p in enumerate(windows.pedidos_parecidos(pedido)):
            lista[f"ya_ensenado_{i + 1}"] = (f"exactamente este pedido de antes: «{p['frase'][:110]}»",
                                             lambda c, p=p: _plan(c, p.get("sabe") or p["frase"], p["plan"]))
        lista[OTRA] = otra
    return lista


def _tipo(t, cfg):
    if t == "perfiles":
        t = tuple(cfg.get("perfiles") or ())
    return Literal[(*t, NO_DICE)] if isinstance(t, tuple) else bool if t is bool else str


def _dicho(valor, pedido):
    """¿El dato salió de lo que escribió el usuario? Una ruta, un enlace o un nombre no se inventan."""
    from .dominios import normal
    p = normal(pedido)
    return bool(valor.strip()) and all(x in p for x in normal(valor).split())


def elegir(cfg, area, pedido):
    """(tarea, datos) que escogió el modelo. Primero qué tarea; los datos se preguntan aparte y solo si lleva."""
    from . import cerebro, nucleo
    lista = _entradas(area, pedido, cfg)
    if OTRA not in lista:
        lista[OTRA] = ("ninguna de las de arriba", None)
    # Una sola pregunta, sin pedirle antes que explique: con un campo de texto delante ponía ahí la respuesta buena y luego elegía la
    # primera de la lista (34 de 56 frases; así, 10 de 11 de las que fallaban).
    cual = create_model("Tarea", __base__=BaseModel, tarea=(Literal[tuple(lista)], ...))
    opciones = {**{k: v for k, v in cerebro._opciones(cfg).items() if k != "temperature"}, "num_predict": 160}

    def preguntar(texto, esquema):
        return nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "user", "content": texto}], esquema, options=opciones)
    try:
        r = preguntar("Tareas:\n" + "\n".join(f"- {k}: {v[0]}" for k, v in lista.items()) + f"\n\nEl usuario escribió: «{pedido}»\n"
                      "¿Qué tarea hace eso?", cual).tarea
    except (ValueError, KeyError):
        return OTRA, {}
    tarea, datos = r, {}
    campos = lista[tarea][2] if len(lista[tarea]) > 2 else {}
    if campos:
        esquema = create_model("Datos", __base__=BaseModel, **{k: (_tipo(t, cfg), ...) for k, (t, _) in campos.items()})
        try:
            d = preguntar(f"El usuario escribió: «{pedido}»\nVas a: {lista[tarea][0]}. Saca estos datos de lo que escribió:\n"
                          + "\n".join(f"- {k}: {x[1]}" for k, x in campos.items())
                          + f"\nLo que no dijo se queda vacío, false o {NO_DICE}: no lo inventes.", esquema).model_dump()
        except (ValueError, KeyError):
            d = {}
        datos = {k: v for k, v in d.items() if v not in ("", NO_DICE, False)
                 and (campos[k][0] != "texto" or _dicho(v, pedido))}
    return tarea, datos


def _una(area, tarea, datos, pedido, cfg, confirmar):
    entrada = _entradas(area, pedido, cfg).get(tarea)
    if not entrada or not entrada[1]:
        return None
    if faltan := [k for k in (entrada[3] if len(entrada) > 3 else ()) if not datos.get(k)]:
        return _r("Me falta un dato para hacerlo: " + ", ".join(entrada[2][k][1] for k in faltan) + ". No cambié nada.")
    print(f"  [Luna] tarea: {tarea}" + (f" {datos}" if datos else ""))
    r = entrada[1](C(cfg, confirmar, pedido, datos))
    return r if isinstance(r, dict) else _r(str(r))


def hacer(area, pedido, cfg, confirmar, elegida=None):
    """Corre lo que escogió el modelo. None = ninguna tarea del área sirve. `elegida` repite lo que ya se mostró, sin preguntar."""
    tarea, datos = elegida or elegir(cfg, area, pedido)
    r = _una(area, tarea, datos, pedido, cfg, confirmar)
    if r:  # el agente ya guarda el plan que escribió; lo demás se repite con la misma tarea y los mismos datos
        r.setdefault("plan", {"dominio": "sistema", "area": area, "pedido": pedido, "tarea": [tarea, datos]})
    return r
