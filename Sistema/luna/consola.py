"""Consola de Luna (`luna` sin argumentos): menú de los tres dominios y presentación de respuestas. Sin micrófono."""
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
_ANSI = {"reset": "\x1b[0m", "cyan": "\x1b[96m", "gold": "\x1b[93m", "green": "\x1b[92m", "muted": "\x1b[90m",
         "white": "\x1b[97m", "red": "\x1b[91m"}

MENU = [
    ("1", "DIAGNOSTICO", "Eventos, pantallazos, SMART, temperaturas", "diagnostica mi pc", "Solo lectura"),
    ("2", "SENSORES", "Uso de CPU/GPU/RAM y procesos", "sensores", "Solo lectura"),
    ("3", "DRIVERS", "Escaneo y riesgo de actualizar", "revisa mis drivers", "IA + verificador"),
    ("4", "OPTIMIZAR", "Inicio, servicios, procesos, limpieza", "optimizar", "Pide confirmacion"),
    ("5", "PERFILES", "Windows, Roblox, Fortnite, Minecraft", "perfil", "Ver o aplicar"),
    ("6", "OBS", "Medir la ultima sesion de stream/grabacion", "obs medir", "Solo lectura"),
    ("7", "DISENO", "Revisar el panel y el escritorio", "panel auditar", "Solo lectura"),
    ("8", "BITACORA", "Ultimos cambios y su valor anterior", "bitacora", "Solo lectura"),
]
ATAJOS = {n: comando for n, _, _, comando, _ in MENU}


def entrada(texto=""):
    """input() que no truena sin terminal (tarea programada, tubería, otro programa): ahí contesta "" = No.
    2026-12-20: toda pregunta s/N sin terminal daba "EOFError: EOF when reading a line" con traceback."""
    try:
        return input(texto)
    except EOFError:
        print(f"{texto}(sin terminal para contestar: tomo No)")
        return ""


def preguntar_sn(texto, defecto="n"):
    r = entrada(texto).strip().lstrip("\ufeff").lower()
    return defecto if not r else ("s" if r in ("s", "si", "sí") else "n")


def _color(clave, texto, activo=None):
    activo = sys.stdout.isatty() and "NO_COLOR" not in os.environ if activo is None else activo
    return f"{_ANSI[clave]}{texto}{_ANSI['reset']}" if activo else texto


def mostrar_menu():
    ancho = 74
    print()
    print(_color("cyan", "  +" + "=" * ancho + "+"))
    print(_color("cyan", "  |" + "L U N A   /   DIAGNOSTICAR - OPTIMIZAR - DISENAR".center(ancho) + "|"))
    print(_color("cyan", "  +" + "=" * ancho + "+"))
    print(_color("white", "  Elige [1-8], escribe una peticion o un comando.   ayuda: comandos   salir: 9"))
    print()
    for numero, titulo, detalle, _, tipo in MENU:
        print(_color("gold", f"  [{numero}] ") + _color("white", f"{titulo:<12}") + _color("muted", f"{detalle:<44}")
              + _color("green", tipo))
    print()
    print(_color("muted", "  Ejemplos:  por que va lenta  |  pon la barra de tareas transparente  |  configura obs"))
    print(_color("cyan", "  " + "-" * (ancho + 2)))


def _tabla(filas, ancho_max=76):
    if not filas:
        return []
    columnas = max(map(len, filas))
    filas = [list(f) + [""] * (columnas - len(f)) for f in filas]
    anchos = [min(ancho_max // columnas, max(len(str(f[c])) for f in filas)) for c in range(columnas)]
    lineas = ["  +" + "+".join("-" * (w + 2) for w in anchos) + "+"]
    for i, fila in enumerate(filas):
        celdas = [textwrap.shorten(str(v), width=anchos[j], placeholder="…").ljust(anchos[j]) for j, v in enumerate(fila)]
        lineas.append("  | " + " | ".join(celdas) + " |")
        if i == 0:
            lineas.append("  +" + "+".join("=" * (w + 2) for w in anchos) + "+")
    lineas.append("  +" + "+".join("-" * (w + 2) for w in anchos) + "+")
    return lineas


def formatear_respuesta(texto):
    """Tablas Markdown/JSON legibles y porcentajes de sensores como barras."""
    print(_color("cyan", "\n  +-- LUNA " + "-" * 64 + "+"))
    try:
        objeto = json.loads(texto)
    except (ValueError, TypeError):
        objeto = None
    if isinstance(objeto, dict):
        filas = [("Dato", "Resultado")]

        def aplanar(valor, prefijo=""):
            if isinstance(valor, dict):
                for k, v in valor.items():
                    aplanar(v, f"{prefijo}.{k}" if prefijo else str(k))
            elif isinstance(valor, list):
                for i, v in enumerate(valor):
                    aplanar(v, f"{prefijo}[{i}]")
            else:
                filas.append((prefijo, str(valor)))
        aplanar(objeto)
        for linea in _tabla(filas):
            print(_color("white", linea))
    else:
        lineas = str(texto).splitlines()
        i = 0
        while i < len(lineas):
            linea = lineas[i].strip()
            if linea.startswith("|") and linea.endswith("|"):
                tabla = []
                while i < len(lineas) and lineas[i].strip().startswith("|"):
                    celdas = [c.strip() for c in lineas[i].strip().strip("|").split("|")]
                    if not all(re.fullmatch(r":?-{3,}:?", c or "-") for c in celdas):
                        tabla.append(celdas)
                    i += 1
                for fila in _tabla(tabla):
                    print(_color("white", fila))
                continue
            i += 1
            if not linea:
                print()
            elif linea.startswith(("#", "=")):
                print(_color("gold", "  " + linea.lstrip("#= ")))
            elif linea.startswith(("- ", "* ")):
                print(_color("white", "  • " + linea[2:]))
            else:
                print("  " + linea)
    print(_color("cyan", "  +" + "-" * 72 + "+"))


def _ejecutar_con_registro(args, peticion, registro):
    import codecs
    from . import chat_registros

    ambiente = dict(os.environ, PYTHONIOENCODING="utf-8", LUNA_REGISTRO_CHAT=str(registro))
    fragmentos = []
    total = 0
    decodificador = codecs.getincrementaldecoder("utf-8")("replace")
    with subprocess.Popen([sys.executable, "-u", "-m", "luna", *args], cwd=RAIZ, stdin=sys.stdin,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ambiente) as proceso:
        while bloque := proceso.stdout.read1(4096):
            texto = decodificador.decode(bloque)
            print(texto, end="", flush=True)
            if total < 24000:
                fragmentos.append(texto[:24000 - total])
                total += len(texto)
        resto = decodificador.decode(b"", final=True)
        print(resto, end="", flush=True)
        codigo = proceso.wait()
    try:
        chat_registros.anexar_luna(registro, peticion, "".join(fragmentos) + resto)
    except OSError as error:
        print(f"No pude guardar el registro TXT: {error}")
    return codigo


def ejecutar_orden_terminal(args, peticion):
    from . import chat_registros

    try:
        ruta = chat_registros.registro_luna()
    except OSError as error:
        print(f"No pude abrir el registro TXT: {error}", file=sys.stderr)
        return None
    return _ejecutar_con_registro(args, peticion, ruta)


# Primera palabra de los comandos fijos (`luna ayuda`). Todo lo demás es plática con Luna: va directo a Ollama.
COMANDOS = set("""ayuda help sensores informe anomalias anomalías resuelve mejoras hardware fabricantes perifericos
escanea-mouse driver-inf optimizar inicio procesos limpiar-programas limpiar-restos primer-arranque semana perfil calibra
prueba mide registra obs replicar-diseno panel investiga lee memoria recuerda olvida equipo modelos habito hábito habitos
hábitos pendiente pendientes hecho recordatorio recordatorios cancela-recordatorio respaldo bitacora automaticos fps
retirar-disco herramientas chat actualizar""".split())


def _argumentos(peticion):
    if peticion in ATAJOS:
        return shlex.split(ATAJOS[peticion])
    if peticion.split()[0].casefold() not in COMANDOS:
        return ["chat", peticion]
    return [a.strip('"') for a in shlex.split(peticion, posix=False)]


def consola(registro=None):
    from . import chat_registros, monitoreo_juegos
    registro = Path(registro) if registro else None
    if sys.stdin.isatty():
        monitoreo_juegos.avisos_consola()
    print(_color("cyan", "\n  Luna lista. Elige una opcion o escribe tu peticion."), flush=True)
    mostrar_menu()
    while True:
        try:
            peticion = input(_color("cyan", "  Luna  > ")).strip().lstrip("﻿")
            if peticion.casefold() in {"salir", "exit", "9"}:
                break
            if not peticion:
                continue
            if peticion.casefold() in {"menu", "menú"}:
                mostrar_menu()
                continue
            args = _argumentos(peticion)
            print(_color("cyan", "\n  LUNA " + "-" * 68))
            if registro is None:
                try:
                    registro = chat_registros.registro_luna()
                except OSError as error:
                    print(f"No pude abrir el registro TXT: {error}")
            if registro:
                codigo = _ejecutar_con_registro(args, peticion, registro)
            else:
                codigo = subprocess.run([sys.executable, "-m", "luna", *args], cwd=RAIZ, stdin=sys.stdin,
                                        stdout=sys.stdout, stderr=sys.stderr).returncode
            if codigo:
                print(_color("red", f"  Terminó con código {codigo}. Escribe menu para volver."))
        except (EOFError, KeyboardInterrupt):
            break
        except ValueError:
            print("Revisa las comillas e inténtalo de nuevo.")
