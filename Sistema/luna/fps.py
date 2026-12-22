"""Prueba A/B de cuadros por segundo: el juego abierto SIN modo juego contra CON modo juego (2026-12-09).

Usuario: "hay que hacer lo de fortnite" -> medir si el modo juego de verdad mejora el juego (para la presentación).

Cómo:
- PresentMon (Intel, gratis) cuenta cada cuadro que el juego presenta. Lee eventos de Windows (ETW); no se mete al
  juego, así que no choca con el antitrampas. Necesita administrador: UN solo aviso UAC para toda la prueba.
- Rondas alternadas (sin, con, sin, con...) en la misma partida, para que la escena pese igual en los dos lados.
  Entre rondas se deja `calentar` segundos sin contar (el cambio de modo tarda en notarse).
- "Sin modo juego" = como queda la PC tras usar la IA: el modelo en la tarjeta de video, el panel abierto, plan
  de energía normal, prioridades normales. "Con modo juego" = lo que hace vigia.activar_juego.
- Los cuadros se reparten por ronda con el reloj QPC de Windows (PresentMon --qpc_time y QueryPerformanceCounter
  aquí), no con horas de pared: el UAC tarda lo que tarde.
- Al final deja el modo juego PUESTO (el juego sigue abierto); si lo cierras, la vigía lo quita como siempre.
"""
import csv
import ctypes
import glob
import json
import os
import sys
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from . import nucleo, sensores, vigia

MODELO = "qwen3.5:9b"  # el que usan los agentes (6.3 GB en la tarjeta, medido el 2026-12-09)
PEDIDO = r"\b(mide|medir|prueba|probar|compara)\w*\b.*\b(fps|cuadros por segundo)\b|\bfps\b.*\bmodo juego\b"


def presentmon():
    """Ruta de PresentMon (winget Intel.PresentMon.Console) o None."""
    for nombre in ("PresentMon.exe", "presentmon.exe"):
        r = shutil.which(nombre)
        if r:
            return Path(r)
    from . import rutas
    propio = sorted((rutas.PROGRAMAS / "PresentMon").glob("PresentMon*.exe"))
    if propio:
        return propio[-1]
    patrones = [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Intel.PresentMon.Console*\**\PresentMon*.exe"),
                os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\PresentMon*.exe"),
                r"C:\Program Files\Intel\PresentMon\**\PresentMon*.exe"]
    for p in patrones:
        hallados = sorted(glob.glob(p, recursive=True))
        if hallados:
            return Path(hallados[-1])
    return None


def qpc():
    """Reloj QPC de Windows en ticks (el mismo que usa PresentMon con --qpc_time)."""
    v = ctypes.c_int64()
    ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(v))
    return v.value


def qpc_frecuencia():
    v = ctypes.c_int64()
    ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(v))
    return v.value


def codificacion_csv(archivo):
    with open(archivo, "rb") as captura:
        return "utf-16" if captura.read(2) in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"


def leer_cuadros(archivo, proceso, *, pid=None, cadena=None):
    """[(qpc, ms_del_cuadro)] del CSV de PresentMon (columnas de la v2 o de la v1)."""
    cuadros = []
    with open(archivo, encoding=codificacion_csv(archivo), errors="replace", newline="") as h:
        for fila in csv.DictReader(h):
            if (fila.get("Application") or "").lower() != proceso.lower():
                continue
            if pid is not None and fila.get("ProcessID") != str(pid):
                continue
            if cadena is not None and fila.get("SwapChainAddress") != cadena:
                continue
            # PresentMon 2.6 (winget, 2026-12-09) escribe CPUStartTimeInMs, no CPUStartTime: se pasa a segundos.
            en_ms = fila.get("CPUStartQPC") is None and fila.get("CPUStartTimeInMs") is not None
            t = fila.get("CPUStartQPC") or fila.get("CPUStartTimeInMs") or fila.get("CPUStartTime") or fila.get("TimeInSeconds")
            ms = fila.get("MsBetweenPresents") or fila.get("FrameTime") or fila.get("MsBetweenAppStart")
            try:
                t, ms = float(t) / (1000 if en_ms else 1), float(ms)
            except (TypeError, ValueError):
                continue
            if ms > 0:
                cuadros.append((t, ms))
    return cuadros


def resumen(ms):
    """FPS promedio y '1 % bajo' (el promedio del 1 % de cuadros más lentos: los tirones que se sienten)."""
    if not ms:
        return None
    lentos = sorted(ms, reverse=True)[:max(1, len(ms) // 100)]
    return {"cuadros": len(ms), "fps": round(1000 * len(ms) / sum(ms), 1),
            "fps_1pc_bajo": round(1000 / statistics.mean(lentos), 1),
            "ms_mediana": round(statistics.median(ms), 2)}


def _captura_interrumpible(args, segundos, detener):
    with tempfile.TemporaryFile() as salida:
        # Sin ventana (desde la vigía saldría una consola encima del juego) y con prioridad normal (la vigía va en la más baja).
        with subprocess.Popen(args, stdout=salida, stderr=subprocess.STDOUT,
                              creationflags=0x08000000 | 0x20 if os.name == "nt" else 0) as proceso:
            limite = time.monotonic() + segundos + 15
            while proceso.poll() is None:
                if detener():
                    nombre = args[args.index("--session_name") + 1]
                    try:
                        subprocess.run([args[0], "--session_name", nombre, "--terminate_existing_session"],
                                       capture_output=True, timeout=3,
                                       creationflags=0x08000000 if os.name == "nt" else 0)
                        proceso.wait(timeout=3)
                    except (OSError, subprocess.TimeoutExpired):
                        proceso.kill()
                    return subprocess.CompletedProcess(args, 1, "", "Captura detenida.")
                if time.monotonic() >= limite:
                    proceso.kill()
                    raise subprocess.TimeoutExpired(args, segundos + 15)
                time.sleep(0.2)
            salida.seek(0)
            return subprocess.CompletedProcess(args, proceso.returncode, "", _texto_salida(salida.read()))


def _texto_salida(datos):
    """2026-12-20: el test continuo mostró «FPS sin medir: \\x00». La salida venía en UTF-16 y se leyó como UTF-8.
    Aquí se decodifica bien y se quitan los caracteres de control."""
    if isinstance(datos, bytes):
        utf16 = datos.count(b"\x00") > len(datos) // 4
        datos = datos.decode("utf-16-le" if utf16 else "utf-8", errors="replace")
    return "".join(c for c in datos if c in "\r\n\t" or c.isprintable())


def _motivo_claro(texto):
    """La última línea útil de PresentMon, en español si es el error de permisos."""
    limpio = _texto_salida(texto or "")
    bajo = limpio.casefold()
    if "access denied" in bajo or "performance log users" in bajo:
        return "PresentMon no tiene permiso de administrador (falta el ayudante elevado)."
    lineas = [l.strip() for l in limpio.splitlines() if l.strip()]
    return lineas[-1] if lineas else ""


def _carpeta_ayudante():
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Luna" / "presentmon"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _admin():
    return os.name != "nt" or bool(ctypes.windll.shell32.IsUserAnAdmin())


GRUPO_FPS = "S-1-5-32-559"  # «Usuarios del registro de rendimiento»: Windows deja contar cuadros sin ser administrador


def permitido():
    """¿Esta sesión puede contar cuadros sin pedir permiso?"""
    if _admin() or _ayudante_vivo():
        return True
    r = subprocess.run(["whoami", "/groups", "/fo", "csv"], capture_output=True, text=True, errors="replace", creationflags=0x08000000)
    return GRUPO_FPS + '"' in r.stdout


def permitir():
    """Al instalar (ya como administrador): mete al usuario en ese grupo. Vale desde el siguiente inicio de sesión."""
    from .herramientas.sistema import como_admin, ps
    script = (f"$ErrorActionPreference = 'Stop'\n$yo = [Security.Principal.WindowsIdentity]::GetCurrent()\n"
              f"$hay = @(Get-LocalGroupMember -SID '{GRUPO_FPS}' -ErrorAction SilentlyContinue | Where-Object {{ $_.SID -eq $yo.User }}).Count\n"
              f"if ($hay) {{ 'ya estaba' }} else {{ Add-LocalGroupMember -SID '{GRUPO_FPS}' -Member $yo.Name; 'puesto' }}")
    texto = (ps if _admin() else como_admin)(script)[0].strip()
    if texto not in ("ya estaba", "puesto"):
        raise RuntimeError(f"Windows no dio el permiso para medir FPS: {texto[-200:]}")
    if texto == "puesto":
        (_carpeta_ayudante() / "grupo_puesto.txt").write_text(GRUPO_FPS, encoding="utf-8")  # para quitarlo al desinstalar
    return texto


def _ayudante_vivo():
    pid_ruta = _carpeta_ayudante() / "ayudante.pid"
    try:
        pid = int(pid_ruta.read_text(encoding="utf-8").strip())
        import psutil
        return psutil.pid_exists(pid)
    except (OSError, ValueError):
        return False


def preparar_captura(avisar=None, espera=40):
    """Un solo permiso de Windows. El ayudante elevado atiende las capturas siguientes."""
    if _admin() or _ayudante_vivo():
        return True
    if avisar:
        avisar("PresentMon necesita permiso de Windows una sola vez. Las capturas siguientes ya no lo piden.")
    python = sys.executable
    script = (
        f"Start-Process -FilePath '{python}' -ArgumentList '-B','-m','luna.fps','--ayudante' "
        f"-WorkingDirectory '{Path(__file__).resolve().parents[1]}' -Verb RunAs -WindowStyle Hidden"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=120,
                   creationflags=0x08000000)
    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        if _ayudante_vivo():
            return True
        time.sleep(0.4)
    return False


def _pedir_al_ayudante(args, segundos, detener=None):
    """El ayudante elevado corre la captura. Con `detener`, el test continuo puede cortarla (2026-12-20: antes el
    test continuo saltaba el ayudante y PresentMon fallaba sin permiso de administrador)."""
    carpeta = _carpeta_ayudante()
    for viejo in carpeta.glob("listo-*.json"):
        try:
            if time.time() - viejo.stat().st_mtime > 300:
                viejo.unlink()
        except OSError:
            pass
    identificador = uuid4().hex
    pedido = carpeta / f"pedido-{identificador}.json"
    listo = carpeta / f"listo-{identificador}.json"
    parar = carpeta / f"parar-{identificador}"
    pedido.write_text(json.dumps({"args": args, "segundos": segundos}), encoding="utf-8")
    limite = time.monotonic() + segundos + 20
    try:
        while time.monotonic() < limite:
            if listo.is_file():
                datos = json.loads(listo.read_text(encoding="utf-8"))
                listo.unlink(missing_ok=True)
                return _motivo_claro(datos.get("detalle") or "")
            if detener and detener():
                if pedido.exists():
                    pedido.unlink(missing_ok=True)  # aún no empezaba: basta con retirarlo
                else:
                    parar.touch()
                    fin = time.monotonic() + 5
                    while time.monotonic() < fin and not listo.is_file():
                        time.sleep(0.2)
                    listo.unlink(missing_ok=True)
                return "Captura detenida."
            time.sleep(0.2)
        return "El ayudante de PresentMon no contestó."
    finally:
        parar.unlink(missing_ok=True)


def atender_ayudante():
    """Proceso elevado: corre PresentMon cuando llega un pedido y no vuelve a pedir permiso."""
    carpeta = _carpeta_ayudante()
    (carpeta / "ayudante.pid").write_text(str(os.getpid()), encoding="utf-8")
    permitido = str(presentmon() or "")
    while True:
        pedidos = sorted(carpeta.glob("pedido-*.json"))
        if not pedidos:
            time.sleep(0.2)
            continue
        pedido = pedidos[0]
        try:
            datos = json.loads(pedido.read_text(encoding="utf-8"))
            pedido.unlink(missing_ok=True)  # sin pedido = ya empezó; quien lo pidió usa parar-<id> para cortarla
            args = datos["args"]
            if not permitido or Path(args[0]).resolve() != Path(permitido).resolve():
                detalle = "Pedido de captura rechazado."
            else:
                parar = carpeta / pedido.name.replace("pedido-", "parar-").removesuffix(".json")
                pedido_detener = parar.exists
                resultado = _captura_interrumpible(args, int(datos.get("segundos") or 12), pedido_detener)
                detalle = "" if not resultado.returncode else _motivo_claro(
                    "\n".join((resultado.stderr or "", resultado.stdout or "")))
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            detalle = str(error)
        pedido.unlink(missing_ok=True)
        (carpeta / pedido.name.replace("pedido-", "listo-")).write_text(
            json.dumps({"detalle": detalle}), encoding="utf-8")


def _capturar_actual(args, segundos, avisar, detener=None):
    if _ayudante_vivo() and not _admin():
        return _pedir_al_ayudante(args, segundos, detener)
    if detener:
        resultado = _captura_interrumpible(args, segundos, detener)
    else:
        resultado = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=segundos + 15)
    if not resultado.returncode:
        return ""
    salida = "\n".join((resultado.stderr, resultado.stdout))
    if not detener and "access denied" in salida.casefold() and "trace session" in salida.casefold():
        from .herramientas.sistema import como_admin, datos_ps

        if avisar:
            avisar("PresentMon necesita permiso de Windows. La captura comenzará al aceptarlo.")
        script = datos_ps({"ejecutable": args[0], "argumentos": args[1:]}) + (
            "$argumentos = @($datos.argumentos)\n"
            "& $datos.ejecutable @argumentos\n"
            'if ($LASTEXITCODE -ne 0) { "PresentMon terminó con código $LASTEXITCODE." }'
        )
        salida, _ = como_admin(script)
    return _motivo_claro(salida)


def _avisar_primer_cuadro(captura, juego, fin, avisar):
    while not fin.wait(0.25):
        try:
            if leer_cuadros(captura, juego):
                avisar(f"Captura confirmada: PresentMon está recibiendo cuadros de {juego}.")
                return
        except (OSError, csv.Error):
            continue


def medir_actual(juego, segundos=12, avisar=None, pid=None, detener=None):
    """Captura corta de FPS presentados con los ajustes que ya están activos."""
    pm = presentmon()
    if pm is None:
        return None, "PresentMon no está disponible."
    identificador = uuid4().hex
    temporal = Path(tempfile.gettempdir()) / f"luna-fps-{identificador}"
    captura = temporal / "fps.csv"
    try:
        # mkdir conserva los permisos heredados para que una captura elevada pueda escribir el CSV.
        temporal.mkdir()
        objetivo = ["--process_id", str(pid)] if pid is not None else ["--process_name", juego]
        args = [str(pm), *objetivo, "--output_file", str(captura), "--timed", str(segundos),
                "--terminate_after_timed", "--terminate_on_proc_exit", "--exclude_dropped", "--no_console_stats",
                "--session_name", f"LunaFPS-{identificador}"]
        if avisar:
            avisar(f"Iniciando captura de FPS de {juego} durante {segundos} segundos.")
            fin = threading.Event()
            observador = threading.Thread(target=_avisar_primer_cuadro, args=(captura, juego, fin, avisar),
                                         daemon=True)
            observador.start()
            try:
                detalle = _capturar_actual(args, segundos, avisar, detener)
            finally:
                fin.set()
                observador.join()
        else:
            detalle = _capturar_actual(args, segundos, None, detener)
        if captura.is_file():
            with captura.open(encoding=codificacion_csv(captura), errors="replace", newline="") as archivo:
                cadenas = Counter((fila.get("ProcessID"), fila.get("SwapChainAddress"))
                                  for fila in csv.DictReader(archivo)
                                  if (fila.get("Application") or "").lower() == juego.lower())
            if cadenas:
                pid, cadena = cadenas.most_common(1)[0][0]
                cuadros = leer_cuadros(captura, juego, pid=pid, cadena=cadena)
                if len(cuadros) >= 2:
                    if avisar:
                        avisar(f"Captura terminada: recibí {len(cuadros)} cuadros de {juego}.")
                    tiempos = [ms for _, ms in cuadros]
                    return {**resumen(tiempos), "duracion_ms": sum(tiempos)}, ""
        return None, detalle or (f"PresentMon no registró suficientes cuadros de {juego} "
                                 "(si está minimizado o en segundo plano no dibuja; vuelve al juego)")
    except subprocess.TimeoutExpired:
        return None, "La captura de PresentMon agotó el tiempo de espera."
    except OSError as error:
        return None, f"No pude usar PresentMon: {error}"
    finally:
        try:
            captura.unlink(missing_ok=True)
            temporal.rmdir()
        except OSError:
            pass


def _sin_modo_juego(cfg, avisar):
    """Estado base: quita el modo juego y carga la IA en la tarjeta (como tras usar `luna ...`)."""
    vigia.desactivar_juego(cfg)
    try:
        nucleo._ollama(cfg, "/api/generate", {"model": MODELO, "prompt": "hola", "stream": False, "think": False,
                                              "keep_alive": "15m", "options": {"num_predict": 1}})
    except Exception as e:  # noqa: BLE001 - sin IA cargada la ronda sigue siendo "sin modo juego"; se anota
        avisar(f"  (no pude cargar la IA en la tarjeta: {type(e).__name__}; la ronda sigue sin ella)")
        return False
    return True


def correr(cfg=None, rondas=4, segundos=60, calentar=10, avisar=print, confirmar=None):
    from .herramientas.sistema import bitacora, como_admin, datos_ps
    cfg = cfg or nucleo.cargar_config()
    pm = presentmon()
    if pm is None:
        return ("No encuentro PresentMon. Instálalo con: ia instala PresentMon (o winget install "
                "Intel.PresentMon.Console) y vuelve a pedirme la prueba.")
    juego = vigia.detectar_juego(cfg)
    if not juego:
        return "No veo ningún juego abierto. Abre el juego, entra a una partida y vuelve a pedirme la prueba."
    total = rondas * (segundos + calentar) + 15
    avisar(f"Juego: {juego}. Voy a hacer {rondas} rondas de {segundos} s, alternando SIN y CON modo juego "
           f"(unos {total // 60 + 1} min). Juega normal, de preferencia en el mismo tipo de escena todo el rato.")
    avisar("Windows te pedirá permiso de administrador UNA vez (PresentMon lo necesita para contar los cuadros).")
    if confirmar and not confirmar("¿Empiezo? (s/N): "):
        return "Prueba cancelada."
    carpeta = sensores.carpeta(cfg) / "fps"
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = f"{datetime.now():%Y%m%d-%H%M%S}"
    csv_out = carpeta / f"presentmon-{marca}.csv"
    resultado = {}

    def capturar():
        try:
            resultado["texto"], _ = como_admin(datos_ps({"pm": str(pm), "proc": juego, "csv": str(csv_out),
                                                         "t": total}) +
                                               "& $datos.pm --process_name $datos.proc --output_file $datos.csv "
                                               "--timed $datos.t --terminate_after_timed --qpc_time "
                                               "--stop_existing_session --session_name MiSistemaFPS --no_console_stats")
        except Exception as e:  # noqa: BLE001
            resultado["error"] = f"{type(e).__name__}: {e}"

    hilo = threading.Thread(target=capturar, daemon=True)
    hilo.start()
    # espera a que PresentMon empiece a escribir (el UAC puede tardar)
    limite = time.monotonic() + 120
    while not csv_out.exists() and hilo.is_alive() and time.monotonic() < limite:
        time.sleep(0.5)
    if not csv_out.exists():
        hilo.join(timeout=5)
        return "PresentMon no arrancó: " + (resultado.get("error") or resultado.get("texto") or "sin respuesta (¿se canceló el permiso?)")

    tramos, notas = [], []
    for i in range(rondas):
        modo = "sin" if i % 2 == 0 else "con"
        if not vigia.detectar_juego(cfg):
            notas.append("El juego se cerró a mitad de la prueba.")
            break
        if modo == "sin":
            ia = _sin_modo_juego(cfg, avisar)
            avisar(f"Ronda {i + 1}/{rondas}: SIN modo juego" + (" (IA cargada en la tarjeta)" if ia else ""))
        else:
            vigia.activar_juego(cfg, juego)
            avisar(f"Ronda {i + 1}/{rondas}: CON modo juego")
        time.sleep(calentar)
        a = qpc()
        time.sleep(segundos)
        tramos.append((modo, a, qpc()))
    if not vigia._estado(cfg).exists() and vigia.detectar_juego(cfg):
        vigia.activar_juego(cfg, juego)  # el juego sigue abierto: se queda con el modo juego
    avisar("Rondas listas; esperando a que PresentMon cierre el archivo...")
    hilo.join(timeout=total + 60)

    cuadros = leer_cuadros(csv_out, juego)
    if not cuadros:
        return f"PresentMon no registró cuadros de {juego}. Archivo: {csv_out}\n{resultado.get('texto', '')}"
    freq = qpc_frecuencia()
    # Si PresentMon dio segundos en vez de ticks QPC (otra versión), no se pueden alinear las rondas.
    if max(t for t, _ in cuadros) < 1e7:
        return f"PresentMon no dio el reloj QPC (versión distinta); los datos están en {csv_out}."
    por_modo = {"sin": [], "con": []}
    rondas_res = []
    for modo, a, b in tramos:
        ms = [m for t, m in cuadros if a <= t <= b]
        por_modo[modo] += ms
        rondas_res.append({"modo": modo, "segundos": round((b - a) / freq, 1), **(resumen(ms) or {"cuadros": 0})})
    sin, con = resumen(por_modo["sin"]), resumen(por_modo["con"])
    datos = {"fecha": datetime.now().isoformat(timespec="seconds"), "juego": juego, "rondas": rondas_res,
             "sin_modo_juego": sin, "con_modo_juego": con, "csv": str(csv_out), "notas": notas}
    (carpeta / f"fps-{marca}.json").write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    bitacora("prueba_fps", "aplicado", {"juego": juego, "rondas": rondas, "segundos": segundos}, None,
             json.dumps({"sin": sin, "con": con}, ensure_ascii=False), origen="prueba")
    lineas = [f"Prueba de FPS en {juego} ({len(tramos)} rondas):"]
    for r in rondas_res:
        lineas.append(f"  {r['modo'].upper():3} {r.get('fps', '-'):>6} FPS  (1 % bajo {r.get('fps_1pc_bajo', '-')})"
                      f"  {r['cuadros']} cuadros")
    if sin and con:
        cambio = 100 * (con["fps"] - sin["fps"]) / sin["fps"]
        cambio_b = 100 * (con["fps_1pc_bajo"] - sin["fps_1pc_bajo"]) / sin["fps_1pc_bajo"]
        lineas.append(f"SIN modo juego: {sin['fps']} FPS, 1 % bajo {sin['fps_1pc_bajo']}")
        lineas.append(f"CON modo juego: {con['fps']} FPS, 1 % bajo {con['fps_1pc_bajo']}")
        lineas.append(f"Diferencia: {cambio:+.1f} % en promedio, {cambio_b:+.1f} % en el 1 % bajo (los tirones).")
        if abs(cambio) < 3:
            lineas.append("Ojo: menos de 3 % puede ser solo que la escena cambió; repite la prueba para confirmarlo.")
    lineas += notas + [f"Guardado en {carpeta}"]
    return "\n".join(lineas)


if __name__ == "__main__" and sys.argv[1:] == ["--ayudante"]:
    atender_ayudante()
