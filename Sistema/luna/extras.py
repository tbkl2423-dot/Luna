"""Lectura de documentos (`luna lee`) e investigación (`luna investiga`), en el entorno aparte .venv-extras
(Docling + Crawl4AI). Solo temas técnicos: el filtro está en __main__.investigar (dominios.tema_tecnico)."""
import json
import os
import re
import subprocess
from pathlib import Path

from . import fuentes, web


def _procesar(accion, datos):
    raiz = Path(__file__).resolve().parent.parent
    entorno = raiz / ".venv-extras"
    interprete = entorno / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not interprete.is_file():
        raise RuntimeError("Falta el entorno .venv-extras con Docling y Crawl4AI.")
    resultado = subprocess.run(
        [str(interprete), "-u", "-m", "luna.extras_worker", accion],
        input=json.dumps(datos), encoding="utf-8", capture_output=True, cwd=raiz,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        timeout=300 if accion == "documento" else 40,
    )
    if resultado.returncode:
        detalle = resultado.stderr.strip().splitlines()
        raise RuntimeError(detalle[-1] if detalle else f"Falló {accion}.")
    return json.loads(resultado.stdout.strip().splitlines()[-1])


def _terminos(texto):
    return set(re.findall(r"\w{4,}", texto.casefold()))


def _pasajes(texto, pregunta, limite=950):
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        return ""
    palabras = _terminos(pregunta)

    def relevancia(bloque):
        coincidencias = len(_terminos(bloque) & palabras)
        urls_o_puertos = {"puerto", "localhost", "dirección", "direccion", "url"} & palabras
        dato = bool(urls_o_puertos and re.search(r"https?://[^\s`]+:\d+", bloque))
        return coincidencias + 2 * dato

    bloques = []
    for i in range(len(lineas)):
        bloque = "\n".join(lineas[i:i + 7])
        bloques.extend(bloque[j:j + limite] for j in range(0, len(bloque), limite // 2))
    return max(bloques, key=relevancia)


def leer(ruta, pregunta, cfg):
    archivo = Path(ruta).expanduser().resolve(strict=True)
    if not archivo.is_file():
        raise ValueError("Indica la ruta de un archivo local.")
    paginas = [(origen, texto) for origen, texto in _procesar("documento", str(archivo)) if texto.strip()]
    if not paginas:
        return "El documento no contiene texto legible."
    pregunta_real = pregunta or "Resume los puntos principales."
    if pregunta:
        palabras = _terminos(pregunta)
        candidatas = sorted(paginas, key=lambda p: -len(_terminos(p[1]) & palabras))[:4]
    elif len(paginas) > 4:
        candidatas = [paginas[i * (len(paginas) - 1) // 3] for i in range(4)]
    else:
        candidatas = paginas
    fragmentos = [(f"{archivo.name}, {origen}", _pasajes(texto, pregunta_real))
                  for origen, texto in candidatas]
    respuesta = fuentes.responder(pregunta_real, fragmentos, cfg)
    parcial = len(candidatas) < len(paginas) or any(
        pasaje.split() != texto.split()
        for (_, pasaje), (_, texto) in zip(fragmentos, candidatas)
    )
    if parcial:
        respuesta += "\n\nLa respuesta se basa en extractos del documento."
    return respuesta


def investigar(pregunta, cfg, url=None):
    if not cfg["internet"]["activo"]:
        return "La búsqueda en internet está desactivada en Luna."
    hallazgos = [{"href": url, "body": ""}] if url else web.resultados(pregunta, cfg)[:3]
    return fuentes.responder(pregunta, recolectar(pregunta, cfg, hallazgos), cfg)


def recolectar(pregunta, cfg, hallazgos):
    urls = [r["href"] for r in hallazgos]
    paginas = {}
    if urls:
        try:
            datos = {"urls": urls, "proveedor": cfg["internet"].get("extractor", "crawl4ai")}
            paginas = {original: (destino, texto) for original, destino, texto in _procesar("web", datos)}
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"  [investigación] Extracción no disponible ({type(error).__name__}).")
    fragmentos = []
    for resultado in hallazgos:
        url = resultado["href"]
        if url in paginas:
            destino, texto = paginas[url]
            fragmentos.append((destino, _pasajes(texto, pregunta)))
        elif resultado["body"]:
            fragmentos.append((url + " (fragmento del buscador)", resultado["body"][:950]))
    return fragmentos


