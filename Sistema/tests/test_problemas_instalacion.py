"""2026-12-22: lo que falló al instalar Luna en otra PC (Luna_problemas_instalacion.txt). Sin tocar programas de verdad."""
import json
import subprocess
import time
from datetime import datetime

import pytest

from luna import ahorro_limpio, apps_luna, inicio, instalar, limpieza, panel_luna, primer_arranque as pa, rutas, ventiladores as v

LHM = {"/lpc/nct6798d/0/fan/0": ("CPU Fan", 900), "/lpc/nct6798d/0/control/0": ("CPU Fan", 40),
       "/intelcpu/0/temperature/6": ("CPU Package", 50)}


@pytest.fixture
def otra_pc(tmp_path, monkeypatch):
    """FanControl instalado, con su asistente sin terminar: todavía no hay userConfig.json."""
    exe = tmp_path / "FanControl.exe"
    exe.write_bytes(b"")
    for nombre, valor in (("EXE", exe), ("CONFIGS", tmp_path), ("BASE", tmp_path / "userConfig.json"),
                          ("DETECCION", tmp_path / "luna_deteccion.json")):
        monkeypatch.setattr(v, nombre, valor)
    monkeypatch.setattr(v, "leer_lhm", lambda carpeta, vigencia_s=120: LHM)
    monkeypatch.setattr(v.subprocess, "Popen", lambda *a, **k: pytest.fail("no debe abrir nada"))
    corridas = []
    monkeypatch.setattr(v.subprocess, "run", lambda a, **k: corridas.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    return corridas


def _termina_asistente():
    v.BASE.write_text(json.dumps({"FanControl": {"Controls": [{"Identifier": "/lpc/nct6798d/control/0"}], "FanCurves": []}}),
                      encoding="utf-8")


def test_la_vigia_completa_los_ventiladores_al_terminar_el_asistente(otra_pc, monkeypatch):
    avisos = []
    monkeypatch.setattr("luna.centinela.notificar", lambda *a: avisos.append(a))
    monkeypatch.setattr("luna.herramientas.sistema.bitacora", lambda *a, **k: None)
    monkeypatch.setattr(panel_luna, "_fanctrl_corriendo", lambda: True)
    monkeypatch.setitem(panel_luna._fan_config, "visto", float("-inf"))
    est, calma = {"ventiladores_falla": "normal"}, {"juego": None, "stream": None}
    tick = lambda t: panel_luna._ventiladores(est, calma, "balanced", "normal", t)  # noqa: E731
    assert "asistente" in tick(0) and tick(70) is None and len(avisos) == 1  # el motivo se dice una vez
    _termina_asistente()
    assert "1 de CPU" in tick(140) and not v.pendiente() and "ventiladores_falla" not in est
    d = json.loads(v.ruta("normal").read_text(encoding="utf-8"))["FanControl"]["Controls"][0]
    assert d["SelectedFanCurve"]["SelectedTempSource"]["Identifier"] == "/intelcpu/0/temperature/6"  # el de ESTA PC


def test_cambiar_no_usa_los_ventiladores_de_la_pc_del_autor(otra_pc):
    with pytest.raises(RuntimeError, match="asistente"):
        v.cambiar("normal")
    _termina_asistente()
    assert "Normal" in v.cambiar("normal") and otra_pc[-1][0] == "schtasks"
    assert v.perfil_puesto() is None
    (v.CONFIGS / "CACHE").write_text('{"CurrentConfigFileName": "Luna_Normal.json"}', encoding="utf-8")
    assert v.perfil_puesto() == "normal"


def test_las_tareas_se_registran_aunque_falte_el_asistente(otra_pc, tmp_path, monkeypatch):
    guiones = []
    monkeypatch.setattr("luna.herramientas.sistema.como_admin", lambda s: guiones.append(s) or ("", None))
    monkeypatch.setattr(rutas, "PROGRAMAS", tmp_path)
    (tmp_path / "FanControl").mkdir()
    monkeypatch.setattr(v, "configurar", lambda: (_ for _ in ()).throw(RuntimeError("falta el asistente")))
    with pytest.raises(RuntimeError):
        instalar._ventiladores()
    assert any("luna_tareas.ps1" in g for g in guiones)


def _solo(clave, cfg, monkeypatch):
    monkeypatch.setattr(pa, "PASOS_VERIFICAR", [p for p in pa.PASOS_VERIFICAR if p[0] == clave])

    class Av:
        def empezar(self, *a):
            pass

        def __call__(self, *a):
            pass
    return pa.verificar(cfg, Av())


def test_verificar_no_da_por_buenos_los_ventiladores_sin_perfiles(otra_pc, monkeypatch):
    monkeypatch.setattr(pa, "_proceso", lambda nombre: True)
    monkeypatch.setattr("luna.luces.leer_estado", lambda: {})
    ok, _, texto = _solo("programas", {}, monkeypatch)
    assert not ok and "sin los perfiles de Luna" in texto
    _termina_asistente()
    (v.CONFIGS / "CACHE").write_text('{"CurrentConfigFileName": "Luna_Normal.json"}', encoding="utf-8")
    ok, _, texto = _solo("programas", {}, monkeypatch)
    assert ok and "con los perfiles de Luna" in texto and "no pude" not in texto


def test_verificar_avisa_si_el_procesador_se_calento(tmp_path, monkeypatch):
    from luna import registro, sensores, vigia
    monkeypatch.setattr(sensores, "carpeta", lambda cfg: tmp_path)
    ok, _, texto = _solo("calor", {}, monkeypatch)
    assert ok and "No hay lecturas" in texto
    with vigia._db({}) as con:
        con.execute("INSERT INTO muestras (fecha, cpu_temp_c) VALUES (?, 51)", (datetime.now().isoformat(),))
    assert "51 °C" in _solo("calor", {}, monkeypatch)[2]
    registro.guardar({}, {**dict.fromkeys(registro.CAMPOS), "cpu_temp_max": 92}, None)
    ok, _, texto = _solo("calor", {}, monkeypatch)
    assert not ok and "92 °C" in texto and "disipador" in texto


def test_la_ia_no_ofrece_quitar_lo_que_puso_luna():
    cfg = {"windows": {"programas_protegidos": {"contiene": []}}, "vigia": {"procesos_protegidos": [], "exes_stream": []}}
    p = lambda n, u="": limpieza.protegido({"nombre": n, "editor": "", "ubicacion": u}, cfg)  # noqa: E731
    assert p("Node.js") and p("Moon") and p("PawnIO") and p("FanControl") and p("Otro", str(rutas.BASE / "Programas" / "X"))
    assert not p("Moonlight Game Streaming") and not p("Bonzi Buddy") and not p("OBS Studio")
    assert limpieza.de_luna("OBS Studio", "", {"uso_equipo": {"usos": ["stream"]}})
    tarea = {"tipo": "tarea", "nombre": "FanControl", "comando": r"C:\Users\x\Luna\Programas\FanControl\FanControl.exe"}
    assert inicio.protegido(tarea, cfg) and not inicio.protegido({**tarea, "nombre": "Adobe Update", "comando": "a.exe"}, cfg)


def test_ollama_no_deja_su_ventana_y_respeta_la_que_ya_estaba(monkeypatch):
    import psutil

    class P:
        def __init__(self, pid, nombre):
            self.pid, self.info, self.cerrado = pid, {"name": nombre, "pid": pid}, False

        def terminate(self):
            self.cerrado = True
    vieja, nueva, servidor = P(1, "ollama app.exe"), P(2, "ollama app.exe"), P(3, "ollama.exe")
    lista = [vieja]
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: list(lista))
    with apps_luna.sin_ventana_ollama(despues_s=1) as hilo:
        lista += [servidor]
    lista += [nueva]  # sale cuando el instalador ya terminó
    fin = time.monotonic() + 5
    while not nueva.cerrado and time.monotonic() < fin:
        time.sleep(0.05)
    hilo.join(5)
    assert nueva.cerrado and not vieja.cerrado and not servidor.cerrado and not hilo.is_alive()


def test_en_la_semana_de_uso_limpio_no_adelanta_la_suspension(tmp_path, monkeypatch):
    from luna.herramientas import optimizacion
    eco = {"VIDEONORMALLEVEL": (40, 15), "VIDEOIDLE": (60, 45), "STANDBYIDLE": (1800, 900)}
    activo = ["normal"]
    monkeypatch.setattr(ahorro_limpio, "ESTADO", tmp_path / "a.json")
    monkeypatch.setattr(ahorro_limpio, "leer_ajuste", lambda plan, a: eco[a])
    monkeypatch.setattr(ahorro_limpio, "poner_ajuste", lambda plan, a, val: eco.update({a: tuple(val)}) or True)
    monkeypatch.setattr(ahorro_limpio, "_powercfg", lambda op, plan: activo.__setitem__(0, plan))
    monkeypatch.setattr(optimizacion, "plan_activo", lambda: activo[0])
    monkeypatch.setattr(panel_luna, "leer_estado", dict)
    monkeypatch.setattr(panel_luna, "perfil_norbanner", lambda: "balanced")
    monkeypatch.setattr(v, "cambiar", lambda p: p)
    cfg = {"acciones": {"perfil_juego": {"plan_ahorro": "eco"}}}
    assert "como la tiene Windows" in ahorro_limpio.seguir(cfg, True, suspender_s=None)
    assert activo == ["eco"] and eco["STANDBYIDLE"] == (1800, 900)
    ahorro_limpio.seguir(cfg, True, suspender_s=210)  # se acabó la semana
    assert eco["STANDBYIDLE"] == (210, 210)
    ahorro_limpio.seguir(cfg, True, suspender_s=None)
    assert eco["STANDBYIDLE"] == (1800, 900)


def test_la_ventana_de_luna_se_queda_al_frente():
    t = (rutas.INSTALAR / "Instalar-Luna.ps1").read_text(encoding="utf-8-sig")
    assert 'Topmost="True"' in t
    envio = t[t.index("function Send-Respuesta"):t.index("function Show-Pregunta")]
    assert "Topmost" not in envio  # contestar una pregunta la mandaba atrás
    assert "Topmost = $false" in t[t.index("function Show-Final"):t.index("$ventana.Add_KeyDown")]
