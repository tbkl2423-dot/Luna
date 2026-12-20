from luna.herramientas import reparar


def test_con_norbanner_la_barra_de_windows_oculta_no_es_un_fallo(monkeypatch):
    monkeypatch.setattr(reparar, "_norbanner_reemplaza_barra", lambda: True)
    monkeypatch.setattr(reparar, "_barra_oculta", lambda: True)
    assert reparar._problema_ocultar({"barra": None}) is None


def test_sin_norbanner_la_barra_oculta_si_el_diseno_no_lo_pide(monkeypatch):
    monkeypatch.setattr(reparar, "_norbanner_reemplaza_barra", lambda: False)
    monkeypatch.setattr(reparar, "_barra_oculta", lambda: True)
    aviso = reparar._problema_ocultar({"barra": None})
    assert aviso and aviso["clave"] == "ocultar"
    assert "no lo pide" in aviso["texto"]
