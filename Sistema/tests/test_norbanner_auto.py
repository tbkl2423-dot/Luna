"""Revisión automática (2026-12-16): la versión del autor nunca se instala; Luna detecta sus arreglos y avisa cuáles
quedan pendientes para que Claude los meta."""
from datetime import datetime, timedelta

import pytest

from luna import norbanner_auto as na
from luna.herramientas import norbanner, norbanner_luna, norbanner_update as nu, sistema

RESUMEN = {"desde": "0.1.90", "version": "0.1.94", "diseno": 9,
           "pendientes": [{"version": "0.1.93", "punto": "Mucho más ligero con música", "categoria": "optimizacion"},
                          {"version": "0.1.94", "punto": "El panel de la batería vuelve a tener fondo",
                           "categoria": "arreglo"}]}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setattr(sistema, "CARPETA", tmp_path)
    monkeypatch.setattr(norbanner, "instalado", lambda: True)
    monkeypatch.setattr(norbanner_luna, "leer_estado", lambda: {"revisada": "0.1.90"})
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.94")
    monkeypatch.setattr(nu, "actualizar", lambda *a: pytest.fail("la versión del autor NUNCA se instala"))
    monkeypatch.setattr(norbanner_luna, "meter", lambda *a: pytest.fail("meter() es la vía de Claude"))
    monkeypatch.setattr(norbanner_luna, "tomar_solo", lambda *a: pytest.fail("sin meter_sola no mete código"))
    s = {"llamadas": 0, "avisos": []}

    def detectar(cfg, log):
        s["llamadas"] += 1
        return "2 pendientes", RESUMEN
    s["detectar"] = detectar
    s["aviso"] = lambda texto, titulo: s["avisos"].append((titulo, texto))
    return s


def test_detecta_y_avisa_los_pendientes(pc, tmp_path):
    assert na.revisar({}, log=lambda t: None, aviso=pc["aviso"], tomar=pc["detectar"]) == "pendientes"
    titulo, texto = pc["avisos"][0]
    assert titulo == na.TITULO_OK and "Mucho más ligero con música" in texto and "fuera: 9" in texto
    assert "batería" in (tmp_path / na.NOVEDADES).read_text(encoding="utf-8")
    assert sistema.historial() == []  # no cambió nada en la PC


def test_sin_claude_luna_los_mete_sola(pc):
    """2026-12-16: "Luna debe leer el código sin tu ayuda porque no todas las computadoras tienen Claude"."""
    def meter(cfg, log):
        return "metí 1", {"respaldo": "r", "luna": True}, {
            "version": "0.1.94", "tomados": [{"punto": "Mucho más ligero con música", "pedazos": [3]}],
            "no_entraron": [{"punto": "batería", "por": "no se separaba"}], "diseno": 0}
    r = na.revisar({"norbanner_ia": {"meter_sola": True}}, log=lambda t: None, aviso=pc["aviso"],
                   tomar=pc["detectar"], meter=meter)
    assert r == "tomados"
    titulo, texto = pc["avisos"][0]
    assert "metió 1" in texto and "ligero con música" in texto and "pendientes 1" in texto
    assert sistema.historial()[0]["deshacer"] == {"respaldo": "r", "luna": True}  # se puede deshacer


def test_revisa_cada_mes_y_si_falla_al_dia_siguiente(tmp_path, monkeypatch):
    monkeypatch.setattr(sistema, "CARPETA", tmp_path)
    hoy = datetime(2026, 12, 16, 12)
    assert na.toca_revisar({}, hoy)  # nunca ha revisado
    na.guardar_estado({"ultima_revision": hoy.isoformat()})
    assert not na.toca_revisar({}, hoy + timedelta(days=29))
    assert na.toca_revisar({}, hoy + timedelta(days=30))
    na.guardar_estado({"ultima_revision": hoy.isoformat(), "fallo": {"version": "0.1.95"}})
    assert na.toca_revisar({}, hoy + timedelta(days=1))


def test_al_dia(pc, monkeypatch):
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.90")
    assert na.revisar({}, log=lambda t: None, aviso=pc["aviso"], tomar=pc["detectar"]) == "al_dia"
    assert pc["llamadas"] == 0 and pc["avisos"] == []


def test_si_falla_avisa_una_vez_y_reintenta_al_dia_siguiente(pc):
    def roto(cfg, log):
        pc["llamadas"] += 1
        raise RuntimeError("sin internet")
    hoy = datetime(2026, 12, 16, 12)
    kw = {"log": lambda t: None, "aviso": pc["aviso"], "tomar": roto}
    assert na.revisar({}, ahora=hoy, **kw) == "fallo"
    assert na.revisar({}, ahora=hoy + timedelta(hours=6), **kw) == "esperando"
    assert na.revisar({}, ahora=hoy + timedelta(days=1, hours=1), **kw) == "fallo"
    assert pc["llamadas"] == 2 and len(pc["avisos"]) == 1 and pc["avisos"][0][0] == na.TITULO_ERROR


def test_no_revisa_jugando_ni_si_esta_apagado(monkeypatch):
    monkeypatch.setattr(na, "_hilo", {"t": 0.0, "hilo": None})
    monkeypatch.setattr(na, "revisar", lambda *a, **k: pytest.fail("no debía revisar"))
    na.tick({"vigia": {"norbanner_auto_h": 0}}, "Fortnite", print)
    na.tick({"vigia": {"norbanner_auto": False, "norbanner_auto_h": 0}}, None, print)


def test_con_diseno_del_autor_instala_la_version_completa(pc, tmp_path, monkeypatch):
    """2026-12-16: "que el diseño entre... sin afectar el parche y que sea modificable" (dentro, ya encendido)."""
    guardado = {}
    monkeypatch.setattr(norbanner_luna, "guardar_estado", lambda e: guardado.update(e))
    monkeypatch.setattr(norbanner_luna, "_notas", lambda d, h: [("0.1.94", "Carpetas de apps en galería"),
                                                                ("0.1.94", "La batería vuelve a tener fondo")])
    pedido = {}

    def instalar(cfg, version):
        pedido["version"] = version
        return "Norbanner actualizado de 0.1.90 a 0.1.94 con los parches", {"respaldo": "r", "version": "0.1.90"}
    r = na.revisar({"norbanner_ia": {"diseno_autor": True}}, log=lambda t: None, aviso=pc["aviso"],
                   tomar=pc["detectar"], instalar=instalar, mejorar=lambda cfg, d, h, log: [])
    assert r == "instalada" and pedido["version"] == "0.1.94" and pc["llamadas"] == 0
    titulo, texto = pc["avisos"][0]
    assert titulo == na.TITULO_NUEVA and "0.1.94" in texto and "Carpetas de apps" in texto
    assert guardado["revisada"] == guardado["base_autor"] == "0.1.94" and guardado["pendientes"] == []
    assert sistema.historial()[0]["deshacer"]["version"] == "0.1.90"  # se puede deshacer


def test_con_diseno_si_truena_queda_igual_y_avisa_una_vez(pc):
    def roto(cfg, version):
        raise RuntimeError("Instalé 0.1.94 pero Norbanner se cerró al abrir el tablero; regresé solo a la 0.1.90.")
    kw = {"log": lambda t: None, "aviso": pc["aviso"], "tomar": pc["detectar"], "instalar": roto}
    assert na.revisar({"norbanner_ia": {"diseno_autor": True}}, **kw) == "fallo"
    assert pc["avisos"][0][0] == na.TITULO_ERROR and "sigue igual" in pc["avisos"][0][1]


def test_al_actualizar_dice_que_mejorar_del_diseno_y_como(pc, tmp_path, monkeypatch):
    """2026-12-16: "que al actualizar Luna te diga qué es lo nuevo del diseño, qué se puede mejorar y cómo"."""
    monkeypatch.setattr(norbanner_luna, "guardar_estado", lambda e: None)
    monkeypatch.setattr(norbanner_luna, "_notas", lambda d, h: [("0.1.94", "Carpetas de apps en galería")])
    mejoras = [{"novedad": "Las carpetas de apps se abren como galería", "mejora": "agrupar tus juegos",
                "como": "dile a Luna «pon una carpeta de juegos en la barra»"}]
    r = na.revisar({"norbanner_ia": {"diseno_autor": True}}, log=lambda t: None, aviso=pc["aviso"],
                   tomar=pc["detectar"], instalar=lambda cfg, v: ("instalada", {"respaldo": "r"}),
                   mejorar=lambda cfg, d, h, log: mejoras)
    assert r == "instalada"
    titulos = [t for t, _ in pc["avisos"]]
    assert titulos == [na.TITULO_NUEVA, na.TITULO_MEJORAS]
    assert "carpeta de juegos" in pc["avisos"][1][1]
    texto = (tmp_path / na.NOVEDADES).read_text(encoding="utf-8")
    assert "Se puede mejorar: agrupar tus juegos" in texto and "Cómo:" in texto


def test_mejoras_diseno_solo_con_lo_de_diseno(monkeypatch):
    from luna.herramientas import norbanner_luna as nl
    monkeypatch.setattr(nl, "_notas", lambda d, h: [("0.1.94", "Carpetas en galería"), ("0.1.94", "La barra no se cae")])
    monkeypatch.setattr(nl, "_archivos", lambda v: {})
    monkeypatch.setattr(norbanner, "resumen", lambda: "barra abajo, tema oscuro")
    vistos = {}

    def falsa(cfg, mensajes, esquema, log=print):
        if esquema is nl.Clasificacion:
            return esquema(puntos=[{"n": 0, "categoria": "diseno"}, {"n": 1, "categoria": "arreglo"}])
        vistos["prompt"] = mensajes[-1]["content"]
        return esquema(mejoras=[{"novedad": "galería", "mejora": "x", "como": "y"}])
    assert nl.mejoras_diseno({}, "0.1.90", "0.1.94", falsa, log=lambda t: None)[0]["novedad"] == "galería"
    assert "Carpetas en galería" in vistos["prompt"] and "no se cae" not in vistos["prompt"]
    assert "barra abajo, tema oscuro" in vistos["prompt"]
