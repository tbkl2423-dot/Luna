"""Prueba del escritorio Música con video y audio (2026-12-19, usuario: "que use audio y videos para ver qué tan
desfasada está la letra y ver qué botones o luces no salen o se traban"; "esto ya debe estar contemplado para que lo
revises": Luna detecta sola los problemas, el usuario solo pone canciones y mueve cosas como siempre).

SOLO LEE: no toca Apple Music, Norbanner ni las luces. Mientras el usuario usa el escritorio:
  - VIDEO: toma la pantalla ~20 veces por segundo (240x135 en gris para medir, 480x270 a color para los clips).
  - AUDIO: el medidor de pico de Windows (lo que sale por las bocinas) 100 veces por segundo.
  - El reloj de la letra (luna_posicion_apple.json), las notas (luna_notas.txt), los clics del mouse, los LED
    (servidor de OpenRGB, solo lectura) y la salud de Norbanner/Lively/Apple Music.
Mide:
  1. Reloj vs audio: al pausar, reanudar o empezar canción, cuánto tarda el reloj de Luna en enterarse de lo que
     ya se oye (o se dejó de oír).
  2. Letra vs reloj: cada renglón de la letra (lrclib/NetEase, las mismas fuentes) debería cambiar la pantalla en
     su tiempo; busca el cambio brusco más cercano en el video. Mediana = desfase (+ atrasada, − adelantada).
  3. Trabas: pantalla o disco quietos mientras suena música (con el escritorio a la vista).
  4. Botones: cada clic en el escritorio debe cambiar la pantalla cerca del clic; si tarda o no cambia, lo anota.
  5. LED: deben moverse mientras suena; si se quedan fijos o apagados, lo anota.
Los problemas quedan como clips .mp4 en Datos\\Pruebas\\Musica\\<fecha>\\ junto con informe.txt / informe.json.

  python -m luna.prueba_musica [--minutos 60] [--cada 120]    (para antes: crea "parar.txt" en la carpeta)
"""
import argparse
import collections
import ctypes
import json
import os
import re
import socket
import struct
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from . import rutas

NORBANNER = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner"
POSICION = NORBANNER / "luna_posicion_apple.json"
NOTAS = NORBANNER / "luna_notas.txt"
LOG = NORBANNER / "norbanner.log"
CARPETA = rutas.DATOS / "Pruebas" / "Musica"
PEDIDO = re.compile(r"\b(test|testea|testearlo|prueba|probar|mide|medir)\w*\b.*\b(m[uú]sica|letras?|disco)\b"
                    r"|\b(audios?|videos?)\b.*\b(desfas\w*|letras?|botones|luces|leds?|traban?)\b", re.I)

ANCHO, ALTO = 240, 135          # cuadro para medir (gris)
CLIP_ANCHO, CLIP_ALTO = 480, 270
FPS = 20
SILENCIO, SONIDO = 0.004, 0.02   # pico del medidor de Windows
DISCO = (0.5, 0.5, 300 / 1080)   # centro x, y (fracción) y radio (fracción del alto), como luna_disco


# ------------------------------------------------------------------ utilidades puras (con test)

def es_pedido(texto):
    t = texto or ""
    if re.search(r"\bescritorios\b|\b[aá]rea de m[uú]sica\b", t, re.I):
        return False
    return bool(PEDIDO.search(t)) and not re.search(r"\b(stream|directo|fortnite|roblox|minecraft)\b", t, re.I)


def eventos_audio(muestras, min_s=0.3):
    """muestras = [(t, pico)] -> [(t, "arranca"|"calla")]: cambios entre silencio (≥ min_s) y sonido."""
    eventos, estado, desde = [], None, None
    for t, p in muestras:
        nuevo = "sonido" if p >= SONIDO else "silencio" if p <= SILENCIO else None
        if nuevo is None:
            continue
        if nuevo != estado:
            if estado == "silencio" and nuevo == "sonido" and desde is not None and t - desde >= min_s:
                eventos.append((t, "arranca"))
            if nuevo == "silencio":
                desde = t
            if estado == "sonido" and nuevo == "silencio":
                eventos.append((t, "calla_prov"))
            estado = nuevo
        elif estado == "silencio" and eventos and eventos[-1][1] == "calla_prov" and t - eventos[-1][0] >= min_s:
            eventos[-1] = (eventos[-1][0], "calla")
    return [e for e in eventos if e[1] != "calla_prov"]


def eventos_reloj(muestras):
    """muestras = [(t, suena, segundos, pista)] -> [(t, "arranca"|"calla"|"salto")]."""
    eventos, antes = [], None
    for m in muestras:
        t, suena, seg, pista = m
        if antes is not None:
            ta, sa, sega, pa = antes
            if suena and not sa:
                eventos.append((t, "arranca"))
            elif sa and not suena:
                eventos.append((t, "calla"))
            elif suena and sa and pista == pa and abs((seg - sega) - (t - ta)) > 1.5:
                eventos.append((t, "salto"))
        antes = m
    return eventos


def emparejar(reloj, audio, ventana=2.0):
    """Para cada arranca/calla del reloj, el mismo evento del audio más cercano: [(tipo, desfase s)]
    (+ = el reloj se entera tarde)."""
    pares = []
    for t, tipo in reloj:
        if tipo == "salto":
            continue
        candidatos = [ta for ta, ti in audio if ti == tipo and abs(ta - t) <= ventana]
        if candidatos:
            ta = min(candidatos, key=lambda x: abs(x - t))
            pares.append((tipo, round(t - ta, 3)))
    return pares


def picos(serie, ventana=20, factor=2.5, minimo=2.0):
    """serie = [(t, diferencia)] -> tiempos de cambios bruscos de pantalla (máximo local sobre la mediana)."""
    import statistics
    tiempos = []
    for k in range(1, len(serie) - 1):
        base = statistics.median(d for _, d in serie[max(0, k - ventana):k]) if k else 0
        t, d = serie[k]
        if d > base * factor + minimo and d >= serie[k - 1][1] and d >= serie[k + 1][1]:
            tiempos.append(t)
    return tiempos


def desfase_letra(esperados, cambios, antes=1.0, despues=1.5):
    """esperados = tiempos de pared de cada renglón; cambios = picos del video.
    -> (mediana s, dispersión s, renglones con cambio, total) o None si no hubo renglones."""
    import statistics
    if not esperados:
        return None
    desfases = []
    for e in esperados:
        cerca = [c - e for c in cambios if -antes <= c - e <= despues]
        if cerca:
            desfases.append(min(cerca, key=abs))
    if not desfases:
        return (None, None, 0, len(esperados))
    med = statistics.median(desfases)
    disp = statistics.median(abs(d - med) for d in desfases)
    return (round(med, 3), round(disp, 3), len(desfases), len(esperados))


def cambios_vistos(esperados, cambios, antes=1.0, despues=1.5):
    """El cambio de pantalla que corresponde a cada renglón (o nada)."""
    vistos = []
    for e in esperados:
        cerca = [c for c in cambios if -antes <= c - e <= despues]
        if cerca:
            vistos.append(min(cerca, key=lambda c: abs(c - e)))
    return vistos


def contra_voz(vistos, voz, ventana=0.8):
    """Desfase REAL: cada cambio de renglón en pantalla contra la entrada de voz más cercana que oyó Norbanner
    (luna_voz.txt, s unix). -> (mediana s, cuántos) o None. + = la letra sale después de la voz."""
    import statistics
    difs = []
    for c in vistos:
        cerca = [c - o for o in voz if abs(c - o) <= ventana]
        if cerca:
            difs.append(min(cerca, key=abs))
    return (round(statistics.median(difs), 3), len(difs)) if difs else None


def tramos_quietos(serie, sonando, umbral=0.6, min_s=1.0):
    """serie = [(t, diferencia)]; sonando(t) -> bool. Tramos [(inicio, fin)] en que no cambió nada mientras sonaba."""
    tramos, inicio = [], None
    for t, d in serie:
        quieto = d < umbral and sonando(t)
        if quieto and inicio is None:
            inicio = t
        elif not quieto and inicio is not None:
            if t - inicio >= min_s:
                tramos.append((inicio, t))
            inicio = None
    if inicio is not None and serie and serie[-1][0] - inicio >= min_s:
        tramos.append((inicio, serie[-1][0]))
    return tramos


def colores_de_controlador(datos):
    """Colores actuales [(r, g, b)] de un controlador de OpenRGB (respuesta al pedido 1, protocolo 0)."""
    p = 8

    def u16():
        nonlocal p
        v = struct.unpack_from("<H", datos, p)[0]
        p += 2
        return v

    # OJO: `p += u16()` suma al p de ANTES de leer (pierde los 2 bytes del tamaño): se lee primero.
    def saltar_texto():
        nonlocal p
        n = u16()
        p += n

    for _ in range(5):
        saltar_texto()
    modos = u16()
    p += 4
    for _ in range(modos):
        saltar_texto()
        p += 4 * 8 + 4
        n = u16()
        p += 4 * n
    for _ in range(u16()):  # zonas
        saltar_texto()
        p += 4 * 4
        n = u16()
        p += n
    for _ in range(u16()):  # LEDs: nombre + valor
        saltar_texto()
        p += 4
    n = u16()
    return [tuple(datos[p + 4 * i:p + 4 * i + 3]) for i in range(n)]


# ------------------------------------------------------------------ lectores en vivo

def leer_leds():
    """Todos los colores de todos los LED, o None si OpenRGB no responde. Solo lee (no cambia el modo)."""
    from . import luces
    try:
        s = socket.create_connection(("127.0.0.1", luces.PUERTO), timeout=1.0)
    except OSError:
        return None
    try:
        s.sendall(luces.paquete(0, luces.NOMBRE, b"Luna prueba\0"))

        def pedir(i, tipo):
            s.sendall(luces.paquete(i, tipo))
            cab = b""
            while len(cab) < 16:
                cab += s.recv(16 - len(cab))
            n = struct.unpack_from("<I", cab, 12)[0]
            cuerpo = b""
            while len(cuerpo) < n:
                parte = s.recv(n - len(cuerpo))
                if not parte:
                    raise ConnectionError
                cuerpo += parte
            return cuerpo
        conteo = struct.unpack("<I", pedir(0, luces.CONTEO))[0]
        todos = []
        for i in range(conteo):
            todos += colores_de_controlador(pedir(i, luces.DATOS))
        return todos
    except (OSError, ConnectionError, struct.error):
        return None
    finally:
        s.close()


def leer_posicion():
    try:
        d = json.loads(POSICION.read_text(encoding="utf-8"))
        return d
    except (OSError, ValueError):
        return None


def mouse():
    """(izquierdo, derecho, x, y)"""
    u = ctypes.windll.user32
    pt = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(pt))
    return bool(u.GetAsyncKeyState(0x01) & 0x8000), bool(u.GetAsyncKeyState(0x02) & 0x8000), pt.x, pt.y


def clase_en_el_centro():
    """La ventana que de verdad se VE en el centro de la pantalla (donde está el disco). La ventana activa no
    sirve: con Apple Music minimizado sigue siendo la activa y el escritorio está a la vista."""
    u = ctypes.windll.user32
    h = u.WindowFromPoint(wintypes.POINT(u.GetSystemMetrics(0) // 2, u.GetSystemMetrics(1) // 2))
    h = u.GetAncestor(h, 2) or h  # GA_ROOT
    buf = ctypes.create_unicode_buffer(128)
    u.GetClassNameW(h, buf, 128)
    return buf.value


def clase_al_frente():
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(128)
    u.GetClassNameW(h, buf, 128)
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return buf.value, pid.value


# ------------------------------------------------------------------ la prueba

class Prueba:
    def __init__(self, carpeta):
        self.carpeta = carpeta
        self.parar = threading.Event()
        self.t0 = time.time()
        self.audio = []        # (t, pico)
        self.reloj = []        # (t, suena, segundos_ahora, pista)
        self.anclas = []       # (t, ancla_ms, segundos, suena, pista) cada muestra nueva del reloj
        self.dif = []          # (t, diferencia fuera del disco)
        self.dif_disco = []    # (t, diferencia en la etiqueta del disco)
        self.lento = []        # (t, diferencia contra ~0.6 s antes, fuera del disco) -> trabas
        self.lento_disco = []  # lo mismo en la etiqueta del disco
        self.clics = []        # (t, x, y, boton, respuesta_s o None)
        self.leds = []         # (t, colores)
        self.tapado = []       # (t, True/False) según el log de Norbanner
        self.frente = []       # (t, el escritorio está al frente)
        self.voz = set()       # entradas de voz que oyó Norbanner (s unix)
        self.salud = []        # textos
        self.cpu = []          # (t, % de un núcleo)
        self.notas_viejas = 0
        self.notas_total = 0
        self.clips = []
        self.anillo = collections.deque(maxlen=FPS * 4)
        self._clips_pendientes = []
        self._lock = threading.Lock()

    # --- hilos
    def _audio(self):
        from . import luces
        pico = luces.medidor_audio()
        mouse_antes = (False, False)
        ultima_pos = None
        while not self.parar.is_set():
            t = time.time()
            self.audio.append((t, pico()))
            iz, de, x, y = mouse()
            for boton, ahora, antes in (("izq", iz, mouse_antes[0]), ("der", de, mouse_antes[1])):
                if ahora and not antes:
                    with self._lock:
                        self.clics.append([t, x, y, boton, None, None])
            mouse_antes = (iz, de)
            if len(self.audio) % 5 == 0:  # reloj cada 50 ms
                d = leer_posicion()
                if d:
                    pista = tuple(d.get("pista") or ())
                    seg = d.get("segundos", 0.0) + ((t * 1000 - d.get("ancla", t * 1000)) / 1000 if d.get("suena") else 0)
                    self.reloj.append((t, bool(d.get("suena")), seg, pista))
                    clave = (d.get("ancla"), d.get("segundos"), d.get("suena"))
                    if clave != ultima_pos:
                        self.anclas.append((t, d.get("ancla"), d.get("segundos"), bool(d.get("suena")), pista))
                        ultima_pos = clave
            time.sleep(max(0.0, 0.01 - (time.time() - t)))

    def _video(self):
        import numpy as np
        from PIL import Image, ImageGrab
        cx, cy, r = DISCO[0] * ANCHO, DISCO[1] * ALTO, DISCO[2] * ALTO
        yy, xx = np.mgrid[0:ALTO, 0:ANCHO]
        dist = np.hypot(xx - cx, yy - cy)
        fuera = dist > r * 1.15
        # La ETIQUETA (portada) del centro: el vinilo es negro liso y al girar no cambia ningún pixel
        # (2026-12-19 dio 11 «disco trabado» falsos midiendo el aro).
        aro = dist < r * 0.3
        antes = None
        # Para las trabas se compara con el cuadro de hace ~0.6 s: con colores claros y el mármol lento, dos
        # cuadros seguidos casi no cambian aunque todo se mueva (2026-12-19: «pantalla trabada» falsa con Nirvana).
        historia = collections.deque(maxlen=12)
        while not self.parar.is_set():
            t = time.time()
            try:
                img = ImageGrab.grab()
            except OSError:
                time.sleep(0.5)
                continue
            clip = img.resize((CLIP_ANCHO, CLIP_ALTO), Image.BILINEAR)
            gris = np.asarray(clip.convert("L").resize((ANCHO, ALTO), Image.BILINEAR), dtype=np.int16)
            self.anillo.append((t, np.asarray(clip)))
            if antes is not None:
                d = np.abs(gris - antes)
                self.dif.append((t, float(d[fuera].mean())))
                self.dif_disco.append((t, float(d[aro].mean())))
                self._clics_respuesta(t, d)
            if len(historia) == historia.maxlen:
                lento = np.abs(gris - historia[0])
                self.lento.append((t, float(lento[fuera].mean())))
                self.lento_disco.append((t, float(lento[aro].mean())))
                self._vigilar_trabas(t, self.lento[-1][1], self.lento_disco[-1][1])
            historia.append(gris)
            antes = gris
            self._guardar_clips(t)
            time.sleep(max(0.0, 1 / FPS - (time.time() - t)))

    def _vigilar_trabas(self, t, d_pantalla, d_disco):
        """En vivo (2026-12-19: los clips pedidos desde el informe salían minutos después y enseñaban otra cosa):
        al cumplir 1 s quieto con música, el clip se pide AHÍ (lleva ~2.5 s antes y 1.5 s después)."""
        quietos = getattr(self, "_quietos", {})
        self._quietos = quietos
        for tipo, d in (("pantalla", d_pantalla), ("disco", d_disco)):
            if d < 0.25 and self._suena(t) and not self._tapado(t):
                inicio, avisado = quietos.get(tipo, (t, False))
                if not avisado and t - inicio >= 1.0:
                    self._pedir_clip(t, f"{tipo}_trabado_{datetime.fromtimestamp(inicio).strftime('%H%M%S')}")
                    avisado = True
                quietos[tipo] = (inicio, avisado)
            else:
                quietos.pop(tipo, None)

    def _clics_respuesta(self, t, d):
        """Un clic «responde» si cambia la pantalla a ≤ 200 px de él (en el primer 1.5 s)."""
        u = ctypes.windll.user32
        ancho, alto = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        with self._lock:
            for c in self.clics:
                if c[4] is not None or t <= c[0]:
                    continue
                if c[5] is None:
                    c[5] = clase_al_frente()[0]
                x, y = int(c[1] / ancho * ANCHO), int(c[2] / alto * ALTO)
                caja = d[max(0, y - 25):y + 25, max(0, x - 25):x + 25]
                if caja.size and float(caja.mean()) > 4.0:
                    c[4] = round(t - c[0], 3)
                elif t - c[0] > 1.5:
                    c[4] = -1
                    if self._en_escritorio(c[5]):
                        self._pedir_clip(c[0], f"clic_sin_respuesta_{len(self.clips)}")

    @staticmethod
    def _en_escritorio(clase):
        clase = clase or ""
        return clase in ("Progman", "WorkerW", "Shell_TrayWnd") or "norbanner" in clase.lower()

    def _pedir_clip(self, t, nombre):
        if len(self.clips) + len(self._clips_pendientes) < 12:
            self._clips_pendientes.append((t + 1.5, nombre))

    def _guardar_clips(self, t):
        listos = [p for p in self._clips_pendientes if p[0] <= t]
        for p in listos:
            self._clips_pendientes.remove(p)
            try:
                import imageio_ffmpeg
                ruta = self.carpeta / f"{p[1]}.mp4"
                w = imageio_ffmpeg.write_frames(str(ruta), (CLIP_ANCHO, CLIP_ALTO), fps=FPS, quality=7,
                                                macro_block_size=1)
                w.send(None)
                for _, cuadro in list(self.anillo):
                    w.send(cuadro.tobytes())
                w.close()
                self.clips.append(ruta.name)
            except Exception as e:  # noqa: BLE001 - sin clip la prueba sigue
                self.salud.append(f"no pude guardar el clip {p[1]}: {e}")

    def _lento(self):
        """LED, notas, log de Norbanner y procesos, cada 0.5 s."""
        try:
            import psutil
        except ImportError:
            psutil = None
        try:
            lineas_log = len(LOG.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            lineas_log = 0
        pids, proc, vivos = set(), None, {}
        k = 0
        while not self.parar.is_set():
            t = time.time()
            leds = leer_leds()
            if leds is not None:
                self.leds.append((t, leds))
            try:
                from . import letra_oido
                self.voz.update(ms / 1000 for ms, _ in letra_oido.leer_voz())
            except Exception:  # noqa: BLE001
                pass
            # Una ventana encima (p. ej. Apple Music) tapa el disco sin que Norbanner lo registre como «covered»:
            # 2026-12-19 dio «disco trabado» falso con la ventana de Apple Music abierta encima.
            try:
                self.frente.append((t, self._en_escritorio(clase_en_el_centro())))
            except OSError:
                pass
            try:
                ms = int(NOTAS.read_text(encoding="utf-8").split()[0])
                self.notas_total += 1
                if self._suena(t) and t * 1000 - ms > 1000:
                    self.notas_viejas += 1
            except (OSError, ValueError, IndexError):
                pass
            if k % 2 == 0:
                try:
                    todas = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
                    for l in todas[lineas_log:]:
                        if "covered by" in l:
                            self.tapado.append((t, True))
                        elif "shows again" in l:
                            self.tapado.append((t, False))
                        elif re.search(r"error|panic|fail|crash", l, re.I):
                            self.salud.append(f"log de Norbanner: {l.strip()}")
                    lineas_log = len(todas)
                except OSError:
                    pass
                if psutil:
                    nb = [p for p in psutil.process_iter(["name", "pid", "memory_info"])
                          if (p.info["name"] or "").lower() == "norbanner.exe"]
                    if not nb:
                        if not self.salud or "Norbanner no está abierto" not in self.salud[-1]:
                            self.salud.append(f"{self._hora(t)} Norbanner no está abierto")
                    else:
                        grande = max(nb, key=lambda p: p.info["memory_info"].rss if p.info["memory_info"] else 0)
                        if pids and grande.pid not in pids:
                            self.salud.append(f"{self._hora(t)} Norbanner se reinició (pid {grande.pid})")
                            self._pedir_clip(t, f"norbanner_reinicio_{len(self.clips)}")
                        pids.add(grande.pid)
                        if proc is None or proc.pid != grande.pid:
                            proc = grande
                            proc.cpu_percent(None)
                        else:
                            try:
                                self.cpu.append((t, proc.cpu_percent(None)))
                            except psutil.Error:
                                proc = None
                    for nombre in ("lively.exe", "applemusic.exe"):
                        vivo = any((p.info["name"] or "").lower() == nombre for p in psutil.process_iter(["name"]))
                        if vivos.get(nombre, True) and not vivo:
                            self.salud.append(f"{self._hora(t)} se cerró {nombre}")
                        vivos[nombre] = vivo
            k += 1
            time.sleep(max(0.0, 0.5 - (time.time() - t)))

    # --- consultas
    def _hora(self, t):
        return datetime.fromtimestamp(t).strftime("%H:%M:%S")

    def _suena(self, t):
        for m in reversed(self.reloj):
            if m[0] <= t:
                return m[1]
        return False

    def _tapado(self, t):
        estado = False
        for ti, v in self.tapado:
            if ti > t:
                break
            estado = v
        for ti, en_escritorio in reversed(self.frente):
            if ti <= t:
                return estado or not en_escritorio
        return estado

    # --- análisis
    def renglones_esperados(self):
        """Por canción: [(pista, [tiempos de pared de cada renglón que debió verse])]."""
        from .ediciones import letras
        canciones = collections.OrderedDict()
        for a in self.anclas:
            if a[4]:
                canciones.setdefault(a[4], []).append(a)
        saltos = [t for t, ti in eventos_reloj(self.reloj) if ti in ("salto", "arranca")]
        salida = []
        for pista, anclas in canciones.items():
            try:
                d = letras.asegurar(pista[0], pista[1] if len(pista) > 1 else "")
            except Exception:  # noqa: BLE001 - sin internet no hay letra que comparar
                d = None
            if not d or not d.get("lineas"):
                salida.append((pista, None))
                continue
            esperados = []
            for t_linea, texto, _ in d["lineas"]:
                if not texto.strip():
                    continue
                for a in anclas:  # el ancla vigente cuando tocaba ese renglón
                    if not a[3] or a[1] is None:
                        continue
                    w = a[1] / 1000 + (t_linea - a[2]) + 0.08
                    siguiente = next((b[0] for b in anclas if b[0] > a[0]), time.time())
                    if a[0] - 0.2 <= w <= siguiente and w < time.time() - 2 and \
                            not any(abs(w - s) < 2.5 for s in saltos) and not self._tapado(w):
                        esperados.append(w)
                        break
            salida.append((pista, esperados))
        return salida

    def informe(self, final=False):
        import statistics
        ahora = time.time()
        r = {"desde": self._hora(self.t0), "hasta": self._hora(ahora), "minutos": round((ahora - self.t0) / 60, 1),
             "carpeta": str(self.carpeta)}
        lineas = [f"Prueba del escritorio Música {r['desde']}–{r['hasta']} ({r['minutos']} min)."]
        audio = list(self.audio)
        sono = sum(1 for m in self.reloj if m[1]) * 0.05
        r["segundos_con_musica"] = round(sono)
        r["cuadros_por_s"] = round(len(self.dif) / max(1.0, ahora - self.t0), 1)
        lineas.append(f"Música sonando {sono / 60:.1f} min; video a {r['cuadros_por_s']} cuadros/s.")
        if sono < 5:
            lineas.append("⚠ Aún no suena nada en Apple Music: pon una canción para medir la letra, el disco y los LED.")
        # 1. reloj vs audio
        pares = emparejar(eventos_reloj(list(self.reloj)), eventos_audio(audio))
        r["reloj_vs_audio"] = pares
        if pares:
            med = statistics.median(p[1] for p in pares)
            lineas.append(f"Reloj vs audio: {len(pares)} pausas/arranques medidos; el reloj de Luna se entera "
                          f"{abs(med) * 1000:.0f} ms {'tarde' if med >= 0 else 'antes'} (mediana).")
            if abs(med) > 0.3:
                lineas.append("  ⚠ más de 300 ms: la letra arranca o se detiene fuera de tiempo al pausar/reanudar.")
        else:
            lineas.append("Reloj vs audio: aún sin pausas ni arranques de canción para medir (pausa/reanuda una vez).")
        # 2. letra vs reloj (video)
        cambios = picos(list(self.dif))
        r["letra"] = []
        for pista, esperados in self.renglones_esperados():
            nombre = " - ".join(pista[:2])
            if esperados is None:
                r["letra"].append({"cancion": nombre, "sin_letra": True})
                lineas.append(f"Letra «{nombre}»: no hay letra sincronizada en lrclib/NetEase para comparar.")
                continue
            res = desfase_letra(esperados, cambios)
            if not res:
                continue
            med, disp, vistos, total = res
            r["letra"].append({"cancion": nombre, "desfase_s": med, "dispersion_s": disp, "vistos": vistos,
                               "renglones": total})
            if med is None:
                lineas.append(f"Letra «{nombre}»: {total} renglones y NINGÚN cambio de pantalla cerca: la letra no "
                              f"salió (o no se movió) en su tiempo.")
            else:
                voz = contra_voz(cambios_vistos(esperados, cambios), sorted(self.voz))
                r["letra"][-1]["contra_voz"] = voz
                if voz:
                    vm, vn = voz
                    # Que Norbanner aprenda también lo que la PANTALLA va corrida (una vez por canción y prueba).
                    hechas = self.__dict__.setdefault("_pantalla_hecha", set())
                    if vn >= 8 and nombre not in hechas:
                        hechas.add(nombre)
                        try:
                            from . import letra_oido
                            nuevo = letra_oido.registrar_pantalla(round(-vm * 1000), vn)
                            r.setdefault("pantalla_aprendida_ms", nuevo)
                        except Exception as e:  # noqa: BLE001
                            self.salud.append(f"no pude enseñar el corrimiento de la pantalla: {e}")
                    sentido = "después" if vm > 0 else "antes"
                    aviso = " ⚠" if abs(vm) > 0.25 else ""
                    lineas.append(f"Letra «{nombre}»: sale {abs(vm) * 1000:.0f} ms {sentido} de la voz ({vn} renglones "
                                  f"contra lo que se oye); contra la letra descargada {med * 1000:+.0f} ms; "
                                  f"{vistos}/{total} renglones se vieron cambiar.{aviso}")
                else:
                    sentido = "atrasada" if med > 0 else "adelantada"
                    aviso = " ⚠" if abs(med) > 0.25 or vistos < total * 0.6 else ""
                    lineas.append(f"Letra «{nombre}»: {sentido} {abs(med) * 1000:.0f} ms (±{disp * 1000:.0f}) "
                                  f"contra la letra descargada; {vistos}/{total} renglones se vieron cambiar.{aviso}")
        # 3. trabas
        sonando = lambda t: self._suena(t) and not self._tapado(t)  # noqa: E731
        quieta = tramos_quietos(list(self.lento), sonando, umbral=0.25, min_s=1.0)
        disco = tramos_quietos(list(self.lento_disco), sonando, umbral=0.25, min_s=1.0)
        r["pantalla_trabada"] = [(self._hora(a), round(b - a, 1)) for a, b in quieta]
        r["disco_trabado"] = [(self._hora(a), round(b - a, 1)) for a, b in disco]
        for nombre, tramos in (("la pantalla", quieta), ("el disco", disco)):
            if tramos:
                peor = max(tramos, key=lambda x: x[1] - x[0])
                lineas.append(f"⚠ {nombre} se quedó quieto/a con música {len(tramos)} vez/veces (la peor: "
                              f"{peor[1] - peor[0]:.1f} s a las {self._hora(peor[0])}).")
            else:
                lineas.append(f"{nombre.capitalize()}: sin trabas mientras sonaba la música.")
        fps = [len([1 for t, d in self.dif if t0 <= t < t0 + 1 and d > 0.05]) for t0, _ in self.dif[::FPS]]
        if fps:
            r["cuadros_distintos_por_s"] = round(statistics.median(fps), 1)
        # 4. botones
        with self._lock:
            clics = [c[:] for c in self.clics if c[4] is not None and self._en_escritorio(c[5] or "")]
        r["clics"] = [{"hora": self._hora(c[0]), "x": c[1], "y": c[2], "boton": c[3], "respuesta_s": c[4]}
                      for c in clics]
        if clics:
            lentos = [c for c in clics if c[4] > 0.4]
            muertos = [c for c in clics if c[4] < 0]
            buenos = [c[4] for c in clics if 0 <= c[4] <= 0.4]
            texto = f"Botones: {len(clics)} clics en el escritorio"
            if buenos:
                texto += f", responden en {statistics.median(buenos) * 1000:.0f} ms (mediana)"
            lineas.append(texto + ".")
            for c in muertos[:5]:
                lineas.append(f"  ⚠ clic {c[3]} en ({c[1]}, {c[2]}) a las {self._hora(c[0])}: la pantalla no cambió.")
            for c in lentos[:5]:
                lineas.append(f"  ⚠ clic {c[3]} en ({c[1]}, {c[2]}) a las {self._hora(c[0])}: tardó {c[4]:.2f} s.")
        else:
            lineas.append("Botones: aún sin clics en el escritorio.")
        # 5. LED
        leds = list(self.leds)
        if not leds:
            lineas.append("⚠ LED: OpenRGB no respondió; no pude leer las luces.")
        else:
            fijas, apagadas, con_musica = 0, 0, 0
            for (t1, c1), (t2, c2) in zip(leds, leds[2:]):
                if not self._suena(t2):
                    continue
                con_musica += 1
                if c1 == c2:
                    fijas += 1
                if c2 and max(max(c) for c in c2) < 10:
                    apagadas += 1
            r["leds"] = {"muestras_con_musica": con_musica, "fijas": fijas, "apagadas": apagadas,
                         "cantidad": len(leds[-1][1])}
            if con_musica:
                if fijas / con_musica > 0.3:
                    lineas.append(f"⚠ LED: se quedaron fijas {fijas * 100 // con_musica} % del tiempo con música.")
                elif apagadas / con_musica > 0.1:
                    lineas.append(f"⚠ LED: apagadas {apagadas * 100 // con_musica} % del tiempo con música.")
                else:
                    lineas.append(f"LED: {len(leds[-1][1])} luces cambiando con la música.")
            else:
                lineas.append(f"LED: {len(leds[-1][1])} luces leídas; falta música para ver si la siguen.")
        try:
            from . import letra_oido
            lineas.append(letra_oido.resumen())
        except Exception:  # noqa: BLE001
            pass
        if self.notas_viejas:
            lineas.append(f"⚠ Notas (ondas/LED): {self.notas_viejas} lecturas viejas (>1 s) con música: el análisis "
                          f"de Norbanner se detuvo.")
        if self.cpu:
            r["cpu_norbanner"] = round(statistics.median(c for _, c in self.cpu), 1)
            lineas.append(f"Norbanner usa {r['cpu_norbanner']} % de un núcleo (mediana).")
        lineas += [f"⚠ {s}" for s in self.salud[-8:]]
        if self.clips:
            lineas.append(f"Clips de los problemas: {', '.join(self.clips)}")
        lineas.append(f"Carpeta: {self.carpeta}")
        r["texto"] = lineas
        (self.carpeta / "informe.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.carpeta / "informe.txt").write_text("\n".join(lineas), encoding="utf-8")
        return "\n".join(lineas)

    def correr(self, minutos, cada):
        hilos = [threading.Thread(target=f, daemon=True) for f in (self._audio, self._video, self._lento)]
        for h in hilos:
            h.start()
        parar = self.carpeta / "parar.txt"
        siguiente = time.time() + cada
        try:
            while time.time() - self.t0 < minutos * 60 and not parar.exists():
                time.sleep(1)
                if time.time() >= siguiente:
                    print(self.informe(), "\n" + "-" * 60, flush=True)
                    siguiente += cada
        finally:
            time.sleep(2)  # que terminen los clips pendientes
            self.parar.set()
            for h in hilos:
                h.join(timeout=3)
        return self.informe(final=True)


PEDIDO_RESULTADOS = re.compile(r"\b(resultados?|como (va|fue|salio)|informe)\b.*\b(m[uú]sica|letras?|disco)\b"
                               r"|\b(para|det[eé]n|termina)\w*\b.*\b(test|prueba)\b.*\bm[uú]sica\b", re.I)


def ultima_carpeta():
    carpetas = sorted(p for p in CARPETA.glob("*") if p.is_dir()) if CARPETA.is_dir() else []
    return carpetas[-1] if carpetas else None


def corriendo():
    try:
        import psutil
        return any("luna.prueba_musica" in " ".join(p.info["cmdline"] or [])
                   for p in psutil.process_iter(["cmdline"]))
    except Exception:  # noqa: BLE001
        return False


def resultados(parar=False):
    carpeta = ultima_carpeta()
    if parar and carpeta:
        (carpeta / "parar.txt").write_text("", encoding="utf-8")
        for _ in range(40):  # espera el informe final (si no, decía «sigue corriendo» al pararla)
            time.sleep(0.5)
            if not corriendo():
                break
    try:
        return (carpeta / "informe.txt").read_text(encoding="utf-8") + \
            ("\n(La prueba sigue corriendo.)" if corriendo() else "")
    except (OSError, TypeError):
        return "Todavía no hay resultados de la prueba de Música."


def atajo(peticion):
    """Solo con el cerebro apagado: texto de la respuesta, o None si no es un pedido de esta prueba."""
    if PEDIDO_RESULTADOS.search(peticion or ""):
        return resultados(parar=bool(re.search(r"\b(para|det[eé]n|termina)", peticion, re.I)))
    return empezar() if es_pedido(peticion) else None


def empezar():
    import subprocess
    import sys
    if corriendo():
        return "La prueba de Música ya está corriendo. Pide «resultados del test de música» cuando quieras."
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), "-m", "luna.prueba_musica",
                      "--minutos", "90", "--cada", "60"], cwd=rutas.SISTEMA,
                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    return ("Empecé la prueba del escritorio Música (video + audio, solo lee, hasta 90 min). Usa el escritorio como "
            "siempre: pon canciones, pausa, cambia, da clics. Yo mido el desfase de la letra, si el disco o la "
            "pantalla se traban, si los botones responden y si los LED siguen la música. Pide «resultados del test "
            "de música» cuando quieras, o «para el test de música».")


def correr(minutos=60, cada=120):
    carpeta = CARPETA / datetime.now().strftime("%Y-%m-%d_%H%M")
    carpeta.mkdir(parents=True, exist_ok=True)
    print(f"Prueba del escritorio Música: usa el escritorio como siempre (pon canciones, pausa, cambia, da clics). "
          f"Para terminar: crea {carpeta / 'parar.txt'} o espera {minutos} min.", flush=True)
    return Prueba(carpeta).correr(minutos, cada)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--minutos", type=float, default=60)
    ap.add_argument("--cada", type=float, default=120)
    a = ap.parse_args()
    print(correr(a.minutos, a.cada))


if __name__ == "__main__":
    main()
