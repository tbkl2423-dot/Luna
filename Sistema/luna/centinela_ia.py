"""Qué hacer con cada anomalía lo decide Ollama (2026-12-29, usuario: "las decisiones de configuraciones las hace Ollama, no el Py").

El centinela mide y dice qué encontró. Aquí el modelo escoge, anomalía por anomalía, entre lo que de verdad se puede hacer con ella:
arreglarla, solo avisar o dejarla pasar. La respuesta se guarda y no se vuelve a preguntar cada 10 minutos.

Lo que no depende del modelo, por seguridad: lo grave siempre se avisa; si no hay respuesta solo se avisa, no se toca nada; y dos
excepciones que no pueden esperar: arrancar Ollama (sin él no hay quien decida) y respaldar un disco cuyos errores están subiendo."""
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, create_model

VALE_DIAS = 7
POR_VUELTA = 5
QUE_HACE = {
    "panel": "repararlo ya con el diseño guardado del usuario; no borra nada ni pide permisos",
    "tareas": "volver a poner en marcha esa tarea de Luna; no pide permisos y es seguro",
    "memoria": "sacar de la memoria los modelos de IA que no se usan; libera RAM y tarjeta",
    "respaldo": "copiar ya los archivos de ese disco a uno sano, sin borrar nada; si el disco muere, no se pierden",
    "espacio": "borrar archivos temporales de más de 7 días de ese disco",
}
AVISAR, DEJAR = "solo_avisar", "dejar_pasar"


def posibles(a):
    """Lo que el código puede hacer con ESTA anomalía. No se le ofrece al modelo algo que no aplica."""
    d, clave, r = a.get("datos") or {}, a["clave"], []
    if a.get("arreglo"):
        r.append("panel")
    if d.get("tarea") and d.get("que"):
        r.append("tareas")
    if d.get("disco") or (clave.startswith("evento:") and a.get("auto") == "respaldo"):
        r.append("respaldo")
    if d.get("unidad"):
        r.append("espacio")
    if clave in ("ram", "temp_gpu"):
        r.append("memoria")
    return r


def _sin_esperar(a):
    return a["clave"] == "ollama" or bool((a.get("datos") or {}).get("urgente"))


def preguntar(cfg, a):
    from . import cerebro, nucleo
    opciones = {**{k: QUE_HACE[k] for k in posibles(a)}, AVISAR: "nada de lo de arriba sirve para esto" if posibles(a) else "decírselo al usuario"}
    if not a["grave"]:
        opciones[DEJAR] = "no es un problema de verdad o es pasajero; no molestar"
    D = create_model("QueHago", __base__=BaseModel, por_que=(str, Field(min_length=10, max_length=180)), que_hago=(Literal[tuple(opciones)], ...))
    r = nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "user", "content": (
        "Eres Luna y cuidas esta PC. Una medición encontró esto:\n«" + a["texto"] + "»\n"
        + ("Es grave.\n" if a["grave"] else "") + "\nPuedes:\n" + "\n".join(f"- {k}: {v}" for k, v in opciones.items())
        + "\n\nAl usuario se le avisa siempre, hagas lo que hagas. por_que: una frase en español sencillo, "
          "solo con lo medido. ¿Qué haces?")}], D, options={"num_ctx": 2048, "num_predict": 200}, keep_alive="1m")
    return {"que": r.que_hago, "por_que": r.por_que}


def juzgar(cfg, anomalias, estado, ahora=None, en_juego=False, log=None):
    """Pone en cada anomalía el arreglo que escogió el modelo (`auto`) y quita las que dejó pasar."""
    from . import nucleo
    ahora = ahora or datetime.now()
    hechas = estado.setdefault("decisiones", {})
    for k in [k for k, v in hechas.items() if datetime.fromisoformat(v["fecha"]) < ahora - timedelta(days=VALE_DIAS)]:
        del hechas[k]
    # Jugando no se piensa (le quitaría fuerza al juego): vale lo ya decidido y lo nuevo solo se avisa.
    faltan = [] if en_juego else [a for a in anomalias if a["clave"] not in hechas and not _sin_esperar(a)][:POR_VUELTA]
    if faltan:
        try:
            with nucleo.turno_ollama(timeout=0):
                for a in faltan:
                    hechas[a["clave"]] = {**preguntar(cfg, a), "fecha": ahora.isoformat(timespec="seconds")}
                    if log:
                        log(f"Luna decidió {hechas[a['clave']]['que']} con {a['clave']}: {hechas[a['clave']]['por_que']}")
        except Exception as e:  # noqa: BLE001 - ocupado o apagado: se pregunta en la próxima vuelta y mientras solo se avisa
            if log:
                log(f"centinela: Ollama no pudo decidir ahora ({type(e).__name__}); solo aviso")
    quedan = []
    for a in anomalias:
        if _sin_esperar(a):
            quedan.append(a)
            continue
        que = (hechas.get(a["clave"]) or {}).get("que", AVISAR)
        if que == DEJAR and not a["grave"]:
            continue
        quedan.append({**a, "auto": que if que in posibles(a) else None})
    return quedan
