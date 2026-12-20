"""Fondo de pantalla de video con Lively (2026-12-15): "pon el wallpaper que está en videos
minecraft_misty_forest_1920x1080_60fps". Sin tocar Lively ni Norbanner de verdad."""
import json

import pytest

from luna import herramientas
from luna.herramientas import fondo, norbanner, programas
from luna.nucleo import cargar_config

CFG = cargar_config()


@pytest.fixture(autouse=True)
def fondo_windows_falso(tmp_path, monkeypatch):
    """Nunca el fondo de Windows ni el ffmpeg de verdad."""
    estado = {"fondo": r"C:\Windows\Web\Wallpaper\Windows\img0.jpg"}
    monkeypatch.setattr(fondo, "_cuadro_ruta", lambda: tmp_path / "fondo_cuadro.jpg")
    monkeypatch.setattr(fondo, "_ruta_video", lambda: tmp_path / "fondo_video.json")
    monkeypatch.setattr(fondo, "cuadro_de", lambda video, destino=None, **k: (
        fondo._cuadro_ruta().write_bytes(b"jpg"), fondo._cuadro_ruta())[1])
    monkeypatch.setattr(fondo, "fondo_windows", lambda: estado["fondo"])
    monkeypatch.setattr(fondo, "poner_fondo_windows", lambda ruta: estado.update(fondo=str(ruta)))
    return estado


@pytest.fixture
def videos(tmp_path):
    v = tmp_path / "Videos"
    v.mkdir()
    (v / "minecraft_misty_forest_1920x1080_60fps.mp4").write_bytes(b"0" * 10)
    (v / "otro_bosque.webm").write_bytes(b"0" * 10)
    (v / "notas.txt").write_text("x")
    return v


def test_pedido_saca_el_nombre():
    p = fondo.pedido
    assert p("pon el wallpaper que esta en videos minecraft_misty_forest_1920x1080_60fps") == \
        "minecraft_misty_forest_1920x1080_60fps"
    assert p('pon de fondo "mi video.mp4"') == "mi video.mp4"
    assert p(r"pon de fondo de pantalla D:\Videos\bosque.mp4") == r"D:\Videos\bosque.mp4"
    assert p("quita el fondo de la barra") is None and p("pon el escritorio de juego") is None


def test_buscar_y_validar(videos):
    assert fondo.buscar("minecraft_misty_forest_1920x1080_60fps", [videos]) == \
        [videos / "minecraft_misty_forest_1920x1080_60fps.mp4"]
    assert fondo.buscar("bosque", [videos]) == [videos / "otro_bosque.webm"]
    assert fondo.buscar("notas", [videos]) == []  # no es video
    assert fondo.validar({"archivo": str(videos / "otro_bosque.webm")}) is None
    for malo in ({"archivo": str(videos / "notas.txt")}, {"archivo": str(videos / "no.mp4")}, {"otro": 1}):
        assert fondo.validar(malo), malo
    assert "fondo_video" in herramientas.DOMINIO["diseno"]


def test_atajo_arma_el_plan(videos, monkeypatch):
    from luna.agentes import windows as disenador
    monkeypatch.setattr(fondo, "lively_instalado", lambda cfg: False)
    plan = disenador.fondo_atajo("pon el wallpaper que esta en videos minecraft_misty_forest_1920x1080_60fps",
                                 CFG, [videos])
    assert plan["acciones"] == [
        {"herramienta": "instalar_programa", "args": {"programa": "lively"}},
        {"herramienta": "fondo_video", "args": {"archivo": str(videos / "minecraft_misty_forest_1920x1080_60fps.mp4")}}]
    monkeypatch.setattr(fondo, "lively_instalado", lambda cfg: True)
    plan = disenador.fondo_atajo("pon de fondo el video bosque", CFG, [videos])
    assert [a["herramienta"] for a in plan["acciones"]] == ["fondo_video"]
    assert "No encontré" in disenador.fondo_atajo("pon de fondo el video volcan", CFG, [videos])
    assert disenador.fondo_atajo("oculta la barra", CFG, [videos]) is None


def test_fondo_tapado_por_norbanner(tmp_path, monkeypatch):
    """2026-12-15: Lively (de la Store) reproducía el video, pero Norbanner dibujaba su fondo encima: no se veía."""
    from luna.herramientas import reparar
    shell = tmp_path / "shell.json"
    shell.write_text(json.dumps({"desktop": {"enabled": True, "wallpaper": True, "sampleScreen": True}}),
                     encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", shell)
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "fijos.json")
    monkeypatch.setattr(norbanner, "cerrar", lambda: None)
    monkeypatch.setattr(norbanner, "abrir", lambda: None)
    monkeypatch.setattr(fondo, "video_de_lively", lambda: r"C:\x\minecraft_misty_forest_1920x1080_60fps.mp4")
    assert fondo.tapado() is True
    assert "fondo_tapado" in {p["clave"] for p in reparar.diagnosticar(CFG)}
    reparar.reparar(CFG, ["fondo_tapado"])
    assert norbanner.leer()["desktop"]["wallpaper"] is False and fondo.tapado() is False
    assert norbanner.fijos()["ajustes"]["desktop.wallpaper"] is False  # queda fijo
    monkeypatch.setattr(fondo, "video_de_lively", lambda: None)
    shell.write_text(json.dumps({"desktop": {"enabled": True, "wallpaper": True}}), encoding="utf-8")
    assert fondo.tapado() is False  # sin video en Lively, Norbanner puede dibujar su fondo
    assert "fondo_tapado" in herramientas.CLAVES_REPARAR


def test_colores_del_fondo_no_de_la_pantalla(tmp_path, monkeypatch, fondo_windows_falso):
    """2026-12-16: "el color en los widgets debe cambiar por el fondo de pantalla, no por lo que esté viendo"."""
    from luna.herramientas import reparar
    shell = tmp_path / "shell.json"
    shell.write_text(json.dumps({"desktop": {"enabled": True, "wallpaper": False, "sampleScreen": True}}),
                     encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", shell)
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "fijos.json")
    monkeypatch.setattr(norbanner, "cerrar", lambda: None)
    monkeypatch.setattr(norbanner, "abrir", lambda: None)
    video = r"C:\x\minecraft_misty_forest_1920x1080_60fps.mp4"
    monkeypatch.setattr(fondo, "video_de_lively", lambda: video)
    assert "pantalla" in fondo.colores_de_pantalla()
    assert "colores_fondo" in {p["clave"] for p in reparar.diagnosticar(CFG)}
    reparar.reparar(CFG, ["colores_fondo"])
    assert norbanner.leer()["desktop"]["sampleScreen"] is False
    assert norbanner.fijos()["ajustes"]["desktop.sampleScreen"] is False  # la vigía no lo regresa
    assert fondo_windows_falso["fondo"] == str(fondo._cuadro_ruta())
    assert fondo.colores_de_pantalla() is None
    monkeypatch.setattr(fondo, "video_de_lively", lambda: r"C:\x\otro.mp4")  # cambió de fondo: otro cuadro
    assert "no salen del video" in fondo.colores_de_pantalla()
    assert "colores_fondo" in herramientas.CLAVES_REPARAR


def test_pedido_de_colores_no_es_poner_video(monkeypatch):
    """2026-12-16: "por el fondo de pantalla no por lo que esté viendo" se tomaba como el nombre de un video."""
    from luna.agentes import windows as disenador
    frase = ("el color en los widgets del escritorio debe cambiar de color por el fondo de pantalla no por lo que "
             "este viendo")
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda: "Los colores salen de la pantalla.")
    plan = disenador.fondo_atajo(frase, CFG)
    assert plan["acciones"] == [{"herramienta": "reparar", "args": {"problemas": ["colores_fondo"]}}]
    monkeypatch.setattr(fondo, "colores_de_pantalla", lambda: None)
    assert "ya salen" in disenador.fondo_atajo(frase, CFG)


def test_ruta_virtual_del_lively_de_la_store(tmp_path):
    local = tmp_path / "Local"
    real = local / "Packages" / "12030rocksdanister.LivelyWallpaper_x" / "LocalCache" / "Local" / "Lively Wallpaper" / "a.mp4"
    real.parent.mkdir(parents=True)
    real.write_bytes(b"0")
    virtual = local / "Lively Wallpaper" / "a.mp4"
    assert fondo.ruta_real(virtual, local) == real
    assert fondo.ruta_real(tmp_path / "otro.mp4", local) == tmp_path / "otro.mp4"


def test_fondo_perdido_se_vuelve_a_poner(videos, monkeypatch):
    """2026-12-15: reiniciar el Explorador cerró el reproductor de Lively y quedó el fondo gris."""
    from luna.herramientas import reparar
    archivo = videos / "minecraft_misty_forest_1920x1080_60fps.mp4"
    assert fondo.perdido() is None  # nunca se puso un video
    fondo.guardar_video(archivo)
    sonando = []
    monkeypatch.setattr(fondo, "video_de_lively", lambda: sonando[-1] if sonando else None)
    assert "ya no se reproduce" in fondo.perdido()
    monkeypatch.setattr(norbanner, "leer", lambda: {"desktop": {"wallpaper": False}})
    monkeypatch.setattr(norbanner, "corriendo", lambda: False)
    assert "fondo_perdido" in {p["clave"] for p in reparar.diagnosticar(CFG)}
    puestos = []

    def poner(cfg, a):
        puestos.append(a)
        sonando.append(str(a))
        return "ok", {}
    monkeypatch.setattr(fondo, "poner", poner)
    monkeypatch.setattr(fondo.time, "sleep", lambda s: None)
    reparar.reparar(CFG, ["fondo_perdido"])
    assert puestos == [str(archivo)] and fondo.perdido() is None
    fondo.guardar_video(None)  # quitarlo a propósito: ya no se vuelve a poner
    sonando.clear()
    assert fondo.perdido() is None
    assert "fondo_perdido" in herramientas.CLAVES_REPARAR


def test_lively_de_la_store_recibe_las_ordenes(tmp_path, monkeypatch):
    """2026-12-15: Livelycu.exe v2.2.1 truena con el Lively de la Store; su propio Lively.exe sí acepta setwp."""
    store = tmp_path / "Build" / "Lively.exe"
    monkeypatch.setattr(fondo, "lively_store", lambda: store)
    monkeypatch.setattr(fondo, "_cli", lambda: tmp_path / "Livelycu.exe")
    assert fondo._comando() == store
    monkeypatch.setattr(fondo, "lively_store", lambda: None)
    assert fondo._comando() == tmp_path / "Livelycu.exe"


def test_poner_y_quitar(videos, tmp_path, monkeypatch):
    shell = tmp_path / "shell.json"
    shell.write_text(json.dumps({"desktop": {"wallpaper": True, "sampleScreen": False}}), encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", shell)
    monkeypatch.setattr(norbanner, "_ruta_fijos", lambda: tmp_path / "fijos.json")
    monkeypatch.setattr(norbanner, "cerrar", lambda: None)
    monkeypatch.setattr(norbanner, "abrir", lambda: None)
    monkeypatch.setattr(fondo, "_cli", lambda: tmp_path / "Livelycu.exe")
    monkeypatch.setattr(fondo, "lively_store", lambda: None)  # nunca el Lively real
    monkeypatch.setattr(fondo, "_lively_corriendo", lambda: True)
    monkeypatch.setattr(fondo, "lively_instalado", lambda cfg: True)
    llamadas = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(fondo.subprocess, "run", lambda args, **k: llamadas.append(args) or R())
    video = videos / "otro_bosque.webm"
    texto, prev = fondo.poner(CFG, str(video))
    assert llamadas[0][1:] == ["setwp", "--file", str(video)]
    d = norbanner.leer()
    # 2026-12-16: los colores salen de un cuadro del video, no de fotografiar la pantalla (eso parpadeaba)
    assert d["desktop"]["wallpaper"] is False and d["desktop"]["sampleScreen"] is False
    assert fondo.fondo_windows() == str(fondo._cuadro_ruta())
    assert norbanner.fijos()["ajustes"]["desktop.wallpaper"] is False  # queda fijo
    fondo.quitar(CFG, prev)
    assert llamadas[-1][1:3] == ["closewp", "--monitor"]
    assert norbanner.leer()["desktop"]["wallpaper"] is True
