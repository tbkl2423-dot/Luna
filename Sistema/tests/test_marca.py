"""quitar_marca: enrutamiento y confirmación (incidente 2026-12-08: un pedido de diseño borró tareas y AppData\\Adobe)."""
import pytest

from luna import limpieza
from luna.agentes.windows import BORRAR, BORRAR_LIMPIAR, MARCA

PEDIDO_DISENO = ("quiero el efecto glass translucido en todas las ventanas. Ya tengo el mod translucent-windows "
                 "instalado: conservalo. pon un tema translucido en el mod windows-11-start-menu-styler sin quitar sus "
                 "ajustes actuales. Conserva todo lo demas igual: barra a la izquierda, panel y los otros mods")


def _a_marca(p):
    return bool(BORRAR.search(p) and MARCA.search(p))


def test_pedido_de_diseno_no_va_a_marca():
    assert not _a_marca(PEDIDO_DISENO)
    assert not BORRAR_LIMPIAR.search(PEDIDO_DISENO)


@pytest.mark.parametrize("p", ["desinstala todo lo de Adobe y DaVinci", "quita lo que tenga que ver con Razer",
                               "borra todo lo relacionado con Epic Games", "elimina los programas de la marca HP"])
def test_pedidos_de_marca_siguen_funcionando(p):
    assert _a_marca(p)


@pytest.mark.parametrize("p", ["no borres nada de lo de Adobe", "sin quitar lo de Adobe cambia el color",
                               "ni elimines lo de Steam"])
def test_negados_no_borran(p):
    assert not _a_marca(p)


def _sin_tocar(monkeypatch):
    monkeypatch.setattr(limpieza, "terminos_de", lambda cfg, p: ["adobe"])
    monkeypatch.setattr(limpieza, "programas", lambda: [{"nombre": "Adobe Reader", "editor": "Adobe"}])
    monkeypatch.setattr(limpieza, "protegido", lambda p, cfg: False)
    monkeypatch.setattr(limpieza, "_conservar", lambda p, cfg: False)
    monkeypatch.setattr(limpieza, "_tareas_de", lambda t: [{"ruta": "\\X\\", "nombre": "AdobeTask"}])
    monkeypatch.setattr(limpieza, "_carpetas_de", lambda t, cfg: [{"ruta": r"C:\X\Adobe", "admin": False, "mb": 1}])
    for f in ("desinstalar", "como_admin", "a_papelera", "bitacora"):
        monkeypatch.setattr(limpieza, f, lambda *a, **k: (_ for _ in ()).throw(AssertionError(f"tocó algo: {f}")))


def test_sin_confirmar_no_toca_nada(monkeypatch):
    _sin_tocar(monkeypatch)
    assert "Cancelado" in limpieza.quitar_marca({}, "desinstala todo lo de Adobe", lambda: False)


def test_sin_funcion_de_confirmar_no_toca_nada(monkeypatch):
    _sin_tocar(monkeypatch)
    assert "Cancelado" in limpieza.quitar_marca({}, "desinstala todo lo de Adobe")
