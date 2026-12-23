"""2026-12-22, usuario: "estan saliendo muchas pantallas de la terminal". Luna arrancaba Ollama con CREATE_NO_WINDOW y
DETACHED_PROCESS juntos: Windows ignora el primero, Ollama queda sin consola y cada hijo (llama-server, gpu-discover) abre una."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

LUNA = Path(__file__).resolve().parents[1] / "luna"
solo_windows = pytest.mark.skipif(os.name != "nt", reason="solo Windows")


def test_ningun_programa_se_lanza_con_detached_y_sin_ventana():
    malos = [f"{f.name}:{i}" for f in LUNA.rglob("*.py") for i, x in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"creationflags\s*=[^#]*(0x0?8000008\b|\|\s*0x0*8\b|DETACHED_PROCESS)", x) and "~subprocess.DETACHED_PROCESS" not in x]
    assert malos == []


@solo_windows
@pytest.mark.parametrize("quien", ["ollama_vida", "primer_arranque"])
def test_ollama_arranca_con_consola_oculta(monkeypatch, tmp_path, quien):
    from importlib import import_module
    from luna import apps_luna
    m, vistas = import_module("luna." + quien), []

    def popen(args, **kw):
        vistas.append(kw["creationflags"])
        raise OSError("falso")
    monkeypatch.setattr(m.subprocess, "Popen", popen)
    monkeypatch.setattr(apps_luna, "ollama_exe", lambda cfg: tmp_path / "ollama.exe")
    with pytest.raises(OSError):
        (m.encender if quien == "ollama_vida" else m.arrancar_ollama)({"ollama_url": "http://127.0.0.1:1"})
    assert vistas == [subprocess.CREATE_NO_WINDOW]


@solo_windows
def test_los_nietos_heredan_la_consola_oculta():
    """Un programa lanzado por Luna sin consola propia (como la vigía) debe TENER consola, oculta: así sus hijos no abren otra."""
    nieto = "import ctypes; print(ctypes.windll.kernel32.GetConsoleCP() != 0)"
    codigo = ("import luna, subprocess, sys; print(subprocess.run([sys.executable, '-c', %r], capture_output=True, text=True, "
              "creationflags=0x08000008).stdout)" % nieto)
    r = subprocess.run([sys.executable, "-c", codigo], cwd=LUNA.parent, capture_output=True, text=True, timeout=60,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    assert r.stdout.strip() == "True", r.stderr
