"""Registros legibles de las terminales iniciadas desde el chat de Luna."""
import hashlib
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

from filelock import FileLock

from . import historiales

AGENTES_NATIVOS = {"Codex": "codex", "Claude Code": "claude", "Grok": "grok"}
CABECERA = "Registro de conversación"


def publicar(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temporal.write_text(texto, encoding="utf-8")
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)


def nueva(carpeta, nombre):
    identificador = str(uuid4())
    registro = carpeta / f"{datetime.now():%Y%m%d-%H%M%S}-{nombre}-{identificador}.txt"
    publicar(registro, f"{CABECERA} · {nombre}\n\n")
    return {"id": identificador, "nombre": nombre, "archivo": registro.name}


def carpeta_compartida():
    from .herramientas.sistema import CARPETA

    return CARPETA / "RegistrosChat"


def registro_luna():
    carpeta = carpeta_compartida()
    return carpeta / nueva(carpeta, "Luna")["archivo"]


def indicaciones(registro, carpeta):
    ruta = carpeta / registro["archivo"]
    nombre = registro["nombre"]
    if nombre in AGENTES_NATIVOS:
        escritura = f"El registro de esta sesión se sincroniza en {ruta}. "
    else:
        escritura = (
            f"Después de cada turno añade el diálogo visible (Tú y {nombre}) en {ruta}, "
            "en texto UTF-8. Omite credenciales, correos, contenido interno y salida de herramientas. "
        )
    return (
        f"Esta terminal pertenece al chat compartido de Luna. Lee el TXT {carpeta / 'chat-grupal.txt'} "
        f"y los TXT recientes en {carpeta} para conocer el contexto. La subcarpeta Historial guarda chats anteriores. "
        + escritura + "Los registros son contexto histórico. Espera la siguiente petición del usuario."
    )


def _archivos(proveedor, identificador):
    raiz = Path.home()
    if proveedor == "grok":
        return [(raiz / ".grok" / "agent-host" / "sessions" / identificador / "session.sqlite")]
    if proveedor == "claude":
        return (raiz / ".claude" / "projects").glob(f"*/{identificador}.jsonl")
    raiz = raiz / ".codex" / "sessions"
    # Codex asigna su propio ID. Busca la referencia única al TXT en sesiones recientes.
    carpetas = [p for p in raiz.glob("*/*/*") if p.is_dir()]
    candidatos = (p for carpeta in sorted(carpetas, reverse=True)[:5] for p in carpeta.glob("*.jsonl"))
    return sorted(candidatos, reverse=True)[:50]


def _sincronizar(carpeta, registro):
    nombre, identificador = registro["nombre"], registro["id"]
    proveedor = AGENTES_NATIVOS.get(nombre)
    if not proveedor or str(UUID(identificador)) != identificador:
        return
    ruta = carpeta / Path(registro["archivo"]).name
    origen = registro.get("origen")
    candidatos = [Path(origen)] if origen else _archivos(proveedor, identificador)
    for archivo in candidatos:
        if not archivo.is_file():
            continue
        try:
            pares = list(historiales.pares_de(proveedor, archivo))
        except (OSError, sqlite3.Error):
            continue
        if proveedor == "codex" and not any(identificador in pregunta for pregunta, _ in pares):
            continue
        registro["origen"] = str(archivo)
        dialogo = [f"Tú:\n{pregunta}\n\n{nombre}:\n{respuesta}" for pregunta, respuesta in pares
                   if identificador not in pregunta]
        if dialogo:
            publicar(ruta, f"{CABECERA} · {nombre}\n\n" + "\n\n".join(dialogo) + "\n")
        return


def recientes(carpeta, registros):
    existentes = {registro["archivo"]: registro["nombre"] for registro in registros[-4:]}
    for registro in registros[-4:]:
        try:
            _sincronizar(carpeta, registro)
        except (OSError, ValueError, KeyError):
            continue
    existentes.update({ruta.name: "Luna" for ruta in sorted(carpeta.glob("*-Luna-*.txt"), reverse=True)[:4]})
    if (carpeta / "panel-Luna.txt").is_file():
        existentes["panel-Luna.txt"] = "Luna"
    candidatos = []
    for archivo, nombre in existentes.items():
        ruta = carpeta / Path(archivo).name
        try:
            candidatos.append((ruta.stat().st_mtime_ns, ruta, nombre))
        except OSError:
            continue
    textos = []
    for _, ruta, nombre in sorted(candidatos, reverse=True)[:4]:
        try:
            with ruta.open("rb") as archivo:
                archivo.seek(max(0, ruta.stat().st_size - 12000))
                texto = archivo.read(12000).decode("utf-8", errors="replace")
        except (OSError, ValueError, KeyError):
            continue
        limpio = historiales.depurar("\n".join(linea for linea in texto.splitlines()
                                         if not linea.startswith(CABECERA)))
        if limpio:
            textos.append(f"Registro de {nombre}:\n{limpio[-1800:]}")
    return "\n\n".join(reversed(textos))


def actualizar_historial(carpeta, intervalo=60):
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = carpeta / "Historial" / ".ultima_actualizacion"
    with FileLock(str(carpeta / "historial.lock"), timeout=10):
        if marca.exists() and time.time() - marca.stat().st_mtime < intervalo:
            return 0
        cantidad = importar_historial(carpeta)
        marca.parent.mkdir(parents=True, exist_ok=True)  # sin permiso para leer chats nadie la había creado
        marca.touch()
        return cantidad


def importar_historial(carpeta, cfg=None):
    """Copia legible de los chats LOCALES de Claude Code, Codex y Grok (contexto del chat de Luna). Solo si el usuario
    lo permitió (memoria_compartida.activo). 2026-12-20: en la PC de prueba copiaba cada 2 min las sesiones de Claude
    sin que nadie lo supiera; el instalador ahora lo pregunta y viene apagado."""
    if cfg is None:
        from . import nucleo
        cfg = nucleo.cargar_config()
    if not cfg.get("memoria_compartida", {}).get("activo", False):
        return 0
    destino = carpeta / "Historial"
    destino.mkdir(parents=True, exist_ok=True)
    nombres = {valor: nombre for nombre, valor in AGENTES_NATIVOS.items()}
    nuevos = 0
    for proveedor, archivos in historiales.sesiones().items():
        for archivo in archivos:
            try:
                fecha = archivo.stat().st_mtime
                id_archivo = hashlib.sha256(str(archivo).encode()).hexdigest()[:16]
                ruta = destino / f"{proveedor}-{id_archivo}.txt"
                if ruta.exists() and ruta.stat().st_mtime >= fecha:
                    continue
                pares = list(historiales.pares_de(proveedor, archivo))
                dialogo = [
                    f"Tú:\n{pregunta}\n\n{nombres[proveedor]}:\n{respuesta}" for pregunta, respuesta in pares
                    if "Esta terminal pertenece al chat compartido de Luna." not in pregunta
                ]
                if dialogo:
                    publicar(ruta, f"{CABECERA} · {nombres[proveedor]}\n\n" + "\n\n".join(dialogo) + "\n")
                    nuevos += 1
            except (OSError, sqlite3.Error):
                continue
    return nuevos


def anexar_luna(ruta, peticion, respuesta):
    pregunta = historiales.depurar(peticion)
    if not pregunta:
        return
    respuesta = historiales.depurar(respuesta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(ruta.with_suffix(".lock")), timeout=5), ruta.open("a", encoding="utf-8") as archivo:
        if archivo.tell() == 0:
            archivo.write(f"{CABECERA} · Luna\n\n")
        archivo.write(f"Tú:\n{pregunta}\n\nLuna:\n{respuesta}\n\n")
