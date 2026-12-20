"""El Norbanner de Luna (2026-12-16): Luna detecta sola los arreglos del autor; Claude elige su código y Luna lo
mete tal cual, con candados. El diseño del autor nunca entra."""
import pytest

from luna.herramientas import norbanner, norbanner_luna as nl, norbanner_update as nu

VIEJO = {"apps/shell/src/bar.rs": "fn a() {\n    uno();\n    roto();\n    tres();\n}\n\nfn b() {\n    viejo_diseno();\n}\n",
         "Cargo.toml": 'name = "norbanner"\nversion = "0.1.90"\n'}
NUEVO = {"apps/shell/src/bar.rs": "fn a() {\n    uno();\n    arreglado();\n    tres();\n}\n\nfn b() {\n    diseno_nuevo();\n}\n",
         "Cargo.toml": 'name = "norbanner"\nversion = "0.1.94"\n',
         "apps/settings/src/updater.ts": "export const KEY = 'otra';\n"}
LUNA = VIEJO["apps/shell/src/bar.rs"].replace("    viejo_diseno();\n", "    viejo_diseno();\n    parche_luna();\n")
NOTAS = ["La barra ya no se cae al abrir", "Carpetas de apps en la barra",
         "Las actualizaciones vuelven a llegar desde Norbanner"]


@pytest.fixture
def pc(tmp_path, monkeypatch):
    raiz = tmp_path / "Norbanner-0.1.90"
    (raiz / "apps/shell/src").mkdir(parents=True)
    (raiz / "apps/shell/src/bar.rs").write_text(LUNA, encoding="utf-8")
    monkeypatch.setattr(nl, "_ruta", lambda: tmp_path / "estado.json")
    monkeypatch.setattr(nl, "fuente_luna", lambda: raiz)
    monkeypatch.setattr(norbanner, "parche_actual", lambda: {"exe": str(raiz / "target/release/norbanner.exe"),
                                                             "version": "0.1.90"})
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.94")
    monkeypatch.setattr(nu, "RESPALDOS", tmp_path / "Respaldos")
    monkeypatch.setattr(nl, "_notas", lambda d, h: [("0.1.94", p) for p in NOTAS])
    monkeypatch.setattr(nl, "_archivos", lambda v: VIEJO if v == "0.1.90" else NUEVO)
    monkeypatch.setattr("luna.herramientas.norbanner_adaptar._esperar_sin_juego", lambda cfg, log: None)
    s = {"compilados": 0, "instalado": False}

    def compilar(r, v):
        s["compilados"] += 1
        return r / "x.exe"
    monkeypatch.setattr(nu, "compilar", compilar)
    monkeypatch.setattr(nl, "instalar", lambda *a: s.update(instalado=True) or {"respaldo": "r"})
    return raiz, s


def ia(cfg, mensajes, esquema, log=print):
    """IA falsa que clasifica: 0 arreglo, 1 diseño, 2 arreglo (pero es del actualizador)."""
    return esquema.model_validate({"puntos": [{"n": 0, "categoria": "arreglo"}, {"n": 1, "categoria": "diseno"},
                                              {"n": 2, "categoria": "arreglo"}]})


def _id(texto):
    return next(p["id"] for p in nl.pedazos(VIEJO, NUEVO) if texto in p["despues"])


def test_detectar_deja_pendientes_sin_tocar_codigo(pc):
    raiz, s = pc
    texto, resumen = nl.detectar({}, log=lambda t: None, preguntar=ia)
    assert [p["punto"] for p in resumen["pendientes"]] == [NOTAS[0]]  # ni diseño ni el actualizador
    assert resumen["diseno"] == 2 and nl.leer_estado()["revisada"] == "0.1.94"
    assert (raiz / "apps/shell/src/bar.rs").read_text(encoding="utf-8") == LUNA and s["compilados"] == 0


def test_meter_el_arreglo_tal_cual_y_dejar_el_diseno(pc):
    raiz, s = pc
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    texto, prev, resumen = nl.meter({}, [{"punto": NOTAS[0], "pedazos": [_id("arreglado")]}], log=lambda t: None)
    codigo = (raiz / "apps/shell/src/bar.rs").read_text(encoding="utf-8")
    assert "arreglado();" in codigo and "roto();" not in codigo
    assert "viejo_diseno();\n    parche_luna();" in codigo and "diseno_nuevo" not in codigo  # Luna conserva lo suyo
    assert s["instalado"] and nl.leer_estado()["pendientes"] == []


def test_si_no_entra_limpio_se_salta_sin_tocar_nada(pc):
    raiz, s = pc
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    texto, prev, resumen = nl.meter({}, [{"punto": "x", "pedazos": [_id("diseno_nuevo")]}], log=lambda t: None)
    # el bloque de b() en Luna tiene parche_luna(): no coincide con el del autor
    assert prev is None and not s["instalado"] and "no entra limpio" in resumen["no_entraron"][0]["por"]
    assert (raiz / "apps/shell/src/bar.rs").read_text(encoding="utf-8") == LUNA


def test_si_no_compila_regresa_solo_ese_arreglo(pc, monkeypatch):
    raiz, s = pc

    def no_compila(r, v):
        raise RuntimeError("error[E0425]: cannot find function `arreglado`")
    monkeypatch.setattr(nu, "compilar", no_compila)
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    texto, prev, resumen = nl.meter({}, [{"punto": "x", "pedazos": [_id("arreglado")]}], log=lambda t: None)
    assert prev is None and "no compiló" in resumen["no_entraron"][0]["por"]
    assert (raiz / "apps/shell/src/bar.rs").read_text(encoding="utf-8") == LUNA


def test_pedazo_inexistente_no_se_mete(pc):
    texto, prev, resumen = nl.meter({}, [{"punto": "x", "pedazos": [999]}], log=lambda t: None)
    assert prev is None and "no existen" in resumen["no_entraron"][0]["por"]


def test_al_dia_no_hace_nada(pc, monkeypatch):
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.90")
    texto, resumen = nl.detectar({}, log=lambda t: None, preguntar=ia)
    assert resumen is None and "al día" in texto


def test_pedazos_nunca_traen_version_ni_actualizador():
    ps = nl.pedazos(VIEJO, NUEVO)
    assert {p["archivo"] for p in ps} == {"apps/shell/src/bar.rs"}
    assert len(ps) == 2  # el arreglo y el diseño, por separado


def test_aplicar_con_poco_contexto():
    p = {"antes": "a\nb\nX\nc\nd\n", "despues": "a\nb\nY\nc\nd\n"}
    assert nl.aplicar("cero\na\nb\nX\nc\nd\n", p) == "cero\na\nb\nY\nc\nd\n"
    assert nl.aplicar("otro\nb\nX\nc\notro\n", p) == "otro\nb\nY\nc\notro\n"  # contexto lejano distinto: entra
    assert nl.aplicar("b\nX\nc\nb\nX\nc\n", p) is None  # dos lugares posibles: no adivina


def test_nunca_ofrece_actualizador_ni_version_del_formato():
    viejo = {"apps/settings/src-tauri/tauri.conf.json": '{\n  "a": 1,\n  "updater": {\n    "pubkey": "VIEJA",\n  }\n}\n',
             "crates/norbanner-config/src/lib.rs": "x\n\npub const CURRENT_VERSION: u32 = 2;\n\ny\n"}
    nuevo = {"apps/settings/src-tauri/tauri.conf.json": '{\n  "a": 1,\n  "updater": {\n    "pubkey": "NUEVA",\n  }\n}\n',
             "crates/norbanner-config/src/lib.rs": "x\n\npub const CURRENT_VERSION: u32 = 3;\n\ny\n"}
    assert nl.pedazos(viejo, nuevo) == []


def test_luna_sola_solo_elige_pedazos_con_las_palabras_y_confirmados(pc, monkeypatch):
    """Sin Claude (2026-12-16): la IA da palabras, el CÓDIGO filtra por ellas, y cada pedazo tiene segunda opinión."""
    monkeypatch.setattr(nl, "_anterior", lambda v: "0.1.90")
    vistos = {}

    def falsa(cfg, mensajes, esquema, log=print):
        if esquema is nl.Palabras:
            return esquema(palabras=["arreglado", "una frase larga"])
        if esquema is nl.Eleccion:
            vistos["texto"] = mensajes[-1]["content"]
            return esquema(pedazos=[_id("arreglado"), _id("diseno_nuevo")], razon="x")  # pide uno de más
        return esquema(que_hace="cambia roto por arreglado", es_parte=True)
    elegidos, motivo = nl.elegir_local({}, NOTAS[0], "0.1.94", falsa, log=lambda t: None)
    assert motivo is None and [p["id"] for p in elegidos] == [_id("arreglado")]  # diseño no era candidato
    assert "diseno_nuevo" not in vistos["texto"]


def test_luna_sola_respeta_el_no_de_la_segunda_opinion(pc, monkeypatch):
    monkeypatch.setattr(nl, "_anterior", lambda v: "0.1.90")

    def falsa(cfg, mensajes, esquema, log=print):
        if esquema is nl.Palabras:
            return esquema(palabras=["arreglado"])
        if esquema is nl.Eleccion:
            return esquema(pedazos=[_id("arreglado")], razon="x")
        return esquema(que_hace="otra cosa", es_parte=False)
    elegidos, motivo = nl.elegir_local({}, NOTAS[0], "0.1.94", falsa, log=lambda t: None)
    assert elegidos == [] and "segunda" in motivo


def test_tomar_solo_mete_lo_seguro(pc, monkeypatch):
    raiz, s = pc
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    monkeypatch.setattr(nl, "conviene", lambda cfg, pend, preg, log: (True, "corrige la barra que usa"))
    monkeypatch.setattr(nl, "elegir_local", lambda cfg, punto, v, preg, log: (
        [p for p in nl.pedazos(VIEJO, NUEVO) if "arreglado" in p["despues"]], None))
    texto, prev, resumen = nl.tomar_solo({}, log=lambda t: None, preguntar=ia)
    assert prev and s["instalado"] and "arreglado();" in (raiz / "apps/shell/src/bar.rs").read_text(encoding="utf-8")


def test_faltantes_lee_lo_que_pide_el_compilador():
    """Caso real 0.1.93: gemma eligió el pedazo del límite de la música pero no el que declara `music_tick`."""
    reserva = [{"id": 2, "archivo": "app.rs", "texto": "+    music_tick: Instant,\n"},
               {"id": 3, "archivo": "app.rs", "texto": "+            music_tick: Instant::now(),\n"},
               {"id": 10, "archivo": "bar.rs", "texto": "+    name_room: f32,\n"},
               {"id": 1, "archivo": "app.rs", "texto": "-fn pinnable_path(p: &str) -> bool {\n+pub(super) fn pinnable_path(p: &str) -> bool {\n"}]
    error = ("error[E0609]: no field `music_tick` on type `&mut App`\n"
             "error[E0603]: function `pinnable_path` is private")
    assert [p["id"] for p in nl.faltantes(error, reserva, [])] == [2, 3, 1]
    assert nl.faltantes("error: no field `name_room` and `self`", reserva, [reserva[2]]) == []


def test_completa_con_lo_que_falta_y_compila(pc, monkeypatch):
    raiz, s = pc
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    todos = nl.pedazos(VIEJO, NUEVO)
    arreglo = next(p for p in todos if "arreglado" in p["despues"])
    otro = {"id": 99, "archivo": "apps/shell/src/extra.rs", "antes": None, "despues": "fn arreglado() {}\n",
            "texto": "+fn arreglado() {}\n"}

    def compilar(r, v):
        s["compilados"] += 1
        if not (r / "apps/shell/src/extra.rs").is_file():
            raise RuntimeError("error[E0425]: cannot find function `arreglado` in this scope")
        return r / "x.exe"
    monkeypatch.setattr(nu, "compilar", compilar)
    texto, prev, resumen = nl._meter({}, [{"punto": NOTAS[0], "objetos": [arreglo], "reserva": todos + [otro]}],
                                     log=lambda t: None)
    assert prev and resumen["tomados"][0]["pedazos"] == sorted([arreglo["id"], 99]) and s["compilados"] == 2


def _linea(**e):
    import json as _json
    return _json.dumps(e) + "\n"


def _herr(nombre, **entrada):
    return _linea(type="assistant", message={"content": [{"type": "tool_use", "name": nombre, "input": entrada}]})


def _si_a_todo(cfg, mensajes, esquema, log=print):
    if esquema is nl.Eleccion:
        import re as _re
        return esquema(pedazos=[int(x) for x in _re.findall(r"### pedazo (\d+)", mensajes[-1]["content"])], razon="x")
    return esquema(que_hace="cambia roto por arreglado", es_parte=True)


def test_qwen_code_investiga_y_luna_decide(pc, monkeypatch):
    """2026-12-16: Qwen Code busca en los cambios (solo lectura, sin internet) y termina con "PEDAZOS: ..."."""
    monkeypatch.setattr(nl, "_anterior", lambda v: "0.1.90")
    vistos = {}

    def correr(args, carpeta):
        from pathlib import Path as _P
        vistos["args"], vistos["archivos"] = args, sorted(p.name for p in _P(carpeta).iterdir())
        return [_herr("grep_search", pattern="arreglado"),
                _linea(type="assistant", message={"content": [{"type": "text",
                                                               "text": f"PEDAZOS: {_id('arreglado')}"}]})]
    elegidos, motivo = nl.elegir_qwen_code({}, NOTAS[0], "0.1.94", correr=correr, preguntar=_si_a_todo,
                                           log=lambda t: None)
    assert motivo is None and [p["id"] for p in elegidos] == [_id("arreglado")]
    assert "plan" in vistos["args"] and "web_fetch" in vistos["args"]  # solo lectura y sin internet
    assert len(vistos["archivos"]) == 2 and all(n.endswith(".diff") for n in vistos["archivos"])


def test_qwen_code_atorado_sirve_lo_que_investigo(pc, monkeypatch):
    """Caso real: el 9B encontró los pedazos correctos y luego leyó el mismo archivo 20 veces sin responder."""
    monkeypatch.setattr(nl, "_anterior", lambda v: "0.1.90")
    a = _id("arreglado")
    lineas = [_herr("read_file", file_path=rf"C:\t\{a:03d}__apps_shell_src_bar.rs.diff")] * 3
    elegidos, motivo = nl.elegir_qwen_code({}, NOTAS[0], "0.1.94", correr=lambda args, d: lineas,
                                           preguntar=_si_a_todo, log=lambda t: None)
    assert motivo is None and [p["id"] for p in elegidos] == [a]


def test_qwen_code_sin_nada_no_mete_nada(pc, monkeypatch):
    monkeypatch.setattr(nl, "_anterior", lambda v: "0.1.90")
    elegidos, motivo = nl.elegir_qwen_code({}, NOTAS[0], "0.1.94", correr=lambda a, d: ["error"],
                                           preguntar=_si_a_todo, log=lambda t: None)
    assert elegidos == [] and "no encontró" in motivo


def test_vigilado_detiene_al_repetir(tmp_path):
    """Con un programa de verdad que repite la misma acción sin parar: Luna lo corta."""
    import sys as _sys
    guion = tmp_path / "repite.py"
    guion.write_text("import json, time\nwhile True:\n    print(json.dumps({'type': 'assistant', 'message': "
                     "{'content': [{'type': 'tool_use', 'name': 'read_file', 'input': {'file_path': '015__x.diff'}}]}}),"
                     " flush=True)\n    time.sleep(0.05)\n", encoding="utf-8")
    lineas = nl._correr_vigilado([_sys.executable, str(guion)], tmp_path, log=lambda t: None)
    assert len(lineas) == 3


def test_solo_agrega_se_ubica_por_la_vecina_mas_cercana():
    """Caso real 0.1.93: agregar `music_tick` junto a campos de Wallpaper Engine que Luna no tiene."""
    p = {"antes": "    live_blocked: bool,\n    live_checked: Option<Instant>,\n    previous_front: isize,\n}\n",
         "despues": "    live_blocked: bool,\n    live_checked: Option<Instant>,\n    /// música\n    music_tick: Instant,\n"
                    "    previous_front: isize,\n}\n"}
    luna = "struct App {\n    config: Config,\n    previous_front: isize,\n}\n"
    assert nl.aplicar(luna, p) == "struct App {\n    config: Config,\n    /// música\n    music_tick: Instant,\n" \
                                  "    previous_front: isize,\n}\n"
    # si quita o cambia algo, no adivina
    q = {"antes": "    live: bool,\n    viejo: u8,\n    previous_front: isize,\n",
         "despues": "    live: bool,\n    nuevo: u8,\n    previous_front: isize,\n"}
    assert nl.aplicar(luna, q) is None
    # una vecina repetida o sin contenido no sirve de ancla
    assert nl.aplicar("a\n}\nb\n}\n", {"antes": "x\n}\n", "despues": "x\nnuevo();\n}\n"}) is None


def test_campo_al_final_del_struct():
    """Caso real 0.1.93 pedazo 2: `music_tick` al final de `struct App`, cuyas vecinas Luna no tiene."""
    p = {"antes": "    live_checked: Option<Instant>,\n}\n\nimpl App {\n",
         "despues": "    live_checked: Option<Instant>,\n    music_tick: Instant,\n}\n\nimpl App {\n"}
    luna = "struct Otro {\n    a: u8,\n}\n\npub struct App {\n    config: Config,\n}\n\nimpl App {\n    fn f() {}\n}\n"
    assert nl.aplicar(luna, p) == ("struct Otro {\n    a: u8,\n}\n\npub struct App {\n    config: Config,\n"
                                   "    music_tick: Instant,\n}\n\nimpl App {\n    fn f() {}\n}\n")


def test_luna_decide_si_le_conviene_a_la_pc(pc, monkeypatch):
    """2026-12-16, usuario: "Luna diagnostica el estado del equipo y decide si le conviene al equipo o no"."""
    import psutil
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None)  # PC de escritorio
    falsa = lambda cfg, m, esquema, log=print: esquema(por="la hace más ligera", conviene=True)
    assert nl.conviene({}, {"punto": "El panel de la batería vuelve a tener fondo."}, falsa, diagnostico="x") == \
        (False, "esta PC es de escritorio, sin batería")  # comprobado en código, sin preguntar
    assert nl.conviene({}, {"punto": "Mucho más ligero con música"}, falsa, diagnostico="x")[0] is True


def test_tomar_solo_no_mete_lo_que_no_conviene(pc, monkeypatch):
    raiz, s = pc
    nl.detectar({}, log=lambda t: None, preguntar=ia)
    monkeypatch.setattr(nl, "conviene", lambda cfg, pend, preg, log: (False, "empeora el uso de procesador"))
    monkeypatch.setattr(nl, "elegir_local", lambda *a: pytest.fail("no debía buscar código"))
    texto, prev, resumen = nl.tomar_solo({}, log=lambda t: None, preguntar=ia)
    assert prev is None and not s["instalado"] and "no le conviene" in resumen["no_entraron"][0]["por"]
    est = nl.leer_estado()
    assert est["pendientes"] == [] and len(est["saltados"]) == 1  # decidido: no se vuelve a revisar, sin duplicar
