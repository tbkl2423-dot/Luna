"""Hardware (plan de la IA), vigía e informe: solo lógica, sin modelos, tareas ni cambios en Windows."""
import copy
import types
from datetime import date, datetime

import pytest

from luna import hardware, informe, nucleo, sensores, vigia

CFG = nucleo.cargar_config()
INV = {"discos": [{"nombre": "SAMSUNG MZVL", "tipo": "SSD", "bus": "NVMe", "letras": "E:"},
                  {"nombre": "KINGSTON SFYRS", "tipo": "SSD", "bus": "NVMe", "letras": "C:"},
                  {"nombre": "ADATA SU630", "tipo": "SSD", "bus": "SATA", "letras": "D:"},
                  {"nombre": "APPLE HDD HTS", "tipo": "HDD", "bus": "SATA", "letras": "F:"}],
       "cpu": "Ryzen", "ram_gb": 16, "gpus": ["RTX"]}
CTX = {"instalados": ["rainmeter", "translucenttb", "windhawk"], "apps_instaladas": [], "diseno": {
    "barra": None, "widgets": [], "windhawk": {"mods": {}}, "fondo": None}}


def _plan(**cambios):
    base = {"motivo": "x" * 130, "minutos_entre_muestras": 15, "smart_diario": True,
            "umbrales": {"gpu_temp_c": 85, "ram_pct": 90, "disco_libre_pct": 15},
            "perfiles": [{"rol": "jugar", "pausar_widgets": True}, {"rol": "normal"},
                         {"rol": "optimizacion_unica", "telemetria": True, "servicios": ["Fax"]},
                         {"rol": "escritorio_limpio", "barra_efecto": "clear", "quitar_widgets": True}]}
    base.update(cambios)
    return hardware.Plan.model_validate(base)


def test_plan_valido_y_descripciones_del_codigo():
    p = _plan()
    assert hardware.revisar(p, CFG, CTX) is None
    nuevos = hardware.convertir(p, CFG)
    assert "pausa los widgets" in nuevos["jugar"]["descripcion"]
    assert nuevos["optimizacion_unica"]["acciones"][1]["args"] == {"servicios": ["Fax"]}
    assert "Fax en Disabled" in nuevos["optimizacion_unica"]["descripcion"]


@pytest.mark.parametrize("perfiles, error", [
    ([{"rol": "jugar"}, {"rol": "jugar"}], "repetidos"),
    ([{"rol": "jugar"}, {"rol": "escritorio_limpio", "quitar_widgets": True}], "obligatorios"),
    ([{"rol": "jugar"}, {"rol": "normal"}, {"rol": "optimizacion_unica"}], "telemetria=true"),
    ([{"rol": "jugar"}, {"rol": "normal"}, {"rol": "optimizacion_unica", "servicios": ["WinDefend"]}], "servicios"),
])
def test_plan_invalido(perfiles, error):
    assert error in hardware.revisar(_plan(perfiles=perfiles), CFG, CTX)


def test_rangos_seguros_del_esquema():
    with pytest.raises(ValueError):
        _plan(umbrales={"gpu_temp_c": 75, "ram_pct": 90, "disco_libre_pct": 15})  # avisaría en cada partida
    with pytest.raises(ValueError):
        _plan(minutos_entre_muestras=1)


@pytest.mark.parametrize("motivo, error", [
    ("El HDD Samsung en F: es el de más riesgo.", "SSD"),
    ("Los tres SSD NVMe van bien.", "hay 2"),
    ("El HDD en D: preocupa.", "no hay un HDD en D:"),
    ("Muestreo cada 15 s para no perder picos.", "MINUTOS"),
    ("El perfil se purifica cumpliendo la restricción.", "corrección"),
    ("El HDD Apple en F: es el de más riesgo; dos SSD NVMe y un SSD SATA van bien.", None),
])
def test_hechos_falsos_del_motivo(motivo, error):
    r = hardware.hechos_falsos(_plan(motivo=motivo.ljust(130)), INV)
    assert (r is None) if error is None else (error in r)


def test_motivo_contradice_opcion():
    p = _plan(motivo="Para jugar se pausan los widgets y se libera VRAM.".ljust(130),
              perfiles=[{"rol": "jugar", "pausar_widgets": False}, {"rol": "normal"}])
    assert "pausar_widgets=false" in hardware.hechos_falsos(p, INV)


def test_huella_cambia_con_el_hardware():
    otro = copy.deepcopy(INV)
    otro["discos"].append({"nombre": "WD Blue", "gb": 1000})
    assert sensores.huella(INV) != sensores.huella(otro) and sensores.huella(INV) == sensores.huella(copy.deepcopy(INV))


# ---------------- Vigía ----------------

def _proc(nombre, exe):
    return types.SimpleNamespace(info={"name": nombre, "exe": exe})


@pytest.mark.parametrize("nombre, exe, es_juego", [
    ("eldenring.exe", r"D:\SteamLibrary\steamapps\common\ELDEN RING\Game\eldenring.exe", True),
    ("RobloxPlayerBeta.exe", r"C:\Users\x\AppData\Local\Roblox\Versions\v1\RobloxPlayerBeta.exe", True),
    ("RobloxStudioBeta.exe", r"C:\Users\x\AppData\Local\Roblox\Versions\v1\RobloxStudioBeta.exe", False),
    ("wallpaper32.exe", r"C:\Steam\steamapps\common\wallpaper_engine\wallpaper32.exe", False),
    ("steam.exe", r"C:\Program Files (x86)\Steam\steam.exe", False),
    ("VC_redist.x64.exe", r"D:\SteamLibrary\steamapps\common\Steamworks Shared\_CommonRedist\VC_redist.x64.exe", False),
    ("notepad.exe", r"C:\Windows\notepad.exe", False),
])
def test_detectar_juego(nombre, exe, es_juego):
    assert (vigia.detectar_juego(CFG, [_proc(nombre, exe)]) is not None) == es_juego


def test_muestras_y_estadisticas(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG)
    cfg["sensores"]["carpeta"] = str(tmp_path)
    lecturas = iter([{"fecha": "2026-12-07T01:00:00", "cpu_pct": 10, "ram_pct": 40, "gpu_temp_c": 50, "gpu_uso_pct": 5,
                      "gpu_watts": 20, "vram_mb": 1000, "cpu_temp_c": None},
                     {"fecha": "2026-12-07T01:15:00", "cpu_pct": 90, "ram_pct": 60, "gpu_temp_c": 80, "gpu_uso_pct": 99,
                      "gpu_watts": 150, "vram_mb": 7000, "cpu_temp_c": None}])
    monkeypatch.setattr(sensores, "leer", lambda inv=None: next(lecturas))
    vigia.guardar_muestra(cfg)
    vigia.guardar_muestra(cfg, juego="eldenring.exe")
    e = vigia.estadisticas(cfg, "2026-12-07T00:00:00")
    assert e["muestras"] == 2 and e["gpu_temp_max"] == 80 and e["ram_prom"] == 50 and e["en_juego"] == 1
    assert vigia.estadisticas(cfg, "2026-12-08") is None


# ---------------- Informe ----------------

def test_sugerencia_una_sola_por_prioridad():
    cfg = copy.deepcopy(CFG)
    cfg["sensores"]["umbrales"] = {"gpu_temp_c": 85, "ram_pct": 90, "disco_libre_pct": 10}
    caliente = {"gpu_temp_max": 88, "ram_prom": 95}
    lleno = {"F:\\": {"libre_pct": 5, "libre_gb": 20}}
    assert "Servicio" in informe._sugerencia(cfg, [(False, "Servicio X cambió")], caliente, lleno, [])  # lo roto primero
    assert "Respalda" in informe._sugerencia(cfg, [], caliente, lleno, [{"nombre": "HDD", "ReadErrorsUncorrected": 3}])
    assert "F:" in informe._sugerencia(cfg, [], caliente, lleno, [])
    assert "GPU" in informe._sugerencia(cfg, [], caliente, {}, [])
    assert informe._sugerencia(cfg, [], {"gpu_temp_max": 60, "ram_prom": 40}, {}, []) is None


def test_informe_uno_por_dia(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG)
    cfg["sensores"]["carpeta"] = str(tmp_path)
    llamadas = []
    monkeypatch.setattr(informe, "auditar", lambda cfg, estado: llamadas.append(1) or [(True, "todo bien")])
    monkeypatch.setattr(sensores, "espacio", lambda: {"C:\\": {"libre_gb": 300, "libre_pct": 34}})
    t1 = informe.generar(cfg, hoy=date(2026, 12, 7), notificar=False)
    t2 = informe.generar(cfg, hoy=date(2026, 12, 7), notificar=False)
    assert t1 == t2 and len(llamadas) == 1 and "Sugerencia: ninguna" in t1
    assert (tmp_path / "informes" / "2026-12-07.txt").exists()


def test_contexto_ia_sensores_para_los_agentes(monkeypatch):
    sensores._contexto.clear()
    monkeypatch.setattr(sensores, "leer", lambda inv=None: {
        "cpu_pct": 12.0, "ram_pct": 55.0, "cpu_temp_c": None, "gpu_temp_c": 71.0, "gpu_uso_pct": 90.0,
        "gpu_watts": 150.0, "vram_mb": 6000.0})
    monkeypatch.setattr(vigia, "estadisticas", lambda cfg, desde: {
        "muestras": 40, "en_juego": 6, "gpu_temp_max": 82.0, "gpu_temp_prom": 50.0, "cpu_max": 70.0,
        "ram_prom": 45.0, "ram_max": 88.0, "vram_max": 7000.0, "cpu_temp_max": None})
    monkeypatch.setattr(sensores, "procesos", lambda n=5: ([{"nombre": "juego.exe", "ram_mb": 3000}], []))
    cfg = copy.deepcopy(CFG)
    cfg["sensores"]["temp_cpu"] = None
    t = sensores.bloque_ia(cfg)
    assert "GPU 71.0 °C" in t and "GPU máx 82.0 °C" in t and "6 jugando" in t and "juego.exe 3000 MB" in t
    assert "NO se puede leer" in t
    monkeypatch.setattr(sensores, "leer", lambda inv=None: 1 / 0)
    assert sensores.bloque_ia(cfg) == t  # misma lectura para el especialista y su verificador (caché)
    sensores._contexto.clear()
    assert sensores.bloque_ia(cfg) == ""  # si los sensores fallan, la IA sigue sin ellos
    sensores._contexto.clear()
