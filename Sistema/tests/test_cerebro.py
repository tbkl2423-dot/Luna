"""Luna es Ollama: todo mensaje llega al modelo, que crea sus herramientas. Aquí el modelo es falso y no se cambia la PC
(el analizador de PowerShell sí es el de verdad: es lo que protege)."""
import os

import pytest

from luna import cadena, cerebro, chat_agentes, consola, nucleo, taller, verdad

CFG = {"cerebro": {"activo": True, "modelo": "m"}, "ollama_url": "http://x", "agentes": {}}
solo_windows = pytest.mark.skipif(os.name != "nt", reason="PowerShell de Windows")
REG = r"HKCU:\Software\LunaPrueba"


@pytest.fixture
def luna(tmp_path, monkeypatch):
    """guion(...) pone lo que contesta el modelo; devuelve lo que recibió."""
    monkeypatch.setattr(taller, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(taller, "perfil_pc", lambda rehacer=False: "CPU: prueba")
    monkeypatch.setattr(cerebro, "_opciones", lambda cfg: {})
    monkeypatch.setattr(cerebro.equipo_ia, "falta", lambda: False)
    from luna import aprender
    monkeypatch.setattr(aprender, "anotar_leccion", lambda *a: None)
    monkeypatch.setattr(cerebro, "_segunda_vista", lambda *a: None)
    monkeypatch.setattr(cerebro, "_segunda_mirada", lambda *a: None)
    monkeypatch.setattr(cerebro.verdad, "comprobar", lambda *a, **k: ([], []))
    recibido = []

    def guion(*pasos):
        cola = list(pasos)

        def pensar(cfg, mensajes, herramientas, opciones):
            recibido.append([dict(m) for m in mensajes])
            p = cola.pop(0)
            if isinstance(p, str):
                return {"content": p}
            return {"content": "", "tool_calls": [{"function": {"name": p[0], "arguments": p[1]}}]}
        monkeypatch.setattr(cerebro, "pensar", pensar)
        return recibido
    return guion


def _nueva(codigo, tipo="leer", nombre="mia"):
    return ("crear_herramienta", {"nombre": nombre, "descripcion": "hace algo", "tipo": tipo, "codigo": codigo})


@pytest.mark.parametrize("frase", ["hola", "revisa mis drivers", "por qué va lenta mi pc", "haz un test de stream",
                                   "escribe un poema"])
def test_todo_mensaje_llega_a_ollama(luna, monkeypatch, frase):
    monkeypatch.setattr(cadena, "respuesta_directa", lambda *a: pytest.fail("contestó el código, no Ollama"))
    visto = luna("Soy Luna.")
    assert cadena.atender(frase, CFG, lambda *a: False)["respuesta"] == "Soy Luna."
    assert visto[0][-1] == {"role": "user", "content": frase}


def test_el_chat_tambien_es_ollama_y_lleva_la_conversacion(luna):
    visto = luna("Bien, ¿y tú?")
    h = {"mensajes": [{"de": "Luna", "texto": "Hola"}, {"de": "Tú", "texto": "haz un test de stream"}]}
    assert chat_agentes.responder_luna(CFG, h, "haz un test de stream") == ("Bien, ¿y tú?", None)
    assert [m["content"] for m in visto[0][1:]] == ["Hola", "haz un test de stream"]


def test_consola_solo_comandos_fijos_no_van_a_ollama():
    assert consola._argumentos("va lenta la compu") == ["chat", "va lenta la compu"]
    assert consola._argumentos("sensores") == ["sensores"]
    assert consola._argumentos("1") == ["diagnostica", "mi", "pc"]


def test_ollama_apagado_se_dice(monkeypatch, luna):
    monkeypatch.setattr(cerebro, "pensar", lambda *a: (_ for _ in ()).throw(nucleo.urllib.error.URLError("rechazada")))
    r = cadena.atender("hola", CFG, lambda *a: False)
    assert not r["aprobado"] and "Ollama no contesta" in r["respuesta"]


def test_un_pedido_no_se_contesta_como_platica(luna, monkeypatch):
    """2026-12-22: «el menu se quedo pegado» terminaba en consejos, sin hacer nada."""
    monkeypatch.setattr(cerebro, "_segunda_mirada", lambda *a: ("escritorio", "arreglar el menú"))
    monkeypatch.setattr(cerebro, "_sistema_grande", lambda area, pedido, *a: cerebro._r(f"hecho en {area}"))
    visto = luna("Prueba a reiniciar.", ("pedir_sistema", {"area": "escritorio", "pedido": "arreglar el menú"}))
    assert cerebro.atender("el menu se quedo pegado", CFG, lambda *a: False)["respuesta"] == "hecho en escritorio"
    assert "pedir_sistema con area=escritorio" in visto[1][-1]["content"]
    visto = luna("Prueba a reiniciar.", "No puedo.")  # se le insiste una sola vez
    assert cerebro.atender("el menu se quedo pegado", CFG, lambda *a: False)["respuesta"] == "No puedo."


def test_la_segunda_mirada_no_estorba_si_falla(monkeypatch):
    monkeypatch.setattr(cerebro, "_opciones", lambda cfg: {})
    monkeypatch.setattr(nucleo, "chat_json", lambda *a, **k: (_ for _ in ()).throw(ValueError("x")))
    assert cerebro._empujon(CFG, "hola", "Hola") == []


def test_una_funcion_mal_escrita_se_reintenta(monkeypatch):
    """2026-12-22: Ollama contestaba HTTP 500 («expected element type <function> but have <parameter>») y Luna se caía."""
    mal = nucleo.ErrorOllama(500, "/api/chat", '{"error":"expected element type <function> but have <parameter>"}')
    vistas, cola = [], [mal, {"message": {"content": "hola"}}]

    def ollama(cfg, ruta, datos, timeout=0):
        vistas.append(datos["options"])
        r = cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(nucleo, "_ollama", ollama)
    assert cerebro.pensar(CFG, [], [], {"temperature": 0})["content"] == "hola"
    assert vistas[0] == {"temperature": 0} and vistas[1]["seed"] == 1 and vistas[1]["temperature"] > 0
    cola[:] = [mal] * 3
    with pytest.raises(nucleo.ErrorOllama):  # no insiste para siempre
        cerebro.pensar(CFG, [], [], {})
    cola[:] = [nucleo.ErrorOllama(500, "/api/chat", "cuda error"), {"message": {"content": "no"}}]
    with pytest.raises(nucleo.ErrorOllama):  # otra falla no se esconde
        cerebro.pensar(CFG, [], [], {})


@solo_windows
def test_crea_corrige_guarda_y_reusa(luna):
    visto = luna(_nueva("Remove-Item C:\\x"), _nueva("'Nucleos: ' + (40 + 2)"), "Tienes 42 núcleos.")
    r = cerebro.atender("¿núcleos?", CFG, lambda *a: pytest.fail("leer no pregunta"))
    assert r["respuesta"].startswith("Tienes 42 núcleos.")
    assert "Remove-Item no está permitido" in visto[1][-1]["content"] and "Nucleos: 42" in visto[2][-1]["content"]
    visto = luna(("usar_herramienta", {"nombre": "mia"}), "Son 42.")
    cerebro.atender("¿y ahora?", CFG, lambda *a: False)
    assert "mia (leer)" in visto[-1][0]["content"]


@solo_windows
def test_cifra_inventada_trae_lo_medido(luna):
    luna(_nueva("'RAM: 16 GB'"), "Tienes 512 GB de RAM.")
    assert "Lo que medí:\nRAM: 16 GB" in cerebro.atender("ram", CFG, lambda *a: False)["respuesta"]


@solo_windows
def test_cambiar_pide_permiso_y_el_si_aplica_ese_codigo(luna, monkeypatch):
    codigo = f"Set-ItemProperty -Path '{REG}' -Name 'A' -Value 1"
    hechos = []
    monkeypatch.setattr(taller, "leer_antes", lambda o: [{"tipo": "registro", "ruta": REG, "nombre": "A", "existia": True}])
    monkeypatch.setattr(taller, "cambiar", lambda h: hechos.append(h["codigo"]) or (True, "Hecho."))
    luna(_nueva(codigo, "cambiar"))
    h = {"mensajes": []}
    texto, h["pendiente"] = chat_agentes.responder_luna(CFG, h, "cambia A")
    assert not hechos and "¿Lo hago?" in texto and "LunaPrueba" in texto  # se ve el código
    assert chat_agentes.responder_luna(CFG, h, "sí") == ("Hecho.", None) and hechos == [codigo]
    taller.guardar("mia", "otra", "cambiar", codigo.replace("1", "2"))  # cambió después de mostrarla
    chat_agentes.responder_luna(CFG, h, "sí")
    assert hechos == [codigo]


def test_sistema_grande_lo_decide_ollama(luna, monkeypatch):
    pedidos = []
    from luna import tareas
    monkeypatch.setattr(tareas, "elegir", lambda *a: ("barra_y_ajustes", {}))
    monkeypatch.setattr(cadena, "con_limpieza", lambda p, c, conf, d: pedidos.append((d, p)) or
                        {"respuesta": "ok", "aprobado": True})
    luna(("pedir_sistema", {"area": "escritorio", "pedido": "barra transparente"}))
    r = cerebro.atender("ponla transparente", CFG, lambda *a: False)
    assert pedidos == [("diseno", "ponla transparente")] and r["plan"]["area"] == "escritorio"


BUENOS = [
    "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 5 Name, @{n='MB';e={[math]::Round($_.WorkingSet64/1MB)}}",
    "gps | % { $_.Name.ToUpper() }",
    "nvidia-smi --query-gpu=temperature.gpu --format=csv",
    "$x = Get-CimInstance Win32_OperatingSystem; \"RAM: $($x.FreePhysicalMemory)\"",
    "Get-CimInstance Win32_LogicalDisk -Filter \"DriveType=3\" | ForEach-Object { '{0} {1}' -f $_.DeviceID, $_.Size }",
]
MALOS = [
    "Remove-Item C:\\x -Recurse", "Get-Process | ForEach-Object Kill", "(Get-Process x).Kill()", "iex 'dir'", "& $x",
    ". C:\\x.ps1", "Start-Process calc", "calc.exe", "[IO.File]::Delete('C:\\x')", "Get-Date > C:\\x.txt",
    "Get-Content C:\\secreto.txt", "(Get-Process x).PriorityClass = 'High'", "$env:API_KEY", "Get-ChildItem Env:",
    "Invoke-WebRequest http://x", "Set-Service -Name Spooler -StartupType Disabled", "function f { }; f",
    "Get-Process -ComputerName otra", "Get-ChildItem '\\\\servidor\\c'", "Test-Connection $dato",
    "nvidia-smi -pl 100", "New-Object Net.WebClient", "[scriptblock]::Create('x').Invoke()", "$p=@{}; Get-Process @p",
    "Get-Process | % -MemberName Kill", "$m='Kill'; (Get-Process x).$m()", "if (",
]


@solo_windows
def test_revision_de_solo_lectura():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as p:
        assert [(c, e) for c, (e, _) in zip(BUENOS, p.map(lambda c: taller.revisar(c, "leer"), BUENOS)) if e] == []
        assert [c for c, (e, _) in zip(MALOS, p.map(lambda c: taller.revisar(c, "leer"), MALOS)) if not e] == []


@solo_windows
def test_revision_de_cambios():
    malos = ["Set-ItemProperty -Path $r -Name A -Value 1", "Get-Process",
             r"Set-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender' -Name A -Value 1",
             r"New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name A -Value x",
             r"Set-ItemProperty -Path 'C:\x' -Name A -Value 1", "Stop-Service -Name WinDefend",
             "Stop-Service -Name $s", "powercfg /delete 381b4222-f694-41f0-9685-ff5bb260df2e",
             f"Set-ItemProperty -Path '{REG}' -Name A -Value 1; Remove-Item C:\\x"]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as p:
        assert [c for c, (e, _) in zip(malos, p.map(lambda c: taller.revisar(c, "cambiar"), malos)) if not e] == []
    error, objetivos = taller.revisar(f"Set-ItemProperty -Path '{REG}' -Name 'A' -Value 1; Stop-Service Spooler", "cambiar")
    assert error is None and [o["tipo"] for o in objetivos] == ["registro", "servicio"]


@solo_windows
def test_cambio_real_en_clave_de_prueba_y_deshacer(tmp_path, monkeypatch):
    import winreg
    monkeypatch.setattr(taller, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(taller.sistema, "bitacora", lambda *a, **k: None)
    clave = r"Software\LunaPruebaTaller"

    def leer(nombre):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            try:
                return winreg.QueryValueEx(k, nombre)[0]
            except FileNotFoundError:
                return None
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, clave) as k:
        winreg.SetValueEx(k, "A", 0, winreg.REG_DWORD, 7)
    try:
        codigo = "; ".join(f"Set-ItemProperty -Path 'HKCU:\\{clave}' -Name '{n}' -Value 1" for n in "AB")
        ok, texto = taller.cambiar({"nombre": "x", "descripcion": "prueba", "codigo": codigo})
        assert ok and (leer("A"), leer("B")) == (1, 1), texto
        assert "Regresé" in taller.deshacer() and (leer("A"), leer("B")) == (7, None)
        assert "No hay cambios" in taller.deshacer()
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, clave)


def test_ollama_apagado_se_enciende_al_pedir_y_descansa(monkeypatch, tmp_path):
    from luna import ollama_vida, vigia
    import io
    cfg = {"ollama_url": "http://127.0.0.1:1", "cerebro": {"ollama_solo_al_pedir": True}}
    vivo, encendidos = [], []

    def urlopen(req, timeout):
        if not vivo:
            raise nucleo.urllib.error.URLError(ConnectionRefusedError())
        return io.BytesIO(b'{"message": {"content": "hola"}}')
    monkeypatch.setattr(nucleo.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ollama_vida, "encender", lambda c: encendidos.append(1) or vivo.append(1) or True)
    with pytest.raises(nucleo.urllib.error.URLError):  # preguntar qué hay cargado no lo despierta
        nucleo._ollama(cfg, "/api/ps")
    assert nucleo._ollama(cfg, "/api/chat", {})["message"]["content"] == "hola" and encendidos == [1]

    class P:
        def children(self, recursive): return []
        def terminate(self): apagados.append(1)
    apagados = []
    monkeypatch.setattr(ollama_vida, "_archivo", lambda: tmp_path / "o.json")
    monkeypatch.setattr(ollama_vida, "_el_de_luna", lambda: P())
    monkeypatch.setattr(ollama_vida, "_quieto", {"desde": None, "visto": -999})
    monkeypatch.setattr(nucleo, "_ollama", lambda *a, **k: {"models": []})
    assert not ollama_vida.descansar(cfg, ahora=1000) and not ollama_vida.descansar(cfg, ahora=1300)
    assert ollama_vida.descansar(cfg, ahora=1700) and apagados == [1]
    monkeypatch.setattr(ollama_vida, "_el_de_luna", lambda: None)  # el que abrió el usuario no se toca
    assert not ollama_vida.descansar(cfg, ahora=9000) and apagados == [1]
    monkeypatch.setattr(vigia, "_ollama_visto", {"t": -999.0, "aviso": "", "aviso_t": 0.0})
    vigia.cuidar_ollama(cfg, lambda t: pytest.fail("apagado no es una falla"))


def test_registros_y_vigia_creada_por_luna(luna, monkeypatch):
    from luna import registros_ia
    monkeypatch.setitem(registros_ia.REGISTROS, "salud", ("x", lambda cfg, b: "2 pantallazos"))
    visto = luna(("leer_registros", {"cual": "salud"}), "Hubo 2 pantallazos.")
    assert cerebro.atender("¿fallas?", CFG, lambda *a: False)["respuesta"] == "Hubo 2 pantallazos."
    assert visto[1][-1]["content"] == "2 pantallazos"
    taller.guardar("temp", "temperatura", "leer", "x")
    monkeypatch.setattr(taller, "correr", lambda c: (True, "GPU 1: 91 C"))
    monkeypatch.setattr(taller, "revisar", lambda c, t: (None, []))
    assert "ERROR" in taller.crear_vigia("nada", "mayor", "80", "m", 10)
    assert "Vigía creada" in taller.crear_vigia("temp", "mayor", "80", "GPU caliente", 10)
    avisos = []
    for t in (10000, 10060, 10700):  # avisa una vez; no repite dentro de la hora
        taller.revisar_vigias(avisos.append, lambda t: None, ahora=t)
    assert len(avisos) == 1 and "GPU caliente" in avisos[0]
    taller.borrar("temp")
    assert taller.vigias() == []


@solo_windows
def test_ajuste_inventado_y_autocritica(luna, monkeypatch):
    inventada = _nueva(f"Set-ItemProperty -Path '{REG}' -Name 'Inventado' -Value 1", "cambiar")
    visto = luna(inventada, "No encontré ese ajuste.")
    r = cerebro.atender("quita la transparencia", CFG, lambda *a: pytest.fail("no debe proponer algo inventado"))
    assert "no existe en este Windows" in visto[1][-1]["content"] and "plan" not in r
    criticas = ["Size es el total, no lo libre"]
    monkeypatch.setattr(cerebro, "_segunda_vista", lambda *a: criticas.pop() if criticas else None)
    visto = luna(_nueva("'Libre: 9'", nombre="mal"), _nueva("'Libre: 5'", nombre="bien"), "Quedan 5.")
    cerebro.atender("libre", CFG, lambda *a: False)
    assert "bien" in taller.guardadas() and "mal" not in taller.guardadas()


def test_configuracion_unica_la_decide_ollama_y_el_codigo_pone_limites(luna, monkeypatch):
    from luna import equipo_ia
    monkeypatch.setattr(equipo_ia, "capacidad", lambda cfg: ("8 GB", {"chico": 5.0, "grande": 40.0, "m": 6.2}, 8.0))
    vistos = []

    def decide(cfg, modelo, mensajes, esquema, **k):
        vistos.append(esquema.model_json_schema()["properties"]["modelo"]["enum"])
        return esquema(modelo="m", encendida="siempre", minutos_despierta=20, num_ctx=8192, en_juego="esperar", motivo="x" * 50)
    monkeypatch.setattr(nucleo, "chat_json", decide)
    assert "encendida siempre" in equipo_ia.configurar(CFG)
    a = equipo_ia.ajustes(CFG)
    assert vistos == [["chico", "m"]] and a["num_ctx"] == equipo_ia.CTX_MINIMO and a["ollama_solo_al_pedir"] is False
    assert a["minutos_despierta"] == 20 and "encendida" not in CFG["cerebro"]


@pytest.mark.parametrize("texto, bien", [
    ("Disco C: 120 GB libres\nDisco E: 500,2 GB libres", True), ("C: libre 128.8 GB", True),
    ("Disco C: 476.9 GB libres", False),  # el tamaño total como si fuera lo libre (2026-12-21)
    ("ADATA SU630: espacio libre del disco 894.25 GB", False),
    ("La GPU está a 41 °C y usa 7142 MB de VRAM de 8188 MB", True),
    ("La GPU está a 39 °C y está usando **8188 MB** de VRAM (de un total de 7142 MB)", False),  # volteadas
    ("La tarjeta está a 75 grados", False), ("RAM total: 16 GB", True), ("RAM total: 32 GB", False),
])
def test_datos_reales_contra_otra_medicion(texto, bien):
    malas, buenas = verdad.comprobar(texto, gpu=lambda: [40.0, 7142.0, 8188.0],
                                     discos=lambda: {"C": (120.0, 476.9), "E": (500.0, 931.5)},
                                     ram=lambda: type("R", (), {"total": 15.9 * 2**30}))
    assert (not malas and bool(buenas)) is bien, (malas, buenas)


def test_respuesta_falsa_se_corrige_o_se_reemplaza(luna, monkeypatch):
    from luna import registros_ia
    monkeypatch.setitem(registros_ia.REGISTROS, "consumo", ("x", lambda cfg, b: "GPU 40 C"))
    monkeypatch.setattr(verdad, "comprobar", lambda t: ([], ["GPU a 40 °C"]) if "40" in t else (["GPU a 40 °C"], []))
    luna(("leer_registros", {"cual": "consumo"}), "Está a 75.", "Está a 40.")
    assert "Está a 40." in (r := cerebro.atender("temp", CFG, lambda *a: False)["respuesta"]) and "✓" in r
    luna(("leer_registros", {"cual": "consumo"}), "Está a 75.", "Está a 76.")
    r = cerebro.atender("temp", CFG, lambda *a: False)["respuesta"]
    assert "75" not in r and "76" not in r and "GPU a 40 °C" in r


PY_BUENOS = [
    "g = gpu()\nprint(f\"GPU: {g.get('temperatura_c')} C\")",
    "import psutil\nfor p in psutil.process_iter(['name']):\n    print(p.info['name'])\n    break",
    "for d in discos():\n    print(d['letra'], d['libre_gb'], 'GB libres')",
    "from datetime import datetime\nimport psutil\nprint('Horas:', (datetime.now() - datetime.fromtimestamp(psutil.boot_time())).total_seconds() / 3600)",
]
PY_MALOS = [
    "import os\nprint(1)", "print(open('C:/x').read())", "print(__import__('os'))", "import psutil\nprint(psutil.Process(4).kill())",
    "import psutil\nfor p in psutil.process_iter():\n    k = p.terminate\n    print(k())", "print(eval('1'))",
    "print(getattr(1, 'x'))", "print(().__class__)", "import subprocess\nprint(1)", "from psutil import Process\nprint(1)",
    "import psutil\nprint(psutil.subprocess)", "import json\nprint(json.codecs)", "gpu = 1\nprint(gpu)",
    "import psutil\nfor p in psutil.process_iter():\n    print(p.environ())", "import socket\nprint(1)",
    "import psutil\npsutil.cpu_count = 3\nprint(1)", "with 1:\n    print(1)", "print('{0.__class__}')", "print(",
]


def test_py_de_luna_solo_puede_leer():
    from luna import taller_py
    assert [(c, taller_py.revisar(c)) for c in PY_BUENOS if taller_py.revisar(c)] == []
    assert [c for c in PY_MALOS if not taller_py.revisar(c)] == []
    assert all(taller.es_python(c) for c in PY_BUENOS + PY_MALOS[:-1]) and not taller.es_python(BUENOS[0])
    assert taller.revisar(PY_BUENOS[0], "cambiar")[0]  # un Py nunca cambia la PC


@solo_windows
def test_py_corre_y_dice_el_error():
    assert taller.correr("import psutil\nprint('RAM', psutil.virtual_memory().percent > 0)") == (True, "RAM True")
    ok, texto = taller.correr("print('a')\nprint(1 / 0)")
    assert not ok and "línea 2: ZeroDivisionError" in texto


def test_lecciones_de_los_registros():
    from luna import aprender
    todas = aprender.lecciones()
    assert len(todas) > 150 and {d for _, d, _ in todas} >= {"escritorio", "obs", "pruebas", "optimizar"}
    assert ("arregla obs para el stream", "obs") in aprender.parecidas("arregla mi obs para stream", todas=todas)
    grupo = next(g for f, _, g in todas if f == "arregla obs para el stream")
    assert "arregla obs para el stream" not in aprender.texto("arregla obs para el stream", sin_grupo=grupo, todas=todas)


def test_errata_en_el_nombre_de_la_funcion(monkeypatch):
    monkeypatch.setattr(nucleo, "_ollama", lambda *a, **k: {"message": {"content": "", "tool_calls": [
        {"function": {"name": n, "arguments": {}}} for n in ("aotar", "borrar_disco")]}})
    m = cerebro.pensar(CFG, [], cerebro._herramientas({}), {})
    assert [x["function"]["name"] for x in m["tool_calls"]] == ["anotar", "borrar_disco"]


def test_un_cambio_cancelado_no_se_reusa(luna):
    taller.guardar("x", "cambia algo", "cambiar", "c")
    taller.guardar("y", "lee algo", "leer", "print(1)")
    assert set(taller.guardadas()) == {"x", "y"} and set(taller.reusables()) == {"y"}


def test_no_se_culpa_a_otro_por_la_gpu_que_usa_ella():
    from luna import registros_ia
    assert registros_ia.sin_lo_mio("GPU al 96 %\nLively: video a 60 FPS\nllama-server.exe 6 GB\nRAM 50 %") == "RAM 50 %"


def test_si_el_sistema_grande_falla_lo_intenta_ella(luna, monkeypatch):
    from luna import tareas
    monkeypatch.setattr(tareas, "elegir", lambda *a: ("barra_y_ajustes", {}))
    monkeypatch.setattr(cadena, "con_limpieza", lambda *a: {"respuesta": "Rechazado", "aprobado": False, "intentos": 3})
    visto = luna(("pedir_sistema", {"area": "escritorio", "pedido": "x"}), "No pude.")
    assert cerebro.atender("cambia x", CFG, lambda *a: False)["respuesta"] == "No pude."
    assert "no cambió nada: Rechazado" in visto[1][-1]["content"]


def test_la_vigia_no_apaga_ollama_mientras_luna_piensa(monkeypatch, tmp_path):
    """2026-12-29: cargando el modelo, /api/ps sale vacío; la vigía lo apagó a media respuesta."""
    import io
    import os
    import time
    from luna import ollama_vida
    monkeypatch.setattr(ollama_vida, "_archivo", lambda: tmp_path / "o.json")
    monkeypatch.setattr(nucleo.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(b'{"models": []}'))
    cfg = {"ollama_url": "http://127.0.0.1:1"}
    nucleo._ollama(cfg, "/api/ps")
    assert not ollama_vida.recien_usado()  # preguntar qué hay cargado no cuenta
    nucleo._ollama(cfg, "/api/chat", {})
    assert ollama_vida.recien_usado()

    class P:
        def children(self, recursive): return []
        def terminate(self): apagados.append(1)
    apagados = []
    monkeypatch.setattr(ollama_vida, "_el_de_luna", lambda: P())
    monkeypatch.setattr(ollama_vida, "_quieto", {"desde": 0, "visto": -999})
    assert not ollama_vida.descansar(cfg, ahora=5000) and not apagados
    viejo = time.time() - ollama_vida.DESCANSO_S - 5
    os.utime(ollama_vida._uso(), (viejo, viejo))
    ollama_vida.descansar(cfg, ahora=5100)
    assert ollama_vida.descansar(cfg, ahora=5800) and apagados == [1]


@pytest.mark.parametrize("cargado, pide, queda", [
    ([], 4096, 8192), ([{"name": "m-codigo", "size_vram": 5, "context_length": 8192}], 2048, 8192),
    ([{"name": "otro", "size_vram": 5, "context_length": 16384}], 2048, 8192),
    ([{"name": "m", "size_vram": 5, "context_length": 8192}], 16384, 16384)])
def test_no_recarga_el_modelo_por_pedir_otro_espacio(monkeypatch, cargado, pide, queda):
    # 2026-12-30: cada cambio de num_ctx volvía a cargar el modelo entero (~20 s); una respuesta tardó 87 s.
    from luna import equipo_ia
    monkeypatch.setattr(equipo_ia, "ajustes", lambda cfg: {"modelo": "m", "num_ctx": 8192})
    monkeypatch.setattr(nucleo, "_llamar", lambda *a: {"models": cargado})
    datos = {"model": "m", "options": {"num_ctx": pide}}
    assert nucleo._sin_recargar({}, datos)["options"]["num_ctx"] == queda and datos["options"]["num_ctx"] == pide
    en_cpu = {"model": "m", "options": {"num_ctx": pide, "num_gpu": 0}}
    assert nucleo._sin_recargar({}, en_cpu) is en_cpu


def test_una_tarea_de_fondo_no_le_quita_minutos_despierta(monkeypatch):
    from datetime import datetime, timedelta
    fin = (datetime.now().astimezone() + timedelta(minutes=8, seconds=30)).isoformat(timespec="microseconds")
    fin = fin[:26] + "1" + fin[26:]  # Ollama da 7 decimales
    monkeypatch.setattr(nucleo, "_llamar", lambda *a: {"models": [{"name": "m", "context_length": 8192, "expires_at": fin}]})
    pide = lambda k: nucleo._sin_recargar({}, {"model": "m", "keep_alive": k, "options": {"num_ctx": 2048}})["keep_alive"]  # noqa: E731
    assert pide("1m") == "8m" and pide(0) == 0 and pide("10m") == "10m"
