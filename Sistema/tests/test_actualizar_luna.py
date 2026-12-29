"""2026-12-28, usuario: "que Luna detecte la actualización y borre todo lo que no usa y se instale la nueva", sin reinstalar todo.
Con un GitHub y una carpeta de Luna falsos: nada sale a internet ni toca la Luna de verdad."""
import json
from datetime import datetime, timedelta

import pytest

from luna import actualizar_luna as al, rutas
from luna.herramientas import sistema

V1 = {"Sistema/luna/a.py": b"a = 1\n", "Sistema/luna/viejo/b.py": b"b = 1\n", "Sistema/luna/igual.py": b"i = 1\n", "Sistema/README.md": b"uno\n",
      "Sistema/config.json": b'{"x": 1, "vigia": {"cada_s": 5}}', "LEEME.md": b"hola\n", "Musica/m.dart": b"m\n"}
V2 = {**{k: v for k, v in V1.items() if "viejo" not in k}, "Sistema/luna/a.py": b"a = 2\n", "Sistema/luna/nuevo.py": b"n = 1\n",
      "Sistema/README.md": b"dos\n", "Sistema/config.json": b'{"x": 9, "y": 2, "vigia": {"cada_s": 7, "z": true}}'}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    base = tmp_path / "Luna"
    versiones = {"c1": V1, "c2": V2}
    e = {"versiones": versiones, "main": "c2", "pedidos": [], "base": base, "falla_abre": None}

    def abrir(url, tiempo=60):
        e["pedidos"].append(url)
        if url.startswith(al.CRUDO):
            c, r = url.removeprefix(al.CRUDO + "/").split("/", 1)
            return versiones[c][r]
        if url.endswith("/commits/main"):
            return json.dumps({"sha": e["main"]}).encode()
        if "/commits?" in url:
            return json.dumps([{"sha": c} for c in versiones]).encode()
        c = url.split("/trees/")[1].split("?")[0]
        return json.dumps({"tree": [{"path": r, "type": "blob", "sha": al.huella(d)} for r, d in versiones[c].items()]}).encode()
    monkeypatch.setattr(al, "_abrir", abrir)
    for n, d in (("BASE", base), ("SISTEMA", base / "Sistema"), ("DATOS", base / "Datos"), ("RESPALDOS", base / "Respaldos"),
                 ("PROGRAMAS", base / "Programas"), ("MOON", base / "Moon")):
        monkeypatch.setattr(rutas, n, d)
    monkeypatch.setattr(sistema, "CARPETA", base / "Datos" / "Windows")
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(al, "_reiniciar_vigia", lambda *a: None)
    monkeypatch.setattr(al.time, "sleep", lambda s: None)
    for r, d in V1.items():
        if not r.startswith("Musica"):  # esta PC no tiene el código de la música
            (base / r).parent.mkdir(parents=True, exist_ok=True)
            (base / r).write_bytes(d)
    (base / "Datos" / "mio.txt").parent.mkdir(parents=True, exist_ok=True)
    (base / "Datos" / "mio.txt").write_text("mis datos", encoding="utf-8")
    e["poner"] = lambda p: al.aplicar(p, log=lambda t: None, abre=lambda: e["falla_abre"], terminar_fn=lambda r: "")
    return e


def _hay(e, r):
    return (e["base"] / r).read_bytes()


def test_pone_solo_lo_que_cambio_y_quita_lo_que_ya_no_se_usa(pc):
    p = al.revisar()  # la primera vez no sabe qué versión tiene: la reconoce por las publicadas
    assert p["poner"] == ["Sistema/README.md", "Sistema/luna/a.py", "Sistema/luna/nuevo.py"]
    assert p["quitar"] == ["Sistema/luna/viejo/b.py"] and p["tuyos"] == []
    texto = pc["poner"](p)
    assert "puse 3" in texto and "quité 1" in texto
    assert _hay(pc, "Sistema/luna/a.py") == b"a = 2\n" and _hay(pc, "Sistema/luna/nuevo.py") == b"n = 1\n"
    assert not (pc["base"] / "Sistema/luna/viejo").exists() and not (pc["base"] / "Musica").exists()
    assert _hay(pc, "Datos/mio.txt") == b"mis datos"
    bajados = [u for u in pc["pedidos"] if u.startswith(al.CRUDO) and "config" not in u]
    assert len(bajados) == 3  # ni uno de más
    assert al.revisar() is None and al.leer_estado()["commit"] == "c2"


def test_ajustes_tuyos_se_quedan_y_solo_entran_los_nuevos(pc):
    al.guardar_estado({"commit": "c1", "archivos": {r: al.huella(d) for r, d in V1.items() if al.maneja(r)}})
    pc["poner"](al.revisar())
    assert json.loads(_hay(pc, "Sistema/config.json")) == {"x": 1, "y": 2, "vigia": {"cada_s": 5, "z": True}}


def test_si_luna_no_abre_regresa_todo(pc):
    pc["falla_abre"] = "ImportError: x"
    p = al.revisar()
    with pytest.raises(RuntimeError, match="Regresé todo"):
        pc["poner"](p)
    for r, d in V1.items():
        if not r.startswith("Musica"):
            assert _hay(pc, r) == d, r
    assert not (pc["base"] / "Sistema/luna/nuevo.py").exists() and "commit" not in al.leer_estado()


def test_una_descarga_danada_no_cambia_nada(pc, monkeypatch):
    p, bueno = al.revisar(), al._abrir
    monkeypatch.setattr(al, "_abrir", lambda u, t=60: b"roto" if u.endswith("a.py") else bueno(u, t))
    with pytest.raises(RuntimeError, match="No cambié nada"):
        pc["poner"](p)
    assert _hay(pc, "Sistema/luna/a.py") == b"a = 1\n" and (pc["base"] / "Sistema/luna/viejo/b.py").is_file()


def test_lo_que_cambio_en_esta_pc_no_se_pisa_sin_preguntar(pc):
    (pc["base"] / "Sistema/luna/a.py").write_bytes(b"a = 'arreglado aqui'\n")
    (pc["base"] / "Sistema/README.md").write_bytes(b"mis notas\n")
    lanzadas, avisos = [], []
    assert al.paso(True, lambda t: None, aviso=avisos.append, lanzar=lambda: lanzadas.append(1)) == "cambios_tuyos"
    assert not lanzadas and len(avisos) == 1
    al.paso(True, lambda t: None, aviso=avisos.append, lanzar=lambda: lanzadas.append(1))
    assert len(avisos) == 1  # una sola vez
    p = al.revisar()
    assert p["tuyos"] == ["Sistema/luna/a.py"]
    pc["poner"](p)  # aceptada a mano: queda la nueva, y la tuya en el respaldo
    assert _hay(pc, "Sistema/luna/a.py") == b"a = 2\n" and _hay(pc, "Sistema/README.md") == b"mis notas\n"
    guardado, = (pc["base"] / "Respaldos/Luna").glob("*/Sistema/luna/a.py")
    assert b"arreglado aqui" in guardado.read_bytes()


def test_un_arreglo_de_esta_pc_se_queda_si_la_version_nueva_no_lo_toca(pc):
    al.guardar_estado({"commit": "c1", "archivos": {r: al.huella(d) for r, d in V1.items() if al.maneja(r)}})
    (pc["base"] / "Sistema/luna/igual.py").write_bytes(b"i = 'autoreparado'\n")
    p = al.revisar()
    assert p["tuyos"] == [] and "Sistema/luna/igual.py" not in p["poner"]


def test_renglones_de_windows_cuentan_igual(pc):
    for r in ("Sistema/luna/a.py", "Sistema/luna/viejo/b.py"):
        (pc["base"] / r).write_bytes(V1[r].replace(b"\n", b"\r\n"))
    p = al.revisar()
    assert p["tuyos"] == [] and "Sistema/luna/viejo/b.py" in p["quitar"]


def test_deshacer_regresa_y_no_la_vuelve_a_poner_sola(pc):
    pc["poner"](al.revisar())
    assert "Regresé" in al.deshacer()
    assert _hay(pc, "Sistema/luna/a.py") == b"a = 1\n" and _hay(pc, "Sistema/luna/viejo/b.py") == b"b = 1\n"
    assert not (pc["base"] / "Sistema/luna/nuevo.py").exists()
    assert al.paso(True, lambda t: None, lanzar=lambda: pytest.fail("no debía")) == "al_dia"


def test_la_vigia_espera_a_que_nadie_use_la_pc(pc):
    lanzadas, hoy = [], datetime(2026, 12, 29, 10)
    kw = {"lanzar": lambda: lanzadas.append(1), "aviso": lambda t: None}
    assert al.paso(False, lambda t: None, ahora=hoy, **kw) == "esperando" and not lanzadas
    consultas = len(pc["pedidos"])
    assert al.paso(False, lambda t: None, ahora=hoy + timedelta(hours=2), **kw) == "esperando"
    assert len(pc["pedidos"]) == consultas  # no molesta a GitHub cada vuelta
    assert al.paso(True, lambda t: None, ahora=hoy + timedelta(hours=3), **kw) == "lanzada" and lanzadas == [1]


def test_nunca_sale_de_la_carpeta_ni_toca_los_datos():
    for r in ("../x.py", "Sistema/../../x.py", "/etc/x", "C:/x.txt", "Datos/a.txt", "Modelos/x", "Respaldos/a", "Programas/x.exe", "Sistema/config.json", ".gitignore"):
        assert not al.maneja(r), r
    assert al.maneja("Sistema/luna/a.py") and al.maneja("LEEME.md")


def test_la_version_es_la_del_registro_de_cambios():
    raiz = al.Path(al.__file__).resolve().parents[1]
    assert f"## {(raiz / 'VERSION').read_text(encoding='utf-8').strip()} " in (raiz / "CHANGELOG.md").read_text(encoding="utf-8").split("\n", 3)[2] + " "
