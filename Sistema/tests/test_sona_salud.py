"""Métricas y fallos de Sona para Ollama (2026-12-23): sin Ollama, sin Sona y sin tocar los archivos de verdad."""
import json

import pytest

from luna import sona_salud as ss

A, B = ("Time", "Pink Floyd"), ("Drive", "Incubus")


class V:
    mal = False

    def colgada(self):
        return self.mal

    def pid(self):
        return 0


@pytest.fixture
def s(monkeypatch, tmp_path):
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "CARPETA", tmp_path)
    monkeypatch.setattr(ss, "METRICAS", tmp_path / "m.json")
    reloj, dichas = [1e9], []
    monkeypatch.setattr(ss.time, "time", lambda: reloj[0])

    def preguntar(cfg, fallo, metricas, opciones):
        dichas.append((fallo, list(opciones)))
        return opciones[0], "el botón no respondió"
    x = ss.Salud({}, preguntar, lambda: reloj[0], aparte=False)
    x.reloj, x.dichas, x.v = reloj, dichas, V()

    def pasa(segundos, *a, **k):
        ordenes = []
        for _ in range(int(segundos)):
            reloj[0] += 1
            if o := x.mira(x.v, *a, **k):
                ordenes.append(o)
        return ordenes
    x.pasa = pasa
    return x


def test_si_todo_va_bien_no_despierta_a_ollama_y_moon_recibe_las_metricas(s):
    s.pasa(2, A, True, "cancion", False)
    assert s.pasa(300, A, True, "video", True, True) == [] and s.dichas == []
    d = json.loads(ss.METRICAS.read_text(encoding="utf-8"))
    assert d["fallo"] is None and d["linea"].startswith("Sona: bien · video en") and d["metricas"]["cancion"] == "Time"


def test_una_cancion_sin_video_no_es_un_fallo(s):
    assert s.pasa(120, A, True, "sin_video", False) == [] and s.dichas == []


def test_ollama_corrige_y_lo_que_funciono_no_lo_vuelve_a_preguntar(s):
    assert s.pasa(25, A, True, "cancion", False) == ["repetir_video"]
    s.pasa(3, A, True, "video", True)
    assert ss._leer(ss._lecciones())["sin_video"][-1]["bien"] is True
    assert s.pasa(25, B, True, "cancion", False) == ["repetir_video"] and len(s.dichas) == 1
    assert "funcionó" in ss.informe()


def test_lo_que_fallo_no_se_repite_y_al_final_avisa(s):
    assert s.pasa(400, A, True, "cancion", False) == ["repetir_video", "reacomodar_ventana"]
    assert s.dichas[-1] == ("sin_video", ["avisar"]) and s.dicho.startswith("aviso")
    assert "reiniciar_sona" not in s.dichas[0][1]  # cortaría la música


def test_solo_se_reinicia_si_esta_colgada(s):
    s.v.mal = True
    s.pasa(14, A, True, None, False)
    assert s.dichas == [("colgada", ["reiniciar_sona", "avisar"])]


def test_dos_clics_sin_efecto_son_un_fallo_y_uno_bueno_lo_cierra(s):
    ss.anotar("clic", False, "Song 2")
    assert s.pasa(3, A, True, "video", True) == []
    ss.anotar("clic", False, "Everlong")
    assert s.pasa(3, A, True, "video", True) == ["reacomodar_ventana"]
    ss.anotar("clic", True, "Drive")
    s.pasa(3, A, True, "video", True)
    assert s.curso is None and ss._leer(ss._lecciones())["clic_falla"][-1]["bien"] is True


def test_sin_ollama_sigue_midiendo(s):
    s._preguntar = lambda *a: 1 / 0
    assert s.pasa(60, A, True, "cancion", False) == [] and "no contestó" in s.dicho


def test_luna_lo_lee_como_registro(s):
    from luna import registros_ia
    s.pasa(6, A, True, "video", True)
    assert "Time" in registros_ia.leer({}, "sona")
