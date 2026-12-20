import struct

from luna import prueba_musica as pm


def test_pedido():
    assert pm.es_pedido("que use audio y videos para ver que tan desfasado esta la letra")
    assert pm.es_pedido("haz un test del escritorio de musica")
    assert not pm.es_pedido("haz un test de stream")
    assert not pm.es_pedido("pon el escritorio de musica")


def test_eventos_audio_y_reloj_emparejan():
    audio = [(i / 100, 0.0) for i in range(100)] + [(1 + i / 100, 0.3) for i in range(200)] + \
            [(3 + i / 100, 0.0) for i in range(100)]
    ev = pm.eventos_audio(audio)
    assert [e[1] for e in ev] == ["arranca", "calla"]
    reloj = [(0.5, False, 0, ("a",)), (1.2, True, 0.0, ("a",)), (2.0, True, 0.8, ("a",)), (3.1, False, 1.9, ("a",))]
    pares = pm.emparejar(pm.eventos_reloj(reloj), ev)
    assert pares == [("arranca", 0.2), ("calla", 0.1)]


def test_salto_del_reloj():
    reloj = [(0, True, 10, ("a",)), (1, True, 11, ("a",)), (2, True, 60, ("a",))]
    assert pm.eventos_reloj(reloj) == [(2, "salto")]


def test_picos_y_desfase():
    serie = [(i / 20, 1.0) for i in range(200)]
    for t in (2.0, 4.0, 6.0):
        k = int(t * 20) + 3  # el cambio se ve 150 ms tarde
        serie[k] = (serie[k][0], 20.0)
    cambios = pm.picos(serie)
    med, disp, vistos, total = pm.desfase_letra([2.0, 4.0, 6.0, 8.5], cambios)
    assert abs(med - 0.15) < 1e-6 and vistos == 3 and total == 4


def test_contra_voz():
    vistos = pm.cambios_vistos([10.0, 20.0, 30.0], [10.2, 20.1, 45.0])
    assert vistos == [10.2, 20.1]
    assert pm.contra_voz(vistos, [10.0, 20.0, 25.0]) == (0.15, 2)
    assert pm.contra_voz(vistos, [50.0]) is None


def test_tramos_quietos():
    serie = [(i / 10, 0.0 if 10 <= i < 30 else 3.0) for i in range(50)]
    assert pm.tramos_quietos(serie, lambda t: True) == [(1.0, 3.0)]
    assert pm.tramos_quietos(serie, lambda t: False) == []


def test_colores_de_controlador():
    def texto(s):
        b = s.encode() + b"\0"
        return struct.pack("<H", len(b)) + b
    cuerpo = struct.pack("<i", 0) + b"".join(texto(x) for x in ("n", "d", "v", "s", "u"))
    cuerpo += struct.pack("<H", 1) + struct.pack("<i", 0)                      # 1 modo, activo 0
    cuerpo += texto("Direct") + b"\0" * 32 + struct.pack("<I", 0) + struct.pack("<H", 0)
    cuerpo += struct.pack("<H", 1) + texto("Z") + b"\0" * 16 + struct.pack("<H", 0)  # 1 zona sin matriz
    cuerpo += struct.pack("<H", 2) + texto("L1") + b"\0" * 4 + texto("L2") + b"\0" * 4
    cuerpo += struct.pack("<H", 2) + bytes((1, 2, 3, 0, 4, 5, 6, 0))
    datos = struct.pack("<I", len(cuerpo) + 4) + cuerpo
    assert pm.colores_de_controlador(datos) == [(1, 2, 3), (4, 5, 6)]
