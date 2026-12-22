"""Une tres versiones de un archivo (2026-12-21): la que tomó Moon del autor (base), la nueva del autor y la de Moon.

Lo que solo cambió uno entra exacto. Donde cambiaron los dos se une palabra por palabra; si de verdad se contradicen, es un choque
y lo decide Ollama. Cada resultado se comprueba con `perdido`: ni se va lo de Luna, ni falta lo del autor, ni regresa lo que Moon quitó."""
import difflib
import re
from collections import Counter


def _tramos(base, otro):
    """[(i1, i2, j1, j2)] donde `otro` cambió algo de `base`."""
    return [(i1, i2, j1, j2) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, otro, autojunk=False).get_opcodes() if op != "equal"]


def _bloques(base, autor, moon):
    """[(base, autor, moon)] en orden; juntos forman los tres textos. Los cambios que se tocan van en el mismo bloque."""
    ta, tm = _tramos(base, autor), _tramos(base, moon)
    salida, i, da, dm = [], 0, 0, 0  # da/dm: cuánto se recorrió cada lado respecto a base
    while ta or tm:
        ini = min(t[0][0] for t in (ta, tm) if t)
        fin, xa, xm = ini, da, dm
        while (ta and ta[0][0] <= fin) or (tm and tm[0][0] <= fin):
            if ta and ta[0][0] <= fin:
                i1, i2, j1, j2 = ta.pop(0)
                fin, xa = max(fin, i2), j2 - i2
            else:
                i1, i2, j1, j2 = tm.pop(0)
                fin, xm = max(fin, i2), j2 - i2
        if ini > i:
            salida.append((base[i:ini], autor[i + da:ini + da], moon[i + dm:ini + dm]))
        salida.append((base[ini:fin], autor[ini + da:fin + xa], moon[ini + dm:fin + xm]))
        i, da, dm = fin, xa, xm
    if i < len(base):
        salida.append((base[i:], autor[i + da:], moon[i + dm:]))
    return salida


def _palabras(t):
    return re.findall(r"\w+|\s+|[^\w\s]", t)


def _cuenta(t):
    return Counter(re.findall(r"\w+", t))


def perdido(base, autor, moon, nuevo):
    """None si `nuevo` conserva lo de Moon y trae lo del autor; si no, qué está mal."""
    b, a, m, n = map(_cuenta, (base, autor, moon, nuevo))
    if f := [w for w, k in ((m - b) - n).items() if k and n[w] < m[w] - max(0, b[w] - a[w])]:
        return "se perdió esto de Luna: " + ", ".join(f[:12])
    if f := list((((b & m) - (b - a)) - n)):
        return "se borró algo que ninguno quitó: " + ", ".join(f[:12])
    if f := [w for w in (a - b) if n[w] < min(a[w] - b[w], a[w])]:
        return "falta esto que agregó el autor: " + ", ".join(f[:12])
    if f := [w for w in n if not (a[w] or m[w] or b[w])]:
        return "agregaste esto que no puso ni el autor ni Moon: " + ", ".join(f[:12])
    if f := [w for w in b if not m[w] and n[w] and a[w] <= b[w]]:
        return "regresaste esto que Moon ya había quitado: " + ", ".join(f[:12])
    return None


def _por_palabras(base, autor, moon):
    """El texto unido, o None si se contradicen."""
    salida = []
    for b, a, m in _bloques(*map(_palabras, (base, autor, moon))):
        if a == b or a == m:
            salida += m
        elif m == b:
            salida += a
        elif not b:  # los dos agregaron en el mismo lugar y nadie quitó nada: van los dos
            salida += m + a
        else:
            return None
    texto = "".join(salida)
    return None if perdido(base, autor, moon, texto) else texto


def unir(base, autor, moon):
    """[texto o choque] en orden. Un choque es {base, autor, moon}."""
    piezas = []
    for b, a, m in _bloques(*(t.splitlines(keepends=True) for t in (base, autor, moon))):
        b, a, m = "".join(b), "".join(a), "".join(m)
        if a == b or a == m:
            piezas.append(m)
        elif m == b:
            piezas.append(a)
        else:
            t = _por_palabras(b, a, m)
            piezas.append(t if t is not None else {"base": b, "autor": a, "moon": m})
    return piezas
