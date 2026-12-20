"""El Neon75 se detecta y Luna baja V HUB del catálogo oficial, no abre una página sin instalador."""
import json

import pytest

from luna import perifericos


def test_el_neon75_pide_vhub_y_no_una_pagina_vacia():
    app = next(a for a in perifericos.APPS if a["busca"] == "neon75")
    assert app["modo"] == "vhub"
    assert app["catalogo"] == "https://www.vgnlab.com.cn/api/drive/sites"
    assert app["zip"].startswith("https://cdn.vgnclub.com/")
    assert app["firma"] and app["firma"] != "FIRMA_PENDIENTE"


def test_el_catalogo_oficial_elige_el_zip_de_vhub(monkeypatch):
    catalogo = {"data": [
        {"type": 2, "url": "https://cdn.vgnclub.com/device/download/win32/2.4.11/VGN_HUB_2.4.11.exe"},
        {"type": 4, "url": "https://cdn.vgnclub.com/vgn/driver/vhub/VGN_VHUB_4.0.11.zip"},
    ]}

    class Resp:
        def read(self):
            return json.dumps(catalogo).encode()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: Resp())
    app = next(a for a in perifericos.APPS if a["busca"] == "neon75")
    assert perifericos._enlace_oficial(app).endswith("VGN_VHUB_4.0.11.zip")


def test_si_falta_el_driver_del_teclado_lo_reporta(monkeypatch):
    monkeypatch.setattr(perifericos, "detectar", lambda cfg=None: {
        "aparatos": [{"nombre": "VGN Neon75 Keyboard"}], "audio": []})
    monkeypatch.setattr(perifericos, "_instaladas", lambda: "attack shark")
    faltan = perifericos.apps_faltantes()
    assert [a["app"] for a in faltan] == ["VGN V HUB"]


def test_detecta_antes_de_instalar_y_reutiliza_vhub(monkeypatch):
    from luna import vhub_teclado
    monkeypatch.setattr(vhub_teclado, "_rutas", lambda: [])
    assert "No encontré" in perifericos.bajar_y_configurar()

    monkeypatch.setattr(vhub_teclado, "_rutas", lambda: ["neon75"])
    monkeypatch.setattr(vhub_teclado, "configurar", lambda: "lectura HID confirmada")
    monkeypatch.setattr(perifericos, "_vhub_instalado", lambda: True)
    monkeypatch.setattr(perifericos, "_bajar_e_instalar", lambda a: pytest.fail("ya está instalado"))
    assert perifericos.bajar_y_configurar() == "lectura HID confirmada"

    instalado = False

    def instalar(app):
        nonlocal instalado
        assert app["busca"] == "neon75"
        instalado = True
        return "instalado en silencio"

    monkeypatch.setattr(perifericos, "_vhub_instalado", lambda: instalado)
    monkeypatch.setattr(perifericos, "_bajar_e_instalar", instalar)
    assert perifericos.bajar_y_configurar() == "V HUB: instalado en silencio. lectura HID confirmada"
