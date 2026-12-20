"""2026-12-18, escritorio Juego: GPU y tipos de disco en el widget de sistema, iconos del sistema y chat para tests."""
import json
from pathlib import Path

from luna import chat_agentes, prueba_stream, widgets_datos
from luna.herramientas import widgets_luna

RS = Path(__file__).resolve().parents[1] / "luna" / "norbanner_panel" / "luna_widgets.rs"


def test_tipo_de_cada_disco():
    assert widgets_datos.tipo_disco("SSD", "NVMe") == "NVMe"
    assert widgets_datos.tipo_disco("SSD", "SATA") == "SSD"
    assert widgets_datos.tipo_disco("HDD", "SATA") == "HDD"
    assert widgets_datos.tipo_disco("Unspecified", "USB") == "USB"
    assert widgets_datos.tipo_disco("Unspecified", "SATA") == ""


def test_tipos_por_letra_lee_powershell_y_guarda_una_hora(monkeypatch):
    widgets_datos._TIPOS.update(t=-1e9, letras={})
    salida = json.dumps([{"letras": ["C:"], "tipo": "SSD", "bus": "NVMe"},
                         {"letras": ["D:", "F:"], "tipo": "HDD", "bus": "SATA"}])
    llamadas = []
    assert widgets_datos.tipos_por_letra(lambda: llamadas.append(1) or salida) == {"C:": "NVMe", "D:": "HDD", "F:": "HDD"}
    widgets_datos.tipos_por_letra(lambda: llamadas.append(1) or salida)
    assert len(llamadas) == 1


def test_cada_widget_tiene_nombre_en_el_mensaje(monkeypatch):
    # FALLÓ ('sistema_norbanner') el 2026-12-18: el widget se puso pero el mensaje no tenía su nombre.
    import inspect
    fuente = inspect.getsource(widgets_luna.ejecutar)
    for nombre in widgets_luna.TIPOS:
        assert f'"{nombre}"' in fuente, nombre


def test_el_chat_hace_los_tests_sin_el_9b(monkeypatch):
    monkeypatch.setattr(prueba_stream, "correr", lambda cfg, texto="": "TEST HECHO")
    nunca = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe llamar al 9B"))
    r, pendiente = chat_agentes.responder_luna({}, {}, "haz un test de stream", atender=nunca, charlar=nunca)
    assert r == "TEST HECHO" and pendiente is None


def test_iconos_de_la_bandeja_primero_la_foto_de_windows():
    texto = RS.read_text(encoding="utf-8")
    assert texto.count("if let Some(icon) = &app.icon {") == 2
    assert "if let Some(icon) = ui.state.icons.get(&app.path) {\n            ui.p.image_fit(state::image_key(&app.path), &icon, icon_rect);\n        } else if let Some(icon) = &app.icon" not in texto
