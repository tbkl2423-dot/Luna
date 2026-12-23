"""Ventiladores según lo que haces (2026-12-16, usuario: "la velocidad de los ventiladores que la determine luna ya que
tiene perfiles de juegos y de que se esta haciendo"; eligió manejar TODOS: placa y tarjeta de video).

Cómo:
  - FanControl (E:\\Luna\\Programas\\FanControl, firmado por Rémi Mercier) con el driver PawnIO maneja los ventiladores de la placa
    MSI (chip NCT6687D: CPU Fan, System Fan #1) y los de la RTX 4060 Ti (NvAPI). Corre como administrador.
  - Luna genera 3 configuraciones a partir de la calibrada por el usuario (userConfig.json): Luna_Silencio,
    Luna_Normal y Luna_Juego. Todas son curvas por TEMPERATURA (si algo se calienta, suben aunque sea Silencio) y
    todas llegan a 100 % antes de la temperatura crítica.
  - Cambiar de perfil es `FanControl.exe -c <config>` sobre la instancia abierta. Como FanControl pide administrador,
    Luna lo hace con tareas programadas "con los privilegios más altos" (se crean UNA vez, con un aviso de
    administrador) y luego solo las ejecuta (`schtasks /run`), sin avisos.
  - Qué perfil: juego/stream o trabajo fuerte → Juego; plan Economizador (PC sin uso) → Silencio; si no → Normal
    (panel_luna.tick, cada vuelta de la vigía).
"""
import copy
import json
import os
import re
import subprocess
import time
from pathlib import Path
from . import rutas

CARPETA = rutas.PROGRAMAS / "FanControl"
EXE = CARPETA / "FanControl.exe"
CONFIGS = CARPETA / "Configurations"
BASE = CONFIGS / "userConfig.json"
PERFILES = ("silencio", "normal", "juego")
NOMBRES = {"silencio": "Silencio", "normal": "Normal", "juego": "Juego"}
TAREA = "Luna Ventiladores {}"
CARPETA_TAREAS = "\\MiSistema\\"

SENSOR_CPU = "/amdcpu/0/temperature/2"  # "Core (Tctl/Tdie)" del Ryzen 7 5800X (visto en el CSV de LibreHardwareMonitor)
SENSOR_GPU = "NVApiWrapper/0-AD106-A/sensor/0"  # temperatura de la RTX 4060 Ti

# (°C, %) por perfil. El 5800X anda en ~40-50 °C sin hacer nada y ~70-80 °C jugando (máx. 90). La RTX apaga sus
# ventiladores en frío (0 %), como de fábrica, salvo en Juego. El ventilador del gabinete nunca baja de ~30 % (se
# detiene abajo de 26 %).
CURVAS = {
    "silencio": {
        "cpu": [(50, 25), (65, 35), (75, 55), (82, 80), (88, 100)],
        "gpu": [(50, 0), (60, 30), (70, 45), (78, 65), (84, 100)],
        "gabinete": ("cpu", [(50, 30), (65, 40), (75, 60), (85, 100)]),
    },
    "normal": {
        "cpu": [(45, 30), (60, 40), (70, 55), (78, 75), (85, 100)],
        "gpu": [(50, 0), (55, 30), (65, 40), (75, 60), (82, 100)],
        "gabinete": ("cpu", [(45, 35), (60, 45), (72, 65), (82, 100)]),
    },
    "juego": {
        "cpu": [(40, 40), (55, 50), (65, 65), (75, 85), (82, 100)],
        "gpu": [(40, 30), (55, 40), (65, 55), (72, 75), (80, 100)],
        "gabinete": ("gpu", [(40, 45), (55, 55), (65, 70), (75, 90), (80, 100)]),  # jugando el calor viene de la GPU
    },
}
# Qué curva usa cada ventilador (por su identificador en FanControl).
ASIGNACION = {
    "/lpc/nct6687d/control/0": "cpu",  # CPU Fan
    "/lpc/nct6687d/control/2": "gabinete",  # System Fan #1
    "NVApiWrapper/0-AD106-A/control/0": "gpu",
    "NVApiWrapper/0-AD106-A/control/1": "gpu",
}


DETECCION = CONFIGS / "luna_deteccion.json"
BOMBA = ("pump", "aio", "w_pump", "bomba")  # la bomba de un enfriamiento líquido NUNCA se toca
PISO_AUTO = 30  # en una PC que Luna no conoce, nada de ventiladores de placa abajo de 30 % (algunos se detienen)
SENSORES_CPU = ("Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)", "Core Max", "Core Average")


def ruta(perfil):
    return CONFIGS / f"Luna_{NOMBRES[perfil]}.json"


# ---------------------------------------------------------------- otra PC: Luna detecta sola (2026-12-20)
# Usuario: "la app de ventiladores Luna la debe configurar también". Antes, en otra PC había que hacer a mano la
# configuración asistida de FanControl; ahora Luna lee qué ventiladores hay con LibreHardwareMonitor (nombre, RPM)
# y arma los perfiles con los que de verdad giran.
def _fc_id(lhm_id):
    """LibreHardwareMonitor nuevo pone el número de chip (/lpc/nct6687d/0/fan/0); FanControl no (/lpc/nct6687d/fan/0)."""
    return re.sub(r"^(/lpc/[^/]+)/\d+/", r"\1/", lhm_id)


def leer_lhm(carpeta, vigencia_s=120):
    """{identificador: (nombre, valor)} de la última línea del CSV de LibreHardwareMonitor; {} si no hay uno reciente."""
    logs = sorted(Path(carpeta).glob("**/LibreHardwareMonitorLog-*.csv"), key=lambda f: f.stat().st_mtime)
    if not logs or time.time() - logs[-1].stat().st_mtime > vigencia_s:
        return {}
    with open(logs[-1], "rb") as f:
        ids = f.readline().decode("utf-8", "replace").strip().split(",")
        nombres = f.readline().decode("utf-8", "replace").strip().split(",")
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 16384))
        ultima = f.read().decode("utf-8", "replace").strip().splitlines()[-1].split(",")
    limpiar = lambda x: x.strip().strip('"')  # noqa: E731
    r = {}
    for i, ident in enumerate(ids):
        try:
            valor = float(limpiar(ultima[i]))
        except (ValueError, IndexError):
            valor = None
        r[limpiar(ident)] = (limpiar(nombres[i]) if i < len(nombres) else "", valor)
    return r


def detectar(datos, lhm):
    """Qué ventilador lleva qué curva, y de qué sensores. datos = userConfig.json de FanControl."""
    controles = [c["Identifier"] for c in datos["FanControl"]["Controls"]]
    por_fc = {_fc_id(k): v for k, v in lhm.items()}
    asignacion, saltados = {}, []
    for ident in controles:
        if "/control/" not in ident:
            continue
        if ident.startswith("NVApiWrapper/"):  # ventiladores de la tarjeta NVIDIA
            asignacion[ident] = "gpu"
            continue
        nombre = por_fc.get(ident, ("", None))[0]
        rpm = por_fc.get(ident.replace("/control/", "/fan/"), ("", None))[1]
        if any(b in nombre.lower() for b in BOMBA):
            saltados.append(f"{nombre} (bomba: no se toca)")
        elif not rpm:
            saltados.append(f"{nombre or ident} (no gira: no hay ventilador conectado)")
        else:
            asignacion[ident] = "cpu" if "cpu" in nombre.lower() else "gabinete"
    cpu = None
    for buscado in SENSORES_CPU:
        cpu = next((k for k, (n, _) in lhm.items() if n == buscado and re.match(r"^/(amd|intel)cpu/", k)), None)
        if cpu:
            break
    cpu = cpu or next((_fc_id(k) for k, (n, _) in lhm.items() if "/temperature/" in k and n == "CPU"), None)
    if not cpu:
        raise RuntimeError("no encontré el sensor de temperatura del procesador (¿LibreHardwareMonitor corre?)")
    nv = next((i.split("/control/")[0] for i in asignacion if i.startswith("NVApiWrapper/")), None)
    if not asignacion:
        raise RuntimeError("no encontré ventiladores que Luna pueda mover sin riesgo: " + "; ".join(saltados))
    return {"asignacion": asignacion, "sensor_cpu": cpu, "sensor_gpu": f"{nv}/sensor/0" if nv else cpu,
            "piso": PISO_AUTO, "saltados": saltados}


def _deteccion():
    if DETECCION.is_file():
        return json.loads(DETECCION.read_text(encoding="utf-8"))
    return {"asignacion": ASIGNACION, "sensor_cpu": SENSOR_CPU, "sensor_gpu": SENSOR_GPU, "piso": 0}


def _lhm_corriendo(carpeta, espera_s=60):
    """Que LibreHardwareMonitor esté escribiendo su CSV (lo arranca si hace falta)."""
    if leer_lhm(carpeta):
        return True
    exe = next(Path(carpeta).glob("**/LibreHardwareMonitor.exe"), None)
    if exe:
        subprocess.Popen([str(exe)], cwd=exe.parent, creationflags=0x08000000)
    fin = time.time() + espera_s
    while time.time() < fin:
        time.sleep(3)
        if leer_lhm(carpeta):
            return True
    return False


def pendiente():
    """¿Faltan los perfiles de Luna en esta PC?"""
    return not all(ruta(p).is_file() for p in PERFILES)


def perfil_puesto():
    """El perfil de Luna que FanControl dice tener cargado (su archivo CACHE), o None."""
    try:
        actual = json.loads((CONFIGS / "CACHE").read_text(encoding="utf-8-sig")).get("CurrentConfigFileName")
    except (OSError, ValueError, AttributeError):
        return None
    return next((p for p in PERFILES if ruta(p).name == actual), None)


def configurar(carpeta_lhm=None, espera_s=90, abrir=True):
    """Deja los perfiles de Luna listos en ESTA PC. Si FanControl nunca se abrió aquí, lo abre minimizado para que
    detecte el hardware y escriba su configuración. Devuelve un texto.
    abrir=False (la vigía): no abre nada ni espera; si todavía falta algo, lanza RuntimeError y se intenta luego."""
    if not EXE.is_file():
        raise FileNotFoundError(f"Falta {EXE}")
    if not abrir and not BASE.is_file():
        raise RuntimeError("FanControl todavía no guarda su configuración: termina su asistente de inicio")
    if not BASE.is_file():
        subprocess.Popen([str(EXE), "-m"], cwd=CARPETA, creationflags=0x08000000)
        fin = time.time() + espera_s
        while not BASE.is_file() and time.time() < fin:
            time.sleep(3)
        if not BASE.is_file():  # al salir guarda su configuración
            subprocess.run([str(EXE), "-e"], cwd=CARPETA, timeout=60, creationflags=0x08000000)
            fin = time.time() + 30
            while not BASE.is_file() and time.time() < fin:
                time.sleep(2)
        if not BASE.is_file():
            from .apps_luna import final_registro  # causa sin confirmar: que el error traiga lo que dijo FanControl
            # 2026-12-22 (otra PC): la guarda hasta que alguien termina su asistente. La vigía lo completa entonces.
            raise RuntimeError(f"FanControl no escribió su configuración ({BASE}): termina su asistente y Luna pone "
                               f"sus perfiles sola. Su registro: {final_registro(CARPETA / 'log.txt')}")
    datos = json.loads(BASE.read_text(encoding="utf-8"))
    controles = {c["Identifier"] for c in datos["FanControl"]["Controls"]}
    if set(ASIGNACION) <= controles and not DETECCION.is_file():
        generar()
        return "perfiles calibrados de esta PC"
    if carpeta_lhm is None:
        from . import nucleo
        carpeta_lhm = os.path.expandvars(nucleo.cargar_config()["windows"]["programas"]["librehardwaremonitor"]["carpeta"])
    if not (_lhm_corriendo(carpeta_lhm) if abrir else leer_lhm(carpeta_lhm)):
        raise RuntimeError("LibreHardwareMonitor no da lecturas: sin eso no sé qué ventiladores giran")
    det = detectar(datos, leer_lhm(carpeta_lhm))
    DETECCION.write_text(json.dumps(det, ensure_ascii=False, indent=1), encoding="utf-8")
    generar()
    cuenta = {k: sum(1 for v in det["asignacion"].values() if v == k) for k in ("cpu", "gabinete", "gpu")}
    return (f"detecté {cuenta['cpu']} de CPU, {cuenta['gabinete']} de gabinete y {cuenta['gpu']} de la tarjeta"
            + (f"; no toco: {', '.join(det['saltados'][:4])}" if det["saltados"] else ""))


def _curva(nombre, sensor, puntos, lento=False):
    return {
        "Name": nombre, "IsHidden": False, "CommandMode": 0,
        "SelectedTempSource": {"Identifier": sensor},
        "Points": [f"{t},{p}" for t, p in puntos],
        "MinimumTemperature": 20, "MaximumTemperature": 120, "MaximumCommand": 100,
        "HysteresisConfig": {"ResponseTimeUp": 1, "ResponseTimeDown": 4 if lento else 2,
                             "HysteresisValueUp": 2, "HysteresisValueDown": 3 if lento else 2,
                             "IgnoreHysteresisAtLimits": True},
    }


def validar_curvas(curvas=CURVAS):
    """Seguridad: puntos en orden, % entre 0 y 100, y cada curva llega a 100 % a 90 °C o menos."""
    for perfil, c in curvas.items():
        for nombre, v in c.items():
            puntos = v[1] if isinstance(v, tuple) else v
            temps = [t for t, _ in puntos]
            if temps != sorted(temps) or any(not 0 <= p <= 100 for _, p in puntos):
                raise ValueError(f"Curva {perfil}/{nombre} mal formada.")
            if puntos[-1][1] != 100 or puntos[-1][0] > 90:
                raise ValueError(f"Curva {perfil}/{nombre} no llega a 100 % antes de 90 °C.")


def generar(base=None):
    """Escribe Luna_Silencio/Normal/Juego.json a partir de la configuración calibrada. Devuelve sus rutas."""
    validar_curvas()
    base = base or BASE
    det = _deteccion()
    asignacion, s_cpu, s_gpu, piso = det["asignacion"], det["sensor_cpu"], det["sensor_gpu"], det.get("piso", 0)
    datos = json.loads(Path(base).read_text(encoding="utf-8"))
    controles = {c["Identifier"]: c for c in datos["FanControl"]["Controls"]}
    faltan = [i for i in asignacion if i not in controles]
    if faltan:
        raise RuntimeError(f"FanControl no tiene estos ventiladores: {faltan}")
    subir = lambda puntos: [(t, max(p, piso)) for t, p in puntos]  # noqa: E731 - el piso no aplica a la tarjeta
    rutas = {}
    for perfil, c in CURVAS.items():
        nuevo = copy.deepcopy(datos)
        nombres = {"cpu": f"Luna CPU ({NOMBRES[perfil]})", "gpu": f"Luna GPU ({NOMBRES[perfil]})",
                   "gabinete": f"Luna Gabinete ({NOMBRES[perfil]})"}
        fuente_gab, puntos_gab = c["gabinete"]
        lento = perfil == "silencio"
        curvas = {
            "cpu": _curva(nombres["cpu"], s_cpu, subir(c["cpu"]), lento),
            "gpu": _curva(nombres["gpu"], s_gpu, c["gpu"], lento),
            "gabinete": _curva(nombres["gabinete"], s_cpu if fuente_gab == "cpu" else s_gpu, subir(puntos_gab), lento),
        }
        nuevo["FanControl"]["FanCurves"] = list(curvas.values())
        for control in nuevo["FanControl"]["Controls"]:
            cual = asignacion.get(control["Identifier"])
            if cual:
                control["Enable"] = True
                # FanControl V289 guarda la curva COMPLETA aquí (con solo el nombre no carga: log.txt
                # "Current JsonReader item is not an object: String. Path 'SelectedFanCurve'").
                control["SelectedFanCurve"] = copy.deepcopy(curvas[cual])
                control["ManualControl"] = False
        destino = ruta(perfil)
        destino.write_text(json.dumps(nuevo, ensure_ascii=False, indent=2), encoding="utf-8")
        rutas[perfil] = destino
    return rutas


def _xml_tarea(perfil):
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Luna: ventiladores en perfil {NOMBRES[perfil]} (FanControl).</Description></RegistrationInfo>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT2M</ExecutionTimeLimit><Enabled>true</Enabled></Settings>
  <Actions Context="Author"><Exec><Command>{EXE}</Command><Arguments>-c "{ruta(perfil)}"</Arguments>
    <WorkingDirectory>{CARPETA}</WorkingDirectory></Exec></Actions>
</Task>"""


def script_tareas(destino):
    """Un .ps1 que registra las 3 tareas (se corre UNA vez como administrador)."""
    lineas = []
    for p in PERFILES:
        xml = Path(destino).with_name(f"tarea_{p}.xml")
        xml.write_text(_xml_tarea(p), encoding="utf-16")
        lineas.append(f"Register-ScheduledTask -TaskPath '{CARPETA_TAREAS}' -TaskName '{TAREA.format(NOMBRES[p])}' "
                      f"-Xml (Get-Content -Raw -Encoding Unicode '{xml}') -Force | Out-Null")
    Path(destino).write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return destino


def cambiar(perfil):
    """Pone el perfil en FanControl (sin aviso de administrador: corre la tarea ya creada)."""
    if perfil not in PERFILES:
        raise ValueError(f"Perfil de ventiladores desconocido: {perfil}")
    if not ruta(perfil).is_file():
        configurar(abrir=False)  # generar() a secas usaba los ventiladores de la PC del autor (2026-12-22)
    r = subprocess.run(["schtasks", "/run", "/tn", CARPETA_TAREAS + TAREA.format(NOMBRES[perfil])],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"No pude cambiar los ventiladores a {NOMBRES[perfil]}: {r.stderr.strip() or r.stdout.strip()}")
    return f"Ventiladores en perfil {NOMBRES[perfil]}."


def decidir(lectura, perfil_norbanner, plan):
    """juego/stream o rendimiento máximo → juego; Economizador (PC sin uso) → silencio; si no → normal."""
    if lectura.get("juego") or lectura.get("stream") or perfil_norbanner == "max" or plan == "juego":
        return "juego"
    if plan == "ahorro":
        return "silencio"
    return "normal"
