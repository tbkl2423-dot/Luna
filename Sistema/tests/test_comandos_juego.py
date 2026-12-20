from unittest.mock import Mock

import pytest

from luna import __main__, nucleo, optimizar_juego, optimizar_minecraft, procesos, prueba_fortnite, salud


def test_pythonw_sin_consola_no_truena_al_arrancar_la_vigia(monkeypatch):
    """La tarea Vigia usa pythonw: stdin y stdout son None."""
    monkeypatch.setattr(__main__.sys, "argv", ["luna", "vigia"])
    monkeypatch.setattr(__main__.sys, "stdin", None)
    monkeypatch.setattr(__main__.sys, "stdout", None)
    from luna import vigia
    monkeypatch.setattr(vigia, "bucle", lambda: "ok")
    assert __main__.main() == "ok"


def test_carga_rendimiento_solo_en_minecraft(monkeypatch):
    monkeypatch.setattr(__main__.sys, "argv", ["ia", *"carga el perfil rendimiento en minecraft java".split()])
    monkeypatch.setattr(optimizar_minecraft, "comprobar_perfil", lambda _: {"perfil_guardado_correcto": False})
    aplicar = Mock(return_value="options.antes.txt")
    monkeypatch.setattr(optimizar_minecraft, "aplicar_perfil", aplicar)
    __main__.main()
    aplicar.assert_called_once_with("rendimiento")


@pytest.mark.parametrize("peticion", [
    "testea fortnite",
    "inicia test de fortnite",
    "tengo abierto fortnite guarda un registro de fps y rendimiento de la pc",
])
def test_fortnite_sin_perfil_registra_ajustes_actuales(monkeypatch, peticion):
    monkeypatch.setattr(__main__.sys, "argv", ["ia", *peticion.split()])
    registrar = Mock(return_value="Registro solicitado")
    monkeypatch.setattr(prueba_fortnite, "preparar_registro", registrar)
    monkeypatch.setattr(nucleo, "cargar_config", lambda: {"sentinela": True})
    __main__.main()
    registrar.assert_called_once()


def test_registro_fortnite_abierto_no_aplica_ajustes(monkeypatch, tmp_path):
    cfg = {"sensores": {"carpeta": str(tmp_path)}}
    lanzar = Mock(return_value=True)
    monkeypatch.setattr(prueba_fortnite, "lanzar_si_pendiente", lanzar)
    monkeypatch.setattr(optimizar_juego, "_abierto", lambda: True)
    monkeypatch.setattr(optimizar_juego, "correr", Mock(side_effect=AssertionError("Cambió el perfil")))
    assert "ajustes actuales" in prueba_fortnite.preparar_registro(cfg)
    lanzar.assert_called_once_with(cfg, "fortnite")
    assert prueba_fortnite._tomar_pendiente(cfg)["registro_actual"] is True


@pytest.mark.parametrize("peticion", [
    "as un diagnostico de mi pc",
    "diagnostica mi pc",
    "Luna, diagnostica mi PC.",
    "testea mi pc",
    "Luna, revisa la salud de mi equipo, por favor.",
    "haz un diagnóstico de mi computadora",
])
def test_diagnostico_usa_datos_completos(monkeypatch, capsys, peticion):
    monkeypatch.setattr(__main__.sys, "argv", ["ia", *peticion.split()])
    monkeypatch.setattr(nucleo, "cargar_config", lambda: {})
    monkeypatch.setattr(salud, "revisar", lambda _: ["PROBLEMAS:", "- " + "X" * 5000, "BIEN:", "- Último punto."])
    monkeypatch.setattr(salud, "dispositivos", lambda: [("MOONDROP EDGE", "deshabilitado")])
    __main__.main()
    salida = capsys.readouterr().out
    assert "X" * 5000 in salida
    assert "Último punto" in salida
    assert "MOONDROP EDGE: deshabilitado" in salida


@pytest.mark.parametrize("peticion", ["testea fortnite", "revisa mis drivers", "testea mi pc en Fortnite"])
def test_diagnostico_no_intercepta_peticiones_especificas(peticion):
    assert not salud.PEDIDO_DIAGNOSTICO.fullmatch(peticion)


def test_clasificacion_descarta_ejecutables_cruzados(monkeypatch):
    cfg = {"agentes": {"optimizacion": {"modelo": "local"}}}
    candidatos = [{"nombre": nombre, "exe": nombre, "ram_mb": 10, "n": 1}
                  for nombre in ("mpv.exe", "warp.exe")]
    decisiones = procesos.Decisiones(items=[
        procesos.Item(n=0, nombre="warp.exe", decision="ceder_cpu"),
        procesos.Item(n=1, nombre="warp.exe", decision="sin_cambio"),
    ])
    monkeypatch.setattr(nucleo, "chat_json", Mock(return_value=decisiones))
    monkeypatch.setattr(nucleo, "descargar_de_vram", Mock())
    assert procesos.clasificar(cfg, candidatos) == {1: "sin_cambio"}


def test_clasificacion_reintenta_cuda_en_cpu(monkeypatch):
    llamadas = Mock(side_effect=[nucleo.ErrorOllama(500, "/api/chat", "CUDA error: shared object initialization failed"),
                                 {"message": {"content": '{"items": []}'}}])
    monkeypatch.setattr(nucleo, "_ollama", llamadas)
    assert nucleo.chat_json({}, "local", [], procesos.Decisiones).items == []
    assert llamadas.call_count == 2
    assert "num_gpu" not in llamadas.call_args_list[0].args[2]["options"]
    assert llamadas.call_args_list[1].args[2]["options"]["num_gpu"] == 0


def test_minecraft_desde_prism_cuenta_como_juego():
    # Prism arranca su EntryPoint; la clase de Fabric/Minecraft llega por stdin y no se ve en la línea de comandos.
    assert optimizar_minecraft.es_cliente_java(["javaw.exe", "-Xmx5120m", "-cp", "a.jar;b.jar",
                                                "org.prismlauncher.EntryPoint"])
    assert optimizar_minecraft.es_cliente_java(["javaw.exe", "net.fabricmc.loader.impl.launch.knot.KnotClient"])
    assert not optimizar_minecraft.es_cliente_java(["javaw.exe", "-jar", "otra-app.jar"])
