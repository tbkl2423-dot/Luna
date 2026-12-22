"""La regla de Luna: si no sabe, dice que no sabe (2026-12-21; explicando su código dijo que el marco es «invisible al
ratón» y eso no salía en lo que leyó).

Cada frase de una respuesta hecha con datos debe traer una CITA de lo que leyó. El modelo la busca; el CÓDIGO comprueba
que la cita exista de verdad. Lo que no tiene respaldo se quita."""
import re
import unicodedata

from pydantic import BaseModel, Field

from . import nucleo


class Cita(BaseModel):
    frase: int
    cita: str = Field(description="pedazo copiado LETRA POR LETRA de los datos que lo dice; vacío si los datos no lo dicen")


class Citas(BaseModel):
    citas: list[Cita]


def _normal(t):
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[a-z0-9_]+", t))


def frases(texto):
    """[(renglón, frase)]. Un renglón de lista es una frase; un párrafo se parte en oraciones."""
    salida = []
    for i, linea in enumerate(texto.splitlines()):
        if not linea.strip():
            continue
        if re.match(r"\s*([-*•]|\d+[.)])\s", linea):
            salida.append((i, linea))
        else:
            salida += [(i, f) for f in re.split(r"(?<=[.!])\s+(?=[A-ZÁÉÍÓÚÑ¿¡*`])", linea) if f.strip()]
    return salida


def _exenta(frase):
    """Preguntas, títulos de lista y «no sé» no afirman nada."""
    f = frase.strip().strip("*_ ")
    return f.endswith(("?", ":")) or bool(re.search(r"\bno (lo )?sé\b|\bno (aparece|sale|viene|tengo|encontr[eé])", f, re.I)) \
        or len(_normal(f).split()) < 4


def existe(cita, datos_normales):
    c = _normal(cita)
    return len(c) >= 6 and c in datos_normales


def filtrar(cfg, modelo, texto, datos, opciones):
    """(respuesta con solo lo respaldado, frases quitadas)."""
    todas = frases(texto)
    dudosas = [n for n, (_, f) in enumerate(todas, 1) if not _exenta(f)]
    if not dudosas:
        return texto, []
    lista = "\n".join(f"{n}. {todas[n - 1][1].strip()}" for n in dudosas)
    bien = set()
    for bloque in [datos] if isinstance(datos, str) else datos:  # cada registro leído, completo
        r = nucleo.chat_json(cfg, modelo, [
            {"role": "system", "content": "Compruebas si unos DATOS dicen lo que afirma cada frase. Para cada frase copia de los DATOS, "
                                          "letra por letra, el pedazo corto que lo dice. Si la frase agrega algo que los datos no dicen, "
                                          "la cita va vacía. No uses lo que tú sabes."},
            {"role": "user", "content": f"DATOS:\n{bloque}\n\nFRASES:\n{lista}"}],
            Citas, options={**{k: v for k, v in opciones.items() if k != "temperature"}, "num_predict": 700})
        base = _normal(bloque)
        bien |= {c.frase for c in r.citas if existe(c.cita, base)}
    fuera = [n for n in dudosas if n not in bien]
    if not fuera:
        return texto, []
    renglones = {}
    for n, (i, f) in enumerate(todas, 1):
        if n not in fuera:
            renglones.setdefault(i, []).append(f)
    lineas = [(" ".join(renglones[i]) if i in renglones else "" if not x.strip() else None) for i, x in enumerate(texto.splitlines())]
    limpio = re.sub(r"\n{3,}", "\n\n", "\n".join(x for x in lineas if x is not None)).strip()
    return limpio, [todas[n - 1][1].strip() for n in fuera]


def aplicar(cfg, modelo, texto, datos, opciones):
    try:
        limpio, fuera = filtrar(cfg, modelo, texto, datos, opciones)
    except (ValueError, OSError):  # no se pudo comprobar: se dice, no se esconde
        return texto + "\n\n(No pude comprobar esta respuesta contra los datos.)"
    if not fuera:
        return texto
    print(f"  [Luna] quité {len(fuera)} afirmación(es) que no salen en lo que leí")
    if not any(not _exenta(f) for _, f in frases(limpio)):
        return "No lo sé: lo que leí no lo dice. Lo que sí hay:\n" + (datos if isinstance(datos, str) else "\n".join(datos))
    return limpio + "\n\n(Hay detalles que no sé: no salen en lo que leí.)"
