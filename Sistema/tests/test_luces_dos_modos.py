"""LED en dos modos (2026-12-18): con música = colores del álbum; sin música = la pantalla en arcoíris, cada LED
de un color distinto. Y MSI Center sin control de luces ni de rendimiento."""
import colorsys
import json

from luna import luces


def _tono(c):
    return round(colorsys.rgb_to_hsv(*(v / 255 for v in c))[0], 3)


def test_arcoiris_da_un_color_distinto_por_led_desde_la_pantalla():
    pantalla = [(255, 0, 0), (255, 140, 0), (0, 90, 255), (120, 0, 255)]
    colores = luces.arcoiris(pantalla, 12)
    assert len(colores) == 12 and len({_tono(c) for c in colores}) == 12
    assert _tono(colores[0]) == _tono((255, 0, 0))  # empieza en un color de la pantalla
    tonos = [_tono(c) for c in colores]
    assert sum((b - a) % 1.0 for a, b in zip(tonos, tonos[1:] + tonos[:1])) == __import__("pytest").approx(1.0, abs=0.01)


def test_pantalla_de_un_solo_color_da_la_rueda_completa():
    colores = luces.arcoiris([(0, 200, 80)] * 4, 12)
    assert len({_tono(c) for c in colores}) == 12
    assert _tono(colores[0]) == _tono((0, 200, 80))


def test_cada_led_de_la_tira_y_de_la_tarjeta_es_distinto():
    paleta = luces.arcoiris([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)], 12)
    for n in (4, 12, 60):
        tira = luces.cuartos(paleta, n, 0.0)
        assert len(set(tira)) == n


def test_hay_musica_prefiere_apple_y_si_no_el_sonido():
    assert luces.hay_musica(None, 0.0, True) is True
    assert luces.hay_musica(("t", "a", "", ""), 1.0, False) is False
    assert luces.hay_musica(("t", "a", "", ""), 0.9, None) is True
    assert luces.hay_musica(None, 0.9, None) is False
    assert luces.hay_musica(("t", "a", "", ""), 0.1, None) is False


def test_sonando_apple_solo_si_esta_fresco(tmp_path):
    ruta = tmp_path / "pos.json"
    ruta.write_text(json.dumps({"escrita": 10_000, "suena": True}), encoding="utf-8")
    assert luces.sonando_apple(ruta, ahora_ms=12_000) is True
    assert luces.sonando_apple(ruta, ahora_ms=20_000) is None


def test_paleta_de_la_portada(tmp_path):
    from PIL import Image
    from luna import genero
    img = tmp_path / "p.jpg"
    Image.new("RGB", (60, 60), (200, 30, 30)).save(img)
    luces._PORTADAS.clear()
    cat = {genero._clave_catalogo("Chop Suey!", "System Of A Down"): {"genero": "Metal", "portada": str(img)}}
    paleta = luces.paleta_portada("Chop Suey!", "System Of A Down — Toxicity", catalogo=cat)
    assert paleta and all(c[0] > c[1] for c in paleta[:1])


def test_msi_quita_luces_y_rendimiento(monkeypatch):
    from luna.agentes import windows
    from luna.herramientas import optimizacion
    from luna import nucleo
    corriendo = {"MSI_Center_Service", "MSI_Case_Service"}
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: n in corriendo)
    monkeypatch.setattr(windows, "_ledkeeper_corriendo", lambda: False)
    pedido = ("msi tiene control de luces y rendimiento quitaselo o vinculalo con luna por a hora las luces tienen dos "
              "funciones una con musica y otra sin muscia")
    plan = windows.msi_luces_atajo(pedido)
    assert plan["acciones"][0]["args"] == {"servicios": ["MSI_Center_Service", "MSI_Case_Service"]}
    assert plan["acciones"][-1] == {"herramienta": "luces", "args": {"modo": "vivo"}}
    opcionales = nucleo.cargar_config()["windows"]["servicios_opcionales"]
    assert set(optimizacion.SERVICIOS_RENDIMIENTO_MSI) <= set(opcionales)
    # pedir solo las luces no apaga el núcleo de MSI Center
    plan = windows.msi_luces_atajo("las luces led fallan por msi")
    assert [a["herramienta"] for a in plan["acciones"]] == ["luces"]


def test_ledkeeper_vivo_vuelve_a_pasar_por_mystic_y_deshabilita_su_tarea(monkeypatch):
    from luna.agentes import windows
    from luna.herramientas import optimizacion
    monkeypatch.setattr(windows, "_servicio_corriendo", lambda n: False)
    monkeypatch.setattr(windows, "_ledkeeper_corriendo", lambda: True)
    plan = windows.msi_luces_atajo("las luces led fallan por msi")
    assert plan["acciones"][0]["args"]["servicios"] == list(optimizacion.SERVICIOS_LUCES_MSI)
    extra = optimizacion.EXTRA_SERVICIO["LightKeeperService"]
    assert "Disable-ScheduledTask" in extra and "LEDKeeper" in extra
