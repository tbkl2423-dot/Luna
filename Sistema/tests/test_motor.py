"""Un solo sistema (2026-12-21): motor recortado, escáneres y Moon conectados al modelo. Todo en carpetas de prueba."""
import pytest

from luna import cerebro, motor, panel_luna, registros_ia

CFG = {"cerebro": {"activo": True, "modelo": "m"}, "ollama_url": "http://127.0.0.1:9"}


@pytest.fixture
def ollama(tmp_path, monkeypatch):
    lib = tmp_path / "Ollama" / "lib" / "ollama"
    for d in ("cuda_v12", "cuda_v13", "rocm_v7_1", "vulkan"):
        (lib / d).mkdir(parents=True)
        (lib / d / "x.dll").write_bytes(b"x")
    (lib / "llama-server.exe").write_bytes(b"x")
    acceso = tmp_path / "Ollama.lnk"
    acceso.write_bytes(b"x")
    monkeypatch.setattr(motor, "_lib", lambda cfg: lib)
    monkeypatch.setattr(motor, "_acceso", lambda: acceso)
    monkeypatch.setattr(motor, "_guardado", lambda: tmp_path / "Respaldos")
    monkeypatch.setattr(motor, "_tarjetas", lambda: [(610.0, 8.9)])
    from luna import equipo_ia, ollama_vida
    from luna.herramientas import sistema
    monkeypatch.setattr(ollama_vida, "al_pedir", lambda cfg: True)
    monkeypatch.setattr(equipo_ia, "ajustes", lambda cfg: {"modelo": "m"})
    monkeypatch.setattr(sistema, "bitacora", lambda *a, **k: None)
    return lib


def _hay(lib):
    return sorted(d.name for d in lib.iterdir() if d.is_dir())


@pytest.mark.parametrize("tarjetas,queda", [
    ([(610.0, 8.9)], "cuda_v13"), ([(560.0, 8.9)], "cuda_v12"), ([(610.0, 6.1)], "cuda_v12"),
    ([], None), ([(610.0, 8.9), (610.0, 6.1)], None)])
def test_motor_segun_la_tarjeta(tarjetas, queda):
    assert motor.motor_de(tarjetas) == queda


def test_sin_permiso_no_mueve_nada(ollama):
    texto, _ = motor.recortar(CFG, lambda: False)
    assert "Cancelado" in texto and len(_hay(ollama)) == 4 and motor._acceso().is_file()


def test_recorta_y_regresa(ollama):
    assert motor.recortar(CFG, lambda: True)[1]
    assert _hay(ollama) == ["cuda_v13"] and not motor._acceso().exists() and (ollama / "llama-server.exe").is_file()
    assert "No hay partes de más" in motor.estado(CFG)
    assert motor.restaurar(CFG, lambda: True)[1]
    assert len(_hay(ollama)) == 4 and motor._acceso().is_file() and not motor._leer_registro()


def test_ollama_en_otro_disco_se_guarda_en_ese_disco(ollama, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(motor, "_guardado", lambda: motor.Path("Z:/Respaldos"))
    assert motor._carpeta_para(ollama / "vulkan") == tmp_path / "Local" / "Luna" / "motor-ollama"
    assert motor._carpeta_para(motor._acceso()) == motor.Path("Z:/Respaldos")  # un archivo sí cambia de disco


def test_sin_nvidia_o_sin_el_motor_bueno_no_toca_los_motores(ollama, monkeypatch):
    monkeypatch.setattr(motor, "_tarjetas", lambda: [])
    assert motor.sobra(CFG) == (None, [motor._acceso()])
    monkeypatch.setattr(motor, "_tarjetas", lambda: [(610.0, 8.9)])
    (ollama / "cuda_v13").rename(ollama.parent / "otro")
    assert motor.sobra(CFG)[1] == [motor._acceso()]


def test_una_carpeta_en_uso_se_queda_entera(ollama, monkeypatch):
    real = motor.os.rename

    def rename(a, b):
        if str(a).endswith("vulkan"):
            raise PermissionError(13, "en uso")
        real(a, b)
    monkeypatch.setattr(motor.os, "rename", rename)
    texto, bien = motor.recortar(CFG, lambda: True)
    assert not bien and "vulkan" in texto and _hay(ollama) == ["cuda_v13", "vulkan"]


def test_ollama_pide_el_recorte_y_el_plan_se_repite(ollama):
    r = cerebro._sistema_grande("motor_recortar", "quita lo que no sirve", CFG, lambda: False)
    assert r["plan"] == {"dominio": "sistema", "area": "motor_recortar", "pedido": "quita lo que no sirve"}
    assert len(_hay(ollama)) == 4
    assert cerebro.repetir_plan(r["plan"], CFG, lambda: True)["aprobado"] and _hay(ollama) == ["cuda_v13"]


def test_moon_muestra_el_motor(monkeypatch):
    monkeypatch.setattr(motor, "linea", lambda cfg: "Motor de Luna: listo.")
    monkeypatch.setattr(panel_luna, "leer_estado", lambda: {})
    monkeypatch.setattr(panel_luna, "perfil_norbanner", lambda: "balanced")
    monkeypatch.setattr(panel_luna, "modo_plan", lambda cfg: "normal")
    e = panel_luna.estado(CFG)
    assert e["texto"].endswith("Motor de Luna: listo.") and e["motor"] == "Motor de Luna: listo."


def test_el_modelo_ve_moon_y_los_escaneres(monkeypatch):
    lee = next(h["function"] for h in cerebro._herramientas({}) if h["function"]["name"] == "leer_registros")
    assert {"aplicaciones", "moon", "motor", "perifericos", "marcas", "red", "uso"} <= set(lee["parameters"]["properties"]["cual"]["enum"])
    from luna import uso
    monkeypatch.setattr(uso, "registrado", lambda cfg: [
        {"nombre": "Fondo", "foco_min": 0, "minutos": 900, "ultima": "2026-12-21T10:00:00"},
        {"nombre": "Juego", "foco_min": 120, "minutos": 130, "ultima": "2026-12-21T10:00:00"}])
    texto = registros_ia.leer(CFG, "uso")
    assert "Juego" in texto and "2.0 h" in texto and "Fondo" not in texto
