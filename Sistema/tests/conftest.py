import os

import pytest


@pytest.fixture(autouse=True)
def config_windows_temporal(tmp_path, monkeypatch):
    """Ninguna prueba escribe en el config/windows real (historial, bitácora, diseno.json)."""
    if os.name != "nt":
        return
    from luna import plataforma_musica
    from luna.herramientas import diseno, sistema, widgets_fondo
    carpeta = tmp_path / "config_windows"
    monkeypatch.setattr(sistema, "CARPETA", carpeta)
    monkeypatch.setattr(diseno, "CARPETA", carpeta)
    monkeypatch.setattr(widgets_fondo, "GUSTOS", tmp_path / "luna_gustos.json")
    monkeypatch.setattr(widgets_fondo, "ADAPTADO", tmp_path / "luna_fondo_adaptado.json")
    monkeypatch.setattr(diseno, "escritorio", lambda: (0, 0, 1920, 1080))  # mismas pruebas con cualquier monitor
    monkeypatch.setattr(plataforma_musica, "propia", lambda: False)  # test_motor_propio.py prueba lo contrario
