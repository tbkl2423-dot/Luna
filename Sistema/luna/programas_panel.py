"""Lo que ejecuta la × de la tarjeta "programas en ejecución" del panel de Rainmeter:

    pythonw programas_panel.py cerrar <n> <versión>   -> cierra el programa n de la lista que estaba a la vista
    pythonw programas_panel.py abrir <n> <versión>    -> lo abre (clic izquierdo en su ícono)
    pythonw programas_panel.py menu <n> <versión>     -> menú Abrir / Cerrar / Abrir ubicación (clic derecho)

Solo números en la línea de comandos (nada de texto escrito). La versión evita cerrar otro programa si la lista
cambió justo al dar clic (ver uso.cerrar_programa). Sin IA: es instantáneo.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # se corre como archivo, no como módulo

from luna import nucleo, uso  # noqa: E402


def main(args):
    if len(args) == 3 and args[0] in ("cerrar", "abrir", "menu") and args[1].isdigit() and args[2].isdigit():
        cfg = nucleo.cargar_config()
        accion = {"cerrar": uso.cerrar_programa, "abrir": uso.abrir_programa, "menu": uso.menu_programa}[args[0]]
        r = accion(cfg, int(args[1]), args[2])
        from luna import vigia
        vigia._log(cfg, f"panel: {r}")


if __name__ == "__main__":
    main(sys.argv[1:])
