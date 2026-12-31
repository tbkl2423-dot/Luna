"""Piezas comunes de Luna: leer el config y hablar con Ollama (API HTTP directa, sin CrewAI).

Todo lo que cambia (modelos, prompts) vive en config.json; aquí no hay modelos fijos.
"""
import hashlib
import json
import re
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from filelock import FileLock

RUTA_CONFIG = Path(__file__).resolve().parent.parent / "config.json"


def turno_ollama(timeout=120):
    """Coordina la cadena de modelos entre la CLI y las tareas de fondo de Luna."""
    proyecto = hashlib.sha256(str(RUTA_CONFIG).casefold().encode()).hexdigest()[:16]
    return FileLock(str(Path(tempfile.gettempdir()) / f"luna-ollama-{proyecto}.lock"), timeout=timeout)


class ErrorOllama(urllib.error.URLError):
    def __init__(self, codigo, ruta, detalle):
        self.codigo = codigo
        super().__init__(f"Ollama devolvió HTTP {codigo} en {ruta}: {detalle}")


def cargar_config(ruta=RUTA_CONFIG):
    """Las rutas de config.json se escriben con {luna} (la carpeta de Luna, ver rutas.py)."""
    from . import rutas
    return rutas.expandir(json.loads(Path(ruta).read_text(encoding="utf-8")))


def guardar_config(cfg, ruta=RUTA_CONFIG):
    from . import rutas
    Path(ruta).write_text(json.dumps(rutas.contraer(cfg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _ollama(cfg, ruta, datos=None, timeout=120):
    """Llamada mínima a la API HTTP de Ollama (GET si no hay datos, POST si los hay)."""
    if datos is None:  # solo pregunta algo: no cuenta como uso
        return _llamar(cfg, ruta, datos, timeout)
    from . import ollama_vida
    ollama_vida.anotar_uso()
    if ruta == "/api/chat":
        datos = _sin_recargar(cfg, datos)
    try:
        return _llamar(cfg, ruta, datos, timeout)
    finally:
        ollama_vida.anotar_uso()


def _mismo(modelo):
    return str(modelo).removesuffix(":latest").removesuffix("-codigo")  # «-codigo» son los mismos pesos con otros valores


def _sin_recargar(cfg, datos):
    """Los mismos datos, con el espacio que ya tiene cargado el modelo. 2026-12-30: cada tarea pedía su tamaño (2048, 4096, 8192)
    y Ollama volvía a cargar el modelo entero en cada cambio: ~20 s por vez, 60 de los 87 s de una respuesta."""
    o = datos.get("options") or {}
    if "num_ctx" not in o or "num_gpu" in o:  # en el procesador (jugando) no se toca
        return datos
    try:
        cargados = _llamar(cfg, "/api/ps", None, 5).get("models") or []
    except (OSError, ValueError, AttributeError):
        cargados = []  # apagado: se enciende al pedir
    ctx, vida = o["num_ctx"], datos.get("keep_alive")
    for m in cargados:
        if _mismo(m.get("name")) == _mismo(datos.get("model")) and m.get("size_vram", 1) > 0:
            ctx = max(ctx, m.get("context_length") or 0)
            # Una tarea de fondo con «1m» no le quita los minutos que le quedaban despierta.
            if vida == "1m" and (quedan := _minutos_que_quedan(m.get("expires_at"))) > 1:
                vida = f"{quedan}m"
            break
    else:
        from . import equipo_ia
        a = equipo_ia.ajustes(cfg)
        if a.get("modelo") and _mismo(a["modelo"]) == _mismo(datos.get("model")):
            ctx = max(ctx, a.get("num_ctx") or 0)  # se carga una vez, ya con el espacio del chat
    datos = {**datos, "options": {**o, "num_ctx": ctx}}
    if vida is not None:
        datos["keep_alive"] = vida
    return datos


def _minutos_que_quedan(cuando):
    try:
        fin = datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", cuando))
        return int((fin - datetime.now(fin.tzinfo)).total_seconds() // 60)
    except (TypeError, ValueError):
        return 0


def _llamar(cfg, ruta, datos, timeout):
    cuerpo = json.dumps(datos).encode() if datos is not None else None
    req = urllib.request.Request(cfg["ollama_url"] + ruta, data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            dicho = json.loads(r.read() or b"{}")
        o = (datos or {}).get("options") or {}
        # Cortada antes de su límite de palabras = se llenó el espacio: la respuesta salía a medias sin avisar (2026-12-27).
        if dicho.get("done_reason") == "length" and o.get("num_ctx", 16384) < 16384 \
                and dicho.get("eval_count", 0) < o.get("num_predict", 0):
            print("  [Ollama] se me acabó el espacio a media respuesta, la repito completa")
            return _ollama(cfg, ruta, {**datos, "options": {**o, "num_ctx": o["num_ctx"] * 2}}, timeout)
        return dicho
    except urllib.error.HTTPError as error:
        with error:
            detalle = error.read(1024).decode("utf-8", errors="replace")
        o = (datos or {}).get("options") or {}
        if error.code == 400 and "context length" in detalle and o.get("num_ctx", 4096) < 16384:  # no cupo: con el doble (2026-12-27)
            print("  [Ollama] no me cupo todo, lo leo con más espacio")
            return _ollama(cfg, ruta, {**datos, "options": {**o, "num_ctx": o.get("num_ctx", 4096) * 2}}, timeout)
        raise ErrorOllama(error.code, ruta, detalle) from error
    except urllib.error.URLError as error:
        # Apagado = nadie lo ocupaba. Para pensar (chat) se enciende; para preguntar qué hay cargado, no.
        from . import ollama_vida
        if ruta != "/api/chat" or not ollama_vida.al_pedir(cfg) or not ollama_vida.apagado(error) \
                or not ollama_vida.encender(cfg):
            raise
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")


def modelos_instalados(cfg):
    return [m["name"] for m in _ollama(cfg, "/api/tags")["models"]]


def modelos_en_vram(cfg):
    # size_vram > 0: el de embeddings (bge-m3-cpu) corre en el procesador y no cuenta contra la regla de 1 modelo en VRAM.
    return [m["name"] for m in _ollama(cfg, "/api/ps")["models"] if m.get("size_vram", 1) > 0]


def chat_json(cfg, modelo, mensajes, esquema, temperatura=0, intentos=2, antes_llamada=None, al_recibir=None, **extra):
    """Respuesta con ESQUEMA (Pydantic). Dos capas:
    1. Ollama recibe el JSON schema en "format" y restringe la generación: el modelo no puede salirse de la estructura.
    2. Pydantic valida tipos y valores; si algo no cuadra, reintenta pasándole el error al modelo
       (lo mismo que haría la librería Instructor, sin otra dependencia).
    """
    from pydantic import ValidationError
    mensajes = list(mensajes)
    opciones = {"temperature": temperatura, **extra.pop("options", {})}
    # 2026-12-20 (prueba en una RTX 2060 de 6 GB): el modelo no cabe entero en la VRAM, corre mitad en el procesador
    # y tarda más de 120 s en cargar y contestar: "TimeoutError: timed out" en inicio, programas y optimizar.
    espera = extra.pop("timeout", cfg.get("timeout_chat_s", 600))
    for _ in range(intentos):
        datos = {"model": modelo, "stream": False, "think": False, "format": esquema.model_json_schema(),
                 "options": opciones, "messages": mensajes, **extra}
        if antes_llamada:
            antes_llamada()
        try:
            r = _ollama(cfg, "/api/chat", datos, timeout=espera)
        except ErrorOllama as error:
            if error.codigo != 500 or "cuda error" not in str(error).lower() or opciones.get("num_gpu") == 0:
                raise
            print("  [Ollama] falló CUDA. Reintento esta clasificación con el procesador.")
            opciones = {**opciones, "num_gpu": 0}
            if antes_llamada:
                antes_llamada()
            r = _ollama(cfg, "/api/chat", {**datos, "options": opciones}, timeout=espera)
        if al_recibir:
            al_recibir(r)
        texto = r["message"]["content"]
        try:
            return esquema.model_validate_json(texto)
        except ValidationError as e:
            mensajes += [{"role": "assistant", "content": texto},
                         {"role": "user", "content": f"Ese JSON no es válido: {e.errors()[:3]}. Corrígelo."}]
    raise ValueError(f"{modelo} no dio un JSON válido tras {intentos} intentos.")


def descargar_de_vram(cfg, modelo):
    """keep_alive=0 hace que Ollama saque el modelo de la VRAM al instante."""
    _ollama(cfg, "/api/generate", {"model": modelo, "stream": False, "keep_alive": 0})


def chat(cfg, modelo, sistema, usuario, *, temperatura=0.3, cpu=False, formato=None, num_predict=1500):
    """Una respuesta de texto del modelo local. cpu=True = respaldo en el procesador (num_gpu 0): no pelea por la
    VRAM. formato="json" obliga a Ollama a devolver JSON. Sin modo de pensamiento: con 4096 tokens qwen3.5 a veces
    pensaba minutos y devolvía vacío (2026-12-06)."""
    opciones = {"temperature": temperatura, "num_ctx": 4096, "num_predict": num_predict}
    if cpu:
        opciones["num_gpu"] = 0
    datos = {"model": modelo, "stream": False, "think": False, "options": opciones,
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]}
    if formato:
        datos["format"] = formato
    # En CPU un 12B escribe ~3-5 tokens/s: 1500 tokens no caben en 120 s (2026-12-14: "timed out" en drivers).
    espera = cfg.get("timeout_cpu_s", 600) if cpu else 120
    return _ollama(cfg, "/api/chat", datos, timeout=espera)["message"]["content"]


def modelo_de(cfg, dominio):
    """(modelo principal, modelo de respaldo en CPU o None) del dominio, según config.json -> agentes."""
    a = cfg["agentes"][dominio]
    return a["modelo"], a.get("respaldo")


def solo_un_modelo(cfg):
    """Regla de 8 GB: nunca dos modelos en VRAM. Descarga todo lo que haya (el de embeddings corre en CPU)."""
    for m in modelos_en_vram(cfg):
        descargar_de_vram(cfg, m)
