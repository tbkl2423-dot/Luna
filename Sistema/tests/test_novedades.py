"""Novedades de Norbanner (2026-12-15, "ve qué tiene de nuevo o qué agrega"): con código, sin IA y sin internet
en la prueba (las respuestas de GitHub son fijas)."""
import pytest

from luna.herramientas import norbanner

NOTAS_090 = """### English

- **A tidier dashboard top row**: the profile card no longer cuts off your name.

### Español

- **Fila de arriba del panel más ordenada**: la tarjeta del perfil ya no corta tu nombre.
- **Medidores con cantidades**: debajo de los porcentajes de memoria y disco, el panel muestra cuánto se usa, en GB.
"""

PARCHE_LIB = """@@ -325,6 +325,8 @@ section!(
     Dashboard {
         enabled: bool = true,
+        /// Ordered dashboard tabs.
+        sections: Vec<String> = vec!["dashboard".into()],
         show_on_hover: bool = true,
@@ -342,6 +344,10 @@ section!(
         media_style: String = "front".into(),
+        performance_style: String = "rings".into(),
+        mascot: String = String::new(),
         scale: f32 = 1.0,
@@ -881,6 +887,7 @@ impl Config {
+        self.dashboard.mascot = self.dashboard.mascot.trim().chars().take(2048).collect();
"""


def test_notas_en_espanol():
    assert norbanner.notas_en_espanol(NOTAS_090) == [
        "Fila de arriba del panel más ordenada: la tarjeta del perfil ya no corta tu nombre.",
        "Medidores con cantidades: debajo de los porcentajes de memoria y disco, el panel muestra cuánto se usa, en GB."]
    assert norbanner.notas_en_espanol("solo inglés") == []


def test_ajustes_nuevos():
    assert norbanner.ajustes_nuevos(PARCHE_LIB) == ["dashboard.sections", "dashboard.performanceStyle",
                                                     "dashboard.mascot"]


@pytest.fixture
def github(monkeypatch, tmp_path):
    exe = tmp_path / "norbanner.exe"
    exe.write_bytes(b"x")
    monkeypatch.setattr(norbanner, "EXE", exe)
    monkeypatch.setattr(norbanner, "_version", lambda p: "0.1.88")
    respuestas = {
        f"/repos/{norbanner.REPO}/releases?per_page=20": [
            {"tag_name": "v0.1.90", "prerelease": False, "body": NOTAS_090},
            {"tag_name": "v0.1.89", "prerelease": False, "body": "### Español\n\n- **Win+Izquierda** vuelve a acomodar.\n"},
            {"tag_name": "v0.1.88", "prerelease": False, "body": "vieja"},
            {"tag_name": "v0.2.0-beta", "prerelease": True, "body": "beta"}],
        f"/repos/{norbanner.REPO}/compare/v0.1.88...v0.1.90": {
            "files": [{"filename": "crates/norbanner-config/src/lib.rs", "patch": PARCHE_LIB}]}}
    monkeypatch.setattr(norbanner, "_api", lambda ruta: respuestas[ruta])
    return respuestas


def test_novedades_completas(github, monkeypatch):
    monkeypatch.setattr(norbanner, "_crudo", lambda tag, archivo: "\n".join(norbanner.ANCLAS_PARCHE))
    t = norbanner.novedades()
    assert "Tienes Norbanner 0.1.88. Hay 2 versión(es) nueva(s); la más nueva es v0.1.90." in t
    assert t.index("v0.1.89:") < t.index("v0.1.90:")  # de la más vieja a la más nueva
    assert "Medidores con cantidades" in t and "Win+Izquierda" in t
    assert "beta" not in t and "vieja" not in t
    assert "se puede volver a poner igual" in t
    assert "dashboard.mascot" in t and "vuelve la línea del borde" in t


def test_novedades_parche_cambiado_y_al_dia(github, monkeypatch):
    monkeypatch.setattr(norbanner, "_crudo", lambda tag, archivo: "otro código")
    assert "Claude tiene que revisarlo" in norbanner.novedades()
    monkeypatch.setattr(norbanner, "_version", lambda p: "0.1.90")
    assert "es la versión más nueva" in norbanner.novedades()


def test_atajo_y_mascota_protegida():
    from luna.agentes import windows as disenador
    assert disenador.NOVEDADES.search("ve que tiene de nuevo o que es lo que agrega")
    assert "dashboard.mascot" in norbanner.NO_TOCAR
    assert norbanner.OPCIONES["dashboard.performanceStyle"] == ["rings", "tiles", "caelestia"]
    assert norbanner.OPCIONES["desktop.hoverEffect"] == ["lift", "glow", "tile", "none"]
