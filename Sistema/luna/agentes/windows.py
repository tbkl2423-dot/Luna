"""Agente de Windows de Luna: sirve a dos dominios, OPTIMIZAR y DISEÑAR, con el tool set de cada uno.

Orden obligatorio:
  1. preparar()  -> Python junta el estado (diseño actual, historial, programas, apps) y, si la
                    petición trae una imagen o link, corre replicar-diseno: busca el config
                    original (camino 1) y usa el modelo de VISIÓN (camino 2). Nunca 2 modelos en VRAM.
  2. la IA       -> responde SOLO un plan JSON con herramientas del CATÁLOGO CERRADO de su dominio
                    (herramientas.DOMINIO): optimización nunca ve las de diseño y al revés.
  3. validar()   -> cada herramienta valida sus argumentos; el diseño se valida campo por campo.
  4. verificador -> revisa que el plan haga lo pedido y nada más.
  5. entregar()  -> muestra cada acción con cómo revertirla y pide confirmación UNA POR UNA.
La IA nunca queda corriendo: aplica, anota en config/windows/ y la cadena termina.
"""
import copy
import json
import re
import unicodedata
from contextvars import ContextVar
from pathlib import Path

from .. import herramientas, nucleo, sensores
from ..herramientas import diseno, norbanner, optimizacion, programas, replicar, sistema

NOMBRE = "windows"
# Las herramientas de la tarea que escogió el modelo (tareas.py). () = todas las del dominio; None = cerebro apagado: ahí deciden
# las expresiones de abajo, como antes.
GRUPO = ContextVar("luna_grupo", default=None)


def leer_propuesta(texto):
    """Saca el primer objeto JSON del texto (los modelos a veces lo envuelven en ```json)."""
    texto = re.sub(r"<think>.*?</think>", "", texto or "", flags=re.S)
    m = re.search(r"\{.*\}", texto, flags=re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
EJEMPLO = json.dumps({
    "barra": {"efecto": "acrylic", "color": "#20202080", "maximizada": {"efecto": "opaque", "color": "#202020FF"}},
    "widgets": [{"id": "reloj1", "tipo": "reloj", "x": 1600, "y": 40, "color": "#FFFFFF", "fuente": "Segoe UI",
                 "tamano": 48, "formato": "%H:%M"},
                {"id": "cpu1", "tipo": "cpu", "x": 1600, "y": 120, "color": "#AAAAAA", "fuente": "Segoe UI", "tamano": 16}],
    "windhawk": {"mods": {}}, "fondo": None, "recetas": {"inicio_compacto": {}}, "animaciones": None,
    "bordes": None}, ensure_ascii=False)
_ctx = {}  # contexto de esta petición: entregar() solo acepta lo que validó aquí


# Bordes / barras de título: solo la herramienta corta (con diseno a la vista, JSON cortado; 2026-12-08).
HERR_BORDES = ("bordes", "deshacer")
DE_BORDES = re.compile(r"borde|barras? de t[ií]tulo", re.I)
# Barra de tareas (ocultar, efecto, color): solo la herramienta corta, por la misma razón.
HERR_BARRA = ("barra", "deshacer")
DE_BARRA = re.compile(r"barra de tareas|taskbar", re.I)
# 2026-12-16: las luces solo con sus dos herramientas (el contexto es chico; así no se confunde con el panel)
HERR_LUCES = ("luces", "ajustar_luces", "deshacer")
# 2026-12-16: los widgets de Luna en el escritorio (hábitos, sistema, chat de agentes, menú de apps).
HERR_WIDGETS = ("widgets_luna", "norbanner", "deshacer")  # norbanner: la barra suele ir con ellos (columna central)
DE_WIDGETS = re.compile(r"widgets? de (luna|h[aá]bitos|sistema|chat|apps)|gr[aá]ficas?|chat\b.{0,30}agentes|"
                        r"agentes.{0,30}\bchat\b|"
                        r"men[uú] de (las )?(apps|aplicaciones).{0,40}(separad|categor|juegos|internet|redes)|"
                        r"(apps|aplicaciones) (separad|por categor)|"
                        # 2026-12-16: "el reloj y el clima arriba, abajo el calendario y los ajustes de brillo, sonido"
                        r"\bcalendario\b|\bbrillo\b|rel[oe]j y (el )?clima|"
                        # 2026-12-17, escritorio Música minimal abajo
                        r"\breproductor\b|\bvisualizador\b|minimal abajo", re.I)


def escritorio_puesto(d=None):
    """El nombre del escritorio de Norbanner que está en pantalla (sus widgets son los del escritorio actual)."""
    from ..herramientas import norbanner as nb
    try:
        d = d if d is not None else nb.leer()
    except (OSError, ValueError):
        return None
    desk = d.get("desktop", {})
    return next((t.get("name") for t in desk.get("themes", []) if t.get("widgets") == desk.get("widgets")), None)


DE_MUSICA = re.compile(r"m[uú]sica|reproductor|visualizador|\bletra\b", re.I)


def _ejemplo_widgets(peticion=""):
    from ..herramientas import norbanner as nb
    ejemplo = {"acciones": [{"herramienta": "widgets_luna", "args": {
        "escritorio": "Luna", "poner": ["habitos", "sistema", "chat", "apps"], "quitar": []}}],
        "explicacion": "(Cuando el usuario pidió gráficas de hábitos, del sistema, el chat de agentes y el menú de "
                       "apps: los cuatro en un escritorio nuevo 'Luna' para no tapar los demás)"}
    ejemplo2 = {"acciones": [
        {"herramienta": "norbanner", "args": {"lado": "abajo", "centrada": True, "ocultar": False,
                                              "mostrar": ["apps", "estado", "bandeja", "usuario"]}},
        {"herramienta": "widgets_luna", "args": {"escritorio": "Home", "poner": ["reloj", "calendario", "controles"],
                                                 "quitar": []}}],
        "explicacion": "(Cuando el usuario pidió en el escritorio que tenía puesto 'la barra en medio, el reloj y el "
                       "clima arriba, abajo el calendario y los ajustes de brillo, sonido y la pestaña de los iconos "
                       "del sistema': la barra abajo al centro sin reloj ni clima, y la columna central con el reloj "
                       "con clima arriba y el calendario y los controles abajo)"}
    ejemplo3 = {"acciones": [
        {"herramienta": "widgets_luna", "args": {"escritorio": "Música",
                                                 "poner": ["reproductor", "visualizador", "letra", "reloj", "controles"],
                                                 "quitar": ["reloj_digital"]}}],
        "explicacion": "(Cuando el usuario pidió el escritorio de música 'minimal abajo' con reproductor de vidrio, "
                       "letra, visualizador, reloj y controles: el código apila abajo al centro reproductor, onda y "
                       "letra, el reloj de Luna arriba y quita el reloj de Norbanner)"}
    return (f"Escritorios guardados AHORA: {nb.temas()}; el que está en pantalla: {escritorio_puesto()!r}. Si el "
            "usuario dice 'este' o no dice cuál, usa el que está en pantalla; si pide un escritorio aparte, uno nuevo.\n"
            # 2026-12-17: con los tres ejemplos el 9B copió la barra del segundo en un pedido de música (no la
            # pidió): a cada pedido solo su ejemplo.
            f"Ejemplos de respuesta (formato exacto):\n"
            + (json.dumps(ejemplo3, ensure_ascii=False) if DE_MUSICA.search(peticion or "") else
               f"{json.dumps(ejemplo, ensure_ascii=False)}\n{json.dumps(ejemplo2, ensure_ascii=False)}"))
DE_LUCES = re.compile(r"\bluces\b|\bleds?\b|\brgb\b|\bopenrgb\b", re.I)
EJEMPLO_BARRA = json.dumps({"acciones": [{"herramienta": "barra", "args": {"ocultar": True}}],
                            "explicacion": "Voy a ocultar la barra de tareas."}, ensure_ascii=False)
EJEMPLO_BORDES = json.dumps({"acciones": [{"herramienta": "bordes", "args": {"color": "#3B82F6"}}],
                             "explicacion": "Voy a poner los bordes de las ventanas en azul."}, ensure_ascii=False)
# Petición sobre el panel (con uno ya puesto): solo editar_panel. Con diseno a la vista, el 9B reescribía el diseño
# entero y la respuesta salía cortada o mal formada (2026-12-07).
HERR_PANEL = ("editar_panel", "reparar", "deshacer")
DEL_PANEL = re.compile(r"panel|tarjeta|widget", re.I)
# Sin "capa" ni "reemplazar": el 9B copiaba el ejemplo y cambiaba la capa o quitaba una tarjeta al pedirle
# "agrega una tarjeta" (2026-12-07). reemplazar/quitar/capa siguen explicados en el catálogo de herramientas.
EJEMPLO_PANEL = json.dumps({"acciones": [{"herramienta": "editar_panel", "args": {"agregar": [
    {"titulo": "Uso", "dato": "cpu", "forma": "barra", "ancha": False}]}}],
    "explicacion": "Voy a agregar una tarjeta de uso del CPU."}, ensure_ascii=False)


# Norbanner (2026-12-15) reemplaza la barra de Windows, Rainmeter y Windhawk. Con él instalado, la barra, el marco de
# la pantalla, los iconos/widgets del escritorio y la ciudad del clima van con su herramienta corta.
HERR_NORBANNER = ("norbanner", "deshacer")
DE_NORBANNER = re.compile(r"norbanner|\bmoon\b|barra de tareas|taskbar|\bbarra\b|marco|bordes? de (la )?pantalla|"
                          r"iconos? (del|de los) (escritorio|programas)|\bclima\b|ciudad|\breloj\b|widgets?|"
                          r"men[uú] de (inicio|windows|apps|aplicaciones)|bot[oó]n de(l)? usuario", re.I)
EJEMPLO_NORBANNER = json.dumps({"acciones": [{"herramienta": "norbanner", "args": {"mostrar": ["apps", "usuario"]}}],
                                "explicacion": "Voy a dejar en la barra solo las apps abiertas y el botón de usuario."},
                               ensure_ascii=False)
HERR_ESCRITORIO = ("escritorio", "ordenar_escritorios", "deshacer")
EJEMPLO_ESCRITORIO = json.dumps({"acciones": [{"herramienta": "escritorio", "args": {"nombre": "Juego"}}],
                                 "explicacion": "Voy a poner el escritorio Juego."}, ensure_ascii=False)
# 2026-12-16: "el Limpio ... se llama Home y el de OBS es el Limpio en el que no hay nada"
EJEMPLO_NOMBRES = json.dumps({"acciones": [{"herramienta": "ordenar_escritorios", "args": {
    "renombrar": {"Limpio": "Home", "OBS": "Limpio"}, "vaciar": ["Limpio"]}}],
    "explicacion": "(Cuando el usuario dijo que el Limpio se llama Home y que el de OBS es el Limpio sin nada: "
                   "los dos nombres a la vez y el nuevo Limpio vacío)"}, ensure_ascii=False)
DE_NOMBRES = re.compile(r"se llama|ll[aá]malo|renombr|cambi\w* (el|de) nombre|nombre nuevo|en el que no hay nada|"
                        r"sin nada|vac[ií]o", re.I)


PEDIDOS = Path(__file__).resolve().parent.parent / "conocimiento" / "pedidos_escritorio.json"


def pedidos():
    try:
        return json.loads(PEDIDOS.read_text(encoding="utf-8"))["pedidos"]
    except (OSError, ValueError, KeyError):
        return []


def _palabras(texto):
    from ..dominios import normal
    vacias = {"que", "los", "las", "del", "con", "por", "para", "una", "uno", "este", "esta", "eso", "esa", "mas",
              "cuando", "quiero", "haz", "pon", "norbanner"}
    # raíz de 5 letras: "apaga"/"apagado", "animacion"/"animaciones" cuentan como la misma palabra
    return {w[:5] for w in re.findall(r"[a-z0-9]+", normal(texto)) if len(w) > 2 and w not in vacias}


def pedido_parecido(peticion, con_plan=True):
    """El pedido del usuario (de los que le enseñó a Claude) más parecido a esta petición, o None."""
    p = _palabras(peticion)
    mejor, puntos = None, 0.0
    for e in pedidos():
        if con_plan and "plan" not in e:
            continue
        for frase in [e["frase"], *e.get("tambien", [])]:
            f = _palabras(frase)
            s = len(p & f) / max(len(p | f), 1)
            if s > puntos:
                mejor, puntos = e, s
    return mejor if puntos >= 0.15 else None


def pedidos_parecidos(peticion, n=4):
    """Lo más parecido que ya enseñó el usuario y tiene un plan guardado. Solo son candidatos: escoge el modelo (tareas.py)."""
    p, puntos = _palabras(peticion), []
    for e in pedidos():
        # recompilar Moon tarda una hora y fue por un cambio de aquel día: tiene su propia tarea
        if not e.get("plan") or any(a["herramienta"] == "actualizar_norbanner" for a in e["plan"]):
            continue
        s = max(len(p & f) / max(len(p | f), 1) for f in map(_palabras, [e["frase"], *e.get("tambien", [])]))
        if s >= 0.15:
            puntos.append((s, len(puntos), e))
    return [e for _, _, e in sorted(puntos, key=lambda x: (-x[0], x[1]))[:n]]


def _ejemplo_norbanner(peticion):
    """Un ejemplo REAL del usuario parecido a lo que pide (enseña las rutas de ajustes mejor que una lista)."""
    e = pedido_parecido(peticion)
    if not e:
        return EJEMPLO_NORBANNER
    return json.dumps({"acciones": e["plan"], "explicacion": f"(Cuando el usuario pidió: \"{e['frase']}\")"},
                      ensure_ascii=False)


def _pide_escritorio(peticion):
    """¿Nombra uno de los escritorios guardados de Norbanner? ("pon el escritorio de juego")."""
    from ..dominios import normal
    t = normal(peticion)
    # plural también: "escritorio de juegos" -> Juego
    return "escritorio" in t and any(re.search(rf"\b{re.escape(normal(n))}(e?s)?\b", t) for n in norbanner.temas())


def _ejemplo_luces():
    """Los ajustes de AHORA (para "más lento" hace falta saber cuánto es ahora) y un ejemplo real del usuario."""
    from .. import luces
    ahora = {k: v for k, v in luces.leer_ajustes().items() if k != "color"}
    ejemplo = {"acciones": [{"herramienta": "ajustar_luces", "args": {"cambios": {"brillo": 100, "abajo": 100,
                                                                                   "vuelta_s": 20}}}],
               "explicacion": "(Cuando el usuario pidió: \"brillo al 100% y el ciclo más lento, degradado uniforme\": "
                              "todo al 100 %, los LEDs de abajo igual que los de arriba y el ciclo más largo)"}
    return (f"Ajustes de las luces AHORA: {json.dumps(ahora)}\n"
            f"Ejemplo de respuesta (formato exacto; pon solo lo que cambia):\n{json.dumps(ejemplo, ensure_ascii=False)}")


def _herr_diseno(peticion):
    if DE_WIDGETS.search(peticion) and not DE_LUCES.search(peticion):
        return HERR_WIDGETS
    if DE_LUCES.search(peticion):
        return HERR_LUCES
    if norbanner.instalado():
        if _pide_escritorio(peticion):
            return HERR_ESCRITORIO
        if DE_NORBANNER.search(peticion):
            return HERR_NORBANNER
    if DEL_PANEL.search(peticion) and _hay_panel():
        return HERR_PANEL
    if DE_BORDES.search(peticion):
        return HERR_BORDES
    if DE_BARRA.search(peticion):
        return HERR_BARRA
    return herramientas.DOMINIO["diseno"]


def _hay_panel():
    return any(w.get("tipo") == "panel" for w in diseno.actual().get("widgets", []))


def preparar(peticion, cfg, dominio=None):
    """dominio = "diseno" | "optimizacion" | None (None: perfiles predefinidos, que se validan contra todo)."""
    hist = sistema.historial()
    # Contexto de 4096 tokens (lo que cabe en 8 GB de VRAM): cada dominio ve SOLO sus herramientas, y el
    # historial solo sus últimos cambios. Con todo junto el prompt ya no cabía (2026-12-07).
    solo_diseno = dominio == "diseno"
    vivos = [(i, e) for i, e in enumerate(hist) if not e["deshecho"]]
    ctx = {
        "dominio": dominio,
        "diseno": diseno.actual(),
        "peticion": peticion,
        "solo": (GRUPO.get() or (herramientas.DOMINIO[dominio] if dominio and GRUPO.get() is not None else
                                 _herr_diseno(peticion) if solo_diseno else herramientas.DOMINIO[dominio] if dominio else None)),
        "historial": [f"{i}. {e['fecha'][:10]} {e['herramienta']}: {e['resumen'][:60]}" for i, e in vivos[-8:]],
        "solo_deshacer": bool(re.search(r"\bdesha(z|cer|ce|ga)\b|\brevierte\b", peticion, re.I)),
        "instalados": [p for p in ("rainmeter", "translucenttb", "windhawk") if programas.instalado(cfg, p)]
                      + (["norbanner"] if norbanner.instalado() else []),
        "apps_instaladas": optimizacion.apps_instaladas(cfg),
        "pantalla": sistema.pantalla(),
        "sensores": None if solo_diseno else sensores.contexto_ia(cfg),
        "obs": None if solo_diseno else _obs_estado(peticion),
    }
    entrada = replicar.entrada_en(peticion)
    if entrada:
        print(f"  [diseñador] replicar-diseno con {entrada}")
        try:
            datos = replicar.obtener(entrada)
            if datos["imagen"] and not Path(datos["imagen"]).is_file():
                raise FileNotFoundError(f"no existe {datos['imagen']}")
        except Exception as e:  # link roto, sin internet, ruta mal escrita: la IA lo explica, nada se cae
            print(f"  [diseñador] no pude abrir {entrada}: {e}")
            ctx["error_link"] = f"No se pudo abrir {entrada} ({type(e).__name__}: {e})."
            datos = {"imagen": None, "descripcion": "", "enlaces": []}
        vista = {}
        if datos["imagen"]:
            # El modelo del orquestador sigue cargado: se suelta antes de cargar el de visión.
            for m in nucleo.modelos_en_vram(cfg):
                nucleo.descargar_de_vram(cfg, m)
            print(f"  [visión] {cfg['vision']['modelo']} mirando la imagen...")
            vista = replicar.ver(datos["imagen"], cfg)
            print(f"  [visión] terminó; descargado de VRAM.")
        pistas = " ".join(filter(None, [vista.get("nombres_visibles", ""), vista.get("estilo", "")]))[:80]
        ctx["candidatos"] = replicar.candidatos(datos["enlaces"], pistas, cfg)
        ctx["vista"] = vista
        ctx["borrador"] = replicar.borrador(vista, peticion) if vista else None
        ctx["descripcion_link"] = datos["descripcion"][:600]
    return ctx


def _obs_estado(peticion):
    """Estado de OBS en vivo para la herramienta obs_vivo (solo si el pedido habla de OBS)."""
    if not re.search(r"\bobs\b", peticion or "", re.I):
        return None
    from .. import obs_vivo
    try:
        return obs_vivo.resumen(obs_vivo.estado())
    except obs_vivo.NoDisponible as error:
        return f"OBS en vivo no disponible: {error}"
    except Exception:  # noqa: BLE001 - sin OBS el agente sigue
        return None


def _texto_ctx(ctx, verificador=False):
    t = [f"Pantalla: {ctx['pantalla'][0]}x{ctx['pantalla'][1]} px.",
         f"Programas instalados: {ctx['instalados'] or 'ninguno'}.",
         *([] if ctx.get("solo") else [f"Apps quitables instaladas: {ctx['apps_instaladas'] or 'ninguna'}."]),
         f"Diseño actual (config/windows/diseno.json):\n{json.dumps(ctx['diseno'], ensure_ascii=False)}",
         *([norbanner.resumen()] if "norbanner" in ctx.get("instalados", []) else []),
         # la lista entera de ajustes solo si hace falta: para deshacer sobra y no cabía (2026-12-15)
         *([norbanner.lista_ajustes()] if ctx.get("solo") == HERR_NORBANNER and not ctx.get("solo_deshacer")
           and not verificador else []),  # el verificador recibe el RESULTADO calculado, no la lista
         *([ctx["obs"]] if ctx.get("obs") else []),
         "Historial (índice. fecha herramienta: resumen):\n" + ("\n".join(ctx["historial"]) or "vacío")]
    if ctx.get("sensores"):
        t.append("Sensores reales (decide con ellos, p. ej. plan de energía, servicios o widgets según el uso y las "
                 f"temperaturas; no inventes otros datos):\n{ctx['sensores']}")
    if ctx.get("error_link"):
        t.append(f"REPLICAR-DISENO FALLÓ: {ctx['error_link']} Responde con acciones vacías y explica el problema.")
    if "candidatos" in ctx:
        t.append("REPLICAR-DISENO.\nCamino 1, configs originales encontrados (descarga = instalable tal cual):\n" +
                 ("\n".join(f"- {c['tipo']}: {c['url']} descarga={c['descarga']}" for c in ctx["candidatos"]) or "ninguno"))
        if ctx.get("descripcion_link"):
            t.append(f"Descripción del link:\n{ctx['descripcion_link']}")
        if ctx.get("borrador"):
            t.append("Camino 2, diseño aproximado armado con lo que vio el modelo de visión (úsalo como base):\n"
                     + json.dumps(ctx["borrador"], ensure_ascii=False))
    return "\n\n".join(t)


def prompt(peticion, cfg, correccion=None, dominio="diseno"):
    """Texto para el modelo (local o proveedor externo). Prepara el contexto la primera vez."""
    if correccion is None or not _ctx or _ctx.get("dominio") != dominio:
        _ctx.clear()
        _ctx.update(preparar(peticion, cfg, dominio))
    if dominio == "optimizacion":
        return _prompt_optimizacion(peticion, cfg, correccion)
    descripcion = (
        f"Petición del usuario:\n{peticion}\n\nEstado de su Windows:\n{_texto_ctx(_ctx)}\n\n"
        f"Herramientas permitidas (no existe ninguna otra):\n{herramientas.catalogo(_ctx.get('solo'))}\n\n"
        + (f"Ejemplo de respuesta (formato exacto; pon solo lo que cambia):\n{EJEMPLO_PANEL}\n"
           if _ctx.get("solo") == HERR_PANEL else
           f"{_ejemplo_luces()}\n" if _ctx.get("solo") == HERR_LUCES else
           f"{_ejemplo_widgets(peticion)}\n" if _ctx.get("solo") == HERR_WIDGETS else
           f"Ejemplo de respuesta (formato exacto):\n{EJEMPLO_BORDES}\n" if _ctx.get("solo") == HERR_BORDES else
           f"Ejemplo de respuesta (formato exacto):\n{EJEMPLO_BARRA}\n" if _ctx.get("solo") == HERR_BARRA else
           f"Ejemplo de respuesta (formato exacto; pon solo lo que cambia):\n{_ejemplo_norbanner(peticion)}\n"
           if _ctx.get("solo") == HERR_NORBANNER else
           f"Escritorios guardados AHORA: {norbanner.temas()}.\nEjemplo de respuesta (formato exacto):\n"
           f"{EJEMPLO_NOMBRES if DE_NOMBRES.search(peticion) else EJEMPLO_ESCRITORIO}\n"
           if _ctx.get("solo") == HERR_ESCRITORIO else
           f"Ejemplo de diseño completo (formato exacto):\n{EJEMPLO}\n") +
        "Campos: barra = null (barra normal) u objeto; barra.maximizada = null u objeto con efecto y color (cuando hay "
        "una ventana maximizada). efecto: normal|opaque|clear|blur|acrylic. barra.ocultar = true oculta la barra de "
        "Windows (aparece al llevar el mouse abajo). widgets.tipo: reloj|cpu|ram|disco|clima|texto|pendientes|habitos "
        "(los dos últimos muestran los del asistente)|dock (barra vertical pegada a un borde con una 'muesca' a media "
        "altura y botones; campos: lado izquierda|derecha, botones de usuario|buscar|inicio|escritorio|explorador|"
        "configuracion|steam|discord, color; x=0, y=0; úsalo con barra.ocultar=true para reemplazar la barra)|"
        "panel (tarjetas redondeadas tipo teléfono, arriba a la derecha: tarjetas = lista en el orden en que se ven, de hasta 8: las ya hechas hora|ajustes|sistema (ajustes = 4 botones; el de red cambia solo su ícono: cable, Wi-Fi o sin internet; sistema =% del CPU en grande y barras de CPU/RAM/disco SIN números; para que RAM y disco tengan número, reemplázala en su lugar por una barras con datos cpu, ram y disco_c) y "
        "tarjetas que DISEÑAS TÚ como objeto {\"titulo\": \"Temperatura\", \"dato\": \"temperatura_gpu\", \"forma\": "
        "\"barra\", \"ancha\": false} (ancha=true ocupa toda la fila; las no anchas van de dos en dos); dato de "
        f"{json.dumps({k: v['desc'] for k, v in diseno.DATOS.items()}, ensure_ascii=False)}; forma de "
        f"{json.dumps(diseno.FORMAS, ensure_ascii=False)}; color opcional #RRGGBB; si piden \"barra de X\" usa forma barra y si piden \"gráfica\" usa grafica; para varios valores en UNA tarjeta (p. ej. temperatura de CPU y GPU juntas) usa forma barras con \"datos\": [\"temperatura_cpu\", \"temperatura_gpu\"]; "
        "color = acento #RRGGBB; x=0, y=0 (el código lo coloca). capa = encima (siempre sobre las ventanas, por defecto) | normal (debajo de las ventanas; al tocarlo sube) | debajo (siempre debajo). Para 'la hora y ajustes arriba a la derecha como un "
        "teléfono'; junto con la receta sin_bandeja); "
        "opcionales: formato (reloj), texto (texto), etiqueta, ciudad (clima), unidad (disco). x, y = píxeles de la esquina "
        "superior izquierda; deja margen al borde derecho (un texto ocupa ~0.6 x tamano px por letra). "
        f"Mods de windhawk permitidos: {list(cfg['windows']['windhawk_mods_permitidos'])}. fondo = null o ruta de imagen. "
        "animaciones = null (no tocar) | false (quita los efectos de animación de Windows: paneles y ventanas "
        "aparecen sin deslizarse; úsalo si piden quitar la animación o que no salgan del lado contrario) | true.\n"
        "bordes = null (no tocar) | \"#RRGGBB\" (bordes y barras de título de TODAS las ventanas en ese color; también "
        "pasa a ser el color de énfasis de Windows: úsalo si piden bordes/barras de título/ventanas de un color o que "
        "los colores de Windows combinen; normalmente el mismo acento de paneles_oscuros) | false (bordes y barras de "
        "título sin color: quedan transparentes/glass con el mod translucent-windows; úsalo si piden bordes "
        "transparentes o glass; el acento de Windows se queda igual).\n"
        "Widgets/panel en glass o transparentes: editar_panel con {\"vidrio\": true} (tarjetas translúcidas).\n"
        "recetas = cambios de Windows ya probados; elige por nombre, NO escribas sus mods a mano: "
        f"{json.dumps(diseno.RECETAS, ensure_ascii=False)}. Formato: \"recetas\": {{\"barra_lateral\": "
        "{\"lado\": \"izquierda\"}, \"sin_bandeja\": {}, \"paneles_oscuros\": {\"acento\": \"#8B5CF6\"}}. Usa "
        "barra_lateral para 'barra a un lado', inicio_compacto si el menú Inicio se ve grande, paneles_oscuros para "
        "cambiar el diseño/colores de las ventanas que salen (ajustes rápidos, notificaciones), paneles_derecha si "
        "salen del lado contrario. Para quitar una, bórrala de recetas.\n"
        "Programas que necesita: barra -> translucenttb, widgets -> rainmeter, windhawk -> windhawk. Si falta alguno, "
        "el sistema agrega solo su instalación (no hace falta que la pongas).\n"
        "Reglas: haz SOLO lo pedido. Para cambiar tarjetas, color o capa del panel usa SOLO editar_panel (ej. {\"herramienta\": \"editar_panel\", \"args\": {\"capa\": \"normal\"}}) (una acción, sin diseno; para juntar varias tarjetas en una, reemplaza una por la tarjeta barras: el código quita las sueltas de esos datos). Si algo no se puede con estas herramientas (p. ej. que un widget haga algo al "
        "hacer clic o abra programas), dilo claro en la explicación y no lo prometas. Usa diseno solo si cambia algo. "
        "Para modificar, copia el diseño actual y cambia solo eso. Para replicar: si hay "
        "una descarga del camino 1, propón instalar_skin; si no, usa el borrador del camino 2.\n"
        'Responde SOLO con JSON: {"acciones": [{"herramienta": "...", "args": {...}}], "explicacion": "en español, breve, en futuro (\'Voy a...\'): todavía no se aplicó nada"}. '
        'Si nada aplica: {"acciones": [], "explicacion": "por qué"}.')
    if correccion:
        descripcion += f"\n\nTu plan anterior fue rechazado. Corrige esto:\n{correccion}"
    return descripcion


def _prompt_optimizacion(peticion, cfg, correccion):
    """Optimización: solo herramientas de optimizar (catálogo cerrado), con sensores reales a la vista."""
    descripcion = (
        f"Petición del usuario:\n{peticion}\n\nEstado de su Windows:\n{_texto_ctx(_ctx)}\n\n"
        f"Herramientas permitidas (no existe ninguna otra):\n{herramientas.catalogo(_ctx.get('solo'))}\n\n"
        "Reglas: haz SOLO lo pedido. Elige únicamente herramientas y valores de la lista (nombres EXACTOS). "
        "No escribas comandos, scripts ni rutas. Decide con los sensores reales; no inventes datos. Si lo pedido "
        "no se puede con estas herramientas, devuelve acciones vacías y dilo claro en la explicación.\n"
        'Responde SOLO con JSON: {"acciones": [{"herramienta": "...", "args": {...}}], "explicacion": "en español, '
        "breve, en futuro ('Voy a...'): todavía no se aplicó nada\"}. "
        'Si nada aplica: {"acciones": [], "explicacion": "por qué"}.')
    if correccion:
        descripcion += f"\n\nTu plan anterior fue rechazado. Corrige esto:\n{correccion}"
    return descripcion


def _rescatar(respuesta):
    """JSON roto: el 9B a veces manda editar_panel (corto, bien escrito) y además un diseno entero con una llave mal
    cerrada (2026-12-07). Si el editar_panel se puede leer solo, se usa ese."""
    i = respuesta.find('"herramienta"')
    while i != -1:
        inicio = respuesta.rfind("{", 0, i)
        try:
            accion, _ = json.JSONDecoder().raw_decode(respuesta[inicio:])
        except ValueError:
            accion = None
        if isinstance(accion, dict) and accion.get("herramienta") == "editar_panel":
            m = re.search(r'"explicacion"\s*:\s*"((?:[^"\\]|\\.)*)', respuesta)
            return {"acciones": [accion], "explicacion": m.group(1) if m else "Cambio de tarjetas del panel."}
        i = respuesta.find('"herramienta"', i + 1)
    # Sin un editar_panel legible: las tarjetas nuevas que sí se puedan leer sueltas ({"titulo", "dato", "forma"}).
    actuales = {json.dumps(t, sort_keys=True) for w in diseno.actual().get("widgets", []) if w.get("tipo") == "panel"
                for t in w.get("tarjetas", [])}
    nuevas = []
    for m in re.finditer(r'\{[^{}]*"titulo"[^{}]*\}', respuesta):
        try:
            t = json.loads(m.group(0))
        except ValueError:
            continue
        if isinstance(t, dict) and json.dumps(t, sort_keys=True) not in actuales and not diseno.revisar_tarjeta(t):
            nuevas.append(t)
    if nuevas:
        return {"acciones": [{"herramienta": "editar_panel", "args": {"agregar": nuevas}}],
                "explicacion": "Voy a agregar " + ", ".join(t["titulo"] for t in nuevas) + " al panel."}
    return None


def _diseno_a_edicion(plan, ctx):
    """Con solo editar_panel permitido, el 9B a veces manda un diseno entero (2026-12-07): sus tarjetas nuevas
    pasan a un editar_panel 'agregar' (lo demás del diseño no se toca: no se pidió)."""
    if ctx.get("solo") != HERR_PANEL:
        return plan
    actual = {json.dumps(t, sort_keys=True) for w in diseno.actual().get("widgets", []) if w.get("tipo") == "panel"
              for t in w.get("tarjetas", [])}
    acciones = []
    for a in plan.get("acciones", []):
        d = (a.get("args") or {}).get("diseno") if a.get("herramienta") == "diseno" else None
        if not isinstance(d, dict):
            acciones.append(a)
            continue
        nuevas = [t for w in d.get("widgets") or [] if isinstance(w, dict) and w.get("tipo") == "panel"
                  for t in w.get("tarjetas") or [] if isinstance(t, dict)
                  and json.dumps(t, sort_keys=True) not in actual]
        if nuevas:
            acciones.append({"herramienta": "editar_panel", "args": {"agregar": nuevas}})
    plan["acciones"] = acciones
    return plan


# Palabra del usuario -> efecto de la barra. El 9B copia el efecto que ya hay: a "pon la barra transparente"
# respondió acrylic y el verificador (el mismo 9B) lo aprobó (2026-12-09). La palabra manda, no el modelo.
EFECTO_PALABRA = [(re.compile(r"acr[ií]lic|vidrio|esmerilad", re.I), "acrylic"),
                  (re.compile(r"desenfo|borros|difumin|\bblur\b", re.I), "blur"),
                  (re.compile(r"\bopac|s[oó]lid", re.I), "opaque"),
                  (re.compile(r"transparen|invisible|\bclear\b", re.I), "clear")]


def efecto_pedido(plan, peticion):
    """Si la petición nombra un efecto de barra, la acción `barra` (o diseno.barra) usa ESE efecto."""
    if not re.search(r"barra de tareas|taskbar|\bbarra\b", peticion, re.I):
        return plan
    efecto = next((e for rx, e in EFECTO_PALABRA if rx.search(peticion)), None)
    if not efecto:
        return plan
    antes = json.dumps(plan.get("acciones"), sort_keys=True)
    for a in plan.get("acciones", []):
        args = a.get("args")
        if not isinstance(args, dict):
            continue
        if a.get("herramienta") == "barra":  # aunque el 9B no lo haya puesto
            args["efecto"] = efecto
        elif a.get("herramienta") == "diseno" and isinstance(args.get("barra"), dict) \
                and args["barra"].get("efecto") not in (None, efecto):
            args["barra"]["efecto"] = efecto
    if json.dumps(plan.get("acciones"), sort_keys=True) != antes and isinstance(plan.get("explicacion"), str):
        plan["explicacion"] += f" (Corregido por el código: pediste la barra '{efecto}', así que el efecto es '{efecto}'.)"
    return plan


def norbanner_sin_repetidos(plan):
    """Quita de las acciones norbanner lo que ya está así. El 9B copia el estado actual en su respuesta (a "quiero
    que se oculte la barra" añadió centrada, marco y fondo, ya puestos) y el verificador rechaza "cambios no pedidos"
    (2026-12-15). Lo que no cambia nada no es un cambio: lo quita el código."""
    try:
        d = norbanner.leer()
    except (OSError, ValueError):
        return plan
    ahora, m = norbanner.estado(d), norbanner.modificables(d)
    quedan = []
    for a in plan.get("acciones", []):
        args = a.get("args")
        if a.get("herramienta") == "norbanner" and isinstance(args, dict):
            for k in [k for k in args if k in ahora]:
                v = args[k]
                igual = (isinstance(v, list) and set(map(str, v)) == set(ahora[k])) if k == "mostrar" else v == ahora[k]
                if igual and not (isinstance(v, bool) is not isinstance(ahora[k], bool)):
                    del args[k]
            if isinstance(args.get("ajustes"), dict):
                plano = norbanner._plano(args["ajustes"])
                plano = {r: v for r, v in plano.items() if not (r in m and m[r] == v and type(m[r]) is type(v))}
                if plano:
                    args["ajustes"] = plano
                else:
                    del args["ajustes"]
            if not args:
                continue  # no cambiaba nada
        quedan.append(a)
    plan["acciones"] = quedan
    return plan


def validar(respuesta, cfg):
    plan = leer_propuesta(respuesta) or _rescatar(respuesta)
    if plan is None:
        return "La respuesta no es un JSON válido."
    plan = conservar_resto(conservar_tarjetas(herramientas.completar_plan(_diseno_a_edicion(plan, _ctx), _ctx), _ctx), _ctx)
    plan = efecto_pedido(plan, _ctx.get("peticion", ""))
    if norbanner.instalado():
        plan = norbanner_sin_repetidos(plan)
        if not plan.get("acciones"):
            return "Tu plan no cambia nada: todo lo que pusiste ya está así. Pon SOLO lo que pide el usuario."
    _ctx["plan_listo"] = (respuesta, plan)  # entregar() aplica ESTE (con las instalaciones que agregó el código)
    return herramientas.validar_plan(plan, cfg, _ctx) or _perdidas_al_editar(plan)


def _perdidas_al_editar(plan):
    """editar_panel también puede borrar tarjetas que no pediste (reemplazó los hábitos para meter RAM y disco,
    2026-12-07). Su respuesta es corta: se le devuelve el error para que la rehaga."""
    d = diseno.actual()
    for a in plan.get("acciones", []):
        if a.get("herramienta") != "editar_panel":
            continue
        try:
            d = diseno.editar_panel(d, json.loads(json.dumps(a.get("args") or {})))
        except Exception:  # noqa: BLE001 - validar_plan ya reporta lo que no encaja
            return None
    falso = {"acciones": [{"herramienta": "diseno", "args": {"diseno": d}}]}
    error = tarjetas_perdidas(falso, _ctx)
    return error and error.replace("Consérvala tal cual (copia el diseño actual y cambia solo lo pedido).",
                                   "No la reemplaces: para algo nuevo usa agregar, o reemplaza la tarjeta que sí corresponde.")


# Palabras con las que el usuario nombra cada tarjeta. Si una tarjeta desaparece y la petición no la nombra, el
# 9B la borró por su cuenta (pasó con "Hábitos Semana", 2026-12-07): se le pide que la conserve.
PALABRAS_TARJETA = {
    "hora": ("hora", "reloj"), "ajustes": ("ajustes",), "sistema": ("sistema", "cpu", "ram"),
    "cpu": ("cpu", "procesador"), "ram": ("ram", "memoria"), "disco_c": ("disco",),
    "temperatura_cpu": ("cpu", "procesador"), "temperatura_gpu": ("gpu", "grafica", "video"),
    "uso_gpu": ("gpu", "grafica", "video"), "habitos_hoy": ("hoy",), "habitos_lista": ("lista", "palome"),
    "habitos_semana": ("semana", "7 dias", "grafica de habitos", "grafica de mis habitos"),
    "avance_dia": ("avance",), "fecha": ("fecha",), "pendientes": ("pendiente",), "clima": ("clima",),
    "programas_abiertos": ("programa", "ejecucion", "abiert", "corriendo", "apps"),
}
TODO_EL_PANEL = re.compile(r"\bsolo\b|unicamente|quita todo|borra todo|desde cero|otro panel|panel nuevo")


def _sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn")


def conservar_tarjetas(plan, ctx):
    """Devuelve a su lugar las tarjetas que el modelo borró sin que la petición las nombre. Rechazar y pedirle que
    reescriba el diseño le salía en JSON roto (2026-12-07): este arreglo no necesita a la IA."""
    acciones = plan.get("acciones", [])
    if any(a.get("herramienta") == "diseno" for a in acciones):
        # Con un diseno completo en el plan, un editar_panel aparte sobra (el 9B a veces manda los dos y se pisan).
        acciones = [a for a in acciones if a.get("herramienta") != "editar_panel"]
    ediciones = [a for a in acciones if a.get("herramienta") == "editar_panel" and isinstance(a.get("args"), dict)]
    if len(ediciones) > 1:  # varios editar_panel (uno por tarjeta): uno solo, con todos los cambios
        junto = {k: [x for a in ediciones for x in a["args"].get(k, [])] for k in ("agregar", "quitar", "reemplazar")}
        acciones = [a for a in acciones if a not in ediciones[1:]]
        acciones[acciones.index(ediciones[0])] = {"herramienta": "editar_panel", "args": junto}
    for a in acciones:  # las tarjetas de un diseno pasan por la misma limpieza que editar_panel
        if a.get("herramienta") == "diseno" and isinstance((a.get("args") or {}).get("diseno"), dict):
            for w in a["args"]["diseno"].get("widgets", []):
                if isinstance(w, dict) and w.get("tipo") == "panel" and isinstance(w.get("tarjetas"), list):
                    w["tarjetas"] = diseno.juntar(w["tarjetas"])
    # Lo que el 9B agrega sin que se lo pidan (2026-12-07, "agrega una tarjeta"): cambió la capa del panel de
    # debajo a normal y metió un reparar de widgets. Se quita aquí si la petición no habla de eso.
    pide = _sin_acentos(ctx.get("peticion", ""))
    if not re.search(r"capa|encima|debajo|atras|enfrente|al frente|delante|detras|arriba de|abajo de", pide):
        for a in acciones:
            if a.get("herramienta") == "editar_panel" and isinstance(a.get("args"), dict):
                a["args"].pop("capa", None)
    if not re.search(r"arregl|repar|no funciona|no sale|no se ve|falla|se ve mal|error", pide) \
            and any(a.get("herramienta") == "reparar" for a in acciones):
        acciones = [a for a in acciones if a.get("herramienta") != "reparar"]
        plan["explicacion"] = plan.get("explicacion", "") + "\n(No voy a reparar nada: no lo pediste.)"
    plan["acciones"] = acciones
    perdidas = tarjetas_perdidas(plan, ctx, todas=True)
    if not perdidas:
        return plan
    for pid, t, previa in perdidas:
        for a in plan["acciones"]:
            if a.get("herramienta") != "diseno":
                continue
            panel = next((w for w in a["args"]["diseno"].get("widgets", []) if w.get("id") == pid), None)
            if panel is None:
                continue
            lista = panel.setdefault("tarjetas", [])
            clave = lambda x: x if isinstance(x, str) else x.get("dato")
            i = next((k + 1 for k, x in enumerate(lista) if previa is not None and clave(x) == clave(previa)), len(lista))
            lista.insert(i, t)
    nombres = ", ".join((t if isinstance(t, str) else t.get("titulo", "")) for _, t, _ in perdidas)
    plan["explicacion"] = plan.get("explicacion", "") + f"\n(Conservé {nombres}: no pediste quitarla.)"
    return plan


# Temas de los stylers de Windhawk: el ajuste es theme=<valor>. El 9B escribía {"TranslucentStartMenu": true} y
# {"TranslucentExplorer11": true} (2026-12-08), claves que Windhawk rechaza.
TEMAS_MOD = {
    "windows-11-start-menu-styler": ("TranslucentStartMenu", "WindowGlass", "TintedGlass", "FrostyGlass", "LiquidGlass2",
                                     "LiquidGlass", "NoRecommendedSection", "SideBySide", "Fluent2Inspired", "SunValley"),
    "windows-11-file-explorer-styler": ("Translucent Explorer11", "WindowGlass", "TintedGlass", "LiquidGlass", "MicaBar",
                                        "Minimal Explorer11", "Compact Explorer11", "Matter", "Float"),
}


def _clave_tema(t):
    return re.sub(r"[^a-z0-9]", "", str(t).lower())


def conservar_resto(plan, ctx):
    """Lo que el 9B olvida al reescribir el diseño entero: recetas (barra lateral, paneles oscuros...) y mods de
    Windhawk que ya tenías. Pedir 'glass en el menú Inicio' devolvía un diseño sin recetas: te quitaba la barra
    vertical (2026-12-08). Se devuelven solos salvo que la petición pida quitar algo. También corrige temas."""
    actual = ctx.get("diseno") or {}
    quitar = bool(BORRAR.search(_sin_acentos(ctx.get("peticion", ""))))
    notas = []
    for a in plan.get("acciones", []):
        d = (a.get("args") or {}).get("diseno") if a.get("herramienta") == "diseno" else None
        if not isinstance(d, dict):
            continue
        # La herramienta solo recibe "diseno": el 9B repetía fondo/recetas/animaciones sueltos en args y fallaba
        # con "unexpected keyword argument 'fondo'" (2026-12-08). Se meten al diseño si faltan ahí y se quitan.
        for k in [k for k in a["args"] if k != "diseno"]:
            d.setdefault(k, a["args"].pop(k))
        for k in ("fondo", "animaciones", "bordes"):
            if k not in d and k in actual:
                d[k] = copy.deepcopy(actual[k])
        if not quitar:
            if isinstance(actual.get("recetas"), dict):
                recetas = d.get("recetas") if isinstance(d.get("recetas"), dict) else {}
                for n, o in actual["recetas"].items():
                    if n not in recetas:
                        recetas[n] = copy.deepcopy(o)
                        notas.append(f"receta {n}")
                d["recetas"] = recetas
            viejos = (actual.get("windhawk") or {}).get("mods") or {}
            if viejos:
                wh = d["windhawk"] if isinstance(d.get("windhawk"), dict) else {}
                mods = wh["mods"] if isinstance(wh.get("mods"), dict) else {}
                for m, v in viejos.items():
                    if m not in mods:
                        mods[m] = copy.deepcopy(v)
                        notas.append(f"mod {m}")
                wh["mods"] = mods
                d["windhawk"] = wh
        for m, v in ((d.get("windhawk") or {}).get("mods") or {}).items():
            aj = v.get("ajustes") if isinstance(v, dict) else None
            if m not in TEMAS_MOD or not isinstance(aj, dict):
                continue
            temas = {_clave_tema(t): t for t in TEMAS_MOD[m]}
            for k in [k for k in aj if _clave_tema(k) in temas and aj[k] is True]:
                del aj[k]  # {"TranslucentStartMenu": true}
                aj["theme"] = temas[_clave_tema(k)]
            for k in [k for k in aj if k != "theme" and isinstance(aj[k], str) and _clave_tema(aj[k]) in temas]:
                aj["theme"] = aj.pop(k)  # {"StartMenu.style": "TranslucentStartMenu"}
            if isinstance(aj.get("theme"), str) and _clave_tema(aj["theme"]) in temas:
                aj["theme"] = temas[_clave_tema(aj["theme"])]
    if notas:
        plan["explicacion"] = plan.get("explicacion", "") + f"\n(Conservé {', '.join(notas)}: no pediste quitarlos.)"
    return plan


def tarjetas_perdidas(plan, ctx, todas=False):
    """Mensaje para la IA con la primera tarjeta quitada sin pedirlo; con todas=True, lista de (panel, tarjeta,
    la tarjeta que tenía antes) para devolverlas a su lugar."""
    peticion = _sin_acentos(ctx.get("peticion", ""))
    perdidas = []
    if TODO_EL_PANEL.search(peticion):
        return perdidas if todas else None
    paneles = lambda d: {w["id"]: w for w in (d or {}).get("widgets", []) if w.get("tipo") == "panel"}
    antes = paneles(ctx.get("diseno"))
    for a in plan.get("acciones", []):
        if a.get("herramienta") != "diseno" or not isinstance((a.get("args") or {}).get("diseno"), dict):
            continue
        despues = paneles(a["args"]["diseno"])
        for pid, viejo in antes.items():
            nuevas = despues.get(pid, {}).get("tarjetas", [])
            clave = lambda t: t if isinstance(t, str) else (t.get("dato") or "+".join(map(str, t.get("datos") or [])))
            quedan = {clave(t) for t in nuevas}
            viejas = viejo.get("tarjetas", [])
            for k, t in enumerate(viejas):
                if clave(t) in quedan:
                    continue
                titulo = t if isinstance(t, str) else t.get("titulo", "")
                nombres = (_sin_acentos(titulo),) + PALABRAS_TARJETA.get(clave(t), ())
                if not any(n and n in peticion for n in nombres):
                    if not todas:
                        return (f"Quitaste la tarjeta '{titulo}' del panel y la petición no pide quitarla. Consérvala "
                                "tal cual (copia el diseño actual y cambia solo lo pedido).")
                    perdidas.append((pid, t, viejas[k - 1] if k else None))
    return perdidas if todas else None


def _plan_de(respuesta):
    listo = _ctx.get("plan_listo")
    return listo[1] if listo and listo[0] == respuesta else leer_propuesta(respuesta)


def nota_verificador(cfg):
    return ("Nota: la respuesta NO es un script; es un plan JSON con herramientas ya programadas y seguras:\n"
            f"{herramientas.catalogo(_ctx.get('solo'))}\n\nEstado del equipo:\n{_texto_ctx(_ctx, verificador=True)}\n\n"
            "Cada acción se confirmará una por una y se puede revertir. Apruébalo si las acciones hacen "
            "exactamente lo pedido y nada más (un diseño modificado debe conservar lo que no se pidió cambiar). "
            "Si falta instalar un programa, el sistema lo agrega solo: eso NO es motivo de rechazo. "
            "Los widgets muestran datos; solo los botones de ajustes y la lista de hábitos (palomear y agregar) "
            "responden al clic. RECHAZA si la explicación promete algo que las herramientas no hacen.\n"
            "editar_panel se aplica sobre el panel actual; el código ya junta y limpia las tarjetas: juzga por el "
            "RESULTADO (más abajo), no por los pasos.")


def nota_tras(respuesta, cfg):
    """La cadena la agrega a la tarea del verificador apenas responde el diseñador (ver cadena.py)."""
    error = validar(respuesta, cfg)  # deja el plan ya arreglado por el código en _ctx["plan_listo"]
    problema = f"\nPROBLEMA que detectó el código (RECHAZA): {error}" if error else ""
    deshacer = _resultado_deshacer()
    nb = "" if error else _resultado_norbanner()
    wg = "" if error else _resultado_widgets()
    return ("RESULTADO en el panel: " + _resultado_panel() + (f"\n{deshacer}" if deshacer else "")
            + (f"\n{nb}" if nb else "") + (f"\n{wg}" if wg else "") + problema)


def para_verificar(respuesta):
    """El plan que de verdad se aplicaría (ya arreglado por el código) para que el verificador juzgue ESO."""
    listo = _ctx.get("plan_listo")
    if listo and listo[0] == respuesta:
        return json.dumps(listo[1], ensure_ascii=False)
    return respuesta


def _resultado_norbanner():
    """Qué cambia de verdad en Norbanner con el plan. El verificador (9B) rechazó "ocultar" diciendo que ese argumento
    no existe (sí existe; el código ya lo validó) (2026-12-15): se le dan los hechos ya calculados."""
    listo = _ctx.get("plan_listo")
    acciones = [a for a in (listo[1].get("acciones", []) if listo else []) if a.get("herramienta") == "norbanner"]
    if not acciones:
        return ""
    try:
        d = norbanner.leer()
        antes, m_antes = norbanner.estado(d), norbanner.modificables(d)
        for a in acciones:
            d = norbanner.con_general(d, a.get("args") or {})
        despues, m_despues = norbanner.estado(d), norbanner.modificables(d)
    except Exception as ex:  # noqa: BLE001 - solo es una nota para el verificador
        return f"(no pude calcular el resultado en Norbanner: {ex})"
    js = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    cambia = [f"{k}: {js(antes[k])} -> {js(despues[k])}" for k in despues if antes.get(k) != despues[k]]
    cambia += [f"{r}: {js(m_antes.get(r))} -> {js(v)}" for r, v in m_despues.items()
               if m_antes.get(r) != v and not any(r.startswith(p) for p in ("bar.persistent", "bar.centered",
                                                                              "bar.side"))]
    return ("RESULTADO en Norbanner (calculado por el código; los argumentos YA fueron validados por el código, "
            "existen y son correctos: NO rechaces por nombres de argumentos; juzga solo si este cambio es lo que "
            "pidió el usuario y nada más):\n" + ("\n".join(cambia) or "no cambia nada"))


def _resultado_widgets():
    """Qué queda en cada escritorio con las acciones widgets_luna. 2026-12-17: el verificador rechazó el escritorio
    Música diciendo que 'reproductor', 'visualizador' y 'letra' no existen (sí; el código ya los validó)."""
    from ..herramientas import widgets_luna as wl
    listo = _ctx.get("plan_listo")
    acciones = [a for a in (listo[1].get("acciones", []) if listo else []) if a.get("herramienta") == "widgets_luna"]
    if not acciones:
        return ""
    # Con los MISMOS nombres de la herramienta: con "reloj de Norbanner" el verificador dijo que 'reloj_digital' no
    # existía en Música (2026-12-17).
    nombres = {kind: nombre for nombre, kind in wl.TIPOS.items()}
    try:
        d = norbanner.leer()
        lineas = []
        for a in acciones:
            args = a.get("args") or {}
            t = norbanner._buscar_tema(d, args.get("escritorio", ""))
            antes = [w.get("kind") for w in (t or {}).get("widgets", [])]
            d = wl.con_widgets(d, args["escritorio"], args.get("poner", []), args.get("quitar", []))
            t = norbanner._buscar_tema(d, args["escritorio"])
            despues = []
            for w in t.get("widgets", []):
                x, y, ancho, alto = wl._caja(w)
                estilo = f", estilo {w['style']}" if w.get("style") else ""
                despues.append(f"{nombres.get(w['kind'], w['kind'])} en x={x:.0f} y={y:.0f} "
                               f"({ancho:.0f}x{alto:.0f}{estilo}, fondo {w.get('background')})")
            quedan = {nombres.get(w["kind"], w["kind"]) for w in t.get("widgets", [])}
            quitados = sorted({nombres.get(k, k) for k in antes} - quedan)
            lineas.append(f"Escritorio {t['name']}: tenía {[nombres.get(k, k) for k in antes]}; se quitan {quitados}"
                          "; queda (lo que ya estaba se reacomoda y toma el estilo del plan):\n  - "
                          + "\n  - ".join(despues))
    except Exception as ex:  # noqa: BLE001 - solo es una nota para el verificador
        return f"(no pude calcular el resultado de los widgets: {ex})"
    return ("RESULTADO en los escritorios (calculado por el código; los nombres de widgets YA fueron validados por el "
            "código, existen y son correctos: NO rechaces por nombres; el lugar y el tamaño los pone el código; juzga "
            "solo si esto es lo que pidió el usuario y nada más):\n" + "\n".join(lineas))


def _resultado_deshacer():
    """Qué hace de verdad cada 'deshacer' del plan. Sin esto el verificador solo veía "índice 49" y adivinaba:
    2026-12-15 rechazó 3 veces "deshaz el último cambio de norbanner, regresa al tema oscuro" diciendo que deshacer
    "no restaura el estado anterior porque la configuración es acumulativa" (falso: guarda la copia completa)."""
    listo = _ctx.get("plan_listo")
    if not listo:
        return ""
    hist = sistema.historial()
    lineas = []
    for a in listo[1].get("acciones", []):
        if a.get("herramienta") != "deshacer":
            continue
        i = (a.get("args") or {}).get("indice")
        if not isinstance(i, int) or not 0 <= i < len(hist):
            continue
        e = hist[i]
        linea = (f"deshacer #{i} = deshace la acción #{i} ({e['fecha']} {e['herramienta']}: {e['resumen']}). "
                 "Antes de esa acción se guardó una copia COMPLETA: deshacer la vuelve a poner tal cual, así que todo "
                 "queda exactamente como estaba antes de esa acción.")
        if e["herramienta"] in ("norbanner", "escritorio") and isinstance(e.get("deshacer"), dict) \
                and "config" in e["deshacer"]:
            try:
                antes, ahora = norbanner.estado(e["deshacer"]["config"]), norbanner.estado(norbanner.leer())
                cambia = [f"{k}: {json.dumps(ahora[k], ensure_ascii=False)} -> {json.dumps(antes[k], ensure_ascii=False)}"
                          for k in ahora if antes.get(k) != ahora[k]]
                linea += " Cambios en Norbanner (ahora -> después de deshacer): " + ("; ".join(cambia) or "ninguno visible")
            except Exception as ex:  # noqa: BLE001 - solo es una nota para el verificador
                linea += f" (no pude calcular los cambios: {ex})"
        lineas.append(linea)
    if not lineas:
        return ""
    return ("RESULTADO de deshacer (calculado por el código; juzga por esto: si deja lo que el usuario pidió, "
            "APRUEBA):\n" + "\n".join(lineas))


def _resultado_panel():
    """Cómo quedan las tarjetas del panel con el plan ya arreglado por el código."""
    listo = _ctx.get("plan_listo")
    if not listo:
        return "(sin plan)"
    d = diseno.actual()
    for a in listo[1].get("acciones", []):
        try:
            if a.get("herramienta") == "editar_panel":
                d = diseno.editar_panel(d, json.loads(json.dumps(a["args"])))
            elif a.get("herramienta") == "diseno":
                d = a["args"]["diseno"]
        except Exception as e:  # noqa: BLE001 - solo es una nota para el verificador
            return f"(no se pudo calcular: {e})"
    antes = [t if isinstance(t, str) else t.get("titulo") for w in diseno.actual().get("widgets", [])
             if w.get("tipo") == "panel" for t in w.get("tarjetas", [])]
    despues = [t if isinstance(t, str) else {k: t.get(k) for k in ("titulo", "dato", "datos", "forma") if t.get(k)}
               for w in d.get("widgets", []) if w.get("tipo") == "panel" for t in w.get("tarjetas", [])]
    return f"tarjetas del panel ANTES {json.dumps(antes, ensure_ascii=False)} -> DESPUÉS {json.dumps(despues, ensure_ascii=False)}"


# Verbos de borrar que NO van negados: "sin quitar sus ajustes" / "no borres nada" no son una orden de borrar.
# Antes bastaba "quita" en cualquier parte + "lo de" (que coincidía con "todo lo demás"): un pedido de diseño
# terminó en quitar_marca (2026-12-08).
_NO_NEGADO = r"(?<!\bsin )(?<!\bno )(?<!\bni )"
BORRAR = re.compile(_NO_NEGADO + r"\b(desinstal\w*|quit[aeo]\w*|borr[aeo]\w*|elimin[aeo]\w*)", re.I)
BORRAR_LIMPIAR = re.compile(_NO_NEGADO + r"\b(desinstal\w*|borr[aeo]\w*)", re.I)
MARCA = re.compile(r"\b(lo de|que tenga que ver|relacionad\w*|de la marca)\b", re.I)


# Peticiones de Norbanner tan claras que no hay nada que adivinar: el código arma el plan (con tu s/N y deshacer).
# 2026-12-15 "quiero que se oculte la barra de tareas": el 9B falló 5 veces seguidas (JSON roto, acciones de más,
# verificador que "no veía" el argumento). La palabra manda, no el modelo.
_BARRA_NB = re.compile(r"barra( de tareas)?|taskbar|norbanner", re.I)
_SIEMPRE_NB = re.compile(r"siempre visible|(que )?(ya )?no se (oculte|esconda)|deja de (ocultar|esconder)se|"
                         r"(muestra|mostrar|deja|pon) (la barra( de tareas)? )?(siempre|fija)|fija la barra", re.I)
_OCULTA_NB = re.compile(r"ocult|escond|auto-?ocult", re.I)


def norbanner_atajo(peticion):
    """Plan hecho por el código para ocultar/mostrar la barra de Norbanner; texto si ya está así; None si no aplica."""
    if not (norbanner.instalado() and _BARRA_NB.search(peticion)):
        return None
    if _SIEMPRE_NB.search(peticion):
        ocultar = False
    elif _OCULTA_NB.search(peticion) and not re.search(r"no (sale|aparece|se oculta)\b|iconos?|widgets?", peticion, re.I):
        ocultar = True
    else:
        return None
    try:
        if norbanner.estado(norbanner.leer())["ocultar"] == ocultar:
            return ("La barra ya " + ("se oculta sola (sale al pasar el mouse por el borde)." if ocultar
                                      else "está siempre visible.") + " No cambié nada.")
    except (OSError, ValueError):
        return None
    print("  [diseñador] barra de Norbanner: " + ("ocultar sola" if ocultar else "siempre visible") + " (sin IA)")
    return {"explicacion": ("La barra se va a ocultar sola: sale al pasar el mouse por el borde." if ocultar
                            else "La barra va a quedar siempre visible."),
            "acciones": [{"herramienta": "norbanner", "args": {"ocultar": ocultar}}]}


# 2026-12-17 escritorio Música "minimal abajo". Con la IA el plan salía bien, pero el verificador 9B lo rechazó 6 veces
# seguidas inventando que los widgets de música no existían: el código arma el plan (sigue pidiendo s/N).
_MUSICA_ESC = re.compile(r"escritorio (de )?m[uú]sica|m[uú]sica.{0,30}minimal|minimal.{0,40}m[uú]sica", re.I)
_PIEZAS_MUSICA = [("reproductor", r"reproductor|player"), ("visualizador", r"visuali[sz]ador|onda"),
                  ("letra", r"\bletras?\b|lyrics"), ("reloj", r"\brel[oe][jg]\b"),
                  ("controles", r"controles|volumen")]


# 2026-12-17: "los widgets ponlos en transparente y el efecto de ondas de la musica ponlas de este estilo [imagen de
# mármol líquido en semitono], el widget de los iconos del sistema no salen todos y no me deja cerrarlos".
_ESTILO_MUSICA = re.compile(r"(ondas?|efecto|visuali[sz]ador)\b.{0,40}m[uú]sica.{0,40}(estilo|como|as[ií])|"
                            r"iconos del sistema.{0,40}(no salen|cerrar|faltan)|"
                            # "la idea es que el efecto liquido sea en toda la pantalla y que tenga los colores del
                            # fondo de pantalla pero en desvanecido" (2026-12-17)
                            r"efecto l[ií]quido|luces l[ií]quidas|"
                            # "que cada color sea una nota musical en este escritorio, tanto las ondas como las luces
                            # LED" / "que se distingan las ondas" (2026-12-17)
                            r"nota musical|notas musicales|se distingan las h?ondas|"
                            # "si cambian los led, hazlas de este estilo [mármol líquido morado] y con colores del
                            # fondo de pantalla" (2026-12-17)
                            r"de este estilo.{0,60}colores del fondo|m[aá]rmol|"
                            # "se ve pixeleado y no abarca toda la pantalla" / "mejor calidad como en vector"
                            r"pixelead|no a[bv]arca toda la pantalla|como en vector|"
                            # "se tiene que ver el video de atrás, las ondas ... como parte del video"
                            r"ver el video de atr[aá]s|parte del video|"
                            # "las ondas y las luces leds deben combinar con el wallpaper" (2026-12-17)
                            r"combin\w*.{0,30}(wallpaper|fondo)|regla de color|"
                            # "el reloj en todos los escritorios debe ser así, la barra de música no se debe poder
                            # mover ... control del volumen ... un widget que se esconda ... dependiendo el género
                            # será el estilo de la letra" (2026-12-17)
                            r"barra de m[uú]sica|estilo de la letra|widget que se esconda|rel[oó][jg].{0,30}todos los escritorios|"
                            # "no me deja interactuar con la línea del tiempo y el de volumen, está muy separado este
                            # widget, quita esto, aquí debe decir Música, y no sale la letra de la canción" (2026-12-17)
                            r"l[ií]nea del? tiempo|debe (de )?decir m[uú]sica|no sale la letra|"
                            # "que el control de volumen sea un botón, no me des el slider hasta que apriete el botón"
                            r"volumen sea un bot[oó]n|"
                            # "agrega la lista de canciones también en botón y que despliegue la lista" (2026-12-17)
                            r"lista de canciones|"
                            # "acomoda bien esta parte [el reproductor]" (2026-12-17)
                            r"acomoda bien esta parte|"
                            # "a la línea de música ponle un diseño así [vinilo]" (2026-12-17)
                            r"l[ií]nea de m[uú]sica|"
                            # "mejor vamos a hacer esto [Player-animation.gif] pero al darle clic que salga algo así"
                            r"al darle cli(c|ck) que salga|"
                            # "solo debe salir el disco girando ... quítale el fondo a todo" (2026-12-17)
                            r"disco girando|qu[ií]tale el fondo|"
                            # "el disco debe estar en grande y a la mitad de la parte de abajo" (2026-12-17)
                            r"disco debe estar|"
                            # "no sube del todo el disco, solo un poco ... a su alrededor deben salir las canciones"
                            r"sube del todo el disco|alrededor deben salir|"
                            # "que salgan más canciones a su alrededor del disco" (2026-12-17)
                            r"m[aá]s canciones|"
                            # "en medio pon la canción que está y atrás de ella las que ya pasaron, enfrente las que
                            # todavía no salen" (2026-12-17)
                            r"canciones que ya pasaron|"
                            # "el diseño que hizo está mal / la idea está bien pero la ejecutó mal / el disco está
                            # cortado, le dejó un borde / el reloj no está en medio" (2026-12-17, sobre Codex)
                            r"la ejecut[oó] mal|el dise[nñ]o que hizo|disco tambi[eé]n est[aá] cortado|"
                            r"relo[jg] no est[aá] en ?medio|"
                            # la flecha de abajo del vinilo salía como cuadrito / reloj de arena (2026-12-17)
                            r"flecha de abajo|reloj de arena|"
                            # "pero está mal puesto esto" (título y botones corridos de la portada, 2026-12-17)
                            r"est[aá] mal puesto|"
                            # "también las flechas arréglalas" (2026-12-17)
                            r"flecha[rs]? arr[eé]gla|"
                            # "la animación del disco ya no debe ser hacia arriba sino salir de la derecha hacia la
                            # izquierda" (2026-12-17)
                            r"animaci[oó]n del disco|derecha hacia la izquierda|"
                            # "pero el disco solo debe asomar la mitad" (2026-12-17)
                            r"asomar la mitad|"
                            # "cuando el disco está oculto no pongas el nombre de la canción, los colores de cada nota
                            # deben ser diferentes, solo las LED deben tener difuminado" (2026-12-17)
                            r"disco est[aá] oculto|colores de cada nota|"
                            # "agrégale más cosas a la pantalla para tener una experiencia musical más visual"
                            r"experiencia musical|m[aá]s visual|"
                            # "los colores deben ser los que están de fondo de pantalla" (2026-12-17)
                            r"colores deben ser los (que est[aá]n )?de(l)? fondo|"
                            # modo disco (2026-12-17): "cada vez que se reproduzca una canción... slime goteando...
                            # palpitar como corazón... ruedita del ratón" / "si no se escucha ninguna canción quitas
                            # todo menos el disco y abajo pones el reloj"
                            r"se reprodu[sz]ca una canci[oó]n|slime|palpit|ruedita|quitas todo menos el disco|"
                            # "el fondo debe ser del color del álbum en pantalla completa, las canciones deben rodear
                            # todo el disco, los botones no funcionan muy bien" (2026-12-17)
                            r"rodear todo el disco|color del [aá]lbu[mnl]?.{0,40}pantalla completa|botones no funcionan|"
                            r"efecto de slime|"
                            # "la línea del tiempo se traba al adelantar o atrasar, los colores de las LED deben ser
                            # las mismas que las ondas, falta la letra en diferente estilo y ritmo" (2026-12-17)
                            r"l[ií]nea del? tiempo se traba|mism[ao]s que las ondas|letra de la ?canci[oó]n en diferente|"
                            # "mejora el diseño del slime... como las ondas con curvas" / "algo así me imagino las
                            # letras" (Pinterest) / "también usa la parte de arri[bv]a y abajo" (2026-12-17)
                            r"dise[ñn]o del slime|me imagino las letras|parte de arri[bv]a y abajo|"
                            r"efecto de slime se tiene que ver|reflejos deben ser del reflejo|desface|desfase|"
                            r"calidad del slime|pasa por todas las canciones|salga justo cuando se escucha|"
                            # "cuando no suena nada de música conserva el wallpaper que tengo, no dejes una pantalla
                            # en negro" (2026-12-18)
                            r"conserv\w* el (wallpaper|fondo)|pantalla en negro|no suena nada", re.I)  # la referencia del líquido negro brillante  # "el disco solo déjale el efecto de slime algo así"
_MSI_LUCES = re.compile(r"msi.{0,60}(luces|led)|(luces|led).{0,60}msi|mystic", re.I)
_LED = re.compile(r"\bleds?\b|luces led", re.I)


def _servicio_corriendo(nombre):
    try:
        import subprocess
        r = subprocess.run(["sc", "query", nombre], capture_output=True, text=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return "RUNNING" in r.stdout
_TRANSPARENTE = re.compile(r"transparent|sin fondo", re.I)


_TEXTO_MSI = ("desactivo lo de Mystic Light de MSI Center (Mystic_Light_Service y LightKeeperService, que vuelve a "
              "abrir LEDKeeper2): su AI Engine cambia de escenario solo y en cada cambio manda apagar las luces o "
              "escribe encima de lo que pone Luna por OpenRGB (pide permiso de admin; MSI Center sigue funcionando "
              "para lo demás)")


def _ledkeeper_corriendo():
    import subprocess
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq LEDKeeper2.exe", "/NH"], capture_output=True, text=True,
                           timeout=10, creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError):
        return False
    return "ledkeeper2" in r.stdout.lower()


def _servicios_luces_msi():
    """Los servicios de Mystic Light que siguen corriendo; si ya están apagados pero LEDKeeper2 sigue vivo (lo abre
    una tarea programada de MSI, 2026-12-18), los dos otra vez: su script extra deshabilita esa tarea."""
    from ..herramientas import optimizacion
    vivos = [s for s in optimizacion.SERVICIOS_LUCES_MSI if _servicio_corriendo(s)]
    return vivos or (list(optimizacion.SERVICIOS_LUCES_MSI) if _ledkeeper_corriendo() else [])


# "MSI tiene control de luces y rendimiento, quítaselo o vincúlalo con Luna" (2026-12-18)
_MSI_RENDIMIENTO = re.compile(r"msi.{0,80}(rendimiento|ventilador|control|ai engine|escenario)|"
                              r"(rendimiento|ventilador).{0,80}msi", re.I)


def msi_luces_atajo(peticion):
    """2026-12-18: "hay un error con las luces LED, creo que viene de MSI Center" / "MSI tiene control de luces y
    rendimiento, quítaselo o vincúlalo con Luna". Sin IA: apaga lo de MSI Center que siga corriendo (luces; y si
    habla de rendimiento, también el núcleo con AI Engine/User Scenario y el del gabinete) y reinicia las luces."""
    if not (_MSI_LUCES.search(peticion) or _MSI_RENDIMIENTO.search(peticion)):
        return None
    from ..herramientas import optimizacion
    msi = _servicios_luces_msi()
    rendimiento = []
    if _MSI_RENDIMIENTO.search(peticion):
        rendimiento = [s for s in optimizacion.SERVICIOS_RENDIMIENTO_MSI if _servicio_corriendo(s)]
    acciones, partes = [], []
    if msi or rendimiento:
        acciones.append({"herramienta": "servicios", "args": {"servicios": msi + rendimiento}})
        if msi:
            partes.append(_TEXTO_MSI)
        if rendimiento:
            partes.append("apago el núcleo de MSI Center (su AI Engine y User Scenario cambian solos el rendimiento "
                          "y los ventiladores) y el servicio del gabinete: MSI no deja vincularlos con Luna, así que "
                          "Luna se queda con el rendimiento automático y FanControl; True Color y Game Highlights "
                          "siguen igual (pide permiso de admin)")
    acciones.append({"herramienta": "luces", "args": {"modo": "vivo"}})
    partes.append("reinicio las luces de Luna en modo vivo: con música toman los colores del álbum y sin música los "
                  "de la pantalla en arcoíris, cada LED de un color")
    return {"explicacion": "Para las luces LED " + "; luego ".join(partes) + ".", "acciones": acciones}


_LETRA_MOTION = re.compile(r"motion|mothion|moution|subt[ií]tulos|efectos visuales.{0,60}letra|"
                           r"letras?.{0,60}efectos visuales|canciones favoritas|favoritas de apple|lista de favoritas|"
                           r"bkl_grafics|ediciones|\bedits?\b|lyric video|collage|colash|imagenes recortadas|"
                           r"im[aá]genes recortadas|disco transparente", re.I)


def letra_motion_atajo(peticion):
    """2026-12-18: "hacer 63 ediciones como unravel... que esté interactuando la letra con los efectos de motion
    graphics", "pon el edit ya preestablecido para que Luna solo ponga la canción de fondo" y "que el disco
    interactúe con los edits". Sin IA: recompila si el exe no pone los edits de fondo y luego Luna lee las Favoritas,
    publica sus edits y renderiza los que falten."""
    if not _LETRA_MOTION.search(peticion):
        return None
    from ..herramientas import widgets_luna as wl
    acciones, partes = [], []
    if not wl.soporta(kinds=["lyrics"]):
        acciones.append({"herramienta": "actualizar_norbanner", "args": {"version": "actual"}})
        partes.append("recompilo Norbanner para que ponga el edit de cada favorita de fondo, sincronizado con la "
                      "canción, y que el disco tiemble y se encienda con cada golpe del edit")
    acciones.append({"herramienta": "letra_motion", "args": {}})
    partes.append("leo tus Favoritas de Apple Music y publico su edit de motion graphics (las que no son favoritas "
                  "siguen con las ondas y la letra de siempre)")
    return {"explicacion": "En el escritorio Música " + "; luego ".join(partes) + ".", "acciones": acciones}


def musica_estilo_atajo(peticion):
    """Widgets del escritorio Música transparentes + visualizador líquido + iconos de la bandeja (todos y con menú).
    Si el exe aún no lo dibuja, primero recompila el Norbanner de Luna."""
    puesto = escritorio_puesto()
    if not (_ESTILO_MUSICA.search(peticion) or (_TRANSPARENTE.search(peticion) and
                                                 isinstance(puesto, str) and puesto.lower() in ("música", "musica"))):
        return None
    from ..herramientas import widgets_luna as wl
    try:
        t = norbanner._buscar_tema(norbanner.leer(), "Música")
    except (OSError, ValueError):
        return None
    if not t:
        return None
    acciones = []
    partes = []
    if not wl.soporta(kinds=["visualizer", "lyrics"]):
        acciones.append({"herramienta": "actualizar_norbanner", "args": {"version": "actual"}})
        partes.append("Recompilo Norbanner con el vinilo al centro, su portada girando y la letra al "
                      "ritmo de cada canción. El clic en el disco abre o cierra la cola y los controles. La "
                      "letra y el fondo se ven mientras suena la canción y se ocultan al pausarla.")

        partes.append("con el botón de lista junto al volumen: despliega las canciones "
                      "que vienen en tu app de música (Luna las lee de Apple Music y les averigua el estilo de la "
                      "letra antes de que suenen)")
        partes.append("con el volumen como botón (la bocina; al apretarlo sale la barra en "
                      "una cápsula de vidrio y se esconde al quitar el mouse), una sola línea de tiempo, la que se "
                      "arrastra con el mouse (abajo del reproductor), el panel de la derecha pegado a la orilla y sin la rayita (sale al "
                      "acercar el mouse), el nombre del escritorio en el panel de abajo (Música en vez de "
                      "«Escritorio 1») y la letra: Apple Music manda «Artista — Álbum» y así no se encontraba; ahora "
                      "se separa")
        partes.append("ya va el reloj de vidrio (como el del iPhone), el volumen abajo de la "
                      "línea de tiempo del reproductor (que ya no se mueve), el panel de la derecha que se esconde "
                      "con el brillo y los iconos del sistema, la letra con estilo según el género de la canción (el "
                      "que manda Apple Music o, si no, el que averigua Luna)")
        partes.append("también va el mármol líquido en toda la pantalla (bandas claras y oscuras que "
                      "se tuercen como pintura, con brillos finos en las orillas, en los colores de tu fondo de "
                      "pantalla; la música lo acelera y lo tuerce más y cada golpe suelta una onda clara), los iconos "
                      "del sistema en columnas y el clic derecho en cada icono para cerrarlo; los LED siguen por nota")
    msi = _servicios_luces_msi() if _MSI_LUCES.search(peticion) else []
    if msi:
        # 2026-12-17: el AI Engine de MSI Center manda "Mystic Light:Off" en cada cambio de escenario (7 veces ese
        # día): apagaba los LED de Luna. 2026-12-18: también LightKeeperService.
        acciones.append({"herramienta": "servicios", "args": {"servicios": msi}})
        partes.append(_TEXTO_MSI)
    # ("las luces las cambias dependiendo las notas musicales": "luces" sin "led" también cuenta)
    if (_LED.search(peticion) or re.search(r"\bluces\b", peticion, re.I)) and \
            re.search(r"\bnotas?\b|combin|m[aá]rmol|\bondas\b", peticion, re.I):  # "si cambian los led" no pide reiniciarlas
        try:
            from .. import luces as _l
            modo = (_l.leer_estado() or {}).get("modo")
        except Exception:  # noqa: BLE001
            modo = None
        if modo in (None, "vivo", "pantalla", "espejo"):
            acciones.append({"herramienta": "luces", "args": {"modo": "vivo"}})
            partes.append("reinicio las luces LED en modo vivo: en el escritorio Música toman los colores de tu fondo "
                          "(sacados una sola vez, sin escanear la pantalla) y cada nota que suena es un tono de "
                          "ellos; en los demás escritorios siguen la pantalla")
    try:  # las luces toman los colores de la paleta: que salga del video de fondo que está puesto
        from ..herramientas import fondo
        colores_mal = fondo.colores_de_pantalla()
    except Exception:  # noqa: BLE001 - sin Lively o sin video: se queda la paleta que hay
        colores_mal = None
    if colores_mal:
        acciones.append({"herramienta": "reparar", "args": {"problemas": ["colores_fondo"]}})
        partes.append("saco un cuadro de tu video de fondo para que los colores salgan de él")
    if re.search(r"rel[oó][jg].{0,30}todos los escritorios", peticion, re.I):
        # Antes que Música: el último escritorio que se toca es el que queda en pantalla.
        # El reloj de vidrio es el de Luna (luna_reloj): donde haya un reloj de Norbanner, se cambia por el de Luna.
        try:
            temas = norbanner.leer().get("desktop", {}).get("themes", [])
        except (OSError, ValueError):
            temas = []
        for tema in temas:
            kinds = {w.get("kind") for w in tema.get("widgets", [])}
            if "clock" in kinds and not wl.es_musica(tema.get("name")):
                acciones.append({"herramienta": "widgets_luna", "args": {
                    "escritorio": tema["name"], "poner": ["reloj"], "quitar": ["reloj_digital"]}})
                partes.append(f"en {tema['name']} cambio el reloj de Norbanner por el reloj de vidrio de Luna")
    acciones.append({"herramienta": "widgets_luna", "args": {
        "escritorio": t["name"], "poner": ["reproductor", "visualizador", "letra", "controles"],
        "quitar": ["reloj"]}})  # modo disco: el reloj lo dibuja el reproductor (solo sin música)
    partes.append(f"en el escritorio {t['name']} dejo todos los widgets transparentes (sin fondo) y las luces "
                  "líquidas en toda la pantalla, detrás de todo")
    print("  [diseñador] escritorio Música: transparente + visualizador líquido (sin IA)")
    texto = "; ".join(partes)
    return {"explicacion": texto[:1].upper() + texto[1:] + ".", "acciones": acciones}


def musica_atajo(peticion):
    """Plan del código para el escritorio Música minimal abajo; None si la frase no es de eso."""
    if not (_MUSICA_ESC.search(peticion) and re.search(r"minimal|reproductor|visuali|letra|lyrics", peticion, re.I)):
        return None
    poner = [n for n, rx in _PIEZAS_MUSICA if re.search(rx, peticion, re.I)]
    if not poner:  # "minimal abajo" a secas: el diseño completo
        poner = [n for n, _ in _PIEZAS_MUSICA]
    try:
        d = norbanner.leer()
    except (OSError, ValueError):
        return None
    t = norbanner._buscar_tema(d, "Música") or norbanner._buscar_tema(d, "Musica")
    nombre = t["name"] if t else "Música"
    tiene = {w.get("kind") for w in (t or {}).get("widgets", [])}
    from ..herramientas import widgets_luna as wl
    # minimal: lo que no se pidió y no es de música (p. ej. el reloj propio de Norbanner) se quita
    quitar = [n for n, k in wl.TIPOS.items() if k in tiene and n not in poner]
    abajo = {"letra": "la letra sincronizada", "visualizador": "la onda que sigue la música",
             "reproductor": "el reproductor de vidrio"}
    otros = {"reloj": "el reloj de Luna va arriba al centro",
             "controles": "los controles de volumen abajo a la derecha"}
    quitados = {"reloj_digital": "el reloj de Norbanner"}
    print("  [diseñador] escritorio Música minimal abajo (sin IA)")
    partes = [f"En el escritorio {nombre} dejo el centro libre para tu fondo"]
    if any(p in abajo for p in poner):
        partes.append("abajo al centro, de arriba hacia abajo: " + ", ".join(abajo[p] for p in abajo if p in poner))
    partes += [otros[p] for p in otros if p in poner]
    if quitar:
        partes.append("quito " + ", ".join(quitados.get(q, q) for q in quitar))
    return {"explicacion": "; ".join(partes) + ".",
            "acciones": [{"herramienta": "widgets_luna", "args": {"escritorio": nombre, "poner": poner,
                                                                   "quitar": quitar}}]}


# "ve qué tiene de nuevo o qué agrega" (2026-12-15): solo lectura, la responde el código con las notas oficiales.
NOVEDADES = re.compile(r"novedad|de nuevo|qu[eé] (agrega|trae|a[nñ]ade|cambia|mejora)|changelog|notas de (la )?versi",
                       re.I)


# "haz que Luna clone las actualizaciones para que no dañe los parches" (2026-12-15)
ACTUALIZAR = re.compile(r"(actualiza|instala la (nueva|[uú]ltima)|clona).{0,40}norbanner|norbanner.{0,80}"
                        r"(actualiza|clone|clona|nueva versi)|actualiza\w*\s+(a\s+)?moon\b", re.I)


# "instala luna system" (2026-12-15): la misma versión compilada otra vez con los parches de hoy (panel Luna System).
LUNA_SYSTEM = re.compile(r"luna\s*s[iy]st?em|(re)?compila (otra vez )?(a )?(norbanner|moon\b)|(vuelve a poner|reaplica) los parches|"
                         r"(vuelve|volver) a compilar (a )?(norbanner|moon\b)", re.I)  # 2026-12-16


def pide_actualizar(peticion):
    """'actualiza norbanner' sí; 'qué agrega la actualización de norbanner' es solo una pregunta (NOVEDADES)."""
    # 2026-12-16: "apaga BUSCAR actualizaciones en los ajustes" es un ajuste, no actualizar
    ajuste = re.search(r"(apaga|desactiva|quita|enciende|activa|prende)\w*.{0,40}(buscar|busque|busqueda|búsqueda)"
                       r"|(buscar|busqueda|búsqueda) (de )?actualizaciones.{0,40}(ajuste|apag|desactiv)", peticion, re.I)
    return bool(ACTUALIZAR.search(peticion) or LUNA_SYSTEM.search(peticion)) and not NOVEDADES.search(peticion) \
        and not ajuste


def actualizar_plan(peticion=""):
    return plan_actualizar("actual" if LUNA_SYSTEM.search(peticion) and not ACTUALIZAR.search(peticion) else "ultima")


def plan_actualizar(version):
    if version == "actual":
        return {"explicacion": "Vuelvo a compilar Moon desde su código y lo instalo. Respaldo lo de antes.",
                "acciones": [{"herramienta": "actualizar_norbanner", "args": {"version": "actual"}}]}
    return {"explicacion": "Reviso todo el código nuevo del autor de Norbanner y lo escribo en Moon, en una copia aparte; "
                           "compilo, instalo, pruebo y, si algo truena, regreso sola a la de antes. Tarda bastante (puede "
                           "pasar de una hora).",
            "acciones": [{"herramienta": "actualizar_norbanner", "args": {"version": "ultima"}}]}


WIDGETS_ENCIMADOS = re.compile(r"widgets?.{0,60}(encim|sobrepu|empalm|se tapan|tapa (el|a|al)|amontonad)|"
                               r"(encim|sobrepu|empalm|amontonad)\w*.{0,40}widgets?", re.I)
COLORES_DEL_FONDO = re.compile(r"\bcolor(es)?\b.{0,80}\b(del|por el|seg[uú]n el|con el) fondo", re.I)


def fondo_atajo(peticion, cfg, carpetas=None):
    """'pon el wallpaper que está en videos X': el código busca el video y arma el plan (instala Lively si falta).
    Plan dict, texto (no lo encontró / hay varios), o None si la frase no es de eso."""
    from ..herramientas import fondo
    if WIDGETS_ENCIMADOS.search(peticion):
        # 2026-12-16: la barra apareció abajo, el área bajó y "Sistema" tapó a "Hábitos". La IA general lo confundía
        # con el arrastre o el orden de las capas; el código sabe medirlo.
        from ..herramientas import widgets_luna
        texto = widgets_luna.encimados()
        if not texto:
            return "Revisé los widgets del escritorio puesto: ninguno se encima ni se sale de la pantalla."
        print("  [diseñador] widgets encimados (sin IA)")
        return {"explicacion": f"{texto} Pongo cada widget de Luna en su lugar, con el tamaño que cabe.",
                "acciones": [{"herramienta": "reparar", "args": {"problemas": ["widgets_encimados"]}}]}
    if COLORES_DEL_FONDO.search(peticion):
        # 2026-12-16: "el color en los widgets ... debe cambiar por el fondo de pantalla, no por lo que esté viendo".
        # No es poner otro video: los colores salen de la pantalla (y parpadean) en vez del fondo.
        texto = fondo.colores_de_pantalla()
        if not texto:
            return "Los colores de los widgets ya salen de tu fondo de pantalla."
        print("  [diseñador] colores del fondo, no de la pantalla (sin IA)")
        return {"explicacion": f"{texto} Saco un cuadro de tu fondo de video para que los colores salgan de él.",
                "acciones": [{"herramienta": "reparar", "args": {"problemas": ["colores_fondo"]}}]}
    nombre = fondo.pedido(peticion)
    return fondo_plan(nombre, cfg, carpetas) if nombre else None


def fondo_plan(nombre, cfg, carpetas=None):
    """El plan para poner ese archivo de fondo, o un texto (no está, o hay varios)."""
    from ..herramientas import fondo
    ruta = Path(nombre)
    hallados = [ruta] if ruta.is_absolute() and ruta.is_file() else fondo.buscar(nombre, carpetas)
    if not hallados:
        return f"No encontré ningún video que se llame '{nombre}' en Videos, Imágenes, Descargas ni Escritorio."
    exactos = [h for h in hallados if h.stem.lower() == Path(nombre).stem.lower()]
    if len(exactos) == 1:
        hallados = exactos
    if len(hallados) > 1:
        return "Encontré varios videos con ese nombre; dime cuál:\n" + "\n".join(f"- {h}" for h in hallados[:10])
    print(f"  [diseñador] fondo de video: {hallados[0]} (sin IA)")
    acciones = [] if fondo.lively_instalado(cfg) else [
        {"herramienta": "instalar_programa", "args": {"programa": "lively"}}]
    acciones.append({"herramienta": "fondo_video", "args": {"archivo": str(hallados[0])}})
    return {"explicacion": (("Instalo Lively Wallpaper (gratis, de su GitHub oficial) y " if len(acciones) > 1 else "")
                            + f"pongo {hallados[0].name} de fondo; Norbanner deja ver el video y toma sus colores."),
            "acciones": acciones}


def atajo(peticion, cfg, confirmar, dominio=None):
    """Rutas de código antes del modelo. Si la petición nombra un perfil ("pon el perfil gaming"), se aplica TAL
    CUAL: sin IA, sin improvisar. Limpiar/optimizar en general usa el flujo de optimizar (mide, propone, confirma)."""
    from .. import perfiles
    if dominio == "diseno":
        from ..dominios import normal
        frase = normal(peticion)
        pedido = next((p for p in pedidos() if p.get("atajo") == "pedido_exacto"
                       and frase in {normal(f) for f in [p["frase"], *p.get("tambien", [])]}), None)
        if pedido:
            plan = {"acciones": pedido["plan"], "explicacion": pedido["sabe"]}
            _ctx.clear()
            _ctx.update({"peticion": peticion, "dominio": dominio})
            error = herramientas.validar_plan(plan, cfg, _ctx)
            respuesta = f"No pude preparar el cambio. {error}" if error else entregar(
                json.dumps(plan, ensure_ascii=False), cfg, confirmar)
            return {"agente": NOMBRE, "respuesta": respuesta, "aprobado": error is None, "intentos": 1}
    # Imagen con un DOCK (barra lateral): la visión + el código ya dan un diseño válido. El 9B, al reescribirlo,
    # devolvía JSON roto 3 veces (2026-12-07); aquí se entrega tal cual (con tu confirmación).
    entrada = replicar.entrada_en(peticion)
    if entrada and Path(entrada).suffix.lower() in replicar.IMAGEN and Path(entrada).is_file():
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        print(f"  [visión] {cfg['vision']['modelo']} mirando {entrada}...")
        vista = replicar.ver(entrada, cfg)
        b = replicar.borrador(vista, peticion) if vista else None
        if b and any(w["tipo"] == "dock" for w in b["widgets"]) and diseno.validar(b, cfg) is None:
            dock = next(w for w in b["widgets"] if w["tipo"] == "dock")
            if dock.get("barra_dentro"):
                texto_plan = (f"Vi un dock vertical. Pongo TU BARRA DE TAREAS de Windows en vertical a la {dock['lado']} "
                              "(mod 'Vertical Taskbar' de Windhawk), con fondo transparente (TranslucentTB), y detrás la "
                              "muesca oscura a media altura: tus apps quedan dentro de la muesca.")
            else:
                print("  [visión] ¿qué íconos tiene el dock? (pregunta concreta)")
                iconos = replicar.botones_dock(entrada, cfg)
                if iconos:
                    dock["botones"] = list(dict.fromkeys(iconos))
                texto_plan = (f"Vi un dock vertical. Lo pongo a la {dock['lado']}, a media altura, con los botones "
                              f"{', '.join(dock['botones'])}; la barra de Windows se oculta sola (aparece al llevar "
                              "el mouse abajo).")
            plan = {"explicacion": f"{texto_plan} Estilo que vi: {vista.get('estilo', '')}.",
                    "acciones": [{"herramienta": "diseno", "args": {"diseno": b}}]}
            _ctx.clear()
            _ctx.update({"instalados": [p for p in ("rainmeter", "translucenttb", "windhawk") if programas.instalado(cfg, p)],
                         "diseno": diseno.actual()})
            plan = herramientas.completar_plan(plan, _ctx)  # agrega instalar Rainmeter antes, si falta
            return {"agente": NOMBRE, "respuesta": entregar(json.dumps(plan, ensure_ascii=False), cfg, confirmar),
                    "aprobado": True, "intentos": 1}
    from ..dominios import PRUEBA_PANEL
    if PRUEBA_PANEL.search(peticion):  # MiSistema prueba él mismo la × de la tarjeta de programas
        from .. import pruebas_panel
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        if re.search(r"\btodo\b|complet|entero", peticion, re.I) and re.search(r"panel|widget", peticion, re.I):
            from .. import pruebas_todo
            print("\nVoy a probar TODO el panel con clics de verdad: la rayita, los botones de Ajustes, palomear un "
                  "hábito (y regresarlo), agregar un hábito de prueba (y borrarlo), lo que muestra cada tarjeta, el "
                  "reloj y la × de programas.\nMoveré el mouse unos 2-3 minutos: no lo uses mientras tanto.")
            if not confirmar():
                return {"agente": NOMBRE, "respuesta": "Prueba cancelada.", "aprobado": True, "intentos": 1}
            return {"agente": NOMBRE, "respuesta": pruebas_todo.probar_todo(cfg), "aprobado": True, "intentos": 1}
        if re.search(r"hora|reloj", peticion, re.I) and not re.search(r"cerra|cierr|×|programa", peticion, re.I):
            print("\nVoy a probar el reloj del panel: reviso su formato, tomo una captura y la IA lee la hora que "
                  "se ve para compararla con la de la PC. El panel se abrirá un momento.")
            return {"agente": NOMBRE, "respuesta": pruebas_panel.probar_hora(cfg), "aprobado": True, "intentos": 1}
        print("\nVoy a probar la × de la tarjeta 'Programas en ejecución' con un programa de prueba mío (no toco "
              "los tuyos).\nMoveré el mouse unos 30 segundos: no lo uses mientras tanto.")
        if not confirmar():
            return {"agente": NOMBRE, "respuesta": "Prueba cancelada.", "aprobado": True, "intentos": 1}
        return {"agente": NOMBRE, "respuesta": pruebas_panel.probar_cierre(cfg), "aprobado": True, "intentos": 1}
    if pide_actualizar(peticion):
        print("  [diseñador] actualizar Norbanner con el parche (sin IA)")
        _ctx.clear()
        _ctx.update({"solo": ("actualizar_norbanner", "deshacer"), "peticion": peticion, "instalados": ["norbanner"]})
        return {"agente": NOMBRE, "respuesta": entregar(json.dumps(actualizar_plan(peticion), ensure_ascii=False), cfg,
                                                        confirmar), "aprobado": True, "intentos": 1}
    if NOVEDADES.search(peticion) and re.search(r"norbanner|\bmoon\b|actualizaci|versi[oó]n|0\.1\.\d+", peticion, re.I):
        print("  [diseñador] novedades de Norbanner desde su GitHub (sin IA)")
        try:
            texto = norbanner.novedades()
        except Exception as e:  # noqa: BLE001 - sin internet o GitHub caído: se dice claro
            texto = f"No pude revisar las novedades de Norbanner ({e})."
        return {"agente": NOMBRE, "respuesta": texto, "aprobado": True, "intentos": 1}
    from .. import diagnostico_musica
    if diagnostico_musica.pide_vigilia(peticion):
        from .. import vigia_musica
        return {"agente": NOMBRE, "respuesta": vigia_musica.informe(), "aprobado": True, "intentos": 1}
    if diagnostico_musica.corresponde(peticion):
        informe, tiene_parche = diagnostico_musica.revisar()
        if not tiene_parche and re.search(r"arregl|solucion|repar|corrig", peticion, re.I):
            _ctx.clear()
            _ctx.update({"solo": ("actualizar_norbanner",), "peticion": peticion,
                         "instalados": ["norbanner"]})
            plan = {"explicacion": informe,
                    "acciones": [{"herramienta": "actualizar_norbanner", "args": {"version": "actual"}}]}
            informe = entregar(json.dumps(plan, ensure_ascii=False), cfg, confirmar)
        elif tiene_parche and re.search(r"arregl|solucion|repar|corrig|resincron", peticion, re.I):
            informe = diagnostico_musica.reparar_reloj() + "\n" + diagnostico_musica.revisar()[0]
        return {"agente": NOMBRE, "respuesta": informe, "aprobado": True, "intentos": 1}
    # El escritorio Música va antes que el fondo: "el efecto líquido con los colores del fondo de pantalla" caía en
    # "colores del fondo" (2026-12-17).
    mu = (letra_motion_atajo(peticion) or musica_estilo_atajo(peticion) or msi_luces_atajo(peticion)
          or musica_atajo(peticion))
    if mu:
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        _ctx.clear()
        _ctx.update({"solo": HERR_WIDGETS + ("actualizar_norbanner", "reparar", "servicios", "luces",
                                             "letra_motion"),
                     "peticion": peticion,
                     "instalados": ["norbanner"]})
        return {"agente": NOMBRE, "respuesta": entregar(json.dumps(mu, ensure_ascii=False), cfg, confirmar),
                "aprobado": True, "intentos": 1}
    fv = fondo_atajo(peticion, cfg)
    if fv:
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        _ctx.clear()
        _ctx.update({"solo": ("instalar_programa", "fondo_video", "deshacer"), "peticion": peticion,
                     "instalados": ["norbanner"]})
        return {"agente": NOMBRE, "respuesta": fv if isinstance(fv, str) else
                entregar(json.dumps(fv, ensure_ascii=False), cfg, confirmar), "aprobado": True, "intentos": 1}
    nb = norbanner_atajo(peticion)
    if nb:
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        _ctx.clear()
        _ctx.update({"solo": HERR_NORBANNER, "peticion": peticion, "instalados": ["norbanner"]})
        return {"agente": NOMBRE, "respuesta": nb if isinstance(nb, str) else
                entregar(json.dumps(nb, ensure_ascii=False), cfg, confirmar), "aprobado": True, "intentos": 1}
    nombre = perfiles.nombrado_en(peticion, cfg)
    if nombre is None and re.search(r"arregl|repar|error|falla|no funciona|no (sale|aparece|se ve|carga|abre|se oculta)|"
                                    r"se (rompi|descompu|desconfigur)|se ve mal|bug|recuadro|rect[aá]ngulo|cuadr(o|ito) (raro|gris|negro)|"
                                    r"escane", peticion, re.I):  # "escanea el wallpaper, me salió el recuadro" (2026-12-08)
        # Solución de errores: el código compara el diseño guardado con lo que hay en Windows (sin IA: no hay que
        # adivinar nada) y propone arreglar solo lo que no cuadra, con tu confirmación.
        from ..herramientas import reparar
        for m in nucleo.modelos_en_vram(cfg):
            nucleo.descargar_de_vram(cfg, m)
        print("  [diseñador] revisando el escritorio contra tu diseño...")
        problemas = reparar.diagnosticar(cfg)
        if re.search(r"recuadro|rect[aá]ngulo|cuadr(o|ito)", peticion, re.I):
            # Pidió lo del recuadro: solo eso (no reinicia la barra ni otras cosas que no pidió).
            problemas = [p for p in problemas if p["clave"] == "recuadro"]
        if not problemas:
            return {"agente": NOMBRE, "aprobado": True, "intentos": 1,
                    "respuesta": "Revisé el escritorio y todo está como dice tu diseño (mods, widgets, barra, vigía). "
                                 "Dime qué ves mal exactamente y lo cambio."}
        plan = {"explicacion": "Encontré esto:\n" + "\n".join(f"- {p['texto']}" for p in problemas),
                "acciones": [{"herramienta": "reparar",
                              "args": {"problemas": list(dict.fromkeys(p["clave"] for p in problemas))}}]}
        return {"agente": NOMBRE, "respuesta": entregar(json.dumps(plan, ensure_ascii=False), cfg, confirmar),
                "aprobado": True, "intentos": 1}
    if nombre is None and (DE_LUCES.search(peticion) or DE_WIDGETS.search(peticion)
                           or re.search(r"ventilador|\bfans?\b", peticion, re.I)):
        return None  # 2026-12-16: "el ciclo más LENTO" de las luces disparaba optimizar toda la PC; van a sus herramientas
    if nombre is None and dominio == "diseno":
        return None
    if nombre is None:
        # "optimiza / limpia / acelera mi compu...": el flujo completo de optimizar, donde la IA revisa todo sola
        # (uso real, comprobaciones, internet) y solo pregunta para aplicar.
        # "desinstala todo lo de Adobe y DaVinci": quitar una marca entera (programas, tareas, carpetas).
        if BORRAR.search(peticion) and MARCA.search(peticion):
            from .. import limpieza
            for m in nucleo.modelos_en_vram(cfg):
                nucleo.descargar_de_vram(cfg, m)
            return {"agente": NOMBRE, "respuesta": limpieza.quitar_marca(cfg, peticion, confirmar),
                    "aprobado": True, "intentos": 1}
        limpiar = re.search(r"limpi|restos|basura", peticion, re.I) or BORRAR_LIMPIAR.search(peticion)
        if limpiar or re.search(r"optimi|aceler|rendimiento|procesos|lent[ao]", peticion, re.I):
            from .. import optimizar
            for m in nucleo.modelos_en_vram(cfg):
                nucleo.descargar_de_vram(cfg, m)
            if limpiar and not re.search(r"optimi|aceler|rendimiento", peticion, re.I):
                todo = bool(re.search(r"\btodo\b", peticion, re.I))  # "limpia todo" = el usuario ya lo aprobó
                forzado = ""
                if re.search(r"fuer[cz]|forz", peticion, re.I):  # "y fuerza lo de Adobe": lo que antes estaba en uso
                    from .. import limpieza
                    forzado = limpieza.forzar(cfg, peticion)
                    print(forzado)
                r = optimizar.limpiar(cfg, todo)
                return {"agente": NOMBRE, "respuesta": (f"\nForzado:\n{forzado}\n" if forzado else "") + r,
                        "aprobado": True, "intentos": 1}
            return {"agente": NOMBRE, "respuesta": optimizar.correr(cfg), "aprobado": True, "intentos": 1}
        return None
    print(f"  [diseñador] perfil predefinido '{nombre}' (sin IA)")
    for m in nucleo.modelos_en_vram(cfg):  # el orquestador dejó su modelo cargado; aquí ya no hace falta
        nucleo.descargar_de_vram(cfg, m)
    return {"agente": NOMBRE, "respuesta": perfiles.aplicar(nombre, cfg, confirmar), "aprobado": True, "intentos": 1}


_PASADO = [r"\bhe (aplicado|actualizado|cambiado|configurado|puesto|activado|desactivado|agregado|añadido|quitado|"
           r"instalado|modificado|ajustado|creado|hecho)\b",
           r"\b(apliqué|actualicé|cambié|configuré|puse|activé|desactivé|agregué|añadí|quité|instalé|modifiqué|"
           r"ajusté|creé|hice)\b"]
_INFINITIVO = {"aplicado": "aplicar", "actualizado": "actualizar", "cambiado": "cambiar", "configurado": "configurar",
               "puesto": "poner", "activado": "activar", "desactivado": "desactivar", "agregado": "agregar",
               "añadido": "añadir", "quitado": "quitar", "instalado": "instalar", "modificado": "modificar",
               "ajustado": "ajustar", "creado": "crear", "hecho": "hacer", "apliqué": "aplicar",
               "actualicé": "actualizar", "cambié": "cambiar", "configuré": "configurar", "puse": "poner",
               "activé": "activar", "desactivé": "desactivar", "agregué": "agregar", "añadí": "añadir",
               "quité": "quitar", "instalé": "instalar", "modifiqué": "modificar", "ajusté": "ajustar",
               "creé": "crear", "hice": "hacer"}


def _sin_pasado(texto):
    """'He aplicado X' -> 'Voy a aplicar X': antes de confirmar nada está hecho todavía."""
    for patron in _PASADO:
        def cambio(m):
            v = _INFINITIVO[m.group(1).lower()]
            r = f"voy a {v}"
            return r.capitalize() if m.group(0)[0].isupper() else r
        texto = re.sub(patron, cambio, texto, flags=re.I)
    return texto


def entregar(respuesta, cfg, confirmar, origen=NOMBRE):
    plan = _plan_de(respuesta)
    # La explicación la escribe el modelo ANTES de aplicar nada: a veces en pasado ("He aplicado...") aunque luego
    # el código quite la acción o el usuario la cancele (2026-12-07). Se muestra como plan, y solo si queda algo.
    if plan["acciones"]:
        print("\nPlan: " + _sin_pasado(plan.get("explicacion", "")))
    elif not (leer_propuesta(respuesta) or _rescatar(respuesta) or {}).get("acciones"):
        # El modelo mismo no propuso nada: su "por qué no" sí sirve; un "ya lo hice" sin acciones es falso.
        texto = plan.get("explicacion", "")
        if texto and not any(re.search(p, texto, re.I) for p in _PASADO):
            return texto
        return "No encontré nada que cambiar para esa petición; no apliqué nada."
    else:
        # El modelo propuso cambios, pero el código vio que tu diseño ya los tiene. Si el usuario lo pide igual,
        # casi siempre es que en Windows NO se ve así (p. ej. TranslucentTB sin engancharse, 2026-12-07):
        # se revisa lo real en vez de decir "listo".
        from ..herramientas import reparar
        problemas = reparar.diagnosticar(cfg)
        if not problemas:
            return "Lo que pediste ya está en tu diseño y Windows lo muestra bien: no hay nada que cambiar."
        print("\nLo que pediste ya está en tu diseño, pero en Windows no se ve así:")
        for p in problemas:
            print(f"  - {p['texto']}")
        print("  Cómo revertir: no cambia el diseño, solo hace que Windows lo muestre como está guardado.")
        _ctx["entregando"] = {"explicacion": "Ya estaba en tu diseño, pero Windows no lo muestra así: " + "; ".join(
            p["texto"] for p in problemas), "acciones": [{"herramienta": "reparar", "args": {
                "problemas": [p["clave"] for p in problemas]}}]}  # Luna System: el panel muestra este plan
        if not confirmar():
            return "Ya estaba en el diseño; encontré problemas pero no los reparé (cancelado)."
        r = reparar.reparar(cfg, [p["clave"] for p in problemas])
        sistema.bitacora("reparar", "aplicado", {"claves": [p["clave"] for p in problemas]}, origen=origen)
        return "Ya estaba en el diseño, pero Windows no lo mostraba. Reparé:\n" + r
    resultados = []
    _ctx["entregando"] = plan  # Luna System: el panel muestra el plan completo antes de "Aplicar" (panel_luna.py)
    for i, a in enumerate(plan["acciones"], 1):
        h = herramientas.HERRAMIENTAS[a["herramienta"]]
        print(f"\n[{i}/{len(plan['acciones'])}] {a['herramienta']}: {h['descripcion']}")
        print(f"  Argumentos: {json.dumps(a.get('args') or {}, ensure_ascii=False)[:600]}")
        print(f"  Cómo revertir: {h['revertir']}")
        if not confirmar():
            sistema.bitacora(a["herramienta"], "cancelado", a.get("args"), origen=origen)
            resultados.append(f"{a['herramienta']}: cancelado.")
            continue
        try:
            resultados.append(f"{a['herramienta']}: {herramientas.ejecutar(cfg, _ctx, a, origen)}")
        except Exception as e:  # una acción que falla no aplica las siguientes a medias sin avisar
            resultados.append(f"{a['herramienta']}: FALLÓ ({e}). Me detengo aquí.")
            break
    return "\n".join(resultados)
