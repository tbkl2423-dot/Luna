"""Cómo se ve el escritorio Música: tres diseños (disco, sona, vitrina) y su personalización (2026-12-23).

Usuario: "constrúyelo como segundo estilo y conserva el disco", "el disco es un diseño, Sona otro, el que duplicamos
otro" y "tener una personalización más". El panel del engrane (Moon/apps/shell/src/modules/luna_vitrina.rs) y esta herramienta
escriben el mismo archivo, así que todo lo que hace el panel también lo hace Luna. Moon lo lee al momento, sin
reiniciar. Cada diseño guarda lo suyo:
fondo, letra, color y oscuro ("respeta el diseño y configuración de cada uno")."""
import json
import os
import re
from pathlib import Path

from . import genero, rutas

ARCHIVO = genero.NORBANNER / "luna_musica.json"
MARCA = b"musica_estilos_luna_v13"  # la misma de luna_vitrina.rs
_RS = rutas.MOON / "apps/shell/src/modules/luna_letra_estilos.rs"

ESTILOS = ("disco", "sona", "vitrina")
FONDOS = ("videos", "edits", "album")
COLORES = ("album", "fondo", "rosa", "rojo", "naranja", "verde", "azul", "morado")
# Sona lleva la letra y el video a su manera: una lista que se desliza, y el video en el lugar de la portada.
DE_SONA = {"fondo": ("videos", "album"), "letra": ("izquierda", "centro")}
CENTROS = ("letra", "portada", "albumes")
PESTANAS = ("letra", "cola")
CONTROLES = ("normales", "centrados")
ONDAS = ("viva", "quieta")
USOS = ("auto", "completo", "audio")  # cuánto gasta: según lo que hagas, siempre todo, o siempre solo audio (perfil_musica.py)
BARRAS = ("abajo", "izquierda", "derecha", "arriba", "no")  # dónde va la barra musical cuando solo suena
LUCES = ("musica", "pantalla")  # los LED en Música: los colores del diseño con las notas, o el espejo de la pantalla
# 2026-12-23, usuario: "que los controles y letras se puedan modificar en cuanto a diseño, posición, etc.": cuánto se
# mueven (en centésimas de la pantalla; + es a la derecha o abajo) y su tamaño en %.
LUGARES = {"letra_x": 0, "letra_y": 0, "letra_tam": 100, "controles_x": 0, "controles_y": 0, "controles_tam": 100}
PROPIOS = ("fondo", "letra", "color", "oscuro", *LUGARES)  # de cada diseño
# Las opciones que solo existen en un diseño.
DE = {"pestana": "sona", "controles": "sona", "onda": "sona",
      **dict.fromkeys(("fuerza", "grosor", "borde", "reloj", "lista", "centro"), "vitrina")}
NUMEROS = {"oscuro": (0, 80), "fuerza": (10, 100), "grosor": (10, 100),
           **{k: (50, 180) if k.endswith("_tam") else (-90, 90) for k in LUGARES}}
# Las piezas de Sona en el escritorio (Moon/apps/shell/src/modules/luna_motor.rs): cuánto se corre cada una, en centésimas de la pantalla.
PIEZAS = ("menu", "buscador", "pantalla", "reproductor", "cola", "sonando")
MOVER = tuple(f"{p}_{eje}" for p in PIEZAS for eje in "xy")
NUMEROS.update({"sona_opaco": (0, 100), "sona_radio": (0, 46), "sona_texto": (70, 160), **dict.fromkeys(MOVER, (-90, 90))})
INTERRUPTORES = ("borde", "reloj", "lista", "sona_menu", "sona_buscador", "sona_reproductor")
# Los mismos valores de fábrica que Ajustes::default en Rust.
_VIDEO = {"fondo": "videos", "letra": "sube", "color": "album", "oscuro": 35, **LUGARES}
BASE = {"estilo": "disco", "disco": {**_VIDEO, "fondo": "edits", "letra": "auto"}, "sona": {**_VIDEO, "letra": "izquierda"}, "vitrina": {**_VIDEO, "letra": "pez", "oscuro": 15},
        "pestana": "letra", "controles": "normales", "onda": "viva", "borde": True, "fuerza": 70, "grosor": 50,
        "reloj": True, "lista": True, "centro": "letra", "luces": "musica", "uso": "auto", "barra": "abajo",
        "sona_opaco": 82, "sona_radio": 18, "sona_texto": 100, "sona_menu": True, "sona_buscador": True, "sona_reproductor": True, "mover": {}}


def letras():
    """Las letras que se pueden elegir: auto (según el género), sube y las que dibuja Moon."""
    try:
        return ("auto", "sube", "pez", *re.findall(r'^    estilo\("([^"]+)"', _RS.read_text(encoding="utf-8"), re.M))
    except OSError:
        return ("auto", "sube", "pez")


def leer(ruta=None):
    datos = json.loads(json.dumps(BASE))
    try:
        propios = json.loads((ruta or ARCHIVO).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return datos
    for k, v in (propios if isinstance(propios, dict) else {}).items():
        if k in ESTILOS and isinstance(v, dict):
            datos[k].update({x: v[x] for x in PROPIOS if x in v})
        elif k in datos and k not in ESTILOS:
            datos[k] = v
    for k, valores in DE_SONA.items():  # lo guardado antes de que Sona tuviera lo suyo
        if datos["sona"][k] not in valores:
            datos["sona"][k] = BASE["sona"][k]
    return datos


def _guardar(datos, ruta=None):
    ruta = ruta or ARCHIVO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".luna.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ruta)


def validar(args):
    if not isinstance(args, dict) or not args:
        return "estilo_musica necesita al menos un cambio."
    opciones = {"estilo": ESTILOS, "fondo": FONDOS, "color": COLORES, "pestana": PESTANAS, "centro": CENTROS, "controles": CONTROLES, "onda": ONDAS, "luces": LUCES, "uso": USOS, "barra": BARRAS,
                "letra": letras()}
    estilo = args.get("estilo") or leer()["estilo"]
    if estilo == "sona":
        opciones.update(DE_SONA)
    for k, v in args.items():
        if k in opciones:
            if v not in opciones[k]:
                return f"{k} debe ser uno de: {', '.join(opciones[k])}."
        elif k in NUMEROS:
            lo, hi = NUMEROS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                return f"{k} debe ser un número entero de {lo} a {hi}."
        elif k in INTERRUPTORES:
            if not isinstance(v, bool):
                return f"{k} debe ser true o false."
        else:
            return f"estilo_musica no conoce {k!r}. Hay: {', '.join((*opciones, *NUMEROS, *INTERRUPTORES))}."
    if ajenas := [k for k in args if DE.get(k, estilo) != estilo]:
        return f"{', '.join(ajenas)} es de {DE[ajenas[0]]}, no de {estilo}: agrega estilo={DE[ajenas[0]]} si es ese el que quiere."
    if estilo == "disco" and set(LUGARES) & set(args):
        return "En el disco la letra y los controles van sobre el vinilo; moverlos y cambiar su tamaño es de sona y vitrina."
    if estilo == "disco" and {"color", "oscuro"} & set(args):
        return "El disco toma siempre los colores del álbum; color y oscuro son de sona y vitrina."
    if args.get("letra") in ("sube", "pez") and estilo == "disco":
        return "Las letras «sube» y «pez» son de vitrina; el disco no tiene lugar para ellas."
    return None


def con_cambios(datos, args):
    nuevos = json.loads(json.dumps(datos))
    nuevos.update({k: v for k, v in args.items() if k not in PROPIOS and k not in MOVER})
    if corridas := {k: v for k, v in args.items() if k in MOVER}:
        antes = nuevos["mover"] if isinstance(nuevos.get("mover"), dict) else {}
        nuevos["mover"] = {k: v for k, v in {**antes, **corridas}.items() if v}
    if nuevos["estilo"] not in ESTILOS:
        nuevos["estilo"] = BASE["estilo"]
    nuevos[nuevos["estilo"]].update({k: args[k] for k in PROPIOS if k in args})
    return nuevos


def resumen(datos=None):
    d = datos or leer()
    p = d.get(d["estilo"], BASE["disco"])
    return f"diseño {d['estilo']}, fondo {p['fondo']}, letra {p['letra']}, color {p['color']}, oscuro {p['oscuro']}"


def soportado(exe=None):
    from .herramientas import norbanner
    try:
        return MARCA in (exe or norbanner.EXE).read_bytes()
    except OSError:
        return False


def ejecutar(**args):
    """(texto, lo que había). Los ajustes se guardan solo si este Moon ya los sabe dibujar."""
    if not soportado():
        raise RuntimeError("Este Moon todavía no trae los diseños de Música. Primero actualizar_norbanner con version actual.")
    antes = leer()
    nuevos = con_cambios(antes, args)
    _guardar(nuevos)
    return f"Música: {resumen(nuevos)}. Se ve al momento en el escritorio Música.", antes


def deshacer(previo):
    _guardar(previo)
    return f"Música volvió a: {resumen(previo)}."
