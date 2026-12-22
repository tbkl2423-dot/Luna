"""Efectos de las luces LED que elige el usuario (2026-12-21: "las luces leds ocupo que me deje configurar más opciones,
como los modos, las animaciones, los colores").

Cada efecto es una función pura: (LEDs, vueltas, paleta, sonido) -> un color (r, g, b) 0..255 por LED. `vueltas` crece
con el tiempo (1 = una vuelta de `vuelta_s` segundos), así la velocidad se cambia sin saltos. Agregar un efecto es
escribir su función y ponerla en EFECTOS: Luna, Construir y las pruebas la toman solas.
"""
import colorsys
import math

NEGRO = (0.0, 0.0, 0.0)


def mezcla(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def luz(color, cuanta):
    return tuple(c * max(0.0, min(1.0, cuanta)) for c in color)


def en_paleta(paleta, x):
    """El color en el punto x (0..1, da la vuelta) del degradado de la paleta."""
    x = x % 1.0 * len(paleta)
    k = int(x) % len(paleta)
    t = x - int(x)
    return mezcla(paleta[k], paleta[(k + 1) % len(paleta)], t * t * (3 - 2 * t))


def turno(paleta, vueltas):
    """El color que toca en esta vuelta: uno entero cada vez."""
    return paleta[int(math.floor(vueltas)) % len(paleta)]


def azar(a, b=0):
    """Un número 0..1 que siempre es el mismo para (a, b)."""
    h = (int(a) * 374761393 + int(b) * 668265263) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def fijo(n, v, p, s):
    return [p[0]] * n


def bloques(n, v, p, s):
    return [p[min(len(p) - 1, i * len(p) // n)] for i in range(n)]


def degradado(n, v, p, s):
    return [en_paleta(p, i / n) for i in range(n)]


def respirar(n, v, p, s):
    return [luz(turno(p, v), 0.04 + 0.96 * (0.5 - 0.5 * math.cos(2 * math.pi * v)))] * n


def ciclo(n, v, p, s):
    return [en_paleta(p, v)] * n


def arcoiris(n, v, p, s):
    return [tuple(c * 255.0 for c in colorsys.hsv_to_rgb((i / n + v) % 1.0, 1.0, 1.0)) for i in range(n)]


def ola(n, v, p, s):
    return [en_paleta(p, i / n + v) for i in range(n)]


def cometa(n, v, p, s):
    cabeza, cola = v % 1.0 * n, max(1.5, n * 0.45)
    color = turno(p, v)
    return [luz(color, max(0.0, 1 - ((cabeza - i) % n) / cola) ** 2) for i in range(n)]


def persecucion(n, v, p, s):
    paso = int(math.floor(v * 12))
    return [p[((i + paso) // 3) % len(p)] if (i + paso) % 3 == 0 else NEGRO for i in range(n)]


def barrido(n, v, p, s):
    x = v % 1.0
    lugar = (2 * x if x < 0.5 else 2 - 2 * x) * (n - 1)
    ancho = max(1.0, n * 0.18)
    return [luz(turno(p, v), 1 - abs(i - lugar) / ancho / 1.5) for i in range(n)]


def llenar(n, v, p, s):
    x = v % 1.0 * 2 * n
    color = turno(p, v)
    # La primera mitad se prenden uno por uno; la segunda se apagan en el mismo orden.
    return [luz(color, x - i) if x < n else luz(color, 1 - (x - n - i)) for i in range(n)]


def estrellas(n, v, p, s):
    salida = []
    for i in range(n):
        t = v * 2 + azar(i) * 7
        k = int(math.floor(t))
        prende = azar(i, k) > 0.45
        salida.append(luz(p[int(azar(i, k + 99) * len(p)) % len(p)], math.sin((t - k) * math.pi) ** 3 if prende else 0.0))
    return salida


def fuego(n, v, p, s):
    salida = []
    for i in range(n):
        t = v * 14 + azar(i) * 5
        k = int(math.floor(t))
        calor = azar(i, k) + (azar(i, k + 1) - azar(i, k)) * (t - k)
        # De menos a más calor recorre tus colores, sin dar la vuelta del último al primero.
        x = calor * (len(p) - 1)
        j = min(int(x), max(0, len(p) - 2))
        salida.append(luz(mezcla(p[j], p[min(j + 1, len(p) - 1)], x - j), 0.25 + 0.75 * calor))
    return salida


def aurora(n, v, p, s):
    w = 2 * math.pi * v
    return [luz(en_paleta(p, i / n * 0.5 + 0.25 * math.sin(w + i * 0.7) + v * 0.3),
                0.35 + 0.65 * (0.5 + 0.5 * math.sin(w * 2 - i * 1.1))) for i in range(n)]


def latido(n, v, p, s):
    x = v * 4 % 1.0
    golpe = max(math.exp(-((x - 0.12) / 0.07) ** 2), 0.7 * math.exp(-((x - 0.36) / 0.08) ** 2))
    return [luz(turno(p, v), 0.06 + 0.94 * golpe)] * n


def gotas(n, v, p, s):
    t = v * 3
    k = int(math.floor(t))
    salida = [NEGRO] * n
    for gota in (k, k - 1):  # la de ahora y la que se va apagando
        edad = (t - gota) / 2
        centro = azar(gota, 7) * n
        color = p[gota % len(p)]
        for i in range(n):
            lejos = min((i - centro) % n, (centro - i) % n)
            fuerza = max(0.0, 1 - abs(lejos - edad * n / 2) / max(1.0, n * 0.15)) * (1 - edad)
            salida[i] = tuple(max(a, b) for a, b in zip(salida[i], luz(color, fuerza)))
    return salida


def alternar(n, v, p, s):
    cambio = int(math.floor(v * 4))
    return [p[(i + cambio) % len(p)] if len(p) > 1 else (p[0] if (i + cambio) % 2 == 0 else NEGRO) for i in range(n)]


def medidor(n, v, p, s):
    lleno = max(0.0, min(1.0, s)) * n
    # Los colores van del primero al último, sin dar la vuelta.
    return [luz(en_paleta(p, i / n * (len(p) - 1) / len(p)), lleno - i) for i in range(n)]


# id: (función, nombre, qué hace, usa tus colores, se mueve)
EFECTOS = {
    "fijo": (fijo, "Un color", "Todas del primer color", True, False),
    "bloques": (bloques, "Por partes", "Cada color ocupa su parte", True, False),
    "degradado": (degradado, "Degradado", "Tus colores mezclados, quietos", True, False),
    "respirar": (respirar, "Respirar", "Suben y bajan despacio, un color cada vez", True, True),
    "ciclo": (ciclo, "Cambio de color", "Todas pasan de un color a otro", True, True),
    "arcoiris": (arcoiris, "Arcoíris", "Todos los colores dando vueltas", False, True),
    "ola": (ola, "Ola", "Tus colores recorren las luces", True, True),
    "cometa": (cometa, "Cometa", "Un punto con cola que da vueltas", True, True),
    "persecucion": (persecucion, "Marquesina", "Focos que se persiguen", True, True),
    "barrido": (barrido, "Barrido", "Una luz que va y viene", True, True),
    "llenar": (llenar, "Llenar", "Se prenden una por una y se apagan igual", True, True),
    "estrellas": (estrellas, "Estrellas", "Destellos al azar", True, True),
    "fuego": (fuego, "Fuego", "Parpadeo como una fogata", True, True),
    "aurora": (aurora, "Aurora", "Manchas suaves que se cruzan", True, True),
    "latido": (latido, "Latido", "Dos golpes, como un corazón", True, True),
    "gotas": (gotas, "Gotas", "Ondas que se abren desde un punto", True, True),
    "alternar": (alternar, "Alternar", "Los colores se turnan de lugar", True, True),
    "medidor": (medidor, "Medidor de sonido", "Se llena con el volumen", True, True),
}


def catalogo():
    return [{"id": k, "nombre": n, "dice": d, "colores": c, "mueve": m} for k, (_, n, d, c, m) in EFECTOS.items()]


def pintar(efecto, n, vueltas, paleta, brillo=1.0, al_reves=False, sonido=0.0):
    """Los `n` colores (enteros 0..255) del efecto, listos para mandarse."""
    if n <= 0:
        return []
    colores = EFECTOS[efecto][0](n, vueltas, paleta, sonido)
    if al_reves:
        colores = colores[::-1]
    return [tuple(max(0, min(255, round(c * brillo))) for c in color) for color in colores]
