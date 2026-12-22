"""El modo Construir del panel (2026-12-21)."""


def test_construir_deja_lo_nuevo_como_fijo(tmp_path, monkeypatch):
    """2026-12-21, usuario: "la idea es que al terminar de construir se fije"."""
    import copy
    import json

    from luna import panel_luna
    from luna.herramientas import diseno, norbanner, sistema
    d = {"bar": {"side": "left", "centered": True, "persistent": False, "entries": [{"id": "clock", "enabled": False}]},
         "launcher": {"side": "left"}, "theme": {"mode": "dark"}, "border": {"thickness": 2.0}, "desktop": {"icons": False},
         "appearance": {"animScale": 1.0, "transparency": {"enabled": True, "base": 0.0}}, "osd": {"enabled": False}}
    monkeypatch.setattr(diseno, "CARPETA", tmp_path)
    monkeypatch.setattr(sistema, "CARPETA", tmp_path)
    monkeypatch.setattr(norbanner, "leer", lambda: copy.deepcopy(d))
    nuevos = {"bar.side": "bottom", "theme.mode": "light", "appearance.animScale": 1.5, "bar.entries": [{"id": "clock", "enabled": True}]}
    assert panel_luna.construir({}, ["fijar", json.dumps(nuevos)])["tipo"] == "construir"
    f = norbanner.fijos()
    assert f["lado"] == "abajo" and f["tema"] == "claro" and f["mostrar"] == ["reloj"] and f["ajustes"]["appearance.animScale"] == 1.5
    puesto = copy.deepcopy(d)
    for r, v in nuevos.items():
        norbanner._poner(puesto, r, v)
    assert norbanner.cambiados(puesto) == {}  # la vigía ya no lo regresa
    movido = copy.deepcopy(puesto)
    movido["bar"]["entries"] = [{"id": "logo", "enabled": False}, {"id": "clock", "enabled": True}]
    assert norbanner.sostener(movido)["bar"]["entries"] == nuevos["bar.entries"]  # también el orden de la barra se queda
    for malo in ({"no.existe": 1}, {"theme.mode": "morado"}, {"bar.centered": "si"}):
        assert panel_luna.construir({}, ["fijar", json.dumps(malo)])["tipo"] == "error"
    assert norbanner.fijos() == f  # un error no cambia nada


def test_el_fondo_animado_lo_reproduce_moon_y_lively_se_cierra(tmp_path, monkeypatch):
    """2026-12-21, usuario: "que lo haga Moon para consumir menos recursos"."""
    from luna import luces
    from luna.herramientas import fondo, norbanner
    foto, video, hecho = tmp_path / "a.png", tmp_path / "b.mp4", []
    foto.write_bytes(b"x")
    video.write_bytes(b"x")
    monkeypatch.setattr(norbanner, "leer", lambda: {"desktop": {}})
    monkeypatch.setattr(luces, "guardar_paleta_fondo", lambda f: None)
    monkeypatch.setattr(fondo, "video_de_lively", lambda: "v.mp4")
    monkeypatch.setattr(fondo, "video_guardado", lambda: "v.mp4")
    monkeypatch.setattr(fondo, "cuadro_de", lambda f: "cuadro.jpg")
    monkeypatch.setattr(fondo, "poner_fondo_windows", lambda f: hecho.append(str(f)))
    monkeypatch.setattr(fondo, "guardar_video", lambda v: hecho.append(v))
    monkeypatch.setattr(fondo, "_soltar_lively", lambda: hecho.append("lively"))
    assert fondo.cambiar({}, str(video))[1:] == ("v.mp4", str(video))
    assert hecho == ["cuadro.jpg", None, "lively"]
    assert fondo.cambiar({}, str(foto))[1:] == ("v.mp4", "") and hecho[3] == str(foto)


def test_galeria_salta_lo_chico_y_lo_que_no_es_fondo(tmp_path, monkeypatch):
    from pathlib import Path

    from luna.herramientas import fondo
    (tmp_path / "f").mkdir()
    for n, t in (("grande.jpg", 200_000), ("icono.png", 900), ("nota.txt", 200_000), ("clip.mp4", 200_000),
                 ("Captura de pantalla 1.png", 200_000)):
        (tmp_path / "f" / n).write_bytes(b"0" * t)
    monkeypatch.setattr(fondo, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(fondo.subprocess, "run", lambda a, **k: Path(a[-1]).write_bytes(b"m"))
    r = fondo.galeria([tmp_path / "f"], destino=tmp_path / "m")
    assert [(x["nombre"], x["tipo"]) for x in r] == [("clip", "video"), ("grande", "imagen")]  # los videos primero
