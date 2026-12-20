"""Lo único que el panel de Rainmeter puede ejecutar de MiSistema (lista de hábitos):

    pythonw habitos_panel.py marcar <n>   -> palomea / despalomea hoy el hábito n de la lista
    pythonw habitos_panel.py agregar      -> crea el hábito escrito en el panel

Lo que escribiste no viaja en la línea de comandos: Rainmeter lo guarda en habitos_entrada.ini y aquí se lee y se
limpia (solo letras, números y signos simples, máx. 30). Sin IA: es instantáneo.
"""
import configparser
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # se corre como archivo, no como módulo

from luna import asistente, nucleo  # noqa: E402


def entradas():
    """Rainmeter solo escribe dentro de su carpeta de skins: un habitos_entrada.ini junto a cada panel."""
    from luna.herramientas import diseno
    return list((diseno._carpeta_skins() / "MiSistema").glob("*/habitos_entrada.ini"))


def _leer(f):
    for cod in ("utf-16", "utf-8-sig"):
        try:
            ini = configparser.ConfigParser(interpolation=None)
            ini.read_string(f.read_text(encoding=cod))
            return ini.get("Nuevo", "Nombre", fallback="")
        except (UnicodeError, configparser.Error):
            continue
    return ""


def main(args):
    cfg = nucleo.cargar_config()
    if args[:1] == ["marcar"] and len(args) == 2 and args[1].isdigit():
        asistente.alternar_hoy(cfg, int(args[1]))
    elif args[:1] == ["agregar"]:
        for f in entradas():
            asistente.crear_habito(cfg, _leer(f))
            f.write_text("[Nuevo]\nNombre=\n", encoding="utf-16")
    asistente.actualizar_widget(cfg)


if __name__ == "__main__":
    main(sys.argv[1:])
