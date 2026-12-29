"""2026-12-27: "luna debe detectar los errores porque windows detecta que está bien cuando probablemente no lo esté"."""
from datetime import datetime, timedelta

from luna import aparatos, centinela, pruebas_reales as p, salud


def _oye(n, error=""):
    return lambda ms: {"senales": n, "aparatos": min(n, 1), "mejor_dbm": -54, "error": error}


def test_solo_es_bueno_si_respondio():
    assert p.wifi(leer=lambda: [("X", True, 14, -50)])[0] is True
    assert p.wifi(leer=lambda: [("X", False, 0, None)])[0] is False
    assert p.wifi(leer=lambda: [("X", True, None, None)])[0] is None  # sin permiso de ubicación: no lo sé
    assert p.wifi(antes=False, leer=lambda: [("X", True, 0, None)])[0] is None
    assert p.wifi(antes=True, leer=lambda: [("X", True, 0, None)])[0] is False
    assert [p.bluetooth(a, _oye(n, e))[0] for a, n, e in ((0, 6, ""), (0, 0, ""), (1, 0, ""), (0, 0, "Aborted"))] == [True, None, False, False]
    assert p.internet(leer=lambda: {"ms": None, "perdida_pct": 100})[0] is False


def test_disco_compara_lo_que_escribio(tmp_path):
    assert p.disco(tmp_path)[0] is True
    assert p.disco(tmp_path, leer=lambda r, n: b"otra cosa")[0] is False
    assert not list(tmp_path.iterdir())  # no deja basura


def test_chips_de_la_placa():
    d = {"/lpc/x/0/voltage/0": ("+12V", 12.2), "/lpc/x/0/voltage/13": ("CMOS Battery", 3.1), "/lpc/x/0/fan/0": ("CPU Fan", 860.0),
         "/lpc/x/0/control/0": ("CPU Fan", 40.0), "/lpc/x/0/fan/3": ("System Fan #2", 0.0), "/lpc/x/0/control/3": ("System Fan #2", 60.0)}
    ok, _, giran = p.placa(d)
    assert ok and giran == ["/lpc/x/0/fan/0"]  # el conector vacío no es una falla
    assert p.placa({**d, "/lpc/x/0/fan/0": ("CPU Fan", 0.0)}, giran)[0] is False
    assert p.placa({**d, "/lpc/x/0/voltage/0": ("+12V", 11.0)})[0] is False
    assert p.placa({})[0] is None
    assert p.uso_cpu({"a": ("Cores (Average)", 4000.0), "b": ("Cores (Average Effective)", 400.0)}) == 10.0


def test_lo_que_reprueba_se_puede_reiniciar_aunque_windows_diga_ok(monkeypatch):
    ahora = datetime.now()
    guardado = {"pruebas": {"bluetooth": {"ok": False, "texto": "no oyó nada", "fecha": ahora.isoformat()}}}
    monkeypatch.setattr(p, "guardado", lambda cfg: guardado)
    monkeypatch.setattr(salud, "_ps", lambda s, *a, **k: [{"id": "USB\\BT\\1", "clase": "Bluetooth", "nombre": "RZ616"}]
                        if s is p.IDS_PS else [{"mal": [], "antes": [], "internos": []}])
    assert aparatos.fallando() == ["USB\\BT\\1"]
    assert "aunque Windows dice que está bien" in aparatos._textos(aparatos.leer())[0]
    guardado["pruebas"]["bluetooth"]["fecha"] = (ahora - timedelta(hours=5)).isoformat()
    assert aparatos.fallando() == []


def test_el_centinela_avisa_solo_de_fallas(monkeypatch):
    monkeypatch.setattr(p, "correr", lambda cfg: {"wifi": {"ok": None, "texto": "x"}, "bluetooth": {"ok": False, "texto": "y"}})
    r = centinela.pruebas({})
    assert [a["clave"] for a in r] == ["prueba:bluetooth"] and r[0]["grave"]

def _at(**v):
    return [{"id": int(k[1:]), "nombre": k, "actual": 100, "peor": 100, "umbral": 0, "crudo": n} for k, n in v.items()]


def test_el_disco_lo_juzga_luna():
    from luna.informe import juzgar_disco
    hdd = juzgar_disco({"fuente": "disco", "nombre": "WD", "estado": "Unknown", "horas2": 7092, "atributos": _at(a5=0, a197=2, a198=0, a199=1371)})
    assert hdd["ReadErrorsUncorrected"] == 2 and "cable" in hdd["avisos"][0] and hdd["salud"] == "Healthy" and hdd["PowerOnHours"] == 7092
    nvme = juzgar_disco({"fuente": "disco", "nvme": True, "ssd": True, "nombre": "S", "atributos": _at(a1=0, a3=100, a4=10, a5=12, a14=0, a28=575264, a29=74423)})
    assert nvme["Wear"] == 12 and "180 h" in nvme["avisos"][0]
    assert juzgar_disco({"fuente": "disco", "nvme": True, "atributos": _at(a1=4)})["salud"] != "Healthy"
    assert juzgar_disco({"nombre": "viejo", "salud": "Healthy"})["salud"] == "Healthy"


def test_avisa_si_suben_los_errores_o_si_la_lectura_es_vieja(monkeypatch):
    from luna import informe
    d = {"nombre": "WD", "salud": "Healthy", "suben": {"transmision": 10}}
    fecha = [datetime.now()]
    monkeypatch.setattr(informe, "smart", lambda cfg: ([d], fecha[0]))
    monkeypatch.setattr(informe, "espacio_disco", lambda cfg: [])
    estado = {}
    assert centinela.discos({}, estado) == []  # la primera lectura solo es el punto de partida
    d["suben"] = {"transmision": 13}
    assert "3 errores de transmisión nuevos" in centinela.discos({}, estado)[0]["texto"]
    assert centinela.discos({}, estado) == []
    fecha[0] -= timedelta(days=11)
    assert centinela.discos({}, estado)[0]["clave"] == "smart_viejo"


def test_usb_cuenta_lo_que_contesta_el_aparato():
    from luna import pruebas_usb_audio as u
    sano = {"puerto": "2.13", "id": "0E8D:0616", "estado": 1, "contesta": True, "clases": [224], "hub": False}
    assert u.usb(leer=lambda: ([sano], 3))[0] is True
    trabado = u.usb(leer=lambda: ([sano, {**sano, "estado": 2, "contesta": False}], 3))
    assert trabado[0] is False and "no logró presentarse" in trabado[1]
    assert u.usb(leer=lambda: ([{**sano, "contesta": False}], 0))[0] is False
    assert u.usb(leer=lambda: ([], 9))[0] is None
    assert u.memoria(mb=4)[0] is True


def test_sonido_y_microfono():
    import numpy as np
    from luna import pruebas_usb_audio as u
    azar = np.random.default_rng(1)
    ruido = lambda: azar.normal(0, 20, int(u.HZ * 2.5))  # noqa: E731

    def con_tono(i=None, tono=0):
        x = ruido()
        x[int(u.HZ * 1.1):int(u.HZ * 2.1)] += 300 * np.sin(2 * np.pi * tono * np.arange(u.HZ) / u.HZ)
        return {"Mic": x}, True
    nadie = lambda n: None  # noqa: E731
    assert u.sonido(grabar=con_tono, salidas=["Bocinas"], preguntar=nadie)[0] is True
    sordo = lambda i=None, tono=0: ({"Mic": ruido()}, True)  # noqa: E731
    assert u.sonido(grabar=sordo, salidas=["Audífonos"], preguntar=nadie)[0] is None  # no lo sé, no «bien»
    assert u.sonido(grabar=sordo, salidas=["Audífonos"], preguntar=lambda n: False)[0] is False
    assert u.microfono(grabar=sordo)[0] is True
    assert u.microfono(grabar=lambda: ({"Mic": np.zeros(1000)}, None))[0] is False
    assert u.microfono(grabar=lambda: ({"Maono AI Microphone": ruido(), "Mic": np.zeros(1000)}, None))[0] is False  # el virtual no lo salva


def test_camara():
    from luna import pruebas_usb_audio as u
    foto = {"nombre": "C920", "brillo": 90, "detalle": 30, "cambio": 0.8, "error": ""}
    assert u.camara(leer=lambda: [foto])[0] is True
    assert u.camara(leer=lambda: [{**foto, "detalle": 0.2}])[0] is None
    assert u.camara(leer=lambda: [{**foto, "error": "x"}])[0] is False
    assert u.camara(leer=list, por_usb=[])[0] is None
    assert u.camara(leer=list, por_usb=[{"puerto": "1.2", "clases": [14]}])[0] is False


def test_microfono_y_camara_nunca_corren_solos(monkeypatch, tmp_path):
    from luna import pruebas_usb_audio as u, taller_py
    monkeypatch.setattr(p, "_archivo", lambda cfg: tmp_path / "p.json")
    monkeypatch.setattr(p.sensores, "carpeta", lambda cfg: tmp_path)
    monkeypatch.setattr(p, "chips", lambda cfg: {})
    for n in ("wifi", "bluetooth", "internet", "video"):
        monkeypatch.setattr(p, n, lambda antes=None: (True, "x"))
    usados = []
    for n in p.A_PEDIDO:
        monkeypatch.setattr(u, n, lambda antes=None, n=n: usados.append(n) or (True, "x"))
    assert not set(p.correr({})) & set(p.A_PEDIDO) and not usados
    assert list(p.correr({}, ("microfono",))) == ["microfono"] and usados == ["microfono"]
    assert "microfono" not in p.correr({})
    ok, salida = taller_py.correr('print(probar("camara"))')
    assert not ok and "solo si el usuario lo pide" in salida


def test_el_espacio_se_cuenta_en_el_disco(monkeypatch, tmp_path):
    import json
    from luna import informe
    monkeypatch.setattr(informe.sensores, "carpeta", lambda cfg: tmp_path)
    g = 2**30
    (tmp_path / "espacio_disco.json").write_text(json.dumps([
        {"letra": "C", "libre": 500 * g, "windows": 500.5 * g, "total": 1000 * g}, {"letra": "D", "libre": 300 * g, "windows": 400 * g, "total": 1000 * g},
        {"letra": "F", "libre": None, "falla": "ReFS"}]), encoding="utf-8")
    assert [x[0] for x in informe.espacio_disco({})] == [True, False, None]
    assert [a["clave"] for a in centinela.discos({}, {})] == ["espacio_no_cuadra:D"]
