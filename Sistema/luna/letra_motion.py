"""Edits de motion graphics para las Favoritas de Apple Music (2026-12-18).

Usuario: "es generar 1 efecto de motion graphics por canción, o sea hacer 63 ediciones como unravel... o como Joaquín
Sabina... que esté interactuando la letra con los efectos de motion graphics, dejar las ondas y el estilo de las letras
como estaban para canciones que no estén en mis favoritos", "sin Norbanner, lo tienes que crear tú por tu cuenta, luego
lo pones forzado en Norbanner", "investiga la atmósfera de la canción, el contexto, etc. y pon el edit ya preestablecido
para que Luna solo ponga la canción de fondo y el edit esté como fondo" y "si se puede que el disco interactúe con los
edits".

Cada favorita tiene su edit YA RENDERIZADO (luna/ediciones: receta investigada a mano + letra sincronizada → video en
Datos\\Musica\\Ediciones). Aquí Luna:
  * lee la playlist Favoritos de Apple Music (UI Automation, SOLO lee) y la guarda en Datos\\Musica\\favoritas.json;
  * a la favorita nueva le arma una receta por su género y le renderiza el edit en segundo plano (un proceso, baja
    prioridad);
  * publica el índice de videos en %LOCALAPPDATA%\\Norbanner\\luna_letra_motion.json; Norbanner pone el video de fondo
    sincronizado con la canción y el disco reacciona a los golpes del edit. Lo que no es favorita sigue igual.
"""
import json
import os
import subprocess
import sys
import threading
import time

from . import genero, rutas

SALIDA = genero.NORBANNER / "luna_letra_motion.json"
FAVORITAS = rutas.DATOS / "Musica" / "favoritas.json"
CADA = 120  # segundos entre lecturas de Apple Music mientras se está en el escritorio Música


def clave(texto):
    """Igual que luna_letra_motion::clave en Rust: solo letras y números, en minúsculas."""
    return "".join(c for c in (texto or "").lower() if c.isalnum())


def artista_limpio(artista):
    return (artista or "").split(" — ")[0].strip()


def es_favorita(nombre):
    n = (nombre or "").lower()
    return "favorito" in n or "favorite" in n


def leer_favoritas_apple():
    """[(título, artista)] de los renglones favoritos que Apple Music tiene cargados, o None si no está abierto."""
    from . import fila_musica
    try:
        from pywinauto import Desktop
    except ImportError:
        return None
    try:
        ventanas = [w for w in Desktop(backend="uia").windows(title="Apple Music", visible_only=False)
                    if w.element_info.process_id and "AppleMusic" in fila_musica._proceso(w.element_info.process_id)]
        if not ventanas:
            return None
        filas = []
        for li in ventanas[0].descendants(control_type="ListItem"):
            if es_favorita(li.element_info.name):
                filas.append([t.element_info.name for t in li.descendants(control_type="Text")])
        return [(t, artista_limpio(a)) for t, a, _, _ in fila_musica.canciones_de_lista(filas)]
    except Exception:  # noqa: BLE001 - Apple Music cerrándose o cambiando de página
        return None


def guardadas(ruta=None):
    try:
        return [tuple(x) for x in json.loads((ruta or FAVORITAS).read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def _escribir_json(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def publicar(ediciones, salida=None):
    """Escribe el índice para Norbanner. También por título solo (si no se repite), por si Windows manda el
    artista distinto. Devuelve los datos."""
    canciones = dict(ediciones)
    solos = {}
    for k, v in ediciones.items():
        solos.setdefault(k.split("\t")[0], []).append(v)
    for t, vs in solos.items():
        if len(vs) == 1 and t:
            canciones.setdefault(t, vs[0])
    datos = {"version": 2, "ediciones": canciones}
    destino = salida or SALIDA
    try:
        antes = json.loads(destino.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        antes = None
    if antes != datos:
        _escribir_json(destino, datos)
    return datos


def _genero_guardado():
    cat = genero._leer_catalogo()

    def genero_de(t, a):  # solo lo ya guardado: aquí no se pregunta a internet
        return cat.get(genero._clave_catalogo(t, a), {}).get("genero", "")
    return genero_de


def actualizar(leer=leer_favoritas_apple, genero_de=None, ruta_favs=None, salida=None, indice=None,
               nuevas_recetas=None):
    """Suma las favoritas que se ven ahora a las guardadas, arma receta a las nuevas y publica el índice de videos.
    Devuelve (total, nuevas)."""
    from .ediciones import render
    previas = guardadas(ruta_favs)
    vistas = leer() or []
    conocidas = {(clave(t), clave(a)) for t, a in previas}
    nuevas = [(t, a) for t, a in dict.fromkeys(vistas) if (clave(t), clave(a)) not in conocidas]
    todas = previas + nuevas
    if nuevas or not (ruta_favs or FAVORITAS).exists():
        _escribir_json(ruta_favs or FAVORITAS, todas)
    if nuevas:
        (nuevas_recetas or render.agregar_nuevas)(nuevas, genero_de or _genero_guardado())
    publicar((indice or render.indice)(), salida)
    return len(todas), nuevas


_render = {"proc": None}


def renderizar_faltantes():
    """Un solo proceso en segundo plano (prioridad baja) que renderiza los edits que falten. True si lo lanzó."""
    from .ediciones import render
    proc = _render["proc"]
    if proc and proc.poll() is None or render.renderizando():
        return False
    faltan = [r for r in render.todas_las_recetas()
              if not (render.CARPETA / f"{render.nombre_archivo(r)}.mp4").is_file()]
    if not faltan:
        return False
    render.CARPETA.mkdir(parents=True, exist_ok=True)
    log = open(render.CARPETA / "render.log", "a", encoding="utf-8")  # noqa: SIM115 - lo hereda el proceso
    _render["proc"] = subprocess.Popen(
        [sys.executable, "-m", "luna.ediciones.render", "todas", "--procesos", "1"],
        cwd=str(rutas.SISTEMA), stdout=log, stderr=subprocess.STDOUT,
        creationflags=0x08000000 | 0x00004000)  # sin ventana, BELOW_NORMAL_PRIORITY_CLASS
    return True


def aplicar(cfg=None):
    """Herramienta de Luna: lee las Favoritas, publica los edits y renderiza los que falten. Texto para el usuario."""
    from .ediciones import render
    total, nuevas = actualizar()
    if not total:
        return ("No encontré tus Favoritas: abre Apple Music en la playlist Favoritos (o cualquier lista con "
                "canciones marcadas con estrella) y vuelve a pedírmelo.")
    listos = render.indice()
    faltan = len(render.todas_las_recetas()) - len(listos)
    texto = (f"Edits de motion graphics: {len(listos)} listos de fondo para tus {total} favoritas"
             f"{f' ({len(nuevas)} nuevas)' if nuevas else ''}. El disco reacciona a cada golpe del edit; las "
             "canciones que no son favoritas siguen con las ondas y la letra de siempre.")
    if faltan > 0 and renderizar_faltantes():
        texto += f"\nRenderizando {faltan} en segundo plano (prioridad baja); aparecen solos al terminar."
    return texto


_estado = {"ultima": -1e9, "hilo": None}


def tick(cfg, juego=None, log=print, ahora=time.monotonic):
    """En la vigía, solo en el escritorio Música: vuelve a leer las Favoritas cada CADA segundos."""
    if juego or ahora() - _estado["ultima"] < CADA:
        return
    hilo = _estado["hilo"]
    if hilo and hilo.is_alive():
        return
    _estado["ultima"] = ahora()

    def trabajo():
        try:
            total, nuevas = actualizar()
            from .ediciones import render
            render.agregar_nuevas(guardadas())
            renderizar_faltantes()
        except Exception as e:  # noqa: BLE001
            log(f"letra motion: no pude leer las Favoritas ({type(e).__name__}: {e})")
            return
        if nuevas:
            log(f"letra motion: {len(nuevas)} favoritas nuevas ({total} en total): "
                + ", ".join(f"«{t}»" for t, _ in nuevas[:5]) + "; renderizo sus edits")
            renderizar_faltantes()

    _estado["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _estado["hilo"].start()


if __name__ == "__main__":
    print(aplicar())
