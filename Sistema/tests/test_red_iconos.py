"""Ícono de internet que cambia y íconos de programas en la tarjeta (pedido 2026-12-08)."""
import socket

from luna import sensores
from luna.herramientas import diseno


def test_glifos_por_estado():
    g = sensores.GLIFO_RED
    assert g[("cable", True)] == "" and g[("wifi", True)] == ""
    assert g[("cable", False)] != g[("cable", True)] and g[(None, False)] == ""


def test_sin_red(monkeypatch):
    class Roto:
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def connect(self, *a): raise OSError("sin ruta")
    monkeypatch.setattr(socket, "socket", Roto)
    assert sensores.estado_red() == (None, False)


def test_panel_dibuja_iconos_y_red():
    w = {"id": "p1", "tipo": "panel", "x": 0, "y": 0, "color": "#7FD13B",
         "tarjetas": ["ajustes", {"titulo": "Programas", "dato": "programas_abiertos", "forma": "texto", "ancha": True}]}
    ini = diseno.panel_ini(w)
    assert "[mRed]" in ini and "MeasureName=mRed" in ini
    assert "[mIco10]" in ini and "MeasureName=mIco1\n" in ini
    # los íconos se esconden con el panel (antes se quedaban flotando)
    assert "Meter=Image\nGroup=Tarjetas\nHidden=1\nMeasureName=mIco1" in ini
    assert " abrir 1 " in ini and "Cerrar1]" not in ini
    assert " menu 1 [mProgVer]" in ini and " cerrar 1 " not in ini  # clic derecho = menú, no cerrar directo
    assert "RightMouseUpAction=[!SetVariable Escribiendo 1]" in ini  # el panel no se esconde con el menú abierto


def test_bandeja_solo_corriendo_y_cierre_por_exe(monkeypatch, tmp_path):
    from luna import uso

    class P:
        def __init__(self, exe): self.info = {"exe": exe}
    monkeypatch.setattr(uso, "_rutas_bandeja", lambda: [(r"C:\Steam\steam.exe", "Steam - Sincronizando"),
                                                        (r"C:\Windows\System32\SecurityHealthSystray.exe", ""),
                                                        (r"C:\Epic\Epic.exe", "Epic")])
    monkeypatch.setattr(uso.psutil, "process_iter", lambda *a: [P(r"C:\Steam\steam.exe"),
                                                                P(r"C:\Windows\System32\SecurityHealthSystray.exe")])
    monkeypatch.setattr(uso, "_nombre_producto", lambda e: "")
    b = uso.programas_bandeja()
    assert [g["producto"] for g in b] == ["Steam", "SecurityHealthSystray"]
    assert all(g["clave"] == g["exe"].lower() for g in b)  # cerrar por .exe exacto, nunca System32 entero
