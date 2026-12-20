"""Rutas de Luna sin letra de disco fija (2026-12-16, "organiza bien ese disco")."""
import json

from luna import nucleo, rutas


def test_carpetas_salen_de_donde_esta_luna():
    assert rutas.SISTEMA.name and (rutas.SISTEMA / "luna" / "rutas.py").is_file()
    assert rutas.BASE == rutas.SISTEMA.parent
    assert rutas.PROGRAMAS.parent == rutas.DATOS.parent == rutas.BASE


def test_expandir_y_contraer(tmp_path):
    base = tmp_path / "Luna"
    cfg = {"a": "{luna}\\Datos\\Sensores", "b": ["{luna}\\Respaldos", "D:\\Documentos"], "c": 3}
    abierto = rutas.expandir(cfg, base)
    assert abierto["a"] == str(base) + "\\Datos\\Sensores" and abierto["b"][1] == "D:\\Documentos"
    assert rutas.contraer(abierto, base) == cfg
    assert rutas.contraer(str(base) + "x", base) == str(base) + "x"  # otra carpeta que empieza igual: no se toca


def test_config_guarda_con_marca(tmp_path, monkeypatch):
    monkeypatch.setattr(rutas, "BASE", tmp_path)
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps({"x": "{luna}\\Datos"}), encoding="utf-8")
    cfg = nucleo.cargar_config(ruta)
    assert cfg["x"] == str(tmp_path) + "\\Datos"
    nucleo.guardar_config(cfg, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8"))["x"] == "{luna}\\Datos"


def test_config_real_sin_letras_de_luna():
    texto = nucleo.RUTA_CONFIG.read_text(encoding="utf-8")
    assert "E:\\\\IA" not in texto and "E:\\\\Datos" not in texto
