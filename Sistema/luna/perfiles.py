"""Perfiles predefinidos de Windows (config.json -> "perfiles"): planes FIJOS, la IA no improvisa.

Cada perfil es una lista de acciones de la misma lista cerrada de herramientas, así que pasa por lo mismo
que un plan de la IA: validación (incluida la de archivos), confirmación una por una, historial para
deshacer y bitácora. Uso: `luna perfil` (lista), `luna perfil gaming`, o "pon el perfil gaming".
"""
import copy
import re
import unicodedata

from . import herramientas



def _normal(texto):
    sin_acentos = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[\s\-]+", "_", sin_acentos)


def nombrado_en(peticion, cfg):
    """El perfil que nombra la petición, solo si dice "perfil" (así "modo juego" sigue yendo a la IA)."""
    p = _normal(peticion)
    if "perfil" not in p:
        return None
    return next((n for n in cfg["perfiles"] if n in p), None)


def listar(cfg):
    return "Perfiles (aplica con `luna perfil <nombre>`):\n" + "\n".join(
        f"- {n}: {p['descripcion']}" for n, p in cfg["perfiles"].items())


def plan(nombre, cfg, ctx):
    """Acciones listas para validar. Un diseño del perfil es PARCIAL: cambia solo sus claves y conserva el
    resto de tu diseño (fondo, mods...). Si un programa necesario falta, agrega antes su instalación."""
    acciones = copy.deepcopy(cfg["perfiles"][nombre]["acciones"])
    for a in acciones:
        if a["herramienta"] == "diseno":
            a["args"]["diseno"] = {**ctx["diseno"], **a["args"]["diseno"]}
    return herramientas.completar_plan(
        {"acciones": acciones, "explicacion": f"Perfil '{nombre}': {cfg['perfiles'][nombre]['descripcion']}"}, ctx)


def aplicar(nombre, cfg, confirmar):
    import json
    from .agentes import windows as disenador
    if nombre not in cfg["perfiles"]:
        return f"No existe el perfil '{nombre}'.\n" + listar(cfg)
    disenador._ctx.clear()
    disenador._ctx.update(disenador.preparar("", cfg))
    p = plan(nombre, cfg, disenador._ctx)
    error = herramientas.validar_plan(p, cfg, disenador._ctx)
    if error:  # un perfil mal escrito en config.json no se aplica a medias
        return f"El perfil '{nombre}' no pasó la validación: {error}"
    return disenador.entregar(json.dumps(p, ensure_ascii=False), cfg, confirmar, origen=f"perfil {nombre}")
