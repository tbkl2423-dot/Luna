"""Cómo está hecho Moon (Norbanner reescrito) y cómo funcionan sus parches, para que Ollama lo consulte (2026-12-21,
usuario: "ollama está conectado al norbanner reescrito, él debe saber cómo funcionan los parches y cómo está hecho").

Todo sale del código de AHORA: los parches de norbanner_update.py con el comentario que dice por qué se hicieron, y la
fuente que se compila. Solo lee."""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import moon_nombre

VACIAS = {"norbanner", "moon", "parche", "parches", "codigo", "como", "funciona", "funcionan", "esta", "estan", "hecho",
          "hecha", "donde", "archivo", "para", "luna", "cual", "cuales", "sobre", "tiene", "hace", "dibuja", "parte"}
IGNORA = {"target", "node_modules", "dist", ".git"}


def _normal(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def _raices(buscar):
    return {p[:6] for p in re.findall(r"[a-z0-9]{3,}", _normal(buscar).replace("_", " ")) if p not in VACIAS}


def _version():
    from .herramientas import norbanner
    return norbanner.parche_actual()["version"]


def _raiz():
    from .herramientas import norbanner_update as nu
    return Path(nu.carpeta(_version()))


@lru_cache(maxsize=1)
def _motivos():
    """{grupo: comentario que lo explica} leído de norbanner_update.py."""
    from .herramientas import norbanner_update as nu
    lineas = Path(nu.__file__).read_text(encoding="utf-8").splitlines()
    salida, bloque = {}, []
    for x in lineas:
        if x.startswith("#"):
            bloque.append(x.strip("# -"))
        elif m := re.match(r"(PARCHES\w*)\s*=\s*\[", x):
            salida.setdefault(m[1], " ".join(bloque))
            bloque = []
        elif not x.strip():
            bloque = []
    return salida


def grupos():
    """[(grupo, motivo, [(archivo, ancla, nuevo)])], cada parche una sola vez."""
    from .herramientas import norbanner_update as nu
    vistos, salida = set(), []
    nombres = sorted((n for n in dir(nu) if n.startswith("PARCHES_")), key=lambda n: list(_motivos()).index(n) if n in _motivos() else 99)
    for n in [*nombres, "PARCHES"]:  # PARCHES junta los demás: al final solo quedan los suyos
        suyos = [p for p in getattr(nu, n) if p not in vistos]
        vistos.update(suyos)
        if suyos:
            salida.append((n.removeprefix("PARCHES").strip("_").lower() or "marco", _motivos().get(n, ""), suyos))
    return salida


def _fuentes(raiz):
    for f in sorted(raiz.rglob("*")):
        if f.suffix in (".rs", ".tsx", ".ts", ".css") and not IGNORA & set(f.relative_to(raiz).parts):
            yield f


def _para_que(texto):
    """La primera explicación del archivo (//! en Rust, // en TypeScript)."""
    m = re.match(r"\s*(?://[!/]? ?(.+))", texto)
    return m[1].strip()[:110] if m else ""


def mapa():
    from .herramientas import norbanner_update as nu
    raiz = _raiz()
    lineas = [f"Moon es Norbanner {_version()} reescrito por Luna. Código: {raiz}",
              "Partes: apps/shell (Rust: barra, escritorio, widgets), apps/settings (Tauri + React: panel con Chat y Equipo), "
              "crates/ (config, tema, letras, audio, Windows).",
              "Configuración viva: %APPDATA%\\Norbanner\\shell.json; se cambia con controlar, SIN compilar.",
              "Datos de Luna para sus widgets: %LOCALAPPDATA%\\Norbanner\\luna_*.json; un clic corre luna.widgets_accion. "
              "El panel llama a `python -m luna panel-luna`.",
              f"Moon es el código principal: NO se parcha Norbanner. Lo que ya cambiamos sobre el original son {len(nu.TODOS)} cambios (cada "
              "uno con su porqué). Se compila con cargo, se respalda, se instala, se prueba y, si se cae, regresa todo.",
              "Archivos propios de Luna: " + ", ".join(Path(k).name for k in {**nu.NUEVOS_SHELL, **nu.NUEVOS}) + ".",
              "Si el autor publica otra versión, tú revisas todo su código nuevo y lo escribes en Moon, en una copia; compila y el usuario confirma.",
              "Grupos de cambios: " + "; ".join(f"{g} ({len(p)})" for g, _, p in grupos()) + ".",
              "Para el detalle, busca un tema (en español e inglés, p. ej. «menu launcher»)."]
    return "\n".join(lineas)


def _aplicado(raiz, archivo, nuevo):
    try:
        texto = (raiz / moon_nombre.ruta(archivo)).read_text(encoding="utf-8").replace("\r\n", "\n")
    except OSError:
        return "no encuentro el archivo"
    if not nuevo.strip():
        return "quita código"
    return "puesto" if moon_nombre.texto(nuevo) in texto else "no está igual: lo cambió otro parche o falta"


def _cambio(ancla, nuevo, largo=None):
    """Solo los renglones que cambian: (antes, ahora)."""
    a, n = ([x.strip() for x in t.splitlines() if x.strip()] for t in (ancla, nuevo))
    quita, pone = [x for x in a if x not in n], [x for x in n if x not in a]
    if not quita and not pone:  # los mismos renglones en otro orden
        quita, pone = a, n
    return " / ".join(quita)[:largo] or "(no quita nada)", " / ".join(pone)[:largo] or "(solo lo quita)"


def buscar(tema, maximo=None):
    """Lo que hay sobre un tema: grupos de parches (por qué y dónde) y los renglones del código."""
    raices = _raices(tema)
    if not raices:
        return mapa()
    raiz, salida = _raiz(), []

    def puntos(texto):
        n = _normal(texto)
        return sum(r in n for r in raices)

    hallados = []
    for g, motivo, parches in grupos():
        for archivo, ancla, nuevo in parches:
            p = 3 * puntos(g) + 2 * puntos(motivo) + 2 * puntos(archivo) + puntos(nuevo)
            if p:
                hallados.append((p, g, motivo, archivo, ancla, nuevo))
    hallados.sort(key=lambda x: -x[0])
    dichos = set()
    for _, g, motivo, archivo, ancla, nuevo in hallados:
        if g not in dichos and motivo:
            salida.append(f"Grupo {g}: {motivo}")
        dichos.add(g)
        antes, ahora = _cambio(ancla, nuevo)
        salida.append(f"- cambio en {moon_nombre.ruta(archivo)} ({_aplicado(raiz, archivo, nuevo)})\n    antes: {antes}\n    ahora: {ahora}")
    archivos = []
    for f in _fuentes(raiz):
        texto = f.read_text(encoding="utf-8", errors="replace")
        rel = f.relative_to(raiz).as_posix()
        p = 5 * puntos(rel) + 3 * puntos(_para_que(texto)) + puntos(texto)
        if p > 1:
            archivos.append((p, rel, texto))
    archivos.sort(key=lambda x: (-x[0], len(x[1])))
    if archivos:
        salida.append("Código:")
    for _, rel, texto in archivos:
        filas = [(puntos(x), i, x.strip()) for i, x in enumerate(texto.splitlines(), 1)]
        # primero dónde se define (fn, struct...), luego donde se usa
        filas = sorted((x for x in filas if x[0]), key=lambda x: (-x[0], not re.match(r"(pub |export |async )*(fn|struct|enum|function|const)\b", x[2]), x[1]))
        salida.append(f"{rel}: {_para_que(texto)}\n" + "\n".join(f"  {i}: {x}" for _, i, x in sorted(filas, key=lambda y: y[1])))
    if not salida:
        return f"No encontré «{tema}» en los parches ni en el código de Moon.\n" + mapa()
    return "\n".join(salida)[:maximo]
