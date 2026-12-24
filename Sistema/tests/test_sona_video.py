"""El video de Sona en vivo (2026-12-23): sin tocar la ventana real ni los archivos de Moon."""
import json
import re

import numpy as np
import pytest

from luna import estilo_musica, sona_video as sv


def _img(*claros, barra=False):
    img = np.full((sv.ALTO, sv.ANCHO, 3), 18, np.uint8)
    for x0, x1, y in claros:
        img[y - 10:y + 10, x0:x1] = 245
    if barra:
        img[80:110, 30:120] = 240
    return img


VIDEO, CANCION, INICIO, SIN = (_img((738, 806, 188)), _img((618, 686, 245)), _img(barra=True), _img())


def test_reconoce_cada_pantalla():
    assert [sv.pantalla(i) for i in (VIDEO, CANCION, INICIO, SIN)] == ["video", "cancion", "inicio", "sin_video"]
    assert sv.pantalla(np.zeros((720, 1280, 3), np.uint8)) is None and sv.pantalla(None) is None


def test_toca_pocas_veces_y_vuelve_a_intentar_con_otra_cancion():
    d = sv.Decidir()
    assert [d("a", "cancion", t) for t in (0, 1, 3, 6, 9, 12)] == [sv.BOTON_VIDEO, None, sv.BOTON_VIDEO, sv.BOTON_VIDEO, None, None]
    assert d("b", "cancion", 20) == sv.BOTON_VIDEO
    assert d("b", "video", 30) is None and d("b", "sin_video", 40) is None and d("b", None, 50) is None


def test_en_musica_sona_va_siempre_y_el_video_solo_si_se_usa():
    a = estilo_musica.leer(estilo_musica.Path("no-existe.json"))
    a["estilo"] = "vitrina"
    assert sv.hace_falta("Música", False, None) and sv.hace_falta("Home", False, ("A", "X"))  # la barra musical
    assert not sv.hace_falta("Home", False, None) and not sv.hace_falta("Música", True, ("A", "X"))
    assert sv.con_video(a) and not sv.con_video({**a, "vitrina": {**a["vitrina"], "fondo": "album"}})
    assert not sv.con_video({**a, "estilo": "disco"})  # el disco usa edits
    assert sv.con_video({**a, "estilo": "sona", "sona": {**a["sona"], "fondo": "album"}})  # para poder volver a Video


class Falsa:
    def __init__(self, fotos, frente=(), pedida=False):
        self.fotos, self.frente, self.n, self.hizo, self.marca = fotos, frente, -1, [], pedida

    def pedida(self):
        return self.marca

    def pedir(self, si):
        self.marca = si

    def viva(self):
        self.n += 1
        return self.n < len(self.fotos)

    def al_frente(self):
        return self.n in self.frente

    def foto(self):
        return self.fotos[self.n]

    def esconder(self):
        self.hizo.append("esconder")

    def regresar(self):
        self.hizo.append("regresar")

    def tocar(self, x, y):
        self.hizo.append((x, y))


@pytest.fixture
def estado(monkeypatch, tmp_path):
    monkeypatch.setattr(sv, "ESTADO", tmp_path / "estado.json")
    dichos = []
    real = sv._escribir
    monkeypatch.setattr(sv, "_escribir", lambda r, d: (dichos.append(d), real(r, d)))
    return dichos


def _reloj():
    t = [0.0]
    return (lambda: t[0]), (lambda s: t.__setitem__(0, t[0] + 3))


def test_pasa_a_video_lo_publica_y_al_final_regresa_la_ventana(estado):
    ahora, dormir = _reloj()
    v = Falsa([INICIO, CANCION, VIDEO, VIDEO])
    sv.ciclo(v, toca=lambda: True, cual=lambda: ("Time", "Pink Floyd"), ahora=ahora, dormir=dormir, video=lambda: True)
    assert [x for x in v.hizo if isinstance(x, tuple)] == [sv.BOTON_ABRIR, sv.BOTON_VIDEO]
    assert {"listo": True, "titulo": "Time", "zoom": 1.0} in estado
    assert v.hizo[-1] == "regresar" and json.loads(sv.ESTADO.read_text(encoding="utf-8"))["listo"] is False


def test_si_la_pides_no_la_toca_y_se_esconde_al_pasar_a_otra_cosa(estado):
    ahora, dormir = _reloj()
    v = Falsa([CANCION] * 5, frente=(1, 2), pedida=True)  # tarda un poco en salir al frente
    sv.ciclo(v, toca=lambda: True, cual=lambda: None, ahora=ahora, dormir=dormir, video=lambda: False)
    assert v.hizo == ["esconder", "regresar"] and not v.marca


def test_que_windows_le_de_el_foco_no_la_enseña(estado):
    """Al cerrar otra ventana el foco cae en Sona: antes eso la traía a la pantalla."""
    ahora, dormir = _reloj()
    v, vueltas = Falsa([CANCION] * 3, frente=(0, 1, 2)), []
    sv.ciclo(v, toca=lambda: True, cual=lambda: None, ahora=ahora, dormir=dormir, video=lambda: False, fila=lambda: vueltas.append(1))
    assert v.hizo == ["esconder"] * 3 + ["regresar"] and len(vueltas) == 3


def test_con_el_video_puesto_mira_la_ventana_lo_menos_posible(estado):
    t0, fotos = [0.0], []
    v = Falsa([VIDEO] * 30)
    foto = v.foto
    v.foto = lambda: (fotos.append(1), foto())[1]
    sv.ciclo(v, toca=lambda: True, cual=lambda: ("Time", "Pink Floyd"), ahora=lambda: t0[0],
             dormir=lambda s: t0.__setitem__(0, t0[0] + s), video=lambda: True)
    assert len(fotos) <= 5  # 12 segundos


def test_las_franjas_negras_quedan_fuera_y_una_escena_oscura_no_cuenta():
    x, y, an, al = sv.RECORTE

    def cuadro(lado, claro=200):
        img = np.zeros((sv.ALTO, sv.ANCHO, 3), np.uint8)
        img[y:y + al, x + lado:x + an - lado] = claro
        return img
    f = sv.Franjas()
    assert f("4:3", cuadro(150)) == pytest.approx(an / (an - 300), abs=0.02)
    assert f("4:3", cuadro(0, claro=5)) == pytest.approx(an / (an - 300), abs=0.02)  # todo negro: no dice nada
    assert f("4:3", cuadro(0)) == 1.0 and f("4:3", cuadro(150)) == 1.0  # sí llenaba la pantalla
    assert sv.Franjas()("otra", cuadro(0)) == 1.0


def test_un_error_tambien_regresa_la_ventana(estado):
    v = Falsa([None])
    v.foto = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        sv.ciclo(v, toca=lambda: True, cual=lambda: ("Time", "Pink Floyd"), video=lambda: True)
    assert v.hizo[-1] == "regresar"


def test_la_cancion_debe_ser_de_sona(monkeypatch, tmp_path):
    monkeypatch.setattr(sv, "CANCION", tmp_path / "c.txt")
    assert sv.pista() is None
    sv.CANCION.write_text("Time\nPink Floyd\nThe Wall\n\nSona.exe\n", encoding="utf-8")
    assert sv.pista() == ("Time", "Pink Floyd")
    sv.CANCION.write_text("Time\nPink Floyd\nThe Wall\n\nBrave\n", encoding="utf-8")
    assert sv.pista() is None


def test_moon_recorta_el_mismo_lugar():
    rs = (estilo_musica._RS.parent / "luna_sona_video.rs").read_text(encoding="utf-8")
    assert tuple(map(int, re.search(r"RECORTE: \(u32, u32, u32, u32\) = \((.*?)\)", rs).group(1).split(","))) == sv.RECORTE
    assert f"VENTANA: (i32, i32) = ({sv.ANCHO}, {sv.ALTO})" in rs


def test_dice_si_sona_se_cerro_sola_o_si_ya_no_toca(estado):
    def corre(v, toca=True):
        reloj = [0.0]
        return sv.ciclo(v, toca=lambda: toca, cual=lambda: None, ahora=lambda: reloj[0],
                        dormir=lambda s: reloj.__setitem__(0, reloj[0] + s), video=lambda: False)
    assert corre(Falsa([CANCION] * 2)) == "cerrada"
    assert corre(Falsa([CANCION] * 2), toca=False) is None
    # La cerraste tú, a la vista: al irse suelta el foco un instante antes.
    assert corre(Falsa([CANCION] * 3, frente=(0, 1), pedida=True)) is None


def test_distingue_un_cierre_normal_de_una_caida():
    import ctypes
    import subprocess
    import sys
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    for codigo, bien in ((0, True), (3, False)):
        p = subprocess.Popen([sys.executable, "-c", f"import time; time.sleep(0.3); raise SystemExit({codigo})"])
        h = k.OpenProcess(0x1000, False, p.pid)
        assert sv._salio_bien(k, h) is bien
        p.wait()
