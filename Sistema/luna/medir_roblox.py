"""Medición de partidas de Roblox (2026-12-10, primera prueba: Rivals).

El log de Roblox (%LOCALAPPDATA%\\Roblox\\logs\\*_Player_*_last.log, horas en UTC) dice:
  "[FLog::Output] ! Joining game '<id>' place <placeid> at <ip>"      -> empieza a cargar un servidor
  "[FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:<id>"   -> terminó de cargar
Rivals: el lugar donde se entra primero (placeid 17625359962) es la sala; cada duelo es un teleport a otro lugar
(117398147513099). Regla general: cuenta el tiempo en cada lugar desde que terminó de cargar + MARGEN_S hasta el
siguiente "Joining game"; si hubo teleports a OTRO lugar, el lugar de entrada (la sala) no cuenta.
"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROCESO = "RobloxPlayerBeta.exe"
LOGS = Path.home() / "AppData" / "Local" / "Roblox" / "logs"
MARGEN_S = 15
_HORA = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)")
_UNE = re.compile(r"! Joining game '[^']+' place (\d+)")
_CARGO = re.compile(r"game_join_loadtime: placeid:(\d+)")


def _local(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def eventos(desde, hasta, carpeta=LOGS):
    ev = []
    for f in carpeta.glob("*_Player_*_last.log"):
        if "CrashHandler" in f.name or datetime.fromtimestamp(f.stat().st_mtime) < desde:
            continue
        ultima = None
        for linea in open(f, encoding="utf-8", errors="replace"):
            m = _HORA.match(linea)
            if not m:
                continue
            ultima = m.group(1)
            u, c = _UNE.search(linea), _CARGO.search(linea)
            if u or c:
                t = _local(m.group(1))
                if desde - timedelta(minutes=30) <= t <= hasta:
                    ev.append((t, "une" if u else "cargo", (u or c).group(1)))
        if ultima and _local(ultima) < hasta - timedelta(seconds=60):  # ese log terminó (Roblox se cerró)
            ev.append((_local(ultima), "une", "fin"))
    return sorted(ev, key=lambda e: e[0])  # estable: "une" antes de su "cargo" aunque sean el mismo segundo


def tramos(desde, hasta, carpeta=LOGS):
    """[(inicio, fin, placeid)] jugando (cargado + margen) entre desde y hasta."""
    ev = eventos(desde, hasta, carpeta)
    salida, abierto, lugares = [], None, []
    for t, tipo, place in ev:
        if tipo == "une":
            if abierto:
                salida.append((abierto[0], t, abierto[1]))
                abierto = None
            lugares.append(place)
        elif tipo == "cargo" and not abierto:
            abierto = (t + timedelta(seconds=MARGEN_S), place)
    if abierto:
        salida.append((abierto[0], hasta, abierto[1]))
    sala = lugares[0] if lugares and len(set(lugares)) > 1 else "17625359962"
    return [(max(a, desde), min(b, hasta), p) for a, b, p in salida if p != sala and min(b, hasta) > max(a, desde)]


def segundos_validos(inicio, segundos, desde, hasta):
    tr = tramos(desde, hasta)
    return {k for k in segundos if any(a <= inicio + timedelta(seconds=k) < b for a, b, _ in tr)}


def medir(cfg, base):
    from . import optimizar_juego as o
    datos = o.medir(cfg, base, proceso=PROCESO, validos_fn=segundos_validos)
    if datos:
        datos.update(o._tirones(cfg, base, proceso=PROCESO, validos_fn=segundos_validos))
    return datos
