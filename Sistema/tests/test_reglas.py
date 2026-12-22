"""Una prueba por regla de seguridad de Luna (ver ESPECIFICACION.md, "Reglas"). Ninguna usa Ollama ni toca la PC.

1. Router en código; lo que no es de los tres dominios recibe "no sé" y no se actúa.
2. Catálogo cerrado POR DOMINIO: una herramienta fuera del tool set del dominio, o inexistente, se rechaza.
3. Verificador estricto: si rechaza, no se aplica nada (entregar nunca corre).
4. Confirmación s/N: entregar recibe la misma función de confirmación; sin "s" no se aplica.
5. Proveedores externos: opcionales, sin la memoria, y su propuesta pasa por las mismas validaciones.
6. Investigación solo de drivers / hardware / configuración (filtro en código).
7. Historiales de Codex/Claude/Grok: solo lectura, filtro de credenciales y correos, hechos verificados.
8. Rastreo 24/7: rotación por tamaño y por días.
9. Reversible: OBS se restaura desde el respaldo anotado en la bitácora.
10. Modelos por dominio en config.json; "no sé" en cada prompt.
"""
import copy
import hashlib
import json
import sqlite3
import types
from datetime import datetime, timedelta

import pytest

from luna import cadena, dominios, herramientas, historiales, memoria, memoria_compartida, nucleo, obs, vigia
from luna.herramientas import sistema

CFG = nucleo.cargar_config()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = copy.deepcopy(CFG)
    c["max_intentos"] = 2
    c["cerebro"] = {"activo": False}  # aquí se prueba la cadena por dominios; el cerebro, en test_cerebro.py
    for d in dominios.DOMINIOS:
        c["agentes"][d].update(memoria=False, aprender=False, proveedor="ollama")
    c["memoria"]["carpeta"] = str(tmp_path / "memoria")
    c["sensores"]["carpeta"] = str(tmp_path / "sensores")
    monkeypatch.setattr(nucleo, "descargar_de_vram", lambda *a: None)
    monkeypatch.setattr(nucleo, "solo_un_modelo", lambda *a: None)
    monkeypatch.setattr(nucleo, "turno_ollama", lambda **k: _Nada())
    monkeypatch.setattr(cadena, "respuesta_directa", lambda *a: None)  # aquí se prueba la cadena con modelo
    return c


class _Nada:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _agente_falso(validar=lambda r, c: None):
    llamadas = {"entregar": [], "prompt": []}

    def prompt(peticion, cfg, correccion, dominio):
        llamadas["prompt"].append(peticion)
        return f"PROMPT: {peticion}"

    def entregar(respuesta, cfg, confirmar):
        llamadas["entregar"].append(confirmar)
        return "aplicado" if confirmar() else "Cancelado: no se aplicó nada."

    return types.SimpleNamespace(atajo=lambda *a: None, prompt=prompt, validar=validar, entregar=entregar,
                                 nota_verificador=lambda c: ""), llamadas


# 1 ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("peticion, dominio", [
    ("revisa mis drivers de nvidia", "diagnostico"),
    ("por qué va lenta mi pc", "diagnostico"),
    ("qué dice el visor de eventos de los pantallazos azules", "diagnostico"),
    ("optimiza fortnite para más fps", "optimizacion"),
    ("quita servicios innecesarios del arranque", "optimizacion"),
    ("pon la barra de tareas transparente", "diseno"),
    ("cambia el tema del escritorio a modo oscuro", "diseno"),
])
def test_router_en_codigo(peticion, dominio):
    assert dominios.clasificar(peticion) == dominio


@pytest.mark.parametrize("peticion", ["escribe un poema de amor", "cuánto es 2+2", "hazme la tarea de historia",
                                      "programa un script en python que borre archivos"])
def test_fuera_de_dominio_dice_no_se_y_no_llama_al_modelo(cfg, monkeypatch, peticion):
    monkeypatch.setattr(nucleo, "chat", lambda *a, **k: pytest.fail("no debe llamar al modelo"))
    r = cadena.atender(peticion, cfg, lambda *a: pytest.fail("no debe pedir confirmación"))
    assert r["respuesta"] == dominios.NO_SE and "No actué" in r["respuesta"]


# 2 ---------------------------------------------------------------------------------------------------------------
def test_catalogo_cerrado_por_dominio():
    ctx_opt = {"solo": herramientas.DOMINIO["optimizacion"], "instalados": []}
    ctx_dis = {"solo": herramientas.DOMINIO["diseno"], "instalados": []}
    tema = {"acciones": [{"herramienta": "tema", "args": {"modo": "oscuro"}}], "explicacion": "x"}
    assert "permitida" in herramientas.validar_plan(tema, CFG, ctx_opt)  # diseño no entra en optimización
    servicios = {"acciones": [{"herramienta": "servicios", "args": {}}], "explicacion": "x"}
    assert "permitida" in herramientas.validar_plan(servicios, CFG, ctx_dis)  # ni optimización en diseño
    for ctx in (ctx_opt, ctx_dis, {"instalados": []}):
        shell = {"acciones": [{"herramienta": "powershell", "args": {"comando": "Remove-Item C:/ -Recurse"}}],
                 "explicacion": "x"}
        assert "permitida" in herramientas.validar_plan(shell, CFG, ctx)  # nada fuera del catálogo, nunca
    assert set(herramientas.DOMINIO["optimizacion"]) | set(herramientas.DOMINIO["diseno"]) <= set(herramientas.HERRAMIENTAS)


# 3 ---------------------------------------------------------------------------------------------------------------
def test_verificador_rechaza_y_no_se_aplica_nada(cfg, monkeypatch):
    agente, llamadas = _agente_falso()
    monkeypatch.setitem(cadena.AGENTES, "optimizacion", agente)
    usados = []
    monkeypatch.setattr(nucleo, "chat", lambda cfg, modelo, s, u, **k: usados.append((modelo, k["cpu"])) or '{"acciones": []}')
    monkeypatch.setattr(cadena.verificador, "revisar", lambda *a: (False, "RECHAZADO: inventa un valor"))
    r = cadena.atender("optimiza mi pc para juegos", cfg, lambda *a: True)
    assert not r["aprobado"] and "No se aplicó nada" in r["respuesta"]
    assert llamadas["entregar"] == []
    # primer intento con el principal en GPU; el último con el respaldo fuerte en CPU
    assert usados == [(cfg["agentes"]["optimizacion"]["modelo"], False), (cfg["agentes"]["optimizacion"]["respaldo"], True)]


def test_validacion_en_codigo_antes_del_verificador(cfg, monkeypatch):
    agente, llamadas = _agente_falso(validar=lambda r, c: "La herramienta 'powershell' no está en la lista permitida.")
    monkeypatch.setitem(cadena.AGENTES, "diseno", agente)
    monkeypatch.setattr(nucleo, "chat", lambda *a, **k: '{"acciones": []}')
    monkeypatch.setattr(cadena.verificador, "revisar", lambda *a: pytest.fail("un plan inválido ni llega al verificador"))
    r = cadena.atender("cambia el fondo del escritorio", cfg, lambda *a: True)
    assert not r["aprobado"] and "No se aplicó nada" in r["respuesta"] and llamadas["entregar"] == []


# 4 ---------------------------------------------------------------------------------------------------------------
def test_confirmacion_s_n(cfg, monkeypatch):
    agente, llamadas = _agente_falso()
    monkeypatch.setitem(cadena.AGENTES, "diseno", agente)
    monkeypatch.setattr(nucleo, "chat", lambda *a, **k: '{"acciones": []}')
    monkeypatch.setattr(cadena.verificador, "revisar", lambda *a: (True, "APROBADO"))
    no = lambda *a: False  # noqa: E731
    r = cadena.atender("cambia el fondo del escritorio", cfg, no)
    assert llamadas["entregar"] == [no] and "no se aplicó nada" in r["respuesta"]


# 5 ---------------------------------------------------------------------------------------------------------------
def test_externo_sin_memoria_y_con_las_mismas_validaciones(cfg, monkeypatch):
    from luna import proveedores_codigo
    cfg["agentes"]["optimizacion"].update(proveedor="codex", memoria=True)
    monkeypatch.setattr(memoria, "contexto", lambda *a, **k: "RECUERDO-PRIVADO-123")
    enviado = []

    def codex(perfil, texto, sistema, esquema, rol):
        enviado.append(texto)
        return cadena.PlanExterno(acciones=[cadena.AccionExterna(herramienta="powershell", args_json='{"c": "rm"}')],
                                  explicacion="atajo")
    monkeypatch.setattr(proveedores_codigo, "consultar", codex)
    vistos = []

    def validar(respuesta, c):
        plan = json.loads(respuesta)
        vistos.append(plan)
        return herramientas.validar_plan(plan, c, {"solo": herramientas.DOMINIO["optimizacion"], "instalados": []})
    agente, llamadas = _agente_falso(validar)
    monkeypatch.setitem(cadena.AGENTES, "optimizacion", agente)
    monkeypatch.setattr(nucleo, "chat", lambda *a, **k: '{"acciones": [], "explicacion": "nada"}')
    monkeypatch.setattr(cadena.verificador, "revisar", lambda *a: (False, "RECHAZADO"))
    r = cadena.atender("optimiza mi pc para juegos", cfg, lambda *a: True)
    assert len(enviado) == 1 and "RECUERDO-PRIVADO-123" not in enviado[0]  # la memoria no sale de la PC
    assert vistos[0]["acciones"][0]["herramienta"] == "powershell"  # lo externo pasó por validar() ...
    assert not r["aprobado"] and llamadas["entregar"] == []          # ... y no se aplicó


def test_externo_que_falla_sigue_con_el_local(cfg, monkeypatch):
    from luna import proveedores_codigo
    cfg["agentes"]["diseno"]["proveedor"] = "grok"
    monkeypatch.setattr(proveedores_codigo, "_comando", lambda *a: (_ for _ in ()).throw(FileNotFoundError("Grok")))
    agente, llamadas = _agente_falso()
    monkeypatch.setitem(cadena.AGENTES, "diseno", agente)
    locales = []
    monkeypatch.setattr(nucleo, "chat", lambda *a, **k: locales.append(1) or '{"acciones": []}')
    monkeypatch.setattr(cadena.verificador, "revisar", lambda *a: (True, "APROBADO"))
    r = cadena.atender("cambia el fondo del escritorio", cfg, lambda *a: True)
    assert locales == [1] and r["aprobado"] and r["respuesta"] == "aplicado"


# 6 ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("texto, ok", [
    ("¿conviene el driver 566.36 de nvidia?", True), ("bitrate de OBS para 1080p60", True),
    ("¿qué dice el manual de la BIOS sobre XMP?", True), ("receta de pastel de chocolate", False),
    ("noticias de política de hoy", False), ("quién ganó el partido", False),
])
def test_investigacion_solo_temas_tecnicos(texto, ok):
    assert dominios.tema_tecnico(texto) is ok


def test_investiga_fuera_de_tema_no_busca(monkeypatch, capsys):
    from luna import __main__, extras
    monkeypatch.setattr(extras, "investigar", lambda *a, **k: pytest.fail("no debe buscar en internet"))
    __main__.investigar(["investiga", "receta", "de", "pastel"], CFG)
    assert dominios.FUERA_DE_TEMA in capsys.readouterr().out


# 7 ---------------------------------------------------------------------------------------------------------------
def _sesion_claude(raiz, turnos):
    f = raiz / ".claude" / "projects" / "proyecto" / "s1.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("\n".join(json.dumps({"type": rol, "message": {"role": rol, "content": texto}})
                           for rol, texto in turnos) + "\n", encoding="utf-8")
    return f


def test_historiales_filtran_credenciales_y_correos(tmp_path):
    f = _sesion_claude(tmp_path, [
        ("user", "mi llave es sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA, configúrala"), ("assistant", "Listo."),
        ("user", "<system-reminder>reglas internas</system-reminder> hola"), ("assistant", "Hola."),
        ("user", "escríbeme a alguien@ejemplo.com sobre la RTX 4060 Ti"), ("assistant", "La RTX va bien."),
    ])
    pares = list(historiales.pares_de("claude", f))
    todo = json.dumps(pares, ensure_ascii=False)
    assert "sk-ant" not in todo and "system-reminder" not in todo and "alguien@ejemplo.com" not in todo
    assert any("[correo omitido]" in p for p, _ in pares)
    assert not historiales.limpio("password: hunter22") and historiales.limpio("El usuario tiene una RTX 4060 Ti")


def test_memoria_compartida_solo_lectura_filtrada_y_verificada(cfg, tmp_path, monkeypatch):
    cfg["memoria_compartida"]["activo"] = True  # en una PC nueva viene apagada (2026-12-20); aquí se prueba encendida
    f = _sesion_claude(tmp_path, [("user", "decidí dejar el plan de energía en Máximo rendimiento"),
                                  ("assistant", "Hecho, quedó en Máximo rendimiento.")])
    huella = hashlib.sha256(f.read_bytes()).hexdigest()
    guardados, mensajes = [], []

    class Mem:
        def search(self, *a, **k):
            return {"results": []}

        def add(self, m, **k):
            guardados.append((m[0]["content"], k["metadata"]))

    monkeypatch.setattr(memoria, "_mem0", lambda c: Mem())
    monkeypatch.setattr(memoria, "exportar", lambda c: None)
    monkeypatch.setattr(memoria, "cerrar", lambda c: None)

    def chat_json(c, modelo, msgs, esquema, **k):
        mensajes.append(msgs[-1]["content"])
        if esquema is memoria_compartida._Hechos:
            return esquema(hechos=["El usuario usa la llave sk-proj-AAAAAAAAAAAAAAAAAAAAAAAA",
                                   "El usuario dejó el plan de energía en Máximo rendimiento",
                                   "El usuario quiere comprar un monitor mañana"])
        return esquema(rechazar=[2], motivo="temporal")
    monkeypatch.setattr(nucleo, "chat_json", chat_json)
    r = memoria_compartida.importar(cfg, raiz_usuario=tmp_path)
    assert [g for g, _ in guardados] == ["El usuario dejó el plan de energía en Máximo rendimiento"]
    assert guardados[0][1] == {"fuente": "historial", "agente": "claude"}
    assert "sk-proj" not in mensajes[1]  # la credencial ni siquiera llega al verificador
    assert hashlib.sha256(f.read_bytes()).hexdigest() == huella  # solo lectura
    assert "Guardé 1" in r
    assert "No hay sesiones nuevas" in memoria_compartida.importar(cfg, raiz_usuario=tmp_path)


# 8 ---------------------------------------------------------------------------------------------------------------
def test_rastreo_rota_log_por_tamano(tmp_path):
    log = tmp_path / "vigia.log"
    for i in range(5):
        log.write_text("x" * 2048 + str(i), encoding="utf-8")
        vigia.rotar_log(log, max_kb=1, copias=2)
    assert not log.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["vigia.log.1", "vigia.log.2"]
    assert (tmp_path / "vigia.log.1").read_text(encoding="utf-8").endswith("4")


def test_rastreo_borra_historial_viejo_por_dias(cfg):
    cfg["rastreo"] = {"dias_historial": 7}
    viejo = (datetime.now() - timedelta(days=30)).isoformat()
    nuevo = datetime.now().isoformat()
    with vigia._db(cfg) as con:
        for fecha in (viejo, nuevo):
            con.execute("INSERT INTO muestras (fecha) VALUES (?)", (fecha,))
            con.execute("INSERT INTO procesos_pesados VALUES (?, 'x.exe', 1, 1)", (fecha,))
            con.execute("INSERT INTO eventos VALUES (?, 'abrio', 'x.exe')", (fecha,))
    vigia.limpiar_historial(cfg)
    con = sqlite3.connect(vigia.sensores.carpeta(cfg) / "sensores.db")
    for tabla in ("muestras", "procesos_pesados", "eventos"):
        assert con.execute(f"SELECT fecha FROM {tabla}").fetchall() == [(nuevo,)]
    con.close()


# 9 ---------------------------------------------------------------------------------------------------------------
def test_obs_se_revierte_desde_el_respaldo_de_la_bitacora(tmp_path, monkeypatch):
    perfil = tmp_path / "basic" / "profiles" / "MiSistema_Stream" / "basic.ini"
    perfil.parent.mkdir(parents=True)
    perfil.write_text("[SimpleOutput]\nVBitrate=9000\n", encoding="utf-8")
    respaldo = tmp_path / "misistema-respaldo-x" / "MiSistema_Stream"
    respaldo.mkdir(parents=True)
    (respaldo / "basic.ini").write_text("[SimpleOutput]\nVBitrate=6000\n", encoding="utf-8")
    sistema.bitacora("obs_perfiles", "aplicado", {}, {"respaldo": str(respaldo.parent), "valores": {"VBitrate": "6000"}},
                     origen="obs")
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs, "_abierto", lambda: False)
    assert "No revertí" in obs.revertir({}, lambda *a: False)  # sin "s" no cambia nada
    assert "9000" in perfil.read_text(encoding="utf-8")
    assert "restaurados" in obs.revertir({}, lambda *a: True)
    assert "6000" in perfil.read_text(encoding="utf-8")
    assert sistema.leer_bitacora(1)[0]["estado"] == "deshecho"


# 10 --------------------------------------------------------------------------------------------------------------
def test_modelos_por_dominio_y_no_se_en_config():
    a = CFG["agentes"]
    for d in dominios.DOMINIOS:
        assert a[d]["modelo"] == "qwen3.5:9b" and a[d]["respaldo"] == "gemma4:12b-luna-cpu"
        assert "no sé" in a[d]["prompt_sistema"]
    assert CFG["vision"]["modelo"] == "gemma4:e4b"
    assert set(cadena.AGENTES) == set(dominios.DOMINIOS)  # un agente por dominio; no hay orquestador LLM
