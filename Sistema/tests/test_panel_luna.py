"""Luna System (2026-12-15): rendimiento automático con los sensores, sincronización perfil ↔ plan de energía y la
página Luna del panel (plan → Aplicar). Sin tocar Norbanner, Windows ni Ollama de verdad."""
import json

import pytest

from luna import panel_luna as pl
from luna.herramientas import norbanner

CFG = {"acciones": {"perfil_juego": {"plan_juego": "JUEGO", "plan_normal": "NORMAL", "plan_ahorro": "AHORRO"}}}
CALMA = {"juego": None, "stream": None, "cpu_pct": 10, "gpu_pct": 5, "cpu_c": 50, "gpu_c": 45}


def test_plan_activo_lee_la_salida_localizada(monkeypatch):
    from types import SimpleNamespace

    from luna.herramientas import optimizacion

    guid = "381b4222-f694-41f0-9685-ff5bb260df2e"
    salida = b"GUID de plan de energ\xa1a: " + guid.encode("ascii") + b"  (Equilibrado)"
    monkeypatch.setattr(optimizacion.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(returncode=0, stdout=salida))
    assert optimizacion.plan_activo() == guid


def test_decidir():
    assert pl.decidir({**CALMA, "juego": "Fortnite"}, "visual")[0] == "max"
    assert pl.decidir({**CALMA, "stream": "obs64"}, "visual")[0] == "max"
    assert pl.decidir(CALMA, "visual", [90, 92, 88])[0] == "max"  # carga alta sostenida
    assert pl.decidir(CALMA, "visual", [95])[0] == "visual"  # un pico solo no cuenta
    assert pl.decidir({**CALMA, "gpu_c": 87}, "visual")[0] == "balanced"  # calor sin juego
    assert pl.decidir({**CALMA, "juego": "x", "gpu_c": 90}, "visual")[0] == "max"  # jugando manda el juego
    assert pl.decidir(CALMA, "visual", [10, 12, 9]) == ("visual", "uso normal")


@pytest.fixture(autouse=True)
def _registro_pruebas(tmp_path, monkeypatch):
    from luna import chat_registros

    monkeypatch.setattr(chat_registros, "carpeta_compartida", lambda: tmp_path)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    shell = tmp_path / "shell.json"
    shell.write_text(json.dumps({"appearance": {"performance": "balanced"}}), encoding="utf-8")
    monkeypatch.setattr(norbanner, "RUTA", shell)
    monkeypatch.setattr(norbanner, "recargar", lambda d: shell.write_text(json.dumps(d), encoding="utf-8"))
    estado = {"plan": "NORMAL", "puestos": []}

    def plan_energia(cfg, modo):
        estado["plan"] = {"juego": "JUEGO", "normal": "NORMAL", "ahorro": "AHORRO"}[modo]
        estado["puestos"].append(modo)
        return "ok", None
    from luna.herramientas import optimizacion
    monkeypatch.setattr(optimizacion, "plan_activo", lambda: estado["plan"])
    monkeypatch.setattr(optimizacion, "plan_energia", plan_energia)
    pl._cargas.clear()
    pl._candidato.update(perfil=None, desde=0.0)
    pl._largas.clear()
    pl._plan_candidato.update(plan=None, desde=0.0)
    pl._fan_candidato.update(perfil=None, desde=0.0)
    # Ventiladores falsos: las pruebas nunca tocan FanControl de verdad.
    from luna import ventiladores
    estado["ventiladores"] = []
    monkeypatch.setattr(ventiladores, "cambiar", lambda p: estado["ventiladores"].append(p) or f"Ventiladores en {p}.")
    from luna import luces  # el escritorio de la PC de verdad no cuenta: en reposo es Limpio y tick no hace nada
    monkeypatch.setattr(luces, "escritorio_limpio", lambda *a: False)
    monkeypatch.setattr(pl, "_fanctrl_corriendo", lambda: True)
    monkeypatch.setattr(pl, "_quien_carga", lambda: {"nombre": "blender.exe", "cpu_pct": 61.0})
    monkeypatch.setattr(ventiladores, "pendiente", lambda: False)
    falso_exe = tmp_path / "FanControl.exe"
    falso_exe.write_bytes(b"")
    monkeypatch.setattr(ventiladores, "EXE", falso_exe)
    monkeypatch.setattr(pl, "_ruta_estado", lambda: tmp_path / "rendimiento_luna.json")
    return estado


def _perfil():
    return norbanner.leer()["appearance"]["performance"]


def test_automatico_sube_con_el_juego_sin_parpadear(pc):
    assert pl.tick(CFG, CALMA, ahora=0) is None
    juego = {**CALMA, "juego": "Fortnite"}
    texto = pl.tick(CFG, juego, ahora=5)
    assert _perfil() == "balanced" and "Rendimiento" not in (texto or "")  # todavía no: esperando ESTABLE_S
    assert pc["ventiladores"] == ["juego"]  # los ventiladores sí: el calor del juego no espera
    texto = pl.tick(CFG, juego, ahora=5 + pl.ESTABLE_S)
    assert "Rendimiento máximo" in texto and _perfil() == "max"
    assert pc["puestos"] == []  # en juego el plan de energía lo maneja la vigía
    for t in range(40, 40 + pl.VENTANA * 5, 5):  # se cierra el juego: vuelve a tu perfil base
        pl.tick(CFG, CALMA, ahora=t)
    pl.tick(CFG, CALMA, ahora=1000)
    assert _perfil() == "balanced"


def test_lo_que_eliges_en_el_panel_es_tu_perfil_base(pc):
    pl.tick(CFG, CALMA, ahora=0)
    d = norbanner.leer()
    d["appearance"]["performance"] = "visual"  # el usuario lo cambia en la página Rendimiento
    norbanner.RUTA.write_text(json.dumps(d), encoding="utf-8")
    assert "Visual" in pl.tick(CFG, CALMA, ahora=5)
    assert pl.leer_estado()["perfil_base"] == "visual"
    d["appearance"]["performance"] = "max"
    norbanner.RUTA.write_text(json.dumps(d), encoding="utf-8")
    assert "plan de energía juego" in pl.tick(CFG, CALMA, ahora=10) and pc["puestos"] == ["juego"]


def test_vigia_respeta_el_plan_que_acaba_de_poner_luna(pc, monkeypatch):
    from types import SimpleNamespace

    from luna import vigia

    pc["plan"] = "ALTO"
    monkeypatch.setattr(vigia, "_plan_visto", {"plan": "ALTO"})
    monkeypatch.setattr(vigia.psutil, "process_iter", lambda _: [SimpleNamespace(info={"name": "MSI.CentralServer"})])
    restaurados = []

    def aplicar(comando, **kwargs):
        restaurados.append(comando[-1])
        pc["plan"] = comando[-1]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(vigia.subprocess, "run", aplicar)
    for t in (0, pl.ESTABLE_S + 1):
        pl.tick(CFG, CALMA, ahora=t, al_cambiar_plan=vigia.recordar_plan_luna)
    vigia.cuidar_plan_msi()
    assert pc["plan"] == "NORMAL"
    assert restaurados == []

    pc["plan"] = "ALTO"
    vigia.cuidar_plan_msi()
    assert restaurados == ["NORMAL"]


def test_sin_automatico_el_perfil_sigue_al_plan(pc):
    est = pl.leer_estado()
    est["automatico"] = False
    pl.guardar_estado(est)
    pl.tick(CFG, CALMA)
    pc["plan"] = "JUEGO"  # Luna (modo juego) puso Máximo rendimiento
    assert "Rendimiento máximo" in pl.tick(CFG, CALMA) and _perfil() == "max"
    pc["plan"] = "NORMAL"
    pl.tick(CFG, CALMA)
    assert _perfil() == "balanced"


def test_panel_plan_y_aplicar(monkeypatch, tmp_path):
    from luna import cadena
    from luna.agentes import windows
    plan = {"explicacion": "Pongo la barra arriba.", "acciones": [{"herramienta": "norbanner", "args": {"lado": "arriba"}}]}

    def atender(peticion, cfg, confirmar):
        windows._ctx["entregando"] = plan
        windows._ctx["solo"] = ("norbanner", "deshacer")
        confirmar()
        raise AssertionError("no debe aplicar nada")
    monkeypatch.setattr(cadena, "atender", atender)
    r = pl.planear(CFG, "pon la barra arriba")
    assert r["tipo"] == "plan" and r["acciones"][0]["herramienta"] == "norbanner" and r["acciones"][0]["revertir"]
    aplicado = []
    monkeypatch.setattr(windows, "preparar", lambda p, c, d: {"dominio": d})
    monkeypatch.setattr(windows, "validar", lambda resp, cfg: None)
    monkeypatch.setattr(windows, "entregar", lambda resp, cfg, conf, origen: aplicado.append(
        (json.loads(resp), conf(), origen)) or "norbanner: listo")
    assert pl.aplicar(CFG, "otro-id")["tipo"] == "error"
    r2 = pl.aplicar(CFG, r["id"])
    assert r2 == {"tipo": "aplicado", "texto": "norbanner: listo"}
    assert aplicado[0][0] == plan and aplicado[0][1] is True and "Luna System" in aplicado[0][2]
    assert windows._ctx["solo"] == ("norbanner", "deshacer")
    assert pl.aplicar(CFG, r["id"])["tipo"] == "error"  # un plan se aplica una sola vez


def test_panel_aplicar_revalida(monkeypatch):
    from luna import cadena
    from luna.agentes import windows
    monkeypatch.setattr(cadena, "atender", lambda p, c, confirmar: (windows._ctx.update(
        entregando={"acciones": [{"herramienta": "norbanner", "args": {}}]}), confirmar()))
    r = pl.planear(CFG, "x")
    monkeypatch.setattr(windows, "preparar", lambda p, c, d: {})
    monkeypatch.setattr(windows, "validar", lambda resp, cfg: "ya no es válido")
    monkeypatch.setattr(windows, "entregar", lambda *a, **k: pytest.fail("no debe aplicar"))
    assert "ya no es válido" in pl.aplicar(CFG, r["id"])["texto"]


def test_panel_respuesta_sin_plan_y_salida(monkeypatch, capsys, tmp_path):
    from luna import cadena
    monkeypatch.setattr(cadena, "atender", lambda p, c, confirmar: {"respuesta": "Tu PC está bien.", "aprobado": True})
    pl.main(["plan", "como", "esta", "mi", "pc"], CFG)
    ultima = capsys.readouterr().out.strip().splitlines()[-1]
    assert ultima.startswith(pl.MARCA)
    assert json.loads(ultima[len(pl.MARCA):]) == {"tipo": "respuesta", "texto": "Tu PC está bien."}
    registro = (tmp_path / "panel-Luna.txt").read_text(encoding="utf-8")
    assert "como esta mi pc" in registro and "Tu PC está bien." in registro
    pl.main(["borra", "todo"], CFG)
    assert "Uso:" in capsys.readouterr().out


def test_sin_vidrio_parchado_fondo_sigue_pidiendo_max(tmp_path, monkeypatch):
    monkeypatch.setattr(norbanner, "_ruta_parche", lambda: tmp_path / "parche.json")
    d = {"appearance": {"performance": "balanced", "transparency": {"enabled": True, "base": 0.0}}}
    assert norbanner.estado(d)["fondo"] is True  # sin parche del vidrio, balanced pinta la franja
    assert norbanner.con_general(d, {"fondo": False})["appearance"]["performance"] == "max"
    norbanner.guardar_parche(tmp_path / "n.exe", "0.1.90", vidrio=True)
    assert norbanner.estado(d)["fondo"] is False  # con el parche: el perfil queda libre
    assert norbanner.con_general(d, {"fondo": False})["appearance"]["performance"] == "balanced"


def test_sin_trabajo_fuerte_la_energia_es_baja_o_equilibrada(pc):
    """Pedido 2026-12-16: "si la computadora no esta recibiendo trabajos fuertes su uso de energia debe ser bajo o
    equilibrado". Un plan de alto consumo puesto por otro (Alto rendimiento) baja a Equilibrado; tras ~10 min casi sin
    uso, Economizador; al volver a usar la PC, Equilibrado al instante; con carga fuerte, Máximo rendimiento."""
    pc["plan"] = "ALTO"  # "otro" plan: el que estaba puesto por error
    t = 0
    pl.tick(CFG, CALMA, ahora=t)
    t += pl.ESTABLE_S
    assert "Equilibrado" in pl.tick(CFG, CALMA, ahora=t) and pc["plan"] == "NORMAL"
    quieta = {**CALMA, "cpu_pct": 3, "gpu_pct": 2}
    for _ in range(pl.REPOSO_LECTURAS + 3):
        t += 15
        pl.tick(CFG, quieta, ahora=t)
    assert pc["plan"] == "AHORRO"
    t += 15
    texto = pl.tick(CFG, {**CALMA, "cpu_pct": 55}, ahora=t)  # vuelves a usarla: sin esperar
    assert pc["plan"] == "NORMAL" and "Economizador → Equilibrado" in texto
    fuerte = {**CALMA, "cpu_pct": 95}
    for _ in range(20):  # ~1 min de promedio alto + 30 s estable del perfil + 30 s del plan
        t += 15
        pl.tick(CFG, fuerte, ahora=t)
    assert pc["plan"] == "JUEGO"


def test_decidir_plan():
    quieta = [3] * pl.REPOSO_LECTURAS
    assert pl.decidir_plan({**CALMA, "juego": "x"}, "max", quieta) is None  # el juego lo maneja la vigía
    assert pl.decidir_plan(CALMA, "max", []) == "juego"
    assert pl.decidir_plan(CALMA, "balanced", quieta) == "ahorro"
    assert pl.decidir_plan(CALMA, "balanced", quieta[:-5]) == "normal"  # todavía no pasan ~10 min
    assert pl.decidir_plan(CALMA, "balanced", quieta[:-1] + [60]) == "normal"  # un pico reciente: no es reposo


def test_ventiladores_siguen_lo_que_haces(pc):
    """Pedido 2026-12-16: "la velocidad de los ventiladores que la determine luna ya que tiene perfiles de juegos y
    de que se esta haciendo". Juego al instante; Normal tras 30 s estable; Silencio con el Economizador."""
    t = 0
    pl.tick(CFG, CALMA, ahora=t)
    t += pl.ESTABLE_S
    pl.tick(CFG, CALMA, ahora=t)
    assert pc["ventiladores"] == ["normal"]
    t += 5
    assert "Juego" in pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=t) or pc["ventiladores"][-1] == "juego"
    assert pc["ventiladores"][-1] == "juego"  # sin esperar
    quieta = {**CALMA, "cpu_pct": 3, "gpu_pct": 2}
    for _ in range(pl.REPOSO_LECTURAS + 8):
        t += 15
        pl.tick(CFG, quieta, ahora=t)
    assert pc["plan"] == "AHORRO" and pc["ventiladores"][-1] == "silencio"
    n = len(pc["ventiladores"])
    pl.tick(CFG, quieta, ahora=t + 15)
    assert len(pc["ventiladores"]) == n  # no repite el mismo perfil


def test_ventiladores_fijos_y_fallas(pc, monkeypatch):
    """Si pides un perfil fijo, el automático no lo toca; si FanControl falla, avisa una sola vez."""
    est = pl.leer_estado()
    est["ventiladores_fijo"] = "silencio"
    pl.guardar_estado(est)
    pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=0)
    assert pc["ventiladores"] == []
    est = pl.leer_estado()
    est.pop("ventiladores_fijo")
    pl.guardar_estado(est)
    from luna import ventiladores

    def falla(p):
        raise RuntimeError("sin tarea")
    monkeypatch.setattr(ventiladores, "cambiar", falla)
    assert "No pude" in pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=5)
    assert "No pude" not in (pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=10) or "")


def test_tarjeta_ventiladores(pc, monkeypatch, capsys):
    """Pedido 2026-12-16: "agrega los ventiladores al panel de luna"."""
    import json as _json
    monkeypatch.setattr(pl, "_gpu_ventilador", lambda: {"temp": 41, "fan": 0})
    r = pl.ventiladores_panel([])
    assert r["tipo"] == "ventiladores" and r["modo"] == "auto" and r["gpu"]["temp"] == 41
    assert set(r["curvas"]) == {"silencio", "normal", "juego"} and r["curvas"]["juego"]["gabinete"][-1][1] == 100
    r = pl.ventiladores_panel(["modo", "silencio"])
    assert r["modo"] == "silencio" and r["activo"] == "silencio" and pc["ventiladores"] == ["silencio"]
    pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=0)
    assert pc["ventiladores"] == ["silencio"]  # fijo: el automático no lo toca
    r = pl.ventiladores_panel(["modo", "auto"])
    assert r["modo"] == "auto"
    pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=5)
    assert pc["ventiladores"][-1] == "juego"
    assert pl.ventiladores_panel(["modo", "turbo"])["tipo"] == "error"
    pl.main(["ventiladores"], CFG)
    assert _json.loads(capsys.readouterr().out.split(pl.MARCA, 1)[1])["tipo"] == "ventiladores"


def test_ventiladores_con_automatico_apagado(pc):
    est = pl.leer_estado()
    est["automatico"] = False
    pl.guardar_estado(est)
    pl.tick(CFG, {**CALMA, "juego": "Fortnite"}, ahora=0)
    assert pc["ventiladores"] == ["juego"]
