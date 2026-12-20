"""Usuario normal que solo tiene a Luna (2026-12-19).

No lee sensores, no abre shell.json y no habla con Claude, Codex, Grok ni OpenCode.
Le escribe a Luna las mismas frases que escribiría una persona en el chat, y espera
lo que Luna conteste.

  python -m luna.usuario_entorno
"""
import argparse
import sys
import time

FRASE = "haz un test profundo del entorno de luna"
RESULTADOS = "resultados del test profundo"
SOLO_LUNA = ["Luna"]


def hablar(cfg, texto, luna=None):
    """Un mensaje a Luna, como el chat cuando el usuario no tiene otros agentes."""
    from . import chat_agentes
    luna = luna or chat_agentes.responder_luna
    historial = {"mensajes": [], "para": "Luna", "pendiente": None, "agentes": list(SOLO_LUNA)}
    respuesta, _pendiente = luna(cfg, historial, texto)
    return (respuesta or "").strip()


def correr(cfg, espera_s=120, luna=None, dormir=time.sleep):
    lineas = ["Usuario: " + FRASE]
    inicio = hablar(cfg, FRASE, luna=luna)
    lineas.append("Luna: " + inicio)
    if "test profundo" not in inicio.lower() and "empecé" not in inicio.lower() and "empece" not in inicio.lower():
        if "ya está corriendo" not in inicio.lower() and "ya esta corriendo" not in inicio.lower():
            lineas.append("Luna no empezó el test con la frase de un usuario.")
            return "\n".join(lineas)
    fin = time.time() + max(15, int(espera_s))
    ultimo = ""
    while time.time() < fin:
        dormir(5)
        ultimo = hablar(cfg, RESULTADOS, luna=luna)
        if "Prueba profunda del entorno" in ultimo and "sigue corriendo" not in ultimo:
            lineas.append("Usuario: " + RESULTADOS)
            lineas.append("Luna: " + ultimo)
            return "\n".join(lineas)
    lineas.append("Usuario: " + RESULTADOS)
    lineas.append("Luna: " + (ultimo or "no contestó a tiempo."))
    return "\n".join(lineas)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--espera", type=int, default=120)
    args = p.parse_args()
    from . import nucleo
    print(correr(nucleo.cargar_config(), args.espera), flush=True)


if __name__ == "__main__":
    sys.exit(main())
