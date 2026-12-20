"""Limpio restaura cada ajuste del plan que modificó."""
import subprocess

import pytest

from luna import ahorro_limpio, panel_luna, ventiladores
from luna.herramientas import optimizacion


@pytest.fixture
def planes(monkeypatch, tmp_path):
    monkeypatch.setattr(ahorro_limpio, "ESTADO", tmp_path / "ahorro.json")
    normal = {"VIDEONORMALLEVEL": (75, 75), "VIDEOIDLE": (300, 180), "STANDBYIDLE": (900, 600)}
    eco = {"VIDEONORMALLEVEL": (40, 15), "VIDEOIDLE": (60, 45), "STANDBYIDLE": (500, 300)}
    visto = {"activo": "normal", "normal": normal, "eco": eco, "fans": [], "fallar": set()}
    monkeypatch.setattr(optimizacion, "plan_activo", lambda: visto["activo"])
    monkeypatch.setattr(panel_luna, "leer_estado", lambda: {"ventiladores": "normal"})
    monkeypatch.setattr(panel_luna, "perfil_norbanner", lambda: "balanced")
    monkeypatch.setattr(ventiladores, "cambiar", lambda p: visto["fans"].append(p) or p)

    def powercfg(op, plan, *args):
        if op == "/setactive":
            visto["activo"] = plan
        elif op == "/q":
            return " ".join(hex(x) for x in visto[plan][args[1]])
        else:
            ajuste, valor = args[1], int(args[2])
            if (op, ajuste) in visto["fallar"]:
                raise OSError("permiso denegado")
            ac, dc = visto[plan][ajuste]
            visto[plan][ajuste] = (valor, dc) if op == "/setacvalueindex" else (ac, valor)
        return ""

    monkeypatch.setattr(ahorro_limpio, "_powercfg", powercfg)
    return visto, {"acciones": {"perfil_juego": {"plan_ahorro": "eco"}}}


@pytest.mark.parametrize("plan_previo", ["normal", "eco"])
def test_limpio_programa_suspension_y_restaura_el_plan_que_cambio(planes, plan_previo):
    visto, cfg = planes
    visto["activo"] = plan_previo
    normal, eco = visto["normal"].copy(), visto["eco"].copy()
    ahorro_limpio.seguir(cfg, True, suspender_s=210)
    assert visto["activo"] == "eco"
    assert visto["fans"] == ["silencio"]
    assert visto["eco"] == {"VIDEONORMALLEVEL": (20, 15), "VIDEOIDLE": (0, 0), "STANDBYIDLE": (210, 210)}
    assert visto["normal"] == normal
    assert ahorro_limpio.puesto()

    ahorro_limpio.seguir(cfg, False, suspender_s=210)
    assert visto["activo"] == plan_previo
    assert visto["normal"] == normal and visto["eco"] == eco
    assert visto["fans"] == ["silencio", "normal"]
    assert not ahorro_limpio.puesto()


def test_reintenta_ajustes_parciales_y_conserva_el_original(planes):
    visto, cfg = planes
    eco = visto["eco"].copy()
    visto["fallar"].add(("/setdcvalueindex", "VIDEOIDLE"))
    assert "cambios pendientes" in ahorro_limpio.seguir(cfg, True, suspender_s=210)
    assert visto["eco"]["VIDEOIDLE"] == (0, 45)
    visto["fallar"].clear()
    assert "Economizador activo" in ahorro_limpio.seguir(cfg, True, suspender_s=210)
    visto["fallar"].add(("/setdcvalueindex", "VIDEOIDLE"))
    assert ahorro_limpio.seguir(cfg, False, suspender_s=210) is None
    assert ahorro_limpio.puesto()
    visto["fallar"].clear()
    assert ahorro_limpio.seguir(cfg, False, suspender_s=210)
    assert visto["eco"] == eco


def test_powercfg_informa_si_windows_rechaza_el_cambio(monkeypatch):
    res = subprocess.CompletedProcess([], 1, "", "permiso denegado")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: res)
    with pytest.raises(OSError, match="permiso denegado"):
        ahorro_limpio._powercfg("/setactive", "eco")


def test_el_panel_no_sube_la_pc_mientras_esta_limpio(monkeypatch):
    from luna import luces
    monkeypatch.setattr(luces, "escritorio_limpio", lambda ruta=None: True)
    monkeypatch.setattr(panel_luna, "perfil_norbanner", lambda: (_ for _ in ()).throw(AssertionError("no debe leer")))
    assert panel_luna.tick({}, {"cpu_pct": 1}) is None
