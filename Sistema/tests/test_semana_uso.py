"""Test de una semana de uso + creador de contenido (OBS y sus plataformas). 2026-12-21."""
import json
from datetime import datetime, timedelta

import pytest

from luna import apps_luna, obs, obs_cuentas, obs_vivo, primer_arranque as pa, semana_uso


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(semana_uso.sensores, "carpeta", lambda cfg: tmp_path)
    monkeypatch.setattr(semana_uso, "categoria", lambda cfg, n, exe="", pid=None: (
        "juegos" if n.lower() == "fortnite.exe" else next((c for c, s in semana_uso.EXES.items() if n.lower() in s),
                                                          "otro")))
    c = {}
    monkeypatch.setattr(semana_uso, "programar_tarea", lambda fin: "tarea")
    monkeypatch.setattr("luna.herramientas.sistema.bitacora", lambda *a, **k: None)
    semana_uso.iniciar(c, ["juegos", "general"], ahora=datetime.now() - timedelta(days=7, minutes=5))
    return c


def _minutos(cfg, nombre, minutos, stream=None, inactivo=0):
    for _ in range(minutos):
        semana_uso.registrar(cfg, 1.0, stream, frente=(nombre, "", 1), inactivo=inactivo)


def test_registra_por_categoria_y_mide_la_semana(cfg):
    _minutos(cfg, "fortnite.exe", 200)
    _minutos(cfg, "chrome.exe", 90)
    _minutos(cfg, "code.exe", 10)
    m = semana_uso.metricas(cfg)
    assert m["por_categoria"]["juegos"] == 200 and m["por_categoria"]["general"] == 90
    assert m["juegos"][0]["exe"] == "fortnite.exe" and m["activo_min"] == 300
    assert semana_uso.usos_medidos(m) == ["juegos", "general"]  # 10 min de código no cuentan como "programar"


def test_sin_actividad_no_cuenta_salvo_jugando(cfg):
    _minutos(cfg, "chrome.exe", 5, inactivo=900)
    _minutos(cfg, "fortnite.exe", 5, inactivo=900)  # con mando no hay teclado ni ratón
    m = semana_uso.metricas(cfg)
    assert "general" not in m["por_categoria"] and m["por_categoria"]["juegos"] == 5


def test_no_registra_sin_test(tmp_path, monkeypatch):
    monkeypatch.setattr(semana_uso.sensores, "carpeta", lambda cfg: tmp_path)
    assert semana_uso.registrar({}, 1.0, frente=("chrome.exe", "", 1), inactivo=0) is False


def test_stream_medido_pide_obs(cfg):
    _minutos(cfg, "fortnite.exe", 300, stream="obs64.exe")
    m = semana_uso.metricas(cfg)
    assert "stream" in semana_uso.usos_medidos(m)
    usos, apps = semana_uso.plan(cfg, m, {"tipo": "laptop", "fabricante": "", "cpu": "AMD", "gpu_vendedores": []})
    assert "stream" in usos and [n for n, _ in apps] == ["OBS Studio (streams y grabación)"]
    assert "streams" in semana_uso.texto_metricas(m, ["juegos"]).lower()


def test_obs_solo_para_creadores_de_contenido():
    e = {"tipo": "laptop", "fabricante": "", "cpu": "AMD", "gpu_vendedores": []}
    assert not any(n.startswith("OBS") for n, _ in pa.apps_para({**e, "usos": ["juegos"]}))
    assert not any(n.startswith("OBS") for n, _ in pa.apps_para(e))  # sin respuesta: no se baja OBS
    assert any(n.startswith("OBS") for n, _ in pa.apps_para({**e, "usos": ["stream"]}))


def test_poco_uso_repite_la_semana_sin_cambiar_nada(cfg, monkeypatch):
    _minutos(cfg, "chrome.exe", 30)
    finales = []
    monkeypatch.setattr(pa, "_abrir_pantalla", lambda: None)
    monkeypatch.setattr(pa.Avance, "pantalla_viva", lambda self, max_s=20: True)
    monkeypatch.setattr(pa.Avance, "escribir", lambda self, fin=False: None)
    monkeypatch.setattr(pa.Avance, "terminar", lambda self, *a, **k: finales.append(k))
    monkeypatch.setattr("luna.nucleo.guardar_config", lambda c, *a: None)  # nunca el config real
    monkeypatch.setattr(pa, "_optimizar", lambda *a, **k: pytest.fail("no debe optimizar"))
    texto = semana_uso.cerrar(cfg, esperar_juego=False)
    assert "otra semana" in texto and semana_uso.activo(cfg)
    assert datetime.fromisoformat(cfg["test_semana"]["fin"]) > datetime.now() + timedelta(days=6)


def test_cierre_aplica_lo_marcado(cfg, monkeypatch):
    _minutos(cfg, "fortnite.exe", 200)
    _minutos(cfg, "winword.exe", 100)
    monkeypatch.setattr(pa, "_abrir_pantalla", lambda: None)
    monkeypatch.setattr(pa.Avance, "pantalla_viva", lambda self, max_s=20: True)
    monkeypatch.setattr(pa.Avance, "escribir", lambda self, fin=False: None)
    monkeypatch.setattr(pa.Avance, "terminar", lambda self, *a, **k: None)
    monkeypatch.setattr("luna.nucleo.guardar_config", lambda c, *a: None)
    monkeypatch.setattr(semana_uso, "borrar_tarea", lambda: None)
    monkeypatch.setattr(semana_uso, "_equipo", lambda: {"tipo": "laptop", "fabricante": "", "cpu": "AMD",
                                                        "gpu_vendedores": []})
    monkeypatch.setattr("luna.herramientas.sistema.CARPETA", semana_uso.sensores.carpeta(cfg))
    preguntas, optimizado = [], []
    monkeypatch.setattr(pa, "preguntar", lambda av, p, defecto, **k: preguntas.append(p) or
                        {"boton": "aplicar", "elegidos": {"componentes": [0], "optimizar": [0]}})
    from luna import herramientas, metricas
    puestos = []
    monkeypatch.setattr(pa, "requiere_ollama", lambda c: None)
    monkeypatch.setattr(metricas, "de_la_semana", lambda c, usos, e: [({"herramienta": "red_pc", "args": {"dns": "google"}}, "Red: x"),
                                                                      ({"herramienta": "grafica", "args": {}}, "Tarjeta de video: y")])
    monkeypatch.setattr(herramientas, "ejecutar", lambda c, ctx, a, origen: puestos.append(a["herramienta"]) or "listo")
    monkeypatch.setattr(pa, "_optimizar", lambda c, av, e: optimizado.append(e["usos"]) or "optimizado")
    semana_uso.cerrar(cfg, esperar_juego=False)
    assert optimizado == [["juegos", "oficina"]] and puestos == ["red_pc"]  # solo lo marcado
    assert cfg["uso_equipo"]["usos"] == ["juegos", "oficina"] and cfg["test_semana"]["estado"] == "terminado"
    assert "Fortnite.exe".lower() in preguntas[0]["texto"]


def test_plataformas_y_canal():
    c = {}
    t = obs_cuentas.guardar(c, ["twitch", "youtube"], "https://www.youtube.com/@UnCanal")
    assert c["obs"]["plataformas"] == ["youtube", "twitch"] and c["obs"]["canal"].endswith("@UnCanal")
    assert c["obs"]["conectar_pendiente"] and "YouTube" in t
    assert obs_cuentas.servicio_principal(c) == "YouTube - RTMPS"
    c2 = {}
    assert "no lo guardé" in obs_cuentas.guardar(c2, [], "hola") and "canal" not in c2["obs"]


def test_pregunta_lee_el_campo_de_texto(monkeypatch):
    monkeypatch.setattr(pa, "preguntar", lambda av, p, defecto: {
        "boton": "ok", "elegidos": {"plataformas": [2]}, "textos": {"canal": "https://kick.com/alguien"}})
    c = {}
    obs_cuentas.preguntar(None, c)
    assert c["obs"]["plataformas"] == ["kick"] and c["obs"]["canal"] == "https://kick.com/alguien"


def test_conectar_obs_respeta_una_clave_existente(tmp_path, monkeypatch):
    monkeypatch.setattr(obs, "OBS", tmp_path)
    monkeypatch.setattr(obs, "_perfil_actual", lambda: "Sin título")
    monkeypatch.setattr(obs_vivo, "_obs_abierto", lambda: False)
    monkeypatch.setattr(obs_vivo, "activar_servidor", lambda: True)
    c = {"obs": {"plataformas": ["twitch"]}}
    assert obs_cuentas.aplicar(c) == (False, "OBS aún no tiene perfil (se crea al abrirlo la primera vez)")
    perfil = tmp_path / "basic" / "profiles" / "Sin título"
    perfil.mkdir(parents=True)
    listo, texto = obs_cuentas.aplicar(c)
    assert listo and json.loads((perfil / "service.json").read_text())["settings"]["service"] == "Twitch"
    (perfil / "service.json").write_text(json.dumps({"type": "rtmp_common", "settings": {"service": "YouTube - RTMPS",
                                                                                         "key": "x"}}))
    obs_cuentas.aplicar(c)
    assert json.loads((perfil / "service.json").read_text())["settings"]["service"] == "YouTube - RTMPS"


def test_obs_ya_instalado_no_baja_nada(monkeypatch, tmp_path):
    monkeypatch.setattr(apps_luna, "obs_exe", lambda: tmp_path / "obs64.exe")
    monkeypatch.setattr(apps_luna, "bajar", lambda *a, **k: pytest.fail("no debe descargar"))
    assert apps_luna.obs() == "ya estaba"


def test_al_instalar_solo_se_configura_windows(monkeypatch):
    from luna import herramientas, limpieza, optimizar, perfiles, procesos
    from luna.herramientas import optimizacion, sistema
    pedidas = []
    monkeypatch.setattr(perfiles, "aplicar", lambda *a, **k: "ok")
    monkeypatch.setattr(pa, "requiere_ollama", lambda c: (_ for _ in ()).throw(RuntimeError("sin IA")))
    monkeypatch.setattr(optimizar, "aplicar", lambda *a, **k: pedidas.append("windows") or "ok")
    monkeypatch.setattr(optimizacion, "apps_instaladas", lambda c: [])
    monkeypatch.setattr(procesos, "corriendo", lambda c: pytest.fail("los procesos de juegos esperan a la semana"))
    monkeypatch.setattr(herramientas, "ejecutar", lambda c, ctx, a, origen: pedidas.append((a["herramienta"], a["args"])) or "ok")
    monkeypatch.setattr(pa, "ps", lambda s: ("ok", None))
    monkeypatch.setattr(pa, "como_admin", lambda s: ("ok", None))
    monkeypatch.setattr(pa, "_temporales", lambda: "ok")
    pa._optimizar({"windows": {"ajustes_juego": {"catalogo": {}}}}, None, {"usos": ["juegos"]}, solo_windows=True)
    assert pedidas == ["windows", ("rendimiento_automatico", {"activo": False})]
    import inspect
    assert "solo_windows=True" in inspect.getsource(pa.correr)
