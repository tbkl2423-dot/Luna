"""`luna escanea mi mouse` (usuario 2026-12-10: "eso lo debe escanear la IA"): la IA MIDE el mouse ella misma.

- Frecuencia de sondeo (Hz): cuenta los reportes que el mouse manda a Windows (Raw Input) mientras se mueve.
  Sirve para cualquier mouse y cualquier marca, sin su programa.
- DPI: el usuario arrastra el mouse (con clic izquierdo sostenido) a lo largo de una tarjeta bancaria
  (8.56 cm, medida ISO igual en todo el mundo); DPI = cuentas / pulgadas. 3 veces y se usa la mediana.
  Antes de medir quita "mejorar precisión del puntero"? No hace falta: Raw Input lee cuentas crudas del sensor.
- Además lee lo que el programa del fabricante dejó guardado (Attack Shark: reportRate) como comprobación.
Solo lectura: no escribe nada en el mouse.
"""
import ctypes
import ctypes.wintypes as w
import math
import re
import statistics
import threading
import time
from collections import Counter
from pathlib import Path

TARJETA_CM = 8.56
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
WM_INPUT, RIM_TYPEMOUSE, RID_INPUT, RIDEV_INPUTSINK = 0x00FF, 0, 0x10000003, 0x00000100
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT), ("dwFlags", w.DWORD), ("hwndTarget", w.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD), ("hDevice", w.HANDLE), ("wParam", w.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", w.USHORT), ("usButtonFlags", w.USHORT), ("usButtonData", w.USHORT),
                ("ulRawButtons", w.ULONG), ("lLastX", w.LONG), ("lLastY", w.LONG), ("ulExtraInformation", w.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HANDLE),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HANDLE), ("lpszMenuName", w.LPCWSTR),
                ("lpszClassName", w.LPCWSTR)]


k32.GetModuleHandleW.argtypes = [w.LPCWSTR]
k32.GetModuleHandleW.restype = w.HMODULE
u32.GetRawInputData.restype = w.UINT
u32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u32.DestroyWindow.argtypes = [w.HWND]
u32.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]
u32.DefWindowProcW.restype = LRESULT
u32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, ctypes.c_void_p, ctypes.POINTER(w.UINT), w.UINT]
u32.CreateWindowExW.restype = w.HWND
u32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]


class Lector:
    """Hilo con ventana invisible que recibe Raw Input de TODOS los mouse (aunque otra ventana esté al frente)."""

    def __init__(self):
        self.eventos = []  # (t, dispositivo, dx, dy, botones)
        self.listo = threading.Event()
        self.error = None
        self.hilo = threading.Thread(target=self._correr, daemon=True)
        self.hilo.start()
        if not self.listo.wait(5):
            raise OSError("Raw Input no inició a tiempo.")
        if self.error is not None:
            raise self.error

    def cerrar(self):
        u32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE
        self.hilo.join(timeout=2)

    def _proc(self, hwnd, msg, wp, lp):
        if msg == 0x0002:  # WM_DESTROY
            u32.PostQuitMessage(0)
            return 0
        if msg == WM_INPUT:
            t = time.perf_counter()
            ri, n = RAWINPUT(), w.UINT(ctypes.sizeof(RAWINPUT))
            if u32.GetRawInputData(lp, RID_INPUT, ctypes.byref(ri), ctypes.byref(n),
                                   ctypes.sizeof(RAWINPUTHEADER)) == ctypes.sizeof(ri) and ri.header.dwType == RIM_TYPEMOUSE:
                m = ri.mouse
                self.eventos.append((t, ri.header.hDevice or 0, m.lLastX, m.lLastY, m.usButtonFlags))
        return u32.DefWindowProcW(hwnd, msg, wp, lp)

    def _correr(self):
        self._wp = WNDPROC(self._proc)
        wc = WNDCLASSW(lpfnWndProc=self._wp, hInstance=k32.GetModuleHandleW(None), lpszClassName="MiSistemaMouse")
        clase = u32.RegisterClassW(ctypes.byref(wc))
        try:
            if not clase:
                raise ctypes.WinError(ctypes.get_last_error())
            self.hwnd = u32.CreateWindowExW(0, wc.lpszClassName, "", 0, 0, 0, 0, 0, w.HWND(-3), None, wc.hInstance, None)
            rid = RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK, self.hwnd)
            if not self.hwnd or not u32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.listo.set()
            msg = w.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u32.TranslateMessage(ctypes.byref(msg))
                u32.DispatchMessageW(ctypes.byref(msg))
        except OSError as error:
            self.error = error
            if getattr(self, "hwnd", None):
                u32.DestroyWindow(self.hwnd)
        finally:
            if clase:
                u32.UnregisterClassW(wc.lpszClassName, wc.hInstance)
            self.listo.set()


def frecuencia(eventos):
    """Hz del mouse con más reportes: reportes / tiempo, solo en tramos de movimiento continuo (huecos < 20 ms)."""
    por_disp = {}
    for e in eventos:
        if e[2] or e[3]:
            por_disp.setdefault(e[1], []).append(e[0])
    if not por_disp:
        return None, None
    disp, ts = max(por_disp.items(), key=lambda x: len(x[1]))
    ini, n, total_t, total_n = ts[0], 1, 0.0, 0
    for a, b in zip(ts, ts[1:]):
        if b - a > 0.02:
            if b - ini > 0 and n > 50:
                total_t += a - ini
                total_n += n - 1
            ini, n = b, 1
        else:
            n += 1
    if ts[-1] - ini > 0 and n > 50:
        total_t += ts[-1] - ini
        total_n += n - 1
    if total_t < 0.5:
        return None, disp
    hz = total_n / total_t
    return round(hz), disp


def dpi_de_arrastres(eventos, disp):
    """Desplazamiento neto entre clic abajo y arriba, por arrastre y dispositivo."""
    arrastres, dentro, x, y = [], False, 0, 0
    for _, d, dx, dy, b in eventos:
        if d != disp:
            continue
        if b & 0x1:
            dentro, x, y = True, 0, 0
        if dentro:
            x += dx
            y += dy
        if b & 0x2 and dentro:
            dentro = False
            distancia = math.hypot(x, y)
            if distancia > 50:
                arrastres.append(distancia / (TARJETA_CM / 2.54))
    return arrastres


def redondear_dpi(v):
    paso = 50 if v < 3200 else 100
    return int(round(v / paso) * paso)


def del_programa_fabricante():
    """Lo que el programa del fabricante guardó (comprobación). Attack Shark Driver v4: Local Storage (UTF-16)."""
    import os
    salida = {}
    base = Path(os.environ.get("APPDATA", "")) / "Attack Shark Driver v4" / "Local Storage" / "leveldb"
    for f in sorted(base.glob("*.log")) + sorted(base.glob("*.ldb")):
        try:
            texto = f.read_bytes().decode("utf-16-le", errors="ignore")
        except OSError:
            continue
        for m in re.finditer(r'"reportRate":(\d+)', texto):
            salida["polling_hz_en_programa"] = int(m.group(1))
        for m in re.finditer(r'"dpi\w*":(\d+)', texto, re.I):
            salida["dpi_en_programa"] = int(m.group(1))
    return salida


def escanear():
    """Ventana guiada. Devuelve {'mouse_polling_hz', 'mouse_dpi', ...} y lo guarda en perifericos_usuario."""
    import tkinter as tk
    from . import perifericos
    lector = Lector()
    res = {}
    v = tk.Tk()
    v.title("MiSistema — escaneo del mouse")
    v.geometry("640x300")
    v.attributes("-topmost", True)
    txt = tk.Label(v, font=("Segoe UI", 13), wraplength=600, justify="left")
    txt.pack(padx=20, pady=20, fill="both", expand=True)

    def fase_hz():
        txt.config(text="Paso 1 de 2 — Frecuencia de sondeo\n\nMueve el mouse en círculos rápidos y continuos "
                        "durante 5 segundos (no hace falta hacer clic).\n\nEmpieza ya...")
        lector.eventos.clear()
        v.after(6000, fin_hz)

    def fin_hz():
        hz, disp = frecuencia(list(lector.eventos))
        res["mouse_polling_hz"], res["_disp"] = hz, disp
        txt.config(text=f"Frecuencia medida: {hz or 'no se pudo medir'} Hz\n\nPaso 2 de 2 — DPI\n\n"
                        "Pon una tarjeta (de banco, credencial: 8.56 cm) sobre el mousepad. Pon el borde izquierdo "
                        "del mouse en el borde izquierdo de la tarjeta, MANTÉN el clic izquierdo, desliza el mouse "
                        "en línea recta hasta que su borde izquierdo llegue al borde derecho de la tarjeta, y suelta."
                        "\n\nHazlo 3 veces. (Vuelve a la izquierda SIN clic.)")
        lector.eventos.clear()
        v.after(500, revisar_dpi)

    def revisar_dpi():
        eventos = list(lector.eventos)
        disp = res.get("_disp")
        if disp is None:
            clics = Counter(d for _, d, _, _, botones in eventos if botones & 0x1)
            if clics:
                disp = clics.most_common(1)[0][0]
        arr = dpi_de_arrastres(eventos, disp)
        if len(arr) >= 3:
            res["mouse_dpi"] = redondear_dpi(statistics.median(arr[:3]))
            res["mouse_dpi_medidas"] = [round(x) for x in arr[:3]]
            txt.config(text=f"Listo.\n\nFrecuencia: {res['mouse_polling_hz']} Hz\nDPI: {res['mouse_dpi']} "
                            f"(medidas {res['mouse_dpi_medidas']})\n\nPuedes cerrar esta ventana.")
            v.after(6000, v.destroy)
        else:
            txt.config(text=txt.cget("text").split("\n\nLlevas")[0] + f"\n\nLlevas {len(arr)} de 3.")
            v.after(300, revisar_dpi)

    v.after(500, fase_hz)
    try:
        v.mainloop()
    finally:
        lector.cerrar()
    res.pop("_disp", None)
    res.update(del_programa_fabricante())
    for k in ("mouse_polling_hz", "mouse_dpi"):
        if res.get(k):
            perifericos.guardar_dato(k, res[k])
    if res.get("mouse_polling_hz") or res.get("mouse_dpi"):
        perifericos.guardar_dato("mouse_escaneo", {**res, "cuando": time.strftime("%Y-%m-%d %H:%M")})
    return res


def texto(res):
    from . import sensibilidad
    l = ["Escaneo del mouse:"]
    medido = res.get("mouse_polling_hz")
    l.append("  Frecuencia de sondeo: " + (f"{medido} Hz" if medido else "sin medición")
             + (f" (el programa del fabricante dice {res['polling_hz_en_programa']} Hz)"
                if res.get("polling_hz_en_programa") else ""))
    l.append(f"  DPI: {res.get('mouse_dpi') or 'no medido'}" +
             (f" (medidas {res['mouse_dpi_medidas']})" if res.get("mouse_dpi_medidas") else ""))
    hz = res.get("mouse_polling_hz") or res.get("polling_hz_en_programa")
    if hz and hz >= 4000:
        l.append(f"  Ojo: {hz} Hz usa bastante procesador. Tu PC está limitada por el procesador en Fortnite: "
                 "1000-2000 Hz suele dar los mismos FPS con menos tirones. Probarlo con una prueba de 10 min.")
    if res.get("mouse_dpi"):
        try:
            fx = sensibilidad.fortnite().get("X")
            if fx:
                l.append(f"  Con Fortnite a {fx} %: {sensibilidad.cm_360(fx, res['mouse_dpi'])} cm por "
                         "vuelta completa (cm/360).")
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(l)
