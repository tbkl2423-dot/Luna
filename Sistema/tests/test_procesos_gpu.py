"""procesos_gpu: lee los contadores "GPU Engine" y se queda con el motor más ocupado de cada proceso."""
import os

from luna import sensores


def test_toma_el_motor_mas_ocupado_y_ordena():
    yo = os.getpid()
    salida = (f"pid_{yo}_luid_0x0_0xdfc1_phys_0_eng_0_engtype_3d|69,2\n"
              f"pid_{yo}_luid_0x0_0xdfc1_phys_0_eng_3_engtype_videodecode|12.5\n"
              "pid_999999_luid_0x0_0xdfc1_phys_0_eng_0_engtype_3d|2.1\n"
              "basura sin pid|50\n")
    filas = sensores.procesos_gpu(3, salida=salida)
    assert [f["pid"] for f in filas] == [yo, 999999]
    assert filas[0]["gpu_pct"] == 69.2 and filas[0]["motor"] == "3d"
    assert filas[1]["nombre"] == "pid 999999"  # proceso que ya no existe: no truena


LOG_LIVELY = ("Mpv0: Video  --vid=1  (hevc 4096x2304 60.0579 fps) [default]\n"
              "Sending wallpaper(Screen): \\\\.\\DISPLAY1 | {X=0,Y=0,Width=1920,Height=1080}\n")


def test_fondo_4k_60_en_pantalla_1080_avisa():
    avisos = sensores.fondo_animado(LOG_LIVELY, {"AppFullscreenPause": 0})
    assert len(avisos) == 2
    assert "4096x2304" in avisos[0] and "1920x1080 a 30" in avisos[0]
    assert "pantalla completa" in avisos[1]


def test_fondo_ligero_y_con_pausa_no_avisa():
    log = LOG_LIVELY.replace("4096x2304 60.0579", "1920x1080 30.0")
    assert sensores.fondo_animado(log, {"AppFullscreenPause": 1}) == []


def test_preguntas_de_consumo_se_reconocen():
    for p in ("qué programas están jalando recursos", "qué se come la RAM", "por qué va lenta mi PC",
              "qué está consumiendo la tarjeta de video"):
        assert sensores.CONSUMO.search(p), p
    assert not sensores.CONSUMO.search("pon el fondo verde")


def test_que_es_nombra_el_fondo_animado():
    assert sensores.que_es("mpv.exe") == "video del fondo animado"
    assert sensores.que_es("Lively.exe") == "fondo animado de Lively"
    assert sensores.que_es("notepad.exe") is None
