"""2026-12-18 "se trabo el escritorio": un aviso de Norbanner sin contestar ("Problema con el acceso directo" de
Roblox) deja el menú pegado. Luna lo detecta y, tras la gracia, lo cierra con No (nunca Sí: borraría)."""
import os
import subprocess
import sys
import time

import pytest

from luna.herramientas import reparar


def test_espera_la_gracia_antes_de_cerrar(monkeypatch):
    aviso = (1, "Problema con el acceso directo", "¿Desea eliminar el acceso directo?", {"Sí": 2, "No": 3})
    monkeypatch.setattr(reparar, "dialogos_trabados", lambda exes=(): [aviso])
    cerrados = []
    monkeypatch.setattr(reparar, "cerrar_dialogos", lambda exes=(), d=None: cerrados.extend(d) or ["cerrado"])
    reparar._VISTOS.clear()
    assert reparar.vigilar_dialogos(30, ahora=100.0) == ""  # recién visto: tiempo para que lo contestes tú
    assert reparar.vigilar_dialogos(30, ahora=120.0) == ""
    assert reparar.vigilar_dialogos(30, ahora=131.0) == "cerrado" and cerrados == [aviso]


@pytest.mark.skipif(os.name != "nt", reason="ventanas de Windows")
def test_aviso_real_se_contesta_con_no():
    codigo = ("import ctypes,sys; sys.exit(ctypes.windll.user32.MessageBoxW(0, 'prueba de Luna: ¿Desea eliminar el "
              "acceso directo?', 'Problema con el acceso directo', 4))")
    p = subprocess.Popen([sys.executable, "-c", codigo])
    try:
        exe = (os.path.basename(sys.executable).lower(),)
        for _ in range(40):
            if reparar.dialogos_trabados(exe):
                break
            time.sleep(0.1)
        hecho = reparar.cerrar_dialogos(exe)
        assert hecho and p.wait(5) == 7  # 7 = No
    finally:
        if p.poll() is None:
            p.kill()
