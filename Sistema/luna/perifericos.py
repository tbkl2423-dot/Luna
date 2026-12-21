"""Periféricos conectados y su configuración (usuario 2026-12-10: "la IA debe poder detectar mis gadgets, tanto
teclado como mouse, etc., y saber qué configuración tienen").

Solo lectura. Lo que Windows sí dice: nombre real del aparato (lo que reporta por USB), fabricante (por el VID),
si es inalámbrico, monitor y sus Hz, audífonos/micrófonos, controles, y la configuración de Windows del mouse
(velocidad, aceleración) y del teclado (retraso, repetición).
Lo que NO dice Windows: el DPI y la frecuencia de sondeo (polling) del mouse viven en su memoria interna y se
cambian con el programa/página del fabricante. Para eso se pregunta al usuario y se guarda (`guardar_dato`).
`luna periféricos` / `luna mis gadgets`.
"""
import json
import subprocess

from . import nucleo, sensores
from .consola import entrada  # input() que no truena sin terminal

FABRICANTES = {"3151": "YICHIP (receptor 2.4G que usan VGN, ATK, Attack Shark y otros)", "2DC8": "8BitDo",
               "352F": "Maono", "1462": "MSI", "046D": "Logitech", "1532": "Razer", "1038": "SteelSeries",
               "1B1C": "Corsair", "0951": "HyperX (Kingston)", "03F0": "HyperX (HP)", "045E": "Microsoft",
               "054C": "Sony (PlayStation)", "0E8D": "MediaTek", "258A": "Glorious/Sinowealth", "373B": "VXE/ATK",
               "3554": "VGN/VXE", "1E7D": "ROCCAT", "0B05": "ASUS", "1A2C": "genérico chino", "25A7": "genérico"}

PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sal = @()
Get-PnpDevice -PresentOnly -Class USB,HIDClass,Mouse,Keyboard,MEDIA -ErrorAction SilentlyContinue |
  Where-Object { $_.Status -eq 'OK' -and $_.InstanceId -match '^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})(\\|$)' } |
  ForEach-Object {
    $d = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_BusReportedDeviceDesc -ErrorAction SilentlyContinue).Data
    $sal += [pscustomobject]@{ vid = $Matches[1]; pid = $Matches[2]; nombre = "$d"; clase = "$($_.Class)" } }
$clases = @{}
Get-PnpDevice -PresentOnly -Class Mouse,Keyboard -ErrorAction SilentlyContinue | Where-Object Status -eq 'OK' |
  ForEach-Object { if ($_.InstanceId -match 'VID_([0-9A-F]{4})&PID_([0-9A-F]{4})') { $clases["$($Matches[1])$($Matches[2])"] += @("$($_.Class)") } }
$audio = @(Get-PnpDevice -PresentOnly -Class AudioEndpoint -ErrorAction SilentlyContinue | Where-Object Status -eq 'OK' |
  ForEach-Object { $_.FriendlyName })
$v = Get-CimInstance Win32_VideoController | Select-Object -First 1
$mon = @(Get-CimInstance -Namespace root\wmi WmiMonitorID -ErrorAction SilentlyContinue | ForEach-Object {
  (($_.UserFriendlyName | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) -join '') })
$m = Get-ItemProperty 'HKCU:\Control Panel\Mouse'; $k = Get-ItemProperty 'HKCU:\Control Panel\Keyboard'
[pscustomobject]@{ usb = $sal; clases = $clases; audio = $audio; monitores = $mon;
  pantalla = "$($v.CurrentHorizontalResolution)x$($v.CurrentVerticalResolution) @ $($v.CurrentRefreshRate) Hz (máx $($v.MaxRefreshRate))";
  mouse_windows = @{ velocidad = "$($m.MouseSensitivity)"; aceleracion = "$($m.MouseSpeed)" };
  teclado_windows = @{ retraso = "$($k.KeyboardDelay)"; repeticion = "$($k.KeyboardSpeed)" } } | ConvertTo-Json -Depth 5
"""


def _tipo(nombre, clases):
    n = (nombre or "").lower()
    if "mouse" in n or "ratón" in n:
        return "mouse"
    if "keyboard" in n or "teclado" in n:
        return "teclado"
    if any(x in n for x in ("microphone", "micrófono", "mic")):
        return "micrófono"
    if any(x in n for x in ("controller", "gamepad", "ultimate", "xbox", "dualsense", "dualshock")):
        return "control"
    if "hub" in n:
        return "hub USB"
    if "wireless_device" in n or "wlan" in n or "wi-fi" in n:
        return "red inalámbrica (Wi-Fi/Bluetooth)"
    if "light" in n or "rgb" in n:
        return "luces RGB"
    if "bt" in n or "bluetooth" in n:
        return "bluetooth"
    if "Mouse" in clases:
        return "mouse"
    if "Keyboard" in clases:
        return "teclado"
    return "otro"


def _guardados(cfg):
    f = sensores.carpeta(cfg) / "perifericos_usuario.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def guardar_dato(clave, valor, cfg=None):
    """Lo que Windows no puede leer (p. ej. 'mouse_dpi': 1600, 'mouse_polling_hz': 1000), dicho por el usuario."""
    cfg = cfg or nucleo.cargar_config()
    d = _guardados(cfg)
    d[clave] = valor
    (sensores.carpeta(cfg) / "perifericos_usuario.json").write_text(json.dumps(d, ensure_ascii=False, indent=1),
                                                                     encoding="utf-8")


def detectar(cfg=None):
    cfg = cfg or nucleo.cargar_config()
    r = subprocess.run(["powershell", "-NoProfile", "-Command", PS], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90, creationflags=sensores.SIN_VENTANA)
    datos = json.loads(r.stdout)
    vistos, aparatos = set(), []
    for u in datos.get("usb") or []:
        clave = (u["vid"], u["pid"])
        if clave in vistos or not u["nombre"]:
            continue
        vistos.add(clave)
        clases = (datos.get("clases") or {}).get(u["vid"] + u["pid"], [])
        nombre = u["nombre"].strip()
        conocidos = _guardados(cfg).get("modelos_por_id", {})
        ident = f"{u['vid']}:{u['pid']}".upper()
        if ident in conocidos:  # aprendido: el receptor genérico de ESTE usuario es tal modelo
            nombre = conocidos[ident]
        elif ident == "3151:502D":
            nombre = "VGN Neon75 HE"
        elif nombre.upper() == "R2 MOUSE" and u["vid"].upper() == "3151":
            nombre = "Attack Shark R2"
        aparatos.append({"tipo": _tipo(nombre, clases), "nombre": " ".join(nombre.split()),
                         "fabricante": FABRICANTES.get(u["vid"].upper(), f"VID {u['vid']}"),
                         "inalambrico": "wireless" in nombre.lower() or "2.4g" in nombre.lower(),
                         "id": f"{u['vid']}:{u['pid']}"})
    usuario = _guardados(cfg)
    from . import mouse_fabricante
    fabricante = mouse_fabricante.leer() if any("Attack Shark R2" in a["nombre"] for a in aparatos) else {}
    vel = int(datos["mouse_windows"]["velocidad"] or 10)
    salida = {
        "aparatos": aparatos,
        "audio": datos.get("audio") or [],
        "monitor": {"nombre": ", ".join(datos.get("monitores") or []), "modo": datos.get("pantalla")},
        "mouse_windows": {"velocidad": f"{vel} de 20" + (" (10 = 1:1, lo ideal para juegos)" if vel == 10 else
                                                       " (distinta de 10: Windows multiplica el movimiento)"),
                          "aceleracion": "apagada (bien para juegos)" if datos["mouse_windows"]["aceleracion"] == "0"
                          else "ENCENDIDA (mejorar precisión del puntero: mala para apuntar)"},
        "teclado_windows": {"retraso_repeticion": datos["teclado_windows"]["retraso"] + " (0 corto - 3 largo)",
                            "velocidad_repeticion": datos["teclado_windows"]["repeticion"] + " (0 lenta - 31 rápida)"},
        "dicho_por_el_usuario": usuario,
        "mouse_fabricante": fabricante,
        "no_se_puede_leer": [clave for clave, campo in (("mouse_dpi", "dpi"), ("mouse_polling_hz", "hz"))
                            if clave not in usuario and campo not in fabricante],
    }
    (sensores.carpeta(cfg) / "perifericos.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1),
                                                            encoding="utf-8")
    return salida


def texto(s):
    l = ["Periféricos conectados:"]
    for a in s["aparatos"]:
        if a["tipo"] == "hub USB":
            continue
        l.append(f"  - {a['tipo']}: {a['nombre']} ({a['fabricante']}{', inalámbrico' if a['inalambrico'] else ''})")
    l.append("  - audio: " + "; ".join(s["audio"]))
    l.append(f"  - monitor: {s['monitor']['nombre']} {s['monitor']['modo']}")
    l.append(f"Mouse en Windows: velocidad {s['mouse_windows']['velocidad']}, aceleración {s['mouse_windows']['aceleracion']}")
    l.append(f"Teclado en Windows: retraso {s['teclado_windows']['retraso_repeticion']}, "
             f"repetición {s['teclado_windows']['velocidad_repeticion']}")
    if s["dicho_por_el_usuario"]:
        l.append("Lo que me dijiste: " + ", ".join(f"{k}={v}" for k, v in s["dicho_por_el_usuario"].items()))
    if s.get("mouse_fabricante"):
        from . import mouse_fabricante
        l.append(mouse_fabricante.texto(s["mouse_fabricante"]))
    elif s["no_se_puede_leer"]:
        l.append("Windows no puede leer: " + ", ".join(s["no_se_puede_leer"]).replace("mouse_dpi", "DPI del mouse")
                 .replace("mouse_polling_hz", "frecuencia de sondeo (Hz) del mouse") + " (dímelos y los guardo).")
    return "\n".join(l)


# ---------------- Apps / páginas de los fabricantes (usuario 2026-12-10) ----------------
# "la IA al decirle que descargue los drivers que faltan debe descargar esas apps o meterse a la página del
# fabricante para poder ver su configuración y editarla". Solo fuentes OFICIALES (nada de espejos tipo filehorse).
# - instalar: con winget (Microsoft Store o el repositorio de winget, que baja el instalador del fabricante y
#   comprueba su hash), con confirmación s/N. IDs verificados con `winget show` el 2026-12-10.
# - web: la configuración vive en una página del fabricante (WebHID en Chrome/Edge): se abre esa página.
# - descarga: la página oficial de descarga se abre; el usuario baja y ejecuta el instalador.
APPS = [
    # 2026-12-19: la página de vgn-hub no trae el instalador. El catálogo oficial
    # https://www.vgnlab.com.cn/api/drive/sites publica V HUB 4.0.11 para la serie Neon.
    {"busca": "neon75", "app": "VGN V HUB", "modo": "vhub",
     "url": "https://download.vgnlab.com.cn/",
     "catalogo": "https://www.vgnlab.com.cn/api/drive/sites",
     "zip": "https://cdn.vgnclub.com/vgn/driver/vhub/VGN_VHUB_4.0.11.zip",
     "firma": "Fuzhou Geek Yanxuan Technology Co., Ltd.",  # firmante del instalador, verificado 2026-12-19
     "detectar": ["V HUB", "VHUB"],
     "configura": "teclas, macros, luces, frecuencia de sondeo (polling)"},
    # Mouse: por el receptor 2.4G (3151:402D) solo dice "2.4G Wireless Mouse" (receptor genérico: Ajazz, Attack
    # Shark, Kysona). Conectado por cable dice "R2 MOUSE" (3151:4026) = Attack Shark R2 (PAW3950, hasta 8000 Hz).
    {"busca": "attack shark r2", "app": "Attack Shark Driver (R2)", "modo": "zip",
     "url": "https://attackshark.com/pages/dirver-download",
     "zip": "https://download.attackshark.pro/ATTACKSHARK/R2/ATTACKSHARKR2.zip",  # enlace de la página oficial
     "firma": "深圳市容圆科技有限公司",  # firmante del instalador, verificado 2026-12-10
     "detectar": ["ATTACK SHARK", "AttackShark"],
     "configura": "DPI (hasta 42000), frecuencia de sondeo (hasta 8000 Hz), distancia de levantamiento, botones"},
    {"busca": "ultimate 2", "app": "8BitDo Ultimate Software V2", "modo": "instalar",
     "winget_id": "8BitDo.UltimateSoftwareV2", "fuente": "winget",
     "url": "https://app.8bitdo.com/Ultimate-Software-V2",  # 9PMC9MN3ZZ85 de la Store es "Software X" (otro control)
     "detectar": ["8BitDo"], "configura": "botones, sensibilidad de sticks, zonas muertas, vibración, firmware"},
    {"busca": "pd200x", "app": "Maono Link", "modo": "descarga",
     "url": "https://www.maono.com/pages/maono-link-software", "detectar": ["Maono"],
     "configura": "ganancia, ecualizador, monitoreo, reducción de ruido"},
    {"busca": "mystic light", "app": "MSI Center (Mystic Light)", "modo": "instalar",
     "winget_id": "9NVMNJCR03XV", "fuente": "msstore",
     "url": "https://www.msi.com/Landing/MSI-Center", "detectar": ["MSICenter", "MSI Center"],
     "configura": "luces RGB, perfiles de la placa"},
    {"busca": "moondrop edge", "app": "MOONDROP Link (app de celular)", "modo": "celular",
     "url": "https://moondroplab.com", "detectar": [], "configura": "ecualizador, modo de baja latencia"},
]


def _instaladas():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                        "(Get-AppxPackage | ForEach-Object Name) + (Get-ItemProperty "
                        "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*,"
                        "HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*,"
                        "HKLM:\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\* "
                        "-ErrorAction SilentlyContinue | ForEach-Object DisplayName) + (Get-ChildItem "
                        "$env:LOCALAPPDATA\\Microsoft\\WinGet\\Packages -Directory -ErrorAction SilentlyContinue | "
                        "ForEach-Object Name) | Where-Object { $_ }"],  # winget portátil (8BitDo V2) no se registra
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                       creationflags=sensores.SIN_VENTANA)
    return r.stdout.lower()


def apps_faltantes(s=None):
    """[(aparato, app)] de los periféricos conectados cuya app oficial no está instalada."""
    s = s or detectar()
    nombres = " | ".join([a["nombre"].lower() for a in s["aparatos"]] + [x.lower() for x in s["audio"]])
    hay = _instaladas()
    salida = []
    for a in APPS:
        if a["busca"] in nombres:
            instalada = any(d.lower().replace(" ", "") in hay.replace(" ", "") for d in a["detectar"])
            if not instalada:
                salida.append(a)
    return salida


def instalar_faltantes(confirmar=entrada, avisar=print):
    import webbrowser
    from .herramientas.sistema import bitacora
    faltan = apps_faltantes()
    if not faltan:
        return "Todos tus periféricos ya tienen su app oficial (o no la necesitan)."
    avisar("Apps oficiales de tus periféricos que faltan:")
    for a in faltan:
        como = {"instalar": "instalarla con winget (" + ("Microsoft Store" if a.get("fuente") == "msstore" else
                                                      "instalador oficial del fabricante") + ")", "web": "abrir su página de configuración",
                "descarga": "abrir su página oficial de descarga",
                "zip": "descargarla del sitio oficial, comprobar su firma y abrir el instalador",
                "vhub": "bajar V HUB del catálogo oficial de VGN, comprobar su firma y abrir el instalador",
                "celular": "es app de celular (solo te aviso)"}
        avisar(f"  - {a['app']}: {como[a['modo']]} — configura {a['configura']}")
    if (confirmar("¿Lo hago? (s/N): ").strip().lstrip("\ufeff").lower() or "n")[:1] != "s":
        return "No instalé ni abrí nada."
    hecho = []
    for a in faltan:
        if a["modo"] == "instalar":
            r = subprocess.run(["winget", "install", "--id", a["winget_id"], "--source", a["fuente"], "--exact",
                                "--accept-package-agreements", "--accept-source-agreements", "--silent"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                               creationflags=sensores.SIN_VENTANA)
            ok = r.returncode == 0 or "instalado" in r.stdout.lower() or "installed" in r.stdout.lower()
            hecho.append(f"{a['app']}: {'instalada' if ok else 'no se pudo instalar (abro su página)'}")
            if not ok:
                webbrowser.open(a["url"])
        elif a["modo"] == "vhub":
            hecho.append(f"{a['app']}: {bajar_y_configurar()}")
        elif a["modo"] == "zip":
            hecho.append(f"{a['app']}: {_bajar_e_instalar(a)}")
        elif a["modo"] in ("web", "descarga"):
            webbrowser.open(a["url"])
            hecho.append(f"{a['app']}: abrí {a['url']}")
        else:
            hecho.append(f"{a['app']}: es de celular, búscala en tu tienda de apps")
    bitacora("apps_perifericos", "aplicado", {"apps": [a["app"] for a in faltan]}, {}, "; ".join(hecho),
             origen="perifericos")
    return "\n".join(hecho)


def _enlace_oficial(a):
    """V HUB: el zip que publica hoy el catálogo oficial. Si el catálogo no responde, el enlace ya comprobado."""
    if a.get("modo") != "vhub" or not a.get("catalogo"):
        return a["zip"]
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(a["catalogo"], headers={"User-Agent": "Mozilla/5.0"}),
                                    timeout=30) as r:
            datos = json.loads(r.read().decode("utf-8"))
        for item in datos.get("data") or []:
            url = item.get("url") or ""
            if item.get("type") == 4 and url.lower().endswith(".zip") and "vhub" in url.lower():
                return url
    except Exception:  # noqa: BLE001 - sin catálogo se usa el enlace oficial ya visto
        pass
    return a["zip"]


def _bajar_e_instalar(a):
    """Para usuarios que no saben descargar (2026-12-10): baja el .zip del enlace OFICIAL a su propia carpeta, lo
    descomprime, comprueba que el instalador esté firmado (Authenticode válido y del firmante esperado) y lo abre.
    El usuario solo da "Siguiente" y acepta el permiso de Windows. Si la firma no cuadra, NO lo abre."""
    import os
    import shutil
    import urllib.request
    import zipfile
    from uuid import uuid4
    from pathlib import Path
    carpeta = Path(os.environ["USERPROFILE"]) / "Downloads" / "MiSistema-drivers" / a["app"].split(" (")[0]
    if a.get("modo") == "vhub":
        if _vhub_instalado():
            return "V HUB ya está instalado."
        carpeta.mkdir(parents=True, exist_ok=True)
        carpeta /= f"instalacion-{uuid4().hex}"
        carpeta.mkdir()
    else:
        if carpeta.exists():
            shutil.rmtree(carpeta)
        carpeta.mkdir(parents=True)
    enlace = _enlace_oficial(a)
    archivo = carpeta / Path(enlace).name
    try:
        with urllib.request.urlopen(urllib.request.Request(enlace, headers={"User-Agent": "Mozilla/5.0"}),
                                    timeout=300) as r, open(archivo, "wb") as out:
            shutil.copyfileobj(r, out)
        with zipfile.ZipFile(archivo) as z:
            z.extractall(carpeta / "x")
    except Exception as e:  # noqa: BLE001
        if a.get("modo") == "vhub":
            return f"No pude descargar o descomprimir V HUB ({e.__class__.__name__})."
        import webbrowser
        webbrowser.open(a["url"])
        return f"no pude descargarla ({e.__class__.__name__}); abrí su página oficial"
    exes = sorted((carpeta / "x").rglob("*.exe"), key=lambda p: p.stat().st_size, reverse=True)
    if not exes:
        return f"el archivo no trae instalador; quedó en {carpeta}"
    ruta_ps = str(exes[0]).replace("'", "''")
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $s=Get-AuthenticodeSignature -LiteralPath "
                        f"'{ruta_ps}'; \"$($s.Status)|$($s.SignerCertificate.Subject)\""],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                       creationflags=sensores.SIN_VENTANA)
    estado, _, firmante = r.stdout.strip().partition("|")
    if estado != "Valid" or a.get("firma", "") not in firmante:
        return f"NO lo abrí: la firma no es la esperada ({estado}). Quedó en {carpeta} para revisarlo."
    if a.get("modo") == "vhub":
        if _vhub_instalado():
            return f"descargado y firma comprobada ({exes[0].name}); V HUB ya estaba instalado"
        return _instalar_vhub(exes[0])
    os.startfile(str(exes[0]))
    return f"descargada, firma comprobada; abrí el instalador ({exes[0].name}): dale Siguiente y Sí al permiso"


def _vhub_instalado():
    from pathlib import Path
    import os
    return any((Path(os.environ[clave]) / "VGN VHUB" / "VGN VHUB.exe").is_file()
               for clave in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if clave in os.environ)


def _instalar_vhub(exe):
    """Instala V HUB en silencio (NSIS /S). Si Windows pide permiso, lo lanza elevado y espera."""
    r = subprocess.run([str(exe), "/S"], capture_output=True, timeout=300, creationflags=sensores.SIN_VENTANA)
    if r.returncode == 0 and _vhub_instalado():
        return "instalado en silencio"
    ruta_ps = str(exe).replace("'", "''")
    elevado = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$p=Start-Process -FilePath '{ruta_ps}' -ArgumentList '/S' -Verb RunAs -Wait -PassThru "
         "-ErrorAction Stop; exit $p.ExitCode"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        creationflags=sensores.SIN_VENTANA)
    if elevado.returncode == 0 and _vhub_instalado():
        return "instalado en silencio"
    return "no pude instalarlo en silencio"


def bajar_y_configurar():
    """Baja V HUB, lo instala si falta y configura el Neon75 HE. Sin pedirle clics al usuario."""
    from . import vhub_teclado
    app = next(a for a in APPS if a["busca"] == "neon75")
    if not vhub_teclado._rutas():
        return "No encontré un Neon75 HE conectado por HID."
    if _vhub_instalado():
        return vhub_teclado.configurar()
    try:
        instalacion = _bajar_e_instalar(app)
    except (OSError, subprocess.SubprocessError) as e:
        return f"No pude completar la instalación de V HUB: {e}"
    if not _vhub_instalado():
        return instalacion
    return f"V HUB: {instalacion}. {vhub_teclado.configurar()}"