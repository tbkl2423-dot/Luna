"""Nuestra Sona como motor de Música, conectada a Moon (2026-12-23). No abre nada ni toca los archivos reales."""
import json
import time

import pytest

from luna import estilo_musica, explorar_musica as em, fila_musica, perfil_musica, plataforma_musica as pm, sona_salud, sona_video as sv


@pytest.fixture
def propia(monkeypatch):
    monkeypatch.setattr(pm, "propia", lambda: True)
    monkeypatch.setattr(pm, "_lanzar", lambda: pytest.fail("Luna ya no abre la otra Sona"))


def test_la_otra_sona_ni_se_abre_ni_se_sigue(propia):
    assert pm.instalada() and "Moon" in pm.abrir()
    assert pm.es_sona("LunaMusica.exe") and not pm.es_sona("Sona.exe")


def test_usar_las_piezas_es_estar_en_musica():
    assert perfil_musica.clasificar("LUNA_MUSICA_WINDOW", "Luna Musica") == "musica"


def test_la_fila_sale_de_lo_que_escribe_sona(tmp_path):
    f = tmp_path / "cola.json"
    assert fila_musica.leer_propia(f) is None
    f.write_text(json.dumps({"actual": 0, "canciones": [{"titulo": "Uno", "artista": "A, B", "album": "", "dura": 65}]}), encoding="utf-8")
    assert fila_musica.leer_propia(f) == [("Uno", "A, B", "", "1:05")]
    f.write_text('{"canciones": [{"titulo"', encoding="utf-8")
    assert fila_musica.leer_propia(f) is None


def test_acompana_sin_tocar_ninguna_ventana_y_lee_otra_cuenta(propia, monkeypatch, tmp_path):
    monkeypatch.setattr(em, "ORDEN", tmp_path / "orden.json")
    monkeypatch.setattr(em, "ESTADO", tmp_path / "estado.json")
    monkeypatch.setattr(sv, "ESTADO", tmp_path / "video.json")
    monkeypatch.setattr(sv, "Ventana", lambda *a: pytest.fail("no hay ventana que cuidar"))
    monkeypatch.setattr(pm, "lista", lambda: [{"id": "sona", "nombre": "Sona"}, {"id": "spotify", "nombre": "Spotify"}])
    em.ORDEN.write_text('{"n": 1, "orden": "plataforma", "dato": "spotify"}', encoding="utf-8")  # una vieja no cuenta
    vueltas, leidas = [], []

    class Lectura:
        def __init__(self, cual, cambiar, anterior):
            leidas.append((cual, cambiar, anterior is not None))

        def start(self):
            pass

        def parar(self):
            leidas.append("parar")

        def join(self, t):
            pass
    monkeypatch.setattr("luna.musica_web.Lectura", Lectura)

    def dormir(_):
        vueltas.append(1)
        if len(vueltas) == 2:
            em.ORDEN.write_text(json.dumps({"n": 2, "orden": "buscar", "dato": "x"}), encoding="utf-8")
        if len(vueltas) == 4:
            em.ORDEN.write_text(json.dumps({"n": 3, "orden": "plataforma", "dato": "spotify"}), encoding="utf-8")
    perfil = type("P", (), {"mira": lambda self: None})()
    sv.acompanar(lambda: len(vueltas) < 9, lambda: None, perfil, dormir)
    assert len(vueltas) == 9 and leidas == [("spotify", False, False), "parar"]  # sigue con Sona todo el tiempo
    assert len(em.leer_json(em.ESTADO)["plataformas"]) == 2 and sv.ESTADO.is_file()


def test_ollama_lee_sus_registros(tmp_path):
    assert "no se ha abierto" in sona_salud.informe_propio(tmp_path)
    (tmp_path / "luna_musica_motor.json").write_text(json.dumps({"cuando": time.time() * 1000, "fase": "playing", "titulo": "Uno", "puente": "http://127.0.0.1:1/clave"}), encoding="utf-8")
    (tmp_path / "luna_musica_errores.jsonl").write_text('{"cuando": "2026-12-23T17:00:00", "donde": "reproduccion", "error": "sin red"}\n', encoding="utf-8")
    t = sona_salud.informe_propio(tmp_path)
    assert "está abierta" in t and "reproduccion: sin red" in t and "clave" not in t


def test_luna_tambien_viste_las_piezas():
    assert estilo_musica.validar({"sona_opaco": 40, "menu_x": -10, "sona_buscador": False}) is None
    assert estilo_musica.validar({"sona_opaco": 400})
    d = estilo_musica.con_cambios(estilo_musica.leer(estilo_musica.Path("no-existe.json")), {"menu_x": -10, "cola_y": 0})
    assert d["mover"] == {"menu_x": -10} and "menu_x" not in d