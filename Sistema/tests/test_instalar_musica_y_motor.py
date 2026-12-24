"""El instalador pone el motor de música y deja de Ollama solo lo que usa la PC (2026-12-23)."""
import pytest

from luna import motor, primer_arranque as pa, rutas


@pytest.fixture
def carpetas(tmp_path, monkeypatch):
    monkeypatch.setattr(rutas, "INSTALAR", tmp_path / "Instalar")
    monkeypatch.setattr(rutas, "PROGRAMAS", tmp_path / "Programas")
    return tmp_path


def test_pone_y_actualiza_el_motor_de_musica(carpetas):
    origen = carpetas / "Instalar" / "LunaMusica"
    (origen / "data").mkdir(parents=True)
    (origen / "LunaMusica.exe").write_bytes(b"nuevo")
    (origen / "data" / "app.so").write_bytes(b"x")
    destino = carpetas / "Programas" / "LunaMusica"
    destino.mkdir(parents=True)
    (destino / "LunaMusica.exe").write_bytes(b"viejo")
    assert "Puse el motor de música" in pa._luna_musica()
    assert (destino / "LunaMusica.exe").read_bytes() == b"nuevo" and (destino / "data" / "app.so").is_file()


def test_sin_motor_de_musica_moon_sigue(carpetas):
    assert "Falta el motor de música" in pa._luna_musica()
    assert not (carpetas / "Programas").exists()


def test_recorta_ollama_sin_detener_la_instalacion(monkeypatch):
    monkeypatch.setattr(motor, "sobra", lambda cfg: ("cuda_v13", ["rocm"]))
    monkeypatch.setattr(motor, "recortar", lambda cfg, confirmar: ("Aparté rocm.", confirmar()))
    assert pa._recortar_ollama({}) == " Aparté rocm."
    monkeypatch.setattr(motor, "sobra", lambda cfg: (None, []))
    assert pa._recortar_ollama({}) == ""

    def truena(cfg):
        raise OSError("en uso")
    monkeypatch.setattr(motor, "sobra", truena)
    assert "sin recortar: en uso" in pa._recortar_ollama({})
