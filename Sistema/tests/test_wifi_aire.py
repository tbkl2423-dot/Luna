import re

import pytest

from luna import router_ia, wifi_aire as w

NETSH = """
SSID 1 : X
    Autenticaci?n           : WPA2-Personal
    BSSID 1                 : aa:11:22:33:44:51
         Se?al             : 90%
         Banda               : 2,4 GHz
         Canal            : 11
             Uso del canal:          24 (9 %)
    BSSID 2                 : ae:11:22:33:44:52
         Signal             : 80%
         Channel            : 44
SSID 2 : Y
    BSSID 1                 : 00:99:88:77:66:55
         Se?al             : 70%
         Canal            : 9
SSID 3 : Z
    BSSID 1                 : 00:99:88:77:66:56
         Se?al             : 40%
         Canal            : 149
"""


def test_separa_mi_router_de_los_vecinos():
    redes = w.leer(NETSH)
    assert [(r["canal"], r["senal"], r["uso"]) for r in redes] == [(11, 90, 9), (44, 80, None), (9, 70, None), (149, 40, None)]
    c, mias = w.cargas(redes, "aa-11-22-33-44-50")
    assert [r["canal"] for r in mias] == [11, 44]
    assert (c["1"], c["6"], c["11"], c["36-48"], c["149-165"]) == (0, 70, 70, 0, 40)  # el 9 estorba al 6 y al 11


def _aire(**estorbo):
    vecinos = [{"mac": f"00:00:00:00:00:{i:02x}", "canal": int(c[1:]), "senal": s, "uso": None} for i, (c, s) in enumerate(estorbo.items())]
    return vecinos + [{"mac": "aa:11:22:33:44:51", "canal": 11, "senal": 90, "uso": None}, {"mac": "aa:11:22:33:44:52", "canal": 44, "senal": 90, "uso": None}]


FOTO = {"paginas": 5, "bandas": {"0": "5 GHz", "1": "2.4 GHz"}, "titulos": {"/r.asp": "Radio", "/tel.asp": "Phone"}, "ajustes": {
    "/r.asp@0::Kanal": {"opciones": ["0", "36/80", "149/80", "44/80", "100/80"], "valor": "0", "etiqueta": "Kanal"},
    "/r.asp@1::Kanal": {"opciones": ["0"] + [str(n) for n in range(1, 12)], "valor": "0", "etiqueta": "Kanal"},
    "/r.asp::Reparto": {"opciones": ["0", "1"], "nombres": {"0": "Aus", "1": "Ein"}, "valor": "0", "etiqueta": "Luftzeit"},
    "/r.asp::Peor": {"opciones": [True, False], "valor": True, "etiqueta": "Algo bueno"},
    "/r.asp::Raro": {"opciones": ["a", "b"], "valor": "a", "etiqueta": "XZ-9"},
    "/tel.asp::Tono": {"opciones": ["a", "b"], "valor": "a", "etiqueta": "Tone"}}}


def _pide(vistos, dudas=("Algo bueno",)):
    """Un modelo de mentira que decide leyendo lo que se le enseña, no nombres fijos."""
    def pide(sistema, datos, esquema, largo=0):
        campos = esquema.model_fields
        vistos.append((esquema.__name__, datos))
        if "sirven" in campos:
            return esquema(sirven=["/r.asp"])
        if "mejor" in campos:  # con duda dice siempre A: al cambiar el orden se nota
            return esquema(que_dicen_las_paginas="x", mejor="A" if any(d in datos for d in dudas) or "A = Ein" in datos else "B")
        if "mejor_valor" in campos:
            return esquema(por_que="porque sí", mejor_valor="0")
        if "recomendacion" in campos:
            valor = re.search(r"Valores: (.*)", datos)[1].split(", ")
            return esquema(recomendacion="depende" if "Dudoso" in datos or "Mixto (2.4" in datos else "Ein" if "Ein" in valor else "desactivado" if "desactivado" in valor else "a")
        if "por_que" in campos:
            return esquema(por_que="reparte mejor el tiempo")
        return esquema(valor=re.search(r"^- (\S+):", datos, re.M)[1])
    return pide


def _aprende(cfg, pide, etiqueta):
    return None if etiqueta.startswith("XZ-9") else "explicación"


def test_aprende_de_internet_una_vez_y_solo_manda_el_nombre(monkeypatch, tmp_path):
    from luna import sensores
    monkeypatch.setattr(sensores, "carpeta", lambda cfg: tmp_path)
    buscado = []

    def buscar(q, cfg):
        buscado.append(q)
        return [{"title": "t", "body": f"{q.split()[0]}: it is best to turn it on."}]

    def pide(s, d, esquema, largo):
        return esquema(lo_explican="raro" not in s, que_hace="Hace algo.", que_recomiendan_en_casa="Sí.", cuando_no_conviene="Nunca.",
                       frase_copiada_de_la_pagina="best to turn it on" if "inventa" not in s else "always switch it off now")
    assert "Hace algo" in router_ia.aprender({}, pide, "Luftzeit", buscar) == router_ia.aprender({}, pide, "Luftzeit", buscar)
    assert len(buscado) == 1 and buscado[0].startswith("Luftzeit wifi router")
    assert router_ia.aprender({}, pide, "raro", buscar) is None
    otra = [{"title": "Battery tips", "body": "On your phone it is best to turn it on."}]
    assert router_ia.aprender({}, pide, "Sendeleistung", lambda q, cfg: otra) is None  # la página no habla de este ajuste
    assert router_ia.nombre_para_buscar("Power Save Support", "WmmPowersaveSupport") == "Power Save Support Wmm"
    assert router_ia.aprender({}, pide, "inventa", buscar) is None  # la cita no está en la página


def test_el_modelo_decide_en_un_router_que_nadie_conoce():
    vistos = []
    cambios, dice = router_ia.decidir({}, FOTO, _aire(c6=80, c1=60, c40=90, c149=20), "aa-11-22-33-44-50", _pide(vistos), lambda t: None, aprende=_aprende)
    assert cambios == {"/r.asp@0::Kanal": "149/80", "/r.asp::Reparto": "1"}
    assert not any("Tone" in d for n, d in vistos if n == "Ajuste")  # la página de teléfono no la eligió
    assert dice["no_se"] == ["XZ-9"] and any("Algo bueno" in x for x in dice["bien"])  # lo que no sostiene al revisarlo no se propone
    assert any("se queda en el canal 11" in x for x in dice["bien"])
    foto = {**FOTO, "ajustes": {"/r.asp::D": {**FOTO["ajustes"]["/r.asp::Reparto"], "etiqueta": "Dudoso"}}}
    assert router_ia.decidir({}, foto, [], "aa-11-22-33-44-50", _pide([]), lambda t: None, aprende=_aprende)[0] == {}  # «depende» no se propone
    mixto = {**FOTO["ajustes"]["/r.asp::Reparto"], "etiqueta": "Mixto"}
    foto = {**FOTO, "ajustes": {"/r.asp@0::M": mixto, "/r.asp@1::M": mixto}}
    assert router_ia.decidir({}, foto, [], "aa-11-22-33-44-50", _pide([]), lambda t: None, aprende=_aprende)[0] == {}  # clara en una banda y en la otra no
    texto = router_ia.explicar(dice)
    assert "Luftzeit: de Aus a Ein" in texto and "NO LO TOCO" in texto


def test_sin_medir_no_se_mueve_el_canal():
    cambios, dice = router_ia.decidir({}, FOTO, [], "aa-11-22-33-44-50", _pide([]), lambda t: None, aprende=_aprende)
    assert not any("Kanal" in k for k in cambios) and sum("no pude medirlo" in x for x in dice["no_se"]) == 2


def test_por_poca_diferencia_no_cambia_y_sin_vecinos_no_truena():
    for aire in (_aire(c40=50, c149=45), _aire()):
        assert not any("Kanal" in k for k in router_ia.decidir({}, FOTO, aire, "aa-11-22-33-44-50", _pide([]), lambda t: None, aprende=_aprende)[0])


def test_el_dns_lo_elige_el_modelo_pero_lo_medido_manda(monkeypatch):
    from luna import red_pc
    monkeypatch.setattr(red_pc, "leer", lambda: {"usa": ["1.2.3.4"], "cable": True, "ahorros": {"*EEE": "0"}, "velocidad": "1 Gbps"})
    for medidas, espera in (([{"el de ahora": 40, "quad9": 10}] * 2, {"dns": "quad9"}),
                            ([{"el de ahora": 40, "quad9": 10}, {"el de ahora": 10, "quad9": 40}], {})):
        cola = list(medidas)
        monkeypatch.setattr(red_pc, "medir_dns", lambda usa: cola.pop(0))
        assert router_ia.dns({}, lambda s, d, esquema, n: esquema(valor="quad9"))[0] == espera


def test_si_el_wifi_no_vuelve_se_regresa_todo(monkeypatch):
    from luna import red_pc, red_router, router
    hechos = []
    monkeypatch.setattr(red_router, "en_partida_o_directo", lambda cfg: False)
    monkeypatch.setattr(router, "_por_paginas", lambda cfg, c: hechos.append(c) or {"/r::x": "viejo"})
    monkeypatch.setattr(router, "_mis_bandas", lambda veces=1: {"2.4", "5"} if not hechos else {"2.4"})
    monkeypatch.setattr(red_pc, "_hay_internet", lambda n=1: True)
    monkeypatch.setattr(router.time, "sleep", lambda s: None)
    with pytest.raises(router.ErrorRouter, match="regresé todo"):
        router.aplicar({}, {"cambios": {"/r::x": "nuevo"}})
    assert hechos == [{"/r::x": "nuevo"}, {"/r::x": "viejo"}]


def test_cuando_se_elige_midiendo():
    from luna import cerebro
    canal = {"cambios": {"/r.asp@1::ChannelNumber": "6"}}
    assert cerebro._mejorar_wifi({"mejorar": True}, "x") and cerebro._mejorar_wifi(canal, "mejora mi wifi de 5 GHz")
    assert not cerebro._mejorar_wifi(canal, "pon el canal 6") and not cerebro._mejorar_wifi({"conectar": True}, "x")


def test_si_no_ve_redes_no_inventa():
    assert "no pudo verlos" in w.resumen("aa-11-22-33-44-50", "")
    assert "No reconocí" in w.resumen("", NETSH)


def test_un_mando_pedido_como_area_se_corrige():
    from luna import cerebro
    texto, final = cerebro._pedir({"area": "router", "pedido": "configurar el wifi"}, "x", {}, None, False)
    assert final is None and "controlar con mando=router" in texto
