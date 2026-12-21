"""Plataformas del creador de contenido y su conexión con OBS (2026-12-21).

Usuario: "cuando se instala luna hay una parte de preguntas: agrega la opción de si el usuario es creador de contenido
para que descargue lo de OBS ... también que pregunte sobre las cuentas de la plataforma donde hace contenido para que
tenga la conexión con OBS".

- Al instalar (solo si marcó creador de contenido) se pregunta en qué plataformas transmite y el enlace de su canal.
  Se guarda en config obs.plataformas / obs.canal (el canal lo usa canal.py para revisar que los directos se vean y se
  escuchen).
- OBS no tiene perfil hasta que se abre la primera vez; por eso la vigía llama aplicar_si_pendiente() con OBS cerrado:
  pone el servicio de la plataforma principal en el perfil de OBS (sin tocar una clave de transmisión que ya exista) y
  enciende obs-websocket para que Luna lo ajuste en vivo.
- La CLAVE de transmisión y la sesión de la cuenta NO las pide Luna ni las guarda: se conecta la cuenta en OBS
  (Ajustes → Emisión → «Conectar cuenta»), que es el inicio de sesión oficial de cada plataforma.
"""
import json
import re

# (clave, nombre, servicio de OBS en rtmp_common o None si OBS no lo trae en su lista)
PLATAFORMAS = [("youtube", "YouTube", "YouTube - RTMPS"), ("twitch", "Twitch", "Twitch"), ("kick", "Kick", "Kick"),
               ("tiktok", "TikTok", None), ("facebook", "Facebook", "Facebook Live")]
CANAL_RE = re.compile(r"https?://(www\.|m\.)?(youtube\.com/(@[\w.-]+|channel/UC[\w-]{22}|c/[\w.-]+)|twitch\.tv/\w+|"
                      r"kick\.com/[\w-]+|tiktok\.com/@[\w.-]+|facebook\.com/[\w.-]+)/?$", re.I)


def pregunta():
    return {
        "titulo": "¿Dónde haces contenido?",
        "texto": ("Marca las plataformas donde transmites o subes videos. Luna deja OBS listo para la primera y revisa "
                  "que tus directos se vean y se escuchen.\nTu clave de transmisión no se escribe aquí: al abrir OBS "
                  "conecta tu cuenta en Ajustes → Emisión → «Conectar cuenta»."),
        "grupos": [{"clave": "plataformas", "titulo": "Plataformas",
                    "items": [{"texto": n, "marcado": False} for _, n, _ in PLATAFORMAS]},
                   {"clave": "canal", "titulo": "Tu canal (opcional)", "items": [],
                    "campos": [{"clave": "canal", "texto": "Enlace, p. ej. https://www.youtube.com/@TuCanal",
                                "valor": ""}]}],
        "botones": [{"id": "ok", "texto": "Continuar", "principal": True}],
    }


def guardar(cfg, plataformas, canal=""):
    """Guarda en cfg (quien llama guarda el config). Devuelve el texto del resultado."""
    o = cfg.setdefault("obs", {})
    o["plataformas"] = [k for k, _, _ in PLATAFORMAS if k in plataformas]
    partes = []
    if o["plataformas"]:
        partes.append("plataformas: " + ", ".join(n for k, n, _ in PLATAFORMAS if k in o["plataformas"]))
        o["conectar_pendiente"] = True
    canal = (canal or "").strip()
    if canal:
        if CANAL_RE.match(canal):
            o["canal"] = canal.rstrip("/")
            partes.append(f"canal {o['canal']}")
        else:
            partes.append(f"el enlace «{canal[:80]}» no parece de un canal y no lo guardé")
    return "; ".join(partes) or "sin plataformas marcadas"


def preguntar(avance, cfg):
    from .primer_arranque import preguntar as preguntar_pantalla
    r = preguntar_pantalla(avance, pregunta(), defecto=None)
    if r is None:
        return "sin pantalla: dile a Luna «mi canal es <enlace>» cuando quieras"
    elegidas = [PLATAFORMAS[i][0] for i in ((r.get("elegidos") or {}).get("plataformas") or [])
                if 0 <= i < len(PLATAFORMAS)]
    return guardar(cfg, elegidas, ((r.get("textos") or {}).get("canal") or ""))


def servicio_principal(cfg):
    for k in (cfg.get("obs") or {}).get("plataformas") or []:
        s = next((s for c, _, s in PLATAFORMAS if c == k), None)
        if s:
            return s
    return None


def aplicar(cfg):
    """Con OBS cerrado: servicio de la plataforma en el perfil de OBS + obs-websocket. (hecho, texto)."""
    from . import obs, obs_vivo
    if obs_vivo._obs_abierto():
        return False, "OBS está abierto"
    perfil = obs._perfil_actual()
    carpeta = obs.OBS / "basic" / "profiles" / perfil if perfil else None
    if not carpeta or not carpeta.is_dir():
        return False, "OBS aún no tiene perfil (se crea al abrirlo la primera vez)"
    hecho = []
    svc = servicio_principal(cfg)
    if svc:
        ruta = carpeta / "service.json"
        try:
            actual = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            actual = {}
        ajustes = actual.get("settings") or {}
        if ajustes.get("key") or ajustes.get("service") == svc:
            hecho.append(f"OBS ya tenía {'tu clave' if ajustes.get('key') else svc}: no lo cambié")
        else:
            if ruta.exists():
                ruta.with_name("service.json.antes-luna").write_bytes(ruta.read_bytes())
            ajustes.update(service=svc, server="auto", bwtest=False)
            ruta.write_text(json.dumps({"type": "rtmp_common", "settings": ajustes}, indent=4), encoding="utf-8")
            hecho.append(f"OBS quedó en {svc}; conecta tu cuenta en Ajustes → Emisión")
    if obs_vivo.activar_servidor():
        hecho.append("obs-websocket encendido para ajustar OBS en vivo")
    return True, "; ".join(hecho)


def aplicar_si_pendiente(cfg, log=print):
    """Desde la vigía (con OBS cerrado). Barato si no hay nada pendiente."""
    o = cfg.get("obs") or {}
    if not o.get("conectar_pendiente"):
        return
    try:
        listo, texto = aplicar(cfg)
    except OSError as ex:
        log(f"OBS: no pude conectarlo con tu plataforma ({ex}).")
        return
    if not listo:
        return
    from . import nucleo
    from .herramientas.sistema import bitacora
    datos = nucleo.cargar_config()
    datos.setdefault("obs", {}).pop("conectar_pendiente", None)
    nucleo.guardar_config(datos)
    cfg.setdefault("obs", {}).pop("conectar_pendiente", None)
    bitacora("obs_cuentas", "aplicado", {"plataformas": o.get("plataformas")}, None, texto, origen="obs")
    log(f"OBS: {texto}.")
