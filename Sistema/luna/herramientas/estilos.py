"""Estilos sueltos para combinar en Construir (2026-12-30, usuario: "Moon al construir me debe generar varios estilos de widgets para
poderlos combinar" y "también en las luces LED me debe generar estilos y diseños").

widgets_fondo diseña escritorios completos; aquí Ollama piensa varios estilos de UNA pieza, o de las luces, para el mismo fondo.
La persona escoge uno para cada cosa y los mezcla. El código solo dice qué se puede dibujar y quita los repetidos.
"""
import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

from . import widgets_fondo as wf

RUTA = wf.ADAPTADO.with_name("luna_estilos.json")
MEZCLA = wf.ADAPTADO.with_name("luna_luces_mezcla.json")
TANDA = 6      # estilos nuevos de una pieza cada vez que se piden
DE_UNA = 3     # por pregunta: con más, el modelo empieza a repetirse
CONJUNTOS = 4  # diseños de luces nuevos cada vez
# Lo que es "estilo" dentro de las opciones de una pieza; lo demás (dónde se guarda, qué muestra) no se toca.
OPCIONES = ("acabado", "esquinas", *(f"motivo_{p}" for p in wf.MOTIVOS))
COLORES = {"principal": ("primary", "el que más llama la atención en el fondo"), "segundo": ("secondary", "el segundo del fondo"),
           "acento": ("tertiary", "el tercero, para contrastar")}
ANIMOS = {"Tranquilo": "calmado y elegante, para tenerlo siempre", "Intenso": "con mucha energía, como el momento más fuerte de la escena",
          "Misterioso": "oscuro, con pocos destellos que sorprendan", "Vivo": "en movimiento continuo, como si la escena respirara"}


def _fondo():
    from . import norbanner
    return norbanner.leer().get("desktop", {}).get("liveWallpaper") or ""


def _datos(video):
    d = wf._leer(RUTA)
    return d if d.get("fondo") == video else {"fondo": video, "piezas": {}, "luces": [], "latidos": {}}


def _apuntar(video, que, latido, cambia=None):
    """Relee justo antes de escribir: las luces y una pieza se pueden estar pensando a la vez."""
    d = _datos(video)
    if cambia:
        cambia(d)
    d.setdefault("latidos", {})[que] = latido
    wf._escribir(RUTA, d)


def _haciendo(d, que):
    return time.time() - d.get("latidos", {}).get(que, 0) < 180


def _mirada(cfg, video, que):
    """(lo que se ve en el fondo, sus colores para un LED); se mira una sola vez por fondo."""
    from .. import luces_diseno
    from . import fondo
    d = _datos(video)
    if not d.get("mirada"):
        with tempfile.TemporaryDirectory() as t:
            foto = fondo.cuadro_de(video, Path(t) / "fondo.jpg")
            vio, colores = wf.mirar(cfg, foto, Path(video).stem), luces_diseno.colores_del_fondo(foto)
        if not vio:
            return None, {}
        _apuntar(video, que, time.time(), lambda x: x.update(mirada=vio, colores=colores))
        d = _datos(video)
    return d["mirada"], d["colores"]


# ---------------------------------------------------------------- piezas
def _firma(e):
    return json.dumps([e.get(k) for k in ("style", "font", "color", "background")] + [sorted(e["options"].items())], ensure_ascii=False)


def _con_trazo(kind):
    """¿Moon la dibuja con el acabado y los símbolos del diseño?"""
    return kind == "calendar" or kind.startswith("luna_") and kind not in ("luna_lista", "luna_reloj")


def de_los_disenos(kind, video):
    """El estilo que cada diseño completo le dio a esa pieza: se pueden combinar sin esperar nada."""
    salida = []
    for p in wf.propuestas(video)["propuestas"]:
        w = next((w for ws in p["escritorios"].values() for w in ws if w["kind"] == kind), None)
        if w:
            salida.append({"nombre": p["nombre"], "texto": "Como en el diseño completo", "style": w["style"], "font": w["font"], "color": w["color"],
                           "background": w["background"], "options": {k: v for k, v in w["options"].items() if k in OPCIONES}})
    return salida


def ver(kind, video=None):
    """Lo que Construir enseña para una pieza."""
    video = video or _fondo()
    d, vistos, salida = _datos(video), set(), []
    suyos = d["piezas"].get(kind, [])
    for e in [*de_los_disenos(kind, video), *suyos]:
        if _firma(e) not in vistos:
            vistos.add(_firma(e))
            salida.append(e)
    return {"fondo": video, "estilos": salida, "generados": len(suyos), "haciendo": _haciendo(d, kind)}


def _quedan(todas, usadas, minimo=2):
    # Lo que ningún estilo ha usado: con todo a la vista, el modelo repetía la misma forma, la misma letra y siempre tinta.
    libres = [x for x in todas if x not in usadas]
    return libres if len(libres) >= minimo else list(todas)


def _esquema(kind, formas, letras, acabados=tuple(wf.ACABADOS)):
    from typing import Literal
    from pydantic import create_model, Field
    campos = {"nombre": (str, Field(max_length=28)), "en_que_se_inspira": (str, Field(max_length=90))}  # el mismo tope que en _a_pieza
    if len(formas) > 1:
        campos["forma"] = (Literal[tuple(formas.values())], ...)
    campos.update(letra=(Literal[tuple(letras)], ...), color=(Literal[tuple(COLORES)], ...), fondo=(Literal[tuple(wf.FONDOS)], ...),
                  esquinas=(Literal[tuple(wf.ESQUINAS)], ...))
    if _con_trazo(kind):
        campos["acabado"] = (Literal[tuple(acabados)], ...)
    if _con_trazo(kind) or "obra" in formas:
        campos.update({f"motivo_{p}": (Literal[("ninguno", *m)], ...) for p, m in wf.MOTIVOS.items() if (p == "emblema") == (kind == "clock")})
    return create_model("Estilos", estilos=(list[create_model("Estilo", **campos)], Field(min_length=DE_UNA, max_length=DE_UNA)))


def _frase(texto, tope):
    # Al llegar al tope el modelo corta a media palabra, y a veces se le sale una letra china.
    limpio = " ".join("".join(c for c in texto if ord(c) < 0x250 or c in "«»“”…–—").split())
    if len(texto) >= tope - 2 and not limpio.endswith((".", "!")):
        limpio = limpio.rsplit(" ", 1)[0].rstrip(" ,;:…") + "…"
    # Ni termina en una palabra que pide otra ("minimalista y").
    return re.sub(r"(?:\s(?:y|e|o|u|a|de|del|con|en|la|el|los|las|un|una|que))+(…?)$", r"\1", limpio)


def _a_pieza(e, formas):
    """De lo que contestó el modelo a lo que Moon guarda en la pieza."""
    op = {"esquinas": str(wf.ESQUINAS[e["esquinas"]])}
    if "acabado" in e:
        op["acabado"] = e["acabado"]
    forma = next((k for k, v in formas.items() if v == e.get("forma")), None)
    # Los símbolos solo se dibujan con trazo de tinta o en el reloj de la obra.
    if e.get("acabado") == "tinta" or forma == "obra":
        op.update({k: v for k, v in e.items() if k.startswith("motivo_") and v != "ninguno"})
    if forma == "obra":
        op["acabado"] = "tinta"
    return {"nombre": _frase(e["nombre"], 99), "texto": _frase(e["en_que_se_inspira"], 90), **({"style": forma} if forma is not None else {}),
            "font": e["letra"], "color": COLORES[e["color"]][0], "background": wf.FONDOS[e["fondo"]][0], "options": op}


def generar(cfg, kind, formas=None, video=None):
    """Ollama piensa TANDA estilos más para esa pieza; se guardan conforme salen."""
    video, formas = video or _fondo(), formas or {}
    if not video or _haciendo(_datos(video), kind):
        return ver(kind, video)
    try:
        _apuntar(video, kind, time.time())
        vio, _ = _mirada(cfg, video, kind)
        if not vio:
            raise RuntimeError("En esta PC no hay un modelo que vea imágenes, y sin ver el fondo no puedo pensar estilos.")
        letras = {x: wf.LETRAS[x] for x in wf._instaladas() if kind == "clock" or x not in wf.SOLO_RELOJ}
        if kind == "clock":
            for p in wf.propuestas(video)["propuestas"]:
                letras.setdefault(p["diseno"]["letra_del_reloj"], "traída para la obra de este fondo")

        def lista(d):
            return "\n".join(f"- {n}: {q}" for n, q in d.items())
        nuevos = 0
        for _ in range(2 * TANDA // DE_UNA):
            ya = ver(kind, video)["estilos"]
            usado = {k: {e.get(k) for e in ya} for k in ("style", "font")}
            quedan = {k: formas[k] for k in _quedan(formas, usado["style"], DE_UNA)}
            libres = {k: letras[k] for k in _quedan(letras, usado["font"], DE_UNA)}
            trazos = _quedan(wf.ACABADOS, {e["options"].get("acabado") for e in ya[-DE_UNA:]})
            r = wf._preguntar(cfg, (
                wf._ve(vio) + f"Diseña {DE_UNA} estilos para UNA pieza del escritorio, la que enseña {wf.SIRVE.get(kind, kind)}. La persona va a escoger "
                "uno y a combinarlo con los de otras piezas: que cada estilo salga de algo distinto de esa escena y no se parezca a los otros.\n"
                + (f"Formas de la pieza:\n{chr(10).join('- ' + v for v in quedan.values())}\nCada estilo con una forma distinta.\n" if len(quedan) > 1 else "")
                + f"Letras:\n{lista(libres)}\nColores:\n{lista({k: q for k, (_, q) in COLORES.items()})}\n"
                + f"Fondo, lo que lleva detrás:\n{lista({n: q for n, (_, q) in wf.FONDOS.items()})}\n"
                + (f"Acabado, el trazo:\n{lista({k: wf.ACABADOS[k] for k in trazos})}\nLos motivos solo se ven con «tinta»; con otro acabado pon «ninguno».\n" if _con_trazo(kind) else "")
                + ("Ya hay estos; no repitas su nombre ni la parte de la escena de la que salieron: " + "; ".join(f"{e['nombre']} ({e['texto']})" for e in ya) + ".\n" if ya else "")
                + "«nombre»: de una a tres palabras, inspirado en la escena. «en_que_se_inspira»: menos de 12 palabras."), _esquema(kind, quedan, libres, trazos))
            if not r:
                break
            vistos, nombres = {_firma(e) for e in ya}, {e["nombre"].lower() for e in ya}
            suma = []
            for e in (_a_pieza(x, quedan) for x in r["estilos"]):
                if _firma(e) not in vistos and e["nombre"].lower() not in nombres and nuevos + len(suma) < TANDA:
                    vistos.add(_firma(e))
                    nombres.add(e["nombre"].lower())
                    suma.append(e)
            _apuntar(video, kind, time.time(), lambda d, s=suma: d["piezas"].setdefault(kind, []).extend(s))
            nuevos += len(suma)
            if nuevos >= TANDA:
                break
        if not nuevos:
            raise RuntimeError("Ollama no me dio estilos nuevos. Intenta otra vez.")
    finally:
        _apuntar(video, kind, 0)
    return ver(kind, video)


# ---------------------------------------------------------------- luces
def _clave(puesto):
    base = (puesto.get("diseno") or {}).get("luces") or {}
    return hashlib.md5(json.dumps([puesto.get("fondo"), puesto.get("opcion"), base.get("partes")], sort_keys=True).encode()).hexdigest()


def mezcla(puesto=None):
    """{parte: luz} que la persona combinó sobre el diseño puesto. Va con ese diseño: con otro, sus luces salen como Moon las pensó."""
    return wf._leer(MEZCLA).get(_clave(puesto or wf.puesto()), {})


def _luz_valida(parte, luz):
    from .. import luces_diseno as ld, luces_efectos, vhub_teclado
    efectos = vhub_teclado.EFECTOS if parte == "teclado" else luces_efectos.EFECTOS
    rgb = luz.get("rgb")

    def tanto(v, palabras):  # la palabra de Moon o un número de 0 a 100 puesto a mano
        return v in palabras if isinstance(v, str) else isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100
    return (luz.get("efecto") in efectos and tanto(luz.get("velocidad"), ld.VELOCIDAD) and tanto(luz.get("brillo"), ld.BRILLO)
            and isinstance(luz.get("al_reves", False), bool) and isinstance(luz.get("solo", ""), str)
            and isinstance(rgb, list) and 1 <= len(rgb) <= 6
            and all(isinstance(c, list) and len(c) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in c) for c in rgb))


def combinar(partes):
    """Guarda la mezcla completa ({} = como el diseño)."""
    if not isinstance(partes, dict) or not all(isinstance(v, dict) and _luz_valida(k, v) for k, v in partes.items()):
        raise ValueError("Ese estilo de luces no es válido.")
    todas, clave = wf._leer(MEZCLA), _clave(wf.puesto())
    todas.pop(clave, None)
    if partes:
        todas[clave] = partes
    wf._escribir(MEZCLA, dict(list(todas.items())[-20:]))


# Los efectos que hacen solos los aparatos llegan de OpenRGB en inglés.
SOLOS = {"Static": "Quietas", "Breathing": "Respirar", "Flashing": "Parpadeo", "Double flashing": "Doble parpadeo", "Blink": "Destello",
         "Chase": "Persecución", "Chase Fade": "Persecución suave", "Lightning": "Relámpago", "Meteor": "Meteoro", "Color pulse": "Pulso de color",
         "Color wave": "Ola de color", "Marquee": "Marquesina", "Visor": "Barrido", "Stack": "Se apilan"}


def _solos(video):
    """{aparato: [[efecto, nombre]]} de los que hace sin gastar nada de la PC. Se pregunta una vez por fondo: Construir lee esto seguido."""
    from .. import luces_diseno
    d = _datos(video)
    if not d.get("solos"):
        hay = luces_diseno.esta_pc()[1]
        if not hay or not video:
            return {}
        _apuntar(video, "solos", 0, lambda x: x.update(solos=hay))
        d = {"solos": hay}
    return {a: [[n, SOLOS.get(n, n)] for n in nombres] for a, nombres in d["solos"].items()}


def ver_luces(video=None):
    from .. import luces_diseno as ld, luces_efectos, vhub_teclado
    video = video or _fondo()
    d, puesto = _datos(video), wf.puesto()
    base = ((puesto.get("diseno") or {}).get("luces") or {}).get("partes") or {}
    de_disenos = [{"nombre": p["nombre"], "partes": p["diseno"]["luces"]["partes"]} for p in wf.propuestas(video)["propuestas"]
                  if (p["diseno"].get("luces") or {}).get("partes")]
    conjuntos, mia = de_disenos + d["luces"], mezcla(puesto)
    partes = list(dict.fromkeys(p for c in [{"partes": base}, *conjuntos] for p in c["partes"]))
    return {"tipo": "luces_estilos", "fondo": video, "conjuntos": conjuntos, "generados": len(d["luces"]), "haciendo": _haciendo(d, "luces"),
            "partes": [{"id": p, "nombre": ld.NOMBRE_DE.get(p, p.replace("_", " ").capitalize())} for p in partes], "diseno": base, "mezcla": mia,
            "solos": _solos(video), "solas": ((puesto.get("diseno") or {}).get("luces") or {}).get("solas") or {},
            "efectos": {**{k: v[1] for k, v in luces_efectos.EFECTOS.items() if k != "medidor"}, **{f"teclado.{k}": v[1] for k, v in vhub_teclado.EFECTOS.items()}}}


def generar_luces(cfg, video=None):
    """Ollama piensa CONJUNTOS diseños más de luces, cada uno con otro ánimo; sirven completos o por partes."""
    from .. import luces_diseno as ld
    video = video or _fondo()
    if not video or _haciendo(_datos(video), "luces"):
        return ver_luces(video)
    try:
        _apuntar(video, "luces", time.time())
        hay, _ = ld.esta_pc()
        if not hay:
            raise RuntimeError("No encontré luces que pueda manejar. Prende el modo «Diseño de Moon» y vuelve a intentar.")
        vio, colores = _mirada(cfg, video, "luces")
        if not vio:
            raise RuntimeError("En esta PC no hay un modelo que vea imágenes, y sin ver el fondo no puedo pensar luces.")
        hechos = 0
        for animo, como in ANIMOS.items():
            v = ver_luces(video)
            partes = ld.disenar(lambda pide, esquema: wf._preguntar(cfg, pide, esquema), wf._ve(vio), f"Este diseño de luces es {como}.\n", colores, hay,
                                [c["partes"] for c in v["conjuntos"]][-6:])
            if not partes:
                break
            vez = sum(c["nombre"].startswith(animo) for c in v["conjuntos"])
            uno = {"nombre": animo + (f" {vez + 1}" if vez else ""), "partes": partes}
            _apuntar(video, "luces", time.time(), lambda d, u=uno: d["luces"].append(u))
            hechos += 1
        if not hechos:
            raise RuntimeError("Ollama no me contestó. Intenta otra vez.")
    finally:
        _apuntar(video, "luces", 0)
    return ver_luces(video)
