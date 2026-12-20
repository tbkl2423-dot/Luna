"""Lectura del panel de puntero de Attack Shark Driver v4 en Windows."""
import json
import os
import re
from datetime import datetime
from pathlib import Path


def _guardado_del_fabricante():
    base = Path(os.environ.get("APPDATA", "")) / "Attack Shark Driver v4" / "Local Storage" / "leveldb"
    for archivo in (*base.glob("*.log"), *base.glob("*.ldb")):
        try:
            datos = archivo.read_bytes()
        except OSError:
            continue
        for texto in (datos.decode("utf-8", errors="ignore"),
                      datos.decode("utf-16-le", errors="ignore"),
                      datos[1:].decode("utf-16-le", errors="ignore")):
            for coincidencia in re.finditer(r'DeviceTest_02_3009', texto):
                inicio = texto.find('{"configs"', coincidencia.end(), coincidencia.end() + 32)
                if inicio < 0:
                    continue
                try:
                    perfil, _ = json.JSONDecoder().raw_decode(texto[inicio:])
                except ValueError:
                    continue
                tasas = {p.get("reportRate") for p in perfil.get("configs", []) if isinstance(p, dict)}
                if len(tasas) == 1 and tasas <= {125, 250, 500, 1000, 2000, 4000, 8000}:
                    yield tasas.pop()


def _captura(hwnd):
    import ctypes
    from ctypes import wintypes
    import win32gui
    import win32ui
    from PIL import Image

    izq, arriba, der, abajo = win32gui.GetWindowRect(hwnd)
    ancho, alto = der - izq, abajo - arriba
    if not (100 <= ancho <= 4000 and 100 <= alto <= 3000):
        return None
    dc = win32gui.GetWindowDC(hwnd)
    origen = win32ui.CreateDCFromHandle(dc)
    destino = origen.CreateCompatibleDC()
    mapa = win32ui.CreateBitmap()
    try:
        mapa.CreateCompatibleBitmap(origen, ancho, alto)
        anterior = destino.SelectObject(mapa)
        imprimir = ctypes.windll.user32.PrintWindow
        imprimir.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
        try:
            if not imprimir(hwnd, destino.GetSafeHdc(), 2):
                return None
            pixels = mapa.GetBitmapBits(True)
        finally:
            destino.SelectObject(anterior)
        return Image.frombytes("RGB", (ancho, alto), pixels, "raw", "BGRX"), izq, arriba
    finally:
        if mapa.GetHandle():
            win32gui.DeleteObject(mapa.GetHandle())
        destino.DeleteDC()
        win32gui.ReleaseDC(hwnd, dc)


def _marcado(captura, rect):
    imagen, x, y = captura
    alto = rect.bottom - rect.top
    area = imagen.crop((rect.left - x - round(alto * 1.35), rect.top - y,
                        rect.left - x - 1, rect.bottom - y))
    return sum(azul > 130 and verde > 150 and verde - rojo > 35 and azul - rojo > 25
               for rojo, verde, azul in area.getdata()) >= max(4, alto // 2)


def _leer_panel():
    """Lee controles visibles del R2; el círculo turquesa marca el nivel y Hz activos."""
    if os.name != "nt":
        return {}
    try:
        import ctypes
        import psutil
        import win32gui
        from pywinauto import Desktop

        hwnd = win32gui.FindWindow(None, "Attack Shark Driver")
        if not hwnd or win32gui.IsIconic(hwnd):
            return {}
        contexto_dpi = ctypes.windll.user32.SetThreadDpiAwarenessContext
        contexto_dpi.argtypes = (ctypes.c_void_p,)
        contexto_dpi.restype = ctypes.c_void_p
        anterior = contexto_dpi(ctypes.c_void_p(-4))
        try:
            panel = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
            esperado = (Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Attack Shark Driver v4"
                        / "Attack Shark Driver v4.exe")
            if Path(psutil.Process(panel.process_id()).exe()) != esperado:
                return {}
            textos = [(e.window_text(), e.rectangle()) for e in panel.descendants(control_type="Text")]
            if not any(nombre == "R2" for nombre, _ in textos):
                return {}
            niveles = [(int(nombre[3:]), rect) for nombre, rect in textos if re.fullmatch(r"DPI[1-8]", nombre)]
            tasas = [(int(nombre[:-2]), rect) for nombre, rect in textos if re.fullmatch(r"[1-9][0-9]{2,3}Hz", nombre)]
            if not niveles or not tasas:
                return {}
            captura = _captura(hwnd)
            if captura is None:
                return {}
            activos = [(n, rect) for n, rect in niveles if _marcado(captura, rect)]
            frecuencias = [hz for hz, rect in tasas if _marcado(captura, rect)]
            if len(activos) != 1 or len(frecuencias) != 1:
                return {}
            nivel, linea = activos[0]
            medio = (linea.top + linea.bottom) // 2
            valores = [(e.rectangle().left, e.get_value()) for e in panel.descendants(control_type="Edit")
                       if e.rectangle().left > linea.right and e.rectangle().top <= medio <= e.rectangle().bottom]
            if len(valores) != 1 or not re.fullmatch(r"[0-9]{2,5}", valores[0][1]):
                return {}
            dpi = int(valores[0][1])
            if 50 <= dpi <= 42000:
                return {"dpi": dpi, "hz": frecuencias[0], "nivel": nivel,
                        "fuente": "Panel de Attack Shark Driver v4",
                        "cuando": datetime.now().isoformat(timespec="seconds")}
        finally:
            if anterior:
                contexto_dpi(anterior)
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
        return {}
    return {}


def leer():
    resultado = _leer_panel()
    if resultado:
        return resultado
    tasas = set(_guardado_del_fabricante())
    if len(tasas) == 1:
        return {"hz": tasas.pop(), "fuente": "Configuración guardada por Attack Shark Driver v4"}
    return {}


def texto(datos):
    partes = ["Attack Shark R2"]
    if datos.get("dpi"):
        partes.append(f"{datos['dpi']} DPI (nivel {datos['nivel']})")
    if datos.get("hz"):
        partes.append(f"{datos['hz']} Hz")
    if datos.get("fuente"):
        partes.append(datos["fuente"])
    if "dpi" not in datos:
        partes.append("Para leer el DPI activo, deja abierta la pestaña de puntero de Attack Shark Driver v4.")
    return " · ".join(partes)
