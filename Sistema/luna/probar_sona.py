"""Entorno para probar Sona a mano (2026-12-23).

Usuario: "quiero probar Sona personalmente, ábrelo, un entorno para probarlo y escucharlo, dame la opción de salirme
cuando quiera". Abre Sona, pone el escritorio Música con el diseño Sona y deja una ventanita siempre a la vista para
cambiar de diseño o salir. Al salir (botón, X, Esc o cerrar Sona) vuelven el escritorio y el diseño que había; lo que
personalizó en cada diseño se conserva. No desinstala nada.

  python -m luna.probar_sona"""
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path

from . import estilo_musica, sona
from .herramientas import norbanner

EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Sona" / "Sona.exe"
CANDADO = "Local\\LunaProbarSona"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def pids():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Sona.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       timeout=10, creationflags=SIN_VENTANA)
    return [int(x.split('","')[1]) for x in r.stdout.splitlines() if x.lower().startswith('"sona.exe"')]


class Prueba:
    """Lo que se cambia para la prueba y cómo se regresa."""

    def __init__(self):
        self.estilo = estilo_musica.leer()["estilo"]
        self.foto = norbanner.foto_escritorio()
        self.la_abri = False
        self.terminada = False

    def empezar(self):
        if not pids():
            subprocess.Popen([str(EXE)], cwd=EXE.parent)
            self.la_abri = True
        self.diseno("sona")
        norbanner.aplicar_escritorio("Música")

    def diseno(self, nombre):
        estilo_musica.ejecutar(estilo=nombre)

    def salir(self):
        """Una sola vez. Cada paso va aparte: si uno falla, los demás se hacen igual."""
        if self.terminada:
            return
        self.terminada = True
        for paso in (self._cerrar_sona, lambda: self.diseno(self.estilo), lambda: norbanner.aplicar_foto(self.foto)):
            try:
                paso()
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as e:
                print(f"Prueba de Sona: {e}", file=sys.stderr)

    def _cerrar_sona(self):
        if self.la_abri:  # como con su X (sin /F); si ya estaba abierta antes, se queda
            for pid in pids():
                subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, timeout=10, creationflags=SIN_VENTANA)


def ventana(prueba):
    raiz = tk.Tk()
    raiz.title("Probando Sona")
    raiz.configure(bg="#15131c", padx=16, pady=12)
    raiz.attributes("-topmost", True)
    raiz.resizable(False, False)
    letra = dict(bg="#15131c", fg="#f3eee3")
    tk.Label(raiz, text="Inicia sesión en Sona y pon una canción.\nMinimiza Sona para ver el escritorio Música.",
             font=("Segoe UI", 10), justify="left", **letra).pack(anchor="w")
    fila = tk.Frame(raiz, bg="#15131c")
    fila.pack(fill="x", pady=(10, 8))
    boton = dict(font=("Segoe UI", 10, "bold"), relief="flat", bd=0, padx=12, pady=6, cursor="hand2", takefocus=0)
    botones = {}

    def elegir(nombre):
        prueba.diseno(nombre)
        for n, b in botones.items():
            b.configure(bg="#f3eee3" if n == nombre else "#2b2637", fg="#15131c" if n == nombre else "#f3eee3")

    for n in estilo_musica.ESTILOS:
        botones[n] = tk.Button(fila, text=n.capitalize(), command=lambda n=n: elegir(n), **boton)
        botones[n].pack(side="left", padx=(0, 6))
    elegir("sona")

    def salir(_=None):
        raiz.withdraw()
        prueba.salir()
        raiz.destroy()

    tk.Button(raiz, text="Salir de la prueba", command=salir, bg="#8b5cf6", fg="white", **boton).pack(fill="x")
    raiz.protocol("WM_DELETE_WINDOW", salir)
    raiz.bind("<Escape>", salir)
    raiz.update_idletasks()
    raiz.geometry(f"+{raiz.winfo_screenwidth() - raiz.winfo_reqwidth() - 40}+40")
    vista = {"abierta": False}

    def revisar():
        try:
            abierta = bool(pids())
        except (OSError, subprocess.SubprocessError):
            abierta = vista["abierta"]
        if vista["abierta"] and not abierta:  # el usuario cerró Sona: la prueba terminó
            return salir()
        vista["abierta"] = abierta
        sona.tick(lambda t: None)  # sus videos y letras, sin esperar a que reinicie la vigía
        raiz.after(4000, revisar)

    raiz.after(4000, revisar)
    return raiz, salir


def main():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    _candado = k.CreateMutexW(None, False, CANDADO)  # noqa: F841 - vive lo que dure la prueba
    if ctypes.get_last_error() == 183:
        return print("La prueba de Sona ya está abierta.")
    if not EXE.is_file():
        return print("Sona no está instalado.")
    prueba = Prueba()
    try:
        prueba.empezar()
        ventana(prueba)[0].mainloop()
    finally:
        prueba.salir()


if __name__ == "__main__":
    main()
