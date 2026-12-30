"""Cómo está el aire alrededor (2026-12-29, usuario: «quiero que luna configure mi wifi»): qué canales usan los vecinos y cuál el
router. Solo mide; el canal lo elige el modelo con estos números y lo aprueba el usuario."""
import re
import subprocess
import time

from . import sensores

BLOQUES_5 = {"36-48": range(36, 49), "52-64": range(52, 65), "100-144": range(100, 145), "149-165": range(149, 166)}


def leer(texto):
    """[{mac, senal, canal, uso}] de lo que imprime netsh, en español o en inglés."""
    redes = []
    for trozo in re.split(r"(?=BSSID \d+\s*:)", texto)[1:]:
        mac = re.match(r"BSSID \d+\s*:\s*((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", trozo, re.I)
        senal = re.search(r":\s*(\d+)\s*%", trozo)
        canal = re.search(r"^\s*(?:Canal|Channel)\s*:\s*(\d+)", trozo, re.I | re.M)
        uso = re.search(r"\(\s*(\d+)\s*%\s*\)", trozo)
        if mac and senal and canal:
            redes.append({"mac": mac[1].lower(), "senal": int(senal[1]), "canal": int(canal[1]), "uso": int(uso[1]) if uso else None})
    return redes


def es_mio(mac, mac_router):
    """El router usa casi la misma dirección en su cable y en cada banda: cambian la primera o la última pareja."""
    a, b = re.split("[:-]", mac.lower()), re.split("[:-]", (mac_router or "").lower())
    return len(b) == 6 and a[1:5] == b[1:5]


def cargas(redes, mac_router):
    """({canal o bloque: estorbo}, mías). Estorbo = suma de la señal de los vecinos que se enciman; menos es mejor."""
    mias = [r for r in redes if es_mio(r["mac"], mac_router)]
    otras = [r for r in redes if not es_mio(r["mac"], mac_router)]
    c = {str(n): sum(r["senal"] for r in otras if r["canal"] <= 14 and abs(r["canal"] - n) < 5) for n in (1, 6, 11)}
    c.update({k: sum(r["senal"] for r in otras if r["canal"] in v) for k, v in BLOQUES_5.items()})
    return c, mias


def _netsh():
    from . import pruebas_reales
    try:
        pruebas_reales._wlan()  # le ordena buscar: con cable, Windows casi no actualiza la lista
    except (OSError, RuntimeError):
        pass
    r = subprocess.run(["netsh", "wlan", "show", "networks", "mode=bssid"], capture_output=True, timeout=20,
                       creationflags=sensores.SIN_VENTANA)
    return r.stdout.decode("ascii", "replace")


def medir(veces=3, leer_texto=None):
    """Varias pasadas: en cada una faltan vecinos (2026-12-29: un mismo canal dio 120, 114 y 27). Se queda la señal más alta."""
    juntas = {}
    for i in range(veces):
        for r in leer((leer_texto or _netsh)()):
            k = (r["mac"], r["canal"])
            if k not in juntas or r["senal"] > juntas[k]["senal"]:
                juntas[k] = r
        if i < veces - 1 and not leer_texto:
            time.sleep(3)
    return list(juntas.values())


def _estorbo(canal, otras):
    if canal <= 14:
        return sum(r["senal"] for r in otras if r["canal"] <= 14 and abs(r["canal"] - canal) < 5)
    bloque = next((b for b in BLOQUES_5.values() if canal in b), [canal])
    return sum(r["senal"] for r in otras if r["canal"] in bloque)


def es_de_canales(ajuste):
    """¿Sus valores son números de canal? «20 MHz / 40 MHz» no lo son."""
    n = {int(m[0]) for o in ajuste["opciones"] if (m := re.match(r"\d+", str(o))) and int(m[0]) > 0}
    return len(n) >= 4 and all(x <= 14 or 36 <= x <= 177 for x in n)


def candidatos(ajuste, redes, mac_router):
    """(canal de ahora, su estorbo, {valor del router: (canal, estorbo)}) de un ajuste de canal, o None si no se puede comparar."""
    numeros = {str(o): int(m[0]) for o in ajuste["opciones"] if (m := re.match(r"\d+", str(o))) and int(m[0]) > 0}
    if not numeros:
        return None
    chica = max(numeros.values()) <= 14
    mia = [r for r in redes if es_mio(r["mac"], mac_router) and (r["canal"] <= 14) == chica]
    if not mia:
        return None
    ahora, otras = max(mia, key=lambda r: r["senal"])["canal"], [r for r in redes if not es_mio(r["mac"], mac_router)]
    if ahora not in numeros.values():  # «20 MHz / 40 MHz» también son números, pero no canales
        return None
    vistos, salida = set(), {}
    for valor, canal in numeros.items():
        if (chica and canal not in (1, 6, 11)) or 50 < canal < 149:  # los que se enciman, y los que comparte con radares
            continue
        grupo = canal if chica else next((k for k, b in BLOQUES_5.items() if canal in b), canal)
        if grupo not in vistos:
            vistos.add(grupo)
            salida[valor] = (canal, _estorbo(canal, otras))
    return ahora, _estorbo(ahora, otras), salida


def resumen(mac_router, texto=None):
    redes = leer(_netsh() if texto is None else texto)
    if not redes:
        return "Canales de los vecinos: esta PC no pudo verlos (sin tarjeta Wi-Fi o apagada). No digas cuál está libre."
    c, mias = cargas(redes, mac_router)
    lineas = [f"Aire medido AHORA desde esta PC: {len(redes) - len(mias)} redes de vecinos. Estorbo por canal, menos es mejor. 2.4 GHz: "
              + ", ".join(f"canal {k} = {c[k]}" for k in ("1", "6", "11")) + ". 5 GHz: "
              + ", ".join(f"canales {k} = {c[k]}" for k in BLOQUES_5) + "."]
    lineas.append("Este router está en: " + ", ".join(f"canal {r['canal']} (señal {r['senal']} %)" for r in mias) + "." if mias
                  else "No reconocí cuál red es la de este router.")
    lineas.append("Cambia de canal solo si otro tiene bastante menos estorbo. En 2.4 GHz usa solo 1, 6 u 11 y ancho de 20 MHz; "
                  "los canales 52-144 los comparte con radares y se puede cortar.")
    return "\n".join(lineas)
