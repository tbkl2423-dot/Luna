"""Pruebas reales de USB, memoria, sonido, micrófono y cámara (2026-12-27, usuario: "agrega también las pruebas de sonido,
micrófono, cámara y usb"). Mismo trato que pruebas_reales.py: (ok, texto) con True / False / None.

Sonido, micrófono y cámara corren SOLO cuando el usuario lo pide: nada se graba en disco, nada se enseña y nada sale de la PC.
"""
import ctypes
import os
import re
import struct
import sys
import time
from ctypes import wintypes as w

ESTADOS = {2: "no logró presentarse", 3: "falla general", 4: "pide demasiada corriente", 5: "no le alcanza la energía",
           6: "no le alcanza el ancho de banda", 7: "demasiados concentradores en cadena", 9: "se quedó a medio conectar",
           10: "se está reiniciando"}
CLASES = {1: "audio", 3: "control/teclado/mouse", 8: "almacenamiento", 14: "cámara", 224: "Bluetooth/inalámbrico"}


# ---------------------------------------------------------------- USB: que cada aparato conteste por el cable
def _io(k, manija, codigo, datos):
    m, n = ctypes.create_string_buffer(datos, len(datos)), w.DWORD()
    return m.raw[:n.value] if k.DeviceIoControl(ctypes.c_void_p(manija), codigo, m, len(datos), m, len(datos), ctypes.byref(n), None) else None


def _descriptor(k, manija, puerto, largo):
    """Le pide al aparato su descriptor de configuración: tiene que contestar él, no Windows."""
    pide = struct.pack("<IBBHHH", puerto, 0x80, 6, 0x0200, 0, largo) + b"\0" * largo
    r = _io(k, manija, 0x220410, pide)
    return r[12:] if r and len(r) >= 21 and r[13] == 2 else None


def leer_usb():
    """([{puerto, id, estado, contesta, clases}], puertos vacíos)."""
    class Guid(ctypes.Structure):
        _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]
    cm, k = ctypes.WinDLL("cfgmgr32"), ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    g, n = Guid(0xF18A0E88, 0xC30C, 0x11D0, (ctypes.c_ubyte * 8)(0x88, 0x15, 0, 0xA0, 0xC9, 6, 0xBE, 0xD8)), w.ULONG()
    cm.CM_Get_Device_Interface_List_SizeW(ctypes.byref(n), ctypes.byref(g), None, 0)
    lista = ctypes.create_unicode_buffer(max(1, n.value))
    cm.CM_Get_Device_Interface_ListW(ctypes.byref(g), None, lista, n, 0)
    aparatos, vacios, abiertos = [], 0, 0
    for num, ruta in enumerate((x for x in lista[:].split("\0") if x), 1):
        manija = k.CreateFileW(ruta, 0x40000000, 2, None, 3, 0, None)
        if manija in (None, ctypes.c_void_p(-1).value):
            continue
        abiertos += 1
        try:
            info = _io(k, manija, 0x220408, b"\0" * 76)
            for p in range(1, (info[6] if info else 0) + 1):
                r = _io(k, manija, 0x220448, struct.pack("<I", p) + b"\0" * 751)
                if not r:
                    continue
                estado = struct.unpack_from("<I", r, 31)[0]
                if not estado:
                    vacios += 1
                    continue
                corto = None
                for _ in range(3 if estado == 1 else 0):  # uno dormido puede tardar en despertar
                    if corto := _descriptor(k, manija, p, 9):
                        break
                    time.sleep(0.3)
                todo = _descriptor(k, manija, p, min(4096, struct.unpack_from("<H", corto, 2)[0])) if corto else None
                clases, i = set(), 0
                while todo and i + 1 < len(todo) and todo[i]:
                    if todo[i + 1] == 4 and i + 5 < len(todo):
                        clases.add(todo[i + 5])
                    i += todo[i]
                aparatos.append({"puerto": f"{num}.{p}", "id": "%04X:%04X" % struct.unpack_from("<HH", r, 12), "estado": estado,
                                 "contesta": bool(corto), "clases": sorted(clases), "hub": bool(r[24])})
        finally:
            k.CloseHandle(ctypes.c_void_p(manija))
    if not abiertos:
        raise RuntimeError("no pude abrir ningún concentrador USB")
    return aparatos, vacios


def usb(antes=None, leer=leer_usb):
    aparatos, vacios = leer()
    malos = [f"puerto {a['puerto']} ({a['id']}): {ESTADOS.get(a['estado'], 'está conectado pero no contesta')}"
             for a in aparatos if a["estado"] != 1 or not a["contesta"]]
    if malos:
        return False, "; ".join(malos)
    if not aparatos:
        return None, "no hay ningún aparato USB conectado que probar"
    return True, (f"los {len(aparatos)} aparatos conectados contestaron por el cable; {vacios} puertos vacíos quedan sin probar "
                  "hasta que conectes algo")


# ---------------------------------------------------------------- memoria RAM: escribir y leer un patrón
def memoria(antes=None, mb=256):
    libre = __import__("psutil").virtual_memory().available
    if libre < mb * 4 * 2**20:
        return None, "hay poca memoria libre para probarla sin estorbar"
    bloque = os.urandom(2**20)
    inverso = bytes(255 - x for x in bloque)
    copias = [bytearray(bloque if i % 2 else inverso) for i in range(mb)]
    malos = sum(c != (bloque if i % 2 else inverso) for i, c in enumerate(copias))
    if malos:
        return False, f"{malos} de {mb} MB devolvieron datos distintos a los que escribí: la RAM falla"
    return True, f"{mb} MB devolvieron exactamente lo que escribí (es una muestra, no toda la RAM)"


# ---------------------------------------------------------------- sonido y micrófono
HZ = 48000
VIRTUAL = re.compile(r"virtual|cable|\bai\b|voicemeeter|obs|steam streaming", re.I)


class _Formato(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tipo", w.WORD), ("canales", w.WORD), ("hz", w.DWORD), ("bps", w.DWORD), ("bloque", w.WORD), ("bits", w.WORD), ("extra", w.WORD)]


class _Cab(ctypes.Structure):
    _fields_ = [("datos", ctypes.c_void_p), ("largo", w.DWORD), ("grabado", w.DWORD), ("usuario", ctypes.c_size_t), ("banderas", w.DWORD),
                ("vueltas", w.DWORD), ("sig", ctypes.c_void_p), ("res", ctypes.c_size_t)]


class _Cap(ctypes.Structure):
    _fields_ = [("a", w.WORD), ("b", w.WORD), ("v", w.UINT), ("nombre", w.WCHAR * 32), ("f", w.DWORD), ("c", w.WORD), ("r", w.WORD), ("s", w.DWORD)]


def _formato():
    return _Formato(1, 1, HZ, HZ * 2, 2, 16, 0)


def _nombres(api, que):
    salida = []
    for i in range(getattr(api, f"wave{que}GetNumDevs")()):
        c = _Cap()
        getattr(api, f"wave{que}GetDevCapsW")(ctypes.c_size_t(i), ctypes.byref(c), ctypes.sizeof(c))
        salida.append(c.nombre.strip() + (")" if "(" in c.nombre and ")" not in c.nombre else ""))  # Windows lo corta a 31 letras
    return salida


def grabar_con_tono(salida=None, tono=0):
    """Graba ~2.5 s de cada micrófono en memoria. Con `salida`, a la mitad suena ahí un tono suave. ({micro: muestras}, sonó)"""
    import numpy as np
    api, micros, abiertos = ctypes.WinDLL("winmm"), {}, []
    f, largo = _formato(), int(HZ * 2.5) * 2
    for i, nombre in enumerate(_nombres(api, "In")):
        h, mem = ctypes.c_void_p(), ctypes.create_string_buffer(largo)
        cab = _Cab(ctypes.addressof(mem), largo)
        if api.waveInOpen(ctypes.byref(h), i, ctypes.byref(f), None, None, 0):
            micros[nombre] = None
            continue
        api.waveInPrepareHeader(h, ctypes.byref(cab), ctypes.sizeof(cab))
        api.waveInAddBuffer(h, ctypes.byref(cab), ctypes.sizeof(cab))
        abiertos.append((nombre, h, mem, cab))
    sono = None
    try:
        for _, h, _, _ in abiertos:
            api.waveInStart(h)
        time.sleep(1.1)
        if salida is not None:
            t = np.arange(HZ) / HZ
            onda = (np.sin(2 * np.pi * tono * t) * np.minimum(1, np.minimum(t, 1 - t) * 20) * 0.15 * 32767).astype("<i2").tobytes()
            h, mem = ctypes.c_void_p(), ctypes.create_string_buffer(onda, len(onda))
            cab = _Cab(ctypes.addressof(mem), len(onda))
            sono = not api.waveOutOpen(ctypes.byref(h), salida, ctypes.byref(f), None, None, 0)
            if sono:
                api.waveOutPrepareHeader(h, ctypes.byref(cab), ctypes.sizeof(cab))
                sono = not api.waveOutWrite(h, ctypes.byref(cab), ctypes.sizeof(cab))
                fin = time.time() + 3
                while sono and not cab.banderas & 1 and time.time() < fin:  # 1 = ya terminó de tocarlo
                    time.sleep(0.05)
                sono = sono and bool(cab.banderas & 1)
                api.waveOutReset(h)
                api.waveOutUnprepareHeader(h, ctypes.byref(cab), ctypes.sizeof(cab))
                api.waveOutClose(h)
        time.sleep(1.5 if salida is None else 0.4)
    finally:
        for nombre, h, mem, cab in abiertos:
            api.waveInReset(h)
            micros[nombre] = np.frombuffer(mem.raw[:cab.grabado], dtype="<i2").astype(float)
            api.waveInUnprepareHeader(h, ctypes.byref(cab), ctypes.sizeof(cab))
            api.waveInClose(h)
    return micros, sono


def oyo(muestras, tono):
    """¿El tono está en la segunda mitad y no antes? Compara esa nota con ella misma en silencio y con las vecinas."""
    import numpy as np
    if muestras is None or len(muestras) < HZ * 2:
        return False

    def fuerza(x, hz):
        x = x * np.hanning(len(x))
        return abs(np.dot(x, np.exp(-2j * np.pi * hz * np.arange(len(x)) / HZ))) / len(x)
    antes, durante = muestras[int(HZ * .2):int(HZ * .9)], muestras[int(HZ * 1.3):int(HZ * 2.0)]
    nota = fuerza(durante, tono)
    vecinas = max(fuerza(durante, tono * m) for m in (0.8, 0.9, 1.1, 1.2))
    return bool(nota > 0.5 and nota > 6 * fuerza(antes, tono) and nota > 6 * vecinas)


def _juzgar_micros(micros):
    import numpy as np
    bien, mal = [], []
    for nombre, x in micros.items():
        aviso = " (micrófono virtual, lo crea un programa)" if VIRTUAL.search(nombre) else ""
        if x is None:
            mal.append(f"{nombre}{aviso}: no me dejó grabar (permiso, u otro programa lo tiene)")
        elif not len(x) or np.ptp(x) == 0:
            mal.append(f"{nombre}{aviso}: silencio absoluto; está silenciado, apagado o dañado")
        else:
            db = 20 * np.log10(max(1e-9, float(np.std(x)) / 32768))
            bien.append((nombre, aviso, f"{nombre}{aviso}: capta sonido ({db:.0f} dB)"))
    return bien, mal


def microfono(antes=None, grabar=grabar_con_tono):
    micros, _ = grabar()
    if not micros:
        return None, "no hay ningún micrófono conectado"
    bien, mal = _juzgar_micros(micros)
    texto = "; ".join([b[2] for b in bien] + mal)
    reales = [b for b in bien if not b[1]]
    # Un micrófono virtual que da señal no demuestra que el de verdad sirva.
    return (True if reales and not [m for m in mal if "virtual" not in m] else False if not reales and mal else None), texto


def _preguntar(nombre):
    try:  # isatty() dice que sí con la entrada vacía (NUL): se pregunta si de verdad hay consola
        import msvcrt
        if not ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(w.DWORD())):
            return None
    except (OSError, ValueError, AttributeError, ImportError):
        return None
    from .consola import entrada
    r = entrada(f"¿Oíste el tono en {nombre}? (s/n, Enter = no sé): ").strip().lower()
    return True if r in ("s", "si", "sí") else False if r in ("n", "no") else None


def sonido(antes=None, grabar=grabar_con_tono, salidas=None, preguntar=_preguntar):
    salidas = _nombres(ctypes.WinDLL("winmm"), "Out") if salidas is None else salidas
    if not salidas:
        return None, "no hay ninguna salida de sonido"
    r = []
    for i, nombre in enumerate(salidas):
        tono = 880 + 230 * i
        micros, sono = grabar(i, tono)
        oidos = [m for m, x in micros.items() if oyo(x, tono)]
        if not sono:
            r.append((False, f"{nombre}: no aceptó el tono"))
        elif oidos:
            r.append((True, f"{nombre}: sonó y lo oyó {oidos[0]}"))
        else:
            dijo = preguntar(nombre)
            r.append((dijo, f"{nombre}: " + {True: "tú oíste el tono", False: "mandé el tono y no lo oíste", None:
                      "mandé el tono pero ningún micrófono lo oyó; con audífonos o volumen bajo es normal. Dile a Luna si lo oíste"}[dijo]))
    oks = [x[0] for x in r]
    return (False if False in oks else None if None in oks else True), "; ".join(x[1] for x in r)


# ---------------------------------------------------------------- cámara
def _mirar():
    import json
    import subprocess
    from .pruebas_reales import SIN, compilar
    r = subprocess.run([str(compilar("mirar_camara"))], capture_output=True, text=True, encoding="utf-8", timeout=90, creationflags=SIN)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:200] or "la prueba de cámara no terminó")
    return json.loads(r.stdout)


def camara(antes=None, leer=_mirar, por_usb=None):
    vistas = leer()
    if not vistas:
        fisicas = [a for a in (leer_usb()[0] if por_usb is None else por_usb) if 14 in a["clases"]]
        if fisicas:
            return False, f"hay una cámara conectada en el puerto USB {fisicas[0]['puerto']}, pero no se puede usar"
        return None, "no hay ninguna cámara conectada"
    r = []
    for c in vistas:
        virtual = " (cámara virtual)" if VIRTUAL.search(c["nombre"]) else ""
        if c["error"]:
            r.append((False, f"{c['nombre']}{virtual}: no pudo tomar la foto ({c['error']}); puede estar en uso o sin permiso"))
        elif c["detalle"] < 1.5:
            r.append((None, f"{c['nombre']}{virtual}: responde, pero la imagen sale lisa; quítale la tapa o prende la luz y repite"))
        elif not c["cambio"] and not virtual:
            r.append((None, f"{c['nombre']}: responde, pero dos fotos salieron idénticas; puede estar congelada"))
        else:
            r.append((None if virtual else True, f"{c['nombre']}{virtual}: tomó imágenes con detalle y sin congelarse"))
    oks = [x[0] for x in r]
    return (False if False in oks else True if True in oks else None), "; ".join(x[1] for x in r)