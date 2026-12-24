"""Sona manejada desde el escritorio (2026-12-23).

Usuario: "desconecta Apple, todas las conexiones deben venir de Sona" y "la idea es que el panel de Sona sea el
escritorio, sin necesidad de usar una app". Sona no le da a Windows ni su fila ni el adelanto, pero sí ofrece los textos
y botones de su ventana a los lectores de pantalla (UI Automation), también cuando está fuera de la vista. De ahí se lee
la fila y dónde está cada cosa, de un solo golpe (elemento por elemento la congelaba 0.6 s y el video saltaba); los clics van solo a su ventana (sona_video.Ventana.tocar): el mouse no se mueve y Sona
no salta al frente. No lee la cuenta ni guarda nada de ella."""
import re
import time

from .letra_motion import clave

DURACION = re.compile(r"\d{1,2}(:\d\d){1,2}")


def _ventana():
    from .sona_video import Ventana
    v = Ventana()
    return v if v.viva() else None


TIPOS = {50000: "Button", 50004: "Edit", 50015: "Slider", 50020: "Text", 50026: "Group"}


def elementos(v, con_nodo=False):
    """[(tipo, nombre, x, y, ancho, alto)] de la ventana de Sona, en coordenadas de la ventana; `con_nodo` agrega el
    elemento, para poder activarlo."""
    import comtypes
    from pywinauto.uia_defines import IUIA
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass  # este hilo ya lo tenía
    uia, k = IUIA().iuia, IUIA().UIA_dll
    pedido = uia.CreateCacheRequest()
    for propiedad in (k.UIA_NamePropertyId, k.UIA_ControlTypePropertyId, k.UIA_BoundingRectanglePropertyId):
        pedido.AddProperty(propiedad)
    todos = uia.ElementFromHandle(v.h).FindAllBuildCache(k.TreeScope_Descendants, uia.CreateTrueCondition(), pedido)
    r, salida = v._rect(), []
    for i in range(todos.Length):
        e = todos.GetElement(i)
        q = e.CachedBoundingRectangle
        salida.append((TIPOS.get(e.CachedControlType, ""), e.CachedName or "", q.left - r.left, q.top - r.top, q.right - q.left,
                       q.bottom - q.top) + ((e,) if con_nodo else ()))
    return salida


def activar(nodo):
    """Lo mismo que tocarlo, sin mouse ni posiciones: así lo hace un lector de pantalla. Sirve aunque esté más abajo de lo que
    se ve o tapado por otra pantalla de Sona (2026-12-23: la fila de la radio automática no tiene barra para bajar)."""
    from pywinauto.uia_defines import IUIA
    k = IUIA().UIA_dll
    nodo.GetCurrentPattern(k.UIA_LegacyIAccessiblePatternId).QueryInterface(k.IUIAutomationLegacyIAccessiblePattern).DoDefaultAction()


def filas(elems):
    """Las canciones de la fila en orden: [(título, artista, duración, x, y, ancho, alto)]. Sona la dibuja en dos
    lugares; se toma la más completa."""
    grupos = {}
    for tipo, nombre, x, y, an, al, *nodo in elems:
        p = [t.strip() for t in nombre.split("\n") if t.strip()]
        # La fila va a la derecha; las canciones de una búsqueda o playlist, al centro, no son la fila.
        if tipo == "Text" and x >= 1300 and len(p) == 3 and DURACION.fullmatch(p[2]):
            grupos.setdefault((x, an), []).append((*p, x, y, an, al, *nodo))
    return sorted(max(grupos.values(), key=len), key=lambda f: f[4]) if grupos else []


def leer_fila():
    """[(título, artista, álbum, duración)] para fila_musica, o None si Sona no está."""
    try:
        v = _ventana()
        return [(t, a, "", d) for t, a, d, *_ in filas(elementos(v))] or None if v else None
    except Exception:  # noqa: BLE001 - Sona cerrándose o cambiando de pantalla
        return None


def _lista(v):
    v.preparar()
    return elementos(v)


def ir(fraccion, v=None):
    """Lleva la canción a esa parte (0 a 1) tocando su barra de tiempo."""
    v = v or _ventana()
    if not v:
        return False
    barras = [e for e in _lista(v) if e[0] == "Slider"]
    if not barras:
        return False
    _, _, x, y, an, al = max(barras, key=lambda e: e[4])
    v.tocar(round(x + 12 + min(max(fraccion, 0.0), 1.0) * (an - 24)), round(y + al / 2))
    return True


def corrimiento(antes, despues, alto, ancho):
    """Cuántos puntos subió lo que se ve en ese recuadro de la ventana, o None si no es lo mismo."""
    import numpy as np
    if antes.shape != despues.shape or antes.shape[0] < alto[1] or antes.shape[1] < ancho[1]:
        return None  # la ventana cambió de tamaño a la mitad
    a, b = (f[alto[0]:alto[1], ancho[0]:ancho[1]].astype(np.int16).max(axis=2) for f in (antes, despues))
    n = a.shape[0]
    mejor = min(range(n - 90), key=lambda d: np.abs(a[d:] - b[:n - d]).mean())
    return mejor if np.abs(a[mejor:] - b[:n - mejor]).mean() < 6 else None


def poner(titulo, artista, _distancia=0, v=None, cual=None, dormir=time.sleep, leer=None, activar=activar):
    """Pone esa canción de la fila. True solo si de verdad empezó a sonar."""
    from . import sona_video
    v, cual = v or _ventana(), cual or sona_video.pista
    if not v:
        return False
    leer = leer or (lambda: elementos(v, con_nodo=True))
    v.preparar()
    for _ in range(3):
        iguales = [f for f in filas(leer()) if clave(f[0]) == clave(titulo)]
        f = next((f for f in iguales if not artista or clave(f[1]) == clave(artista)), iguales[0] if iguales else None)
        if not f:
            dormir(0.4)  # la fila se está volviendo a armar
            continue
        activar(f[-1])
        for _ in range(12):
            p = cual()
            if p and clave(p[0]) == clave(titulo):
                return True
            dormir(0.25)
    return False
