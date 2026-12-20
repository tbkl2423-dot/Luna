from luna import tecla_windows as t


def test_solo_tecla_windows_y_solo_con_juego():
    b = set()
    assert not t.decidir(0x41, True, lambda: True, b)            # una letra nunca
    assert not t.decidir(t.VK_LWIN, True, lambda: False, b)      # fuera del juego pasa
    assert not t.decidir(t.VK_LWIN, False, lambda: True, b)      # se apretó fuera: se suelta normal
    assert t.decidir(t.VK_LWIN, True, lambda: True, b)           # en el juego: bloqueada
    assert t.decidir(t.VK_LWIN, False, lambda: False, b)         # y su soltar también (si no, abre Inicio)
    assert b == set()


def test_reconoce_minecraft_java_sin_bloquear_otras_apps_java(monkeypatch):
    from types import SimpleNamespace

    from luna import nucleo, vigia

    cfg = nucleo.cargar_config()
    argumentos = {10: ["javaw.exe", "net.minecraft.client.main.Main"], 11: ["javaw.exe", "OtroPrograma"]}
    monkeypatch.setattr(vigia.psutil, "Process", lambda pid: SimpleNamespace(cmdline=lambda: argumentos[pid]))
    assert vigia.es_juego(cfg, "javaw.exe", r"C:\Java\bin\javaw.exe", 10)
    assert not vigia.es_juego(cfg, "javaw.exe", r"C:\Java\bin\javaw.exe", 11)
