"""Ollama maneja Moon y las aplicaciones directamente (2026-12-21). El modelo es falso y no se cambia la PC."""
from pathlib import Path

import pytest

from luna import aprender, cadena, cerebro, herramientas, mando, perifericos, registros_ia
from luna.agentes import windows
from test_cerebro import CFG, luna  # noqa: F401 - el mismo modelo falso


@pytest.fixture
def pc(monkeypatch):
    """Sin leer ni cambiar la PC: guarda lo que se aplicaría."""
    hecho = []
    monkeypatch.setattr(mando, "_estado", lambda m, p, cfg=None: "luces apagadas")
    monkeypatch.setattr(windows, "preparar", lambda p, c, d: {"dominio": d, "peticion": p, "instalados": [], "diseno": {}})
    monkeypatch.setattr(windows, "validar", lambda r, c: herramientas.validar_plan(windows.leer_propuesta(r), c, windows._ctx))
    monkeypatch.setattr(herramientas._luces_mod(), "OPENRGB", Path(__file__))  # como si OpenRGB estuviera instalado
    monkeypatch.setattr(windows.sistema, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(herramientas, "ejecutar", lambda c, x, a, o="": hecho.append(a) or "listo")
    return hecho


VIVO = ("controlar", {"mando": "luces", "args": {"modo": "vivo"}})


def test_todos_los_mandos_estan_en_el_catalogo():
    assert set(mando.MANDOS) <= set(herramientas.HERRAMIENTAS)
    assert all(a in cerebro.AREAS for _, a in mando.MANDOS.values())


def test_primero_el_manual_luego_el_plan_y_tu_permiso(luna, pc):  # noqa: F811
    visto = luna(VIVO, VIVO)
    r = cerebro.atender("pon las luces en vivo", CFG, lambda *a: False)
    assert "MANUAL de luces" in visto[1][-1]["content"] and "luces apagadas" in visto[1][-1]["content"]
    assert "cancelado" in r["respuesta"] and not pc
    r = cadena.repetir_plan(r["plan"], CFG, lambda *a: True)  # el «sí» no vuelve a preguntarle al modelo
    assert r["aprobado"] and pc == [{"herramienta": "luces", "args": {"modo": "vivo"}}]


def test_el_manual_corrige_al_que_se_equivoco_de_mando(luna, pc):  # noqa: F811
    """2026-12-22: confundía luces con ajustar_luces y ventiladores con el rendimiento automático."""
    assert set(mando.VECINOS) <= set(mando.MANDOS)
    ajuste = ("controlar", {"mando": "ajustar_luces", "args": {"cambios": {"brillo": 40}}})
    visto = luna(VIVO, ajuste, ajuste)
    cerebro.atender("bájale el brillo a los leds", CFG, lambda *a: True)
    assert "usa el mando ajustar_luces" in visto[1][-1]["content"] and "MANUAL de ajustar_luces" in visto[2][-1]["content"]
    assert pc == [{"herramienta": "ajustar_luces", "args": {"cambios": {"brillo": 40}}}]
    assert "area=pruebas" in registros_ia.leer(CFG, "pruebas")


def test_un_plan_invalido_vuelve_al_modelo_y_no_se_aplica(luna, pc):  # noqa: F811
    malo = ("controlar", {"mando": "luces", "args": {"modo": "discoteca"}})
    visto = luna(malo, malo, VIVO)
    cerebro.atender("luces", CFG, lambda *a: True)
    assert visto[2][-1]["content"].startswith("ERROR, no se hizo nada") and [a["args"]["modo"] for a in pc] == ["vivo"]


def test_un_mando_inventado_no_corre(luna, pc):  # noqa: F811
    visto = luna(("controlar", {"mando": "quitar_apps", "args": {}}), "No puedo.")
    cerebro.atender("x", CFG, lambda *a: True)
    assert "no existe" in visto[1][-1]["content"] and not pc


def test_varios_mandos_en_un_mensaje_son_un_solo_plan(monkeypatch, luna, pc):  # noqa: F811
    luna()
    fan = {"function": {"name": "controlar", "arguments": {"mando": "ventiladores", "args": {"modo": "silencio"}}}}
    luz = {"function": {"name": "controlar", "arguments": VIVO[1]}}
    monkeypatch.setattr(cerebro, "pensar", lambda *a: {"content": "", "tool_calls": [luz, fan]})
    r = cerebro.atender("luces en vivo y ventiladores en silencio", CFG, lambda *a: True)
    assert r["aprobado"] and [a["herramienta"] for a in pc] == ["luces", "ventiladores"]


def test_agregar_a_la_barra_no_quita_lo_que_ya_estaba(luna, pc, monkeypatch):  # noqa: F811
    from luna.herramientas import norbanner
    monkeypatch.setattr(norbanner, "leer", lambda: {})
    monkeypatch.setattr(norbanner, "estado", lambda d: {"mostrar": ["apps", "usuario"]})
    solo = ("controlar", {"mando": "norbanner", "args": {"mostrar": ["reloj"]}})
    bien = ("controlar", {"mando": "norbanner", "args": {"mostrar": ["apps", "usuario", "reloj"]}})
    visto = luna(solo, solo, bien)
    cerebro.atender("que se vea el reloj en la barra", CFG, lambda *a: True)
    assert "desaparece apps, usuario" in visto[2][-1]["content"]
    assert [a["args"]["mostrar"] for a in pc] == [["apps", "usuario", "reloj"]]
    pc.clear()
    luna(solo, solo, solo)  # «deja solo el reloj»: insiste y se propone tal cual
    cerebro.atender("deja solo el reloj", CFG, lambda *a: True)
    assert [a["args"]["mostrar"] for a in pc] == [["reloj"]]


def test_lecciones_y_examen_conocen_los_mandos():
    assert aprender._area_del_plan([{"herramienta": "luces"}]) == "controlar:luces"
    assert aprender._area_del_plan([{"herramienta": "actualizar_norbanner"}]) == "escritorio"
    ll = {"tool_calls": [{"function": {"name": "controlar", "arguments": {"mando": "luces"}}}]}
    assert aprender.destino_de(ll) == "controlar:luces"
    assert aprender.acepta("controlar:luces", "escritorio") and not aprender.acepta("controlar:luces", "controlar:tema")
    assert not aprender.acepta("escritorio", "controlar:tema")


def test_neon75_es_teclado_y_warp_no_es_juego(monkeypatch):
    assert perifericos._tipo("VGN Neon75 HE", ["Mouse", "Keyboard"]) == "teclado"
    from luna import semana_uso, uso
    monkeypatch.setattr(semana_uso, "categoria", lambda c, n, e="", p=None: "juegos" if n == "Roblox.exe" else "otro")
    monkeypatch.setattr(uso, "registrado", lambda c: [
        {"nombre": n, "foco_min": m, "ultima": "2026-12-21T1", "exe": ""}
        for n, m in (("warp.exe", 600), ("Roblox.exe", 60), ("Roblox.exe", 60))])
    juegos, otros = registros_ia.leer(CFG, "uso").split("PROGRAMAS")
    assert "Roblox.exe: 2.0 h" in juegos and "warp" not in juegos and "warp.exe: 10.0 h" in otros
