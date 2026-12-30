"""Los gráficos de Minecraft Java y Roblox los decide Ollama con lo que pides y lo medido (2026-12-29, usuario: "esto lo debe
hacer Ollama, no un Py").

Antes eran perfiles con valores fijos, pensados para una sola PC. El código solo mide (equipo, pantalla, FPS), da los rangos que
acepta el juego, revisa que la decisión no vaya al revés de lo pedido, respalda, escribe con el juego cerrado y comprueba."""
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, create_model

# clave del archivo: (nombre, qué hace, tipo, valor -> peso; a más peso, mejor se ve y menos FPS da)
MINECRAFT = {
    "renderDistance": ("distancia de dibujado en chunks", "lo que más FPS cuesta; ver más lejos", (4, 32)),
    "simulationDistance": ("distancia de simulación en chunks", "criaturas y máquinas activas; carga el procesador", (5, 20)),
    "entityDistanceScaling": ("distancia a la que se ven criaturas y jugadores", "1.0 es lo normal; para competir no menos", ("0.5", "0.75", "1.0", "1.25", "1.5", "2.0")),
    "particles": ("partículas", "humo, golpes, lluvia", ("mínimas", "menos", "todas")),
    "biomeBlendRadius": ("mezcla de colores entre biomas", "solo adorno; carga el procesador", ("0", "2", "5", "7")),
    "renderClouds": ("nubes", "adorno", ("apagadas", "rápidas", "bonitas")),
    "entityShadows": ("sombras de criaturas", "adorno barato", ("no", "sí")),
}
ESCRITO = {
    "particles": {"mínimas": "2", "menos": "1", "todas": "0"},
    "renderClouds": {"apagadas": '"false"', "rápidas": '"fast"', "bonitas": '"true"'},
    "entityShadows": {"no": "false", "sí": "true"},
}
OBJETIVOS = {
    "mas_fps": "va lento, se traba o quiere más FPS",
    "competir": "jugar en serio contra otros: FPS altos y ver bien al rival",
    "equilibrio": "las dos cosas a la vez: que se vea bien Y que no se trabe",
    "verse_bien": "que se vea lo más bonito posible",
}


def _opciones(cfg):
    from . import cerebro
    return {**{k: v for k, v in cerebro._opciones(cfg).items() if k != "temperature"}, "num_predict": 420}


def _preguntar(cfg, texto, esquema):
    from . import cerebro, nucleo
    return nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "user", "content": texto}], esquema, options=_opciones(cfg))


def objetivo(cfg, pedido):
    O = create_model("Objetivo", __base__=BaseModel, objetivo=(Literal[tuple(OBJETIVOS)], ...))
    return _preguntar(cfg, "Objetivos:\n" + "\n".join(f"- {k}: {v}" for k, v in OBJETIVOS.items())
                      + f"\n\nEl usuario escribió sobre un juego: «{pedido}»\n¿Qué objetivo tiene?", O).objetivo


def fps_medidos(cfg, juego):
    """Los FPS de la última medición de ese juego, o None. Nunca se estiman."""
    import sqlite3
    from . import sensores
    try:
        with sqlite3.connect(f"file:{sensores.carpeta(cfg) / 'sensores.db'}?mode=ro", uri=True) as con:
            fila = con.execute("SELECT AVG(fps), AVG(fps_1pc_bajo) FROM (SELECT * FROM registro_fps WHERE juego LIKE ? "
                               "ORDER BY fecha DESC LIMIT 20)", (f"%{juego}%",)).fetchone()
        if fila and fila[0]:
            return f"{fila[0]:.0f} FPS de promedio, {fila[1]:.0f} en lo peor"
    except (sqlite3.Error, KeyError, OSError):
        pass
    try:
        informes = json.loads((sensores.carpeta(cfg) / "monitoreo-juegos.json").read_text(encoding="utf-8")).get("informes") or {}
    except (OSError, ValueError, KeyError):
        return None
    for nombre, i in informes.items():
        if juego in nombre.lower() and (m := re.search(r"([\d.]+) FPS de promedio; 1 % bajo de ([\d.]+)", i.get("texto", ""))):
            return f"{m[1]} FPS de promedio, {m[2]} en lo peor"
    return None


def _contexto(cfg, juego):
    from . import equipo, metricas, optimizar_juego
    try:
        pc = equipo.resumen(metricas._equipo())
    except Exception:  # noqa: BLE001 - sin el dato se decide con lo demás, no se inventa
        pc = "no se pudo leer"
    try:
        hz = optimizar_juego.hz_pantalla()
    except Exception:  # noqa: BLE001
        hz = None
    medido = fps_medidos(cfg, juego)
    return hz, (f"PC: {pc}\nPantalla: {f'{hz} Hz' if hz else 'no se pudo leer'}\n"
                f"Medido en esta PC: {medido or 'todavía no hay FPS medidos de este juego'}")


def _peso(clave, valor):
    rango = MINECRAFT[clave][2]
    return rango.index(str(valor)) if isinstance(rango[0], str) else int(valor)


def _al_reves(meta, antes, despues):
    """Cambios que van contra lo pedido: para dar FPS nada puede quedar más pesado; para verse bien, nada más ligero."""
    signo = {"mas_fps": 1, "competir": 1, "verse_bien": -1}.get(meta)
    if not signo:
        return []
    return [k for k, v in despues.items() if k in antes and (_peso(k, v) - _peso(k, antes[k])) * signo > 0
            and not (meta == "competir" and k == "entityDistanceScaling")]  # ver antes al rival ayuda aunque cueste


def _de_archivo(actual):
    """Lo que hay en options.txt, con los nombres que ve el modelo. Un valor que no conozco se deja fuera."""
    salida = {}
    for k, (_, _, rango) in MINECRAFT.items():
        if k not in actual:
            continue
        crudo = actual[k]
        if k in ESCRITO:
            v = next((n for n, x in ESCRITO[k].items() if x == crudo), None)
        elif isinstance(rango[0], str):
            v = min(rango, key=lambda x: abs(float(x) - float(crudo)))
        else:
            v = int(float(crudo))
        if v is not None:
            salida[k] = v
    return salida


def decidir_minecraft(cfg, pedido, actual):
    """(objetivo, {clave: valor}, por qué) o ValueError si el modelo no logra una decisión coherente."""
    ahora = _de_archivo(actual)
    if not ahora:
        raise ValueError("no reconozco los ajustes de esta versión de Minecraft")
    meta = objetivo(cfg, pedido)
    _, contexto = _contexto(cfg, "minecraft")
    campos = {}
    for k in ahora:
        rango = MINECRAFT[k][2]
        campos[k] = (Literal[rango], ...) if isinstance(rango[0], str) else (int, Field(ge=rango[0], le=rango[1]))
    D = create_model("Graficos", __base__=BaseModel, **campos, por_que=(str, Field(min_length=10, max_length=220)))
    texto = (f"Decide los gráficos de Minecraft Java para esta PC.\n{contexto}\nEl usuario pidió: «{pedido}» "
             f"({OBJETIVOS[meta]}).\n\nAjustes, del más ligero al más pesado, y cómo están ahora:\n"
             + "\n".join(f"- {k}: {MINECRAFT[k][0]} ({MINECRAFT[k][1]}). "
                         + (f"De {MINECRAFT[k][2][0]} a {MINECRAFT[k][2][1]}" if not isinstance(MINECRAFT[k][2][0], str)
                            else " < ".join(MINECRAFT[k][2])) + f". Ahora: {v}" for k, v in ahora.items())
             + "\n\nPara ganar FPS baja sobre todo lo que más cuesta. Para que se vea bien, sube, pero sin pasar de lo que esta PC "
               "aguanta según lo medido. por_que: una frase en español sencillo, sin cifras inventadas.")
    aviso = ""
    for _ in range(3):
        d = _preguntar(cfg, texto + aviso, D).model_dump()
        por_que = d.pop("por_que")
        if not (malos := _al_reves(meta, ahora, d)):
            return meta, d, por_que
        aviso = ("\n\nTu respuesta anterior iba al revés de lo pedido en: "
                 + ", ".join(f"{k} (pusiste {d[k]}, ahora está en {ahora[k]})" for k in malos) + ". Corrígelo.")
    raise ValueError("Ollama se contradijo tres veces con lo que pediste")


def _tope(cfg, hz, meta, actual, maximo):
    """El tope de FPS de Roblox lo escoge el modelo; el código solo le dice qué pasa con cada uno."""
    ahora = int(actual.get("FramerateCap") or 0)
    opciones = {}
    for n in sorted({30, 60, 120, maximo, *([hz] if hz and hz <= maximo else []), *([ahora] if 30 <= ahora <= maximo else [])}):
        que = "casi sin calentar, se nota trabado" if n < 60 else "fluido normal, gasta poco"
        if hz and n == hz:
            que = "lo más fluido que esta pantalla puede mostrar"
        elif hz and n > hz:
            que = "la pantalla no muestra más, pero responde un poco antes al competir; calienta más"
        elif n > 60:
            que = "muy fluido" + (", sin llegar a lo que da la pantalla" if hz and n < hz else "")
        opciones[str(n)] = que + (" (el de ahora)" if n == ahora else "")
    T = create_model("Tope", __base__=BaseModel, tope=(Literal[tuple(opciones)], ...))
    return int(_preguntar(cfg, "Topes de FPS de un juego (el juego nunca pasa de ese número):\n"
                          + "\n".join(f"- {k}: {v}" for k, v in opciones.items())
                          + f"\n\nEl usuario quiere: {OBJETIVOS[meta]}.\n¿Qué tope le conviene?", T).tope)


def _texto_plan(juego, cambios, por_que):
    return f"{juego}: " + "; ".join(f"{n}: de {a} a {b}" for n, a, b in cambios) + f". Por qué: {por_que}"


def _permiso(que, args, confirmar):
    print(f"\nPlan: {que}\n\n[1/1] {que}\n  Argumentos: {json.dumps(args, ensure_ascii=False)}\n"
          "  Cómo revertir: queda un respaldo del archivo de ajustes junto al original")
    return confirmar()


# La decisión que ya se enseñó: el «sí» aplica ESA, no una nueva (el modelo puede contestar distinto la segunda vez).
_mostrado = {}


def decidida(cual, pedido, estado, pensar):
    import time
    clave = (cual, pedido, json.dumps(estado, sort_keys=True))
    if (m := _mostrado.get(cual)) and m[0] == clave and time.monotonic() - m[1] < 1800:
        return m[2]
    d = pensar()
    _mostrado[cual] = (clave, time.monotonic(), d)
    return d


def _minecraft(pedido, cfg, confirmar):
    from . import optimizar_minecraft as m
    if not m.OPCIONES.exists():
        return "No encontré Minecraft Java en esta PC (no existe su archivo options.txt). No cambié nada."
    if m.proceso_minecraft():
        return "Minecraft está abierto y guarda sus ajustes al cerrar. Ciérralo y pídemelo otra vez."
    actual = m.leer()
    meta, valores, por_que = decidida("minecraft", pedido, actual, lambda: decidir_minecraft(cfg, pedido, actual))
    antes = _de_archivo(actual)
    escribir = {k: ESCRITO.get(k, {}).get(v, str(v)) for k, v in valores.items() if v != antes[k]}
    nombres = [(MINECRAFT[k][0], antes[k], valores[k]) for k in escribir]
    if not escribir:
        return "Revisé los gráficos de Minecraft y para eso ya están bien: no cambio nada."
    # El preajuste Rápido/Bonito de Minecraft reemplaza estos valores al cargar; en «custom» los respeta.
    if "graphicsPreset" in actual:
        escribir["graphicsPreset"] = '"custom"'
    if not _permiso(_texto_plan("Minecraft Java", nombres, por_que), escribir, confirmar):
        return "Cancelado: no cambié nada."
    respaldo = m.aplicar_valores(escribir, "ia")
    return (f"Listo, Minecraft quedó así: {'; '.join(f'{n}: {b}' for n, _, b in nombres)}. {por_que}\n"
            f"Respaldo: {respaldo}\nPara saber si mejoró, juega y pide «mide minecraft».")


def decidir_roblox(cfg, pedido, actual):
    from . import optimizar_roblox as r
    meta = objetivo(cfg, pedido)
    hz, contexto = _contexto(cfg, "roblox")
    ahora = int(actual.get("SavedQualityLevel") or 0)
    D = create_model("GraficosRoblox", __base__=BaseModel, calidad=(int, Field(ge=1, le=10)),
                     por_que=(str, Field(min_length=10, max_length=220)))
    texto = (f"Decide para esta PC la calidad gráfica de Roblox, de 1 (lo más ligero) a 10 (lo más bonito).\n{contexto}\n"
             f"Ahora: calidad {ahora or 'automática'}, tope {actual.get('FramerateCap')}\nEl usuario pidió: «{pedido}» ({OBJETIVOS[meta]}).\n"
             "Bajar la calidad da FPS; subirla se ve mejor. por_que: una frase en español sencillo, sin cifras inventadas.")
    aviso = ""
    for _ in range(3):
        d = _preguntar(cfg, texto + aviso, D)
        mal = ahora and ((meta in ("mas_fps", "competir") and d.calidad > ahora) or (meta == "verse_bien" and d.calidad < ahora))
        if not mal:
            return meta, {"SavedQualityLevel": d.calidad, "GraphicsQualityLevel": d.calidad, "FramerateCap": _tope(cfg, hz, meta, actual, r.TOPE_MAX)}, d.por_que
        aviso = f"\n\nPusiste {d.calidad} y ahora está en {ahora}: va al revés de lo pedido. Corrígelo."
    raise ValueError("Ollama se contradijo tres veces con lo que pediste")


def _roblox(pedido, cfg, confirmar):
    from . import optimizar_roblox as r
    if not r.XML.exists():
        return "No encontré Roblox en esta PC. Ábrelo una vez para que cree sus ajustes. No cambié nada."
    if r.abierto():
        return "Roblox está abierto y guarda sus ajustes al salir. Ciérralo y pídemelo otra vez."
    actual = r.leer()
    meta, valores, por_que = decidida("roblox", pedido, actual, lambda: decidir_roblox(cfg, pedido, actual))
    nombres = {"SavedQualityLevel": "calidad gráfica (de 10)", "FramerateCap": "tope de FPS"}
    cambios = [(n, actual.get(k), valores[k]) for k, n in nombres.items() if str(actual.get(k)) != str(valores[k])]
    if not cambios:
        return "Revisé los gráficos de Roblox y para eso ya están bien: no cambio nada."
    if not _permiso(_texto_plan("Roblox", cambios, por_que), valores, confirmar):
        return "Cancelado: no cambié nada."
    respaldo, bien = r.aplicar(valores)
    if not bien:
        return f"Roblox no conservó los ajustes. El archivo anterior está en {respaldo}."
    return f"Listo, Roblox quedó así: {'; '.join(f'{n}: {b}' for n, _, b in cambios)}. {por_que}\nRespaldo: {respaldo}"


def ajustar(cual, pedido, cfg, confirmar):
    try:
        return {"minecraft": _minecraft, "roblox": _roblox}[cual](pedido, cfg, confirmar)
    except (OSError, RuntimeError, ValueError, KeyError) as e:
        return f"No pude ajustar {cual.title()}: {e}. No cambié nada."
