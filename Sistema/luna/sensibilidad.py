"""Misma sensibilidad de mouse en todos los juegos (usuario 2026-12-10: "adapta la sensibilidad de Fortnite a
todos los juegos").

Idea: lo que importa es cuántos grados gira la cámara por cada cuenta del mouse (yaw x sensibilidad). Si ese
producto es igual en dos juegos, el mouse "se siente" igual; el DPI del mouse se cancela (es el mismo mouse).
    sens_destino = sens_fortnite * yaw_fortnite / yaw_destino
cm/360 (cuánto mover el mouse para una vuelta completa) = 360 * 2.54 / (DPI * sens * yaw); necesita el DPI.

Fortnite: la sensibilidad está en la cuenta de Epic (ClientSettings.Sav, MouseSensitivityX/Y; 0.022 = 2.2 %).
Solo lectura. Yaw de Fortnite: 0.005555 grados por cuenta por cada 1 % (mousetester.io, sensiconverter.com).
Los yaw de Roblox NO son oficiales y las páginas no coinciden: se marcan como estimados y no se aplican solos.
"""
import struct
import zlib
from glob import glob
from pathlib import Path

YAW = {  # grados por cuenta con sensibilidad 1 (en las unidades del menú de cada juego)
    "fortnite_pct": {"yaw": 0.005555, "fuente": "mousetester.io / sensiconverter.com", "confianza": "alta"},
    "roblox_rivals": {"yaw": 0.005, "fuente": "sensitivitymatch.com (Rivals)", "confianza": "baja: no oficial"},
}


def fortnite():
    """Sensibilidad X/Y de Fortnite en % (como en el menú), leída de la cuenta (solo lectura)."""
    from .optimizar_juego import INI
    for p in glob(str(INI.parents[2] / "Cloud" / "*" / "ClientSettings.Sav")):
        try:
            d = zlib.decompress(Path(p).read_bytes()[16:])
        except (OSError, zlib.error):
            continue
        salida = {}
        for k in ("MouseSensitivityX", "MouseSensitivityY"):
            i = d.find(k.encode() + b"\x00")
            if i < 0:
                continue
            tipo = b"FloatProperty\x00"
            j = i + len(k) + 1 + 4  # longitud del nombre de tipo serializada como entero
            if not d.startswith(tipo, j):
                continue
            inicio = j + len(tipo) + 9
            if inicio + 4 <= len(d):
                salida[k[-1]] = round(struct.unpack_from("<f", d, inicio)[0] * 100, 2)
        if salida:
            return salida
    return {}


def cm_360(sens_fortnite_pct, dpi):
    return round(360 * 2.54 / (dpi * sens_fortnite_pct * YAW["fortnite_pct"]["yaw"]), 1)
