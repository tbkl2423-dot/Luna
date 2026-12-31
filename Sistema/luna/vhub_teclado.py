"""Teclado VGN Neon75 HE (3151:502D) con el driver oficial V HUB.

Los comandos salen del propio V HUB 4.0.11 (RyServe): informe de característica,
reportId 0, 64 bytes y CRC = 255 - (suma & 255). GetMainLight = 135, SetMainLight = 7.
El modo 0 apaga las luces.
"""
import ctypes
import json
import os
import time
from ctypes import wintypes
from pathlib import Path

VID, PID = 0x3151, 0x502D
GET_MAIN_LIGHT, SET_MAIN_LIGHT = 135, 7
GET_SIDE_LIGHT, SET_SIDE_LIGHT = 136, 8
SET_DIRECT_COLOR, MODO_DIRECTO = 0x0E, 0x15
GET_DEVICE_INFO, NEON75_HE = 143, 2904
RESTAURAR = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "teclado_luces_original.json"

DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x02, 0x10
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_READ, FILE_SHARE_WRITE = 0x01, 0x02
OPEN_EXISTING = 3
INVALID = ctypes.c_void_p(-1).value


class _Guid(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", wintypes.BYTE * 8)]


class _InterfaceData(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", _Guid),
                ("Flags", wintypes.DWORD), ("Reserved", ctypes.c_void_p)]


class _Caps(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT)]


def _crc(datos):
    return 255 - (sum(datos) & 255)


def _paquete(comando):
    cuerpo = [comando, 0, 0, 0, 0, 0, 0]
    cuerpo.append(_crc(cuerpo))
    return bytes(cuerpo + [0] * (64 - len(cuerpo)))


def _rutas():
    """Rutas HID del Neon75 HE. Se elige la colección con informes de 65 bytes."""
    if os.name != "nt":
        return []
    hid = ctypes.WinDLL("hid")
    setup = ctypes.WinDLL("setupapi")
    setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setup.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_Guid),
                                                  wintypes.DWORD, ctypes.POINTER(_InterfaceData)]
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_InterfaceData),
                                                      ctypes.c_void_p, wintypes.DWORD,
                                                      ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    guid = _Guid()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    info = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not info or info == INVALID:
        return []
    rutas = []
    try:
        indice = 0
        while True:
            iface = _InterfaceData()
            iface.cbSize = ctypes.sizeof(iface)
            if not setup.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(guid), indice, ctypes.byref(iface)):
                break
            indice += 1
            falta = wintypes.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(iface), None, 0, ctypes.byref(falta), None)
            if falta.value < 6:
                continue
            buf = ctypes.create_string_buffer(falta.value)
            ctypes.c_ulong.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(iface), buf, falta, None, None):
                continue
            ruta = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if f"vid_{VID:04x}&pid_{PID:04x}" in ruta.lower():
                rutas.append(ruta)
    finally:
        setup.SetupDiDestroyDeviceInfoList(info)
    return rutas


def _abrir(ruta):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    mango = kernel.CreateFileW(ruta, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                               None, OPEN_EXISTING, 0, None)
    if not mango or mango == INVALID:
        return None
    return mango


def _caps(mango):
    hid = ctypes.WinDLL("hid")
    prep = ctypes.c_void_p()
    if not hid.HidD_GetPreparsedData(ctypes.c_void_p(mango), ctypes.byref(prep)):
        return None
    try:
        caps = _Caps()
        if hid.HidP_GetCaps(prep, ctypes.byref(caps)) != 0x00110000:
            return None
        return caps
    finally:
        hid.HidD_FreePreparsedData(prep)


def _cerrar(mango):
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mango))


def _interfaz():
    for ruta in _rutas():
        mango = _abrir(ruta)
        if not mango:
            continue
        caps = _caps(mango)
        if caps and caps.FeatureReportByteLength == 65 and caps.UsagePage == 0xFFFF:
            largo = caps.FeatureReportByteLength
            if _enviar(mango, largo, _paquete(GET_DEVICE_INFO)):
                datos = _recibir(mango, largo)
                if datos and datos[0] == GET_DEVICE_INFO and int.from_bytes(datos[1:5], "little") == NEON75_HE:
                    return mango, largo
        _cerrar(mango)
    return None, 0


def _enviar(mango, largo, datos):
    hid = ctypes.WinDLL("hid")
    buf = (ctypes.c_ubyte * largo)()
    buf[0] = 0
    for i, b in enumerate(datos[: largo - 1]):
        buf[i + 1] = b
    return bool(hid.HidD_SetFeature(ctypes.c_void_p(mango), buf, largo))


def _recibir(mango, largo):
    hid = ctypes.WinDLL("hid")
    buf = (ctypes.c_ubyte * largo)()
    buf[0] = 0
    if not hid.HidD_GetFeature(ctypes.c_void_p(mango), buf, largo):
        return None
    return bytes(buf[1:])


def _leer_banco(mango, largo, comando):
    if not _enviar(mango, largo, _paquete(comando)):
        return None
    datos = _recibir(mango, largo)
    if not datos or len(datos) < 8 or datos[0] != comando:
        return None
    return list(datos[:8])


def leer_luces():
    """Lee la retroiluminación principal y los laterales del Neon75 HE."""
    mango, largo = _interfaz()
    if not mango:
        return None
    try:
        principal = _leer_banco(mango, largo, GET_MAIN_LIGHT)
        if principal is None:
            return None
        lateral = _leer_banco(mango, largo, GET_SIDE_LIGHT)
        return {"modo": principal[1], "abiertas": principal[1] != 0 or bool(lateral and lateral[1]),
                "brillo": principal[3], "crudo": principal, "lateral": lateral}
    finally:
        _cerrar(mango)


def _mandar_luces(estado):
    mango, largo = _interfaz()
    if not mango:
        return False
    try:
        for nombre, comando in (("crudo", SET_MAIN_LIGHT), ("lateral", SET_SIDE_LIGHT)):
            banco = estado.get(nombre)
            if not banco:
                continue
            cuerpo = [comando, *banco[1:8]]
            paquete = bytes(cuerpo + [_crc(cuerpo)]).ljust(64, b"\0")
            if not _enviar(mango, largo, paquete):
                return False
            # El dispositivo actualiza cada banco de forma asíncrona.
            time.sleep(0.12)
        return True
    finally:
        _cerrar(mango)


def apagar_luces():
    actual = leer_luces()
    if not actual or not actual["abiertas"]:
        return actual
    for nombre in ("crudo", "lateral"):
        if actual.get(nombre):
            actual[nombre][1] = 0
    if not _mandar_luces(actual):
        return None
    comprobado = leer_luces()
    if not comprobado or comprobado["abiertas"] or (actual.get("lateral") and not comprobado.get("lateral")):
        return None
    return comprobado


def poner_luces(estado):
    if not estado.get("crudo") or not _mandar_luces(estado):
        return None
    actual = leer_luces()
    for nombre in ("crudo", "lateral"):
        banco = estado.get(nombre)
        if banco and (not actual or not actual.get(nombre)
                      or (actual[nombre][1:8] != banco[1:8] if banco[1] else actual[nombre][1] != 0)):
            return None
    return actual


# Los efectos que el Neon75 HE hace solo, sin gastar nada de la PC (nombres y números de V HUB 4.0.11, neon75ProMainLightData).
EFECTOS = {
    "fijo": (1, "todas las teclas prendidas, quietas"), "respirar": (2, "suben y bajan despacio"), "ola": (4, "una ola cruza el teclado"),
    "ondas": (5, "ondas que se abren"), "estrellas": (6, "teclas que brillan al azar"), "corriente": (7, "una corriente que fluye"),
    "sombra": (8, "se prende la tecla que tocas y se apaga despacio"), "montanas": (9, "picos que suben y bajan"),
    "seno": (10, "una línea que ondea"), "fuente": (11, "sube desde abajo, como fuente"), "giro": (15, "gira alrededor del centro"),
    "nieve": (17, "caen puntos de luz, como nieve, pétalos o gotas"), "fugaz": (18, "rayas que caen, como estrellas fugaces")}
ANTES = RESTAURAR.with_name("teclado_antes_del_diseno.json")


def bancos(d):
    """El diseño de Moon en los dos bancos del teclado: las teclas con su efecto y color, y los lados con el segundo color."""
    v, b = d["velocidad"], d["brillo"]  # palabra de Moon, o de 0 a 100 si la persona movió el deslizador
    paso = {"lenta": 3, "media": 2, "rapida": 1}[v] if isinstance(v, str) else round(4 - v / 25)  # al revés: 0 es lo más rápido
    luz = {"tenue": 1, "medio": 3, "fuerte": 4}[b] if isinstance(b, str) else round(b / 25)
    vivos = [c for c in d["rgb"] if any(c)] or [[255, 255, 255]]
    return {"crudo": [GET_MAIN_LIGHT, EFECTOS[d["efecto"]][0], paso, luz, 7, *vivos[0]],
            "lateral": [GET_SIDE_LIGHT, 1, 0, luz, 7, *vivos[-1]]}


def disenar(d):
    """Pone el diseño (una sola vez: lo recuerda el teclado). True si quedó o si no hay nada que poner."""
    if not d:
        return True
    actual = leer_luces()
    if not actual:
        return False
    if not ANTES.exists():
        ANTES.parent.mkdir(parents=True, exist_ok=True)
        ANTES.write_text(json.dumps(actual), encoding="utf-8")
    nuevo = bancos(d)
    if not actual.get("lateral"):
        nuevo["lateral"] = None
    if all(not nuevo[k] or actual[k][1:8] == nuevo[k][1:8] for k in nuevo):
        return True
    return bool(poner_luces(nuevo))


def soltar_diseno():
    """El teclado como estaba antes de que Moon lo diseñara."""
    try:
        antes = json.loads(ANTES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    try:
        if poner_luces(antes):
            ANTES.unlink(missing_ok=True)
    except OSError:
        pass


def configurar():
    luces = leer_luces()
    if not luces:
        return "V HUB está instalado, pero el Neon75 HE no respondió."
    return (f"Neon75 HE detectado y comprobado por HID (modo {luces['modo']}, brillo {luces['brillo']}). "
            "Luna apaga ambos bancos en Limpio y los restaura al salir.")


def _guardar_original(estado):
    RESTAURAR.parent.mkdir(parents=True, exist_ok=True)
    tmp = RESTAURAR.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado), encoding="utf-8")
    tmp.replace(RESTAURAR)


def _original():
    try:
        return json.loads(RESTAURAR.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _color_juego():
    from . import luces

    estado = luces.leer_estado()
    if not estado.get("token") or estado.get("modo") != "vivo":
        return None
    try:
        pulso = json.loads(luces.PULSO_LED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if pulso.get("origen") != "pantalla juego" or pulso.get("token") != estado["token"]:
        return None
    color, escrita = pulso.get("rgb_teclado"), pulso.get("escrita")
    if not isinstance(escrita, (int, float)) or not 0 <= time.time() * 1000 - escrita < 3000:
        return None
    if isinstance(color, list) and len(color) == 3 and all(type(c) is int and 0 <= c <= 255 for c in color):
        return tuple(color)
    return None


class _LuzJuego:
    def __init__(self, original):
        # El modo directo recibe RGB transitorio. Solo se escribe el modo al entrar.
        if not _mandar_luces({"crudo": [GET_MAIN_LIGHT, MODO_DIRECTO, 0, 4, 8, 0, 0, 0]}):
            raise OSError("el Neon75 HE no aceptó el modo directo")
        estado = leer_luces()
        if not estado or estado["modo"] != MODO_DIRECTO:
            raise OSError("el Neon75 HE no confirmó el modo directo")
        self.mango, self.largo = _interfaz()
        if not self.mango:
            raise OSError("no pude abrir el control de color del Neon75 HE")
        self.brillo_lateral = original["lateral"][3] if original.get("lateral") else 0
        self.ultimo = self.lateral = None
        self.ultimo_lateral = self.cambio = 0.0

    def _informe(self, cuerpo):
        paquete = bytes([*cuerpo, _crc(cuerpo)]).ljust(64, b"\0")
        if not _enviar(self.mango, self.largo, paquete):
            raise OSError("el Neon75 HE no recibió el color")

    def poner(self, rgb):
        ahora = time.monotonic()
        if rgb != self.ultimo:
            self._informe([SET_DIRECT_COLOR, *rgb, 0, 0, 0])
            self.ultimo, self.cambio = rgb, ahora
        if self.brillo_lateral and self.lateral != rgb:
            # El informe del lateral reinicia su efecto. Agrupa cambios pequeños para evitar parpadeos.
            diferencia = max(abs(a - b) for a, b in zip(rgb, self.lateral)) if self.lateral else 255
            if ahora - self.ultimo_lateral >= 0.5 and (diferencia >= 12 or ahora - self.cambio >= 0.75):
                self._informe([SET_SIDE_LIGHT, 1, 0, self.brillo_lateral, 7, *rgb])
                self.lateral, self.ultimo_lateral = rgb, ahora

    def cerrar(self):
        _cerrar(self.mango)


def _seguir(log):
    from . import ahorro_limpio, luces

    error_anterior = None
    directo = None
    while True:
        pausa = 2.0
        try:
            if ahorro_limpio._leer_estado().get("teclado"):
                time.sleep(pausa)
                continue  # la versión anterior guardaba el teclado con el plan de energía
            limpio = luces.escritorio_limpio()
            color = None if limpio else _color_juego()
            if color is None and directo is not None:
                directo.cerrar()
                directo = None
            original = _original()
            if limpio:
                if original is None:
                    original = leer_luces()
                    if original:
                        _guardar_original(original)
                pausa = 5.0
                if original and not apagar_luces():
                    raise OSError("el Neon75 HE no confirmó el apagado")
            elif color is not None:
                if directo is None:
                    original = original or leer_luces()
                    if original is None:
                        raise OSError("el Neon75 HE no respondió")
                    _guardar_original(original)
                    directo = _LuzJuego(original)
                directo.poner(color)
                pausa = 0.25
            elif original:
                if not poner_luces(original):
                    raise OSError("el Neon75 HE no confirmó la restauración de las luces")
                RESTAURAR.unlink(missing_ok=True)
            error_anterior = None
        except (OSError, ValueError) as e:
            if directo is not None:
                directo.cerrar()
                directo = None
            if str(e) != error_anterior:
                log(f"Teclado: {e}")
                error_anterior = str(e)
            pausa = 5.0
        time.sleep(pausa)


def iniciar(log=print):
    from threading import Thread
    Thread(target=_seguir, args=(log,), name="luna-teclado", daemon=True).start()
