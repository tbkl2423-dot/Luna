from luna import prueba_escritorios as pe
from luna import prueba_musica as pm


def test_pedido_de_escritorios_no_roba_el_test_largo_de_musica():
    assert pe.es_pedido("haz un test de los escritorios en especial del area de musica")
    assert pe.es_pedido("test de los escritorios")
    assert not pe.es_pedido("haz un test del escritorio de musica")
    assert not pe.es_pedido("haz un test profundo del entorno de luna")
    assert pm.es_pedido("haz un test del escritorio de musica")
    assert not pm.es_pedido("haz un test de los escritorios en especial del area de musica")


def test_musica_pide_disco_letra_y_visualizador():
    widgets = [
        {"kind": "visualizer", "style": "liquido", "background": "none", "width": 1916, "height": 1076},
        {"kind": "music", "style": "luna_disco", "background": "none",
         "parts": ["cover", "title", "artist", "controls"]},
        {"kind": "lyrics", "style": "luna_genero", "background": "none"},
        {"kind": "luna_control", "style": "luna_cajon", "background": "none"},
    ]
    fallos, mejoras = pe.revisar_tema("Música", widgets)
    assert fallos == []
    widgets[1]["style"] = "pill"
    fallos, _ = pe.revisar_tema("Música", widgets)
    assert any("luna_disco" in f for f in fallos)


def test_home_y_limpio():
    home = [{"kind": k} for k in pe.ESPERADO["Home"]]
    assert pe.revisar_tema("Home", home)[0] == []
    assert pe.revisar_tema("Limpio", [])[0] == []
    fallos, _ = pe.revisar_tema("Limpio", [{"kind": "music"}])
    assert fallos == []
    _, mejoras = pe.revisar_tema("Limpio", [{"kind": "music"}])
    assert any("de más" in m for m in mejoras)
