"""2026-12-20: Luna configura sola FanControl y OpenRGB en otra PC, reinicia y verifica."""
import json
import struct
import time
from pathlib import Path

from luna import rutas
from luna import luces, primer_arranque as pa, ventiladores


def _config_fc(controles):
    return {"FanControl": {"Controls": [{"Identifier": i, "Enable": False} for i in controles], "FanCurves": []}}


# Lo que se ve en la PC del usuario (CSV de LibreHardwareMonitor y userConfig.json de FanControl, 2026-12-20).
LHM = {
    "/lpc/nct6687d/0/control/0": ("CPU Fan", 32), "/lpc/nct6687d/0/control/1": ("Pump Fan", 100),
    "/lpc/nct6687d/0/control/2": ("System Fan #1", 37), "/lpc/nct6687d/0/control/3": ("System Fan #2", 60),
    "/lpc/nct6687d/0/fan/0": ("CPU Fan", 697), "/lpc/nct6687d/0/fan/1": ("Pump Fan", 1423),
    "/lpc/nct6687d/0/fan/2": ("System Fan #1", 640), "/lpc/nct6687d/0/fan/3": ("System Fan #2", 0),
    "/lpc/nct6687d/0/temperature/0": ("CPU", 45), "/amdcpu/0/temperature/2": ("Core (Tctl/Tdie)", 45.2),
}
CONTROLES = [f"/lpc/nct6687d/control/{i}" for i in range(4)] + [
    "NVApiWrapper/0-AD106-A/control/0", "NVApiWrapper/0-AD106-A/control/1"]


def test_detecta_lo_mismo_que_la_calibracion_a_mano():
    det = ventiladores.detectar(_config_fc(CONTROLES), LHM)
    assert det["asignacion"] == ventiladores.ASIGNACION
    assert det["sensor_cpu"] == ventiladores.SENSOR_CPU and det["sensor_gpu"] == ventiladores.SENSOR_GPU
    assert any("Pump" in s and "bomba" in s for s in det["saltados"])  # la bomba no se toca nunca


def test_intel_sin_nvidia_y_nombres_genericos():
    lhm = {"/lpc/nct6798d/0/fan/0": ("Fan #1", 900), "/lpc/nct6798d/0/control/0": ("Fan Control #1", 40),
           "/lpc/nct6798d/0/fan/1": ("Fan #2", 0), "/intelcpu/0/temperature/6": ("CPU Package", 50)}
    det = ventiladores.detectar(_config_fc(["/lpc/nct6798d/control/0", "/lpc/nct6798d/control/1"]), lhm)
    assert det["asignacion"] == {"/lpc/nct6798d/control/0": "gabinete"}
    assert det["sensor_cpu"] == det["sensor_gpu"] == "/intelcpu/0/temperature/6" and det["piso"] == 30


def test_sin_ventiladores_movibles_es_error():
    import pytest
    with pytest.raises(RuntimeError, match="no encontré ventiladores"):
        ventiladores.detectar(_config_fc(["/lpc/x/control/0"]), {"/lpc/x/0/fan/0": ("Pump", 1500),
                                                                   "/lpc/x/0/control/0": ("Pump", 100),
                                                                   "/amdcpu/0/temperature/2": ("Core (Tctl/Tdie)", 40)})


def test_perfiles_con_piso_en_otra_pc(tmp_path, monkeypatch):
    base = tmp_path / "userConfig.json"
    base.write_text(json.dumps(_config_fc(["/lpc/nct6798d/control/0"])), encoding="utf-8")
    det = {"asignacion": {"/lpc/nct6798d/control/0": "cpu"}, "sensor_cpu": "/intelcpu/0/temperature/6",
           "sensor_gpu": "/intelcpu/0/temperature/6", "piso": 30}
    monkeypatch.setattr(ventiladores, "_deteccion", lambda: det)
    monkeypatch.setattr(ventiladores, "ruta", lambda p: tmp_path / f"Luna_{p}.json")
    ventiladores.generar(base)
    d = json.loads((tmp_path / "Luna_silencio.json").read_text(encoding="utf-8"))
    curva = d["FanControl"]["Controls"][0]["SelectedFanCurve"]
    assert curva["SelectedTempSource"]["Identifier"] == "/intelcpu/0/temperature/6"
    assert min(int(p.split(",")[1]) for p in curva["Points"]) >= 30 and curva["Points"][-1].endswith(",100")


def test_lee_el_csv_de_librehardwaremonitor(tmp_path):
    (tmp_path / "LibreHardwareMonitorLog-2026-12-20.csv").write_text(
        '"/lpc/x/0/fan/0","/amdcpu/0/temperature/2"\n"CPU Fan","Core (Tctl/Tdie)"\n1,2\n697,45.25\n', encoding="utf-8")
    assert ventiladores.leer_lhm(tmp_path) == {"/lpc/x/0/fan/0": ("CPU Fan", 697.0),
                                               "/amdcpu/0/temperature/2": ("Core (Tctl/Tdie)", 45.25)}


def test_openrgb_completa_las_tiras_argb_sin_tamano():
    c = luces.OpenRGB.__new__(luces.OpenRGB)
    enviados = []
    c.s = type("S", (), {"sendall": lambda self, b: enviados.append(b)})()
    c.zonas, c.maximos = [[0, 12], [0]], [[100, 12], [0]]  # la 2a zona ya tiene tamaño; la del 2o no se puede
    assert c.completar_zonas() == 1
    cab, datos = enviados[0][:16], enviados[0][16:]
    assert struct.unpack("<III", cab[4:]) == (0, luces.REDIMENSIONAR_ZONA, 8)
    assert struct.unpack("<ii", datos) == (0, luces.ZONA_ARGB)


def test_reinicio_se_avisa_en_la_pantalla_y_no_espera_para_siempre(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(pa.subprocess, "run", lambda args, **k: llamadas.append(args))
    av = pa.Avance([("a", "A", 10)], tmp_path / "avance.json")
    av.vivo.write_text("x")  # hay pantalla, pero nadie contesta
    t = time.monotonic()
    pa.reiniciar(av, segundos=1)
    assert time.monotonic() - t < 5 and llamadas[0][:2] == ["shutdown", "/r"]


def test_fondo_de_moon_se_copia_a_datos_y_se_pone(tmp_path, monkeypatch):
    from luna import rutas
    from luna.herramientas import fondo
    (tmp_path / "Instalar" / "Fondos").mkdir(parents=True)
    (tmp_path / "Instalar" / "Fondos" / pa.FONDO_DEFECTO).write_bytes(b"jpg")
    monkeypatch.setattr(rutas, "INSTALAR", tmp_path / "Instalar")
    monkeypatch.setattr(rutas, "DATOS", tmp_path / "Datos")
    puestos = []
    monkeypatch.setattr(fondo, "poner_fondo_windows", puestos.append)
    assert "fondo de pantalla de Moon" in pa.poner_fondo_defecto()
    assert puestos == [tmp_path / "Datos" / "Fondos" / pa.FONDO_DEFECTO]
    assert puestos[0].read_bytes() == b"jpg"


def test_el_fondo_de_moon_viene_en_el_repositorio():
    from luna import rutas
    assert (rutas.INSTALAR / "Fondos" / pa.FONDO_DEFECTO).is_file()


def test_pantalla_final_agradece(tmp_path):
    av = pa.Avance([("a", "A", 1)], ruta=tmp_path / "avance.json")
    av.terminar(True, [], "detalle", mensaje="Todo está listo")
    d = json.loads((tmp_path / "avance.json").read_text(encoding="utf-8"))
    assert d["fin"] and d["final"]["mensaje"] == "Todo está listo"


def test_moon_estilo_poster_sin_tlalli():
    """Usuario 2026-12-20: estilo de póster, crema 60 % / negro 30 % / morado 10 %, y "quita a Tlalli"."""
    from luna.herramientas import norbanner_update as n
    assert n.NOMBRE == "Moon"
    assert not hasattr(n, "PARCHES_TLALLI") and not hasattr(n, "TLALLI")
    textos = " ".join(nuevo for _, _, nuevo in n.PARCHES_POSTER)
    for color in ("#efe9df", "#16131c", "#6a2cf5"):  # crema, negro, morado
        assert color in textos
    assert "if (LUNA_POSTER) return true;" in textos and 'import "./moon-poster.css";' in textos
    assert all(p in n.TODOS for p in n.PARCHES_POSTER)
    assert any('DESKTOP_LABEL: &str = "Moon"' in nuevo for _, _, nuevo in n.PARCHES_MOON)
    css = (rutas.MOON / "apps/settings/src/moon-poster.css").read_text(encoding="utf-8")
    assert "tlalli" not in css.lower() and "#2b3cf0" not in css  # sin Tlalli y sin el azul
    assert n.NUEVOS["apps/settings/src/moon-poster.css"] == "moon-poster.css"


def test_windows_dice_moon(tmp_path, monkeypatch):
    from luna.herramientas import norbanner, norbanner_update as n
    (tmp_path / "Norbanner").mkdir()
    monkeypatch.setattr(norbanner, "PANEL", tmp_path / "Norbanner" / "norbanner-settings.exe")  # no la carpeta real
    monkeypatch.setattr(n, "DESINSTALAR", r"Software\LunaPruebaNoExiste")  # no el registro real
    inicio = tmp_path / "Programs"
    inicio.mkdir()
    (inicio / "Norbanner.lnk").write_bytes(b"lnk")
    cache = tmp_path / "icons"
    cache.mkdir()
    (cache / "abc-64.bin").write_bytes(b"dragon")
    llamadas = []

    def correr(args, **kw):
        llamadas.append(args)
        if args[0] == "powershell":
            (inicio / "Moon.lnk").write_bytes(b"lnk")
        return type("R", (), {"returncode": 0, "stderr": ""})()
    monkeypatch.setattr(n.subprocess, "run", correr)
    texto = n.marca_windows(inicio, cache)
    assert (inicio / "Moon.lnk").is_file() and not (inicio / "Norbanner.lnk").exists()
    assert not list(cache.glob("*.bin"))
    assert "Moon" in texto and any(a[0] == "ie4uinit.exe" for a in llamadas)
    assert (tmp_path / "Norbanner" / "moon.ico").is_file()  # el ícono va en un archivo aparte (Windows no lo tiene guardado)
    assert any("moon.ico,0" in a[-1] for a in llamadas if a[0] == "powershell")


def test_parches_entran_en_norbanner_0_1_94_limpio():
    """Los parches de Luna deben entrar en el código original de la 0.1.94 (el zip que bajó Luna)."""
    import zipfile
    import pytest
    from luna.herramientas import norbanner_update as n
    zip_094 = n.FUENTES / "descarga" / "v0.1.94.zip"
    if not zip_094.is_file():
        pytest.skip("sin el código de la 0.1.94 en este equipo")
    with zipfile.ZipFile(zip_094) as z:
        nombres = {nombre.split("/", 1)[1]: nombre for nombre in z.namelist() if "/" in nombre}
        textos = {a: z.read(nombres[a]).decode("utf-8").replace("\r\n", "\n") for a, _, _ in n.TODOS}
    for archivo, ancla, nuevo in n.TODOS:
        t = textos[archivo]
        if (nuevo and nuevo in t) or (not nuevo and ancla not in t) or (ancla in n.MEJORAS and ancla not in t):
            continue
        assert t.count(ancla) == 1, f"{archivo}: {ancla[:70]!r}"
        textos[archivo] = t.replace(ancla, nuevo)


def test_moon_chat_y_registro_de_agentes(tmp_path):
    from luna import panel_luna as p
    (tmp_path / "Historial").mkdir()
    (tmp_path / "Historial" / "claude-abc.txt").write_text(
        "Registro de conversación · Claude Code\n\nTú:\n<timestamp>hoy</timestamp> arregla la barra\n\n"
        "Claude Code:\nListo, la arreglé.\n", encoding="utf-8")
    (tmp_path / "20261220-101010-Luna-x.txt").write_text("Tú:\nhola\n\nLuna:\nhola, ¿qué hago?\n", encoding="utf-8")
    (tmp_path / "monitoreo-juegos.txt").write_text("no es un chat", encoding="utf-8")
    lista = p.registros_agentes(tmp_path)
    assert {r["agente"] for r in lista} == {"Claude Code", "Luna"}
    claude = next(r for r in lista if r["agente"] == "Claude Code")
    assert claude["titulo"] == "arregla la barra" and claude["archivo"] == "Historial/claude-abc.txt"
    r = p.leer_registro(claude["archivo"], tmp_path)
    assert [m["de"] for m in r["mensajes"]] == ["Tú", "Claude Code"]
    assert p.leer_registro("../fuera.txt", tmp_path)["tipo"] == "error"  # nunca fuera de RegistrosChat


def test_moon_chat_manda_al_chat_de_agentes():
    from luna import panel_luna as p
    enviados = []

    def enviar(cfg, texto):
        enviados.append(texto)
        return {"para": "Luna", "agentes": ["Luna"], "mensajes": [{"de": "Tú", "texto": texto}, {"de": "Luna", "texto": "ok"}]}
    r = p.chat_panel({}, ["enviar", "hola", "Luna"], enviar=enviar)
    assert enviados == ["hola Luna"] and r["tipo"] == "chat" and r["mensajes"][-1]["de"] == "Luna"


def test_moon_panel_solo_chat_equipo_y_acerca():
    from luna.herramientas import norbanner_update as n
    textos = " ".join(nuevo for _, _, nuevo in n.TODOS)
    assert 'const SECTIONS: readonly Section[] = ["chat", "equipo", "about"];' in textos
    assert 'useState<Section>("chat")' in textos and "luna::luna_chat_registros" in textos


def test_vigia_mide_con_el_panel_abierto(tmp_path, monkeypatch):
    from luna import widgets_datos as w
    monkeypatch.setattr(w, "PANEL_ABIERTO", tmp_path / "luna_panel_abierto")
    assert not w.panel_abierto()
    (tmp_path / "luna_panel_abierto").write_text("1")
    assert w.panel_abierto()


def test_limpieza_usa_lo_que_eligio_el_usuario():
    """Alguien de oficina: la IA no debe oír "quita lo de oficina" (2026-12-20)."""
    from luna import limpieza
    texto, aunque = limpieza.uso_del_usuario({"uso_equipo": {"usos": ["oficina", "general"]},
                                              "windows": {"uso_equipo": "SOLO jugar"}})
    assert "oficina" in texto and "jugar" not in texto.lower()
    assert "de oficina" not in aunque and "de Adobe" in aunque
    texto, aunque = limpieza.uso_del_usuario({"windows": {"uso_equipo": "SOLO jugar y hacer streams"}})
    assert texto.startswith("SOLO jugar") and aunque == ", aunque sea de Adobe, de oficina o de programación"
    assert limpieza.uso_del_usuario({"uso_equipo": {"usos": ["oficina", "creacion", "programacion"]}})[1] == ""


def _cfg_mejoras(tmp_path, monkeypatch, **extra):
    import luna.nucleo as nucleo
    from luna import mejoras
    # guardar_config fija RUTA_CONFIG como valor por defecto, así que NO se puede redirigir con monkeypatch de la ruta:
    # se reemplaza la función entera para no tocar jamás el config.json real.
    monkeypatch.setattr(nucleo, "guardar_config", lambda c, *a, **k: None)
    monkeypatch.setattr(mejoras.rutas, "BASE", tmp_path)
    monkeypatch.setattr(mejoras.rutas, "SISTEMA", tmp_path / "Sistema")
    monkeypatch.setattr(mejoras.rutas, "DATOS", tmp_path / "Datos")
    monkeypatch.setattr(mejoras, "CARPETA", tmp_path / "Datos" / "Mejoras")
    monkeypatch.setattr(mejoras, "BANDEJA", tmp_path / "Datos" / "Mejoras" / "bandeja")
    monkeypatch.setattr(mejoras.rutas, "INSTALACION", tmp_path / "inst")
    monkeypatch.setattr(mejoras, "_bitacora", lambda: [])
    return {"mejoras": {"compartir": None, "incluir_cambios": True, "url": "", "id": None}, **extra}


def test_mejoras_es_opt_in(tmp_path, monkeypatch):
    """Por defecto NO se envía nada hasta que la persona acepta (usuario 2026-12-20, decidido opt-in)."""
    from luna import mejoras
    cfg = _cfg_mejoras(tmp_path, monkeypatch)
    assert "todavía no" in mejoras.enviar(cfg, equipo_ficha={}).lower()
    mejoras.decidir(cfg, False)
    assert "desactivado" in mejoras.enviar(cfg, equipo_ficha={}).lower()
    mejoras.decidir(cfg, True)
    r = mejoras.enviar(cfg, equipo_ficha={"cpu": "Ryzen 5", "ram_gb": 16})
    assert "bandeja" in r.lower()
    guardados = list((tmp_path / "Datos" / "Mejoras" / "bandeja").glob("*.json"))
    assert len(guardados) == 1


def test_mejoras_anonimo_y_sin_chats(tmp_path, monkeypatch):
    from luna import mejoras
    cfg = _cfg_mejoras(tmp_path, monkeypatch)
    mejoras.decidir(cfg, True)
    bitacora = [
        {"estado": "aplicado", "herramienta": "telemetria", "origen": "disenador",
         "args": {"ruta": r"C:\Users\Juan\secreto"}, "antes": "valor viejo", "resultado": "ok"},
        {"estado": "falló", "herramienta": "drivers", "resultado": r"error en C:\Users\Juan\Downloads\d.inf"},
        {"estado": "aplicado", "herramienta": "con_token", "resultado": "api_key=supersecreto12345"},
    ]
    monkeypatch.setattr(mejoras, "_bitacora", lambda: bitacora)
    r = mejoras.preparar(cfg, equipo_ficha={"cpu": "Intel i5", "ram_gb": 8, "modelo": "XPS 15", "fabricante": "Dell"})
    texto = json.dumps(r, ensure_ascii=False)
    assert "Juan" not in texto and "secreto" not in texto and "api_key" not in texto
    assert "registro" not in texto.lower() and "antes" not in texto
    assert r["id"] and len(r["id"]) >= 16 and r["hardware"]["cpu"] == "Intel i5"
    assert "modelo" not in r["hardware"] and "fabricante" not in r["hardware"]  # no identifica la máquina
    assert any(e["herramienta"] == "drivers" for e in r["errores"])
    assert any(c["herramienta"] == "telemetria" for c in r["cambios"])


def test_mejoras_sin_personales_quita_rutas():
    from luna import mejoras
    assert mejoras._sin_personales(r"falló C:\Users\Ana\cosa.txg", None) == r"falló X:\Users\usuario\cosa.txg"
    assert mejoras._sin_personales("escribe a ana@correo.com ya", None) == "escribe a [correo omitido] ya"
    assert mejoras._sin_personales("token sk-ant-abcdef1234567890 aquí", None) == ""  # secreto: se descarta
