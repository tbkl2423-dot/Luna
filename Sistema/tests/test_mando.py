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


def test_los_ajustes_de_windows_se_piden_por_chat(monkeypatch):
    """2026-12-29: estaban en el catálogo pero Luna no los veía desde el chat e inventaba uno propio."""
    from luna import metricas, nucleo
    cfg = nucleo.cargar_config()
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: ["telemetria"])
    m = mando.manual("ajustes_juego", "quita bing de la búsqueda", cfg)
    assert "- busqueda_sin_bing:" in m and "- telemetria:" not in m and "ya puestos: telemetria" in m
    assert "SOLO lo que pidió" in m and len(m) < mando.MAX_MANUAL + 600
    for k in cfg["windows"]["ajustes_juego"]["catalogo"]:
        assert k in m


def test_acepta_el_nombre_exacto_en_true_y_nada_mas():
    def args(a):
        return mando.acciones_de([{"mando": "ajustes_juego", "args": a}])[0][0]["args"]
    assert args({"sin_widgets": True}) == {"ajustes": ["sin_widgets"]}
    for a in ({"inventado": False}, {"sin_widgets": False, "busqueda_sin_bing": True}, {"inventado": True}, {"sin_widgets": True, "inventado": True}, {}):
        assert args(a) == a  # lo dudoso lo rechaza la revisión de siempre


def test_no_dice_que_aplico_lo_que_no_aplico(monkeypatch):
    """2026-12-29: tras varios planes rechazados contestó «He aplicado el ajuste»."""
    from luna import equipo_ia, luces, nucleo, taller
    cfg = nucleo.cargar_config()
    monkeypatch.setattr(equipo_ia, "falta", lambda: False)
    monkeypatch.setattr(luces, "en_juego", lambda: False)
    monkeypatch.setattr(taller, "reusables", lambda: {})
    monkeypatch.setattr(taller, "perfil_pc", lambda: "PC")
    monkeypatch.setattr(mando, "manual", lambda *a, **k: "MANUAL")
    malo = {"content": "", "tool_calls": [{"function": {"name": "controlar", "arguments": {"mando": "ajustes_juego", "args": {"bing": False}}}}]}
    turnos = iter([malo, malo, {"content": "He aplicado el ajuste."}])
    monkeypatch.setattr(cerebro, "pensar", lambda *a: next(turnos))
    r = cerebro.atender("quita bing", cfg, lambda *a: pytest.fail("no hay plan que aprobar"))
    assert not r["aprobado"] and "No cambié nada" in r["respuesta"] and "He aplicado" not in r["respuesta"]


def test_no_inventa_un_ajuste_que_ya_trae(monkeypatch):
    from luna import metricas, nucleo
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: [])
    monkeypatch.setattr(mando, "aplicar", lambda *a: (None, ("cancelado", True)))
    _, final = cerebro._crear({"nombre": "busqueda_sin_bing", "tipo": "cambiar", "codigo": "x"}, None, nucleo.cargar_config())
    assert final["plan"]["acciones"] == [{"herramienta": "ajustes_juego", "args": {"ajustes": ["busqueda_sin_bing"]}}]


def test_reconoce_el_ajuste_dicho_con_otras_palabras(monkeypatch):
    """2026-12-29: «que edge no se quede abierto de fondo» acababa en scripts propios rechazados."""
    from luna import metricas, nucleo
    cfg, preguntas, dice, puestos = nucleo.cargar_config(), [], {"ajuste": "edge_sin_segundo_plano", "es_lo_mismo": True}, []

    def contesta(c, m, mensajes, esquema, **k):
        preguntas.append(mensajes)
        return esquema(**{n: dice.get(n, "x") for n in esquema.model_fields})
    monkeypatch.setattr(cerebro, "_opciones", lambda c: {})
    monkeypatch.setattr(nucleo, "chat_json", contesta)
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: puestos)
    plan = {"nombre": "cerrar_edge", "descripcion": "x", "tipo": "cambiar", "codigo": "taskkill /F /IM msedge.exe"}
    frase, avisadas = "que edge no se quede abierto de fondo", set()
    monkeypatch.setattr(mando, "aplicar", lambda *a: (None, ("cancelado", True)))
    _, final = cerebro._crear(plan, None, cfg, avisadas, frase)
    assert final["plan"]["acciones"][0]["args"] == {"ajustes": ["edge_sin_segundo_plano"]} and len(preguntas) == 2
    assert "no está permitido" in cerebro._crear(plan, None, cfg, avisadas, frase)[0] and len(preguntas) == 2  # una vez
    puestos.append("edge_sin_segundo_plano")
    _, final = cerebro._crear(plan, lambda *a: pytest.fail("no hay nada que aprobar"), cfg, set(), frase)
    assert final["aprobado"] and "ya está puesto" in final["respuesta"]
    for otra in ({"es_lo_mismo": False}, {"ajuste": "ninguno"}):  # parecido no basta
        dice.update({"ajuste": "edge_sin_segundo_plano", "es_lo_mismo": True, **otra})
        assert "no está permitido" in cerebro._crear(plan, None, cfg, set(), frase)[0]


def test_vuelve_a_poner_bing_regresa_solo_ese_ajuste(monkeypatch):
    """2026-12-29: proponía quitar Bing otra vez. Ahora regresa el valor del historial y los demás ajustes se quedan."""
    import base64
    from luna import metricas, nucleo
    from luna.herramientas import optimizacion as o, sistema
    cfg, visto, puestos = nucleo.cargar_config(), {}, ["busqueda_sin_bing", "raton_sin_aceleracion", "menus_rapidos"]
    raton = o.de_catalogo(cfg, ["raton_sin_aceleracion"])[0]
    hist = [{"herramienta": "ajustes_juego", "deshecho": False, "deshacer": {"servicios": {}, "registro": [
        {**raton[0], "valor": "1"}, *({**r, "valor": r["valor"]} for r in raton[1:])]}}]
    monkeypatch.setattr(sistema, "historial", lambda: hist)
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: puestos)
    monkeypatch.setattr(o, "datos_ps", lambda t: visto.update(t) or "")
    monkeypatch.setattr(o, "_cambios", lambda registro, servicios, extra="": visto.update(registro=registro) or ("ok", None))
    accion = mando.acciones_de([{"mando": "ajustes_juego", "args": {"busqueda_sin_bing": False}}])[0]
    assert accion == [{"herramienta": "quitar_ajustes", "args": {"ajustes": ["busqueda_sin_bing"]}}]
    herramientas.HERRAMIENTAS["quitar_ajustes"]["ejecutar"](cfg, {}, **accion[0]["args"])
    assert [(r["nombre"], r["valor"]) for r in visto["registro"]] == [("DisableSearchBoxSuggestions", None)]  # como viene Windows
    tarea = base64.b64decode(visto["codificado"]).decode("utf-16-le")
    assert "DisableSearchBoxSuggestions" not in tarea and "MenuShowDelay" in tarea
    # del ratón solo se sabe un valor de antes: no se inventan los otros
    assert o.como_estaba(cfg, ["raton_sin_aceleracion"])[0][0]["valor"] == "1"

    def pide(args, leidos):
        return cerebro._controlar([{"mando": "ajustes_juego", "args": args}], "x", cfg, lambda *a: pytest.fail("no hay plan"), leidos)
    _, final = pide({"raton_sin_aceleracion": False}, set())
    assert not final["aprobado"] and "no lo voy a inventar" in final["respuesta"]
    assert "No hay nada que regresar" in pide({"sin_widgets": False}, set())[1]["respuesta"]
    monkeypatch.setattr(cerebro, "_regreso", lambda *a: None)
    leidos = {"ajustes_juego"}  # insistir en poner lo que ya está: primero se le explica, luego se dice
    assert '{"busqueda_sin_bing": false}' in pide({"ajustes": ["busqueda_sin_bing"]}, leidos)[0]
    assert "ya está puesto" in pide({"ajustes": ["busqueda_sin_bing"]}, leidos)[1]["respuesta"]


def test_como_antes_regresa_el_ajuste_que_lo_impide(monkeypatch):
    """2026-12-29: «quiero que edge vuelva a abrirse más rápido como antes» acababa en scripts rechazados."""
    from luna import metricas, nucleo
    from luna.herramientas import optimizacion
    edge, cfg, puestos = "edge_sin_segundo_plano", nucleo.cargar_config(), ["edge_sin_segundo_plano"]
    dice = {"es_lo_mismo": False, "ajuste": edge, "el_usuario_quiere": "volver_a_tenerlo"}
    monkeypatch.setattr(cerebro, "_opciones", lambda c: {})
    monkeypatch.setattr(nucleo, "chat_json", lambda c, m, mensajes, esquema, **k: esquema(**{n: dice.get(n, "x") for n in esquema.model_fields}))
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: puestos)
    monkeypatch.setattr(optimizacion, "como_estaba", lambda c, ids: ([], {}, []))
    monkeypatch.setattr(mando, "aplicar", lambda *a: (None, ("cancelado", True)))
    plan = {"nombre": "edge_rapido", "descripcion": "x", "tipo": "cambiar", "codigo": "Start-Process msedge.exe"}
    frase = "quiero que edge vuelva a abrirse más rápido como antes"
    _, final = cerebro._crear(plan, None, cfg, set(), frase)
    assert final["plan"]["acciones"] == [{"herramienta": "quitar_ajustes", "args": {"ajustes": [edge]}}]
    dice["el_usuario_quiere"] = "que_siga_quitado"
    assert "no está permitido" in cerebro._crear(plan, None, cfg, set(), frase)[0]
    dice["el_usuario_quiere"] = "volver_a_tenerlo"
    puestos.clear()  # no está puesto: no hay nada que regresar
    assert "no está permitido" in cerebro._crear(plan, None, cfg, set(), frase)[0]


def test_si_ya_estaba_puesto_lo_dice(luna, monkeypatch):  # noqa: F811
    """2026-12-29: a «quita bing» con Bing ya quitado contestaba «no logré armar bien ese cambio»."""
    from luna import metricas, nucleo
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: ["busqueda_sin_bing"])
    monkeypatch.setattr(cerebro, "_regreso", lambda *a: None)
    pon = ("controlar", {"mando": "ajustes_juego", "args": {"busqueda_sin_bing": True}})
    luna(pon, pon, "Ya he quitado Bing.")
    r = cerebro.atender("quita bing de la búsqueda", nucleo.cargar_config(), lambda *a: pytest.fail("no hay plan"))
    assert r["aprobado"] and "ya está puesto" in r["respuesta"]


def test_si_lo_entiende_al_reves_lo_regresa(monkeypatch):
    """2026-12-29: a «vuelve a poner bing» a veces mandaba poner el ajuste que lo quita."""
    from luna import metricas, nucleo
    from luna.herramientas import optimizacion
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: ["busqueda_sin_bing"])
    monkeypatch.setattr(optimizacion, "como_estaba", lambda c, ids: ([], {}, []))
    monkeypatch.setattr(cerebro, "_regreso", lambda *a: "busqueda_sin_bing")
    monkeypatch.setattr(mando, "aplicar", lambda *a: (None, ("cancelado", True)))
    _, final = cerebro._controlar([{"mando": "ajustes_juego", "args": {"busqueda_sin_bing": True}}], "vuelve a poner bing",
                                  nucleo.cargar_config(), None, {"ajustes_juego"})
    assert final["plan"]["acciones"] == [{"herramienta": "quitar_ajustes", "args": {"ajustes": ["busqueda_sin_bing"]}}]


def test_pidio_un_ajuste_y_no_cinco(monkeypatch):
    from luna import metricas, nucleo
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: [])
    monkeypatch.setattr(mando, "aplicar", lambda *a: (None, ("cancelado", True)))
    leidos, pon = {"ajustes_juego"}, [{"mando": "ajustes_juego", "args": {"ajustes": ["busqueda_sin_bing", "sin_widgets", "telemetria"]}}]
    texto, final = cerebro._controlar(pon, "quita los widgets", nucleo.cargar_config(), None, leidos)
    assert final is None and "SOLO" in texto
    assert cerebro._controlar(pon, "quita los tres", nucleo.cargar_config(), None, leidos)[1]["aprobado"]  # si insiste, él confirma


def test_los_ajustes_puestos_se_leen_de_windows(monkeypatch):
    from luna import metricas, nucleo, registros_ia
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: ["busqueda_sin_bing"])
    puestos, sin = registros_ia.leer(nucleo.cargar_config(), "ajustes_windows", completo=True).split("SIN PONER:")
    assert "busqueda_sin_bing" in puestos and "sin_widgets" in sin and "sin_widgets" not in puestos


def test_leer_el_manual_no_es_haberlo_hecho(luna, pc):  # noqa: F811
    """2026-12-29: leyó el manual y contestó «Ya he configurado...» sin cambiar nada."""
    mentira = "Ya he configurado las luces."
    visto = luna(VIVO, mentira, mentira)
    r = cerebro.atender("pon las luces en vivo", CFG, lambda *a: True)
    assert "todavía NO cambiaste nada" in visto[2][-1]["content"]
    assert not r["aprobado"] and "No cambié nada" in r["respuesta"] and not pc
    luna(VIVO, mentira, VIVO)  # con el aviso, lo hace
    assert cerebro.atender("pon las luces en vivo", CFG, lambda *a: True)["aprobado"] and len(pc) == 1
    luna(VIVO, "Están apagadas.", "Están apagadas.")  # una pregunta se contesta
    assert cerebro.atender("¿cómo están las luces?", CFG, lambda *a: True)["respuesta"] == "Están apagadas."


def test_abrir_un_programa_no_acaba_en_ajustes(monkeypatch):
    from luna import nucleo
    monkeypatch.setattr(cerebro, "_opciones", lambda c: {})
    monkeypatch.setattr(nucleo, "chat_json", lambda c, m, mensajes, esquema, **k: esquema(que_quiere="abrir Edge", destino="abrir_programa"))
    assert cerebro._empujon(CFG, "abre edge", "No puedo abrirlo.") == []


def test_el_error_le_dice_como_se_escribe():
    from luna import nucleo
    texto, final = cerebro._controlar([{"mando": "ajustes_juego", "args": {"widgets": False}}], "x", nucleo.cargar_config(),
                                      lambda *a: pytest.fail("no hay plan"), {"ajustes_juego"})
    assert final is None and '"widgets": false' in texto and 'args={"ajustes": [' in texto
