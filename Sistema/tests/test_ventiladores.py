"""Ventiladores de Luna con FanControl (2026-12-16). Sin tocar FanControl ni los ventiladores de verdad."""
import json

import pytest

from luna import ventiladores as v


def _base(tmp_path):
    controles = [{"NickName": n, "Identifier": i, "IsHidden": False, "Enable": False, "SelectedFanCurve": None,
                  "ManualControl": False} for n, i in (("CPU Fan", "/lpc/nct6687d/control/0"),
                                                       ("Pump Fan", "/lpc/nct6687d/control/1"),
                                                       ("System Fan #1", "/lpc/nct6687d/control/2"),
                                                       ("GPU 1", "NVApiWrapper/0-AD106-A/control/0"),
                                                       ("GPU 2", "NVApiWrapper/0-AD106-A/control/1"))]
    base = tmp_path / "userConfig.json"
    base.write_text(json.dumps({"__VERSION__": "289", "FanControl": {"Controls": controles, "FanCurves": []}}),
                    encoding="utf-8")
    return base


def test_curvas_seguras():
    v.validar_curvas()
    with pytest.raises(ValueError):
        v.validar_curvas({"x": {"cpu": [(50, 30), (95, 100)]}})  # llega a 100 % demasiado tarde
    with pytest.raises(ValueError):
        v.validar_curvas({"x": {"cpu": [(50, 30), (80, 70)]}})  # nunca llega a 100 %
    with pytest.raises(ValueError):
        v.validar_curvas({"x": {"cpu": [(70, 30), (60, 100)]}})  # desordenada


def test_generar_perfiles(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "CONFIGS", tmp_path)
    rutas = v.generar(_base(tmp_path))
    assert set(rutas) == {"silencio", "normal", "juego"}
    juego = json.loads(rutas["juego"].read_text(encoding="utf-8"))["FanControl"]
    ctrl = {c["Identifier"]: c for c in juego["Controls"]}
    cpu = ctrl["/lpc/nct6687d/control/0"]
    assert cpu["Enable"] and isinstance(cpu["SelectedFanCurve"], dict)  # FanControl quiere la curva completa
    assert cpu["SelectedFanCurve"]["SelectedTempSource"]["Identifier"] == v.SENSOR_CPU
    gab = ctrl["/lpc/nct6687d/control/2"]["SelectedFanCurve"]
    assert gab["SelectedTempSource"]["Identifier"] == v.SENSOR_GPU  # jugando, el gabinete sigue a la GPU
    assert not ctrl["/lpc/nct6687d/control/1"]["Enable"]  # lo que no está conectado no se toca
    assert len(juego["FanCurves"]) == 3


def test_falta_un_ventilador(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "CONFIGS", tmp_path)
    base = _base(tmp_path)
    d = json.loads(base.read_text(encoding="utf-8"))
    d["FanControl"]["Controls"] = d["FanControl"]["Controls"][:2]
    base.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(RuntimeError):
        v.generar(base)


def test_decidir():
    calma = {"juego": None, "stream": None}
    assert v.decidir({**calma, "juego": "Fortnite"}, "balanced", "normal") == "juego"
    assert v.decidir({**calma, "stream": "obs64"}, "balanced", "normal") == "juego"
    assert v.decidir(calma, "max", "normal") == "juego"
    assert v.decidir(calma, "balanced", "ahorro") == "silencio"
    assert v.decidir(calma, "balanced", "normal") == "normal"
