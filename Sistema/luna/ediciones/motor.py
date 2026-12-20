"""Núcleo del render de los edits: fuentes, texto en imagen, tiempos de la letra y animaciones de entrada.

Todo se dibuja con PIL a 1920x1080 y 30 cuadros por segundo. El disco de Norbanner (radio 300) queda al centro de la
pantalla ENCIMA del video: la letra va alrededor (columnas de los lados, franjas de arriba y abajo, órbita) y los
efectos nacen del borde del disco (grietas, ondas, rayos, lluvia que choca con él) para que los dos se vean juntos.
"""
import functools
import math
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
CX, CY = W // 2, H // 2
RD = 300  # radio del disco de Norbanner
FPS = 30

# Zonas libres alrededor del disco (x, y, ancho, alto)
IZQ = (50, 150, 590, 780)
DER = (1280, 150, 590, 780)
ARRIBA = (180, 22, 1560, 200)
ABAJO = (180, 858, 1560, 200)

FUENTES_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
ARCHIVOS = {
    "impact": "impact.ttf", "bahn": "bahnschrift.ttf", "bahn_b": "bahnschrift.ttf", "bahn_l": "bahnschrift.ttf",
    "georgia": "georgia.ttf", "georgia_b": "georgiab.ttf", "georgia_i": "georgiai.ttf", "georgia_bi": "georgiaz.ttf",
    "print": "segoepr.ttf", "print_b": "segoeprb.ttf", "ink": "Inkfree.ttf", "gabriola": "Gabriola.ttf",
    "consolas": "consola.ttf", "consolas_b": "consolab.ttf", "cascadia": "CascadiaCode.ttf",
    "segoe_l": "segoeuil.ttf", "segoe_sl": "segoeuisl.ttf", "segoe": "segoeui.ttf", "segoe_b": "segoeuib.ttf",
    "script": "segoesc.ttf", "script_b": "segoescb.ttf", "times": "times.ttf", "times_b": "timesbd.ttf",
    "times_i": "timesi.ttf", "cambria": "cambria.ttc", "constantia": "constan.ttf", "constantia_i": "constani.ttf",
    "corbel_l": "corbell.ttf", "candara": "Candara.ttf", "candara_b": "Candarab.ttf", "trebuc_b": "trebucbd.ttf",
    "courier": "cour.ttf", "courier_b": "courbd.ttf", "lucida": "lucon.ttf", "verdana_b": "verdanab.ttf",
    "arial_b": "arialbd.ttf", "yu_b": "YuGothB.ttc", "yu_m": "YuGothM.ttc", "yu_l": "YuGothL.ttc",
    "sylfaen": "sylfaen.ttf", "simbolos": "seguisym.ttf", "msgothic": "msgothic.ttc",
}
_BAHN = {"bahn_b": b"Bold", "bahn_l": b"Light"}


@functools.lru_cache(maxsize=512)
def fuente(nombre, tam):
    f = ImageFont.truetype(str(FUENTES_DIR / ARCHIVOS.get(nombre, "segoeui.ttf")), max(4, int(tam)))
    if nombre in _BAHN:
        try:
            f.set_variation_by_name(_BAHN[nombre])
        except (OSError, ValueError):
            pass
    return f


_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")
_GEO = re.compile(r"[\u10a0-\u10ff]")


@functools.lru_cache(maxsize=4096)
def _tiene(nombre, ch):
    """¿La fuente trae el carácter? (lo que no trae sale igual que un carácter que no existe en ninguna)."""
    f = fuente(nombre, 48)

    def dibujo(c):
        im = Image.new("L", (80, 80))
        ImageDraw.Draw(im).text((10, 5), c, font=f, fill=255)
        return im.tobytes()
    return dibujo(ch) != dibujo("\U0010FFFD")


def fuente_para(texto, nombre):
    """La fuente de la receta si trae todas las letras; si no, una que sí (japonés, georgiano, cirílico)."""
    if _CJK.search(texto):
        return nombre if nombre.startswith("yu_") or nombre == "msgothic" else "yu_b"
    if _GEO.search(texto):
        return "sylfaen"
    if all(_tiene(nombre, c) for c in set(texto) if not c.isspace()):
        return nombre
    for otra in ("segoe_b", "georgia", "times", "arial_b"):
        if all(_tiene(otra, c) for c in set(texto) if not c.isspace()):
            return otra
    return "segoe_b"


@functools.lru_cache(maxsize=8192)
def ancho(texto, nombre, tam=100):
    return fuente(fuente_para(texto, nombre), tam).getlength(texto)


@functools.lru_cache(maxsize=2500)
def img_texto(texto, nombre, tam, color, trazo=0, color_trazo=(0, 0, 0, 255)):
    """RGBA con el texto; el centro de la imagen es el centro del texto (alto = ascendente + descendente)."""
    nombre = fuente_para(texto, nombre)
    f = fuente(nombre, tam)
    asc, desc = f.getmetrics()
    pad = int(tam * 0.12) + trazo + 2
    w = int(f.getlength(texto)) + 2 * pad
    h = asc + desc + 2 * pad
    im = Image.new("RGBA", (max(w, 1), max(h, 1)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad, pad), texto, font=f, fill=color, stroke_width=trazo, stroke_fill=color_trazo)
    return im


@functools.lru_cache(maxsize=1500)
def img_brillo(texto, nombre, tam, color, radio):
    base = img_texto(texto, nombre, tam, color)
    m = int(radio * 2.2)
    im = Image.new("RGBA", (base.width + 2 * m, base.height + 2 * m), (0, 0, 0, 0))
    im.paste(base, (m, m))
    return im.filter(ImageFilter.GaussianBlur(radio))


@functools.lru_cache(maxsize=64)
def _lut(alfa_centesimas):
    a = alfa_centesimas / 100
    return [int(v * a) for v in range(256)]


def con_alfa(im, alfa):
    if alfa >= 0.995:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(_lut(max(0, min(100, int(alfa * 100))))))
    return im


def pegar(base, im, cx, cy, alfa=1.0, escala=1.0, angulo=0.0):
    """Pone `im` (RGBA) con su centro en (cx, cy)."""
    if alfa <= 0.01 or escala <= 0.01:
        return
    if abs(escala - 1.0) > 0.01:
        im = im.resize((max(1, int(im.width * escala)), max(1, int(im.height * escala))), Image.BILINEAR)
    if abs(angulo) > 0.3:
        im = im.rotate(angulo, expand=True, resample=Image.BICUBIC)
    im = con_alfa(im, alfa)
    base.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)


def mezcla(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def con_a(c, a):
    return (c[0], c[1], c[2], max(0, min(255, int(a * 255))))


def suave(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def rebote(x):
    """0 → 1 pasándose un poco (out-back)."""
    x = max(0.0, min(1.0, x)) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


def azar(*k):
    h = 2166136261
    for v in k:
        h = ((h ^ (int(v) & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
        h ^= h >> 13
        h = (h * 0x5bd1e995) & 0xFFFFFFFF
    return (h & 0xFFFFFF) / 0x1000000


# ------------------------------------------------------------------ tiempos de la letra

class Token:
    __slots__ = ("texto", "t", "junto", "clave")

    def __init__(self, texto, t, junto=False, clave=False):
        self.texto, self.t, self.junto, self.clave = texto, t, junto, clave


class Linea:
    __slots__ = ("i", "t0", "t1", "texto", "tokens")

    def __init__(self, i, t0, t1, texto, tokens):
        self.i, self.t0, self.t1, self.texto, self.tokens = i, t0, t1, texto, tokens


def _partir_cjk(palabra):
    """Japonés sin espacios: pedazos de 1-3 caracteres para que entren de a poco."""
    if not _CJK.search(palabra) or len(palabra) <= 3:
        return [palabra]
    return [palabra[k:k + 2] for k in range(0, len(palabra), 2)]


def construir(letra, duracion, claves=()):
    """Las líneas con sus tiempos de salida y los de cada pedazo (si la letra no los trae, repartidos por largo)."""
    crudas = [(float(t), x.strip(), ws) for t, x, ws in letra.get("lineas", [])]
    claves = {c.lower() for c in claves}
    salida = []
    for k, (t, texto, ws) in enumerate(crudas):
        if not texto:
            continue
        sig = next((c[0] for c in crudas[k + 1:] if c[0] > t), duracion)
        dura = min(sig - t, 2.0 + len(texto) * 0.11 + 2.5)
        t1 = t + max(1.2, dura)
        piezas = []
        if ws:
            for tw, p in ws:
                for j, q in enumerate(_partir_cjk(p)):
                    piezas.append((float(tw), q, j > 0))
        else:
            palabras = [(q, j > 0) for p in texto.split() for j, q in enumerate(_partir_cjk(p))]
            pesos = [len(q) + 1.5 for q, _ in palabras]
            ventana = min(dura * 0.72, 0.16 * sum(pesos) + 0.4)
            acum, total = 0.0, sum(pesos) or 1
            for (q, junto), w in zip(palabras, pesos):
                piezas.append((t + acum / total * ventana, q, junto))
                acum += w
        toks = [Token(q, tw, junto, re.sub(r"\W", "", q.lower()) in claves) for tw, q, junto in piezas]
        salida.append(Linea(len(salida), t, t1, texto, toks))
    return salida


def golpes(lineas):
    """(t, fuerza) de cada entrada: línea = fuerte, palabra = leve; para sacudidas, flashes y el disco."""
    ev = []
    for ln in lineas:
        ev.append((ln.t0, 1.0))
        for tk in ln.tokens[1:]:
            ev.append((tk.t, 0.55 if tk.clave else 0.3))
    return sorted(ev)


def energia(ev, t, vida=0.35):
    """Suma de golpes recientes (decaen en `vida` s)."""
    e = 0.0
    for tg, f in ev:
        if tg > t:
            break
        d = t - tg
        if d < vida * 4:
            e += f * math.exp(-d / vida)
    return min(1.5, e)


# ------------------------------------------------------------------ entradas de palabra

def animar(entrada, edad, k, sal):
    """Estado de una palabra `edad` s después de cantarse y `sal` (0..1) de salida."""
    a = {"alfa": 1.0, "escala": 1.0, "dx": 0.0, "dy": 0.0, "ang": 0.0, "revela": 1.0, "letras": None,
         "glitch": 0.0, "quiebre": 0.0, "brillo": 0.0, "humo": 0.0}
    lado = 1 if k % 2 == 0 else -1
    if entrada == "golpe":
        a["escala"] = 1 + 1.1 * (1 - suave(edad / 0.16))
        a["alfa"] = suave(edad / 0.05)
        a["brillo"] = max(0.0, 1 - edad / 0.25)
    elif entrada == "cae":
        a["dy"] = -(1 - rebote(edad / 0.45)) * 220
        a["alfa"] = suave(edad / 0.12)
    elif entrada == "sube":
        a["dy"] = (1 - rebote(edad / 0.45)) * 160
        a["alfa"] = suave(edad / 0.2)
    elif entrada == "desliza":
        a["dx"] = -(1 - rebote(edad / 0.4)) * 260 * lado
        a["alfa"] = suave(edad / 0.15)
    elif entrada == "maquina":
        a["letras"] = int(edad / 0.045) + 1
    elif entrada == "tinta":
        a["revela"] = suave(edad / 0.6)
    elif entrada == "zoom":
        a["escala"] = max(0.0, rebote(edad / 0.35))
        a["alfa"] = suave(edad / 0.1)
    elif entrada == "quiebre":
        a["quiebre"] = 1 - suave(edad / 0.5)
        a["alfa"] = suave(edad / 0.12)
        a["brillo"] = max(0.0, 0.7 - edad / 0.35)
    elif entrada == "giro":
        r = rebote(edad / 0.5)
        a["ang"] = (1 - r) * 110 * lado
        a["escala"] = 0.4 + 0.6 * min(1.0, r)
        a["alfa"] = suave(edad / 0.15)
    elif entrada == "parpadeo":
        on = azar(k, int(edad * 26)) > 0.72 - edad * 1.3 if edad < 0.55 else azar(k, int(edad * 7)) > 0.03
        a["alfa"] = 1.0 if on else 0.1
        a["brillo"] = 0.35 if on and edad < 0.55 else 0.0
    elif entrada == "glitch":
        brinco = azar(k, int(edad * 12)) > 0.9
        a["glitch"] = 3 + 22 * (1 - suave(edad / 0.4)) + (10 if brinco else 0)
        a["quiebre"] = 0.35 if brinco else 0.6 * (1 - suave(edad / 0.3))
    elif entrada == "humo":
        a["humo"] = 1 - suave(edad / 1.0)
        a["alfa"] = suave(edad / 0.6)
        a["dy"] = (1 - suave(edad / 0.7)) * 40
    elif entrada == "ola":
        a["dy"] = math.sin(edad * 9 + k) * 30 * max(0.0, 1 - edad / 0.8)
        a["alfa"] = suave(edad / 0.2)
        a["escala"] = 0.7 + 0.3 * suave(edad / 0.3)
    elif entrada == "desenfoque":
        a["humo"] = 0.6 * (1 - suave(edad / 0.5))
        a["alfa"] = suave(edad / 0.4)
        a["escala"] = 1.25 - 0.25 * suave(edad / 0.5)
    if sal > 0:
        a["alfa"] *= 1 - sal
        a["dy"] -= sal * 30
        if entrada in ("quiebre", "glitch"):
            a["quiebre"] = max(a["quiebre"], sal)
        if entrada == "humo":
            a["humo"] = max(a["humo"], sal)
    return a


def dibujar_palabra(base, texto, nombre, tam, color, cx, cy, a, k=0, angulo=0.0, brillo_color=None, trazo=0,
                    color_trazo=(0, 0, 0, 255), sombra=True):
    """Una palabra animada (`a` = animar(...)), centrada en (cx, cy)."""
    if a["alfa"] <= 0.01:
        return
    tam = int(tam)
    visible = texto if a["letras"] is None else texto[:a["letras"]]
    if not visible:
        return
    x, y = cx + a["dx"], cy + a["dy"]
    if a["letras"] is not None and visible != texto:
        x -= (ancho(texto, nombre, tam) - ancho(visible, nombre, tam)) / 2
    ang = angulo + a["ang"]
    esc = a["escala"]
    if a["humo"] > 0.02:
        for j in range(1, 4):
            g = img_brillo(visible, nombre, tam, color, max(2, tam // 10))
            pegar(base, g, x, y - j * tam * 0.3 * a["humo"], a["alfa"] * 0.35 * a["humo"], esc * (1 + 0.15 * j * a["humo"]),
                  ang)
    if brillo_color is not None or a["brillo"] > 0.02:
        b = img_brillo(visible, nombre, tam, brillo_color or color, max(3, tam // 7))
        pegar(base, b, x, y, a["alfa"] * min(1.0, 0.55 + a["brillo"]), esc, ang)
    if sombra:
        s = img_texto(visible, nombre, tam, (0, 0, 0, 170))
        pegar(base, s, x + tam * 0.04, y + tam * 0.06, a["alfa"] * 0.8, esc, ang)
    im = img_texto(visible, nombre, tam, color, trazo, color_trazo)
    if a["glitch"] > 0.5:
        d = a["glitch"]
        pegar(base, img_texto(visible, nombre, tam, (255, 20, 90, 200)), x - d, y, a["alfa"] * 0.8, esc, ang)
        pegar(base, img_texto(visible, nombre, tam, (20, 240, 255, 200)), x + d, y + d * 0.2, a["alfa"] * 0.8, esc,
              ang)
    if a["revela"] < 0.999:
        corte = max(1, int(im.width * a["revela"]))
        parte = im.crop((0, 0, corte, im.height))
        pegar(base, parte, x - (im.width - corte) / 2 * esc, y, a["alfa"], esc, ang)
        return
    if a["quiebre"] > 0.02:
        n = 6
        alto = im.height / n
        for j in range(n):
            tira = im.crop((0, int(j * alto), im.width, int((j + 1) * alto) + 1))
            corre = (azar(k * 7 + j, 3) - 0.5) * tam * 2.4 * a["quiebre"]
            sube = (azar(j, k + 5) - 0.5) * tam * 0.7 * a["quiebre"]
            pegar(base, tira, x + corre, y - im.height / 2 * esc + (j + 0.5) * alto * esc + sube, a["alfa"], esc, ang)
        return
    pegar(base, im, x, y, a["alfa"], esc, ang)
