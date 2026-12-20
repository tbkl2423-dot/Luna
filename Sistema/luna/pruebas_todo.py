"""MiSistema prueba TODO su panel (pedido 2026-12-07: "haz que la IA pruebe todo el panel").

Pasos (cada uno da casos {caso, esperado, visto, ok}):
  1. datos   - el código: skin activo y archivos de datos al día (temperatura, hábitos, programas).
  2. rayita  - clic real en la rayita: se despliega; otro clic: se esconde. Clic en el escritorio vacío: se esconde.
  3. lectura - captura del panel; la IA con visión lee cada tarjeta y el código compara con los valores reales.
  4. ajustes - clic en cada botón: abre lo que debe (ajustes rápidos, notificaciones, Configuración); se cierra.
  5. hábitos - palomea un hábito y lo regresa; "+ Agregar" con un hábito de prueba que luego se borra.
  6. hora y × - las pruebas de pruebas_panel (reloj y cerrar programas).
Al final la IA da el veredicto; lo medido manda. Nunca toca tus programas ni tus datos (todo se deja como estaba).
"""
import base64
import ctypes
import io
import json
import re
import subprocess
import time

import psutil

from . import asistente, nucleo, pruebas_panel as pp, sensores

user32 = ctypes.windll.user32


def _caso(casos, caso, esperado, visto, ok, **extra):
    casos.append({"caso": caso, "esperado": esperado, "visto": visto, "ok": bool(ok), **extra})


def _panel():
    from .herramientas import diseno
    return next(w for w in diseno.actual().get("widgets", []) if w.get("tipo") == "panel")


def _bang(cfg, *args):
    from .herramientas import diseno
    diseno.bang(cfg, *args)


def _secciones(ini, patron):
    return [s for s in ini.sections() if re.fullmatch(patron, s)]


def _numeros(texto):
    return [int(n) for n in re.findall(r"-?\d+", str(texto))]


def _captura(caja):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=caja, all_screens=True)


def _brillantes(img):
    """Cuántos píxeles casi blancos hay (texto de las tarjetas). Escondido = casi ninguno."""
    g = img.convert("L")
    return sum(1 for v in g.getdata() if v > 200)


def _flyout_abierto():
    """Clase del panel de Windows abierto a la derecha (ajustes rápidos / notificaciones), o None."""
    from . import dock_sync
    ancho, alto = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    for x in range(ancho - 360, ancho - 20, 60):
        for y in range(120, alto - 20, 60):
            h = dock_sync._raiz_en(x, y)
            if dock_sync._es_flyout(h):
                return dock_sync._clase(h) or "flyout"
    return None


def _teclas(*vks):
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 2, 0)


def _escribir(texto):
    """Teclea texto Unicode (SendInput con KEYEVENTF_UNICODE)."""
    class KI(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                    ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]

    class INPUT(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("ki", KI), ("pad", ctypes.c_byte * 32)]
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_ulong), ("u", _U)]

    for ch in texto:
        for flags in (0x0004, 0x0004 | 0x0002):  # UNICODE, UNICODE|KEYUP
            i = INPUT(type=1)
            i.ki = KI(0, ord(ch), flags, 0, 0)
            user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))
        time.sleep(0.02)


# ---------------- 1. datos ----------------

def _paso_datos(cfg, casos, panel):
    from .herramientas import reparar
    activo = reparar._rainmeter_activos().get(f"MiSistema\\{panel['id']}")
    _caso(casos, "skin del panel activo en Rainmeter", "activo", "activo" if activo else "apagado", activo)
    c = sensores.carpeta(cfg)
    archivos = {"temperatura.txt": c / "temperatura.txt", "programas_panel.txt": c / "programas_panel.txt",
                "habitos_panel.txt": asistente.carpeta(cfg) / "habitos_panel.txt"}
    for nombre, ruta in archivos.items():
        edad = time.time() - ruta.stat().st_mtime if ruta.exists() else None
        _caso(casos, f"datos al día: {nombre}", "escrito hace < 2 min",
              "no existe" if edad is None else f"hace {round(edad)} s", edad is not None and edad < 120)


# ---------------- 2. rayita ----------------

def _paso_rayita(cfg, casos, panel, ini, vx, vy):
    s = ini["ZonaRayita"]
    rx = vx + int(s["X"]) + int(s["W"]) // 2
    ry = vy + int(s["Y"]) + int(s["H"]) // 2
    r = user32.GetSystemMetrics(0)
    caja = (vx, vy + 30, r, vy + 600)
    _bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    _bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
    time.sleep(1)
    escondido = _brillantes(_captura(caja))
    pp._clic(rx, ry)
    time.sleep(1.2)
    abierto = _brillantes(_captura(caja))
    _caso(casos, "clic en la rayita despliega las tarjetas", "aparecen", f"texto visible {escondido}->{abierto} px",
          abierto > escondido + 400)
    pp._clic(rx, ry)
    time.sleep(1.2)
    otra_vez = _brillantes(_captura(caja))
    _caso(casos, "otro clic en la rayita las esconde", "se esconden", f"texto visible {abierto}->{otra_vez} px",
          otra_vez < abierto - 400)
    # Clic fuera: solo en un punto donde está el ESCRITORIO vacío (nunca en una ventana tuya).
    from . import dock_sync
    ancho, alto = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    punto = None
    for x in range(200, ancho - 400, 120):
        for y in range(200, alto - 100, 120):
            c = dock_sync._clase(dock_sync._raiz_en(x, y))
            if c in ("Progman", "WorkerW"):
                punto = (x, y)
                break
        if punto:
            break
    if not punto:
        _caso(casos, "clic fuera (en el escritorio) las esconde", "se esconden",
              "no probado: no hay escritorio vacío a la vista (no doy clic sobre tus ventanas)", True, omitido=True)
        return
    pp._clic(rx, ry)
    time.sleep(1.2)
    antes = _brillantes(_captura(caja))
    pp._clic(*punto)
    time.sleep(1.5)
    despues = _brillantes(_captura(caja))
    _caso(casos, "clic fuera (en el escritorio) las esconde", "se esconden", f"texto visible {antes}->{despues} px",
          despues < antes - 400)


# ---------------- 3. lectura con visión ----------------

def _esperados(cfg, panel):
    """Lo que DEBE verse en cada tarjeta diseñada por la IA, medido por el código: {título: {etiqueta: (valor, tolerancia)}}."""
    temp = (sensores.carpeta(cfg) / "temperatura.txt").read_text(encoding="utf-8").split("|")
    num = lambda i: int(temp[i]) if len(temp) > i and temp[i].strip().isdigit() else None
    valores = {"cpu": (round(psutil.cpu_percent(interval=1)), 35), "ram": (round(psutil.virtual_memory().percent), 6),
               "disco_c": (round(psutil.disk_usage("C:\\").percent), 2), "temperatura_gpu": (num(0), 5),
               "uso_gpu": (num(1), 40), "temperatura_cpu": (num(2), 6)}
    from .herramientas import diseno
    esperado = {}
    for t in panel.get("tarjetas", []):
        if not isinstance(t, dict):
            continue
        datos = t.get("datos") or [t.get("dato")]
        e = {}
        for d in datos:
            if d in valores and valores[d][0] is not None:
                e[diseno.CORTO.get(d, d)] = valores[d]
            elif d == "habitos_lista":
                e["hábitos"] = ([n for n, _ in asistente.lista_hoy(cfg)], None)
            elif d == "programas_abiertos":
                campos = (sensores.carpeta(cfg) / "programas_panel.txt").read_text(encoding="utf-8").split("|")[1:]
                e["programas"] = ([c for c in campos if c], None)
        if e:
            esperado[t["titulo"]] = e
    return esperado


def _paso_lectura(cfg, casos, panel, ini, vx, vy):
    from pydantic import BaseModel
    r = user32.GetSystemMetrics(0)
    _bang(cfg, "!ShowMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    _bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
    time.sleep(2)
    esperado = _esperados(cfg, panel)
    img = _captura((vx, vy, r, user32.GetSystemMetrics(1)))  # hasta abajo: con "- 30" se cortaba la última fila
    _bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    pp.CARPETA.mkdir(exist_ok=True)
    img.save(pp.CARPETA / "panel_completo.png")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    class Tarjeta(BaseModel):
        titulo: str
        textos: list[str]  # cada renglón o valor tal como se ve: "CPU 2%", "gym", "Warp"

    class Lectura(BaseModel):
        tarjetas: list[Tarjeta]

    modelo = pp.modelo_vision(cfg)
    print(f"  [prueba] {modelo} está leyendo las tarjetas de la captura...")
    leido = nucleo.chat_json(cfg, modelo, [{"role": "user", "images": [base64.b64encode(buf.getvalue()).decode()],
                                            "content": "Es un panel de escritorio con tarjetas. Por cada tarjeta da su "
                                            "título y TODOS los textos que tiene, cada uno como se ve (nombre y valor "
                                            "juntos, p. ej. 'CPU 2%', 'GPU 39°'). Copia, no inventes."}],
                             Lectura, temperatura=0)
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower().replace("á", "a").replace("é", "e").replace("í", "i")
                            .replace("ó", "o").replace("ú", "u"))
    for titulo, cosas in esperado.items():
        vista = next((t for t in leido.tarjetas if norm(t.titulo) == norm(titulo)), None) or \
            next((t for t in leido.tarjetas if norm(titulo)[:6] in norm(t.titulo)), None)
        if vista is None:
            _caso(casos, f"tarjeta '{titulo}' se ve", "aparece", "la IA no la encontró en la captura", False)
            continue
        texto = " | ".join(vista.textos)
        for etiqueta, (valor, tol) in cosas.items():
            if tol is None:  # listas de nombres: deben verse todos (los cortados con "..." cuentan por su inicio)
                faltan = [n for n in valor if not any(norm(n)[:8] in norm(x) or norm(x)[:8] in norm(n)
                                                      for x in vista.textos)]
                _caso(casos, f"'{titulo}': {etiqueta}", ", ".join(valor) or "(vacío)", texto,
                      not faltan, faltan=faltan)
                continue
            linea = next((x for x in vista.textos if norm(etiqueta) in norm(x)), "")
            nums = _numeros(linea)
            ok = bool(nums) and abs(nums[-1] - valor) <= tol
            _caso(casos, f"'{titulo}': {etiqueta}", f"{valor} (±{tol})", linea or "(no se leyó)", ok)


# ---------------- 4. botones de ajustes ----------------

def _paso_ajustes(cfg, casos, panel, ini, vx, vy):
    from .herramientas import diseno
    if "ajustes" not in panel.get("tarjetas", []):
        return
    esperado = {"ajustes_rapidos": "ControlCenterWindow", "volumen": "ControlCenterWindow",
                "notificaciones": "notificaciones", "configuracion": "SystemSettings.exe"}
    for j, boton in enumerate(diseno.AJUSTES_PANEL):
        s = ini[f"Aj{j}"]
        _bang(cfg, "!ShowMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
        _bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
        time.sleep(1)
        ya_config = any(p.info["name"] == "SystemSettings.exe" for p in psutil.process_iter(["name"]))
        pp._clic(vx + int(s["X"]), vy + int(s["Y"]))
        visto = None
        fin = time.monotonic() + 6
        while time.monotonic() < fin and not visto:
            time.sleep(0.5)
            if esperado[boton] == "SystemSettings.exe":
                visto = "SystemSettings.exe" if any(p.info["name"] == "SystemSettings.exe"
                                                    for p in psutil.process_iter(["name"])) and not ya_config else None
            else:
                visto = _flyout_abierto()
        if esperado[boton] == "notificaciones":
            ok = visto is not None and visto != "ControlCenterWindow"
        else:
            ok = visto == esperado[boton]
        _caso(casos, f"botón {boton} abre lo suyo", esperado[boton], visto or "no se abrió nada", ok)
        # Cerrarlo (dejar todo como estaba)
        if esperado[boton] == "SystemSettings.exe":
            if not ya_config:
                subprocess.run(["taskkill", "/IM", "SystemSettings.exe", "/F"], capture_output=True)
        elif visto:
            _teclas(0x5B, 0x41 if visto == "ControlCenterWindow" else 0x4E)  # Win+A / Win+N lo cierran
        time.sleep(1.2)
        if _flyout_abierto():
            _teclas(0x1B)  # Esc
            time.sleep(0.8)


# ---------------- 5. hábitos ----------------

def _paso_habitos(cfg, casos, panel, ini, vx, vy):
    lista_t = next((t for t in panel.get("tarjetas", []) if isinstance(t, dict) and t.get("forma") == "lista"), None)
    if lista_t is None:
        return
    lista = asistente.lista_hoy(cfg)
    _bang(cfg, "!ShowMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    _bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
    time.sleep(1)
    if lista:
        casilla = _secciones(ini, r"T\d+Casilla1")[0]
        cx, cy = (int(v) for v in ini[casilla]["Shape"].split()[1].split(",")[:2])
        antes = lista[0][1]
        pp._clic(vx + cx, vy + cy)
        time.sleep(2.5)
        despues = asistente.lista_hoy(cfg)[0][1]
        _caso(casos, f"palomear '{lista[0][0]}' desde el panel", "cambia hecho/no hecho",
              f"{'hecho' if antes else 'no hecho'} -> {'hecho' if despues else 'no hecho'}", despues != antes)
        if despues != antes:  # se regresa como estaba
            pp._clic(vx + cx, vy + cy)
            time.sleep(2.5)
            regreso = asistente.lista_hoy(cfg)[0][1] == antes
            _caso(casos, "segundo clic lo regresa como estaba", "como antes", "sí" if regreso else "no", regreso)
            if not regreso:
                asistente.alternar_hoy(cfg, 1)
                asistente.actualizar_widget(cfg)
    # "+ Agregar" con un hábito de prueba (se borra al final)
    nombre = "prueba misistema"
    s = ini[_secciones(ini, r"T\d+Agregar")[0]]
    pp._clic(vx + int(s["X"]) - 25, vy + int(s["Y"]) + 8)
    time.sleep(1.2)
    _escribir(nombre)
    time.sleep(0.3)
    _teclas(0x0D)  # Enter
    creado = False
    fin = time.monotonic() + 8
    while time.monotonic() < fin and not creado:
        time.sleep(0.5)
        creado = any(n.lower() == nombre for n, _ in asistente.lista_hoy(cfg))
    _caso(casos, "'+ Agregar' crea un hábito escrito en el panel", f"aparece '{nombre}'",
          "creado" if creado else "no se creó", creado)
    with asistente.conectar(cfg) as db:  # borrar el de prueba (y sus registros)
        fila = db.execute("SELECT id FROM habitos WHERE nombre = ?", (nombre,)).fetchone()
        if fila:
            db.execute("DELETE FROM registros WHERE habito = ?", (fila[0],))
            db.execute("DELETE FROM habitos WHERE id = ?", (fila[0],))
    asistente.actualizar_widget(cfg)
    _bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")


# ---------------- todo junto ----------------

def probar_todo(cfg):
    import ctypes.wintypes as wt
    from pydantic import BaseModel
    from .herramientas import sistema
    panel = _panel()
    archivo, ini = pp._leer_ini_panel(panel)
    vx, vy = pp._ventana_skin(archivo.name)
    antes = wt.POINT()
    user32.GetCursorPos(ctypes.byref(antes))
    casos = []
    pasos = [("datos", lambda: _paso_datos(cfg, casos, panel)),
             ("rayita", lambda: _paso_rayita(cfg, casos, panel, ini, vx, vy)),
             ("ajustes", lambda: _paso_ajustes(cfg, casos, panel, ini, vx, vy)),
             ("hábitos", lambda: _paso_habitos(cfg, casos, panel, ini, vx, vy)),
             ("lectura", lambda: _paso_lectura(cfg, casos, panel, ini, vx, vy))]
    try:
        for nombre, paso in pasos:
            print(f"  [prueba] {nombre}...")
            try:
                paso()
            except Exception as e:  # noqa: BLE001 - un paso roto no detiene los demás
                _caso(casos, f"paso {nombre}", "sin errores", f"{type(e).__name__}: {e}", False)
    finally:
        user32.SetCursorPos(antes.x, antes.y)
        _bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    # Reloj y × (sus propias pruebas; sus resultados se suman aquí)
    print("  [prueba] reloj...")
    hora = pp.probar_hora(cfg)
    _caso(casos, "reloj (formato, hora que se ve, a. m./p. m.)", "FUNCIONA", hora.split("\n")[0],
          hora.startswith("FUNCIONA"), detalle=hora.split("\n\nIA:")[0])
    if any(isinstance(t, dict) and t.get("dato") == "programas_abiertos" for t in panel.get("tarjetas", [])):
        print("  [prueba] × de programas...")
        cierre = pp.probar_cierre(cfg)
        _caso(casos, "× de programas (ventana, bandeja, ¿guardar?)", "FUNCIONA", cierre.split("\n")[0],
              cierre.startswith("FUNCIONA"), detalle=cierre.split("\n\nIA:")[0])
    todo_ok = all(c["ok"] for c in casos)

    class Veredicto(BaseModel):
        funciona: bool
        resumen: str

    modelo = pp.modelo_vision(cfg)
    prompt = ("Eres el verificador de Luna. Se probó TODO el panel de escritorio con clics reales y una captura "
              "leída con visión. Resultados medidos:\n"
              f"{json.dumps(casos, ensure_ascii=False, indent=1)[:9000]}\n\n"
              "Di si funciona (true solo si todos los casos dieron ok) y un resumen en español de 3 o 4 frases: qué "
              "partes funcionan y, si algo falló, qué y en qué paso.")
    try:
        v = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Veredicto, temperatura=0)
        funciona, resumen = v.funciona, v.resumen
    except Exception as e:  # noqa: BLE001
        funciona, resumen = todo_ok, f"(La IA no respondió: {e})"
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    if funciona != todo_ok:
        resumen += f"\n(Ojo: lo medido dice {'que todo pasó' if todo_ok else 'que hubo fallos'}; manda lo medido.)"
        funciona = todo_ok
    sistema.bitacora("prueba_panel_completa", "aplicado" if funciona else "falló",
                     {"casos": len(casos), "fallos": sum(not c["ok"] for c in casos)}, resultado=resumen[:300],
                     origen="prueba")
    filas = "\n".join(f"  {'✔' if c['ok'] else '✘'} {c['caso']}: esperado {c['esperado']}; visto {c['visto']}"
                      for c in casos)
    return (f"{'FUNCIONA' if funciona else 'NO FUNCIONA'} ({sum(c['ok'] for c in casos)}/{len(casos)})\n{filas}"
            f"\n\nIA: {resumen}\nCaptura: {pp.CARPETA / 'panel_completo.png'}")
