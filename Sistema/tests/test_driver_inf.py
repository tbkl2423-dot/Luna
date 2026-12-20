import pytest

from luna import drivers, vhub_teclado


def test_el_inf_usa_windows_y_configura_el_dispositivo_con_integracion(monkeypatch, tmp_path):
    inf = tmp_path / "Paquete con espacios.inf"
    inf.touch()

    def ejecutar(script):
        assert "Paquete con espacios.inf" in script
        assert " /install" in script
        assert " /reboot" not in script
        return "", {"codigo": 0, "dispositivos": [
            {"id": r"HID\VID_3151&PID_502D", "nombre": "Teclado", "version": "1.2",
             "proveedor": "VGN", "firmado": True},
            {"id": r"PCI\VEN_1234", "nombre": "Audio", "version": "9.0",
             "proveedor": "Otro fabricante", "firmado": True},
        ]}

    monkeypatch.setattr(drivers, "como_admin", ejecutar)
    monkeypatch.setattr(vhub_teclado, "configurar", lambda: "LED gestionados por Luna")
    texto = drivers.instalar_inf(inf)
    assert "LED gestionados por Luna" in texto
    assert "Otro fabricante" in texto


def test_el_inf_distingue_paquete_sin_cambios_y_rechazo(monkeypatch, tmp_path):
    inf = tmp_path / "otro.inf"
    inf.touch()
    monkeypatch.setattr(drivers, "como_admin", lambda _: ("", {"codigo": 0}))
    assert "no registró cambios" in drivers.instalar_inf(inf)
    monkeypatch.setattr(drivers, "como_admin", lambda _: ("Paquete rechazado", {"codigo": 5}))
    assert "Paquete rechazado" in drivers.instalar_inf(inf)
    monkeypatch.setattr(drivers, "como_admin", lambda _: pytest.fail("un ejecutable no es un INF"))
    assert "archivo .inf" in drivers.instalar_inf(tmp_path / "setup.exe")
