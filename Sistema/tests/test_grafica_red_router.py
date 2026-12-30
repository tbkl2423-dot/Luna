"""2026-12-22: tarjeta de video, red de la PC, router y los botones de Moon. Nada de esto toca la PC ni el router reales."""
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from luna import rutas
from luna import grafica, herramientas, mando, metricas, nucleo, nvidia_panel, panel_luna, red_pc, red_router, router



# ---------------------------------------------------------------- tarjeta
def test_valores_del_panel_de_nvidia():
    assert nvidia_panel.valor("energia", "maxima") == 1 and nvidia_panel.valor("cache_gb", 10) == 10240
    assert nvidia_panel.valor("vsync", "fabrica") is None and nvidia_panel.valor("tope_fps", 0) == 0
    for k, v in (("energia", "turbo"), ("tope_fps", 5), ("tope_fps", True), ("voltaje", 1), ("cache_gb", "10")):
        with pytest.raises(ValueError):
            nvidia_panel.valor(k, v)


@pytest.fixture
def tarjeta(monkeypatch, tmp_path):
    pc = {"w": 160.0, "fija": [], "directx": "VRROptimizeEnable=1;", "panel": []}
    monkeypatch.setattr(grafica, "limites", lambda: {"ahora": pc["w"], "fabrica": 160.0, "min": 100.0, "max": 200.0})
    monkeypatch.setattr(grafica, "juegos", lambda cfg: ["javaw.exe"])
    monkeypatch.setattr(grafica.sensores, "carpeta", lambda cfg: tmp_path)
    monkeypatch.setattr(grafica, "_directx", lambda: pc["directx"])
    monkeypatch.setattr(grafica, "_poner_directx", lambda t: pc.update(directx=t))

    def admin(script):
        pc["w"] = float(re.search(r"-pl (\d+)", script)[1])
        pc["fija"].append("Register-ScheduledTask" in script)
        return "", None
    monkeypatch.setattr(grafica, "como_admin", admin)
    monkeypatch.setattr(nvidia_panel, "aplicar", lambda c, j: pc["panel"].append(("pone", c, tuple(j))) or [{"x": 1}])
    monkeypatch.setattr(nvidia_panel, "deshacer", lambda p: pc["panel"].append(("quita", p)))
    return pc


def test_grafica_respeta_los_limites_del_fabricante(tarjeta):
    v = herramientas.HERRAMIENTAS["grafica"]["validar"]
    assert v({"potencia_w": 200}, {}, {}) is None and v({"panel": {"energia": "maxima"}, "juego": "todos"}, {}, {}) is None
    for malo in ({"potencia_w": 201}, {"potencia_w": 90}, {"potencia_w": True}, {"juego": "todos"}, {}, {"voltaje": 1}, {"panel": {}},
                 {"panel": {"energia": "maxima"}, "juego": r"C:\x\javaw.exe"}, {"ventanas": "si"}):
        assert v(malo, {}, {}), malo


def test_grafica_aplica_y_deshace(tarjeta):
    texto, prev = grafica.aplicar({}, {"potencia_w": 200, "panel": {"vsync": "no"}, "juego": "todos", "ventanas": True})
    assert tarjeta["w"] == 200 and tarjeta["fija"] == [True] and "160 a 200 W" in texto
    assert tarjeta["panel"][0] == ("pone", {"vsync": "no"}, ("javaw.exe",))
    assert tarjeta["directx"] == "VRROptimizeEnable=1;SwapEffectUpgradeEnable=1;"  # lo demás se conserva
    grafica.deshacer({}, prev)
    assert tarjeta["w"] == 160 and tarjeta["fija"] == [True, False] and tarjeta["directx"] == "VRROptimizeEnable=1;"


def test_si_nvidia_falla_no_queda_nada_a_medias(tarjeta, monkeypatch):
    def truena(*_):
        raise nvidia_panel.ErrorNvidia("no")
    monkeypatch.setattr(nvidia_panel, "aplicar", truena)
    with pytest.raises(nvidia_panel.ErrorNvidia):
        grafica.aplicar({}, {"potencia_w": 180, "panel": {"vsync": "no"}})
    assert tarjeta["w"] == 160


# ---------------------------------------------------------------- red de la PC
@pytest.fixture
def cable(monkeypatch):
    pc = {"ahorros": {"*EEE": "1", "AdvancedEEE": "0", "GigaLite": "1"}, "usa": ["10.0.0.1"], "internet": True, "veces": 0}
    monkeypatch.setattr(red_router, "en_partida_o_directo", lambda cfg: False)
    monkeypatch.setattr(red_pc, "leer", lambda: {"nombre": "Ethernet", "cable": True, "velocidad": "1 Gbps", "dns4": "", "dns6": "",
                                                 "usa": pc["usa"], "ahorros": dict(pc["ahorros"])})

    def poner(nombre, ahorros, dns, cambiar_dns):
        pc["veces"] += 1
        pc["ahorros"].update(ahorros)
        if cambiar_dns:
            pc["usa"] = dns or ["10.0.0.1"]
        return ""
    monkeypatch.setattr(red_pc, "_poner", poner)
    monkeypatch.setattr(red_pc, "_hay_internet", lambda: pc["internet"])
    return pc


def test_red_pc_cambia_comprueba_y_deshace(cable):
    _, prev = red_pc.aplicar({}, {"ahorro": False, "dns": "google"})
    assert set(cable["ahorros"].values()) == {"0"} and cable["usa"][0] == "8.8.8.8"
    red_pc.deshacer({}, prev)
    assert cable["ahorros"] == {"*EEE": "1", "AdvancedEEE": "0", "GigaLite": "1"} and cable["usa"] == ["10.0.0.1"]


def test_red_pc_sin_internet_se_regresa_sola(cable):
    cable["internet"] = False
    with pytest.raises(RuntimeError, match="sin internet"):
        red_pc.aplicar({}, {"dns": "quad9"})
    assert cable["usa"] == ["10.0.0.1"]


def test_ni_red_ni_router_se_tocan_jugando_o_en_directo(cable, monkeypatch):
    monkeypatch.setattr(red_router, "en_partida_o_directo", lambda cfg: True)
    with pytest.raises(RuntimeError, match="juego o un directo"):
        red_pc.aplicar({}, {"ahorro": False})
    with pytest.raises(RuntimeError, match="juego o un directo"):
        router.aplicar({}, {"cambios": {"/w.asp::Canal": "6"}})
    assert cable["veces"] == 0


# ---------------------------------------------------------------- router de mentira, tipo Ubee
LOGIN = '<form action="/goform/login" method="POST"><input type="username" name="loginUsername"><input type="password" name="loginPassword"></form>'


@pytest.fixture
def aparato(monkeypatch, tmp_path):
    r = {"canal": "1", "dentro": False, "pedidos": [], "terco": False}

    class Web(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _di(self, html):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode())

        def do_GET(self):
            r["pedidos"].append(self.path)
            if not r["dentro"]:
                return self._di(LOGIN)
            if self.path == "/w.asp":
                ops = "".join(f'<option value="{c}"{" selected" if c == r["canal"] else ""}>Canal {c}' for c in ("1", "6", "11"))
                return self._di('<form action="/goform/w" method="POST"><input type=hidden name=token value=abc><table><tr><td>Control Channel</td>'
                                f'<td><select name="Canal">{ops}</select></td></tr><tr><td>WPA Key</td><td><input type=password name=ChannelKey value=secreta>'
                                '</td></tr><tr><td>Firewall</td><td><select name=FwRate><option value=0 selected>no<option value=1>si</select></td></tr></table>'
                                '<input type=submit name=Aplica value=Aplicar></form><p>Downstream channel 5 power 3.1 dBmV</p>')
            return self._di('<a href="/w.asp">Wi-Fi</a><a href="/reboot.asp">x</a><a href="/goform/reset">x</a><a href="http://example.com/a.asp">x</a>')

        def do_POST(self):
            d = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True)
            r["pedidos"].append((self.path, d))
            if self.path == "/goform/login":
                r["dentro"] = d["loginPassword"] == ["buena"] and d["loginUsername"] == ["yo"]
            elif not r["terco"]:
                r["canal"] = d["Canal"][0]
            self.do_GET() if not r["dentro"] else self._di("ok")

    web = HTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    ip = f"127.0.0.1:{web.server_port}"
    init = router.Sesion.__init__

    def sesion(self, _ip, usuario, clave):
        # urlsplit().hostname no lleva puerto: aquí el puerto va solo en la base
        self_ver = router.Sesion.ver
        monkeypatch.setattr(router.Sesion, "ver", lambda s, url, *a, **k: self_ver(s, url.replace("http://127.0.0.1/", f"http://{ip}/"), *a, **k)
                            if ip not in url else self_ver(s, url, *a, **k))
        init(self, "127.0.0.1", usuario, clave)
    monkeypatch.setattr(router.Sesion, "__init__", sesion)
    monkeypatch.setattr(router.sensores, "carpeta", lambda cfg: tmp_path)
    monkeypatch.setattr(red_router, "puerta_enlace", lambda: "127.0.0.1")
    monkeypatch.setattr(red_router, "en_partida_o_directo", lambda cfg: False)
    monkeypatch.setattr(router, "mac_de", lambda ip: r.get("mac", "aa-bb"))
    r["carpeta"] = tmp_path
    yield r
    web.shutdown()


def test_router_lee_cambia_y_deshace(aparato):
    router.guardar_clave({}, "127.0.0.1", "yo", "buena")
    assert "buena" not in (aparato["carpeta"] / "router_clave.json").read_text()  # cifrada
    manual = router.resumen({})
    assert "/w.asp::Canal" in manual and "secreta" not in manual and "FwRate" not in manual and "ChannelKey" not in manual
    gets = [p for p in aparato["pedidos"] if isinstance(p, str)]
    assert not any("reboot" in p or "reset" in p for p in gets)
    v = herramientas.HERRAMIENTAS["router"]["validar"]
    assert v({"cambios": {"/w.asp::Canal": "6"}}, {}, {}) is None
    for malo in ({"cambios": {"/w.asp::Canal": "99"}}, {"cambios": {"/w.asp::FwRate": "1"}}, {"cambios": {"/w.asp::Canal": "1"}}, {"cambios": {}}, {}):
        assert v(malo, {}, {}), malo
    texto, prev = router.aplicar({}, {"cambios": {"/w.asp::Canal": "6"}})
    assert aparato["canal"] == "6" and "de 1 a 6" in texto
    enviado = [p for p in aparato["pedidos"] if isinstance(p, tuple) and p[0] == "/goform/w"][-1][1]
    assert enviado["token"] == ["abc"] and enviado["ChannelKey"] == ["secreta"]  # lo demás va tal cual
    router.deshacer({}, prev)
    assert aparato["canal"] == "1"


def test_router_de_dos_bandas_que_solo_guarda_con_aplicar(monkeypatch, tmp_path):
    """El Ubee UBC1310 real (2026-12-29): la principal cierra la sesión, un selector cambia de banda y sin commit=1 no guarda."""
    r = {"dentro": False, "banda": "0", "guardado": {"0": "0", "1": "0"}, "posts": []}
    menu = "".join(f'<a href="{x}.asp">x</a>' for x in ("radio", "RgFirewall", "estado", "login"))

    def radio(canal):
        b = r["banda"]
        macs = "".join(f'<option value="{i}"{" selected" if i == b else ""}>AA:BB:CC:DD:EE:0{i}' for i in "01")
        ops = "".join(f'<option value="{c}"{" selected" if c == canal else ""}>{c}' for c in (("0", "44/80", "149/80") if b == "0" else ("0", "1", "11")))
        return (f'{menu}<form action="/goform/radio" method="post"><select name="Mac">{macs}</select><p>802.11 Band Current : {"5" if b == "0" else "2.4"} GHz</p>'
                f'<p>Channel</p><select name="ChannelNumber">{ops}</select><input type=hidden name=restoreDefaults value=0>'
                '<input type=hidden name=commitradio value=0><input type=submit value=Apply></form>')

    def ver(self, url, datos=None, antes=None):
        ruta = "/" + url.split("/", 3)[3]
        if datos is not None:
            d = dict(datos)
            if ruta == "/goform/login":
                r["dentro"] = True
                return self.base + "estado.asp", router.Pagina(menu)
            r["posts"].append(d)
            if d["Mac"] != r["banda"]:
                r["banda"] = d["Mac"]
                return self.base + "radio.asp", router.Pagina(radio(r["guardado"][r["banda"]]))
            if d["commitradio"] == "1":
                r["guardado"][r["banda"]] = d["ChannelNumber"]
            return self.base + "radio.asp", router.Pagina(radio(d["ChannelNumber"]))
        if ruta in ("/", "/login.asp"):
            r["dentro"] = False
        if not r["dentro"]:
            return url, router.Pagina(LOGIN)
        if ruta == "/RgFirewall.asp":
            return url, router.Pagina(f'{menu}<form action="/goform/fw" method="post"><p>Channel</p><select name="ChannelX"><option>1<option>2</select></form>')
        return url, router.Pagina(radio(r["guardado"][r["banda"]]) if ruta == "/radio.asp" else menu)
    monkeypatch.setattr(router.Sesion, "ver", ver)
    monkeypatch.setattr(router.sensores, "carpeta", lambda cfg: tmp_path)
    monkeypatch.setattr(red_router, "puerta_enlace", lambda: "10.0.0.1")
    monkeypatch.setattr(red_router, "en_partida_o_directo", lambda cfg: False)
    monkeypatch.setattr(router, "mac_de", lambda ip: "aa-bb")
    router.guardar_clave({}, "10.0.0.1", "yo", "buena")
    foto = router.leer({})
    assert set(foto["ajustes"]) == {"/radio.asp@0::ChannelNumber", "/radio.asp@1::ChannelNumber"}
    assert foto["bandas"] == {"0": "5 GHz", "1": "2.4 GHz"}
    assert not any(d["commitradio"] == "1" for d in r["posts"])  # leer no guarda nada
    cambios = {"/radio.asp@0::ChannelNumber": "149/80", "/radio.asp@1::ChannelNumber": "11"}
    assert router.validar({"cambios": cambios}, {}) is None
    _, prev = router.aplicar({}, {"cambios": cambios})
    assert r["guardado"] == {"0": "149/80", "1": "11"} and not any(d["restoreDefaults"] != "0" for d in r["posts"])
    router.deshacer({}, prev)
    assert r["guardado"] == {"0": "0", "1": "0"}


def test_router_avisa_si_no_conserva_el_cambio(aparato, monkeypatch):
    monkeypatch.setattr(router.time, "sleep", lambda s: None)
    router.guardar_clave({}, "127.0.0.1", "yo", "buena")
    router.leer({})
    aparato["terco"] = True
    with pytest.raises(router.ErrorRouter, match="no lo conservó"):
        router.aplicar({}, {"cambios": {"/w.asp::Canal": "6"}})


def test_la_clave_no_sale_a_otro_router(aparato):
    router.guardar_clave({}, "127.0.0.1", "yo", "buena")
    aparato["mac"] = "cc-dd"
    aparato["pedidos"].clear()
    with pytest.raises(router.ErrorRouter, match="no es el router"):
        router.leer({})
    assert not aparato["pedidos"]


def test_clave_mala(aparato):
    router.guardar_clave({}, "127.0.0.1", "yo", "mala")
    with pytest.raises(router.ErrorRouter, match="no aceptó"):
        router.leer({})


# ---------------------------------------------------------------- Ollama manda
def test_ollama_tiene_los_mandos_y_su_estado(monkeypatch):
    for modulo, m in ((grafica, "grafica"), (router, "router")):
        monkeypatch.setattr(modulo, "resumen", lambda cfg, m=m: f"estado de {m}")
        assert f"estado de {m}" in mando.manual(m, "x", {})
    monkeypatch.setattr(red_pc, "resumen", lambda: "dns medidos")
    assert "dns medidos" in mando.manual("red_pc", "x", {})


def test_los_botones_son_pedidos_a_luna_sin_valores():
    """Usuario: "recuerda que ollama debe gestionar esas configuraciones no un Py"."""
    codigo = (rutas.MOON / "apps/settings/src/Botones.tsx").read_text(encoding="utf-8")
    grupos = codigo[codigo.index("export const GRUPOS"):codigo.index("const NOMBRES")]
    assert len(re.findall(r"\bpedido: \"", grupos)) == len(re.findall(r"\bdetalle: ", grupos)) >= 20
    assert set(re.findall(r'invoke<\w+>\("(\w+)"', codigo)) == {"luna_plan", "luna_aplicar"}
    assert "herramienta:" not in grupos and "args" not in grupos


# ---------------------------------------------------------------- según tus métricas
@pytest.fixture
def decide(tarjeta, monkeypatch):
    """Ollama contesta lo que diga `dice`; lo demás es la PC de mentira."""
    dice = {"grafica": {}, "red_pc": {}, "ventiladores": {"modo": "auto"}, "rendimiento_automatico": {"activo": True}, "ajustes_juego": {}}
    visto = []

    def chat(cfg, modelo, mensajes, esquema, **k):
        if esquema is metricas.Alcance:
            return esquema(componentes=list(dice))
        visto.append(mensajes[-1]["content"])
        c = next(c for c, n in metricas.NOMBRES.items() if mensajes[1]["content"].endswith(f"Decide {n}."))
        return esquema(lo_medido="x", args=dice[c], por_que=f"porque {c}")
    monkeypatch.setattr(nucleo, "chat_json", chat)
    monkeypatch.setattr(metricas, "medido", lambda cfg: "GPU máx 63 °C")
    monkeypatch.setattr(metricas, "windows_puestos", lambda cfg: ["telemetria"])
    monkeypatch.setattr(mando, "manual", lambda *a, **k: "MANUAL")
    monkeypatch.setattr(panel_luna, "leer_estado", lambda: {"automatico": True})
    monkeypatch.setattr(nvidia_panel, "estado", lambda j=None: dict.fromkeys(nvidia_panel.AJUSTES))
    from luna import cerebro
    monkeypatch.setattr(cerebro, "_opciones", lambda cfg: {})
    monkeypatch.setattr(cerebro, "_modelo", lambda cfg: "m")
    dice["visto"] = visto
    return dice


def _cfg():
    from luna.herramientas import sistema
    return sistema.config()


def test_ollama_decide_cada_componente_y_windows_al_final(decide):
    visto = decide.pop("visto")
    decide["grafica"] = {"panel": {"baja_latencia": "si", "energia": "optima"}, "juego": "todos", "potencia_w": 160.0}
    decide["ajustes_juego"] = {"ajustes": ["agrupar_svchost"]}
    acciones, renglones = metricas.decidir(_cfg(), avisar=lambda *_: None)
    assert acciones == [  # sin lo que ya estaba: energía de fábrica, 160 W, ventiladores y rendimiento
        {"herramienta": "grafica", "args": {"panel": {"baja_latencia": "si"}, "juego": "todos"}},
        {"herramienta": "ajustes_juego", "args": {"ajustes": ["telemetria", "agrupar_svchost"]}}]
    assert "porque grafica" in visto[-1] and "GPU máx 63" in visto[0] and len(renglones) == 5


def test_si_todo_esta_bien_no_propone_nada(decide):
    decide.pop("visto")
    r = metricas.configurar(_cfg(), lambda *_: pytest.fail("no debía pedir permiso"))
    assert r["aprobado"] and "no hace falta cambiar nada" in r["respuesta"]


def test_una_decision_imposible_no_se_aplica(decide):
    decide.pop("visto")
    decide["grafica"] = {"potencia_w": 500}
    acciones, renglones = metricas.decidir(_cfg(), avisar=lambda *_: None)
    assert acciones == [] and "no logré una decisión válida" in renglones[0]


# ---------------------------------------------------------------- PC nueva: solo Windows; lo demás, tras la semana de uso
@pytest.fixture
def semana(decide, monkeypatch):
    decide.pop("visto")
    monkeypatch.setattr(grafica, "hay_nvidia", lambda: True)
    monkeypatch.setattr(red_pc, "leer", lambda: {"dns4": "", "cable": True, "ahorros": {"*EEE": "1"}})
    monkeypatch.setattr(nvidia_panel, "sin_lo_puesto", lambda panel, js: panel)
    decide["grafica"], decide["red_pc"] = {"panel": {"baja_latencia": "si"}, "juego": "todos"}, {"ahorro": False}
    decide["ventiladores"] = {"modo": "auto"}
    return decide


def test_la_semana_propone_tarjeta_y_red_sin_aplicar(semana, monkeypatch):
    monkeypatch.setattr(herramientas, "ejecutar", lambda *a, **k: pytest.fail("solo propone"))
    r = metricas.de_la_semana(_cfg(), ["juegos"], "PC")
    assert [a["herramienta"] for a, _ in r][:2] == ["grafica", "red_pc"] and r[0][1].startswith("Tarjeta de video:") and "baja_latencia = si" in r[0][1]


def test_si_no_juega_la_tarjeta_se_queda_de_fabrica(semana):
    assert "grafica" not in [a["herramienta"] for a, _ in metricas.de_la_semana(_cfg(), ["oficina"], "Laptop")]


def test_sin_juegos_vistos_todos_va_a_lo_global(semana, monkeypatch):
    monkeypatch.setattr(grafica, "juegos", lambda cfg: [])
    for j in ("todos", ""):
        assert metricas.lo_nuevo("grafica", {"panel": {"baja_latencia": "si"}, "juego": j}, _cfg()) == {"panel": {"baja_latencia": "si"}}


def test_en_la_oficina_no_se_configura_para_jugar():
    assert "nada de ajustes de juego" in metricas._uso({"uso_equipo": {"usos": ["oficina"]}})
    assert "FPS" in metricas._uso({"uso_equipo": {"usos": ["juegos", "oficina"]}}) and "FPS" in metricas._uso({})


def test_la_red_no_propone_lo_que_ya_esta(monkeypatch):
    d = {"dns4": "", "cable": True, "ahorros": {"*EEE": "0"}}
    monkeypatch.setattr(red_pc, "leer", lambda: d)
    assert metricas.lo_nuevo("red_pc", {"dns": "automatico", "ahorro": False}, _cfg()) == {}
    d["ahorros"]["*EEE"] = "1"
    assert metricas.lo_nuevo("red_pc", {"ahorro": False}, _cfg()) == {"ahorro": False}
    d["cable"] = False
    assert metricas.lo_nuevo("red_pc", {"ahorro": False, "dns": "google"}, _cfg()) == {"dns": "google"}
