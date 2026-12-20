"""El Norbanner de Luna (2026-12-16).

Usuario: "se supone que tenemos Norbanner en Luna, por eso reescribimos su código; Luna adaptó Norbanner en su
código fuente; las actualizaciones son solo para ayudar a Luna a corregir errores de Norbanner". Eligió: tomar
ARREGLOS y OPTIMIZACIONES (nunca diseño ni funciones nuevas), sola y con candados.

Así que una versión nueva del autor NO se instala. Su código es una fuente de arreglos para el código de Luna
(la carpeta del exe parchado, hoy Norbanner-0.1.90):
  1. Las notas de cada versión nueva (sección Español) se clasifican con la IA: arreglo / optimizacion / diseno.
  2. Se calcula el diff del autor entre la última versión revisada y la nueva (código LIMPIO de sus zips).
  3. Por cada arreglo u optimización, CLAUDE elige qué pedazos (hunks) del diff le pertenecen. (Primero lo hacía la
     IA local; en la prueba real del 2026-12-16 gemma4:12b eligió mal los 6 y se habría colado diseño, así que el
     usuario eligió: Luna detecta sola -> `detectar`, Claude elige el código -> `meter`.)
  4. Candados: los pedazos se copian TAL CUAL; si alguno no entra limpio en el código de Luna (p. ej. ahí hay un
     parche de Luna), ese arreglo se salta. Nunca se toca el actualizador ni los números de versión. Se compila
     después de cada arreglo: si no compila, se regresa ese arreglo y se salta.
  5. Se instala el Norbanner de Luna recompilado, con prueba de humo (abrir tablero, volumen, menú): si se cae,
     todo regresa solo.
  6. Notificación: qué arreglos tomó, cuáles no entraron y cuánto diseño dejó fuera.
"""
import difflib
import json
import re
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from . import norbanner, norbanner_update as nu

ESTADO = "norbanner_luna.json"
TOMAR = ("arreglo", "optimizacion")
TEXTO = (".rs", ".ts", ".tsx", ".js", ".css", ".html", ".toml", ".json", ".md")
NUNCA = ("updater", "pubkey", "latest.json", ".github/", "CHANGELOG", "README")  # el actualizador está apagado
MAX_ARCHIVOS = 4
MAX_TEXTO = 22000  # lo que se le enseña a la IA de una vez (~6-7 mil tokens)


# ---------------- estado ----------------

def _ruta():
    from . import sistema
    return Path(sistema.CARPETA) / ESTADO


def leer_estado():
    try:
        e = json.loads(_ruta().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        e = {}
    e.setdefault("revisada", norbanner.parche_actual()["version"])  # el autor, hasta dónde ya se revisó
    e.setdefault("tomados", [])
    e.setdefault("saltados", [])
    return e


def guardar_estado(e):
    _ruta().parent.mkdir(parents=True, exist_ok=True)
    _ruta().write_text(json.dumps(e, ensure_ascii=False, indent=2), encoding="utf-8")


def fuente_luna():
    """La carpeta del código de Luna: la del exe parchado (…/Norbanner-0.1.90/target/release/norbanner.exe)."""
    return Path(norbanner.parche_actual()["exe"]).parents[2]


# ---------------- código limpio del autor y su diff ----------------

def zip_limpio(version):
    destino = nu.FUENTES / "descarga" / f"v{version}.zip"
    if not destino.is_file():
        nu.norbanner_descargar(f"https://github.com/{norbanner.REPO}/archive/refs/tags/v{version}.zip", destino)
    return destino


def _archivos(version):
    """{ruta: texto} del código limpio del autor (sin extraer: se lee del zip)."""
    salida = {}
    with zipfile.ZipFile(zip_limpio(version)) as z:
        for n in z.namelist():
            ruta = n.split("/", 1)[1] if "/" in n else ""
            if ruta and not n.endswith("/") and ruta.endswith(TEXTO):
                salida[ruta] = z.read(n).decode("utf-8", errors="replace").replace("\r\n", "\n")
    return salida


def pedazos(viejos, nuevos, contexto=3):
    """Los cambios del autor como pedazos numerados: [{id, archivo, antes, despues, texto}]. `antes`/`despues` son
    bloques completos (contexto incluido) para buscarlos y reemplazarlos en el código de Luna."""
    salida = []
    for archivo in sorted(set(viejos) | set(nuevos)):
        a, b = viejos.get(archivo), nuevos.get(archivo)
        if a == b or b is None or any(x in archivo for x in NUNCA):
            continue  # sin cambios, borrado por el autor (no se borra nada de Luna) o del actualizador
        if a is None:  # archivo nuevo
            salida.append({"id": len(salida) + 1, "archivo": archivo, "antes": None, "despues": b,
                           "texto": f"(archivo nuevo, {b.count(chr(10))} líneas)\n" + b[:1200]})
            continue
        al, bl = a.splitlines(keepends=True), b.splitlines(keepends=True)
        # Pedazos FINOS (1 línea de contexto): un arreglo junto a un cambio de diseño quedan separados y la IA puede
        # elegir solo el arreglo. Para encontrarlo en el código de Luna se le agregan líneas iguales alrededor.
        for grupo in difflib.SequenceMatcher(None, al, bl, autojunk=False).get_grouped_opcodes(1):
            i1, i2, j1, j2 = grupo[0][1], grupo[-1][2], grupo[0][3], grupo[-1][4]
            extra = 0
            while extra < contexto - 1 and i1 > 0 and j1 > 0 and al[i1 - 1] == bl[j1 - 1]:
                i1, j1, extra = i1 - 1, j1 - 1, extra + 1
            extra = 0
            while extra < contexto - 1 and i2 < len(al) and j2 < len(bl) and al[i2] == bl[j2]:
                i2, j2, extra = i2 + 1, j2 + 1, extra + 1
            antes, despues = "".join(al[i1:i2]), "".join(bl[j1:j2])
            if _toca_version(antes, despues) or _prohibido(antes + despues):
                continue
            texto = "".join(difflib.unified_diff(al[i1:i2], bl[j1:j2], n=contexto, lineterm=""))
            salida.append({"id": len(salida) + 1, "archivo": archivo, "antes": antes, "despues": despues,
                           "texto": "\n".join(texto.splitlines()[2:])})
    return salida


CONTENIDO_PROHIBIDO = ("updater", "pubkey", "endpoints", "latest.json", "CURRENT_VERSION")


def _prohibido(texto):
    """2026-12-16, prueba real: la IA eligió la clave del actualizador del autor (en tauri.conf.json) y la versión del
    formato de shell.json (CURRENT_VERSION) como "arreglo". El actualizador está apagado en Luna y el formato de su
    configuración es el de Luna: esos pedazos nunca se ofrecen."""
    return any(p in texto for p in CONTENIDO_PROHIBIDO)


def _toca_version(antes, despues):
    """Un pedazo que solo sube el número de versión (Release 0.1.94) nunca se toma."""
    q = [l for l in antes.splitlines() if l not in despues.splitlines()]
    p = [l for l in despues.splitlines() if l not in antes.splitlines()]
    return bool(q or p) and all('"version"' in l or l.strip().startswith("version") for l in q + p)


# ---------------- aplicar un pedazo tal cual ----------------

def aplicar(texto, pedazo):
    """El texto con el pedazo puesto, o None si no entra limpio. Primero con todo su contexto; si no, con una sola
    línea de contexto por lado (el resto del bloque debe coincidir EXACTO y estar una sola vez)."""
    if pedazo["antes"] is None:
        return None if texto is not None else pedazo["despues"]
    if texto is None:
        return None
    if texto.count(pedazo["antes"]) == 1:
        return texto.replace(pedazo["antes"], pedazo["despues"])
    a, d = pedazo["antes"].splitlines(keepends=True), pedazo["despues"].splitlines(keepends=True)
    comun_ini = 0
    while comun_ini < min(len(a), len(d)) and a[comun_ini] == d[comun_ini]:
        comun_ini += 1
    comun_fin = 0
    while comun_fin < min(len(a), len(d)) - comun_ini and a[-1 - comun_fin] == d[-1 - comun_fin]:
        comun_fin += 1
    # candado: se quita contexto lejano, pero SIEMPRE queda 1 línea igual arriba y 1 abajo del cambio (si el
    # pedazo las trae): pegado a un parche de Luna no coincide y se salta
    ini, fin = max(0, comun_ini - 1), max(0, comun_fin - 1)
    a2, d2 = "".join(a[ini:len(a) - fin]), "".join(d[ini:len(d) - fin])
    if a2.strip() and texto.count(a2) == 1:
        return texto.replace(a2, d2)
    return _solo_agrega(texto, a, d, comun_ini, comun_fin)


def _solo_agrega(texto, a, d, comun_ini, comun_fin, cerca=2):
    """2026-12-16 (prueba de compilación real): el arreglo de la música solo AGREGA un campo (`music_tick`), pero
    sus líneas vecinas hablan del fondo de Wallpaper Engine que el autor metió en 0.1.91 y Luna no tiene. Si el
    pedazo no quita nada, se ubica junto a la vecina MÁS CERCANA (2 líneas a lo más) que esté una sola vez en el
    código de Luna y sea una línea con contenido (no un "}" suelto). El compilador decide si quedó bien."""
    if comun_ini + comun_fin != len(a):  # quita o cambia líneas: aquí no se adivina
        return None
    nuevo = "".join(d[comun_ini:len(d) - comun_fin])
    if not nuevo.strip():
        return None
    lineas = texto.splitlines(keepends=True)

    def unica(linea):
        return len(linea.strip()) >= 12 and sum(1 for l in lineas if l == linea) == 1

    for linea in reversed(a[max(0, comun_ini - cerca):comun_ini]):  # arriba: va justo después de ella
        if unica(linea):
            i = lineas.index(linea)
            return "".join(lineas[:i + 1]) + nuevo + "".join(lineas[i + 1:])
    for linea in a[comun_ini:comun_ini + cerca]:  # abajo: va justo antes de ella
        if unica(linea):
            i = lineas.index(linea)
            return "".join(lineas[:i]) + nuevo + "".join(lineas[i:])
    # Rust: un campo al FINAL de un struct ("}", "", "impl App {" debajo): va antes del "}" de `struct App`
    abajo = [l.strip() for l in a[comun_ini:comun_ini + 4]]
    m = next((re.match(r"impl(?:<[^>]*>)? (\w+)\b", l) for l in abajo if l.startswith("impl")), None)
    if m and abajo[:1] == ["}"]:
        inicio = [i for i, l in enumerate(lineas)
                  if re.match(rf"\s*(pub(\([\w:]+\))? )?struct {m.group(1)}\b[^;]*\{{\s*$", l)]
        if len(inicio) == 1:
            sangria = re.match(r"\s*", lineas[inicio[0]]).group(0)
            fin = next((i for i in range(inicio[0] + 1, len(lineas)) if lineas[i].rstrip("\n") == sangria + "}"),
                       None)
            if fin is not None:
                return "".join(lineas[:fin]) + nuevo + "".join(lineas[fin:])
    return None


# ---------------- la IA: clasificar y elegir (no escribe código) ----------------

class Clase(BaseModel):
    n: int
    categoria: Literal["arreglo", "optimizacion", "diseno"]


class Clasificacion(BaseModel):
    puntos: list[Clase]


SISTEMA = ("Ayudas a Luna, que tiene su propia versión de Norbanner (una barra de tareas en Rust) con su propio "
           "diseño. Del proyecto original solo se toman ARREGLOS de errores y OPTIMIZACIONES; nada de diseño ni "
           "funciones nuevas. Responde solo el JSON.")


def clasificar(cfg, puntos, preguntar, log=print):
    """{índice: categoría}. Lo que la IA no clasifique cuenta como diseño (no se toma)."""
    lista = "\n".join(f"{i}. {p}" for i, p in enumerate(puntos))
    r = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
        "Clasifica cada punto de las notas de versión:\n- arreglo: algo que estaba roto o mal y ahora funciona "
        "(\"ya funciona\", \"vuelve a\", \"ya no se corta\", \"devuelve\").\n- optimizacion: lo mismo pero más ligero o "
        "rápido (menos CPU, memoria, redibujos).\n- diseno: algo nuevo o un cambio de apariencia, posición, "
        "comportamiento o ajustes.\nSi dudas, diseno.\n\n" + lista)}], Clasificacion, log)
    clases = {c.n: c.categoria for c in r.puntos if 0 <= c.n < len(puntos)}
    return {i: clases.get(i, "diseno") for i in range(len(puntos))}


# ---------------- tomar los arreglos ----------------

def _notas(desde, hasta):
    """[(versión, punto)] de las versiones del autor > desde y <= hasta."""
    rels = sorted((r for r in norbanner._api(f"/repos/{norbanner.REPO}/releases?per_page=30")
                   if not r.get("prerelease") and norbanner._v(desde) < norbanner._v(r["tag_name"]) <=
                   norbanner._v(hasta)), key=lambda r: norbanner._v(r["tag_name"]))
    return [(r["tag_name"].lstrip("v"), p) for r in rels for p in norbanner.notas_en_espanol(r.get("body"))]


def _compilar(raiz, version, panel_tocado):
    exe = nu.compilar(raiz, version)
    panel = nu.compilar_panel(raiz, version) if panel_tocado else None
    return exe, panel


def detectar(cfg, log=print, preguntar=None):
    """Lo que hace Luna SOLA (2026-12-16, el usuario eligió "Luna detecta, Claude mete" después de que en la prueba
    real gemma eligió mal el código de los 6 arreglos): revisa las versiones nuevas del autor, separa arreglos y
    optimizaciones del diseño y los deja PENDIENTES. No toca código. Devuelve (texto, resumen o None)."""
    from . import norbanner_adaptar
    preguntar = preguntar or norbanner_adaptar.preguntar
    est = leer_estado()
    desde, hasta = est["revisada"], nu.ultima()
    if norbanner._v(hasta) <= norbanner._v(desde):
        return f"Norbanner de Luna al día: ya revisé hasta la {desde} del autor.", None
    puntos = _notas(desde, hasta)
    log(f"norbanner Luna: reviso {len(puntos)} cambios del autor ({desde} → {hasta})")
    clases = clasificar(cfg, [p for _, p in puntos], preguntar, log) if puntos else {}
    nuevos = [{"version": v, "punto": p, "categoria": clases[i]} for i, (v, p) in enumerate(puntos)
              if clases.get(i) in TOMAR and not _prohibido(p.lower().replace("actualizaciones", "updater"))]
    diseno = len(puntos) - len(nuevos)
    est["revisada"] = hasta
    est.setdefault("pendientes", [])
    est["pendientes"] += nuevos
    guardar_estado(est)
    resumen = {"desde": desde, "version": hasta, "pendientes": nuevos, "diseno": diseno}
    texto = (f"Norbanner del autor {desde} → {hasta}: {len(nuevos)} arreglo(s)/optimización(es) pendientes para el "
             f"Norbanner de Luna; {diseno} cambio(s) de diseño quedan fuera.")
    return texto, resumen


def meter(cfg, eleccion, log=print):
    """Lo que hace Luna cuando CLAUDE eligió el código: eleccion = [{"punto": ..., "pedazos": [ids]}], con los ids
    de pedazos(_archivos(base_autor), _archivos(hasta)). Cada pedazo se copia tal cual (con sus candados), se
    compila por arreglo y se instala con prueba de humo. Devuelve (texto, prev o None, resumen)."""
    est = leer_estado()
    base_autor = est.get("base_autor") or norbanner.parche_actual()["version"]
    todos = pedazos(_archivos(base_autor), _archivos(est["revisada"]))
    items, malos = [], []
    for e in eleccion:
        ids = set(e["pedazos"])
        elegidos = [x for x in todos if x["id"] in ids]
        if len(elegidos) != len(ids):
            malos.append({"punto": e["punto"], "por": "pedazos que no existen en el diff"})
        else:
            items.append({"punto": e["punto"], "objetos": elegidos})
    return _meter(cfg, items, log, malos)


RONDAS_FALTANTES = 3
MAX_POR_NOMBRE = 3  # un nombre que aparece en más pedazos no dice cuál falta: no se adivina


def faltantes(error, reserva, elegidos):
    """Sin IA (2026-12-16): rustc nombra lo que falta entre `comillas` ("no field `music_tick`", "cannot find
    function `bar_under`", "function `pinnable_path` is private"). Se buscan esos nombres en las líneas CAMBIADAS de
    los demás pedazos de la misma versión del autor."""
    nombres = {n for n in re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", error)
               if len(n) >= 4 and n not in {"self", "Self", "None", "Some", "String", "bool"}}
    ya = {p["id"] for p in elegidos}
    extra = []
    for n in sorted(nombres):
        dan = [p for p in reserva if p["id"] not in ya and re.search(rf"\b{n}\b", _cambiadas(p))]
        if 0 < len(dan) <= MAX_POR_NOMBRE:
            extra += [p for p in dan if p not in extra]
    return extra


def _meter(cfg, items, log=print, no_entraron=None):
    """El núcleo, con sus candados: items = [{"punto", "objetos": [pedazos]}]."""
    from . import norbanner_adaptar
    est = leer_estado()
    hasta = est["revisada"]
    raiz = fuente_luna()
    base = norbanner.parche_actual()["version"]
    respaldo_src = nu.RESPALDOS / f"Norbanner-Luna-codigo-{time.strftime('%Y%m%d-%H%M%S')}"
    tomados, no_entraron, tocados = [], list(no_entraron or []), {}
    panel_tocado = False
    def probar(elegidos):
        """Mete los pedazos y compila. None si quedó; si no, (motivo, error del compilador o None)."""
        cambios = {}
        for p in elegidos:
            ruta = raiz / p["archivo"]
            actual = cambios.get(p["archivo"], ruta.read_text(encoding="utf-8").replace("\r\n", "\n")
                                 if ruta.is_file() else None)
            nuevo = aplicar(actual, p)
            if nuevo is None:
                return f"no entra limpio en {p['archivo']} (ahí Luna tiene su propio código)", None
            cambios[p["archivo"]] = nuevo
        antes = {}
        for a, t in cambios.items():  # respaldo del código de Luna antes de tocarlo (una vez por archivo)
            ruta = raiz / a
            antes[a] = ruta.read_text(encoding="utf-8") if ruta.is_file() else None
            if a not in tocados:
                tocados[a] = antes[a]
                if antes[a] is not None:
                    (respaldo_src / a).parent.mkdir(parents=True, exist_ok=True)
                    (respaldo_src / a).write_text(antes[a], encoding="utf-8", newline="")
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(t, encoding="utf-8", newline="\n")
        este_panel = any(a.startswith("apps/settings") for a in cambios)
        try:
            norbanner_adaptar._esperar_sin_juego(cfg, log)
            _compilar(raiz, base, este_panel)
        except RuntimeError as ex:
            for a, t in antes.items():  # este arreglo no compila: se regresa solo él
                if t is None:
                    (raiz / a).unlink(missing_ok=True)
                else:
                    (raiz / a).write_text(t, encoding="utf-8", newline="")
            return "no compiló: " + str(ex)[:200], str(ex)
        e["panel"] = este_panel
        return None

    for e in items:
        punto, elegidos = e["punto"], list(e["objetos"])
        fallo = probar(elegidos)
        for _ in range(RONDAS_FALTANTES):  # lo que el compilador dice que falta, de la misma versión del autor
            if not fallo or not fallo[1] or not e.get("reserva"):
                break
            extra = faltantes(fallo[1], e["reserva"], elegidos)
            if not extra:
                break
            log(f"norbanner Luna: «{punto[:50]}» necesita también los pedazos {[p['id'] for p in extra]}")
            elegidos += extra
            fallo = probar(elegidos)
        if fallo:
            no_entraron.append({"punto": punto, "por": fallo[0]})
            continue
        ids = {p["id"] for p in elegidos}
        panel_tocado |= e.get("panel", False)
        tomados.append({"punto": punto, "pedazos": sorted(ids), "version": hasta})
        log(f"norbanner Luna: metí «{punto[:80]}»")
    resumen = {"version": hasta, "tomados": tomados, "no_entraron": no_entraron, "diseno": 0}
    if not tomados:
        return "No entró ningún arreglo en el Norbanner de Luna; no instalé nada.", None, resumen
    prev = instalar(cfg, raiz, base, panel_tocado, respaldo_src, tocados)
    hechos = {t["punto"] for t in tomados}
    est["pendientes"] = [p for p in est.get("pendientes", []) if p["punto"] not in hechos]
    est["tomados"] += tomados
    est["saltados"] += no_entraron
    guardar_estado(est)
    texto = f"El Norbanner de Luna tiene {len(tomados)} arreglo(s) nuevo(s): " + "; ".join(t["punto"][:80] for t in tomados)
    return texto, prev, resumen


# ---------------- Luna SOLA, sin Claude (2026-12-16: "Luna debe leer el código sin tu ayuda porque no todas las
# computadoras tienen Claude") ----------------
# Lo aprendido de la prueba real: gemma elegía pedazos de OTRAS funciones (y algunos compilaban). Aquí manda la
# PRECISIÓN: mejor saltar un arreglo que meter diseño. Tres filtros antes de los candados de siempre:
#   1. Solo el diff de la versión que trae el arreglo (no todo lo que cambió desde la de Luna).
#   2. Palabras: la IA traduce el arreglo a palabras del código; un pedazo solo puede elegirse si sus LÍNEAS
#      CAMBIADAS (o su archivo) las traen. Lo revisa el código, no la IA. (Habría descartado 4 de los 6 errores.)
#   3. Segunda opinión: cada pedazo elegido se le vuelve a preguntar a la IA, solo, con un sí/no.
MAX_CANDIDATOS = 40  # más pedazos con esas palabras = el arreglo no se distingue del resto: se salta


class Palabras(BaseModel):
    palabras: list[str]


class Veredicto(BaseModel):
    que_hace: str
    es_parte: bool


def _cambiadas(p):
    """Las líneas que el pedazo agrega o quita (sin el contexto), en minúsculas, más su archivo."""
    lineas = [l[1:] for l in p["texto"].splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    return (p["archivo"] + "\n" + "\n".join(lineas)).lower()


def _anterior(version):
    tags = sorted((r["tag_name"].lstrip("v") for r in norbanner._api(f"/repos/{norbanner.REPO}/releases?per_page=30")
                   if not r.get("prerelease")), key=norbanner._v)
    previas = [t for t in tags if norbanner._v(t) < norbanner._v(version)]
    return previas[-1] if previas else None


def elegir_local(cfg, punto, version, preguntar, log=print):
    """(pedazos elegidos, motivo si no hubo). Nunca escribe código: solo elige y comprueba."""
    previa = _anterior(version)
    if not previa:
        return [], "no encontré la versión anterior del autor"
    todos = pedazos(_archivos(previa), _archivos(version))
    r = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
        f"Arreglo de Norbanner (Rust, Windows): «{punto}»\n\nDame de 3 a 8 palabras EN INGLÉS como aparecerían en el "
        "código que lo arregla (nombres de funciones, variables o módulos; p. ej. battery, launcher, focus, drag, "
        "pin, redraw, fps). Solo palabras sueltas, sin frases.")}], Palabras, log)
    palabras = {w.strip().lower() for w in r.palabras if 3 <= len(w.strip()) <= 30 and " " not in w.strip()}
    if not palabras:
        return [], "la IA no dio palabras para buscarlo"
    candidatos = [p for p in todos if any(w in _cambiadas(p) for w in palabras)]
    if not candidatos:
        return [], f"ningún cambio del autor trae {sorted(palabras)}"
    if len(candidatos) > MAX_CANDIDATOS:
        return [], f"{len(candidatos)} cambios traen esas palabras: no se distingue del resto"
    return _decidir(cfg, punto, candidatos, preguntar, log)


def _decidir(cfg, punto, candidatos, preguntar, log=print):
    """De unos candidatos: la IA elige y cada elegido pasa una segunda opinión. Lo que falte para compilar lo
    agrega después el compilador (faltantes)."""
    texto = "\n\n".join(f"### pedazo {p['id']} ({p['archivo']})\n{p['texto'][:1500]}" for p in candidatos)[:MAX_TEXTO]
    e = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
        f"Arreglo: «{punto}»\n\nCambios del autor en esa versión:\n{texto}\n\n¿Qué pedazos son EXACTAMENTE este "
        "arreglo? Ninguno de otras funciones o de diseño. Si dudas de uno, déjalo fuera. Si ninguno, lista vacía.")}],
        Eleccion, log)
    ids = {p["id"] for p in candidatos}
    elegidos = [p for p in candidatos if p["id"] in set(e.pedazos) & ids]
    confirmados = []
    for p in elegidos:  # segunda opinión, pedazo por pedazo
        v = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
            f"Este cambio de código:\n{p['texto'][:2500]}\n\nDi en una línea qué hace, y si forma parte de este "
            f"arreglo: «{punto}». es_parte = true SOLO si estás seguro.")}], Veredicto, log)
        if v.es_parte:
            confirmados.append(p)
        else:
            log(f"norbanner Luna: descarté el pedazo {p['id']} ({v.que_hace[:80]})")
    if not confirmados:
        return [], "ningún pedazo pasó la segunda revisión"
    return confirmados, None


class Eleccion(BaseModel):
    pedazos: list[int]
    razon: str


# ---------------- Qwen Code (2026-12-16, usuario: "instala qwen code, pruébalo y si puedes mételo a Luna") --------
# Un agente de código que BUSCA y LEE por su cuenta (grep, leer archivo) en vez de recibir todo en un solo mensaje.
# Corre en modo "plan" (solo lectura: no edita ni ejecuta) y sin internet. Solo ELIGE pedazos: meterlos sigue siendo
# de Luna, con sus candados (entra limpio, compila, prueba de humo, deshacer).
QWEN_EXCLUIR = ["web_fetch", "agent", "cron_create", "cron_delete", "cron_list", "loop_wakeup", "manage_memory",
                "send_message", "enter_worktree", "exit_worktree", "skill", "tool_call"]


def _qwen_exe(cfg):
    """{luna} = la carpeta Luna (E:\\Luna): este archivo está en {luna}\\Sistema\\luna\\herramientas."""
    luna = Path(__file__).resolve().parents[3]
    ruta = Path(str(cfg.get("norbanner_ia", {}).get("qwen_code", r"{luna}\Programas\QwenCode\qwen.cmd"))
                .replace("{luna}", str(luna)))
    return ruta if ruta.is_file() else None


def elegir_qwen_code(cfg, punto, version, log=print, correr=None, preguntar=None):
    """(pedazos elegidos, motivo si no hubo), como elegir_local: Qwen Code INVESTIGA (busca y lee) y propone; los
    candidatos pasan por la misma elección y segunda opinión que elegir_local."""
    import tempfile
    exe = _qwen_exe(cfg)
    if not exe and not correr:
        return [], "Qwen Code no está instalado"
    previa = _anterior(version)
    if not previa:
        return [], "no encontré la versión anterior del autor"
    todos = pedazos(_archivos(previa), _archivos(version))
    ia = cfg.get("norbanner_ia", {})
    with tempfile.TemporaryDirectory(prefix="luna-qwen-") as d:
        for p in todos:
            nombre = re.sub(r"[^A-Za-z0-9_.]", "_", p["archivo"])
            (Path(d) / f"{p['id']:03d}__{nombre}.diff").write_text(f"# {p['archivo']}\n{p['texto']}", encoding="utf-8")
        prompt = (f"Eres parte de Luna. En esta carpeta cada archivo .diff es UN cambio del autor de Norbanner (Rust); "
                  f"el número al inicio del nombre es su id. Arreglo publicado por el autor: «{punto}».\n"
                  "Usa grep_search y read_file para encontrar TODOS los cambios que forman ESE arreglo, incluidos los "
                  "que declaran o hacen públicos los campos y funciones que usa (si no, no compila). NO incluyas "
                  "cambios de otras funciones ni de diseño. Lee cada candidato antes de decidir.\n"
                  "Termina tu respuesta con UNA línea exactamente así: PEDAZOS: 12, 15, 40  (o PEDAZOS: ninguno)")
        args = [str(exe), "--auth-type", "openai", "--openai-base-url", cfg.get("ollama_url", "http://localhost:11434")
                + "/v1", "--openai-api-key", "ollama", "-m", ia.get("qwen_modelo", "qwen3.5:9b-codigo"),
                "--approval-mode", "plan", "--max-session-turns", "20", "--max-wall-time", "10m",
                "--exclude-tools", *QWEN_EXCLUIR, "-o", "stream-json", prompt]
        log(f"norbanner Luna: Qwen Code busca el código de «{punto[:60]}» ({len(todos)} cambios)")
        if correr:
            lineas = correr(args, d)
        else:
            from .. import nucleo
            from . import norbanner_adaptar
            norbanner_adaptar._esperar_sin_juego(cfg, log)  # jugando o en stream, espera
            with nucleo.turno_ollama(timeout=3600):  # las mismas reglas que el resto de Luna
                nucleo.solo_un_modelo(cfg)
                lineas = _correr_vigilado(args, d, log)
    leidos, texto = _seguimiento(lineas)
    m = re.findall(r"PEDAZOS:\s*([0-9 ,]+|ninguno)", texto)
    if m:
        ids = [] if m[-1].strip() == "ninguno" else [int(x) for x in re.findall(r"\d+", m[-1])]
    else:  # se atoró antes de responder: lo que investigó son los candidatos
        ids = leidos
        log(f"norbanner Luna: Qwen Code no terminó; tomo lo que investigó: {ids}")
    candidatos = [p for p in todos if p["id"] in set(ids)]
    if not candidatos:
        return [], "Qwen Code no encontró código para ese arreglo"
    if len(candidatos) > MAX_CANDIDATOS:
        return [], "Qwen Code no lo distinguió del resto"
    from . import norbanner_adaptar
    return _decidir(cfg, punto, candidatos, preguntar or norbanner_adaptar.preguntar, log)


def _seguimiento(lineas):
    """De la salida stream-json: (ids de los .diff que leyó, en orden y sin repetir; todo su texto)."""
    leidos, textos = [], []
    for linea in lineas:
        try:
            e = json.loads(linea)
        except ValueError:
            continue
        if e.get("type") == "result":
            textos.append(str(e.get("result") or ""))
        if e.get("type") != "assistant":
            continue
        for c in e.get("message", {}).get("content", []):
            if c.get("type") == "text":
                textos.append(c.get("text", ""))
            elif c.get("type") == "tool_use" and c.get("name") == "read_file":
                n = re.match(r"(\d+)__", Path(str(c.get("input", {}).get("file_path", ""))).name)
                if n and int(n.group(1)) not in leidos:
                    leidos.append(int(n.group(1)))
    return leidos, "\n".join(textos)


def _correr_vigilado(args, carpeta, log, repetidas=2):
    """Corre Qwen Code leyendo su avance; si repite la MISMA acción (el 9B se atoró leyendo un archivo 20 veces,
    2026-12-16), lo detiene: lo investigado hasta ahí sirve."""
    import subprocess
    p = subprocess.Popen(args, cwd=carpeta, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         encoding="utf-8", errors="replace", creationflags=0x08000000 | 0x4000)
    lineas, vistas = [], {}
    try:
        for linea in p.stdout:
            lineas.append(linea)
            try:
                e = json.loads(linea)
            except ValueError:
                continue
            for c in (e.get("message", {}).get("content", []) if e.get("type") == "assistant" else []):
                if c.get("type") == "tool_use":
                    clave = c.get("name", "") + json.dumps(c.get("input"), sort_keys=True)
                    vistas[clave] = vistas.get(clave, 0) + 1
                    if vistas[clave] > repetidas:
                        log("norbanner Luna: Qwen Code repite lo mismo; lo detengo")
                        p.kill()
                        return lineas
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=30)
    return lineas


class Mejora(BaseModel):
    novedad: str
    mejora: str
    como: str


class Mejoras(BaseModel):
    mejoras: list[Mejora]


def mejoras_diseno(cfg, desde, hasta, preguntar=None, log=print):
    """2026-12-16, usuario: "que al actualizar Luna te diga qué es lo nuevo del diseño, qué se puede mejorar y cómo
    mejorarlo". Lee las notas del autor, se queda con las de DISEÑO, mira los ajustes nuevos que trae su
    configuración y tu Norbanner de ahora, y propone mejoras concretas (con la frase para pedírselas a Luna).
    Devuelve [{"novedad", "mejora", "como"}] (lista vacía si no hubo diseño nuevo)."""
    from . import norbanner_adaptar
    preguntar = preguntar or norbanner_adaptar.preguntar
    puntos = _notas(desde, hasta)
    if not puntos:
        return []
    clases = clasificar(cfg, [p for _, p in puntos], preguntar, log)
    diseno = [p for i, (_, p) in enumerate(puntos) if clases.get(i) == "diseno"]
    if not diseno:
        return []
    lib = "crates/norbanner-config/src/lib.rs"
    try:
        viejo, nuevo = _archivos(desde).get(lib, ""), _archivos(hasta).get(lib, "")
        ajustes = norbanner.ajustes_nuevos("\n".join(difflib.unified_diff(viejo.splitlines(), nuevo.splitlines(),
                                                                          lineterm="")))
    except Exception:  # noqa: BLE001 - sin el código, igual se sugiere con las notas
        ajustes = []
    try:
        ahora = norbanner.resumen()
    except Exception:  # noqa: BLE001
        ahora = "(no pude leer tu Norbanner)"
    r = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
        f"Norbanner (la barra y el escritorio de esta PC) se actualizó de {desde} a {hasta}. Lo NUEVO de diseño, "
        "según su autor:\n" + "\n".join(f"- {p}" for p in diseno)
        + (f"\n\nAjustes nuevos que trae su configuración: {', '.join(ajustes)}" if ajustes else "")
        + f"\n\nAsí está el Norbanner del usuario ahora: {ahora}\n\n"
        "Para cada novedad que valga la pena (máximo 5): en `novedad` qué es, en una frase sencilla; en `mejora` "
        "qué se puede mejorar o aprovechar en ESTE escritorio; en `como`, cómo hacerlo: la frase exacta que el "
        "usuario le puede decir a Luna (p. ej. «pon las carpetas de apps en la barra») o el ajuste a cambiar. "
        "Español sencillo, sin inventar funciones que no estén en la lista.")}], Mejoras, log)
    return [m.model_dump() for m in r.mejoras[:5]]


def mejoras_texto(mejoras):
    if not mejoras:
        return ""
    return "Lo nuevo del diseño y cómo mejorarlo:\n" + "\n".join(
        f"• {m['novedad']}\n    Se puede mejorar: {m['mejora']}\n    Cómo: {m['como']}" for m in mejoras)


class Conviene(BaseModel):
    por: str
    conviene: bool


def conviene(cfg, pend, preguntar, log=print, diagnostico=None):
    """2026-12-16, usuario: "Luna diagnostica el estado del equipo y decide si le conviene al equipo o no".
    (sí/no, por qué). Lo comprobable va en código (sin batería, un arreglo de la batería no sirve); lo demás lo
    decide la IA con los sensores reales de esta PC."""
    import psutil
    texto = pend["punto"].lower()
    if re.search(r"bater[ií]a|battery", texto) and psutil.sensors_battery() is None:
        return False, "esta PC es de escritorio, sin batería"
    if diagnostico is None:
        from .. import sensores
        diagnostico = sensores.bloque_ia(cfg) or "(sin lectura de sensores)"
    r = preguntar(cfg, [{"role": "system", "content": SISTEMA}, {"role": "user", "content": (
        f"Arreglo/optimización que publicó el autor de Norbanner (la barra y el escritorio de esta PC): "
        f"«{pend['punto']}» ({pend.get('categoria', 'arreglo')}).\n{diagnostico}\n\n¿Le conviene a ESTA PC? Sí, si "
        "corrige algo que esta PC usa o la hace más ligera. No, si es para hardware que no tiene o empeora algo que "
        "los sensores muestran (p. ej. más uso de procesador con poca RAM libre). En `por`, una frase.")}],
        Conviene, log)
    return r.conviene, r.por


def tomar_solo(cfg, log=print, preguntar=None):
    """Mete los arreglos pendientes sin Claude, con los tres filtros y los candados. (texto, prev o None, resumen)."""
    from . import norbanner_adaptar
    preguntar = preguntar or norbanner_adaptar.preguntar
    est = leer_estado()
    items, saltados, no_conviene = [], [], []
    for pend in est.get("pendientes", []):
        try:
            si, por = conviene(cfg, pend, preguntar, log)
        except Exception as ex:  # noqa: BLE001 - sin diagnóstico no se decide: queda pendiente
            si, por = None, f"no pude diagnosticar: {type(ex).__name__}"
        if not si:
            log(f"norbanner Luna: «{pend['punto'][:60]}» no le conviene a esta PC: {por}")
            if si is False:  # decidido: ya no se vuelve a revisar
                no_conviene.append({"punto": pend["punto"], "por": "no le conviene a esta PC: " + por})
            else:
                saltados.append({"punto": pend["punto"], "por": por})
            continue
        try:
            if cfg.get("norbanner_ia", {}).get("elegidor") == "qwen_code" and _qwen_exe(cfg):
                objetos, motivo = elegir_qwen_code(cfg, pend["punto"], pend["version"], log, preguntar=preguntar)
            else:
                objetos, motivo = elegir_local(cfg, pend["punto"], pend["version"], preguntar, log)
        except Exception as ex:  # noqa: BLE001 - un arreglo que falla no detiene a los demás
            objetos, motivo = [], f"{type(ex).__name__}: {str(ex)[:120]}"
        if objetos:
            previa = _anterior(pend["version"])  # para completar lo que el compilador diga que falta
            items.append({"punto": pend["punto"], "objetos": objetos,
                          "reserva": pedazos(_archivos(previa), _archivos(pend["version"]))})
        else:
            saltados.append({"punto": pend["punto"], "por": motivo})
            log(f"norbanner Luna: salto «{pend['punto'][:60]}»: {motivo}")
    if no_conviene:  # decididos: salen de pendientes (lo demás lo guarda _meter)
        fuera = {n["punto"] for n in no_conviene}
        est["pendientes"] = [p for p in est.get("pendientes", []) if p["punto"] not in fuera]
        est.setdefault("saltados", []).extend(no_conviene)
        guardar_estado(est)
    if not items:
        resumen = {"version": est["revisada"], "tomados": [], "no_entraron": no_conviene + saltados, "diseno": 0}
        return "Luna no metió ningún arreglo (no convenían a esta PC o no se separaban con seguridad).", None, resumen
    texto, prev, resumen = _meter(cfg, items, log, saltados)  # _meter guarda los saltados; los no_conviene ya están
    resumen["no_entraron"] = no_conviene + resumen["no_entraron"]
    return texto, prev, resumen


def instalar(cfg, raiz, base, panel_tocado, respaldo_src, tocados):
    """Pone los exes recién compilados del código de Luna, con respaldo y prueba de humo."""
    exe = Path(raiz) / "target" / "release" / "norbanner.exe"
    panel = Path(raiz) / "target" / "release" / "norbanner-settings.exe"
    respaldo = nu.RESPALDOS / f"Norbanner-Luna-antes-{time.strftime('%Y%m%d-%H%M%S')}"
    respaldo.mkdir(parents=True, exist_ok=True)
    for n in nu.INSTALADOS:
        if (norbanner.EXE.parent / n).is_file():
            shutil.copy2(norbanner.EXE.parent / n, respaldo / n)
    prev = {"respaldo": str(respaldo), "codigo": str(respaldo_src), "raiz": str(raiz),
            "nuevos": [a for a, t in tocados.items() if t is None]}
    nu._cerrar_todo()
    nu._poner_exe(exe)
    if panel_tocado:
        nu._poner_exe(panel, norbanner.PANEL)
    norbanner.abrir()
    time.sleep(3)
    falla = None if norbanner.corriendo() else "al arrancar"
    falla = falla or nu.prueba_humo()
    if falla:
        deshacer(cfg, prev)
        raise RuntimeError(f"El Norbanner de Luna con los arreglos se cerró {falla}; regresé todo como estaba.")
    return prev


def deshacer(cfg, prev):
    """Regresa los exes de antes y el código de Luna como estaba."""
    nu._cerrar_todo()
    raiz, codigo = Path(prev["raiz"]), Path(prev["codigo"])
    for n in nu.INSTALADOS:
        if (Path(prev["respaldo"]) / n).is_file():
            shutil.copy2(Path(prev["respaldo"]) / n, norbanner.EXE.parent / n)
            # también en target/release: es "el parchado" que el centinela vuelve a poner si ve otro exe
            (raiz / "target" / "release").mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(prev["respaldo"]) / n, raiz / "target" / "release" / n)
    if codigo.is_dir():
        for f in codigo.rglob("*"):
            if f.is_file():
                shutil.copy2(f, raiz / f.relative_to(codigo))
    for a in prev.get("nuevos", []):
        (raiz / a).unlink(missing_ok=True)
    norbanner.abrir()
    return "Regresé el Norbanner de Luna como estaba antes de tomar los arreglos."


def novedades_texto(resumen):
    """El texto completo para norbanner_novedades.txt."""
    if not resumen:
        return ""
    l = [f"Norbanner del autor revisado hasta la {resumen['version']} ({datetime.now():%Y-%m-%d %H:%M})", ""]
    if "pendientes" in resumen:
        l.append("Arreglos y optimizaciones pendientes para el Norbanner de Luna (pídele a Claude que los meta):")
        l += [f"  - [{t['version']}] ({t['categoria']}) {t['punto']}" for t in resumen["pendientes"]] or ["  (ninguno)"]
    if "tomados" in resumen:
        l.append("Arreglos que entraron al Norbanner de Luna:")
        l += [f"  - {t['punto']}" for t in resumen["tomados"]] or ["  (ninguno)"]
        l += ["", "Arreglos que NO entraron:"]
        l += [f"  - {t['punto']} — {t['por']}" for t in resumen["no_entraron"]] or ["  (ninguno)"]
    l += ["", f"Cambios de diseño o funciones nuevas que Luna dejó fuera: {resumen['diseno']}."]
    return "\n".join(l)
