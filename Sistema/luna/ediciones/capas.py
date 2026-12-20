"""Capas de fondo y efectos finales de los edits. Casi todas nacen del disco o chocan con él (grietas desde su borde,
lluvia que salpica en su orilla, ondas, rayos de detrás, ecualizador alrededor, eclipse, palabras que se traga).

Cada capa: f(ctx, base, draw, t) con draw = ImageDraw.Draw(base, "RGBA") (mezcla con transparencia).
"""
import functools
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .motor import CX, CY, H, RD, W, azar, con_a, energia, img_texto, mezcla, pegar


# ------------------------------------------------------------------ fondo base (una vez por canción)

def fondo_base(pal, papel=False, semilla=0):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - CX) / W) ** 2 + ((yy - CY) / H) ** 2) * 1.6
    d = np.clip(d, 0, 1)[..., None]
    c1 = np.array(pal["fondo2"][:3], np.float32)
    c2 = np.array(pal["fondo1"][:3], np.float32)
    img = c1 * (1 - d) + c2 * d
    rng = np.random.default_rng(semilla)
    if papel:
        fibra = rng.normal(0, 1, (H // 4, W // 4)).astype(np.float32)
        fibra = np.array(Image.fromarray(((fibra * 20) + 128).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC),
                         np.float32)
        img += ((fibra - 128) * 0.25)[..., None]
        manchas = np.array(Image.fromarray((rng.random((9, 16)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC),
                           np.float32) / 255
        img *= (0.92 + 0.08 * manchas)[..., None]
    vin = 1 - 0.55 * np.clip(d[..., 0] - 0.35, 0, 1) ** 1.3
    img *= vin[..., None]
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


@functools.lru_cache(maxsize=8)
def _niebla(semilla, escala):
    rng = np.random.default_rng(semilla)
    n = (rng.random((int(14 * escala), int(24 * escala))) * 255).astype(np.uint8)
    im = Image.fromarray(n).resize((W + 600, H + 400), Image.BICUBIC).filter(ImageFilter.GaussianBlur(40))
    a = np.array(im, np.float32)
    a = np.clip((a - a.mean()) * 2.2 + 70, 0, 255)
    return Image.fromarray(a.astype(np.uint8), "L")


@functools.lru_cache(maxsize=4)
def _ruido(k):
    rng = np.random.default_rng(1000 + k)
    return Image.fromarray(rng.integers(0, 255, (H, W), dtype=np.uint8), "L")


@functools.lru_cache(maxsize=4)
def _lineas_tv():
    a = np.ones((H, W), np.uint8) * 255
    a[::3, :] = 175
    return Image.fromarray(a, "L").convert("RGB")


# ------------------------------------------------------------------ capas

def halo(ctx, base, draw, t):
    """Aro de luz en el borde del disco que se enciende con cada golpe (el disco "suena" con el edit)."""
    e = energia(ctx.ev, t)
    c = ctx.pal["acento"]
    for j in range(7):
        r = RD + 6 + j * 5 + e * 14
        draw.ellipse((CX - r, CY - r, CX + r, CY + r), outline=con_a(c, (0.30 - j * 0.04) * (0.45 + e)),
                     width=4)


def grietas(ctx, base, draw, t):
    """Cada línea agrieta la pantalla desde el borde del disco; las grietas se quedan y se apagan despacio."""
    for k, ln in enumerate(ctx.lineas):
        if ln.t0 > t:
            break
        edad = t - ln.t0
        if edad > 30:
            continue
        crece = min(1.0, edad / 0.14)
        alfa = max(0.15, 1 - edad / 30)
        for g in range(3):
            s = k * 7 + g
            ang = azar(s, 1) * math.tau
            largo = (250 + 450 * azar(s, 2)) * crece
            x, y = CX + math.cos(ang) * (RD + 4), CY + math.sin(ang) * (RD + 4)
            pts = [(x, y)]
            for j in range(1, 8):
                d = largo * j / 7
                desv = (azar(s, j, 3) - 0.5) * 0.5
                pts.append((CX + math.cos(ang + desv * 0.25) * (RD + 4 + d) + (azar(s, j) - 0.5) * 18,
                            CY + math.sin(ang + desv * 0.25) * (RD + 4 + d) + (azar(s, j, 9) - 0.5) * 18))
            draw.line(pts, fill=con_a(ctx.pal["texto"], 0.75 * alfa), width=2)
            if len(pts) > 4:
                bx, by = pts[3]
                a2 = ang + (0.6 if azar(s, 5) > 0.5 else -0.6)
                draw.line([(bx, by), (bx + math.cos(a2) * largo * 0.3, by + math.sin(a2) * largo * 0.3)],
                          fill=con_a(ctx.pal["texto"], 0.5 * alfa), width=1)
        if edad < 0.25:
            draw.ellipse((CX - RD - 30, CY - RD - 30, CX + RD + 30, CY + RD + 30),
                         outline=con_a(ctx.pal["acento"], 0.8 * (1 - edad / 0.25)), width=6)


def velocidad(ctx, base, draw, t):
    """Líneas de velocidad de anime que salen del disco hacia las orillas."""
    e = energia(ctx.ev, t)
    n = 70
    cuadro = int(t * 12)
    for k in range(n):
        ang = azar(k, cuadro % 3) * math.tau
        r0 = RD + 60 + azar(k, 2) * 260
        largo = (120 + azar(k, cuadro) * 700) * (0.4 + e)
        a = (0.1 + 0.35 * min(1.0, e)) * azar(k, cuadro, 5)
        draw.line([(CX + math.cos(ang) * r0, CY + math.sin(ang) * r0),
                   (CX + math.cos(ang) * (r0 + largo), CY + math.sin(ang) * (r0 + largo))],
                  fill=con_a(ctx.pal["texto"], a), width=1 + int(azar(k, 7) * 3))


def chispas(ctx, base, draw, t):
    """Brasas que suben y parpadean."""
    for k in range(90):
        vel = 40 + 90 * azar(k, 1)
        x = azar(k, 2) * W + math.sin(t * (0.5 + azar(k, 3)) + k) * 40
        y = H + 20 - (t * vel + azar(k, 4) * H * 2) % (H + 60)
        r = 1.5 + 3 * azar(k, 5)
        brilla = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(t * 7 + k * 1.7))
        c = mezcla(ctx.pal["acento"], ctx.pal.get("segundo", (255, 220, 120)), azar(k, 6))
        draw.ellipse((x - r * 2.5, y - r * 2.5, x + r * 2.5, y + r * 2.5), fill=con_a(c, 0.12 * brilla))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(c, 0.85 * brilla))


def humo(ctx, base, draw, t):
    """Niebla que se arrastra (dos capas a distinta velocidad)."""
    c = ctx.pal.get("humo", mezcla(ctx.pal["fondo2"], ctx.pal["texto"], 0.35))
    for j, (vel, a) in enumerate([(18, 0.55), (-11, 0.4)]):
        m = _niebla(7 + j + ctx.var, 1.0 + j * 0.6)
        x = int((t * vel) % 600)
        y = int(200 + math.sin(t * 0.1 + j) * 150)
        corte = m.crop((x, y, x + W, y + H)).point(lambda v, a=a: int(v * a))
        base.paste(Image.new("RGB", (W, H), c[:3]), (0, 0), corte)


def lluvia(ctx, base, draw, t):
    """Lluvia que choca con el disco y salpica en su orilla."""
    c = mezcla(ctx.pal["texto"], ctx.pal["fondo2"], 0.35)
    for k in range(160):
        x = azar(k, 1) * W
        vel = 900 + 500 * azar(k, 2)
        largo = 20 + 30 * azar(k, 3)
        y = (t * vel + azar(k, 4) * H * 3) % (H + 200) - 100
        tope = H + 100
        if abs(x - CX) < RD:
            tope = CY - math.sqrt(RD * RD - (x - CX) ** 2)
            if y > tope:
                fase = (y - tope) / vel
                if fase < 0.18:
                    r = 4 + fase * 60
                    draw.ellipse((x - r, tope - r * 0.35, x + r, tope + r * 0.35),
                                 outline=con_a(c, 0.6 * (1 - fase / 0.18)), width=1)
                continue
        draw.line([(x, y), (x - 4, y + largo)], fill=con_a(c, 0.35), width=1)


def ceniza(ctx, base, draw, t):
    for k in range(120):
        x = (azar(k, 1) * W + math.sin(t * 0.4 + k) * 60 + t * 10) % W
        y = (t * (20 + 40 * azar(k, 2)) + azar(k, 3) * H) % H
        r = 1 + 2.5 * azar(k, 4)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(ctx.pal["texto"], 0.25 + 0.4 * azar(k, 5)))


def ondas(ctx, base, draw, t):
    """Ondas que salen del disco con cada línea."""
    for ln in ctx.lineas:
        if ln.t0 > t:
            break
        edad = t - ln.t0
        if edad > 2.4:
            continue
        for j in range(3):
            e = edad - j * 0.18
            if e < 0:
                continue
            r = RD + e * 520
            a = max(0.0, 1 - e / 2.2)
            draw.ellipse((CX - r, CY - r, CX + r, CY + r), outline=con_a(ctx.pal["acento"], 0.55 * a),
                         width=max(1, int(6 * a)))


def rayos(ctx, base, draw, t):
    """Rayos de luz desde detrás del disco que giran despacio y laten con la letra."""
    e = energia(ctx.ev, t)
    n = 16
    giro = t * 0.06 * ctx.signo
    for k in range(n):
        a0 = giro + k * math.tau / n
        a1 = a0 + math.tau / n * 0.42
        lejos = 1600
        draw.polygon([(CX, CY), (CX + math.cos(a0) * lejos, CY + math.sin(a0) * lejos),
                      (CX + math.cos(a1) * lejos, CY + math.sin(a1) * lejos)],
                     fill=con_a(ctx.pal["acento"], 0.05 + 0.06 * e))


def estatica(ctx, base, draw, t):
    """Ruido de televisión, barra que rueda y renglones."""
    r = _ruido(int(t * 24) % 4)
    base.paste(Image.new("RGB", (W, H), ctx.pal["texto"][:3]), (0, 0), r.point(lambda v: int(v * 0.07)))
    y = int((t * 220) % (H + 200)) - 100
    draw.rectangle((0, y, W, y + 60), fill=con_a(ctx.pal["texto"], 0.05))


def barras(ctx, base, draw, t):
    """Ecualizador en aro alrededor del disco, movido por la letra."""
    e = energia(ctx.ev, t, 0.25)
    n = 96
    for k in range(n):
        ang = k * math.tau / n + t * 0.05
        h = 14 + (40 + 160 * e) * (0.3 + 0.7 * abs(math.sin(t * (2 + azar(k, 1) * 5) + k)))
        r0 = RD + 24
        c = mezcla(ctx.pal["acento"], ctx.pal.get("segundo", ctx.pal["texto"]), k / n)
        draw.line([(CX + math.cos(ang) * r0, CY + math.sin(ang) * r0),
                   (CX + math.cos(ang) * (r0 + h), CY + math.sin(ang) * (r0 + h))], fill=con_a(c, 0.8), width=7)


def bokeh(ctx, base, draw, t):
    for k in range(26):
        x = (azar(k, 1) * W + t * (8 + 20 * azar(k, 2))) % (W + 200) - 100
        y = azar(k, 3) * H + math.sin(t * 0.3 + k) * 30
        r = 20 + 60 * azar(k, 4)
        c = mezcla(ctx.pal["acento"], ctx.pal.get("segundo", ctx.pal["texto"]), azar(k, 5))
        a = 0.03 + 0.04 * (0.5 + 0.5 * math.sin(t + k))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(c, a))


def estrellas(ctx, base, draw, t):
    for k in range(220):
        x, y = azar(k, 1) * W, azar(k, 2) * H
        tw = 0.5 + 0.5 * math.sin(t * (1 + 3 * azar(k, 3)) + k)
        r = 0.6 + 1.6 * azar(k, 4)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(ctx.pal["texto"], 0.2 + 0.7 * tw))
    f = (t % 9) / 9
    if f < 0.12:
        x0, y0 = 1500 - f * 6000, 80 + f * 1500
        draw.line([(x0, y0), (x0 + 160, y0 - 40)], fill=con_a(ctx.pal["texto"], 0.8 * (1 - f / 0.12)), width=2)


def eclipse(ctx, base, draw, t):
    """Corona de eclipse alrededor del disco (el disco es la luna negra)."""
    e = energia(ctx.ev, t)
    for j in range(16, 0, -1):
        r = RD + j * 9 + e * 10
        draw.ellipse((CX - r, CY - r, CX + r, CY + r),
                     fill=con_a(mezcla(ctx.pal["acento"], (255, 255, 255), 1 - j / 16), 0.035 + 0.01 * e))
    for k in range(40):
        ang = azar(k, 1) * math.tau + t * 0.02
        largo = 60 + 200 * azar(k, 2) * (0.7 + 0.5 * math.sin(t * 0.7 + k))
        draw.line([(CX + math.cos(ang) * RD, CY + math.sin(ang) * RD),
                   (CX + math.cos(ang) * (RD + largo), CY + math.sin(ang) * (RD + largo))],
                  fill=con_a(ctx.pal["acento"], 0.18), width=2)


@functools.lru_cache(maxsize=4)
def _edificios(semilla):
    sal, x = [], 0
    while x < W:
        w = 50 + int(azar(semilla, x, 1) * 120)
        h = 120 + int(azar(semilla, x, 2) * 330)
        sal.append((x, w, h))
        x += w + 4
    return sal


def ciudad(ctx, base, draw, t):
    """Siluetas de edificios abajo con ventanas que se prenden y apagan."""
    c = mezcla(ctx.pal["fondo1"], (0, 0, 0), 0.5)
    for x, w, h in _edificios(ctx.var):
        draw.rectangle((x, H - h, x + w, H), fill=c)
        for wy in range(H - h + 14, H - 10, 26):
            for wx in range(x + 8, x + w - 10, 20):
                if azar(wx, wy, int(t / 3) + wx % 7) > 0.72:
                    draw.rectangle((wx, wy, wx + 8, wy + 12), fill=con_a(ctx.pal["acento"], 0.55))


def sangre(ctx, base, draw, t):
    """Escurrimientos desde arriba."""
    c = ctx.pal["acento"]
    for k in range(26):
        x = 40 + azar(k, 1) * (W - 80)
        largo = (t * (6 + 14 * azar(k, 2)) + azar(k, 3) * 300) % 700
        w = 4 + 10 * azar(k, 4)
        draw.rectangle((x - w / 2, 0, x + w / 2, largo), fill=con_a(c, 0.75))
        draw.ellipse((x - w * 0.8, largo - w * 0.8, x + w * 0.8, largo + w * 0.8), fill=con_a(c, 0.75))


def _hoja(draw, x, y, tam, ang, c):
    pts = []
    for j in range(12):
        a = j / 12 * math.tau
        rx, ry = math.cos(a) * tam, math.sin(a) * tam * 0.38 * (1 + 0.3 * math.cos(a))
        pts.append((x + rx * math.cos(ang) - ry * math.sin(ang), y + rx * math.sin(ang) + ry * math.cos(ang)))
    draw.polygon(pts, fill=c)


def hojas(ctx, base, draw, t):
    for k in range(34):
        x = (azar(k, 1) * W + math.sin(t * 0.7 + k) * 80) % W
        y = (t * (40 + 50 * azar(k, 2)) + azar(k, 3) * H) % (H + 80) - 40
        c = mezcla(ctx.pal["acento"], ctx.pal.get("segundo", ctx.pal["texto"]), azar(k, 4))
        _hoja(draw, x, y, 10 + 16 * azar(k, 5), t * (0.8 + azar(k, 6)) + k, con_a(c, 0.7))


def petalos(ctx, base, draw, t):
    for k in range(40):
        x = (azar(k, 1) * W + math.sin(t * 0.9 + k) * 50 + t * 25) % W
        y = (t * (50 + 60 * azar(k, 2)) + azar(k, 3) * H) % (H + 80) - 40
        c = mezcla(ctx.pal["acento"], (255, 255, 255), azar(k, 4) * 0.35)
        _hoja(draw, x, y, 6 + 8 * azar(k, 5), t * 2 + k, con_a(c, 0.8))


def notas(ctx, base, draw, t):
    for k in range(16):
        x = azar(k, 1) * W + math.sin(t + k) * 30
        y = H - (t * (35 + 40 * azar(k, 2)) + azar(k, 3) * H) % (H + 100)
        g = "♪♫♬♩"[k % 4]
        pegar(base, img_texto(g, "simbolos", 30 + int(30 * azar(k, 4)), con_a(ctx.pal.get("segundo", ctx.pal["acento"]),
                                                                               0.6)), x, y)


def semitono(ctx, base, draw, t):
    e = energia(ctx.ev, t)
    paso = 30
    for y in range(paso // 2, H, paso):
        for x in range(paso // 2, W, paso):
            d = math.hypot(x - CX, y - CY)
            if d < RD:
                continue
            r = paso * 0.42 * max(0.0, 1 - (d - RD) / 750) * (0.55 + 0.45 * e)
            if r > 0.8:
                draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(ctx.pal["acento"], 0.22))


def rejilla(ctx, base, draw, t):
    """Rejilla synthwave que corre hacia el horizonte; el disco es el sol."""
    hz = CY + 120
    c = ctx.pal["acento"]
    for k in range(-18, 19):
        draw.line([(CX + k * 40, hz), (CX + k * 260, H)], fill=con_a(c, 0.45), width=2)
    f = (t * 0.9) % 1
    for j in range(12):
        z = (j + f) / 12
        y = hz + (H - hz) * z ** 2.2
        draw.line([(0, y), (W, y)], fill=con_a(c, 0.15 + 0.5 * z), width=2)
    for j in range(6):
        r = RD + 40 + j * 22
        draw.ellipse((CX - r, CY - r, CX + r, CY + r), outline=con_a(ctx.pal.get("segundo", c), 0.12), width=6)


def fuego(ctx, base, draw, t):
    """Lengua de fuego abajo y brasas."""
    for k in range(140):
        x = azar(k, 1) * W
        vida = (t * (0.7 + azar(k, 2)) + azar(k, 3)) % 1
        y = H + 20 - vida * (260 + 260 * azar(k, 4))
        r = (30 + 40 * azar(k, 5)) * (1 - vida)
        c = mezcla(ctx.pal.get("segundo", (255, 210, 60)), ctx.pal["acento"], vida)
        draw.ellipse((x - r, y - r * 1.4, x + r, y + r * 1.4), fill=con_a(c, 0.18 * (1 - vida)))
    chispas(ctx, base, draw, t)


def billetes(ctx, base, draw, t):
    c = ctx.pal["acento"]
    for k in range(30):
        x = (azar(k, 1) * W + math.sin(t + k) * 60) % W
        y = (t * (90 + 70 * azar(k, 2)) + azar(k, 3) * H) % (H + 100) - 50
        ang = t * 1.5 + k
        w, h = 70, 32
        pts = [(x + math.cos(ang) * dx * w / 2 * math.cos(t * 3 + k) - math.sin(ang) * dy * h / 2,
                y + math.sin(ang) * dx * w / 2 + math.cos(ang) * dy * h / 2) for dx, dy in ((-1, -1), (1, -1), (1, 1),
                                                                                         (-1, 1))]
        draw.polygon(pts, fill=con_a(c, 0.55), outline=con_a(ctx.pal["texto"], 0.4))


def carretera(ctx, base, draw, t):
    hz = CY + 60
    draw.polygon([(CX - 60, hz), (CX + 60, hz), (W + 400, H), (-400, H)], fill=con_a((0, 0, 0), 0.35))
    f = (t * 2.2) % 1
    for j in range(10):
        z0, z1 = (j + f) / 10, (j + f + 0.4) / 10
        y0, y1 = hz + (H - hz) * z0 ** 2, hz + (H - hz) * z1 ** 2
        w0, w1 = 3 + 20 * z0 ** 2, 3 + 20 * z1 ** 2
        draw.polygon([(CX - w0, y0), (CX + w0, y0), (CX + w1, y1), (CX - w1, y1)], fill=con_a(ctx.pal["acento"], 0.8))
    for lado in (-1, 1):
        draw.line([(CX + lado * 60, hz), (CX + lado * 1300, H)], fill=con_a(ctx.pal["texto"], 0.4), width=3)


def nubes(ctx, base, draw, t):
    m = _niebla(31 + ctx.var, 0.7)
    x = int((t * 25) % 600)
    corte = m.crop((x, 100, x + W, 100 + H)).point(lambda v: int(max(0, v - 60) * 1.4))
    base.paste(Image.new("RGB", (W, H), (255, 255, 255)), (0, 0), corte)


def mariposas(ctx, base, draw, t):
    for k in range(14):
        x = (azar(k, 1) * W + t * (30 + 40 * azar(k, 2))) % (W + 100) - 50
        y = azar(k, 3) * H + math.sin(t * 1.3 + k) * 60
        ab = abs(math.sin(t * 9 + k))
        tam = 16 + 14 * azar(k, 4)
        c = mezcla(ctx.pal["acento"], ctx.pal.get("segundo", ctx.pal["texto"]), azar(k, 5))
        for s in (-1, 1):
            draw.polygon([(x, y), (x + s * tam * ab, y - tam), (x + s * tam * 0.9 * ab, y + tam * 0.6)],
                         fill=con_a(c, 0.8))
        draw.line([(x, y - tam * 0.5), (x, y + tam * 0.5)], fill=con_a((20, 20, 20), 0.9), width=2)


def codigo(ctx, base, draw, t):
    """Caracteres que caen en columnas, como pantallas."""
    glifos = "01アイウエオカキクケコ愛探眼影ΣΔ#$%&<>/\\"
    for col in range(0, W, 46):
        vel = 120 + 200 * azar(col, 1)
        cab = (t * vel + azar(col, 2) * H) % (H + 400)
        for j in range(14):
            y = cab - j * 34
            if 0 <= y <= H:
                g = glifos[int(azar(col, j, int(t * 6)) * len(glifos))]
                a = 0.75 if j == 0 else 0.35 * (1 - j / 14)
                pegar(base, img_texto(g, "msgothic", 28, con_a(ctx.pal["acento"] if j else ctx.pal["texto"], a)), col + 20,
                      y)


def polvo(ctx, base, draw, t):
    for k in range(70):
        x = (azar(k, 1) * W + math.sin(t * 0.3 + k) * 40) % W
        y = H - (t * (8 + 20 * azar(k, 2)) + azar(k, 3) * H) % H
        r = 1 + 2 * azar(k, 4)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=con_a(ctx.pal["texto"], 0.2 + 0.35 * azar(k, 5)))


def gotas(ctx, base, draw, t):
    """Gotas que caen una a una y hacen ondas al tocar el fondo (gota a gota)."""
    c = ctx.pal["texto"]
    piso = H - 70
    for k in range(10):
        ciclo = 2.6 + 2.0 * azar(k, 1)
        f = ((t + azar(k, 2) * ciclo) % ciclo) / ciclo
        x = 120 + azar(k, 3, int((t + azar(k, 2) * ciclo) / ciclo)) * (W - 240)
        if abs(x - CX) < RD + 40:
            x += (RD + 80) * (1 if x > CX else -1)
        caida = 0.35
        if f < caida:
            y = -20 + (piso + 20) * (f / caida) ** 2
            draw.ellipse((x - 4, y - 8, x + 4, y + 8), fill=con_a(c, 0.75))
        else:
            e = (f - caida) / (1 - caida)
            for j in range(3):
                r = (e - j * 0.08) * 220
                if r > 0:
                    draw.ellipse((x - r, piso - r * 0.18, x + r, piso + r * 0.18), outline=con_a(c, 0.5 * (1 - e)),
                                 width=2)


def pastillas(ctx, base, draw, t):
    for k in range(18):
        x = azar(k, 1) * W
        y = (t * (60 + 50 * azar(k, 2)) + azar(k, 3) * H) % (H + 100) - 50
        ang = t * (0.5 + azar(k, 4)) + k
        largo, r = 26, 10
        dx, dy = math.cos(ang) * largo, math.sin(ang) * largo
        draw.line([(x - dx, y - dy), (x, y)], fill=con_a(ctx.pal["texto"], 0.7), width=r * 2)
        draw.line([(x, y), (x + dx, y + dy)], fill=con_a(ctx.pal["acento"], 0.7), width=r * 2)


def cine(ctx, base, draw, t):
    """Cinta de película: perforaciones a los lados, parpadeo y rayones."""
    for lado in (0, W - 70):
        draw.rectangle((lado, 0, lado + 70, H), fill=(8, 8, 8))
        corre = (t * 240) % 60
        for y in range(-60, H + 60, 60):
            draw.rounded_rectangle((lado + 20, y + corre, lado + 50, y + corre + 34), 5, fill=(225, 220, 205))
    draw.rectangle((0, 0, W, H), fill=con_a((255, 240, 210), 0.03 * azar(int(t * 24), 1)))
    for k in range(3):
        if azar(int(t * 12), k) > 0.6:
            x = azar(int(t * 12), k, 2) * W
            draw.line([(x, 0), (x + 3, H)], fill=con_a((255, 255, 255), 0.25), width=1)


def relampago(ctx, base, draw, t):
    for ln in ctx.lineas:
        if ln.t0 > t:
            break
        edad = t - ln.t0
        if edad < 0.22 and ln.i % 2 == 0:
            x = 200 + azar(ln.i, 1) * (W - 400)
            pts, y = [(x, 0)], 0
            while y < H:
                y += 60 + azar(ln.i, y) * 80
                x += (azar(ln.i, y, 2) - 0.5) * 140
                pts.append((x, y))
            a = 1 - edad / 0.22
            draw.line(pts, fill=con_a((255, 255, 255), 0.9 * a), width=4)
            draw.line(pts, fill=con_a(ctx.pal["acento"], 0.4 * a), width=14)
            draw.rectangle((0, 0, W, H), fill=con_a((255, 255, 255), 0.12 * a))


def papel(ctx, base, draw, t):
    """Renglones de cuaderno con margen (el fondo base ya trae la textura)."""
    for y in range(180, H - 60, 75):
        draw.line([(40, y + 26), (W - 40, y + 26)], fill=con_a(ctx.pal["acento"], 0.18), width=1)
    draw.line([(44, 0), (44, H)], fill=con_a((200, 40, 40), 0.35), width=2)


def tv(ctx, base, draw, t):
    """Renglones de pantalla vieja."""
    base.paste(ImageChops.multiply(base, _lineas_tv()))


@functools.lru_cache(maxsize=32)
def _portada_edit(titulo, artista):
    """Portada ya guardada. Si no está, el collage no inventa otra imagen."""
    try:
        from pathlib import Path
        from luna import genero
        datos = genero._leer_catalogo()
        info = datos.get(genero._clave_catalogo(titulo, artista)) or {}
        ruta = info.get("portada") or ""
        if ruta and Path(ruta).is_file():
            return Image.open(ruta).convert("RGB")
    except Exception:  # noqa: BLE001 - sin portada el edit sigue
        return None
    return None


def collage(ctx, base, draw, t):
    """Recortes de la portada alrededor del disco, sin tapar el centro."""
    arte = _portada_edit(ctx.titulo, ctx.artista)
    if arte is None:
        return
    lado = min(arte.size)
    recortes = (
        (0, 0, lado // 2, lado // 2, 70, 80, 280, 220, -8),
        (lado // 2, 0, lado, lado // 2, W - 360, 90, 260, 200, 7),
        (0, lado // 2, lado // 2, lado, 80, H - 320, 250, 210, 5),
        (lado // 2, lado // 2, lado, lado, W - 340, H - 310, 270, 210, -6),
        (lado // 4, lado // 4, 3 * lado // 4, 3 * lado // 4, 40, CY - 90, 180, 180, 3),
        (lado // 3, 0, lado, lado // 2, W - 220, CY - 40, 170, 190, -4),
    )
    pulso = 0.55 + 0.25 * energia(ctx.ev, t)
    for x0, y0, x1, y1, px, py, pw, ph, ang in recortes:
        trozo = arte.crop((x0, y0, x1, y1)).resize((pw, ph), Image.BICUBIC).convert("RGBA")
        trozo.putalpha(int(255 * pulso))
        trozo = trozo.rotate(ang, expand=True, resample=Image.BICUBIC)
        base.paste(trozo, (int(px), int(py)), trozo)


CAPAS = {f.__name__: f for f in (halo, grietas, velocidad, chispas, humo, lluvia, ceniza, ondas, rayos, estatica,
                                 barras, bokeh, estrellas, eclipse, ciudad, sangre, hojas, petalos, notas, semitono,
                                 rejilla, fuego, billetes, carretera, nubes, mariposas, codigo, polvo, gotas,
                                 pastillas, cine, relampago, papel, tv, collage)}


# ------------------------------------------------------------------ efectos finales

def post(ctx, img, t, efectos):
    e = energia(ctx.ev, t, 0.12)
    if "sacudida" in efectos and e > 0.25:
        d = int(min(18, e * 12))
        dx, dy = int((azar(int(t * 60), 1) - 0.5) * 2 * d), int((azar(int(t * 60), 2) - 0.5) * 2 * d)
        img = ImageChops.offset(img, dx, dy)
    if "aberracion" in efectos and e > 0.3:
        d = int(min(14, e * 10))
        r, g, b = img.split()
        img = Image.merge("RGB", (ImageChops.offset(r, d, 0), g, ImageChops.offset(b, -d, 0)))
    if "flash" in efectos:
        for ln in ctx.lineas:
            if ln.t0 > t:
                break
            edad = t - ln.t0
            if edad < 0.12:
                img = Image.blend(img, Image.new("RGB", (W, H), ctx.pal.get("flash", (255, 255, 255))[:3]),
                                  0.4 * (1 - edad / 0.12))
    if "grano" in efectos:
        img = Image.blend(img, _ruido(int(t * 24) % 4).convert("RGB"), 0.045)
    if "franjas" in efectos:
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, W, 64), fill=(0, 0, 0))
        d.rectangle((0, H - 64, W, H), fill=(0, 0, 0))
    return img
