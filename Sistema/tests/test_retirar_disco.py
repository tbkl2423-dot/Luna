"""retirar_disco (2026-12-09): rutas del disco viejo -> carpeta nueva, sin tocar lo demás."""
import pytest

from luna import retirar_disco as rd


@pytest.mark.parametrize("ruta, esperado", [
    (r"D:\Documentos", r"E:\Datos\Documentos"),
    (r"d:\MiSistema\config\windows", r"E:\Datos\MiSistema\config\windows"),
    ("D:\\", "E:\\Datos\\"),
    (r"E:\IA\Sensores", None),
    ("El HDD de D: tiene sectores dañados", None),  # una nota, no una ruta
    (15, None),
])
def test_nueva_ruta(ruta, esperado):
    assert rd.nueva_ruta(ruta, "D", r"E:\Datos") == esperado


def test_cambiar_rutas_en_todo_el_config():
    cfg = {"windows": {"carpeta_config": r"D:\MiSistema\config\windows"},
           "acciones": {"respaldo": {"destino": r"E:\Respaldos", "nota": "movido de D: a E:",
                                     "carpetas": {"documentos": r"D:\Documentos"}}},
           "lista": [r"D:\Videos", "x"]}
    nuevo, cambios = rd.cambiar_rutas(cfg, "D", r"E:\Datos")
    assert nuevo["windows"]["carpeta_config"] == r"E:\Datos\MiSistema\config\windows"
    assert nuevo["acciones"]["respaldo"]["destino"] == r"E:\Respaldos"
    assert nuevo["acciones"]["respaldo"]["nota"] == "movido de D: a E:"
    assert nuevo["lista"] == [r"E:\Datos\Videos", "x"]
    assert len(cambios) == 3 and cfg["lista"][0] == r"D:\Videos"  # el original no se toca


@pytest.mark.parametrize("frase, letra", [
    ("elimina el disco D: del sistema", "D"), ("retira el disco d", "D"), ("quita disco F:", "F"),
    ("quita el disco a otro lado", None), ("cambia el diseño", None),
])
def test_pedido(frase, letra):
    m = rd.PEDIDO.search(frase)
    assert (m.group(2).upper() if m else None) == letra


def test_rescate_previo_toma_el_mas_nuevo(tmp_path):
    import os
    import time
    a, b = tmp_path / "D-rescate-2026-12-09", tmp_path / "rescate-D"
    a.mkdir(), b.mkdir()
    os.utime(a, (time.time() - 100,) * 2)
    (tmp_path / "rescate-E").mkdir()
    assert rd.rescate_previo("D", tmp_path) == b
    assert rd.rescate_previo("F", tmp_path) is None


def test_no_retira_el_disco_de_windows(monkeypatch):
    monkeypatch.setenv("SystemDrive", "C:")
    assert "disco de Windows" in rd.correr("C", confirmar=lambda p: True)
    assert "mismo disco" in rd.correr("E", r"E:\Datos", confirmar=lambda p: True)
