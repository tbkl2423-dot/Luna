"""2026-12-27: otro hilo de Luna pisa p.info durante la espera de sensores.procesos (KeyError 'memory_info').
psutil.process_iter reutiliza los mismos Process entre hilos."""
from types import SimpleNamespace

from luna import sensores


class Proceso:
    def __init__(self, pid, nombre, mb):
        self.pid = pid
        self.info = {"name": nombre, "memory_info": SimpleNamespace(rss=mb * 2 ** 20)}

    def cpu_percent(self, intervalo=None):
        return 0.0


def test_procesos_no_pierde_datos_si_otro_hilo_pide_otra_cosa(monkeypatch):
    ps = [Proceso(10, "chico.exe", 50), Proceso(11, "grande.exe", 200)]

    def espera(s):
        for p in ps:
            p.info = {"name": p.info["name"], "exe": "C:/x.exe"}

    monkeypatch.setattr(sensores.psutil, "process_iter", lambda attrs: iter(ps))
    monkeypatch.setattr(sensores.time, "sleep", espera)
    por_ram, por_cpu = sensores.procesos(5)
    assert [(f["nombre"], f["ram_mb"]) for f in por_ram] == [("grande.exe", 200), ("chico.exe", 50)]
    assert len(por_cpu) == 2
