"""La calidad del directo y de la grabación la decide Ollama con lo medido en ESTA PC (2026-12-29, usuario: "esto lo debe hacer
Ollama, no un Py").

Antes salía de una lista hecha para una sola PC. El código solo mide y pone el tope físico (lo que da la subida, lo que admite la
plataforma, los códecs que tiene la tarjeta). Si el modelo no contesta, no se cambia nada."""
from typing import Literal

from pydantic import BaseModel, Field, create_model

from . import obs

BIEN, JUSTO = 0.065, 0.045  # bits por píxel en H.264: abajo de JUSTO el movimiento se ve en cuadritos


def _peor(lista, clave):
    return max(((x["perdidos"].get(clave) or 0) for x in lista), default=0)


def limites(d, lista):
    """Hasta dónde se puede, con sus razones. maximo_kbps = None: no hay subida medida ni directos que la prueben."""
    from .obs_escaneo import UMBRAL_PCT
    recientes, notas = lista[-3:], []
    red, cod, ren = (round(_peor(recientes, k), 1) for k in ("red_pct", "codificacion_pct", "render_pct"))
    gpu = max(((x["uso"] or {}).get("gpu_prom") or 0 for x in recientes), default=0)
    probado = max((x["bitrate"] or 0 for x in recientes if (x["perdidos"].get("red_pct") or 0) <= 0.5), default=0)
    maximo = None
    if d["subida_mbps"]:
        latencia = d["latencia"]
        inestable = (latencia.get("perdida_pct") or 0) > 0 or (latencia.get("jitter_ms") or 0) > 15
        margen = min(0.65 if d["red"] == "cable" else 0.50, 0.45 if inestable else 1)
        maximo = d["subida_mbps"] * 1000 * margen - 160
        notas.append(f"subida medida: {d['subida_mbps']} Mbps por {d['red']}" + (", inestable ahora" if inestable else ""))
    elif probado:
        notas.append("no hay subida medida; vale lo probado en tus directos")
    if probado:
        notas.append(f"{probado} kbps ya salieron sin pérdidas de red")
        maximo = maximo if maximo is not None else probado
    if red > UMBRAL_PCT and maximo is not None:
        usado = min((x["bitrate"] for x in recientes if x["bitrate"] and (x["perdidos"].get("red_pct") or 0) > UMBRAL_PCT), default=maximo)
        maximo = min(maximo, usado * 0.8)
        notas.append(f"en un directo se perdió {red} % por la red a {usado} kbps")
    if maximo is not None:
        maximo = int(min(maximo, obs.TOPE_PLATAFORMA.get(d["plataforma"], 6000)) // 100 * 100)
    corta = cod > UMBRAL_PCT or ren > UMBRAL_PCT or gpu > 90
    if recientes:
        notas.append(f"últimos {len(recientes)} directos: codificación perdida {cod} %, dibujado perdido {ren} %, GPU {gpu} %"
                     + (" (la PC se quedó corta)" if corta else ""))
    return {"maximo_kbps": maximo if maximo and maximo >= 1500 else None, "corta": corta, "notas": notas,
            "anterior": next(((x["resolucion"], int(x["fps"] or 0)) for x in reversed(recientes) if x.get("resolucion")), None)}


def _combinaciones(d, lim):
    """Cada tamaño y FPS que caben en el monitor, con sus datos. Aquí no se quita ni se escoge ninguna: eso es del modelo."""
    salida = {}
    antes = lim["anterior"]
    carga_antes = antes and int(antes[0].split("x")[0]) * int(antes[0].split("x")[1]) * antes[1]
    for nombre, (ancho, alto) in obs.RESOLUCIONES.items():
        if ancho > d["ancho"]:
            continue
        for fps in (60, 30):
            carga = ancho * alto * fps
            bpp = lim["maximo_kbps"] * 1000 / carga
            datos = ["imagen limpia" if bpp >= BIEN else "imagen buena, algo suave en mucho movimiento" if bpp >= JUSTO
                     else "se ve en cuadritos con movimiento"]
            if carga == carga_antes:
                datos.append("es la de sus últimos directos" + (" y la PC se quedó corta" if lim["corta"] else " y la PC la aguantó bien"))
            elif lim["corta"] and carga_antes and carga > carga_antes:
                datos.append("pesa más que la que la PC no aguantó")
            salida[f"{nombre} a {fps}"] = "; ".join(datos)
    return salida or {"720p a 30": "la única que cabe en este monitor"}


def decidir(cfg, d, lista):
    """(Plan, avisos). ValueError si el modelo no logra una respuesta válida."""
    from . import cerebro, nucleo
    from .obs_escaneo import TIPOS, contenido
    lim, avisos, stream = limites(d, lista), [], None
    opciones = {**{k: v for k, v in cerebro._opciones(cfg).items() if k != "temperature"}, "num_predict": 300}

    def preguntar(texto, esquema):
        return nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "user", "content": texto}], esquema, options=opciones)
    juegos = "; ".join(f"{n} ({TIPOS[j['tipo']]})" for n, j in contenido(lista[-5:]).items()) or "todavía no se sabe"
    pc = f"PC: {d['gpu']}, {d['cpu']}, {d['ram_gib']} GB de RAM. Se codifica con {'la tarjeta (NVENC)' if d['nvenc'] else 'el procesador'}."
    if lim["maximo_kbps"]:
        tope, combos = lim["maximo_kbps"], _combinaciones(d, lim)
        S = create_model("Directo", __base__=BaseModel, video=(Literal[tuple(combos)], ...),
                         bitrate_kbps=(int, Field(ge=1500, le=tope)), por_que=(str, Field(min_length=10, max_length=220)))
        r = preguntar(f"Decide la calidad del directo en {d['plataforma']}.\n{pc}\nLo que transmite: {juegos}.\nMedido: {'; '.join(lim['notas'])}."
                      f"\nMáximo seguro: {tope} kbps.\nOpciones (cómo se vería con ese máximo):\n"
                      + "\n".join(f"- {k}: {v}" for k, v in combos.items())
                      + "\nEn juegos, 60 se ve mucho más fluido que 30; 30 es para cuando la subida o la PC no dan. Más kbps se ve mejor, y "
                        "menos kbps deja más internet para jugar. Decide tú con esos datos. por_que: una frase en español sencillo, solo con los datos de arriba.", S)
        res, fps = r.video.split(" a ")
        stream = obs.Stream(resolucion=res, fps=int(fps), bitrate_kbps=r.bitrate_kbps, codec="h264")
        motivo = r.por_que
    else:
        avisos.append("No hay una subida medida ni directos limpios que alcancen para transmitir. Se prepara solo la grabación.")
        motivo = ""
    poco = d["libre_gib"] < 25
    codecs = ("h264", *(("hevc",) if d["nvenc"] else ()), *(("av1",) if d["av1"] else ()))
    tamanos = tuple(k for k, (w, _) in obs.RESOLUCIONES.items() if w <= d["ancho"]) or ("720p",)
    G = create_model("Grabacion", __base__=BaseModel, resolucion=(Literal[tamanos], ...), fps=(Literal["60", "30"], ...),
                     codec=(Literal[codecs], ...), calidad_cq=(int, Field(ge=14, le=30)),
                     por_que=(str, Field(min_length=10, max_length=220)))
    g = preguntar(f"Decide la calidad para GRABAR en el disco (no gasta internet).\n{pc}\nLibres: {d['libre_gib']} GB. Lo que graba: {juegos}.\n"
                  "Códecs: h264 abre en todo pero ocupa más; hevc ocupa menos; av1 es el que menos ocupa con la misma calidad.\n"
                  "calidad_cq: número más bajo = mejor imagen y archivo más grande (18 excelente, 20 a 21 muy buena, 23 normal, 26 ahorro).\n"
                  "Graba al menos tan fluido como juega si hay espacio. Decide tú con esos datos. por_que: una frase en español sencillo, solo con los datos de arriba.", G)
    if poco:
        avisos.append(f"Solo hay {d['libre_gib']} GiB libres para grabar.")
    grabar = obs.Grabar(resolucion=g.resolucion, fps=int(g.fps), codec=g.codec, calidad_cq=g.calidad_cq)
    return obs.Plan(stream=stream, grabar=grabar, motivo=" ".join(x for x in (motivo and f"Directo: {motivo}", f"Grabación: {g.por_que}") if x)), avisos
