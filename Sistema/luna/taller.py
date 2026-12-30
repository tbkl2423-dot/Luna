"""Taller: aquí Luna (el modelo de Ollama) CREA sus herramientas para ESTA PC (2026-12-21, usuario: "ollama debe crear
las herramientas para cada pc, no elegir" y "ollama es luna").

El modelo escribe PowerShell; este módulo no decide qué hacer, solo cuida que sea seguro:
  - revisar(): analiza el código SIN correrlo (árbol sintáctico de PowerShell) contra listas de lo permitido.
      leer    -> solo comandos que no pueden cambiar nada. Corre sin preguntar.
      cambiar -> además registro, servicios y plan de energía, con destinos escritos literalmente: así el código guarda
                 el valor anterior y puede deshacerlo. SIEMPRE pide s/N mostrando el código.
  - Lo que no está en las listas no corre: ni borrar archivos, ni descargar, ni ejecutar programas.

Cada PC tiene su carpeta (id del equipo): en otra computadora Luna empieza vacía y crea las suyas.
"""
import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from .herramientas import sistema

ANALIZADOR = Path(__file__).with_name("revisar_ps.ps1")
MAX_SALIDA = 2600
TIEMPO_S = 45

LEER = {c.lower() for c in """
Get-CimInstance Get-WmiObject Get-Process Get-Service Get-Counter Get-WinEvent Get-EventLog Get-Volume Get-Disk
Get-PhysicalDisk Get-StorageReliabilityCounter Get-Partition Get-PSDrive Get-NetAdapter Get-NetAdapterStatistics
Get-NetIPAddress Get-NetIPConfiguration Get-NetRoute Get-NetTCPConnection Get-DnsClientServerAddress
Get-ItemProperty Get-ItemPropertyValue Get-Item Get-ChildItem Test-Path Get-ScheduledTask Get-ScheduledTaskInfo
Get-AppxPackage Get-HotFix Get-PnpDevice Get-PnpDeviceProperty Get-ComputerInfo Get-Date Get-Culture Get-TimeZone
Get-Uptime Get-MpComputerStatus Get-BitLockerVolume Get-WindowsDriver Get-Package Get-Command Get-Member Get-Random
Get-Unique Test-Connection Test-NetConnection Select-Object Where-Object ForEach-Object Sort-Object Group-Object
Measure-Object Measure-Command Compare-Object Format-Table Format-List Format-Wide Out-String Out-Null Out-Default
Write-Output Write-Host ConvertTo-Json ConvertTo-Csv ConvertFrom-Json ConvertFrom-Csv ConvertFrom-StringData
Select-String New-TimeSpan Join-Path Split-Path Start-Sleep nvidia-smi nvidia-smi.exe systeminfo systeminfo.exe
""".split()}
METODOS = {m.lower() for m in """
ToString Trim TrimStart TrimEnd Split Replace Substring ToLower ToUpper Contains StartsWith EndsWith IndexOf PadLeft
PadRight Join Format IsNullOrEmpty IsNullOrWhiteSpace Round Floor Ceiling Max Min Abs Truncate Pow Sqrt AddDays AddHours
AddMinutes AddSeconds AddMonths ToLocalTime ToUniversalTime FromSeconds FromMinutes FromHours FromMilliseconds
ToDateTime ParseExact Parse GetValueOrDefault ContainsKey Subtract
""".split()}
TIPOS = {t.lower() for t in """
int int32 int64 long uint32 uint64 double single float decimal string bool char byte array hashtable ordered math
datetime timespan pscustomobject psobject object version regex string[] int[] object[] double[] switch void convert
System.Math System.String System.DateTime System.TimeSpan System.Convert System.Int32 System.Int64 System.Double
""".split()}
VARIABLES_ENV = {"computername", "username", "userprofile", "localappdata", "appdata", "programfiles",
                 "programfiles(x86)", "programdata", "systemroot", "windir", "systemdrive", "processor_architecture",
                 "number_of_processors", "temp"}
REGISTRO = {"set-itemproperty", "new-itemproperty"}
SERVICIOS = {"set-service", "start-service", "stop-service", "restart-service"}
ENERGIA = {"powercfg", "powercfg.exe"}
APARATOS = {"pnputil", "pnputil.exe"}
# Ni con s/N: seguridad de Windows, arranque automático y piezas sin las que la PC no enciende o no se protege.
REG_VEDADO = re.compile(r"defender|\\policies\\|\\run(once)?(\\|$)|winlogon|image file execution|\\lsa(\\|$)|safeboot|"
                        r"bootexecute|session manager|\\services\\|\\sam(\\|$)|\\security(\\|$)|appinit|\\classes\\|"
                        r"firewall|\\system\\setup|windowsupdate|environment", re.I)
# Ajustes de HKLM que Luna sí puede cambiar, con administrador, y SOLO a estos valores (valor: cómo queda).
# - Inicio rápido (2026-12-27, usuario: "ollama debe configurar el inicio rapido o quitarlo").
# - Reserva de CPU de MMCSS (2026-12-29, de un video que pasó el usuario). Microsoft: por debajo de 10 Windows usa 20 (ponerlo en
#   0 no sirve), redondea a decenas y 100 lo apaga. learn.microsoft.com/windows/win32/procthread/multimedia-class-scheduler-service
AJUSTES_ADMIN = {
    (r"hklm:\system\currentcontrolset\control\session manager\power", "hiberbootenabled"): {
        "titulo": "Inicio rápido de Windows", "normal": 1,
        "valores": {"0": "QUITADO: siempre apaga por completo", "1": "PUESTO"}},
    (r"hklm:\software\microsoft\windows nt\currentversion\multimedia\systemprofile", "systemresponsiveness"): {
        "titulo": "CPU reservada para tareas de fondo (SystemResponsiveness)", "normal": 20,
        "valores": {"10": "en 10 %: lo mínimo que acepta Windows, deja más para juegos y audio",
                    "20": "en 20 %, como viene Windows"}},
}
SERV_VEDADO = re.compile(r"^(windefend|wdnissvc|sense|mpssvc|bfe|wuauserv|usosvc|trustedinstaller|rpcss|rpceptmapper|"
                         r"dcomlaunch|lsm|samss|eventlog|winmgmt|cryptsvc|securityhealthservice|wscsvc|profsvc|"
                         r"schedule|power|plugplay|lanmanworkstation|dhcp|dnscache|nsi|gpsvc|coremessagingregistrar|"
                         r"brokerinfrastructure|systemeventsbroker|keyiso|vaultsvc|netprofm|nlasvc)$", re.I)


def id_pc():
    """Identifica el equipo sin guardar el dato original (solo un resumen)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
            crudo = winreg.QueryValueEx(k, "MachineGuid")[0]
    except (ImportError, OSError):
        crudo = platform.node()
    return hashlib.sha256(f"luna:{crudo}".encode()).hexdigest()[:12]


def carpeta():
    c = sistema.CARPETA / "herramientas_ia" / id_pc()
    c.mkdir(parents=True, exist_ok=True)
    return c


def _ps(argumentos, tiempo=TIEMPO_S):
    entorno = {k: v for k, v in os.environ.items() if not re.search(r"key|token|secret|passw|credential", k, re.I)}
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", *argumentos],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=tiempo,
                          stdin=subprocess.DEVNULL, env=entorno, creationflags=0x08000000 if os.name == "nt" else 0)


def _con_archivo(texto, argumentos=(), tiempo=TIEMPO_S, analizar=False):
    with tempfile.TemporaryDirectory(prefix="luna-taller-") as d:
        ruta = Path(d) / "herramienta.ps1"
        ruta.write_text(texto, encoding="utf-8" if analizar else "utf-8-sig")
        if analizar:
            return _ps(["-File", str(ANALIZADOR), "-Archivo", str(ruta)], tiempo)
        return _ps(["-File", str(ruta), *argumentos], tiempo)


def _lista(x):
    return x if isinstance(x, list) else [] if x is None else [x]


# ---------------------------------------------------------------- revisión (no ejecuta)
def analizar(codigo):
    r = _con_archivo(codigo, analizar=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"errores": [f"no se pudo analizar: {(r.stderr or r.stdout)[:200]}"]}


def _argumentos(comando, posicionales):
    """{parámetro: valor literal}. None si algo no es literal o el parámetro no se reconoce."""
    datos, libres, espera = {}, list(posicionales), None
    for e in _lista(comando.get("elementos")):
        if e["tipo"] == "parametro":
            if espera:
                datos[espera] = True
            if e.get("arg") is not None:
                return None  # -Name:valor: se pide la forma normal
            espera = e["valor"].lower()
            continue
        valor = e["valor"] if e["tipo"] in ("constante", "StringConstantExpressionAst") else None
        clave = espera or (libres.pop(0) if libres else None)
        if clave is None:
            return None
        if clave in libres:
            libres.remove(clave)
        datos[clave] = valor
        espera = None
    if espera:
        datos[espera] = True
    return datos


def ajuste_admin(ruta, nombre):
    """Su ficha en AJUSTES_ADMIN, o None."""
    return AJUSTES_ADMIN.get((str(ruta).rstrip("\\").lower(), str(nombre).lower()))


def valor_puesto(codigo):
    return str((_argumentos(_lista(analizar(codigo).get("comandos"))[-1], ("path", "name", "value")) or {}).get("value"))


def _admin(objetivos):
    return any(o["tipo"] == "registro" and ajuste_admin(o["ruta"], o["nombre"]) for o in objetivos)


def _cambio(c):
    """(objetivo, error) de un comando que cambia algo. El objetivo permite guardar el valor anterior."""
    n = c["nombre"].lower()
    if n in REGISTRO:
        a = _argumentos(c, ("path", "name", "value"))
        permitidos = {"path", "name", "value", "type", "propertytype", "force", "erroraction"}
        if a is None or set(a) - permitidos or not isinstance(a.get("path"), str) or not isinstance(a.get("name"), str):
            return None, f"{c['nombre']}: usa -Path, -Name y -Value con la ruta y el nombre escritos literalmente."
        ruta = a["path"].replace("/", "\\")
        if not re.match(r"HK(CU|LM):\\", ruta, re.I) or re.search(r"[*?\[\]]|\.\.", ruta + a["name"]):
            return None, f"{c['nombre']}: solo rutas exactas de HKCU:\\ o HKLM:\\."
        if ficha := ajuste_admin(ruta, a["name"]):
            if str(a.get("value")) not in ficha["valores"]:
                return None, f"{a['name']} solo puede valer " + " o ".join(f"{v} ({q})" for v, q in ficha["valores"].items()) + "."
            return {"tipo": "registro", "ruta": ruta, "nombre": a["name"]}, None
        if REG_VEDADO.search(ruta):
            return None, f"no se permite tocar {ruta} (seguridad o arranque de Windows)."
        return {"tipo": "registro", "ruta": ruta, "nombre": a["name"]}, None
    if n in SERVICIOS:
        a = _argumentos(c, ("name",))
        if a is None or set(a) - {"name", "startuptype", "erroraction"} or not isinstance(a.get("name"), str):
            return None, f"{c['nombre']}: usa -Name con el nombre exacto (y -StartupType)."
        if not re.fullmatch(r"[\w .\-]+", a["name"]) or SERV_VEDADO.match(a["name"]):
            return None, f"no se permite tocar el servicio {a['name']}."
        return {"tipo": "servicio", "nombre": a["name"]}, None
    valores = [e.get("valor") for e in _lista(c.get("elementos"))]
    if n in APARATOS:
        if any(e["tipo"] not in ("constante", "StringConstantExpressionAst") for e in _lista(c.get("elementos"))):
            return None, "pnputil: escribe todo literalmente, sin variables."
        orden = str(valores[0]).lower() if valores else ""
        if orden == "/scan-devices" and len(valores) == 1:
            return {"tipo": "aparato", "id": ""}, None
        if orden != "/restart-device" or len(valores) != 2:
            return None, 'pnputil: solo se permite /restart-device "ID" y /scan-devices.'
        from . import aparatos
        malos = aparatos.fallando()
        if str(valores[1]).lower() not in [x.lower() for x in malos]:
            return None, "pnputil: solo se reinicia un aparato que esté fallando ahora: " + (", ".join(malos) or "ninguno")
        return {"tipo": "aparato", "id": str(valores[1])}, None
    if len(valores) == 2 and str(valores[0]).lower() in ("/setactive", "-setactive", "/s", "setactive", "s") \
            and re.fullmatch(r"[0-9a-f-]{36}|scheme_\w+", str(valores[1]), re.I):
        return {"tipo": "energia"}, None
    return None, "powercfg: solo se permite /setactive con el GUID del plan."


def es_python(codigo):
    """Luna escribe Py; PowerShell queda para los cambios. Se distingue por el código, no por lo que diga el modelo."""
    import ast
    try:
        ast.parse(codigo)
    except (SyntaxError, ValueError):
        return bool(re.search(r"^\s*(import |from \w+ import |print\(|def |for \w+.* in .*:)", codigo, re.M)) and "$" not in codigo
    return bool(re.search(r"\bprint\s*\(|^\s*import ", codigo, re.M))


def revisar(codigo, tipo):
    """(error, objetivos). error = None si el código está permitido para ese tipo."""
    if tipo == "leer" and es_python(str(codigo)):
        from . import taller_py
        return taller_py.revisar(codigo), []
    if tipo not in ("leer", "cambiar"):
        return "tipo debe ser 'leer' o 'cambiar'.", []
    if not str(codigo).strip() or len(codigo) > 4000:
        return "el código está vacío o pasa de 4000 caracteres.", []
    a = analizar(codigo)
    if _lista(a.get("errores")):
        return "error de sintaxis: " + "; ".join(map(str, _lista(a["errores"])[:3])), []
    if _lista(a.get("prohibido")):
        return "no se permite: " + ", ".join(a["prohibido"]) + " (ni redirigir a archivos, ni funciones, ni clases).", []
    objetivos = []
    for c in _lista(a.get("comandos")):
        n = (c.get("nombre") or "").lower()
        if not n or c.get("punto"):
            return "no se permiten comandos dinámicos (& $variable o . archivo).", []
        elementos = _lista(c.get("elementos"))
        params = {e["valor"].lower() for e in elementos if e["tipo"] == "parametro"}
        if any(p.startswith(("comp", "cims", "cred", "conn", "asjob", "outv", "outb", "pipelinev")) for p in params
               if p != "completed"):
            return f"{c['nombre']}: no se permiten equipos remotos, credenciales ni esos parámetros.", []
        if n in LEER:
            if n == "foreach-object":  # «| ForEach-Object Kill» llama un método por su nombre
                if any(p.startswith("m") or p.startswith("a") for p in params) or not elementos or any(
                        e["tipo"] != "ScriptBlockExpressionAst" for e in elementos if e["tipo"] != "parametro"):
                    return "ForEach-Object solo con un bloque { ... }.", []
            if n in ("test-connection", "test-netconnection") and any(
                    e["tipo"] not in ("parametro", "constante", "StringConstantExpressionAst") for e in elementos):
                return f"{c['nombre']}: el destino va escrito literalmente.", []
            if n.startswith("nvidia-smi") and any(
                    not re.fullmatch(r"[\"']?(--(query|format)[\w.,=\- ]*|-q|-L)[\"']?", str(e.get("texto") or f"-{e.get('valor')}"))
                    for e in elementos):
                return "nvidia-smi: solo consultas (--query-gpu=... --format=...).", []
            if n.startswith("nvidia-smi") and "noheader" in str(elementos):  # sin títulos volteó usada y total
                return "nvidia-smi: usa --format=csv (sin noheader) para que cada dato salga con su título.", []
            if n.startswith("systeminfo") and elementos:
                return "systeminfo va sin argumentos.", []
            continue
        if n in REGISTRO | SERVICIOS | ENERGIA | APARATOS:
            if tipo == "leer":
                return f"{c['nombre']} cambia la PC: crea la herramienta con tipo 'cambiar'.", []
            objetivo, error = _cambio(c)
            if error:
                return error, []
            objetivos.append(objetivo)
            continue
        return f"el comando {c['nombre']} no está permitido.", []
    for m in _lista(a.get("metodos")):
        if not m or m.lower() not in METODOS:
            return f"el método .{m}() no está permitido.", []
    for t in _lista(a.get("tipos")):
        if t.lower() not in TIPOS:
            return f"el tipo [{t}] no está permitido.", []
    if _lista(a.get("asigna")):
        return f"no se permite asignar propiedades de objetos ({a['asigna'][0]}).", []
    for v in _lista(a.get("variables")):
        if v and v.lower().startswith("env:") and v[4:].lower() not in VARIABLES_ENV:
            return f"no se permite leer ${v}.", []
        if v and ":" in v and not re.match(r"(env|script|global|local):", v, re.I):
            return f"no se permite ${v}.", []
    for s in _lista(a.get("textos")):
        if s and re.match(r"[\\/]{2}(?![.?][\\/])|\s*env:", s, re.I):
            return "no se permiten rutas de red ni la unidad Env:.", []
    clases = {o["tipo"] == "aparato" for o in objetivos}
    if len(clases) > 1:
        return "un arreglo de aparatos va solo, sin otros cambios.", []
    if _admin(objetivos) and len({(o["tipo"], o.get("ruta"), o.get("nombre")) for o in objetivos}) > 1:
        return "un ajuste de administrador va solo, sin otros cambios.", []
    if tipo == "cambiar" and not objetivos:
        return "no cambia nada: usa tipo 'leer', o cambia el registro, un servicio o el plan de energía.", []
    return None, objetivos


# ---------------------------------------------------------------- correr, respaldar y deshacer
def correr(codigo):
    """(ok, salida)."""
    if es_python(codigo):
        from . import taller_py
        return taller_py.correr(codigo)
    previo = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
              "$FormatEnumerationLimit=20\n")
    try:
        r = _con_archivo("& {\n" + previo + codigo + "\n} | Out-String -Width 180\nif ($Error.Count) { exit 3 }\n")
    except subprocess.TimeoutExpired:
        return False, f"tardó más de {TIEMPO_S} s."
    salida = re.sub(r"[ \t]+\n", "\n", r.stdout or "")
    salida = re.sub(r"\n{3,}", "\n\n", salida).strip()
    if not salida:
        return r.returncode == 0, (r.stderr or "").strip()[:500]
    salida = salida[:MAX_SALIDA]
    if r.returncode == 3 and r.stderr:
        salida += "\n[avisos] " + r.stderr.strip()[:300]
    return r.returncode in (0, 3), salida


ANTES_PS = r"""param($Datos)
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$lista = Get-Content -LiteralPath $Datos -Raw -Encoding UTF8 | ConvertFrom-Json
$r = foreach ($o in $lista) {
  if ($o.tipo -eq 'registro') {
    $k = Get-Item -LiteralPath $o.ruta -ErrorAction SilentlyContinue
    if ($k -and ($k.GetValueNames() -contains $o.nombre)) {
      [pscustomobject]@{tipo='registro';ruta=$o.ruta;nombre=$o.nombre;existia=$true;clase="$($k.GetValueKind($o.nombre))";valor=$k.GetValue($o.nombre,$null,'DoNotExpandEnvironmentNames')}
    } else { [pscustomobject]@{tipo='registro';ruta=$o.ruta;nombre=$o.nombre;existia=$false;clase='';valor=$null} }
  } elseif ($o.tipo -eq 'servicio') {
    $s = Get-CimInstance Win32_Service -Filter "Name='$($o.nombre)'"
    if (-not $s) { throw "No existe el servicio $($o.nombre)" }
    [pscustomobject]@{tipo='servicio';nombre=$o.nombre;inicio=$s.StartMode;estado=$s.State}
  } else { [pscustomobject]@{tipo='energia';plan=([regex]::Match((powercfg /getactivescheme),'[0-9a-f-]{36}').Value)} }
}
ConvertTo-Json -InputObject @($r) -Depth 5 -Compress
"""
DESHACER_PS = r"""param($Datos)
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$ErrorActionPreference='Stop'
$lista = Get-Content -LiteralPath $Datos -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($o in $lista) {
  if ($o.tipo -eq 'registro') {
    if ($o.existia) {
      $v = $o.valor; if ($o.clase -eq 'Binary') { $v = [byte[]]$v } elseif ($o.clase -eq 'MultiString') { $v = [string[]]$v }
      New-ItemProperty -LiteralPath $o.ruta -Name $o.nombre -Value $v -PropertyType $o.clase -Force | Out-Null
    } else { Remove-ItemProperty -LiteralPath $o.ruta -Name $o.nombre -ErrorAction SilentlyContinue }
    "$($o.ruta) $($o.nombre): restaurado"
  } elseif ($o.tipo -eq 'servicio') {
    $m = @{Auto='Automatic';Manual='Manual';Disabled='Disabled'}[$o.inicio]
    if ($m) { Set-Service -Name $o.nombre -StartupType $m }
    if ($o.estado -eq 'Running') { Start-Service -Name $o.nombre } else { Stop-Service -Name $o.nombre }
    "Servicio $($o.nombre): restaurado"
  } else { powercfg /setactive $o.plan; "Plan de energía: restaurado" }
}
"""


def _con_datos(script, datos):
    with tempfile.TemporaryDirectory(prefix="luna-taller-") as d:
        ruta = Path(d) / "datos.json"
        ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        return _con_archivo(script, ["-Datos", str(ruta)])


def leer_antes(objetivos):
    if objetivos and all(o["tipo"] == "aparato" for o in objetivos):
        return objetivos  # reiniciar un aparato no guarda valores: se comprueba después
    r = _con_datos(ANTES_PS, objetivos)
    if r.returncode:
        raise RuntimeError(f"no pude guardar el valor anterior: {(r.stderr or '').strip()[:200]}")
    return _lista(json.loads(r.stdout))


CLAVES_REALES = (r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                 r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", r"Software\Microsoft\Windows\DWM",
                 r"Software\Microsoft\GameBar", r"System\GameConfigStore")


def ajustes_reales():
    """Los ajustes que SÍ existen en este Windows, con su valor: Luna escoge de aquí en vez de adivinar nombres."""
    import winreg
    lineas = []
    for clave in CLAVES_REALES:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
                pares = [winreg.EnumValue(k, i)[:2] for i in range(min(45, winreg.QueryInfoKey(k)[1]))]
        except OSError:
            continue
        lineas.append(f"HKCU:\\{clave}: " + ", ".join(f"{n}={v}" for n, v in pares if isinstance(v, int)))
    return "\n".join(lineas)[:1900]


def huella(codigo):
    return hashlib.sha256(codigo.encode("utf-8")).hexdigest()[:16]


def cambiar(h):
    """Corre una herramienta de cambio ya confirmada: respaldo -> cambio -> comprobación. Texto para el usuario."""
    error, objetivos = revisar(h["codigo"], "cambiar")
    if error:
        return False, f"No la corrí: {error}"
    if objetivos[0]["tipo"] == "aparato":
        from . import aparatos
        try:
            salida = sistema.como_admin(h["codigo"])[0]
        except PermissionError as e:
            return False, f"{e} No cambié nada."
        bien, texto = aparatos.comprobar()
        sistema.bitacora(f"ia:{h['nombre']}", "aplicado" if bien else "falló", {"codigo": h["codigo"]}, None, salida, origen="luna")
        return bien, texto
    try:
        antes = leer_antes(objetivos)
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
        return False, f"No cambié nada: {e}"
    if _admin(objetivos):
        try:
            ok, salida = True, sistema.como_admin(h["codigo"])[0]
        except PermissionError as e:
            return False, f"{e} No cambié nada."
    else:
        ok, salida = correr(h["codigo"])
    despues = leer_antes(objetivos)
    if despues != antes and h["nombre"] in guardadas():  # ya la aprobaste y funcionó: la puede volver a proponer
        h = {**h, "aplicada": True}
        (carpeta() / f"{h['nombre']}.json").write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    if despues == antes:
        sistema.bitacora(f"ia:{h['nombre']}", "falló", {"codigo": h["codigo"]}, origen="luna")
        return False, "No cambió nada en Windows" + (f": {salida}" if salida else " (¿ya estaba así o pide administrador?).")
    with (carpeta() / "cambios.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"fecha": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "nombre": h["nombre"], "antes": antes},
                           ensure_ascii=False) + "\n")
    sistema.bitacora(f"ia:{h['nombre']}", "aplicado", {"codigo": h["codigo"]}, antes=antes, origen="luna")
    return ok, (f"Hecho: {h['descripcion']}\n{salida}\nPara regresarlo: luna herramientas deshacer").replace("\n\n", "\n")


def deshacer():
    """Regresa el último cambio hecho con una herramienta creada por Luna."""
    ruta = carpeta() / "cambios.jsonl"
    lineas = ruta.read_text(encoding="utf-8").splitlines() if ruta.is_file() else []
    if not lineas:
        return "No hay cambios míos que deshacer."
    ultimo = json.loads(lineas[-1])
    if _admin(ultimo["antes"]):
        o = ultimo["antes"][0]
        ficha = ajuste_admin(o["ruta"], o["nombre"])
        valor = int(o["valor"]) if o["existia"] else ficha["normal"]
        try:
            salida = sistema.como_admin(f"Set-ItemProperty -LiteralPath '{o['ruta']}' -Name '{o['nombre']}' -Value {valor}\n'{ficha['titulo']}: restaurado'")[0]
        except PermissionError as e:
            return f"{e} No deshice nada."
        if leer_antes(ultimo["antes"])[0]["valor"] != valor:
            return f"No pude deshacer {ultimo['nombre']}: {salida[:300]}"
    else:
        r = _con_datos(DESHACER_PS, ultimo["antes"])
        if r.returncode:
            return f"No pude deshacer {ultimo['nombre']}: {(r.stderr or '').strip()[:300]}"
        salida = r.stdout
    ruta.write_text("".join(x + "\n" for x in lineas[:-1]), encoding="utf-8")
    sistema.bitacora(f"ia:{ultimo['nombre']}", "deshecho", {}, origen="luna")
    return f"Regresé {ultimo['nombre']} ({ultimo['fecha']}).\n{salida.strip()}"


# ---------------------------------------------------------------- guardadas en esta PC
def nombre_valido(n):
    return re.sub(r"[^a-z0-9_]", "", re.sub(r"[\s-]+", "_", str(n).lower()))[:40]


def guardadas():
    salida = {}
    for f in sorted(carpeta().glob("*.json")):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
            salida[h["nombre"]] = h
        except (OSError, ValueError, KeyError):
            continue
    return salida


def reusables():
    """Las que Luna puede volver a usar: las de leer, y las de cambiar que ya aprobaste (no las que cancelaste)."""
    return {n: h for n, h in guardadas().items() if h["tipo"] == "leer" or h.get("aplicada")}


def guardar(nombre, descripcion, tipo, codigo):
    h = {"nombre": nombre, "descripcion": str(descripcion).strip()[:160], "tipo": tipo, "codigo": codigo,
         "huella": huella(codigo), "creada": f"{datetime.now():%Y-%m-%d %H:%M}"}
    (carpeta() / f"{nombre}.json").write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    if es_python(codigo):  # copia legible: lo que corre es el .json, revisado cada vez
        (carpeta() / f"{nombre}.py").write_text(f'"""{h["descripcion"]}\nLo escribió Luna para esta PC ({h["creada"]})."""\n{codigo}\n',
                                                encoding="utf-8")
    return h


def borrar(nombre):
    ruta = carpeta() / f"{nombre_valido(nombre)}.json"
    if not ruta.is_file():
        return f"No tengo la herramienta {nombre}."
    ruta.unlink()
    ruta.with_suffix(".py").unlink(missing_ok=True)
    if any(v["herramienta"] == nombre_valido(nombre) for v in vigias()):
        _guardar_vigias([v for v in vigias() if v["herramienta"] != nombre_valido(nombre)])
    return f"Borré la herramienta {nombre}."


# ---------------------------------------------------------------- vigías que crea Luna
CONDICIONES = ("mayor", "menor", "contiene")
_vigias = {"hilo": None, "visto": 0.0}


def _ruta_vigias():
    return carpeta() / "vigias.jsonl"


def vigias():
    try:
        return [json.loads(x) for x in _ruta_vigias().read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def _guardar_vigias(lista):
    ruta = _ruta_vigias()
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in lista), encoding="utf-8")
    os.replace(tmp, ruta)


def crear_vigia(herramienta, condicion, valor, mensaje, cada_min):
    """Luna deja una de sus herramientas de lectura vigilando. Solo avisa, nunca cambia nada."""
    h = guardadas().get(herramienta)
    if not h or h["tipo"] != "leer":
        return "ERROR: primero crea una herramienta tipo leer que imprima el dato, y usa su nombre."
    if condicion not in CONDICIONES:
        return "ERROR: condicion es mayor, menor o contiene."
    if condicion != "contiene":
        try:
            valor = float(str(valor).replace(",", "."))
        except ValueError:
            return "ERROR: para mayor o menor, valor es un número."
    try:
        cada = max(5, min(1440, int(float(cada_min))))
    except (TypeError, ValueError):
        cada = 15
    lista = [v for v in vigias() if v["herramienta"] != herramienta]
    if len(lista) >= 10:
        return "ERROR: ya hay 10 vigías; quita una con «luna herramientas borrar <nombre>»."
    v = {"herramienta": herramienta, "condicion": condicion, "valor": valor, "mensaje": str(mensaje)[:200],
         "cada_min": cada}
    _, salida = correr(h["codigo"])
    if condicion != "contiene" and not re.search(r"\d", salida):
        return f"ERROR: esa herramienta no imprime un número. Imprimió: {salida[:200]}"
    _guardar_vigias([*lista, v])
    return (f"Vigía creada: cada {cada} min corre {herramienta} y avisa si es {condicion} {valor}. Ahora imprime: "
            f"{salida[:200]}")


def cumple(v, salida):
    """Para mayor/menor cuenta el primer número que imprime la herramienta después de los dos puntos (o el primero)."""
    if v["condicion"] == "contiene":
        return str(v["valor"]).lower() in salida.lower()
    m = re.search(r":\s*(-?\d+(?:[.,]\d+)?)", salida) or re.search(r"(-?\d+(?:[.,]\d+)?)", salida)
    if not m:
        return False
    n = float(m[1].replace(",", "."))
    return n > v["valor"] if v["condicion"] == "mayor" else n < v["valor"]


def revisar_vigias(avisar, log=print, ahora=None):
    import time
    ahora = time.time() if ahora is None else ahora
    lista, mias, cambio = vigias(), guardadas(), False
    for v in lista:
        h = mias.get(v["herramienta"])
        if not h or ahora - v.get("ultima", 0) < v["cada_min"] * 60:
            continue
        v["ultima"], cambio = ahora, True
        if revisar(h["codigo"], "leer")[0]:
            continue
        ok, salida = correr(h["codigo"])
        pasa = ok and cumple(v, salida)
        if pasa and ahora - v.get("aviso", 0) > 3600:  # el mismo aviso, a lo más cada hora
            v["aviso"] = ahora
            log(f"vigía de Luna {v['herramienta']}: {v['mensaje']}")
            avisar(f"{v['mensaje']}\n{salida[:200]}")
    if cambio:
        nuevas = {v["herramienta"]: v for v in lista}  # si se agregó o quitó una mientras corría, se respeta
        _guardar_vigias([{**v, **{k: nuevas[v["herramienta"]][k] for k in ("ultima", "aviso")
                                  if k in nuevas.get(v["herramienta"], {})}} for v in vigias()])


def tick_vigias(log=print):
    import threading
    import time
    if time.monotonic() - _vigias["visto"] < 60 or (_vigias["hilo"] and _vigias["hilo"].is_alive()):
        return
    _vigias["visto"] = time.monotonic()
    if not vigias():
        return
    from . import centinela

    def trabajo():
        try:
            revisar_vigias(lambda t: centinela.notificar(t, "Luna: aviso"), log)
        except Exception as e:  # noqa: BLE001 - la vigía general sigue
            log(f"vigías de Luna: {type(e).__name__}: {e}")
    _vigias["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _vigias["hilo"].start()


PERFIL_PS = r"""
$c=Get-CimInstance Win32_ComputerSystem; $s=Get-CimInstance Win32_OperatingSystem; $p=Get-CimInstance Win32_Processor | Select-Object -First 1
"Windows: $($s.Caption) $($s.BuildNumber), idioma $($s.MUILanguages[0])"
"Equipo: $($c.Manufacturer) $($c.Model)"
"CPU: $($p.Name.Trim()); RAM: $([math]::Round($c.TotalPhysicalMemory/1GB)) GB"
"GPU: " + ((Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }) -join ', ')
"Discos: " + ((Get-PhysicalDisk | ForEach-Object { "$($_.FriendlyName) $($_.MediaType) $([math]::Round($_.Size/1GB)) GB" }) -join '; ')
"Bateria: " + [bool](Get-CimInstance Win32_Battery)
"nvidia-smi: " + [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
"""


def perfil_pc(rehacer=False):
    """Lo que Luna sabe de este equipo para escribir herramientas a su medida."""
    ruta = carpeta() / "perfil.txt"
    if ruta.is_file() and not rehacer:
        return ruta.read_text(encoding="utf-8")
    _, texto = correr(PERFIL_PS)
    if texto:
        ruta.write_text(texto, encoding="utf-8")
    return texto
