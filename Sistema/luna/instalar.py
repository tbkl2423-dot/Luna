"""Dejar Luna funcionando en esta PC (2026-12-16, "la configuración que tenemos es la que quiero que tenga Luna en
las computadoras con todo y programas que Luna ocupa").

Lo corre E:\\Luna\\Instalar\\Instalar-Luna.ps1 (ya como administrador, después de preparar Python y el .venv).
Cada paso se puede repetir sin dañar nada: si ya está, lo deja igual. Lo que depende del hardware de cada PC
(calibrar los ventiladores, las zonas de las luces) no se puede copiar: se avisa al final.
"""
import subprocess
import sys

from . import rutas


def _paso(nombre, funcion, resultados):
    try:
        texto = funcion()
        resultados.append((nombre, True, texto or "listo"))
    except Exception as e:  # noqa: BLE001 - un paso que falla no detiene los demás
        resultados.append((nombre, False, f"{type(e).__name__}: {e}"))


def _servicio_existe(nombre):
    r = subprocess.run(["sc", "query", nombre], capture_output=True, text=True)
    return r.returncode == 0


def _pawnio():
    from .herramientas.sistema import como_admin
    if _servicio_existe("PawnIO"):
        return "PawnIO ya estaba instalado."
    setup = rutas.PROGRAMAS / "Instaladores" / "PawnIO_setup.exe"
    if not setup.is_file():
        raise FileNotFoundError(f"Falta {setup}")
    como_admin(f"Start-Process '{setup}' -ArgumentList '-install' -Wait")
    return "PawnIO instalado (driver para leer sensores y mover ventiladores)."


def _sensores(cfg):
    from .herramientas import programas
    exe = programas.exe(cfg, "librehardwaremonitor")
    if exe is None:
        raise FileNotFoundError("No encontré LibreHardwareMonitor en Programas.")
    if programas._tarea_lhm_existe():
        return "La tarea de LibreHardwareMonitor ya existía."
    programas._registrar_tarea_lhm(exe)
    return "LibreHardwareMonitor arranca al iniciar sesión (temperatura del procesador)."


def _ventiladores():
    from . import ventiladores
    from .herramientas.sistema import como_admin
    if not ventiladores.EXE.is_file():
        raise FileNotFoundError(f"Falta {ventiladores.EXE}")
    # FanControl al iniciar sesión, con permisos altos (los necesita para mover los ventiladores).
    como_admin(
        f"$a = New-ScheduledTaskAction -Execute '{ventiladores.EXE}' -WorkingDirectory '{ventiladores.CARPETA}'\n"
        "$t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME\n"
        "$p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest\n"
        "$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries\n"
        "Register-ScheduledTask -TaskPath '\\' -TaskName 'FanControl' -Action $a -Trigger $t -Principal $p "
        "-Settings $s -Force | Out-Null")
    try:
        ventiladores.generar()
    except (RuntimeError, OSError, KeyError) as e:
        return (f"FanControl arranca con Windows, pero los perfiles de Luna no se pudieron armar ({e}). En otra PC los "
                "ventiladores son distintos: abre FanControl, haz su configuración asistida, guarda, y pide a Luna "
                "'que luna maneje los ventiladores'.")
    script = ventiladores.script_tareas(rutas.PROGRAMAS / "FanControl" / "luna_tareas.ps1")
    como_admin(f"& '{script}'")
    return "FanControl arranca con Windows y Luna cambia sus perfiles Silencio / Normal / Juego."


def _norbanner(cfg):
    from . import asistente
    from .herramientas import norbanner_update
    norbanner_update.escribir_donde_luna()
    asistente.tablero_norbanner(cfg)
    return "Norbanner sabe dónde está Luna (panel Luna System, hábitos y temperaturas del tablero)."


def _qwen_code(cfg):
    """2026-12-16: Qwen Code (Programas\\QwenCode) investiga el código de Norbanner para Luna, sin Claude. Viaja en
    el disco; en otra PC hace falta Node.js y el modelo con contexto grande (en Modelos, si no, se recrea)."""
    import json
    import shutil
    import urllib.request
    ia = cfg.get("norbanner_ia", {})
    exe = rutas.PROGRAMAS / "QwenCode" / "qwen.cmd"
    if not exe.is_file():
        raise FileNotFoundError(f"Falta {exe} (npm install -g --prefix {exe.parent} @qwen-code/qwen-code)")
    if not shutil.which("node"):
        raise FileNotFoundError("Falta Node.js (winget install OpenJS.NodeJS.LTS): Qwen Code lo necesita.")
    modelo = ia.get("qwen_modelo", "qwen3.5:9b-codigo")
    url = cfg.get("ollama_url", "http://localhost:11434")
    with urllib.request.urlopen(url + "/api/tags", timeout=10) as r:
        hay = {m["name"] for m in json.load(r).get("models", [])}
    if modelo in hay:
        return f"Qwen Code listo con {modelo}."
    datos = json.dumps({"model": modelo, "from": "qwen3.5:9b", "stream": False,
                        "parameters": {"num_ctx": 32768, "temperature": 0.2}}).encode()
    pedido = urllib.request.Request(url + "/api/create", data=datos, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=1800) as r:
        r.read()
    return f"Qwen Code listo; creé {modelo} (qwen3.5:9b con 32k de contexto)."


def todo(cfg=None, avisar=print, tipo=None):
    """tipo = 'laptop' | 'escritorio' (equipo.py). En laptops el fabricante controla los ventiladores: FanControl
    no se instala ni se registra (2026-12-16, "si es laptop no descarga cosas de PC de escritorio")."""
    from . import automaticos, equipo, nucleo
    cfg = cfg or nucleo.cargar_config()
    tipo = tipo or equipo.leer()["tipo"]
    resultados = []
    _paso("Tareas de Luna (vigía, informe, salud de discos)", lambda: automaticos.instalar(cfg), resultados)
    _paso("Driver PawnIO", _pawnio, resultados)
    _paso("Sensores (LibreHardwareMonitor)", lambda: _sensores(cfg), resultados)
    if tipo == "escritorio":
        _paso("Ventiladores (FanControl)", _ventiladores, resultados)
    _paso("Norbanner", lambda: _norbanner(cfg), resultados)
    _paso("Qwen Code (Luna lee el código de Norbanner)", lambda: _qwen_code(cfg), resultados)
    avisar("\nInstalación de Luna en " + str(rutas.BASE) + ":")
    for nombre, ok, texto in resultados:
        avisar(f"  [{'ok' if ok else 'FALLÓ'}] {nombre}: {texto}")
    avisar("\nA mano (depende de cada PC):\n"
           "  - Norbanner: instálalo (norbanner.app) y luego pide a Luna 'actualiza norbanner' para ponerle los "
           "parches de Luna.\n"
           "  - Luces: abre Programas\\OpenRGB una vez, ajusta las zonas (Save and close) y pide 'efecto vivo en las "
           "luces'.\n"
           "  - Ventiladores en otra PC: configuración asistida de FanControl y guardar (ver arriba).")
    return all(ok for _, ok, _ in resultados)


if __name__ == "__main__":
    sys.exit(0 if todo() else 1)
