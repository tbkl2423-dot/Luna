"""Luna detecta cuando el internet falla aunque el ping salga bien (2026-12-29, usuario: "esas anormalidades las debe detectar Luna").

Ese día 1 de cada 5 conexiones NUEVAS perdía su primer paquete (una página tarda un segundo en arrancar), solo de noche. El sensor lo
tenía guardado cada minuto, pero el resumen usaba la mediana y no se veía. Aquí el código cuenta esos saltos y, si hay, compara
conexiones nuevas contra una ya abierta; Ollama decide con eso de dónde viene y qué conviene hacer."""
import json
import random
import socket
import sqlite3
import struct
import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, create_model

SALTO_MS = 300  # Windows repite el primer paquete perdido al segundo: la muestra brinca cientos de ms
AVISA_PCT, MINIMO = 10, 15
TRAMOS = {"madrugada (0 a 6)": range(0, 6), "mañana (6 a 12)": range(6, 12), "tarde (12 a 18)": range(12, 18), "noche (18 a 24)": range(18, 24)}
DESTINOS = ("1.1.1.1", "8.8.8.8")
CAUSAS = {
    "proveedor": "la compañía de internet: la falla está fuera de la casa y afecta a todos los sitios",
    "router": "el router de la casa o el cable hasta él",
    "un_sitio": "un sitio caído: los demás responden bien",
}


# quién puede arreglar cada cosa: sin esto mandaba a revisar cables por una falla de la compañía, y al revés
PASO = {"proveedor": "Solo la compañía puede arreglarlo: el paso es reportárselo. ", "router": "Se revisa en casa: el router y su cable, no la compañía. ",
        "un_sitio": "Lo arregla el dueño del sitio: solo queda esperar. "}


def _muestras(cfg, dias=7):
    from . import sensores
    try:
        with sqlite3.connect(f"file:{(sensores.carpeta(cfg) / 'latencia_red.sqlite').as_posix()}?mode=ro", uri=True) as con:
            return [(t, json.loads(d)) for t, d in con.execute("SELECT t, datos FROM muestras WHERE t > ? ORDER BY t", (time.time() - dias * 86400,))]
    except (sqlite3.Error, OSError, ValueError):
        return []


def _mala(m):
    w = m.get("wan") or {}
    return (w.get("jitter_ms") or 0) > SALTO_MS or (w.get("perdida_pct") or 0) > 0


def historial(muestras, ahora=None):
    """{"hora": % de muestras con salto en la última hora, "n", "tramos": {tramo: %}, "router_mal": %}."""
    ahora = ahora or time.time()
    pct = lambda v: round(100 * sum(v) / len(v)) if v else None  # noqa: E731
    ultima = [m for t, m in muestras if t > ahora - 3600]
    return {"n": len(ultima), "hora": pct([_mala(m) for m in ultima]),
            "router_mal": pct([((m.get("lan") or {}).get("perdida_pct") or 0) > 0 or ((m.get("lan") or {}).get("ms") or 0) > 50 for m in ultima]),
            "tramos": {k: pct(v) for k, h in TRAMOS.items() if len(v := [_mala(m) for t, m in muestras if datetime.fromtimestamp(t).hour in h]) >= 30}}


def _consulta():
    return struct.pack(">HHHHHH", random.randrange(65536), 256, 1, 0, 0, 0) + b"\x07example\x03com\x00" + struct.pack(">HH", 1, 1)


def _perdidos(ip, veces, nueva):
    """Cuántas preguntas se pierden abriendo una conexión nueva cada vez (nueva=True) o usando siempre la misma."""
    s, malos = None, 0
    try:
        for _ in range(veces):
            if s is None or nueva:
                if s:
                    s.close()
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.settimeout(1.2)
                s.connect((ip, 53))
            try:
                s.send(_consulta())
                s.recv(512)
            except OSError:
                malos += 1
            time.sleep(0.05)
    finally:
        if s:
            s.close()
    return malos


def comparar(veces=40):
    return {"nuevas": {ip: round(100 * _perdidos(ip, veces, True) / veces) for ip in DESTINOS},
            "abierta": round(100 * _perdidos(DESTINOS[0], veces, False) / veces)}


def _hechos(h, c):
    """Lo medido, en palabras y con su número: el modelo chico no compara bien porcentajes sueltos."""
    fallan = [ip for ip, v in c["nuevas"].items() if v >= AVISA_PCT / 2]
    bien = [ip for ip in c["nuevas"] if ip not in fallan]
    router = h["router_mal"] or 0
    sitios = ("FALLAN TODOS los sitios probados" if not bien else "NO falla ningún sitio" if not fallan else
              f"falla SOLO {', '.join(fallan)}; {', '.join(bien)} responde bien")
    return "\n".join([
        f"- Tramo de la PC al router: {'FALLA' if router >= AVISA_PCT else 'BIEN'} ({router} % de mediciones malas).",
        f"- Al abrir conexiones nuevas a internet: {sitios} (" + ", ".join(f"{ip}: {v} % perdidas" for ip, v in c["nuevas"].items()) + ").",
        f"- En una conexión ya abierta: {c['abierta']} % perdido.",
        f"- Mediciones malas en la última hora: {h['hora']} %.",
        "- Mediciones malas por horas en la última semana: " + ", ".join(f"{k} {v} %" for k, v in h["tramos"].items()) + "."])


def decidir(cfg, h, c):
    """(causa, cómo se nota, qué hacer) según Ollama. Se le pregunta en los dos órdenes: si se contradice, causa = "no_lo_se".
    Con «no lo sé» entre las opciones lo elegía siempre."""
    from . import cerebro, nucleo

    def pide(texto, esquema, largo):
        return nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "user", "content": texto}], esquema,
                                options={"num_ctx": 2048, "num_predict": largo}, keep_alive="1m")
    hechos = "Medido en el internet de esta casa:\n" + _hechos(h, c)
    def elige(dato, pregunta, opciones):
        votos = set()
        for orden in (list(opciones), list(opciones)[::-1]):
            E = create_model("Eleccion", __base__=BaseModel, respuesta=(Literal[tuple(orden)], ...))
            votos.add(pide(dato + f"\n\n{pregunta}\n" + "\n".join(f"- {k}: {opciones[k]}" for k in orden), E, 40).respuesta)
        return votos.pop() if len(votos) == 1 else None

    # una pregunta por dato: con todos los números juntos se contradecía
    causa = elige(f"Se midieron dos tramos:\n- Tramo A, de la PC al router de la casa: {h['router_mal'] or 0} de cada 100 mediciones salieron mal.\n"
                  f"- Tramo B, del router hacia internet: {max(c['nuevas'].values())} de cada 100 conexiones salieron mal.",
                  "Los datos pasan primero por A y luego por B; si A falla, B también sale mal. ¿Dónde empieza la falla?",
                  {"tramo_a": "el tramo A ya sale mal", "tramo_b": "el tramo A está bien y sale mal el B"})
    if causa == "tramo_b":
        causa = elige("Conexiones perdidas:\n" + "\n".join(f"- sitio {ip}: {v} de cada 100" for ip, v in c["nuevas"].items()),
                      "¿A cuántos sitios les pasa?", {"a_varios": "a todos les falla", "a_uno": "a uno le falla y otro está en 0 o casi"})
    causa = {"tramo_a": "router", "a_varios": "proveedor", "a_uno": "un_sitio"}.get(causa, "no_lo_se")
    Q = create_model("Consejo", __base__=BaseModel, se_nota=(str, Field(min_length=10, max_length=400)), que_hacer=(str, Field(min_length=10, max_length=400)))
    q = pide(hechos + f"\n\nCausa más probable: {CAUSAS.get(causa, 'todavía no se sabe')}.\nPara alguien que no sabe de redes, en español sencillo: una sola frase corta en cada una, máximo 18 palabras, sin listas. se_nota = cómo lo siente al "
             "usar internet; que_hacer = el paso que le toca a él. " + PASO.get(causa, "") + "No prometas que se arregla y no inventes datos.", Q, 200)
    return causa, q.se_nota, q.que_hacer


def _texto(h, c, causa=None, se_nota="", que_hacer=""):
    peor = max(h["tramos"], key=lambda k: h["tramos"][k]) if h["tramos"] else None
    t = (f"El internet falla al abrir conexiones: se pierde hasta el {max(c['nuevas'].values())} % de las nuevas y {c['abierta']} % en las ya "
         f"abiertas" + (f"; lo peor es de {peor}, {h['tramos'][peor]} %" if peor and h["tramos"][peor] else "") + ".")
    if causa:
        t += (" Causa más probable: " + CAUSAS[causa].split(":")[0] + "." if causa != "no_lo_se" else " Todavía no sé la causa.") + f" {se_nota} {que_hacer}"
    return t


def revisar(cfg, forzar=False):
    """(hay problema, texto, causa). Primero lo guardado; solo si se ve mal (o lo pides) hace la prueba de conexiones."""
    h = historial(_muestras(cfg))
    if not forzar and (h["n"] < MINIMO or h["hora"] < AVISA_PCT):
        return False, "", None
    c = comparar()
    if max(c["nuevas"].values()) < AVISA_PCT / 2 and c["abierta"] < AVISA_PCT / 2:
        return False, f"Conexiones nuevas a internet: {max(c['nuevas'].values())} % perdidas, bien.", None
    try:
        r = decidir(cfg, h, c)
    except Exception:  # noqa: BLE001 - sin Ollama se dice lo medido, sin adivinar la causa
        return True, _texto(h, c), None
    return True, _texto(h, c, *r), r[0]
