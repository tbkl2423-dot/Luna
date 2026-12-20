"""Lectura LOCAL y de solo lectura de los historiales de Codex, Claude Code y Grok Build, para la memoria
compartida entre agentes (memoria_compartida.py). No entrena ningún modelo."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path

SECRETOS = re.compile(
    r"-----BEGIN [^-\n]*PRIVATE KEY-----|"
    r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{14,}|xai-[A-Za-z0-9_-]{14,}|"
    r"github_pat_[A-Za-z0-9_]{12,}|gh[pousr]_[A-Za-z0-9]{14,}|AKIA[A-Z0-9]{16}|"
    r"xox[baprs]-[A-Za-z0-9-]{12,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b|"
    r"\b(?:api[_ -]?key|client[_ -]?secret|access[_ -]?token|password|contrase(?:ña|na))"
    r"['\"]?\s*[=:]\s*['\"]?[^\s'\";\x60]{4,}|\bBearer\s+[A-Za-z0-9_.=-]{12,}",
    re.I,
)
INYECCION = re.compile(r"<(?:system-reminder|user_instructions|environment_context|permissions instructions)\b", re.I)
CORREO = re.compile(r"(?<![\w.+-])[A-Za-z0-9.!#$%&\x27*+/=?^_\x60{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])")


def _texto(contenido):
    if isinstance(contenido, str):
        return contenido.strip()
    if isinstance(contenido, list):
        return "\n".join(p["text"] for p in contenido if isinstance(p, dict)
                         and p.get("type") in ("text", "input_text", "output_text")
                         and isinstance(p.get("text"), str)).strip()
    return ""


def _dialogo_jsonl(ruta, proveedor):
    with ruta.open(encoding="utf-8-sig", errors="replace") as archivo:
        for linea in archivo:
            try:
                fila = json.loads(linea)
                if not isinstance(fila, dict):
                    continue
                if proveedor == "codex":
                    tipo = fila.get("type")
                    m = fila.get("payload") or {}
                    if tipo != "response_item" or m.get("type") != "message" or m.get("phase") == "commentary":
                        continue
                else:
                    if (fila.get("type") not in ("assistant", "user") or fila.get("isSidechain")
                            or fila.get("isMeta") or fila.get("isCompactSummary")):
                        continue
                    m = fila.get("message") or {}
                texto = _texto(m.get("content"))
                if texto and m.get("role") in ("assistant", "user"):
                    yield m["role"], texto
            except (ValueError, TypeError, AttributeError):
                continue


def _dialogo_grok(ruta):
    con = sqlite3.connect(ruta.as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        for (valor,) in con.execute("SELECT value FROM cursorDiskKV WHERE key LIKE 'agentKv:%' ORDER BY rowid"):
            try:
                m = json.loads(valor)
                texto = _texto(m.get("content"))
                if texto and m.get("role") in ("user", "assistant"):
                    yield m["role"], texto
            except (ValueError, TypeError, AttributeError):
                continue
    finally:
        con.close()


def depurar(texto):
    if INYECCION.search(texto) or SECRETOS.search(texto):
        return ""
    texto = CORREO.sub("[correo omitido]", texto)
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", texto)
    return texto.strip()


def _pares(turnos):
    pregunta, respuesta = "", []
    for rol, texto in turnos:
        if rol == "user":
            if pregunta and respuesta:
                yield pregunta, "\n\n".join(respuesta)
            pregunta = depurar(texto)
            respuesta = []
        elif pregunta:
            limpio = depurar(texto)
            if limpio:
                respuesta.append(limpio)
    if pregunta and respuesta:
        yield pregunta, "\n\n".join(respuesta)


def sesiones(raiz_usuario=None, fuentes=("codex", "claude", "grok")):
    """{proveedor: [archivos de sesión]} de los historiales LOCALES. Solo lectura; nada se sube a ningún lado."""
    raiz = Path(raiz_usuario) if raiz_usuario else Path.home()
    gle = raiz / ".grok" / "agent-host" / "sessions"
    todas = {
        "codex": sorted((raiz / ".codex" / "sessions").rglob("*.jsonl"))
                 + sorted((raiz / ".codex" / "archived_sessions").rglob("*.jsonl")),
        "claude": sorted(p for p in (raiz / ".claude" / "projects").rglob("*.jsonl")
                         if "subagents" not in p.parts),
        "grok": sorted(gle.glob("*/session.sqlite")),
    }
    return {p: todas[p] for p in fuentes if p in todas}


def pares_de(proveedor, archivo):
    """(pregunta, respuesta) visibles de una sesión, ya FILTRADOS: sin turnos con credenciales detectables ni
    contenido interno (system-reminder...), y con los correos ocultos. El filtro no es opcional."""
    dialogo = _dialogo_grok(archivo) if proveedor == "grok" else _dialogo_jsonl(archivo, proveedor)
    vistos = set()
    for pregunta, respuesta in _pares(dialogo):
        llave = hashlib.sha256((pregunta + "\0" + respuesta).encode()).digest()
        if llave not in vistos:
            vistos.add(llave)
            yield pregunta, respuesta


def limpio(texto):
    """True si el texto no trae credenciales ni correos (se usa también sobre cada hecho extraído)."""
    return not SECRETOS.search(texto) and not CORREO.search(texto) and not INYECCION.search(texto)
