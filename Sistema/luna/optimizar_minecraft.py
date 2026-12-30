"""Perfiles gráficos de Minecraft Java."""
import os
import shutil
from datetime import datetime
from pathlib import Path

import psutil

OPCIONES = Path(os.environ.get("APPDATA", "")) / ".minecraft" / "options.txt"
MAXIMO = {
    # El preajuste Rápido reemplaza varios valores individuales cuando Minecraft lo carga.
    "graphicsPreset": '"custom"',
    "maxFps": "260",
    "enableVsync": "false",
    "renderDistance": "8",
    "simulationDistance": "5",
    "entityDistanceScaling": "0.75",
    "entityShadows": "false",
    "particles": "2",
    "biomeBlendRadius": "0",
    "renderClouds": '"false"',
    "improvedFog": "false",
}
PERFILES = {
    "max-fps": MAXIMO,
    "competitivo": {**MAXIMO, "renderDistance": "12", "entityDistanceScaling": "1.0", "particles": "1"},
    "rendimiento": {**MAXIMO, "renderDistance": "10", "particles": "1"},
    "equilibrado": {**MAXIMO, "renderDistance": "12", "simulationDistance": "8", "entityDistanceScaling": "1.0",
                     "entityShadows": "true", "particles": "1", "biomeBlendRadius": "2",
                     "renderClouds": '"fast"', "improvedFog": "true"},
    "ultra": {**MAXIMO, "renderDistance": "24", "simulationDistance": "12", "entityDistanceScaling": "1.5",
              "entityShadows": "true", "particles": "0", "biomeBlendRadius": "7", "renderClouds": '"true"',
              "improvedFog": "true", "ao": "true", "mipmapLevels": "4"},
}


def leer(ruta=OPCIONES):
    return dict(linea.split(":", 1) for linea in ruta.read_text(encoding="utf-8").splitlines() if ":" in linea)


def es_cliente_java(argumentos):
    for i, argumento in enumerate(argumentos):
        # Prism/MultiMC no ponen la clase del juego en la línea de comandos: arrancan su EntryPoint y le pasan
        # el resto por stdin (2026-12-14: el modpack "My World" no activaba el modo juego).
        if argumento in {"net.minecraft.client.main.Main", "net.fabricmc.loader.impl.launch.knot.KnotClient",
                         "org.quiltmc.loader.impl.launch.knot.KnotClient",
                         "org.prismlauncher.EntryPoint", "org.multimc.EntryPoint"}:
            return True
        if argumento == "--gameDir" and i + 1 < len(argumentos) and Path(argumentos[i + 1]).name.lower() == ".minecraft":
            return True
    return False


def proceso_minecraft():
    for proceso in psutil.process_iter(["name"]):
        if (proceso.info["name"] or "").lower() != "javaw.exe":
            continue
        try:
            if es_cliente_java(proceso.cmdline()):
                return proceso
        except psutil.Error:
            continue
    return None


def comprobar_perfil(perfil="max-fps", ruta=OPCIONES):
    esperado = PERFILES[perfil]
    proceso = proceso_minecraft()
    actual = leer(ruta)
    diferencias = {k: {"guardado": actual.get(k), "esperado": v} for k, v in esperado.items() if actual.get(k) != v}
    return {"perfil": perfil, "minecraft_abierto": proceso is not None, "perfil_guardado_correcto": not diferencias,
            "inicio": datetime.fromtimestamp(proceso.create_time()).isoformat(timespec="seconds") if proceso else None,
            "ajustes": {k: actual.get(k) for k in esperado}, "diferencias": diferencias}


def aplicar_perfil(perfil="max-fps", ruta=OPCIONES):
    """Valores fijos: solo como escala igual para comparar mediciones. Para jugar decide Ollama (juegos_ia.py)."""
    return aplicar_valores(PERFILES[perfil], perfil, ruta)


def aplicar_valores(esperado, perfil="ia", ruta=None):
    """Escribe esos ajustes con respaldo y comprueba. None = ya estaban así."""
    ruta = ruta or OPCIONES
    if proceso_minecraft():
        raise RuntimeError("Minecraft Java está abierto y guarda sus ajustes al cerrar.")
    texto = ruta.read_text(encoding="utf-8")
    actuales = leer(ruta)
    faltan = esperado.keys() - actuales.keys()
    if faltan:
        raise RuntimeError("La versión de Minecraft no expone estos ajustes: " + ", ".join(sorted(faltan)))
    if all(actuales[clave] == valor for clave, valor in esperado.items()):
        return None
    respaldo = ruta.with_name(f"options.antes-{perfil}-{datetime.now():%Y%m%d-%H%M%S-%f}.txt")
    shutil.copy2(ruta, respaldo)
    lineas = []
    for linea in texto.splitlines(keepends=True):
        clave, _, _ = linea.partition(":")
        lineas.append(f"{clave}:{esperado[clave]}\n" if clave in esperado else linea)
    temporal = respaldo.with_suffix(".tmp")
    try:
        temporal.write_text("".join(lineas), encoding="utf-8")
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)
    ahora = leer(ruta)
    if any(ahora.get(clave) != valor for clave, valor in esperado.items()):
        raise RuntimeError(f"Minecraft no conservó el perfil {perfil} en options.txt.")
    return respaldo
