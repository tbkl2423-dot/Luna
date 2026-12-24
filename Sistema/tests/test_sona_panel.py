"""Manejar Sona desde el escritorio (2026-12-23), sin tocar la ventana real."""
from types import SimpleNamespace

import pytest

from luna import sona_panel as sp


def _fila(t, a, d, y, x=1360):
    return ("Text", f"{t}\n{a}\n{d}", x, y, 500, 56)


class Sona:
    def __init__(self, elems):
        self.elems, self.toques = elems, []

    def preparar(self):
        pass

    def _rect(self):
        return SimpleNamespace(left=0, top=0, right=1920, bottom=1080)

    def tocar(self, x, y, reposo=0.0):
        self.toques.append((x, y))


@pytest.fixture(autouse=True)
def _elementos(monkeypatch):
    monkeypatch.setattr(sp, "elementos", lambda v, con_nodo=False: v.elems)


def test_lee_la_fila_mas_completa_y_solo_canciones():
    elems = [_fila("B", "Dos", "4:05", 300), _fila("A", "Uno", "3:00", 200), _fila("A", "Uno", "3:00", 200, x=900),
             ("Group", "0:47\n3:49", 700, 1060, 50, 20), ("Text", "UP NEXT", 1300, 150, 90, 20)]
    assert [f[:3] for f in sp.filas(elems)] == [("A", "Uno", "3:00"), ("B", "Dos", "4:05")]
    assert sp.filas([]) == []


def test_ir_toca_la_barra_de_tiempo():
    v = Sona([("Slider", "", 1700, 1050, 100, 24), ("Slider", "", 711, 1049, 498, 24)])
    assert sp.ir(0.5, v) and v.toques == [(960, 1061)]
    assert sp.ir(9, v) and v.toques[-1][0] == 1197
    assert not sp.ir(0.5, Sona([]))


def _poner(v, titulo, artista, suena=None):
    activadas = []
    leer = lambda: [(*e, e[1]) for e in v.elems]  # noqa: E731 - el «nodo» es su nombre
    r = sp.poner(titulo, artista, 0, v, cual=lambda: suena or (titulo, artista), dormir=lambda s: None, leer=leer, activar=activadas.append)
    return r, activadas


def test_poner_activa_la_del_mismo_artista_aunque_este_fuera_de_la_vista():
    v = Sona([_fila("Time", "Otro", "3:00", 200), _fila("Time", "Pink Floyd", "6:53", 2400)])
    assert _poner(v, "Time", "Pink Floyd") == (True, ["Time\nPink Floyd\n6:53"])
    assert v.toques == []  # ni el mouse ni la barra: la radio automática de Sona no tiene barra


def test_dice_la_verdad_si_no_esta_o_no_sono():
    v = Sona([_fila("A", "X", "3:00", 200)])
    assert _poner(v, "Z", "X") == (False, [])
    assert _poner(v, "A", "X", suena=("Otra", "X"))[0] is False
