"""El marco de seguridad de la autorreparación. Los arreglos y sus pruebas los escribe Ollama; aquí se le ponen trampas."""
import ast

import pytest

from luna import autoreparar as a

ROTA = """import os


def porcentaje(parte, total):
    return round(parte * 100 / total)


def otra():
    return 1
"""
BUENA = "def porcentaje(parte, total):\n    if not total:\n        return 0\n    return round(parte * 100 / total)\n"
PRUEBA = "from luna import demo\n\n\ndef test_total_cero():\n    assert demo.porcentaje(3, 0) == 0\n"


@pytest.fixture
def mini(tmp_path, monkeypatch):
    raiz = tmp_path / "Sistema"
    (raiz / "luna").mkdir(parents=True)
    (raiz / "tests").mkdir()
    (raiz / "luna" / "__init__.py").write_text("", encoding="utf-8")
    (raiz / "luna" / "demo.py").write_text(ROTA, encoding="utf-8")
    (raiz / "tests" / "test_demo.py").write_text("from luna import demo\n\n\ndef test_mitad():\n    assert demo.porcentaje(1, 2) == 50\n", encoding="utf-8")
    monkeypatch.setattr(a, "RUTA", tmp_path / "errores.json")
    monkeypatch.setattr(a.sistema, "bitacora", lambda *x, **k: None)
    m = {}
    exec(compile(ROTA, str(raiz / "luna" / "demo.py"), "exec"), m)
    try:
        m["porcentaje"](3, 0)
    except ZeroDivisionError as e:
        assert a.anotar(e, raiz) == "demo.py:porcentaje:ZeroDivisionError"
    return raiz


def _dice(**cambios):
    return lambda *x: {"causa": "total cero", "prueba": PRUEBA, "funcion": BUENA, **cambios}


def test_repara_guarda_la_prueba_y_se_deshace(mini):
    clave = next(iter(a.errores()))
    assert a.errores()[clave]["datos"]["total"] == "0"
    ok, texto = a.reparar({}, clave, raiz=mini, proponer_fn=_dice())
    assert ok, texto
    codigo = (mini / "luna" / "demo.py").read_text(encoding="utf-8")
    assert "if not total" in codigo and "def otra" in codigo and a.errores()[clave]["estado"] == "arreglado"
    assert len(list((mini / "tests").glob("test_reparado_*"))) == 1 and not (mini.parent / "Sistema-ensayo").exists()
    a.deshacer(mini)
    assert (mini / "luna" / "demo.py").read_text(encoding="utf-8") == ROTA and not list((mini / "tests").glob("test_reparado_*"))


@pytest.mark.parametrize("cambios, motivo", [
    ({"prueba": PRUEBA.replace("(3, 0) == 0", "(1, 2) == 50")}, "no reproduce"),
    ({"funcion": BUENA.replace("return round(parte * 100 / total)", "return round(0)")}, "rompe otras"),
    ({"funcion": BUENA.replace("return 0", "return 9")}, "sigue fallando")])
def test_lo_que_no_demuestra_servir_no_entra(mini, monkeypatch, cambios, motivo):
    monkeypatch.setattr(a, "MAX_INTENTOS", 1)
    dicho = []
    ok, _ = a.reparar({}, next(iter(a.errores())), raiz=mini, proponer_fn=_dice(**cambios), log=dicho.append)
    assert not ok and motivo in dicho[0] and (mini / "luna" / "demo.py").read_text(encoding="utf-8") == ROTA


def test_limites_del_codigo():
    f = lambda c: ast.parse(c).body[0]  # noqa: E731
    vieja = f("def x(a, confirmar):\n    if confirmar():\n        return a[0]\n")
    assert a.revisar("def x(a, confirmar):\n    if confirmar():\n        return a[0] if a else None\n", vieja) is None
    for mala in ("def x(a, confirmar):\n    return a[0]\n", "def x(a, confirmar=None):\n    return 1\n", "import os\n",
                 "def x(a, confirmar):\n    if confirmar():\n        return subprocess.run(a)\n",
                 "def x(a, confirmar):\n    try:\n        return confirmar() and a[0]\n    except Exception:\n        return None\n"):
        assert a.revisar(mala, vieja), mala
    for mala in ("import os\ndef test_x():\n    assert 1\n", "from luna import demo\ndef test_x():\n    demo.x()\n",
                 "from luna import demo\ndef test_x():\n    assert demo.subprocess.run('x')\n"):
        assert a.revisar_prueba(mala, "demo"), mala


def test_lo_riesgoso_pide_permiso_y_los_limites_no_se_tocan(mini):
    todo = a.errores()
    clave = next(iter(todo))
    (mini / "luna" / "demo.py").write_text(ROTA.replace("return round", "os.system('x')\n    return round"), encoding="utf-8")
    assert "permiso" in a.reparar({}, clave, raiz=mini, proponer_fn=None)[1]
    todo[clave]["archivo"] = "taller.py"
    a._guardar(todo)
    assert "límites" in a.reparar({}, clave, raiz=mini, proponer_fn=None)[1]


def test_el_guardia_bloquea(mini):
    (mini / "tests" / "test_malo.py").write_text("import os, subprocess, pathlib\n\n\ndef test_x(tmp_path):\n    (tmp_path / 'a').write_text('x')\n"
        f"    for f in (lambda: subprocess.run(['cmd', '/c', 'ver']), lambda: pathlib.Path(r'{mini.parent / 'fuera.txt'}').write_text('x')):\n"
        "        try:\n            f()\n        except PermissionError:\n            continue\n        raise SystemExit('pasó')\n", encoding="utf-8")
    cod, salida = a._pytest(mini, ["tests/test_malo.py"], guardia=True)
    assert cod == 0, salida
    assert not (mini.parent / "fuera.txt").exists()


def test_si_no_cabe_se_repite_con_mas_espacio(monkeypatch):
    import io
    from luna import nucleo
    vistos = []

    def abre(req, timeout):
        o = nucleo.json.loads(req.data)["options"]["num_ctx"]
        vistos.append(o)
        if o < 8192:
            raise nucleo.urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"longer than the context length"))
        return io.BytesIO(b"{}")
    monkeypatch.setattr(nucleo, "_sin_recargar", lambda cfg, datos: datos)
    monkeypatch.setattr(nucleo.urllib.request, "urlopen", abre)
    assert nucleo._ollama({"ollama_url": "http://x"}, "/api/chat", {"options": {"num_ctx": 4096}}) == {} and vistos == [4096, 8192]


def test_respuesta_cortada_se_repite_completa(monkeypatch):
    import io
    from luna import nucleo

    def abre(req, timeout):
        o = nucleo.json.loads(req.data)["options"]["num_ctx"]
        return io.BytesIO(nucleo.json.dumps({"done_reason": "length" if o == 4096 else "stop", "eval_count": 40, "ctx": o}).encode())
    monkeypatch.setattr(nucleo, "_sin_recargar", lambda cfg, datos: datos)
    monkeypatch.setattr(nucleo.urllib.request, "urlopen", abre)
    pide = lambda n: nucleo._ollama({"ollama_url": "http://x"}, "/api/chat", {"options": {"num_ctx": 4096, "num_predict": n}})  # noqa: E731
    assert pide(900)["ctx"] == 8192
    assert pide(40)["ctx"] == 4096  # llegó a su límite de palabras: así se pidió


LECCIONES = a.json.loads(a.APRENDIDOS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("x", LECCIONES, ids=lambda x: x["nombre"])
def test_cada_leccion_es_un_arreglo_demostrado(tmp_path, x):
    """Lo que se le enseña a Ollama cumple los mismos límites que lo que ella escribe: falla antes, pasa después."""
    raiz = tmp_path / "Sistema"
    (raiz / "luna").mkdir(parents=True)
    (raiz / "tests").mkdir()
    (raiz / "luna" / "__init__.py").write_text("", encoding="utf-8")
    (raiz / "luna" / x["archivo"]).write_text("import time\n\nimport psutil\n\n\n" + x["antes"], encoding="utf-8")
    vieja = ast.parse(x["antes"]).body[0]
    assert a.revisar(x["despues"], vieja) is None and a.revisar_prueba(x["prueba"], x["archivo"][:-3]) is None
    assert a.ensayar(raiz, x["archivo"], x["nombre"], {"prueba": x["prueba"], "funcion": x["despues"], "nombre": x["nombre"], "tipo": x["error"]}) is None
    assert x["causa"] in a.lecciones(x["error"] + ": 'x'", vieja)


def test_la_leccion_solo_sale_cuando_se_parece():
    f = lambda c: ast.parse(c).body[0]  # noqa: E731
    parecida = f("def x():\n    ps = list(psutil.process_iter(['name']))\n    time.sleep(1)\n    return ps\n")
    assert a.lecciones("KeyError: 'name'", parecida)
    assert not a.lecciones("TypeError: x", parecida) and not a.lecciones("KeyError: 'a'", f("def x(d):\n    return d['a']\n"))


def test_imports_repetidos_se_quitan_y_los_nuevos_no():
    fuente = "import time\n\n\ndef x():\n    return 1\n"
    vieja = ast.parse(fuente).body[1]
    assert a.revisar(a.sin_imports("import time\n\ndef x():\n    return 2\n", fuente), vieja) is None
    assert a.revisar(a.sin_imports("import os\n\ndef x():\n    return 2\n", fuente), vieja)


def test_respuesta_sin_forma_cuenta_como_intento(mini):
    veces = []

    def propone(*x):
        veces.append(1)
        if len(veces) == 1:
            raise ValueError("no dio un JSON válido")
        return _dice()()
    assert a.reparar({}, next(iter(a.errores())), raiz=mini, proponer_fn=propone, log=lambda x: None)[0] and len(veces) == 2


def test_no_acepta_quitar_revisiones_ni_pruebas_que_atrapan_el_error():
    vieja = ast.parse("def x(ps):\n    return [p.info['a'] for p in ps if p.is_running()]\n").body[0]
    assert "is_running" in a.revisar("def x(ps):\n    return [p.info.get('a') for p in ps]\n", vieja)
    assert "try" in a.revisar_prueba("from luna import demo\n\n\ndef test_x():\n    try:\n        assert demo.x([]) == []\n    except KeyError:\n        pass\n", "demo")


def test_cambiar_items_por_otra_vuelta_si_se_vale():
    vieja = ast.parse("def x(d):\n    return [p.info['a'] for k, p in d.items() if p.is_running()]\n").body[0]
    assert a.revisar("def x(d):\n    return [d[k].info['a'] for k in d if d[k].is_running()]\n", vieja) is None
