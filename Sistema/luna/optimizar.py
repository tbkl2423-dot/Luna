"""`luna optimizar`: deja Windows lo mejor posible para JUGAR y HACER STREAMS, estilo AtlasOS pero sin bajar la seguridad.

1. La IA revisa lo instalado, los sensores y la memoria, y elige ajustes del catálogo cerrado
   (config windows.ajustes_juego). Salida con esquema: no puede inventar ajustes.
2. Te los muestra; con tu "s" se aplican en UN permiso de administrador: punto de restauración, ajustes (con su valor
   anterior en el historial: `deshaz ...` los revierte) y la tarea Optimizar.
3. Tarea Optimizar (al iniciar sesión, sin IA): si Windows deshizo alguno (p. ej. una actualización), lo vuelve a
   poner y lo anota en optimizar.json; el informe diario te lo dice. Su script va DENTRO de la tarea (como SMART),
   no en un archivo editable: no queda una puerta para correr código cualquiera como administrador.
4. Luego ofrece quitar programas que sobran y los restos de programas desinstalados (limpieza.py), con tu aprobación.
"""
import json
from datetime import date
from typing import Literal

from pydantic import Field, create_model

from . import herramientas, limpieza, memoria, nucleo, sensores
from .herramientas.optimizacion import archivo_estado
from .herramientas.sistema import bitacora
from .consola import entrada  # input() que no truena sin terminal


def elegir(cfg, progs, equipo=""):
    cat = cfg["windows"]["ajustes_juego"]["catalogo"]
    Eleccion = create_model("Eleccion",
                            motivo=(str, Field(min_length=60, max_length=900, description="por qué estos ajustes para esta PC")),
                            ajustes=(list[Literal[tuple(cat)]], Field(min_length=1)))
    instalados = ", ".join(p["nombre"] for p in progs)[:1800]
    recuerdos = memoria.contexto("juegos stream optimizar windows ajustes", cfg)[:600]
    prompt = ("Eres el optimizador de Luna. Objetivo: que este Windows quede lo mejor posible para JUGAR y HACER "
              "STREAMS, como AtlasOS pero sin bajar la seguridad (Defender, UAC, updates y mitigaciones NO se tocan).\n"
              f"Programas instalados (revísalos: p. ej. si hay OBS, Discord, WhatsApp o apps que avisan de mensajes):\n{instalados}"
              + (f"\nEquipo (escaneado por Luna; elige de acuerdo a ESTE hardware): {equipo}\n" if equipo else "")
              + f"{sensores.bloque_ia(cfg)}\n"
              + (f"\nLo que sabes del usuario (memoria):\n{recuerdos}\n" if recuerdos else "")
              + "\nAjustes disponibles (elige SOLO de aquí, los que convengan a ESTA PC):\n"
              + "\n".join(f"- {i}: {a['descripcion']}" for i, a in cat.items())
              + "\n\nEn motivo explica en 3-5 frases por qué eliges y por qué dejas fuera cada uno que no elegiste. Español."
              # 2026-12-20: dejaba fuera ajustes "por preferencia personal del usuario" que nadie había dado.
              "\nNo inventes gustos ni preferencias del usuario: solo cuentan los que vienen en la memoria de arriba.")
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    try:
        return nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Eleccion, temperatura=0.2)
    finally:
        nucleo.descargar_de_vram(cfg, modelo)


def aplicar(cfg, ids, motivo):
    """La herramienta ajustes_juego: un solo UAC (punto de restauración + ajustes + tarea Optimizar), historial y bitácora."""
    texto = herramientas.ejecutar(cfg, {}, {"herramienta": "ajustes_juego", "args": {"ajustes": ids}}, origen="optimizar")
    cfg["windows"]["optimizar_inicio"] = {"ajustes": ids, "motivo": motivo, "fecha": date.today().isoformat()}
    nucleo.guardar_config(cfg)
    return texto


def novedades(cfg, desde):
    """Para el informe: qué volvió a poner la tarea desde `desde` (ISO), y qué no se dejó. "" si nada."""
    f = archivo_estado(cfg)
    if not f.exists():
        return ""
    d = json.loads(f.read_text(encoding="utf-8-sig"))
    if d.get("fecha", "") < desde[:19]:
        return ""
    partes = []
    if d.get("reaplicados"):
        partes.append("Windows había deshecho ajustes de juego; la tarea Optimizar los volvió a poner: " + "; ".join(d["reaplicados"]))
    if d.get("no_quedaron"):
        partes.append("Windows no dejó poner estos ajustes: " + "; ".join(d["no_quedaron"]))
    return ". ".join(partes)


def correr(cfg, preguntar=entrada):
    print("  [optimizar] revisando lo instalado...")
    progs = limpieza.programas()
    print(f"  [optimizar] {len(progs)} programas; la IA elige los ajustes (~1 min)...")
    from . import equipo, metricas
    ficha = metricas._equipo()
    e = elegir(cfg, progs, equipo=equipo.resumen(ficha) if ficha else "")
    cat = cfg["windows"]["ajustes_juego"]["catalogo"]
    e.ajustes = equipo.segun_componentes(ficha, e.ajustes, cat)  # los componentes mandan sobre lo que eligió el modelo
    print(f"\nPlan para jugar y hacer stream:\n{e.motivo}\n")
    for i in e.ajustes:
        print(f"  - {i}: {cat[i]['descripcion']}")
    print("\nNo se tocan (seguridad): " + cfg["windows"]["ajustes_juego"]["excluidos_por_seguridad"])
    # El resumen final se escribe con ESTO: antes decía "optimicé los ajustes" aunque el usuario dijo que no.
    estado_ajustes = "NO se aplicaron (el usuario dijo que no)"
    if preguntar("\n¿Aplicar y mantenerlos en cada inicio de Windows? Pide admin una vez (s/N): ").strip().lower() == "s":
        try:
            estado_ajustes = aplicar(cfg, list(e.ajustes), e.motivo).strip() or "Sin resultado de los ajustes."
            print(estado_ajustes)
        except PermissionError as ex:
            bitacora("ajustes_juego", "cancelado", {"ajustes": list(e.ajustes)}, None, str(ex), origen="optimizar")
            print(str(ex))
            estado_ajustes = "NO se aplicaron (se canceló el permiso de administrador)"
    else:
        bitacora("ajustes_juego", "cancelado", {"ajustes": list(e.ajustes)}, None, "", origen="optimizar")
        print("No apliqué los ajustes.")
    # La IA revisa TODO sola (el usuario: "todo eso de optimizar lo debe hacer la IA"); solo pregunta para APLICAR.
    from . import inicio, procesos
    pasos = [("Lo que arranca solo con Windows", lambda: inicio.correr(cfg, preguntar)),
             ("Procesos de fondo al jugar/stream", lambda: procesos.correr(cfg, preguntar)),
             ("Programas que no usas", lambda: limpieza.limpiar_programas(cfg, preguntar)),
             ("Archivos de programas que ya no existen", lambda: limpieza.limpiar_restos(cfg, preguntar))]
    hecho = [f"Ajustes de juego propuestos ({', '.join(e.ajustes)}): {estado_ajustes}"]
    for titulo, paso in pasos:
        print(f"\n===== {titulo} =====")
        try:
            r = paso()
        except Exception as ex:  # un paso que falla no corta los demás
            r = f"falló: {type(ex).__name__}: {ex}"
        print(r)
        hecho.append(f"{titulo}: {str(r).strip()}")
    return "\n" + resumen(cfg, hecho)


def limpiar(cfg, todo=False, preguntar=entrada):
    """'limpia (todo)': solo programas que no usas (con sus archivos) y restos de programas desinstalados.
    Con todo=True el usuario ya aprobó en su petición: la IA responde sí a lo que ELLA decidió (las reglas del código,
    lo protegido y lo que el usuario conserva siguen fuera; los restos van a la Papelera)."""
    if todo:
        def preguntar(texto):
            r = "t" if "t = todas" in texto else "s"
            print(f"{texto}{r}  (aprobado: pediste limpiar todo)")
            return r
    hecho = []
    for titulo, paso in (("Programas que no usas", lambda: limpieza.limpiar_programas(cfg, preguntar)),
                         ("Archivos de programas que ya no existen", lambda: limpieza.limpiar_restos(cfg, preguntar))):
        print(f"\n===== {titulo} =====")
        try:
            r = paso()
        except Exception as ex:
            r = f"falló: {type(ex).__name__}: {ex}"
        print(r)
        hecho.append(f"{titulo}: {str(r).strip()}")
    return "\n" + resumen(cfg, hecho)


def resumen(cfg, hecho):
    """Presenta los resultados registrados por cada paso de la optimización."""
    encabezado = "Resultado de la revisión de Windows"
    return "\n\n".join([encabezado, *hecho])
