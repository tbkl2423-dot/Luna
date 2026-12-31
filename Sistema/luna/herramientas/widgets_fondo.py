"""Los widgets se acomodan al fondo (2026-12-30, usuario: "los widgets se deben adaptar al wallpaper").

Se mide el fondo, sin saber cuál es: varios cuadros del video dan qué se queda quieto (las hojas que vuelan no cuentan), los
bordes dicen dónde está el dibujo y el tono de piel, dónde están las caras. Cada widget prueba lugares y se queda en el que
menos dibujo tapa, cerca de donde la persona lo tenía y sin encimarse con otro. No hay lugares fijos para ningún fondo.
"""
import copy
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ANCHO, ALTO = 192, 108  # el fondo, en chico
PASO = 24  # px de pantalla entre un lugar y el siguiente
MARGEN, ESPACIO = 24, 16
PIEL = 5.0  # tapar una cara cuesta esto más que tapar ropa o adorno
TAPA_MUCHO = 0.35  # más de esta parte del widget sobre el dibujo: mejor en la orilla
TAPA_CARA = 0.03  # y con esta parte sobre una cara, también
LEJOS = 0.10  # cuánto cuesta cruzar toda la pantalla: a igual fondo, se queda donde estaba
# Lo lee Moon: el último fondo para el que ya diseñó.
ADAPTADO = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "luna_fondo_adaptado.json"
# Los diseños que Moon propone para el fondo de ahora; Construir los enseña para escoger.
PROPUESTAS = ADAPTADO.with_name("luna_disenos.json")
FIJOS = {"visualizer", "music", "lyrics", "luna_lista"}  # los de Música tienen su propio diseño
# Hasta dónde se puede encoger cada uno sin que se corte lo que dice.
MINIMOS = {"luna_apps": (460, 416), "calendar": (300, 340), "luna_chat": (440, 440)}


def cuadros(ruta):
    """Cuadros repartidos del video (o la imagen) en chico, como arreglo n×alto×ancho×3."""
    import numpy as np
    from . import fondo
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([fondo._ffmpeg(), "-v", "error", "-t", "24", "-i", str(fondo.ruta_real(ruta)), "-vf",
                        f"fps=1/2,scale={ANCHO}:{ALTO}:force_original_aspect_ratio=increase,crop={ANCHO}:{ALTO}", "-frames:v", "9",
                        str(Path(t) / "%02d.png")], capture_output=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        from PIL import Image
        fotos = sorted(Path(t).glob("*.png"))
        if not fotos:
            raise RuntimeError("No pude leer el fondo.")
        return np.stack([np.asarray(Image.open(f).convert("RGB")) for f in fotos])


def mapa(fotos):
    """Cuánto importa no tapar cada punto: 0 = fondo liso, 1 = dibujo, más = cara."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    quieto = np.median(fotos, axis=0).astype(np.float32)
    dx = np.abs(np.diff(quieto, axis=1, prepend=quieto[:, :1])).max(axis=2)
    dy = np.abs(np.diff(quieto, axis=0, prepend=quieto[:1])).max(axis=2)
    borde = Image.fromarray(((np.maximum(dx, dy) > 22) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
    # Lo que no se alcanza desde las orillas sin cruzar un borde es el dibujo por dentro.
    lienzo = Image.new("L", (ANCHO + 2, ALTO + 2), 0)
    lienzo.paste(borde, (1, 1))
    ImageDraw.floodfill(lienzo, (0, 0), 128)
    dibujo = (np.asarray(lienzo)[1:-1, 1:-1] != 128).astype(np.float32)
    r, g, b = quieto[..., 0], quieto[..., 1], quieto[..., 2]
    piel = (r > 120) & (r > g + 14) & (g > b) & (r - b < 110) & (r - b > 24) & (dibujo > 0)
    piel = np.asarray(Image.fromarray((piel * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(3)).filter(
        ImageFilter.MaxFilter(5)), dtype=np.float32) / 255
    return dibujo * (1 + PIEL * piel)


def oculto(w):
    return (w.get("options") or {}).get("oculto") == "si"


def guardado(w):
    """Está en una orilla de la pantalla y sale al acercar el mouse."""
    return bool((w.get("options") or {}).get("orilla"))


def _suma(m):
    import numpy as np
    return np.pad(m, ((1, 0), (1, 0))).cumsum(0).cumsum(1)


def _tapa(s, caja, area):
    """Cuánto dibujo hay debajo de esa caja (promedio)."""
    x0, x1 = (min(ANCHO, max(0, round(v / area[0] * ANCHO))) for v in (caja[0], caja[0] + caja[2]))
    y0, y1 = (min(ALTO, max(0, round(v / area[1] * ALTO))) for v in (caja[1], caja[1] + caja[3]))
    return float(s[y1, x1] - s[y0, x1] - s[y1, x0] + s[y0, x0]) / max(1, (x1 - x0) * (y1 - y0))


def _choca(a, b):
    return not (a[0] + a[2] + ESPACIO <= b[0] or b[0] + b[2] + ESPACIO <= a[0]
                or a[1] + a[3] + ESPACIO <= b[1] or b[1] + b[3] + ESPACIO <= a[1])


def lugares(cajas, m, area, minimos=None):
    """{i: (x, y, ancho, alto)} que tapa lo menos posible del dibujo."""
    W, H = area
    s, minimos = _suma(m), minimos or {}
    opciones = []
    for i, (x, y, w, h) in enumerate(cajas):
        todas = []
        chico = minimos.get(i)
        for k, (an, al) in enumerate({(w, h), (min(w, chico[0]), min(h, chico[1])) if chico else (w, h)}):
            xs = {MARGEN, W - MARGEN - an, x, (W - an) / 2, *range(MARGEN, max(MARGEN + 1, int(W - MARGEN - an)), PASO)}
            ys = {MARGEN, H - MARGEN - al, y, *range(MARGEN, max(MARGEN + 1, int(H - MARGEN - al)), PASO)}
            for a in xs:
                for b in ys:
                    if a < 0 or b < 0 or a + an > W + 1 or b + al > H + 1:
                        continue
                    c = (a, b, an, al)
                    lejos = (((a + an / 2 - x - w / 2) / W) ** 2 + ((b + al / 2 - y - h / 2) / H) ** 2) ** 0.5
                    # Lo que tapa cuenta por su tamaño: un widget grande tapa más.
                    todas.append((_tapa(s, c, area) * (an * al) / (W * H) * 10 + LEJOS * lejos + 0.02 * (an != w), c))
        opciones.append(sorted(todas))
    mejor = None
    # Varios órdenes de llegada: el primero escoge mejor, así que se prueba empezando por cada uno.
    base = sorted(range(len(cajas)), key=lambda i: -cajas[i][2] * cajas[i][3])
    ordenes = [base, base[::-1], *([i] + [j for j in base if j != i] for i in base),
               *([i, k] + [j for j in base if j not in (i, k)] for i in base for k in base if i != k)]
    for orden in ordenes:
        puestos, total = {}, 0.0
        for i in orden:
            hallado = next((o for o in opciones[i] if not any(_choca(o[1], p) for p in puestos.values())), None)
            if hallado is None:
                break
            puestos[i], total = hallado[1], total + hallado[0]
        else:
            if mejor is None or total < mejor[0]:
                mejor = (total, puestos)
    return mejor and mejor[1]


def acomodar(widgets, m, area):
    """Pone los widgets de un escritorio en lo libre del fondo. Devuelve cuánto tapaban y cuánto tapan, o None si no caben."""
    mios = [w for w in widgets if w.get("screen", 0) == 0 and w.get("kind") not in FIJOS and not oculto(w) and not guardado(w)]
    W, H = area
    cajas = [(w["x"] * W, w["y"] * H, w["width"], w["height"]) for w in mios]
    chicos = {i: MINIMOS[w["kind"]] for i, w in enumerate(mios) if w["kind"] in MINIMOS}
    chicos.update({i: (w["width"] * 0.8, w["height"] * 0.8) for i, w in enumerate(mios) if w["kind"] == "clock"})
    donde = lugares(cajas, m, area, chicos)
    if not mios or not donde:
        return None
    s = _suma(m)
    antes = sum(_tapa(s, c, area) * c[2] * c[3] for c in cajas)
    ahora = sum(_tapa(s, c, area) * c[2] * c[3] for c in donde.values())
    if ahora >= antes and not any(_choca(a, b) for i, a in enumerate(cajas) for b in cajas[:i]):
        return antes, antes
    for i, w in enumerate(mios):
        x, y, an, al = donde[i]
        w.update(x=round(x / W, 4), y=round(y / H, 4), width=float(an), height=float(al))
        # La inclinación sigue a la orilla donde quedó; al centro va derecho.
        if w.get("tilt"):
            centro = (x + an / 2) / W
            w["tilt"] = abs(w["tilt"]) * (1 if centro < 0.36 else -1 if centro > 0.64 else 0)
    return antes, ahora


# ---------------------------------------------------------------- el diseño: lo elige el modelo mirando el fondo
# 2026-12-30, usuario: "que moon diseñe los widgets dependiendo el wallpaper", "el diseño de los widgets no encaja con el
# wallpaper". Aquí solo va lo que Moon sabe dibujar y cómo es cada letra; cuál queda bien la dice el modelo de visión.
# Sin Georgia, Constantia, Candara ni Sitka: sus números suben y bajan del renglón y en un widget se ven raros.
LETRAS = {
    "Rubik": "moderna, redondeada, amable", "Bahnschrift": "técnica, de tablero y señales", "Segoe UI Variable Display": "limpia y neutra",
    "Impact": "de cartel, muy gruesa y apretada", "Arial Black": "gruesa y ancha, de portada", "Franklin Gothic Medium": "de periódico, firme",
    "Bahnschrift Condensed": "alta y angosta, de póster y anime",
    "Palatino Linotype": "de libro antiguo, caligráfica",
    "Yu Gothic UI": "japonesa, delgada y serena", "Cascadia Code": "de computadora, código",
    "Consolas": "de terminal", "Trebuchet MS": "informal y ligera",
    "Ink Free": "escrita a mano con tinta", "Segoe Print": "escrita a mano, infantil"}
SOLO_RELOJ = {"Impact", "Arial Black", "Ink Free", "Segoe Print"}  # en letra chica no se leen
# Solo los que van sin caja: "quítale el fondo a todo".
RELOJES = {"digital": "la hora sola, grande", "stacked": "hora arriba y minutos abajo, tipo póster", "outline": "solo el contorno de los números",
           "gradient": "la hora con degradado de los colores"}
TAMANO_RELOJ = {"obra": (600, 200), "stacked": (290, 300)}
ACABADOS = {"tinta": "pinceladas de tinta en títulos, barras y botones: para dibujo a mano, anime, manga, acuarela, sangre o pintura",
            "lineas": "solo líneas finas y mucho aire: para fotos, paisajes y fondos minimalistas",
            "tecnico": "segmentos y esquinas de tablero: para autos, ciencia ficción, ciudades de noche y juegos",
            "suave": "botones redondeados: para fondos tiernos, caricaturas y formas redondas"}
ESQUINAS = {"rectas": 2, "suaves": 12, "redondas": 28}


# Opción 2 (2026-12-30, usuario: "ocupo que los widgets estén inspirados en el wallpaper, en este caso es un anime, así que los
# widgets deben estar inspirados en ese anime; ponlo como opción 2"). Moon sabe dibujar estos símbolos; cuáles son los de la
# obra lo dice el modelo.
MOTIVOS = {
    "titulo": {"tentaculos": "brazos orgánicos que salen y ondean", "corte": "tajo de espada", "rayo": "relámpago", "ola": "agua en movimiento",
               "enredadera": "rama con hojas", "cadena": "eslabones", "venas": "venas o raíces que se parten"},
    "barra": {"cremallera": "cierre de dientes que se va cerrando (máscaras, chamarras)", "sangre": "líquido que escurre", "venas": "venas vivas",
              "energia": "aura o fuego", "cadena": "eslabones"},
    "marca": {"ojo": "ojo que se abre al cumplir", "gota": "gota", "petalo": "flor", "estrella": "estrella", "espiral": "remolino", "luna": "luna"},
    "emblema": {"ojo": "ojo grande con venas, la pupila sigue al minuto", "sello": "círculo de invocación", "petalo": "flor", "estrella": "estrella",
                "espiral": "remolino", "luna": "luna", "gota": "gota"}}
# 2026-12-30, usuario: "que Moon me dé varias opciones de diseño" y "quiero que decida todo, hasta qué se oculta, qué se ve".
# Cada opción es un rumbo; todo lo demás lo decide el modelo.
OPCIONES = {
    "1": ("Como el dibujo", "que los widgets parezcan hechos con el mismo trazo que el dibujo"),
    "2": ("De la obra", "que los widgets estén inspirados en la obra del fondo: sus símbolos, sus objetos, su ambiente"),
    "3": ("Solo lo esencial", "que el fondo sea el protagonista: muestra muy poco, solo lo que de verdad se consulta de un vistazo, y oculta lo demás"),
    "4": ("Atrevido", "una propuesta con carácter, como la portada de un tomo o el póster de la obra: reloj muy grande y decisiones que sorprendan")}
CON_MOTIVOS = {"2", "4"}
# Cuántas piezas caben, a lo mucho, en ese rumbo; cuáles y cuántas de ellas, lo dice el modelo.
TOPE = {"3": 2, "4": 4}
RELOJ = {"chico": 0.75, "mediano": 1.0, "grande": 1.25, "enorme": 1.55}
# Los que siempre van en una orilla (usuario: "más que nada en el Home o en Juegos, para poder modificar el audio, brillo, los
# iconos del sistema; además la barra musical debe ser diseñada"): se usan un momento y estorban a la vista.
DE_ORILLA = {"luna_control": (260.0, 370.0), "luna_musica": (680.0, 112.0)}
FONDOS = {"transparente": ("none", "sin nada detrás: letras y trazos directo sobre el dibujo, que se ve completo"), "vidrio": ("glass", "vidrio esmerilado que desenfoca el dibujo"),
          "cristal": ("liquid", "cristal líquido con brillo en la orilla, como una lente"),
          "propio": ("obra", "un panel único, dibujado con el trazo y los símbolos de este diseño: el que más se siente parte del dibujo")}
LADOS = {"izquierda": "left", "derecha": "right", "arriba": "top", "abajo": "bottom"}
ENFRENTE = {"izquierda": "derecha", "derecha": "izquierda", "arriba": "abajo", "abajo": "arriba"}
BARRA_VE = {"se esconde": {"bar.persistent": False, "bar.showOnHover": True},
            "siempre a la vista": {"bar.persistent": True, "general.reserveSpace": True},
            "debajo de las ventanas": {"bar.persistent": True, "general.reserveSpace": False}}
BARRA_LOOK = {"transparente": "none", "vidrio": "", "cristal": "", "propio": "obra"}
MARCOS = {"sin marco": 2.0, "fino": 4.0, "grueso": 12.0}  # Moon no baja de 2, que casi no se ve
SIRVE = {"clock": "la hora", "calendar": "el mes", "luna_habitos": "hábitos por palomear", "luna_sistema": "temperatura y uso de procesador, tarjeta de video, memoria y discos, en vivo (no se ven en otro lado)", "luna_apps": "abrir programas y juegos",
         "luna_chat": "hablar con Luna", "luna_control": "volumen, brillo e iconos del sistema", "luna_musica": "la música que suena", "luna_reloj": "hora y clima", "notes": "notas"}
# Lo que cada pieza puede enseñar por dentro (WIDGET_PARTS de Moon).
PARTES = {"clock": {"date": "fecha", "weather": "temperatura de afuera", "seconds": "segundos"},
          "luna_reloj": {"date": "fecha", "weather": "clima", "seconds": "segundos"},
          "luna_sistema": {"cpu": "procesador", "gpu": "tarjeta de video", "ram": "memoria", "vram": "memoria de video", "discos": "espacio en discos",
                           "ventiladores": "velocidad de ventiladores"},
          "luna_control": {"volumen": "volumen", "brillo": "brillo", "iconos": "iconos del sistema"}}


def _instaladas():
    import winreg
    nombres = ["Rubik"]  # la trae Moon
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(raiz, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
                nombres += [winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])]
        except OSError:
            pass
    junto = "|".join(nombres).lower()
    return [x for x in LETRAS if x.lower().replace(" condensed", "").replace(" display", "") in junto]


# 2026-12-30, usuario: "si hay que descargar cosas, que las descargue": Ollama pide la letra que combina con la obra y Moon la baja
# de Google Fonts (todas de licencia libre). Solo sale el nombre de la letra; de la persona, nada.
GOOGLE_FONTS = "https://raw.githubusercontent.com/google/fonts/main/"
PESO_LETRA = 4_000_000  # más que eso son letras chinas o japonesas completas: tardan y ocupan


def _bajar(ruta, tope):
    import urllib.parse
    import urllib.request
    pide = urllib.request.Request(GOOGLE_FONTS + urllib.parse.quote(ruta), headers={"User-Agent": "Moon"})
    with urllib.request.urlopen(pide, timeout=20) as r:
        datos = r.read(tope + 1)
    if len(datos) > tope:
        raise ValueError("pesa demasiado")
    return datos


def _numeros_parejos(datos):
    """¿Trae todos los números y del mismo alto? Los que suben y bajan del renglón se ven raros en un reloj."""
    import io
    from PIL import ImageFont
    letra = ImageFont.truetype(io.BytesIO(datos), 200)
    cajas = [letra.getbbox(c) for c in "0123456789"]
    falta = bytes(letra.getmask(chr(0xFFFF)))
    if any(c[3] <= c[1] for c in cajas) or any(bytes(letra.getmask(c)) == falta for c in "0123456789"):
        return False
    alto = max(c[3] - c[1] for c in cajas)
    return all(max(c[i] for c in cajas) - min(c[i] for c in cajas) <= 0.1 * alto for i in (1, 3))


def _archivo_de(ficha):
    """(nombre exacto, archivo derecho más cercano a negritas) de la ficha de una letra de Google Fonts."""
    nombre, archivos, estilo, peso = None, [], None, 0
    for renglon in ficha.splitlines():
        clave, _, valor = renglon.strip().partition(": ")
        valor = valor.strip().strip('"')
        if clave == "name" and nombre is None:
            nombre = valor
        elif clave == "style":
            estilo = valor
        elif clave == "weight" and valor.isdigit():
            peso = int(valor)
        elif clave == "filename" and estilo == "normal" and valor.endswith(".ttf") and Path(valor).name == valor:
            archivos.append((abs(peso - 700), valor))
    return (nombre, min(archivos)[1]) if nombre and archivos else (None, None)


def traer_letra(familia):
    """Baja e instala (solo para este usuario) una letra de Google Fonts. Devuelve su nombre exacto, o None si no existe o no sirve."""
    import ctypes
    import winreg
    carpeta = "".join(c for c in familia.lower() if c.isascii() and c.isalnum())
    if not carpeta:
        return None
    ficha = None
    for licencia in ("ofl", "apache", "ufl"):
        try:
            ficha = _bajar(f"{licencia}/{carpeta}/METADATA.pb", 200_000).decode("utf-8")
            break
        except (OSError, ValueError):
            continue
    nombre, archivo = _archivo_de(ficha or "")
    if not nombre:
        return None
    try:
        destino = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts" / f"moon-{carpeta}.ttf"
        if not destino.exists():
            datos = _bajar(f"{licencia}/{carpeta}/{archivo}", PESO_LETRA)
            if not _numeros_parejos(datos):
                return None
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(datos)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
            winreg.SetValueEx(k, f"{nombre} (TrueType)", 0, winreg.REG_SZ, str(destino))
        ctypes.windll.gdi32.AddFontResourceW(str(destino))
    except (OSError, ValueError):
        return None
    return nombre


def letras_de_la_obra(cfg, mirada):
    """{letra: cómo es} de las que Ollama pidió para este fondo y sí se pudieron traer."""
    from pydantic import create_model, Field
    Letra = create_model("Letra", nombre=(str, Field(max_length=40)), como_es=(str, Field(max_length=80)))
    r = _preguntar(cfg, (
        "Vas a diseñar un reloj grande sobre un fondo de pantalla. " + _ve(mirada) +
        "Di 5 familias de Google Fonts, con su nombre exacto, cuyos números se parezcan al logotipo o al ambiente de esa obra. Que sean muy "
        "distintas entre sí y se lean de lejos. En «como_es», cómo se ven, en pocas palabras."),
        create_model("Letras", letras=(list[Letra], Field(min_length=3, max_length=5))))
    traidas = {}
    for x in (r or {}).get("letras", []):
        nombre = traer_letra(x["nombre"])
        if nombre and nombre not in LETRAS:
            traidas[nombre] = x["como_es"]
    return traidas


# 2026-12-30, usuario: "el usuario tiene preferencias, hay que respetarlas; en mi caso me gustan las barras escondidas... pero a los que
# apenas instalan Luna, deja que Ollama decida". Solo entra aquí lo que la persona cambió a mano; vacío = Ollama decide todo.
GUSTOS = ADAPTADO.with_name("luna_gustos.json")


def validar_gustos(g):
    # El error, o None.
    if not isinstance(g, dict) or not g:
        return "gustos lleva al menos uno de: " + ", ".join([*_vale(), "estilo"]) + "."
    for k, v in g.items():
        if k == "estilo":
            if not isinstance(v, str) or not 3 <= len(v) <= 200:
                return "estilo es una frase corta que diga cómo le gustan los diseños."
        elif k not in _vale() or v not in _vale()[k]:
            return f"{k} no es válido: " + "; ".join(f"{n} = {list(x)}" for n, x in _vale().items()) + "; estilo = una frase."
    return None


def _vale():
    return {"barra_se_ve": BARRA_VE, "barra_lado": LADOS, "barra_forma": ("isla", "de orilla a orilla"),
            "barra_fondo": BARRA_LOOK, "marco": MARCOS, "musica_lado": LADOS, "musica_fondo": FONDOS}


def gustos():
    return {k: v for k, v in _leer(GUSTOS).items() if validar_gustos({k: v}) is None}


def aprender(d, rutas):
    """La persona movió a mano esos ajustes: los que Moon también diseña quedan como su gusto, salvo que sean los del diseño puesto."""
    del_diseno, b = ajustes_de(puesto().get("diseno") or {}), d.get("bar", {})
    guarda_lugar = d.get("general", {}).get("reserveSpace")

    def valor(ruta):
        seccion, _, clave = ruta.partition(".")
        return d.get(seccion, {}).get(clave)
    suyas = {r for r in rutas if r not in del_diseno or valor(r) != del_diseno[r]}
    g = {}
    if suyas & {"bar.persistent", "bar.showOnHover", "general.reserveSpace"}:
        g["barra_se_ve"] = "se esconde" if not b.get("persistent") else "siempre a la vista" if guarda_lugar else "debajo de las ventanas"
    if "bar.side" in suyas:
        g["barra_lado"] = next((k for k, v in LADOS.items() if v == b.get("side")), None)
    if "bar.centered" in suyas:
        g["barra_forma"] = "isla" if b.get("centered") else "de orilla a orilla"
    if "bar.look" in suyas:
        g["barra_fondo"] = next((k for k, v in BARRA_LOOK.items() if v == b.get("look")), None)
    if "border.thickness" in suyas:
        g["marco"] = min(MARCOS, key=lambda k: abs(MARCOS[k] - (valor("border.thickness") or 0)))
    g = {k: v for k, v in g.items() if v}
    if g:
        _escribir(GUSTOS, {**gustos(), **g})
    return g


def _escritorios(d):
    """{escritorio: [piezas que Moon puede enseñar u ocultar]} de los que se diseñan."""
    from . import widgets_luna
    return {t["name"]: list(dict.fromkeys(w["kind"] for w in t["widgets"] if w.get("kind") not in FIJOS))
            for t in d.get("desktop", {}).get("themes", []) if t.get("widgets") and not widgets_luna.es_musica(t.get("name"))}


def _preguntar(cfg, pide, esquema, foto=None):
    from .. import nucleo
    v = cfg["vision"]
    mensaje = {"role": "user", "content": pide + "\nContesta en español.", **({"images": [foto]} if foto else {})}
    for modelo in dict.fromkeys((v.get("modelo_detalle") or v["modelo"], v["modelo"])):
        try:
            return nucleo.chat_json(cfg, modelo, [mensaje], esquema, options={"num_ctx": 8192, "num_predict": 1200}).model_dump()
        except (OSError, ValueError, KeyError):
            continue
    return None


def mirar(cfg, ruta, pista=""):
    """Qué hay en el fondo y de qué obra es, o None si en esta PC no hay modelo que vea imágenes. Sin enseñarle las opciones de
    diseño: con ellas a la vista, contestaba con sus nombres en vez de pensar en la obra."""
    from pydantic import create_model, Field
    from .. import etiqueta_router
    Rasgo = create_model("Rasgo", nombre=(str, Field(max_length=40)), que_forma_tiene=(str, Field(max_length=160)))
    Mirada = create_model("Mirada", que_se_ve=(str, Field(max_length=300)), estilo_del_dibujo=(str, Field(max_length=240)),
                          obra=(str, Field(max_length=80)), rasgos=(list[Rasgo], Field(min_length=3, max_length=6)))
    d = _preguntar(cfg, (
        f"Este es el fondo de pantalla de una PC; su archivo se llama «{pista}». Di en una frase corta qué se ve y en otra de qué estilo es el dibujo o "
        "la foto. En «obra», de qué anime, juego, película o serie es; si no la reconoces, «desconocida». En «rasgos», lo más llamativo de la imagen y "
        "qué forma física tiene, en pocas palabras."), Mirada, etiqueta_router._imagen(ruta))
    if d and "desconocid" not in d["obra"].lower():
        # Lo famoso de la obra casi nunca cabe en un solo fondo: se pregunta aparte, sin la imagen.
        Famosos = create_model("Famosos", rasgos=(list[Rasgo], Field(min_length=3, max_length=6)))
        mas = _preguntar(cfg, (
            f"¿Qué distingue a «{d['obra']}» de cualquier otra obra? Pon en «rasgos» lo que un fan reconocería al instante aunque no viera a los "
            "personajes: el poder o la parte del cuerpo que solo existe ahí, la máscara, el arma, el objeto o la marca más famosa. En «que_forma_tiene», "
            "su forma física en pocas palabras, como para dibujarlo. Solo lo que sepas de cierto."), Famosos)
        d["rasgos"] = [*(mas or {}).get("rasgos", []), *d["rasgos"]]
    return d


def _que_es(mirada):
    return (f"El fondo de pantalla de una PC es este: {mirada['que_se_ve']} Estilo: {mirada['estilo_del_dibujo']} Obra: {mirada['obra']}. Lo que la "
            "distingue: " + "; ".join(f"{r['nombre']} ({r['que_forma_tiene']})" for r in mirada["rasgos"]) + ".\n")


def _ve(mirada):
    # Lo que se ve en el fondo y el estilo que le gusta a la persona, si lo dijo: va en todas las preguntas del diseño.
    estilo = gustos().get("estilo")
    return _que_es(mirada) + (f"A la persona le gustan los diseños así: {estilo}. Que se note.\n" if estilo else "")


def luces_de(cfg, ve, opcion, luz, ya=()):
    from .. import luces_diseno
    return luces_diseno.disenar_todo(lambda pide, esquema: _preguntar(cfg, pide, esquema), ve, f"Tu rumbo en esta propuesta: {OPCIONES[opcion][1]}.\n",
                                luz, [p.get("luces") or {} for p in ya])


def disenar(cfg, mirada, opcion="1", escritorios=None, ya=(), lleno=None, orillas=None, gusto=None, nuevas=None, luz=None):
    """El diseño para lo que se vio en el fondo, en ese rumbo, o None si el modelo no contestó. `ya` = los que ya se propusieron."""
    from typing import Literal
    from pydantic import create_model, Field

    def quedan(todas, campo, entre=ya):
        """Las que no ha usado otra propuesta: así cada una se ve distinta."""
        libres = [x for x in todas if x not in {p.get(campo) for p in entre}]
        return libres if len(libres) > 1 else list(todas)

    def lista(d, solo=None):
        return "\n".join(f"- {n}: {q}" for n, q in d.items() if solo is None or n in solo)
    hay, con, gusto, nuevas = _instaladas(), opcion in CON_MOTIVOS, dict(gusto or {}), nuevas or {}
    leer = quedan([x for x in hay if x not in SOLO_RELOJ], "letra")
    # Las que pidió para esta obra van primero; las de Windows quedan de repuesto.
    horas = quedan(list(nuevas), "letra_del_reloj") if len(nuevas) > 1 else quedan([*nuevas, *hay], "letra_del_reloj")
    letras = {**LETRAS, **nuevas}
    acabados, relojes = quedan(ACABADOS, "acabado"), quedan(RELOJES, "reloj")
    motivos = {p: quedan(m, f"motivo_{p}") for p, m in MOTIVOS.items()} if con else {}
    campos = {f"motivo_{p}": (Literal[tuple(m)], ...) for p, m in motivos.items()}
    campos.update(letra=(Literal[tuple(leer)], ...), letra_del_reloj=(Literal[tuple(horas)], ...), esquinas=(Literal[tuple(ESQUINAS)], ...),
                  tamano_del_reloj=(Literal[tuple(quedan(RELOJ, "tamano_del_reloj"))], ...),
                  fondo_de_los_widgets=(Literal[tuple(quedan(FONDOS, "fondo_de_los_widgets"))], ...))
    if not con:
        campos.update(reloj=(Literal[tuple(relojes)], ...), acabado=(Literal[tuple(acabados)], ...))
    campos["por_que"] = (str, Field(max_length=260))
    ve = _ve(mirada)
    gusto.pop("estilo", None)
    rumbo = f"Tu rumbo en esta propuesta: {OPCIONES[opcion][1]}.\n"
    pide = (ve + "Tú diseñas los widgets que van encima, para que parezcan parte de ese fondo y no pegados. " + rumbo
            + f"Tipos de letra:\n{lista(letras, set(leer) | set(horas))}\n«letra» es para textos chicos. Las dos deben combinar entre sí.\n"
              "Esquinas: rectas (trazo duro o geométrico), suaves o redondas (dibujo tierno o de formas curvas).\n")
    if con:
        pide += ("Escoge un motivo para cada parte. Compara la forma física de cada rasgo de la obra con lo que sabe dibujar Moon y usa el que más "
                 "se le parezca; que cada parte recuerde a un rasgo DIFERENTE:\n"
                 + "\n".join(f"motivo_{p}:\n{lista(MOTIVOS[p], m)}" for p, m in motivos.items()) + "\n")
    else:
        pide += f"Relojes:\n{lista(RELOJES, relojes)}\nAcabado, el trazo con que se dibujan los widgets:\n{lista(ACABADOS, acabados)}\n"
    pide += f"Lo que llevan detrás los widgets:\n{lista({n: q for n, (_, q) in FONDOS.items()}, quedan(FONDOS, 'fondo_de_los_widgets'))}\n"
    pide += "En «por_que» explícaselo a la persona en una frase de menos de 25 palabras, sin mencionar nombres de letras ni de opciones."
    s = _preguntar(cfg, pide, create_model("Diseno", **campos))
    if not s:
        return None
    if con:
        s.update(reloj="obra", acabado="tinta", obra=mirada["obra"])  # los símbolos van sobre trazo a mano
    s.update(estilo_del_dibujo=mirada["estilo_del_dibujo"], se_ve={}, dentro={})
    escritorios = {n: p for n, p in (escritorios or {}).items() if p}
    # La barra de tareas y el marco (usuario: "que Moon modifique todo el escritorio, incluyendo la barra de tareas").
    casa = _preguntar(cfg, (
        ve + "Tú diseñas también la barra de tareas y el marco de la pantalla. " + rumbo
        + (f"Cuánto dibujo hay en cada orilla: {', '.join(f'{k} {v} %' for k, v in orillas.items())}. La barra queda mejor donde no lo tapa.\n" if orillas else "")
        + (f"La persona ya dijo cómo le gusta: {'; '.join(f'{k} = {x}' for k, x in gusto.items())}. Diseña lo demás para que combine con eso.\n" if gusto else "")
        + "barra_se_ve: «se esconde» (sale al acercar el mouse), «siempre a la vista» (las ventanas le dejan su lugar) o «debajo de las ventanas».\n"
          "barra_forma: «isla» (corta y centrada) o «de orilla a orilla».\n"
        + f"barra_fondo:\n{lista({n: q for n, (_, q) in FONDOS.items() if n != 'cristal'})}\n"
          "marco: una línea alrededor de la pantalla. guardados: la orilla, distinta a la de la barra, donde se guardan los widgets que salen al "
          "acercar el mouse."),
        create_model("Casa", barra_lado=(Literal[tuple(quedan(LADOS, "barra_lado"))], ...), barra_se_ve=(Literal[tuple(quedan(BARRA_VE, "barra_se_ve"))], ...),
                     barra_forma=(Literal["isla", "de orilla a orilla"], ...), barra_fondo=(Literal["transparente", "vidrio", "propio"], ...),
                     marco=(Literal[tuple(MARCOS)], ...), guardados=(Literal["izquierda", "derecha"], ...)))
    if casa:
        casa.update(gusto)
        if casa["guardados"] == casa["barra_lado"]:
            casa["guardados"] = ENFRENTE[casa["guardados"]]
        s.update(casa)
    if luz:
        s["luces"] = luces_de(cfg, ve, opcion, luz, ya)
    # Los de siempre en la orilla no se votan.
    escritorios = {n: [x for x in p if x not in DE_ORILLA] for n, p in escritorios.items()}
    escritorios = {n: p for n, p in escritorios.items() if p}
    if not escritorios:
        return s
    # Qué se ve y qué no, en su propia pregunta y pieza por pieza: con una lista, el modelo la llenaba completa.
    Voto = Literal["indispensable", "util", "sobra"]
    piezas = [k for k in PARTES if any(k in p for p in escritorios.values())]
    votos = [("ve", n, p) for n, suyas in escritorios.items() for p in sorted(suyas, key=lambda p: p != "clock")] + [("dentro", k, p) for k in piezas for p in PARTES[k]]

    def di(donde, de, p):
        if donde == "ve":
            return f"en el escritorio «{de}», {p}: {SIRVE.get(p, p)}"
        return f"dentro de {de}: {PARTES[de][p]}"
    tope = TOPE.get(opcion)
    v = _preguntar(cfg, (
        ve + "Tú decides qué está siempre a la vista en cada escritorio y qué se guarda en la orilla. " + rumbo
        + (f"El dibujo ocupa {lleno} % de la pantalla y los widgets van en lo que queda libre.\n" if lleno is not None else "")
        + "Un escritorio lleno compite con el dibujo. Juzga cada cosa por separado, según para qué sirve ese escritorio por su nombre:\n"
          "- indispensable: se consulta de un vistazo muchas veces al día ahí.\n- util: ayuda, sin ser necesaria.\n"
          "- sobra: casi no se consulta ahí, o ya se tiene por otro lado (los programas se abren con la tecla Windows, con Luna se habla también desde "
          "su panel). No se quita: se guarda en la orilla de la pantalla, como una barra de tareas que se esconde, y sale al acercar el mouse.\n"
        + "La hora no se ve en ningún otro lugar de la pantalla.\n"
        + ("Los símbolos de la obra se dibujan en: el reloj, los títulos, la lista de luna_habitos, el día de hoy de calendar y las barras de discos "
           "de luna_sistema; donde se oculten, no se ven.\n" if con else "")
        + (f"Solo se verán las {tope} más importantes de cada escritorio.\n" if tope else "Sé exigente: en un buen diseño algo sobra.\n")
        + "\n".join(f"- c{i}: {di(*x)}" for i, x in enumerate(votos))),
        create_model("Vista", **{f"c{i}": (Voto, ...) for i in range(len(votos))}))
    if v:
        def quedan_de(donde, de):
            orden = {"indispensable": 0, "util": 1}
            suyos = [(orden[v[f"c{i}"]], i, p) for i, (d, n, p) in enumerate(votos) if (d, n) == (donde, de) and v[f"c{i}"] in orden]
            return [p for _, _, p in sorted(suyos)[:tope]]
        s["se_ve"] = {n: quedan_de("ve", n) or ["clock"] for n in escritorios}
        s["dentro"] = {k: quedan_de("dentro", k) for k in piezas}
        for k in ("luna_sistema", "luna_control"):  # si la dejó puesta, sin nada adentro sería un título solo
            if k in s["dentro"] and not s["dentro"][k]:
                s["dentro"][k] = list(PARTES[k])[:tope]
    return s


def vestir(widgets, diseno, area, escritorio=None):
    """Pone ese diseño en los widgets de un escritorio (los de Música tienen el suyo)."""
    ver, lado = (diseno.get("se_ve") or {}).get(escritorio), diseno.get("guardados") or "derecha"
    detras = FONDOS[diseno.get("fondo_de_los_widgets", "transparente")][0]
    if ver is not None:
        # El audio, el brillo, los iconos del sistema y la música, siempre a la mano.
        for k, (an, al) in DE_ORILLA.items():
            if not any(w.get("kind") == k for w in widgets):
                widgets.append({"kind": k, "style": "", "color": "primary", "background": "glass", "screen": 0, "x": 0.4, "y": 0.4,
                                "width": an, "height": al, "text": "", "parts": [], "font": "", "tilt": 0.0, "options": {}})
    for w in widgets:
        if w.get("kind") in FIJOS:
            continue
        op = w.setdefault("options", {})
        w["background"] = "none" if w["kind"] == "clock" else detras
        if ver is not None:
            for k in ("oculto", "orilla", "pestana"):
                op.pop(k, None)
            if w["kind"] not in ver:
                # Sale encima del dibujo: sin nada detrás no se leería.
                op["orilla"] = lado
                w["background"] = "obra" if detras == "none" else detras
            if w["kind"] == "luna_musica":  # es ancha: por arriba o por abajo, donde no está la barra
                op["orilla"] = diseno.get("musica_lado") or ("arriba" if diseno.get("barra_lado") == "abajo" else "abajo")
                if diseno.get("musica_fondo"):
                    w["background"] = FONDOS[diseno["musica_fondo"]][0]
        if w["kind"] in (diseno.get("dentro") or {}):
            w["parts"] = diseno["dentro"][w["kind"]] or ["none"]
        op["esquinas"] = str(ESQUINAS[diseno["esquinas"]])
        op["acabado"] = diseno["acabado"]
        if escritorio not in (None, "Home"):
            # Usuario: "en juegos y trabajo ocupo que todo el equipo esté dedicado a esas áreas": ahí nada se mueve solo.
            for k in ("mueve", "velocidad", "intensidad"):
                op.pop(k, None)
        for p in MOTIVOS:
            op.pop(f"motivo_{p}", None)
        if "motivo_titulo" in diseno:
            op.update({f"motivo_{p}": diseno[f"motivo_{p}"] for p in MOTIVOS if f"motivo_{p}" in diseno})
        w["font"] = diseno["letra"]
        w["tilt"] = w["tiltY"] = 0.0  # inclinadas, las letras chicas salen borrosas
        if w["kind"] == "clock":
            cual = diseno["reloj"]
            w["style"], w["font"] = cual, diseno["letra_del_reloj"]
            an, al = (v * RELOJ[diseno.get("tamano_del_reloj", "mediano")] for v in TAMANO_RELOJ.get(cual, (560, 190)))
            x, y = w["x"] + (w["width"] - an) / 2 / area[0], w["y"] + (w["height"] - al) / 2 / area[1]
            w.update(width=float(an), height=float(al), x=min(max(x, 0), 1 - an / area[0]), y=min(max(y, 0), 1 - al / area[1]))


def _sobra(widgets, m, area, cupo, orden):
    """El widget a la vista que hay que guardar, o None si así está bien. El reloj siempre se queda."""
    W, H = area
    a_la_vista = [w for w in widgets if w.get("screen", 0) == 0 and w["kind"] not in FIJOS and not oculto(w) and not guardado(w)]
    quitables = sorted((w for w in a_la_vista if w["kind"] != "clock"), key=lambda w: orden.index(w["kind"]) if w["kind"] in orden else 99)
    if not quitables:
        return None
    if not cupo:
        return quitables[-1]
    dibujo, cara = _suma((m > 0).astype(float)), _suma((m > 1).astype(float))

    def mal(w):
        caja = (w["x"] * W, w["y"] * H, w["width"], w["height"])
        return max(_tapa(dibujo, caja, area) / TAPA_MUCHO, _tapa(cara, caja, area) / TAPA_CARA)
    peor = max(quitables, key=mal)
    return peor if mal(peor) > 1 else None


def guardar_en_orillas(widgets, area):
    """Reparte las pestañas de lo guardado a lo largo de su orilla y pone cada pieza a la altura de la suya."""
    W, H = area
    vista = [(w["x"] * W, w["y"] * H, w["width"], w["height"]) for w in widgets
             if w.get("screen", 0) == 0 and w.get("kind") not in FIJOS and not oculto(w) and not guardado(w)]
    for lado in LADOS:
        suyos = [w for w in widgets if guardado(w) and w["options"]["orilla"] == lado]
        de_lado, usados = lado in ("izquierda", "derecha"), []
        largo = H if de_lado else W

        def libre(f):
            """¿Ahí la pestaña (78×30, como en Moon) no pisa un widget a la vista ni otra pestaña?"""
            a = f * largo - 39
            caja = {"izquierda": (0, a, 30, 78), "derecha": (W - 30, a, 30, 78), "arriba": (a, 0, 78, 30), "abajo": (a, H - 30, 78, 30)}[lado]
            return (all(abs(f - u) * largo >= 90 for u in usados)
                    and not any(caja[0] < v[0] + v[2] and v[0] < caja[0] + caja[2] and caja[1] < v[1] + v[3] and v[1] < caja[1] + caja[3] for v in vista))
        for i, w in enumerate(suyos):
            f = (i + 1) / (len(suyos) + 1) if len(suyos) < 5 else 0.12 + 0.76 * i / (len(suyos) - 1)
            f = min((x / 100 for x in range(5, 96) if libre(x / 100)), key=lambda x: abs(x - f), default=f)
            usados.append(f)
            w["options"]["pestana"] = str(round(100 * f, 1))
            an, al = w["width"], w["height"]
            if lado in ("izquierda", "derecha"):
                x, y = (MARGEN if lado == "izquierda" else W - MARGEN - an), min(max(H * f - al / 2, MARGEN), H - MARGEN - al)
            else:
                x, y = min(max(W * f - an / 2, MARGEN), W - MARGEN - an), (MARGEN if lado == "arriba" else H - MARGEN - al)
            w.update(x=round(max(x, 0) / W, 4), y=round(max(y, 0) / H, 4))


def ajustes_de(diseno):
    """{ajuste de Moon: valor} de la barra, el marco y el menú de ese diseño."""
    if "barra_lado" not in diseno:
        return {}
    lado = LADOS[diseno["barra_lado"]]
    trazo = {"acabado": diseno["acabado"], **{f"motivo_{p}": diseno[f"motivo_{p}"] for p in MOTIVOS if f"motivo_{p}" in diseno}}
    return {"bar.side": lado, "launcher.side": lado, "bar.centered": diseno["barra_forma"] == "isla", **BARRA_VE[diseno["barra_se_ve"]],
            "bar.look": BARRA_LOOK[diseno["barra_fondo"]], "bar.options": trazo, "border.thickness": MARCOS[diseno["marco"]]}


def _con_ajustes(d, ajustes):
    for ruta, valor in ajustes.items():
        seccion, clave = ruta.split(".")
        d.setdefault(seccion, {})[clave] = valor
    return d


def orillas_de(m):
    """Qué tanto dibujo hay en cada orilla, en %."""
    t = {"izquierda": m[:, :12], "derecha": m[:, -12:], "arriba": m[:9], "abajo": m[-9:]}
    return {k: round(100 * float((v > 0).mean())) for k, v in t.items()}


def adaptar(d, video, area=None, diseno=None, m=None):
    """La configuración de Moon con todos sus escritorios acomodados (y vestidos) a ese fondo, y qué cambió."""
    import numpy as np
    from . import widgets_luna
    d, area = copy.deepcopy(d), area or widgets_luna.pantalla()
    m, partes = mapa(cuadros(video)) if m is None else m, []
    if diseno:
        _con_ajustes(d, ajustes_de(diseno))
        if diseno.get("barra_se_ve", "se esconde") != "se esconde":
            m = m.copy()  # donde la barra siempre se ve no cabe nada más
            franja = {"izquierda": np.s_[:, :8], "derecha": np.s_[:, -8:], "arriba": np.s_[:8], "abajo": np.s_[-8:]}[diseno["barra_lado"]]
            m[franja] += 8
    desk = d.get("desktop", {})
    for t in desk.get("themes", []):
        if widgets_luna.es_musica(t.get("name")) or not t.get("widgets"):
            continue
        puesto = t["widgets"] == desk.get("widgets") or t.get("name") == desk.get("current")
        if diseno:
            vestir(t["widgets"], diseno, area, t.get("name"))
        r = acomodar(t["widgets"], m, area)
        if diseno and t.get("name") in (diseno.get("se_ve") or {}):
            # Lo que no cabe sin encimarse, o solo cabe tapando el dibujo, también se guarda: primero lo menos importante.
            orden = diseno["se_ve"][t["name"]]
            while (sobra := _sobra(t["widgets"], m, area, r is not None, orden)) is not None:
                sobra["options"]["orilla"] = diseno.get("guardados") or "derecha"
                if sobra["background"] == "none":
                    sobra["background"] = "obra"
                r = acomodar(t["widgets"], m, area)
        guardar_en_orillas(t["widgets"], area)
        if r and r[1] < 0.99 * r[0]:
            partes.append(f"{t['name']} tapa {round(100 - 100 * r[1] / r[0])} % menos del dibujo")
        if puesto:
            desk["widgets"] = copy.deepcopy(t["widgets"])
            desk.setdefault("layouts", {})[desk.get("layoutKey") or "1920x1080"] = copy.deepcopy(t["widgets"])
    return d, partes


def _leer(ruta):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _escribir(ruta, d):
    nuevo = ruta.with_suffix(".tmp")
    nuevo.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(nuevo, ruta)


def puesto():
    """{fondo, opcion, diseno} de lo que está puesto DE VERDAD. El número va en la config de Moon: al Cancelar o Deshacer en Construir
    regresa con ella (antes quedaba como preferido el que la persona solo había probado)."""
    from . import norbanner
    d = _leer(ADAPTADO)
    try:
        o = (norbanner.leer().get("bar", {}).get("options") or {}).get("diseno")
    except (OSError, ValueError):
        o = None
    if o in OPCIONES and o != d.get("opcion"):
        p = _leer(PROPUESTAS)
        suyo = next((x for x in p.get("propuestas", []) if x["opcion"] == o), {})
        return {"fondo": p.get("fondo") if suyo else d.get("fondo"), "opcion": o, "diseno": suyo.get("diseno") or {}}
    return d


def elegida():
    """El rumbo que la persona dejó puesto; de fábrica, el inspirado en la obra."""
    o = puesto().get("opcion")
    return o if o in OPCIONES else "2"


def propuestas(video=None):
    """Lo que Construir enseña: las propuestas para ese fondo, cuál está puesta y si Moon sigue diseñando."""
    from . import norbanner
    video = video or norbanner.leer().get("desktop", {}).get("liveWallpaper") or ""
    d, hoy = _leer(PROPUESTAS), puesto()
    mias = d.get("propuestas", []) if d.get("fondo") == video else []
    return {"fondo": video, "propuestas": mias, "puesta": hoy.get("opcion") if hoy.get("fondo") == video else None,
            "haciendo": d.get("fondo") == video and time.time() - d.get("latido", 0) < 180}


def _guardar_nitido(foto):
    """El fondo para las miniaturas de Construir (estudio.rs lo lee en crudo)."""
    from PIL import Image, ImageOps
    r, g, b = ImageOps.fit(Image.open(foto).convert("RGB"), (960, 540)).split()
    PROPUESTAS.with_suffix(".fondo").write_bytes(Image.merge("RGBA", (b, g, r, Image.new("L", r.size, 255))).tobytes())


def _resumen(opcion, s):
    return (f"Inspirado en {s['obra']}. " if s.get("obra") else "") + s["por_que"]


def proponer(cfg, video=None, de_nuevo=False, al_salir=None):
    """Moon diseña una propuesta por rumbo, primero el preferido; cada una se guarda en cuanto está. Devuelve cuántas hay."""
    from . import fondo, norbanner, widgets_luna
    d = norbanner.leer()
    video = video or d.get("desktop", {}).get("liveWallpaper")
    if not video:
        return 0
    antes = propuestas(video)
    if antes["haciendo"]:
        return len(antes["propuestas"])
    hechas = [] if de_nuevo else antes["propuestas"]
    # Si pide otras, tampoco se repiten las que ya vio.
    vistas = [p["diseno"] for p in antes["propuestas"]] if de_nuevo else []
    m, area, piezas = mapa(cuadros(video)), widgets_luna.pantalla(), _escritorios(d)
    primero = elegida()

    def guarda(latido):
        _escribir(PROPUESTAS, {"fondo": video, "propuestas": sorted(hechas, key=lambda p: p["opcion"]), "latido": latido})
    try:
        with tempfile.TemporaryDirectory() as t:
            guarda(time.time())
            foto = fondo.cuadro_de(video, Path(t) / "fondo.jpg")
            _guardar_nitido(foto)
            mirada = mirar(cfg, foto, Path(video).stem)
            from .. import luces_diseno
            hay, solos = luces_diseno.esta_pc() if mirada else ([], {})
            luz = {"colores": luces_diseno.colores_del_fondo(foto), "partes": hay, "solos": solos} if hay else None
            for p in sorted(hechas, key=lambda p: p["opcion"] != primero):  # las de antes de que Moon diseñara las luces
                if luz and not p["diseno"].get("luces"):
                    p["diseno"]["luces"] = luces_de(cfg, _ve(mirada), p["opcion"], luz, [x["diseno"] for x in hechas if x is not p])
                    guarda(time.time())
            nuevas = letras_de_la_obra(cfg, mirada) if mirada and len(hechas) < len(OPCIONES) else {}
            for o in sorted(OPCIONES, key=lambda o: o != primero):
                if any(p["opcion"] == o for p in hechas):
                    continue
                guarda(time.time())
                s = mirada and disenar(cfg, mirada, o, piezas, [p["diseno"] for p in hechas] + vistas, round(100 * float((m > 0).mean())), orillas_de(m), gustos(), nuevas, luz)
                if not s:
                    break
                if _leer(PROPUESTAS).get("fondo") != video:
                    return len(hechas)  # cambió de fondo mientras tanto: ya hay otro diseñando
                n, _ = adaptar(d, video, area, s, m)
                hechas.append({"opcion": o, "nombre": OPCIONES[o][0], "texto": _resumen(o, s), "diseno": s, "ajustes": ajustes_de(s),
                               "escritorios": {x["name"]: x["widgets"] for x in n["desktop"]["themes"] if x["name"] in piezas}})
                guarda(time.time())
                if al_salir:
                    al_salir(o)
    finally:
        guarda(0)
    return len(hechas)


def poner(cfg, video=None, opcion=None, en_construir=False):
    """Pone una de las propuestas para el fondo de ahora (la prepara si falta). Devuelve (texto, prev) para poder deshacerlo."""
    from . import norbanner
    previo, opcion = norbanner.leer(), opcion or elegida()
    video = video or previo.get("desktop", {}).get("liveWallpaper")
    if not video:
        return "No hay un fondo puesto en Moon.", None
    p = next((p for p in propuestas(video)["propuestas"] if p["opcion"] == opcion), None)
    if not p:
        return "Esa propuesta todavía no está lista.", None
    if norbanner.en_obra() and not en_construir:
        return "Estás acomodando el escritorio en Construir: no toqué los widgets.", None
    s = {**p["diseno"], **({k: v for k, v in gustos().items() if k != "estilo"} if "barra_lado" in p["diseno"] else {})}
    if "barra_lado" in s and s.get("guardados") == s["barra_lado"]:
        s["guardados"] = ENFRENTE[s["guardados"]]
    d, partes = adaptar(norbanner.leer(), video, diseno=s)
    if "barra_lado" in s:
        d["bar"]["options"]["diseno"] = opcion
    if not en_construir:  # al terminar de construir se fija solo; antes no, por si la persona cancela
        norbanner.fijar(d, [r for r, v in norbanner.hojas(_con_ajustes({}, ajustes_de(s)))])
    if norbanner.leer().get("desktop", {}).get("current") != previo.get("desktop", {}).get("current"):
        return poner(cfg, video, opcion, en_construir)  # la vigía cambió de escritorio mientras tanto: guardar esto lo regresaba
    prev = {"config": previo}
    if s.get("luces"):
        from .. import luces
        antes = luces.leer_estado()
        for t in d["desktop"].get("themes", []):  # las que un escritorio pide al entrar; Música lleva las suyas y apagadas se respetan
            if (t.get("settings") or {}).get("luces") in ("espejo", "vivo", "efecto", "pantalla") and t["name"] in s.get("se_ve", {}):
                t["settings"]["luces"] = "diseno"
        if antes.get("modo") not in (None, "apagar", "diseno"):  # si las apagó o las soltó, así se quedan
            prev["luces"] = {"modo": antes["modo"], "color": antes.get("color")}
    norbanner.recargar(d)  # en vivo: cerrar y abrir Moon dejaba el escritorio vacío hasta 31 s
    _escribir(ADAPTADO, {"fondo": video, "opcion": opcion, "diseno": s})
    if prev.get("luces"):
        try:
            from .. import luces
            luces.iniciar("diseno")
        except (OSError, RuntimeError):
            prev.pop("luces")  # sin OpenRGB, el escritorio queda igual
    escondidas = sorted({SIRVE.get(k, k) for n, v in s.get("se_ve", {}).items() for k in _escritorios(d).get(n, []) if k not in v and k not in DE_ORILLA})
    como = [f"textos en {s['letra']}, reloj en {s['letra_del_reloj']}", *partes, *(["guardé en la orilla: " + ", ".join(escondidas)] if escondidas else [])]
    return f"Diseño «{p['nombre']}». {p['texto']} " + "; ".join(como) + ".", prev


def deshacer(cfg, prev):
    from . import norbanner
    texto = norbanner.deshacer(cfg, prev)
    if prev.get("luces"):
        from .. import luces
        luces.iniciar(prev["luces"]["modo"], prev["luces"].get("color"))
    return texto


def fondo_nuevo(cfg, video):
    """Moon tiene un fondo que no había visto: pone el diseño del rumbo preferido en cuanto está y sigue con los demás."""
    quedo = []

    def listo(o):
        if not quedo:
            quedo.append(poner(cfg, video, o))
            if quedo[0][1]:
                from . import sistema
                sistema.bitacora("adaptar_widgets", "aplicado", {"fondo": video, "opcion": o}, quedo[0][1], quedo[0][0], origen="moon")
    ya = {p["opcion"] for p in propuestas(video)["propuestas"]}
    if elegida() in ya:
        listo(elegida())
    proponer(cfg, video, al_salir=listo)
    if quedo:
        return
    # Sin modelo que vea imágenes, al menos se quitan de encima del dibujo.
    from . import norbanner, sistema
    if norbanner.en_obra():
        return
    previo = norbanner.leer()
    d, partes = adaptar(previo, video)
    if partes:
        norbanner.guardar(d)
        sistema.bitacora("adaptar_widgets", "aplicado", {"fondo": video}, {"config": previo},
                         "Sin modelo de visión solo cambié los lugares: " + "; ".join(partes) + ".", origen="moon")


def pedir(cfg, opcion=None, gustos=None):
    """La herramienta: con número pone esa propuesta; sin número, diseña otras y pone la del rumbo preferido. `gustos` = lo que la
    persona dijo que siempre quiere: se guarda y manda en todos los diseños."""
    if gustos:
        _escribir(GUSTOS, {**globals()["gustos"](), **gustos})
        if opcion is None and "estilo" not in gustos:
            opcion = elegida()  # cambiar un lugar no necesita diseñar todo otra vez
    ya = {p["opcion"] for p in propuestas()["propuestas"]}
    if opcion is None or opcion not in ya:
        proponer(cfg, de_nuevo=opcion is None)
    return poner(cfg, opcion=opcion)
