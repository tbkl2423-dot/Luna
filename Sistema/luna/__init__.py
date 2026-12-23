"""Luna: asistente local que hace tres cosas, y las hace bien: DIAGNOSTICAR, OPTIMIZAR y DISEÑAR tu PC."""
import logging
import os
import warnings

# Mem0 trae telemetría; todo es local.
os.environ.setdefault("MEM0_TELEMETRY", "False")

# Sin consola propia (la vigía corre con pythonw): cada programa de consola que se lance (powershell, tasklist,
# powercfg...) abriría su PROPIA ventana -en Windows 11, Windows Terminal- y le quitaría el foco al juego
# (2026-12-09: dos ventanas en plena partida de Fortnite, que se baja a 30 FPS sin foco). Se ocultan todas.
if os.name == "nt":
    import ctypes
    import subprocess

    if not ctypes.windll.kernel32.GetConsoleWindow():
        _popen_init = subprocess.Popen.__init__

        def _sin_ventana(self, *args, creationflags=0, **kwargs):
            if not creationflags & subprocess.CREATE_NEW_CONSOLE:
                # Con DETACHED_PROCESS Windows ignora CREATE_NO_WINDOW y los hijos del programa abren terminales (2026-12-22).
                creationflags = creationflags & ~subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
            _popen_init(self, *args, creationflags=creationflags, **kwargs)

        subprocess.Popen.__init__ = _sin_ventana

# Avisos internos en inglés (Pydantic, Mem0) que no te sirven: solo se muestran errores.
warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)
