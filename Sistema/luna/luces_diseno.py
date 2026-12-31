"""Las luces que diseña Moon (2026-12-30, usuario: "Moon debe diseñar el efecto y diseño de las leds también, tanto de teclado, ratón,
computadora, ventiladores, gráfica, etc").

Ollama elige para cada parte de ESTA PC su efecto, sus colores (de los que tiene el fondo), su velocidad y su brillo. El diseño
viaja con el del escritorio (widgets_fondo.puesto): al cancelar o deshacer, las luces regresan con él.

"En modo juego o trabajo Moon debe tener el diseño y efecto relacionado con el wallpaper para no gastar nada; solo al ver
películas, videos o modo música es cambiable, pero Moon debe decidir el diseño": con un juego o un programa al frente cada aparato
hace solo un efecto suyo (corre en su chip) con los colores del diseño. Con un video o en Música, lo que Moon haya escogido.
"""
import colorsys
import time

VELOCIDAD = {"lenta": 24.0, "media": 12.0, "rapida": 6.0}  # segundos por vuelta
BRILLO = {"tenue": 0.35, "medio": 0.65, "fuerte": 1.0}
RAPIDEZ = {"lenta": 0.0, "media": 0.5, "rapida": 1.0}
CUADROS = 20


def _tanto(v, palabras):
    # 0 a 1: lo que la persona puso con un deslizador (1 a 100), o la palabra que escogió Moon.
    return palabras[v] if isinstance(v, str) else min(max(v, 0), 100) / 100.0


def fuerza_de(luz):
    return _tanto(luz["brillo"], BRILLO)


def segundos_de(luz):
    v = luz["velocidad"]
    # De 60 a 1.5 segundos por vuelta; proporcional, para que cada paso del deslizador se note igual.
    return VELOCIDAD[v] if isinstance(v, str) else 60.0 * (1.5 / 60.0) ** _tanto(v, {})


def rapidez_de(luz):
    return _tanto(luz["velocidad"], RAPIDEZ)


COLOR_POR_LED = 0x20  # bandera de OpenRGB: ese efecto del aparato acepta nuestros colores
VIDEOS = {"pantalla": "copian la escena del video alrededor de la pantalla", "diseno": "siguen con el diseño del fondo"}
MUSICA = {"notas": "toman los colores de la portada y se mueven con las notas", "diseno": "siguen con el diseño del fondo"}
# Tipos de aparato de OpenRGB.
TIPOS = {0: "placa", 1: "memoria", 2: "grafica", 3: "enfriador", 4: "tiras", 5: "teclado", 6: "raton", 7: "tapete", 8: "audifonos",
         9: "base_audifonos", 10: "control", 11: "lampara", 12: "bocinas", 14: "disco", 15: "gabinete"}
QUE_ES = {"placa": "las luces de la placa madre, adentro", "ventiladores": "los anillos de los ventiladores: lo que más se ve", "tiras":
          "las tiras del gabinete", "grafica": "el logo de la tarjeta de video", "teclado": "las teclas, frente a la persona", "raton":
          "el ratón", "memoria": "las memorias RAM"}
NOMBRE_DE = {"placa": "Placa madre", "ventiladores": "Ventiladores", "tiras": "Tiras", "grafica": "Tarjeta de video", "teclado": "Teclado",
             "raton": "Ratón", "memoria": "Memorias", "audifonos": "Audífonos", "base_audifonos": "Base de audífonos"}
SIN = ("arcoiris", "medidor")  # el arcoíris no usa los colores del fondo; el medidor necesita música
NOMBRES = ((15, "rojo"), (45, "naranja"), (70, "amarillo"), (165, "verde"), (200, "celeste"), (260, "azul"), (295, "morado"), (340, "rosa"), (361, "rojo"))


def colores_del_fondo(foto):
    """{nombre: (r, g, b)} de lo que más llama la atención en el fondo, como lo puede enseñar un LED (vivo), del que más al que menos."""
    from PIL import Image
    img = Image.open(foto).convert("RGB")
    img.thumbnail((160, 90))
    pixeles = list(img.getdata())
    pesos, blanco, negro = {}, 0, 0
    for r, g, b in pixeles:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if v < 0.18:
            negro += 1
        elif s < 0.15 and v > 0.75:
            blanco += 1
        elif s > 0.4 and v > 0.3:
            nombre = next(n for tope, n in NOMBRES if h * 360 < tope)
            p = pesos.setdefault(nombre, [0.0, 0.0, 0.0, 0.0])
            w = s * s * v
            for i, x in enumerate((w, w * r, w * g, w * b)):
                p[i] += x
    total = sum(p[0] for p in pesos.values()) or 1.0
    salida = {}
    for nombre, (w, r, g, b) in sorted(pesos.items(), key=lambda x: -x[1][0]):
        if w / total < 0.05:
            continue
        h, _, _ = colorsys.rgb_to_hsv(r / w / 255, g / w / 255, b / w / 255)
        salida[nombre] = tuple(round(255 * c) for c in colorsys.hsv_to_rgb(h, 1.0, 1.0))
    if blanco > 0.03 * len(pixeles) or not salida:
        salida["blanco"] = (255, 255, 255)
    if negro > 0.03 * len(pixeles):
        salida["negro"] = (0, 0, 0)
    return salida


def partes(cliente, vent):
    """[(parte, aparato, zona)] de todo lo que OpenRGB controla en esta PC."""
    salida = []
    for i, n in enumerate(cliente.leds):
        que = TIPOS.get(cliente.tipos[i], "otras")
        zonas = cliente.zonas[i] if sum(cliente.zonas[i]) == n else [n]
        for z, leds in enumerate(zonas):
            if not leds:
                continue
            nombre = cliente.nombres[i][z] if len(zonas) == len(cliente.nombres[i]) else ""
            # En la placa, los conectores de varias luces llevan los ventiladores o tiras.
            parte = "ventiladores" if que == "placa" and nombre == vent["zona"] else "tiras" if que == "placa" and leds >= 12 else que
            salida.append((parte, i, z))
    return salida


def suyos(modos):
    """Los efectos que un aparato hace solo con los colores que le demos."""
    return [m[0] for m in modos if m[1] & COLOR_POR_LED and m[0] not in ("Direct", "Off")]


def esta_pc():
    """(partes con luces, {aparato: efectos que hace solo}), sin abrir nada que no esté abierto."""
    from . import luces, vhub_teclado
    hay, solos = [], {}
    try:
        if luces.servidor_listo():
            c = luces.OpenRGB()
            try:
                hay = [p for p, _, _ in partes(c, luces.leer_ventiladores())]
                solos = {TIPOS.get(t, "otras"): suyos(m) for t, m in zip(c.tipos, c.modos) if suyos(m)}
            finally:
                c.cerrar()
    except (OSError, ValueError):
        pass
    try:
        if vhub_teclado.leer_luces():
            hay.append("teclado")
    except OSError:
        pass
    return list(dict.fromkeys(hay)), solos


def disenar(preguntar, ve, rumbo, colores, hay, ya=()):
    """{parte: {efecto, colores, velocidad, brillo}} que elige el modelo, o {} si no contestó o no hay luces. `ya` = los de otras propuestas."""
    from typing import Literal
    from pydantic import create_model, Field
    from . import luces_efectos, vhub_teclado
    if not hay or not colores:
        return {}
    efectos = {k: v[2] for k, v in luces_efectos.EFECTOS.items() if k not in SIN}
    Color = Literal[tuple(colores)]
    # Negro es apagado: de único color dejaría la parte sin luz.
    Vivo = Literal[tuple(c for c in colores if c != "negro")]
    campos, usados = {}, {}
    for parte in hay:
        suyos = vhub_teclado.EFECTOS if parte == "teclado" else efectos
        usados[parte] = {d.get(parte, {}).get("efecto") for d in ya}
        libres = [e for e in suyos if e not in usados[parte]]
        campos[parte] = (create_model(f"Luz_{parte}", efecto=(Literal[tuple(libres if len(libres) > 1 else suyos)], ...), color=(Vivo, ...),
                                      otros_colores=(list[Color], Field(max_length=2)), velocidad=(Literal[tuple(VELOCIDAD)], ...),
                                      brillo=(Literal[tuple(BRILLO)], ...)), ...)
    r = preguntar(
        ve + "Tú diseñas también las luces LED de la PC, para que la escena del fondo se salga de la pantalla. " + rumbo
        + "Colores del fondo, del que más llama la atención al que menos: " + ", ".join(colores) + " (negro = apagado).\n"
        + "Partes con luz en esta PC:\n" + "\n".join(f"- {p}: {QUE_ES.get(p, p)}" for p in hay)
        + "\nEfectos:\n" + "\n".join(f"- {k}: {v}" for k, v in efectos.items())
        + ("\nEfectos del teclado:\n" + "\n".join(f"- {k}: {v[1]}" for k, v in vhub_teclado.EFECTOS.items()) if "teclado" in hay else "")
        + "\nPiensa en qué se mueve en esa escena y cómo, y que cada parte cuente algo de ella. Todas deben sentirse del mismo diseño, "
          "pero no pongas el mismo efecto en todas. Lo que está frente a la persona no debe distraer.",
        create_model("Luces", **campos))
    return {p: {"efecto": x["efecto"], "colores": list(dict.fromkeys([x["color"], *x["otros_colores"]])), "velocidad": x["velocidad"],
                "brillo": x["brillo"], "rgb": [list(colores[c]) for c in dict.fromkeys([x["color"], *x["otros_colores"]])]}
            for p, x in (r or {}).items()}


def disenar_todo(preguntar, ve, rumbo, luz, ya=()):
    """El diseño completo: {partes, solas, videos, musica}, o {} si no hay luces o el modelo no contestó."""
    from typing import Literal
    from pydantic import create_model
    partes_ = disenar(preguntar, ve, rumbo, luz["colores"], luz["partes"], [d.get("partes") or {} for d in ya])
    if not partes_:
        return {}
    dicho = "; ".join(f"{p}: {d['efecto']} en {', '.join(d['colores'])}" for p, d in partes_.items())
    salida = {"partes": partes_, "solas": {}, "videos": "diseno", "musica": "diseno"}
    if luz["solos"]:
        r = preguntar(
            ve + f"Ya diseñaste las luces LED de la PC con esa escena: {dicho}.\nMientras la persona juega o trabaja, cada aparato hace solo un "
            "efecto suyo, con esos mismos colores, para no gastar nada de la PC. Escoge el que más se parezca a tu diseño y no distraiga.\n"
            + "\n".join(f"- {a}{' (también mueve los ventiladores y las tiras)' if a == 'placa' else ''}: {', '.join(e)}" for a, e in luz["solos"].items()),
            create_model("Solas", **{a: (Literal[tuple(e)], ...) for a, e in luz["solos"].items()}))
        salida["solas"] = dict(r or {})
    r = preguntar(
        ve + f"Ya diseñaste las luces LED de la PC con esa escena: {dicho}.\nDecide qué hacen en estos dos momentos.\nAl ver una película o un "
        "video:\n" + "\n".join(f"- {k}: {v}" for k, v in VIDEOS.items()) + "\nAl oír música en su escritorio de Música:\n"
        + "\n".join(f"- {k}: {v}" for k, v in MUSICA.items()),
        create_model("Momentos", videos=(Literal[tuple(VIDEOS)], ...), musica=(Literal[tuple(MUSICA)], ...)))
    return {**salida, **(r or {})}


_puesto = {"fecha": None, "luces": {}}


def actual():
    """Las luces del diseño puesto (o del que se prueba en Construir). Solo relee si algo cambió."""
    from .herramientas import estilos, norbanner, widgets_fondo
    fecha = tuple(r.stat().st_mtime_ns if r.exists() else 0 for r in (norbanner.RUTA, widgets_fondo.ADAPTADO, widgets_fondo.PROPUESTAS, estilos.MEZCLA))
    if fecha != _puesto["fecha"]:
        puesto = widgets_fondo.puesto()
        nuevas = (puesto.get("diseno") or {}).get("luces")
        if nuevas:  # lo que la persona combinó en Construir va encima
            nuevas = {**nuevas, "partes": {**(nuevas.get("partes") or {}), **estilos.mezcla(puesto)}}
        _puesto.update(fecha=fecha, luces=nuevas or _puesto["luces"])
    return _puesto["luces"]


def viendo_video():
    """Un programa al frente pide la pantalla encendida: un video o una película (los juegos se descartan antes)."""
    from . import actividad
    return trabajando() and bool(actividad.piden_despierta() & 2)


def momento():
    """"musica" o "video" si ahora las luces dejan el diseño del fondo porque Moon así lo decidió; si no, None."""
    from . import luces
    if luces.en_juego():
        return None
    d = actual()
    if d.get("musica") == "notas" and luces.con_la_musica():
        return "musica"
    if d.get("videos") == "pantalla" and viendo_video():
        return "video"
    return None


def pintar(diseno, zona, parte, leds, vent, vueltas, brillo, quieto=False):
    """Los colores de una zona. `quieto`: sus colores sin movimiento (el aparato los mueve solo)."""
    from . import luces_efectos
    d = diseno.get(parte) or next((diseno[p] for p in ("ventiladores", "placa") if p in diseno), None)
    if not d:
        return [(0, 0, 0)] * leds
    paleta = [tuple(map(float, c)) for c in d["rgb"]]
    vivos = [c for c in paleta if any(c)] or paleta
    efecto, colores = ("degradado", vivos) if quieto else (d["efecto"], paleta)
    fuerza, v = brillo * fuerza_de(d), vueltas / segundos_de(d)
    salida, al_reves = [], d.get("al_reves") and not quieto

    def una(n, fase):
        c = luces_efectos.pintar(efecto, n, fase, colores, fuerza)
        return c[::-1] if al_reves else c
    if zona == vent["zona"] and parte == "ventiladores":
        for k in range(min(vent["cantidad"], leds // max(1, vent["leds"]))):  # uno tras otro, no todos iguales
            salida += una(vent["leds"], v + k / max(1, vent["cantidad"]))
    return salida + una(leds - len(salida), v)


def trabajando():
    """¿La persona está en un programa y no en el escritorio?"""
    import ctypes
    from .herramientas import norbanner
    if norbanner.en_obra():  # en Construir se escogen las luces: se tienen que ver como quedan en el escritorio
        return False
    u = ctypes.windll.user32
    clase = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(u.GetForegroundWindow(), clase, 64)
    return clase.value not in ("", "Progman", "WorkerW", "Shell_TrayWnd", "MoonShellSurface", "Moon", "Windows.UI.Core.CoreWindow",
                               "XamlExplorerHostIslandWindow")


def _solos(cliente, d, lienzo):
    """Cada aparato hace su efecto solo, con los colores del diseño; el que no sabe se queda pintado, quieto."""
    for i, tipo in enumerate(cliente.tipos):
        que = TIPOS.get(tipo, "otras")
        parte = "ventiladores" if que == "placa" and "ventiladores" in d["partes"] else que
        suya = d["partes"].get(parte) or next(iter(d["partes"].values()))
        nombre = (d["partes"].get(que) or {}).get("solo") or d["solas"].get(que)
        if nombre in suyos(cliente.modos[i]):
            cliente.modo(i, nombre, rapidez_de(suya))
    cliente.colores(lambda i, n: lienzo.get(i) or [(0, 0, 0)] * n)


def seguir(cliente, parar=lambda: False):
    """El proceso de luces en modo diseño. Relee el diseño cuando cambia, así lo que se prueba en Construir se ve al momento."""
    from . import luces, vhub_teclado
    vent, revisado, puesto_, teclado, cual, desde = luces.leer_ventiladores(), -1e9, None, None, None, 0.0
    lugares, d, ajustes, segundos, anterior = partes(cliente, vent), {}, {}, 0.0, time.monotonic()

    def lienzo(quieto):
        salida = {}
        for parte, i, z in lugares:
            n = cliente.zonas[i][z] if sum(cliente.zonas[i]) == cliente.leds[i] else cliente.leds[i]
            nombre = cliente.nombres[i][z] if z < len(cliente.nombres[i]) else ""
            salida.setdefault(i, []).extend(pintar(d["partes"], nombre, parte, n, vent, segundos, ajustes["brillo"] / 100.0, quieto))
        return salida
    try:
        while not parar():
            t = time.monotonic()
            if t - revisado >= 1.0:
                revisado, ajustes, d = t, luces.leer_ajustes(), actual()
                juego = luces.en_juego()
                quiere = ("limpio" if ajustes["apagar_limpio"] and luces.escritorio_limpio() else "solas"
                          if juego or (trabajando() and not viendo_video()) else "pintadas")
                if quiere != cual:
                    cual, desde = quiere, t
                suyo = (d.get("partes") or {}).get("teclado")
                if suyo != teclado and not vhub_teclado.RESTAURAR.exists():
                    try:
                        if vhub_teclado.disenar(suyo):
                            teclado = suyo
                    except OSError:
                        pass  # desconectado: se intenta en la siguiente vuelta
                luces._publicar(cliente, {"limpio": "apagado limpio", "solas": "diseño solo"}.get(cual, "diseño"))
            segundos += t - anterior
            anterior = t
            # Pasar un momento por una ventana no cambia las luces: tiene que durar.
            ahora = cual if puesto_ is None or t - desde >= 2.0 else puesto_[0]
            if d.get("partes") and ahora != "pintadas":
                marca = (ahora, ajustes["brillo"], repr(d))
                if marca != puesto_:
                    if puesto_ and puesto_[0] == "solas":
                        cliente.directo()
                    if ahora == "limpio":
                        cliente.color((0, 0, 0))
                    else:
                        _solos(cliente, d, lienzo(True))
                    puesto_ = marca
                time.sleep(1.0)
                continue
            if puesto_ is None or puesto_[0] != "pintadas":
                if puesto_:
                    cliente.directo()
                puesto_ = ("pintadas",)
            if d.get("partes"):
                pintado = lienzo(False)
                cliente.colores(lambda i, n: pintado.get(i) or [(0, 0, 0)] * n)
            time.sleep(max(0.0, 1.0 / CUADROS - (time.monotonic() - t)))
    finally:
        cliente.directo()  # quien siga pinta uno por uno
