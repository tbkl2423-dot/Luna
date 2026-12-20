"""El oído de la letra (2026-12-19). Usuario: "dale sensores a norbanner para que escuche la letra de la canción y la
que le sigue para disminuir el desfase; las primeras canciones serán desfasadas pero al pasar el tiempo norbanner
aprenderá a poner las letras justo donde van".

Cómo:
  - Norbanner (luna_notas.rs, oir_voz) escucha lo que sale por las bocinas y anota cada vez que algo ENTRA en la
    banda de la voz: luna_voz.txt = "ms_unix fuerza" (los últimos 240).
  - Norbanner escribe los renglones que está usando para la canción que suena: luna_letra_actual.json.
  - Este hilo (cada 2 s, solo en el escritorio Música y con música) pasa cada inicio de voz a tiempo de la canción con
    el reloj de Apple Music (luna_posicion_apple.json) y, para cada renglón que ya pasó, busca la entrada de voz
    más cercana a donde se esperaba. La diferencia es lo que aprende:
      * por renglón: promedio que se va afinando cada vez que suena la canción (las primeras veces pesa más);
      * por canción: la mediana de sus renglones -> también corrige los renglones QUE SIGUEN en esta misma
        escucha (los que aún no oye);
      * para todas: la mediana de todas las canciones -> lo que se usa con una canción nunca oída.
  - Lo deja en luna_letra_aprendida.json; luna_widgets::posicion_de_letra lo aplica (sin recompilar).
Solo lee audio/pantalla; no toca Apple Music.
"""
import json
import os
import statistics
import threading
import time
from pathlib import Path

NORBANNER = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
VOZ = NORBANNER / "luna_voz.txt"
ACTUAL = NORBANNER / "luna_letra_actual.json"
POSICION = NORBANNER / "luna_posicion_apple.json"
APRENDIDA = NORBANNER / "luna_letra_aprendida.json"
MEMORIA = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "letra_oido.json"

# Lo que la PANTALLA va corrida respecto a la voz que se oye (lo mide la prueba con video, prueba_musica):
# Norbanner adelanta 160 ms toda letra de Apple Music para compensar el dibujo, y en esta PC sobra (2026-12-19:
# la letra salía ~120 ms antes de la voz). Archivo aparte: el hilo del oído reescribe MEMORIA con su copia.
PANTALLA = MEMORIA.with_name("letra_pantalla.json")

VENTANA_S = 0.8     # se busca la voz a ±0.8 s de donde se espera el renglón
MAX_MS = 1500        # nunca corrige más de 1.5 s
FUERA_MS = 600       # con 2+ escuchas, una entrada a más de 0.6 s de lo aprendido es ruido (batería, guitarra)
MIN_FUERZA = 1.9


def clave_cancion(titulo, artista):
    """Igual que luna_widgets::clave_cancion."""
    return f"{(titulo or '').strip()}\t{(artista or '').split(' — ')[0].strip()}".lower()


def leer_voz(ruta=None):
    try:
        salida = []
        for linea in (ruta or VOZ).read_text(encoding="utf-8").splitlines():
            ms, fuerza = linea.split()
            salida.append((int(ms), float(fuerza)))
        return salida
    except (OSError, ValueError):
        return []


def _json(ruta, defecto):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defecto


def a_cancion(ms, pos):
    """Un instante (ms unix) en segundos de la canción, con la última muestra del reloj de Apple Music."""
    return pos["segundos"] + (ms - pos["ancla"]) / 1000.0


def mejor_entrada(esperado_s, entradas):
    """La entrada de voz que mejor explica un renglón: fuerte y cerca de donde se esperaba. entradas = [(s, fuerza)]."""
    import math
    cerca = [(s, f) for s, f in entradas if abs(s - esperado_s) <= VENTANA_S and f >= MIN_FUERZA]
    if not cerca:
        return None
    return max(cerca, key=lambda e: e[1] * math.exp(-abs(e[0] - esperado_s) / 0.35))[0]


def aprender(cancion, inicio_ms, observado_ms):
    """Afina lo aprendido de un renglón. cancion = {"lineas": {inicio_ms: [corr_ms, veces]}}. True si se usó."""
    lineas = cancion.setdefault("lineas", {})
    corr, veces = lineas.get(str(inicio_ms), [cancion.get("global", 0), 0])
    if veces >= 2 and abs(observado_ms - corr) > FUERA_MS:
        return False
    a = max(0.25, 1.0 / (veces + 1))
    nuevo = round(corr + a * (observado_ms - corr))
    lineas[str(inicio_ms)] = [max(-MAX_MS, min(MAX_MS, nuevo)), veces + 1]
    vistas = [c for c, v in lineas.values() if v]
    cancion["global"] = round(statistics.median(vistas)) if vistas else 0
    return True


def pantalla_ms():
    return int(_json(PANTALLA, {}).get("ms", 0))


def registrar_pantalla(ms, renglones):
    """La prueba con video midió que la letra sale `ms` antes (+) o después (−) de la voz en `renglones` renglones:
    se suma a lo aprendido (promedio que se afina; pesa más una medida con más renglones)."""
    d = _json(PANTALLA, {"ms": 0, "medidas": 0})
    a = min(0.6, renglones / (renglones + 10 + 4 * d.get("medidas", 0)))
    d["ms"] = max(-400, min(400, round(d.get("ms", 0) + a * (ms - d.get("ms", 0)))))
    d["medidas"] = d.get("medidas", 0) + 1
    PANTALLA.parent.mkdir(parents=True, exist_ok=True)
    PANTALLA.write_text(json.dumps(d), encoding="utf-8")
    publicar(_json(MEMORIA, {"canciones": {}}))
    return d["ms"]


def publicar(memoria, ruta=None):
    """luna_letra_aprendida.json para Norbanner: por canción, la corrección de CADA renglón (los no oídos llevan la
    de su canción) y la base para las canciones nuevas. Todo lleva sumado el corrimiento de la pantalla."""
    canciones, globales = {}, []
    p = pantalla_ms()
    for clave, c in memoria.get("canciones", {}).items():
        inicios = c.get("inicios") or []
        lineas = c.get("lineas", {})
        g = c.get("global", 0)
        if any(v for _, v in lineas.values()):
            globales.append(g)
        canciones[clave] = {"global": g + p,
                            "lineas": [[s, lineas.get(str(s), [g, 0])[0] + p] for s in inicios]}
    # Desde la primera canción oída: la siguiente, aún sin escuchar, usa esa corrección.
    base = (round(statistics.median(globales)) if globales else 0) + p
    datos = {"base": base, "canciones": canciones}
    ruta = ruta or APRENDIDA
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)
    return datos


class Oido:
    def __init__(self):
        self.memoria = _json(MEMORIA, {"canciones": {}})
        self.memoria.setdefault("canciones", {})
        self.escucha = None   # (clave, ms desde el que el reloj es continuo)
        self.hechos = set()   # renglones ya evaluados en esta escucha
        self.ultima_pos = None

    def _continuo(self, pos, ahora_ms):
        """Si el reloj saltó (adelantar/atrasar, otra canción, pausa) la escucha vuelve a empezar."""
        clave = clave_cancion(*(pos.get("pista") or ["", ""])[:2])
        if self.ultima_pos and self.escucha and self.escucha[0] == clave and pos.get("suena"):
            antes = self.ultima_pos
            esperado = a_cancion(ahora_ms, antes) if antes.get("suena") else antes["segundos"]
            if abs(a_cancion(ahora_ms, pos) - esperado) < 1.0:
                self.ultima_pos = pos
                return clave
        self.escucha = (clave, ahora_ms)
        self.hechos = set()
        self.ultima_pos = pos
        return clave

    def paso(self, ahora_ms=None):
        """Un vistazo. Devuelve cuántos renglones aprendió."""
        ahora_ms = ahora_ms or int(time.time() * 1000)
        pos = _json(POSICION, None)
        if not pos or not pos.get("suena") or ahora_ms - pos.get("escrita", 0) > 1500:
            self.ultima_pos = None
            return 0
        clave = self._continuo(pos, ahora_ms)
        letra = _json(ACTUAL, {})
        if letra.get("clave") != clave or not letra.get("inicios"):
            return 0
        desde = self.escucha[1]
        entradas = [(a_cancion(ms, pos), f) for ms, f in leer_voz() if ms >= desde]
        if not entradas:
            return 0
        ahora_s = a_cancion(ahora_ms, pos)
        oido_desde = min(s for s, _ in entradas)
        cancion = self.memoria["canciones"].setdefault(clave, {"global": 0, "lineas": {}})
        cancion["inicios"] = letra["inicios"]
        aprendidos = 0
        for inicio, texto in zip(letra["inicios"], letra.get("textos") or [""] * len(letra["inicios"])):
            s = inicio / 1000.0
            if inicio in self.hechos or not (texto or "").strip():
                continue
            corr = cancion["lineas"].get(str(inicio), [cancion.get("global", 0), 0])[0] / 1000.0
            esperado = s + corr
            # solo renglones cuya ventana entera ya se oyó (y desde que el reloj es continuo)
            if esperado + VENTANA_S > ahora_s - 0.3 or esperado - VENTANA_S < oido_desde:
                continue
            self.hechos.add(inicio)
            real = mejor_entrada(esperado, entradas)
            if real is not None and aprender(cancion, inicio, round((real - s) * 1000)):
                aprendidos += 1
        if aprendidos:
            cancion["escuchas"] = cancion.get("escuchas", 0) + (1 if len(self.hechos) == aprendidos else 0)
            MEMORIA.parent.mkdir(parents=True, exist_ok=True)
            MEMORIA.write_text(json.dumps(self.memoria, ensure_ascii=False), encoding="utf-8")
            publicar(self.memoria)
        return aprendidos


_hilo = None


def asegurar_hilo(activo=lambda: True, log=print):
    """Lo arranca la vigía en el escritorio Música; corre mientras `activo()`."""
    global _hilo
    if _hilo and _hilo.is_alive():
        return
    oido = Oido()

    def correr():
        total = 0
        while activo():
            try:
                total += oido.paso()
            except Exception as e:  # noqa: BLE001 - el oído nunca tumba a la vigía
                log(f"oído de la letra: {e}")
                time.sleep(10)
            time.sleep(2)
        if total:
            log(f"oído de la letra: aprendí {total} renglones en esta sesión de Música.")
    _hilo = threading.Thread(target=correr, name="oido_letra", daemon=True)
    _hilo.start()


def resumen():
    m = _json(MEMORIA, {"canciones": {}})
    canciones = m.get("canciones", {})
    oidas = {k: c for k, c in canciones.items() if any(v for _, v in c.get("lineas", {}).values())}
    if not oidas:
        return "El oído de la letra todavía no aprende ninguna canción (pon música en el escritorio Música)."
    globales = [c["global"] for c in oidas.values()]
    renglones = sum(sum(1 for _, v in c["lineas"].values() if v) for c in oidas.values())
    return (f"El oído de la letra ya escuchó {len(oidas)} canciones ({renglones} renglones). La voz entra en mediana "
            f"{statistics.median(globales):+.0f} ms respecto a la letra; eso se corrige solo.")
