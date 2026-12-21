"""Prueba de FPS (2026-12-09): lectura del CSV de PresentMon, resumen y qué peticiones la disparan."""
import re

from luna import fps


def test_resumen_promedio_y_1pc_bajo():
    ms = [10.0] * 99 + [50.0]  # 99 cuadros a 100 FPS y un tirón de 50 ms
    r = fps.resumen(ms)
    assert r["cuadros"] == 100 and r["fps_1pc_bajo"] == 20.0
    assert r["fps"] == round(1000 * 100 / (990 + 50), 1)
    assert fps.resumen([]) is None


def test_lee_csv_v2_con_qpc(tmp_path):
    f = tmp_path / "pm.csv"
    f.write_text("Application,ProcessID,CPUStartQPC,FrameTime\n"
                 "FortniteClient-Win64-Shipping.exe,1,100000000,8.3\n"
                 "otro.exe,2,100000001,5\n"
                 "FortniteClient-Win64-Shipping.exe,1,100000100,NA\n", encoding="utf-8")
    assert fps.leer_cuadros(f, "fortniteclient-win64-shipping.exe") == [(100000000.0, 8.3)]


def test_lee_csv_presentmon_26_en_ms(tmp_path):
    f = tmp_path / "pm.csv"
    f.write_text("Application,ProcessID,TimeInMs,MsBetweenPresents,CPUStartTimeInMs\n"
                 "FortniteClient-Win64-Shipping.exe,1,65.5,8.5,61500.0\n", encoding="utf-8")
    assert fps.leer_cuadros(f, "FortniteClient-Win64-Shipping.exe") == [(61.5, 8.5)]


def test_peticiones():
    p = re.compile(fps.PEDIDO)
    assert p.search("mide los fps de fortnite con y sin modo juego")
    assert p.search("prueba los cuadros por segundo")
    assert not p.search("pon la barra transparente")


def test_lee_csv_de_presentmon_redirigido_por_powershell(tmp_path):
    f = tmp_path / "pm.csv"
    f.write_text("Application,ProcessID,SwapChainAddress,CPUStartTimeInMs,MsBetweenPresents\n"
                 "javaw.exe,32,0x0,1050,4.0\n"
                 "javaw.exe,33,0x0,1050,16.0\n", encoding="utf-16")
    assert fps.leer_cuadros(f, "javaw.exe", pid=32, cadena="0x0") == [(1.05, 4.0)]


def test_medicion_actual_usa_cuadros_reales_y_reintenta_con_uac(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    from types import SimpleNamespace

    from luna.herramientas import sistema

    monkeypatch.setattr(fps, "presentmon", lambda: Path("PresentMon.exe"))
    monkeypatch.setattr(fps, "_ayudante_vivo", lambda: False)  # el ayudante real de la PC no debe atender el test
    monkeypatch.setattr(fps.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(fps.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="", stderr="failed to start trace session: access denied."
    ))

    def capturar(script):
        datos = json.loads(script.splitlines()[1])
        argumentos = datos["argumentos"]
        assert "--stop_existing_session" not in argumentos
        salida = Path(argumentos[argumentos.index("--output_file") + 1])
        salida.write_text(
            "Application,ProcessID,SwapChainAddress,TimeInSeconds,MsBetweenPresents\n"
            "juego.exe,123,abc,1,10\njuego.exe,123,abc,2,10\n"
            "juego.exe,123,otra,1,100\n", encoding="utf-8")
        return "", None

    monkeypatch.setattr(sistema, "como_admin", capturar)
    resumen, error = fps.medir_actual("juego.exe", segundos=2)
    assert not error and resumen["fps"] == 100 and resumen["cuadros"] == 2


def test_test_continuo_usa_el_ayudante_y_puede_cortarlo(monkeypatch, tmp_path):
    """2026-12-20: con `detener` se saltaba el ayudante elevado y PresentMon fallaba sin permiso."""
    monkeypatch.setattr(fps, "_carpeta_ayudante", lambda: tmp_path)
    monkeypatch.setattr(fps, "_ayudante_vivo", lambda: True)
    monkeypatch.setattr(fps, "_admin", lambda: False)
    llamadas = []
    monkeypatch.setattr(fps, "_pedir_al_ayudante", lambda a, s, d=None: llamadas.append(d) or "")
    detener = lambda: False
    assert fps._capturar_actual(["pm"], 1, None, detener) == "" and llamadas == [detener]
    monkeypatch.undo()
    monkeypatch.setattr(fps, "_carpeta_ayudante", lambda: tmp_path)
    assert fps._pedir_al_ayudante(["pm"], 1, detener=lambda: True) == "Captura detenida."
    assert not list(tmp_path.glob("pedido-*"))  # aún no empezaba: se retira el pedido
