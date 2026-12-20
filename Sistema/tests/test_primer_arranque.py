"""Primer arranque (2026-12-16): equipo, avance/ETA, apps por tipo, drivers, ordenar, duplicados."""
import json
import os
import time
from types import SimpleNamespace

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
    assert pa.diseno_norbanner(esc) == {"ajustes": {"appearance.performance": "balanced"}}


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
