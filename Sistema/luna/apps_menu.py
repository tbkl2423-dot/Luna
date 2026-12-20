"""Menú de aplicaciones por categoría para el widget luna_apps (2026-12-16, usuario: "agrega un menú de las
aplicaciones separado por juegos, internet, redes, etc.").

Toma los accesos directos del menú Inicio (del usuario y de todos) y del Escritorio. Los juegos de Steam/Epic se
reconocen por su enlace (código); lo demás lo clasifica la IA una sola vez por app (se guarda en
apps_categorias.json, y si el usuario mueve una app, eso manda). Lo nuevo se clasifica solo cada hora (vigía).
"""
import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .herramientas.sistema import CARPETA

CATEGORIAS = ("Juegos", "Internet", "Redes", "Música y video", "Streaming", "Trabajo", "Herramientas", "Sistema")
Categoria = Literal["Juegos", "Internet", "Redes", "Música y video", "Streaming", "Trabajo", "Herramientas",
                    "Sistema"]
GUARDADAS = CARPETA / "apps_categorias.json"
SOBRA = re.compile(r"uninstall|desinstal|readme|read me|léame|leame|help|ayuda|manual|documentation|documentaci|"
                   r"website|sitio web|release notes|license|licencia|changelog|support|soporte|\bweb\b|faq|"
                   r"acerca de|about |comprobar actualizaciones|check for updates|configurar java|visite|"
                   r"module docs|install additional|edit .* config|\(x86\)|odbc|command prompt for vs|"
                   r"tools command prompt|developer (powershell|command)|app cert kit|application verifier|"
                   r"sample .*apps|debuggable package|^run$|^idle \(", re.I)
# Carpetas del menú Inicio que son de administración o accesibilidad: no van al menú del escritorio.
SALTAR_CARPETAS = {"administrative tools", "windows tools", "accessibility", "windows kits", "visual studio tools",
                   "system tools", "windows administrative tools", "maintenance"}


class Item(BaseModel):
    n: int
    categoria: Categoria


class Clasificacion(BaseModel):
    items: list[Item]


def _menu_inicio():
    raices = [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
              Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs"]
    try:
        from .ordenar import carpetas
        esc = carpetas().get("escritorio")
        if esc:
            raices.append(esc)
    except Exception:  # noqa: BLE001
        pass
    raices.append(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop")
    return raices


def accesos(raices=None):
    """[{nombre, id}] únicos por nombre (id = ruta del acceso directo; Norbanner saca de ahí el ícono y lo abre)."""
    vistos, lista = set(), []
    for raiz in raices if raices is not None else _menu_inicio():
        if not Path(raiz).is_dir():
            continue
        for f in sorted(Path(raiz).rglob("*")):
            if f.suffix.lower() not in (".lnk", ".url") or SOBRA.search(f.stem):
                continue
            if any(p.lower() in SALTAR_CARPETAS for p in f.relative_to(raiz).parts[:-1]):
                continue
            clave = f.stem.strip().lower()
            if clave in vistos:
                continue
            vistos.add(clave)
            lista.append({"nombre": f.stem.strip(), "id": str(f)})
    return lista


def regla(app):
    """Categoría segura por código (sin IA), o None."""
    ruta = app["id"]
    if ruta.lower().endswith(".url"):
        try:
            texto = Path(ruta).read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            texto = ""
        if any(x in texto for x in ("steam://rungameid", "com.epicgames.launcher://apps", "roblox", "uplay://",
                                     "battlenet://", "origin2://")):
            return "Juegos"
    return None


def _leer():
    try:
        return json.loads(GUARDADAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def clasificar(cfg, apps, preguntar=None, lote=30):
    """{nombre: categoría} para las que no se conocían. La IA solo elige de CATEGORIAS."""
    from . import nucleo
    if not apps:
        return {}
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    preguntar = preguntar or (lambda p: nucleo.chat_json(cfg, modelo, [{"role": "user", "content": p}],
                                                         Clasificacion, temperatura=0))
    r = {}
    try:
        for ini in range(0, len(apps), lote):
            parte = apps[ini:ini + lote]
            lista = "\n".join(f"{i}. {a['nombre']}" for i, a in enumerate(parte))
            prompt = ("Clasifica cada aplicación de Windows en UNA categoría: Juegos (juegos y sus launchers: Steam, "
                      "Epic, Roblox, Minecraft), Internet (navegadores, descargas, VPN), Redes (redes sociales y chat: "
                      "Discord, WhatsApp, Telegram, Instagram), Música y video (Spotify, reproductores, editores de "
                      "video y audio), Streaming (OBS, Streamlabs, capturadoras, micrófono para stream), Trabajo "
                      "(Office, PDF, notas, programación, escuela), Herramientas (utilidades, drivers y paneles de "
                      "hardware, compresores, monitores de temperatura), Sistema (lo de Windows: Configuración, "
                      "Panel de control, consola).\n\n" + lista + "\n\nUn item por número.")
            res = preguntar(prompt)
            for it in res.items:
                if 0 <= it.n < len(parte):
                    r[parte[it.n]["nombre"]] = it.categoria
    finally:
        try:
            nucleo.descargar_de_vram(cfg, modelo)
        except Exception:  # noqa: BLE001
            pass
    return r


def menu(cfg, preguntar=None, raices=None):
    """{categorias: [{nombre, apps}]} (solo las que tienen apps, en el orden de CATEGORIAS)."""
    apps = accesos(raices)
    conocidas = _leer()
    nuevas = []
    for a in apps:
        if a["nombre"] not in conocidas:
            cat = regla(a)
            if cat:
                conocidas[a["nombre"]] = cat
            else:
                nuevas.append(a)
    if nuevas:
        conocidas.update(clasificar(cfg, nuevas, preguntar))
        GUARDADAS.parent.mkdir(parents=True, exist_ok=True)
        GUARDADAS.write_text(json.dumps(conocidas, ensure_ascii=False, indent=1), encoding="utf-8")
    grupos = {c: [] for c in CATEGORIAS}
    for a in apps:
        grupos.setdefault(conocidas.get(a["nombre"], "Herramientas"), []).append(a)
    return {"categorias": [{"nombre": c, "apps": sorted(g, key=lambda x: x["nombre"].lower())}
                           for c, g in grupos.items() if g]}


def mover(nombre, categoria):
    """El usuario manda: deja `nombre` en `categoria` (lo usa la herramienta de Luna)."""
    if categoria not in CATEGORIAS:
        raise ValueError(f"categoría debe ser una de {list(CATEGORIAS)}")
    c = _leer()
    c[nombre] = categoria
    GUARDADAS.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")


def escribir(cfg, preguntar=None):
    from . import widgets_datos
    m = menu(cfg, preguntar)
    m["accion"] = widgets_datos.accion()
    return widgets_datos.escribir("luna_apps.json", m)
