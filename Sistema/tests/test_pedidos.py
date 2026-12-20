"""Cada pedido que el usuario le hizo a Claude para el escritorio (2026-12-15) debe saberlo hacer Luna sola
(luna/conocimiento/pedidos_escritorio.json). Sin tocar Norbanner de verdad."""
import json

import pytest

from luna import herramientas, luces
from luna.agentes import windows as disenador
from luna.herramientas import norbanner

CFG = None


@pytest.fixture
def nb(tmp_path, monkeypatch):
    ruta = tmp_path / "shell.json"
    ruta.write_text(json.dumps({
        "appearance": {"startupAnimation": True, "shutdownAnimation": True, "transparency": {"enabled": False},
                       "performance": "balanced"},
        "border": {"thickness": 10.0}, "theme": {"mode": "dark"},
        "bar": {"side": "left", "centered": False, "persistent": True, "logo": "",
                "clock": {"showSeconds": False},
                "entries": [{"id": i, "enabled": True} for i in ("logo", "workspaces", "clock", "power")]},
        "launcher": {"side": "bottom", "maxShown": 7}, "services": {"weatherLocation": ""},
        "dashboard": {"enabled": True, "showOnHover": True}, "osd": {"enabled": True},  # como el shell.json real
        "desktop": {"icons": True, "wallpaper": True, "widgets": [], "layouts": {},
                    "themes": [{"name": "Limpio", "widgets": []}, {"name": "OBS", "widgets": []},
                               {"name": "Juego", "widgets": []}]},
    }), encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", ruta)
    monkeypatch.setattr(norbanner, "instalado", lambda: True)
    monkeypatch.setattr(norbanner, "_foto_usuario", lambda: str(tmp_path / "usuario_redondo.png"))
    return ruta


def test_todos_los_pedidos_estan_y_se_entienden():
    p = disenador.pedidos()
    assert len(p) >= 12
    for e in p:
        assert e["frase"] and ("plan" in e or "sabe" in e or "atajo" in e), e


def test_cada_plan_es_valido(nb, tmp_path, monkeypatch):
    """Los planes de ejemplo pasan la validación del código tal cual (si cambia una herramienta, esto avisa)."""
    openrgb = tmp_path / "OpenRGB.exe"
    openrgb.touch()
    monkeypatch.setattr(luces, "OPENRGB", openrgb)
    for e in disenador.pedidos():
        for a in e.get("plan", []):
            h = herramientas.HERRAMIENTAS[a["herramienta"]]
            assert h["validar"](a["args"], CFG, {}) is None, (e["frase"], a)


def test_los_atajos_responden(nb):
    for e in disenador.pedidos():
        if e.get("atajo") == "norbanner_atajo":
            plan = disenador.norbanner_atajo(e["frase"])
            assert plan["acciones"] == e["plan"], e["frase"]


def test_el_ejemplo_mas_parecido(nb):
    assert disenador.pedido_parecido("quita la animacion de inicio y la de apagado")["plan"][0]["args"] == \
        {"ajustes": {"appearance.startupAnimation": False, "appearance.shutdownAnimation": False}}
    assert "maxShown" in disenador._ejemplo_norbanner("que el menu de apps muestre 12 resultados")
    assert disenador.pedido_parecido("revisa mis drivers") is None


def test_luna_previsualiza_pedidos_exactos(nb):
    partida = nb.read_bytes()
    reglas = [p for p in disenador.pedidos() if p.get("atajo") == "pedido_exacto"]
    assert len(reglas) >= 3  # 2026-12-16: + la columna central de Home (barra abajo al centro, reloj, calendario)
    for pedido in reglas:
        r = disenador.atajo(pedido["frase"], CFG, lambda: False, dominio="diseno")
        assert r["aprobado"] and "cancelado" in r["respuesta"]
        assert disenador._ctx["entregando"]["acciones"] == pedido["plan"]
    assert nb.read_bytes() == partida


def test_un_nombre_de_escritorio_no_inicia_una_limpieza(nb, monkeypatch):
    from luna import optimizar, perfiles

    def falla(*args, **kwargs):
        raise AssertionError("Un pedido de diseño no puede iniciar una limpieza")

    monkeypatch.setattr(optimizar, "limpiar", falla)
    monkeypatch.setattr(perfiles, "nombrado_en", lambda *a: None)
    assert disenador.atajo("renombra el escritorio limpio", CFG, lambda: False, dominio="diseno") is None
