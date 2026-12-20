"""Memoria COMPARTIDA entre agentes: `luna memoria importar`.

Lee (solo lectura, todo local) los historiales de Codex, Claude Code y Grok Build y guarda en la memoria de Luna
(Mem0 + misistema-aprendido.md, que leen las demás IAs) HECHOS cortos: decisiones, configuraciones y conclusiones.
No vuelca transcripciones (no cabrían en 4096 tokens) y NO entrena ningún modelo.

Orden obligatorio, igual que lo que Luna aprende en sus conversaciones:
  1. historiales.pares_de() ya quita turnos con credenciales detectables, contenido interno y correos.
  2. El modelo local extrae como mucho N hechos por sesión (salida con esquema).
  3. Código: cada hecho se vuelve a pasar por el filtro de secretos y se descartan duplicados (Mem0).
  4. El VERIFICADOR revisa los hechos contra el extracto: lo falso, temporal o sensible no entra.
Solo se procesan sesiones nuevas o cambiadas (estado en <memoria>/vectores/importados.json).
"""
import json
from pathlib import Path

from pydantic import BaseModel, Field

from . import historiales, memoria, nucleo

INSTRUCCIONES = (
    "Lees un extracto de una conversación entre el usuario y un asistente de programación. Extrae SOLO hechos "
    "duraderos que sirvan a otros asistentes: decisiones que tomó el usuario, cómo está configurada su PC o sus "
    "proyectos, y conclusiones comprobadas (qué funcionó, qué no y por qué). Cada hecho en español, una frase corta, "
    "en tercera persona ('El usuario ...' o 'En su PC ...'). NO guardes: código, comandos, rutas de archivos "
    "temporales, pendientes del día, conocimiento general, lo que solo propuso el asistente sin que se confirmara, "
    "ni contraseñas, llaves o datos sensibles. Si no hay nada así, devuelve una lista vacía.")


class _Hechos(BaseModel):
    hechos: list[str] = Field(max_length=5, description="Hechos duraderos; lista vacía si no hay")


class _Revision(BaseModel):
    rechazar: list[int] = Field(description="Números de los hechos que NO deben guardarse")
    motivo: str = ""


def _estado(cfg):
    return Path(cfg["memoria"]["carpeta"]) / "vectores" / "importados.json"


def _extracto(pares, tope):
    """Las últimas preguntas y respuestas de la sesión, recortadas: ahí suelen estar las conclusiones."""
    partes, total = [], 0
    for pregunta, respuesta in reversed(pares):
        bloque = f"USUARIO: {pregunta[:500]}\nASISTENTE: {respuesta[:900]}"
        if total + len(bloque) > tope and partes:
            break
        partes.append(bloque)
        total += len(bloque)
    return "\n\n".join(reversed(partes))


def importar(cfg, raiz_usuario=None):
    opciones = cfg.get("memoria_compartida", {})
    if not opciones.get("activo", True):
        return "La memoria compartida está desactivada (config.json -> memoria_compartida.activo)."
    ruta_estado = _estado(cfg)
    ruta_estado.parent.mkdir(parents=True, exist_ok=True)
    hechos_vistos = json.loads(ruta_estado.read_text(encoding="utf-8")) if ruta_estado.exists() else {}
    pendientes = []
    for proveedor, archivos in historiales.sesiones(raiz_usuario, opciones.get("fuentes", ("codex", "claude", "grok"))).items():
        for archivo in archivos:
            try:
                huella = f"{archivo.stat().st_mtime_ns}:{archivo.stat().st_size}"
            except OSError:
                continue
            if hechos_vistos.get(str(archivo)) != huella:
                pendientes.append((archivo.stat().st_mtime, proveedor, archivo, huella))
    pendientes.sort(reverse=True)  # lo más reciente primero
    pendientes = pendientes[:opciones.get("max_sesiones", 15)]
    if not pendientes:
        return "No hay sesiones nuevas de Codex, Claude Code ni Grok Build desde la última importación."

    modelo, verificador = cfg["memoria"]["modelo_llm"], cfg["agentes"]["verificador"]
    guardados, revisadas, descartados = [], 0, 0
    with nucleo.turno_ollama(timeout=600):
        try:
            mem = memoria._mem0(cfg)
            for _, proveedor, archivo, huella in pendientes:
                try:
                    pares = list(historiales.pares_de(proveedor, archivo))
                except OSError:
                    continue
                revisadas += 1
                if pares:
                    extracto = _extracto(pares, opciones.get("max_caracteres_extracto", 4500))
                    hechos = nucleo.chat_json(cfg, modelo, [
                        {"role": "system", "content": INSTRUCCIONES},
                        {"role": "user", "content": extracto}], _Hechos).hechos
                    hechos = [h.strip() for h in hechos[:opciones.get("max_hechos_por_sesion", 3)]
                              if h.strip() and len(h) <= 300]
                    limpios = [h for h in hechos if historiales.limpio(h)]  # el filtro otra vez, sobre el hecho
                    descartados += len(hechos) - len(limpios)
                    nuevos = [h for h in limpios if not mem.search(
                        h, top_k=1, filters={"user_id": memoria.USUARIO},
                        threshold=cfg["memoria"]["similitud_duplicado"]).get("results")]
                    if nuevos:
                        lista = "\n".join(f"{i}. {h}" for i, h in enumerate(nuevos, 1))
                        rev = nucleo.chat_json(cfg, verificador["modelo"], [
                            {"role": "system", "content": verificador["prompt_sistema"]},
                            {"role": "user", "content": f"Extracto de la conversación:\n{extracto}\n\nHechos que se van "
                                                        f"a guardar en la memoria compartida:\n{lista}\n\nRechaza los "
                                                        "que no salgan del extracto, los que solo propuso el asistente, "
                                                        "los temporales y los datos sensibles. Devuelve sus números "
                                                        "en 'rechazar' (lista vacía si todos valen)."}], _Revision)
                        malos = set(rev.rechazar)
                        descartados += len(malos & set(range(1, len(nuevos) + 1)))
                        for i, h in enumerate(nuevos, 1):
                            if i not in malos:
                                mem.add([{"role": "user", "content": h}], user_id=memoria.USUARIO, infer=False,
                                        metadata={"fuente": "historial", "agente": proveedor})
                                guardados.append(f"[{proveedor}] {h}")
                hechos_vistos[str(archivo)] = huella
                ruta_estado.write_text(json.dumps(hechos_vistos, indent=1), encoding="utf-8")
            if guardados:
                memoria.exportar(cfg)
        finally:
            nucleo.solo_un_modelo(cfg)
            memoria.cerrar(cfg)
    return (f"Revisé {revisadas} sesión(es). Guardé {len(guardados)} hecho(s) en la memoria compartida; descarté "
            f"{descartados} (sensibles, duplicados o rechazados por el verificador).\n"
            + "\n".join(f"- {h}" for h in guardados))
