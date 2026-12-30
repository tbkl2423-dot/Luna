"""OBS en vivo por obs-websocket (2026-12-20, usuario: "luna debe ser capaz de configurar obs mientras estoy en stream").

- obs-websocket viene con OBS 28+. Luna lee el puerto y la contraseña de su config local
  (%APPDATA%/obs-studio/plugin_config/obs-websocket/config.json) y habla solo con 127.0.0.1.
- Cliente propio con la librería estándar (sin dependencias nuevas): protocolo v5, JSON en frames de texto.
- Lo que cambia en vivo: escena al aire, silencio y volumen de los audios, mostrar u ocultar fuentes de una escena.
  Todo se puede deshacer (herramienta obs_vivo) y queda en la bitácora. Lo que OBS no deja cambiar en vivo
  (codificador, bitrate, resolución) sigue en obs.configurar, con OBS sin transmitir.
- Los pedidos comunes los entiende el código (interpretar): el 9B no se carga en la VRAM a media transmisión.
- El servidor se activa solo con OBS cerrado (OBS reescribe su config al salir): activar_si_pendiente lo hace
  desde la vigía en cuanto OBS se cierra.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import struct
import unicodedata
from pathlib import Path

CONFIG = Path(os.environ.get("APPDATA", "")) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"
AUDIO = ("wasapi_input_capture", "wasapi_output_capture", "wasapi_process_output_capture", "dshow_input",
         "ffmpeg_source", "coreaudio_input_capture", "pulse_input_capture")
SALIDAS = ("wasapi_output_capture", "wasapi_process_output_capture")
CAPTURAS = ("game_capture", "window_capture")
VERBOS = re.compile(r"\b(?:cambia|pon|pasa|silencia|mutea|desmutea|quita|activa|desactiva|sube|baja|muestra|oculta"
                    r"|esconde|arregl|corrig|repar)\w*", re.I)
ALIAS = {"micro": "microfono", "mic": "microfono", "microfono": "microfono", "desktop": "escritorio"}


class NoDisponible(Exception):
    """obs-websocket apagado, OBS cerrado o sin acceso: el texto dice qué hacer."""


# ------------------------------------------------------------------ cliente WebSocket mínimo
class Cliente:
    def __init__(self, puerto, contrasena, tiempo=5):
        self.s = socket.create_connection(("127.0.0.1", puerto), timeout=tiempo)
        clave = base64.b64encode(secrets.token_bytes(16)).decode()
        self.s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n"
                        "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
        cabecera = b""
        while b"\r\n\r\n" not in cabecera:
            parte = self.s.recv(1024)
            if not parte:
                raise NoDisponible("OBS cerró la conexión al saludar.")
            cabecera += parte
        cabecera, self.resto = cabecera.split(b"\r\n\r\n", 1)
        if b" 101 " not in cabecera.split(b"\r\n", 1)[0]:
            raise NoDisponible("OBS no aceptó la conexión WebSocket.")
        hola = self._leer()
        auth = (hola.get("d") or {}).get("authentication")
        identificar = {"rpcVersion": 1, "eventSubscriptions": 0}
        if auth:
            if not contrasena:
                raise NoDisponible("obs-websocket pide contraseña y no la encontré en su config.")
            secreto = base64.b64encode(hashlib.sha256((contrasena + auth["salt"]).encode()).digest()).decode()
            identificar["authentication"] = base64.b64encode(
                hashlib.sha256((secreto + auth["challenge"]).encode()).digest()).decode()
        self._enviar({"op": 1, "d": identificar})
        listo = self._leer()
        if listo.get("op") != 2:
            raise NoDisponible("OBS rechazó la contraseña de obs-websocket.")
        self.n = 0

    # frames
    def _recv(self, n):
        datos = self.resto[:n]
        self.resto = self.resto[n:]
        while len(datos) < n:
            parte = self.s.recv(max(4096, n - len(datos)))
            if not parte:
                raise NoDisponible("OBS cerró la conexión.")
            datos += parte
        if len(datos) > n:
            self.resto, datos = datos[n:] + self.resto, datos[:n]
        return datos

    def _enviar_frame(self, opcode, datos):
        mascara = secrets.token_bytes(4)
        largo = len(datos)
        cab = bytes([0x80 | opcode])
        if largo < 126:
            cab += bytes([0x80 | largo])
        elif largo < 65536:
            cab += bytes([0x80 | 126]) + struct.pack(">H", largo)
        else:
            cab += bytes([0x80 | 127]) + struct.pack(">Q", largo)
        self.s.sendall(cab + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(datos)))

    def _enviar(self, mensaje):
        self._enviar_frame(0x1, json.dumps(mensaje).encode())

    def _leer(self):
        mensaje = b""
        while True:
            b1, b2 = self._recv(2)
            opcode, largo = b1 & 0x0F, b2 & 0x7F
            if largo == 126:
                largo = struct.unpack(">H", self._recv(2))[0]
            elif largo == 127:
                largo = struct.unpack(">Q", self._recv(8))[0]
            mascara = self._recv(4) if b2 & 0x80 else None
            datos = self._recv(largo)
            if mascara:
                datos = bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))
            if opcode == 0x9:
                self._enviar_frame(0xA, datos)
                continue
            if opcode == 0x8:
                raise NoDisponible("OBS cerró la conexión.")
            if opcode in (0x1, 0x0):
                mensaje += datos
                if b1 & 0x80:
                    return json.loads(mensaje.decode("utf-8"))

    def pedir(self, tipo, datos=None):
        self.n += 1
        ident = str(self.n)
        self._enviar({"op": 6, "d": {"requestType": tipo, "requestId": ident, "requestData": datos or {}}})
        while True:
            r = self._leer()
            if r.get("op") == 7 and r["d"].get("requestId") == ident:
                estado = r["d"].get("requestStatus") or {}
                if not estado.get("result"):
                    raise RuntimeError(f"OBS no aceptó {tipo}: {estado.get('comment') or estado.get('code')}")
                return r["d"].get("responseData") or {}

    def cerrar(self):
        try:
            self._enviar_frame(0x8, b"")
            self.s.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.cerrar()


def _config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _obs_abierto():
    import psutil

    return any((p.info["name"] or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"]))


def conectar():
    c = _config()
    if not _obs_abierto():
        raise NoDisponible("OBS no está abierto.")
    if not c.get("server_enabled"):
        raise NoDisponible("El servidor WebSocket de OBS está apagado.")
    try:
        return Cliente(int(c.get("server_port") or 4455), c.get("server_password") if c.get("auth_required", True)
                       else "")
    except OSError as error:
        raise NoDisponible(f"No pude conectar con obs-websocket ({error}).") from error


def disponible():
    try:
        conectar().cerrar()
        return True
    except NoDisponible:
        return False


# ------------------------------------------------------------------ servidor: activarlo con OBS cerrado
def _pendiente(cfg):
    from . import sensores
    return sensores.carpeta(cfg) / "obs_websocket_pendiente"


def pedir_activacion(cfg):
    try:
        _pendiente(cfg).touch()
    except (OSError, KeyError, TypeError):
        pass


def activar_servidor():
    """Enciende obs-websocket en su config (con contraseña). Solo con OBS cerrado. True si quedó encendido."""
    if _obs_abierto():
        return False
    c = _config()
    if c.get("server_enabled") and c.get("server_password"):
        return True
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    if CONFIG.exists():
        shutil.copy2(CONFIG, CONFIG.with_name("config.json.antes-luna"))
    c.update(server_enabled=True, auth_required=True, first_load=False,
             server_port=int(c.get("server_port") or 4455),
             server_password=c.get("server_password") or secrets.token_urlsafe(16))
    c.setdefault("alerts_enabled", False)
    CONFIG.write_text(json.dumps(c, indent=4), encoding="utf-8")
    return True


def activar_si_pendiente(cfg, log=print):
    """Desde la vigía: si alguien pidió OBS en vivo con el servidor apagado, lo enciende al cerrarse OBS."""
    ruta = _pendiente(cfg)
    if not ruta.exists() or _obs_abierto():
        return
    try:
        if activar_servidor():
            ruta.unlink(missing_ok=True)
            from .herramientas.sistema import bitacora
            bitacora("obs_websocket", "aplicado", {"server_enabled": True}, None,
                     "Servidor WebSocket de OBS encendido para cambiar OBS en vivo.", origen="obs")
            log("OBS: encendí obs-websocket (con contraseña) para poder ajustar OBS en vivo.")
    except OSError as error:
        log(f"OBS: no pude encender obs-websocket ({error}).")


def como_activar():
    return ("Para que pueda cambiar OBS en vivo necesito su servidor WebSocket. Ahora está apagado y OBS no deja "
            "encenderlo desde fuera mientras está abierto. Dos opciones:\n"
            "- Ahora: en OBS, Herramientas → Ajustes del servidor WebSocket → marca «Habilitar servidor WebSocket» "
            "(deja la contraseña como está) → Aceptar.\n"
            "- O nada: cuando cierres OBS lo enciendo yo, y desde la próxima vez ya lo ajusto en vivo.")


# ------------------------------------------------------------------ estado y cambios
def _reparar_sin_escena(cliente, escenas):
    """OBS sin escena al aire. Causa vista 2026-12-21: una fuente con el mismo nombre que una escena (la captura
    «Juego» y la escena «Juego»): OBS busca la escena por nombre, encuentra la captura y se queda sin escena.
    Renombra esas fuentes (por UUID, el nombre es ambiguo) y pone al aire la escena afectada."""
    nombres = [s.get("sceneName") for s in escenas if s.get("sceneName")]
    if not nombres:
        raise NoDisponible("OBS no tiene ninguna escena.")
    usados = set(nombres)
    entradas = cliente.pedir("GetInputList").get("inputs", [])
    usados |= {i.get("inputName") for i in entradas}
    hecho, chocaba = [], None
    for i in entradas:
        nombre = i.get("inputName")
        if nombre in nombres and i.get("inputUuid"):
            nuevo, n = f"Captura de {nombre.lower()}", 2
            while nuevo in usados:
                nuevo, n = f"Captura de {nombre.lower()} {n}", n + 1
            cliente.pedir("SetInputName", {"inputUuid": i["inputUuid"], "newInputName": nuevo})
            usados.add(nuevo)
            hecho.append(f"fuente «{nombre}» → «{nuevo}» (chocaba con la escena del mismo nombre)")
            chocaba = chocaba or nombre
    if not hecho:
        raise NoDisponible("OBS no tiene escena al aire: elige una escena en OBS y vuelve a pedírmelo.")
    destino = chocaba
    uuid_escena = next((s.get("sceneUuid") for s in escenas if s.get("sceneName") == destino), None)
    cliente.pedir("SetCurrentProgramScene", {"sceneUuid": uuid_escena} if uuid_escena else {"sceneName": destino})
    hecho.append(f"escena al aire: {destino}")
    try:
        from .herramientas.sistema import bitacora
        bitacora("obs_vivo", "aplicado", {"reparacion": hecho}, None,
                 "OBS estaba sin escena al aire por nombres repetidos: " + "; ".join(hecho) + ".", origen="obs")
    except Exception:  # noqa: BLE001  la bitácora no debe impedir la reparación
        pass
    return destino


def estado(cliente=None):
    propio = cliente is None
    cliente = cliente or conectar()
    try:
        # 2026-12-21: NO usar GetCurrentProgramScene: con OBS sin escena al aire tumba OBS entero (crash en
        # obs-websocket 5.7.6). GetSceneList trae la escena al aire (o None) sin ese riesgo.
        lista = cliente.pedir("GetSceneList")
        escena = lista.get("currentProgramSceneName")
        if not escena:
            escena = _reparar_sin_escena(cliente, lista.get("scenes", []))
        escenas = {}
        for s in lista.get("scenes", []):
            nombre = s.get("sceneName")
            items = cliente.pedir("GetSceneItemList", {"sceneName": nombre}).get("sceneItems", [])
            escenas[nombre] = [{"nombre": i.get("sourceName"), "id": i.get("sceneItemId"),
                                "visible": bool(i.get("sceneItemEnabled")), "tipo": i.get("inputKind")} for i in items]
        audio = {}
        for i in cliente.pedir("GetInputList").get("inputs", []):
            nombre, tipo = i.get("inputName"), i.get("inputKind") or ""
            if not (tipo.startswith(AUDIO) or tipo in CAPTURAS):
                continue
            try:
                silencio = cliente.pedir("GetInputMute", {"inputName": nombre}).get("inputMuted")
                volumen = cliente.pedir("GetInputVolume", {"inputName": nombre}).get("inputVolumeDb")
            except RuntimeError:
                continue  # sin audio (p. ej. una captura sin «capturar audio»)
            entrada = {"tipo": tipo, "silenciada": bool(silencio), "volumen_db": round(volumen, 1)}
            if tipo == "game_capture":
                ajustes = cliente.pedir("GetInputSettings", {"inputName": nombre}).get("inputSettings") or {}
                entrada["captura_audio"] = bool(ajustes.get("capture_audio"))
            audio[nombre] = entrada
        try:
            directo = bool(cliente.pedir("GetStreamStatus").get("outputActive"))
        except RuntimeError:
            directo = None
        return {"escena": escena, "escenas": escenas, "audio": audio, "en_directo": directo}
    finally:
        if propio:
            cliente.cerrar()


def resumen(e):
    audio = ", ".join(f"{n} ({'silenciado' if a['silenciada'] else 'activo'}, {a['volumen_db']} dB)"
                      for n, a in e["audio"].items())
    fuentes = ", ".join(f"{i['nombre']} ({'visible' if i['visible'] else 'oculta'})"
                        for i in e["escenas"].get(e["escena"], []))
    return (f"OBS {'al aire' if e.get('en_directo') else 'abierto'}. Escena al aire: {e['escena']}. "
            f"Escenas: {', '.join(e['escenas'])}. Fuentes de la escena al aire: {fuentes or 'ninguna'}. "
            f"Audios: {audio or 'ninguno'}.")


def validar(args, e):
    """None si los cambios valen contra el OBS de AHORA; si no, el motivo con los nombres válidos."""
    if not isinstance(args, dict) or not args or set(args) - {"escena", "audio", "fuentes"}:
        return 'obs_vivo lleva al menos uno de: {"escena": "...", "audio": {...}, "fuentes": {...}}.'
    escena = args.get("escena")
    if escena is not None and escena not in e["escenas"]:
        return f"La escena «{escena}» no existe. Escenas: {', '.join(e['escenas'])}."
    for nombre, cambio in (args.get("audio") or {}).items():
        if nombre not in e["audio"]:
            return f"El audio «{nombre}» no existe. Audios: {', '.join(e['audio'])}."
        if not isinstance(cambio, dict) or not cambio or set(cambio) - {"silenciar", "volumen_db"}:
            return 'Cada audio lleva {"silenciar": true|false} y/o {"volumen_db": número}.'
        if "silenciar" in cambio and not isinstance(cambio["silenciar"], bool):
            return "silenciar va en true o false."
        v = cambio.get("volumen_db")
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not -60 <= v <= 20):
            return "volumen_db va de -60 a 20."
    destino = escena or e["escena"]
    nombres = {i["nombre"] for i in e["escenas"].get(destino, [])}
    for nombre, visible in (args.get("fuentes") or {}).items():
        if nombre not in nombres:
            return f"«{nombre}» no está en la escena {destino}. Fuentes: {', '.join(sorted(nombres))}."
        if not isinstance(visible, bool):
            return "Cada fuente va en true (mostrar) o false (ocultar)."
    return None


def aplicar(args):
    """(texto, previo para deshacer). Valida contra el OBS de este momento antes de tocar nada."""
    with conectar() as c:
        e = estado(c)
        error = validar(args, e)
        if error:
            raise ValueError(error)
        previo, hecho = {}, []
        if args.get("escena") and args["escena"] != e["escena"]:
            c.pedir("SetCurrentProgramScene", {"sceneName": args["escena"]})
            previo["escena"] = e["escena"]
            hecho.append(f"escena al aire: {e['escena']} → {args['escena']}")
        for nombre, cambio in (args.get("audio") or {}).items():
            antes = e["audio"][nombre]
            previo.setdefault("audio", {})[nombre] = {"silenciar": antes["silenciada"],
                                                      "volumen_db": antes["volumen_db"]}
            if "silenciar" in cambio and cambio["silenciar"] != antes["silenciada"]:
                c.pedir("SetInputMute", {"inputName": nombre, "inputMuted": cambio["silenciar"]})
                hecho.append(f"{nombre}: {'silenciado' if cambio['silenciar'] else 'activado'}")
            if cambio.get("volumen_db") is not None:
                c.pedir("SetInputVolume", {"inputName": nombre, "inputVolumeDb": float(cambio["volumen_db"])})
                hecho.append(f"{nombre}: {antes['volumen_db']} → {cambio['volumen_db']} dB")
        destino = args.get("escena") or e["escena"]
        for nombre, visible in (args.get("fuentes") or {}).items():
            item = next(i for i in e["escenas"][destino] if i["nombre"] == nombre)
            if item["visible"] != visible:
                c.pedir("SetSceneItemEnabled", {"sceneName": destino, "sceneItemId": item["id"],
                                                "sceneItemEnabled": visible})
                previo.setdefault("fuentes", {"escena": destino})[nombre] = item["visible"]
                hecho.append(f"{nombre} en {destino}: {'visible' if visible else 'oculta'}")
    return ("OBS en vivo: " + "; ".join(hecho) + "." if hecho else "OBS ya estaba así: no cambié nada."), previo


def deshacer(previo):
    if not previo:
        return "No había nada que deshacer en OBS."
    args = {k: v for k, v in previo.items() if k in ("escena", "audio")}
    fuentes = dict(previo.get("fuentes") or {})
    escena_fuentes = fuentes.pop("escena", None)
    texto, _ = aplicar(args) if args else ("", None)
    if fuentes:
        with conectar() as c:
            e = estado(c)
            for nombre, visible in fuentes.items():
                item = next((i for i in e["escenas"].get(escena_fuentes, []) if i["nombre"] == nombre), None)
                if item:
                    c.pedir("SetSceneItemEnabled", {"sceneName": escena_fuentes, "sceneItemId": item["id"],
                                                    "sceneItemEnabled": visible})
    return "OBS volvió a como estaba." + (f" ({texto})" if texto else "")


# ------------------------------------------------------------------ registros del directo (2026-12-20)
# Usuario: "luna ya tiene registros del stream así que los cambios se deben basar en esos registros y vigías".
def _inicio_directo():
    """datetime en que empezó el directo actual, leído del log de OBS (None si no hay)."""
    from datetime import datetime

    from . import obs, prueba_stream
    try:
        log = max((obs.OBS / "logs").glob("*.txt"), key=lambda f: f.stat().st_mtime)
        r = prueba_stream.resultados_obs(log.read_text(encoding="utf-8", errors="replace"))
        if not r or r["fin"]:
            return None
        inicio = datetime.combine(datetime.strptime(log.name[:10], "%Y-%m-%d").date(),
                                  datetime.strptime(r["inicio"], "%H:%M:%S").time())
        return inicio if inicio <= datetime.now() else None
    except (OSError, ValueError):
        return None


def _monitor_desde(inicio):
    """Líneas «Stream: ...» del test continuo desde el inicio del directo: [(datetime, texto)]."""
    from datetime import datetime

    from . import monitoreo_juegos
    lineas = []
    try:
        texto = monitoreo_juegos._registro().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return lineas
    for linea in texto.splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+(Stream: .*|Juego detectado: .*)", linea)
        if m:
            fecha = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S")
            if not inicio or fecha >= inicio:
                lineas.append((fecha, m[2]))
    return lineas


def registros(cfg, cliente=None):
    """Lo que Luna anotó y midió durante ESTE directo: test continuo, log y telemetría de OBS, sensor de red y
    muestras de la vigía. Solo lee."""
    import statistics
    from datetime import datetime

    from . import obs, red_router, vigia
    inicio = _inicio_directo()
    r = {"inicio": inicio, "minutos": round((datetime.now() - inicio).total_seconds() / 60) if inicio else None,
         "monitor": _monitor_desde(inicio)}
    if cliente:
        try:
            s = cliente.pedir("GetStreamStatus")
            g = cliente.pedir("GetStats")
            total = s.get("outputTotalFrames") or 0
            r["red_perdidos_pct"] = round(100 * (s.get("outputSkippedFrames") or 0) / total, 2) if total else None
            render = g.get("renderTotalFrames") or 0
            r["render_pct"] = round(100 * (g.get("renderSkippedFrames") or 0) / render, 2) if render else None
            salida = g.get("outputTotalFrames") or 0
            r["codificacion_pct"] = round(100 * (g.get("outputSkippedFrames") or 0) / salida, 2) if salida else None
            r["congestion"] = s.get("outputCongestion")
        except RuntimeError:
            pass
    try:
        r["avisos_red_obs"] = obs.auditar_directo(medir_red=False, cfg=cfg).get("avisos_red_obs")
    except Exception:  # noqa: BLE001 - sin log de OBS siguen los demás registros
        pass
    segundos = (datetime.now() - inicio).total_seconds() if inicio else 600
    r["red"] = red_router.resumen_reciente(cfg, max(300, segundos))
    try:
        desde = (inicio or datetime.now()).isoformat()
        with vigia._db(cfg) as con:
            filas = con.execute("SELECT cpu_pct, gpu_temp_c, gpu_uso_pct FROM muestras WHERE fecha >= ?",
                                (desde,)).fetchall()
        if filas:
            cpu = [f[0] for f in filas if f[0] is not None]
            r["equipo"] = {"muestras": len(filas), "cpu_prom": round(statistics.mean(cpu)) if cpu else None,
                           "gpu_temp_max": max((f[1] for f in filas if f[1] is not None), default=None),
                           "gpu_uso_max": max((f[2] for f in filas if f[2] is not None), default=None)}
    except Exception:  # noqa: BLE001 - sin la base de la vigía siguen los demás registros
        pass
    return r


def _primera(monitor, patron):
    """Hora de la primera muestra del test continuo que dice `patron`, si la última también lo dice."""
    stream = [(f, t) for f, t in monitor if t.startswith("Stream:")]
    if not stream or not re.search(patron, stream[-1][1]):
        return None
    for fecha, texto in reversed(stream):
        if not re.search(patron, texto):
            break
        primera = fecha
    return primera


# ------------------------------------------------------------------ propuestas sin IA
def _tiene_captura(e, escena):
    return any(i["visible"] and i["tipo"] in CAPTURAS for i in e["escenas"].get(escena, []))


def propuesta(e, juego_abierto, regs=None):
    """Cambios en vivo basados en los registros del directo + el estado de OBS de ahora.
    Devuelve (args para obs_vivo, motivos, para_despues). para_despues = lo que OBS no deja cambiar en vivo."""
    regs = regs or {}
    monitor = regs.get("monitor") or []
    args, motivos, despues = {}, [], []
    if juego_abierto and not _tiene_captura(e, e["escena"]):
        candidatas = [s for s in e["escenas"] if _tiene_captura(e, s)]
        candidatas.sort(key=lambda s: "jueg" not in _normal(s))
        if candidatas:
            args["escena"] = candidatas[0]
            desde = _primera(monitor, rf"escena «{re.escape(e['escena'])}»")
            base = (f"el test continuo la registra al aire desde las {desde:%H:%M}" if desde
                    else "la vigía ve el juego abierto")
            motivos.append(f"la escena al aire «{e['escena']}» no muestra el juego ({juego_abierto}); {base}: "
                           f"paso a «{candidatas[0]}»")
    destino = args.get("escena") or e["escena"]
    en_escena = {i["nombre"] for i in e["escenas"].get(destino, []) if i["visible"]}
    salidas = [n for n, a in e["audio"].items() if n in en_escena and a["tipo"] in SALIDAS]
    juego_con_audio = any(a.get("captura_audio") and not a["silenciada"] for n, a in e["audio"].items()
                          if n in en_escena and a["tipo"] == "game_capture")
    if salidas and not juego_con_audio and all(e["audio"][n]["silenciada"] for n in salidas):
        # Todo el audio del PC está apagado: se oye solo el micrófono. Con el general basta (sin duplicar).
        generales = [n for n in salidas if e["audio"][n]["tipo"] == "wasapi_output_capture"] or salidas
        args["audio"] = {n: {"silenciar": False} for n in generales}
        desde = _primera(monitor, rf"audio «{re.escape(generales[0])}» silenciado")
        motivos.append("todo el audio del PC está silenciado y en el directo solo se oye el micrófono"
                       + (f" (así en el test continuo desde las {desde:%H:%M})" if desde else "")
                       + ": activo " + ", ".join(f"«{n}»" for n in generales))
    # Lo que OBS no deja cambiar en vivo: queda dicho con los números de los registros.
    red = regs.get("red") or {}
    if (regs.get("red_perdidos_pct") or 0) > 1 or (regs.get("congestion") or 0) > 0.3:
        despues.append(f"Por red se perdió el {regs.get('red_perdidos_pct')} % de los cuadros (internet: "
                       f"{red.get('ms')} ms de mediana, pico {red.get('pico_ms')} ms): para el próximo directo "
                       "conviene bajar el bitrate («configura obs» al terminar).")
    if (regs.get("codificacion_pct") or 0) > 1:
        despues.append(f"La codificación saltó el {regs['codificacion_pct']} % de los cuadros: para el próximo "
                       "directo conviene un preset de NVENC más ligero («configura obs» al terminar).")
    if (regs.get("render_pct") or 0) > 1:
        eq = regs.get("equipo") or {}
        despues.append(f"El render se atrasó en el {regs['render_pct']} % de los cuadros (GPU hasta "
                       f"{eq.get('gpu_uso_max')} % de uso): limita los FPS del juego para dejarle aire a OBS.")
    return args, motivos, despues


def texto_registros(regs):
    eq, red = regs.get("equipo") or {}, regs.get("red") or {}
    partes = [f"directo de {regs['minutos']} min" if regs.get("minutos") is not None else "directo sin hora de inicio"]
    if regs.get("red_perdidos_pct") is not None:
        partes.append(f"cuadros perdidos: red {regs['red_perdidos_pct']} %, render {regs.get('render_pct')} %, "
                      f"codificación {regs.get('codificacion_pct')} %")
    if red:
        partes.append(f"internet {red['ms']} ms de mediana en {red['muestras']} muestras (pico {red['pico_ms']} ms)")
    if eq:
        partes.append(f"vigía: {eq['muestras']} muestras, CPU {eq['cpu_prom']} % de promedio, GPU hasta "
                      f"{eq['gpu_temp_max']} °C")
    partes.append(f"test continuo: {sum(t.startswith('Stream:') for _, t in regs.get('monitor') or [])} "
                  "cambios anotados del stream")
    return "Registros que usé: " + "; ".join(partes) + "."


def _normal(texto):
    texto = unicodedata.normalize("NFD", texto or "").casefold()
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def _buscar(nombres, texto):
    """El nombre de OBS que aparece en el pedido (el más largo), con alias (micro → Micrófono)."""
    t = _normal(texto)
    for corto, largo in ALIAS.items():
        t = re.sub(rf"\b{corto}\b", largo, t)
    hallados = [n for n in nombres if re.search(rf"\b{re.escape(_normal(n).split(' (')[0])}\b", t)]
    return max(hallados, key=len) if hallados else None


def interpretar(peticion, e):
    """Pedidos comunes de OBS en vivo → args de obs_vivo, sin IA. None si no lo entendí (lo intenta el 9B)."""
    t = _normal(peticion)
    if re.search(r"\bescena\b", t) and re.search(r"\b(cambia|pon|pasa|usa)\w*", t):
        resto = re.split(r"\bescena\b", t, maxsplit=1)[1]
        nombre = _buscar(e["escenas"], resto) or _buscar(e["escenas"], t)
        return {"escena": nombre} if nombre else None
    fuente_vis = re.search(r"\b(muestra|oculta|esconde)\w*", t)
    escena_items = {i["nombre"] for i in e["escenas"].get(e["escena"], [])}
    if fuente_vis:
        nombre = _buscar(escena_items, t)
        return {"fuentes": {nombre: fuente_vis[1] == "muestra"}} if nombre else None
    nombre = _buscar(e["audio"], t)
    if not nombre:
        return None
    if re.search(r"\b(quita\w* (el )?(silencio|mute)|desmutea|activa|enciende|prende)\w*", t):
        return {"audio": {nombre: {"silenciar": False}}}
    if re.search(r"\b(silencia|mutea|apaga|desactiva)\w*", t):
        return {"audio": {nombre: {"silenciar": True}}}
    a = re.search(r"\ba\s*(-?\d+(?:[.,]\d+)?)\s*d[bB]?\b", peticion)
    paso = re.search(r"(\d+(?:[.,]\d+)?)\s*d[bB]\b", peticion)
    actual = e["audio"][nombre]["volumen_db"]
    if re.search(r"\bsube\w*", t):
        valor = float(a[1].replace(",", ".")) if a else actual + (float(paso[1].replace(",", ".")) if paso else 3)
    elif re.search(r"\bbaja\w*", t):
        valor = float(a[1].replace(",", ".")) if a else actual - (float(paso[1].replace(",", ".")) if paso else 3)
    else:
        return None
    return {"audio": {nombre: {"volumen_db": round(max(-60.0, min(20.0, valor)), 1)}}}


def pedido(peticion):
    return bool(re.search(r"\bobs\b", peticion, re.I) and VERBOS.search(peticion))


def arreglar(cfg, confirmar):
    """Arregla OBS en vivo según los registros del directo. None = OBS está cerrado."""
    return _en_vivo(None, cfg, confirmar)


def atender(peticion, cfg, confirmar):
    """Solo con el cerebro apagado (cadena.respuesta_directa): texto de respuesta, o None si no es un pedido de OBS en vivo."""
    return _en_vivo(None if re.search(r"arregl|corrig|repar|optimi|mejor", peticion, re.I) else peticion, cfg, confirmar)


def _en_vivo(peticion, cfg, confirmar):
    """peticion = None: arreglar lo que digan los registros."""
    from . import herramientas, vigia
    from .herramientas import sistema

    arreglar = peticion is None
    try:
        with conectar() as c:
            e = estado(c)
            regs = registros(cfg, c) if arreglar else {}
    except NoDisponible as error:
        if not _obs_abierto():
            return None  # con OBS cerrado lo atiende obs.configurar (perfiles)
        pedir_activacion(cfg)
        return f"{error}\n{como_activar()}"
    despues = []
    if arreglar:
        juego = vigia.detectar_juego(cfg) if cfg.get("vigia") else None
        args, motivos, despues = propuesta(e, juego, regs)
        base = texto_registros(regs)
        extra = ("\n\nPara el próximo directo (OBS no deja cambiarlo en vivo):\n" + "\n".join(f"- {d}" for d in despues)
                 if despues else "")
        if not args:
            return f"Revisé el directo con los registros y no hay nada que arreglar en vivo.\n{base}{extra}"
        explicacion = "Voy a arreglar OBS en vivo según los registros del directo: " + "; ".join(motivos) + "."
        print(f"  [obs] {base}")
    else:
        args = interpretar(peticion, e)
        if not args:
            return None
        explicacion = "Voy a cambiar OBS en vivo como pediste."
    error = validar(args, e)
    if error:
        return f"No lo hice: {error}"
    h = herramientas.HERRAMIENTAS["obs_vivo"]
    print("\nPlan: " + explicacion)
    print(f"\n[1/1] obs_vivo: {h['descripcion']}")
    print(f"  Argumentos: {json.dumps(args, ensure_ascii=False)}")
    print(f"  Cómo revertir: {h['revertir']}")
    nota = ("\n\nPara el próximo directo (OBS no deja cambiarlo en vivo):\n" + "\n".join(f"- {d}" for d in despues)
            if despues else "")
    if not confirmar():
        sistema.bitacora("obs_vivo", "cancelado", args, origen="obs")
        return "No cambié nada en OBS." + nota
    return herramientas.ejecutar(cfg, {}, {"herramienta": "obs_vivo", "args": args}, "obs") + nota
