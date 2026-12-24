"""Herramienta widgets_luna: Luna pone o quita SUS widgets en un escritorio de Norbanner (2026-12-16).

La IA solo elige cuáles (habitos, sistema, chat, apps) y en qué escritorio; dónde va cada uno y su tamaño lo decide
el CÓDIGO (lugares fijos en las orillas que no se enciman con lo que ya hay). Si el escritorio no existe se crea.
Deshacer = la configuración de Norbanner de antes.
"""
import copy

from . import norbanner

TIPOS = {"habitos": "luna_habitos", "sistema": "luna_sistema", "chat": "luna_chat", "apps": "luna_apps",
         # 2026-12-16, columna central: "el reloj y el clima arriba, abajo el calendario y los ajustes de brillo,
         # sonido y la pestaña de los iconos del sistema" (calendar es el widget de mes del propio Norbanner).
         "reloj": "luna_reloj", "controles": "luna_control", "calendario": "calendar",
         # 2026-12-17, escritorio Música "minimal abajo": los de música de Norbanner (reproductor de vidrio, onda que
         # sigue el sonido y la letra sincronizada). reloj_digital = el reloj propio de Norbanner (para quitarlo).
         "reproductor": "music", "visualizador": "visualizer", "letra": "lyrics", "reloj_digital": "clock",
         "lista": "luna_lista",  # 2026-12-23: las canciones que ya sonaron y las que siguen, con la rueda
         # 2026-12-18 (escritorio Juego): las barras CPU/Memoria/Disco de Norbanner, para cambiarlas por "sistema"
         # (el de Luna trae GPU, VRAM, ventiladores y cada disco con su tipo NVMe/SSD/HDD).
         "sistema_norbanner": "system"}
# Tamaño en píxeles lógicos y el orden de los lugares (fracción del área) que prueba cada uno.
TAMANOS = {"luna_sistema": (460, 540), "luna_habitos": (460, 450), "luna_chat": (460, 450), "luna_apps": (460, 540),
           "luna_reloj": (720, 260), "calendar": (340, 370), "luna_control": (260, 370),
           # 2026-12-17: el visualizador líquido (semitono) necesita alto para que se vean las cintas
           "music": (640, 150), "visualizer": (1200, 200), "lyrics": (1200, 180), "clock": (340, 160),
           "system": (340, 180), "luna_lista": (330, 600)}
# Escritorio Música (2026-12-17, usuario eligió "Minimal abajo", reproductor "Vidrio", con letra, visualizador, reloj y
# controles): el centro libre para que se luzca el video del fondo; todo lo de la música apilado abajo al centro.
MUSICA = ("música", "musica")
# 2026-12-17, usuario: "los widgets ponlos en transparente" (todos sin fondo) y "el efecto de ondas de la música
# ponlas de este estilo" (imagen de mármol líquido en semitono) = estilo "liquido", lo dibuja luna_widgets.rs.
ESTILOS_MUSICA = {"music": "", "visualizer": "liquido", "lyrics": "beautiful"}  # "" = la tarjeta del reproductor
# 2026-12-17 (segunda vuelta): "dependiendo el género será el estilo de la letra" y "en la parte derecha pon un widget
# que se esconda donde esté el control de brillo y los iconos del sistema" (el volumen pasa al reproductor). Estilos
# propios de Luna (Norbanner parchado los respeta: "debe aceptar estilos propios, por eso replicamos el código").
ESTILOS_MUSICA = {**ESTILOS_MUSICA, "lyrics": "luna_genero", "luna_control": "luna_cajon"}
# 2026-12-17 modo disco: el reproductor a pantalla completa (disco al centro con música, disco y reloj sin ella).
ESTILOS_MUSICA = {**ESTILOS_MUSICA, "music": "luna_disco"}
KINDS_MUSICA = {"music", "visualizer", "lyrics"}  # los de música de Norbanner
FONDOS_MUSICA = {"luna_reloj": "none", "visualizer": "none", "lyrics": "none", "music": "none", "luna_control": "none"}
ORILLA, COLUMNA, ALTO_PIE = 72, 460, 370  # el calendario de 6 semanas no cabía en 320 (se cortaba la última)
# 2026-12-16: "el reloj en medio y más grande, sin fondo" (los demás llevan el vidrio del panel superior).
FONDOS = {"luna_reloj": "none"}
LUGARES = [(0.035, 0.05), (0.035, 0.56), (0.735, 0.05), (0.735, 0.62), (0.40, 0.05), (0.40, 0.56)]
# Lo que debe traer el norbanner.exe para dibujar cada widget (texto del parche luna_widgets.rs).
MARCAS = {"luna_reloj": b"Tu monitor no deja cambiar el brillo", "luna_control": b"Tu monitor no deja cambiar el brillo",
          "luna_lista": b"Ya sonaron",
          "visualizer": b"marmol_notas_fondo_luna_v15",
          # reloj de vidrio, volumen en el reproductor, panel lateral, letra por género, estilos propios
          # v39 (2026-12-18): + motion graphics de las favoritas (luna_letra_motion.rs)
          # v41 (2026-12-18): sin música no se tapa el wallpaper
          # v43 (2026-12-19): portada del catálogo primero + oído de la voz (letra aprendida)
          "lyrics": b"musica_genero_luna_v43"}
MARGEN, ESPACIO = 24, 16
# 2026-12-17 ("mejor vamos a hacer esto [Player-animation.gif]"): el reproductor de Música es una tarjeta
# cuadrada con la portada en disco; al darle clic sale la lista con el reproductor compacto.
VOLUMEN_REPRODUCTOR = 0  # (2026-12-17: el reproductor propio lo lleva todo dentro; antes 80) = ALTO_VOLUMEN de luna_widgets.rs (línea de tiempo que se arrastra + volumen)
# 2026-12-17: "no me deja interactuar con la línea del tiempo": la de Norbanner solo se ve; la que se arrastra la
# dibuja Luna abajo, así que el reproductor de Música no muestra la suya (parts sin progress ni time).
PARTES_MUSICA = {"music": ["cover", "title", "artist", "controls"]}


def pantalla():
    """El área donde Norbanner pone los widgets: la de trabajo (sin la barra). Norbanner hace y = fracción × su alto;
    con la barra visible abajo el alto baja de 1080 a ~1018 y lo calculado para 1080 se enciman (2026-12-16)."""
    try:
        import ctypes
        r = (ctypes.c_long * 4)()
        if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, r, 0):  # SPI_GETWORKAREA
            return float(r[2] - r[0]), float(r[3] - r[1])
    except (AttributeError, OSError):
        pass
    return 1920.0, 1080.0


def es_musica(nombre):
    return isinstance(nombre, str) and nombre.strip().lower() in MUSICA


def plan_musica(area=None):
    """Música en modo disco (2026-12-17: "cada vez que se reproduzca una canción el disco a la mitad de la pantalla,
    quitas el reloj, el color del álbum de fondo, slime, la letra alrededor según el género..." y "si no se escucha
    ninguna canción quitas todo menos el disco y abajo pones el reloj"): el mármol y el reproductor ocupan toda la
    pantalla (el reproductor dibuja el disco, la letra alrededor y, sin música, el reloj); el widget de letra se queda
    solo para que Norbanner busque la letra (no se dibuja); arriba, el cajón de escritorios."""
    W, H = map(round, area or pantalla())
    m = MARGEN
    panel_w = min(900, W - 2 * m)
    lw, lh = TAMANOS["lyrics"]
    return {
        "luna_control": (round((W - panel_w) / 2), m, panel_w, 92),
        "visualizer": (0, 0, W, H),
        "music": (0, 0, W, H),
        "lyrics": (m, H - m - lh, min(lw, W - 2 * m), lh),
    }


# Capas de fondo (a pantalla completa, debajo de todo): no cuentan para "encimado" y van primero en la lista
# (Norbanner dibuja en orden: lo primero queda atrás).
# El mármol (con el color del álbum) atrás y encima el reproductor a pantalla completa (modo disco).
CAPAS_FONDO = {"visualizer", "music"}
ORDEN_CAPAS = {"visualizer": 0, "music": 1}


def _capas(nombre):
    return CAPAS_FONDO if es_musica(nombre) else set()


def plan_de(nombre=None, area=None):
    return plan_musica(area) if es_musica(nombre) else plan(area)


def _nombre_de(d, widgets):
    """El escritorio al que pertenecen esos widgets: el tema guardado igual a ellos; si Norbanner los reescribió y no
    coincide ninguno, Música cuando trae la letra (ningún otro escritorio la usa)."""
    desk = (d or {}).get("desktop", {})
    iguales = [t.get("name") for t in desk.get("themes", []) if t.get("widgets") == widgets]
    nombre = desk.get("current") if desk.get("current") in iguales else next(iter(iguales), None)
    if nombre is None and any(w.get("kind") == "lyrics" for w in widgets):
        return "Música"
    return nombre


def plan(area=None):
    """El lugar (x, y, ancho, alto en px) de cada widget de Luna en el escritorio: hábitos y sistema a la izquierda,
    chat y apps a la derecha, y en la columna central el reloj arriba y abajo el calendario y los controles."""
    # 2026-12-16 ("diseña bien los widgets, se ve un desorden"): una cuadrícula pareja. Dos columnas del mismo ancho
    # a la misma distancia de cada orilla (la de la izquierda deja lugar a la barra cuando sale), cortadas a la misma
    # altura; el reloj justo en medio de la pantalla y abajo, centrados, el calendario y los controles con el mismo
    # alto y su borde de abajo al ras de las columnas.
    W, H = area or pantalla()
    lado, ancho, m, g = ORILLA, COLUMNA, MARGEN, ESPACIO
    der = W - lado - ancho
    alto_arriba = 450  # 6 hábitos + agregar
    y2 = m + alto_arriba + g
    alto_abajo = H - m - y2
    pie = H - m - ALTO_PIE
    x_pie = round((W - TAMANOS["calendar"][0] - g - TAMANOS["luna_control"][0]) / 2)
    rw, rh = TAMANOS["luna_reloj"]
    return {"luna_habitos": (lado, m, ancho, alto_arriba), "luna_sistema": (lado, y2, ancho, alto_abajo),
            # el chat abajo, donde hay más alto: en 450 px el botón "Todos" se encimaba con el texto
            "luna_apps": (der, m, ancho, alto_arriba), "luna_chat": (der, y2, ancho, alto_abajo),
            "luna_reloj": (round((W - rw) / 2), round(min((H - rh) / 2, pie - g - rh)), rw, rh),
            "calendar": (x_pie, pie, TAMANOS["calendar"][0], ALTO_PIE),
            "luna_control": (x_pie + TAMANOS["calendar"][0] + g, pie, TAMANOS["luna_control"][0], ALTO_PIE)}


def _fondos(nombre):
    return FONDOS_MUSICA if es_musica(nombre) else FONDOS


def _estilos(nombre):
    return ESTILOS_MUSICA if es_musica(nombre) else {}


def _partes(nombre):
    return PARTES_MUSICA if es_musica(nombre) else {}


def _widget(kind, x, y, w=None, h=None, nombre=None):
    if w is None:
        w, h = TAMANOS[kind]
    return {"kind": kind, "style": _estilos(nombre).get(kind, ""), "color": "primary",
            "background": _fondos(nombre).get(kind, "glass"), "screen": 0,
            "x": x, "y": y,
            "width": float(w), "height": float(h), "text": "", "note": 0,
            "parts": list(_partes(nombre).get(kind, [])), "font": "", "tilt": 0.0,
            "tiltY": 0.0, "drip": "normal"}


def _caja(w, area=None):
    W, H = area or pantalla()
    return (w["x"] * W, w["y"] * H, w["width"], w["height"])


def _encima(a, b, margen=12):
    return not (a[0] + a[2] + margen <= b[0] or b[0] + b[2] + margen <= a[0] or
                a[1] + a[3] + margen <= b[1] or b[1] + b[3] + margen <= a[1])


def _dentro(caja, area, tolerancia=0):
    x, y, w, h = caja
    W, H = area
    return w > 0 and h > 0 and x >= -tolerancia and y >= -tolerancia and x + w <= W + tolerancia and y + h <= H + tolerancia


def acomodar(widgets, kind, area=None, nombre=None):
    """El primer lugar donde `kind` cabe sin encimarse con lo que ya hay (ni salirse del área). Devuelve
    (x, y) como fracción del área y el tamaño (ancho, alto), o None."""
    W, H = area or pantalla()
    capas = _capas(nombre)
    propio = plan_de(nombre, (W, H)).get(kind)
    if kind in capas and propio and _dentro(propio, (W, H)):  # la capa de fondo puede quedar debajo de todo
        return (round(propio[0] / W, 4), round(propio[1] / H, 4)), (propio[2], propio[3])
    cajas = [_caja(x, (W, H)) for x in widgets if x.get("screen", 0) == 0 and x.get("kind") not in capas]
    w, h = TAMANOS[kind]
    candidatos = [propio] if propio else []
    candidatos += [(x * W, y * H, w, h) for x, y in LUGARES]
    for nueva in candidatos:
        x, y, w, h = nueva
        if nueva is not propio:  # el lugar del plan ya cabe; los genéricos se ajustan hacia arriba/izquierda
            x, y = max(0, min(x, W - w - 20)), max(0, min(y, H - h - 20))
        caja = (x, y, w, h)
        if _dentro(caja, (W, H)) and not any(_encima(caja, c) for c in cajas):
            return (round(x / W, 4), round(y / H, 4)), (w, h)
    return None


def reacomodar(widgets, area=None, nombre=None):
    """Si algo quedó encimado o fuera del área (p. ej. la barra apareció y el área se hizo más baja), cada widget de
    Luna vuelve a su lugar del plan, con el tamaño que cabe. `nombre` = el escritorio (Música tiene su propio plan,
    con el estilo y el fondo de cada widget de música)."""
    W, H = area or pantalla()
    if es_musica(nombre) and any((w.get("options") or {}).get("piezas") == "sueltas" for w in widgets):
        return False  # 2026-12-23: su reloj, su lista y su letra ya se acomodaron en Construir
    capas = _capas(nombre)
    # La capa de fondo (visualizador a pantalla completa) va PRIMERO: Norbanner dibuja en orden y lo primero queda
    # detrás (si no, taparía la letra y el reproductor).
    orden = sorted(widgets, key=lambda w: ORDEN_CAPAS.get(w.get("kind"), 2) if w.get("kind") in capas else 3)
    desordenado = orden != list(widgets)
    if desordenado:
        widgets[:] = orden
    pantalla0 = [w for w in widgets if w.get("screen", 0) == 0]
    cajas = [_caja(w, (W, H)) for w in pantalla0 if w.get("kind") not in capas]
    lugares = {kind: caja for kind, caja in plan_de(nombre, (W, H)).items() if _dentro(caja, (W, H))}
    fondos, estilos, partes = _fondos(nombre), _estilos(nombre), _partes(nombre)
    mal = desordenado or any(_encima(a, b, 0) for i, a in enumerate(cajas) for b in cajas[i + 1:]) or \
        any(not _dentro(_caja(w, (W, H)), (W, H), tolerancia=1) for w in pantalla0) or \
        any(max(abs(a - b) for a, b in zip(_caja(w, (W, H)), lugares[w["kind"]])) > 10  # Norbanner mueve el área
            for w in pantalla0 if w.get("kind") in lugares) or \
        any(w.get("background") != fondos[w["kind"]] for w in pantalla0 if w.get("kind") in fondos) or \
        any(w.get("style") != estilos[w["kind"]] for w in pantalla0 if w.get("kind") in estilos) or \
        any(w.get("parts") != partes[w["kind"]] for w in pantalla0 if w.get("kind") in partes)
    if not mal:
        return False
    for w in pantalla0:
        if w.get("kind") in lugares:
            x, y, ancho, alto = lugares[w["kind"]]
            w.update(x=round(x / W, 4), y=round(y / H, 4), width=float(ancho), height=float(alto))
        elif not _dentro(_caja(w, (W, H)), (W, H), tolerancia=1):
            x, y, ancho, alto = _caja(w, (W, H))
            ancho, alto = min(max(ancho, 1), W), min(max(alto, 1), H)
            x, y = min(max(x, 0), W - ancho), min(max(y, 0), H - alto)
            w.update(x=round(x / W, 4), y=round(y / H, 4), width=float(ancho), height=float(alto))
        if w.get("kind") in fondos:
            w["background"] = fondos[w["kind"]]
        if w.get("kind") in estilos:
            w["style"] = estilos[w["kind"]]
        if w.get("kind") in partes:
            w["parts"] = list(partes[w["kind"]])
    return True


def encimados(d=None, area=None):
    """Texto si en el escritorio puesto hay widgets encimados o fuera del área (p. ej. apareció la barra), o None."""
    try:
        d = d if d is not None else norbanner.leer()
    except (OSError, ValueError):
        return None
    if d.get("desktop", {}).get("locked") or norbanner.en_obra():
        return None  # 2026-12-21: lo acomodó el usuario en Construir; ese es el orden bueno, no el plan de Luna
    ws = copy.deepcopy(d.get("desktop", {}).get("widgets", []))
    nombre = _nombre_de(d, d.get("desktop", {}).get("widgets", []))
    if not any(w.get("kind") in plan_de(nombre, area or pantalla()) for w in ws):
        return None
    if not es_musica(nombre) and any(w.get("kind") in KINDS_MUSICA for w in ws):
        return None  # Juego u otro escritorio con widgets de música de Norbanner: no es el plan de Home
    return ("Los widgets del escritorio quedaron encimados, cortados o se salen (el área cambió, p. ej. por la barra)."
            if reacomodar(ws, area, nombre) else None)


def _esperar_area(d, espera=20.0):
    """Si la barra queda fija arriba o abajo, espera (hasta `espera` s) a que Windows le reserve su lugar: justo
    después de reiniciar Norbanner el área todavía mide la pantalla entera y lo calculado se encimaba (2026-12-16)."""
    import ctypes
    import time
    bar = d.get("bar", {})
    if not bar.get("persistent") or bar.get("side") not in ("top", "bottom"):
        return
    alto = ctypes.windll.user32.GetSystemMetrics(1)  # SM_CYSCREEN
    fin = time.monotonic() + espera
    while time.monotonic() < fin and pantalla()[1] >= alto - 4:
        time.sleep(0.5)


def desencimar(cfg):
    """Cada widget de Luna a su lugar en el escritorio puesto y en su escritorio guardado."""
    _esperar_area(norbanner.leer())
    previo = norbanner.leer()
    d = copy.deepcopy(previo)
    desk = d.get("desktop", {})
    puesto = next((t for t in desk.get("themes", []) if t.get("widgets") == desk.get("widgets")), None)
    reacomodar(desk.get("widgets", []), nombre=_nombre_de(d, desk.get("widgets", [])))
    if puesto is not None:
        puesto["widgets"] = copy.deepcopy(desk["widgets"])
    # Norbanner guarda otra copia por resolución: también va al día, si no la regresa al recargar.
    desk.setdefault("layouts", {})[desk.get("layoutKey") or "1920x1080"] = copy.deepcopy(desk.get("widgets", []))
    norbanner.guardar(d)
    # Norbanner recarga y reescribe su configuración un momento después: la revisión de Luna espera a eso (si no,
    # leía la de antes y avisaba en falso que seguía encimado).
    import time
    fin = time.monotonic() + 8
    while time.monotonic() < fin and encimados():
        time.sleep(0.5)
    return "Acomodé los widgets del escritorio al espacio que queda (ya no se enciman)."


def validar(args, d=None):
    if not isinstance(args, dict) or set(args) - {"escritorio", "poner", "quitar"} or "escritorio" not in args:
        return ('widgets_luna lleva {"escritorio": "<nombre>", "poner": [...], "quitar": [...]} con nombres de: '
                f"{list(TIPOS)}.")
    nombre = args["escritorio"]
    if not isinstance(nombre, str) or not 1 <= len(nombre.strip()) <= 20:
        return "escritorio debe ser un nombre (uno guardado o uno nuevo, máx. 20 letras)."
    poner, quitar = args.get("poner", []), args.get("quitar", [])
    for k, v in (("poner", poner), ("quitar", quitar)):
        if not isinstance(v, list) or any(not isinstance(tipo, str) or tipo not in TIPOS for tipo in v):
            return f"{k} debe ser una lista con nombres de: {list(TIPOS)}."
    if not poner and not quitar:
        return "pon algo en poner o en quitar."
    if set(poner) & set(quitar):
        return "un widget no puede ir en poner y en quitar a la vez."
    try:
        d = d if d is not None else norbanner.leer()
    except (OSError, ValueError) as e:
        return f"no pude leer la configuración de Norbanner ({e})."
    t = norbanner._buscar_tema(d, nombre)
    nuevos = [TIPOS[p] for p in poner if not t or all(w.get("kind") != TIPOS[p] for w in t.get("widgets", []))]
    prueba = copy.deepcopy(t.get("widgets", [])) if t else []
    prueba = [w for w in prueba if w.get("kind") not in {TIPOS[q] for q in quitar}]
    musica = {"reproductor", "visualizador", "letra"} & set(poner)
    if musica and not es_musica(nombre):
        return (f"{sorted(musica)} tienen su lugar en el escritorio Música (minimal abajo); pon escritorio "
                "\"Música\".")
    if es_musica(nombre) and "lista" in poner and not any((w.get("options") or {}).get("piezas") == "sueltas" for w in prueba):
        return ("la lista de canciones ya se ve en el diseño Vitrina de Música; al abrir Construir en ese escritorio queda "
                "como pieza y ahí se cambia su diseño y su lugar.")
    if es_musica(nombre) and set(poner) - {"reproductor", "visualizador", "letra", "reloj", "controles", "lista"}:
        return ("el escritorio Música lleva solo reproductor, visualizador, letra, lista, reloj y controles (el centro queda "
                "libre para el fondo).")
    reacomodar(prueba, nombre=nombre)
    for kind in nuevos:
        lugar = acomodar(prueba, kind, nombre=nombre)
        if not lugar:
            return (f"en el escritorio {nombre} ya no cabe {kind}: quita algún widget de ese escritorio o elige "
                    "otro escritorio.")
        prueba.append(_widget(kind, *lugar[0], *lugar[1], nombre=nombre))
    return None


def con_widgets(d, nombre, poner=(), quitar=()):
    """La config con el escritorio `nombre` (creado si falta) con esos widgets de Luna, y puesto en pantalla."""
    d = copy.deepcopy(d)
    desk = d.setdefault("desktop", {})
    temas = desk.setdefault("themes", [])
    t = norbanner._buscar_tema(d, nombre)
    if t is None:
        t = {"name": nombre.strip(), "widgets": [], "arrange": desk.get("arrange", "free"),
             "hoverEffect": desk.get("hoverEffect", "lift")}
        temas.append(t)
    fuera = {TIPOS[q] for q in quitar}
    if es_musica(t["name"]):
        # Con la capa líquida a pantalla completa, el efecto al pasar el mouse resaltaría TODO el escritorio.
        t["hoverEffect"] = "none"
    t["widgets"] = [w for w in t.get("widgets", []) if w.get("kind") not in fuera]
    reacomodar(t["widgets"], nombre=t["name"])
    for p in poner:
        kind = TIPOS[p]
        if any(w.get("kind") == kind for w in t["widgets"]):
            continue
        lugar = acomodar(t["widgets"], kind, nombre=t["name"])
        if lugar:
            t["widgets"].append(_widget(kind, *lugar[0], *lugar[1], nombre=t["name"]))
    reacomodar(t["widgets"], nombre=t["name"])
    return norbanner.con_escritorio(d, t["name"])


# ---------------------------------------------------------------- renombrar y vaciar escritorios
# 2026-12-16, usuario: "el Limpio es el escritorio principal, ese se llama Home, y el de OBS es el Limpio en el que no
# hay nada". Los nombres se cambian todos a la vez (Limpio->Home y OBS->Limpio no chocan); vaciar usa los nombres
# nuevos.
def validar_nombres(args, d=None):
    if not isinstance(args, dict) or not args or set(args) - {"renombrar", "vaciar", "configurar"}:
        return ('ordenar_escritorios lleva {"renombrar": {"viejo": "nuevo"}, "vaciar": ["nombre"], '
                '"configurar": {"nombre": {"uso": "jugar"}}} (uno o varios).')
    try:
        d = d if d is not None else norbanner.leer()
    except (OSError, ValueError) as e:
        return f"no pude leer la configuración de Norbanner ({e})."
    ren = args.get("renombrar", {})
    vac = args.get("vaciar", [])
    if not isinstance(ren, dict) or not isinstance(vac, list):
        return "renombrar es {viejo: nuevo} y vaciar es una lista de nombres."
    existentes = norbanner.temas(d)
    for viejo, nuevo in ren.items():
        if not norbanner._buscar_tema(d, viejo):
            return f"no existe el escritorio {viejo!r}; los guardados son {existentes}."
        if not isinstance(nuevo, str) or not 1 <= len(nuevo.strip()) <= 20:
            return "cada nombre nuevo debe tener de 1 a 20 letras."
    finales = [ren.get(n, n) for n in existentes]
    finales_norm = [f.strip().lower() for f in finales]
    if len(set(finales_norm)) != len(finales_norm):
        return f"con esos cambios dos escritorios quedarían con el mismo nombre: {finales}."
    for v in vac:
        if not isinstance(v, str) or v.strip().lower() not in finales_norm:
            return f"vaciar usa los nombres que quedan: {finales}."
    from .. import escritorio_uso
    conf = args.get("configurar", {})
    if not isinstance(conf, dict):
        return "configurar es {nombre: {uso, luces, ventiladores, rendimiento}}."
    for nombre, cosas in conf.items():
        if nombre.strip().lower() not in finales_norm:
            return f"configurar usa los nombres que quedan: {finales}."
        if error := escritorio_uso.validar(cosas):
            return error
    return None


def con_nombres(d, renombrar=None, vaciar=(), configurar=None):
    d = copy.deepcopy(d)
    renombrar = renombrar or {}
    temas = d.get("desktop", {}).get("themes", [])
    nuevos = {}
    for viejo, nuevo in renombrar.items():
        t = norbanner._buscar_tema(d, viejo)
        nuevos[id(t)] = nuevo.strip()
    for t in temas:  # todos a la vez
        if id(t) in nuevos:
            t["name"] = nuevos[id(t)]
    for v in vaciar:
        t = norbanner._buscar_tema(d, v)
        if t:
            t["widgets"] = []
    from .. import escritorio_uso
    for nombre, cosas in (configurar or {}).items():
        escritorio_uso.poner(norbanner._buscar_tema(d, nombre), cosas)
    return d


def ordenar(cfg, renombrar=None, vaciar=(), configurar=None):
    previo = norbanner.leer()
    norbanner.guardar(con_nombres(previo, renombrar, vaciar, configurar))
    partes = [f"{v} ahora se llama {n}" for v, n in (renombrar or {}).items()]
    partes += [f"{v} quedó sin widgets" for v in vaciar]
    partes += [f"{n}: " + ", ".join(f"{k} = {v or 'como siempre'}" for k, v in c.items()) for n, c in (configurar or {}).items()]
    return "Escritorios: " + "; ".join(partes) + ".", {"config": previo}


def _preparar_datos(cfg, poner):
    """Que cada widget tenga sus datos desde el primer momento."""
    from .. import asistente, chat_agentes, widgets_datos
    if "habitos" in poner:
        asistente.actualizar_widget(cfg)
    if "sistema" in poner:
        m = widgets_datos.Muestreo(cfg)
        widgets_datos.escribir("luna_sistema.json", m.muestra())
    if "chat" in poner:
        chat_agentes.preparar()
    if "apps" in poner:
        from .. import apps_menu
        apps_menu.escribir(cfg)


def soporta(exe=None, kinds=()):
    """¿El Norbanner instalado ya sabe dibujar los widgets de Luna? (su exe trae el parche luna_widgets.rs, y para
    los más nuevos su propia marca)."""
    exe = exe or norbanner.EXE
    try:
        datos = exe.read_bytes()
    except OSError:
        return False
    return b"luna_chat.json" in datos and all(MARCAS[k] in datos for k in kinds if k in MARCAS)


def ejecutar(cfg, escritorio, poner=(), quitar=()):
    if poner and not soporta(kinds=[TIPOS[p] for p in poner]):
        raise RuntimeError("El Norbanner activo todavía no dibuja estos widgets. Su configuración y ejecutable se conservan.")
    previo = norbanner.leer()
    nuevo = con_widgets(previo, escritorio, poner, quitar)
    try:
        _preparar_datos(cfg, poner)
    except Exception:  # noqa: BLE001 - los datos llegan después (la vigía): los widgets se ponen igual
        pass
    norbanner.guardar(nuevo)
    nombres = {"habitos": "hábitos", "sistema": "sistema", "chat": "chat de agentes", "apps": "menú de apps",
               "reloj": "reloj con clima", "controles": "brillo, sonido e iconos del sistema",
               "calendario": "calendario", "reproductor": "reproductor de vidrio", "visualizador": "onda de la música",
               "letra": "letra de la canción", "lista": "lista de canciones", "reloj_digital": "reloj de Norbanner",
               "sistema_norbanner": "barras de sistema de Norbanner"}
    partes = []
    if poner:
        partes.append("puse " + ", ".join(nombres[p] for p in poner))
    if quitar:
        partes.append("quité " + ", ".join(nombres[q] for q in quitar))
    t = norbanner._buscar_tema(nuevo, escritorio)
    return (f"Escritorio {t['name']}: {' y '.join(partes)}. Ya está en pantalla.",
            {"config": previo})
