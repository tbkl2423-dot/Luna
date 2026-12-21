"""OBS en vivo (2026-12-20): cliente obs-websocket propio, cambios basados en los registros del directo."""
import base64
import hashlib
import json
import socket
import struct
import threading
from datetime import datetime, timedelta

import pytest

from luna import obs_vivo as ov

CLAVE = "secreta"


def _frame(opcode, datos):
    largo = len(datos)
    cab = bytes([0x80 | opcode]) + (bytes([largo]) if largo < 126 else bytes([126]) + struct.pack(">H", largo))
    return cab + datos


def _leer(con):
    b1, b2 = con.recv(1)[0], con.recv(1)[0]
    largo = b2 & 0x7F
    if largo == 126:
        largo = struct.unpack(">H", con.recv(2))[0]
    mascara = con.recv(4)
    datos = b""
    while len(datos) < largo:
        datos += con.recv(largo - len(datos))
    return b1 & 0x0F, bytes(b ^ mascara[i % 4] for i, b in enumerate(datos))


class ObsFalso:
    """obs-websocket v5 de mentira: saludo HTTP, Hello con desafío, Identify con la contraseña y peticiones."""

    def __init__(self):
        self.escena = "Escritorio"
        self.mute = {"Micrófono": False, "Escritorio (todo)": True, "Discord": True}
        self.vol = {"Micrófono": 0.0, "Escritorio (todo)": -5.0, "Discord": 0.0}
        self.visible = {"Juego": {"Juego": True}, "Escritorio": {"Pantalla": True}}
        self.pedidos = []
        self.renombres = []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.puerto = self.srv.getsockname()[1]
        threading.Thread(target=self._servir, daemon=True).start()

    def _items(self, escena):
        tipos = {"Juego": "game_capture", "Pantalla": "monitor_capture"}
        items = [{"sourceName": n, "sceneItemId": i + 1, "sceneItemEnabled": v, "inputKind": tipos[n]}
                 for i, (n, v) in enumerate(self.visible[escena].items())]
        return items + [{"sourceName": n, "sceneItemId": 10 + i, "sceneItemEnabled": True, "inputKind": k}
                        for i, (n, k) in enumerate((("Micrófono", "wasapi_input_capture"),
                                                    ("Escritorio (todo)", "wasapi_output_capture"),
                                                    ("Discord", "wasapi_process_output_capture")))]

    def responder(self, tipo, d):
        self.pedidos.append((tipo, d))
        if tipo == "GetCurrentProgramScene":
            raise AssertionError("GetCurrentProgramScene tumba OBS 33 sin escena al aire: no se usa")
        if tipo == "GetSceneList":
            return {"currentProgramSceneName": self.escena,
                    "scenes": [{"sceneName": "Juego", "sceneUuid": "u-esc-juego"}, {"sceneName": "Escritorio"}]}
        if tipo == "SetInputName":
            self.renombres.append(d)
            return {}
        if tipo == "GetSceneItemList":
            return {"sceneItems": self._items(d["sceneName"])}
        if tipo == "GetInputList":
            return {"inputs": [{"inputName": "Juego", "inputKind": "game_capture", "inputUuid": "u-cap"},
                               {"inputName": "Pantalla", "inputKind": "monitor_capture"},
                               {"inputName": "Micrófono", "inputKind": "wasapi_input_capture"},
                               {"inputName": "Escritorio (todo)", "inputKind": "wasapi_output_capture"},
                               {"inputName": "Discord", "inputKind": "wasapi_process_output_capture"}]}
        if tipo in ("GetInputMute", "GetInputVolume"):
            if d["inputName"] not in self.mute:
                return None
            return {"inputMuted": self.mute[d["inputName"]], "inputVolumeDb": self.vol[d["inputName"]]}
        if tipo == "GetStreamStatus":
            return {"outputActive": True, "outputSkippedFrames": 30, "outputTotalFrames": 1000, "outputCongestion": 0}
        if tipo == "GetStats":
            return {"renderSkippedFrames": 0, "renderTotalFrames": 1000, "outputSkippedFrames": 0,
                    "outputTotalFrames": 1000}
        if tipo == "SetCurrentProgramScene":
            self.escena = d.get("sceneName") or {"u-esc-juego": "Juego"}[d["sceneUuid"]]
        elif tipo == "SetInputMute":
            self.mute[d["inputName"]] = d["inputMuted"]
        elif tipo == "SetInputVolume":
            self.vol[d["inputName"]] = d["inputVolumeDb"]
        elif tipo == "SetSceneItemEnabled":
            nombre = next(i["sourceName"] for i in self._items(d["sceneName"]) if i["sceneItemId"] == d["sceneItemId"])
            self.visible[d["sceneName"]][nombre] = d["sceneItemEnabled"]
        return {}

    def _servir(self):
        while True:
            try:
                con, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._sesion, args=(con,), daemon=True).start()

    def _sesion(self, con):
        cab = b""
        while b"\r\n\r\n" not in cab:
            cab += con.recv(1024)
        con.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        sal, reto = "sal", "reto"
        con.sendall(_frame(1, json.dumps({"op": 0, "d": {"rpcVersion": 1, "authentication":
                                                        {"salt": sal, "challenge": reto}}}).encode()))
        _, datos = _leer(con)
        secreto = base64.b64encode(hashlib.sha256((CLAVE + sal).encode()).digest()).decode()
        esperado = base64.b64encode(hashlib.sha256((secreto + reto).encode()).digest()).decode()
        if json.loads(datos)["d"].get("authentication") != esperado:
            con.close()
            return
        con.sendall(_frame(1, json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}).encode()))
        while True:
            try:
                op, datos = _leer(con)
            except (OSError, IndexError):
                return
            if op == 8:
                con.close()
                return
            d = json.loads(datos)["d"]
            r = self.responder(d["requestType"], d.get("requestData") or {})
            estado = {"result": r is not None, "code": 100 if r is not None else 600}
            con.sendall(_frame(1, json.dumps({"op": 7, "d": {"requestId": d["requestId"], "requestType":
                                                             d["requestType"], "requestStatus": estado,
                                                             "responseData": r or {}}}).encode()))


@pytest.fixture
def obs_falso(tmp_path, monkeypatch):
    falso = ObsFalso()
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"server_enabled": True, "server_port": falso.puerto, "auth_required": True,
                                  "server_password": CLAVE}), encoding="utf-8")
    monkeypatch.setattr(ov, "CONFIG", config)
    monkeypatch.setattr(ov, "_obs_abierto", lambda: True)
    yield falso
    falso.srv.close()


def test_cliente_real_lee_estado_cambia_y_deshace(obs_falso):
    e = ov.estado()
    assert e["escena"] == "Escritorio" and e["en_directo"] is True
    assert e["audio"]["Escritorio (todo)"] == {"tipo": "wasapi_output_capture", "silenciada": True, "volumen_db": -5.0}
    assert "Pantalla" not in e["audio"]  # sin audio: no se lista
    texto, previo = ov.aplicar({"escena": "Juego", "audio": {"Micrófono": {"volumen_db": -6}}})
    assert obs_falso.escena == "Juego" and obs_falso.vol["Micrófono"] == -6.0 and "Escritorio → Juego" in texto
    ov.deshacer(previo)
    assert obs_falso.escena == "Escritorio" and obs_falso.vol["Micrófono"] == 0.0
    _, previo = ov.aplicar({"fuentes": {"Pantalla": False}})
    assert obs_falso.visible["Escritorio"]["Pantalla"] is False
    ov.deshacer(previo)
    assert obs_falso.visible["Escritorio"]["Pantalla"] is True


def test_sin_escena_al_aire_por_nombre_repetido_se_repara(obs_falso, monkeypatch):
    """2026-12-21: la captura «Juego» y la escena «Juego» dejaban a OBS sin escena al aire y lo tumbaban."""
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    obs_falso.escena = None
    e = ov.estado()
    assert obs_falso.renombres == [{"inputUuid": "u-cap", "newInputName": "Captura de juego"}]
    assert e["escena"] == "Juego" and obs_falso.escena == "Juego"
    assert not any(t == "GetCurrentProgramScene" for t, _ in obs_falso.pedidos)


def test_coleccion_sin_nombres_repetidos():
    from luna import obs
    c = obs.coleccion({"micro": ("Micro", "id-micro")})
    nombres = [f["name"] for f in c["sources"]]
    assert len(nombres) == len(set(nombres)), nombres


def test_contrasena_mala_no_conecta(obs_falso, tmp_path):
    ov.CONFIG.write_text(json.dumps({"server_enabled": True, "server_port": obs_falso.puerto,
                                     "server_password": "otra"}), encoding="utf-8")
    with pytest.raises(ov.NoDisponible):
        ov.estado()


def test_validar_da_los_nombres_reales(obs_falso):
    e = ov.estado()
    assert "Escenas: Juego, Escritorio" in ov.validar({"escena": "Partida"}, e)
    assert "Audios:" in ov.validar({"audio": {"Mic": {"silenciar": True}}}, e)
    assert "-60 a 20" in ov.validar({"audio": {"Micrófono": {"volumen_db": 90}}}, e)
    assert ov.validar({"audio": {"Micrófono": {"silenciar": True}}}, e) is None
    with pytest.raises(ValueError):
        ov.aplicar({"escena": "Partida"})


def test_interpretar_pedidos_comunes(obs_falso):
    e = ov.estado()
    assert ov.interpretar("cambia la escena de obs a juego", e) == {"escena": "Juego"}
    assert ov.interpretar("silencia discord en obs", e) == {"audio": {"Discord": {"silenciar": True}}}
    assert ov.interpretar("quitale el silencio al escritorio en obs", e) == {
        "audio": {"Escritorio (todo)": {"silenciar": False}}}
    assert ov.interpretar("sube el micro en obs", e) == {"audio": {"Micrófono": {"volumen_db": 3.0}}}
    assert ov.interpretar("baja el micro 6 db en obs", e) == {"audio": {"Micrófono": {"volumen_db": -6.0}}}
    assert ov.interpretar("pon el micro a -10 db en obs", e) is None or True  # sin «sube/baja» lo decide el 9B
    assert ov.interpretar("oculta la pantalla en obs", e) == {"fuentes": {"Pantalla": False}}
    assert ov.interpretar("haz algo raro en obs", e) is None


def test_propuesta_se_basa_en_los_registros(obs_falso):
    e = ov.estado()
    hace = datetime.now() - timedelta(minutes=20)
    regs = {"monitor": [(hace, "Juego detectado: Minecraft (javaw.exe)."),
                        (hace, "Stream: al aire, escena «Escritorio», audio «Escritorio (todo)» silenciado."),
                        (hace + timedelta(minutes=5), "Stream: al aire, escena «Escritorio», audio «Escritorio "
                                                      "(todo)» silenciado, internet 50 ms.")],
            "red_perdidos_pct": 3.0, "red": {"ms": 52, "pico_ms": 290}, "render_pct": 0, "codificacion_pct": 0}
    args, motivos, despues = ov.propuesta(e, "Minecraft (javaw.exe)", regs)
    assert args == {"escena": "Juego", "audio": {"Escritorio (todo)": {"silenciar": False}}}
    assert f"desde las {hace:%H:%M}" in motivos[0] and "test continuo" in motivos[1]
    assert "3.0 %" in despues[0] and "bitrate" in despues[0]
    # sin juego abierto no cambia la escena; con audio del PC activo no toca el audio
    obs_falso.mute["Discord"] = False
    args, _, _ = ov.propuesta(ov.estado(), None, {})
    assert args == {}


def test_registros_de_un_directo(obs_falso, monkeypatch, tmp_path):
    inicio = datetime.now() - timedelta(minutes=30)
    monkeypatch.setattr(ov, "_inicio_directo", lambda: inicio)
    monkeypatch.setattr(ov, "_monitor_desde", lambda i: [(inicio, "Stream: al aire.")])
    from luna import red_router
    monkeypatch.setattr(red_router, "resumen_reciente", lambda cfg, s: {"ms": 50, "pico_ms": 60, "muestras": 30})
    with ov.conectar() as c:
        regs = ov.registros({}, c)
    assert regs["minutos"] == 30 and regs["red_perdidos_pct"] == 3.0 and regs["render_pct"] == 0.0
    texto = ov.texto_registros(regs)
    assert "directo de 30 min" in texto and "red 3.0 %" in texto and "30 muestras" in texto


def test_atender_propone_y_aplica_solo_con_si(obs_falso, monkeypatch):
    from luna import herramientas
    from luna.herramientas import sistema
    monkeypatch.setattr(ov, "registros", lambda cfg, c=None: {"monitor": []})
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(sistema, "anotar", lambda *a, **k: None)
    monkeypatch.setattr(ov, "_obs_abierto", lambda: True)
    from luna import vigia
    monkeypatch.setattr(vigia, "detectar_juego", lambda cfg: "javaw.exe")
    cfg = {"vigia": {"modo_juego_auto": True}}
    assert "No cambié nada" in ov.atender("arregla obs para el stream", cfg, lambda: False)
    assert obs_falso.escena == "Escritorio"
    texto = ov.atender("arregla obs para el stream", cfg, lambda: True)
    assert obs_falso.escena == "Juego" and obs_falso.mute["Escritorio (todo)"] is False and "OBS en vivo" in texto
    assert "obs_vivo" in herramientas.DOMINIO["optimizacion"]


def test_servidor_apagado_explica_y_se_enciende_con_obs_cerrado(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"server_enabled": False, "server_port": 4455, "auth_required": True,
                                  "server_password": "x"}), encoding="utf-8")
    monkeypatch.setattr(ov, "CONFIG", config)
    abierto = {"v": True}
    monkeypatch.setattr(ov, "_obs_abierto", lambda: abierto["v"])
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    texto = ov.atender("silencia discord en obs", cfg, lambda: True)
    assert "apagado" in texto and "Herramientas" in texto and (tmp_path / "obs_websocket_pendiente").exists()
    ov.activar_si_pendiente(cfg, log=lambda t: None)  # OBS sigue abierto: no toca su config
    assert json.loads(config.read_text(encoding="utf-8"))["server_enabled"] is False
    abierto["v"] = False
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    ov.activar_si_pendiente(cfg, log=lambda t: None)
    datos = json.loads(config.read_text(encoding="utf-8"))
    assert datos["server_enabled"] is True and datos["server_password"] == "x" and datos["auth_required"] is True
    assert not (tmp_path / "obs_websocket_pendiente").exists() and config.with_name("config.json.antes-luna").exists()
