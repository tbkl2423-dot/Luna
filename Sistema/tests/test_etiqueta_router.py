import pytest

from luna import etiqueta_router as e, nucleo

CFG = {"vision": {"modelo": "a", "modelo_detalle": "b"}}


def _etiqueta(**k):
    return e.Etiqueta(**{"es_etiqueta_de_router": True, "marca": "Marca", "modelo": "R100", "direcciones_mac": ["AABBCCDDEEFF"],
                         "nombres_wifi": ["Casa-5G"], "clave_wifi": "BBCCDDEEFF", "usuario_pagina": None, "clave_pagina": None, **k})


def test_la_clave_del_wifi_no_es_la_de_la_pagina():
    r = e.limpiar(_etiqueta(clave_pagina="BBCCDDEEFF", usuario_pagina="Casa-5G"))
    assert r.clave_pagina is None and r.usuario_pagina is None
    assert e.limpiar(_etiqueta(clave_pagina="null")).clave_pagina is None


def test_avisa_si_la_clave_sale_de_la_mac():
    assert e.se_adivina(_etiqueta())
    assert not e.se_adivina(_etiqueta(clave_wifi="mi-perro-2020")) and not e.se_adivina(_etiqueta(clave_wifi=None))


def test_a_internet_solo_van_marca_y_modelo_y_no_inventa(monkeypatch):
    visto = []

    def buscar(consulta, cfg):
        visto.append(consulta)
        return [{"title": "Marca R100", "body": "Username: cusuario Password: cclave"}]
    monkeypatch.setattr(nucleo, "chat_json", lambda *a, **k: e.Pares(pares=[
        {"usuario": "inventado", "clave": "nada", "es_de_este_modelo": True}, {"usuario": "cusuario", "clave": "cclave", "es_de_este_modelo": True}]))
    assert e.de_fabrica(CFG, "Marca", "R1UBC1310", buscar) == [("cusuario", "cclave")]
    assert visto == ["Marca UBC1310 default username password", "Marca R1UBC1310 default username password"]
    assert e.de_fabrica(CFG, "Marca", "", buscar) == []


def test_foto_que_no_es_etiqueta_o_no_se_abre(monkeypatch, tmp_path):
    from PIL import Image
    foto = tmp_path / "x.png"
    Image.new("RGB", (20, 20)).save(foto)
    monkeypatch.setattr(nucleo, "descargar_de_vram", lambda *a: None)
    monkeypatch.setattr(nucleo, "chat_json", lambda *a, **k: _etiqueta(es_etiqueta_de_router=False))
    with pytest.raises(ValueError, match="no veo la etiqueta"):
        e.leer(CFG, foto)
    with pytest.raises(ValueError, match="JPG"):
        e.leer(CFG, "foto.heic")
