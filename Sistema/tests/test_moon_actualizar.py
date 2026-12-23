"""Lo nuevo del autor se escribe en Moon (2026-12-21). Modelo y compilador falsos."""
import pytest

from luna import moon_actualizar as ma

BASE = "fn a() {\n    uno();\n}\n\nfn b() {\n    dos();\n}\n\nfn c() {\n    tres();\n}\n"
NUEVO = BASE.replace("uno();", "uno(1);").replace("tres();", "tres_nuevo();")
MOON = BASE.replace("    tres();\n", "    luna();\n    tres_de_luna();\n")


def _b(d):
    return {k: v.encode() for k, v in d.items()}


def test_mezcla_conserva_lo_nuestro_y_trae_lo_del_autor():
    viejo = _b({"igual.rs": "x", "moon.rs": BASE, "quitado.rs": "q", "borra.rs": "b"})
    nuevo = _b({"igual.rs": "y", "moon.rs": NUEVO, "quitado.rs": "q2", "nuevo.rs": "n"})
    moon = _b({"igual.rs": "x", "moon.rs": MOON, "borra.rs": "b", "luna.rs": "solo de Luna"})
    archivos, piezas, c = ma.mezclar(viejo, nuevo, moon)
    assert archivos["igual.rs"] == b"y" and archivos["nuevo.rs"] == b"n" and archivos["luna.rs"] == b"solo de Luna"
    assert "quitado.rs" not in archivos and "borra.rs" not in archivos  # Moon lo quitó; el autor lo borró
    t = archivos["moon.rs"].decode()
    assert "uno(1);" in t and "luna();" in t and list(piezas) == ["moon.rs"] and c["chocan"] == 1


def _responde(monkeypatch, *respuestas):
    cola = list(respuestas)
    monkeypatch.setattr(ma.parchador, "_preguntar", lambda cfg, m, mens, esquema, largo=0: esquema(**cola.pop(0)))


def _choque():
    piezas = ma.mezclar(_b({"m.rs": BASE}), _b({"m.rs": NUEVO}), _b({"m.rs": MOON}))[1]["m.rs"]
    return piezas, next(k for k, p in enumerate(piezas) if isinstance(p, dict))


def _union(codigo):
    return {"autor": "", "luna": "", "codigo": codigo}


def test_lo_que_se_contradice_lo_escribe_ollama_sin_borrar_lo_de_moon(monkeypatch):
    _responde(monkeypatch, _union("    tres_nuevo();"), _union("    luna();\n    tres_de_luna();\n    tres_nuevo();"))  # el primero borra lo de Luna
    piezas, k = _choque()
    assert ma.escribir({}, "m", "m.rs", piezas, k) == ("    luna();\n    tres_de_luna();\n    tres_nuevo();\n", None)


def test_si_no_lo_sabe_escribir_lo_dice(monkeypatch):
    _responde(monkeypatch, *[_union("    tres_nuevo();")] * ma.INTENTOS)
    piezas, k = _choque()
    codigo, motivo = ma.escribir({}, "m", "m.rs", piezas, k)
    assert codigo is None and "se perdió esto de Luna" in motivo


def test_une_lo_que_no_se_contradice_en_el_mismo_renglon():
    """El examen real de la 0.1.95: Ollama lo rechazaba o borraba lo de Luna."""
    base = 'type S = "look" | "general";\nx\n'
    assert ma.unir.unir(base, base.replace('"look"', '"look" | "plugins"'), base.replace('"general"', '"general" | "luna"'))[0] == \
        'type S = "look" | "plugins" | "general" | "luna";\n'


def test_no_deja_que_el_menu_de_luna_se_cambie_por_el_del_autor():
    """Ollama cambió ["chat", "equipo", "about"] por la lista del autor y compilaba."""
    b, a, m = '["style", "about"]', '["style", "plugins", "about"]', '["chat", "equipo", "about"]'
    assert "chat" in ma.unir.perdido(b, a, m, a)
    assert "style" in ma.unir.perdido(b, a, m, '["style", "chat", "equipo", "plugins", "about"]')
    assert "plugins" in ma.unir.perdido(b, a, m, m)
    assert ma.unir.perdido(b, a, m, '["chat", "equipo", "plugins", "about"]') is None
    assert "luna" in ma.unir.perdido(b, a, m, '["chat", "equipo", "about", "plugins", "luna"]')  # se lo inventó el modelo


def test_un_arreglo_que_empeora_se_deshace(tmp_path, monkeypatch):
    (tmp_path / "m.rs").write_bytes(MOON.encode())
    resultados = [[("m.rs", 2, "error: a"), ("m.rs", 3, "error: b")], [("m.rs", 9, "error: this file contains an unclosed delimiter")]]
    roto = resultados[1]
    monkeypatch.setattr(ma, "compilar", lambda c: resultados.pop(0) if resultados else roto)
    _responde(monkeypatch, *[{"aplica": True, "razon": "", "desde": 2, "hasta": 2, "nuevo": "    uno(1;"}] * 2)
    quedan = ma.dejar_compilando({}, "m", tmp_path, [], lambda *a: None)
    assert len(quedan) == 2 and (tmp_path / "m.rs").read_bytes() == MOON.encode()


def test_revisa_todo_el_codigo_nuevo_sin_saltarse_nada(monkeypatch):
    cambios = ma.lo_nuevo({}, _b({f"a{i}.rs": f"linea {i} " + "x" * 700 for i in range(60)}))
    visto = []

    def pregunta(cfg, m, mens, esquema, largo=0):
        t = mens[1]["content"]
        if len(t) > 5000:
            raise ValueError("cortada")
        visto.append(t)
        return esquema(cambios=[{"cambio": 41, "hace": "algo"}, {"cambio": 999, "hace": "inventado"}])
    monkeypatch.setattr(ma.parchador, "_preguntar", pregunta)
    trae = ma.revisar_codigo({}, "m", cambios, lambda *a: None)
    junto = "\n".join(visto)
    assert all(f"linea {i} " in junto for i in range(60))
    assert trae == ["algo"]


def test_los_riesgos_los_busca_el_codigo():
    cambios = ma.lo_nuevo({}, _b({"a.rs": 'get("https://nuevo.com/x");\nget("https://api.github.com");\nfs::remove_dir_all(p);\nuno();\n'}))
    r = ma.riesgos(cambios, _b({"m.rs": '"https://api.github.com"'}))
    assert [x["por"].split(":")[0] for x in r] == ["se conecta a nuevo.com", "borra archivos o carpetas"]


def test_el_actualizador_del_autor_nunca_entra():
    c, a = "apps/settings/src-tauri/tauri.conf.json", '{\n"version": "1"\n}\n'
    archivos, _, _ = ma.mezclar(_b({c: a}), _b({c: a.replace("{", '{\n"endpoints": ["https://autor"],')}), _b({c: a + "\n"}))
    assert b"endpoints" not in archivos[c]


@pytest.fixture
def moon(tmp_path, monkeypatch):
    from luna.herramientas import norbanner_luna, norbanner_update as nu
    raiz = tmp_path / "F" / "Norbanner" / "Norbanner-0.1.94"
    raiz.mkdir(parents=True)
    (raiz / "m.rs").write_text(MOON, encoding="utf-8", newline="\n")
    monkeypatch.setattr(ma.rutas, "FUENTES", tmp_path / "F")
    monkeypatch.setattr(nu, "FUENTES", tmp_path / "F" / "Norbanner")
    monkeypatch.setattr(ma.codigo_moon, "_raiz", lambda: raiz)
    monkeypatch.setattr(ma.codigo_moon, "_version", lambda: "0.1.94")
    monkeypatch.setattr(ma, "del_autor", lambda v: _b({"m.rs": BASE if v == "0.1.94" else BASE.replace("uno();", "uno(1);")}))
    monkeypatch.setattr(ma, "revisar_codigo", lambda *a: ["algo nuevo"])
    monkeypatch.setattr(ma, "_modelo", lambda cfg: "m")
    monkeypatch.setattr(norbanner_luna, "leer_estado", dict)
    monkeypatch.setattr(norbanner_luna, "guardar_estado", lambda e: None)
    return raiz


def test_si_no_compila_moon_no_se_toca(moon, monkeypatch):
    monkeypatch.setattr(ma, "compilar", lambda c: [("m.rs", 2, "error: x")])
    monkeypatch.setattr(ma, "corregir", lambda *a: [])
    with pytest.raises(RuntimeError, match="no se tocó"):
        ma.actualizar({}, "0.2.0", lambda *a: None)
    assert (moon / "m.rs").read_text(encoding="utf-8") == MOON


def test_instala_y_si_falla_regresa(moon, monkeypatch):
    from luna.herramientas import norbanner_update as nu
    monkeypatch.setattr(ma, "compilar", lambda c: [])

    def truena(cfg, v):
        raise RuntimeError("se cerró al abrir el tablero")
    monkeypatch.setattr(nu, "actualizar", truena)
    with pytest.raises(RuntimeError, match="tablero"):
        ma.actualizar({}, "0.2.0", lambda *a: None)
    assert not nu.carpeta("0.2.0").exists() and ma.lista("0.2.0")  # quedó lista para reintentar
    monkeypatch.setattr(nu, "actualizar", lambda cfg, v: ("instalado", {"respaldo": "r"}))
    texto, _ = ma.actualizar({}, "0.2.0", lambda *a: None)
    assert "instalado" in texto and "uno(1);" in (nu.carpeta("0.2.0") / "m.rs").read_text(encoding="utf-8")


def test_lo_sospechoso_no_se_instala_a_la_primera(moon, monkeypatch):
    monkeypatch.setattr(ma, "compilar", lambda c: [])
    monkeypatch.setattr(ma, "riesgos", lambda *a: [{"archivo": "x.rs", "por": "se conecta a otro sitio"}])
    with pytest.raises(RuntimeError, match="SIN instalar"):
        ma.actualizar({}, "0.2.0", lambda *a: None)


def test_corrige_con_el_error_del_compilador(tmp_path, monkeypatch):
    (tmp_path / "m.rs").write_text(MOON, encoding="utf-8", newline="\n")
    _responde(monkeypatch, {"aplica": True, "razon": "", "desde": 2, "hasta": 2, "nuevo": "    uno(1);"})
    assert ma.corregir({}, "m", tmp_path, [("m.rs", 2, "error: falta un argumento en `uno`")], [])
    assert "uno(1);" in (tmp_path / "m.rs").read_text(encoding="utf-8")
    _responde(monkeypatch, {"aplica": True, "razon": "", "desde": 2, "hasta": 2, "nuevo": "    todo!();"})
    assert ma.corregir({}, "m", tmp_path, [("m.rs", 2, "error")], []) == []  # tapar el error no vale


def test_mide_lo_que_se_perdio():
    r = ma.medir(_b({"m.rs": BASE}), _b({"m.rs": NUEVO}), _b({"m.rs": MOON}), _b({"m.rs": MOON.replace("    luna();\n", "")}))
    assert r["luna"] == 2 and r["luna_faltan"] == ["m.rs: luna();"]
    assert r["autor"] == 2 and len(r["autor_faltan"]) == 2


def test_lo_del_autor_llega_con_los_nombres_de_moon():
    """2026-12-22, usuario: "quita norbanner y ponle moon en el codigo". Lo que ya está en las PC no cambia de nombre."""
    from luna import moon_nombre as mn
    r, b = mn.archivo("crates/norbanner-shell/src/a.rs", "use norbanner_config::Config; // Norbanner\n".encode())
    assert (r, b.decode()) == ("crates/moon-shell/src/a.rs", "use moon_config::Config; // Moon\n")
    for igual in ('dir.join("Norbanner")', "norbanner-settings.exe", 'w!("NorbannerShellControl")', "Basado en Norbanner (licencia MIT)"):
        assert mn.texto(igual) == igual
    assert mn.archivo("LICENSE", b"Norbanner contributors") == ("LICENSE", b"Norbanner contributors")


def test_los_disenos_del_autor_entran_y_sus_fondos_no():
    """2026-12-22, usuario: "solo deja los diseños que agrega norbanner"."""
    nuevo = _b({"apps/shell/src/modules/reloj_nuevo.rs": "diseño", "apps/settings/wallpapers/desktop-07.jpg": "x",
                "assets/screenshots/a.png": "x", ".github/b.yml": "x"})
    archivos, _, cuenta = ma.mezclar({}, nuevo, {})
    assert list(archivos) == ["apps/shell/src/modules/reloj_nuevo.rs"] and cuenta["nuevos"] == 1


def test_moon_sin_start_ni_game_over_ni_fondos():
    """2026-12-22: Moon ya no saca pantallas al prender y apagar, ni trae los fondos del autor."""
    from luna.herramientas import norbanner_update as nu
    vistos = [r for r in (nu.carpeta("0.1.94"), nu.rutas.MOON) if (r / "apps").is_dir()]
    if not vistos:
        pytest.skip("sin el código de Moon")
    for raiz in vistos:
        codigo = "\n".join(f.read_text(encoding="utf-8") for f in (raiz / "apps/shell/src").rglob("*.rs"))
        assert "GAME OVER" not in codigo and "star_play" not in codigo.lower() and "norbanner_" not in codigo
        assert not (raiz / "apps/settings/wallpapers").exists() and not (raiz / "assets/screenshots").exists()
        config = (raiz / "crates/moon-config/src/lib.rs").read_text(encoding="utf-8")
        assert "startup_animation" not in config and "fn windows_over_bar" in config
        for diseno in ('"clock"', '"music"', '"visualizer"', '"notes"', '"lyrics"'):  # los diseños se quedan
            assert diseno in config
        assert "Norbanner contributors" in (raiz / "LICENSE").read_text(encoding="utf-8")  # la licencia lo exige
