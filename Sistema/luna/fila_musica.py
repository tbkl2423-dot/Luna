"""Las canciones que vienen, para el botón de lista del escritorio Música (2026-12-17).

Usuario: "agrega la lista de canciones también en botón y que despliegue la lista de canciones, así Luna le das tiempo
de escanear qué canciones vienen, qué estilo son, etc." y "si el usuario usa una app de música, Luna puede escanear
esa app". Windows no da la fila del reproductor, pero Apple Music sí deja leer su ventana (UI Automation): la lista
que tiene abierta (la playlist o la Fila) con título, artista, álbum y duración. Luna toma las que siguen a la que
suena, les busca el estilo de la letra con lo que ya sabe del artista (genero.py) y, si no lo sabe, le pregunta a la
IA local una por una ANTES de que suenen. Lo escribe en luna_fila.txt ("título\\tartista\\testilo" por renglón) y
Norbanner (luna_widgets.rs) lo muestra. Solo lee: no toca ni abre nada en Apple Music.
"""
import json
import os
import threading
import time

from . import genero, nucleo

FILA = genero.NORBANNER / "luna_fila.txt"
CADA = 20          # segundos entre lecturas de Apple Music
CUANTAS = 25       # próximas canciones que lee Luna
ANTERIORES = 12    # anteriores que se pueden consultar en el vinilo

_estado = {"ultima": 0.0, "hilo": None, "escrito": None}


def canciones_de_lista(items):
    """[(título, artista, álbum, duración)] de los renglones de la lista: cada uno trae sus textos en orden
    (título, artista, álbum, duración); los que no son canción (encabezados) se saltan."""
    salida = []
    for textos in items:
        textos = [t.strip() for t in textos if t and t.strip() and t.strip() != "Explícito"]
        if len(textos) >= 2:
            dur = textos[-1] if ":" in textos[-1] else ""
            album = textos[2] if len(textos) >= 4 or (len(textos) == 3 and not dur) else ""
            salida.append((textos[0], textos[1], album, dur))
    return salida


def leer_apple_music():
    """Los renglones de la lista que Apple Music tiene en pantalla, o None si no está abierto."""
    try:
        from pywinauto import Desktop
    except ImportError:
        return None
    try:
        ventanas = [w for w in Desktop(backend="uia").windows(title="Apple Music", visible_only=False)
                    if w.element_info.process_id and "AppleMusic" in _proceso(w.element_info.process_id)]
        if not ventanas:
            return None
        ventana = ventanas[0]
        if pista := genero.leer_reproduccion_apple():
            # 2026-12-17: con el aleatorio, el orden de la playlist NO es el que suena ("la canción no coincide con la
            # imagen"): la fila real solo está en el panel "Fila"; si está cerrado, Luna lo abre (solo lo muestra en
            # la ventana de Apple Music, aunque esté minimizada) y lo lee.
            for btn in ventana.descendants(control_type="Button"):
                if btn.element_info.automation_id == "PlayQueueToggleButton" or \
                        btn.element_info.name in {"Fila", "Siguiente", "Up Next"}:
                    try:
                        if btn.iface_toggle.CurrentToggleState != 1:
                            btn.iface_toggle.Toggle()
                            time.sleep(1.2)
                    except Exception:  # noqa: BLE001 - no es el botón de la fila
                        continue
                    cola = leer_panel_apple(ventana)
                    if cola is not None:
                        return [(pista[0], pista[1], pista[2], "")] + cola
            return None  # con aleatorio, el orden de la playlist no sirve como cola
        items = []
        for li in ventana.descendants(control_type="ListItem"):
            nombre = li.element_info.name or ""
            if not nombre.startswith("Pista"):
                continue
            items.append([t.element_info.name for t in li.children(control_type="Text")])
        return canciones_de_lista(items)
    except Exception:  # noqa: BLE001 - Apple Music cerrándose o cambiando de página
        return None


def leer_panel_apple(ventana):
    """Filas estructuradas del panel de cola o historial que ya está visible."""
    for lista in ventana.descendants(control_type="List"):
        if lista.element_info.automation_id == "PlayQueueListView":
            return canciones_de_lista(
                [t.element_info.name for t in li.descendants(control_type="Text")]
                for li in lista.descendants(control_type="ListItem")
            )
    return None


def _proceso(pid):
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:  # noqa: BLE001
        return ""


def siguientes(lista, titulo, n=CUANTAS):
    """Las n que siguen a la que suena (si no está en la lista, las primeras n)."""
    titulos = [c[0].lower() for c in lista]
    i = titulos.index(titulo.lower()) + 1 if titulo and titulo.lower() in titulos else 0
    return lista[i:i + n]


def escribir(filas, ruta=None):
    """Renglones "título\tartista\testilo\tportada" (portada = ruta del jpg o vacío)."""
    ruta = ruta or FILA
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text("\n".join("\t".join([f[0], f[1], f[2] or ""] + [f[3] if len(f) > 3 else ""]) for f in filas),
                   encoding="utf-8")
    os.replace(tmp, ruta)


def publicar_proxima_letra(actual, siguiente, ruta):
    """Pasa la grabación de la primera pista de la cola al buscador de letras."""
    try:
        titulo, artista, album, tiempo = siguiente
        unidades = [int(x) for x in tiempo.split(":")]
        if len(unidades) not in (2, 3) or any(x < 0 for x in unidades):
            return
        segundos = sum(x * 60 ** i for i, x in enumerate(reversed(unidades)))
        if not segundos:
            return
        datos = {"pista": actual[:3], "siguiente": [titulo, _limpio(artista), album, segundos]}
    except (ValueError, TypeError):
        return
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


def portadas_historial(bajar=genero._bajar, ruta=None, cuantas=12):
    """Las que ya sonaron (luna_historial_musica.json, lo escribe Norbanner) también llevan portada en el vinilo:
    Luna la baja al catálogo y Norbanner la toma de ahí (2026-12-17: salían cuadros negros)."""
    ruta = ruta or FILA.with_name("luna_historial_musica.json")
    try:
        historial = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    hechas = 0
    for e in historial[-cuantas:]:
        t, a = e.get("title", ""), _limpio(e.get("artist", ""))
        if t and not e.get("portada") and genero.catalogo(t, a, bajar=bajar).get("portada"):
            hechas += 1
    return hechas


def _limpio(artista):
    return artista.split(" — ")[0].strip()


def tick(cfg, juego=None, log=print, chat=None, leer=leer_apple_music, ahora=time.monotonic,
         bajar=genero._bajar):
    """Publica la cola al cambiar de pista. Las consultas de portadas y géneros van aparte."""
    lector = genero.leer_reproduccion_apple if leer is leer_apple_music else genero.leer_cancion
    cancion = lector()
    identidad = cancion[:3] if cancion else None
    cambio = identidad != _estado.get("pista")
    if ahora() - _estado["ultima"] < (1 if cambio else CADA):
        return
    hilo = _estado["hilo"]
    if hilo and hilo.is_alive():
        return
    _estado["ultima"] = ahora()
    _estado["pista"] = identidad

    def vigente():
        actual = lector()
        return (actual[:3] if actual else None) == identidad

    revision = object()
    _estado["revision"] = revision

    def trabajo():
        recorrido = FILA.with_name("luna_vinilo.txt")
        letras = FILA.with_name("luna_letra_siguiente.json")
        letras.unlink(missing_ok=True)
        if not cancion:
            if cambio:
                escribir([])
                escribir([], recorrido)
                _estado["escrito"] = None
            return
        lista = leer()
        if not vigente():
            return
        if not lista:
            if cambio:
                escribir([])
                escribir([], recorrido)
                _estado["escrito"] = None
            return
        c = cancion
        actual = next((i for i, (t, a, _, _) in enumerate(lista)
                       if c and t.casefold() == c[0].casefold()
                       and (not c[1] or _limpio(a).casefold() == _limpio(c[1]).casefold())), None)
        inicio = actual + 1 if actual is not None else 0
        vienen = [(t, _limpio(a), al) for t, a, al, _ in lista[inicio:inicio + CUANTAS]]
        recientes = ([(t, _limpio(a), al) for t, a, al, _ in lista[max(0, inicio - 1 - ANTERIORES):inicio]]
                     if actual is not None else [(c[0], _limpio(c[1]), c[2])])

        def corresponde():
            return _estado["revision"] is revision and vigente()

        def filas(canciones, descargar=None):
            cache = genero._leer_catalogo() if descargar is None else {}
            memoria = genero._memoria()
            salida = []
            for t, a, _ in canciones:
                if descargar and not vigente():
                    break
                info = (genero.catalogo(t, a, bajar=descargar) if descargar
                        else cache.get(genero._clave_catalogo(t, a), {}))
                # El género real del catálogo manda sobre lo que adivinó la IA (que llamaba "rock" al reggae).
                salida.append((t, a, genero.estilo_por_genero(info.get("genero", "")) or memoria.get(a.lower()),
                               info.get("portada", "")))
            return salida

        def enriquecer(actuales):
            if bajar:
                actuales = filas(vienen, bajar)
                if not corresponde():
                    return
                escribir(filas(recientes) + actuales, recorrido)
                if actuales != _estado["escrito"]:
                    escribir(actuales)
                    _estado["escrito"] = actuales
                if corresponde():
                    portadas_historial(bajar)
            if not corresponde():
                return
            for t, a, estilo, _ in actuales:  # lo que dijo el catálogo se recuerda por artista (corrige a la IA)
                if estilo and a and genero._memoria().get(a.lower()) != estilo:
                    genero.recordar(a, estilo)
            if c and bajar:  # la que suena: si el catálogo dice otra cosa que lo adivinado, se corrige la letra ya
                estilo_c = genero.estilo_por_genero(genero.catalogo(c[0], c[1], bajar=bajar).get("genero", ""))
                if corresponde() and estilo_c and c[1] and genero._memoria().get(c[1].lower()) != estilo_c:
                    genero.recordar(c[1], estilo_c)
                    genero.escribir(c[0], c[1], estilo_c)
                    log(f"género de «{c[0]}» corregido con el catálogo: letra en estilo {estilo_c}")
            if juego:
                return  # jugando no se carga la IA
            nuevas = [(t, a, al) for t, a, al in vienen if a and a.lower() not in genero._memoria()]
            if not nuevas:
                return
            try:
                with nucleo.turno_ollama(timeout=0):
                    for t, a, al in nuevas:
                        if not corresponde():
                            return
                        if a.lower() in genero._memoria():
                            continue
                        estilo = genero.preguntar_ia(cfg, t, a, al, chat)
                        if estilo:
                            genero.recordar(a, estilo)
                            log(f"fila: «{t}» ({a}) → letra en estilo {estilo}")
                    nucleo.descargar_de_vram(cfg, cfg["agentes"]["optimizacion"]["modelo"])
            except Exception as e:  # noqa: BLE001 - Ollama ocupado: en la siguiente vuelta
                log(f"fila: no pude preguntar a la IA ({type(e).__name__}: {e})")
                return
            if corresponde():
                _estado["escrito"] = filas(vienen)
                escribir(_estado["escrito"])
                escribir(filas(recientes) + _estado["escrito"], recorrido)

        actuales = filas(vienen)
        if viene := lista[inicio:inicio + 1]:
            publicar_proxima_letra(c, viene[0], letras)
        escribir(actuales)
        escribir(filas(recientes) + actuales, recorrido)
        _estado["escrito"] = actuales
        enriqueciendo = _estado.get("enriqueciendo")
        if leer is not leer_apple_music:
            enriquecer(actuales)
        elif not enriqueciendo or not enriqueciendo.is_alive():
            enriqueciendo = threading.Thread(target=enriquecer, args=(actuales,), daemon=True)
            _estado["enriqueciendo"] = enriqueciendo
            enriqueciendo.start()

    _estado["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _estado["hilo"].start()
