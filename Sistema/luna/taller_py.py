"""Los Py que Luna (Ollama) escribe para ESTA PC: revisión y ejecución (2026-12-21, usuario: "que cree sus propios Py").

Solo leen. El código se revisa SIN correrlo: solo pasan los módulos, funciones y atributos de estas listas; no hay forma
de abrir archivos, usar internet, lanzar programas ni cerrar procesos. Además de psutil tiene los sensores ya hechos:
  gpu() discos() chips() probar(cual) consulta(clase, ...) registro(cual)
"""
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MODULOS = {"psutil", "math", "statistics", "datetime", "json", "re", "collections", "platform", "time"}
FUNCIONES = {"gpu", "discos", "consulta", "registro", "chips", "probar"}
NOMBRES = set("""print len sum min max round sorted range enumerate zip int float str list dict set tuple bool abs any all
map filter isinstance reversed True False None Exception ValueError KeyError TypeError ZeroDivisionError IndexError
""".split()) | FUNCIONES
ATRIBUTOS = set("""
cpu_percent cpu_count cpu_freq cpu_times virtual_memory swap_memory disk_usage disk_partitions disk_io_counters
net_io_counters net_if_stats sensors_battery boot_time process_iter pids Error NoSuchProcess AccessDenied percent total
used free available device mountpoint fstype opts current max min bytes_sent bytes_recv read_bytes write_bytes isup speed
info rss vms name pid memory_info memory_percent create_time status num_threads secsleft power_plugged user system idle
split strip lstrip rstrip lower upper title replace join startswith endswith append extend insert get items keys values
sort count index update add copy ljust rjust center zfill isdigit
now today fromtimestamp fromisoformat strftime strptime isoformat timedelta datetime date days seconds total_seconds
hour minute weekday year month day time sleep monotonic floor ceil sqrt mean median stdev dumps loads findall search sub
match group groups Counter defaultdict most_common release version processor machine
""".split())
PROHIBIDOS = (ast.ClassDef, ast.AsyncFunctionDef, ast.AsyncFor, ast.AsyncWith, ast.Await, ast.With, ast.Global,
              ast.Nonlocal, ast.Delete, ast.Yield, ast.YieldFrom)


def revisar(codigo):
    """None si está permitido; si no, el motivo."""
    if not str(codigo).strip() or len(codigo) > 5000:
        return "el código está vacío o pasa de 5000 caracteres."
    try:
        arbol = ast.parse(codigo)
    except (SyntaxError, ValueError) as e:
        return f"error de sintaxis: {e}"
    propios = set()
    for n in ast.walk(arbol):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            nombres = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
            if getattr(n, "level", 0) or any(x not in MODULOS for x in nombres):
                return f"solo se puede importar: {', '.join(sorted(MODULOS))}. gpu(), discos(), chips(), probar(), consulta() y registro() ya están."
            if isinstance(n, ast.ImportFrom) and any(a.name not in ATRIBUTOS for a in n.names):
                return f"no se permite importar {', '.join(a.name for a in n.names)}."
            propios |= {(a.asname or a.name) for a in n.names}
        elif isinstance(n, ast.FunctionDef):
            if n.decorator_list:
                return "sin decoradores."
            propios.add(n.name)
        elif isinstance(n, ast.arg):
            propios.add(n.arg)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            propios.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            propios.add(n.id)
    if propios & FUNCIONES:
        return "no uses gpu, discos, chips, probar, consulta ni registro como nombre de variable."
    for n in ast.walk(arbol):
        if isinstance(n, PROHIBIDOS) or type(n).__name__ == "Match":
            return f"no se permite {type(n).__name__}."
        if isinstance(n, ast.Attribute):
            if n.attr not in ATRIBUTOS:
                return f"no se permite .{n.attr}"
            if not isinstance(n.ctx, ast.Load):
                return "no se permite cambiar propiedades de objetos."
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in NOMBRES | propios:
            return f"{n.id} no existe o no se permite."
        if any(str(x).startswith("_") and x != "_" for x in (getattr(n, "id", ""), getattr(n, "arg", "") or "",
                                                             getattr(n, "name", "") or "")):
            return "no se permiten nombres que empiezan con _."
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "__" in n.value:
            return "no se permite __ en textos."
        if isinstance(n, ast.Call) and any(k.arg in ("file", "default", "cls", "object_hook") for k in n.keywords):
            return "ese parámetro no se permite."
    return None


# Lo que corre antes del código de Luna. Aquí sí hay subprocess e imports; su código no los ve.
CORREDOR = r'''
import json, re, subprocess, sys
RAIZ, ARCHIVO = sys.argv[1], sys.argv[2]
sys.path.insert(0, RAIZ)
sys.stdout.reconfigure(encoding="utf-8")
SIN = 0x08000000 if sys.platform == "win32" else 0

def _num(x):
    try:
        return float(x)
    except ValueError:
        return None

def gpu():
    c = "name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,driver_version"
    r = subprocess.run(["nvidia-smi", "--query-gpu=" + c, "--format=csv,noheader,nounits"], capture_output=True,
                       text=True, timeout=15, creationflags=SIN)
    if r.returncode or not r.stdout.strip():
        return {}
    v = [x.strip() for x in r.stdout.splitlines()[0].split(",")]
    return {"nombre": v[0], "temperatura_c": _num(v[1]), "uso_pct": _num(v[2]), "vram_usada_mb": _num(v[3]),
            "vram_total_mb": _num(v[4]), "watts": _num(v[5]), "driver": v[6]}

def discos():
    import psutil
    salida = []
    for p in psutil.disk_partitions():
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        salida.append({"letra": p.mountpoint[:2], "libre_gb": round(u.free / 2**30, 1), "usado_gb": round(u.used / 2**30, 1),
                       "total_gb": round(u.total / 2**30, 1), "usado_pct": u.percent})
    return salida

def consulta(clase, *propiedades):
    if not re.fullmatch(r"(Win32|MSFT|CIM)_\w+", clase) or not all(re.fullmatch(r"\w+", p) for p in propiedades):
        raise ValueError("clase o propiedad no válida")
    if clase in ("Win32_Environment", "Win32_StartupCommand") or "CommandLine" in propiedades:
        raise ValueError("no se permite: puede traer claves")
    ns = "root/Microsoft/Windows/Storage" if clase.startswith("MSFT_") else "root/cimv2"
    props = ",".join(propiedades) or "Name,Caption,Status"
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress -Depth 3 -InputObject @(Get-CimInstance "
        f"-Namespace {ns} -ClassName {clase} -ErrorAction Stop | Select-Object -First 200 {props})"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=SIN)
    if r.returncode or not r.stdout.strip():
        raise ValueError(f"no pude consultar {clase}")
    return json.loads(r.stdout)

def registro(cual, buscar=""):
    import contextlib, io
    from luna import nucleo, registros_ia
    with contextlib.redirect_stdout(io.StringIO()):
        return registros_ia.leer(nucleo.cargar_config(), cual, buscar)

def chips():
    from luna import nucleo, pruebas_reales
    return {f"{n} ({i})": v for i, (n, v) in pruebas_reales.chips(nucleo.cargar_config()).items() if v is not None}

def probar(cual):
    from luna import nucleo, pruebas_reales
    if cual in pruebas_reales.A_PEDIDO:  # nada de encender el micrófono o la cámara desde un script o una vigía
        raise ValueError("sonido, microfono y camara van por pedir_sistema area=aparatos, solo si el usuario lo pide")
    r = pruebas_reales.correr(nucleo.cargar_config(), (cual,))
    if not r:
        raise ValueError("cual es wifi, bluetooth, internet, usb, memoria, video o placa")
    return pruebas_reales.lineas(r)[0]

codigo = open(ARCHIVO, encoding="utf-8").read()
try:
    exec(compile(codigo, "herramienta.py", "exec"), {"__name__": "herramienta", "gpu": gpu, "discos": discos,
                                                      "consulta": consulta, "registro": registro,
                                                      "chips": chips, "probar": probar})
except Exception as e:
    linea = getattr(e.__traceback__.tb_next, "tb_lineno", "?")
    print(f"[fallo] línea {linea}: {type(e).__name__}: {e}")
    sys.exit(4)
'''


def correr(codigo, tiempo=60):
    """(ok, salida)."""
    import re
    raiz = Path(__file__).resolve().parents[1]
    entorno = {k: v for k, v in os.environ.items() if not re.search(r"key|token|secret|passw|credential", k, re.I)}
    exe = Path(sys.executable).with_name("python.exe" if os.name == "nt" else "python")
    with tempfile.TemporaryDirectory(prefix="luna-taller-") as d:
        corredor, archivo = Path(d) / "corredor.py", Path(d) / "herramienta.txt"
        corredor.write_text(CORREDOR, encoding="utf-8")
        archivo.write_text(codigo, encoding="utf-8")
        try:
            r = subprocess.run([str(exe if exe.is_file() else sys.executable), "-I", str(corredor), str(raiz), str(archivo)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=tiempo, cwd=d,
                               stdin=subprocess.DEVNULL, env=entorno, creationflags=0x08000000 if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            return False, f"tardó más de {tiempo} s."
    salida = (r.stdout or "").strip()
    return r.returncode == 0 and bool(salida), (salida or (r.stderr or "").strip()[-400:] or "no imprimió nada")[:2600]
