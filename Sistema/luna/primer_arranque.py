"""Primer arranque de Luna en una computadora (2026-12-16; Luna se va a publicar en GitHub).

Usuario: "luna al instalar debe hacer un escáner de la computadora o laptop, drivers en última versión o la mejor
versión para el equipo, descargar las apps que ocupa luna para diagnosticar el equipo y determinar el diseño de
norbanner, optimizar con los perfiles ... eliminar archivos duplicados, reorganizar los archivos, desinstalar
aplicaciones que perjudican el equipo y sus archivos, quitar procesos, diagnosticar ... con una pantalla de carga
con su porcentaje y el tiempo estimado. Si es laptop no descarga cosas de PC de escritorio y viceversa."

Decisiones del usuario: lo reversible lo hace solo (punto de restauración primero); lo que BORRA (duplicados,
desinstalar) se muestra al final para aprobar con un clic; drivers oficiales y estables (Windows Update + apps del
fabricante); ordenar toda la carpeta del usuario (anotado para regresarlo).

2026-12-20 (prueba en otra PC con Windows LTSC, sin winget). Usuario: "la pantalla de carga de luna se supone que
sale desde que pones el código de instalación en la terminal y todo lo que pregunta debe ser en la misma ventana de
carga ... luna debe ser capaz de descargar todo y configurar todo desde la descarga":
- La pantalla de carga es la de Instalar-Luna.ps1 (sale desde el primer segundo). Este módulo escribe el avance en
  LUNA_AVANCE y las PREGUNTAS van en ese mismo JSON; la pantalla contesta en <avance>.respuesta.json.
- Sin winget, cada programa se baja del fabricante (apps_luna.py), con su firma revisada.
- Los archivos sueltos ya no se mueven sin preguntar: van en la pregunta final, ya marcados (se pueden desmarcar).
- Norbanner: siempre queda el de Luna (el modificado), no el original del autor.

`python -m luna.primer_arranque` (lo llama Instalar-Luna.ps1, ya como administrador). `--sin-pantalla` para consola.
`luna primer-arranque aprobar` pregunta en la consola lo que quedó pendiente; `deshacer` regresa lo reversible.
Un paso que falla no detiene a los demás; todo queda en primer_arranque.json y en la bitácora.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from .herramientas.sistema import carpeta_temporal
from . import apps_luna, rutas
from .herramientas.sistema import CARPETA, PUNTO_PS, bitacora, como_admin, ps

ESTADO = CARPETA / "primer_arranque.json"
AVANCE = Path(os.environ.get("LUNA_AVANCE") or CARPETA / "primer_arranque_avance.json")
CRITICOS = ("apps", "modelos", "norbanner", "drivers", "optimizar")  # sin esto Luna no funciona: el instalador termina con error


def es_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def _ps_admin(script):
    return (ps if es_admin() else como_admin)(script)


# ---------------------------------------------------------------- avance (porcentaje, tiempo y preguntas)
class Avance:
    """Cada paso pesa sus segundos estimados. El tiempo restante se corrige con lo que de verdad van tardando."""

    def __init__(self, pasos, ruta=AVANCE, reloj=time.monotonic):
        self.pesos = [p[2] for p in pasos]
        self.total = sum(self.pesos)
        self.ruta, self.reloj = Path(ruta), reloj
        self.inicio = reloj()
        self.i, self.frac, self.paso, self.aviso, self.detalle = 0, 0.0, "", "", ""
        self.pregunta, self.final = None, None

    @property
    def respuesta(self):
        return self.ruta.with_suffix(".respuesta.json")

    @property
    def vivo(self):
        return self.ruta.with_suffix(".vivo")

    def hecho(self):
        return sum(self.pesos[:self.i]) + self.pesos[self.i] * self.frac if self.i < len(self.pesos) else self.total

    def pct(self):
        return min(99, int(100 * self.hecho() / self.total)) if self.i < len(self.pesos) else 100

    def eta(self):
        hecho = self.hecho()
        if hecho < self.total * 0.03:
            return None
        ritmo = (self.reloj() - self.inicio) / hecho  # segundos reales por segundo estimado
        ritmo = min(4.0, max(0.25, ritmo))
        return (self.total - hecho) * ritmo

    def reestimar(self, segundos):
        """El paso actual tarda otra cosa de lo estimado (p. ej. 20 GB de modelos a 3 MB/s)."""
        if self.i < len(self.pesos):
            self.total += max(1.0, segundos) - self.pesos[self.i]
            self.pesos[self.i] = max(1.0, segundos)

    def empezar(self, i, paso):
        self.i, self.frac, self.paso, self.detalle = i, 0.0, paso, ""
        self.escribir()

    def __call__(self, frac, texto=None):
        self.frac = max(self.frac, min(1.0, frac))
        if texto:
            self.paso = texto
        self.escribir()

    def escribir(self, fin=False):
        d = {"fase": "luna", "pct": 100 if fin else self.pct(), "eta_s": None if fin else self.eta(),
             "paso": self.paso, "detalle": self.detalle, "aviso": self.aviso, "fin": fin,
             "pregunta": self.pregunta, "final": self.final}
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.ruta.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.ruta)
        except OSError:
            pass

    def pantalla_viva(self, max_s=20):
        try:
            return time.time() - self.vivo.stat().st_mtime < max_s
        except OSError:
            return False

    def terminar(self, ok, fallos, texto, mensaje="", titulo=""):
        """mensaje: lo que dice la pantalla bajo "¡Gracias por instalar Luna!" (o bajo `titulo`, p. ej. el test de
        una semana) cuando todo salió bien."""
        self.i = len(self.pesos)
        self.pregunta = None
        self.paso = "Listo" if ok and not fallos else f"Terminó con {len(fallos)} problema(s)"
        self.final = {"ok": ok, "fallos": fallos, "texto": texto, "mensaje": mensaje, "titulo": titulo}
        self.escribir(fin=True)


def preguntar(avance, pregunta, defecto, espera_sin_pantalla=30, espera_max=None):
    """Pregunta EN la pantalla de carga (usuario, 2026-12-20). pregunta = {titulo, texto, grupos: [{clave, titulo,
    items: [{texto, marcado}], marcar_todos}], botones: [{id, texto, principal, requiere_marca}]}.
    Devuelve {"boton": id, "elegidos": {clave: [índices]}}; sin pantalla (o si la cierran) devuelve `defecto`."""
    if not avance.pantalla_viva():
        return defecto
    id_ = uuid.uuid4().hex
    try:
        avance.respuesta.unlink()
    except OSError:
        pass
    avance.pregunta = {**pregunta, "id": id_}
    anterior, avance.paso = avance.paso, "Esperando tu respuesta en esta pantalla"
    avance.escribir()
    sin_pantalla, inicio = 0.0, time.monotonic()
    try:
        while True:
            time.sleep(0.5)
            if espera_max is not None and time.monotonic() - inicio > espera_max:
                return defecto
            try:
                r = json.loads(avance.respuesta.read_text(encoding="utf-8-sig"))
                if r.get("id") == id_:
                    return r
            except (OSError, ValueError):
                pass
            sin_pantalla = 0.0 if avance.pantalla_viva() else sin_pantalla + 0.5
            if sin_pantalla > espera_sin_pantalla:
                return defecto
    finally:
        avance.pregunta, avance.paso = None, anterior
        avance.escribir()


# ---------------------------------------------------------------- para qué se usa el equipo
# Usuario 2026-12-20: "luna al detectar el equipo debe preguntar el uso en la pantalla de carga por si el usuario es
# oficinista, es gamer, etc, para determinar el uso y qué es lo que realmente se debe instalar y optimizar".
USOS = [
    ("juegos", "Jugar"),
    # 2026-12-21: "agrega la opción de si el usuario es creador de contenido para que descargue lo de OBS, de nada
    # sirve que lo descargue y no lo use". Solo esta opción baja OBS y pregunta sus plataformas (obs_cuentas).
    ("stream", "Soy creador de contenido: streams, videos o grabar la pantalla (Luna descarga y configura OBS)"),
    ("oficina", "Oficina o escuela: documentos, correo, videollamadas"),
    ("creacion", "Editar fotos, video, música o hacer diseño"),
    ("programacion", "Programar"),
    ("general", "Navegar, ver videos y escuchar música"),
]
USOS_DEFECTO = ("juegos", "general")  # sin pantalla para preguntar: lo de siempre de Luna
AJUSTES_DE_JUEGO = {"modo_juego_windows", "sin_grabacion_xbox", "gpu_hags", "prioridad_juegos", "raton_sin_aceleracion"}


def preguntar_uso(avance, e):
    """Lista de claves de USOS que eligió el usuario en la pantalla (o USOS_DEFECTO si no hay pantalla)."""
    from . import equipo
    pregunta = {
        "titulo": "¿Para qué usas esta computadora?",
        "texto": (f"Luna detectó: {equipo.resumen(e)}.\nMarca todo lo que haces en ella: con eso Luna decide qué "
                  "instalar y cómo optimizarla."),
        "grupos": [{"clave": "uso", "titulo": "Uso", "items": [{"texto": t, "marcado": False} for _, t in USOS]}],
        "botones": [{"id": "ok", "texto": "Continuar", "principal": True, "requiere_marca": True}],
    }
    r = preguntar(avance, pregunta, defecto=None)
    elegidos = [USOS[i][0] for i in ((r or {}).get("elegidos") or {}).get("uso", []) if 0 <= i < len(USOS)]
    return elegidos or list(USOS_DEFECTO)


def preguntar_mejoras(avance, cfg):
    """Pregunta en la pantalla de carga si la persona quiere ayudar a mejorar Luna con reportes ANÓNIMOS (opt-in).
    Usuario 2026-12-20. Sin pantalla (pruebas, equipos de antes): se queda sin decidir y no se envía nada."""
    from . import mejoras
    pregunta = {
        "titulo": "¿Ayudar a mejorar Luna?",
        "texto": ("Luna puede enviar reportes ANÓNIMOS (errores y un resumen técnico de lo que configura) para que Luna "
                  "mejore. Nunca se envían tus chats, nombres, correos ni rutas personales, y lo puedes apagar cuando "
                  "quieras con «luna mejoras desactivar». Si no marcas nada, no se envía nada."),
        "grupos": [{"clave": "m", "titulo": "", "items": [{"texto": "Sí, enviar reportes anónimos", "marcado": False}]}],
        "botones": [{"id": "ok", "texto": "Continuar", "principal": True}],
    }
    r = preguntar(avance, pregunta, defecto=None)
    if r is None:
        return None  # sin pantalla: sin decidir (no se envía nada)
    acepta = 0 in ((r.get("elegidos") or {}).get("m", []))
    mejoras.decidir(cfg, acepta)
    return acepta


TELEFONO = "Microsoft.YourPhone"


def preguntar_telefono(avance, cfg):
    """True si dijo que NO conecta su celular: solo entonces se quita Enlace Móvil (2026-12-29). Sin respuesta, se queda."""
    from .herramientas import optimizacion
    if not avance.pantalla_viva() or TELEFONO not in optimizacion.apps_instaladas(cfg):
        return False
    r = preguntar(avance, {
        "titulo": "¿Conectas tu celular a esta computadora?",
        "texto": ("Windows trae Enlace Móvil para ver en la PC los mensajes, llamadas y fotos del celular. Si no lo usas, "
                  "Luna lo quita."),
        "grupos": [],
        "botones": [{"id": "si", "texto": "Sí, déjalo", "principal": True}, {"id": "no", "texto": "No, quítalo"}],
    }, defecto=None)
    return (r or {}).get("boton") == "no"


def texto_usos(usos):
    return ", ".join(t.split(":")[0].lower() for k, t in USOS if k in usos)


def juega(e):
    """¿Juega o hace stream? Sin respuesta (pruebas, equipos de antes) se asume que sí, como siempre fue Luna."""
    usos = (e or {}).get("usos")
    return not usos or bool({"juegos", "stream"} & set(usos))


# ---------------------------------------------------------------- apps que Luna necesita, según el equipo
def _servicio(nombre):
    return subprocess.run(["sc.exe", "query", nombre], capture_output=True, creationflags=0x08000000).returncode == 0


def ollama_responde(cfg):
    from . import nucleo
    try:
        nucleo.modelos_instalados(cfg)
        return True
    except (OSError, ValueError, KeyError):
        return False


def requiere_ollama(cfg):
    if not ollama_responde(cfg):
        raise RuntimeError("se omite: Ollama (la IA de Luna) no responde; revisa el paso 'Descargando lo que Luna "
                           "necesita'")


def arrancar_ollama(cfg, exe=None):
    """`ollama serve` oculto. No se usa la app de la bandeja: en algunas PCs falla con "Acceso denegado"."""
    exe = exe or apps_luna.ollama_exe(cfg)
    if exe is None:
        return False
    subprocess.Popen([str(exe), "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)  # sin DETACHED_PROCESS: abría terminales
    for _ in range(30):
        if ollama_responde(cfg):
            return True
        time.sleep(1)
    return False


def _ollama(cfg, avance=None):
    if ollama_responde(cfg):
        return "Ollama está listo."
    if cfg["ollama_url"].rstrip("/") != "http://localhost:11434":
        raise RuntimeError(f"No responde el servidor de Ollama configurado: {cfg['ollama_url']}")
    instalado = ""
    if apps_luna.ollama_exe(cfg) is None:
        instalado = apps_luna.ollama(avance) + ". "
    if apps_luna.ollama_exe(cfg) is None:
        raise FileNotFoundError("No encontré ollama.exe después de instalar Ollama.")
    if not arrancar_ollama(cfg):
        raise RuntimeError("Ollama no respondió después de iniciarlo.")
    return instalado + "Ollama está listo."


def _fancontrol():
    from . import ventiladores
    from .herramientas.sistema import descargar, ultima_release
    if ventiladores.EXE.is_file():
        return "ya estaba"
    try:
        url, _ = ultima_release("Rem0o/FanControl.Releases", r"FanControl_\d+_net_4_8\.zip")
    except RuntimeError:
        url, _ = ultima_release("Rem0o/FanControl.Releases", r"FanControl_.*\.zip")
    z = descargar(url, carpeta_temporal() / url.rsplit("/", 1)[1])
    ventiladores.CARPETA.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z) as f:
        f.extractall(ventiladores.CARPETA)
    return "instalada (portátil, en Programas)"


def _lhm(cfg):
    from .herramientas import programas
    if programas.exe(cfg, "librehardwaremonitor"):
        return "ya estaba"
    texto, _ = programas.instalar(cfg, "librehardwaremonitor")
    return texto


def _node(cfg, avance=None):
    return "ya estaba" if shutil.which("node") else apps_luna.node(avance)


def _qwen_code(cfg, avance=None):
    destino = rutas.BASE / "Programas" / "QwenCode"
    if (destino / "qwen.cmd").is_file():
        return "ya estaba"
    npm = shutil.which("npm") or r"C:\Program Files\nodejs\npm.cmd"
    if not Path(npm).is_file() and not shutil.which("npm"):
        raise FileNotFoundError("falta Node.js (npm)")
    subprocess.run([npm, "install", "-g", "--prefix", str(destino), "@qwen-code/qwen-code@latest"], check=True,
                   capture_output=True, timeout=1200, creationflags=0x08000000)
    return "instalado"


def _pawnio(cfg, avance=None):
    # LibreHardwareMonitor (0.9.5+) trae e instala PawnIO; por eso a veces sale "ya estaba" sin haberlo pedido.
    return "ya estaba (servicio PawnIO presente)" if _servicio("PawnIO") else apps_luna.pawnio(avance)


def _obs(cfg, avance=None):
    """OBS + su conexión con la plataforma del usuario. El perfil de OBS nace al abrirlo la primera vez: si aún no
    existe, la vigía termina de conectarlo (obs_cuentas.aplicar_si_pendiente)."""
    texto = apps_luna.obs(avance)
    from . import obs_cuentas
    try:
        listo, detalle = obs_cuentas.aplicar(cfg)
        if listo and detalle:
            cfg.setdefault("obs", {}).pop("conectar_pendiente", None)
            texto += f"; {detalle}"
    except OSError:
        pass
    return texto


def apps_para(e):
    """[(nombre, función(cfg, avance))] de lo que ESTE equipo necesita. Laptop y escritorio no comparten lo de
    hardware. Las funciones también aceptan solo cfg (pruebas)."""
    fab = (e.get("fabricante") or "").lower()
    apps = [
        ("Ollama (la IA local de Luna)", _ollama),
        ("Node.js (para que Luna lea código)", _node),
        ("Qwen Code (Luna lee el código de Norbanner)", _qwen_code),
        ("PawnIO (leer sensores)", _pawnio),
        ("LibreHardwareMonitor (temperaturas)", lambda cfg, avance=None: _lhm(cfg)),
    ]
    if "intel" in (e.get("cpu") or "").lower() or "intel" in e.get("gpu_vendedores", []):
        apps.append(("Intel Driver & Support Assistant", lambda cfg, avance=None: apps_luna.intel_dsa(avance)))
    if juega(e):
        apps.append(("PresentMon (FPS de tus juegos)", lambda cfg, avance=None: apps_luna.presentmon(avance)))
    if "stream" in (e.get("usos") or []):  # solo creadores de contenido (2026-12-21)
        apps.append(("OBS Studio (streams y grabación)", _obs))
    if e["tipo"] == "escritorio":
        apps.append(("FanControl (ventiladores)", lambda cfg, avance=None: _fancontrol()))
        if e.get("rgb_probable") and juega(e):  # luces que reaccionan al juego/música: solo si juega o hace stream
            apps.append(("OpenRGB (luces)", lambda cfg, avance=None: apps_luna.openrgb(avance)))
    else:
        for marca, id_ in (("dell", "Dell.CommandUpdate"), ("lenovo", "Lenovo.SystemUpdate"),
                           ("hp", "HP.SupportAssistant"), ("hewlett", "HP.SupportAssistant")):
            if marca in fab.split() or fab.startswith(marca):
                apps.append((f"Actualizador de {marca.title()} (drivers de tu laptop)",
                             lambda cfg, avance=None, i=id_: apps_luna.actualizador_laptop(i)))
                break
    return apps


# ---------------------------------------------------------------- modelos de IA
MODELOS_DERIVADOS = {
    "bge-m3-cpu": ("bge-m3", {"num_gpu": 0}),
    "gemma4:12b-luna-cpu": ("gemma4:12b", {"num_gpu": 0, "draft_num_predict": 3,
                                           "temperature": 1, "top_k": 64, "top_p": 0.95}),
    "qwen3.5:9b-codigo": ("qwen3.5:9b", {"num_ctx": 32768, "temperature": 0.2,
                                       "presence_penalty": 1.5, "top_k": 20, "top_p": 0.95}),
}
VELOCIDAD_SUPUESTA = 3 * 2 ** 20  # bytes/s antes de medir (la prueba de 2026-12-20 bajó a ~3 MB/s)


def modelos_de(cfg):
    grupos = [(a, ("modelo", "respaldo")) for a in cfg.get("agentes", {}).values() if isinstance(a, dict)]
    grupos.extend((cfg.get(seccion, {}), claves) for seccion, claves in (
        ("vision", ("modelo", "modelo_detalle")),
        ("memoria", ("modelo_llm", "embeddings")),
        ("norbanner_ia", ("modelo", "qwen_modelo")),
        ("cerebro", ("modelo",)),
        ("parchador", ("modelo",)),
    ))
    return sorted({datos[clave] for datos, claves in grupos for clave in claves if datos.get(clave)})


def tamano_modelo(nombre):
    """Bytes que pesa un modelo según el registro de Ollama (None si no se puede saber)."""
    import urllib.request
    repo, _, etiqueta = nombre.partition(":")
    repo = repo if "/" in repo else f"library/{repo}"
    req = urllib.request.Request(f"https://registry.ollama.ai/v2/{repo}/manifests/{etiqueta or 'latest'}",
                                 headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json",
                                          "User-Agent": "Luna"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            m = json.load(r)
        return sum(c.get("size", 0) for c in m.get("layers", [])) + m.get("config", {}).get("size", 0)
    except (OSError, ValueError):
        return None


def _bajar_modelo(nombre, avance=None, url="http://localhost:11434"):
    """avance(fracción, detalle): GB descargados y velocidad (antes la barra se quedaba fija en 16 % 10 min)."""
    import requests
    inicio, ultimo = time.monotonic(), 0.0
    with requests.post(f"{url}/api/pull", json={"model": nombre}, stream=True, timeout=(10, 600)) as r:
        r.raise_for_status()
        for linea in r.iter_lines():
            if not linea:
                continue
            d = json.loads(linea)
            if d.get("error"):
                raise RuntimeError(d["error"])
            if avance and d.get("total"):
                ahora = time.monotonic()
                if ahora - ultimo < 0.5:
                    continue
                ultimo = ahora
                hecho, total = d.get("completed", 0), d["total"]
                vel = hecho / max(0.1, ahora - inicio)
                avance(hecho / total, f"{nombre}: {hecho / 2 ** 30:.1f} de {total / 2 ** 30:.1f} GB · "
                                      f"{vel / 2 ** 20:.1f} MB/s")


def _modelos_ok(cfg, avance):
    from . import nucleo

    requiere_ollama(cfg)
    url = cfg["ollama_url"].rstrip("/")
    hay = {nombre.removesuffix(":latest") for nombre in nucleo.modelos_instalados(cfg)}
    faltan = {nombre for nombre in modelos_de(cfg) if nombre.removesuffix(":latest") not in hay}
    bases = {MODELOS_DERIVADOS.get(nombre, (nombre, None))[0] for nombre in faltan}
    descargas = sorted(bases - hay)
    derivados = sorted(faltan & MODELOS_DERIVADOS.keys())
    total = len(descargas) + len(derivados)
    pesos = {n: tamano_modelo(n) for n in descargas} if hasattr(avance, "reestimar") else {}
    total_bytes = sum(p for p in pesos.values() if p)
    if total_bytes and hasattr(avance, "reestimar"):
        avance.aviso = (f"Luna descarga {total_bytes / 2 ** 30:.0f} GB de IA (unos "
                        f"{total_bytes / VELOCIDAD_SUPUESTA / 60:.0f} min con 3 MB/s). Puedes usar la PC mientras.")
        avance.reestimar(total_bytes / VELOCIDAD_SUPUESTA + 30 * len(derivados))
    inicio, bajado = time.monotonic(), 0
    for i, nombre in enumerate(descargas):
        mensaje = f"Descargando la IA de Luna ({nombre})"
        avance(i / total, mensaje)

        def progreso(f, detalle=None, i=i, nombre=nombre, mensaje=mensaje):
            if detalle and hasattr(avance, "detalle"):
                avance.detalle = detalle
            if total_bytes and hasattr(avance, "reestimar"):  # la velocidad real corrige el tiempo
                hecho = bajado + f * (pesos.get(nombre) or 0)
                vel = hecho / max(1.0, time.monotonic() - inicio)
                if hecho > 50 * 2 ** 20 and vel > 0:
                    avance.reestimar((time.monotonic() - inicio) + (total_bytes - hecho) / vel + 30 * len(derivados))
                avance(hecho / (total_bytes + 1) * (len(descargas) / total), mensaje)
            else:
                avance((i + f) / total, mensaje)
        _bajar_modelo(nombre, progreso, url=url)
        bajado += pesos.get(nombre) or 0
    if hasattr(avance, "detalle"):
        avance.detalle = ""
    for i, nombre in enumerate(derivados, start=len(descargas)):
        avance(i / total, f"Preparando el modelo {nombre}")
        origen, parametros = MODELOS_DERIVADOS[nombre]
        nucleo._ollama(cfg, "/api/create", {"model": nombre, "from": origen,
                                           "parameters": parametros, "stream": False}, timeout=600)
    instalados = {nombre.removesuffix(":latest") for nombre in nucleo.modelos_instalados(cfg)}
    pendientes = {nombre for nombre in faltan if nombre.removesuffix(":latest") not in instalados}
    if pendientes:
        raise RuntimeError(f"Faltan modelos de Ollama: {', '.join(sorted(pendientes))}")
    return f"Preparé {', '.join(sorted(faltan))}." if faltan else "Los modelos de IA ya estaban."


def _recortar_ollama(cfg):
    """Con los drivers ya puestos se sabe qué motor de Ollama usa la tarjeta: los demás se apartan en Respaldos (motor.py).
    `luna motor restaurar` los regresa. Si no se puede, Ollama queda entero y la instalación sigue."""
    from . import motor
    try:
        return " " + motor.recortar(cfg, lambda: True)[0] if motor.sobra(cfg)[1] else ""
    except Exception as ex:  # noqa: BLE001 - es una mejora, no un requisito
        return f" (Ollama quedó sin recortar: {ex})"


def _luna_musica():
    """El motor de música (nuestra copia de Sona, GPL-3.0, un programa aparte) viene ya hecho en Instalar\\LunaMusica; Moon
    lo abre desde Programas\\LunaMusica. Sin él, el escritorio Música se queda sin sonido, pero Moon funciona."""
    origen, destino = rutas.INSTALAR / "LunaMusica", rutas.PROGRAMAS / "LunaMusica"
    if not (origen / "LunaMusica.exe").is_file():
        return " (Falta el motor de música en Instalar\\LunaMusica.)"
    import psutil
    for p in psutil.process_iter(["exe"]):  # abierto no se deja reemplazar; Moon lo vuelve a abrir
        try:
            if p.info["exe"] and destino in Path(p.info["exe"]).parents:
                p.kill()
                p.wait(5)
        except psutil.Error:
            pass
    try:
        shutil.copytree(origen, destino, dirs_exist_ok=True)
    except (OSError, shutil.Error) as ex:
        return f" (No pude poner el motor de música: {ex})"
    return " Puse el motor de música."


# ---------------------------------------------------------------- Norbanner: SIEMPRE el de Luna
NORBANNER_VERSION = "0.1.94"


def diseno_norbanner(e):
    """Ajustes iniciales: perfil de rendimiento por la potencia; en laptops, la batería a la vista."""
    potente = bool(e.get("vram_mb") and e["vram_mb"] >= 4000) and e["ram_gb"] >= 12
    perfil = "max" if (e["ram_gb"] < 8 or not e.get("gpu_vendedores")) else "balanced"
    if e["tipo"] == "laptop":
        perfil = "max" if not potente else "balanced"  # la batería dura más con menos animación
    # 2026-12-22, usuario: "moon debe dejar la barra abajo y la pantalla completa de las apps encima de la barra".
    # border.thickness 2 = el mínimo de Moon (con fondo False no se ve).
    args = {"lado": "abajo", "centrada": True, "ocultar": False, "menu": "abajo", "fondo": False,
            "ajustes": {"appearance.performance": perfil, "general.reserveSpace": False, "border.thickness": 2.0,
                        "border.rounding": 0.0, "appearance.neonFrame": False}}
    if e["tipo"] == "laptop":
        args["mostrar"] = ["logo", "apps", "bandeja", "reloj", "estado", "usuario"]
    return args


def es_diseno_del_autor(d):
    """¿Sigue como lo trae el Norbanner original (barra a la izquierda, siempre fija, y marco)? Entonces nadie lo eligió."""
    bar, borde = d.get("bar", {}), d.get("border", {})
    return (bar.get("side", "left") == "left" and bar.get("persistent", True) and not bar.get("centered", False)
            and borde.get("thickness", 10) == 10 and borde.get("rounding", 25) == 25)


def _norbanner(cfg, e, avance):
    """2026-12-20, usuario: "norbanner se baja el original, no el que modificamos". Antes el parche solo se ponía si
    la versión instalada era justo la 0.1.94 y si no había una marca de "ya parchado": con otra versión del autor (o
    una marca vieja) se quedaba el original. Ahora se compara el archivo mismo (SHA-256) con el de Luna.
    2026-12-21, usuario: "se debe descargar [Moon] del repositorio, no Norbanner": ya no se baja nada del autor."""
    from .herramientas import norbanner, norbanner_update

    parche = rutas.INSTALAR / "Norbanner" / NORBANNER_VERSION
    barra, panel = (parche / nombre for nombre in norbanner_update.INSTALADOS)
    if not barra.is_file() or not panel.is_file():
        raise FileNotFoundError(f"Faltan los binarios de Norbanner de Luna en {parche}.")
    nueva = not norbanner.EXE.is_file()
    avance(0.15, "Revisando lo que necesita Moon")
    norbanner_update.poner_webview2(lambda f_, t: avance(0.15 + 0.5 * f_, t))
    avance(0.7, "Poniendo Moon")
    if nueva or norbanner._sha(barra) != norbanner._sha(norbanner.EXE):
        norbanner_update._poner_exe(barra)
    if not norbanner.PANEL.is_file() or norbanner._sha(panel) != norbanner._sha(norbanner.PANEL):
        norbanner_update._poner_exe(panel, norbanner.PANEL)
    norbanner_update.registrar_moon(NORBANNER_VERSION, autoarranque=nueva)
    norbanner.guardar_parche(barra, NORBANNER_VERSION, panel=panel, vidrio=True)
    norbanner_update.escribir_donde_luna()
    musica = _luna_musica()  # antes de abrir Moon, que es quien lo enciende
    norbanner_update.marca_windows()  # Inicio y Programas dicen Moon, con la luna
    if norbanner._sha(barra) != norbanner._sha(norbanner.EXE) or norbanner._sha(panel) != norbanner._sha(
            norbanner.PANEL):
        raise RuntimeError("Norbanner quedó como el original del autor: no pude poner el de Luna.")

    if not norbanner.leer():
        norbanner.abrir()
        for _ in range(15):
            if norbanner.leer():
                break
            time.sleep(1)
    if not norbanner.leer():
        raise RuntimeError("Norbanner no ha iniciado con una configuración válida.")
    norbanner.apagar_original()  # 2026-12-22: su «Actualizar ahora» bajaba el Norbanner del autor y quitaba Moon
    escritorios = _escritorios_luna()
    if (CARPETA / "norbanner_fijos.json").is_file():
        if es_diseno_del_autor(norbanner.leer()):  # lo dejó así un instalador de Luna de antes
            texto, _ = norbanner.general(cfg, **diseno_norbanner(e))
            return "Moon instalado; cambié el diseño original por el de Moon. " + texto + escritorios + musica
        return "Norbanner de Luna instalado; ya tenía tu diseño y no lo cambié." + escritorios + musica
    avance(0.85, "Poniendo el fondo de pantalla de Moon")
    fondo = poner_fondo_defecto()
    avance(0.9, "Configurando Norbanner para este equipo")
    texto, _ = norbanner.general(cfg, **diseno_norbanner(e))
    return "Norbanner de Luna instalado. " + texto + escritorios + fondo + musica


FONDO_DEFECTO = "moon-noche.jpg"


def poner_fondo_defecto():
    """Fondo de pantalla por defecto (usuario 2026-12-20: "el wallpaper por defecto debe de ser este", la noche con
    la luna sobre el agua). Se copia a Datos\\Fondos (lo de Instalar se reemplaza al actualizar) y se pone en Windows;
    Norbanner toma de ahí sus colores. Solo en equipos sin diseño propio: quien llama ya lo revisó."""
    import shutil
    from .herramientas import fondo
    origen = rutas.INSTALAR / "Fondos" / FONDO_DEFECTO
    if not origen.is_file():
        return " (No encontré el fondo de Moon en Instalar\\Fondos.)"
    destino = rutas.DATOS / "Fondos" / FONDO_DEFECTO
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origen, destino)
    fondo.poner_fondo_windows(destino)
    return " Puse el fondo de pantalla de Moon."


def _escritorios_luna():
    """Los escritorios de Luna (Música, Juego, Limpio, Home) desde Instalar\\Norbanner\\escritorios.json, acomodados a
    esta pantalla. Solo agrega los que faltan. 2026-12-20: en una PC nueva `test escritorios` decía "No está guardado
    el escritorio Música/Juego/Home/Limpio" y la vigía no tenía con qué cambiar de escritorio."""
    import copy
    from .herramientas import norbanner, widgets_luna
    plantilla = rutas.INSTALAR / "Norbanner" / "escritorios.json"
    if not plantilla.is_file():
        return ""
    d = norbanner.leer()
    temas = d.setdefault("desktop", {}).setdefault("themes", [])
    nuevos = []
    for t in json.loads(plantilla.read_text(encoding="utf-8")):
        if norbanner._buscar_tema(d, t["name"]) is None:
            t = copy.deepcopy(t)
            widgets_luna.reacomodar(t["widgets"], nombre=t["name"])
            temas.append(t)
            nuevos.append(t["name"])
    if nuevos:
        norbanner.guardar(d)
    return f" Puse los escritorios de Luna: {', '.join(nuevos)}." if nuevos else ""


# ---------------------------------------------------------------- optimizar y procesos
# Si la IA no puede elegir (sin Ollama, o tarda), se ponen estos: no cambian gustos del usuario (ratón, apps de la
# tienda) ni agrupan servicios. "No se optimizó la computadora" (2026-12-20): antes solo se apagaba la telemetría.
AJUSTES_SEGUROS = ("modo_juego_windows", "sin_grabacion_xbox", "gpu_hags", "prioridad_juegos", "sin_sugerencias",
                   "inicio_sin_recomendaciones", "edge_sin_segundo_plano", "sin_widgets", "busqueda_sin_bing", "menus_rapidos",
                   "inicio_sin_retraso", "sin_limite_energia", "telemetria", "servicios_innecesarios")


def ajustes_para(e, cat, ids=()):
    """Ajustes de Windows según el equipo que Luna escaneó (usuario 2026-12-20: "los drivers y las configuraciones
    deben ser de acuerdo al sistema"). Los seguros + los que eligió la IA, filtrados por reglas de hardware."""
    e = e or {}
    usos = set(e.get("usos") or [])
    lista = [i for i in AJUSTES_SEGUROS if i in cat] + [i for i in ids if i in cat and i not in AJUSTES_SEGUROS]
    quitar = set()
    if not juega(e):  # oficina, escuela, etc.: nada de ajustes de juego (2026-12-20)
        quitar |= AJUSTES_DE_JUEGO - ({"gpu_hags"} if "creacion" in usos else set())
        if "creacion" not in usos:
            quitar.add("sin_limite_energia")  # sin juegos, stream ni render, Windows puede ahorrar con lo de fondo
    if {"oficina", "general"} & usos and "sin_apps_segundo_plano" in lista:
        quitar.add("sin_apps_segundo_plano")  # sus apps (Teams, WhatsApp, correo) deben poder avisar
    from . import equipo
    return equipo.segun_componentes(e, [i for i in lista if i not in quitar], cat)


MANTENIMIENTO_PS = r"""
# Herramientas de Windows (como administrador, el instalador ya lo es). Nada borra datos del usuario.
$ssd = @(Get-PhysicalDisk | Where-Object MediaType -eq 'SSD' | ForEach-Object { $_.DeviceId })
foreach ($v in Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Fixed' -and $_.FileSystem -eq 'NTFS' }) {
  $disco = (Get-Partition -DriveLetter $v.DriveLetter -ErrorAction SilentlyContinue | Get-Disk -ErrorAction SilentlyContinue).Number
  if ("$disco" -in $ssd) { try { Optimize-Volume -DriveLetter $v.DriveLetter -ReTrim -ErrorAction Stop; "TRIM en $($v.DriveLetter):" } catch { "TRIM en $($v.DriveLetter): no se pudo" } }
}
# Que Windows siga optimizando los discos solo cada semana (en algunas copias de Windows viene apagado).
Enable-ScheduledTask -TaskPath '\Microsoft\Windows\Defrag\' -TaskName 'ScheduledDefrag' -ErrorAction SilentlyContinue | Out-Null
# Limpia las versiones viejas de los componentes de Windows Update (no se puede deshacer una actualización ya
# instalada, pero no toca nada tuyo).
& "$env:windir\System32\Dism.exe" /Online /Cleanup-Image /StartComponentCleanup /Quiet /NoRestart | Out-Null
"DISM limpieza de componentes: código $LASTEXITCODE"
# Hibernación apagada en PC de escritorio: libera hiberfil.sys (GB del tamaño de la RAM). En laptops se deja.
if ($datos.tipo -eq 'escritorio') { & powercfg.exe /hibernate off; "Hibernación apagada (escritorio)" }
"""


def _temporales(dias=2):
    """Borra archivos temporales viejos (de más de `dias`) de %TEMP% y C:\\Windows\\Temp; lo que está en uso se
    salta. Son archivos que los programas dejan y no vuelven a usar: no hay datos del usuario ahí."""
    import shutil
    limite, libre, n = time.time() - dias * 86400, 0, 0
    carpetas = {Path(tempfile.gettempdir()).resolve(), Path(os.environ.get("WINDIR", r"C:\Windows")) / "Temp"}
    for base in carpetas:
        if not base.is_dir():
            continue
        for p in base.iterdir():
            try:
                if p.stat().st_mtime > limite or p.name.lower().startswith(("misistema_", "luna")):
                    continue
                if p.is_dir() and not p.is_symlink():
                    tam = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
                    shutil.rmtree(p)
                else:
                    tam = p.stat().st_size
                    p.unlink()
                libre, n = libre + tam, n + 1
            except OSError:
                continue  # en uso o sin permiso: se queda
    return f"{n} temporales viejos borrados ({libre / 2**30:.1f} GB)"


def _optimizar(cfg, avance=None, e=None, solo_windows=False):
    """Usuario 2026-12-20: "la optimización debe modificar los procesos, programas, configuraciones de Windows,
    etc." y "Luna debe tener todos los permisos y herramientas de Windows para una optimización adecuada".
    Al instalar, Luna corre como administrador: aplica todo esto sin preguntar (todo es reversible con `deshaz`
    salvo los temporales y la limpieza de DISM). Lo que BORRA programas sigue preguntándose al final.
    solo_windows (PC nueva, usuario 2026-12-22): sin registros de uso no se tocan juegos, rendimiento ni componentes; eso lo decide
    Ollama al cumplirse la semana (semana_uso.cerrar)."""
    from . import herramientas, limpieza, nucleo, optimizar, perfiles, procesos
    from .herramientas import optimizacion
    avance = avance or (lambda *a, **k: None)
    partes, fallos = [], []

    def parte(frac, titulo, f):
        avance(frac, titulo)
        try:
            partes.append(f"{titulo}: {str(f()).strip()[:400]}")
        except Exception as ex:  # noqa: BLE001 - una parte que falla no detiene las demás
            partes.append(f"{titulo}: falló ({type(ex).__name__}: {ex})")
            fallos.append(titulo)

    # 1. Configuración de Windows: telemetría, servicios y ajustes para jugar/stream (con la tarea Optimizar, que los
    #    vuelve a poner si una actualización los deshace). La IA puede AGREGAR ajustes; los seguros van siempre.
    parte(0.05, "Telemetría y servicios", lambda: perfiles.aplicar("optimizacion_unica", cfg, lambda *a, **k: True))
    from . import equipo
    cat = cfg["windows"]["ajustes_juego"]["catalogo"]
    elegidos, motivo = [], "Ajustes seguros según tu equipo."
    try:
        requiere_ollama(cfg)
        avance(0.12, "La IA elige qué más ajustar para tu equipo")
        ficha = (equipo.resumen(e) + (f". USO que marcó el usuario: {texto_usos(e['usos'])}; optimiza para ESO "
                                      "(si no juega ni hace stream, no elijas ajustes de juego)" if e.get("usos") else "")
                 ) if e else ""
        el = optimizar.elegir(cfg, limpieza.programas(), equipo=ficha)
        elegidos, motivo = list(el.ajustes), el.motivo
    except Exception as ex:  # noqa: BLE001
        motivo = f"La IA no pudo elegir ({type(ex).__name__}); puse los ajustes seguros según tu equipo."
    ids = ajustes_para(e, cat, elegidos)
    parte(0.3, f"Ajustes de Windows ({len(ids)})", lambda: optimizar.aplicar(cfg, ids, motivo))

    # 2. Programas: apps preinstaladas que sobran (lista fija de config) y lo que arranca solo (paso "inicio").
    def apps():
        hay = optimizacion.apps_instaladas(cfg)
        usos = set((e or {}).get("usos") or [])
        if "oficina" in usos:  # el soporte técnico de la oficina la usa para conectarse
            hay = [a for a in hay if a != "MicrosoftCorporationII.QuickAssist"]
        if "creacion" in usos:  # editor de video
            hay = [a for a in hay if a != "Clipchamp.Clipchamp"]
        if not (e or {}).get("sin_telefono"):
            hay = [a for a in hay if a != TELEFONO]
        if not hay:
            return "no hay apps preinstaladas que sobren"
        return herramientas.ejecutar(cfg, {"apps_instaladas": hay},
                                     {"herramienta": "quitar_apps", "args": {"apps": hay}}, origen="primer arranque")
    parte(0.45, "Quitando apps preinstaladas que no se usan", apps)

    # 3. Procesos: la IA elige los de fondo que ceden CPU al jugar/stream; la vigía lo aplica (sin cerrar nada).
    def procs():
        if not juega(e):
            return "no aplica: no juegas ni haces stream (la prioridad se reparte como Windows la trae)"
        requiere_ollama(cfg)
        lista = procesos.corriendo(cfg)
        dec = procesos.clasificar(cfg, lista)
        bajar = sorted({lista[i]["nombre"] for i, d in dec.items() if d == "ceder_cpu"}, key=str.casefold)
        antes = list(cfg["vigia"]["bajar_prioridad"])
        cfg["vigia"]["bajar_prioridad"] = sorted(set(antes) | set(bajar), key=str.casefold)
        nucleo.guardar_config(cfg)
        bitacora("procesos_fondo", "aplicado", {"bajar": bajar}, antes, "primer arranque", origen="primer arranque")
        return f"{len(bajar)} proceso(s) de fondo ceden la CPU al jugar: " + ", ".join(bajar[:10])
    if not solo_windows:
        parte(0.55, "La IA revisa los procesos que corren", procs)
    parte(0.7, "Rendimiento automático" + (" (espera a tu semana de uso)" if solo_windows else ""), lambda: herramientas.ejecutar(
        cfg, {}, {"herramienta": "rendimiento_automatico", "args": {"activo": not solo_windows}}, origen="primer arranque"))

    # 4. Herramientas de Windows: TRIM, limpieza de componentes, hibernación, temporales.
    from .herramientas.sistema import datos_ps
    parte(0.75, "Mantenimiento de discos y de Windows (TRIM, DISM)",
          lambda: (ps if es_admin() else como_admin)(datos_ps({"tipo": (e or {}).get("tipo", "")}) + MANTENIMIENTO_PS)[0])
    parte(0.95, "Borrando archivos temporales", _temporales)

    texto = " | ".join(partes)
    if any(f.startswith("Ajustes de Windows") for f in fallos):  # lo principal: sin esto no se optimizó
        raise RuntimeError(texto)
    return texto + (f" — con fallos: {', '.join(fallos)}" if fallos else "")


def _inicio(cfg, avance):
    from . import inicio
    requiere_ollama(cfg)
    medicion = inicio.medir()
    todos = inicio.listar(cfg)
    avance(0.2, "Revisando lo que arranca solo con Windows")
    evid = inicio.comprobar(todos)
    en_uso = [x for x in todos if evid.get(x["id"], (False,))[0]]
    candidatos = [x for x in todos if not inicio.protegido(x, cfg) and x not in en_uso]
    avance(0.4, "La IA decide qué no necesita arrancar solo")
    dec = inicio.clasificar(cfg, candidatos, medicion["texto"], evid)
    quitar = [candidatos[i] for i, (d, _) in sorted(dec.items()) if d == "quitar"]
    if not quitar:
        return "Nada sobraba en el inicio.", None
    texto, prev = inicio.aplicar(quitar)
    bitacora("inicio", "aplicado", {"quitar": [x["nombre"] for x in quitar]}, prev, texto, origen="primer arranque")
    return f"Dejaron de arrancar solos {len(quitar)}: " + ", ".join(x["nombre"] for x in quitar[:8]), prev


def _punto():
    texto = _ps_admin(PUNTO_PS)[0].strip()
    if texto.startswith("Punto de restauración:") and "ya hay uno" not in texto:
        raise RuntimeError(texto)
    return texto


def contar_problemas(texto):
    """Líneas del diagnóstico que avisan de algo (antes: TypeError por un paréntesis mal puesto)."""
    return [x for x in texto.splitlines() if x.strip().startswith("- ") and (
        "FALLA" in x.upper() or "PROBLEMA" in x.upper() or "ERROR" in x.upper())]


# ---------------------------------------------------------------- los pasos
def pasos():
    """(clave, texto en pantalla, segundos estimados). El orden importa: la IA hace falta antes de clasificar."""
    return [
        ("equipo", "Conociendo tu equipo", 8),
        ("punto", "Creando un punto de restauración", 60),
        ("apps", "Descargando lo que Luna necesita", 300),
        ("modelos", "Preparando la IA de Luna", 300),
        ("norbanner", "Descargando y configurando Norbanner", 60),
        ("base", "Instalando las tareas de Luna y configurando los ventiladores", 150),
        ("luces", "Configurando las luces RGB", 60),
        ("drivers", "Descargando e instalando los drivers de tu equipo", 900),
        ("diagnostico", "Diagnosticando el equipo", 120),
        ("hardware", "La IA planea los perfiles y alertas de tu hardware", 180),
        ("optimizar", "Optimizando Windows: configuración, programas, procesos y discos", 600),
        ("inicio", "Quitando procesos que arrancan sin necesidad", 240),
        ("ordenar", "Revisando tus archivos sueltos", 30),
        ("duplicados", "Buscando archivos duplicados", 300),
        ("programas", "Revisando programas que perjudican el equipo", 300),
    ]


def correr(cfg, avance, pantalla=None):
    from . import drivers, equipo, instalar, limpieza, ordenar, salud
    st = {"fecha": f"{datetime.now():%Y-%m-%d %H:%M}", "resultados": {}, "aprobar": {}, "deshacer": {}}
    lista = pasos()

    def hacer(i, clave, funcion):
        avance.empezar(i, lista[i][1])
        try:
            r = funcion()
            # 2026-12-20: "Instalando las tareas de Luna: False" salía como [ok]; False es que algo falló.
            st["resultados"][clave] = {"ok": r is not False, "texto": str(r)[:900]}
        except Exception as ex:  # noqa: BLE001 - un paso que falla no detiene los demás
            st["resultados"][clave] = {"ok": False, "texto": f"{type(ex).__name__}: {ex}"[:900]}
        avance(1.0)

    e = {}

    def p_equipo():
        e.update(equipo.leer())
        avance.aviso = equipo.resumen(e)
        e["usos"] = preguntar_uso(avance, e)  # en la pantalla de carga: decide qué se instala y cómo se optimiza
        cfg["uso_equipo"] = {"usos": e["usos"], "fecha": f"{datetime.now():%Y-%m-%d}"}
        contenido = ""
        if "stream" in e["usos"]:  # creador de contenido: dónde transmite (OBS queda conectado a eso)
            from . import obs_cuentas
            contenido = " · contenido: " + obs_cuentas.preguntar(avance, cfg)
        e["sin_telefono"] = preguntar_telefono(avance, cfg)
        preguntar_mejoras(avance, cfg)  # opt-in anónimo para mejorar Luna (guarda en cfg["mejoras"])
        from . import nucleo
        nucleo.guardar_config(cfg)
        st["equipo"] = e
        return f"{equipo.resumen(e)} · uso: {texto_usos(e['usos'])}{contenido}"

    def p_apps():
        apps = apps_para(e)
        hechos, fallidos = [], []
        for k, (nombre, f) in enumerate(apps):
            avance(k / len(apps), f"Descargando {nombre}")
            sub = lambda frac, texto=None, k=k: avance((k + frac) / len(apps), texto)  # noqa: E731
            try:
                hechos.append(f"{nombre}: {f(cfg, sub)}")
            except Exception as ex:  # noqa: BLE001
                hechos.append(f"{nombre}: falló ({ex})")
                fallidos.append(nombre)
        if any(n.startswith("Ollama") for n in fallidos):  # sin Ollama no hay IA: el paso falla de verdad
            raise RuntimeError("; ".join(hechos))
        return "; ".join(hechos) + (f" — no se pudieron: {', '.join(fallidos)}" if fallidos else "")

    def p_base():
        lineas = []
        ok = instalar.todo(cfg, avisar=lineas.append, tipo=e.get("tipo"))
        mal = [x.strip() for x in "\n".join(lineas).splitlines() if "[FALLÓ]" in x]
        if not ok:
            raise RuntimeError("; ".join(mal) or "algún paso de instalar.todo falló")
        return "Tareas de Luna, sensores y ventiladores listos."

    def p_luces():
        # 2026-12-20, usuario: "la app de rgb [Luna la debe configurar] también".
        if not any(n.startswith("OpenRGB") for n, _ in apps_para(e)):
            return "No aplica en este equipo (sin placa RGB conocida, laptop, o no juegas ni haces stream)."
        from . import luces
        return luces.configurar("vivo")

    def p_drivers():
        # 2026-12-20, usuario: "al instalar luna debe de descargar los drivers sí o sí". NVIDIA de nvidia.com
        # (investigado, pero sin "esperar"); lo demás de Windows Update, con reintentos; falla si algo queda sin driver.
        texto, reiniciar = drivers.todos(cfg, e.get("gpus", []), avance, admin=es_admin(),
                                         nvidia_si="nvidia" in e.get("gpu_vendedores", []))
        st["reiniciar"] = reiniciar
        return texto

    def p_diagnostico():
        texto = salud.diagnostico(cfg)
        (CARPETA / "diagnostico_inicial.txt").write_text(texto, encoding="utf-8")
        return f"Guardado en diagnostico_inicial.txt; {len(contar_problemas(texto))} línea(s) con problemas."

    def p_hardware():
        """config.json viene de otra PC: su huella de hardware no es la de esta (2026-12-20: recién instalado, el
        diagnóstico ya decía "Cambió tu hardware: corre `luna hardware`")."""
        from . import hardware, sensores
        if cfg["sensores"].get("huella") == sensores.huella(sensores.descubrir()):
            return "El plan de hardware ya es de esta PC."
        requiere_ollama(cfg)
        return hardware.generar(cfg, lambda *a, **k: True)

    def p_inicio():
        texto, prev = _inicio(cfg, avance)
        if prev:
            st["deshacer"]["inicio"] = prev
        return texto

    def p_ordenar():  # solo el plan: se pregunta al final, en la pantalla (antes los movía sin preguntar)
        plan = ordenar.plan_ordenar()
        st["aprobar"]["ordenar"] = plan
        return f"{len(plan)} archivo(s) sueltos que se pueden ordenar (te pregunto al final)"

    def p_duplicados():
        grupos = ordenar.duplicados(progreso=lambda f: avance(f))
        st["aprobar"]["duplicados"] = grupos
        return f"{len(grupos)} grupo(s), {ordenar.tamano(sum(g['bytes'] for g in grupos))} que se pueden liberar"

    def p_programas():
        requiere_ollama(cfg)
        sobran, _ = limpieza.sobrantes(cfg)
        st["aprobar"]["programas"] = [{"programa": p, "motivo": m, "uso": u} for p, m, u in sobran]
        return f"{len(sobran)} programa(s) que la IA propone quitar"

    funciones = {
        "equipo": p_equipo,
        "punto": _punto,
        "apps": p_apps,
        "modelos": lambda: _modelos_ok(cfg, avance),
        "base": p_base,
        "drivers": p_drivers,
        "luces": p_luces,
        "diagnostico": p_diagnostico,
        "hardware": p_hardware,
        "optimizar": lambda: _optimizar(cfg, avance, e, solo_windows=True),
        "inicio": p_inicio,
        "norbanner": lambda: _norbanner(cfg, e, avance),
        "ordenar": p_ordenar,
        "duplicados": p_duplicados,
        "programas": p_programas,
    }
    for i, (clave, _, _) in enumerate(lista):
        hacer(i, clave, funciones[clave])
        guardar(st)
    return st


def guardar(st):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(st, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def fallidos(st):
    nombres = {k: t for k, t, _ in pasos()}
    return [nombres.get(k, k) for k, r in st["resultados"].items() if not r["ok"]]


def resumen(st):
    nombres = {k: t for k, t, _ in pasos()}
    lineas = [f"Primer arranque de Luna ({st['fecha']})"]
    if st.get("equipo"):
        from . import equipo
        lineas.append(equipo.resumen(st["equipo"]))
    for clave, r in st["resultados"].items():
        lineas.append(f"[{'ok' if r['ok'] else 'FALLÓ'}] {nombres.get(clave, clave)}: {r['texto']}")
    if st.get("reiniciar"):
        lineas.append("Reinicia el equipo para terminar de instalar los drivers.")
    return "\n".join(lineas)


# ---------------------------------------------------------------- lo que cambia tus archivos: se aprueba al final
def pregunta_final(st, cfg=None):
    """La pregunta de la pantalla: ordenar (ya marcado: es reversible), duplicados y programas (nada marcado) y si
    Luna puede leer los chats locales de Claude Code, Codex y Grok (apagado si no se marca)."""
    from .ordenar import tamano
    ap = st.get("aprobar", {})
    grupos = []
    if cfg is not None and not cfg.get("memoria_compartida", {}).get("activo"):
        grupos.append({"clave": "privacidad", "titulo": "Privacidad", "items": [{
            "texto": "Que Luna lea los chats de Claude Code, Codex y Grok de esta PC para recordar lo que hablaste "
                     "(se queda en tu PC, no se sube a ningún lado)", "marcado": False}]})
    if ap.get("ordenar"):
        grupos.append({"clave": "ordenar", "titulo": f"Ordenar archivos sueltos ({len(ap['ordenar'])}) · se puede "
                                                      "deshacer con: luna primer-arranque deshacer",
                       "items": [{"texto": f"{Path(m['de']).name}  →  {Path(m['a']).parent}", "marcado": True}
                                 for m in ap["ordenar"]]})
    if ap.get("duplicados"):
        grupos.append({"clave": "duplicados", "titulo": f"Archivos duplicados ({len(ap['duplicados'])}) · van a la "
                                                        "Papelera, siempre se queda una copia",
                       "marcar_todos": True,
                       "items": [{"texto": f"{tamano(g['bytes'])} · quitar {len(g['quitar'])} copia(s): "
                                           + " | ".join(g["quitar"][:3]) + f"\n      se queda: {g['queda']}",
                                  "marcado": False} for g in ap["duplicados"]]})
    if ap.get("programas"):
        grupos.append({"clave": "programas", "titulo": f"Programas que la IA propone desinstalar "
                                                       f"({len(ap['programas'])})",
                       "items": [{"texto": f"{x['programa']['nombre']}: {x['motivo']}  [{x['uso']}]",
                                  "marcado": False} for x in ap["programas"]]})
    if not grupos:
        return None
    return {"titulo": "Luna terminó. ¿Qué hago con esto?",
            "texto": "Solo se hace lo que dejes marcado. Lo que borra no viene marcado: tú eliges.",
            "grupos": grupos,
            "botones": [{"id": "nada", "texto": "No hacer nada"},
                        {"id": "aplicar", "texto": "Hacer lo marcado", "principal": True, "requiere_marca": True}]}


def aplicar_aprobados(cfg, st, elegidos):
    """elegidos = {"ordenar": [i], "duplicados": [i], "programas": [i]}."""
    from . import limpieza, nucleo, ordenar
    ap, hecho = st.get("aprobar", {}), []
    if elegidos.get("privacidad"):
        cfg.setdefault("memoria_compartida", {})["activo"] = True
        nucleo.guardar_config(cfg)
        bitacora("memoria_compartida", "aplicado", {"activo": True}, {"activo": False}, "El usuario lo permitió",
                 origen="primer arranque")
        hecho.append("Luna podrá leer tus chats locales para su memoria")
    plan = [ap["ordenar"][i] for i in elegidos.get("ordenar", []) if i < len(ap.get("ordenar") or [])]
    if plan:
        movidos, fallidos_ = ordenar.mover(plan)
        bitacora("ordenar", "aplicado", {"archivos": len(movidos)}, None, f"{len(fallidos_)} en uso",
                 origen="primer arranque")
        hecho.append(f"Ordené {len(movidos)} archivo(s)" + (f"; {len(fallidos_)} estaban en uso" if fallidos_ else ""))
    rutas_ = [r for i in elegidos.get("duplicados", []) for r in ap["duplicados"][i]["quitar"]]
    if rutas_:
        texto = limpieza.a_papelera(rutas_, admin=False)  # a la Papelera: se recupera si hace falta
        bien = [x for x in texto.splitlines() if x.startswith("A la Papelera:")]
        mal = [x for x in texto.splitlines() if x.startswith("No se pudo:")]
        # 2026-12-20: antes se anotaba "aplicado" aunque nada se borrara (DeleteDirectory con archivos).
        bitacora("duplicados", "aplicado" if bien and not mal else "falló", {"rutas": rutas_}, None, texto,
                 origen="primer arranque")
        hecho.append(f"{len(bien)} duplicado(s) a la Papelera" + (f"; {len(mal)} no se pudieron: "
                                                                   + " ".join(mal)[:300] if mal else ""))
    for i in elegidos.get("programas", []):
        p = ap["programas"][i]["programa"]
        try:
            r = limpieza.desinstalar(p)
            bitacora("desinstalar", "aplicado", {"programa": p["nombre"]}, p, r, origen="primer arranque")
            hecho.append(f"desinstalé {p['nombre']}")
        except Exception as ex:  # noqa: BLE001
            bitacora("desinstalar", "falló", {"programa": p["nombre"]}, p, str(ex), origen="primer arranque")
            hecho.append(f"{p['nombre']}: falló ({ex})")
    if not hecho:
        bitacora("primer_arranque_aprobar", "cancelado", {k: len(v or []) for k, v in ap.items()}, None,
                 "El usuario no eligió nada", origen="primer arranque")
    return "; ".join(hecho) or "No hice nada de la lista (no marcaste nada)."


def _preguntar_consola(pregunta):
    """Lo mismo, en la consola (luna primer-arranque aprobar). Sin consola (EOF) no hace nada."""
    from .consola import preguntar_sn
    elegidos = {}
    for g in pregunta["grupos"]:
        print(f"\n{g['titulo']}")
        elegidos[g["clave"]] = []
        for i, it in enumerate(g["items"]):
            defecto = "s" if it["marcado"] else "n"
            if preguntar_sn(f"  {it['texto']}\n  ¿Sí? ({'S/n' if it['marcado'] else 's/N'}): ", defecto) == "s":
                elegidos[g["clave"]].append(i)
    return {"boton": "aplicar", "elegidos": elegidos}


def deshacer():
    """Regresa lo reversible del primer arranque: archivos ordenados e inicio. (El punto de restauración cubre lo
    demás; los duplicados quedan en la Papelera.)"""
    from . import inicio, ordenar
    st = json.loads(ESTADO.read_text(encoding="utf-8"))
    t = [ordenar.deshacer()]
    if st.get("deshacer", {}).get("inicio"):
        t.append(inicio.deshacer(st["deshacer"]["inicio"]))
        st["deshacer"].pop("inicio")
        guardar(st)
    return "\n".join(t)


def _abrir_pantalla():
    """La misma pantalla de carga del instalador (Instalar-Luna.ps1 -SoloPantalla), para `luna primer-arranque`."""
    script = rutas.INSTALAR / "Instalar-Luna.ps1"
    if not script.is_file():
        return None
    return subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-WindowStyle",
                             "Hidden", "-File", str(script), "-SoloPantalla", "-Estado", str(AVANCE),
                             "-Destino", str(rutas.BASE), "-Vigilar", str(os.getpid())],
                            creationflags=0x08000000)


# ---------------------------------------------------------------- reiniciar y verificar (2026-12-20)
# Usuario: "el equipo ocupa reiniciar: Luna debe reiniciar el equipo y verificar que todo está funcionando".
TAREA_VERIFICAR = "\\Luna\\Luna verificar instalación"
VERIFICACION = CARPETA / "primer_arranque_verificacion.txt"


PASOS_VERIFICAR = [("esperar", "Esperando a que Windows termine de arrancar", 45),
                   ("ollama", "Revisando la IA de Luna (Ollama y sus modelos)", 120),
                   ("tareas", "Revisando las tareas de Luna", 30),
                   ("drivers", "Revisando que todos los dispositivos tengan driver", 60),
                   ("programas", "Revisando Norbanner, ventiladores y luces", 60),
                   ("calor", "Revisando qué tanto se calentó el procesador", 5),
                   ("anomalias", "Buscando y arreglando anomalías", 120)]


def programar_verificacion():
    """Tarea de una sola vez: al volver a iniciar sesión, `luna.primer_arranque verificar` (como administrador, para
    poder arreglar lo que encuentre). La verificación la borra al terminar."""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.is_file() else Path(sys.executable)
    script = (f"$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '-m luna.primer_arranque verificar' "
              f"-WorkingDirectory '{rutas.BASE / 'Sistema'}'\n"
              "$t = New-ScheduledTaskTrigger -AtLogOn -User \"$env:USERDOMAIN\\$env:USERNAME\"\n"
              "$p = New-ScheduledTaskPrincipal -UserId \"$env:USERDOMAIN\\$env:USERNAME\" -LogonType Interactive "
              "-RunLevel Highest\n"
              "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
              "-ExecutionTimeLimit (New-TimeSpan -Hours 3)\n"
              "Register-ScheduledTask -TaskPath '\\Luna\\' -TaskName 'Luna verificar instalación' -Action $a "
              "-Trigger $t -Principal $p -Settings $s -Force | Out-Null\n'Verificación programada.'")
    return (ps if es_admin() else como_admin)(script)[0]


def reiniciar(avance, segundos=120):
    """Avisa EN la pantalla de carga y reinicia. El usuario puede reiniciar ya; si no contesta, a los `segundos`."""
    preguntar(avance, {
        "titulo": "Luna va a reiniciar tu equipo",
        "texto": (f"Para terminar (drivers y ajustes de Windows) hay que reiniciar. Guarda lo que tengas abierto: "
                  f"Luna reinicia sola en {segundos // 60} minutos.\nAl volver a entrar, Luna revisa en esta misma "
                  "pantalla que todo funcione."),
        "grupos": [],
        "botones": [{"id": "ya", "texto": "Reiniciar ahora", "principal": True}],
    }, defecto={"boton": "ya"}, espera_max=segundos)
    subprocess.run(["shutdown", "/r", "/t", "15", "/c", "Luna reinicia para terminar la instalación."],
                   capture_output=True, creationflags=0x08000000)


def _proceso(nombre):
    import psutil
    return any((p.info["name"] or "").lower() == nombre for p in psutil.process_iter(["name"]))


def calor_procesador(cfg, horas=24):
    """2026-12-22: una PC llegó a 92 °C mientras se instalaba y la verificación dijo que todo estaba bien, porque la
    revisa ya en reposo. Aquí cuenta lo más alto que se midió."""
    from datetime import timedelta
    from . import panel_luna, registro, vigia
    desde = datetime.now() - timedelta(hours=horas)
    medidas = [(vigia.estadisticas(cfg, desde.isoformat()) or {}).get("cpu_temp_max")]
    with registro._db(cfg) as con:
        medidas += con.execute("SELECT MAX(cpu_temp_max) FROM registro WHERE fecha >= ?",
                               (f"{desde:%Y-%m-%dT%H:%M}",)).fetchone()
    maxima = max((m for m in medidas if m is not None), default=None)
    if maxima is None:
        return "No hay lecturas de temperatura del procesador: no lo puedo asegurar."
    if maxima >= panel_luna.CPU_CALIENTE:
        raise RuntimeError(f"El procesador llegó a {maxima:.0f} °C. Revisa el disipador, la pasta térmica y el polvo: "
                           "eso no lo arregla un programa.")
    return f"Lo más alto que se midió: {maxima:.0f} °C."


def verificar(cfg, avance):
    """Después del reinicio: revisa que todo funcione y arregla lo que pueda. Devuelve (ok, fallos, texto)."""
    from . import centinela, drivers, equipo, luces, salud, ventiladores
    from .herramientas import norbanner
    lista = PASOS_VERIFICAR
    resultados = {}

    def ollama():
        if not ollama_responde(cfg):
            arrancar_ollama(cfg)
        requiere_ollama(cfg)
        return _modelos_ok(cfg, avance) + _recortar_ollama(cfg)  # baja lo que falte

    def tareas():
        mal = [t for ok, t in salud.tareas() if not ok]
        if mal:
            from . import automaticos
            automaticos.instalar(cfg)
            mal = [t for ok, t in salud.tareas() if not ok]
        if mal:
            raise RuntimeError("; ".join(mal))
        return "Todas las tareas de Luna están bien."

    def drivers_():
        faltan = drivers.sin_driver(admin=es_admin())
        if faltan:
            return drivers.todos(cfg, equipo.leer().get("gpus", []), avance, admin=es_admin(), nvidia_si=False)[0]
        return "Ningún dispositivo sin driver."

    def programas():
        partes, mal = [], []
        if not _proceso("norbanner.exe"):
            if norbanner.EXE.is_file():
                subprocess.Popen([str(norbanner.EXE)], creationflags=0x08000000)
                time.sleep(10)
        (partes if _proceso("norbanner.exe") else mal).append("Norbanner")
        if ventiladores.EXE.is_file():
            if not _proceso("fancontrol.exe"):
                subprocess.run(["schtasks", "/run", "/tn", "\\FanControl"], capture_output=True, creationflags=0x08000000)
                time.sleep(10)
            if not _proceso("fancontrol.exe"):
                mal.append("FanControl no está abierto")
            else:  # abierto no basta: tiene que llevar los perfiles de Luna (2026-12-22)
                try:
                    if ventiladores.pendiente():
                        ventiladores.configurar(abrir=False)
                    ventiladores.cambiar("normal")
                    for _ in range(10):
                        if ventiladores.perfil_puesto():
                            break
                        time.sleep(1)
                    partes.append("FanControl con los perfiles de Luna" + (
                        "" if ventiladores.perfil_puesto() else " (no pude confirmar cuál tiene puesto)"))
                except (RuntimeError, OSError, ValueError, KeyError) as ex:
                    mal.append(f"ventiladores sin los perfiles de Luna ({ex})")
        if luces.leer_estado().get("modo"):
            if not luces.corriendo():
                luces.restaurar()
                time.sleep(5)
            (partes if luces.corriendo() else mal).append("luces (OpenRGB)")
        if mal:
            raise RuntimeError("Falta: " + ", ".join(mal))
        return "Corriendo: " + ", ".join(partes)

    def anomalias():
        estado = centinela.cargar_estado(cfg)
        encontradas = centinela.escanear(cfg, estado)
        arreglos, _ = centinela.resolver_solo(cfg, encontradas, estado, datetime.now())
        centinela.guardar_estado(cfg, estado)
        graves = [a["texto"] for a in centinela.escanear(cfg, estado) if a.get("grave")]
        if graves:
            raise RuntimeError("Siguen mal: " + "; ".join(graves[:5]))
        return f"{len(encontradas)} anomalía(s) revisadas" + (f"; arreglé: {'; '.join(arreglos[:5])}" if arreglos else "")

    funciones = {"esperar": lambda: time.sleep(45) or "Listo.", "ollama": ollama, "tareas": tareas,
                 "drivers": drivers_, "programas": programas, "calor": lambda: calor_procesador(cfg),
                 "anomalias": anomalias}
    for i, (clave, texto, _) in enumerate(lista):
        avance.empezar(i, texto)
        try:
            resultados[clave] = (True, str(funciones[clave]())[:600])
        except Exception as ex:  # noqa: BLE001
            resultados[clave] = (False, f"{type(ex).__name__}: {ex}"[:600])
        avance(1.0)
    nombres = {k: t for k, t, _ in lista}
    fallos = [nombres[k] for k, (ok, _) in resultados.items() if not ok]
    texto = "\n".join([f"Verificación después de reiniciar ({datetime.now():%Y-%m-%d %H:%M})"] +
                      [f"[{'ok' if ok else 'FALLÓ'}] {nombres[k]}: {t}" for k, (ok, t) in resultados.items()])
    return not fallos, fallos, texto


def main_verificar(cfg):
    av = Avance(PASOS_VERIFICAR)
    av.aviso = "Luna revisa que todo funcione después del reinicio"
    av.escribir()
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
    except (AttributeError, OSError):
        pass
    _abrir_pantalla()
    try:
        ok, fallos, texto = verificar(cfg, av)
    except Exception as ex:  # noqa: BLE001 - 2026-12-21: un error aquí dejaba la pantalla en 0 % para siempre
        import traceback
        ok, fallos, texto = False, [f"La revisión se cortó: {type(ex).__name__}: {ex}"], traceback.format_exc()
    VERIFICACION.write_text(texto, encoding="utf-8")
    bitacora("verificar_instalacion", "aplicado" if ok else "falló", {"fallos": fallos}, None, texto[:900],
             origen="primer arranque")
    subprocess.run(["schtasks", "/delete", "/tn", TAREA_VERIFICAR, "/f"], capture_output=True, creationflags=0x08000000)
    try:  # si la persona aceptó al instalar: reporte ANÓNIMO de cómo fue (opt-in; si no, no envía nada)
        from . import mejoras
        mejoras.enviar(cfg)
    except Exception:  # noqa: BLE001  (las mejoras nunca deben romper el arranque)
        pass
    av.terminar(ok, fallos, texto, mensaje="Luna revisó tu equipo después del reinicio: todo está funcionando. "
                                           "Abre una consola y escribe: luna")
    return 0 if ok else 1


def main(argv):
    from . import nucleo
    if argv[:1] == ["deshacer"]:
        print(deshacer())
        return 0
    cfg = nucleo.cargar_config()
    if argv[:1] == ["verificar"]:
        return main_verificar(cfg)
    if argv[:1] == ["aprobar"]:
        st = json.loads(ESTADO.read_text(encoding="utf-8"))
        pregunta = pregunta_final(st, cfg)
        print(aplicar_aprobados(cfg, st, _preguntar_consola(pregunta)["elegidos"]) if pregunta else
              "No quedó nada por aprobar.")
        st["aprobar"] = {}
        guardar(st)
        return 0
    av = Avance(pasos())
    av.escribir()
    # Que Windows no se suspenda a media descarga NI APAGUE LA PANTALLA (usuario 2026-12-20: "la pantalla no se debe
    # apagar"): ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED, mientras dure este proceso.
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
    except (AttributeError, OSError):
        pass
    if "--sin-pantalla" not in argv and not os.environ.get("LUNA_AVANCE"):
        _abrir_pantalla()
    st = correr(cfg, av)
    texto = resumen(st)
    print(texto, flush=True)
    pregunta = pregunta_final(st, cfg)
    if pregunta:
        r = preguntar(av, pregunta, defecto={"boton": "nada", "elegidos": {}})
        if r.get("boton") == "aplicar":
            hecho = aplicar_aprobados(cfg, st, r.get("elegidos") or {})
            st["aprobar"] = {}
        elif av.pantalla_viva():
            hecho = aplicar_aprobados(cfg, st, {})
            st["aprobar"] = {}
        else:
            hecho = "Quedó pendiente lo que se borra u ordena: luna primer-arranque aprobar"
        st["aprobado"] = hecho
        guardar(st)
        texto += f"\n\nAl final: {hecho}"
        print(f"\nAl final: {hecho}", flush=True)
    # 2026-12-21: test de una semana de uso. La vigía mide cómo usas la PC; al cumplirse, Luna muestra las métricas,
    # baja lo que de verdad usas y vuelve a optimizar (semana_uso.py).
    try:
        from . import equipo, nucleo, registro, semana_uso
        ficha = st.get("equipo") or {}
        texto += "\n" + registro.planear(cfg, equipo.resumen(ficha) if ficha else "", ficha.get("usos") or [])
        texto += "\n" + semana_uso.iniciar(cfg, (st.get("equipo") or {}).get("usos") or [])
        nucleo.guardar_config(cfg)
    except Exception as ex:  # noqa: BLE001 - sin test igual queda instalado
        texto += f"\nNo pude iniciar el test de una semana ({ex}); empiézalo con: luna semana iniciar"
    ok = all(st["resultados"].get(clave, {}).get("ok") for clave in CRITICOS)
    # 2026-12-20: drivers, HAGS, servicios y svchost necesitan reinicio. Luna reinicia sola y, al volver, verifica.
    reinicia = "--sin-reiniciar" not in argv
    if reinicia:
        try:
            programar_verificacion()
        except Exception as ex:  # noqa: BLE001 - sin la tarea igual se reinicia; se verifica con `luna salud`
            texto += f"\nNo pude programar la verificación después del reinicio ({ex}); corre: luna salud"
        texto += "\nLuna reinicia el equipo para terminar y, al volver a entrar, revisa que todo funcione."
    elif st.get("reiniciar"):
        texto += "\nReinicia el equipo para terminar de instalar los drivers."
    (CARPETA / "primer_arranque.txt").write_text(texto, encoding="utf-8")
    if reinicia:
        reiniciar(av)  # pregunta en la pantalla ("Reiniciar ahora"; si no contestas, a los 2 min) y reinicia en 15 s
    av.terminar(ok, fallidos(st), texto, mensaje=(
        "Todo se descargó y configuró. Luna reinicia tu equipo en unos segundos y, al volver, revisa que todo "
        "funcione. Durante una semana Luna mide cómo usas tu PC; con eso configura después tus juegos, tu red y tus componentes." if reinicia else "Todo está listo: se descargó y configuró todo en tu equipo."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
