"""Con qué escribe Ollama código de Moon (2026-12-21): el modelo dice QUÉ renglones cambian y cómo quedan; el código arma el
cambio exacto. Lo usa moon_actualizar.py. (Los parches sueltos se quitaron: Moon ya es nuestro código.)"""
import difflib
import re
import subprocess

from . import nucleo


def _preguntar(cfg, modelo, mensajes, esquema, largo=1600):
    c = cfg.get("parchador") or {}
    r = nucleo._ollama(cfg, "/api/chat", {
        "model": modelo, "stream": False, "think": False, "format": esquema.model_json_schema(), "messages": mensajes,
        "keep_alive": "5m", "options": {"temperature": 0, "num_ctx": c.get("num_ctx", 8192), "num_predict": largo}},
        timeout=c.get("timeout_s", 900))
    return esquema.model_validate_json(r["message"]["content"])


def modelo(cfg):
    from . import cerebro
    return (cfg.get("parchador") or {}).get("modelo") or cerebro._modelo(cfg)


def dentro(lineas, renglon):
    """Los bloques que contienen ese renglón, de afuera hacia adentro (2026-12-21: cambió el texto en inglés y le pidieron el
    español; los dos renglones se ven iguales, solo el bloque dice cuál es)."""
    sangria = lambda x: len(x) - len(x.lstrip())  # noqa: E731
    actual, salida = sangria(lineas[renglon - 1]), []
    for x in reversed(lineas[:renglon - 1]):
        if x.strip() and sangria(x) < actual and x.strip()[0] not in "})]/#*":
            salida.insert(0, x.strip()[:110])
            actual = sangria(x)
        if not actual:
            break
    return " > ".join(salida)


def armar(texto, desde, hasta, nuevo):
    """(ancla, nuevo) exactos a partir de los renglones que dijo el modelo; crece hacia arriba hasta que el ancla sea única.
    2026-12-21: copiando el ancla letra por letra el modelo falló 4 de 4 veces."""
    lineas = texto.split("\n")
    if not 1 <= desde <= hasta <= len(lineas):
        return "", ""
    nuevo = "\n".join(re.sub(r"^\s*\d+\| ?", "", x) for x in nuevo.strip("\n").split("\n"))  # a veces copia los números
    a = desde - 1
    while True:
        ancla, queda = ("\n".join([*lineas[a:desde - 1], *x]) for x in (lineas[desde - 1:hasta], [nuevo]))
        if (texto.count(ancla) == 1 and texto.replace(ancla, queda).count(queda) == 1) or a == 0 or desde - a > 15:
            return ancla, queda
        a -= 1


def cambio(ancla, nuevo):
    """(quita, pone) de verdad, renglón por renglón."""
    d = [x for x in difflib.ndiff(ancla.splitlines(), nuevo.splitlines())]
    return [x[2:] for x in d if x.startswith("- ") and x[2:].strip()], [x[2:] for x in d if x.startswith("+ ") and x[2:].strip()]


def _correr(args, carpeta):
    return subprocess.run([str(a) for a in args], cwd=carpeta, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1800, creationflags=0x08000000 | 0x4000)  # sin ventana y con prioridad baja
