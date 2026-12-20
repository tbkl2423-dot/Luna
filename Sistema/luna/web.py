"""Internet: busca la petición en la web (DuckDuckGo y otros, vía ddgs) y devuelve resultados cortos.

Si no hay internet o el buscador falla, devuelve "" y la cadena sigue sin web: nunca la rompe.
"""
import re


def resultados(consulta, cfg):
    from ddgs import DDGS  # import aquí: las pruebas puras no la necesitan

    w = cfg["internet"]
    # Las preguntas largas suelen dar 0 resultados; las palabras clave (4+ letras) sí encuentran.
    claves = " ".join(re.findall(r"\w{4,}", consulta)[:8])
    for texto, region in ((consulta[:200], w.get("region")), (claves, w.get("region")), (claves, None)):
        try:
            r = DDGS(timeout=w.get("timeout_s", 10)).text(texto, region=region or "us-en",
                                                          max_results=w["max_resultados"])
        except Exception:
            continue
        if r:
            return r
    return []


def buscar(consulta, cfg):
    limite = cfg["internet"]["max_caracteres_por_resultado"]
    return "\n".join(f"- {x['title']} ({x['href']}): {x['body'][:limite]}"
                     for x in resultados(consulta, cfg))
