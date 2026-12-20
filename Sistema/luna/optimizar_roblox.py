"""Ajustes de Roblox que la IA cambia sola (2026-12-10; usuario: "no lo puede cambiar la IA" -> sí).

Archivo: %LOCALAPPDATA%\\Roblox\\GlobalBasicSettings_13.xml (ajustes del menú de Roblox, local). Roblox lo
reescribe al salir: solo se cambia con Roblox CERRADO, con respaldo, y se comprueba.
- FramerateCap: el tope de FPS en número (-1 = por defecto, 60 medido en Rivals 2026-12-10). Roblox soporta
  oficialmente hasta 240 (staff en devforum "roblox-caps-fps-at-240..."): la IA no pasa de 240.
- SavedQualityLevel / GraphicsQualityLevel: 0 = automático, 1-10 = manual.
No se usan Fast Flags fuera de la lista permitida por Roblox ni "desbloqueadores" de FPS.
"""
import re
import shutil
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import psutil

XML = Path.home() / "AppData" / "Local" / "Roblox" / "GlobalBasicSettings_13.xml"
PROCESO = "RobloxPlayerBeta.exe"
TOPE_MAX = 240
FPS_SIN_TOPE = 0
FPS_PARA_JUGAR = 60
PERFILES_ROBLOX = {
    "Máximo rendimiento": 1,
    "Competitivo": 2,
    "Rendimiento": 4,
    "Equilibrado": 6,
    "Calidad": 10,
}
PERFIL_ENTRETENIMIENTO = "Equilibrado"
CLAVES = {"FramerateCap": "int", "SavedQualityLevel": "token", "GraphicsQualityLevel": "int", "Fullscreen": "bool",
          "MasterVolume": "float", "MouseSensitivity": "float", "MouseSensitivityFirstPerson": "Vector2",
          "MouseSensitivityThirdPerson": "Vector2"}


def abierto():
    return any((p.info["name"] or "").lower() == PROCESO.lower() for p in psutil.process_iter(["name"]))


def ajustes_perfil(perfil, fps=FPS_PARA_JUGAR):
    calidad = PERFILES_ROBLOX[perfil]
    return {"SavedQualityLevel": calidad, "GraphicsQualityLevel": calidad, "FramerateCap": fps}


def aplicar_perfil(pedido):
    nombres = {nombre.lower().replace("á", "a"): nombre for nombre in PERFILES_ROBLOX}
    nombres["entretenimiento"] = PERFIL_ENTRETENIMIENTO
    perfil = nombres.get(pedido.strip().lower().replace("á", "a"))
    if not perfil:
        return "Perfiles de Roblox disponibles: " + ", ".join((*PERFILES_ROBLOX, "Entretenimiento"))
    cambios = ajustes_perfil(perfil)
    try:
        _, aplicado = aplicar(cambios)
    except (OSError, RuntimeError, ValueError) as error:
        return f"No pude aplicar el perfil de Roblox: {error}"
    if not aplicado:
        return "Roblox no confirmó los ajustes del perfil."
    return f"Roblox: {perfil} aplicado con gráficos {cambios['SavedQualityLevel']}/10 y tope de {FPS_PARA_JUGAR} FPS."


def leer(xml=XML):
    t = xml.read_text(encoding="utf-8", errors="replace")
    return {k: m.group(2) for k in CLAVES if (m := re.search(_patron(k), t, re.DOTALL))}


def _patron(clave):
    tipo = CLAVES[clave]
    return rf'(<{tipo} name="{clave}">)(.*?)(</{tipo}>)'


def aplicar(cambios, xml=XML):
    if abierto():
        raise RuntimeError("Roblox está abierto: lo reescribiría al salir. Ciérralo primero.")
    # 0 = sin tope (usuario 2026-12-10: "que sea ilimitado para hacer una mejor medición"; glitchingdocs: 0 =
    # uncapped). Roblox puede seguir limitando a 240 por su cuenta: la medición lo dirá.
    if "FramerateCap" in cambios and int(cambios["FramerateCap"]) > TOPE_MAX:
        raise ValueError(f"Roblox solo soporta hasta {TOPE_MAX} FPS.")
    t = xml.read_text(encoding="utf-8", errors="replace")
    for k, v in cambios.items():
        t, n = re.subn(_patron(k), lambda m: f"{m[1]}{v}{m[3]}", t, flags=re.DOTALL)
        if n != 1:
            raise RuntimeError(f"No encontré {k} en {xml.name}; no cambié nada.")
    respaldo = xml.with_name(f"GlobalBasicSettings_13.antes-ia-{datetime.now():%Y%m%d-%H%M%S-%f}.xml")
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=xml.parent, delete=False) as archivo:
        temporal = Path(archivo.name)
    try:
        temporal.write_text(t, encoding="utf-8")
        shutil.copy2(xml, respaldo)
        temporal.replace(xml)
    finally:
        temporal.unlink(missing_ok=True)
    despues = leer(xml)
    return respaldo, all(despues.get(k) == str(v) for k, v in cambios.items())
