"""Procesamiento de documentos y páginas en el entorno de dependencias opcionales."""
import ipaddress
import json
import os
import re
import socket
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit


def convertir(ruta):
    from docling.document_converter import DocumentConverter
    doc = DocumentConverter().convert(Path(ruta), max_num_pages=150, max_file_size=50_000_000).document
    if doc.pages:
        return [[f"página {n}", doc.export_to_markdown(page_no=n)] for n in sorted(doc.pages)]
    return [["documento", doc.export_to_markdown()]]


def _publica(url):
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise ValueError("Solo se admiten páginas públicas HTTP o HTTPS.")
    puerto = u.port or (443 if u.scheme == "https" else 80)
    if puerto not in (80, 443):
        raise ValueError("Puerto web no admitido.")
    direcciones = socket.getaddrinfo(u.hostname, puerto, type=socket.SOCK_STREAM)
    if not direcciones or any(not ipaddress.ip_address(d[4][0]).is_global for d in direcciones):
        raise ValueError("Dirección de red no pública.")


def _descargar(cliente, url, destino_anterior=None, condiciones=None):
    for _ in range(4):
        _publica(url)
        cabeceras = condiciones if url == destino_anterior else None
        with cliente.stream("GET", url, headers=cabeceras) as r:
            if r.status_code == 304 and cabeceras:
                return url, "", "utf-8", None, r.headers
            if r.is_redirect and "location" in r.headers:
                url = urljoin(url, r.headers["location"])
                continue
            r.raise_for_status()
            contenido = bytearray()
            for bloque in r.iter_bytes():
                contenido.extend(bloque)
                if len(contenido) > 2_000_000:
                    raise ValueError("Fuente demasiado grande.")
            return url, r.headers.get("content-type", ""), r.encoding or "utf-8", bytes(contenido), r.headers
    raise ValueError("Demasiadas redirecciones.")


def _markdown(tipo, encoding, contenido):
    from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
    if "html" not in tipo.lower():
        raise ValueError("La fuente no sirve HTML.")
    html = contenido.decode(encoding, errors="replace")
    md = DefaultMarkdownGenerator().generate_markdown(html).raw_markdown
    return re.sub(r"!\[[^\]]*\]\([^)]+\)", "", md)


def _leer(cliente, url):
    destino, tipo, encoding, contenido, _ = _descargar(cliente, url)
    return destino, _markdown(tipo, encoding, contenido)


def web_condicional(url, destino_anterior=None, etag=None, modificado=None):
    import httpx

    condiciones = {}
    if etag:
        condiciones["If-None-Match"] = etag
    if modificado:
        condiciones["If-Modified-Since"] = modificado
    try:
        with httpx.Client(timeout=7, trust_env=False, headers={"User-Agent": "Luna/1.0"}) as cliente:
            destino, tipo, encoding, contenido, cabeceras = _descargar(
                cliente, url, destino_anterior, condiciones
            )
        if contenido is None:
            return {"estado": 304}
        return {"estado": 200, "destino": destino,
                "texto": _markdown(tipo, encoding, contenido)[:65_000],
                "etag": cabeceras.get("etag"), "modificado": cabeceras.get("last-modified")}
    except (ValueError, OSError, httpx.HTTPError):
        return None


def _firecrawl(cliente, url, clave):
    _publica(url)
    r = cliente.post(
        "https://api.firecrawl.dev/v2/scrape",
        headers={"Authorization": f"Bearer {clave}"},
        json={"url": url, "formats": ["markdown"], "onlyMainContent": True},
    )
    r.raise_for_status()
    datos = r.json().get("data") or {}
    destino = datos.get("metadata", {}).get("sourceURL") or url
    _publica(destino)
    return destino, datos.get("markdown") or ""


def paginas(urls, proveedor="crawl4ai"):
    import httpx
    salida = []
    clave = os.getenv("FIRECRAWL_API_KEY") if proveedor == "firecrawl" else None
    with httpx.Client(timeout=7, trust_env=False, headers={"User-Agent": "Luna/1.0"}) as cliente:
        for url in urls:
            try:
                if clave:
                    try:
                        destino, texto = _firecrawl(cliente, url, clave)
                    except (ValueError, OSError, httpx.HTTPError):
                        destino, texto = "", ""
                    if texto.strip():
                        salida.append([url, destino, texto[:65_000]])
                        continue
                destino, texto = _leer(cliente, url)
            except (ValueError, OSError, httpx.HTTPError):
                continue
            if texto.strip():
                salida.append([url, destino, texto[:65_000]])
    return salida


if __name__ == "__main__":
    accion = sys.argv[1]
    datos = json.load(sys.stdin)
    if accion == "documento":
        resultado = convertir(datos)
    elif accion == "web_condicional":
        resultado = web_condicional(**datos)
    else:
        resultado = paginas(**datos)
    print(json.dumps(resultado, ensure_ascii=True))
