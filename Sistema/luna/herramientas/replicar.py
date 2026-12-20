"""replicar-diseno: de una IMAGEN (captura) o un LINK (YouTube, Pinterest, página) a un diseño.

Camino 1 (clon exacto): busca el config original publicado (skin .rmskin en GitHub/DeviantArt,
  mod de Windhawk, item de Wallpaper Engine) en la descripción del link y en internet.
  Si hay un .rmskin descargable, se puede instalar tal cual.
Camino 2 (aproximado): un modelo de VISIÓN LOCAL (config.json -> vision.modelo, por turno como los
  demás) mira la imagen y describe widgets, posiciones, colores y fuentes; con eso se arma un
  diseño que se parece. Límite: un modelo local de ~8B ve "a grandes rasgos" (aproximado, no
  pixel-perfect). Si conectas un modelo de visión mejor, basta con cambiar vision.modelo.
"""
import base64
import html
import json
import re
import tempfile
import urllib.request
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .. import nucleo, web
from .sistema import descargar, pantalla

IMAGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
DOMINIOS = {"rainmeter": ("deviantart.com", "github.com", "visualskins.com", "rainmeter", ".rmskin"),
            "windhawk": ("windhawk.net/mods",), "wallpaper_engine": ("steamcommunity.com/sharedfiles",)}


def entrada_en(peticion):
    """La imagen o link que viene en la petición, o None."""
    for palabra in re.findall(r'"([^"]+)"|(\S+)', peticion):
        p = (palabra[0] or palabra[1]).strip("'.,;")
        if re.match(r"https?://", p) or (Path(p).suffix.lower() in IMAGEN and Path(p).is_file()):
            return p
    m = re.search(r"[A-Za-z]:\\[^\"\n]+?\.(png|jpe?g|webp|bmp)", peticion, flags=re.I)  # rutas con espacios
    return m.group(0) if m and Path(m.group(0)).is_file() else None


def _leer(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "es"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def obtener(entrada):
    """Devuelve {"imagen": ruta|None, "descripcion": texto del link, "enlaces": [...]}."""
    if not re.match(r"https?://", entrada):
        return {"imagen": entrada, "descripcion": "", "enlaces": []}
    tmp = Path(tempfile.mkdtemp())
    if Path(entrada.split("?")[0]).suffix.lower() in IMAGEN:
        return {"imagen": str(descargar(entrada, tmp / "imagen.jpg")), "descripcion": "", "enlaces": []}
    pagina = _leer(entrada)
    yt = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", entrada)
    if yt:  # YouTube: miniatura del video + descripción (ahí suelen listar los skins usados)
        m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', pagina)
        descripcion = json.loads(f'"{m.group(1)}"') if m else ""
        imagen_url = f"https://img.youtube.com/vi/{yt.group(1)}/maxresdefault.jpg"
    else:  # Pinterest y páginas en general: la imagen y descripción de vista previa (og:)
        meta = lambda p: (re.search(rf'<meta[^>]+property="og:{p}"[^>]+content="([^"]+)"', pagina) or [None, ""])[1]
        descripcion, imagen_url = html.unescape(meta("description")), html.unescape(meta("image"))
    imagen = str(descargar(imagen_url, tmp / "imagen.jpg")) if imagen_url else None
    return {"imagen": imagen, "descripcion": descripcion[:1500], "enlaces": re.findall(r"https?://[^\s\"'<>)]+", descripcion)}


def _tipo(url):
    return next((t for t, claves in DOMINIOS.items() if any(c in url.lower() for c in claves)), None)


def _rmskin_de_github(url):
    """Si el link es un repo de GitHub con un .rmskin en su última versión, la URL de descarga."""
    m = re.match(r"https?://github\.com/([^/\s]+/[^/\s#?]+)", url)
    if not m:
        return None
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{m.group(1)}/releases/latest",
                                     headers={"User-Agent": "MiSistema"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return next((a["browser_download_url"] for a in json.loads(r.read())["assets"]
                         if a["name"].lower().endswith(".rmskin")), None)
    except Exception:
        return None


def candidatos(enlaces, pistas, cfg):
    """Camino 1: posibles configs originales. 'descargable' = .rmskin que se puede instalar tal cual."""
    urls = list(enlaces)
    if pistas and cfg["internet"]["activo"]:
        urls += re.findall(r"\((https?://[^)\s]+)\)", web.buscar(f"rainmeter skin {pistas}", cfg))
    vistos, salida = set(), []
    for u in urls:
        tipo = _tipo(u)
        if not tipo or u in vistos:
            continue
        vistos.add(u)
        directo = u if u.lower().split("?")[0].endswith(".rmskin") else _rmskin_de_github(u)
        salida.append({"url": u, "tipo": tipo, "descarga": directo})
    return salida[:8]


PROMPT_VISION = """Mira esta captura de un escritorio de Windows y descríbela SOLO con este JSON:
{"estilo": "2-5 palabras", "colores": ["#RRGGBB", ...],
 "fuente": "sans|serif|mono|display",
 "barra": {"efecto": "normal|opaque|clear|blur|acrylic", "color": "#RRGGBBAA"},
 "widgets": [{"tipo": "reloj|cpu|ram|disco|clima|texto", "x_pct": 0-100, "y_pct": 0-100,
              "tamano": "chico|mediano|grande", "color": "#RRGGBB", "texto": "lo que dice, si es texto"}],
 "fondo": "descripción corta del fondo", "nombres_visibles": "nombres de skins/temas que se lean",
 "dock": null o {"lado": "izquierda|derecha", "color": "#RRGGBB",
                 "botones": ["usuario|buscar|inicio|escritorio|explorador|configuracion|steam|discord", ...]}}
x_pct/y_pct = esquina superior izquierda del widget en % del ancho/alto. Si no hay widgets, lista vacía.
dock = una barra vertical pegada a un borde (a veces con una "muesca" a media altura) con íconos en columna: persona =
usuario, lupa = buscar, casita = inicio, carpeta = explorador, engrane = configuracion. Si no hay, null."""


COLOR = r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$"


class WidgetVisto(BaseModel):
    tipo: Literal["reloj", "cpu", "ram", "disco", "clima", "texto"]
    x_pct: float = Field(ge=0, le=100)
    y_pct: float = Field(ge=0, le=100)
    tamano: Literal["chico", "mediano", "grande"] = "mediano"
    color: str = Field("#FFFFFF", pattern=COLOR)
    texto: str = ""


class BarraVista(BaseModel):
    efecto: Literal["normal", "opaque", "clear", "blur", "acrylic"]
    color: str = Field("#00000000", pattern=COLOR)


class DockVisto(BaseModel):
    lado: Literal["izquierda", "derecha"] = "izquierda"
    color: str = Field("#1E1E22", pattern=COLOR)
    botones: list[Literal["usuario", "buscar", "inicio", "escritorio", "explorador", "configuracion", "steam",
                          "discord"]] = Field(default_factory=lambda: ["usuario", "buscar", "inicio"], max_length=8)


class Vista(BaseModel):
    """Lo que el modelo de visión puede responder: el esquema le impide inventar campos o valores."""
    dock: Optional[DockVisto] = None
    estilo: str = ""
    colores: list[str] = []
    fuente: Literal["sans", "serif", "mono", "display"] = "sans"
    barra: Optional[BarraVista] = None
    widgets: list[WidgetVisto] = []
    fondo: str = ""
    nombres_visibles: str = ""


def ver(imagen, cfg):
    """Camino 2: el modelo de visión describe la imagen. Se carga, responde y se descarga (keep_alive=0)."""
    b64 = base64.b64encode(Path(imagen).read_bytes()).decode()
    try:
        return nucleo.chat_json(cfg, cfg["vision"]["modelo"],
                                [{"role": "user", "content": PROMPT_VISION, "images": [b64]}],
                                Vista, temperatura=0.1, keep_alive=0).model_dump()
    except ValueError:
        return {}


FUENTES = {"sans": "Segoe UI", "serif": "Georgia", "mono": "Consolas", "display": "Bahnschrift"}
TAMANOS = {"chico": 14, "mediano": 24, "grande": 48}


BOTONES_DOCK = ("usuario", "buscar", "inicio", "escritorio", "explorador", "configuracion", "steam", "discord")


def _dock_de_texto(vista, peticion):
    """gemma4:e4b vio el dock pero lo escribió como texto en nombres_visibles (2026-12-07): se rescata de ahí o de la
    petición ("barra ... lado izquierdo")."""
    texto = f"{vista.get('nombres_visibles', '')} {vista.get('estilo', '')}".lower()
    pide = re.search(r"(barra|dock).{0,80}(izquierd|derech)|(izquierd|derech).{0,80}(barra|dock)", peticion, re.I | re.S)
    if not (re.search(r"dock|barra lateral|barra vertical|vertical", texto) or pide):
        return None
    botones = [b for b in BOTONES_DOCK if re.search(rf"\b{b}", texto)] or ["usuario", "buscar", "inicio"]
    lado = "derecha" if re.search(r"derech", peticion, re.I) else "izquierda"
    return {"lado": lado, "botones": botones, "color": "#1E1E22"}


class Icono(BaseModel):
    icono: Literal["usuario", "buscar", "inicio", "escritorio", "explorador", "configuracion", "steam", "discord", "otro"]


def recortes_dock(imagen):
    """El CÓDIGO encuentra el dock (la franja vertical más oscura) y recorta cada ícono (manchas claras dentro de ella),
    de arriba a abajo. Así el modelo de visión pequeño mira UN ícono a la vez (con toda la imagen respondía la lista
    completa de opciones, 2026-12-07)."""
    from PIL import Image
    im = Image.open(imagen).convert("L")
    w, h = im.size
    px = im.load()
    # Columna oscura: la de más píxeles muy oscuros.
    oscuras = [sum(1 for y in range(h) if px[x, y] < 50) for x in range(w)]
    if max(oscuras) < h * 0.2:
        return []
    # Desde la columna más oscura, se extiende mientras siga oscuro (la "muesca" es más corta que la franja delgada).
    x0 = x1 = oscuras.index(max(oscuras))
    while x0 > 0 and oscuras[x0 - 1] >= max(oscuras) * 0.25:
        x0 -= 1
    while x1 < w - 1 and oscuras[x1 + 1] >= max(oscuras) * 0.25:
        x1 += 1
    # Filas con píxeles claros dentro de la franja oscura = íconos.
    filas = [y for y in range(h) if any(px[x, y] > 110 for x in range(x0, x1 + 1))]
    grupos, actual = [], []
    for y in filas:
        if actual and y - actual[-1] > 3:
            grupos.append(actual)
            actual = []
        actual.append(y)
    if actual:
        grupos.append(actual)
    rec = []
    for g in grupos:
        if len(g) < 6:  # ruido
            continue
        alto = g[-1] - g[0]
        caja = (max(x0 - 4, 0), max(g[0] - 6, 0), min(x1 + 4, w), min(g[-1] + 6, h))
        if alto > 0:
            rec.append(_limpiar_icono(im.crop(caja)))
    return rec[:8]


def _limpiar_icono(rec):
    """Líneas blancas sobre negro, recortado justo al ícono, grande: el modelo pequeño distingue mejor la forma."""
    from PIL import Image, ImageOps
    bn = ImageOps.autocontrast(rec).point(lambda v: 255 if v > 128 else 0)
    caja = bn.getbbox()
    if caja:
        bn = bn.crop(caja)
    lado = max(bn.size) + 8
    lienzo = Image.new("L", (lado, lado), 0)
    lienzo.paste(bn, ((lado - bn.size[0]) // 2, (lado - bn.size[1]) // 2))
    return lienzo.resize((256, 256), Image.NEAREST).convert("RGB")


def botones_dock(imagen, cfg):
    """La IA identifica cada ícono del dock por separado (recortado por el código)."""
    import io
    r = []
    for rec in recortes_dock(imagen):
        buf = io.BytesIO()
        rec.save(buf, format="PNG")
        prompt = ("Este es UN ícono de una barra de tareas. ¿Qué es?\n- usuario: silueta de persona (círculo de cabeza "
                  "sobre hombros)\n- buscar: lupa (círculo con un mango en diagonal)\n- inicio: casita; a menudo solo el "
                  "contorno de una casa = un pentágono con el techo en punta arriba, SIN dientes\n- escritorio: monitor "
                  "(rectángulo con pie)\n- explorador: carpeta\n- configuracion: engrane = rueda con DIENTES alrededor\n"
                  '- steam, discord: sus logotipos\n- otro\nResponde {"icono": "..."}.')
        try:
            ic = nucleo.chat_json(cfg, cfg["vision"].get("modelo_detalle", cfg["vision"]["modelo"]), [{"role": "user", "content": prompt,
                                  "images": [base64.b64encode(buf.getvalue()).decode()]}], Icono, temperatura=0).icono
        except ValueError:
            continue
        if ic != "otro":
            r.append(ic)
    nucleo.descargar_de_vram(cfg, cfg["vision"].get("modelo_detalle", cfg["vision"]["modelo"]))
    return r or None


def borrador(vista, peticion=""):
    """Convierte lo que vio el modelo de visión en un diseño válido (posiciones en píxeles de tu pantalla)."""
    if not vista.get("dock"):
        vista = {**vista, "dock": _dock_de_texto(vista, peticion)}
    elif re.search(r"derech", peticion, re.I) or re.search(r"izquierd", peticion, re.I):
        vista["dock"]["lado"] = "derecha" if re.search(r"derech", peticion, re.I) else "izquierda"  # manda el usuario
    ancho, alto = pantalla()
    fuente = FUENTES.get(vista.get("fuente"), "Segoe UI")
    widgets, cuenta = [], {}
    for w in vista.get("widgets", [])[:15]:
        tipo = w.get("tipo") if w.get("tipo") in ("reloj", "cpu", "ram", "disco", "clima", "texto") else "texto"
        cuenta[tipo] = cuenta.get(tipo, 0) + 1
        color = w.get("color") if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(w.get("color"))) else "#FFFFFF"
        nuevo = {"id": f"{tipo}{cuenta[tipo]}", "tipo": tipo, "color": color, "fuente": fuente,
                 "x": int(ancho * min(max(float(w.get("x_pct", 5)), 0), 95) / 100),
                 "y": int(alto * min(max(float(w.get("y_pct", 5)), 0), 95) / 100),
                 "tamano": TAMANOS.get(w.get("tamano"), 24)}
        if tipo == "texto":
            nuevo["texto"] = re.sub(r"[\r\n\[\]#]", " ", str(w.get("texto", "")))[:120] or "Hola"
        widgets.append(nuevo)
    barra = vista.get("barra") or {}
    if barra.get("efecto") not in ("normal", "opaque", "clear", "blur", "acrylic"):
        barra = None
    elif not re.fullmatch(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", str(barra.get("color"))):
        barra["color"] = "#00000000"
    barra = barra and {"efecto": barra["efecto"], "color": barra["color"]}
    dock = vista.get("dock")
    if dock:  # un dock reemplaza a la barra: la de Windows se oculta sola (aparece al llevar el mouse abajo)
        botones = list(dict.fromkeys(dock.get("botones") or ["usuario", "buscar", "inicio"]))[:8]
        color = dock.get("color") if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(dock.get("color"))) else "#1E1E22"
        widgets.append({"id": "dock1", "tipo": "dock", "x": 0, "y": 0, "botones": botones, "color": color,
                        "lado": dock.get("lado") if dock.get("lado") in ("izquierda", "derecha") else "izquierda"})
        if re.search(r"barra de tareas|taskbar", peticion, re.I):
            # "La barra de tareas debe salir del otro lado, donde está la idea" (2026-12-07): la barra REAL va vertical
            # (mod de Windhawk) y transparente (TranslucentTB), dentro de la muesca; la muesca ya no lleva botones.
            d = widgets[-1]
            # "Todo junto, no separado" (2026-12-07): sus apps al centro de la muesca; arriba usuario y buscar; abajo
            # red/volumen, notificaciones y la hora. El reloj y la bandeja propios de Windows se esconden (Styler)
            # para que nada quede suelto abajo.
            d.update({"botones": ["usuario", "buscar"], "botones_abajo": ["ajustes_rapidos", "notificaciones"],
                      "reloj": True, "barra_dentro": True, "ancho_barra": 48, "alto_muesca_pct": 70})
            # "...y que se oculte": TODO (barra + muesca) se esconde y aparece junto (la vigía los sincroniza).
            barra = {"efecto": "clear", "color": "#00000000"}
            if re.search(r"ocult|escond|desaparec", peticion, re.I):
                barra["ocultar"] = True
            return {"barra": barra, "widgets": widgets, "fondo": None, "windhawk": {"mods": {}},
                    "recetas": {"barra_lateral": {"lado": d["lado"]}, "sin_bandeja": {}}}
        # Sin "barra de tareas": la de Windows queda normal y oculta; el dock trae sus propios botones.
        barra = {"efecto": "normal", "color": "#00000000", "ocultar": True}
    return {"barra": barra, "widgets": widgets, "windhawk": {"mods": {}}, "fondo": None}
