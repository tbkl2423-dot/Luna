"""Estilos sueltos de cada pieza y de las luces, para combinarlos en Construir."""
import pytest

from luna import luces_diseno as ld
from luna.herramientas import estilos as e, widgets_fondo as wf

MIRADA = {"que_se_ve": "x", "estilo_del_dibujo": "tinta", "obra": "Y", "rasgos": []}
LUZ = {"efecto": "ola", "colores": ["rojo"], "velocidad": "lenta", "brillo": "medio", "rgb": [[255, 0, 0]]}


@pytest.fixture
def aqui(tmp_path, monkeypatch):
    monkeypatch.setattr(e, "RUTA", tmp_path / "e.json")
    monkeypatch.setattr(e, "MEZCLA", tmp_path / "m.json")
    monkeypatch.setattr(e, "_fondo", lambda: "f.mp4")
    monkeypatch.setattr(ld, "esta_pc", lambda: (["grafica"], {"grafica": ["Breathing", "Raro"]}))
    monkeypatch.setattr(e, "_mirada", lambda cfg, v, q: (MIRADA, {"rojo": [255, 0, 0], "blanco": [255, 255, 255]}))
    monkeypatch.setattr(wf, "gustos", dict)
    monkeypatch.setattr(wf, "_instaladas", lambda: ["Rubik", "Impact"])
    monkeypatch.setattr(wf, "propuestas", lambda v=None: {"propuestas": [{"nombre": "De la obra", "diseno": {"letra_del_reloj": "Rubik", "luces": {
        "partes": {"grafica": LUZ}}}, "escritorios": {"Home": [{"kind": "luna_apps", "style": "", "font": "Rubik", "color": "primary",
        "background": "obra", "options": {"acabado": "tinta", "orilla": "derecha", "esquinas": "2"}}]}}]})
    monkeypatch.setattr(wf, "puesto", lambda: {"fondo": "f.mp4", "opcion": "2", "diseno": {"luces": {"partes": {"grafica": LUZ}}}})


def _uno(nombre, **mas):
    return {"nombre": nombre, "en_que_se_inspira": "z", "letra": "Rubik", "color": "acento", "fondo": "propio", "esquinas": "rectas", "acabado": "tinta",
            "motivo_titulo": "corte", "motivo_barra": "ninguno", "motivo_marca": "gota", **mas}


def test_varios_estilos_distintos_por_pieza_y_los_repetidos_no_cuentan(aqui, monkeypatch):
    vez = []

    def pregunta(cfg, pide, esquema):
        vez.append(pide)
        k, trazo = len(vez), "tinta" if "- tinta:" in pide else "lineas"
        return esquema(estilos=[_uno(f"A{k}{c}{q}", color=c, esquinas=q, acabado=trazo) for c, q in ((("principal", "segundo", "acento")[k % 3], "rectas"), ("acento", "suaves"),
                                                                           ("principal", ("rectas", "suaves", "redondas")[k % 3]))]).model_dump()
    monkeypatch.setattr(wf, "_preguntar", pregunta)
    r = e.generar({}, "luna_apps", {"": "Cuadrícula"})
    firmas = [e._firma(x) for x in r["estilos"]]
    assert len(firmas) == len(set(firmas)) > 3 and not r["haciendo"]
    assert r["estilos"][0]["nombre"] == "De la obra" and "orilla" not in r["estilos"][0]["options"]
    suyo = next(x for x in r["estilos"][1:] if x["options"]["acabado"] == "tinta")
    assert suyo["options"]["motivo_titulo"] == "corte" and "motivo_barra" not in suyo["options"] and "Impact" not in vez[0]
    assert "no repitas su nombre" in vez[1]


def test_lo_ya_usado_sale_de_la_lista_mientras_quede_de_donde_escoger():
    assert e._quedan(["a", "b", "c"], {"a"}) == ["b", "c"] and e._quedan(["a", "b"], {"a"}) == ["a", "b"]


def test_los_simbolos_solo_van_con_tinta_y_la_forma_es_de_la_pieza():
    formas = {"digital": "Digital", "obra": "De la obra"}
    p = e._a_pieza(_uno("B", forma="Digital", acabado="lineas"), formas)
    assert p["style"] == "digital" and not [k for k in p["options"] if k.startswith("motivo")]
    assert e._a_pieza(_uno("C", forma="De la obra", acabado="lineas"), formas)["options"]["acabado"] == "tinta"


def test_el_texto_sale_entero_y_en_espanol():
    assert e._frase("Líneas puras y ", 90) == "Líneas puras"
    assert e._frase("a" * 80 + " de系统 xy", 90) == "a" * 80 + "…"


def test_sin_modelo_lo_dice_y_no_se_queda_pensando(aqui, monkeypatch):
    monkeypatch.setattr(wf, "_preguntar", lambda *a: None)
    with pytest.raises(RuntimeError):
        e.generar({}, "luna_apps", {"": "Cuadrícula"})
    assert not e.ver("luna_apps")["haciendo"]


def test_las_luces_se_combinan_por_parte_y_van_con_su_diseno(aqui, monkeypatch):
    otra = {**LUZ, "efecto": "fuego"}
    e.combinar({"grafica": otra})
    assert e.mezcla() == {"grafica": otra} and e.ver_luces()["mezcla"] == {"grafica": otra}
    monkeypatch.setitem(ld._puesto, "fecha", None)
    monkeypatch.setitem(ld._puesto, "luces", {})
    assert ld.actual()["partes"]["grafica"]["efecto"] == "fuego"
    monkeypatch.setattr(wf, "puesto", lambda: {"fondo": "f.mp4", "opcion": "1", "diseno": {}})
    assert e.mezcla() == {}
    for mala in ({"grafica": {**LUZ, "efecto": "nieve"}}, {"grafica": {**LUZ, "rgb": [[300, 0, 0]]}}, []):
        with pytest.raises(ValueError):
            e.combinar(mala)


def test_cada_parte_se_ajusta_a_mano(aqui):
    from luna import luces, vhub_teclado
    mia = {**LUZ, "rgb": [[0, 255, 0], [0, 0, 255]], "brillo": 50, "velocidad": 100, "al_reves": True, "solo": "Breathing"}
    e.combinar({"grafica": mia, "teclado": {**mia, "efecto": "nieve"}})
    assert e.mezcla()["grafica"] == mia and e.ver_luces()["solos"] == {"grafica": [["Breathing", "Respirar"], ["Raro", "Raro"]]}
    assert (ld.fuerza_de(mia), ld.segundos_de(mia), ld.rapidez_de(mia)) == (0.5, 1.5, 1.0)
    assert ld.segundos_de({"velocidad": 0}) == 60 and ld.segundos_de(LUZ) == 24
    normal, reves = (ld.pintar({"grafica": {**mia, "al_reves": x}}, "", "grafica", 8, luces.VENTILADORES, 0.4, 1.0) for x in (False, True))
    assert reves == normal[::-1] and max(max(c) for c in normal) <= 128
    crudo = vhub_teclado.bancos({**mia, "efecto": "nieve"})["crudo"]
    assert crudo[2:4] == [0, 2] and crudo[5:] == [0, 255, 0]
    for mala in ({"brillo": 101}, {"velocidad": -1}, {"velocidad": "veloz"}, {"al_reves": 1}, {"rgb": []}, {"solo": 3}):
        with pytest.raises(ValueError):
            e.combinar({"grafica": {**mia, **mala}})


def test_el_efecto_al_jugar_es_el_que_puso_la_persona():
    puesto = []
    cliente = type("C", (), {"tipos": [2], "modos": [[("Breathing", ld.COLOR_POR_LED), ("Chase", ld.COLOR_POR_LED)]],
                             "modo": lambda s, i, n, v: puesto.append((n, v)), "colores": lambda s, f: None})()
    ld._solos(cliente, {"partes": {"grafica": {**LUZ, "solo": "Chase", "velocidad": 25}}, "solas": {"grafica": "Breathing"}}, {})
    ld._solos(cliente, {"partes": {"grafica": LUZ}, "solas": {"grafica": "Breathing"}}, {})
    assert puesto == [("Chase", 0.25), ("Breathing", 0.0)]


def test_cada_tanda_de_luces_da_varios_disenos_para_todas_las_partes(aqui, monkeypatch):
    monkeypatch.setattr(ld, "esta_pc", lambda: (["grafica", "teclado"], {}))
    monkeypatch.setattr(wf, "_preguntar", lambda cfg, pide, esquema: {p: {"efecto": "ola", "color": "rojo", "otros_colores": ["blanco"], "velocidad": "lenta",
                                                                          "brillo": "medio"} for p in esquema.model_fields})
    r = e.generar_luces({})
    assert [c["nombre"] for c in r["conjuntos"]] == ["De la obra", *e.ANIMOS] and {p["id"] for p in r["partes"]} == {"grafica", "teclado"}
    assert e.generar_luces({})["conjuntos"][-1]["nombre"] == "Vivo 2"