"""nucleo.chat: el respaldo en CPU tiene más tiempo que el modelo en GPU (un 12B en CPU no cabe en 120 s)."""
from luna import nucleo


def _capturar(monkeypatch):
    visto = {}

    def falso(cfg, ruta, datos=None, timeout=120):
        visto["timeout"], visto["datos"] = timeout, datos
        return {"message": {"content": "ok"}}

    monkeypatch.setattr(nucleo, "_ollama", falso)
    return visto


def test_gpu_usa_120_s(monkeypatch):
    visto = _capturar(monkeypatch)
    assert nucleo.chat({}, "m", "s", "u") == "ok"
    assert visto["timeout"] == 120
    assert "num_gpu" not in visto["datos"]["options"]


def test_cpu_usa_timeout_largo_y_configurable(monkeypatch):
    visto = _capturar(monkeypatch)
    nucleo.chat({}, "m", "s", "u", cpu=True)
    assert visto["timeout"] == 600 and visto["datos"]["options"]["num_gpu"] == 0
    nucleo.chat({"timeout_cpu_s": 900}, "m", "s", "u", cpu=True)
    assert visto["timeout"] == 900
