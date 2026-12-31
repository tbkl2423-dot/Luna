"""Las luces que diseña Moon con el fondo."""
from types import SimpleNamespace

from PIL import Image

from luna import luces, luces_diseno as ld, luces_efectos, vhub_teclado

VENT = {**luces.VENTILADORES}


def _pc():
    return SimpleNamespace(leds=[4, 128], tipos=[2, 0], zonas=[[4], [1, 1, 60, 60, 6]],
                           nombres=[["Unknown"], ["JRGB1", "JRGB2", "JRAINBOW1", "JRAINBOW2", "ONBOARD"]])


def test_cada_parte_de_la_pc_tiene_su_nombre():
    p = ld.partes(_pc(), VENT)
    assert [x[0] for x in p] == ["grafica", "placa", "placa", "ventiladores", "tiras", "placa"]


def test_los_colores_salen_del_fondo_y_un_led_los_puede_ensenar(tmp_path):
    img = Image.new("RGB", (160, 90), (240, 240, 240))
    img.paste((120, 5, 10), (0, 0, 60, 90))
    img.paste((8, 8, 8), (60, 0, 90, 90))
    img.save(tmp_path / "f.png")
    c = ld.colores_del_fondo(tmp_path / "f.png")
    assert list(c) == ["rojo", "blanco", "negro"] and c["rojo"][0] == 255 and max(c["rojo"][1:]) < 40


def test_el_modelo_decide_y_solo_puede_elegir_lo_que_hay():
    visto = {}

    def preguntar(pide, esquema):
        visto["pide"], visto["campos"] = pide, set(esquema.model_fields)
        return esquema(**{p: {"efecto": "ola", "color": "rojo", "otros_colores": ["negro", "rojo"], "velocidad": "lenta", "brillo": "medio"}
                          for p in esquema.model_fields}).model_dump()
    colores = {"rojo": (255, 0, 0), "negro": (0, 0, 0)}
    r = ld.disenar(preguntar, "Fondo. ", "Rumbo. ", colores, ["grafica", "teclado"])
    assert visto["campos"] == {"grafica", "teclado"} and "rojo, negro" in visto["pide"]
    assert r["grafica"]["colores"] == ["rojo", "negro"] and r["grafica"]["rgb"] == [[255, 0, 0], [0, 0, 0]]
    assert ld.disenar(preguntar, "", "", colores, []) == {}


def test_jugando_se_quedan_quietas_y_prendidas():
    d = {p: {"efecto": "cometa", "rgb": [[255, 0, 0], [0, 0, 0]], "velocidad": "lenta", "brillo": "fuerte"} for p in ("ventiladores", "grafica")}
    a, b = (ld.pintar(d, "JRAINBOW1", "ventiladores", 60, VENT, t, 1.0, quieto=True) for t in (0.0, 5.0))
    assert a == b and len(a) == 60 and all(c == (255, 0, 0) for c in a)
    assert ld.pintar(d, "JRAINBOW1", "ventiladores", 60, VENT, 0.0, 1.0) != ld.pintar(d, "JRAINBOW1", "ventiladores", 60, VENT, 5.0, 1.0)


def test_el_teclado_lleva_su_efecto_y_regresa_como_estaba(tmp_path, monkeypatch):
    puesto = {"crudo": [135, 3, 0, 4, 8, 0, 52, 255], "lateral": [136, 4, 1, 4, 7, 13, 2, 29]}
    monkeypatch.setattr(vhub_teclado, "ANTES", tmp_path / "antes.json")
    monkeypatch.setattr(vhub_teclado, "leer_luces", lambda: {k: list(v) for k, v in puesto.items()})
    monkeypatch.setattr(vhub_teclado, "poner_luces", lambda e: puesto.update({k: v for k, v in e.items() if k in puesto}) or puesto)
    antes = {k: list(v) for k, v in puesto.items()}
    d = {"efecto": "nieve", "rgb": [[255, 0, 0], [255, 255, 255], [0, 0, 0]], "velocidad": "lenta", "brillo": "medio"}
    assert vhub_teclado.disenar(d)
    assert puesto["crudo"][1:] == [17, 3, 3, 7, 255, 0, 0] and puesto["lateral"][1:] == [1, 0, 3, 7, 255, 255, 255]
    vhub_teclado.disenar({**d, "efecto": "ola"})
    vhub_teclado.soltar_diseno()
    assert puesto == antes and not (tmp_path / "antes.json").exists()


def test_todos_los_efectos_que_puede_elegir_existen():
    assert set(ld.SIN) < set(luces_efectos.EFECTOS)
    assert len({v[0] for v in vhub_teclado.EFECTOS.values()}) == len(vhub_teclado.EFECTOS)


def test_moon_decide_tambien_jugando_con_videos_y_con_musica():
    def preguntar(pide, esquema):
        campos = esquema.model_fields
        if "videos" in campos:
            return {"videos": "pantalla", "musica": "notas"}
        if esquema.__name__ == "Solas":
            assert "Breathing" in pide
            return {a: "Breathing" for a in campos}
        return esquema(**{p: {"efecto": "ola", "color": "rojo", "otros_colores": [], "velocidad": "lenta", "brillo": "medio"} for p in campos}).model_dump()
    luz = {"colores": {"rojo": (255, 0, 0)}, "partes": ["grafica"], "solos": {"grafica": ["Static", "Breathing"]}}
    r = ld.disenar_todo(preguntar, "", "", luz)
    assert r["solas"] == {"grafica": "Breathing"} and (r["videos"], r["musica"]) == ("pantalla", "notas")


def test_solo_cambian_con_video_o_musica_y_nunca_jugando(monkeypatch):
    from luna import actividad
    e = {"juego": False, "musica": False, "programa": True, "pide": 0}
    monkeypatch.setattr(ld, "actual", lambda: {"partes": {}, "videos": "pantalla", "musica": "notas"})
    monkeypatch.setattr(luces, "en_juego", lambda: e["juego"])
    monkeypatch.setattr(luces, "con_la_musica", lambda: e["musica"])
    monkeypatch.setattr(ld, "trabajando", lambda: e["programa"])
    monkeypatch.setattr(actividad, "piden_despierta", lambda: e["pide"])
    assert ld.momento() is None
    e["pide"] = 3
    assert ld.momento() == "video"
    e["musica"] = True
    assert ld.momento() == "musica"
    e["juego"] = True
    assert ld.momento() is None


def test_trabajando_cada_aparato_hace_su_efecto_y_luna_no_pinta(monkeypatch):
    hecho = []
    c = _pc()
    c.modos = [[("Direct", 32, 0, 0, 0, b""), ("Breathing", 0xA1, 0, 4, 0, b"")]] * 2
    c.modo = lambda i, nombre, rapidez: hecho.append((i, nombre, rapidez))
    c.colores = lambda f: hecho.append("pinta")
    c.color = c.directo = lambda *a: None
    d = {"partes": {"ventiladores": {"efecto": "ola", "rgb": [[255, 0, 0]], "velocidad": "lenta", "brillo": "medio"}},
         "solas": {"grafica": "Breathing", "placa": "Breathing"}}
    monkeypatch.setattr(ld, "actual", lambda: d)
    monkeypatch.setattr(ld, "trabajando", lambda: True)
    monkeypatch.setattr(ld, "viendo_video", lambda: False)
    monkeypatch.setattr(luces, "en_juego", lambda: False)
    monkeypatch.setattr(luces, "escritorio_limpio", lambda: False)
    monkeypatch.setattr(luces, "_publicar", lambda *a: None)
    monkeypatch.setattr(vhub_teclado, "disenar", lambda x: True)
    reloj = [0.0]
    monkeypatch.setattr(ld, "time", SimpleNamespace(monotonic=lambda: reloj[0], sleep=lambda s: reloj.__setitem__(0, reloj[0] + max(s, 0.01))))
    ld.seguir(c, parar=lambda: reloj[0] > 20)
    assert hecho == [(0, "Breathing", 0.0), (1, "Breathing", 0.0), "pinta"]  # una sola vez en 20 segundos
