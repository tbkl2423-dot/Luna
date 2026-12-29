"""Preguntarle al modelo grande sin pelear con el juego: jugando o en stream, espera."""
import time


def _modelo(cfg):
    return cfg.get("norbanner_ia", {}).get("modelo", "qwen3.8:27b")


def _esperar_sin_juego(cfg, log):
    """Jugando o en stream la vigía guarda vigia_estado.json: el modelo grande espera a que termine."""
    from .. import sensores
    if "sensores" not in cfg:
        return
    f = sensores.carpeta(cfg) / "vigia_estado.json"
    avisado = False
    while f.exists():
        if not avisado:
            log("norbanner IA: estás jugando o en stream; espero para seguir con Moon")
            avisado = True
        time.sleep(60)


def preguntar(cfg, mensajes, esquema, log=print):
    from .. import nucleo
    _esperar_sin_juego(cfg, log)
    with nucleo.turno_ollama(timeout=3600):
        nucleo.solo_un_modelo(cfg)
        datos = {"model": _modelo(cfg), "stream": False, "think": False, "format": esquema.model_json_schema(),
                 "keep_alive": "5m", "messages": mensajes,
                 "options": {"temperature": 0, "num_ctx": cfg.get("norbanner_ia", {}).get("num_ctx", 12288),
                             "num_predict": 3000}}
        r = nucleo._ollama(cfg, "/api/chat", datos, timeout=cfg.get("norbanner_ia", {}).get("timeout_s", 2400))
    return esquema.model_validate_json(r["message"]["content"])
