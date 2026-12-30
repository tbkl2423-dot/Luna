"""Centinela: escaneo PERMANENTE de anomalías + resolución de problemas (2026-12-09, pedido del usuario: "que la IA
tenga escaneo permanente de la PC para detectar anomalías y que tenga resolución de problemas").

Antes: la vigía solo guardaba muestras; los problemas se veían en el informe del día siguiente o cuando el usuario
pedía `luna revisa la salud`. Ahora la vigía llama a `tick` y, cada `vigia.anomalias_min` (10 min), en un hilo,
el CÓDIGO (sin IA: el 9B inventa y omite) revisa:
  - Temperaturas de GPU/CPU ahora contra los umbrales; RAM casi llena.
  - Discos (SMART): errores sin corregir que SUBEN, salud distinta de Healthy, desgaste.
  - Aparatos que fallan o desaparecen (Bluetooth, Wi-Fi, video, sonido...), con su nombre (2026-12-27).
  - Pruebas reales cada 6 h (pruebas_reales.py): Luna usa la pieza y mira si responde, sin creerle a Windows.
  - Errores críticos NUEVOS de Windows (pantallazos, apagones, GPU, disco, Bluetooth...; lista de salud.EVENTOS).
  - Internet: conexiones nuevas que se pierden aunque el ping salga bien (red_ia.py, 2026-12-29).
  - Ollama, tareas de MiSistema, y el diseño/panel (reparar.diagnosticar).
  - Espacio libre, solo cada `vigia.espacio_h` horas (consultarlo seguido despierta el HDD).
Jugando o en stream también revisa (el calor importa más ahí), en modo ligero: sin panel (está pausado a
propósito), sin espacio ni respaldo (no carga el disco), y solo libera memoria.
Resolución AUTOMÁTICA (2026-12-09, usuario: "arregla la IA intensamente en eso"). Desde el 2026-12-29 Ollama decide qué hacer con
cada anomalía (centinela_ia.py); aquí solo se mide y se ejecuta. Sin preguntar al usuario, todo lo que
no pide administrador y no borra nada tuyo; cada arreglo queda en la bitácora (origen "centinela") y en el aviso:
  - panel     : reabre/regenera panel, barra, skins de ejemplo, barra oculta y animaciones (tu diseño guardado).
  - ollama    : si no responde, lo arranca (sin él la IA no piensa).
  - tareas    : tareas de MiSistema desactivadas -> las activa; con error o sin correr -> las corre.
  - respaldo  : disco con errores -> copia (solo LEE el disco malo) sus archivos a otro disco, cada 24 h o en
                cuanto suben los errores.
  - memoria   : RAM llena o GPU caliente -> saca de la memoria los modelos de IA que no se están usando.
  - espacio   : poco espacio en el disco de %TEMP% -> borra temporales de más de 7 días.
Lo que pide administrador (drivers, Bluetooth, mods de Windhawk) o no tiene arreglo por software (calor, sectores
dañados) llega en UNA notificación con el comando; `luna anomalias` lo muestra y ofrece arreglar (s/N).
`vigia.auto` lista los arreglos encendidos; cada uno se intenta a lo más cada 6 h (el respaldo, cada 24 h).
Mismo aviso: se repite a lo más cada 24 h (no spamea).
"""
import base64
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import autoreparar, sensores
from . import rutas

REPETIR_H = 24
REINTENTO_ARREGLO_H = 6
NOTIFICAR = Path(__file__).resolve().parent / "notificar.ps1"
SALUD = "`luna revisa la salud del equipo`"

EVENTOS_NUEVOS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ev = Get-WinEvent -FilterHashtable @{{LogName='System'; Level=1,2; StartTime=[datetime]'{desde}'}} -MaxEvents 300
{sin_ruido}$ev | Group-Object ProviderName, Id | ForEach-Object {{
  $e = $_.Group[0]
  $m = ($e.Message -split "`n")[0]; if ($m.Length -gt 100) {{ $m = $m.Substring(0,100) }}
  @{{prov=$e.ProviderName; id=$e.Id; n=$_.Count; ultimo=$e.TimeCreated.ToString('yyyy-MM-dd HH:mm'); msg=$m}}
}} | ConvertTo-Json -Compress
"""


# ---------------- Estado ----------------

def _archivo(cfg):
    return sensores.carpeta(cfg) / "centinela.json"


def cargar_estado(cfg):
    f = _archivo(cfg)
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_estado(cfg, estado):
    _archivo(cfg).write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")


def _anomalia(clave, texto, grave=False, comando=None, arreglo=None, auto=None, datos=None):
    """arreglo = clave de reparar.reparar (panel/diseño); auto = arreglo automático (ACCIONES);
    comando = qué escribir para resolverlo a mano."""
    return {"clave": clave, "texto": texto, "grave": grave, "comando": comando, "arreglo": arreglo,
            "auto": auto or ("panel" if arreglo else None), "datos": datos or {}}


# ---------------- Revisiones (solo leen) ----------------

def temperaturas(cfg, m=None):
    u = cfg["sensores"].get("umbrales", {})
    s = cfg.get("salud", {})
    m = m if m is not None else sensores.leer({"temp_cpu": cfg["sensores"].get("temp_cpu")})
    r = []
    g, c = m.get("gpu_temp_c"), m.get("cpu_temp_c")
    if g is not None and g >= u.get("gpu_temp_c", 85):
        r.append(_anomalia("temp_gpu", f"La GPU está a {g} °C (límite {u.get('gpu_temp_c', 85)}).", True,
                           "revisa ventiladores/polvo; `luna que esta jalando recursos` dice qué la usa", auto="memoria"))
    if c is not None and c >= s.get("temp_cpu_max_c", 90):
        r.append(_anomalia("temp_cpu", f"El CPU está a {c} °C (límite {s.get('temp_cpu_max_c', 90)}).", True,
                           "revisa el disipador; `luna que esta jalando recursos` dice qué lo usa"))
    tope_ram = s.get("ram_critica_pct", 92)
    if (m.get("ram_pct") or 0) >= tope_ram:
        r.append(_anomalia("ram", f"La RAM está al {m['ram_pct']} % (límite {tope_ram}).", False,
                           "`luna que se come la RAM`", auto="memoria"))
    return r


def discos(cfg, estado):
    """SMART (lo escribe la tarea diaria). Lo grave es que los errores SUBAN: el disco se está muriendo."""
    from . import informe
    datos, fecha = informe.smart(cfg)
    r = [_anomalia(f"espacio_no_cuadra:{letra}", t, True, f"`chkdsk {letra}: /scan` como administrador")
         for ok, t, letra in informe.espacio_disco(cfg) if ok is False]
    # "smart_disco": desde el 2026-12-27 se cuentan los errores que da el disco, no los de Windows; no se comparan entre sí.
    previos = estado.setdefault("smart_disco", {})
    # La tarea terminaba «bien» según Windows y escribía en otra carpeta: 11 días con datos viejos sin que nadie avisara.
    if fecha and datetime.now() - fecha > timedelta(days=2):
        r.append(_anomalia("smart_viejo", f"La salud de los discos no se lee desde el {fecha:%Y-%m-%d}, aunque la tarea diga que "
                           "corrió bien.", True, "`luna automaticos instalar`"))
    for d in datos or []:
        n = d.get("nombre") or "?"
        err = d.get("ReadErrorsUncorrected") or 0
        antes = previos.get(n)
        cambiar = "planea cambiarlo; yo respaldo sus archivos solo"
        if antes is not None and err > antes:
            r.append(_anomalia(f"smart_sube:{n}:{err}", f"Disco {n}: los errores sin corregir SUBIERON de {antes} a "
                               f"{err}. Se está dañando.", True, cambiar, auto="respaldo",
                               datos={"disco": n, "urgente": True}))
        elif err > 0:
            r.append(_anomalia(f"smart:{n}", f"Disco {n}: {err} errores de lectura sin corregir (sectores dañados). "
                               "Eso no se arregla por software: conviene respaldar y cambiar el disco.",
                               True, cambiar, auto="respaldo", datos={"disco": n}))
        contadores = estado.setdefault("smart_suben", {}).setdefault(n, {})
        for que, valor in (d.get("suben") or {}).items():
            antes_v = contadores.get(que, valor)
            contadores[que] = valor
            if que == "transmision" and valor > antes_v:
                r.append(_anomalia(f"smart_cable:{n}", f"Disco {n}: {valor - antes_v} errores de transmisión nuevos.", True,
                                   "apaga la PC y cambia o vuelve a conectar su cable SATA"))
            if que == "freno" and valor - antes_v >= 60:
                r.append(_anomalia(f"smart_freno:{n}", f"Disco {n}: se calentó y se frenó {(valor - antes_v) // 60} min desde la última "
                                   "lectura.", False, "revisa que le llegue aire o ponle disipador"))
        if (d.get("salud") or "Healthy") != "Healthy":
            r.append(_anomalia(f"smart_salud:{n}", f"Disco {n}: {d.get('salud')}.", True,
                               cambiar, auto="respaldo", datos={"disco": n}))
        if (d.get("Wear") or 0) >= 80:
            r.append(_anomalia(f"smart_desgaste:{n}", f"Disco {n}: desgaste {d['Wear']} %.", False, cambiar,
                               auto="respaldo", datos={"disco": n}))
        previos[n] = err
    return r


def eventos_nuevos(cfg, estado, ahora, ps=None):
    """Errores críticos de Windows desde la última revisión (solo los de salud.EVENTOS: el resto es ruido)."""
    from . import salud
    desde = estado.get("eventos_desde") or (ahora - timedelta(days=1)).isoformat(timespec="seconds")
    filas = ps(desde) if ps else salud._ps(EVENTOS_NUEVOS_PS.format(desde=desde.replace("T", " "),
                                                                    sin_ruido=salud.SIN_RUIDO_PS), timeout=90)
    estado["eventos_desde"] = ahora.isoformat(timespec="seconds")
    r = []
    for e in filas:
        s = salud._significado(e.get("prov"), e.get("id"))
        if s:
            # Sin la hora en la clave: un disco que falla da errores cada minuto y avisaría cada 10 min (2026-12-09).
            r.append(_anomalia(f"evento:{e['prov']}:{e['id']}",
                               f"Windows: {s} ({e.get('n', 1)} vez/veces, última {e.get('ultimo')}).",
                               True, SALUD, auto="respaldo" if ("disco" in s or "archivos" in s or "NVMe" in s) else None))
    return r


def servicios(cfg):
    from . import ollama_vida, salud
    r = []
    ok, texto = (True, "") if ollama_vida.al_pedir(cfg) else salud.ollama(cfg)  # apagado = nadie lo ocupa
    if not ok:
        r.append(_anomalia("ollama", texto, False, "abre Ollama (sin él la IA no piensa)", auto="ollama"))
    for ok, texto in salud.tareas():
        n = next((k for k in salud.TAREAS if texto.startswith(f"Tarea {k}")), None)
        if ok or not n or n == "Vigia":  # la vigía somos nosotros: si corre esto, está viva
            continue
        que = "activar" if "DESACTIVADA" in texto else None if "NO EXISTE" in texto else "correr"
        r.append(_anomalia(f"tarea:{n}", texto, False, salud.arreglo_tarea(n),
                           auto="tareas" if que else None, datos={"tarea": n, "que": que}))
    return r


def aparatos(estado, ahora):
    """Bluetooth, Wi-Fi, video, sonido... que fallan o desaparecieron (salud.aparatos)."""
    from . import salud
    return [_anomalia(clave, texto, grave) for clave, texto, grave in salud.aparatos(estado, ahora)]


def pruebas(cfg):
    """Lo que Luna puso a trabajar y no respondió, aunque Windows diga que está bien. «No lo sé» no alarma."""
    from . import pruebas_reales
    return [_anomalia(f"prueba:{k}", f"{pruebas_reales.NOMBRES.get(k, k)} falló mi prueba: {v['texto']}. Windows puede decir que "
                      "está bien.", True, f"`luna arregla el {pruebas_reales.NOMBRES.get(k, k)}`" if k in ("wifi", "bluetooth") else SALUD)
            for k, v in pruebas_reales.correr(cfg).items() if v["ok"] is False]


def internet(cfg, estado, ahora):
    """Conexiones que fallan aunque el ping salga bien (red_ia.py). La causa la decide Ollama; se vuelve a probar cada hora."""
    from . import nucleo, red_ia
    e = estado.get("internet") or {}
    if not e or datetime.fromisoformat(e["t"]) < ahora - timedelta(hours=1):
        try:
            with nucleo.turno_ollama(timeout=0):
                mal, texto, causa = red_ia.revisar(cfg)
        except TimeoutError:  # Ollama atiende otra cosa: en la próxima vuelta
            return []
        e = estado["internet"] = {"t": ahora.isoformat(timespec="seconds"), "mal": mal, "texto": texto, "causa": causa}
    return [_anomalia("internet_conexiones", e["texto"], True)] if e["mal"] else []


def norbanner_cpu(estado):
    """Norbanner en Música ronda 2 núcleos. Avisa si pasa de 3 o si sube de golpe."""
    import psutil
    procesos = []
    for proceso in psutil.process_iter(["name"]):
        if (proceso.info.get("name") or "").lower() == "norbanner.exe":
            try:
                proceso.cpu_percent(None)
                procesos.append(proceso)
            except psutil.Error:
                continue
    if procesos:
        time.sleep(0.3)
    uso = 0.0
    for proceso in procesos:
        try:
            uso += proceso.cpu_percent(None)
        except psutil.Error:
            continue
    previo = estado.get("norbanner_cpu")
    estado["norbanner_cpu"] = round(uso, 1)
    if uso >= 300:
        return [_anomalia("norbanner_cpu", f"Norbanner usa {uso:.0f} % de CPU (más de 3 núcleos).", False,
                          "revisa el escritorio Música")]
    if previo and uso > previo * 1.6 and uso >= 180:
        return [_anomalia("norbanner_cpu_sube", f"Norbanner subió de {previo:.0f} % a {uso:.0f} % de CPU.", False,
                          "revisa el escritorio Música")]
    return []


def msi_escenario(estado):
    """MSI AI Engine cambia solo el plan de energía. Si el plan saltó y MSI Center corre, se avisa."""
    from .herramientas import optimizacion
    import psutil
    plan = optimizacion.plan_activo()
    previo = estado.get("plan_energia")
    estado["plan_energia"] = plan
    msi = any((p.info.get("name") or "").lower().startswith("msi.") for p in psutil.process_iter(["name"]))
    if previo and plan and plan != previo and msi:
        return [_anomalia("msi_plan", "MSI Center cambió el plan de energía. Luna lo vuelve a poner.", False,
                          "deja el plan que tenía Luna", datos={"plan": previo})]
    return []


def panel(cfg):
    from .herramientas import reparar
    return [_anomalia(f"panel:{p['clave']}", p["texto"], False, "`luna repara el panel`", p["clave"])
            for p in reparar.diagnosticar(cfg) if p["clave"] != "vigia"]


def espacio(cfg):
    tope = cfg["sensores"].get("umbrales", {}).get("disco_libre_pct", 10)
    return [_anomalia(f"espacio:{u}", f"{u} tiene solo {e['libre_gb']} GB libres ({e['libre_pct']} %).", False,
                      "`luna limpia todo`", auto="espacio", datos={"unidad": u})
            for u, e in sensores.espacio().items() if e["libre_pct"] <= tope]


# ---------------- Escaneo + resolución ----------------

def escanear(cfg, estado=None, ahora=None, revisiones=None, en_juego=False):
    """Todas las anomalías de ahora. Cada revisión que truena se reporta, pero no tumba a las demás."""
    estado = estado if estado is not None else cargar_estado(cfg)
    ahora = ahora or datetime.now()
    v = cfg.get("vigia", {})
    if revisiones is None:
        revisiones = [("temperaturas", lambda: temperaturas(cfg)), ("discos", lambda: discos(cfg, estado)),
                      ("eventos de Windows", lambda: eventos_nuevos(cfg, estado, ahora)),
                      ("servicios", lambda: servicios(cfg)),
                      ("norbanner", lambda: norbanner_cpu(estado)),
                      ("msi", lambda: msi_escenario(estado))]
        if os.name == "nt" and not en_juego:  # jugando el panel está pausado a propósito: no es una falla
            revisiones.append(("panel", lambda: panel(cfg)))
            revisiones.append(("aparatos", lambda: aparatos(estado, ahora)))
            revisiones.append(("internet", lambda: internet(cfg, estado, ahora)))
            from . import pruebas_reales
            if pruebas_reales.toca(cfg, ahora):  # cada 6 h: usa la antena y escribe 8 MB por disco
                revisiones.append(("las pruebas reales", lambda: pruebas(cfg)))
        ult = estado.get("espacio_t")
        if not en_juego and (not ult or datetime.fromisoformat(ult) < ahora - timedelta(hours=v.get("espacio_h", 6))):
            revisiones.append(("espacio", lambda: espacio(cfg)))
            estado["espacio_t"] = ahora.isoformat(timespec="seconds")
    r = []
    for nombre, f in revisiones:
        try:
            r += f()
        except Exception as ex:  # noqa: BLE001 - una revisión rota no apaga el centinela
            autoreparar.anotar(ex)
            r.append(_anomalia(f"falla:{nombre}", f"No pude revisar {nombre}: {type(ex).__name__}: {ex}"))
    return r


# ---------------- Arreglos automáticos (sin administrador, sin borrar nada tuyo) ----------------
# Cada uno recibe las anomalías que le tocan y devuelve (resuelto, texto corto). resuelto=True: ya no se avisa.

PANEL_SEGURO = ["dialogo_trabado", "widgets", "barra", "illustro", "ocultar", "animaciones", "norbanner", "norbanner_parche", "fondo_tapado", "hueco_pantalla", "fondo_perdido"]  # windhawk/recuadro piden admin


def _accion_panel(cfg, anomalias):
    from .herramientas import reparar
    permitidas = cfg.get("vigia", {}).get("reparar_solo", PANEL_SEGURO)
    claves = sorted({a["arreglo"] for a in anomalias if a.get("arreglo") in permitidas})
    if not claves:
        return False, ""
    texto = reparar.reparar(cfg, claves)
    hecho = "; ".join(x for x in texto.splitlines() if x.strip() and not x.startswith("Revisado otra vez"))[:120]
    bien = "Revisado otra vez: todo bien" in texto
    return bien, f"Panel: {hecho or ', '.join(claves)}" + ("" if bien else " (sigue fallando)")


def _ollama_exe(cfg):
    """La misma lista que el instalador (antes no buscaba en %LOCALAPPDATA%\\Programs\\Ollama, 2026-12-20)."""
    from . import apps_luna
    exe = apps_luna.ollama_exe(cfg)
    return str(exe) if exe else None


def _accion_ollama(cfg, anomalias, esperar_s=20):
    from . import salud
    exe = _ollama_exe(cfg)
    if not exe:
        return False, "Ollama: NO lo pude arrancar (no encontré ollama.exe; reinstala Luna o Ollama)"
    subprocess.Popen([exe, "serve"], creationflags=sensores.SIN_VENTANA,  # sin DETACHED_PROCESS: abría terminales
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(esperar_s):
        time.sleep(1)
        if salud.ollama(cfg)[0]:
            return True, "Ollama: estaba caído y lo arranqué"
    return False, "Ollama: lo arranqué pero no responde"


def _accion_tareas(cfg, anomalias):
    hechas, ok = [], True
    for a in anomalias:
        n, que = a["datos"].get("tarea"), a["datos"].get("que")
        if not n or not que:
            continue
        cmd = "Enable-ScheduledTask" if que == "activar" else "Start-ScheduledTask"
        p = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"{cmd} -TaskPath '\\MiSistema\\' -TaskName '{n}' -ErrorAction Stop | Out-Null"],
                           capture_output=True, text=True, timeout=60, creationflags=sensores.SIN_VENTANA)
        bien = p.returncode == 0
        ok &= bien
        hechas.append(f"{n} {'activada' if que == 'activar' else 'ejecutada'}" if bien else
                      f"{n}: no pude ({'pide admin' if 'acceso' in (p.stderr or '').lower() else 'error'})")
    return ok and bool(hechas), "Tareas: " + ", ".join(hechas) if hechas else ""


def _accion_memoria(cfg, anomalias):
    """Los modelos de IA cargados ocupan GBs de RAM/VRAM; Ollama los vuelve a cargar cuando se ocupen."""
    from . import nucleo
    try:
        cargados = [m["name"] for m in nucleo._ollama(cfg, "/api/ps").get("models", [])]
    except Exception:  # noqa: BLE001 - Ollama apagado: no hay modelos que sacar
        cargados = []
    for m in cargados:
        nucleo.descargar_de_vram(cfg, m)
    try:
        por_ram, _ = sensores.procesos()
        top = ", ".join(f"{p['nombre']} {p['ram_mb']} MB" for p in por_ram[:3])
    except Exception:  # noqa: BLE001
        top = ""
    texto = (f"Memoria: saqué {', '.join(cargados)} de la memoria" if cargados else "Memoria: no había modelos de IA cargados")
    return False, texto + (f"; lo que más usa: {top}" if top else "")


DISCOS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
@(Get-Disk | ForEach-Object { $d = $_
  @{nombre=$d.FriendlyName; letras=@(Get-Partition -DiskNumber $d.Number | Where-Object DriveLetter | ForEach-Object { "$($_.DriveLetter)" })} }) |
  ConvertTo-Json -Compress -Depth 3
"""


def _letras_por_disco():
    from . import salud
    return {d["nombre"]: ([d["letras"]] if isinstance(d.get("letras"), str) else d.get("letras") or [])
            for d in salud._ps(DISCOS_PS, timeout=60)}


def _accion_respaldo(cfg, anomalias, letras_fn=None, copiar_fn=None):
    """Copia los archivos del disco que falla a otro disco. Solo LEE el disco malo; no borra nada en el destino
    (robocopy /E sin /MIR), salta carpetas del sistema y archivos marcados SECTOR-DANADO, 1 reintento por archivo."""
    from . import informe
    nombres = {a["datos"]["disco"] for a in anomalias if a["datos"].get("disco")}
    if not nombres:  # error de disco en Windows sin nombre: los discos que SMART marca con errores
        datos, _ = informe.smart(cfg)
        nombres = {d.get("nombre") for d in datos or [] if (d.get("ReadErrorsUncorrected") or 0) > 0}
    if not nombres:
        return False, ""
    letras = (letras_fn or _letras_por_disco)()
    malas = {l.upper() for n in nombres for l in letras.get(n, [])}
    destino = Path(cfg.get("salud", {}).get("respaldo_carpeta", str(rutas.RESPALDOS)))
    sistema = os.environ.get("SystemDrive", "C:")[0].upper()
    if destino.drive[:1].upper() in malas:
        return False, f"Respaldo: el destino {destino} está en el disco que falla; cambia salud.respaldo_carpeta"
    hechos = []
    for l in sorted(malas):
        if l == sistema:
            hechos.append(f"{l}: es el disco de Windows, respáldalo con `luna revisa la salud del equipo`")
            continue
        hechos.append((copiar_fn or _robocopy)(f"{l}:\\", destino / f"rescate-{l}"))
    return False, "Respaldo: " + "; ".join(hechos) if hechos else ""


def _robocopy(origen, destino):
    destino.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["robocopy", origen, str(destino), "/E", "/COPY:DAT", "/DCOPY:T", "/R:1", "/W:1", "/XJ",
                        "/NP", "/NDL", "/NFL", "/XD", "$RECYCLE.BIN", "System Volume Information", "Recovery",
                        "/XF", "*SECTOR-DANADO*", "desktop.ini", f"/LOG+:{destino}.log"],
                       creationflags=sensores.SIN_VENTANA | 0x00000040, timeout=6 * 3600)  # IDLE_PRIORITY_CLASS
    estado = "al día" if p.returncode < 8 else "copiado, pero algunos archivos no se pudieron leer (ver el log)"
    return f"{origen} -> {destino} {estado}"


def _accion_espacio(cfg, anomalias, dias=7):
    tmp = Path(os.environ.get("TEMP", ""))
    if not tmp.is_dir() or not any(a["datos"].get("unidad", "")[:1].upper() == tmp.drive[:1].upper() for a in anomalias):
        return False, ""
    limite, libres = time.time() - dias * 86400, 0
    for f in tmp.rglob("*"):
        try:
            if f.is_file() and f.stat().st_mtime < limite:
                tam = f.stat().st_size
                f.unlink()
                libres += tam
        except OSError:
            pass  # en uso o sin permiso: se queda
    return False, f"Espacio: borré {libres / 1e9:.2f} GB de temporales de más de {dias} días"


ACCIONES = {"panel": _accion_panel, "ollama": _accion_ollama, "tareas": _accion_tareas,
            "memoria": _accion_memoria, "respaldo": _accion_respaldo, "espacio": _accion_espacio}
CADA_H = {"respaldo": 24}


def resolver_solo(cfg, anomalias, estado, ahora, acciones=None, log=None):
    """Corre los arreglos automáticos que tocan (vigia.auto), cada uno a lo más cada 6 h (respaldo: 24 h, o ya si
    los errores del disco subieron). Devuelve (textos, autos_resueltos)."""
    acciones = acciones or ACCIONES
    encendidas = set(cfg.get("vigia", {}).get("auto", list(ACCIONES)))
    hechos = estado.setdefault("reparado", {})
    grupos = {}
    for a in anomalias:
        if a.get("auto") in acciones and a["auto"] in encendidas:
            grupos.setdefault(a["auto"], []).append(a)
    from .herramientas.sistema import bitacora
    textos, resueltos = [], set()
    for nombre, grupo in grupos.items():
        ult = hechos.get(nombre)
        urgente = any(a["datos"].get("urgente") for a in grupo)
        if ult and not urgente and datetime.fromisoformat(ult) > ahora - timedelta(hours=CADA_H.get(nombre, REINTENTO_ARREGLO_H)):
            continue
        hechos[nombre] = ahora.isoformat(timespec="seconds")
        try:
            ok, texto = acciones[nombre](cfg, grupo)
            if texto:
                bitacora(f"auto_{nombre}", "aplicado" if ok else "falló", {"problemas": [a["clave"] for a in grupo]},
                         None, texto, origen="centinela")
        except Exception as ex:  # noqa: BLE001 - un arreglo roto no tumba a los demás
            autoreparar.anotar(ex)
            ok, texto = False, f"{nombre}: falló ({type(ex).__name__}: {ex})"
            bitacora(f"auto_{nombre}", "falló", {"problemas": [a["clave"] for a in grupo]}, None, texto, origen="centinela")
        if texto:
            textos.append(texto)
            if log:  # 2026-12-20: decía "arregló solo: Ollama: no encontré ollama.exe" sin haber arreglado nada
                log(("centinela arregló solo: " if ok else "centinela revisó (sin arreglarlo): ") + texto[:300])
        if ok:
            resueltos.add(nombre)
    return textos, resueltos


def por_avisar(anomalias, estado, ahora):
    """Las que no se avisaron en las últimas 24 h. Las graves primero."""
    avisos = estado.setdefault("avisos", {})
    nuevas = [a for a in anomalias
              if not avisos.get(a["clave"])
              or datetime.fromisoformat(avisos[a["clave"]]) < ahora - timedelta(hours=REPETIR_H)]
    for a in nuevas:
        avisos[a["clave"]] = ahora.isoformat(timespec="seconds")
    # Se olvidan los avisos de hace más de 7 días (las claves de eventos llevan fecha y si no, crecería sin fin).
    for k in [k for k, t in avisos.items() if datetime.fromisoformat(t) < ahora - timedelta(days=7)]:
        del avisos[k]
    return sorted(nuevas, key=lambda a: not a["grave"])


def texto_aviso(nuevas, hechos=()):
    """Primero lo que YA arreglé solo, luego lo que queda (con el comando)."""
    lineas = [f"✔ {t}" for t in hechos]
    lineas += [("⚠ " if a["grave"] else "• ") + a["texto"] + (f" → {a['comando']}" if a.get("comando") else "")
               for a in nuevas[:3]]
    if len(nuevas) > 3:
        lineas.append(f"+{len(nuevas) - 3} más: `luna anomalias`")
    return "\n".join(lineas)


def notificar(texto, titulo="MiSistema: anomalía"):
    if os.name != "nt":
        return
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NOTIFICAR),
                    "-Texto64", base64.b64encode(texto[:400].encode()).decode(), "-Titulo", titulo],
                   creationflags=sensores.SIN_VENTANA, timeout=60)


EN_JUEGO = ["memoria"]  # jugando solo se libera memoria: el panel está pausado a propósito y el disco no se toca


def ciclo(cfg, log=None, aviso=notificar, ahora=None, en_juego=False):
    """Una vuelta completa: escanea, arregla lo seguro, avisa lo nuevo y deja el resumen en anomalias.txt.
    en_juego: modo ligero (temperaturas, discos, errores de Windows y servicios; sin panel, espacio ni respaldo)."""
    ahora = ahora or datetime.now()
    estado = cargar_estado(cfg)
    anomalias = escanear(cfg, estado, ahora, en_juego=en_juego)
    from . import centinela_ia
    anomalias = centinela_ia.juzgar(cfg, anomalias, estado, ahora, en_juego, log)  # qué hacer con cada una lo decide Ollama
    hechos, resueltos = resolver_solo(cfg, anomalias, estado, ahora, log=log,
                                      acciones={k: ACCIONES[k] for k in EN_JUEGO} if en_juego else None)
    anomalias = [a for a in anomalias if a.get("auto") not in resueltos]  # lo que quedó bien ya no es problema
    nuevas = por_avisar(anomalias, estado, ahora)
    estado["ultimo"] = ahora.isoformat(timespec="seconds")
    estado["actuales"] = anomalias
    guardar_estado(cfg, estado)
    (sensores.carpeta(cfg) / "anomalias.txt").write_text(
        f"Revisión {ahora:%Y-%m-%d %H:%M}\n" + ("\n".join(("!! " if a["grave"] else "-  ") + a["texto"]
                                                         for a in anomalias) or "Sin anomalías."), encoding="utf-8")
    if nuevas or hechos:
        texto = texto_aviso(nuevas, hechos)
        if log:
            log("centinela avisó: " + texto.replace("\n", " | ")[:300])
        if aviso:
            aviso(texto, "MiSistema: anomalía" if any(a["grave"] for a in nuevas) else "MiSistema arregló algo")
    return anomalias, nuevas, hechos


# ---------------- Enganche con la vigía ----------------

_hilo = {"t": None, "hilo": None}


def tick(cfg, juego_en_curso, log):
    """La vigía lo llama en cada vuelta; corre `ciclo` en un hilo cada anomalias_min (no jugando)."""
    v = cfg.get("vigia", {})
    if not v.get("anomalias", True):
        return
    en_juego = bool(juego_en_curso)
    ahora = time.monotonic()
    if _hilo["t"] is None:  # primera vuelta: 2 min de gracia para no cargar el inicio de sesión
        _hilo["t"] = ahora - v.get("anomalias_min", 10) * 60 + 120
    h = _hilo["hilo"]
    if (h and h.is_alive()) or ahora - _hilo["t"] < v.get("anomalias_min", 10) * 60:
        return
    _hilo["t"] = ahora

    def trabajo():
        try:
            ciclo(cfg, log, en_juego=en_juego)
            if not en_juego and (texto := autoreparar.ciclo(cfg, log)):
                notificar(texto, "Luna se reparó")
        except Exception as ex:  # noqa: BLE001
            autoreparar.anotar(ex)
            log(f"centinela falló: {type(ex).__name__}: {ex}")

    _hilo["hilo"] = threading.Thread(target=trabajo, daemon=True)
    _hilo["hilo"].start()


# ---------------- `luna anomalias`: ver y resolver ----------------

def interactivo(cfg, confirmar):
    """Escanea ahora, muestra todo y ofrece arreglar (s/N) lo que MiSistema sabe arreglar.
    Devuelve (texto, correr_salud): correr_salud=True si el usuario aceptó el diagnóstico completo con IA."""
    estado = cargar_estado(cfg)
    ahora = datetime.now()
    estado.pop("espacio_t", None)  # a mano sí se revisa el espacio
    anomalias = escanear(cfg, estado, ahora)
    from . import centinela_ia
    anomalias = centinela_ia.juzgar(cfg, anomalias, estado, ahora)
    estado["actuales"], estado["ultimo"] = anomalias, ahora.isoformat(timespec="seconds")
    guardar_estado(cfg, estado)
    if not anomalias:
        return "Sin anomalías: temperaturas, discos, errores de Windows, servicios y panel en orden.", False
    print("Anomalías encontradas:")
    for a in sorted(anomalias, key=lambda a: not a["grave"]):
        print(("  !! " if a["grave"] else "  -  ") + a["texto"] + (f"\n       Cómo: {a['comando']}" if a.get("comando") else ""))
    claves = sorted({a["arreglo"] for a in anomalias if a.get("arreglo")})
    salida = []
    if claves:
        if confirmar(f"\n¿Arreglo ahora lo del panel/diseño ({', '.join(claves)})? (s/N): "):
            from .herramientas import reparar
            from .herramientas.sistema import bitacora
            texto = reparar.reparar(cfg, claves)
            bitacora("reparar", "aplicado", {"claves": claves}, None, texto, origen="centinela")
            salida.append(texto)
        else:
            salida.append("No arreglé el panel.")
    autos = sorted({a["auto"] for a in anomalias if a.get("auto") in ACCIONES and a["auto"] != "panel"})
    if autos and confirmar(f"\n¿Hago ahora los arreglos automáticos ({', '.join(autos)})? (s/N): "):
        hechos, _ = resolver_solo(cfg, anomalias, {}, ahora,  # estado vacío: a mano no espera las 6 h
                                  acciones={k: v for k, v in ACCIONES.items() if k != "panel"})
        salida += hechos or ["No hubo nada que hacer."]
    salud = any(a.get("comando") in (SALUD, "planea cambiarlo; yo respaldo sus archivos solo") for a in anomalias) and \
        confirmar("\n¿Corro el diagnóstico completo con IA (drivers, Bluetooth, disco) y te ofrezco arreglos? (s/N): ")
    return "\n".join(salida), bool(salud)
