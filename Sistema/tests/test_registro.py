"""Registro continuo de la semana de uso (2026-12-22). Sensores y base de datos de mentira; no se toca la PC."""
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from luna import automaticos, fps, metricas, monitoreo_juegos, nucleo, primer_arranque, red_router, registro, rutas, salud, semana_uso, sensores, vigia


@pytest.fixture
def cfg(monkeypatch, tmp_path):
    monkeypatch.setattr(sensores, "carpeta", lambda c: tmp_path)
    monkeypatch.setattr(sensores, "procesos", lambda n=5: ([{"nombre": "ram.exe", "cpu_pct": 1, "ram_mb": 900}], [{"nombre": "cpu.exe", "cpu_pct": 70, "ram_mb": 10}]))
    return {"sensores": {}, "test_semana": {"estado": "midiendo", "inicio": "2026-01-01T00:00:00", "fin": "2099-01-01T00:00:00"}}


def _lee(**k):
    return {"cpu": 10, "ram": 40, "gpu": 20, "gpu_temp": 50, "gpu_watts": 30, "vram": 900, "cpu_temp": 45, "baja": 0, "sube": 0, "disco": 0, **k}


RED = {"wan": {"ms": 50, "jitter_ms": 3, "perdida_pct": 0}, "lan": {"ms": 1}}


def test_el_minuto_guarda_tambien_el_pico_y_el_fondo():
    r = registro.renglon([_lee(), _lee(cpu=100, gpu=99, gpu_temp=80, baja=5 * 2**20), _lee(gpu=0, baja=9 * 2**20)], RED)
    assert (r["cpu_max"], r["gpu_min"], r["gpu_max"], r["gpu_temp_max"], r["bajada_mb"], r["red_ms"], r["router_ms"]) == (100, 0, 99, 80, 9, 50, 1)


def test_sin_tarjeta_ni_red_no_inventa():
    r = registro.renglon([_lee(gpu=None, gpu_temp=None, cpu_temp=None)], {})
    assert r["gpu_max"] is None and r["cpu_temp_max"] is None and r["red_ms"] is None and registro.raros(r, []) == []


def test_calor_latencia_y_perdida_se_anotan_una_vez_con_el_culpable(cfg):
    r = registro.renglon([_lee(gpu_temp=88, cpu_temp=95)], {"wan": {"ms": 300, "perdida_pct": 40}, "lan": {}})
    tipos = [t for t, _ in registro.raros(r, [50] * 6)]
    assert set(tipos) == {"calor", "red_pico", "red_perdida"}
    assert registro.raros(r | {"gpu_temp_max": 50, "cpu_temp_max": 50, "red_perdida_pct": 0}, [280] * 6) == []  # en esa conexión es lo normal
    a = registro.Avisador(cfg)
    assert a("calor", "tarjeta a 88 °C", "juego.exe") and not a("calor", "tarjeta a 89 °C")
    (_, tipo, detalle), = vigia.eventos_recientes(cfg)
    assert tipo == "calor" and "juego.exe" in detalle and "cpu.exe" in detalle


def test_bajones_de_fps(cfg, monkeypatch):
    assert registro.bajon(50, 40, [140, 150, 145]) and registro.bajon(140, 20, []) and not registro.bajon(140, 90, [145, 150, 140])
    monkeypatch.setattr(monitoreo_juegos, "activo", lambda c: False)
    monkeypatch.setattr(monitoreo_juegos, "juegos_abiertos", lambda c: {7: "juego.exe"})
    vistos = []
    monkeypatch.setattr(fps, "medir_actual", lambda n, **k: vistos.append(k) or ({"fps": 60, "fps_1pc_bajo": 45, "ms_mediana": 16}, ""))
    avisos = []
    registro.medir_fps(cfg, lambda *a: avisos.append(a), {"juego.exe": deque([150, 150, 150])})
    assert avisos[0][0] == "bajon_fps" and vistos[0]["detener"]() is False  # con «detener» nunca se abre el permiso de Windows
    monkeypatch.setattr(fps, "medir_actual", lambda n, **k: (None, "sin permiso"))
    assert registro.medir_fps(cfg, None, {}) == "sin permiso"


def _correr(cfg, monkeypatch, minutos):
    """El hilo de verdad, con un reloj que avanza 20 s por vuelta."""
    t = [datetime(2026, 12, 22, 10, 0)]

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return t[0]
    monkeypatch.setattr(registro, "datetime", Reloj)
    monkeypatch.setattr(nucleo, "cargar_config", lambda: cfg)
    monkeypatch.setattr(vigia, "detectar_juego", lambda c: None)
    monkeypatch.setattr(red_router, "ultima", lambda c: RED)
    monkeypatch.setattr(registro, "lectura", lambda c, tarjeta=True: _lee())
    fin = t[0] + timedelta(minutes=minutos)
    registro._anotar_sensores(lambda x: pytest.fail(x), seguir=lambda: t[0] < fin, dormir=lambda s: t.__setitem__(0, t[0] + timedelta(seconds=20)))


def test_el_hilo_guarda_cada_minuto_y_apagar_no_borra_lo_anterior(cfg, monkeypatch):
    _correr(cfg, monkeypatch, 5)
    _correr(cfg, monkeypatch, 3)  # la PC se apagó y volvió: sigue sobre lo mismo
    with registro._db(cfg) as con:
        assert con.execute("SELECT COUNT(*), MIN(red_ms) FROM registro").fetchone() == (4, 50)
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'procesos_pesados'").fetchone()


@pytest.mark.parametrize("hilo", ["_anotar_sensores", "_anotar_fps"])
def test_si_un_hilo_truena_luna_lo_anota_para_repararse(hilo, monkeypatch):
    """2026-12-27: KeyError 'memory_info' salió 7 veces solo en vigia.log y la autorreparación nunca lo vio."""
    from luna import autoreparar, nucleo
    error, anotados, vueltas = KeyError("memory_info"), [], iter((True, False))

    def truena():
        raise error
    monkeypatch.setattr(nucleo, "cargar_config", truena)
    monkeypatch.setattr(autoreparar, "anotar", anotados.append)
    getattr(registro, hilo)(lambda t: None, seguir=lambda: next(vueltas), dormir=lambda s: None)
    assert anotados == [error]


def test_sin_semana_en_curso_no_registra(cfg, monkeypatch):
    cfg["test_semana"]["estado"] = "terminado"
    _correr(cfg, monkeypatch, 3)
    with registro._db(cfg) as con:
        assert con.execute("SELECT COUNT(*) FROM registro").fetchone()[0] == 0
    assert "No hay una semana" in registro.comprobar(cfg)


def test_el_resumen_llega_a_las_metricas_de_la_semana(cfg):
    registro.guardar(cfg, registro.renglon([_lee(gpu_temp=77)], RED), "juego.exe", "2026-12-22T10:00")
    with registro._db(cfg) as con:
        con.execute("INSERT INTO registro_fps VALUES ('2026-12-22T10:00:10','juego.exe',144,90,6.9)")
    vigia.evento(cfg, "bajon_fps", "x")
    t = semana_uso.metricas(cfg, "2026-12-22T09:00:00", "2026-12-23T00:00:00")["registro"]
    assert "juego.exe 144" in t and "Internet: 50 ms" in t and "77 °C" in t and "1 bajones de FPS" in t


def test_un_hilo_caido_se_levanta(monkeypatch):
    monkeypatch.setattr(registro, "_hilos", [])
    monkeypatch.setattr(registro, "_anotar_sensores", _corto := type("F", (), {"__name__": "_anotar_sensores", "__call__": lambda s, log: None})())
    monkeypatch.setattr(registro, "_anotar_fps", type("F", (), {"__name__": "_anotar_fps", "__call__": lambda s, log: None})())
    assert registro.asegurar() and [h.join() for h in registro._hilos] and registro.asegurar() and len(registro._hilos) == 2


def test_en_una_pc_nueva_se_instala_todo_lo_que_mide(monkeypatch):
    guiones = []
    monkeypatch.setattr(automaticos, "ps", lambda g: guiones.append(g) or ("ok", None))
    monkeypatch.setattr(automaticos, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(red_router, "instalar", lambda: guiones.append("red") or "Running")
    assert "Sensor de red: Running" in automaticos.instalar({"sensores": {}}, con_smart=False)
    assert "red" in guiones and "-AtLogOn" in guiones[0] and "RepetitionInterval" in guiones[0] and "SensorRed" in salud.TAREAS
    e = {"tipo": "escritorio", "fabricante": "", "cpu": "AMD", "gpu_vendedores": []}
    con = lambda usos: any("PresentMon" in n for n, _ in primer_arranque.apps_para({**e, "usos": usos}))
    assert con(["juegos"]) and not con(["oficina"])
    assert "grupo_puesto.txt" in (rutas.INSTALAR / "Desinstalar-Luna.ps1").read_text(encoding="utf-8-sig")

MEDIDO = {"tarjeta_ms": 60, "lectura_ms": 70, "procesos_ms": 100, "hilos": 16, "ram_gb": 16, "ram_usada_pct": 35, "cpu_ahora_pct": 5}


def test_ollama_crea_los_sensores_de_cada_pc(cfg, monkeypatch):
    visto = []
    plan = registro.LIGERO.model_copy(update={"lectura_s": 10, "fps": False, "por_que": "Aguanta."})
    monkeypatch.setattr(nucleo, "chat_json", lambda c, m, mensajes, f, **k: visto.append(mensajes[1]["content"]) or plan)
    cfg["cerebro"] = {"modelo": "x"}
    t = registro.planear(cfg, "Laptop vieja", ["oficina"], MEDIDO)
    assert "70 ms" in visto[0] and "se puede leer, 60 ms" in visto[0] and "Laptop vieja" in visto[0] and "cada 10 s" in t and "sin FPS" in t
    assert registro.plan_de(cfg).lectura_s == 10
    monkeypatch.setattr(nucleo, "chat_json", lambda *a, **k: 1 / 0)
    assert "ligero" in registro.planear(cfg, "", (), MEDIDO) and registro.plan_de(cfg) == registro.LIGERO


def test_una_pc_ahogada_frena_los_sensores_aunque_el_plan_pida_mas():
    assert registro.freno(5, 0.07) == 5 and registro.freno(5, 2) == 40 and registro.freno(5, 60) == 300
    assert registro.plan_de({"registro": {"lectura_s": 1}}) == registro.LIGERO  # fuera de los límites no vale
