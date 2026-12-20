"""Pruebas del asistente: fechas, rachas y datos en una carpeta temporal (no toca tus datos reales)."""
import copy
from datetime import date, datetime, timedelta

import pytest

from luna import asistente as a, memoria, nucleo

CFG = nucleo.cargar_config()
LUNES = date(2026, 12, 7)  # 7 dic 2026 es lunes


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = copy.deepcopy(CFG)
    c["asistente"]["carpeta"] = str(tmp_path)
    programadas = []
    monkeypatch.setattr(a, "_programar", lambda nombre, cuando, texto: programadas.append((nombre, cuando, texto)) or nombre)
    c["_programadas"] = programadas
    return c


@pytest.mark.parametrize("dia, esperado", [
    ("hoy", LUNES), ("mañana", date(2026, 12, 8)), ("pasado mañana", date(2026, 12, 9)), ("ayer", date(2026, 12, 6)),
    ("viernes", date(2026, 12, 11)), ("lunes", LUNES), ("Miercoles", date(2026, 12, 9)), ("2026-12-25", date(2026, 12, 25)),
])
def test_resolver_dia(dia, esperado):
    assert a.resolver_dia(dia, LUNES) == esperado


def test_resolver_momento():
    ahora = datetime(2026, 12, 7, 10, 0)
    assert a.resolver_momento("mañana", "9:00", ahora=ahora) == datetime(2026, 12, 8, 9, 0)
    assert a.resolver_momento(en_minutos=90, ahora=ahora) == datetime(2026, 12, 7, 11, 30)
    assert a.resolver_momento("lunes", "09:00", ahora=ahora) == datetime(2026, 12, 14, 9, 0)  # ya pasó hoy -> el próximo
    for malo in (("hoy", "08:00"), ("mañana", None), ("cuando sea", "09:00")):
        with pytest.raises(ValueError):
            a.resolver_momento(*malo, ahora=ahora)


def test_racha():
    hoy = LUNES
    dias = [(hoy - timedelta(days=n)).isoformat() for n in (1, 2, 3, 6, 7)]
    assert a.racha(dias, hoy) == (3, 3)           # ayer cuenta: la racha sigue viva
    assert a.racha(dias + [hoy.isoformat()], hoy) == (4, 4)
    assert a.racha([(hoy - timedelta(days=5)).isoformat()], hoy) == (0, 1)
    assert a.racha([], hoy) == (0, 0)


def test_habitos_y_pendientes(cfg):
    assert "Racha: 1" in a.registrar_habito(cfg, "Gym")
    a.registrar_habito(cfg, "gym", "ayer")      # mismo hábito, otra mayúscula
    a.registrar_habito(cfg, "gym")              # repetido el mismo día: no cuenta doble
    assert "racha 2" in a.ver_habitos(cfg) and "hoy ✓" in a.ver_habitos(cfg)
    with pytest.raises(ValueError):
        a.registrar_habito(cfg, "gym", "mañana")
    a.apuntar_pendiente(cfg, "Llamar al banco")
    assert "#1 Llamar al banco" in a.listar_pendientes(cfg)
    assert "Hecho" in a.completar_pendiente(cfg, 1)
    assert a.listar_pendientes(cfg) == "No tienes pendientes."
    with pytest.raises(ValueError):
        a.completar_pendiente(cfg, 1)


def test_recordatorio_y_cancelar(cfg, monkeypatch):
    monkeypatch.setattr(a.subprocess, "run", lambda *x, **k: None)  # no tocar el Programador de tareas real
    cuando = datetime.now().replace(second=0, microsecond=0) + timedelta(days=1)
    assert "Recordatorio #1" in a.crear_recordatorio(cfg, "pagar luz", cuando)
    assert cfg["_programadas"][0][0] == "Recordatorio_1"
    assert "pagar luz" in a.listar_recordatorios(cfg)
    assert "Cancelado" in a.cancelar_recordatorio(cfg, 1)
    assert a.listar_recordatorios(cfg) == "No tienes recordatorios programados."


def test_memoria_compartida_no_ve_tus_pendientes(cfg, monkeypatch):
    monkeypatch.setattr(memoria, "_mem0", lambda cfg: (_ for _ in ()).throw(RuntimeError("sin Mem0 en pruebas")))
    # Regla de oro: los datos del asistente no viven en la memoria; otro agente nunca los recibe.
    a.apuntar_pendiente(cfg, "secreto-pendiente-xyz")
    assert "secreto-pendiente-xyz" not in memoria.contexto("secreto-pendiente-xyz pendiente", CFG)


def test_widget_pendientes_lee_el_archivo():
    from luna.herramientas import diseno
    ini = diseno.skin_ini({"id": "p1", "tipo": "pendientes", "x": 0, "y": 0})
    from luna import asistente
    esperado = (asistente.carpeta(CFG) / "pendientes.txt").as_posix()
    assert f"file://{esperado}" in ini and "CodePage=65001" in ini
