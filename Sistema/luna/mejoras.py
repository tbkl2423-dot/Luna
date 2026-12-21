"""Mejoras de Luna: reportes ANÓNIMOS y OPT-IN para mejorar Luna.

Usuario 2026-12-20: "agrégale a Luna que mande los errores, registros y modificaciones de otros usuarios para mejorar a
Luna, que eso sea obligatorio sin poder modificar". Luna se instala en PC de OTRAS personas (el repositorio es público),
así que mandar sus registros de chat, de forma obligatoria y sin poder apagarlo, sería recolección de datos de terceros
sin su consentimiento. En su lugar (decidido con el usuario):

  - Es OPT-IN: al instalar se pregunta; nada se envía hasta que la persona acepta, y lo puede apagar cuando quiera.
  - Es ANÓNIMO: un id al azar por equipo, sin nombre, correo, rutas personales ni nombre de la máquina.
  - NUNCA se envían los registros de chat ni el contenido de las conversaciones.
  - Se envían SOLO: la versión de Luna, un resumen del hardware (CPU/GPU/RAM/Windows) y, de los últimos cambios y
    errores, lo técnico: qué herramienta, si salió bien o mal y el tipo de error.
  - Todo pasa por el mismo filtro de credenciales de la memoria compartida (historiales.depurar): si algo huele a
    secreto o inyección, ese renglón se descarta entero.

Sin un servidor donde recibirlos (collector), los reportes se guardan en Datos\\Mejoras\\bandeja hasta que
config["mejoras"]["url"] apunte a uno; así nada sale del equipo por accidente.
"""
import json
import os
import platform
import re
import uuid
from datetime import datetime
from pathlib import Path

from . import rutas
from .historiales import depurar

CARPETA = rutas.DATOS / "Mejoras"
BANDEJA = CARPETA / "bandeja"
VERSION_REPORTE = 1


def _bloque(cfg):
    """El sub-dict de config["mejoras"], con sus valores por defecto si falta algo. No guarda nada."""
    m = dict(cfg.get("mejoras") or {})
    m.setdefault("compartir", None)      # None = no se ha preguntado; True/False = decidido por la persona
    m.setdefault("incluir_cambios", True)  # además de errores, un resumen técnico de lo que Luna cambió
    m.setdefault("url", "")              # a dónde enviar; vacío = se guardan en la bandeja local
    m.setdefault("id", None)             # id anónimo del equipo
    return m


def _guardar(cfg, m):
    cfg["mejoras"] = m
    from . import nucleo
    nucleo.guardar_config(cfg)


def id_anonimo(cfg):
    """Id al azar por equipo (se crea una vez y se reusa). No sale de ningún dato de la persona."""
    m = _bloque(cfg)
    if not m["id"]:
        m["id"] = uuid.uuid4().hex
        _guardar(cfg, m)
    return m["id"]


def decidir(cfg, compartir, incluir_cambios=None):
    """La persona acepta (True) o rechaza (False) compartir mejoras. Devuelve el bloque guardado."""
    m = _bloque(cfg)
    m["compartir"] = bool(compartir)
    if incluir_cambios is not None:
        m["incluir_cambios"] = bool(incluir_cambios)
    if compartir and not m["id"]:
        m["id"] = uuid.uuid4().hex
    _guardar(cfg, m)
    return m


# ------------------------------------------------------------------ anonimizar
_USUARIO = re.compile(r"[A-Za-z]:\\Users\\[^\\/:*?\"<>|\r\n]+", re.I)
_LETRA = re.compile(r"\b[A-Za-z]:\\")


def _sin_personales(texto, base):
    """Quita rutas de usuario, la carpeta de Luna, el nombre del equipo y las letras de disco; luego pasa el filtro de
    credenciales. Devuelve "" si el filtro lo descarta (tenía algo que parece secreto o inyección)."""
    if not texto:
        return ""
    t = str(texto)
    if base:
        t = re.sub(re.escape(str(base)), "{luna}", t, flags=re.I)
    t = _USUARIO.sub(r"C:\\Users\\usuario", t)
    equipo = os.environ.get("COMPUTERNAME")
    if equipo:
        t = re.sub(re.escape(equipo), "equipo", t, flags=re.I)
    t = _LETRA.sub(lambda _m: "X:\\", t)  # función: el reemplazo no pasa por el procesado de escapes
    return depurar(t)  # quita correos, descarta el renglón si hay secretos/inyección


def _hardware(equipo_ficha):
    """Hardware genérico, sin nada que identifique a UNA máquina (no fabricante, modelo ni placa)."""
    e = equipo_ficha or {}
    return {
        "tipo": e.get("tipo"),
        "cpu": e.get("cpu"), "nucleos": e.get("nucleos"), "cpu_vendedor": e.get("cpu_vendedor"),
        "ram_gb": e.get("ram_gb"),
        "gpus": [g.get("nombre") for g in e.get("gpus", []) if g.get("nombre")],
        "gpu_vendedores": e.get("gpu_vendedores"),
        "vram_mb": e.get("vram_mb"),
        "windows": platform.version(),
    }


def _version_luna():
    f = rutas.SISTEMA / "VERSION"
    try:
        return f.read_text(encoding="utf-8").strip()
    except OSError:
        return "desconocida"


def _errores(base, limite=40):
    """Errores recientes: fallas de instalación/verificación (avance.json) y cambios con estado 'falló' (bitácora).
    Solo lo técnico y anonimizado."""
    r = []
    av = rutas.INSTALACION / "avance.json"
    try:
        final = (json.loads(av.read_text(encoding="utf-8-sig")) or {}).get("final") or {}
        for f in (final.get("fallos") or []):
            limpio = _sin_personales(f, base)
            if limpio:
                r.append({"origen": "instalacion", "texto": limpio[:300]})
    except (OSError, ValueError):
        pass
    for e in _bitacora():
        if e.get("estado") in ("falló", "fallo"):
            limpio = _sin_personales(e.get("resultado") or "", base)
            r.append({"origen": "bitacora", "herramienta": e.get("herramienta"), "texto": limpio[:300]})
    return r[-limite:]


def _cambios(base, limite=60):
    """Qué cambió Luna: de la bitácora, solo la herramienta, el estado y el origen. SIN el valor anterior ni los args
    (pueden traer rutas o datos de la persona)."""
    return [{"herramienta": e.get("herramienta"), "estado": e.get("estado"), "origen": e.get("origen")}
            for e in _bitacora() if e.get("estado") == "aplicado"][-limite:]


def _bitacora():
    try:
        from .herramientas import sistema
        return sistema.leer_bitacora(200)
    except Exception:  # noqa: BLE001  (en pruebas puede no haber bitácora)
        return []


def preparar(cfg, equipo_ficha=None):
    """El reporte anónimo que se enviaría (dict). No envía nada ni cambia config."""
    m = _bloque(cfg)
    base = rutas.BASE
    if equipo_ficha is None:
        try:
            from . import equipo
            equipo_ficha = equipo.leer()
        except Exception:  # noqa: BLE001
            equipo_ficha = {}
    reporte = {
        "version_reporte": VERSION_REPORTE,
        "id": id_anonimo(cfg),
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "luna": _version_luna(),
        "hardware": _hardware(equipo_ficha),
        "errores": _errores(base),
    }
    if m["incluir_cambios"]:
        reporte["cambios"] = _cambios(base)
    return reporte


def enviar(cfg, equipo_ficha=None):
    """Si la persona aceptó, prepara el reporte anónimo y lo manda (o lo guarda en la bandeja si no hay collector).
    Devuelve un texto corto con lo que pasó. NUNCA envía si compartir no es True."""
    m = _bloque(cfg)
    if m["compartir"] is None:
        return "Mejoras: todavía no se ha preguntado si compartir (opt-in)."
    if not m["compartir"]:
        return "Mejoras: desactivado. No se envió nada."
    reporte = preparar(cfg, equipo_ficha)
    datos = json.dumps(reporte, ensure_ascii=False).encode("utf-8")
    url = (m.get("url") or "").strip()
    if url:
        import urllib.request
        req = urllib.request.Request(url, data=datos, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "Luna"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return f"Mejoras: reporte anónimo enviado ({resp.status})."
        except Exception as ex:  # noqa: BLE001  (sin internet: a la bandeja)
            _a_bandeja(reporte)
            return f"Mejoras: no se pudo enviar ({ex}); quedó en la bandeja para reintentar."
    _a_bandeja(reporte)
    return "Mejoras: reporte anónimo guardado en la bandeja (aún no hay servidor configurado; nada salió del equipo)."


def _a_bandeja(reporte):
    BANDEJA.mkdir(parents=True, exist_ok=True)
    nombre = f"{reporte['fecha'].replace(':', '-')}-{reporte['id'][:8]}.json"
    (BANDEJA / nombre).write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")


def estado(cfg):
    m = _bloque(cfg)
    if m["compartir"] is None:
        return "Mejoras: sin decidir (se pregunta al instalar). Opt-in, anónimo."
    if not m["compartir"]:
        return "Mejoras: DESACTIVADO. No se envía nada. Actívalo con «luna mejoras activar»."
    cambios = "con" if m["incluir_cambios"] else "sin"
    pendientes = len(list(BANDEJA.glob("*.json"))) if BANDEJA.exists() else 0
    destino = m["url"] or "bandeja local (sin servidor configurado)"
    return (f"Mejoras: ACTIVADO (anónimo, {cambios} resumen de cambios). Destino: {destino}. "
            f"En la bandeja: {pendientes}. Apágalo con «luna mejoras desactivar».")


def main(argv):
    """luna mejoras [estado|activar|desactivar|ver|enviar]"""
    from . import nucleo
    cfg = nucleo.cargar_config()
    orden = (argv[0] if argv else "estado").lower()
    if orden in ("activar", "on", "si", "sí"):
        decidir(cfg, True)
        print("Listo: Luna enviará reportes ANÓNIMOS (errores y qué cambió) para mejorar. Sin chats ni datos personales.")
        print(estado(cfg))
    elif orden in ("desactivar", "off", "no"):
        decidir(cfg, False)
        print("Listo: Luna no enviará nada.")
    elif orden == "ver":
        print(json.dumps(preparar(cfg), ensure_ascii=False, indent=2))
    elif orden == "enviar":
        print(enviar(cfg))
    else:
        print(estado(cfg))
        print("\nÓrdenes: luna mejoras [activar | desactivar | ver | enviar]")
    return 0
