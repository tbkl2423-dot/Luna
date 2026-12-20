"""Diagnóstico de los saltos, la cola y el reloj de letras del escritorio Música."""

import json
import re
import time

from . import genero
from .dominios import normal

MARCA = b"musica_24_estilos_cineticos_v3"


def pide_vigilia(peticion):
    texto = normal(peticion)
    return bool(re.search(r"vigia|vigilia|vigilancia|vigilando", texto) and
                re.search(r"\bmusica\b|\bleds?\b|apple music", texto))


def corresponde(peticion):
    if pide_vigilia(peticion):
        return True
    texto = normal(peticion)
    musica = re.search(r"apple music|escritorio (?:de )?musica|letras? de (?:las )?canciones|vinilo"
                      r"|(?:desfa[sc]e|sincron\w*) (?:de )?(?:las? )?letras?", texto)
    falla = re.search(r"desfa[sc]|sincron|falla|error|arregl|repar|revis|diagnost|solucion|checa", texto)
    return bool(musica and falla)


def revisar(ahora=time.time):
    from .herramientas import norbanner

    try:
        parchado = MARCA in norbanner.EXE.read_bytes()
    except OSError:
        parchado = False
    if not parchado:
        return ("El Norbanner instalado necesita el parche de sincronía por palabra y fondos por canción. "
                "Recompila la versión actual con los parches de Luna y verifica la instalación.", False)
    pista = genero.leer_reproduccion_apple()
    if not pista:
        return ("El parche de Música está instalado. Reproduce una canción en Apple Music para comprobar el reloj "
                "de la letra y la cola.", True)
    carpeta = genero.NORBANNER
    try:
        muestra = json.loads((carpeta / "luna_posicion_apple.json").read_text(encoding="utf-8"))
        reloj = (muestra.get("pista") == list(pista[:3])
                 and 0 <= ahora() * 1000 - muestra["escrita"] < 850
                 and (not muestra["suena"] or ahora() * 1000 - muestra["ancla"] < 1500))
    except (OSError, ValueError, KeyError, TypeError):
        reloj = False
    try:
        filas = (carpeta / "luna_vinilo.txt").read_text(encoding="utf-8").splitlines()
        fila = any(r.split("\t")[:2] == list(pista[:2]) for r in filas)
    except OSError:
        fila = False
    partes = [f"Apple Music confirma «{pista[0]}» de {pista[1]}."]
    partes.append("El reloj de la letra coincide con la pista." if reloj else
                  "No hay una muestra reciente para esta pista. Abre el escritorio Música y deja avanzar la barra "
                  "de Apple Music. Cambia de canción y verifica que aparezca una muestra con la nueva identidad.")
    partes.append("La cola corresponde a esta pista." if fila else
                  "La cola todavía no está anclada a esta pista. Verifica la Fila en Apple Music y vuelve a revisar.")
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



def reparar_reloj():
    """Reasocia el lector con Apple Music sin reiniciar ni mover la reproducción."""
    import os
    from pathlib import Path
    import subprocess
    import sys

    pista = genero.leer_reproduccion_apple()
    if not pista:
        return "Apple Music debe tener abierta una canción para resincronizar el reloj."
    carpeta = genero.NORBANNER
    if (carpeta / "luna_posicion_apple.json").is_file():
        try:
            muestra = json.loads((carpeta / "luna_posicion_apple.json").read_text(encoding="utf-8"))
            if muestra.get("pista") == list(pista[:3]) and not muestra["suena"] and time.time() * 1000 - muestra["escrita"] < 850:
                return "La canción está en pausa. Luna comprobará el avance cuando la reanudes."
        except (OSError, ValueError, KeyError, TypeError):
            pass
    pedido = time.time()
    (carpeta / "luna_recalibrar_reloj.txt").write_text(str(pedido), encoding="ascii")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), "-m", "luna.widgets_accion", "posicion_apple"],
                     cwd=Path(__file__).resolve().parents[1],
                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    for _ in range(15):
        time.sleep(0.15)
        try:
            muestra = json.loads((carpeta / "luna_posicion_apple.json").read_text(encoding="utf-8"))
            if muestra.get("pista") == list(pista[:3]) and muestra["ancla"] >= pedido * 1000:
                return "Volví a enlazar el reloj con Apple Music y confirmé una muestra nueva."
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return "Pedí volver a enlazar el reloj. Apple Music todavía no entregó una nueva muestra de la pista."
