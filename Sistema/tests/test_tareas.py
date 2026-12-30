"""Ollama decide; el código solo mide, limita y aplica (2026-12-29)."""
import contextlib
import inspect
import re
from importlib import import_module

import pytest

from luna import centinela, centinela_ia, juegos_ia, nucleo, obs_ia, tareas

CFG = {"agentes": {"optimizacion": {"modelo": "x"}}, "perfiles": {"normal": {}}}


@pytest.fixture
def modelo(monkeypatch):
    """modelo({...}, {...}) = lo que contesta el modelo, en orden. Devuelve las preguntas que recibió."""
    from luna import cerebro
    monkeypatch.setattr(cerebro, "_modelo", lambda cfg: "x")
    monkeypatch.setattr(cerebro, "_opciones", lambda cfg: {})
    juegos_ia._mostrado.clear()
    monkeypatch.setattr(nucleo, "turno_ollama", lambda timeout=0: contextlib.nullcontext())
    preguntas = []

    def guion(*respuestas):
        cola = list(respuestas)

        def chat(cfg, m, mensajes, esquema, **k):
            preguntas.append(mensajes[-1]["content"])
            r = cola.pop(0)
            if isinstance(r, Exception):
                raise r
            return esquema.model_validate(r)
        monkeypatch.setattr(nucleo, "chat_json", chat)
        return preguntas
    return guion


def test_cada_tarea_llama_a_algo_que_existe():
    for modulo, funcion in re.findall(r'_(?:modulo|con_cfg)\("(\w+)", "(\w+)"', inspect.getsource(tareas)):
        assert callable(getattr(import_module(f"luna.{modulo}"), funcion)), (modulo, funcion)


def test_el_modelo_escoge_la_tarea_y_sus_datos(modelo):
    preguntas = modelo({"tarea": "perfiles_calibrar"}, {"juego": "fortnite", "objetivo": "competitivo"})
    assert tareas.elegir(CFG, "pruebas", "calibra fortnite para competitivo") == (
        "perfiles_calibrar", {"juego": "fortnite", "objetivo": "competitivo"})
    assert len(preguntas) == 2


def test_un_dato_que_no_dijo_el_usuario_no_pasa(modelo):
    modelo({"tarea": "guardar_canal"}, {"enlace": "https://youtube.com/@Inventado"})
    assert tareas.elegir(CFG, "obs", "guarda mi canal") == ("guardar_canal", {})
    r = tareas.hacer("obs", "guarda mi canal", CFG, lambda: True, ("guardar_canal", {}))
    assert "Me falta un dato" in r["respuesta"]


def test_el_disco_sale_de_lo_que_escribio():
    c = tareas.C(CFG, lambda: True, "quita un disco", {"letra": "C"})
    assert "Dime su letra" in tareas._retirar_disco(c)


def test_el_si_repite_la_misma_tarea_sin_volver_a_preguntar(monkeypatch, modelo):
    modelo()  # cualquier pregunta tronaría
    hechas = []
    monkeypatch.setitem(tareas.TAREAS["optimizar"], "arranque", ("x", lambda c: hechas.append(c.args) or "ok"))
    r = tareas.hacer("optimizar", "x", CFG, lambda: False, ["arranque", {"a": 1}])
    assert hechas == [{"a": 1}] and r["plan"]["tarea"] == ["arranque", {"a": 1}]


ACTUAL = {"renderDistance": "24", "simulationDistance": "12", "particles": "0", "renderClouds": '"true"'}


@pytest.fixture
def pc(monkeypatch):
    monkeypatch.setattr(juegos_ia, "_contexto", lambda cfg, juego: (165, "PC: x"))


def _mc(**k):
    return {"renderDistance": 16, "simulationDistance": 8, "particles": "menos", "renderClouds": "rápidas", "por_que": "para ganar FPS", **k}


def test_minecraft_se_corrige_si_va_al_reves(modelo, pc):
    preguntas = modelo({"objetivo": "mas_fps"}, _mc(renderDistance=30), _mc())
    meta, valores, _ = juegos_ia.decidir_minecraft(CFG, "va lento", ACTUAL)
    assert meta == "mas_fps" and valores["renderDistance"] == 16 and "iba al revés" in preguntas[-1]


def test_si_ollama_se_contradice_no_decide_el_codigo(modelo, pc):
    modelo({"objetivo": "mas_fps"}, *[_mc(renderDistance=30)] * 3)
    with pytest.raises(ValueError):
        juegos_ia.decidir_minecraft(CFG, "va lento", ACTUAL)


def test_roblox_calidad_y_tope_los_escoge_el_modelo(modelo, pc):
    modelo({"objetivo": "competir"}, {"calidad": 3, "por_que": "para competir mejor"}, {"tope": "240"})
    _, v, _ = juegos_ia.decidir_roblox(CFG, "competitivo", {"SavedQualityLevel": "6", "FramerateCap": "60"})
    assert v == {"SavedQualityLevel": 3, "GraphicsQualityLevel": 3, "FramerateCap": 240}


D = {"red": "cable", "subida_mbps": 14, "latencia": {}, "plataforma": "YouTube", "ancho": 1920, "nucleos": 8, "nvenc": True, "av1": True,
     "libre_gib": 800, "gpu": "RTX", "cpu": "Ryzen", "ram_gib": 16}


def test_obs_lo_decide_ollama_y_el_codigo_solo_pone_el_tope(modelo):
    lim = obs_ia.limites(D, [])
    assert lim["maximo_kbps"] == 8900
    assert len(obs_ia._combinaciones(D, lim)) == 6  # no se le esconde ninguna opción
    graba = {"resolucion": "720p", "fps": "60", "codec": "av1", "calidad_cq": 25, "por_que": "ocupa poco"}
    modelo({"video": "936p a 60", "bitrate_kbps": 7000, "por_que": "se ve limpio"}, graba)
    plan, _ = obs_ia.decidir(CFG, D, [])
    assert (plan.stream.resolucion, plan.stream.bitrate_kbps, plan.grabar.calidad_cq) == ("936p", 7000, 25)
    modelo({"video": "936p a 60", "bitrate_kbps": 9500, "por_que": "se ve limpio"}, graba)
    with pytest.raises(ValueError):  # más de lo que da la subida medida no pasa
        obs_ia.decidir(CFG, D, [])


def test_obs_sin_ollama_no_cambia_nada(monkeypatch):
    from luna import obs, obs_escaneo
    juegos_ia._mostrado.clear()
    monkeypatch.setattr(obs, "en_vivo", lambda: None)
    monkeypatch.setattr(obs, "datos", lambda cfg: {**D, "monitor": "x", "micro": ("m",)})
    monkeypatch.setattr(obs_escaneo, "directos", lambda cfg: [])
    monkeypatch.setattr(obs_escaneo, "escena_actual", dict)
    monkeypatch.setattr(obs_escaneo, "informe", lambda *a: "")
    monkeypatch.setattr(obs, "aplicar", lambda *a: pytest.fail("aplicó sin decisión"))

    def caido(*a):
        raise OSError("apagado")
    monkeypatch.setattr(obs_ia, "decidir", caido)
    texto, bien = obs.configurar(CFG, lambda: True)
    assert not bien and "No cambié nada" in texto


RAM = centinela._anomalia("ram", "RAM al 95 %", auto="memoria")
DISCO = centinela._anomalia("smart:X", "Disco X: 2 errores", True, auto="respaldo", datos={"disco": "X"})


def test_centinela_decide_ollama_una_sola_vez(modelo):
    preguntas = modelo({"por_que": "es algo pasajero", "que_hago": "dejar_pasar"}, {"por_que": "el disco se daña", "que_hago": "respaldo"})
    estado = {}
    for _ in range(2):  # la segunda vuelta usa lo ya decidido
        assert [(a["clave"], a["auto"]) for a in centinela_ia.juzgar(CFG, [RAM, DISCO], estado)] == [("smart:X", "respaldo")]
    assert len(preguntas) == 2 and "dejar_pasar" not in preguntas[1]  # lo grave no se puede callar


def test_centinela_sin_ollama_solo_avisa_salvo_lo_que_no_espera(modelo):
    modelo(OSError("apagado"))
    sube = centinela._anomalia("smart_sube:X:9", "suben", True, auto="respaldo", datos={"disco": "X", "urgente": True})
    ollama = centinela._anomalia("ollama", "caído", auto="ollama")
    assert [a["auto"] for a in centinela_ia.juzgar(CFG, [RAM, sube, ollama], {})] == [None, "respaldo", "ollama"]


def test_el_si_del_chat_aplica_lo_que_se_mostro(modelo, pc, tmp_path, monkeypatch):
    from luna import cadena, chat_agentes, optimizar_minecraft as m
    archivo = tmp_path / "options.txt"
    archivo.write_text("version:5136\n" + "".join(f"{k}:{v}\n" for k, v in ACTUAL.items()), encoding="utf-8")
    monkeypatch.setattr(m, "OPCIONES", archivo)
    monkeypatch.setattr(m, "leer", lambda ruta=archivo, real=m.leer: real(ruta))
    monkeypatch.setattr(m, "proceso_minecraft", lambda: None)
    cfg = {**CFG, "cerebro": {"activo": True}}

    modelo({"objetivo": "mas_fps"}, _mc())  # si volviera a preguntar, se acabarían las respuestas
    texto, pendiente = chat_agentes.responder_luna(
        cfg, {"mensajes": []}, "minecraft va lento", atender=lambda p, c, conf: tareas.hacer("optimizar", p, c, conf, ("minecraft", {})))
    assert "¿Lo hago?" in texto and "renderDistance:24" in archivo.read_text(encoding="utf-8")
    texto, _ = chat_agentes.responder_luna(cfg, {"mensajes": [], "pendiente": pendiente}, "sí", repetir=cadena.repetir_plan)
    despues = archivo.read_text(encoding="utf-8")
    assert "Listo" in texto and "renderDistance:16" in despues and 'renderClouds:"fast"' in despues and "version:5136" in despues
    assert len(list(tmp_path.glob("options.antes-*"))) == 1