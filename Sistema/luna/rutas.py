"""Dónde vive todo lo de Luna (2026-12-16, "organiza bien ese disco ya que la configuración que tenemos es la que
quiero que tenga Luna en las computadoras con todo y programas que Luna ocupa").

Luna es UNA carpeta (en esta PC, E:\\Luna) que se puede llevar a otra computadora:
  Sistema\\    el código de Luna, su .venv y config.json (este archivo está en Sistema\\luna\\)
  Programas\\  FanControl, OpenRGB, LibreHardwareMonitor, Ollama, Lively-cli e instaladores (PawnIO)
  Modelos\\    los modelos de Ollama (OLLAMA_MODELS)
  Datos\\      Asistente, Memoria, Sensores y Windows (diseño, bitácora, estado del panel)
  Fuentes\\    el código de Norbanner que Luna parcha y compila
  Respaldos\\  lo que Luna respalda antes de cambiar algo
  Instalar\\   el instalador para otra PC
  Moon\\       el código de Moon tal como viene en el repositorio de Luna (de ahí sale Fuentes)

Nada aquí es una letra de disco fija: todo sale de dónde está este archivo. En config.json las rutas se escriben con
{luna} (p. ej. "{luna}\\Datos\\Sensores"); cargar_config lo cambia por la carpeta real y guardar_config lo regresa.
"""
import os
from pathlib import Path

SISTEMA = Path(__file__).resolve().parent.parent
BASE = SISTEMA.parent
PROGRAMAS = BASE / "Programas"
MODELOS = BASE / "Modelos"
DATOS = BASE / "Datos"
FUENTES = BASE / "Fuentes"
RESPALDOS = BASE / "Respaldos"
INSTALAR = BASE / "Instalar"
MOON = BASE / "Moon"  # el código de Moon que viene en el repositorio de Luna (2026-12-21)
MARCA = "{luna}"
# La pantalla de carga del instalador (Instalar-Luna.ps1) y el primer arranque se hablan aquí: avance.json (+ la
# respuesta a las preguntas y un latido de la pantalla). Fuera de la carpeta de Luna: existe antes de descargarla.
INSTALACION = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Luna" / "instalacion"


def expandir(valor, base=None):
    """Cambia {luna} por la carpeta real en todo el config (textos dentro de dicts y listas)."""
    base = str(base or BASE)
    if isinstance(valor, str):
        return valor.replace(MARCA, base)
    if isinstance(valor, dict):
        return {k: expandir(v, base) for k, v in valor.items()}
    if isinstance(valor, list):
        return [expandir(v, base) for v in valor]
    return valor


def contraer(valor, base=None):
    """Lo contrario de expandir, para guardar config.json sin la letra del disco."""
    base = str(base or BASE)
    if isinstance(valor, str):
        if valor.casefold().startswith(base.casefold()) and (len(valor) == len(base) or valor[len(base)] in "\\/"):
            return MARCA + valor[len(base):]
        return valor
    if isinstance(valor, dict):
        return {k: contraer(v, base) for k, v in valor.items()}
    if isinstance(valor, list):
        return [contraer(v, base) for v in valor]
    return valor
