"""Luna mide el equipo con los sensores y decide su propia configuración para él (2026-12-21, usuario: "ollama debe
detectar la capacidad del equipo con los sensores que ya tenemos y de acuerdo a eso hacer una configuración única;
ella decide si está encendida todo el tiempo o solo hace un Py para la tarea").

El código mide y pone límites para que no se ahogue la PC; la decisión y el motivo son del modelo. Se guarda por equipo
(taller.carpeta()/config_pc.json) y manda sobre config.json -> cerebro."""
import json
import os
from datetime import datetime
from typing import Literal

import psutil
from pydantic import BaseModel, Field, create_model

from . import nucleo, taller

CLAVES = ("encendida", "minutos_despierta", "modelo", "num_ctx", "en_juego")
# Lo que Luna lee en cada mensaje (reglas, funciones y tu equipo) ya mide ~4050 tokens: en 4096 no queda sitio para contestar,
# se corta y hay que repetir todo (2026-12-30). Es un límite medido, no una preferencia.
CTX_MINIMO = 8192


def _ruta():
    return taller.carpeta() / "config_pc.json"


def _huella():
    return f"{round(psutil.virtual_memory().total / 2**30)}GB-{os.cpu_count()}"


def leer():
    try:
        return json.loads(_ruta().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def falta():
    return leer().get("huella") != _huella()  # equipo nuevo, o le cambiaron la RAM o el procesador


def ajustes(cfg):
    base = dict(cfg.get("cerebro") or {})
    if base.get("activo"):
        base.update({k: v for k, v in leer().items() if k in CLAVES})
        if base.get("encendida"):
            base["ollama_solo_al_pedir"] = base["encendida"] == "al_pedir"
        base["num_ctx"] = max(CTX_MINIMO, base.get("num_ctx") or 0)
    return base


def _vram_total():
    ok, texto = taller.correr("nvidia-smi --query-gpu=memory.total --format=csv")
    numeros = [int(x) for x in __import__("re").findall(r"(\d+) MiB", texto)] if ok else []
    return sum(numeros[:1]) / 1024


def capacidad(cfg):
    """(texto con lo medido, {modelo: GB})."""
    from . import sensores, vigia
    ram, vram, m = psutil.virtual_memory(), _vram_total(), sensores.leer(cfg.get("sensores"))
    modelos = {}
    for x in nucleo._ollama(cfg, "/api/tags")["models"]:
        try:
            if "tools" in nucleo._ollama(cfg, "/api/show", {"model": x["name"]}).get("capabilities", []):
                modelos[x["name"]] = x["size"] / 2**30
        except nucleo.urllib.error.URLError:
            continue
    lineas = [taller.perfil_pc(), f"RAM: {ram.total / 2**30:.0f} GB, libre ahora {ram.available / 2**30:.1f} GB",
              f"VRAM total: {vram:.1f} GB" if vram else "Sin GPU NVIDIA medible: el modelo corre en el procesador",
              f"Ahora: CPU {m.get('cpu_pct')} %, GPU {m.get('gpu_uso_pct')} %, GPU {m.get('gpu_temp_c')} °C"]
    if h := vigia.resumen_muestras(cfg, dias=7):
        lineas.append("Uso real: " + h)
    lineas.append("Modelos que puedes ser (deben sobrar ~1.3 GB de VRAM para el contexto):")
    lineas += [f"- {n}: {g:.1f} GB, {'cabe entero en la GPU' if g + 1.3 <= vram else 'NO cabe en la GPU: lento'}"
               for n, g in modelos.items()]
    return "\n".join(lineas), modelos, vram


def configurar(cfg):
    """Ollama decide. Devuelve el texto para el usuario."""
    texto, modelos, vram = capacidad(cfg)
    ram = psutil.virtual_memory().total / 2**30
    posibles = {n: g for n, g in modelos.items() if g + 1.3 <= max(vram, ram * 0.6)}
    rapidos = {n: g for n, g in posibles.items() if g + 1.3 <= vram}
    if not posibles:
        raise ValueError("ningún modelo instalado cabe en este equipo.")
    esquema = create_model("Config", __base__=BaseModel,
                           modelo=(Literal[tuple(rapidos or posibles)], ...),
                           encendida=(Literal["siempre", "al_pedir"], ...),
                           minutos_despierta=(int, Field(ge=1, le=60)),
                           en_juego=(Literal["procesador", "esperar"], ...),
                           motivo=(str, Field(min_length=40, max_length=900)))
    actual = (cfg.get("cerebro") or {}).get("modelo")
    quien = actual if actual in posibles else min(posibles, key=posibles.get)
    d = nucleo.chat_json(cfg, quien, [
        {"role": "system", "content":
            "Eres Luna (Ollama). Decide TU configuración para este equipo usando solo lo medido. "
            "encendida=siempre: tu servicio queda prendido y contestas antes, pero ocupa memoria aunque nadie te use; "
            "al_pedir: te apagas y despiertas cuando te hablan; las vigías siguen corriendo como scripts sin ti. "
            "minutos_despierta: cuánto te quedas en memoria tras contestar; dormida, la siguiente respuesta tarda lo que tarda en cargar. "
            "en_juego: procesador = contestas lento sin quitar VRAM al juego; esperar = no piensas mientras juega. "
            "Explica el motivo en español, en 3 frases cortas, solo con cifras medidas."},
        {"role": "user", "content": texto}], esquema, options={"num_ctx": CTX_MINIMO, "num_predict": 500}).model_dump()
    d["num_ctx"] = CTX_MINIMO
    from .cerebro import _numeros_sin_dato
    if _numeros_sin_dato(d["motivo"], texto + " 8192 1.3"):
        d["motivo"] += "\n(Alguna cifra del motivo no sale de lo medido.) Lo medido:\n" + texto
    guardar(d)
    return describir(d)


def guardar(d):
    _ruta().write_text(json.dumps({**d, "huella": _huella(), "fecha": f"{datetime.now():%Y-%m-%d %H:%M}"},
                                  ensure_ascii=False, indent=1), encoding="utf-8")


def describir(d=None):
    d = d or leer()
    if not d:
        return "Todavía no he configurado este equipo. Usa: luna herramientas configurar"
    return (f"Mi configuración para esta PC: {d['modelo']}, contexto {d['num_ctx']}, encendida {d['encendida']}, "
            f"{d['minutos_despierta']} min despierta tras contestar, en juego: {d['en_juego']}.\nMotivo: {d['motivo']}")
