"""Memoria de largo plazo con Mem0 (local): recuperar -> pensar -> guardar en cada turno.

- Fuente compartida: la carpeta D:\\IA\\Memoria (MEMORY.md + un hecho por .md), la que leen Claude,
  Cursor, etc. Mem0 la INDEXA (embeddings bge-m3 en el procesador, Qdrant en archivo dentro de
  vectores/) y busca por significado, no por palabras.
- Aprender: tras una respuesta aprobada, se extraen hechos duraderos de la conversación (salida con
  esquema), se quitan duplicados y el verificador revisa cada uno; solo los aprobados entran a Mem0. Lo aprendido se exporta a
  misistema-aprendido.md para que las demás IAs también lo vean.
- Todo local: sin servidor, sin nube y con la telemetría de Mem0 apagada.
- Si Mem0 falla (p. ej. otro `ia` abierto bloquea Qdrant), se usa la búsqueda por palabras de antes.
"""
import os

os.environ["MEM0_TELEMETRY"] = "False"  # antes de importar mem0: si no, manda estadísticas de uso a internet

import hashlib
import json
import re
import tempfile
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

USUARIO = "usuario"
APRENDIDO = "misistema-aprendido.md"  # mismo archivo de siempre: las demás IAs ya lo tienen en MEMORY.md
APRENDIBLES = ("conversacion", "historial")  # lo aprendido en Luna y lo importado de Codex/Claude/Grok
EXCLUIR = {"MEMORY.md", "AGENTS.md", APRENDIDO}  # el índice, las reglas y lo que ya vive en Mem0
INSTRUCCIONES = (
    "Guarda SOLO hechos duraderos y útiles sobre el usuario: quién es, sus preferencias (incluido el diseño de su "
    "escritorio), su equipo y configuración, sus proyectos y decisiones. Escribe cada hecho en español, corto, en "
    "tercera persona ('El usuario ...'). NO guardes: pendientes, recordatorios ni hábitos del día; preguntas generales "
    "ni conocimiento de enciclopedia; cosas que solo dijo la IA sin que el usuario las confirmara; contraseñas, claves "
    "ni otros datos sensibles. Si no hay nada así, no guardes nada.")

_mem = {}  # una instancia por carpeta (Qdrant en archivo no admite dos aperturas a la vez)


def _carpeta(cfg):
    return Path(cfg["memoria"]["carpeta"])


def _mem0(cfg):
    """Instancia única de Mem0 configurada 100% local."""
    clave = str(_carpeta(cfg))
    if clave not in _mem:
        from mem0 import Memory
        m, vectores = cfg["memoria"], _carpeta(cfg) / "vectores"
        vectores.mkdir(parents=True, exist_ok=True)
        mem = Memory.from_config({
            "llm": {"provider": "ollama", "config": {"model": m["modelo_llm"], "ollama_base_url": cfg["ollama_url"],
                                                     "temperature": 0}},
            "embedder": {"provider": "ollama", "config": {"model": m["embeddings"], "ollama_base_url": cfg["ollama_url"],
                                                          "embedding_dims": 1024}},
            "vector_store": {"provider": "qdrant", "config": {"collection_name": "misistema", "path": str(vectores / "qdrant"),
                                                              "embedding_model_dims": 1024, "on_disk": True}},
            "history_db_path": str(vectores / "historial.db"),
        })
        _mem[clave] = mem
    return _mem[clave]


def cerrar(cfg):
    """Suelta Qdrant y SQLite cuando termina un turno que usó memoria."""
    mem = _mem.pop(str(_carpeta(cfg)), None)
    if mem is not None:
        try:
            mem.vector_store.client.close()
        finally:
            mem.db.close()


def _trozos(texto, nombre):
    """Parte un .md en trozos de ~700 caracteres (sin el encabezado), cada uno con el nombre del hecho."""
    cuerpo = re.sub(r"\A---.*?---\s*", "", texto, flags=re.S)
    trozos, actual = [], ""
    for parrafo in re.split(r"\n\s*\n|\n(?=- )", cuerpo):
        if len(actual) + len(parrafo) > 700 and actual:
            trozos.append(actual)
            actual = ""
        actual += parrafo.strip() + "\n"
    if actual.strip():
        trozos.append(actual)
    return [f"[{nombre}] {t.strip()}" for t in trozos]


def _guardar_indice(archivo, indice):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=archivo.parent, delete=False) as temporal:
        ruta = Path(temporal.name)
        try:
            json.dump(indice, temporal, indent=1)
            temporal.flush()
            os.fsync(temporal.fileno())
        except BaseException:
            temporal.close()
            ruta.unlink(missing_ok=True)
            raise
    try:
        ruta.replace(archivo)
    finally:
        ruta.unlink(missing_ok=True)


def sincronizar(cfg):
    """Publica los vectores nuevos antes de retirar la versión anterior."""
    mem, carpeta = _mem0(cfg), _carpeta(cfg)
    archivo_indice = carpeta / "vectores" / "indice.json"
    archivo_indice.parent.mkdir(parents=True, exist_ok=True)
    indice = json.loads(archivo_indice.read_text(encoding="utf-8-sig")) if archivo_indice.exists() else {}
    vistos = set()
    for f in sorted(carpeta.glob("*.md")):
        if f.name in EXCLUIR:
            continue
        vistos.add(f.name)
        texto = f.read_text(encoding="utf-8-sig")
        h = hashlib.md5(texto.encode()).hexdigest()
        anterior = indice.get(f.name, {})
        if anterior.get("hash") == h:
            continue
        ids = []
        try:
            for t in _trozos(texto, f.stem):
                r = mem.add([{"role": "user", "content": t}], user_id=USUARIO, metadata={"fuente": f.name}, infer=False)
                ids.extend(x["id"] for x in r.get("results", []))
            indice[f.name] = {"hash": h, "ids": ids,
                              "retirar": anterior.get("retirar", []) + anterior.get("ids", [])}
            _guardar_indice(archivo_indice, indice)
        except Exception:
            for mid in ids:
                mem.delete(mid)
            raise
    for nombre, entrada in list(indice.items()):
        if nombre not in vistos and "hash" in entrada:
            entrada = indice[nombre] = {"retirar": entrada.get("retirar", []) + entrada.get("ids", [])}
            _guardar_indice(archivo_indice, indice)
        for mid in entrada.get("retirar", []):
            try:
                mem.delete(mid)
            except ValueError as error:
                # Una ejecución anterior pudo borrarlo antes de confirmar la limpieza en el índice.
                if not str(error).startswith(f"Memory with id {mid} not found"):
                    raise
        if nombre not in vistos:
            del indice[nombre]
            _guardar_indice(archivo_indice, indice)
        elif "retirar" in entrada:
            del entrada["retirar"]
            _guardar_indice(archivo_indice, indice)


def contexto(peticion, cfg, con_fuentes=False):
    """RECUPERAR: los recuerdos más parecidos en significado a la petición."""
    m = cfg["memoria"]
    try:
        sincronizar(cfg)
        r = _mem0(cfg).search(peticion, top_k=m["resultados"], filters={"user_id": USUARIO}, threshold=m["similitud_minima"])
        lineas = []
        for x in r.get("results", []):
            metadata = x.get("metadata") or {}
            origen = metadata.get("fuente") or "origen sin registrar"
            if metadata.get("agente"):
                origen += f" ({metadata['agente']})"
            prefijo = f"[{origen}] " if con_fuentes else ""
            lineas.append(f"- {prefijo}{x['memory']}")
        return "\n".join(lineas)[:m["max_caracteres"]]
    except Exception as e:
        print(f"  [memoria] Mem0 no disponible ({type(e).__name__}); uso búsqueda por palabras.")
        return _contexto_palabras(peticion, cfg, con_fuentes)


class _Revision(BaseModel):
    rechazar: list[int] = Field(description="Números de los hechos que NO deben guardarse")
    motivo: str = ""


class _Hechos(BaseModel):
    hechos: list[str] = Field(max_length=5, description="Hechos duraderos sobre el usuario; lista vacía si no hay")


def aprender(peticion, respuesta, cfg, agente):
    """GUARDAR: extrae hechos (esquema), quita duplicados, el verificador los revisa y solo los aprobados entran a Mem0.

    shortcut: no usa la extracción de Mem0 (m.add con infer=True): su prompt mide ~12 K tokens y no cabe en el
    contexto de 4096 de qwen3.5 en 8 GB de VRAM; si algún día hay más VRAM, se puede volver a ella.
    """
    from . import nucleo
    mem, conversacion = _mem0(cfg), f"USUARIO: {peticion}\nIA: {respuesta[:2000]}"
    hechos = nucleo.chat_json(cfg, cfg["memoria"]["modelo_llm"], [
        {"role": "system", "content": INSTRUCCIONES + " Devuelve 'hechos' como lista (vacía si no hay nada)."},
        {"role": "user", "content": conversacion}], _Hechos).hechos
    # Duplicado = ya hay un recuerdo casi igual (mismo significado).
    nuevos = [h.strip() for h in hechos if h.strip() and not mem.search(
        h, top_k=1, filters={"user_id": USUARIO}, threshold=cfg["memoria"]["similitud_duplicado"]).get("results")]
    if not nuevos:
        return []
    lista = "\n".join(f"{i}. {h}" for i, h in enumerate(nuevos, 1))
    rev = nucleo.chat_json(cfg, cfg["agentes"]["verificador"]["modelo"], [
        {"role": "system", "content": cfg["agentes"]["verificador"]["prompt_sistema"]},
        {"role": "user", "content": f"Conversación:\n{conversacion}\n\n"
                                    f"Hechos que se van a guardar en la memoria compartida:\n{lista}\n\n"
                                    "Rechaza los que sean falsos o no salgan de lo que dijo el USUARIO, los que no sean sobre "
                                    "el usuario o sus cosas, los temporales (pendientes, recordatorios) y los datos sensibles "
                                    "(contraseñas, claves). Devuelve sus números en 'rechazar' (lista vacía si todos valen)."}],
        _Revision)
    aceptados = [h for i, h in enumerate(nuevos, 1) if i not in set(rev.rechazar)]
    for h in aceptados:
        mem.add([{"role": "user", "content": h}], user_id=USUARIO, metadata={"fuente": "conversacion", "agente": agente},
                infer=False)
    if aceptados:
        exportar(cfg)
    return aceptados


def exportar(cfg):
    """Escribe lo aprendido en conversaciones a misistema-aprendido.md (lo leen las demás IAs)."""
    todos = _mem0(cfg).get_all(filters={"user_id": USUARIO}, top_k=10000).get("results", [])
    aprendidos = sorted((x for x in todos if (x.get("metadata") or {}).get("fuente") in APRENDIBLES),
                        key=lambda x: x.get("created_at") or "")
    carpeta = _carpeta(cfg)
    (carpeta / APRENDIDO).write_text(
        "---\nname: misistema-aprendido\ndescription: Hechos que Luna aprendió en conversaciones y de los historiales de Codex, Claude Code y Grok (validados por su verificador)\n"
        f"metadata:\n  type: user\n  updated_by: Luna, {datetime.now():%Y-%m-%d}\n---\n"
        "Generado automáticamente desde Mem0 (E:\\Luna\\Datos\\Memoria\\vectores). Para borrar uno: `luna olvida <texto>`.\n\n"
        + "\n".join(f"- {x['memory']} ({(x.get('created_at') or '')[:10]}"
                    f"{', ' + x['metadata']['agente'] if (x.get('metadata') or {}).get('fuente') == 'historial' else ''})"
                    for x in aprendidos) + "\n", encoding="utf-8")
    indice = carpeta / "MEMORY.md"
    if APRENDIDO not in indice.read_text(encoding="utf-8"):
        with open(indice, "a", encoding="utf-8") as f:
            f.write(f"- [Lo que aprendió MiSistema]({APRENDIDO}) — hechos extraídos de conversaciones con MiSistema\n")


def olvidar(texto, cfg):
    """Borra el recuerdo aprendido más parecido al texto. Los de los .md se cambian editando el .md."""
    r = _mem0(cfg).search(texto, top_k=5, filters={"user_id": USUARIO}).get("results", [])
    aprendidos = [x for x in r if (x.get("metadata") or {}).get("fuente") in APRENDIBLES]
    if not aprendidos:
        return "No encontré un recuerdo aprendido parecido. (Si está en un .md de la memoria, edita ese archivo.)"
    _mem0(cfg).delete(aprendidos[0]["id"])
    exportar(cfg)
    return f"Olvidado: {aprendidos[0]['memory']}"


# ---------------- Respaldo sin Mem0: búsqueda por palabras ----------------

def _palabras(texto):
    return {p for p in re.findall(r"\w{5,}", texto.lower())}


def _contexto_palabras(peticion, cfg, con_fuentes=False):
    m = cfg["memoria"]
    carpeta = _carpeta(cfg)
    indice = carpeta / "MEMORY.md"
    if not indice.exists() and not con_fuentes:
        return ""
    texto = "Índice de la memoria:\n" + (indice.read_text(encoding="utf-8") if indice.exists() else "")
    if con_fuentes:
        texto = ""
    buscadas = _palabras(peticion)
    hechos = []
    for f in carpeta.glob("*.md"):
        if f.name in ("MEMORY.md", "AGENTS.md"):
            continue
        contenido = f.read_text(encoding="utf-8")
        comunes = len(buscadas & _palabras(f.stem.replace("-", " ") + " " + contenido))
        if comunes:
            hechos.append((comunes, f"[{f.name}]\n{contenido}" if con_fuentes else contenido))
    for _, contenido in sorted(hechos, key=lambda h: -h[0]):  # más relevantes primero; el tope recorta el resto
        texto += "\n\n" + contenido
    return texto.strip()[:m["max_caracteres"]] if con_fuentes else texto[:m["max_caracteres"]]


def recordar(hecho, cfg):
    """`luna recuerda ...`: un .md nuevo en la memoria compartida (Mem0 lo indexa en el siguiente turno)."""
    carpeta = _carpeta(cfg)
    hoy = datetime.now()
    slug = "-".join(re.findall(r"\w+", hecho.lower())[:6]) or "nota"
    archivo = carpeta / f"{slug}.md"
    if archivo.exists():
        archivo = carpeta / f"{slug}-{hoy:%Y%m%d%H%M%S}.md"
    descripcion = hecho.splitlines()[0][:100]
    archivo.write_text(f"---\nname: {archivo.stem}\ndescription: {descripcion}\nmetadata:\n  type: user\n"
                       f"  updated_by: Luna, {hoy:%Y-%m-%d}\n---\n{hecho}\n", encoding="utf-8")
    with open(carpeta / "MEMORY.md", "a", encoding="utf-8") as f:
        f.write(f"- [{descripcion[:50]}]({archivo.name}) — {descripcion}\n")
    return archivo
