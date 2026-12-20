"""Usuario normal que solo tiene a Luna: pide el test de los escritorios.

  python -m luna.usuario_escritorios
"""
import sys
import time

from .usuario_entorno import hablar

FRASE = "haz un test de los escritorios en especial del area de musica"
RESULTADOS = "resultados del test de los escritorios"


def correr(cfg, espera_s=60, luna=None, dormir=time.sleep):
    lineas = ["Usuario: " + FRASE]
    inicio = hablar(cfg, FRASE, luna=luna)
    lineas.append("Luna: " + inicio)
    if "escritorios" not in inicio.lower():
        lineas.append("Luna no empezó el test de los escritorios.")
        return "\n".join(lineas)
    fin = time.time() + max(10, int(espera_s))
    ultimo = ""
    while time.time() < fin:
        dormir(4)
        ultimo = hablar(cfg, RESULTADOS, luna=luna)
        if "Prueba de los escritorios" in ultimo and "sigue corriendo" not in ultimo:
            lineas.append("Usuario: " + RESULTADOS)
            lineas.append("Luna: " + ultimo)
            return "\n".join(lineas)
    lineas.append("Usuario: " + RESULTADOS)
    lineas.append("Luna: " + (ultimo or "no contestó a tiempo."))
    return "\n".join(lineas)


def main():
    from . import nucleo
    print(correr(nucleo.cargar_config()), flush=True)


if __name__ == "__main__":
    sys.exit(main())
