"""La prueba de Sona deja todo como estaba al salir (2026-12-23). Sin abrir Sona ni tocar Moon."""
import json

from luna import estilo_musica as em
from luna import probar_sona as ps


def _preparar(tmp_path, monkeypatch, abiertos):
    hecho = []
    monkeypatch.setattr(em, "ARCHIVO", tmp_path / "luna_musica.json")
    monkeypatch.setattr(em, "soportado", lambda exe=None: True)
    em._guardar(em.con_cambios(em.BASE, {"estilo": "vitrina", "color": "verde"}))
    monkeypatch.setattr(ps, "pids", lambda: list(abiertos))
    monkeypatch.setattr(ps.norbanner, "foto_escritorio", lambda: {"current": "Home"})
    monkeypatch.setattr(ps.norbanner, "aplicar_escritorio", lambda n: hecho.append(n))
    monkeypatch.setattr(ps.norbanner, "aplicar_foto", lambda f: hecho.append(f["current"]))
    monkeypatch.setattr(ps.subprocess, "Popen", lambda *a, **k: abiertos.append(7))
    monkeypatch.setattr(ps.subprocess, "run", lambda orden, **k: hecho.append(orden))
    return hecho


def test_al_salir_regresa_todo_una_sola_vez(tmp_path, monkeypatch):
    hecho = _preparar(tmp_path, monkeypatch, [])
    p = ps.Prueba()
    p.empezar()
    assert json.loads(em.ARCHIVO.read_text(encoding="utf-8"))["estilo"] == "sona" and hecho == ["Música"]
    em.ejecutar(color="azul")  # lo personaliza durante la prueba
    p.diseno("disco")
    p.salir()
    p.salir()
    assert hecho == ["Música", ["taskkill", "/PID", "7"], "Home"]
    assert (em.leer()["estilo"], em.leer()["vitrina"]["color"], em.leer()["sona"]["color"]) == ("vitrina", "verde", "azul")


def test_si_sona_ya_estaba_abierta_no_la_cierra(tmp_path, monkeypatch):
    hecho = _preparar(tmp_path, monkeypatch, [5])
    p = ps.Prueba()
    p.empezar()
    p.salir()
    assert hecho == ["Música", "Home"]
