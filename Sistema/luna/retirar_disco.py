"""Retirar un disco (2026-12-09, usuario: "elimina el disco del sistema, lo voy a cambiar" / "haz que la IA lo haga").

El HDD de D: se está muriendo. `luna retira el disco D:` hace, paso por paso y preguntando (s/N) en cada uno:
  1. Copia los datos a la carpeta nueva (por defecto E:\\Datos): primero desde el respaldo de rescate que ya está en
     el SSD (rápido y sin tocar el disco malo) y luego SOLO lo que cambió en el disco viejo (robocopy /XO).
  2. MiSistema: cambia en config.json toda ruta que empiece con "D:\\" por la carpeta nueva (copia config.json antes)
     y reinicia la vigía para que la bitácora y el diseño se guarden ya en el disco nuevo.
  3. Windows: Documentos, Imágenes, Música, Videos (y lo que apunte al disco) se redirigen a la carpeta nueva.
  4. Desconecta el disco (Set-Disk -IsOffline, pide admin). NO borra nada: si te arrepientes, Administración de
     discos > clic derecho > En línea. Ya desconectado puedes apagar la PC y sacarlo.
Nunca toca el disco de Windows ni el disco destino. Todo queda en la bitácora (origen "retirar_disco").
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import nucleo, sensores
from . import rutas as rutas_luna

# La letra con ":" o al final ("disco D:" / "disco d"); así "quita el disco a otro lado" no se lee como el disco A:.
PEDIDO = re.compile(r"\b(elimina|quita|retira|saca|desconecta)\w*\s+(?:el\s+)?disco\s+([a-z])(?::|\s*$)", re.I)
CARPETAS_SHELL = r"Software\Microsoft\Windows\CurrentVersion\Explorer"


# ---------------- Partes puras (con pruebas) ----------------

def nueva_ruta(ruta, letra, destino):
    """'D:\\Documentos' -> 'E:\\Datos\\Documentos' si empieza con la letra; si no, None."""
    if not isinstance(ruta, str) or not re.match(rf"^{letra}:[\\/]?", ruta, re.I):
        return None
    resto = ruta[2:].lstrip("\\/")
    return str(Path(destino) / resto) if resto else str(Path(destino)) + "\\"


def cambiar_rutas(obj, letra, destino, ruta="", cambios=None):
    """Recorre el config y cambia toda ruta del disco viejo. Devuelve (obj nuevo, [(clave, antes, después)])."""
    cambios = [] if cambios is None else cambios
    if isinstance(obj, dict):
        return {k: cambiar_rutas(v, letra, destino, f"{ruta}.{k}" if ruta else k, cambios)[0]
                for k, v in obj.items()}, cambios
    if isinstance(obj, list):
        return [cambiar_rutas(v, letra, destino, f"{ruta}[{i}]", cambios)[0] for i, v in enumerate(obj)], cambios
    n = nueva_ruta(obj, letra, destino)
    if n:
        cambios.append((ruta, obj, n))
        return n, cambios
    return obj, cambios


def rescate_previo(letra, carpeta=str(rutas_luna.RESPALDOS)):
    """El respaldo de rescate más nuevo de ese disco (lo hizo Claude o el centinela), o None."""
    c = Path(carpeta)
    if not c.is_dir():
        return None
    candidatos = [p for p in c.iterdir() if p.is_dir() and re.match(rf"^({letra}-rescate-|rescate-{letra}$)", p.name, re.I)]
    return max(candidatos, key=lambda p: p.stat().st_mtime) if candidatos else None


# ---------------- Pasos ----------------

def _robocopy(origen, destino, solo_nuevos=False):
    args = ["robocopy", str(origen), str(destino), "/E", "/COPY:DAT", "/DCOPY:T", "/R:1", "/W:1", "/XJ", "/NP",
            "/NDL", "/NFL", "/XD", "$RECYCLE.BIN", "System Volume Information", "Recovery",
            "/XF", "*SECTOR-DANADO*", "desktop.ini", f"/LOG+:{destino}.log"]
    if solo_nuevos:
        args.append("/XO")  # nunca pisar con algo más viejo (la bitácora ya se escribe en el disco nuevo)
    p = subprocess.run(args, creationflags=sensores.SIN_VENTANA)
    return p.returncode


def copiar(letra, destino, carpeta_respaldos):
    hecho = []
    r = rescate_previo(letra, carpeta_respaldos)
    if r:
        codigo = _robocopy(r, destino)
        hecho.append(f"Del respaldo {r}: {'bien' if codigo < 8 else 'con errores (ver log)'}")
    codigo = _robocopy(f"{letra}:\\", destino, solo_nuevos=True)
    hecho.append(f"Lo que cambió en {letra}: {'bien' if codigo < 8 else 'algunos archivos no se pudieron leer (sectores dañados; ver ' + str(destino) + '.log)'}")
    return hecho


def cambiar_config(letra, destino):
    from . import nucleo as n
    cfg = n.cargar_config()
    nuevo, cambios = cambiar_rutas(cfg, letra, destino)
    if not cambios:
        return []
    copia = Path(n.RUTA_CONFIG).with_name(f"config.json.antes-quitar-{letra}.bak")
    shutil.copy2(n.RUTA_CONFIG, copia)
    n.guardar_config(nuevo)
    return [f"{k}: {a} -> {d}" for k, a, d in cambios] + [f"(copia del config anterior: {copia.name})"]


def carpetas_windows(letra):
    """Carpetas de usuario (Documentos, Imágenes...) que apuntan al disco: {nombre_registro: ruta}."""
    import winreg
    r = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CARPETAS_SHELL + r"\User Shell Folders") as k:
        i = 0
        while True:
            try:
                nombre, valor, _ = winreg.EnumValue(k, i)
            except OSError:
                break
            if isinstance(valor, str) and re.match(rf"^{letra}:", os.path.expandvars(valor), re.I):
                r[nombre] = valor
            i += 1
    return r


def redirigir_carpetas(letra, destino):
    import winreg
    hecho = []
    for nombre, antes in carpetas_windows(letra).items():
        nueva = nueva_ruta(os.path.expandvars(antes), letra, destino)
        Path(nueva).mkdir(parents=True, exist_ok=True)
        for sub, tipo in (("User Shell Folders", winreg.REG_EXPAND_SZ), ("Shell Folders", winreg.REG_SZ)):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CARPETAS_SHELL + "\\" + sub, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, nombre, 0, tipo, nueva)
        hecho.append(f"{nombre}: {antes} -> {nueva}")
    return hecho


DESCONECTAR_PS = r"""
$n = (Get-Partition -DriveLetter $datos.letra).DiskNumber
$sis = (Get-Partition -DriveLetter $datos.sistema).DiskNumber
$dst = (Get-Partition -DriveLetter $datos.destino).DiskNumber
if ($n -eq $sis -or $n -eq $dst) { "NO: el disco $n tiene Windows o es el destino; no lo desconecto."; return }
Set-Disk -Number $n -IsOffline $true
$d = Get-Disk -Number $n
"Disco $n ($($d.FriendlyName)) desconectado: IsOffline=$($d.IsOffline)."
"""


def desconectar(letra, destino):
    from .herramientas.sistema import como_admin, datos_ps
    sistema = os.environ.get("SystemDrive", "C:")[0]
    try:
        return como_admin(datos_ps({"letra": letra, "sistema": sistema, "destino": Path(destino).drive[0]})
                          + DESCONECTAR_PS)[0].strip()
    except PermissionError:
        return "No lo desconecté (cancelaste el permiso de administrador)."


def _reiniciar_vigia():
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Stop-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName Vigia; Start-Sleep 2; "
                    "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'luna vigia' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep 2; "  # sin la pausa no arrancaba
                    "Start-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName Vigia"],
                   capture_output=True, timeout=60, creationflags=sensores.SIN_VENTANA)


# ---------------- Flujo ----------------

def correr(letra, destino=None, confirmar=None):
    from .herramientas.sistema import bitacora
    cfg = nucleo.cargar_config()
    letra = letra.upper()
    destino = Path(destino or cfg.get("salud", {}).get("carpeta_datos_nueva", r"E:\Datos"))
    respaldos = cfg.get("salud", {}).get("respaldo_carpeta", str(rutas_luna.RESPALDOS))
    sistema = os.environ.get("SystemDrive", "C:")[0].upper()
    if letra == sistema:
        return f"{letra}: es el disco de Windows: no lo retiro."
    if destino.drive[:1].upper() == letra:
        return f"El destino {destino} está en el mismo disco que quieres quitar."
    if not Path(f"{letra}:\\").exists():
        return f"No hay disco {letra}: (¿ya está desconectado?)."
    # lstrip BOM: PowerShell 5.1 lo pone al inicio de lo que se le pasa por tubería ("s" llegaba como "﻿s").
    confirmar = confirmar or (lambda p: input(p).strip().lstrip("﻿").lower() in ("s", "si", "sí"))
    rescate = rescate_previo(letra, respaldos)
    carpetas = carpetas_windows(letra) if os.name == "nt" else {}
    _, rutas = cambiar_rutas(cfg, letra, destino)
    print(f"Plan para retirar {letra}: (nada se borra del disco viejo):\n"
          f"  1. Copiar tus datos a {destino}" + (f" (primero desde {rescate}, luego solo lo que cambió)" if rescate else "") +
          f"\n  2. MiSistema: {len(rutas)} rutas de config.json pasan de {letra}: a {destino}\n"
          f"  3. Windows: {', '.join(carpetas) or 'ninguna carpeta'} apuntarán a {destino}\n"
          f"  4. Desconectar el disco (pide admin; se puede volver a conectar en Administración de discos)")
    salida = []
    pasos = [("1", f"¿Copio tus datos a {destino}? (s/N): ", lambda: copiar(letra, destino, respaldos)),
             ("2", "¿Cambio las rutas de MiSistema al disco nuevo? (s/N): ", lambda: cambiar_config(letra, destino)),
             ("3", "¿Cambio a dónde apuntan Documentos, Imágenes, Música y Videos? (s/N): ",
              lambda: redirigir_carpetas(letra, destino))]
    for n, pregunta, hacer in pasos:
        if not confirmar(f"\nPaso {n}. {pregunta}"):
            salida.append(f"Paso {n}: no lo hice. Me detengo aquí (los pasos van en orden).")
            return "\n".join(salida)
        hecho = hacer()
        bitacora(f"retirar_disco_{n}", "aplicado", {"disco": letra, "destino": str(destino)}, None,
                 "; ".join(hecho), origen="retirar_disco")
        salida.append(f"Paso {n}: " + ("\n  ".join(hecho) or "nada que cambiar"))
        if n == "2" and hecho:
            # La bitácora calculó su carpeta al importar (en el disco viejo): desde aquí se escribe en la nueva.
            # Sin esto, los pasos 3-4 se anotaban en el disco que se iba y al desconectarlo tronaba (2026-12-09).
            from .herramientas import sistema
            sistema.CARPETA = sistema._carpeta_config()
            _reiniciar_vigia()
            salida.append("  Vigía reiniciada con las rutas nuevas.")
    if not confirmar(f"\nPaso 4. ¿Desconecto el disco {letra}: ya? Pide permiso de administrador (s/N): "):
        salida.append("Paso 4: no lo desconecté. Cuando quieras: `luna retira el disco " + letra + ":` otra vez.")
        return "\n".join(salida)
    texto = desconectar(letra, destino)
    bitacora("retirar_disco_4", "aplicado" if "desconectado" in texto else "falló", {"disco": letra}, None, texto,
             origen="retirar_disco")
    salida.append("Paso 4: " + texto)
    salida.append("\nListo: cierra sesión y vuelve a entrar para que Windows use las carpetas nuevas. Después ya "
                  "puedes apagar la PC y sacar el disco.")
    return "\n".join(salida)
