"""Las escribió Luna (Ollama), 2026-12-27."""
from luna.permiso_pruebas import permitidas, resumen


def test_solo_wifi_y_usb_no_pregunta():
    piezas = ["wifi", "usb"]
    def preguntar(texto):
        return True
    assert permitidas(piezas, preguntar) == ("wifi", "usb")

def test_solo_privadas_no_pregunta():
    piezas = ["sonido", "camara"]
    def preguntar(texto):
        return False
    assert permitidas(piezas, preguntar) == ("sonido", "camara")

def test_mezcla_contesta_si():
    piezas = ["wifi", "sonido"]
    def preguntar(texto):
        return True
    assert permitidas(piezas, preguntar) == ("wifi", "sonido")

def test_mezcla_contesta_no():
    piezas = ["wifi", "sonido"]
    def preguntar(texto):
        return False
    assert permitidas(piezas, preguntar) == ("wifi",)

def test_repetidos():
    piezas = ["wifi", "usb", "wifi"]
    def preguntar(texto):
        return True
    assert permitidas(piezas, preguntar) == ("wifi", "usb")


def test_uno_que_funciona():
    assert resumen({"a": {"ok": True, "texto": "todo bien"}}, {"a": "Placa"}) == "FUNCIONA: Placa\n"


def test_uno_que_falla():
    assert resumen({"a": {"ok": False, "texto": "error critico"}}, {"a": "Placa"}) == "- Placa: FALLA. error critico"


def test_none_no_lo_se():
    assert resumen({"a": {"ok": None, "texto": "incertidumbre"}}, {"a": "Placa"}) == "- Placa: NO LO SÉ. incertidumbre"


def test_dos_funcionan_y_uno_none():
    assert resumen({"a": {"ok": True, "texto": "bien"}, "b": {"ok": True, "texto": "bien"}, "c": {"ok": None, "texto": "desconocido"}}, {"a": "Placa", "b": "Procesador", "c": "RAM"}) == "FUNCIONA: Placa, Procesador\n- RAM: NO LO SÉ. desconocido"
