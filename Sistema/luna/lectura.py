"""Regla (2026-12-21, usuario: "pon como regla que lea todo sin saltarse nada" y "no debe haber tope, es leer todo hasta que
no haya nada").

Al modelo le caben 4096 tokens a la vez, así que lo largo lo lee COMPLETO por partes, sin límite de partes: de cada una
elige los renglones que sirven y el código los copia tal cual. Si una respuesta sale cortada, esa parte se divide y se
vuelve a leer. Si lo útil todavía no cabe, se relee lo útil hasta que quepa."""
from pydantic import BaseModel, Field

from . import nucleo

PARTE = 5500  # letras por parte (~1900 tokens)


class Notas(BaseModel):
    renglones: list[int] = Field(description="números de los renglones que sirven para la pregunta; vacío si ninguno")


def _en_partes(filas, largo):
    salida, actual, n = [], [], 0
    for i, linea in filas:
        for x in [linea[k:k + largo] for k in range(0, len(linea), largo)] or [""]:
            if actual and n + len(x) > largo:
                salida.append(actual)
                actual, n = [], 0
            actual.append((i, x))
            n += len(x) + 6
    return salida + ([actual] if actual else [])


def partes(texto, largo=PARTE):
    """[[(número, renglón)]] sin perder ni un renglón; uno larguísimo se parte, no se corta."""
    return _en_partes(enumerate(texto.splitlines(), 1), largo)


def _leer(cfg, modelo, pregunta, parte, opciones, estricto):
    """Los renglones de esta parte que sirven. Si el modelo no pudo contestar, se parte en dos y se lee otra vez."""
    cuerpo = "\n".join(f"{j}| {x}" for j, (_, x) in enumerate(parte, 1))
    regla = ("Ya son renglones escogidos y todavía no caben: di SOLO los números de los indispensables, menos de la mitad."
             if estricto else "Di los NÚMEROS de los renglones que hacen falta para contestar la pregunta (también los que la "
                              "contradicen). Si ninguno sirve, lista vacía.")
    try:
        r = nucleo.chat_json(cfg, modelo, [
            {"role": "system", "content": "Lees una parte de un texto largo. " + regla},
            {"role": "user", "content": f"Pregunta: {pregunta}\n\nParte:\n{cuerpo}"}], Notas, options=opciones)
    except ValueError:
        if len(parte) == 1:
            return parte  # no se pudo juzgar: se conserva, no se tira
        m = len(parte) // 2
        return (_leer(cfg, modelo, pregunta, parte[:m], opciones, estricto)
                + _leer(cfg, modelo, pregunta, parte[m:], opciones, estricto))
    return [parte[j - 1] for j in sorted(set(r.renglones)) if 1 <= j <= len(parte)]


def completa(cfg, modelo, pregunta, texto, limite, opciones=None, log=print, numerar=False):
    """El texto si cabe; si no, lo que sirve de TODAS sus partes, en orden y copiado tal cual."""
    if len(texto) <= limite:
        return texto
    opciones = {**{k: v for k, v in (opciones or {}).items() if k != "temperature"}, "num_predict": 500}
    fila = (lambda i, x: f"{i}: {x}") if numerar else (lambda i, x: x)

    def pesa(filas):
        return sum(len(fila(i, x)) + 1 for i, x in filas)

    todas, utiles = partes(texto), []
    log(f"  [Luna] es largo ({len(texto):,} letras): lo leo completo, {len(todas)} partes...")
    for k, p in enumerate(todas, 1):
        utiles += _leer(cfg, modelo, pregunta, p, opciones, False)
        if k % 20 == 0 and k < len(todas):
            log(f"  [Luna] voy en la parte {k} de {len(todas)}...")
    cabeza = f"(Leí el texto completo, {len(todas)} partes; esto es lo que sirve, copiado tal cual.)"
    libre = limite - len(cabeza) - 90
    while (antes := pesa(utiles)) > libre:  # lo útil no cabe: se relee, no se corta
        menos = [f for p in _en_partes(utiles, PARTE) for f in _leer(cfg, modelo, pregunta, p, opciones, True)]
        if not menos or pesa(menos) >= antes * 0.9:
            break
        utiles = menos
    if pesa(utiles) <= libre:
        return "\n".join([cabeza, *([fila(i, x) for i, x in utiles] or ["Ningún renglón habla de eso."])])
    # Todo le pareció indispensable: el lugar se reparte entre el principio, el medio y el final, y se dice.
    veces, salida, usado, visto = pesa(utiles) / libre, [], 0, 0
    for i, x in utiles:
        y = fila(i, x)
        visto += len(y) + 1
        if usado + len(y) + 1 <= visto / veces:
            salida.append(y)
            usado += len(y) + 1
    return "\n".join([cabeza, *salida, f"OJO: leí todo, pero {len(utiles) - len(salida)} renglones útiles no caben aquí."])
