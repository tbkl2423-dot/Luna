"""Diagnóstico de los saltos, la cola y el reloj de letras del escritorio Música."""

import json
import re

from . import genero
from .dominios import normal

MARCA = b"musica_24_estilos_cineticos_v3"


def pide_vigilia(peticion):
    texto = normal(peticion)
    return bool(re.search(r"vigia|vigilia|vigilancia|vigilando", texto) and
                re.search(r"\bmusica\b|\bleds?\b|\bsona\b", texto))


def corresponde(peticion):
    if pide_vigilia(peticion):
        return True
    texto = normal(peticion)
    musica = re.search(r"\bsona\b|escritorio (?:de )?musica|letras? de (?:las )?canciones|vinilo"
                      r"|(?:desfa[sc]e|sincron\w*) (?:de )?(?:las? )?letras?", texto)
    falla = re.search(r"desfa[sc]|sincron|falla|error|arregl|repar|revis|diagnost|solucion|checa", texto)
    return bool(musica and falla)


def revisar():
    from .herramientas import norbanner

    try:
        parchado = MARCA in norbanner.EXE.read_bytes()
    except OSError:
        parchado = False
    if not parchado:
        return ("El Norbanner instalado necesita el parche de sincronía por palabra y fondos por canción. "
                "Recompila la versión actual con los parches de Luna y verifica la instalación.", False)
    pista = genero.leer_reproduccion_sona()
    if not pista:
        return ("El parche de Música está instalado. Reproduce una canción en Sona para comprobar el reloj "
                "de la letra y la cola.", True)
    carpeta = genero.NORBANNER
    try:
        filas = (carpeta / "luna_vinilo.txt").read_text(encoding="utf-8").splitlines()
        fila = any(r.split("\t")[:2] == list(pista[:2]) for r in filas)
    except OSError:
        fila = False
    partes = [f"Sona confirma «{pista[0]}» de {pista[1]}."]
    partes.append("La canción está sonando." if genero.sonando() else "La canción está en pausa.")
    partes.append("La cola corresponde a esta pista." if fila else
                  "La cola todavía no está anclada a esta pista. Abre el escritorio Música y vuelve a revisar.")
    try:
        letra = json.loads((carpeta / "luna_letra_estado.json").read_text(encoding="utf-8"))
        estado = letra["estado"] if letra.get("pista") == list(pista[:3]) else None
    except (OSError, ValueError, KeyError, TypeError):
        estado = None
    detalle = {
        "palabras": "La letra disponible tiene marcas por palabra. Si todas están adelantadas o atrasadas "
                    "por igual, ajusta «Letra» en pasos de 50 ms. El ajuste queda guardado para esta grabación.",
        "renglones": "La letra disponible solo marca renglones. Se muestran completos en su tiempo "
                     "hasta que una fuente entregue marcas por palabra.",
        "sin_marcas": "Las fuentes consultadas no tienen una letra sincronizada para esta grabación.",
        "buscando": "Luna está buscando la letra de esta grabación.",
    }
    if estado in detalle:
        partes.append(detalle[estado])
    return " ".join(partes), True

