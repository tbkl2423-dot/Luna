"""Para qué es cada escritorio y qué debe tener puesto (2026-12-21, usuario: "en el modo construir debes poner para qué está
pensado cada escritorio y qué configuración debe tener").

Moon guarda en cada escritorio `purpose` (el uso) y `settings` (luces, ventiladores, rendimiento). Al entrar a un escritorio
Luna pone sus luces y al salir regresa las de siempre; los ventiladores y el rendimiento los lee panel_luna. Lo que no dice,
sigue como siempre. Jugando o en stream mandan los perfiles de juego.
"""
import json
import os
from pathlib import Path

ESTADO = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "escritorio_uso.json"
AJUSTES = {"luces": ("espejo", "vivo", "efecto", "pantalla", "apagar"), "ventiladores": ("silencio", "normal", "juego"),
           "rendimiento": ("max", "balanced", "visual")}
# Los mismos usos que Construir (ConstruirUsos.ts) y lo que se recomienda en cada uno.
USOS = {
    "jugar": {"luces": "espejo", "ventiladores": "juego", "rendimiento": "max"},
    "musica": {"luces": "vivo", "ventiladores": "normal", "rendimiento": "visual"},
    "diario": {"ventiladores": "normal", "rendimiento": "balanced"},
    "trabajo": {"ventiladores": "silencio", "rendimiento": "balanced"},
    "peliculas": {"luces": "espejo", "ventiladores": "silencio", "rendimiento": "balanced"},
    "descanso": {"luces": "apagar", "ventiladores": "silencio", "rendimiento": "balanced"},
}


def validar(cosas):
    """{"uso": "jugar", "luces": "espejo", ...}; "" regresa a lo de siempre. Devuelve el error o None."""
    if not isinstance(cosas, dict) or not cosas or set(cosas) - {"uso", *AJUSTES}:
        return f"cada escritorio lleva uso, {', '.join(AJUSTES)}."
    if cosas.get("uso", "") not in ("", *USOS):
        return f"uso es uno de {list(USOS)}."
    for k, valores in AJUSTES.items():
        if cosas.get(k, "") not in ("", *valores):
            return f"{k} es uno de {list(valores)} (o vacío = como siempre)."
    return None


def poner(tema, cosas):
    """Lo escribe en el escritorio. Si solo dicen el uso, van también sus ajustes recomendados."""
    if "uso" in cosas:
        tema["purpose"] = cosas["uso"]
        if set(cosas) == {"uso"}:
            tema["settings"] = dict(USOS.get(cosas["uso"], {}))
    ajustes = {**(tema.get("settings") or {}), **{k: v for k, v in cosas.items() if k != "uso"}}
    tema["settings"] = {k: v for k, v in ajustes.items() if v}


def ajustes_puestos(d=None):
    """(nombre, ajustes) del escritorio que está en pantalla."""
    from . import luces
    from .herramientas import norbanner
    try:
        desk = (d if d is not None else norbanner.leer()).get("desktop", {})
    except (OSError, ValueError):
        return None, {}
    nombre = luces.nombre_puesto(desk)
    tema = next((t for t in desk.get("themes") or [] if t.get("name") == nombre), None) or {}
    propios = {k: v for k, v in (tema.get("settings") or {}).items() if v in AJUSTES.get(k, ())}
    return nombre, propios


def _leer():
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tick(log=print):
    """Las luces del escritorio puesto. Solo actúa al cambiar de escritorio (o de ajuste): si luego mueves las luces a mano, se
    quedan como las dejaste. Mientras construyes no toca nada."""
    from . import luces
    from .herramientas import norbanner
    if norbanner.en_obra():
        return None
    nombre, propios = ajustes_puestos()
    if nombre is None:
        return None
    quiere, e = propios.get("luces", ""), _leer()
    if e.get("nombre") == nombre and e.get("quiere", "") == quiere:
        return None
    est = luces.leer_estado()
    actual, base, sigue = est.get("modo") or "", e.get("base"), bool(e.get("puso"))
    sigue = sigue and actual == e["puso"]  # las luces siguen como las puso el escritorio anterior
    if base is None or not sigue:  # las de siempre: las que hay sin que un escritorio las haya puesto
        base = {"modo": actual, "color": est.get("color")}
    nuevo = {"nombre": nombre, "quiere": quiere}
    if quiere:
        nuevo |= {"base": base, "puso": quiere}
    pone = quiere or (base["modo"] if sigue else "")
    texto = None
    if pone and pone != actual:
        texto = luces.iniciar(pone, None if quiere else base["color"])
        log(f"Escritorio {nombre}: {texto}")
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(nuevo, ensure_ascii=False), encoding="utf-8")
    return texto
