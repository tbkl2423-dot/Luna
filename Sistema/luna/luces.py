"""Luces LED que siguen la pantalla (2026-12-16, usuario: "conecta a luna con las luces led de la computadora para
que cambien de color de acuerdo a lo que estoy viendo en pantalla").

Cómo:
  - Las luces de la placa MSI B550M PRO-VDH WIFI (Mystic Light, USB 1462:7C95, y lo que esté en sus conectores
    JRGB/JRAINBOW) las maneja OpenRGB (E:\\Luna\\Programas\\OpenRGB, portable) con su servidor SDK en 127.0.0.1:6742.
  - Este proceso (pythonw -m luna.luces pantalla) toma la pantalla ~12 veces por segundo, saca su color (los colores
    vivos pesan más que los grises, como un ambilight), lo suaviza y lo manda a todos los dispositivos en modo Direct.
  - El cliente del protocolo de OpenRGB está aquí mismo (solo socket + struct, sin paquetes extra).
  - MSI Center (Mystic Light) pelea por las mismas luces: mientras Luna las maneja, su servicio debe estar detenido.

Sin IA: es instantáneo y no gasta la GPU.
"""
import json
import math
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from . import luces_efectos, rutas

OPENRGB = rutas.PROGRAMAS / "OpenRGB" / "OpenRGB Windows 64-bit" / "OpenRGB.exe"
PUERTO = 6742
FPS = 12
SUAVE = 0.35  # cuánto del color nuevo entra en cada cuadro (0..1)
ESTADO = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "luces.json"
# Ajustes del efecto (2026-12-16, "agrega la configuracion de luces en el panel de luna"): los cambia la tarjeta
# Luces del panel Luna System y el efecto vivo los relee cada segundo (sin reiniciar).
AJUSTES = ESTADO.with_name("luces_ajustes.json")
PULSO_LED = ESTADO.with_name("luces_pulso.json")
# silencio = brillo entre golpes CON música; sin_musica = brillo cuando no suena nada (2026-12-16: al 100 %)
# transicion_s = cuánto tarda un cuarto en llegar al color nuevo de la pantalla (degradado lento, 2026-12-16)
# abajo = brillo del LED de abajo de cada ventilador, en % del de arriba (100 = todos parejos)
RANGOS = {"silencio": (0, 60), "destello": (0, 80), "vuelta_s": (1, 120), "brillo": (10, 100), "sin_musica": (0, 100),
          "transicion_s": (0.5, 10), "abajo": (10, 100), "cada_led": (0, 1),
          "al_reves": (0, 1), "juntos": (0, 1), "con_musica": (0, 1), "apagar_limpio": (0, 1)}
# cada_led = 1: cada LED del ventilador con su propio color (6 colores); 0: por altura (4 colores)
AJUSTES_BASE = {"silencio": 8, "destello": 35, "vuelta_s": 6, "brillo": 100, "sin_musica": 100, "transicion_s": 3,
                "abajo": 35, "cada_led": 0, "color": "#00AAFF",
                # modo efecto (2026-12-21): qué efecto, con qué colores (1 a 6), hacia dónde gira, si los ventiladores
                # hacen uno solo entre todos, si el brillo sigue el sonido y si el escritorio Limpio las apaga
                "efecto": "ola", "paleta": ["#FF2D95", "#7C3AED", "#00AAFF"], "al_reves": 0, "juntos": 0,
                "con_musica": 0, "apagar_limpio": 1}


def _es_color(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])


def leer_ajustes():
    try:
        guardados = json.loads(AJUSTES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guardados = {}
    return {**AJUSTES_BASE, **{k: v for k, v in guardados.items() if k in AJUSTES_BASE}}


def validar_ajustes(cambios):
    if not isinstance(cambios, dict) or not cambios or set(cambios) - set(AJUSTES_BASE):
        return f"Ajustes de luces: solo {sorted(AJUSTES_BASE)}."
    for k, v in cambios.items():
        if k == "color":
            if not _es_color(v):
                return "color debe ser como \"#00AAFF\"."
        elif k == "efecto":
            if v not in luces_efectos.EFECTOS:
                return f"efecto es uno de {list(luces_efectos.EFECTOS)}."
        elif k == "paleta":
            if not (isinstance(v, list) and 1 <= len(v) <= 6 and all(map(_es_color, v))):
                return "paleta lleva de 1 a 6 colores como \"#00AAFF\"."
        elif not isinstance(v, (int, float)) or isinstance(v, bool) or not RANGOS[k][0] <= v <= RANGOS[k][1]:
            return f"{k} va de {RANGOS[k][0]} a {RANGOS[k][1]}."
    return None


def guardar_ajustes(cambios):
    error = validar_ajustes(cambios)
    if error:
        raise ValueError(error)
    nuevos = {**leer_ajustes(), **cambios}
    AJUSTES.parent.mkdir(parents=True, exist_ok=True)
    AJUSTES.write_text(json.dumps(nuevos, ensure_ascii=False, indent=1), encoding="utf-8")
    return nuevos

# Paquetes del SDK de OpenRGB (protocolo 0: el formato más simple, lo entienden todas las versiones).
CONTEO, DATOS, NOMBRE, ACTUALIZAR_LEDS, MODO_DIRECTO = 0, 1, 50, 1050, 1100
PONER_MODO, VERSION = 1101, 40
REDIMENSIONAR_ZONA = 1000  # NET_PACKET_ID_RGBCONTROLLER_RESIZEZONE: zona (int32), LEDs (int32)
ZONA_ARGB = 24  # LEDs que Luna le pone a una tira ARGB sin tamaño (un ventilador ARGB trae de 8 a 24)


# ---------------- El color de la pantalla ----------------

def color_dominante(pixeles):
    """pixeles: lista de (r, g, b) 0..255. Devuelve (r, g, b): el promedio donde los colores vivos y claros pesan
    más que los grises/negros (si todo es gris, el promedio simple, más tenue)."""
    sr = sg = sb = peso = 0.0
    tr = tg = tb = 0.0
    for r, g, b in pixeles:
        mx, mn = max(r, g, b), min(r, g, b)
        sat = 0.0 if mx == 0 else (mx - mn) / mx
        w = sat * sat * (mx / 255.0)
        sr += r * w
        sg += g * w
        sb += b * w
        peso += w
        tr += r
        tg += g
        tb += b
    n = max(len(pixeles), 1)
    if peso < 0.02 * n:  # pantalla gris, blanca o negra: su promedio tal cual
        return (round(tr / n), round(tg / n), round(tb / n))
    r, g, b = sr / peso, sg / peso, sb / peso
    # Que se vea en el LED: el canal más fuerte al tope (la pantalla oscura ya cayó en el caso de arriba).
    mx = max(r, g, b) or 1.0
    k = 255.0 / mx
    return (round(r * k), round(g * k), round(b * k))


def franjas(pixeles, n=4, ancho=32):
    """2026-12-18 ("en modo juego las luces led deben estar deacuerdo a lo que estoy viendo en pantalla"): el color
    de `n` franjas verticales de izquierda a derecha, EN SU LUGAR (no por tono): la tira copia la pantalla."""
    partes = [[] for _ in range(n)]
    for i, px in enumerate(pixeles):
        partes[min(n - 1, (i % ancho) * n // ancho)].append(px)
    return [color_dominante(p) for p in partes]


_RUTA_VIGIA = []


def en_juego():
    """¿La vigía tiene puesto el modo juego (juego o stream)? Lo dice su vigia_estado.json mientras dura."""
    if not _RUTA_VIGIA:
        try:
            from . import nucleo
            _RUTA_VIGIA.append(Path(nucleo.cargar_config()["sensores"]["carpeta"]) / "vigia_estado.json")
        except Exception:  # noqa: BLE001 - sin config no hay modo juego que seguir
            _RUTA_VIGIA.append(None)
    ruta = _RUTA_VIGIA[0]
    try:
        return bool(ruta and json.loads(ruta.read_text(encoding="utf-8")).get("juego"))
    except (OSError, ValueError):
        return False


def paleta_pantalla(pixeles, n=4, minimo=0.04):
    """2026-12-16 ("que brillen de la paleta de colores que estoy viendo, 4tos de color diferente"): los `n` colores
    que más se ven en la pantalla, por tono (12 grupos de 30°), ordenados como arcoíris. Si la pantalla trae menos
    tonos, los que faltan son vecinos (±30°, ±60°) del principal; pantalla gris = su promedio en los 4."""
    import colorsys
    grupos = [[0.0, 0.0, 0.0, 0.0] for _ in range(12)]  # peso, r, g, b
    for r, g, b in pixeles:
        mx, mn = max(r, g, b), min(r, g, b)
        if mx == 0:
            continue
        sat = (mx - mn) / mx
        w = sat * sat * (mx / 255.0)
        if w <= 0:
            continue
        h = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0]
        gr = grupos[int(h * 12) % 12]
        gr[0] += w
        gr[1] += r * w
        gr[2] += g * w
        gr[3] += b * w
    total = sum(g[0] for g in grupos)
    if total < 0.02 * max(len(pixeles), 1):
        return [color_dominante(pixeles)] * n

    def vivo(r, g, b):
        k = 255.0 / (max(r, g, b) or 1.0)  # el canal más fuerte al tope, como color_dominante
        return (round(r * k), round(g * k), round(b * k))
    usados = sorted((g for g in grupos if g[0] >= minimo * total), key=lambda g: -g[0])[:n]
    colores = [vivo(g[1] / g[0], g[2] / g[0], g[3] / g[0]) for g in usados]
    h0, s0, _ = colorsys.rgb_to_hsv(*(c / 255 for c in colores[0]))
    for d in (30, -30, 60, -60, 90, -90)[:n - len(colores)]:
        colores.append(tuple(round(v * 255) for v in colorsys.hsv_to_rgb((h0 + d / 360) % 1.0, s0, 1.0)))
    return sorted(colores, key=lambda c: colorsys.rgb_to_hsv(*(v / 255 for v in c))[0])


def emparejar(antes, nuevos):
    """Acomoda `nuevos` en los lugares de `antes` donde menos cambian: así un cuarto no salta de color cuando el
    orden por tono se mueve (los cambios entran suaves con suavizar)."""
    import itertools
    if not antes or len(antes) != len(nuevos):
        return list(nuevos)
    dist = lambda a, b: sum((x - y) ** 2 for x, y in zip(a, b))
    return list(min(itertools.permutations(nuevos), key=lambda p: sum(dist(a, b) for a, b in zip(antes, p))))


def cuartos(paleta, n, fase, brillo=1.0, borde=1.0):
    """Una tira de n LEDs en 4 cuartos, uno por color de la paleta. 2026-12-16: "el cambio de color debe ser por
    degradados lentos, por eso dividimos los leds, para un degradado más bonito y detallado": cada cuarto es un
    degradado COMPLETO hacia el color del siguiente (borde=1), con curva suave (smoothstep) para que no se note dónde
    empieza un cuarto. Con 15 LEDs por cuarto en las tiras de 60 el degradado tiene 15 pasos. `fase` (0..1) gira."""
    k_col = len(paleta)
    salida = []
    for i in range(n):
        x = (i / n + fase) % 1.0 * k_col  # cada cuarto EMPIEZA en su color (la tarjeta, de 4 LEDs: 4 colores puros)
        k = int(x)
        t = x - k
        t = 0.0 if t < 1 - borde else (t - (1 - borde)) / borde
        t = t * t * (3 - 2 * t)  # smoothstep: entra y sale despacio de cada color
        c = _mezcla(paleta[k], paleta[(k + 1) % k_col], t)
        salida.append(tuple(max(0, min(255, round(v * brillo))) for v in c))
    return salida


# Ventiladores (calibrado con el usuario el 2026-12-16, mirando la PC de frente): 3 ventiladores en cadena al
# principio de JRAINBOW1, 6 LEDs cada uno (confirmado con 6 colores). El 1.er LED está a la derecha un poco arriba de
# la mitad (30°) y el 2.º arriba: van CONTRA las manecillas (60° entre LEDs). Se puede cambiar en
# %LOCALAPPDATA%\Luna\luces_ventiladores.json.
VENTILADORES = {"zona": "JRAINBOW1", "cantidad": 3, "leds": 6, "primero_grados": 30.0, "sentido": "antihorario",
                "abajo_brillo": 0.35}
RUTA_VENTILADORES = ESTADO.with_name("luces_ventiladores.json")


def leer_ventiladores():
    try:
        guardado = json.loads(RUTA_VENTILADORES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guardado = {}
    return {**VENTILADORES, **{k: v for k, v in guardado.items() if k in VENTILADORES}}


def ventilador(paleta, n, fase, brillo=1.0, primero=30.0, sentido="antihorario", abajo=0.35, cada_led=False):
    """2026-12-16: "el degradado es de arriba hacia abajo, el más brillante arriba, se va cambiando de color hacia
    abajo y se cambia el ciclo a otro color". Cada LED se ubica por su altura en el anillo; las alturas distintas
    (con 6 LEDs: arriba, arriba a los lados, abajo a los lados, abajo = 4) toman cada una un color de la paleta, en
    degradado suave; el brillo baja de arriba (100 %) a abajo (`abajo`). `fase` hace que los colores bajen y el
    ciclo pase al siguiente color."""
    import math
    paso = 360.0 / n * (1 if sentido == "antihorario" else -1)
    angulos = [math.radians(primero + paso * k) for k in range(n)]
    alturas = [round(math.sin(a), 3) for a in angulos]
    if cada_led:
        # 2026-12-16, usuario: "cada LED es de un color diferente para que el degradado sea más uniforme": cada LED
        # su propio lugar en el degradado, de arriba hacia abajo (a la misma altura, primero el de la derecha).
        orden = sorted(range(n), key=lambda k: (-alturas[k], -round(math.cos(angulos[k]), 3)))
        lugar = {k: i / n for i, k in enumerate(orden)}
    else:
        niveles = sorted(set(alturas), reverse=True)  # de arriba hacia abajo
        lugar = {k: niveles.index(alturas[k]) / len(niveles) for k in range(n)}
    k_col = len(paleta)
    salida = []
    for i, y in enumerate(alturas):
        x = (lugar[i] - fase) % 1.0 * k_col  # -fase: los colores bajan con el tiempo
        k = int(x)
        t = x - k
        t = t * t * (3 - 2 * t)
        c = _mezcla(paleta[k], paleta[(k + 1) % k_col], t)
        luz = brillo * (1.0 - (1.0 - abajo) * (1.0 - y) / 2.0)  # y=1 arriba: 100 %; y=-1 abajo: `abajo`
        salida.append(tuple(max(0, min(255, round(v * luz))) for v in c))
    return salida


def zona_con_ventiladores(paleta, z, fase, brillo, v):
    """La tira de los ventiladores: primero los ventiladores (cada uno con su degradado), el resto en cuartos."""
    fans = []
    for _ in range(v["cantidad"]):
        fans += ventilador(paleta, v["leds"], fase, brillo, v["primero_grados"], v["sentido"], v["abajo_brillo"],
                           v.get("cada_led", False))
    fans = fans[:z]
    return fans + (cuartos(paleta, z - len(fans), fase, brillo=brillo) if z > len(fans) else [])


def leds_de_pantalla(imagen, n, brillo, ventiladores=None):
    """Muestrea un píxel por LED. Los anillos se reparten de izquierda a derecha en orden de conexión."""
    ancho, alto = imagen.size

    def pixel(x, y):
        rgb = imagen.getpixel((round(x * (ancho - 1)), round(y * (alto - 1))))
        return tuple(round(canal * brillo) for canal in rgb)

    colores = []
    if ventiladores:
        cantidad, por_anillo = ventiladores["cantidad"], ventiladores["leds"]
        sentido = 1 if ventiladores["sentido"] == "antihorario" else -1
        inicio = ventiladores["primero_grados"]
        for indice in range(min(n, cantidad * por_anillo)):
            anillo, led = divmod(indice, por_anillo)
            angulo = math.radians(inicio + sentido * 360 * led / por_anillo)
            x = (anillo + 0.5 + 0.48 * math.cos(angulo)) / cantidad
            y = 0.5 - 0.48 * math.sin(angulo)
            colores.append(pixel(x, y))

    resto = n - len(colores)
    colores.extend(pixel((i + 0.5) / resto, 0.5) for i in range(resto))
    return colores


# ---------------- Espejo (2026-12-21, usuario: "las luces led se supone que muestran lo que veo en pantalla, cada led
# reflejando una parte de la pantalla y un color diferente") ----------------
ESPEJO = (96, 54)


def captura_espejo():
    """La pantalla en 96x54: al reducir, cada punto ya es el promedio de su pedazo."""
    from PIL import Image, ImageGrab
    return ImageGrab.grab().convert("RGB").resize(ESPEJO, Image.Resampling.BOX)


def lugares_espejo(zonas, nombres, vent):
    """[por dispositivo: un (x, y) de la pantalla por LED]. Los ventiladores, lado a lado, cubren toda la pantalla; cada tira
    la recorre a su altura; las luces sueltas (placa, tarjeta) se reparten entre todas para que ninguna repita lugar."""
    tiras = [(i, k) for i, zs in enumerate(zonas) for k, n in enumerate(zs) if n >= 12]
    sueltas, van = sum(n for zs in zonas for n in zs if n < 12), 0
    salida = []
    for i, zs in enumerate(zonas):
        mios = []
        for k, n in enumerate(zs):
            if n < 12:
                mios += [((van + j + 0.5) / sueltas, (0.25, 0.75)[(van + j) % 2]) for j in range(n)]
                van += n
                continue
            anillos = min(vent["cantidad"], n // vent["leds"]) if nombres[i][k] == vent["zona"] else 0
            sentido = 1 if vent["sentido"] == "antihorario" else -1
            for j in range(anillos * vent["leds"]):
                a, led = divmod(j, vent["leds"])
                g = math.radians(vent["primero_grados"] + sentido * 360 * led / vent["leds"])
                mios.append(((a + 0.5 + 0.42 * math.cos(g)) / anillos, 0.5 - 0.42 * math.sin(g)))
            resto, alto = n - anillos * vent["leds"], (tiras.index((i, k)) + 1) / (len(tiras) + 1)
            mios += [((j + 0.5) / resto, alto) for j in range(resto)]
        salida.append(mios)
    return salida


def colores_espejo(imagen, lugares, brillo=1.0, separa=0.7):
    """El color de cada lugar (promedio de su pedazo de pantalla). `separa` aleja cada color del promedio de todos: en un LED,
    dos verdes parecidos se ven iguales; así se nota que cada uno es otra parte. Lo negro se queda apagado."""
    ancho, alto = imagen.size
    px = imagen.load()
    pedazo = []
    for mios in lugares:
        for x, y in mios:
            cx, cy = min(ancho - 1, int(x * ancho)), min(alto - 1, int(y * alto))
            cerca = [px[a, b] for a in range(max(0, cx - 3), min(ancho, cx + 4)) for b in range(max(0, cy - 3), min(alto, cy + 4))]
            pedazo.append([sum(p[k] for p in cerca) / len(cerca) for k in range(3)])
    medio = [sum(p[k] for p in pedazo) / max(1, len(pedazo)) for k in range(3)]
    luz_media = max(sum(medio) / 3, 1.0)
    finales = []
    for p in pedazo:
        luz = sum(p) / 3
        # Se separa el TONO, no la luz: el promedio se compara a la misma luz que este pedazo.
        q = [max(0.0, v + separa * (v - m * luz / luz_media)) for v, m in zip(p, medio)]
        gris = min(q) * 0.6  # menos blanco: el LED lava los colores
        q = [v - gris for v in q]
        tope = max(q)
        k = (max(p) / 255.0) ** 0.7 * 255.0 / tope if tope > 0 else 0.0
        finales.append(tuple(max(0, min(255, round(v * k * brillo))) for v in q))
    salida, i = [], 0
    for mios in lugares:
        salida.append(finales[i:i + len(mios)])
        i += len(mios)
    return salida


def seguir_espejo(cliente, fps=30, parar=lambda: False):
    """La captura va en su hilo (~12 por segundo); las luces se acercan a ella 30 veces por segundo, sin brincos."""
    import threading
    zonas = [z if sum(z) == n else [n] for z, n in zip(getattr(cliente, "zonas", None) or [[n] for n in cliente.leds], cliente.leds)]
    nombres = [n if len(n) == len(z) else [""] * len(z) for n, z in zip(getattr(cliente, "nombres", None) or [[]] * len(zonas), zonas)]
    viva = {"imagen": captura_espejo(), "limpio": False, "fin": False}

    def pantalla():
        while not viva["fin"]:
            t = time.monotonic()
            try:
                if not viva["limpio"]:
                    viva["imagen"] = captura_espejo()
            except OSError:  # pantalla bloqueada o cambiando de resolución
                time.sleep(0.5)
            time.sleep(max(0.01, 1.0 / FPS - (time.monotonic() - t)))

    threading.Thread(target=pantalla, daemon=True).start()
    ajustes = lugares = leidos = publicado = actual = None
    while not parar():
        t = time.monotonic()
        if leidos is None or t - leidos >= 0.5:
            ajustes, leidos = leer_ajustes(), t
            lugares = lugares_espejo(zonas, nombres, leer_ventiladores())
            viva["limpio"] = bool(ajustes["apagar_limpio"]) and escritorio_limpio()
        if publicado is None or t - publicado >= 2:
            _publicar(cliente, "apagado limpio" if viva["limpio"] else "espejo")
            publicado = t
        if viva["limpio"]:
            cliente.color((0, 0, 0))
            actual = None
            time.sleep(0.5)
            continue
        nuevo = colores_espejo(viva["imagen"], lugares, ajustes["brillo"] / 100.0)
        actual = nuevo if actual is None else [[tuple(a + (b - a) * 0.22 for a, b in zip(x, y)) for x, y in zip(v, n)]
                                               for v, n in zip(actual, nuevo)]
        cliente.colores(lambda i, n: [tuple(round(v) for v in rgb) for rgb in actual[i]])
        time.sleep(max(0.0, 1.0 / fps - (time.monotonic() - t)))
    viva["fin"] = True


def _mezcla(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def ola(paleta, n, fase, periodo=12, brillo=1.0):
    """n colores para una tira o anillo: la paleta (izq, centro, der, centro) recorrida en `periodo` LEDs y movida
    por `fase` (0..1, avanza con el tiempo); cada color multiplicado por `brillo`."""
    ciclo = [paleta[0], paleta[1], paleta[2], paleta[1]]
    salida = []
    for i in range(n):
        x = ((i / periodo) + fase) % 1.0 * len(ciclo)
        k = int(x)
        c = _mezcla(ciclo[k], ciclo[(k + 1) % len(ciclo)], x - k)
        salida.append(tuple(max(0, min(255, round(v * brillo))) for v in c))
    return salida


class Pulso:
    """Brillo que sigue el sonido: sube rápido con un golpe, baja despacio. base = brillo en silencio."""

    # 2026-12-16: "que pulse mas fuerte y el silencio mas oscuro las subidas de sonido que brille todo": silencio
    # casi apagado (base 0.08), sube al instante.
    # Luego: "quiero que los cambios de sonido sean mas claros no solo en fuertes y bajos tambien en sub tonos": una
    # ganancia fija llenaba todo al tope. Ahora el rango es AUTOMÁTICO: el piso y el techo del volumen de los últimos
    # `ventana` cuadros (~3 s a 30 por segundo) se reparten en todo el brillo, así los cambios medianos se ven igual de
    # claros en una canción bajita que en una fuerte. Silencio de verdad (techo casi 0) = oscuro.
    # 2026-12-16: "cuando no haya música que las luces resplandezcan al 100%": sin sonido en los últimos ~3 s, el
    # brillo sube SUAVE (~1 s) a `reposo` (ajuste sin_musica) y no hay destello; al volver la música, vuelve el pulso.
    def __init__(self, base=0.08, sube=0.75, baja=0.3, ventana=90, silencio=0.01, reposo=1.0, cambio=0.05):
        from collections import deque
        self.base, self.sube, self.baja, self.silencio, self.nivel = base, sube, baja, silencio, 0.0
        self.reposo, self.cambio = reposo, cambio
        self.quieto = 1.0  # 1 = sin música (arranca así: sin historia aún no hay música)
        self.historia = deque(maxlen=ventana)

    @property
    def musica(self):
        """0..1: cuánto manda el sonido (para el destello)."""
        return 1.0 - self.quieto

    def __call__(self, pico):
        pico = max(0.0, min(1.0, pico))
        self.historia.append(pico)
        orden = sorted(self.historia)
        piso = orden[int(len(orden) * 0.1)]
        techo = orden[min(len(orden) - 1, int(len(orden) * 0.95))]
        if techo < self.silencio:
            meta = 0.0
        else:
            meta = (pico - piso) / max(techo - piso, 0.05)
            meta = max(0.0, min(1.0, meta))
        a = self.sube if meta > self.nivel else self.baja
        self.nivel += (meta - self.nivel) * a
        self.quieto += ((1.0 if techo < self.silencio else 0.0) - self.quieto) * self.cambio
        con_musica = self.base + (1.0 - self.base) * self.nivel
        return con_musica * (1.0 - self.quieto) + self.reposo * self.quieto


def destello(colores, brillo, desde=0.85, max_blanco=0.35):
    """En los golpes fuertes (brillo arriba de `desde`) todo brilla: los colores se acercan al blanco."""
    if brillo <= desde:
        return colores
    t = (brillo - desde) / (1.0 - desde) * max_blanco
    return [tuple(round(v + (255 - v) * t) for v in c) for c in colores]


def medidor_audio():
    """Devuelve una función sin argumentos con el pico del sonido que sale por las bocinas (0..1), con el medidor
    de Windows (IAudioMeterInformation, vía comtypes). Si no se puede, siempre 0 (sin pulso)."""
    try:
        import ctypes
        from ctypes import POINTER, HRESULT, c_float, c_uint, c_void_p
        import comtypes
        from comtypes import COMMETHOD, GUID, IUnknown
        from comtypes.client import CreateObject  # noqa: F401  (inicializa comtypes.client)

        class IAudioMeterInformation(IUnknown):
            _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
            _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "pfPeak"))]

        class IMMDevice(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_uint, "ctx"),
                                   (["in"], c_void_p, "params"), (["out"], POINTER(POINTER(IUnknown)), "out"))]

        class IMMDeviceEnumerator(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [
                COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_uint, "flow"), (["in"], c_uint, "mask"),
                          (["out"], POINTER(c_void_p), "out")),
                COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint, "flow"), (["in"], c_uint, "role"),
                          (["out"], POINTER(POINTER(IMMDevice)), "out")),
            ]

        comtypes.CoInitialize()
        enum = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator,
                                         comtypes.CLSCTX_ALL)
        estado = {"medidor": None, "cuando": 0.0}

        def pico():
            # El dispositivo de salida puede cambiar (audífonos, bocinas): se vuelve a pedir cada 5 s.
            if estado["medidor"] is None or time.monotonic() - estado["cuando"] > 5:
                disp = enum.GetDefaultAudioEndpoint(0, 1)  # eRender, eMultimedia
                unk = disp.Activate(ctypes.byref(IAudioMeterInformation._iid_), comtypes.CLSCTX_ALL, None)
                estado["medidor"] = unk.QueryInterface(IAudioMeterInformation)
                estado["cuando"] = time.monotonic()
            return float(estado["medidor"].GetPeakValue())

        pico()

        def seguro():
            try:
                return pico()
            except Exception:  # noqa: BLE001 - sin audio no hay pulso, las luces siguen
                estado["medidor"] = None
                return 0.0
        return seguro
    except Exception:  # noqa: BLE001
        return lambda: 0.0


def acercar(dt, transicion_s):
    """Qué fracción del camino al color nuevo se avanza en `dt` segundos; en `transicion_s` se llega al ~95 %."""
    import math
    return 1.0 - math.exp(-3.0 * dt / max(transicion_s, 0.1))


def suavizar(antes, nuevo, a=SUAVE):
    if antes is None:
        return nuevo
    return tuple(round(x + (y - x) * a) for x, y in zip(antes, nuevo))


def captura():
    """La pantalla principal, reducida a 32x18 (rápido y suficiente para un color)."""
    from PIL import ImageGrab
    img = ImageGrab.grab().convert("RGB").resize((32, 18))
    return list(img.getdata())


def captura_juego():
    from PIL import ImageGrab

    imagen = ImageGrab.grab()
    if imagen.mode != "RGB":
        imagen = imagen.convert("RGB")
    reducida = imagen.resize((32, 18))
    return imagen, color_dominante(list(reducida.get_flattened_data()))


# ---------------- Cliente del SDK de OpenRGB ----------------

def paquete(dispositivo, tipo, datos=b""):
    return b"ORGB" + struct.pack("<III", dispositivo, tipo, len(datos)) + datos


def zonas_de_controlador(datos, version=0):
    """(LEDs en total, [LEDs de cada zona]): las zonas son las tiras/conectores (JRAINBOW1, ONBOARD...)."""
    p = 4 + 4  # tamaño total, tipo

    def u16():
        nonlocal p
        v = struct.unpack_from("<H", datos, p)[0]
        p += 2
        return v

    def texto():
        nonlocal p
        n = u16()
        s = datos[p:p + n].rstrip(b"\0").decode("utf-8", errors="replace")
        p += n
        return s

    for _ in range(6 if version else 5):  # nombre, (fabricante), descripción, versión, serie, ubicación
        texto()
    modos = u16()
    p += 4  # modo activo
    propios = []  # los efectos que el aparato hace solo: (nombre, banderas, dónde va la velocidad, más lento, más rápido, bytes)
    for _ in range(modos):
        inicio = p
        nombre = texto()
        banderas, lento, rapido = struct.unpack_from("<III", datos, p + 4)
        velocidad = p + (32 if version >= 3 else 24) - inicio  # la 3 agrega el brillo del efecto
        p += 4 * (11 if version >= 3 else 8)  # valor, banderas, vel. mín/máx, colores mín/máx, velocidad, dirección
        p += 4  # modo de color
        n = u16()  # colores del modo (u16() mueve p: se lee antes de sumar)
        p += 4 * n
        propios.append((nombre, banderas, velocidad, lento, rapido, bytes(datos[inicio:p])))
    tamanos, nombres, maximos = [], [], []
    for _ in range(u16()):
        nombres.append(texto())
        maximos.append(struct.unpack_from("<I", datos, p + 8)[0])  # tipo, leds mín/máx, leds
        tamanos.append(struct.unpack_from("<I", datos, p + 12)[0])
        p += 4 * 4
        n = u16()  # matriz (alto, ancho y mapa, en bytes)
        p += n
    return u16(), tamanos, nombres, maximos, struct.unpack_from("<i", datos, 4)[0], propios


class OpenRGB:
    def __init__(self, puerto=PUERTO, espera=2.0):
        self.s = socket.create_connection(("127.0.0.1", puerto), timeout=espera)
        self.s.sendall(paquete(0, NOMBRE, b"Luna\0"))
        # Con la versión 0 la placa no acepta sus efectos propios: el mensaje va sin brillo y OpenRGB lo descarta (2026-12-30).
        self.version = min(3, self._version())
        pide = struct.pack("<I", self.version) if self.version else b""
        datos = [zonas_de_controlador(self._pedir(i, DATOS, pide), self.version) for i in range(self._conteo())]
        self.leds = [d[0] for d in datos]
        self.tipos = [d[4] for d in datos]  # 0 placa, 2 gráfica, 5 teclado, 6 ratón... (luces_diseno.TIPOS)
        self.modos = [d[5] for d in datos]
        self.zonas = [d[1] for d in datos]  # para los cuartos por tira
        self.nombres = [d[2] for d in datos]  # JRAINBOW1, ONBOARD...: dónde están los ventiladores
        self.maximos = [d[3] for d in datos]
        self.directo()

    def directo(self):
        """Los LEDs los pinta Luna, uno por uno."""
        for i in range(len(self.leds)):
            self.s.sendall(paquete(i, MODO_DIRECTO))

    def modo(self, i, nombre, rapidez=0.5):
        """El aparato `i` hace solo ese efecto suyo (rapidez 0 a 1), sin gastar nada de la PC. No se graba en su memoria."""
        for k, (n, _, donde, lento, rapido, crudo) in enumerate(self.modos[i]):
            if n == nombre:
                cuerpo = bytearray(crudo)
                struct.pack_into("<I", cuerpo, donde, round(lento + (rapido - lento) * rapidez))
                self.s.sendall(paquete(i, PONER_MODO, struct.pack("<Ii", 8 + len(cuerpo), k) + cuerpo))
                return True
        return False

    def completar_zonas(self, tam=None):
        """Las tiras ARGB (JRAINBOW, ADD_GEN2...) llegan con 0 LEDs hasta que alguien les pone su tamaño en OpenRGB:
        así el efecto no se ve en los ventiladores. Luna les pone `tam` (2026-12-20: "la app de RGB Luna la debe
        configurar también"). Devuelve cuántas zonas ajustó."""
        tam = tam or ZONA_ARGB
        hechas = 0
        for i, (tams, maxs) in enumerate(zip(self.zonas, self.maximos)):
            for z, (n, mx) in enumerate(zip(tams, maxs)):
                if n == 0 and mx > 0:
                    self.s.sendall(paquete(i, REDIMENSIONAR_ZONA, struct.pack("<ii", z, min(tam, mx))))
                    hechas += 1
        return hechas

    def _leer(self, n):
        b = b""
        while len(b) < n:
            parte = self.s.recv(n - len(b))
            if not parte:
                raise ConnectionError("OpenRGB cerró la conexión")
            b += parte
        return b

    def _respuesta(self):
        cab = self._leer(16)
        if cab[:4] != b"ORGB":
            raise ConnectionError("respuesta rara de OpenRGB")
        return self._leer(struct.unpack_from("<I", cab, 12)[0])

    def _version(self):
        try:
            r = self._pedir(0, VERSION, struct.pack("<I", 3))
        except socket.timeout:  # un OpenRGB viejo no contesta: es la 0
            return 0
        return struct.unpack("<I", r)[0] if len(r) == 4 else 0

    def _pedir(self, dispositivo, tipo, datos=b""):
        self.s.sendall(paquete(dispositivo, tipo, datos))
        return self._respuesta()

    def _conteo(self):
        return struct.unpack("<I", self._pedir(0, CONTEO))[0]

    def color(self, rgb):
        r, g, b = rgb
        for i, n in enumerate(self.leds):
            if n:
                cuerpo = struct.pack("<H", n) + bytes((r, g, b, 0)) * n
                self.s.sendall(paquete(i, ACTUALIZAR_LEDS, struct.pack("<I", 4 + len(cuerpo)) + cuerpo))

    def colores(self, por_dispositivo):
        """Un color por LED: por_dispositivo(i, n) -> lista de n (r, g, b)."""
        for i, n in enumerate(self.leds):
            if n:
                cuerpo = struct.pack("<H", n) + b"".join(bytes((r, g, b, 0)) for r, g, b in por_dispositivo(i, n))
                self.s.sendall(paquete(i, ACTUALIZAR_LEDS, struct.pack("<I", 4 + len(cuerpo)) + cuerpo))

    def cerrar(self):
        self.s.close()


def servidor_listo(puerto=PUERTO):
    try:
        socket.create_connection(("127.0.0.1", puerto), timeout=0.5).close()
        return True
    except OSError:
        return False


def abrir_servidor(espera=30):
    """OpenRGB en segundo plano con su servidor SDK (minimizado, sin ventana encima)."""
    if servidor_listo():
        return True
    # La carpeta del zip cambia según la versión: se busca el exe dentro de Programas\OpenRGB.
    exe = OPENRGB if OPENRGB.is_file() else next((rutas.PROGRAMAS / "OpenRGB").glob("**/OpenRGB.exe"), None)
    if not exe:
        raise RuntimeError(f"No encontré OpenRGB en {OPENRGB.parent.parent}.")
    subprocess.Popen([str(exe), "--server", "--server-port", str(PUERTO), "--startminimized"],
                     cwd=exe.parent, creationflags=0x08000000 | 0x20)
    fin = time.monotonic() + espera
    while time.monotonic() < fin:
        if servidor_listo():
            return True
        time.sleep(0.5)
    return False


# ---------------- El proceso que sigue la pantalla ----------------

def seguir_pantalla(cliente, fps=FPS, parar=lambda: False):
    actual, ajustes, leidos, limpio = None, None, None, False
    pausa = 1.0 / fps
    while not parar():
        t = time.monotonic()
        if leidos is None or t - leidos >= 0.33:
            ajustes, leidos = leer_ajustes(), t
            limpio = bool(ajustes["apagar_limpio"]) and escritorio_limpio()
        if limpio:
            cliente.color((0, 0, 0))
            time.sleep(0.5)
            continue
        nuevo = color_dominante(captura())
        actual = suavizar(actual, nuevo)
        cliente.color(tuple(round(c * ajustes["brillo"] / 100.0) for c in actual))
        time.sleep(max(0.0, pausa - (time.monotonic() - t)))


# ---------------------------------------------------------------- notas musicales (escritorio Música)
# 2026-12-17, usuario: "quiero que cada color sea una nota musical en este escritorio, tanto las ondas como las luces
# LED". Norbanner (parche luna_notas.rs) escucha lo que suena y escribe ~20 veces por segundo la fuerza de cada nota
# (do..si) en luna_notas.txt, solo mientras corre su análisis. Con el escritorio Música puesto (su visualizador
# "liquido") y notas recientes, los 4 colores de los LED son los de las 4 notas que más suenan; si no, la pantalla.
NOTAS = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "luna_notas.txt"
SHELL = Path(os.environ.get("APPDATA", "")) / "Norbanner" / "shell.json"
# Los mismos colores que luna_notas.rs COLORES (do = rojo ... si = rosa), en 0..255.
COLORES_NOTAS = [(255, 41, 41), (255, 115, 26), (255, 204, 26), (184, 255, 31), (51, 255, 64), (26, 255, 166),
                 (26, 230, 255), (38, 140, 255), (64, 64, 255), (148, 56, 255), (235, 51, 255), (255, 51, 153)]


def leer_notas(ruta=NOTAS, ahora_ms=None, vieja_s=0.6):
    """(nivel, golpe, [12 fuerzas]) si Norbanner las escribió hace menos de `vieja_s`; si no, None."""
    try:
        partes = ruta.read_text(encoding="utf-8").split()
        ms, nivel, golpe, croma = int(partes[0]), float(partes[1]), float(partes[2]), [float(x) for x in partes[3:15]]
    except (OSError, ValueError, IndexError):
        return None
    ahora_ms = time.time() * 1000 if ahora_ms is None else ahora_ms
    if len(croma) != 12 or ahora_ms - ms > vieja_s * 1000:
        return None
    return nivel, golpe, croma


def escritorio_musica(ruta=SHELL):
    """¿Está puesto el escritorio Música? (el único con el visualizador "liquido")."""
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return any(w.get("kind") == "visualizer" and w.get("style") == "liquido"
               for w in d.get("desktop", {}).get("widgets", []))


def tema_puesto(ruta=SHELL):
    """Nombre del escritorio de Luna que está en pantalla, o None."""
    try:
        d = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return nombre_puesto(d.get("desktop", {}))


def nombre_puesto(desk):
    """El escritorio puesto. Dos pueden llevar lo mismo: manda el que Moon dice que eligió el usuario (`current`), salvo que
    lo que se ve sea exactamente otro."""
    actuales = desk.get("widgets") or []
    temas = desk.get("themes") or []
    elegido = next((t for t in temas if t.get("name") and t["name"] == desk.get("current")), None)
    if elegido and (elegido.get("widgets") or []) == actuales:
        return elegido["name"]
    igual = next((t.get("name") for t in temas if t.get("widgets") == actuales), None)
    if igual or elegido:
        return igual or elegido["name"]
    kinds = [w.get("kind") for w in actuales]
    return next((t.get("name") for t in temas
                 if [w.get("kind") for w in t.get("widgets") or []] == kinds), None)


def escritorio_limpio(ruta=SHELL):
    """Limpio: sin widgets. Es el modo suspendido, con las luces apagadas."""
    return tema_puesto(ruta) == "Limpio"


def escritorio_juego(ruta=SHELL):
    """Juego, que también es el escritorio de stream."""
    return tema_puesto(ruta) == "Juego"


# 2026-12-17, usuario: "no importa el wallpaper, las ondas y las luces LED deben combinar con el wallpaper; cada vez
# que lo cambie le diré a Luna que ponga otro, para que no esté escaneando constantemente el wallpaper". Los colores
# del fondo se sacan UNA vez (cuando Luna pone el fondo: fondo.colores_del_fondo, del mismo cuadro del video que usa
# Norbanner) y se guardan aquí. En el escritorio Música los LED ya no capturan la pantalla: usan estos colores, y
# cada nota es un tono de ellos.
PALETA_FONDO = ESTADO.parent / "paleta_fondo.json"


def guardar_paleta_fondo(imagen, ruta=PALETA_FONDO):
    """Los 4 colores principales de la imagen del fondo, guardados para los LED. Devuelve la lista."""
    from PIL import Image
    with Image.open(imagen) as img:
        pixeles = list(img.convert("RGB").resize((64, 36)).getdata())
    colores = [[round(x) for x in c] for c in paleta_pantalla(pixeles)]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"colores": colores, "de": str(imagen)}), encoding="utf-8")
    return colores


def paleta_fondo(ruta=PALETA_FONDO, cuadro=None):
    """Los colores guardados del fondo; si aún no hay (fondo puesto antes de esto), los saca una vez del cuadro."""
    try:
        colores = json.loads(ruta.read_text(encoding="utf-8"))["colores"]
        if len(colores) == 4:
            return [tuple(float(x) for x in c) for c in colores]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        if cuadro is None:
            from .herramientas import fondo
            cuadro = fondo._cuadro_ruta()
        if Path(cuadro).is_file():
            return [tuple(float(x) for x in c) for c in guardar_paleta_fondo(cuadro, ruta)]
    except Exception:  # noqa: BLE001 - sin fondo guardado: los LED siguen con la pantalla
        pass
    return None


# 2026-12-17 modo disco: mientras suena algo, Norbanner escribe los 4 colores del álbum (r g b;...) y las notas de
# los LED salen de ellos; sin música borra el archivo y vuelven los del fondo de pantalla.
PALETA_ALBUM = NOTAS.with_name("luna_paleta_album.txt")


def paleta_album(ruta=PALETA_ALBUM):
    """Los 4 colores del álbum que suena, o None."""
    try:
        colores = [tuple(float(v) for v in p.split()) for p in ruta.read_text(encoding="utf-8").split(";")]
    except (OSError, ValueError):
        return None
    return colores if len(colores) == 4 and all(len(c) == 3 for c in colores) else None


# 2026-12-17 "los colores de las LED deben ser los mismos que las ondas": Norbanner escribe 10 veces por segundo los
# 4 colores con que pinta el mármol (oscuro, tono, medio, brillo); los LED usan esos mismos.
ONDAS = NOTAS.with_name("luna_color_ondas.txt")


def leer_ondas(ruta=ONDAS, ahora_ms=None, vieja_s=0.6):
    """Los 4 colores de las ondas (0..255) si Norbanner los escribió hace menos de `vieja_s`; si no, None."""
    try:
        ms, resto = ruta.read_text(encoding="utf-8").split(" ", 1)
        colores = [tuple(float(v) for v in c.split()) for c in resto.split(";")]
        ms = int(ms)
    except (OSError, ValueError):
        return None
    ahora_ms = time.time() * 1000 if ahora_ms is None else ahora_ms
    if len(colores) != 4 or any(len(c) != 3 for c in colores) or ahora_ms - ms > vieja_s * 1000:
        return None
    return colores


def notas_del_fondo(paleta):
    """12 colores, uno por nota, todos distintos y todos del fondo (2026-12-17: "los colores de cada nota deben ser
    diferentes" y luego "los colores deben ser los que están de fondo de pantalla"): los 4 colores del fondo, cada
    uno en 3 luces (oscuro, medio, claro). Notas vecinas cambian de color; cada 4 notas, de luz. Igual que color_nota
    en luna_widgets.rs. Los LED hacen degradado entre las 2 notas que más suenan; la pantalla no."""
    import colorsys
    salida = []
    for i in range(12):
        h, _, s = colorsys.rgb_to_hls(*(c / 255.0 for c in paleta[i % 4]))
        luz = (0.34, 0.5, 0.66)[(i // 4) % 3]
        salida.append(tuple(round(v * 255.0, 3) for v in colorsys.hls_to_rgb(h, luz, min(max(s, 0.35), 0.85))))
    return salida


def colores_musicales(notas, colores, ondas=None):
    """Las doce notas tienen posición fija y la más fuerte usa el tono publicado por la pantalla."""
    nivel, _, croma = notas
    if nivel <= 0.01 or max(croma) <= 0.1:
        return None
    principal = max(range(12), key=croma.__getitem__)
    pico = croma[principal]
    salida = []
    for i, fuerza in enumerate(croma):
        tono = ondas[1] if ondas and i == principal else colores[i]
        intensidad = (min(1.0, fuerza / pico) if fuerza > 0.1 else 0.0)
        salida.append(tuple(v * intensidad for v in tono))
    return salida


# 2026-12-18, usuario: "las luces tienen dos funciones, una con música y otra sin música: con música reflejan el color
# del álbum o canción; sin música el color que estoy viendo en pantalla en arcoíris, cada LED reflejando un color
# distinto". Ya no depende de estar en el escritorio Música sino de que algo suene.
def hay_musica(cancion, musica_audio, suena=None):
    """¿Suena una canción? Lo que diga Moon (genero.sonando) si lo sabe; si no, que haya canción y salga sonido."""
    if suena is not None:
        return suena
    return bool(cancion) and musica_audio > 0.5


_PORTADAS = {}


def paleta_portada(titulo, artista, catalogo=None, bajar=None):
    """Los 4 colores de la portada de la canción (de la que Luna guarda en su catálogo), o None mientras no la tenga
    (la baja una vez en otro hilo)."""
    import threading
    from . import genero
    artista = (artista or "").split(" — ")[0].strip()
    clave = (titulo, artista)
    if clave in _PORTADAS:
        return _PORTADAS[clave]
    info = (catalogo if catalogo is not None else genero._leer_catalogo()).get(genero._clave_catalogo(titulo, artista))
    if info is None:
        _PORTADAS[clave] = None
        threading.Thread(target=lambda: (genero.catalogo(titulo, artista, bajar=bajar), _PORTADAS.pop(clave, None)),
                         daemon=True).start()
        return None
    paleta = None
    if info.get("portada"):
        try:
            from PIL import Image
            with Image.open(info["portada"]) as im:
                paleta = paleta_pantalla(list(im.convert("RGB").resize((32, 32)).getdata()))
        except Exception:  # noqa: BLE001 - portada dañada o sin PIL: se queda la pantalla
            paleta = None
    _PORTADAS[clave] = paleta
    return paleta


def arcoiris(paleta, n=12):
    """`n` colores, todos distintos: los colores de la pantalla (ordenados por tono) unidos dando la vuelta a la
    rueda de color hacia adelante, así entre uno y otro salen los tonos intermedios como arcoíris. Pantalla de un
    solo tono = la rueda completa empezando en ese color."""
    import colorsys
    hsv = sorted((colorsys.rgb_to_hsv(*(max(0.0, min(255.0, v)) / 255.0 for v in c)) for c in paleta),
                 key=lambda c: c[0])
    saltos = [((hsv[(i + 1) % len(hsv)][0] - hsv[i][0]) % 1.0) for i in range(len(hsv))]
    if sum(saltos) < 1e-6:  # ordenados por tono, los saltos suman una vuelta; todos iguales = 0
        saltos[-1] = 1.0
    total = sum(saltos)
    salida = []
    for j in range(n):
        x = j / n * total
        i = 0
        while i < len(saltos) - 1 and x > saltos[i]:
            x -= saltos[i]
            i += 1
        t = x / saltos[i] if saltos[i] else 0.0
        h = (hsv[i][0] + saltos[i] * t) % 1.0
        s = max(0.75, hsv[i][1] + (hsv[(i + 1) % len(hsv)][1] - hsv[i][1]) * t)
        salida.append(tuple(round(v * 255.0, 3) for v in colorsys.hsv_to_rgb(h, min(s, 1.0), 1.0)))
    return salida


def efecto_vivo(cliente, fps=FPS, parar=lambda: False, vuelta_s=6.0):
    """Recomendado (2026-12-16, "me gustaria que tubieran un efecto"): los colores de izquierda/centro/derecha de la
    pantalla giran por los anillos y tiras (una vuelta cada `vuelta_s`) y el brillo pulsa con el sonido."""
    import threading
    from . import genero
    # La pantalla (~90 ms por captura) va en su hilo; el sonido y las luces a 30 por segundo para que se noten los
    # cambios cortos del sonido.
    fps = max(fps, 30)
    viva = {"paleta": [tuple(map(float, c)) for c in paleta_pantalla(captura())]}  # 4 colores, uno por cuarto

    def pantalla():
        # Cambio LENTO de color (2026-12-16): cada color va hacia el de la pantalla con una constante de tiempo de
        # `transicion_s` (en ~3 s llega al 95 %). En decimales: redondeado, un paso tan chico se quedaba en 0.
        antes = time.monotonic()
        while not parar():
            try:
                if viva.get("limpio") or viva.get("fondo"):
                    time.sleep(0.5)
                    antes = time.monotonic()
                    continue
                if viva.get("juego"):
                    viva["captura_juego"] = captura_juego()
                    time.sleep(1.0 / FPS)
                    antes = time.monotonic()
                    continue
                nuevos = emparejar(viva["paleta"], paleta_pantalla(captura()))
                ahora = time.monotonic()
                a = acercar(ahora - antes, leer_ajustes()["transicion_s"])
                antes = ahora
                viva["paleta"] = [tuple(x + (y - x) * a for x, y in zip(c, n))
                                  for c, n in zip(viva["paleta"], nuevos)]
                time.sleep(1.0 / FPS)
            except (OSError, RuntimeError, ValueError):
                time.sleep(0.5)
                antes = time.monotonic()

    threading.Thread(target=pantalla, daemon=True).start()
    pulso = Pulso()
    pico = medidor_audio()
    pausa = 1.0 / fps
    fase = 0.0
    leidos = None
    publicado = None
    color_publicado = None
    anterior = time.monotonic()
    musica, visto_escritorio = False, None
    de_notas = None  # la paleta por notas, suavizada (rápida: las notas cambian en fracciones de segundo)
    while not parar():
        t = time.monotonic()
        if leidos is None or t - leidos >= 1.0:  # lo que muevas en el panel (o Luna) se nota en un segundo
            ajustes, leidos = leer_ajustes(), t
            vent = {**leer_ventiladores(), "abajo_brillo": ajustes["abajo"] / 100.0,
                    "cada_led": bool(ajustes["cada_led"])}
        if visto_escritorio is None or t - visto_escritorio >= 1.0:
            # 2026-12-19: Limpio apaga las LED. Juego (también stream) copia la pantalla. Música sigue con las notas.
            visto_escritorio = t
            limpio = bool(ajustes.get("apagar_limpio", 1)) and escritorio_limpio()
            viva["limpio"] = limpio
            if limpio:
                cliente.color((0, 0, 0))
                if publicado is None or t - publicado >= 2:
                    _publicar(cliente, "apagado limpio")
                    publicado = t
                time.sleep(1.0)
                continue
            # 2026-12-18: con música = colores del álbum (en Música los da Norbanner; en otros escritorios, la
            # portada); sin música = la pantalla en arcoíris (cada LED otro color).
            cancion = genero.leer_cancion()
            suena = hay_musica(cancion, pulso.musica, genero.sonando())
            en_musica = escritorio_musica()
            album = None
            # Juego o stream, o el escritorio Juego aunque todavía no haya partida: la pantalla manda.
            viva["juego"] = not en_musica and (escritorio_juego() or en_juego())
            if viva["juego"] and "captura_juego" not in viva:
                viva["captura_juego"] = captura_juego()
            elif not viva["juego"]:
                viva.pop("captura_juego", None)
            if suena and not viva["juego"]:
                album = paleta_album() if en_musica else None
                if not album and cancion:
                    album = paleta_portada(cancion[0], cancion[1])
            musica = en_musica and not viva["juego"]  # las muestras recientes de Norbanner confirman la reproducción
            fondo = album
            viva["fondo"] = fondo
            base_notas = fondo or (paleta_fondo() if musica and PALETA_FONDO.is_file() else None)
            notas_fondo = notas_del_fondo(base_notas) if base_notas else COLORES_NOTAS
        notas = leer_notas() if musica else None
        ondas = leer_ondas() if notas else None
        objetivo = colores_musicales(notas, notas_fondo, ondas) if notas else None
        if objetivo is None:
            de_notas = None
        else:
            de_notas = objetivo if de_notas is None else [
                _mezcla(antes, ahora, 0.35) for antes, ahora in zip(de_notas, objetivo)]
        pulso.base = ajustes["silencio"] / 100.0
        pulso.reposo = ajustes["sin_musica"] / 100.0
        maximo = ajustes["brillo"] / 100.0
        vuelta = ajustes.get("vuelta_s") or vuelta_s
        fase = (fase + (t - anterior) / vuelta) % 1.0  # sin saltos al cambiar la velocidad
        anterior = t
        sin_musica = not (de_notas or viva.get("fondo"))
        juego = viva.get("juego")
        imagen, tono = viva["captura_juego"] if juego else (None, None)
        paleta = de_notas or viva.get("fondo") or arcoiris(viva["paleta"], 12)
        vent_actual = {**vent, "cada_led": sin_musica or bool(de_notas) or vent["cada_led"]}
        brillo = pulso(pico())
        blanco = ajustes["destello"] / 100.0 * pulso.musica  # sin música no hay destello: los colores puros
        if juego:  # los colores de la pantalla tal cual: brillo fijo, sin pulso ni destello
            brillo, blanco = 1.0, 0.0
        if de_notas:
            blanco = 0.0  # conserva los tonos y las intensidades de las notas
        zonas = getattr(cliente, "zonas", None) or [[n] for n in cliente.leds]
        nombres = getattr(cliente, "nombres", None) or [[""] * len(z) for z in zonas]
        fase_led = 0.0 if de_notas else fase

        def dispositivo(i, n):
            if juego:
                if sum(zonas[i]) != n:
                    return leds_de_pantalla(imagen, n, maximo)
                return [rgb for nombre, z in zip(nombres[i], zonas[i]) for rgb in
                        leds_de_pantalla(imagen, z, maximo, vent if nombre == vent["zona"] else None)]
            if sum(zonas[i]) != n:
                return cuartos(paleta, n, fase_led, brillo=brillo * maximo)
            salida = []
            for nombre, z in zip(nombres[i], zonas[i]):
                salida += (zona_con_ventiladores(paleta, z, fase_led, brillo * maximo, vent_actual)
                           if nombre == vent["zona"] else cuartos(paleta, z, fase_led, brillo=brillo * maximo))
            return salida
        cliente.colores(lambda i, n: destello(dispositivo(i, n), brillo, max_blanco=blanco))
        color_teclado = tuple(round(c * maximo) for c in tono) if juego else None
        cambio_teclado = color_teclado != color_publicado and (
            color_teclado is None or color_publicado is None or t - publicado >= 0.25)
        if publicado is None or cambio_teclado or t - publicado >= 2:
            origen = ("pantalla juego" if juego else "notas" if de_notas else "portada" if album else "fondo" if fondo
                      else "pantalla arcoiris")
            _publicar(cliente, origen, color_teclado)
            publicado, color_publicado = t, color_teclado
        time.sleep(max(0.0, pausa - (time.monotonic() - t)))


def con_la_musica():
    """2026-12-23, usuario: "agrégale las conexiones de las luces": en el escritorio Música, con Sona sonando, las luces
    son del diseño (sus colores, moviéndose con las notas), salvo que se elija la pantalla en sus ajustes."""
    from . import estilo_musica, genero
    return bool(escritorio_musica() and genero.leer_reproduccion_sona() and genero.sonando() and not en_juego()
                and estilo_musica.leer()["luces"] == "musica")


def hasta(cambio, espera_s=0.0, cada_s=0.5, ahora=time.monotonic):
    """Un `parar()` que revisa `cambio` cada tanto, exige que dure `espera_s` (al cambiar de canción hay un hueco) y,
    una vez que dice que sí, ya no se arrepiente: así terminan también los hilos de ese modo."""
    e = {"visto": -1e9, "desde": None, "fin": False}

    def parar():
        t = ahora()
        if not e["fin"] and t - e["visto"] >= cada_s:
            e["visto"] = t
            if not cambio():
                e["desde"] = None
            else:
                e["desde"] = t if e["desde"] is None else e["desde"]
                e["fin"] = t - e["desde"] >= espera_s
        return e["fin"]
    return parar


def espejo_y_musica(cliente):
    while True:
        seguir_espejo(cliente, parar=hasta(con_la_musica))
        efecto_vivo(cliente, parar=hasta(lambda: not con_la_musica(), espera_s=3.0))


def diseno_y_musica(cliente):
    """Las luces que diseñó Moon para el fondo. Solo cambian con un video o en Música, y si Moon así lo decidió."""
    from . import luces_diseno
    while True:
        luces_diseno.seguir(cliente, parar=hasta(luces_diseno.momento, espera_s=1.0, cada_s=1.0))
        que = luces_diseno.momento()
        if que:
            sigue = hasta(lambda: luces_diseno.momento() != que, espera_s=3.0)
            (efecto_vivo if que == "musica" else seguir_espejo)(cliente, parar=sigue)


def _publicar(cliente, origen, rgb_teclado=None):
    """El pulso: dice que las luces siguen vivas y de dónde sale su color (y el del teclado)."""
    datos = {"token": os.environ.get("LUNA_TOKEN_LUCES"), "escrita": int(time.time() * 1000),
             "leds": sum(cliente.leds), "origen": origen}
    if rgb_teclado is not None:
        datos["rgb_teclado"] = rgb_teclado
    tmp = PULSO_LED.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(datos), encoding="utf-8")
        os.replace(tmp, PULSO_LED)
    except OSError:
        pass


def colores_efecto(nombres, zonas, ajustes, vent, vueltas, brillo, sonido):
    """Los LED de un dispositivo con el efecto elegido: cada ventilador el suyo, o uno solo entre todos (`juntos`)."""
    paleta = [tuple(map(float, hex_a_rgb(c))) for c in ajustes["paleta"]]

    def pinta(n):
        return luces_efectos.pintar(ajustes["efecto"], n, vueltas, paleta, brillo, bool(ajustes["al_reves"]), sonido)

    salida = []
    for nombre, z in zip(nombres, zonas):
        anillos = min(vent["cantidad"], z // max(1, vent["leds"])) if nombre == vent["zona"] and not ajustes["juntos"] else 0
        for _ in range(anillos):
            salida += pinta(vent["leds"])
        salida += pinta(z - anillos * vent["leds"])
    return salida


def efecto_elegido(cliente, parar=lambda: False, fps=30):
    """Modo efecto (2026-12-21): la animación y los colores que el usuario eligió. Relee los ajustes 3 veces por segundo, así
    lo que mueve en Construir se ve al momento."""
    ajustes, vent, leidos, publicado, limpio = None, None, None, None, False
    pulso, pico = Pulso(), None
    vueltas, anterior, sonido = 0.0, time.monotonic(), 0.0
    while not parar():
        t = time.monotonic()
        if leidos is None or t - leidos >= 0.33:
            ajustes, vent, leidos = leer_ajustes(), leer_ventiladores(), t
            limpio = bool(ajustes["apagar_limpio"]) and escritorio_limpio()
        if publicado is None or t - publicado >= 2:
            _publicar(cliente, "apagado limpio" if limpio else f"efecto {ajustes['efecto']}")
            publicado = t
        vueltas += (t - anterior) / ajustes["vuelta_s"]
        anterior = t
        if limpio:
            cliente.color((0, 0, 0))
            time.sleep(0.5)
            continue
        brillo = ajustes["brillo"] / 100.0
        if ajustes["con_musica"] or ajustes["efecto"] == "medidor":
            pico = pico or medidor_audio()
            pulso.base, pulso.reposo = ajustes["silencio"] / 100.0, ajustes["sin_musica"] / 100.0
            con_sonido = pulso(pico())
            sonido = pulso.nivel
            brillo *= con_sonido if ajustes["con_musica"] else 1.0
        zonas = getattr(cliente, "zonas", None) or [[n] for n in cliente.leds]
        nombres = getattr(cliente, "nombres", None) or [[""] * len(z) for z in zonas]

        def dispositivo(i, n):
            z = zonas[i] if sum(zonas[i]) == n else [n]
            return colores_efecto(nombres[i] if z is zonas[i] else [""], z, ajustes, vent, vueltas, brillo, sonido)
        cliente.colores(dispositivo)
        quieto = not luces_efectos.EFECTOS[ajustes["efecto"]][4] and not ajustes["con_musica"]
        time.sleep(max(0.0, (0.33 if quieto else 1.0 / fps) - (time.monotonic() - t)))


def _guardar(estado):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")


def leer_estado():
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def corriendo():
    pid = leer_estado().get("pid")
    if not pid:
        return False
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True)
    return r.returncode == 0 and str(pid).encode("ascii") in r.stdout.split()


def iniciar(modo="pantalla", color=None):
    """Arranca el proceso de luces (pythonw -m luna.luces ...) si no está; devuelve un texto para el usuario."""
    if not abrir_servidor():  # antes de detener(): si falla, el modo guardado se queda para reintentar
        raise RuntimeError("OpenRGB no abrió su servidor (puerto 6742).")
    detener()
    if modo != "diseno":
        from . import vhub_teclado
        vhub_teclado.soltar_diseno()
    raiz = Path(__file__).resolve().parent.parent
    pyw = raiz / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.is_file():
        pyw = Path(sys.executable).with_name("pythonw.exe")
    args = [str(pyw), "-m", "luna.luces", modo] + ([color] if color else [])
    # NORMAL_PRIORITY_CLASS: la vigía corre en prioridad mínima y sus hijos la heredarían (la ola se trabaría)
    from secrets import token_hex

    token = token_hex(12)
    p = subprocess.Popen(args, cwd=raiz, creationflags=0x08000000 | 0x20,
                         env={**os.environ, "LUNA_TOKEN_LUCES": token})
    _guardar({"pid": p.pid, "modo": modo, "color": color, "token": token})
    return {"pantalla": "Las luces siguen la pantalla.",
            "diseno": "Cada parte lleva el efecto y los colores que Moon diseñó para tu fondo.",
            "espejo": ("Cada LED refleja su propia parte de la pantalla; en el escritorio Música, con Sona sonando, toman los "
                       "colores del diseño y se mueven con las notas."),
            "vivo": ("Las luces en modo vivo: con música toman los colores del álbum que suena; sin música, los de la "
                     "pantalla en arcoíris (cada LED de un color distinto). El brillo pulsa con el sonido. En modo "
                     "juego copian lo que ves en pantalla, de izquierda a derecha."),
            "efecto": f"Luces con el efecto {luces_efectos.EFECTOS[leer_ajustes()['efecto']][1]}.",
            "apagar": "Luces apagadas."}.get(modo, f"Luces en {color}.")


def detener():
    pid = leer_estado().get("pid")
    if pid and corriendo():
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    _guardar({})
    return "Luna ya no maneja las luces."


def hex_a_rgb(texto):
    t = texto.lstrip("#")
    return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))


def conectar(espera=120, pausa=4.0, abrir=OpenRGB):
    """Al prender la PC, OpenRGB abre su puerto ANTES de terminar de buscar la placa y la tarjeta: conectarse ahí
    da 0 LEDs (o solo un dispositivo) para siempre. Se espera a que el conteo salga igual dos veces seguidas."""
    fin, antes = time.monotonic() + espera, None
    while True:
        try:
            c = abrir()
        except OSError:  # OpenRGB ocupado detectando (se vio un "timed out" 2026-12-16): otra vez
            if time.monotonic() >= fin:
                raise
            time.sleep(pausa)
            continue
        n = len(c.leds)
        if n and n == antes:
            return c
        if time.monotonic() >= fin:
            c.cerrar()
            raise RuntimeError("OpenRGB no encontró dispositivos con LED para controlar.")
        antes = n
        c.cerrar()
        time.sleep(pausa)


def configurar(modo="vivo"):
    """Al instalar (2026-12-20): abre OpenRGB con su servidor, completa las tiras ARGB sin tamaño y deja las luces en
    `modo` (la vigía lo vuelve a poner en cada inicio de sesión). Lanza un error si no hay LEDs que mover."""
    if not abrir_servidor(espera=90):
        raise RuntimeError("OpenRGB no abrió su servidor (puerto 6742).")
    c = conectar()
    try:
        ajustadas = c.completar_zonas()
    finally:
        c.cerrar()
    if ajustadas:
        time.sleep(3)
    c = conectar()
    dispositivos, total = sum(1 for n in c.leds if n), sum(c.leds)
    c.cerrar()
    if not total:
        raise RuntimeError("OpenRGB no encontró LEDs que controlar en esta PC.")
    texto = iniciar(modo)
    return (f"OpenRGB: {dispositivos} dispositivo(s) con {total} LEDs"
            + (f"; puse {ZONA_ARGB} LEDs a {ajustadas} tira(s) ARGB que no tenían tamaño (si tus ventiladores "
               "tienen otro número, cámbialo en OpenRGB)" if ajustadas else "") + f". {texto}")


# ---------------- Volver a poner lo guardado (2026-12-16: "no inició su configuración como la guardamos") ----------

_restaurado = {"apagar": False}


def restaurar():
    """Lo llama la vigía (al iniciar sesión y cada minuto): si Luna tenía las luces y el proceso no está (reinicio,
    se cerró OpenRGB, falló), lo vuelve a arrancar con el modo guardado. 'soltar' borra el estado: ahí no se toca.
    Devuelve un texto si hizo algo."""
    e = leer_estado()
    modo = e.get("modo")
    if not modo or corriendo():
        return None
    if modo == "apagar":  # apagar no se queda corriendo: se pone una vez por sesión
        if _restaurado["apagar"]:
            return None
        _restaurado["apagar"] = True
    return "Luces: " + iniciar(modo, e.get("color"))


def main(args):
    cliente = conectar()
    try:
        if args[:1] == ["fijo"] and len(args) == 2:
            cliente.color(hex_a_rgb(args[1]))
            while True:  # se queda para que el estado diga que Luna las tiene
                time.sleep(60)
        elif args[:1] == ["apagar"]:
            cliente.color((0, 0, 0))
        elif args[:1] == ["vivo"]:
            efecto_vivo(cliente)
        elif args[:1] == ["espejo"]:
            espejo_y_musica(cliente)
        elif args[:1] == ["diseno"]:
            diseno_y_musica(cliente)
        elif args[:1] == ["efecto"]:
            efecto_elegido(cliente)
        else:
            seguir_pantalla(cliente)
    finally:
        cliente.cerrar()


if __name__ == "__main__":
    main(sys.argv[1:])
