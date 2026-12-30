"""centinela: escaneo permanente de anomalías, avisos sin spam y arreglo solo de lo seguro (2026-12-09)."""
import json
import os
from datetime import datetime, timedelta

import pytest

from luna import centinela, informe


def _cfg(tmp_path):
    return {"sensores": {"carpeta": str(tmp_path), "umbrales": {"gpu_temp_c": 85, "disco_libre_pct": 15}},
            "salud": {"temp_cpu_max_c": 90}, "vigia": {"reparar_solo": ["widgets"]}}


def _smart(tmp_path, errores):
    (tmp_path / "smart.json").write_text(json.dumps([{"nombre": "HDD", "salud": "Healthy", "Wear": 0,
                                                      "ReadErrorsUncorrected": errores}]), encoding="utf-8")


def test_temperatura_alta_es_grave_y_normal_no(tmp_path):
    cfg = _cfg(tmp_path)
    assert centinela.temperaturas(cfg, {"gpu_temp_c": 50, "cpu_temp_c": 60, "ram_pct": 40}) == []
    r = centinela.temperaturas(cfg, {"gpu_temp_c": 88, "cpu_temp_c": 95, "ram_pct": 95})
    assert {a["clave"] for a in r} == {"temp_gpu", "temp_cpu", "ram"}
    assert all(a["grave"] for a in r if a["clave"].startswith("temp"))


def test_errores_de_disco_que_suben_se_avisan(tmp_path):
    cfg, estado = _cfg(tmp_path), {}
    _smart(tmp_path, 952)
    r = centinela.discos(cfg, estado)
    assert r[0]["clave"] == "smart:HDD" and estado["smart_disco"]["HDD"] == 952
    _smart(tmp_path, 1104)
    r = centinela.discos(cfg, estado)
    assert "SUBIERON de 952 a 1104" in r[0]["texto"] and r[0]["grave"]


def test_eventos_solo_los_de_estabilidad(tmp_path):
    estado, ahora = {}, datetime(2026, 12, 9, 12)
    filas = [{"prov": "disk", "id": 7, "n": 3, "ultimo": "2026-12-09 11:00", "msg": "bad block"},
             {"prov": "DCOM", "id": 10016, "n": 50, "ultimo": "2026-12-09 11:00", "msg": "ruido"}]
    r = centinela.eventos_nuevos(_cfg(tmp_path), estado, ahora, ps=lambda desde: filas)
    assert len(r) == 1 and "error de disco" in r[0]["texto"]
    assert estado["eventos_desde"] == "2026-12-09T12:00:00"


def test_no_repite_el_mismo_aviso_en_24h():
    estado, ahora = {}, datetime(2026, 12, 9, 12)
    a = [centinela._anomalia("x", "algo"), centinela._anomalia("g", "grave", True)]
    nuevas = centinela.por_avisar(a, estado, ahora)
    assert [n["clave"] for n in nuevas] == ["g", "x"]  # graves primero
    assert centinela.por_avisar(a, estado, ahora + timedelta(hours=2)) == []
    assert len(centinela.por_avisar(a, estado, ahora + timedelta(hours=25))) == 2


def test_panel_solo_claves_seguras(tmp_path, monkeypatch):
    from luna.herramientas import reparar
    llamadas = []
    monkeypatch.setattr(reparar, "reparar", lambda c, claves: llamadas.append(claves) or
                        "Rainmeter abierto\nRevisado otra vez: todo bien.")
    a = [centinela._anomalia("panel:widgets", "Rainmeter cerrado", arreglo="widgets"),
         centinela._anomalia("panel:windhawk", "mod mal", arreglo="windhawk")]
    ok, texto = centinela._accion_panel({"vigia": {}}, a)
    assert ok and llamadas == [["widgets"]]  # windhawk pide admin: no se toca solo
    assert texto == "Panel: Rainmeter abierto"


def test_corre_cada_arreglo_y_no_en_bucle(tmp_path, monkeypatch):
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    cfg, estado, ahora = _cfg(tmp_path), {}, datetime(2026, 12, 9, 12)
    llamadas = []
    acciones = {"ollama": lambda c, g: llamadas.append("ollama") or (True, "Ollama arrancado"),
                "respaldo": lambda c, g: llamadas.append("respaldo") or (False, "Respaldo: D: al día")}
    a = [centinela._anomalia("ollama", "caído", auto="ollama"),
         centinela._anomalia("smart:HDD", "errores", True, auto="respaldo", datos={"disco": "HDD"}),
         centinela._anomalia("temp_cpu", "caliente", True)]  # sin arreglo por software: solo aviso
    textos, resueltos = centinela.resolver_solo(cfg, a, estado, ahora, acciones)
    assert textos == ["Ollama arrancado", "Respaldo: D: al día"] and resueltos == {"ollama"}
    assert centinela.resolver_solo(cfg, a, estado, ahora + timedelta(hours=1), acciones) == ([], set())
    # 7 h después: Ollama se reintenta; el respaldo espera 24 h...
    assert centinela.resolver_solo(cfg, a, estado, ahora + timedelta(hours=7), acciones)[0] == ["Ollama arrancado"]
    # ...salvo que los errores del disco SUBAN: entonces va de inmediato.
    sube = [centinela._anomalia("smart_sube:HDD:9", "subieron", True, auto="respaldo",
                                datos={"disco": "HDD", "urgente": True})]
    assert centinela.resolver_solo(cfg, sube, estado, ahora + timedelta(hours=8), acciones)[0] == ["Respaldo: D: al día"]


def test_vigia_auto_apaga_arreglos(tmp_path, monkeypatch):
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    cfg = _cfg(tmp_path)
    cfg["vigia"]["auto"] = ["panel"]
    acciones = {"ollama": lambda c, g: (True, "no debía correr")}
    assert centinela.resolver_solo(cfg, [centinela._anomalia("ollama", "x", auto="ollama")], {},
                                   datetime(2026, 12, 9), acciones) == ([], set())


def test_respaldo_copia_el_disco_malo_y_no_el_de_windows(tmp_path):
    cfg = {"salud": {"respaldo_carpeta": str(tmp_path / "R")}}
    copias = []
    a = [centinela._anomalia("smart:HDD", "x", auto="respaldo", datos={"disco": "HDD"})]
    ok, texto = centinela._accion_respaldo(cfg, a, letras_fn=lambda: {"HDD": ["D"], "SSD": ["E"]},
                                           copiar_fn=lambda o, d: copias.append((o, d)) or f"{o} al día")
    assert copias == [("D:\\", tmp_path / "R" / "rescate-D")] and "D:\\ al día" in texto and not ok
    ok, texto = centinela._accion_respaldo({"salud": {"respaldo_carpeta": "D:\\R"}}, a,
                                           letras_fn=lambda: {"HDD": ["D"]}, copiar_fn=lambda o, d: "no")
    assert "está en el disco que falla" in texto  # nunca respalda al mismo disco


def test_espacio_borra_solo_temporales_viejos(tmp_path, monkeypatch):
    import os
    import time
    monkeypatch.setenv("TEMP", str(tmp_path))
    viejo, nuevo = tmp_path / "viejo.tmp", tmp_path / "nuevo.tmp"
    viejo.write_bytes(b"x" * 1000)
    nuevo.write_bytes(b"x")
    os.utime(viejo, (time.time() - 10 * 86400,) * 2)
    unidad = str(tmp_path)[:3]
    ok, texto = centinela._accion_espacio({}, [centinela._anomalia("espacio", "x", datos={"unidad": unidad})])
    assert not viejo.exists() and nuevo.exists() and "temporales" in texto
    assert centinela._accion_espacio({}, [centinela._anomalia("espacio", "x", datos={"unidad": "Z:\\"})]) == (False, "")


def test_una_revision_rota_no_tumba_las_demas(tmp_path):
    def rota():
        raise RuntimeError("sin PowerShell")
    r = centinela.escanear(_cfg(tmp_path), {}, revisiones=[("x", rota), ("y", lambda: [centinela._anomalia("y", "ok")])])
    assert [a["clave"] for a in r] == ["falla:x", "y"]


def test_ciclo_avisa_y_escribe_resumen(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    monkeypatch.setattr(centinela, "escanear",
                        lambda c, e, a, **k: [centinela._anomalia("smart:HDD", "Disco HDD con errores", True, "x")])
    avisos = []
    centinela.ciclo(cfg, aviso=lambda t, titulo: avisos.append((titulo, t)), ahora=datetime(2026, 12, 9, 12))
    assert avisos and avisos[0][0] == "MiSistema: anomalía" and "Disco HDD" in avisos[0][1]
    assert "!! Disco HDD" in (tmp_path / "anomalias.txt").read_text(encoding="utf-8")
    avisos.clear()
    centinela.ciclo(cfg, aviso=lambda t, titulo: avisos.append(t), ahora=datetime(2026, 12, 9, 12, 10))
    assert avisos == []  # mismo problema 10 min después: no spamea


def test_aviso_dice_que_arreglo_primero():
    t = centinela.texto_aviso([centinela._anomalia("x", "Disco malo", True, "cámbialo")], ["Ollama arrancado"])
    assert t == "✔ Ollama arrancado\n⚠ Disco malo → cámbialo"


def test_ciclo_no_avisa_lo_que_ya_quedo_arreglado(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    monkeypatch.setattr(centinela, "escanear", lambda c, e, a, **k: [centinela._anomalia("ollama", "caído", auto="ollama")])
    monkeypatch.setattr(centinela, "resolver_solo", lambda *a, **k: (["Ollama arrancado"], {"ollama"}))
    avisos = []
    anomalias, nuevas, hechos = centinela.ciclo(cfg, aviso=lambda t, titulo: avisos.append((titulo, t)),
                                                ahora=datetime(2026, 12, 9, 12))
    assert anomalias == [] and nuevas == []
    assert avisos == [("MiSistema arregló algo", "✔ Ollama arrancado")]


def test_jugando_revisa_ligero_y_solo_libera_memoria(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    vistas = {}

    def escanear(c, e, a, en_juego=False):
        vistas["en_juego"] = en_juego
        return [centinela._anomalia("temp_gpu", "GPU 90 °C", True, auto="memoria"),
                centinela._anomalia("smart:HDD", "errores", True, auto="respaldo", datos={"disco": "HDD"})]
    monkeypatch.setattr(centinela, "escanear", escanear)
    corridas = []
    monkeypatch.setattr(centinela, "ACCIONES", {"memoria": lambda c, g: corridas.append("memoria") or (False, "Memoria: libre"),
                                                "respaldo": lambda c, g: corridas.append("respaldo") or (False, "x")})
    from luna.herramientas import sistema
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    centinela.ciclo(cfg, aviso=None, ahora=datetime(2026, 12, 9, 12), en_juego=True)
    assert vistas["en_juego"] and corridas == []  # jugando no se piensa: sin una decisión previa de Ollama no se toca nada
    dice = {"por_que": "x", "fecha": "2026-12-09T11:00:00"}
    centinela.guardar_estado(cfg, {"decisiones": {"temp_gpu": {"que": "memoria", **dice}, "smart:HDD": {"que": "respaldo", **dice}}})
    centinela.ciclo(cfg, aviso=None, ahora=datetime(2026, 12, 9, 12), en_juego=True)
    assert corridas == ["memoria"]  # el respaldo espera a que termines de jugar


def test_escanear_jugando_no_revisa_panel_ni_espacio(tmp_path, monkeypatch):
    for f in ("temperaturas", "discos", "eventos_nuevos", "servicios"):
        monkeypatch.setattr(centinela, f, lambda *a, **k: [])
    monkeypatch.setattr(centinela, "panel", lambda c: [centinela._anomalia("panel:widgets", "Rainmeter cerrado")])
    monkeypatch.setattr(centinela, "espacio", lambda c: [centinela._anomalia("espacio:C", "lleno")])
    assert centinela.escanear(_cfg(tmp_path), {}, en_juego=True) == []


def test_informe_pone_primero_el_disco_danado():
    cfg = {"sensores": {"umbrales": {"gpu_temp_c": 85, "ram_pct": 90, "disco_libre_pct": 10}}}
    s = informe._sugerencia(cfg, [(False, "Rainmeter no está corriendo")], None, {},
                            [{"nombre": "APPLE HDD", "ReadErrorsUncorrected": 952}])
    assert s.startswith("Disco APPLE HDD: 952 errores")


@pytest.mark.skipif(os.name != "nt", reason="usa PowerShell")
@pytest.mark.parametrize("cual", ["centinela", "salud"])
def test_la_grabacion_de_xbox_apagada_no_es_falla(tmp_path, monkeypatch, cual):
    """2026-12-27: Luna apaga GameDVR; su servicio sin arrancar salía como grave. Otro servicio sí debe salir."""
    from luna import salud
    falso = r"""
function Get-WinEvent {
  foreach ($m in 'El servicio Servicio de usuario de difusión y GameDVR_197128 no pudo iniciarse', 'El servicio Audio no pudo iniciarse') {
    [pscustomobject]@{ProviderName='Service Control Manager'; Id=7000; Message=$m; TimeCreated=Get-Date} }
}
"""
    real = salud._ps
    monkeypatch.setattr(salud, "_ps", lambda s, **k: real(falso + s, **k))
    if cual == "centinela":
        r = [a["texto"] for a in centinela.eventos_nuevos(_cfg(tmp_path), {}, datetime.now())]
    else:
        r = salud.eventos()
        assert "Audio" in r[0]
    assert len(r) == 1 and "1 vez" in r[0]
