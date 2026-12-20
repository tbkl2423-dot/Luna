"""Luces que siguen la pantalla (2026-12-16). Sin OpenRGB real: un servidor falso habla su protocolo."""
import socket

import pytest
import struct
import threading

from luna import luces
from luna.herramientas import HERRAMIENTAS


def _txt(s):
    b = s.encode() + b"\0"
    return struct.pack("<H", len(b)) + b


def controlador(leds, modos=("Direct", "Static"), zonas=(("JRGB", 0), ("JRAINBOW1", 12))):
    """Descripción de un controlador en el protocolo 0, como la manda OpenRGB."""
    d = struct.pack("<i", 4)  # tipo
    for t in ("MSI B550M PRO-VDH WIFI (MS-7C95)", "MSI Mystic Light", "", "", "HID"):
        d += _txt(t)
    d += struct.pack("<H", len(modos)) + struct.pack("<i", 0)
    for m in modos:
        d += _txt(m) + struct.pack("<9I", 0, 0, 0, 0, 0, 0, 0, 0, 0) + struct.pack("<H", 1) + bytes(4)
    d += struct.pack("<H", len(zonas))
    for nombre, matriz in zonas:
        d += _txt(nombre) + struct.pack("<iIII", 0, 1, 1, 1) + struct.pack("<H", matriz) + bytes(matriz)
    d += struct.pack("<H", leds) + b"".join(_txt(f"LED {i}") + struct.pack("<I", i) for i in range(leds))
    d += struct.pack("<H", leds) + bytes(4 * leds)
    return struct.pack("<I", 4 + len(d)) + d


def test_leer_leds_del_controlador():
    assert luces.leds_de_controlador(controlador(7)) == 7
    assert luces.leds_de_controlador(controlador(0, zonas=())) == 0


def test_color_vivo_pesa_mas_que_el_gris():
    pantalla = [(40, 40, 40)] * 90 + [(0, 80, 200)] * 10
    r, g, b = luces.color_dominante(pantalla)
    assert b == 255 and b > g > r  # el azul manda, al tope de brillo


def test_pantalla_gris_u_oscura_queda_tenue():
    assert luces.color_dominante([(10, 10, 10)] * 50) == (10, 10, 10)
    assert luces.color_dominante([(255, 255, 255)] * 5) == (255, 255, 255)


def test_suavizar():
    assert luces.suavizar(None, (100, 0, 0)) == (100, 0, 0)
    assert luces.suavizar((0, 0, 0), (100, 0, 0), 0.5) == (50, 0, 0)


def test_cliente_con_servidor_falso():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    puerto = srv.getsockname()[1]
    recibido = []

    def servidor():
        c, _ = srv.accept()
        datos = b""
        c.settimeout(2)
        try:
            while True:
                parte = c.recv(65536)
                if not parte:
                    break
                datos += parte
                while len(datos) >= 16:
                    disp, tipo, n = struct.unpack_from("<III", datos, 4)
                    if len(datos) < 16 + n:
                        break
                    cuerpo, datos = datos[16:16 + n], datos[16 + n:]
                    recibido.append((disp, tipo, cuerpo))
                    if tipo == luces.CONTEO:
                        c.sendall(luces.paquete(0, 0, struct.pack("<I", 2)))
                    elif tipo == luces.DATOS:
                        c.sendall(luces.paquete(disp, 1, controlador(3 if disp == 0 else 0)))
        except socket.timeout:
            pass
        c.close()

    h = threading.Thread(target=servidor, daemon=True)
    h.start()
    cli = luces.OpenRGB(puerto)
    assert cli.leds == [3, 0]
    cli.color((255, 10, 0))
    cli.cerrar()
    h.join(3)
    srv.close()
    tipos = [t for _, t, _ in recibido]
    assert tipos[0] == luces.NOMBRE and luces.MODO_DIRECTO in tipos
    leds = [(d, c) for d, t, c in recibido if t == luces.ACTUALIZAR_LEDS]
    assert len(leds) == 1 and leds[0][0] == 0  # el controlador sin LEDs no recibe nada
    cuerpo = leds[0][1]
    assert struct.unpack_from("<IH", cuerpo) == (len(cuerpo), 3)
    assert cuerpo[6:] == bytes((255, 10, 0, 0)) * 3


def test_herramienta_luces_valida():
    v = HERRAMIENTAS["luces"]["validar"]
    assert v({"modo": "colores"}, {}, {})
    assert v({"modo": "fijo", "color": "azul"}, {}, {})
    if luces.OPENRGB.is_file():
        assert v({"modo": "pantalla"}, {}, {}) is None
        assert v({"modo": "fijo", "color": "#00AAFF"}, {}, {}) is None


def test_tercios_de_la_pantalla():
    fila = [(255, 0, 0)] * 11 + [(0, 255, 0)] * 11 + [(0, 0, 255)] * 10  # tercios de 32: 11, 11, 10
    izq, centro, der = luces.tercios(fila * 18)
    assert izq == (255, 0, 0) and centro == (0, 255, 0) and der == (0, 0, 255)


def test_ola_recorre_la_paleta_y_respeta_el_brillo():
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    c = luces.ola(paleta, 12, 0.0, periodo=12)
    assert len(c) == 12 and c[0] == (255, 0, 0) and c[3] == (0, 255, 0) and c[6] == (0, 0, 255)
    assert luces.ola(paleta, 12, 0.25, periodo=12)[0] == (0, 255, 0)  # la fase la mueve
    assert luces.ola(paleta, 1, 0.0, brillo=0.5)[0] == (128, 0, 0)


def _estable(p, valor, veces=40):
    for _ in range(veces):
        b = p(valor)
    return b


def test_silencio_oscuro_y_golpe_al_tope():
    """Pedido 2026-12-16: pulso más fuerte, silencio más oscuro, en las subidas que brille todo."""
    p = luces.Pulso()
    assert _estable(p, 0.0, 200) >= 0.99  # sin música: al 100 % (pedido posterior, 2026-12-16)
    for v in [0.1, 0.5] * 60:  # una canción que va y viene
        p(v)
    assert _estable(p, 0.0, 8) <= 0.15  # con música, entre golpes: casi apagado
    assert _estable(p, 0.5, 3) > 0.9  # sus golpes llegan al tope
    assert luces.destello([(255, 0, 0)], 0.5) == [(255, 0, 0)]
    r, g, b = luces.destello([(255, 0, 0)], 1.0)[0]
    assert r == 255 and g == b > 60  # en el golpe se acerca al blanco


def test_tonos_intermedios_se_ven_en_cancion_bajita_y_fuerte():
    """Pedido 2026-12-16: "que los cambios de sonido sean mas claros ... tambien en sub tonos". El rango se ajusta
    solo: en una canción bajita (0.05..0.15) y en una fuerte (0.5..0.9) los niveles medios quedan a media luz y se
    distinguen claramente entre sí."""
    for bajo, alto in ((0.05, 0.15), (0.5, 0.9)):
        p = luces.Pulso()
        for i in range(90):
            p(bajo + (alto - bajo) * (i % 10) / 9)
        cuarto = _estable(p, bajo + (alto - bajo) * 0.25, 4)
        tres_cuartos = _estable(p, bajo + (alto - bajo) * 0.75, 4)
        assert 0.15 < cuarto < 0.5 < tres_cuartos < 0.9
        assert tres_cuartos - cuarto > 0.3


def test_herramienta_acepta_vivo():
    if luces.OPENRGB.is_file():
        assert HERRAMIENTAS["luces"]["validar"]({"modo": "vivo"}, {}, {}) is None


def test_ajustes_de_luces(tmp_path, monkeypatch):
    """Pedido 2026-12-16: "agrega la configuracion de luces en el panel de luna"."""
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "luces_ajustes.json")
    assert luces.leer_ajustes() == luces.AJUSTES_BASE
    assert luces.guardar_ajustes({"silencio": 20, "color": "#FF0000"})["silencio"] == 20
    assert luces.leer_ajustes()["color"] == "#FF0000"
    for malo in ({"silencio": 99}, {"brillo": 5}, {"color": "rojo"}, {"otro": 1}, {}, {"vuelta_s": True}):
        assert luces.validar_ajustes(malo)


def test_tarjeta_luces_del_panel(tmp_path, monkeypatch):
    from luna import panel_luna
    monkeypatch.setattr(luces, "AJUSTES", tmp_path / "luces_ajustes.json")
    hecho = []
    monkeypatch.setattr(luces, "iniciar", lambda modo, color=None: hecho.append((modo, color)) or "ok")
    monkeypatch.setattr(luces, "detener", lambda: hecho.append(("soltar", None)) or "suelta")
    monkeypatch.setattr(luces, "corriendo", lambda: False)
    r = panel_luna.luces_panel([])
    assert r["tipo"] == "luces" and r["modo"] == "ninguno" and r["ajustes"]["brillo"] == 100
    panel_luna.luces_panel(["modo", "vivo"])
    panel_luna.luces_panel(["modo", "fijo", "#112233"])
    panel_luna.luces_panel(["modo", "soltar"])
    assert hecho == [("vivo", None), ("fijo", "#112233"), ("soltar", None)]
    assert luces.leer_ajustes()["color"] == "#112233"
    assert panel_luna.luces_panel(["ajustes", '{"destello": 50}'])["ajustes"]["destello"] == 50
    assert panel_luna.luces_panel(["modo", "disco"])["tipo"] == "error"


# ---- 2026-12-16: "no inició su configuración como la guardamos" ----

def test_restaurar_pone_el_modo_guardado_tras_reiniciar(tmp_path, monkeypatch):
    from luna import luces
    monkeypatch.setattr(luces, "ESTADO", tmp_path / "luces.json")
    luces._guardar({"pid": 99999, "modo": "vivo", "color": None})  # el proceso de antes del reinicio ya no existe
    monkeypatch.setattr(luces, "corriendo", lambda: False)
    llamadas = []
    monkeypatch.setattr(luces, "iniciar", lambda modo, color=None: llamadas.append((modo, color)) or "ok")
    assert luces.restaurar() == "Luces: ok" and llamadas == [("vivo", None)]
    monkeypatch.setattr(luces, "corriendo", lambda: True)
    assert luces.restaurar() is None and len(llamadas) == 1  # ya corre: no se toca


def test_soltar_no_se_restaura_y_apagar_una_vez(tmp_path, monkeypatch):
    from luna import luces
    monkeypatch.setattr(luces, "ESTADO", tmp_path / "luces.json")
    monkeypatch.setattr(luces, "_restaurado", {"apagar": False})
    monkeypatch.setattr(luces, "corriendo", lambda: False)
    llamadas = []
    monkeypatch.setattr(luces, "iniciar", lambda modo, color=None: llamadas.append(modo) or "ok")
    luces._guardar({})  # soltar
    assert luces.restaurar() is None
    luces._guardar({"pid": 1, "modo": "apagar", "color": None})
    luces.restaurar(), luces.restaurar()
    assert llamadas == ["apagar"]


def test_si_openrgb_no_abre_no_se_pierde_el_modo(tmp_path, monkeypatch):
    from luna import luces
    monkeypatch.setattr(luces, "ESTADO", tmp_path / "luces.json")
    luces._guardar({"pid": 1, "modo": "vivo", "color": None})
    monkeypatch.setattr(luces, "abrir_servidor", lambda: False)
    with pytest.raises(RuntimeError):
        luces.iniciar("vivo")
    assert luces.leer_estado()["modo"] == "vivo"  # la vigía lo reintenta al minuto


def test_conectar_espera_a_que_openrgb_termine_de_buscar(monkeypatch):
    from luna import luces
    monkeypatch.setattr(luces.time, "sleep", lambda s: None)
    conteos = iter([[], [8], [8, 4], [8, 4]])

    class Falso:
        def __init__(self):
            self.leds = next(conteos)

        def cerrar(self):
            pass
    assert luces.conectar(abrir=Falso).leds == [8, 4]


# ---- 2026-12-16: sin música al 100 % y 4 cuartos con la paleta de la pantalla ----

def test_sin_musica_brilla_al_cien_sin_destello():
    from luna import luces
    p = luces.Pulso(base=0.02, reposo=1.0)
    for _ in range(200):
        b = p(0.0)
    assert b > 0.99 and p.musica < 0.01
    for _ in range(120):  # vuelve la música: pulsa otra vez (oscuro entre golpes)
        p(0.6)
        p(0.1)
    for _ in range(8):  # una pausa corta dentro de la canción
        b = p(0.0)
    assert p.musica > 0.9 and b < 0.2


def test_paleta_de_cuatro_colores_de_la_pantalla_en_orden_de_arcoiris():
    from luna import luces
    import colorsys
    pantalla = [(255, 0, 0)] * 100 + [(0, 255, 0)] * 100 + [(0, 0, 255)] * 100 + [(255, 255, 0)] * 100
    p = luces.paleta_pantalla(pantalla)
    assert sorted(p) == sorted([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)])
    tonos = [colorsys.rgb_to_hsv(*(v / 255 for v in c))[0] for c in p]
    assert tonos == sorted(tonos)


def test_un_solo_tono_se_completa_con_vecinos_y_gris_queda_gris():
    from luna import luces
    p = luces.paleta_pantalla([(0, 100, 255)] * 50)
    assert len(p) == 4 and len(set(p)) == 4
    assert luces.paleta_pantalla([(90, 90, 90)] * 50) == [(90, 90, 90)] * 4


def test_cuartos_de_color_por_tira():
    from luna import luces
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    tira = luces.cuartos(paleta, 60, 0.0)
    cerca = lambda a, b: all(abs(x - y) <= 3 for x, y in zip(a, b))
    assert cerca(tira[0], (255, 0, 0)) and cerca(tira[15], (0, 255, 0)) and cerca(tira[30], (0, 0, 255))
    # degradado completo dentro del cuarto: el verde sube LED por LED, sin saltos grandes
    verdes = [c[1] for c in tira[:16]]
    assert verdes == sorted(verdes) and max(b - a for a, b in zip(verdes, verdes[1:])) <= 30
    assert 100 < tira[7][1] < 160  # a la mitad del cuarto, mitad y mitad
    assert [cerca(a, b) for a, b in zip(luces.cuartos(paleta, 4, 0.0), paleta)] == [True] * 4  # la tarjeta
    placa = luces.por_zonas([1, 1, 60, 60, 6], lambda z: luces.cuartos(paleta, z, 0.0))
    assert len(placa) == 128 and placa[2:62] == placa[62:122]  # cada tira con sus 4 cuartos


def test_emparejar_no_hace_saltar_los_cuartos():
    from luna import luces
    antes = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    nuevos = [(0, 0, 250), (250, 0, 0), (250, 250, 0), (0, 250, 0)]
    assert luces.emparejar(antes, nuevos) == [(250, 0, 0), (0, 250, 0), (0, 0, 250), (250, 250, 0)]


def test_cambio_de_color_lento():
    from luna import luces
    a = luces.acercar(1 / 12, 3)  # un cuadro de pantalla
    assert a < 0.1
    c, meta = (255.0, 0.0, 0.0), (0.0, 0.0, 255.0)
    for _ in range(12):  # 1 s
        c = tuple(x + (y - x) * a for x, y in zip(c, meta))
    assert 80 < c[2] < 200  # al segundo va a medio camino
    for _ in range(24):  # 3 s en total
        c = tuple(x + (y - x) * a for x, y in zip(c, meta))
    assert c[2] > 240  # y llega (en decimales no se queda atorado)


def test_ventilador_degradado_de_arriba_hacia_abajo():
    """Calibrado 2026-12-16: 6 LEDs, el 1.º a la derecha un poco arriba (30°), el 2.º arriba (antihorario)."""
    from luna import luces
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    v = luces.ventilador(paleta, 6, 0.0)
    assert v[1] == (255, 0, 0)  # el LED de arriba: 1.er color, al 100 %
    assert v[0] == v[2] and v[3] == v[5]  # mismos niveles a los dos lados
    assert v[0][1] > 150 and v[3][2] > 50 and max(v[4]) < 255 * 0.5  # bajando: verde, azul, amarillo tenue abajo
    assert max(v[1]) > max(v[0]) > max(v[3]) > max(v[4])  # el de arriba es el más brillante, baja hacia abajo
    luego = luces.ventilador(paleta, 6, 0.25)
    assert luego[1] == (255, 255, 0)  # el ciclo pasa al siguiente color (los colores bajan)


def test_tira_de_ventiladores_y_lo_demas_en_cuartos():
    from luna import luces
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    tira = luces.zona_con_ventiladores(paleta, 60, 0.0, 1.0, luces.VENTILADORES)
    assert len(tira) == 60 and tira[0:6] == tira[6:12] == tira[12:18] == luces.ventilador(paleta, 6, 0.0)


def test_ventilador_cada_led_un_color_diferente():
    """2026-12-16: "cada LED es de un color diferente para que el degradado sea más uniforme"."""
    from luna import luces
    paleta = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    v = luces.ventilador(paleta, 6, 0.1, abajo=1.0, cada_led=True)
    assert len(set(v)) == 6  # los 6 distintos
    assert v[0] != v[2] and v[3] != v[5]  # ya no se repiten a la misma altura
    assert len(set(luces.ventilador(paleta, 6, 0.1, abajo=1.0))) == 4  # sin cada_led: por altura


def test_efecto_vivo_configura_los_ventiladores_en_el_primer_cuadro(monkeypatch):
    cuadros = []

    class Equipo:
        leds = [6]
        zonas = [[6]]
        nombres = [["JRAINBOW1"]]

        def colores(self, renderizar):
            cuadros.append(renderizar(0, self.leds[0]))

    monkeypatch.setattr(luces, "captura", lambda: [(30, 150, 100)] * 4)
    monkeypatch.setattr(luces, "escritorio_limpio", lambda: False)
    monkeypatch.setattr(luces, "escritorio_juego", lambda: False)
    monkeypatch.setattr(luces, "en_juego", lambda: False)
    monkeypatch.setattr(luces, "medidor_audio", lambda: lambda: 0)
    monkeypatch.setattr(luces, "leer_ajustes", lambda: dict(luces.AJUSTES_BASE))
    monkeypatch.setattr(luces, "leer_ventiladores", lambda: {**luces.VENTILADORES, "cantidad": 1})
    luces.efecto_vivo(Equipo(), parar=lambda: bool(cuadros))
    assert len(cuadros[0]) == 6
