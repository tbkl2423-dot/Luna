"""Comandos explícitos del usuario en el chat local de Luna."""
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path


def carpeta(historial):
    ruta = Path(historial.get("terminal_carpeta") or Path.home())
    return ruta if ruta.is_dir() else Path.home()


def cambiar_carpeta(historial, argumento):
    if not argumento:
        return str(carpeta(historial))
    argumento = argumento.strip().removeprefix('"').removesuffix('"')
    ruta = (carpeta(historial) / Path(os.path.expandvars(argumento)).expanduser()).resolve()
    if not ruta.is_dir():
        return f"No existe la carpeta {ruta}"
    historial["terminal_carpeta"] = str(ruta)
    return str(ruta)


def _codificar(script):
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def powershell(argumento, directorio):
    exe = shutil.which("powershell.exe")
    if not exe:
        return "No encontré PowerShell."
    if not argumento:
        return "Escribe /ps seguido de un comando de PowerShell."
    comando = argumento.replace("'", "''")
    script = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
        "$ProgressPreference = 'SilentlyContinue'\n"
        "$ErrorActionPreference = 'Stop'\n"
        f"try {{ & ([scriptblock]::Create('{comando}')) }}\n"
        "catch { $_ | Out-String | Write-Output; exit 1 }\n"
        "if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }"
    )
    with tempfile.TemporaryFile() as salida:
        try:
            proceso = subprocess.run(
                [exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", _codificar(script)],
                cwd=directorio, stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT,
                timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            estado = f"Código de salida {proceso.returncode}." if proceso.returncode else ""
        except subprocess.TimeoutExpired:
            estado = "PowerShell superó 60 segundos."
        salida.seek(0)
        texto = salida.read(16000).decode("utf-8", errors="replace").strip()
    if len(texto) > 3800:
        texto = texto[:3800] + "\n[Salida recortada]"
    return "\n".join(parte for parte in (texto, estado) if parte) or "Comando completado."


def pagina(texto, numero=1):
    if not texto:
        return "Aún no hay una salida de PowerShell."
    lineas = [parte for linea in texto.splitlines() for parte in textwrap.wrap(linea, width=52) or [""]]
    por_pagina = 6
    total = (len(lineas) + por_pagina - 1) // por_pagina
    if not 1 <= numero <= total:
        return f"Hay {total} páginas. Escribe /salida y un número válido."
    inicio = (numero - 1) * por_pagina
    vista = "\n".join(lineas[inicio:inicio + por_pagina])
    if numero < total:
        vista += f"\nPágina {numero}/{total}. Sigue con /salida {numero + 1}."
    return vista


def abrir(ejecutable, directorio, argumentos=()):
    if Path(ejecutable).suffix.lower() in (".cmd", ".bat", ".ps1"):
        powershell_exe = shutil.which("powershell.exe")
        if not powershell_exe:
            raise FileNotFoundError("PowerShell")
        elementos = [ejecutable, *argumentos]
        literales = " ".join("'" + elemento.replace("'", "''") + "'" for elemento in elementos)
        script = f"& {literales}"
        comando = [powershell_exe, "-NoExit", "-EncodedCommand", _codificar(script)]
    else:
        comando = [ejecutable, *argumentos]
    subprocess.Popen(comando, cwd=directorio, creationflags=subprocess.CREATE_NEW_CONSOLE)
