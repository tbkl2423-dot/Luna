"""Regla: leer todo sin saltarse nada (2026-12-21)."""
import re

from luna import cerebro, lectura as l


def _modelo(monkeypatch, busca):
    visto = []

    def chat(cfg, m, mensajes, esquema, **k):
        cuerpo = mensajes[1]["content"].split(":\n", 1)[1]
        visto.append(cuerpo)
        return l.Notas(renglones=[int(x.split("|")[0]) for x in cuerpo.splitlines() if re.search(busca, x)])
    monkeypatch.setattr(l.nucleo, "chat_json", chat)
    return visto


def test_no_se_pierde_ni_un_renglon():
    texto = "\n".join(f"renglón {i} " + "x" * (i % 300) for i in range(900)) + "\n" + "y" * 20000
    juntas = {}
    for p in l.partes(texto):
        for i, x in p:
            juntas[i] = juntas.get(i, "") + x
    assert "\n".join(juntas[i] for i in sorted(juntas)) == texto


def test_lee_todas_las_partes_y_encuentra_lo_del_final(monkeypatch):
    visto = _modelo(monkeypatch, "DATO")
    texto = "\n".join(["DATO inicio"] + ["relleno " * 10] * 400 + ["DATO final"])
    r = l.completa({}, "m", "¿?", texto, 2600)
    assert len(visto) == len(l.partes(texto)) > 3
    assert "DATO inicio" in r and "DATO final" in r and "relleno" not in r and "OJO" not in r


def test_lo_corto_pasa_igual_y_sin_modelo(monkeypatch):
    monkeypatch.setattr(l.nucleo, "chat_json", lambda *a, **k: 1 / 0)
    assert l.completa({}, "m", "¿?", "corto", 2600) == "corto"


def test_no_hay_tope_de_partes(monkeypatch):
    visto = _modelo(monkeypatch, "DATO")
    texto = "\n".join(["z" * 100] * 12000 + ["DATO final"])  # 1.2 millones de letras
    r = l.completa({}, "m", "¿?", texto, 2600, log=lambda *a: None)
    assert len(visto) == len(l.partes(texto)) > 200 and "DATO final" in r and "OJO" not in r


def test_una_respuesta_cortada_se_relee_en_mitades(monkeypatch):
    def chat(cfg, m, mensajes, esquema, **k):
        filas = mensajes[1]["content"].split(":\n", 1)[1].splitlines()
        if len(filas) > 3:
            raise ValueError("JSON cortado")
        return l.Notas(renglones=[int(x.split("|")[0]) for x in filas if "DATO" in x])
    monkeypatch.setattr(l.nucleo, "chat_json", chat)
    r = l.completa({}, "m", "¿?", "\n".join(["DATO a"] + ["z" * 80] * 90 + ["DATO b"]), 2600)
    assert "DATO a" in r and "DATO b" in r and "OJO" not in r


def test_lo_util_que_no_cabe_se_relee_hasta_que_cabe(monkeypatch):
    def chat(cfg, m, mensajes, esquema, **k):
        filas = mensajes[1]["content"].split(":\n", 1)[1].splitlines()
        n = [int(x.split("|")[0]) for x in filas]
        return l.Notas(renglones=n[::2] if "indispensables" in mensajes[0]["content"] else n)
    monkeypatch.setattr(l.nucleo, "chat_json", chat)
    r = l.completa({}, "m", "¿?", "\n".join(f"DATO {i} " + "k" * 90 for i in range(300)), 2600)
    assert len(r) <= 2600 and "OJO" not in r and "DATO 0" in r


def test_si_no_cabe_todas_las_partes_conservan_lugar(monkeypatch):
    _modelo(monkeypatch, "DATO")
    texto = "\n".join(f"DATO {i} " + "k" * 90 for i in range(300))
    r = l.completa({}, "m", "¿?", texto, 2600)
    ultima = l.partes(texto)[-1][0][0]
    assert len(r) <= 2600 and "no caben" in r and any(int(x) >= ultima - 1 for x in re.findall(r"DATO (\d+)", r))


def test_la_regla_esta_en_las_instrucciones():
    assert "lee TODO" in cerebro.SISTEMA and "no lo sé" in cerebro.SISTEMA
