"""Instala Rainmeter, Windhawk y TranslucentTB desde sus releases oficiales de GitHub.

Esta PC (Windows LTSC) no tiene winget ni Microsoft Store, así que se descargan directo.
Persistencia tipo B: Rainmeter y TranslucentTB arrancan con Windows por su cuenta (entrada de
inicio), pesan pocos MB y la IA no queda corriendo.
"""
import glob
import os
import subprocess
import tempfile
import winreg
import zipfile
from pathlib import Path

from .sistema import carpeta_temporal
from .sistema import como_admin, descargar, ps, ultima_release


def _ruta(texto):
    return Path(os.path.expandvars(texto))


def exe(cfg, programa):
    """Ruta del ejecutable si está instalado, o None."""
    p = cfg["windows"]["programas"][programa]
    hallados = glob.glob(os.path.expandvars(p["exe"]), recursive=True)
    return Path(hallados[0]) if hallados else None


def instalado(cfg, programa):
    return exe(cfg, programa) is not None


def corriendo(nombre_exe):
    salida = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {nombre_exe}"], capture_output=True, text=True).stdout
    return nombre_exe.lower() in salida.lower()


def instalar(cfg, programa):
    if programa == "librehardwaremonitor" and instalado(cfg, programa) and not _tarea_lhm_existe():
        # Tras reinstalar Windows (2026-12-08) los archivos seguían en E:\Luna\Datos\Sensores, pero la tarea y el driver
        # PawnIO no: "ya estaba instalado" dejaba la temperatura del CPU sin funcionar.
        _registrar_tarea_lhm(exe(cfg, programa))
        return ("LibreHardwareMonitor ya estaba en disco; volví a crear su tarea y lo abrí. Si te ofrece instalar "
                "el driver PawnIO, acéptalo: sin él no lee la temperatura del CPU."), {"programa": programa}
    if instalado(cfg, programa):
        return f"{programa} ya estaba instalado.", None
    p = cfg["windows"]["programas"][programa]
    url, version = ultima_release(p["repo"], p["archivo"], p.get("beta", False))
    archivo = descargar(url, carpeta_temporal() / url.rsplit("/", 1)[1])

    if programa == "rainmeter":
        # /AUTOSTARTUP=1 deja el acceso de inicio: los widgets vuelven solos al encender.
        como_admin(f"Start-Process '{archivo}' -ArgumentList '/S','/AUTOSTARTUP=1' -Wait")
        # Rainmeter trae skins de ejemplo (illustro) que aparecen solos arriba a la derecha: nadie los pidió.
        rm = exe(cfg, "rainmeter")
        if rm:
            import time
            time.sleep(3)
            for c in ("Clock", "System", "Welcome", "Disk"):
                subprocess.run([str(rm), "!DeactivateConfig", f"illustro\\{c}"], timeout=30)
    elif programa == "windhawk":
        # Su instalador no documenta modo silencioso: se abre normal y tú le das "Instalar".
        como_admin(f"Start-Process '{archivo}' -Wait")
    elif programa == "librehardwaremonitor":
        _instalar_lhm(cfg, archivo)
    elif programa == "lively":
        # Instalador Inno Setup, por usuario (sin admin), en silencio. Lively arranca con Windows por su cuenta.
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"Start-Process -FilePath '{archivo}' -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES',"
                        "'/NORESTART','/CURRENTUSER' -Wait"], timeout=900)
        ejecutable = exe(cfg, programa)
        if ejecutable:
            subprocess.Popen([str(ejecutable)], cwd=ejecutable.parent)
    else:  # translucenttb: versión portable, sin admin
        destino = _ruta(p["carpeta"])
        with zipfile.ZipFile(archivo) as z:
            z.extractall(destino)
        ejecutable = exe(cfg, programa)
        if ejecutable:
            _acceso_de_inicio("TranslucentTB", ejecutable)
            subprocess.Popen([str(ejecutable)], cwd=ejecutable.parent)
    if not instalado(cfg, programa):
        raise RuntimeError(f"La instalación de {programa} no terminó (¿se canceló?).")
    return f"{programa} {version} instalado.", {"programa": programa}


def _acceso_de_inicio(nombre, ejecutable):
    lnk = _ruta(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup") / f"{nombre}.lnk"
    ps(f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); $s.TargetPath = '{ejecutable}'; "
       f"$s.WorkingDirectory = '{ejecutable.parent}'; $s.Save()")


def _desinstalador(nombre):
    """UninstallString del programa según el registro de Windows."""
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for base in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                     r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
            try:
                k = winreg.OpenKey(raiz, base)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    sub = winreg.OpenKey(k, winreg.EnumKey(k, i))
                    if nombre.lower() in winreg.QueryValueEx(sub, "DisplayName")[0].lower():
                        return winreg.QueryValueEx(sub, "UninstallString")[0]
                except OSError:
                    continue
    return None


LHM_CONFIG = {
    # CPU y placa madre (la GPU ya la da nvidia-smi). La placa trae las RPM de los ventiladores para el widget de
    # sistema del escritorio (2026-12-16, "gráficas del sistema ... ventiladores"). Sin servidor web.
    "cpuMenuItem": "true", "gpuMenuItem": "false", "mainboardMenuItem": "true", "ramMenuItem": "false",
    "fanControllerMenuItem": "false", "hddMenuItem": "false", "nicMenuItem": "false", "psuMenuItem": "false",
    "batteryMenuItem": "false", "runWebServerMenuItem": "false",
    # Arranca escondido en la bandeja y registra los sensores cada 10 s en un CSV por día.
    "startMinMenuItem": "true", "minTrayMenuItem": "true", "minCloseMenuItem": "true",
    "logSensorsMenuItem": "true", "loggingInterval": "3", "logger.fileRotation": "1",
}
TAREA_LHM = "Sensores CPU"


def _instalar_lhm(cfg, archivo):
    """Portable en D:\\IA\\Sensores (SSD). Pide admin una vez: arranca con permisos altos (los necesita para leer
    el CPU) con una tarea al iniciar sesión, y la primera vez él mismo ofrece instalar el driver PawnIO."""
    destino = _ruta(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"])
    with zipfile.ZipFile(archivo) as z:
        z.extractall(destino)
    ejecutable = exe(cfg, "librehardwaremonitor")
    if ejecutable is None:
        return
    filas = "".join(f'    <add key="{k}" value="{v}" />\n' for k, v in LHM_CONFIG.items())
    (ejecutable.parent / "LibreHardwareMonitor.config").write_text(
        f'<?xml version="1.0" encoding="utf-8"?>\n<configuration>\n  <appSettings>\n{filas}  </appSettings>\n'
        "</configuration>\n", encoding="utf-8")
    _registrar_tarea_lhm(ejecutable)


def _tarea_lhm_existe():
    texto, _ = ps(f"if (Get-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA_LHM}' -ErrorAction SilentlyContinue) {{ 'si' }}")
    return "si" in (texto or "")


def _registrar_tarea_lhm(ejecutable):
    """Tarea con permisos altos al iniciar sesión (LHM los necesita para leer el CPU); la arranca ya."""
    como_admin(
        f"$a = New-ScheduledTaskAction -Execute '{ejecutable}' -WorkingDirectory '{ejecutable.parent}'\n"
        "$t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME\n"
        "$p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest\n"
        "$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries\n"
        f"Register-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA_LHM}' -Action $a -Trigger $t "
        "-Principal $p -Settings $s -Force | Out-Null\n"
        f"Start-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA_LHM}'")


def desinstalar(cfg, prev):
    programa = prev["programa"]
    if programa == "librehardwaremonitor":
        como_admin(f"Stop-Process -Name LibreHardwareMonitor -Force -ErrorAction SilentlyContinue\n"
                   f"Unregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{TAREA_LHM}' -Confirm:$false "
                   "-ErrorAction SilentlyContinue")
        carpeta = _ruta(cfg["windows"]["programas"][programa]["carpeta"])
        ps("Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory("
           f"'{carpeta}', 'OnlyErrorDialogs', 'SendToRecycleBin')")
        return ("LibreHardwareMonitor quitado (su carpeta está en la Papelera). El driver PawnIO se quita desde "
                "Configuración > Aplicaciones si ya no lo quieres.")
    if programa == "translucenttb":
        subprocess.run(["taskkill", "/IM", "TranslucentTB.exe", "/F"], capture_output=True)
        lnk = _ruta(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup") / "TranslucentTB.lnk"
        lnk.unlink(missing_ok=True)
        ps(f"Remove-Item -LiteralPath '{_ruta(cfg['windows']['programas'][programa]['carpeta'])}' -Recurse -Force")
        return "TranslucentTB quitado."
    comando = _desinstalador(programa)
    if not comando:
        return f"No encontré el desinstalador de {programa}; quítalo desde Configuración > Aplicaciones."
    como_admin(f"Start-Process cmd -ArgumentList '/c', '{comando}' -Wait")
    return f"Se abrió el desinstalador de {programa}."
