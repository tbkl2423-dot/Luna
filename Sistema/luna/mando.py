"""Los mandos: Ollama maneja Moon (Norbanner) y las aplicaciones DIRECTAMENTE (2026-12-21, usuario: "usaremos ollama y
norbanner como base de luna, hay que volver a hacer luna con esta nueva idea").

Antes un cambio iba: modelo -> agente de Windows (expresiones regulares) -> otra vez el modelo -> verificador. Ahora el
modelo lee el manual del mando con su estado de AHORA, propone los argumentos y el código los revisa con las mismas
reglas del catálogo (herramientas.HERRAMIENTAS). Nada se aplica sin tu s/N; queda en el historial y se puede deshacer."""
import json
import re

# mando: (para qué sirve, en corto; el manual completo se lee al usarlo, área que lo hacía antes)
MANDOS = {
    "norbanner": ("barra y marco de Moon: lado, ocultar, qué muestra, menú, iconos, color, ciudad", "escritorio"),
    "escritorio": ("cambiar a un escritorio guardado (Música, Juego, Limpio, Home)", "escritorio"),
    "widgets_luna": ("poner o quitar un widget del escritorio (no arregla los que fallan)", "escritorio"),
    "estilo_musica": ("SOLO el escritorio Música: disco, sona o vitrina; su video de fondo, tipo de letra y colores", "escritorio"),
    "ordenar_escritorios": ("renombrar, vaciar o decir para qué es un escritorio y qué luces, ventiladores y "
                            "rendimiento lleva", "escritorio"),
    "fondo_video": ("video de fondo", "escritorio"),
    "adaptar_widgets": ("diseñar o rediseñar TODO el escritorio (widgets, reloj, letras, barra de tareas, luces LED) según el fondo, o poner una de las 4 propuestas de Moon", "escritorio"),
    "tema": ("Windows oscuro o claro", "escritorio"),
    "luces": ("QUÉ siguen las luces LED de la PC: el diseño de Moon, la pantalla, el fondo, la música, un color fijo, un efecto; o apagarlas", "escritorio"),
    "ajustar_luces": ("CÓMO se ven los LED: brillo, más lentas o rápidas, un color distinto en cada LED o varios por ventilador", "escritorio"),
    "ventiladores": ("TODO lo de ventiladores: ruido, velocidad, y que se ajusten solos según lo que haces", "optimizar"),
    "rendimiento_automatico": ("que la PC cambie sola, o deje de cambiar, su modo de rendimiento y energía; nada de ventiladores", "optimizar"),
    "plan_energia": ("plan de energía", "optimizar"),
    "grafica": ("tarjeta de video: panel de NVIDIA (energía, latencia, vsync, texturas, tope de FPS) y watts", "optimizar"),
    "red_pc": ("DNS y cable de red de esta PC", "optimizar"),
    "router": ("conectarse al router y cambiar sus ajustes", "optimizar"),
    "ajustes_juego": ("ajustes de Windows que Luna ya trae hechos: Bing en la búsqueda, widgets de Windows, Edge de fondo, "
                      "sugerencias, telemetría, menús rápidos, y los de juego", "optimizar"),
    "obs_vivo": ("OBS abierto: escena, silenciar, volumen de una fuente de OBS", "obs"),
}
# Los que se parecen: el manual le dice cuándo le toca al otro (2026-12-22: los confundía).
VECINOS = {
    "ajustes_juego": "Pon en ajustes SOLO los que pidió. Para REGRESAR uno ya puesto a como estaba (volver a poner Bing, los widgets...): "
                     'args={"busqueda_sin_bing": false}, con el nombre del que toque. Si lo que pidió no está en la lista, usa crear_herramienta tipo cambiar.',
    "luces": "Si pidió brillo, velocidad o cuántos colores lleva cada LED o ventilador, usa el mando ajustar_luces.",
    "ajustar_luces": "Si pidió qué deben seguir las luces (pantalla, fondo, música), un color fijo o apagarlas, usa el mando luces.",
    "ventiladores": "Si pidió el rendimiento o la energía de la PC y no ventiladores, usa el mando rendimiento_automatico.",
    "rendimiento_automatico": "Si habló de ventiladores, usa el mando ventiladores.",
    "red_pc": "Si habló de su router, usa el mando router. Si solo quiere medir, pedir_sistema con area=pruebas.",
    "grafica": "Si pidió drivers nuevos, usa pedir_sistema con area=drivers.",
    "widgets_luna": "Si un widget falla o quiere otro diseño, usa pedir_sistema con area=escritorio.",
    "estilo_musica": "Si pidió diseñar el escritorio sin decir que el de Música, usa el mando adaptar_widgets.",
    "adaptar_widgets": "Si no dijo cuál propuesta quiere, args={}: así Moon diseña otras nuevas. Si dijo cómo le gusta siempre (de qué lado, sin marco, qué estilo), va en gustos.",
    "norbanner": "Si la barra o el menú fallan o se traban, usa pedir_sistema con area=escritorio.",
}
MAX_MANUAL = 3000  # 4096 tokens de contexto: el manual no puede comerse la conversación


def funcion(corta=False):
    """corta = ya leyó el manual: sin repetir para qué sirve cada mando (el contexto es de 4096 tokens y se llenaba)."""
    return {"type": "function", "function": {
        "name": "controlar",
        "description": "Maneja Moon y tus aplicaciones. La primera vez devuelve el manual del mando; luego llámala con args. "
                       "Varios cambios: varias llamadas en el mismo mensaje."
                       + ("" if corta else " Mandos: " + "; ".join(f"{k} = {v[0]}" for k, v in MANDOS.items()) + "."),
        "parameters": {"type": "object", "required": ["mando"], "properties": {
            "mando": {"type": "string", "enum": list(MANDOS)},
            "args": {"type": "object", "description": "según el manual del mando"}}}}}


def _estado(mando, peticion, cfg=None):
    """Cómo está AHORA lo que maneja ese mando."""
    if mando in ("norbanner", "escritorio", "widgets_luna", "ordenar_escritorios"):
        from .herramientas import norbanner
        texto = norbanner.resumen()
        if mando == "norbanner":  # de la lista larga de ajustes, solo los que se parecen a lo pedido
            raices = {p[:5] for p in re.findall(r"\w{4,}", peticion.lower())}
            otros = [x for x in re.split(r"[\n;,]\s*", norbanner.lista_ajustes()) if any(r in x.lower() for r in raices)]
            if otros:
                texto += "\nOtros ajustes parecidos: " + "; ".join(otros[:15])
        return texto
    if mando in ("grafica", "red_pc", "router"):
        from . import grafica, nucleo, red_pc, router
        cfg = cfg or nucleo.cargar_config()
        return red_pc.resumen() if mando == "red_pc" else (grafica if mando == "grafica" else router).resumen(cfg)
    if mando == "ajustes_juego":
        from . import metricas, nucleo
        cfg = cfg or nucleo.cargar_config()
        cat, puestos = cfg["windows"]["ajustes_juego"]["catalogo"], metricas.windows_puestos(cfg)
        return ("ya puestos: " + (", ".join(puestos) or "ninguno") + ". Sin poner:\n"
                + ("\n".join(f"- {k}: {re.split(r'[.:] ', v['descripcion'])[0][:110]}" for k, v in cat.items() if k not in puestos)
                   or "ninguno, ya están todos"))
    if mando in ("ventiladores", "rendimiento_automatico"):
        from . import panel_luna
        est = panel_luna.leer_estado()
        if mando == "ventiladores":
            return f"modo {est.get('ventiladores_fijo') or 'auto'}, perfil puesto {est.get('ventiladores') or 'ninguno'}"
        return "activo" if est.get("automatico", True) else "apagado"
    if mando == "estilo_musica":
        from . import estilo_musica
        return estilo_musica.resumen()
    if mando == "ajustar_luces":
        from . import luces
        return "Ajustes: " + json.dumps(luces.leer_ajustes(), ensure_ascii=False)
    if mando == "obs_vivo":
        from . import obs_vivo
        try:
            return obs_vivo.resumen(obs_vivo.estado())
        except obs_vivo.NoDisponible as e:
            return f"OBS en vivo no disponible: {e}"
    return ""


def manual(mando, peticion, cfg=None, final=True):
    from . import herramientas
    h = herramientas.HERRAMIENTAS[mando]
    try:
        ahora = _estado(mando, peticion, cfg)
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        ahora = f"no pude leerlo ({type(e).__name__})"
    texto = f"MANUAL de {mando}: {h['descripcion']}\nEjemplo de args: {h['args']}\n" + (f"Ahora: {ahora}\n" if ahora else "")
    if not final:
        return texto[:MAX_MANUAL]
    return (texto[:MAX_MANUAL] + (f"\n{VECINOS[mando]}" if mando in VECINOS else "")
            + "\nTodavía no se hizo nada. Llama controlar con args: SOLO lo que pidió el usuario. No le preguntes cuál opción: elige "
              "la que mejor cumple lo que dijo; él la ve y la aprueba antes.")


def _nombres_ajustes():
    from . import nucleo
    return set(nucleo.cargar_config()["windows"]["ajustes_juego"]["catalogo"])


def _con_lista(args):
    """El modelo manda {"sin_widgets": true} en vez de {"ajustes": ["sin_widgets"]}. Solo con nombres exactos y en true."""
    from . import nucleo
    cat = nucleo.cargar_config()["windows"]["ajustes_juego"]["catalogo"]
    return {"ajustes": list(args)} if args and all(k in cat and v is True for k, v in args.items()) else args


def acciones_de(llamadas):
    """([{herramienta, args}], error)."""
    acciones = []
    for a in llamadas:
        args = a.get("args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                return [], "args debe ser un objeto JSON."
        if a.get("mando") not in MANDOS:
            return [], f"el mando {a.get('mando')!r} no existe. Hay: {', '.join(MANDOS)}."
        if not isinstance(args, dict):
            return [], "args debe ser un objeto JSON."
        if a["mando"] == "ajustes_juego" and "ajustes" not in args:
            if args and all(v is False for v in args.values()) and set(args) <= _nombres_ajustes():
                acciones.append({"herramienta": "quitar_ajustes", "args": {"ajustes": list(args)}})
                continue
            args = _con_lista(args)
        acciones.append({"herramienta": a["mando"], "args": args})
    return acciones, None


def quita_de_mas(acciones):
    """2026-12-21: «que se vea el reloj en la barra» proponía dejar SOLO el reloj. `mostrar` es la lista completa."""
    for a in acciones:
        nueva = a["args"].get("mostrar") if a["herramienta"] == "norbanner" else None
        if isinstance(nueva, list):
            from .herramientas import norbanner
            hoy = norbanner.estado(norbanner.leer())["mostrar"]
            if fuera := [x for x in hoy if x not in nueva]:
                return (f"mostrar es la lista COMPLETA de la barra: con eso desaparece {', '.join(map(str, fuera))}. Hoy se ve: "
                        f"{json.dumps(hoy, ensure_ascii=False)}. Si el usuario solo quería agregar algo, manda lo de hoy más lo "
                        "nuevo; si pidió quitarlo, repite tu plan igual.")
    return None


def aplicar(acciones, peticion, cfg, confirmar, explicacion=None):
    """(error para el modelo, None) o (None, (texto, bien)). Las mismas revisiones que el resto de Luna."""
    from .agentes import windows
    dominio = "optimizacion" if all(MANDOS.get(a["herramienta"], ("", "optimizar"))[1] != "escritorio" for a in acciones) else "diseno"
    windows._ctx.clear()
    windows._ctx.update(windows.preparar(re.sub(r"https?://\S+", "", peticion), cfg, dominio))
    windows._ctx["solo"] = tuple(dict.fromkeys(a["herramienta"] for a in acciones))
    cat = ((cfg.get("windows") or {}).get("ajustes_juego") or {}).get("catalogo") or {}
    elegidos = [x for a in acciones if a["herramienta"] == "ajustes_juego" and isinstance(a["args"].get("ajustes"), list)
                for x in a["args"]["ajustes"] if isinstance(x, str) and x in cat]
    if elegidos and not explicacion:  # que se vea qué hace cada uno, con su OJO
        explicacion = "Voy a poner estos ajustes de Windows:\n" + "\n".join(f"- {x}: {cat[x]['descripcion']}" for x in elegidos)
    quitar = [x for a in acciones if a["herramienta"] == "quitar_ajustes" for x in a["args"]["ajustes"]]
    if quitar and not explicacion:
        explicacion = ("Voy a QUITAR estos ajustes y dejar Windows como estaba antes de ponerlos:\n"
                       + "\n".join(f"- {x} (hoy puesto: {cat[x]['descripcion']})" for x in quitar))
    plan = json.dumps({"acciones": acciones, "explicacion": explicacion or f"Voy a hacer esto: {peticion[:200]}"}, ensure_ascii=False)
    if error := windows.validar(plan, cfg):
        return error, None
    texto = windows.entregar(plan, cfg, confirmar, origen="Luna (Ollama)")
    return None, (texto, "FALLÓ" not in texto)
