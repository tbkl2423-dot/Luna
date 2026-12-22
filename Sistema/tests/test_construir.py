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


def test_los_fondos_son_solo_los_que_sube_el_usuario(tmp_path, monkeypatch):
    """2026-12-22, usuario: "los fondos de pantalla los debo de subir yo, moon no debe escanear todo"."""
    from pathlib import Path

    from luna import panel_luna
    from luna.herramientas import fondo, norbanner

    def no_escanear(*a, **k):
        raise AssertionError("Moon escaneó las carpetas del usuario")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(fondo, "carpetas_usuario", no_escanear)
    monkeypatch.setattr(Path, "rglob", no_escanear)
    monkeypatch.setattr(fondo, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(fondo.subprocess, "run", lambda a, **k: Path(a[-1]).write_bytes(b"m"))
    puesto, foto, ajena, nota = (tmp_path / n for n in ("puesto.mp4", "foto.jpg", "ajena.jpg", "nota.txt"))
    for x in (puesto, foto, ajena, nota):
        x.write_bytes(b"x")
    monkeypatch.setattr(norbanner, "leer", lambda: {"desktop": {"liveWallpaper": str(puesto)}})
    minis = tmp_path / "local" / "Norbanner" / "construir_fondos"
    minis.mkdir(parents=True)
    (minis / "vieja.jpg").write_bytes(b"m")

    def ver(*args):
        return [(x["nombre"], x["tipo"]) for x in panel_luna.construir({}, list(args))["fondos"]]
    assert ver("fondos") == [("puesto", "video")]  # el que ya tenía puesto
    assert ver("subir", str(foto)) == [("foto", "imagen"), ("puesto", "video")]
    assert ver("subir", str(foto)) == [("foto", "imagen"), ("puesto", "video")]  # no se repite
    assert ver("quitar", str(puesto)) == [("foto", "imagen")] and puesto.is_file()  # el archivo no se borra
    assert ver("quitar", str(foto)) == [] and ver("fondos") == []
    assert [m.name for m in minis.iterdir()] == ["vieja.jpg"]  # solo se borra la miniatura de lo que se quita
    import pytest
    with pytest.raises(RuntimeError):
        fondo.subir(nota)
