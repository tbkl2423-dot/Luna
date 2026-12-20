"""Dónde y cómo se acomoda la letra, siempre alrededor del disco de Norbanner (centro, radio 300).

Cada composición recibe el contexto del edit (ctx), el cuadro y el segundo, y dibuja la línea que suena.
"""
import math

from .motor import (ABAJO, ARRIBA, CX, CY, DER, H, IZQ, RD, W, ancho, animar, azar, dibujar_palabra, img_texto,
                    pegar, suave)


def visibles(ctx, t, antes=0.05):
    return [ln for ln in ctx.lineas if ln.t0 - antes <= t < ln.t1]


def salida(ln, t, dura=0.3):
    return max(0.0, min(1.0, (t - (ln.t1 - dura)) / dura))


def texto_de(ctx, tk):
    return tk.texto.upper() if ctx.mayus else tk.texto


def acomodar(ctx, toks, caja, maximo=130, interlinea=1.12, nombre=None):
    """Tamaño más grande al que caben los pedazos en `caja` y el centro de cada uno."""
    nombre = nombre or ctx.fuente
    x0, y0, cw, ch = caja
    textos = [texto_de(ctx, tk) for tk in toks]
    if not textos:
        return 0, []
    anchos = [ancho(s, nombre) for s in textos]
    esp = ancho("n", nombre) * 0.7
    juntos = [tk.junto for tk in toks]
    mejor = (0, None)
    for filas in range(1, min(7, len(textos)) + 1):
        total = sum(anchos) + esp * sum(1 for j in juntos[1:] if not j)
        meta = total / filas
        partes, largo = [[]], 0.0
        for k, w in enumerate(anchos):
            sep = 0 if (not partes[-1] or juntos[k]) else esp
            if partes[-1] and not juntos[k] and largo + sep + w / 2 > meta and len(partes) < filas:
                partes.append([])
                largo, sep = 0.0, 0
            largo += sep + w
            partes[-1].append(k)
        def fila_w(f):
            return sum(anchos[k] for k in f) + esp * sum(1 for k in f[1:] if not juntos[k])
        mas = max(fila_w(f) for f in partes)
        tam = min(cw * 0.94 / mas * 100, ch * 0.94 / (len(partes) * interlinea), maximo)
        if tam > mejor[0]:
            mejor = (tam, partes)
    tam, partes = mejor
    alto = tam * interlinea
    y = y0 + ch / 2 - alto * len(partes) / 2 + alto / 2
    pos = [None] * len(textos)
    for f in partes:
        fw = (sum(anchos[k] for k in f) + esp * sum(1 for k in f[1:] if not juntos[k])) * tam / 100
        x = x0 + cw / 2 - fw / 2
        for j, k in enumerate(f):
            if j and not juntos[k]:
                x += esp * tam / 100
            w = anchos[k] * tam / 100
            pos[k] = (x + w / 2, y)
            x += w
        y += alto
    return tam, pos


def color_de(ctx, tk):
    return ctx.pal["acento"] if tk.clave else ctx.pal["texto"]


def palabra(ctx, base, ln, k, tk, x, y, tam, t, angulo=0.0, entrada=None, escala_clave=1.18):
    edad = t - tk.t
    if edad < 0:
        return
    a = animar(entrada or ctx.entrada, edad, k + ln.i * 13, salida(ln, t))
    if tk.clave:
        tam *= escala_clave
    brillo = ctx.pal.get("brillo") if tk.clave else None
    dibujar_palabra(base, texto_de(ctx, tk), ctx.fuente, tam, color_de(ctx, tk), x, y, a, k, angulo, brillo,
                    ctx.trazo, ctx.pal.get("trazo", (0, 0, 0, 255)), ctx.sombra)


# ------------------------------------------------------------------ composiciones

def lados(ctx, base, t):
    """Una línea en la columna izquierda y la siguiente en la derecha."""
    for ln in visibles(ctx, t):
        caja = IZQ if ln.i % 2 == 0 else DER
        tam, pos = acomodar(ctx, ln.tokens, caja, ctx.maximo)
        for k, (tk, p) in enumerate(zip(ln.tokens, pos)):
            palabra(ctx, base, ln, k, tk, p[0], p[1], tam, t)


def arriba_abajo(ctx, base, t):
    """Arriba y abajo del disco, a todo lo ancho."""
    for ln in visibles(ctx, t):
        caja = ARRIBA if ln.i % 2 == 0 else ABAJO
        tam, pos = acomodar(ctx, ln.tokens, caja, ctx.maximo)
        for k, (tk, p) in enumerate(zip(ln.tokens, pos)):
            palabra(ctx, base, ln, k, tk, p[0], p[1], tam, t)


def orbita(ctx, base, t):
    """Las palabras dan vueltas alrededor del disco, sobre un aro."""
    radio = RD + 105 + ctx.var * 6
    centros = [-90, 90, 0, 180]
    for ln in visibles(ctx, t):
        textos = [texto_de(ctx, tk) for tk in ln.tokens]
        anchos = [ancho(s, ctx.fuente) for s in textos]
        esp = ancho("n", ctx.fuente) * 0.6
        total = sum(anchos) + esp * (len(anchos) - 1)
        arco = math.radians(150) * radio
        tam = min(ctx.maximo, arco / total * 100, 92)
        centro = centros[ln.i % 4] + t * 4.0 * ctx.signo
        abajo = 90 < (centro % 360) < 270
        largo = total * tam / 100
        s = -largo / 2
        orden = list(enumerate(ln.tokens))
        for k, tk in orden:
            w = anchos[k] * tam / 100
            pos = s + w / 2
            s += w + esp * tam / 100
            th = centro + math.degrees(pos / radio) * (-1 if abajo else 1)
            r = math.radians(th)
            x, y = CX + radio * math.sin(r), CY - radio * math.cos(r)
            ang = -th + (180 if abajo else 0)
            palabra(ctx, base, ln, k, tk, x, y, tam, t, angulo=ang)


def partir(s, nombre):
    """Parte `s` en dos para ponerlo a los lados del disco: por espacio si hay, si no por letras, lo más parejo."""
    cortes = [i for i, c in enumerate(s) if c == " "] or list(range(1, len(s)))
    if not cortes:
        return s, ""
    i = min(cortes, key=lambda i: abs(ancho(s[:i].strip(), nombre) - ancho(s[i:].strip(), nombre)))
    return s[:i].strip(), s[i:].strip()


def alrededor(base, s, nombre, color, a, k, maximo=560, brillo=None, trazo=0, color_trazo=(0, 0, 0, 255),
              hueco=36):
    """`s` enorme partido a los dos lados del disco: el disco queda en medio de la palabra ("STR ● ONG")."""
    izq, der = partir(s, nombre)
    lado = CX - RD - hueco
    if not der:
        x = lado / 2 if k % 2 == 0 else W - lado / 2
        tam = min(maximo, (lado - 40) / max(1, ancho(izq, nombre)) * 100)
        dibujar_palabra(base, izq, nombre, tam, color, x, CY, a, k, 0.0, brillo, trazo, color_trazo)
        return
    tam = min(maximo, (lado - 40) / max(1, ancho(izq, nombre), ancho(der, nombre)) * 100)
    wi, wd = ancho(izq, nombre, tam), ancho(der, nombre, tam)
    dibujar_palabra(base, izq, nombre, tam, color, lado - wi / 2, CY, a, k, 0.0, brillo, trazo, color_trazo)
    dibujar_palabra(base, der, nombre, tam, color, W - lado + wd / 2, CY, a, k + 1, 0.0, brillo, trazo, color_trazo)


def gigante(ctx, base, t):
    """La palabra que suena enorme, partida a los dos lados del disco, y la línea chica arriba."""
    for ln in visibles(ctx, t):
        cantados = [k for k, tk in enumerate(ln.tokens) if tk.t <= t]
        if not cantados:
            continue
        k = cantados[-1]
        tk = ln.tokens[k]
        s = texto_de(ctx, tk)
        edad = t - tk.t
        a = animar(ctx.entrada, edad, k + ln.i * 13, salida(ln, t))
        alrededor(base, s, ctx.fuente, ctx.pal["acento"] if tk.clave or k % 3 == 2 else ctx.pal["texto"], a, k,
                  min(560, ctx.maximo * 3), ctx.pal.get("brillo"), ctx.trazo, ctx.pal.get("trazo", (0, 0, 0, 255)))
        tam2, pos = acomodar(ctx, ln.tokens, ARRIBA, 70)
        for j, (tj, p) in enumerate(zip(ln.tokens, pos)):
            if j != k:
                palabra(ctx, base, ln, j, tj, p[0], p[1], tam2, t, entrada="desenfoque")


def columnas(ctx, base, t):
    """Texto vertical en columnas a los lados (japonés de arriba abajo; latino girado)."""
    xs = [150, 300, 450, 1770, 1620, 1470]
    for ln in [x for x in ctx.lineas if x.t0 - 0.05 <= t < x.t1 + 6.0][-4:]:
        x = xs[ln.i % len(xs)]
        viejo = max(0.0, min(1.0, (t - ln.t1) / 6.0))
        alfa_resto = 1 - 0.75 * suave(viejo * 3) if t >= ln.t1 else 1.0
        cjk = all(not c.isascii() for c in ln.texto.replace(" ", "")[:3])
        if cjk:
            chars = [(tk, c) for tk in ln.tokens for c in texto_de(ctx, tk)]
            tam = min(ctx.maximo, 1000 / max(1, len(chars)))
            if ln is not ctx.lineas[-1] and t >= ln.t1:
                tam *= 0.8
            y = CY - tam * len(chars) / 2 + tam / 2
            for k, (tk, c) in enumerate(chars):
                edad = t - tk.t
                if edad >= 0:
                    a = animar(ctx.entrada, edad, k + ln.i * 13, 0.0)
                    a["alfa"] *= alfa_resto * (1 - viejo)
                    dibujar_palabra(base, c, ctx.fuente, tam, ctx.pal["acento"] if tk.clave else ctx.pal["texto"], x,
                                    y + k * tam, a, k, 0.0, ctx.pal.get("brillo") if tk.clave else None, sombra=True)
        else:
            textos = [texto_de(ctx, tk) for tk in ln.tokens]
            anchos = [ancho(s, ctx.fuente) for s in textos]
            esp = ancho("n", ctx.fuente) * 0.6
            total = sum(anchos) + esp * (len(anchos) - 1)
            tam = min(ctx.maximo, 980 / total * 100, 120)
            y = CY - total * tam / 200
            for k, tk in enumerate(ln.tokens):
                w = anchos[k] * tam / 100
                edad = t - tk.t
                if edad >= 0:
                    a = animar(ctx.entrada, edad, k + ln.i * 13, 0.0)
                    a["alfa"] *= alfa_resto * (1 - viejo)
                    dibujar_palabra(base, textos[k], ctx.fuente, tam, color_de(ctx, tk), x, y + w / 2, a, k, -90.0,
                                    ctx.pal.get("brillo") if tk.clave else None)
                y += w + esp * tam / 100


def carta(ctx, base, t):
    """Como carta escrita a mano: renglones que se acumulan en la página izquierda y luego en la derecha."""
    tam = ctx.maximo if ctx.maximo < 80 else 52
    alto = tam * 1.45
    por_pagina = int(IZQ[3] // alto)
    hechas = [ln for ln in ctx.lineas if ln.t0 - 0.05 <= t]
    if not hechas or t > hechas[-1].t1 + 8:
        return
    # renglones partidos al ancho de la página
    renglones = []
    for ln in hechas:
        fila, w = [], 0.0
        for k, tk in enumerate(ln.tokens):
            s = texto_de(ctx, tk)
            ww = ancho(s + " ", ctx.fuente, tam)
            if fila and w + ww > IZQ[2] - 30:
                renglones.append((ln, fila))
                fila, w = [], 0.0
            fila.append((k, tk))
            w += ww
        renglones.append((ln, fila))
    hoja = (len(renglones) - 1) // (por_pagina * 2)
    vista = renglones[hoja * por_pagina * 2:]
    for n, (ln, fila) in enumerate(vista):
        caja = IZQ if n < por_pagina else DER
        y = caja[1] + alto * (n % por_pagina) + alto / 2
        x = caja[0] + 20
        for k, tk in fila:
            s = texto_de(ctx, tk)
            w = ancho(s, ctx.fuente, tam)
            edad = t - tk.t
            if edad >= 0:
                a = animar(ctx.entrada, edad, k + ln.i * 13, 0.0)
                dibujar_palabra(base, s, ctx.fuente, tam, color_de(ctx, tk), x + w / 2, y, a, k, -1.5,
                                ctx.pal.get("brillo") if tk.clave else None, sombra=ctx.sombra)
            x += w + ancho(" ", ctx.fuente, tam)


def escalera(ctx, base, t):
    """Las palabras bajan en escalón por la columna de un lado."""
    for ln in visibles(ctx, t):
        caja = IZQ if ln.i % 2 == 0 else DER
        n = len(ln.tokens)
        filas = max(3, n)
        alto = caja[3] / filas
        paso = (caja[2] * 0.45) / max(1, filas - 1)
        for k, tk in enumerate(ln.tokens):
            s = texto_de(ctx, tk)
            tam = min(alto * 0.9, caja[2] * 0.6 / max(1, ancho(s, ctx.fuente)) * 100, ctx.maximo)
            w = ancho(s, ctx.fuente, tam)
            x = caja[0] + 10 + paso * k + w / 2 if ln.i % 2 == 0 else caja[0] + caja[2] - 10 - paso * k - w / 2
            y = caja[1] + (caja[3] - alto * n) / 2 + alto * (k + 0.5)
            palabra(ctx, base, ln, k, tk, x, y, tam, t)


def _lugares(semilla, n):
    """`n` lugares libres (fuera del disco y del borde) que no se encimen."""
    salida_, intento = [], 0
    while len(salida_) < n and intento < 400:
        intento += 1
        x = 120 + azar(semilla, intento, 1) * (W - 240)
        y = 90 + azar(semilla, intento, 2) * (H - 180)
        if math.hypot(x - CX, y - CY) < RD + 170:
            continue
        if any(abs(x - a) < 300 and abs(y - b) < 120 for a, b in salida_):
            continue
        salida_.append((x, y))
    while len(salida_) < n:
        salida_.append((200 + 100 * len(salida_), 100))
    return salida_


def dispersa(ctx, base, t):
    """Las palabras caen en lugares sueltos alrededor del disco, con tamaños y giros distintos."""
    for ln in visibles(ctx, t):
        lugares = _lugares(ln.i * 31 + ctx.var, len(ln.tokens))
        for k, (tk, (x, y)) in enumerate(zip(ln.tokens, lugares)):
            s = texto_de(ctx, tk)
            tam = min(ctx.maximo * (0.6 + 0.6 * azar(ln.i, k, 9)), 520 / max(1, ancho(s, ctx.fuente)) * 100)
            ang = (azar(ln.i, k, 4) - 0.5) * 24
            palabra(ctx, base, ln, k, tk, x, y, tam, t, angulo=ang)


def marquesina(ctx, base, t):
    """La línea corre como marquesina arriba (y la anterior abajo, al revés)."""
    vis = visibles(ctx, t)
    previa = [ln for ln in ctx.lineas if ln.t1 <= t][-1:]
    for ln, caja, dirx, alfa in [(v, ARRIBA, -1, 1.0) for v in vis] + [(p, ABAJO, 1, 0.55) for p in previa]:
        cantado = " ".join(texto_de(ctx, tk) for tk in ln.tokens if tk.t <= t) if caja is ARRIBA else \
            " ".join(texto_de(ctx, tk) for tk in ln.tokens)
        if not cantado:
            continue
        tam = min(ctx.maximo, caja[3] * 0.8)
        im = img_texto(cantado + "   ·   ", ctx.fuente, int(tam), ctx.pal["texto"] if alfa == 1 else ctx.pal["acento"])
        corre = (t - ln.t0) * 160 * dirx
        x = caja[0] + caja[2] / 2 + corre % im.width - im.width
        sal = salida(ln, t) if caja is ARRIBA else 0
        while x - im.width / 2 < W:
            pegar(base, im, x, caja[1] + caja[3] / 2, alfa * (1 - sal))
            x += im.width
    # la palabra que suena, grande al lado del disco
    for ln in vis:
        cantados = [k for k, tk in enumerate(ln.tokens) if tk.t <= t]
        if cantados:
            k = cantados[-1]
            tk = ln.tokens[k]
            s = texto_de(ctx, tk)
            caja = IZQ if k % 2 == 0 else DER
            tam = min(caja[2] * 0.9 / max(1, ancho(s, ctx.fuente)) * 100, 230)
            palabra(ctx, base, ln, k, tk, caja[0] + caja[2] / 2, CY, tam, t)


def espiral(ctx, base, t):
    """Las palabras llegan girando desde fuera y el disco se las traga."""
    for ln in [x for x in ctx.lineas if x.t0 - 0.05 <= t < x.t1 + 3.0]:
        for k, tk in enumerate(ln.tokens):
            edad = t - tk.t
            if edad < 0:
                continue
            vida = (ln.t1 + 3.0) - tk.t
            f = min(1.0, edad / max(0.5, vida))
            radio = RD + 30 + (1 - f) ** 0.7 * 330
            grados = (ln.i * 67 + k * 26 + f * 160 * ctx.signo) % 360
            th = math.radians(grados)
            x, y = CX + radio * 1.55 * math.sin(th), CY - radio * 0.78 * math.cos(th)
            s = texto_de(ctx, tk)
            tam = max(48, min(ctx.maximo, 120) * (0.4 + 0.6 * (1 - f) ** 0.5))
            a = animar(ctx.entrada, edad, k, 0.0)
            a["alfa"] *= 1 - max(0.0, (f - 0.8) * 5)
            inclina = ((grados + 180) % 360 - 180) * 0.12
            dibujar_palabra(base, s, ctx.fuente, tam, color_de(ctx, tk), x, y, a, k, -inclina,
                            ctx.pal.get("brillo") if tk.clave else None)


def eco(ctx, base, t):
    """La palabra que suena con ecos que se van hacia el disco (perspectiva) y la línea chica abajo."""
    for ln in visibles(ctx, t):
        cantados = [k for k, tk in enumerate(ln.tokens) if tk.t <= t]
        if not cantados:
            continue
        k = cantados[-1]
        tk = ln.tokens[k]
        s = texto_de(ctx, tk)
        caja = IZQ if ln.i % 2 == 0 else DER
        x0, y0 = caja[0] + caja[2] / 2, CY
        tam = min(caja[2] * 0.92 / max(1, ancho(s, ctx.fuente)) * 100, 240)
        edad = t - tk.t
        for j in range(6, 0, -1):
            f = j / 7
            ex = x0 + (CX - x0) * f * 0.55
            a = animar(ctx.entrada, edad - j * 0.03, k, salida(ln, t))
            a["alfa"] *= 0.5 * (1 - f)
            dibujar_palabra(base, s, ctx.fuente, tam * (1 - f * 0.6), ctx.pal["acento"], ex, y0, a, k, 0.0,
                            sombra=False)
        palabra(ctx, base, ln, k, tk, x0, y0, tam, t, escala_clave=1.0)
        tam2, pos = acomodar(ctx, ln.tokens, ABAJO, 64)
        for j, (tj, p) in enumerate(zip(ln.tokens, pos)):
            palabra(ctx, base, ln, j, tj, p[0], p[1], tam2, t, entrada="desenfoque")


def poster(ctx, base, t):
    """Cartel: la primera palabra enorme arriba, el resto abajo; la clave en contorno."""
    for ln in visibles(ctx, t):
        if not ln.tokens:
            continue
        primero = ln.tokens[:1]
        resto = ln.tokens[1:]
        tam, pos = acomodar(ctx, primero, ARRIBA, 230)
        palabra(ctx, base, ln, 0, primero[0], pos[0][0], pos[0][1], tam, t)
        if resto:
            tam2, pos2 = acomodar(ctx, resto, ABAJO, 150)
            for k, (tk, p) in enumerate(zip(resto, pos2), start=1):
                palabra(ctx, base, ln, k, tk, p[0], p[1], tam2, t)


COMPOSICIONES = {f.__name__: f for f in (lados, arriba_abajo, orbita, gigante, columnas, carta, escalera, dispersa,
                                         marquesina, espiral, eco, poster)}
