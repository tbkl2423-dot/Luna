"""Primer arranque (2026-12-16): equipo, avance/ETA, apps por tipo, drivers, ordenar, duplicados."""
import json
import os
import time
from types import SimpleNamespace

import pytest

from luna import drivers, equipo, nucleo, ordenar, primer_arranque as pa


def _wmi(chasis, fab="MSI", placa="Micro-Star B550M", gpu="NVIDIA GeForce RTX 4060 Ti", cpu="AMD Ryzen 7"):
    return {"fabricante": fab, "modelo": "X", "placa": placa, "chasis": chasis, "cpu": cpu, "nucleos": 8,
            "gpus": [{"nombre": gpu, "driver": "32.0.16.1088", "fecha": "07/21/2026 18:00:00"}]}


def test_laptop_por_bateria_o_chasis():
    assert equipo.tipo([3], bateria=None) == "escritorio"
    assert equipo.tipo([10], bateria=None) == "laptop"
    assert equipo.tipo([3], bateria=object()) == "laptop"


def test_laptop_no_lleva_cosas_de_escritorio_y_viceversa():
    esc = equipo.leer(_wmi([3]), bateria=False, vram_mb=8000)
    lap = equipo.leer(_wmi([10], fab="Dell Inc.", placa="Dell 0XYZ", cpu="Intel Core i7"), bateria=object(),
                      vram_mb=4000)
    n_esc = " ".join(n for n, _ in pa.apps_para(esc))
    n_lap = " ".join(n for n, _ in pa.apps_para(lap))
    assert "FanControl" in n_esc and "OpenRGB" in n_esc and "Dell" not in n_esc
    assert "FanControl" not in n_lap and "OpenRGB" not in n_lap and "Dell" in n_lap and "Intel" in n_lap


def test_diseno_norbanner_por_equipo():
    lap = equipo.leer(_wmi([10], gpu="Intel UHD"), bateria=object(), vram_mb=0)
    assert "estado" in pa.diseno_norbanner(lap)["mostrar"]
    assert pa.diseno_norbanner(lap)["ajustes"]["appearance.performance"] == "max"
    esc = equipo.leer(_wmi([3]), bateria=False, vram_mb=8000)
    assert pa.diseno_norbanner(esc)["ajustes"]["appearance.performance"] == "balanced"


def test_moon_nuevo_lleva_la_barra_abajo_y_las_apps_encima():
    """2026-12-22: en una PC nueva salía como el original, con la barra a un lado y las ventanas junto a ella."""
    from luna.herramientas import norbanner
    original = {"bar": {"side": "left", "centered": False, "persistent": True, "entries": []},
                "border": {"thickness": 10.0, "rounding": 25.0}, "general": {"reserveSpace": True},
                "launcher": {"side": "bottom"}, "appearance": {"performance": "balanced", "neonFrame": True}, "desktop": {}}
    assert pa.es_diseno_del_autor(original)
    esc = equipo.leer(_wmi([3]), bateria=False, vram_mb=8000)
    d = norbanner.con_general(original, pa.diseno_norbanner(esc))
    assert d["bar"]["side"] == "bottom" and d["bar"]["persistent"] and d["general"]["reserveSpace"] is False
    assert d["border"]["thickness"] == 2.0 and d["appearance"]["neonFrame"] is False
    assert not pa.es_diseno_del_autor(d)
    mio = {**original, "bar": {**original["bar"], "persistent": False}}  # lo que el usuario cambió se respeta
    assert not pa.es_diseno_del_autor(mio)


def test_primer_arranque_descarga_las_bases_antes_de_crear_modelos(monkeypatch):
    cfg = nucleo.cargar_config()
    instalados = set()
    descargas = []
    alias = []

    def pull(nombre, avance, url):
        assert url == cfg["ollama_url"]
        avance(0.5)
        descargas.append(nombre)
        instalados.add(nombre + ":latest" if ":" not in nombre else nombre)

    def crear(config, ruta, datos, timeout):
        assert config is cfg and ruta == "/api/create"
        assert datos["from"] in descargas
        alias.append(datos["model"])
        instalados.add(datos["model"] + ":latest" if ":" not in datos["model"] else datos["model"])

    monkeypatch.setattr(nucleo, "modelos_instalados", lambda config: list(instalados))
    monkeypatch.setattr(nucleo, "_ollama", crear)
    monkeypatch.setattr(pa, "_bajar_modelo", pull)
    progreso = []
    pa._modelos_ok(cfg, lambda frac, mensaje: progreso.append(frac))
    assert descargas == ["bge-m3", "gemma4:12b", "gemma4:e4b", "qwen3.5:9b"]
    assert alias == ["bge-m3-cpu", "gemma4:12b-luna-cpu", "qwen3.5:9b-codigo"]
    assert progreso == sorted(progreso)
    assert pa._modelos_ok(cfg, lambda *args: None) == "Los modelos de IA ya estaban."


def test_avance_porcentaje_y_eta(tmp_path):
    reloj = SimpleNamespace(t=0.0)
    av = pa.Avance([("a", "A", 100), ("b", "B", 300)], tmp_path / "av.json", reloj=lambda: reloj.t)
    av.empezar(0, "A")
    reloj.t = 200  # va el doble de lento de lo estimado
    av(1.0)
    d = json.loads((tmp_path / "av.json").read_text(encoding="utf-8"))
    assert d["pct"] == 25 and round(d["eta_s"]) == 600 and d["paso"] == "A"
    av.escribir(fin=True)
    assert json.loads((tmp_path / "av.json").read_text(encoding="utf-8"))["pct"] == 100


def test_drivers_no_baja_video_viejo_ni_nvidia_de_windows_update():
    gpus = [{"nombre": "AMD Radeon", "fecha": "07/21/2026 18:00:00"}]
    of = [{"id": "1", "clase": "Display", "fecha": "2026-05-01", "titulo": "AMD"},
          {"id": "2", "clase": "Display", "fecha": "2026-09-01", "titulo": "AMD"},
          {"id": "3", "clase": "Net", "fecha": "2025-01-01", "titulo": "Realtek"}]
    inst, salt = drivers.elegir(of, gpus)
    assert [d["id"] for d in inst] == ["2", "3"] and salt[0][0]["id"] == "1"
    nv = [{"nombre": "NVIDIA GeForce RTX 4060 Ti", "fecha": "01/01/2020"}]
    inst, salt = drivers.elegir([{"id": "9", "clase": "Display", "fecha": "2026-12-01", "titulo": "NVIDIA Display",
                                  "fabricante": "NVIDIA"}], nv)
    assert not inst and "nvidia.com" in salt[0][1]


def test_nvidia_solo_version_de_la_lista_y_espera_sin_internet():
    nv = {"componente": "RTX", "instalada": "610.88",
          "nuevas": [{"version": "621.47", "fecha": "dic"}, {"version": "621.40", "fecha": "nov"}]}
    elige = lambda dec, ver: (lambda p: drivers.VeredictoNvidia(decision=dec, version=ver, motivo="m"))  # noqa: E731
    v, _ = drivers.investigar_nvidia({}, nv, buscar=lambda q: "reportes", preguntar=elige("INSTALAR", "621.40"))
    assert v["version"] == "621.40"
    v, m = drivers.investigar_nvidia({}, nv, buscar=lambda q: "reportes", preguntar=elige("INSTALAR", "999.99"))
    assert v is None and "lista oficial" in m
    v, m = drivers.investigar_nvidia({}, nv, buscar=lambda q: "", preguntar=elige("INSTALAR", "621.47"))
    assert v is None and "a ciegas" in m


def test_ordenar_solo_sueltos_y_se_deshace(tmp_path, monkeypatch):
    monkeypatch.setattr(ordenar, "REGISTRO", tmp_path / "ordenado.json")
    cs = {k: tmp_path / k for k in ("escritorio", "descargas", "documentos", "imagenes", "videos", "musica")}
    for p in cs.values():
        p.mkdir()
    viejo = time.time() - 3600
    archivos = {"descargas/foto.jpg": 1, "descargas/setup.exe": 1, "escritorio/app.exe": 1, "escritorio/x.lnk": 1,
                "escritorio/carta.docx": 1, "imagenes/ya.png": 1, "descargas/nuevo.pdf": 0}
    for rel, es_viejo in archivos.items():
        f = tmp_path / rel
        f.write_text("x")
        if es_viejo:
            os.utime(f, (viejo, viejo))
    (cs["descargas"] / "sub").mkdir()
    (cs["descargas"] / "sub" / "dentro.jpg").write_text("x")
    plan = ordenar.plan_ordenar(cs)
    movs = {os.path.relpath(m["de"], tmp_path): os.path.relpath(m["a"], tmp_path) for m in plan}
    assert movs == {os.path.join("descargas", "foto.jpg"): os.path.join("imagenes", "foto.jpg"),
                    os.path.join("descargas", "setup.exe"): os.path.join("descargas", "Instaladores", "setup.exe"),
                    os.path.join("escritorio", "carta.docx"): os.path.join("documentos", "carta.docx")}
    (cs["imagenes"] / "foto.jpg").write_text("otra")  # choca el nombre: no se pisa
    movidos, _ = ordenar.mover(plan)
    assert (cs["imagenes"] / "foto (2).jpg").exists() and (cs["imagenes"] / "foto.jpg").read_text() == "otra"
    ordenar.deshacer()
    assert (cs["descargas"] / "foto.jpg").exists() and (cs["escritorio"] / "carta.docx").exists()


def test_duplicados_queda_el_de_su_biblioteca(tmp_path):
    cs = {"imagenes": tmp_path / "img", "descargas": tmp_path / "dl"}
    for p in cs.values():
        p.mkdir()
    datos = b"a" * 300_000
    (cs["descargas"] / "foto.jpg").write_bytes(datos)
    (cs["imagenes"] / "foto.jpg").write_bytes(datos)
    (cs["descargas"] / "otra.jpg").write_bytes(b"b" * 300_000)  # mismo tamaño, otro contenido
    g = ordenar.duplicados(cs)
    assert len(g) == 1 and g[0]["queda"] == str(cs["imagenes"] / "foto.jpg")
    assert g[0]["quitar"] == [str(cs["descargas"] / "foto.jpg")]


# ---------------------------------------------------------------- 2026-12-20: prueba en otra PC (Windows LTSC)
def test_diagnostico_cuenta_problemas_sin_typeerror():
    texto = "- FALLA el disco\n- todo bien\n  - ERROR de red\nPROBLEMA sin guion"
    assert pa.contar_problemas(texto) == ["- FALLA el disco", "  - ERROR de red"]


def test_duplicados_cuenta_solo_lo_que_de_verdad_fue_a_la_papelera(monkeypatch):
    from luna import limpieza
    vistos = []
    monkeypatch.setattr(pa, "bitacora", lambda *a, **k: vistos.append(a[1]))
    monkeypatch.setattr(limpieza, "a_papelera", lambda rutas, admin: "A la Papelera: a\nNo se pudo: b (en uso)")
    st = {"aprobar": {"duplicados": [{"quitar": ["a", "b"], "queda": "c", "bytes": 1}]}}
    texto = pa.aplicar_aprobados({}, st, {"duplicados": [0]})
    assert "1 duplicado(s) a la Papelera" in texto and "1 no se pudieron" in texto and vistos == ["falló"]
    vistos.clear()
    assert "no marcaste nada" in pa.aplicar_aprobados({}, st, {}) and vistos == ["cancelado"]


def test_pregunta_en_la_pantalla_y_sin_pantalla(tmp_path):
    import threading
    av = pa.Avance([("a", "A", 10)], tmp_path / "avance.json")
    assert pa.preguntar(av, {"titulo": "t"}, defecto={"boton": "nada"}) == {"boton": "nada"}  # sin pantalla
    av.vivo.write_text("x")

    def pantalla():
        for _ in range(40):
            time.sleep(0.1)
            d = json.loads(av.ruta.read_text(encoding="utf-8"))
            if d.get("pregunta"):
                av.respuesta.write_text(json.dumps({"id": d["pregunta"]["id"], "boton": "aplicar",
                                                    "elegidos": {"duplicados": [0]}}), encoding="utf-8")
                return
    threading.Thread(target=pantalla).start()
    r = pa.preguntar(av, {"titulo": "t"}, defecto={"boton": "nada"})
    assert r["boton"] == "aplicar" and r["elegidos"] == {"duplicados": [0]}
    assert json.loads(av.ruta.read_text(encoding="utf-8"))["pregunta"] is None


def test_paso_que_devuelve_false_es_fallo():
    st = {"resultados": {"base": {"ok": False, "texto": "x"}, "equipo": {"ok": True, "texto": "y"}}}
    assert pa.fallidos(st) == ["Instalando las tareas de Luna y configurando los ventiladores"]


def test_luna_y_su_ollama_nunca_bajan_de_prioridad():
    from luna import procesos
    cfg = nucleo.cargar_config()
    assert procesos.intocable("llama-server.exe", r"c:\users\x\appdata\local\programs\ollama\lib\llama-server.exe", cfg)
    assert procesos.intocable("claude.exe", r"c:\users\x\.local\bin\claude.exe", cfg)
    assert not procesos.intocable("brave.exe", r"c:\program files\brave\brave.exe", cfg)


def test_nvidia_de_windows_update_si_no_se_pudo_investigar():
    nv = [{"nombre": "NVIDIA GeForce RTX 2060", "fecha": "01/01/2024"}]
    of = [{"id": "9", "clase": "Display", "fecha": "2026-12-01", "titulo": "NVIDIA Display", "fabricante": "NVIDIA"}]
    assert not drivers.elegir(of, nv)[0]
    assert [d["id"] for d in drivers.elegir(of, nv, nvidia_de_windows_update=True)[0]] == ["9"]


def test_restos_no_toca_componentes_compartidos_ni_lo_de_juegos_instalados():
    from luna import limpieza
    assert any("cef".startswith(s) for s in limpieza.SISTEMA)
    assert limpieza._raiz_nombre("minecraftinstaller") == limpieza._raiz_nombre("minecraftlauncher") == "minecraft"


# ---------------------------------------------------------------- 2026-12-20: uso del equipo, drivers sí o sí
def test_uso_se_pregunta_en_la_pantalla_y_sin_pantalla_usa_lo_de_siempre(tmp_path):
    import threading
    av = pa.Avance([("a", "A", 10)], tmp_path / "avance.json")
    e = {"tipo": "escritorio", "fabricante": "", "modelo": "", "cpu": "i5", "ram_gb": 16, "gpus": []}
    assert pa.preguntar_uso(av, e) == list(pa.USOS_DEFECTO)
    av.vivo.write_text("x")

    def pantalla():
        for _ in range(40):
            time.sleep(0.1)
            d = json.loads(av.ruta.read_text(encoding="utf-8"))
            if d.get("pregunta"):
                assert d["pregunta"]["grupos"][0]["clave"] == "uso"
                av.respuesta.write_text(json.dumps({"id": d["pregunta"]["id"], "boton": "ok",
                                                    "elegidos": {"uso": [2, 5]}}), encoding="utf-8")
                return
    threading.Thread(target=pantalla).start()
    assert pa.preguntar_uso(av, e) == ["oficina", "general"]


def test_ajustes_segun_equipo_y_uso():
    cat = {i: {} for i in pa.AJUSTES_SEGUROS + ("agrupar_svchost", "sin_apps_segundo_plano", "raton_sin_aceleracion")}
    gamer = {"tipo": "escritorio", "ram_gb": 16, "gpu_dedicada": True, "usos": ["juegos"]}
    r = pa.ajustes_para(gamer, cat, ["raton_sin_aceleracion"])
    assert {"modo_juego_windows", "gpu_hags", "sin_limite_energia", "agrupar_svchost", "raton_sin_aceleracion"} <= set(r)
    oficina = {"tipo": "laptop", "ram_gb": 8, "gpu_dedicada": False, "usos": ["oficina"]}
    r = pa.ajustes_para(oficina, cat, ["modo_juego_windows", "sin_apps_segundo_plano"])
    assert not set(r) & (pa.AJUSTES_DE_JUEGO | {"sin_limite_energia", "sin_apps_segundo_plano", "agrupar_svchost"})
    assert {"telemetria", "servicios_innecesarios", "sin_sugerencias"} <= set(r)
    integrada = {"tipo": "escritorio", "ram_gb": 8, "gpu_dedicada": False, "usos": ["juegos"]}
    assert "gpu_hags" not in pa.ajustes_para(integrada, cat)


def test_openrgb_solo_si_juega():
    e = {"tipo": "escritorio", "rgb_probable": True, "fabricante": "", "cpu": "AMD", "gpu_vendedores": []}
    assert any("OpenRGB" in n for n, _ in pa.apps_para({**e, "usos": ["juegos"]}))
    assert not any("OpenRGB" in n for n, _ in pa.apps_para({**e, "usos": ["oficina"]}))


def test_tarjeta_sin_driver_se_reconoce_por_su_id_pci():
    w = {"chasis": [3], "gpus": [{"nombre": "Adaptador de pantalla básico de Microsoft",
                                  "pnp": r"PCI\VEN_10DE&DEV_1F08&SUBSYS_00000000"}], "cpu": "Intel i5",
         "cpu_fab": "GenuineIntel"}
    e = equipo.leer(w, bateria=False, vram_mb=0)
    assert e["gpu_vendedores"] == ["nvidia"] and e["gpu_dedicada"] and e["gpus"] == [] and e["cpu_vendedor"] == "intel"


def test_nvidia_obligatorio_nunca_espera():
    nv = {"componente": "RTX 2060", "instalada": "560.10",
          "nuevas": [{"version": "610.88", "fecha": "2026-11"}, {"version": "600.1", "fecha": "2026-09"}]}
    buscar = lambda q: "reportes de pantallas negras"  # noqa: E731

    class V:
        decision, version, motivo = "ESPERAR", "", "todas tienen fallos"
    v, _ = drivers.investigar_nvidia({}, nv, buscar=buscar, preguntar=lambda p: V(), obligatorio=True)
    assert v["version"] == "610.88"
    assert drivers.investigar_nvidia({}, nv, buscar=buscar, preguntar=lambda p: V())[0] is None

    def sin_ia(p):
        raise TimeoutError
    assert drivers.investigar_nvidia({}, nv, buscar=buscar, preguntar=sin_ia, obligatorio=True)[0]["version"] == "610.88"


def test_drivers_todos_reintenta_y_falla_si_queda_algo_sin_driver(monkeypatch):
    import pytest
    monkeypatch.setattr(drivers, "ps", lambda s: ("", {"antes": None}))
    ofrece = [[{"id": "1", "titulo": "Realtek Audio", "clase": "Media", "fecha": "2026-01-01"}]] * 2
    monkeypatch.setattr(drivers, "buscar", lambda admin=True: ofrece.pop(0) if ofrece else [])
    llamadas = []

    def instalar(lista, admin=True):
        llamadas.append(1)
        return {"instalados": [] if len(llamadas) == 1 else ["Realtek Audio"], "reiniciar": False}
    monkeypatch.setattr(drivers, "instalar", instalar)
    monkeypatch.setattr(drivers, "sin_driver", lambda admin=True: [])
    texto, reiniciar = drivers.todos({}, [], nvidia_si=False)
    assert len(llamadas) == 2 and "1 driver(s) instalados" in texto and not reiniciar
    monkeypatch.setattr(drivers, "buscar", lambda admin=True: [])
    monkeypatch.setattr(drivers, "sin_driver", lambda admin=True: [{"nombre": "Wi-Fi", "id": "x", "codigo": 28}])
    with pytest.raises(RuntimeError, match="Wi-Fi"):
        drivers.todos({}, [], nvidia_si=False)


def test_inicio_y_edge_van_en_toda_pc_y_no_borran_lo_que_ya_cuida_la_tarea(monkeypatch):
    """2026-12-29, reel del usuario: sugerencias de Inicio y Edge en segundo plano."""
    import base64
    import json
    from pathlib import Path
    from luna import metricas
    from luna import primer_arranque as pa
    from luna.herramientas import optimizacion as o
    cfg = json.loads((Path(pa.__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    cat, nuevos = cfg["windows"]["ajustes_juego"]["catalogo"], {"inicio_sin_recomendaciones", "edge_sin_segundo_plano"}
    for usos in (["juegos"], ["oficina"]):
        assert nuevos <= set(pa.ajustes_para({"usos": usos, "tipo": "laptop"}, cat))
    registro, servicios = o.de_catalogo(cfg, sorted(nuevos))
    assert not servicios and {r["nombre"]: r["valor"] for r in registro} == {
        "StartupBoostEnabled": 0, "BackgroundModeEnabled": 0, "Start_IrisRecommendations": 0}
    visto = {}
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: ["prioridad_juegos"])
    monkeypatch.setattr(o, "datos_ps", lambda t: visto.update(t) or "")
    monkeypatch.setattr(o, "_cambios", lambda registro, servicios, extra="": visto.update(cambia=[r["nombre"] for r in registro]))
    monkeypatch.setattr(o, "archivo_estado", lambda c: "x.json")
    o.ajustes_juego(cfg, ["edge_sin_segundo_plano"])
    tarea = base64.b64decode(visto["codificado"]).decode("utf-16-le")
    assert "BackgroundModeEnabled" in tarea and "SystemResponsiveness" in tarea
    assert visto["cambia"] == ["StartupBoostEnabled", "BackgroundModeEnabled"]


def test_widgets_y_bing_van_en_toda_pc():
    from pathlib import Path
    from luna.herramientas import optimizacion as o
    cfg = json.loads((Path(pa.__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    ids = {"sin_widgets", "busqueda_sin_bing"}
    assert ids <= set(pa.ajustes_para({"usos": ["oficina"], "tipo": "laptop"}, cfg["windows"]["ajustes_juego"]["catalogo"]))
    assert {r["nombre"]: r["valor"] for r in o.de_catalogo(cfg, sorted(ids))[0]} == {
        "AllowNewsAndInterests": 0, "DisableSearchBoxSuggestions": 1}
    assert not any("xbox" in a.lower() or "gaming" in a.lower() for a in cfg["windows"]["apps_quitables"])


def test_enlace_movil_solo_se_quita_si_dijo_que_no_lo_usa(monkeypatch):
    from luna import herramientas, optimizar, perfiles
    from luna.herramientas import optimizacion
    monkeypatch.setattr(optimizacion, "apps_instaladas", lambda c: [pa.TELEFONO, "Microsoft.BingNews"])

    class Av:
        def pantalla_viva(self):
            return True
    for boton, quita in (("no", True), ("si", False), (None, False)):
        monkeypatch.setattr(pa, "preguntar", lambda *a, b=boton, **k: {"boton": b} if b else None)
        assert pa.preguntar_telefono(Av(), {}) is quita
    quitadas = []
    monkeypatch.setattr(perfiles, "aplicar", lambda *a, **k: "ok")
    monkeypatch.setattr(pa, "requiere_ollama", lambda c: (_ for _ in ()).throw(RuntimeError("sin IA")))
    monkeypatch.setattr(optimizar, "aplicar", lambda *a, **k: "ok")
    monkeypatch.setattr(herramientas, "ejecutar", lambda c, ctx, a, origen: quitadas.append(a["args"].get("apps")) or "ok")
    monkeypatch.setattr(pa, "ps", lambda s: ("ok", None))
    monkeypatch.setattr(pa, "como_admin", lambda s: ("ok", None))
    monkeypatch.setattr(pa, "_temporales", lambda: "ok")
    for e in ({"usos": ["juegos"]}, {"usos": ["juegos"], "sin_telefono": True}):
        pa._optimizar({"windows": {"ajustes_juego": {"catalogo": {}}}}, None, e, solo_windows=True)
    assert [q for q in quitadas if q] == [["Microsoft.BingNews"], [pa.TELEFONO, "Microsoft.BingNews"]]


def test_los_componentes_deciden_los_ajustes(monkeypatch):
    """2026-12-29: lo mismo al instalar, en `luna optimizar` y en «configura mi PC»."""
    from pathlib import Path
    from luna import metricas
    cfg = json.loads((Path(pa.__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    cat = cfg["windows"]["ajustes_juego"]["catalogo"]
    potente = {"tipo": "escritorio", "ram_gb": 16, "gpu_dedicada": True}
    for modesta in ({"tipo": "laptop", "ram_gb": 8, "gpu_dedicada": True}, {"tipo": "escritorio", "ram_gb": 32, "gpu_dedicada": False}):
        assert "efectos_ligeros" in pa.ajustes_para({**modesta, "usos": ["oficina"]}, cat)
        assert "efectos_ligeros" in equipo.segun_componentes(modesta, [], cat)
    # en una potente no entra ni aunque lo elija el modelo; sin poder leer el equipo, tampoco
    assert "efectos_ligeros" not in pa.ajustes_para(potente, cat, ["efectos_ligeros"])
    assert "efectos_ligeros" not in pa.ajustes_para({}, cat)
    laptop = {"tipo": "laptop", "ram_gb": 16, "gpu_dedicada": False}
    assert not {"gpu_hags", "sin_limite_energia"} & set(equipo.segun_componentes(laptop, list(cat), cat))
    monkeypatch.setattr(metricas, "windows_puestos", lambda c: [])
    assert "efectos_ligeros" not in metricas._manual_windows(cfg, potente)
    assert "gpu_hags" not in metricas._manual_windows(cfg, laptop) and "CONVIENE" in metricas._manual_windows(cfg, laptop)
    d = metricas.Decision(lo_medido="x", args={"ajustes": ["efectos_ligeros"]}, por_que="x")
    assert "componentes" in metricas._revisar("ajustes_juego", d, cfg, [], potente)[1]
    assert metricas._revisar("ajustes_juego", d, cfg, [], laptop)[0]


def test_intel_arc_es_dedicada_y_la_integrada_no():
    def dedicada(nombre):
        return equipo.leer({"chasis": [3], "gpus": [{"nombre": nombre}]}, bateria=False, vram_mb=0)["gpu_dedicada"]
    assert dedicada("Intel(R) Arc(TM) A770 Graphics") and dedicada("Intel(R) Arc(TM) B580 Graphics")
    assert not dedicada("Intel(R) Arc(TM) Graphics") and not dedicada("Intel(R) UHD Graphics 630")


def test_menus_rapidos_se_pone_al_instalar():
    """2026-12-29: 100 ms y no 0, para que los submenús no se abran al rozarlos."""
    from pathlib import Path
    cfg = json.loads((Path(pa.__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    cat = cfg["windows"]["ajustes_juego"]["catalogo"]
    r = cat["menus_rapidos"]["registro"][0]
    assert (r["nombre"], r["valor"], r["tipo"]) == ("MenuShowDelay", "100", "String")
    assert "menus_rapidos" in pa.ajustes_para({"tipo": "laptop", "ram_gb": 8, "gpu_dedicada": False, "usos": ["oficina"]}, cat)


@pytest.mark.skipif(os.name != "nt", reason="PowerShell de Windows")
def test_optimizar_no_dice_que_puso_lo_que_windows_no_dejo(tmp_path, monkeypatch):
    """2026-12-29: anotaba los Widgets como reaplicados en cada inicio y no quedaban. Registro y servicios de mentira."""
    import subprocess
    from luna import optimizar
    from luna.herramientas import optimizacion as o
    estado = tmp_path / "optimizar.json"
    datos = {"r": [["HKCU:\\X", "Deja", 1, "DWord"], ["HKCU:\\X", "Bloqueado", 0, "DWord"]], "s": {"Si": "Manual", "No": "Manual"}}
    falsos = r"""
$global:reg = @{}; $global:srv = @{ Si = 'Automatic'; No = 'Automatic' }
function Test-Path { param($Path) $Path -like '*.json' -and [IO.File]::Exists($Path) }
function New-Item { }
function Get-ItemProperty { param($Path, $Name) [pscustomobject]@{ $Name = $global:reg[$Name] } }
function New-ItemProperty { [CmdletBinding()] param($Path, $Name, $Value, $PropertyType, [switch]$Force)
  if ($Name -eq 'Bloqueado') { Write-Error 'Acceso denegado' } else { $global:reg[$Name] = $Value } }
function Get-Service { param($Name) [pscustomobject]@{ StartType = $global:srv[$Name] } }
function Set-Service { param($Name, $StartupType) if ($Name -ne 'No') { $global:srv[$Name] = $StartupType } }
"""
    script = tmp_path / "t.ps1"
    script.write_text(falsos + o.REVISAR_PS.replace("__ARCHIVO__", str(estado)).replace("__DATOS__", json.dumps(datos)),
                      encoding="utf-8-sig")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], check=True, timeout=60)
    d = json.loads(estado.read_text(encoding="utf-8-sig"))
    assert d["reaplicados"] == ["Deja: '' -> '1'", "servicio Si: Automatic -> Manual"]
    assert d["no_quedaron"] == ["Bloqueado: sigue en ''", "servicio No: sigue en Automatic"]
    monkeypatch.setattr(optimizar, "archivo_estado", lambda c: estado)
    texto = optimizar.novedades({}, "2026-01-01T00:00:00")
    assert "volvió a poner: Deja" in texto and "no dejó poner estos ajustes: Bloqueado" in texto
