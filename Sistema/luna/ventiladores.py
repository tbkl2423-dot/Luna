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
import subprocess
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


def ruta(perfil):
    return CONFIGS / f"Luna_{NOMBRES[perfil]}.json"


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


def generar(base=BASE):
    """Escribe Luna_Silencio/Normal/Juego.json a partir de la configuración calibrada. Devuelve sus rutas."""
    validar_curvas()
    datos = json.loads(Path(base).read_text(encoding="utf-8"))
    controles = {c["Identifier"]: c for c in datos["FanControl"]["Controls"]}
    faltan = [i for i in ASIGNACION if i not in controles]
    if faltan:
        raise RuntimeError(f"FanControl no tiene estos ventiladores: {faltan}")
    rutas = {}
    for perfil, c in CURVAS.items():
        nuevo = copy.deepcopy(datos)
        nombres = {"cpu": f"Luna CPU ({NOMBRES[perfil]})", "gpu": f"Luna GPU ({NOMBRES[perfil]})",
                   "gabinete": f"Luna Gabinete ({NOMBRES[perfil]})"}
        fuente_gab, puntos_gab = c["gabinete"]
        lento = perfil == "silencio"
        curvas = {
            "cpu": _curva(nombres["cpu"], SENSOR_CPU, c["cpu"], lento),
            "gpu": _curva(nombres["gpu"], SENSOR_GPU, c["gpu"], lento),
            "gabinete": _curva(nombres["gabinete"], SENSOR_CPU if fuente_gab == "cpu" else SENSOR_GPU, puntos_gab, lento),
        }
        nuevo["FanControl"]["FanCurves"] = list(curvas.values())
        for control in nuevo["FanControl"]["Controls"]:
            cual = ASIGNACION.get(control["Identifier"])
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
        generar()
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
