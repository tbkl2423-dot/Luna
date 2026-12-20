"""Asistente personal: hábitos, pendientes y recordatorios. Todo es CÓDIGO; la IA solo entiende la petición.

Datos SOLO en tu equipo (config.json -> asistente.carpeta, en el disco de IA), en una base SQLite.
Van APARTE de la memoria compartida a propósito: así ningún otro agente ve tus pendientes ni te
los saca cuando preguntas otra cosa (regla de oro: solo a petición).

Recordatorios: una tarea de una sola vez en el Programador de tareas de Windows (o `at` en Linux)
que muestra una notificación a su hora. No queda nada nuestro corriendo; la IA tampoco.
"""
import base64
import os
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
NOTIFICAR = Path(__file__).resolve().parent / "notificar.ps1"


def carpeta(cfg):
    c = Path(cfg["asistente"]["carpeta"])
    c.mkdir(parents=True, exist_ok=True)
    return c


def conectar(cfg):
    db = sqlite3.connect(carpeta(cfg) / "asistente.db")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS habitos (id INTEGER PRIMARY KEY, nombre TEXT UNIQUE COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS registros (habito INTEGER, fecha TEXT, UNIQUE(habito, fecha));
        CREATE TABLE IF NOT EXISTS pendientes (id INTEGER PRIMARY KEY, texto TEXT, creado TEXT, hecho TEXT);
        CREATE TABLE IF NOT EXISTS recordatorios (id INTEGER PRIMARY KEY, texto TEXT, cuando TEXT, tarea TEXT, cancelado INTEGER DEFAULT 0);
    """)
    return db


def bonita(dt):
    t = f"{DIAS[dt.weekday()]} {dt.day} {MESES[dt.month - 1]}"
    return t + (f", {dt:%H:%M}" if isinstance(dt, datetime) else "")


# ---------------- Fechas: la IA da piezas simples; el calendario lo hace el código ----------------

def resolver_dia(dia, hoy=None):
    """'hoy' | 'mañana' | 'pasado mañana' | 'ayer' | 'anteayer' | día de la semana | 'YYYY-MM-DD' -> date."""
    hoy = hoy or date.today()
    d = (dia or "hoy").strip().lower().replace("miercoles", "miércoles").replace("sabado", "sábado")
    fijos = {"hoy": 0, "mañana": 1, "manana": 1, "pasado mañana": 2, "pasado manana": 2, "ayer": -1, "anteayer": -2}
    if d in fijos:
        return hoy + timedelta(days=fijos[d])
    if d in DIAS:
        return hoy + timedelta(days=(DIAS.index(d) - hoy.weekday()) % 7)  # el próximo (hoy si es hoy)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        return date.fromisoformat(d)
    raise ValueError(f"No entendí el día «{dia}».")


def resolver_momento(dia=None, hora=None, en_minutos=None, ahora=None):
    """Fecha y hora exactas de un recordatorio. Siempre en el futuro, o error."""
    ahora = ahora or datetime.now().replace(second=0, microsecond=0)
    if en_minutos is not None:
        return ahora + timedelta(minutes=int(en_minutos))
    if not hora or not re.fullmatch(r"\d{1,2}:\d{2}", hora):
        raise ValueError("Falta la hora (ej. 09:00).")
    h, m = map(int, hora.split(":"))
    momento = datetime.combine(resolver_dia(dia, ahora.date()), time(h, m))
    if momento <= ahora and (dia or "").lower() in DIAS:
        momento += timedelta(days=7)  # "el lunes a las 9" dicho un lunes a las 10 = el próximo lunes
    if momento <= ahora:
        raise ValueError(f"{bonita(momento)} ya pasó.")
    return momento


# ---------------- Hábitos ----------------

def racha(fechas, hoy=None):
    """(racha actual, mejor racha). La actual sigue viva si lo hiciste hoy o ayer."""
    hoy = hoy or date.today()
    dias = sorted({date.fromisoformat(f) for f in fechas})
    mejor = actual = 0
    previo = None
    for d in dias:
        actual = actual + 1 if previo and d - previo == timedelta(days=1) else 1
        mejor, previo = max(mejor, actual), d
    if not dias or (hoy - dias[-1]).days > 1:
        actual = 0
    return actual, mejor


def registrar_habito(cfg, habito, dia="hoy"):
    fecha = resolver_dia(dia)
    if fecha > date.today():
        raise ValueError("No se puede registrar un hábito en el futuro.")
    with conectar(cfg) as db:
        db.execute("INSERT OR IGNORE INTO habitos(nombre) VALUES (?)", (habito.strip(),))
        hid, nombre = db.execute("SELECT id, nombre FROM habitos WHERE nombre = ?", (habito.strip(),)).fetchone()
        db.execute("INSERT OR IGNORE INTO registros VALUES (?, ?)", (hid, fecha.isoformat()))
        fechas = [f for (f,) in db.execute("SELECT fecha FROM registros WHERE habito = ?", (hid,))]
    actual, mejor = racha(fechas)
    return f"Registrado: {nombre} ({bonita(fecha)}). Racha: {actual} día(s), mejor: {mejor}."


def ver_habitos(cfg, habito=None):
    with conectar(cfg) as db:
        filas = db.execute("SELECT id, nombre FROM habitos" + (" WHERE nombre = ?" if habito else "") + " ORDER BY nombre",
                           (habito,) if habito else ()).fetchall()
        if not filas:
            return f"No tengo registros de «{habito}»." if habito else "Aún no registras hábitos."
        hoy, lineas = date.today(), []
        for hid, nombre in filas:
            fechas = [f for (f,) in db.execute("SELECT fecha FROM registros WHERE habito = ?", (hid,))]
            actual, mejor = racha(fechas)
            mes = sum(1 for f in fechas if (hoy - date.fromisoformat(f)).days < 30)
            lineas.append(f"- {nombre}: racha {actual} día(s) (mejor {mejor}), {mes}/30 días este mes"
                          + (", hoy ✓" if hoy.isoformat() in fechas else ""))
    return "\n".join(lineas)


# ---------------- Pendientes ----------------

def apuntar_pendiente(cfg, texto):
    with conectar(cfg) as db:
        n = db.execute("INSERT INTO pendientes(texto, creado) VALUES (?, ?)", (texto.strip(), date.today().isoformat())).lastrowid
    return f"Apuntado (#{n}): {texto.strip()}"


def abiertos(cfg):
    with conectar(cfg) as db:
        return db.execute("SELECT id, texto, creado FROM pendientes WHERE hecho IS NULL ORDER BY id").fetchall()


def listar_pendientes(cfg):
    filas = abiertos(cfg)
    if not filas:
        return "No tienes pendientes."
    return "Pendientes:\n" + "\n".join(f"- #{i} {t}" + (f" (desde {bonita(date.fromisoformat(c))})" if c != date.today().isoformat() else "")
                                       for i, t, c in filas)


def completar_pendiente(cfg, id):
    with conectar(cfg) as db:
        fila = db.execute("SELECT texto FROM pendientes WHERE id = ? AND hecho IS NULL", (id,)).fetchone()
        if not fila:
            raise ValueError(f"No hay un pendiente abierto #{id}.")
        db.execute("UPDATE pendientes SET hecho = ? WHERE id = ?", (date.today().isoformat(), id))
    return f"Hecho: #{id} {fila[0]}"


# ---------------- Recordatorios ----------------

TAREA_PS = r"""
$t = New-ScheduledTaskTrigger -Once -At ([datetime]'{cuando}')
$t.EndBoundary = ([datetime]'{cuando}').AddDays(1).ToString('s')
$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '--headless powershell -NoProfile -ExecutionPolicy Bypass -File "{script}" -Texto64 {texto64}'
# StartWhenAvailable: si la PC estaba apagada a esa hora, suena en cuanto la prendas. Se borra sola después.
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -DeleteExpiredTaskAfter (New-TimeSpan -Days 1)
Register-ScheduledTask -TaskPath '\MiSistema\' -TaskName '{nombre}' -Trigger $t -Action $a -Settings $s -ErrorAction Stop | Out-Null
"""


def _programar(nombre, cuando, texto):
    texto64 = base64.b64encode(texto.encode("utf-8")).decode()
    if os.name == "nt":
        script = TAREA_PS.format(cuando=cuando.isoformat(), script=NOTIFICAR, texto64=texto64, nombre=nombre)
        p = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, errors="replace")
        if p.returncode:
            raise RuntimeError(f"No pude crear la tarea: {p.stderr.strip()[:300]}")
        return nombre
    # shortcut: Linux usa `at` (sobrevive reinicios); requiere el paquete at y atd activo. Sin probar aún (Kali pendiente).
    entorno = f"DISPLAY={os.environ.get('DISPLAY', ':0')} DBUS_SESSION_BUS_ADDRESS={os.environ.get('DBUS_SESSION_BUS_ADDRESS', '')}"
    p = subprocess.run(["at", "-t", cuando.strftime("%Y%m%d%H%M")], capture_output=True, text=True,
                       input=f"{entorno} notify-send Recordatorio \"$(echo {texto64} | base64 -d)\"\n")
    m = re.search(r"job (\d+)", p.stderr)
    if not m:
        raise RuntimeError(f"No pude programar con at: {p.stderr.strip()[:300]}")
    return m.group(1)


def crear_recordatorio(cfg, texto, cuando):
    with conectar(cfg) as db:
        n = db.execute("INSERT INTO recordatorios(texto, cuando) VALUES (?, ?)", (texto.strip(), cuando.isoformat())).lastrowid
        try:
            tarea = _programar(f"Recordatorio_{n}", cuando, texto.strip())
        except Exception:
            db.execute("DELETE FROM recordatorios WHERE id = ?", (n,))
            raise
        db.execute("UPDATE recordatorios SET tarea = ? WHERE id = ?", (tarea, n))
    return f"Recordatorio #{n}: «{texto.strip()}» el {bonita(cuando)}."


def proximos(cfg):
    with conectar(cfg) as db:
        return db.execute("SELECT id, texto, cuando FROM recordatorios WHERE cancelado = 0 AND cuando > ? ORDER BY cuando",
                          (datetime.now().isoformat(),)).fetchall()


def listar_recordatorios(cfg):
    filas = proximos(cfg)
    return ("Recordatorios:\n" + "\n".join(f"- #{i} {bonita(datetime.fromisoformat(c))}: {t}" for i, t, c in filas)
            if filas else "No tienes recordatorios programados.")


def cancelar_recordatorio(cfg, id):
    with conectar(cfg) as db:
        fila = db.execute("SELECT texto, tarea FROM recordatorios WHERE id = ? AND cancelado = 0", (id,)).fetchone()
        if not fila:
            raise ValueError(f"No hay un recordatorio activo #{id}.")
        if os.name == "nt":
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"Unregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName '{fila[1]}' -Confirm:$false"],
                           capture_output=True)
        else:
            subprocess.run(["atrm", fila[1]], capture_output=True)
        db.execute("UPDATE recordatorios SET cancelado = 1 WHERE id = ?", (id,))
    return f"Cancelado: #{id} {fila[0]}"


# ---------------- Archivos para el widget de Rainmeter ----------------

def actualizar_widget(cfg):
    """Escribe pendientes.txt y habitos.txt: el widget de Rainmeter solo los lee (no corre la IA)."""
    c = carpeta(cfg)
    (c / "pendientes.txt").write_text("\n".join(f"• {t}" for _, t, _ in abiertos(cfg)) or "Sin pendientes", encoding="utf-8")
    (c / "habitos.txt").write_text(ver_habitos(cfg).replace("- ", "• "), encoding="utf-8")
    (c / "habitos_panel.txt").write_text(linea_panel(cfg), encoding="utf-8")
    lista_al_panel(cfg)
    tablero_norbanner(cfg)
    if os.name == "nt":  # widget de hábitos de Luna en el escritorio de Norbanner (2026-12-16)
        from . import widgets_datos
        widgets_datos.escribir("luna_habitos.json", widgets_datos.habitos(cfg))


def tablero_norbanner(cfg):
    """Hábitos del tablero de Norbanner (parche tablero_luna.rs, 2026-12-16): una línea 'marcar' con pythonw y
    habitos_panel.py, y una por hábito: '1' o '0' (hecho hoy), tabulador, nombre. Un clic ahí corre
    `habitos_panel.py marcar <n>` y esto se reescribe."""
    if os.name != "nt":
        return None
    raiz = Path(__file__).resolve().parent
    pyw = raiz.parent / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.is_file():
        pyw = Path(sys.executable).with_name("pythonw.exe")
    lineas = [f"marcar\t{pyw}\t{raiz / 'habitos_panel.py'}"]
    lineas += [f"{int(hecho)}\t{nombre.replace(chr(9), ' ')}" for nombre, hecho in lista_hoy(cfg)]
    destino = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "luna_habitos.txt"
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    os.replace(tmp, destino)
    # Temperatura del procesador en el tablero (2026-12-16, "en los widgets agregame las temperaturas"): la carpeta
    # donde LibreHardwareMonitor escribe su registro; el tablero lee su última fila.
    try:
        lhm = os.path.expandvars(cfg["windows"]["programas"]["librehardwaremonitor"]["carpeta"])
    except (KeyError, TypeError):
        lhm = None
    if lhm:
        sensores = destino.with_name("luna_sensores.txt")
        if not sensores.is_file() or sensores.read_text(encoding="utf-8").strip() != lhm:
            sensores.write_text(lhm + "\n", encoding="utf-8")
    return destino


# ---------------- Lista de hábitos del panel (palomear y agregar con un clic) ----------------
# Rainmeter no ejecuta nada nuestro salvo habitos_panel.py con "marcar <n>" o "agregar" (lo escrito se lee de un
# archivo, nunca va en la línea de comandos). Pedido 2026-12-07: "me debe permitir agregar y palomear".
# 2 columnas de FILAS_LISTA en la tarjeta (diseno.py). Con 6 en una columna, al agregar el 7.º hábito el último en
# orden alfabético dejaba de verse y parecía borrado (2026-12-08); en la base de datos siguen todos.
FILAS_LISTA = 6
MAX_LISTA = 2 * FILAS_LISTA
NOMBRE_OK = re.compile(r"[^\w áéíóúñÁÉÍÓÚÑüÜ.,:()/+-]")


def limpiar_nombre(texto):
    return NOMBRE_OK.sub("", str(texto)).strip()[:30]


def crear_habito(cfg, nombre):
    nombre = limpiar_nombre(nombre)
    if not nombre:
        return None
    with conectar(cfg) as db:
        db.execute("INSERT OR IGNORE INTO habitos(nombre) VALUES (?)", (nombre,))
    return nombre


def lista_hoy(cfg):
    """[(nombre, hecho_hoy)] en orden alfabético, los primeros MAX_LISTA."""
    hoy = date.today().isoformat()
    with conectar(cfg) as db:
        filas = db.execute("SELECT h.nombre, EXISTS(SELECT 1 FROM registros r WHERE r.habito = h.id AND r.fecha = ?) "
                           "FROM habitos h ORDER BY h.nombre LIMIT ?", (hoy, MAX_LISTA)).fetchall()
    return [(n, bool(x)) for n, x in filas]


def alternar_hoy(cfg, indice):
    """Palomea o despalomea el hábito número `indice` (1..) de lista_hoy."""
    lista = lista_hoy(cfg)
    if not 1 <= indice <= len(lista):
        return None
    nombre, hecho = lista[indice - 1]
    with conectar(cfg) as db:
        hid = db.execute("SELECT id FROM habitos WHERE nombre = ?", (nombre,)).fetchone()[0]
        if hecho:
            db.execute("DELETE FROM registros WHERE habito = ? AND fecha = ?", (hid, date.today().isoformat()))
        else:
            db.execute("INSERT OR IGNORE INTO registros VALUES (?, ?)", (hid, date.today().isoformat()))
    return nombre, not hecho


def lista_al_panel(cfg):
    """Escribe las variables de la lista (habitos_lista.inc, lo lee el panel al cargar) y se las manda al panel
    abierto por WM_COPYDATA para que se vea al instante, sin recargarlo (recargar lo cerraría)."""
    if os.name != "nt":
        return
    from .herramientas import diseno
    paneles = [w for w in diseno.actual().get("widgets", []) if w.get("tipo") == "panel"]
    lista = lista_hoy(cfg)
    acento = diseno._rgba((paneles[0].get("color") if paneles else None) or "#8B5CF6")
    valores = {}
    for i in range(1, MAX_LISTA + 1):
        nombre, hecho = lista[i - 1] if i <= len(lista) else ("", False)
        nombre = nombre.replace('"', "").replace("[", "").replace("]", "")
        valores[f"Hab{i}"] = nombre
        valores[f"HabCol{i}"] = (acento if hecho else "60,60,64,255") if nombre else "0,0,0,0"
        valores[f"HabMarca{i}"] = "" if hecho else ""
    valores["HabVacio"] = "" if lista else "Aún no tienes hábitos: toca + Agregar"
    (carpeta(cfg) / "habitos_lista.inc").write_text(
        "[Variables]\n" + "\n".join(f"{k}={v}" for k, v in valores.items()) + "\n", encoding="utf-16")
    if paneles:
        from . import dock_sync
        for w in paneles:
            c = f"MiSistema\\{w['id']}"
            dock_sync._bangs("".join(f'[!SetVariable {k} "{v}" "{c}"]' for k, v in valores.items())
                             + f'[!UpdateMeterGroup ListaHab "{c}"][!UpdateMeasure mHabArch "{c}"][!Redraw "{c}"]')


def linea_panel(cfg, hoy=None):
    """Una línea para las tarjetas de hábitos del panel: hechos hoy|total|7 conteos (del más viejo a hoy)|7 iniciales.
    Rainmeter la parte con una expresión regular; aquí no hay nada que la IA tenga que decidir."""
    hoy = hoy or date.today()
    dias = [hoy - timedelta(days=i) for i in range(6, -1, -1)]
    with conectar(cfg) as db:
        total = db.execute("SELECT COUNT(*) FROM habitos").fetchone()[0]
        cuenta = dict(db.execute("SELECT fecha, COUNT(*) FROM registros WHERE fecha >= ? GROUP BY fecha",
                                 (dias[0].isoformat(),)).fetchall())
    conteos = [cuenta.get(d.isoformat(), 0) for d in dias]
    iniciales = [DIAS[d.weekday()][0].upper() for d in dias]
    return "|".join(map(str, [conteos[-1], total, *conteos, *iniciales]))
