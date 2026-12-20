"""Perfiles de juego/stream (2026-12-09): sube TODO el juego (no solo el lanzador), y el panel se pausa/regresa
cuando un juego entra o sale con el stream abierto."""
import json
import types

from luna import nucleo, procesos, vigia

CFG = nucleo.cargar_config()
FN = r"C:\Program Files\Epic Games\Fortnite\FortniteGame\Binaries\Win64"


def _proc(nombre, exe, rss=0, pid=1):
    p = types.SimpleNamespace(info={"name": nombre, "exe": exe, "memory_info": types.SimpleNamespace(rss=rss)}, pid=pid)
    p.nivel = None
    p.nice = lambda v=None: setattr(p, "nivel", v) if v is not None else 32  # 32 = NORMAL
    return p


def test_detecta_el_juego_de_verdad_no_el_lanzador():
    ps = [_proc("FortniteBootstrapper.exe", FN + r"\FortniteBootstrapper.exe", 50_000_000),
          _proc("FortniteClient-Win64-Shipping.exe", FN + r"\FortniteClient-Win64-Shipping.exe", 6_000_000_000),
          _proc("EpicGamesLauncher.exe", r"C:\Program Files\Epic Games\Launcher\EpicGamesLauncher.exe", 9e9)]
    assert vigia.detectar_juego(CFG, ps) == "FortniteClient-Win64-Shipping.exe"  # el launcher está excluido


def test_sube_todos_los_procesos_del_juego(monkeypatch):
    ps = [_proc("FortniteBootstrapper.exe", FN + r"\FortniteBootstrapper.exe", pid=10),
          _proc("FortniteClient-Win64-Shipping.exe", FN + r"\FortniteClient-Win64-Shipping.exe", pid=11),
          _proc("notepad.exe", r"C:\Windows\notepad.exe", pid=12)]
    monkeypatch.setattr(procesos.psutil, "process_iter", lambda *a: ps)
    guardadas = {}
    cambios = procesos.ajustar(CFG, guardadas, juego="FortniteBootstrapper.exe")
    assert "FortniteClient-Win64-Shipping.exe -> alta" in cambios and "FortniteBootstrapper.exe -> alta" in cambios
    assert ps[1].nivel == procesos.PRIORIDAD["alta"] and ps[2].nivel is None
    assert guardadas["11"] == ["FortniteClient-Win64-Shipping.exe", 32]  # para regresarlo a su prioridad al cerrar


def test_stream_luego_juego_pausa_y_regresa_el_panel(tmp_path, monkeypatch):
    from luna.herramientas import diseno, programas
    cfg = json.loads(json.dumps(CFG))
    cfg["vigia"]["pausar_widgets"] = True
    cfg["sensores"]["carpeta"] = str(tmp_path)
    (tmp_path / "vigia_estado.json").write_text(json.dumps(
        {"juego": "obs64.exe", "stream": "obs64.exe", "antes": {"rainmeter_corriendo": True}, "prioridades": {},
         "panel_pausado": False}), encoding="utf-8")
    corriendo = {"Rainmeter.exe": True}
    bangs, abiertos = [], []
    monkeypatch.setattr(programas, "corriendo", lambda n: corriendo.get(n, False))
    monkeypatch.setattr(programas, "exe", lambda c, n: "Rainmeter.exe")
    monkeypatch.setattr(diseno, "bang", lambda c, b, *a: bangs.append(b) or corriendo.update({"Rainmeter.exe": False}))
    monkeypatch.setattr(vigia.subprocess, "Popen", lambda cmd, **k: abiertos.append(cmd))
    assert "Rainmeter pausado" in vigia.cambio_dentro_del_modo(cfg, "eldenring.exe")
    assert bangs == ["!Quit"]
    assert vigia.cambio_dentro_del_modo(cfg, "eldenring.exe") == ""  # ya pausado: no repite
    assert "Rainmeter reanudado" in vigia.cambio_dentro_del_modo(cfg, None)  # cerró el juego, sigue el stream
    assert abiertos == [["Rainmeter.exe"]]
