"""2026-12-27: el Bluetooth se trabó y Luna no supo decir que el USB desconocido era él."""
from datetime import datetime, timedelta

from luna import salud

P13, P10 = "ACPI(RHUB)#ACPI(PO13)", "ACPI(RHUB)#ACPI(PO10)"
BT = "RZ616 Bluetooth(R) Adapter"
ANTES = [{"nombre": BT, "clase": "Bluetooth", "visto": "2026-12-22 12:32", "rutas": [P13 + "#USBMI(0)"]},
         {"nombre": "Dispositivo compuesto USB", "clase": "USB", "visto": "2026-12-22 12:33", "rutas": [P13]},
         {"nombre": "Control de Xbox", "clase": "XnaComposite", "visto": "2026-12-22 22:52", "rutas": [P10]}]
HOY = datetime(2026, 12, 27, 15)


def _leer(mal=(), internos=()):
    return lambda: {"mal": list(mal), "antes": ANTES, "internos": list(internos)}


def test_el_usb_desconocido_se_llama_por_lo_que_era():
    mal = [{"nombre": "Dispositivo USB desconocido", "codigo": 43, "rutas": [P13]}]
    estado = {"internos": {BT: "2026-12-26T10:00:00"}}
    r = salud.aparatos(estado, HOY, _leer(mal))
    assert len(r) == 1 and r[0][0] == f"aparato:{BT}" and r[0][2]  # una sola vez, grave
    assert "código 43" in r[0][1] and "corriente" in r[0][1]


def test_un_control_desconectado_no_es_falla():
    assert salud.aparatos({}, HOY, _leer()) == []


def test_sin_historia_en_el_puerto_no_inventa_nombre():
    r = salud.aparatos({}, HOY, _leer([{"nombre": "Dispositivo USB desconocido", "codigo": 43, "rutas": ["ACPI(PO1)"]}]))
    assert r[0][1].startswith("Dispositivo USB desconocido") and not r[0][2]


def test_pieza_interna_que_desaparece_se_avisa_y_luego_se_olvida():
    estado = {}
    assert salud.aparatos(estado, HOY, _leer(internos=["Wi-Fi X"])) == []
    assert "ya no aparece" in salud.aparatos(estado, HOY + timedelta(hours=1), _leer())[0][1]
    assert salud.aparatos(estado, HOY + timedelta(days=8), _leer()) == [] and estado["internos"] == {}


def test_fallar_al_emparejar_no_es_el_adaptador_caido():
    assert salud._significado("BTHUSB", 16) is None
    assert "dejó de responder" in salud._significado("BTHUSB", 17)


# ---- arreglar (2026-12-27): el arreglo lo escribe Ollama; el código mide, limita y comprueba
ID = "USB\\VID_0000&PID_0002\\6&1&0&13"
ROTO = {"mal": [{"id": ID, "nombre": "Dispositivo USB desconocido", "codigo": 43, "rutas": [P13]}],
        "antes": ANTES, "internos": []}
SANO = {"mal": [], "antes": [], "internos": [BT]}
BUENO = f'pnputil /restart-device "{ID}"\npnputil /scan-devices'


def _lecturas(monkeypatch, d):
    from luna import aparatos
    monkeypatch.setattr(aparatos, "leer", lambda: d)
    monkeypatch.setattr(aparatos, "arranque", lambda: "Inicio rápido")
    monkeypatch.setattr(aparatos.time, "sleep", lambda s: None)
    monkeypatch.setattr(aparatos, "probar", lambda *a: "Probado por Luna: bien")
    return aparatos


def test_luna_recibe_lo_medido_y_el_id(monkeypatch):
    def elige(*n):
        return lambda mensajes, esquema: (esquema(piezas=["wifi" if "wifi" in mensajes[-1]["content"] else "bluetooth"]) if "piezas" in esquema.model_fields
                                          else esquema(aparato_que_pidio="x", numeros=list(n)))
    a = _lecturas(monkeypatch, ROTO)
    monkeypatch.setattr(a, "redes", lambda: ["RZ616 Wi-Fi (Wi-Fi): encendida pero sin conectar"])
    texto = a.datos(elige(1), "arregla el bluetooth")
    assert BT in texto and ID in texto and "crear_herramienta" in texto
    otro = a.datos(elige(), "el wifi no jala")  # pidió otro: no recibe el id, así que no puede reiniciarlo
    assert ID not in otro and "sin conectar" in otro and BT in otro
    assert "Probado por Luna" in _lecturas(monkeypatch, SANO).datos(elige(), "x")


def test_reserva_de_cpu_solo_10_o_20_y_no_pide_admin_si_ya_esta(monkeypatch):
    """2026-12-29: el truco del video (SystemResponsiveness). 0 no sirve: Windows lo toma como 20."""
    from luna import cerebro, taller
    pon = lambda v, n="SystemResponsiveness": (  # noqa: E731
        'Set-ItemProperty -Path "HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Multimedia\\SystemProfile" '
        f"-Name {n} -Value {v}")
    error, objetivos = taller.revisar(pon(10), "cambiar")
    assert error is None and taller._admin(objetivos) and taller.revisar(pon(20), "cambiar")[0] is None
    for malo in (0, 9, 15, 100):
        assert "solo puede valer" in taller.revisar(pon(malo), "cambiar")[0], malo
    monkeypatch.setattr(taller, "guardar", lambda n, d, t, c: {"nombre": n, "descripcion": d, "tipo": t, "codigo": c})
    preguntas = []
    for ahora in (10, 20):
        monkeypatch.setattr(taller, "leer_antes", lambda o, v=ahora: [{**o[0], "existia": True, "valor": v}])
        _, r = cerebro._crear({"nombre": "x", "descripcion": "x", "tipo": "cambiar", "codigo": pon(10)},
                              lambda: preguntas.append(ahora))
        assert ("Ya está así" in r["respuesta"]) == (ahora == 10)
    assert preguntas == [20]


def test_deshacer_regresa_la_reserva_de_cpu(monkeypatch, tmp_path):
    import json
    from luna import taller
    o = {"tipo": "registro", "ruta": "HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Multimedia\\SystemProfile",
         "nombre": "SystemResponsiveness", "existia": True, "clase": "DWord", "valor": 20}
    (tmp_path / "cambios.jsonl").write_text(json.dumps({"fecha": "hoy", "nombre": "x", "antes": [o]}) + "\n", encoding="utf-8")
    corridos = []
    monkeypatch.setattr(taller, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(taller, "leer_antes", lambda x: x)
    monkeypatch.setattr(taller.sistema, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(taller.sistema, "como_admin", lambda s: (corridos.append(s) or "ok", None))
    assert taller.deshacer().startswith("Regresé") and "-Value 20" in corridos[0]


def test_el_inicio_rapido_no_abre_lo_demas(monkeypatch):
    from luna import taller
    clave = "HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager"
    pon = lambda ruta, nombre, valor: f'Set-ItemProperty -Path "{ruta}" -Name {nombre} -Value {valor}'  # noqa: E731
    bueno = pon(clave + "\\Power", "HiberbootEnabled", 0)
    assert taller.revisar(bueno, "cambiar")[0] is None
    for malo in (pon(clave + "\\Power", "HiberbootEnabled", 7), pon(clave + "\\Power", "Otro", 0), pon(clave, "BootExecute", 0),
                 bueno + "\n" + pon("HKCU:\\Software\\X", "Y", 1)):
        assert taller.revisar(malo, "cambiar")[0], malo
    hechos, valores = [], iter((1, 0))
    monkeypatch.setattr(taller, "leer_antes", lambda o: [{**o[0], "existia": True, "valor": next(valores)}])
    monkeypatch.setattr(taller, "guardadas", dict)
    monkeypatch.setattr(taller.sistema, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(taller.sistema, "como_admin", lambda s: (hechos.append(s) or "", None))
    monkeypatch.setattr(taller, "carpeta", lambda: __import__("pathlib").Path(__import__("tempfile").mkdtemp()))
    assert taller.cambiar({"nombre": "x", "descripcion": "x", "codigo": bueno})[0] and hechos == [bueno]


def test_el_taller_solo_deja_reiniciar_lo_que_falla(monkeypatch):
    from luna import taller
    _lecturas(monkeypatch, ROTO)
    assert taller.revisar(BUENO, "cambiar")[0] is None
    for malo in ('pnputil /restart-device "USB\\ROOT_HUB30\\5&1"', f'pnputil /remove-device "{ID}"',
                 f'$x = "{ID}"; pnputil /restart-device $x', "pnputil /add-driver x.inf /install",
                 BUENO + "\nStop-Service -Name Spooler"):
        assert taller.revisar(malo, "cambiar")[0], malo
    assert taller.revisar(BUENO, "leer")[0]


def test_dice_si_revivio_o_no(monkeypatch):
    from luna import taller
    _lecturas(monkeypatch, ROTO)
    corridos = []
    monkeypatch.setattr(taller.sistema, "como_admin", lambda s: (corridos.append(s) or "ok", None))
    monkeypatch.setattr(taller.sistema, "bitacora", lambda *a, **k: None)
    bien, texto = taller.cambiar({"nombre": "x", "descripcion": "x", "codigo": BUENO})
    assert corridos == [BUENO] and not bien and BT in texto
    assert _lecturas(monkeypatch, SANO).comprobar()[0]


def test_los_discos_malos_no_se_callan(monkeypatch):
    from luna import aparatos
    monkeypatch.setattr(aparatos.salud, "discos_smart", lambda cfg: [(True, "Disco A sano"), (False, "Disco WD: 2 sectores dañados")])
    monkeypatch.setattr(aparatos.informe, "espacio_disco", lambda cfg: [])
    assert aparatos.probar(("discos",)).endswith("dilo primero:\n- AVISO: Disco WD: 2 sectores dañados")


def test_microfono_y_camara_solo_con_permiso():
    from luna import aparatos
    pidio = []
    todas = ["wifi", "microfono", "camara"]
    assert aparatos._con_permiso(todas, lambda: pidio.append(1) or False)[0] == ("wifi",) and pidio
    assert "Micrófono, Cámara" in aparatos._con_permiso(todas, None)[1]
    assert aparatos._con_permiso(todas, lambda: True) == (tuple(todas), "")
    assert aparatos._con_permiso(["microfono"], None) == (("microfono",), "")  # lo pidió por su nombre
