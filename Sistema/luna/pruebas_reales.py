"""¿De verdad funciona? Luna pone a trabajar cada pieza y mira el resultado (2026-12-27, usuario: "luna debe detectar los
errores porque windows detecta que está bien cuando probablemente no lo esté" y "los sensores no le deben preguntar a windows").

Aquí NO se usa el «OK» de Windows: el Wi-Fi tiene que captar redes, el Bluetooth oír señales, el disco devolver lo mismo que se
escribió y los chips de la placa dar valores sanos. Windows solo es el cable por el que pasa la orden.
Cada prueba devuelve (ok, texto): True funciona, False falla, None no se pudo saber (y se dice, nunca se da por bueno).
"""
import ctypes
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import sensores

SIN = sensores.SIN_VENTANA
CADA_H = 6
VIGENCIA_H = 2  # una falla probada hace más de esto ya no autoriza a reiniciar nada


# ---------------------------------------------------------------- Wi-Fi: que la antena capte redes
def _wlan():
    """[(nombre, terminó, señales nuevas, mejor dBm)] por tarjeta Wi-Fi, después de ordenarle un escaneo."""
    from ctypes import wintypes as w

    class Guid(ctypes.Structure):
        _fields_ = [("b", ctypes.c_ubyte * 16)]

    class Aviso(ctypes.Structure):
        _fields_ = [("fuente", w.DWORD), ("codigo", w.DWORD), ("tarjeta", Guid), ("largo", w.DWORD), ("datos", ctypes.c_void_p)]

    class Tarjeta(ctypes.Structure):
        _fields_ = [("id", Guid), ("nombre", ctypes.c_wchar * 256), ("estado", w.DWORD)]

    class Red(ctypes.Structure):  # WLAN_BSS_ENTRY
        _fields_ = [("largo_ssid", w.ULONG), ("ssid", ctypes.c_ubyte * 32), ("phy", w.ULONG), ("mac", ctypes.c_ubyte * 6),
                    ("tipo", ctypes.c_int), ("tipo_phy", ctypes.c_int), ("dbm", ctypes.c_long), ("calidad", w.ULONG),
                    ("region", ctypes.c_ubyte), ("periodo", w.USHORT), ("reloj", ctypes.c_uint64), ("oida", ctypes.c_uint64),
                    ("capacidad", w.USHORT), ("canal_khz", w.ULONG), ("n_rates", w.ULONG), ("rates", w.USHORT * 126),
                    ("ie_pos", w.ULONG), ("ie_largo", w.ULONG)]

    api = ctypes.WinDLL("wlanapi")
    manija, version, lista = w.HANDLE(), w.DWORD(), ctypes.c_void_p()
    if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(manija)):
        raise RuntimeError("no pude hablar con la tarjeta Wi-Fi")
    avisos, listo = {}, threading.Event()

    @ctypes.WINFUNCTYPE(None, ctypes.POINTER(Aviso), ctypes.c_void_p)
    def al_avisar(a, _):
        if a.contents.codigo in (7, 8):  # 7 = terminó el escaneo, 8 = falló
            avisos[bytes(a.contents.tarjeta.b)] = a.contents.codigo
            listo.set()
    salida = []
    try:
        api.WlanRegisterNotification(manija, 8, False, al_avisar, None, None, None)
        if api.WlanEnumInterfaces(manija, None, ctypes.byref(lista)):
            raise RuntimeError("no pude listar las tarjetas Wi-Fi")
        cuantas = w.DWORD.from_address(lista.value).value
        for t in (Tarjeta * cuantas).from_address(lista.value + 8):
            clave, inicio = bytes(t.id.b), int((time.time() + 11644473600) * 1e7)
            listo.clear()
            if api.WlanScan(manija, ctypes.byref(t.id), None, None, None):
                salida.append((t.nombre, False, 0, None))
                continue
            fin = time.time() + 12
            while clave not in avisos and time.time() < fin:
                listo.wait(0.5)
                listo.clear()
            redes = ctypes.c_void_p()
            codigo = api.WlanGetNetworkBssList(manija, ctypes.byref(t.id), None, 3, False, None, ctypes.byref(redes))
            if codigo:  # Windows 11 no deja ver las redes sin el permiso de ubicación
                salida.append((t.nombre, avisos.get(clave) == 7, None, None))
                continue
            n = w.DWORD.from_address(redes.value + 4).value
            nuevas = [r.dbm for r in (Red * n).from_address(redes.value + 8) if r.oida >= inicio]
            salida.append((t.nombre, avisos.get(clave) == 7, len(nuevas), max(nuevas, default=None)))
            api.WlanFreeMemory(redes)
        api.WlanFreeMemory(lista)
    finally:
        api.WlanCloseHandle(manija, None)  # también quita el aviso
    return salida


def wifi(antes=None, leer=_wlan):
    tarjetas = leer()
    if not tarjetas:
        return None, "no encontré ninguna tarjeta Wi-Fi que probar"
    nombre, termino, senales, dbm = tarjetas[0]
    if not termino:
        return False, f"{nombre}: le ordené buscar redes y no terminó"
    if senales is None:
        return None, f"{nombre}: buscó, pero Windows no me deja ver qué captó (permiso de ubicación)"
    if senales:
        return True, f"{nombre}: captó {senales} señales recién buscadas (la mejor, {dbm} dBm)"
    if antes:
        return False, f"{nombre}: no captó ninguna señal y antes sí captaba aquí mismo"
    return None, f"{nombre}: no captó ninguna señal; puede que no haya redes cerca"


# ---------------------------------------------------------------- Bluetooth: que oiga señales
def compilar(nombre):
    """nombre.cs (junto a este archivo) se compila una vez con el compilador que trae Windows (no se baja nada)."""
    fuente = Path(__file__).with_name(f"{nombre}.cs")
    destino = Path(os.environ["LOCALAPPDATA"]) / "Luna" / f"{nombre}.exe"
    if destino.is_file() and destino.stat().st_mtime >= fuente.stat().st_mtime:
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    win = Path(os.environ["WINDIR"])
    red, md = win / "Microsoft.NET" / "Framework64" / "v4.0.30319", win / "System32" / "WinMetadata"
    refs = [*(md / f"Windows.{x}.winmd" for x in ("Devices", "Foundation", "Storage", "Media")), red / "System.Drawing.dll", red / "System.Runtime.dll",
            red / "System.Runtime.WindowsRuntime.dll", red / "System.Runtime.InteropServices.WindowsRuntime.dll"]
    r = subprocess.run([str(red / "csc.exe"), "/nologo", "/platform:x64", f"/out:{destino}",
                        *[f"/r:{x}" for x in refs if x.is_file()], str(fuente)],
                       capture_output=True, text=True, errors="replace", timeout=90, creationflags=SIN)
    if r.returncode:
        raise RuntimeError(f"no pude preparar {nombre}: {r.stdout.strip()[:300]}")
    return destino


def _oir(ms):
    r = subprocess.run([str(compilar("oir_bluetooth")), str(ms)], capture_output=True, text=True, timeout=ms / 1000 + 30, creationflags=SIN)
    return json.loads(r.stdout)


def bluetooth(antes=None, leer=_oir):
    d = leer(8000)
    if not d["senales"] and not d["error"]:
        d = leer(20000)  # hay aparatos que hablan cada varios segundos
    if d["error"]:
        return False, f"le ordené escuchar y el adaptador contestó con error ({d['error']})"
    if d["senales"]:
        return True, f"oyó {d['senales']} señales de {d['aparatos']} aparato(s) cercano(s) (la mejor, {d['mejor_dbm']} dBm)"
    if antes:
        return False, "escuchó 20 segundos sin oír nada y antes sí oía"
    return None, "no oyó nada en 20 segundos; puede que no haya aparatos Bluetooth cerca"


# ---------------------------------------------------------------- red, tarjeta de video, disco
def internet(antes=None, leer=None):
    d = (leer or sensores.latencia)()
    if d["ms"] is None:
        return False, "mandé 10 conexiones de verdad y ninguna contestó"
    if d["perdida_pct"] >= 20:
        return False, f"se perdió el {d['perdida_pct']} % de las conexiones de prueba"
    return True, f"las conexiones de prueba contestan en {d['ms']} ms (pérdida {d['perdida_pct']} %)"


def video(antes=None, leer=None):
    g = (leer or sensores._nvidia)()
    if not g:
        return (False, "la tarjeta NVIDIA dejó de contestar y antes contestaba") if antes else (None, "no hay tarjeta NVIDIA que leer")
    if g["temp_c"] is None or not 5 <= g["temp_c"] <= 110:
        return False, f"{g['nombre']}: su sensor da {g['temp_c']} °C, un valor imposible"
    return True, f"{g['nombre']} contesta: {g['temp_c']:.0f} °C, {g['watts']} W"


def _leer_sin_memoria(ruta, largo):
    """Lee del disco de verdad: sin esto Windows contesta con la copia que guardó en la RAM."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.VirtualAlloc.restype = ctypes.c_void_p
    m = ctypes.c_void_p(k.CreateFileW(str(ruta), 0x80000000, 1, None, 3, 0x20000000, None))
    if m.value in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "no pude abrir el archivo de prueba")
    mem = ctypes.c_void_p(k.VirtualAlloc(None, ctypes.c_size_t(largo), 0x3000, 4))
    try:
        leidos = ctypes.c_ulong()
        if not mem.value or not k.ReadFile(m, mem, largo, ctypes.byref(leidos), None):
            raise OSError(ctypes.get_last_error(), "no pude leer el archivo de prueba")
        return ctypes.string_at(mem, leidos.value)
    finally:
        if mem.value:
            k.VirtualFree(mem, ctypes.c_size_t(0), 0x8000)
        k.CloseHandle(m)


def disco(carpeta, leer=_leer_sin_memoria):
    datos = os.urandom(8 * 2**20)
    ruta = Path(carpeta) / f"luna-prueba-{os.getpid()}.bin"
    letra = ruta.drive or str(carpeta)
    try:
        t = time.perf_counter()
        with ruta.open("wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        medio = time.perf_counter()
        igual = leer(ruta, len(datos)) == datos
        fin = time.perf_counter()
    except OSError as e:
        return False, f"{letra} falló al escribir y leer 8 MB: {e}"
    finally:
        ruta.unlink(missing_ok=True)
    if not igual:
        return False, f"{letra} devolvió datos DISTINTOS a los que le escribí"
    return True, f"{letra} devolvió idénticos 8 MB (escribe {8 / (medio - t):.0f} MB/s, lee {8 / (fin - medio):.0f} MB/s)"


# ---------------------------------------------------------------- chips de la placa (sin Windows)
def chips(cfg):
    """{id: (nombre, valor)} leído directo de los chips por LibreHardwareMonitor; {} si no está leyendo."""
    from .ventiladores import leer_lhm
    try:
        return leer_lhm(os.path.expandvars(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"]), 60)
    except (KeyError, OSError):
        return {}


def uso_cpu(lecturas):
    """% que trabaja el procesador según sus propios contadores: reloj efectivo entre reloj real. None si no hay."""
    v = {n: x for n, x in lecturas.values() if x is not None}
    real, efectivo = v.get("Cores (Average)"), v.get("Cores (Average Effective)")
    return round(min(100, efectivo / real * 100), 1) if real and efectivo is not None else None


FUENTES = (("+12V", 11.4, 12.6), ("+5V", 4.75, 5.25), ("+3.3V", 3.135, 3.465))  # ±5 %, lo que pide la norma ATX


def placa(lecturas, giraban=()):
    """(ok, texto, ventiladores que giran). `giraban`: los que Luna ha visto girar en esta PC."""
    if not lecturas:
        return None, "los chips de la placa no dieron lecturas (¿LibreHardwareMonitor está abierto?)", list(giraban)
    malas, bien, girando = [], [], []
    for ident, (nombre, valor) in lecturas.items():
        if valor is None or not ident.startswith("/lpc/"):
            continue
        for fuente, bajo, alto in FUENTES:
            if nombre == fuente and "/voltage/" in ident:
                (bien if bajo <= valor <= alto else malas).append(f"{nombre} en {valor:.2f} V")
        if nombre == "CMOS Battery" and valor:
            (bien if valor >= 2.6 else malas).append(f"pila de la placa en {valor:.2f} V")
        if "/fan/" in ident:
            orden = (lecturas.get(ident.replace("/fan/", "/control/")) or ("", None))[1]
            if valor > 0:
                girando.append(ident)
            elif ident in giraban and orden and orden >= 30:
                malas.append(f"el ventilador {nombre} no gira aunque se le ordena {orden:.0f} %")
    vistos = sorted(set(giraban) | set(girando))
    if malas:
        return False, "; ".join(malas), vistos
    return True, ", ".join([*bien, f"{len(girando)} ventiladores girando"]), vistos


# ---------------------------------------------------------------- todo junto
# Solo si el usuario lo pide: suenan, o encienden el micrófono o la cámara. Nunca corren solas ni desde una herramienta de Ollama.
A_PEDIDO = ("sonido", "microfono", "camara")
NO_PROBADO = "sonido, micrófono y cámara (solo los pruebo cuando me lo pides, porque suenan o encienden el micrófono o la cámara)"
NOMBRES = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth", "internet": "Internet", "video": "Tarjeta de video", "placa": "Placa y fuente",
           "usb": "Aparatos USB", "memoria": "Memoria RAM", "sonido": "Sonido", "microfono": "Micrófono", "camara": "Cámara"}


def _archivo(cfg):
    return sensores.carpeta(cfg) / "pruebas_reales.json"


def guardado(cfg):
    try:
        return json.loads(_archivo(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def correr(cfg, cuales=None, log=None):
    """Corre las pruebas y guarda el resultado. {clave: {ok, texto, fecha, sirvio}}; sirvio = alguna vez funcionó aquí."""
    todo = guardado(cfg)
    hechas = todo.setdefault("pruebas", {})
    temp = Path(os.environ.get("TEMP", "."))
    from . import pruebas_usb_audio as pu
    pruebas = {"wifi": wifi, "bluetooth": bluetooth, "internet": internet, "video": video, "usb": pu.usb, "memoria": pu.memoria,
               **({"sonido": pu.sonido, "microfono": pu.microfono, "camara": pu.camara} if cuales else {})}
    discos = {f"disco {c.drive}": c for c in (temp, sensores.carpeta(cfg).resolve())}
    for clave in [*pruebas, "placa", *discos]:
        if cuales and clave not in cuales:
            continue
        previo = hechas.get(clave, {})
        if log:
            log(f"  [prueba real] {NOMBRES.get(clave, clave)}...")
        try:
            if clave == "placa":
                ok, texto, todo["giraban"] = placa(chips(cfg), todo.get("giraban", ()))
            elif clave in discos:
                ok, texto = disco(discos[clave])
            else:
                ok, texto = pruebas[clave](previo.get("sirvio"))
        except Exception as e:  # noqa: BLE001 - no poder probar no es ni «bien» ni «mal»
            ok, texto = None, f"no pude probarlo ({type(e).__name__}: {e})"
        hechas[clave] = {"ok": ok, "texto": texto, "fecha": f"{datetime.now():%Y-%m-%dT%H:%M:%S}",
                         "sirvio": bool(previo.get("sirvio") or ok)}
    _archivo(cfg).write_text(json.dumps(todo, ensure_ascii=False, indent=1), encoding="utf-8")
    return {k: v for k, v in hechas.items() if (k in cuales if cuales else k not in A_PEDIDO)}


def lineas(resultado):
    marca = {True: "FUNCIONA", False: "FALLA", None: "NO LO SÉ"}
    return [f"{NOMBRES.get(k, k)}: {marca[v['ok']]}. {v['texto']}." for k, v in resultado.items()]


def texto(cfg, cuales=None, log=None):
    return "\n".join(["Probado por Luna, sin creerle a Windows:"] + [f"- {x}" for x in lineas(correr(cfg, cuales, log))]
                     + ([] if cuales else [f"- Sin probar: {NO_PROBADO}."]))


def toca(cfg, ahora=None):
    fechas = [v["fecha"] for v in guardado(cfg).get("pruebas", {}).values()]
    return not fechas or datetime.fromisoformat(max(fechas)) < (ahora or datetime.now()) - timedelta(hours=CADA_H)


# ---------------------------------------------------------------- qué pieza reiniciar si falla la prueba
IDS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = @(Get-PnpDevice -PresentOnly | Where-Object { ($_.Class -eq 'Bluetooth' -and $_.InstanceId -like 'USB\*') -or
  ($_.Class -eq 'Net' -and $_.InstanceId -match '^(PCI|USB)\\' -and $_.FriendlyName -match 'Wi-?Fi|Wireless|WLAN|802\.11') } |
  ForEach-Object { @{id=$_.InstanceId; clase="$($_.Class)"; nombre="$($_.FriendlyName)"} })
ConvertTo-Json -InputObject $r -Compress
"""


def fallando(cfg, ahora=None):
    """[{id, nombre, texto}] de los aparatos que Windows da por buenos pero reprobaron hace poco la prueba de Luna."""
    limite = (ahora or datetime.now()) - timedelta(hours=VIGENCIA_H)
    malas = {k: v for k, v in guardado(cfg).get("pruebas", {}).items()
             if k in ("wifi", "bluetooth") and v["ok"] is False and datetime.fromisoformat(v["fecha"]) >= limite}
    if not malas:
        return []
    from . import salud
    clase = {"Bluetooth": "bluetooth", "Net": "wifi"}
    return [{"id": x["id"], "nombre": x["nombre"], "prueba": clase[x["clase"]], "texto": malas[clase[x["clase"]]]["texto"]}
            for x in salud._ps(IDS_PS) if clase.get(x["clase"]) in malas]
