"""Primer arranque de Luna en una computadora (2026-12-16; Luna se va a publicar en GitHub).

Usuario: "luna al instalar debe hacer un escáner de la computadora o laptop, drivers en última versión o la mejor
versión para el equipo, descargar las apps que ocupa luna para diagnosticar el equipo y determinar el diseño de
norbanner, optimizar con los perfiles ... eliminar archivos duplicados, reorganizar los archivos, desinstalar
aplicaciones que perjudican el equipo y sus archivos, quitar procesos, diagnosticar ... con una pantalla de carga
con su porcentaje y el tiempo estimado. Si es laptop no descarga cosas de PC de escritorio y viceversa."

Decisiones del usuario: lo reversible lo hace solo (punto de restauración primero); lo que BORRA (duplicados,
desinstalar) se muestra al final para aprobar con un clic; drivers oficiales y estables (Windows Update + apps del
fabricante); ordenar toda la carpeta del usuario (anotado para regresarlo).

`python -m luna.primer_arranque` (lo llama Instalar-Luna.ps1, ya como administrador). `--sin-pantalla` para consola.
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
import zipfile
from datetime import datetime
from pathlib import Path

from . import rutas
from .herramientas.sistema import CARPETA, PUNTO_PS, bitacora, como_admin, ps

ESTADO = CARPETA / "primer_arranque.json"
AVANCE = CARPETA / "primer_arranque_avance.json"


def es_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def _ps_admin(script):
    return (ps if es_admin() else como_admin)(script)


# ---------------------------------------------------------------- avance (porcentaje y tiempo estimado)
class Avance:
    """Cada paso pesa sus segundos estimados. El tiempo restante se corrige con lo que de verdad van tardando."""

    def __init__(self, pasos, ruta=AVANCE, reloj=time.monotonic):
        self.pesos = [p[2] for p in pasos]
        self.total = sum(self.pesos)
        self.ruta, self.reloj = Path(ruta), reloj
        self.inicio = reloj()
        self.i, self.frac, self.paso, self.aviso = 0, 0.0, "", ""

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

    def empezar(self, i, paso):
        self.i, self.frac, self.paso = i, 0.0, paso
        self.escribir()

    def __call__(self, frac, texto=None):
        self.frac = max(self.frac, min(1.0, frac))
        if texto:
            self.paso = texto
        self.escribir()

    def escribir(self, fin=False):
        d = {"pct": 100 if fin else self.pct(), "eta_s": None if fin else self.eta(), "paso": self.paso,
             "aviso": self.aviso, "fin": fin}
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.ruta.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.ruta)
        except OSError:
            pass


# ---------------------------------------------------------------- apps que Luna necesita, según el equipo
def _winget_tiene(id_):
    r = subprocess.run(["winget", "list", "--id", id_, "-e", "--accept-source-agreements"], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000)
    return r.returncode == 0 and id_.lower() in r.stdout.lower()


def _winget(id_):
    if _winget_tiene(id_):
        return "ya estaba"
    r = subprocess.run(["winget", "install", "--id", id_, "-e", "--silent", "--accept-package-agreements",
                        "--accept-source-agreements", "--disable-interactivity"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800, creationflags=0x08000000)
    if r.returncode != 0:
        raise RuntimeError(f"winget {id_} terminó con {r.returncode}")
    return "instalada"


def _servicio(nombre):
    return subprocess.run(["sc.exe", "query", nombre], capture_output=True, creationflags=0x08000000).returncode == 0


def _ollama(cfg):
    from . import nucleo

    try:
        nucleo.modelos_instalados(cfg)
        return "Ollama está listo."
    except OSError:
        pass

    if cfg["ollama_url"].rstrip("/") != "http://localhost:11434":
        raise RuntimeError(f"No responde el servidor de Ollama configurado: {cfg['ollama_url']}")

    ejecutables = (
        rutas.PROGRAMAS / "Ollama" / "ollama.exe",
        Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe",
    )
    exe = next((p for p in ejecutables if p.is_file()), shutil.which("ollama"))
    if exe is None:
        _winget("Ollama.Ollama")
        exe = next((p for p in ejecutables if p.is_file()), shutil.which("ollama"))
    if exe is None:
        raise FileNotFoundError("No encontré ollama.exe después de instalar Ollama.")

    subprocess.Popen([str(exe), "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(30):
        try:
            nucleo.modelos_instalados(cfg)
            return "Ollama está listo."
        except OSError:
            time.sleep(1)
    raise RuntimeError("Ollama no respondió después de iniciar.")


def _fancontrol():
    from . import ventiladores
    from .herramientas.sistema import descargar, ultima_release
    if ventiladores.EXE.is_file():
        return "ya estaba"
    try:
        url, _ = ultima_release("Rem0o/FanControl.Releases", r"FanControl_\d+_net_4_8\.zip")
    except RuntimeError:
        url, _ = ultima_release("Rem0o/FanControl.Releases", r"FanControl_.*\.zip")
    z = descargar(url, Path(tempfile.mkdtemp()) / url.rsplit("/", 1)[1])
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


def _qwen_code(cfg):
    destino = rutas.BASE / "Programas" / "QwenCode"
    if (destino / "qwen.cmd").is_file():
        return "ya estaba"
    npm = shutil.which("npm") or r"C:\Program Files\nodejs\npm.cmd"
    if not Path(npm).is_file() and not shutil.which("npm"):
        raise FileNotFoundError("falta Node.js (npm)")
    subprocess.run([npm, "install", "-g", "--prefix", str(destino), "@qwen-code/qwen-code@latest"], check=True,
                   capture_output=True, timeout=1200, creationflags=0x08000000)
    return "instalado"


def apps_para(e):
    """[(nombre, función)] de lo que ESTE equipo necesita. Laptop y escritorio no comparten lo de hardware."""
    fab = (e.get("fabricante") or "").lower()
    apps = [
        ("Ollama (la IA local de Luna)", _ollama),
        ("Node.js (para que Luna lea código)", lambda cfg: "ya estaba" if shutil.which("node") else
            _winget("OpenJS.NodeJS.LTS")),
        ("Qwen Code (Luna lee el código de Norbanner)", _qwen_code),
        ("PawnIO (leer sensores)", lambda cfg: "ya estaba" if _servicio("PawnIO") else _winget("namazso.PawnIO")),
        ("LibreHardwareMonitor (temperaturas)", _lhm),
    ]
    if "intel" in (e.get("cpu") or "").lower() or "intel" in e.get("gpu_vendedores", []):
        apps.append(("Intel Driver & Support Assistant", lambda cfg: _winget("Intel.IntelDriverAndSupportAssistant")))
    if e["tipo"] == "escritorio":
        apps.append(("FanControl (ventiladores)", lambda cfg: _fancontrol()))
        if e.get("rgb_probable"):
            apps.append(("OpenRGB (luces)", lambda cfg: "ya estaba" if (rutas.BASE / "Programas" / "OpenRGB").is_dir()
                         else "no viene por winget: descárgalo de openrgb.org a Programas\\OpenRGB"))
    else:
        for marca, id_ in (("dell", "Dell.CommandUpdate"), ("lenovo", "Lenovo.SystemUpdate"),
                           ("hp", "HP.SupportAssistant"), ("hewlett", "HP.SupportAssistant")):
            if marca in fab.split() or fab.startswith(marca):
                apps.append((f"Actualizador de {marca.title()} (drivers de tu laptop)", lambda cfg, i=id_: _winget(i)))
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


def modelos_de(cfg):
    grupos = [(a, ("modelo", "respaldo")) for a in cfg.get("agentes", {}).values() if isinstance(a, dict)]
    grupos.extend((cfg.get(seccion, {}), claves) for seccion, claves in (
        ("vision", ("modelo", "modelo_detalle")),
        ("memoria", ("modelo_llm", "embeddings")),
        ("norbanner_ia", ("modelo", "qwen_modelo")),
    ))
    return sorted({datos[clave] for datos, claves in grupos for clave in claves if datos.get(clave)})


def _bajar_modelo(nombre, avance=None, url="http://localhost:11434"):
    import requests
    with requests.post(f"{url}/api/pull", json={"model": nombre}, stream=True, timeout=(10, 600)) as r:
        r.raise_for_status()
        for linea in r.iter_lines():
            if not linea:
                continue
            d = json.loads(linea)
            if d.get("error"):
                raise RuntimeError(d["error"])
            if avance and d.get("total"):
                avance(d.get("completed", 0) / d["total"])


def _modelos_ok(cfg, avance):
    from . import nucleo

    url = cfg["ollama_url"].rstrip("/")
    hay = {nombre.removesuffix(":latest") for nombre in nucleo.modelos_instalados(cfg)}
    faltan = {nombre for nombre in modelos_de(cfg) if nombre.removesuffix(":latest") not in hay}
    bases = {MODELOS_DERIVADOS.get(nombre, (nombre, None))[0] for nombre in faltan}
    descargas = bases - hay
    derivados = faltan & MODELOS_DERIVADOS.keys()
    total = len(descargas) + len(derivados)
    for i, nombre in enumerate(sorted(descargas)):
        mensaje = f"Descargando la IA de Luna ({nombre})"
        avance(i / total, mensaje)
        _bajar_modelo(nombre, lambda f: avance((i + f) / total, mensaje), url=url)
    for i, nombre in enumerate(sorted(derivados), start=len(descargas)):
        avance(i / total, f"Preparando el modelo {nombre}")
        origen, parametros = MODELOS_DERIVADOS[nombre]
        nucleo._ollama(cfg, "/api/create", {"model": nombre, "from": origen,
                                           "parameters": parametros, "stream": False}, timeout=600)
    instalados = {nombre.removesuffix(":latest") for nombre in nucleo.modelos_instalados(cfg)}
    pendientes = {nombre for nombre in faltan if nombre.removesuffix(":latest") not in instalados}
    if pendientes:
        raise RuntimeError(f"Faltan modelos de Ollama: {', '.join(sorted(pendientes))}")
    return f"Preparé {', '.join(sorted(faltan))}." if faltan else "Los modelos de IA ya estaban."


# ---------------------------------------------------------------- diseño de Norbanner según el equipo
def diseno_norbanner(e):
    """Ajustes iniciales: perfil de rendimiento por la potencia; en laptops, la batería a la vista."""
    potente = bool(e.get("vram_mb") and e["vram_mb"] >= 4000) and e["ram_gb"] >= 12
    perfil = "max" if (e["ram_gb"] < 8 or not e.get("gpu_vendedores")) else "balanced"
    if e["tipo"] == "laptop":
        perfil = "max" if not potente else "balanced"  # la batería dura más con menos animación
    args = {"ajustes": {"appearance.performance": perfil}}
    if e["tipo"] == "laptop":
        args["mostrar"] = ["logo", "apps", "bandeja", "reloj", "estado", "usuario"]
    return args


def _norbanner(cfg, e, avance):
    from .herramientas import norbanner, norbanner_update

    version = "0.1.94"
    parche = rutas.INSTALAR / "Norbanner" / version
    barra, panel = (parche / nombre for nombre in norbanner_update.INSTALADOS)
    instalada = norbanner_update.instalada()
    if not instalada:
        avance(0.15, "Descargando Norbanner")
        setup = norbanner_update.instalador(version)
        if norbanner._sha(setup) != "e71bba025d700be57b34da0913b6efa255b6c3e6e8eb61364a4e1a42c20aee9a":
            raise RuntimeError("El instalador de Norbanner no coincide con la copia oficial verificada.")
        avance(0.55, "Instalando Norbanner")
        norbanner_update._instalar_oficial(setup)
        instalada = norbanner_update.instalada()
        if instalada != version:
            raise RuntimeError("Norbanner no apareció después de ejecutar el instalador oficial.")

    if instalada == version and not norbanner.vidrio_parchado():
        if not barra.is_file() or not panel.is_file():
            raise FileNotFoundError("Faltan los binarios de Norbanner con el panel Luna System.")
        avance(0.75, "Instalando el panel Luna System")
        norbanner_update._poner_exe(barra)
        norbanner_update._poner_exe(panel, norbanner.PANEL)
        norbanner.guardar_parche(barra, version, panel=panel, vidrio=True)
        norbanner_update.escribir_donde_luna()

    if not norbanner.leer():
        norbanner.abrir()
        for _ in range(15):
            if norbanner.leer():
                break
            time.sleep(1)

    if (CARPETA / "norbanner_fijos.json").is_file():
        return "Ya tenía tu diseño de Norbanner; no lo cambio."
    if not norbanner.leer():
        raise RuntimeError("Norbanner no ha iniciado con una configuración válida.")
    avance(0.9, "Configurando Norbanner para este equipo")
    texto, _ = norbanner.general(cfg, **diseno_norbanner(e))
    return texto


# ---------------------------------------------------------------- optimizar y procesos
def _optimizar(cfg):
    from . import perfiles
    return perfiles.aplicar("optimizacion_unica", cfg, lambda *a, **k: True)


def _inicio(cfg, avance):
    from . import inicio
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


# ---------------------------------------------------------------- los pasos
def pasos():
    """(clave, texto en pantalla, segundos estimados). El orden importa: la IA hace falta antes de clasificar."""
    return [
        ("equipo", "Conociendo tu equipo", 8),
        ("punto", "Creando un punto de restauración", 60),
        ("apps", "Descargando lo que Luna necesita", 240),
        ("modelos", "Preparando la IA de Luna", 300),
        ("norbanner", "Descargando y configurando Norbanner", 60),
        ("base", "Instalando las tareas de Luna", 90),
        ("drivers", "Buscando drivers estables para tu equipo", 600),
        ("diagnostico", "Diagnosticando el equipo", 120),
        ("optimizar", "Optimizando con el perfil de una sola vez", 120),
        ("inicio", "Quitando procesos que arrancan sin necesidad", 150),
        ("ordenar", "Ordenando tus archivos", 60),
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
            st["resultados"][clave] = {"ok": True, "texto": str(r)[:600]}
        except Exception as ex:  # noqa: BLE001 - un paso que falla no detiene los demás
            st["resultados"][clave] = {"ok": False, "texto": f"{type(ex).__name__}: {ex}"[:600]}
        avance(1.0)

    e = {}

    def p_equipo():
        e.update(equipo.leer())
        st["equipo"] = e
        avance.aviso = equipo.resumen(e)
        return equipo.resumen(e)

    def p_apps():
        apps = apps_para(e)
        hechos = []
        for k, (nombre, f) in enumerate(apps):
            avance(k / len(apps), f"Descargando {nombre}")
            try:
                hechos.append(f"{nombre}: {f(cfg)}")
            except Exception as ex:  # noqa: BLE001
                hechos.append(f"{nombre}: falló ({ex})")
        return "; ".join(hechos)

    def p_drivers():
        partes = []
        if "nvidia" in e.get("gpu_vendedores", []):  # de nvidia.com, investigado antes (pedido del usuario)
            try:
                partes.append(drivers.nvidia(cfg, lambda f, t=None: avance(0.6 * f, t), admin=es_admin()))
            except Exception as ex:  # noqa: BLE001
                partes.append(f"NVIDIA: no se pudo ({type(ex).__name__}: {ex})")
        avance(0.62, "Preguntando a Windows Update por los demás drivers de tu equipo")
        ofrecidos = drivers.buscar(admin=es_admin())
        instalar_, saltados = drivers.elegir(ofrecidos, e.get("gpus", []))
        avance(0.7, f"Instalando {len(instalar_)} driver(s) oficiales" if instalar_ else "Drivers al día")
        res = drivers.instalar(instalar_, admin=es_admin())
        st["reiniciar"] = res["reiniciar"]
        return " ".join(partes + [drivers.texto(ofrecidos, saltados, res)])

    def p_diagnostico():
        texto = salud.diagnostico(cfg)
        (CARPETA / "diagnostico_inicial.txt").write_text(texto, encoding="utf-8")
        problemas = [x for x in texto.splitlines() if x.strip().startswith(("- ") and ("FALLA" in x.upper()
                     or "PROBLEMA" in x.upper() or "ERROR" in x.upper()))]
        return f"Guardado en diagnostico_inicial.txt; {len(problemas)} línea(s) con problemas."

    def p_inicio():
        texto, prev = _inicio(cfg, avance)
        if prev:
            st["deshacer"]["inicio"] = prev
        return texto

    def p_ordenar():
        plan = ordenar.plan_ordenar()
        movidos, fallidos = ordenar.mover(plan, avance)
        return f"Ordené {len(movidos)} archivo(s) sueltos" + (f"; {len(fallidos)} estaban en uso" if fallidos else "")

    def p_duplicados():
        grupos = ordenar.duplicados(progreso=lambda f: avance(f))
        st["aprobar"]["duplicados"] = grupos
        return f"{len(grupos)} grupo(s), {ordenar.tamano(sum(g['bytes'] for g in grupos))} que se pueden liberar"

    def p_programas():
        sobran, _ = limpieza.sobrantes(cfg)
        st["aprobar"]["programas"] = [{"programa": p, "motivo": m, "uso": u} for p, m, u in sobran]
        return f"{len(sobran)} programa(s) que la IA propone quitar"

    funciones = {
        "equipo": p_equipo,
        "punto": lambda: _ps_admin(PUNTO_PS)[0].strip(),
        "apps": p_apps,
        "modelos": lambda: _modelos_ok(cfg, avance),
        "base": lambda: instalar.todo(cfg, avisar=lambda *a: None, tipo=e.get("tipo")),
        "drivers": p_drivers,
        "diagnostico": p_diagnostico,
        "optimizar": lambda: _optimizar(cfg),
        "inicio": p_inicio,
        "norbanner": lambda: _norbanner(cfg, e, avance),
        "ordenar": p_ordenar,
        "duplicados": p_duplicados,
        "programas": p_programas,
    }
    for i, (clave, _, _) in enumerate(lista):
        hacer(i, clave, funciones[clave])
        guardar(st)
    avance.i = len(lista)
    fallos = [clave for clave in ("modelos", "norbanner") if not st["resultados"][clave]["ok"]]
    avance.paso = "Revisa el informe para completar la instalación" if fallos else "Listo"
    avance.escribir(fin=True)
    return st


def guardar(st):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(st, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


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


# ---------------------------------------------------------------- lo que borra: se aprueba al final
def aplicar_aprobados(cfg, st, dup_elegidos, prog_elegidos):
    from . import limpieza
    hecho = []
    rutas_ = [r for i in dup_elegidos for r in st["aprobar"]["duplicados"][i]["quitar"]]
    if rutas_:
        limpieza.a_papelera(rutas_, admin=False)  # a la Papelera: se recupera si hace falta
        bitacora("duplicados", "aplicado", {"rutas": rutas_}, None, "a la papelera", origen="primer arranque")
        hecho.append(f"{len(rutas_)} duplicado(s) a la Papelera")
    for i in prog_elegidos:
        p = st["aprobar"]["programas"][i]["programa"]
        try:
            r = limpieza.desinstalar(p)
            bitacora("desinstalar", "aplicado", {"programa": p["nombre"]}, p, r, origen="primer arranque")
            hecho.append(f"desinstalé {p['nombre']}")
        except Exception as ex:  # noqa: BLE001
            hecho.append(f"{p['nombre']}: falló ({ex})")
    return "; ".join(hecho) or "No quité nada."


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
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    return subprocess.Popen([str(pyw if pyw.is_file() else py), "-m", "luna.pantalla_carga", str(AVANCE)],
                            cwd=str(rutas.BASE / "Sistema"))


def main(argv):
    from . import nucleo, pantalla_carga
    if argv[:1] == ["deshacer"]:
        print(deshacer())
        return 0
    cfg = nucleo.cargar_config()
    av = Avance(pasos())
    av.escribir()
    pantalla = None if "--sin-pantalla" in argv else _abrir_pantalla()
    st = correr(cfg, av, pantalla)
    if pantalla:
        try:
            pantalla.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pantalla.kill()
    print(resumen(st))
    (CARPETA / "primer_arranque.txt").write_text(resumen(st), encoding="utf-8")
    dup, prog = st["aprobar"].get("duplicados") or [], st["aprobar"].get("programas") or []
    if dup or prog:
        if "--sin-pantalla" in argv:
            print("\nPara aprobar lo que se borra: luna primer-arranque aprobar")
        else:
            elegidos = pantalla_carga.aprobar(dup, prog)
            if elegidos:
                print(aplicar_aprobados(cfg, st, *elegidos))
    return 0 if all(st["resultados"][clave]["ok"] for clave in ("modelos", "norbanner")) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
