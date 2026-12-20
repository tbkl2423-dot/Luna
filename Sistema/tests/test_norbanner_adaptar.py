"""Luna adapta sola los parches de Norbanner que ya no caben (IA local + el compilador como juez), 2026-12-16."""
import pytest

from luna.herramientas import norbanner_adaptar as na, norbanner_update as nu

VIEJO = "fn a() {\n    let x = 1;\n    let labels = [cpu, mem];\n    draw(labels);\n}\n"
NUEVO = "fn a() {\n    let x = 1;\n    let labels = [cpu, mem, disk];\n    draw(labels);\n}\n"
PARCHE = ("m.rs", "    let labels = [cpu, mem];\n", "    let labels = [cpu, mem];\n    let labels = luna(labels);\n")


@pytest.fixture
def fuente(tmp_path, monkeypatch):
    monkeypatch.setattr(nu, "TODOS", [PARCHE])
    monkeypatch.setattr(nu, "NUEVOS", {})
    monkeypatch.setattr(nu, "FUENTES", tmp_path / "src")
    monkeypatch.setattr(na, "_ruta", lambda: tmp_path / "adaptados.json")
    monkeypatch.setattr(na, "_esperar_sin_juego", lambda cfg, log: None)
    vieja, nueva = nu.carpeta("0.1.90"), nu.carpeta("0.1.94")
    vieja.mkdir(parents=True)
    nueva.mkdir(parents=True)
    (vieja / "m.rs").write_text(VIEJO.replace(PARCHE[1], PARCHE[2]), encoding="utf-8")  # la vieja, ya parchada
    (nueva / "m.rs").write_text(NUEVO, encoding="utf-8")
    return nueva


def _modelo(monkeypatch, respuestas):
    vistas = []

    def preguntar(cfg, mensajes, esquema, log=print):
        vistas.append(mensajes)
        return esquema.model_validate(respuestas.pop(0))
    monkeypatch.setattr(na, "preguntar", preguntar)
    return vistas


BIEN = {"ancla": "    let labels = [cpu, mem, disk];\n",
        "nuevo": "    let labels = [cpu, mem, disk];\n    let labels = luna(labels);\n", "razon": "agregó disk"}


def test_adapta_el_parche_que_no_cabe_y_lo_recuerda(fuente, monkeypatch):
    vistas = _modelo(monkeypatch, [BIEN])
    monkeypatch.setattr(nu, "compilar", lambda raiz, v: "exe")
    monkeypatch.setattr(nu, "compilar_panel", lambda raiz, v: "panel")
    exe, panel, adaptados = na.preparar({}, fuente, "0.1.90", "0.1.94", log=lambda t: None)
    assert (exe, panel) == ("exe", "panel") and list(adaptados) == [0]
    assert "luna(labels)" in (fuente / "m.rs").read_text(encoding="utf-8")
    assert "[cpu, mem, disk]" in vistas[0][1]["content"]  # el modelo ve la zona del código nuevo
    assert na.vigentes() == [("m.rs", BIEN["ancla"], BIEN["nuevo"])]  # la próxima versión parte de aquí


def test_propuesta_mala_se_rechaza_y_reintenta(fuente, monkeypatch):
    sin_parche = {**BIEN, "nuevo": "    let labels = [cpu, mem, disk, gpu];\n"}  # perdió lo de Luna
    inventada = {**BIEN, "ancla": "    let labels = [cpu];\n"}  # no existe en el código
    vistas = _modelo(monkeypatch, [sin_parche, inventada, BIEN])
    monkeypatch.setattr(nu, "compilar", lambda raiz, v: "exe")
    monkeypatch.setattr(nu, "compilar_panel", lambda raiz, v: "panel")
    na.preparar({}, fuente, "0.1.90", "0.1.94", log=lambda t: None)
    assert len(vistas) == 3
    conversacion = str(vistas[-1])
    assert "Se perdió lo que agrega" in conversacion and "aparece 0 veces" in conversacion


def test_error_de_compilacion_se_corrige_con_la_ia(fuente, monkeypatch):
    arreglado = "    let labels = [cpu, mem, disk];\n    let labels = luna(&labels);\n"
    _modelo(monkeypatch, [BIEN, {"cambios": [{"indice": 0, "ancla": BIEN["ancla"], "nuevo": arreglado}],
                                 "razon": "luna pide referencia"}])
    llamadas = []

    def compilar(raiz, v):
        llamadas.append(1)
        if "luna(&labels)" not in (raiz / "m.rs").read_text(encoding="utf-8"):
            raise RuntimeError("error[E0308]: mismatched types\n --> m.rs:4:23")
        return "exe"
    monkeypatch.setattr(nu, "compilar", compilar)
    monkeypatch.setattr(nu, "compilar_panel", lambda raiz, v: "panel")
    na.preparar({}, fuente, "0.1.90", "0.1.94", log=lambda t: None)
    texto = (fuente / "m.rs").read_text(encoding="utf-8")
    assert len(llamadas) == 2 and "luna(&labels)" in texto and texto.count("luna(") == 1


def test_si_nunca_compila_regresa_el_codigo_y_no_instala(fuente, monkeypatch):
    _modelo(monkeypatch, [BIEN] + [{"cambios": [], "razon": "no sé"}] * 2)

    def compilar(raiz, v):
        raise RuntimeError("error: no compila")
    monkeypatch.setattr(nu, "compilar", compilar)
    with pytest.raises(RuntimeError):
        na.preparar({"norbanner_ia": {"rondas": 2}}, fuente, "0.1.90", "0.1.94", log=lambda t: None)
    assert (fuente / "m.rs").read_text(encoding="utf-8") == NUEVO  # limpio, como se bajó
    assert na.leer_adaptados() == {}


def test_con_la_ia_apagada_falla_como_antes(fuente, monkeypatch):
    _modelo(monkeypatch, [])
    with pytest.raises(RuntimeError, match="El autor de Norbanner cambió"):
        na.preparar({"norbanner_ia": {"activo": False}}, fuente, "0.1.90", "0.1.94", log=lambda t: None)


def test_no_borra_codigo_del_autor():
    texto = "a\nb\nc\nd\n"
    motivo = na.revisar(texto, PARCHE[1:], ("a\nb\nc\nd\n", "    let labels = luna(labels);\n"))
    assert "Borras código del autor" in motivo


def test_casos_reales_0_1_94_se_rechazan():
    """Lo que la IA hizo de verdad con la 0.1.94 y pasó la revisión vieja (2026-12-16)."""
    viejo_main = ("fonts::list_fonts\n        ])", "fonts::list_fonts,\n            luna::luna_plan\n        ])")
    ancla = "fonts::list_fonts,\n            fonts::search_google_fonts,\n            fonts::install_google_font"
    malo = "fonts::list_fonts,\n            luna::luna_plan"
    assert "fonts::search_google_fonts" in na.revisar(ancla, viejo_main, (ancla, malo))
    bueno = ancla + ",\n            luna::luna_plan"
    assert na.revisar(ancla, viejo_main, (ancla, bueno)) is None  # la coma de más no cuenta como borrar
    comentario = "// OSD: the screen edge beside it"
    viejo_osd = ("            // OSD: the right edge", "            // Parche Luna\n            {}\n            // OSD: the right edge")
    assert "Borras" in na.revisar(comentario, viejo_osd, (comentario, "// Parche Luna\n            {}"))
    assert na.revisar("x * 10.5 +", ("x * 11.0 +", "x * 14.5 +"), ("x * 10.5 +", "x * 14.5 +")) is None


def test_prueba_de_humo_regresa_la_version_si_norbanner_se_cae(monkeypatch):
    vivo = iter([True, False])
    monkeypatch.setattr(nu.norbanner, "corriendo", lambda: next(vivo))
    monkeypatch.setattr(nu.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(nu.time, "sleep", lambda s: None)
    assert nu.prueba_humo() == "al cerrar los cajones"
