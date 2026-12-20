"""Instalador de Luna para otra PC (2026-12-16). Sin tocar tareas, drivers ni programas de verdad."""
from luna import instalar


def test_todo_sigue_aunque_un_paso_falle(monkeypatch):
    from luna import automaticos
    monkeypatch.setattr(automaticos, "instalar", lambda cfg: "tareas")
    monkeypatch.setattr(instalar, "_pawnio", lambda: (_ for _ in ()).throw(FileNotFoundError("sin setup")))
    monkeypatch.setattr(instalar, "_sensores", lambda cfg: "sensores")
    monkeypatch.setattr(instalar, "_ventiladores", lambda: "ventiladores")
    monkeypatch.setattr(instalar, "_norbanner", lambda cfg: "norbanner")
    salida = []
    assert instalar.todo({}, avisar=salida.append) is False
    texto = "\n".join(salida)
    assert "[FALLÓ] Driver PawnIO" in texto and "[ok] Norbanner" in texto and "FanControl" in texto


def test_instalador_en_la_carpeta():
    from luna import rutas
    assert (rutas.INSTALAR / "Instalar-Luna.ps1").is_file()
    norbanner = rutas.INSTALAR / "Norbanner" / "0.1.94"
    assert (norbanner / "norbanner.exe").is_file()
    assert (norbanner / "norbanner-settings.exe").is_file()
