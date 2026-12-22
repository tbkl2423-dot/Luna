"""Ollama decide el rendimiento (2026-12-22, usuario: "el rendimiento lo decide ollama dependiendo las estadísticas o las apps
que abra").

La vigía mide cada 15 s; aquí eso se vuelve una SITUACIÓN: qué apps están abiertas, si hay juego o stream, qué tan cargada está
la PC y si está caliente. Ollama decide una vez por situación y queda guardado: el modelo no se despierta en cada vuelta.

El código solo pone los límites: la situación debe sostenerse, no se pregunta seguido, con un juego o un stream abierto no se
piensa (le quitaría fuerza) y con la PC caliente no se sube. Mientras no hay respuesta valen las reglas de panel_luna.decidir."""
import json
import os
import threading
import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SOSTENIDA_S = 45  # abrir y cerrar algo de paso no cuenta
ENTRE_PREGUNTAS_S = 180
TRAS_FALLA_S = 1800
MAXIMO = 300  # situaciones guardadas
_visto = {"clave": None, "desde": 0.0}
_turno = {"hilo": None, "desde": None}
_candado = threading.Lock()


class Decision(BaseModel):
    # El motivo primero: eligiendo antes de razonar puso balanced con el motivo «requiere rendimiento máximo».
    motivo: str = Field(min_length=10, max_length=220)
    perfil: Literal["max", "balanced", "visual"]


SISTEMA = (
    "Eres Luna y decides el perfil de rendimiento de esta PC con Windows, según lo que el usuario está haciendo. Perfiles:\n"
    "- max: toda la fuerza para los programas; el escritorio pierde efectos y la PC gasta más energía y calienta más. Para juegos, "
    "transmitir, exportar video, render 3D, compilar o una carga alta que se sostiene.\n"
    "- balanced: lo normal. Navegar, chatear, escribir, programar, oír música o ver videos con carga baja o media.\n"
    "- visual: el escritorio con todos sus efectos. Solo con carga baja y sin trabajo pesado, cuando el usuario disfruta el "
    "escritorio o la música.\n"
    "Que un programa pesado esté abierto no basta: mira también la carga. Una tienda de juegos abierta no es un juego. "
    "Con un juego abierto o un programa de transmitir abierto va siempre max, aunque la carga se vea media o baja: la fuerza debe estar "
    "lista antes de que haga falta, y ahí un tirón se nota. "
    "Si está caliente y no hay juego ni programa de transmitir, no uses max. Primero escribe el motivo y luego el perfil que sale de él. El motivo va en español, en una frase corta, y nombra la app o la medida que te "
    "hizo decidir. No inventes cifras ni apps que no estén en la lista.")


def _ruta():
    from . import panel_luna
    return panel_luna._carpeta() / "rendimiento_ollama.json"


def leer():
    try:
        d = json.loads(_ruta().read_text(encoding="utf-8"))
        return {"decisiones": dict(d.get("decisiones") or {}), "pendientes": dict(d.get("pendientes") or {})}
    except (OSError, ValueError, AttributeError):
        return {"decisiones": {}, "pendientes": {}}


def _guardar(d):
    for k in ("decisiones", "pendientes"):
        d[k] = dict(list(d[k].items())[-MAXIMO:])
    ruta = _ruta()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = ruta.with_suffix(".tmp")
    nuevo.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(nuevo, ruta)


def apps_abiertas():
    """Los programas con ventana a la vista (los de la bandeja están siempre y no dicen qué haces)."""
    from . import uso
    return sorted({g["producto"] for g in uso.programas_abiertos() if g["orden"] < 2}, key=str.lower)


def situacion(lectura, cargas, apps, escritorio=None):
    """(clave, situación). La clave cambia solo cuando cambia algo que importa, no con cada lectura."""
    from .panel_luna import CARGA_ALTA, CPU_CALIENTE, GPU_CALIENTE
    serie = list(cargas) or [max(lectura.get("cpu_pct") or 0, lectura.get("gpu_pct") or 0)]
    promedio = sum(serie) / len(serie)
    carga = "alta" if len(serie) >= 3 and promedio >= CARGA_ALTA else "media" if promedio >= 40 else "baja"
    caliente = (lectura.get("cpu_c") or 0) >= CPU_CALIENTE or (lectura.get("gpu_c") or 0) >= GPU_CALIENTE
    juego, stream = lectura.get("juego"), lectura.get("stream")
    s = {"apps": list(apps), "juego": juego and str(juego), "stream": stream and str(stream), "carga": carga,
         "promedio": round(promedio), "caliente": caliente, "cpu_c": lectura.get("cpu_c"), "gpu_c": lectura.get("gpu_c"),
         "escritorio": escritorio}
    if juego or stream:  # manda lo que se juega o transmite; lo demás abierto no cambia nada
        return f"juego={juego or ''}|stream={stream or ''}", s
    return "|".join(["apps=" + ",".join(a.lower() for a in apps), carga, "caliente" if caliente else "", escritorio or ""]), s


def describir(s):
    grados = ", ".join(f"{n} {round(v)} °C" for n, v in (("CPU", s.get("cpu_c")), ("GPU", s.get("gpu_c"))) if v is not None)
    lineas = [f"Apps con ventana abierta: {', '.join(s['apps']) or 'ninguna'}", f"Juego abierto: {'SÍ, ' + s['juego'] if s['juego'] else 'no'}",
              f"Programa de transmitir abierto: {'SÍ, ' + s['stream'] if s['stream'] else 'no'}",
              f"Carga sostenida: {s['carga']} ({s['promedio']} % de promedio, lo mayor entre CPU y GPU)",
              f"Temperatura: {grados or 'sin dato'}{' (CALIENTE)' if s['caliente'] else ''}"]
    if s.get("escritorio"):
        lineas.append(f"En este escritorio el usuario prefiere {s['escritorio']} cuando no hay nada pesado")
    return "\n".join(lineas)


def preguntar(cfg, s, elegidas=()):
    """La decisión del modelo para esa situación. Lanza si Ollama no contesta."""
    from . import cerebro, nucleo
    texto = describir(s)
    ejemplos = "".join(f"\n- {describir(e['situacion'])}\n  El usuario eligió: {e['perfil']}" for e in elegidas)
    if ejemplos:
        texto += "\n\nLo que el usuario eligió a mano otras veces (respétalo si se parece):" + ejemplos
    ajustes = cerebro.equipo_ia.ajustes(cfg)
    with nucleo.turno_ollama(timeout=0):  # si Luna está contestando otra cosa, será en otra vuelta
        d = nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "system", "content": SISTEMA}, {"role": "user", "content": texto}],
                             Decision, options={"num_ctx": ajustes.get("num_ctx", 4096), "num_predict": 200}, keep_alive="1m")
    motivo = d.motivo.strip().rstrip(".")
    if cerebro._numeros_sin_dato(motivo, texto):
        motivo = f"carga {s['carga']}, {len(s['apps'])} apps abiertas"  # cifras inventadas no se guardan
    return {"perfil": d.perfil, "motivo": motivo, "por": "ollama", "situacion": s, "fecha": f"{datetime.now():%Y-%m-%d %H:%M}"}


def _pensar(cfg, clave, s, log):
    from filelock import Timeout
    try:
        elegidas = [x for x in leer()["decisiones"].values() if x.get("por") == "usuario"][-4:]
        hecha = preguntar(cfg, s, elegidas)
    except Timeout:
        return  # el modelo está ocupado: se intenta en la siguiente vuelta permitida
    except Exception as e:  # noqa: BLE001 - sin Ollama siguen valiendo las reglas
        _turno["desde"] = time.monotonic() + TRAS_FALLA_S - ENTRE_PREGUNTAS_S
        log(f"Rendimiento: Ollama no contestó ({e}); sigo con las reglas y le pregunto más tarde.")
        return
    with _candado:
        d = leer()
        d["pendientes"].pop(clave, None)
        if (d["decisiones"].get(clave) or {}).get("por") != "usuario":  # lo que elegiste mientras pensaba manda
            d["decisiones"].pop(clave, None)
            d["decisiones"][clave] = hecha
        _guardar(d)


def elegido_por_usuario(clave, s, perfil):
    with _candado:
        d = leer()
        d["pendientes"].pop(clave, None)
        d["decisiones"].pop(clave, None)
        d["decisiones"][clave] = {"perfil": perfil, "motivo": "así lo elegiste tú", "por": "usuario", "situacion": s,
                                  "fecha": f"{datetime.now():%Y-%m-%d %H:%M}"}
        _guardar(d)


def decidir(cfg, clave, s, ahora, log=print):
    """(perfil, motivo) si Ollama ya decidió esta situación; None = todavía no (y, si se puede, se le pregunta aparte)."""
    d = leer()
    if _visto["clave"] != clave:
        _visto.update(clave=clave, desde=ahora)
    x = d["decisiones"].get(clave)
    ocupado = bool(s["juego"] or s["stream"])
    preguntar_esto = None
    if not x and ahora - _visto["desde"] >= SOSTENIDA_S:
        if not ocupado:
            preguntar_esto = (clave, s)
        elif clave not in d["pendientes"]:  # se le pregunta al cerrar el juego y queda listo para la próxima
            with _candado:
                d = leer()
                d["pendientes"][clave] = s
                _guardar(d)
    if not ocupado and not preguntar_esto and d["pendientes"]:
        preguntar_esto = next(iter(d["pendientes"].items()))
    libre = _turno["hilo"] is None or not _turno["hilo"].is_alive()
    if preguntar_esto and libre and (_turno["desde"] is None or time.monotonic() - _turno["desde"] >= ENTRE_PREGUNTAS_S):
        _turno["desde"] = time.monotonic()
        _turno["hilo"] = threading.Thread(target=_pensar, args=(cfg, *preguntar_esto, log), name="rendimiento-ollama", daemon=True)
        _turno["hilo"].start()
    if not x:
        return None
    if x["perfil"] == "max" and s["caliente"] and not ocupado:
        return "balanced", "la PC está caliente"
    return x["perfil"], f"{'Ollama: ' if x.get('por') == 'ollama' else ''}{x['motivo']}"


def ultima():
    """La decisión más nueva de Ollama, para contarla en el panel."""
    return next((x for x in reversed(leer()["decisiones"].values()) if x.get("por") == "ollama"), None)
