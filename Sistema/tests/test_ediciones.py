"""Edits de motion graphics de las favoritas (luna/ediciones, 2026-12-18)."""
import json

from luna.ediciones import letras, recetas, render
from luna.ediciones.motor import construir, energia, golpes


def test_parsear_lrc_con_palabras_y_silencios():
    lrc = "[00:01.50]Hola mundo\n[00:04.00]\n[00:05.00]<00:05.00>Yo <00:05.60>soy\n[ar:nadie]"
    ls = letras.parsear_lrc(lrc)
    assert [round(t, 2) for t, _, _ in ls] == [1.5, 4.0, 5.0]
    assert ls[0][1] == "Hola mundo" and ls[1][1] == ""
    assert ls[2][2] == [(5.0, "Yo"), (5.6, "soy")]


def test_elige_la_letra_sincronizada_del_artista_correcto():
    rs = [{"trackName": "Tbilisian Tragedy", "artistName": "Psychonaut 4", "syncedLyrics": "x", "duration": 400},
          {"trackName": "Tbilisi", "artistName": "Psychonaut 4", "syncedLyrics": "y", "duration": 345}]
    assert letras._elegir(rs, "Tbilisi", "Psychonaut 4", 345)["syncedLyrics"] == "y"
    assert letras._elegir([{"trackName": "Otra", "artistName": "Otro"}], "Tbilisi", "Psychonaut 4") is None


def test_cada_favorita_tiene_su_edit_propio():
    combos = [(r["comp"], r["entrada"], tuple(r["capas"]), r["pal"]) for r in recetas.RECETAS]
    assert len(recetas.RECETAS) == 63
    assert len(set(combos)) == len(combos)  # ninguna receta repetida
    assert len({recetas.clave(r["titulo"]) for r in recetas.RECETAS}) == 63
    assert all(len(r["atmosfera"]) > 60 for r in recetas.RECETAS)  # cada una con su contexto investigado
    from luna.ediciones import capas, composiciones
    for r in recetas.RECETAS:
        assert r["comp"] in composiciones.COMPOSICIONES
        assert all(c in capas.CAPAS for c in r["capas"])


def test_el_edit_lleva_collage_de_recortes():
    from luna.ediciones import capas
    assert "collage" in capas.CAPAS
    r = recetas.generica("Opening", "Artista", "anime")
    assert "collage" in r["capas"] and "papel" in r["capas"] and "rayos" in r["capas"]


def test_sin_letra_entran_las_frases_de_la_receta():
    ls = render.frases_como_letra(["uno dos", "tres"], 40)
    assert ls[0].t0 == 7.0 and ls[1].t0 == 16.0 and ls[1].texto == "tres"
    assert ls[0].tokens[-1].clave and ls[-1].t0 < 34


def test_los_golpes_marcan_lineas_y_palabras():
    lineas = construir({"lineas": [[1.0, "hola mundo", []], [3.0, "", []]], "duracion": 10}, 10)
    ev = golpes(lineas)
    assert ev[0] == (1.0, 1.0)  # el inicio de la línea pega más fuerte
    assert energia(ev, 1.0) >= 1.0 > energia(ev, 2.5)


def test_favorita_nueva_lleva_receta_generica_y_entra_al_indice(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "NUEVAS", tmp_path / "recetas_nuevas.json")
    monkeypatch.setattr(render, "CARPETA", tmp_path)
    monkeypatch.setattr(render, "INDICE", tmp_path / "ediciones.json")
    nuevas = render.agregar_nuevas([("Cancion Nueva", "Alguien"), ("unravel", "TK from Ling tosite sigure")],
                                   lambda t, a: "Hip-Hop/Rap")
    assert [r["titulo"] for r in nuevas] == ["Cancion Nueva"]  # unravel ya tiene la suya
    r = render.recetas_nuevas()[0]
    assert r["pal"] in recetas.PALETAS and r["comp"] == "eco"  # hip hop → plantilla de rap
    (tmp_path / f"{render.nombre_archivo(r)}.mp4").write_bytes(b"x")
    (tmp_path / f"{render.nombre_archivo(r)}.json").write_text(json.dumps({"acento": "#ff0000"}), encoding="utf-8")
    idx = render.indice()
    assert idx["cancionnueva\talguien"]["acento"] == "#ff0000"
    assert render.agregar_nuevas([("Cancion Nueva", "Alguien")]) == []  # no se duplica
