"""Actualizar Norbanner sin perder el parche (2026-12-15). Sin internet, sin compilar y sin tocar el Norbanner real."""
import json
from pathlib import Path

import pytest

from luna import herramientas
from luna.herramientas import norbanner, norbanner_update as nu

PANTALLA = """fn draw() {
        let surface = palette.surface.with_alpha(surface_alpha);
        let layer = 1;
            shadow_alpha: 0.55 * (1.0 - fs),
            glass: if config.appearance.glass() {
                b
            },
            outline: if is_dark(palette) {
                a
            }
}
"""


def _codigo(raiz, texto=PANTALLA):
    f = Path(raiz) / "apps/shell/src/screen.rs"
    f.parent.mkdir(parents=True)
    f.write_text(texto, encoding="utf-8")
    # Tablero y bandeja (2026-12-16): los demás archivos del parche, con solo sus anclas (menos las que pone otro
    # parche: la bandeja se ancla en lo que puso el tablero).
    extra = list(nu.PARCHES)
    otros = {}
    for i, (archivo, ancla, _) in enumerate(extra):
        # (dos parches con la MISMA ancla, como el visualizador: esa línea es del autor, va en el código falso)
        if not any(ancla in nuevo for j, (_, a, nuevo) in enumerate(extra) if j != i and a != ancla):
            if ancla not in otros.setdefault(archivo, []):
                otros[archivo].append(ancla)
    for archivo, anclas in otros.items():
        g = Path(raiz) / archivo
        g.parent.mkdir(parents=True, exist_ok=True)
        previo = g.read_text(encoding="utf-8") if g.is_file() else ""
        faltan = [a for a in anclas if a not in previo]
        # Si el test cambió la pantalla, no volver a poner el ancla que quitó a propósito.
        if texto != PANTALLA and g == f:
            faltan = [a for a in faltan if a in texto or a not in PANTALLA]
        g.write_text(previo + "\n".join(faltan) + ("\n" if faltan else ""), encoding="utf-8")
    # Un ancla que pone otro parche no se escribe antes, pero el archivo tiene que existir.
    for archivo, _, _ in nu.PARCHES:
        g = Path(raiz) / archivo
        g.parent.mkdir(parents=True, exist_ok=True)
        if not g.is_file():
            g.write_text("", encoding="utf-8")
    return f


def test_parchar(tmp_path):
    f = _codigo(tmp_path)
    assert not nu.parchado(tmp_path, nu.PARCHES)
    nu.parchar(tmp_path, nu.PARCHES)
    t = f.read_text(encoding="utf-8")
    assert "let invisible = transparency.enabled && transparency.base <= 0.0;" in t
    assert "shadow_alpha: if invisible { 0.0 } else { 0.55 * (1.0 - fs) }," in t
    assert "outline: if is_dark(palette) && !invisible {" in t
    assert "glass: if config.appearance.glass() && !invisible {" in t  # vidrio (rendimiento libre)
    nu.parchar(tmp_path, nu.PARCHES)  # otra vez: no duplica nada
    assert f.read_text(encoding="utf-8") == t


def test_parche_que_ya_no_cabe_no_toca_nada(tmp_path):
    cambiado = PANTALLA.replace("shadow_alpha: 0.55 * (1.0 - fs),", "shadow_alpha: 0.4,")
    f = _codigo(tmp_path, cambiado)
    antes = f.read_text(encoding="utf-8")
    with pytest.raises(RuntimeError, match="Claude"):
        nu.parchar(tmp_path, nu.PARCHES)
    assert f.read_text(encoding="utf-8") == antes  # ni las anclas que sí estaban


def test_parche_real_de_la_088():
    """Las anclas son el código original de Norbanner: el 0.1.88 parchado tiene los 3 primeros parches."""
    raiz = nu.FUENTES / "Norbanner-0.1.88"
    if not raiz.is_dir():
        pytest.skip("sin el código de Norbanner")
    assert nu.parchado(raiz, nu.PARCHES[:3])


def test_luna_system_sobre_el_codigo_real(tmp_path):
    """2026-12-15: página Luna, sin logo, nombre Luna System, sin el botón Actualizar que borraría los parches."""
    real = nu.FUENTES / "Norbanner-0.1.94"
    if not real.is_dir():
        pytest.skip("sin el código de Norbanner 0.1.94")
    import shutil
    for archivo in {a for a, _, _ in nu.TODOS}:
        origen = real / archivo
        if not origen.is_file():
            continue
        (tmp_path / archivo).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, tmp_path / archivo)
    for destino in nu.NUEVOS:
        origen = real / destino
        (tmp_path / destino).parent.mkdir(parents=True, exist_ok=True)
        if origen.is_file():
            shutil.copy2(origen, tmp_path / destino)
    app = (tmp_path / nu.APP).read_text(encoding="utf-8")
    assert '<span className="nav-title">Moon</span>' in app and "<LunaPage />" in app
    assert '["chat", "botones", "construir", "equipo", "about"]' in app and 'src={moonLogo}' in app
    assert 'className="nav-logo brand-logo"' not in app and 'className="about-logo brand-logo"' not in app
    assert "Basado en Norbanner (licencia MIT)" in app  # la licencia pide conservar el aviso
    assert "installUpdate" not in app and "checkUpdate(" not in app  # nada en el panel baja el original
    main = (tmp_path / "apps/settings/src-tauri/src/main.rs").read_text(encoding="utf-8")
    assert "mod luna;" in main and "luna::luna_plan" in main
    tauri = json.loads((tmp_path / nu.TAURI).read_text(encoding="utf-8"))
    assert tauri["app"]["windows"][0]["title"] == tauri["productName"] == "Moon"
    assert (tmp_path / "apps/settings/src/LunaPage.tsx").is_file()
    assert (tmp_path / "apps/settings/src-tauri/src/luna.rs").is_file()
    assert '<h2 className="about-title">Moon</h2>' in app


def test_tras_instalar_se_repone_el_video_de_lively(monkeypatch):
    """2026-12-16: dos reinicios del Explorador seguidos y Lively cerró su reproductor (quedó el cuadro fijo)."""
    from luna.herramientas import fondo
    puestos = []
    monkeypatch.setattr(fondo, "perdido", lambda: "ya no se reproduce")
    monkeypatch.setattr(fondo, "volver_a_poner", lambda cfg: puestos.append(1) or "Volví a poner el video.")
    assert "Volví a poner" in nu._reponer_fondo({}, espera=0) and puestos
    monkeypatch.setattr(fondo, "perdido", lambda: None)
    assert nu._reponer_fondo({}, espera=0) == ""


def test_norbanner_no_se_abre_dos_veces_en_30_s(tmp_path, monkeypatch):
    """Lively toma cada arranque de Norbanner por un Explorador caído; dos en 30 s = "error fatal" y sin video."""
    import time
    esperas, abiertos = [], []
    monkeypatch.setattr(norbanner, "_ruta_abierto", lambda: tmp_path / "abierto.txt")
    monkeypatch.setattr(norbanner.subprocess, "Popen", lambda *a, **k: abiertos.append(a))
    # time.sleep es de todo el proceso: un hilo de otra prueba también cae aquí con sus pausas cortas.
    monkeypatch.setattr(norbanner.time, "sleep", lambda s: esperas.append(s) if s > 1 else None)
    norbanner.abrir()
    assert not esperas
    norbanner.abrir()
    assert len(abiertos) == 2 and esperas and esperas[0] > 29
    (tmp_path / "abierto.txt").write_text(str(time.time() - 60), encoding="utf-8")
    esperas.clear()
    norbanner.abrir()
    assert not esperas


def test_tasklist_localizado_sin_procesos(monkeypatch):
    from types import SimpleNamespace

    resultados = iter((b"INFORMACI\xe0N: no hay tareas activas.", b"NORBANNER.EXE     123"))
    monkeypatch.setattr(norbanner.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(returncode=0, stdout=next(resultados)))
    assert not norbanner.corriendo()
    assert norbanner.corriendo()


def test_version_pnpm(tmp_path):
    ci = tmp_path / ".github" / "workflows" / "ci.yml"
    ci.parent.mkdir(parents=True)
    ci.write_text("steps:\n      - uses: pnpm/action-setup@v4\n        with:\n          version: 11\n", encoding="utf-8")
    assert nu.version_pnpm(tmp_path) == "11"
    assert nu.version_pnpm(tmp_path / "nada") == "11"


def test_cargo_usa_el_target_del_proyecto_aunque_el_entorno_indique_otro(monkeypatch, tmp_path):
    from types import SimpleNamespace

    def compilar(comando, **kwargs):
        assert comando[-2:] == ["--target-dir", str(tmp_path / "target")]
        assert kwargs["cwd"] == tmp_path
        return SimpleNamespace(returncode=0)

    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(nu.subprocess, "run", compilar)
    for paquete, archivo in nu.PROGRAMA.items():
        _, exe = nu._cargo_release(tmp_path, paquete)
        assert exe == tmp_path / "target" / "release" / archivo


def test_validar(monkeypatch, tmp_path):
    cargo = tmp_path / "cargo.exe"
    cargo.write_bytes(b"")
    monkeypatch.setattr(nu, "CARGO", cargo)
    assert nu.validar({"version": "ultima"}) is None and nu.validar({}) is None
    assert nu.validar({"version": "0.1.90"}) is None
    assert nu.validar({"version": "actual"}) is None
    for malo in ({"version": "latest; rm"}, {"version": 3}, {"version": "ultima", "ruta": "x"}):
        assert nu.validar(malo), malo
    monkeypatch.setattr(nu, "CARGO", tmp_path / "no.exe")
    assert "cargo" in nu.validar({})


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Una PC falsa: Norbanner 0.1.88 parchado instalado, código 0.1.90 publicado."""
    prog = tmp_path / "Programs" / "Norbanner"
    prog.mkdir(parents=True)
    exe = prog / "norbanner.exe"
    exe.write_bytes(b"barra 088 parchada")
    (prog / "norbanner-settings.exe").write_bytes(b"ajustes 088")
    monkeypatch.setattr(norbanner, "EXE", exe)
    monkeypatch.setattr(norbanner, "PANEL", prog / "norbanner-settings.exe")
    monkeypatch.setattr(norbanner, "_ruta_parche", lambda: tmp_path / "norbanner_parche.json")
    monkeypatch.setattr(nu, "TODOS", nu.PARCHES)  # el código falso solo trae screen.rs
    monkeypatch.setattr(nu, "NUEVOS", {})
    monkeypatch.setattr(nu, "_reponer_fondo", lambda cfg: "")  # nunca el Lively de verdad
    from luna.herramientas import norbanner_adaptar
    monkeypatch.setattr(norbanner_adaptar, "_ruta", lambda: tmp_path / "adaptados.json")
    monkeypatch.setattr(nu, "escribir_donde_luna", lambda: None)
    monkeypatch.setattr(nu, "marca_windows", lambda: "")  # no tocar el menú Inicio real
    monkeypatch.setattr(nu, "prueba_humo", lambda: None)  # el exe falso no se puede abrir
    monkeypatch.setattr(nu, "FUENTES", tmp_path / "src")
    monkeypatch.setattr(nu, "RESPALDOS", tmp_path / "Respaldos")
    versiones = {}  # versión que dice cada exe (por contenido)
    monkeypatch.setattr(norbanner, "_version", lambda p: versiones.get(Path(p).read_bytes(), "0.1.88"))
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.90")
    monkeypatch.setattr(norbanner, "cerrar", lambda: None)
    monkeypatch.setattr(norbanner, "abrir", lambda: None)
    monkeypatch.setattr(norbanner, "corriendo", lambda: True)
    monkeypatch.setattr(nu, "_cerrar_todo", lambda: None)
    monkeypatch.setattr(nu.time, "sleep", lambda s: None)

    def bajar(version):
        raiz = nu.carpeta(version)
        _codigo(raiz)
        return raiz

    def compilar(raiz, version):
        out = Path(raiz) / "target" / "release" / "norbanner.exe"
        out.parent.mkdir(parents=True)
        out.write_bytes(b"barra 090 parchada")
        versiones[b"barra 090 parchada"] = version
        return out

    def compilar_panel(raiz, version):
        out = Path(raiz) / "target" / "release" / "norbanner-settings.exe"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"panel luna system " + version.encode())
        return out

    monkeypatch.setattr(nu, "bajar_codigo", bajar)
    monkeypatch.setattr(nu, "compilar", compilar)
    monkeypatch.setattr(nu, "compilar_panel", compilar_panel)
    monkeypatch.setattr(nu, "registrar_moon", lambda v, **k: None)  # no tocar el registro real
    monkeypatch.setattr(norbanner, "RUTA", tmp_path / "shell.json")
    (tmp_path / "shell.json").write_text("ajustes 088", encoding="utf-8")
    return prog


def test_actualizar_y_deshacer(pc, tmp_path):
    texto, prev = nu.actualizar({}, "ultima")
    assert "de 0.1.88 a 0.1.90" in texto
    assert (pc / "norbanner.exe").read_bytes() == b"barra 090 parchada"  # la oficial NO se queda
    assert (pc / "norbanner-settings.exe").read_bytes() == b"panel luna system 0.1.90"  # el panel Luna System
    parche = norbanner.parche_actual()
    assert parche["version"] == "0.1.90" and norbanner.vidrio_parchado()
    (nu.carpeta("0.1.90") / "target" / "release" / "norbanner.exe").write_bytes(b"otra compilacion")
    assert Path(parche["exe"]).read_bytes() == b"barra 090 parchada"
    respaldo = Path(prev["respaldo"])
    assert (respaldo / "norbanner.exe").read_bytes() == b"barra 088 parchada"
    assert prev["parche"]["version"] == "0.1.88"  # el parche de ANTES, para deshacer
    norbanner.RUTA.write_text("ajustes en formato 090", encoding="utf-8")
    assert "Regresé" in nu.deshacer({}, prev)
    assert norbanner.RUTA.read_text(encoding="utf-8") == "ajustes 088"  # el Moon de antes entiende sus ajustes
    assert (pc / "norbanner.exe").read_bytes() == b"barra 088 parchada"
    assert (pc / "norbanner-settings.exe").read_bytes() == b"ajustes 088"
    assert norbanner.parche_actual()["version"] == "0.1.88"


def test_recompilar_la_actual_con_luna_system(pc, monkeypatch):
    """version "actual": la misma versión con los parches de hoy."""
    def compilar(raiz, version):
        out = Path(raiz) / "barra.exe"
        out.write_bytes(b"barra 088 vidrio")
        return out
    monkeypatch.setattr(nu, "compilar", compilar)
    texto, prev = nu.actualizar({}, "actual")
    assert "puesto de nuevo" in texto and "Moon" in texto
    assert (pc / "norbanner-settings.exe").read_bytes() == b"panel luna system 0.1.88"
    assert (pc / "norbanner.exe").read_bytes() == b"barra 088 vidrio"
    assert "luna-system" in prev["respaldo"]


def test_no_actualiza_si_ya_es_la_nueva(pc, monkeypatch):
    monkeypatch.setattr(nu, "ultima", lambda: "0.1.88")
    with pytest.raises(RuntimeError, match="no es más nueva"):
        nu.actualizar({}, "ultima")


def test_si_no_compila_no_toca_lo_instalado(pc, monkeypatch):
    def falla(raiz, version):
        raise RuntimeError("No compiló")
    monkeypatch.setattr(nu, "compilar", falla)
    with pytest.raises(RuntimeError):
        nu.actualizar({}, "ultima")
    assert (pc / "norbanner.exe").read_bytes() == b"barra 088 parchada"


def test_luna_lo_sabe_pedir():
    from luna.agentes import windows as disenador
    for frase in ("si ya tenemos norbanner clonado en la pc solo hay que hacer que luna clone las actualizaciones",
                  "actualiza norbanner", "instala la nueva versión de norbanner"):
        assert disenador.pide_actualizar(frase), frase
    for frase in ("oculta la barra de norbanner",
                  "ve que tiene de nuevo norbanner o que es lo que agrega la actualizacion"):  # solo pregunta
        assert not disenador.pide_actualizar(frase), frase
    plan = disenador.actualizar_plan()
    assert [a["herramienta"] for a in plan["acciones"]] == ["actualizar_norbanner"]
    assert disenador.pide_actualizar("instala luna system en el panel de norbanner")
    from luna import dominios
    assert dominios.clasificar("instala luna system") == "diseno"
    assert disenador.actualizar_plan("instala luna system")["acciones"][0]["args"] == {"version": "actual"}
    assert disenador.actualizar_plan("actualiza norbanner")["acciones"][0]["args"] == {"version": "ultima"}
    assert "actualizar_norbanner" in herramientas.DOMINIO["diseno"]


def test_tablero_hora_habitos_y_gpu(tmp_path):
    """Pedido 2026-12-16: GPU en el tablero, la hora en 12 h donde estaba el perfil y los hábitos donde estaba el
    reloj. El parche se pone completo y una segunda vez no cambia nada."""
    _codigo(tmp_path)
    nu.parchar(tmp_path, nu.PARCHES_TABLERO)
    assert nu.parchado(tmp_path, nu.PARCHES_TABLERO)
    dash = (tmp_path / nu.DASH).read_text(encoding="utf-8")
    assert "luna_hora(ui, user);" in dash and "luna_habitos(ui, date);" in dash
    assert "for index in 0..4 {" in dash and "fn luna_gpu(" in dash
    antes = dash
    nu.parchar(tmp_path, nu.PARCHES_TABLERO)
    assert (tmp_path / nu.DASH).read_text(encoding="utf-8") == antes
    assert "LunaHabito(usize)" in (tmp_path / "apps/shell/src/actions.rs").read_text(encoding="utf-8")


def test_tablero_en_el_codigo_instalado():
    """El código de la versión instalada tiene el parche del tablero."""
    raiz = nu.carpeta("0.1.94")
    if not (raiz / nu.DASH).is_file():
        pytest.skip("sin el código de Norbanner 0.1.94")
    dash = (raiz / nu.DASH).read_text(encoding="utf-8")
    assert "luna_hora(ui, user);" in dash and "for index in 0..4 {" in dash


def test_habitos_para_el_tablero(tmp_path, monkeypatch):
    from luna import asistente
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(asistente, "lista_hoy", lambda cfg: [("gym", True), ("Leer", False)])
    destino = asistente.tablero_norbanner({})
    lineas = destino.read_text(encoding="utf-8").splitlines()
    assert lineas[0].startswith("marcar\t") and lineas[0].endswith("habitos_panel.py")
    assert lineas[1:] == ["1\tgym", "0\tLeer"]


def test_bandeja_en_el_panel_de_volumen(tmp_path):
    """Pedido 2026-12-16: la flechita de iconos ocultos arriba del panel de volumen. Se ancla en el parche del
    tablero (LunaHabito), así que todo se pone de una sola vez y en orden."""
    _codigo(tmp_path)
    nu.parchar(tmp_path, nu.PARCHES_TABLERO + nu.PARCHES_BANDEJA)
    assert nu.parchado(tmp_path, nu.PARCHES_BANDEJA)
    osd = (tmp_path / nu.OSD).read_text(encoding="utf-8")
    assert "fn luna_bandeja_boton(" in osd and "bandeja_open: bool" in osd
    assert "Action::LunaBandeja =>" in (tmp_path / nu.APP_RS).read_text(encoding="utf-8")


def test_musica_rapida_y_espectro_en_el_codigo():
    raiz = nu.carpeta("0.1.94")
    if not (raiz / nu.APP_RS).is_file():
        pytest.skip("sin el código de Norbanner 0.1.94")
    app = (raiz / nu.APP_RS).read_text(encoding="utf-8")
    widgets = (raiz / "apps/shell/src/modules/luna_widgets.rs").read_text(encoding="utf-8")
    assert "spectrum_hasta" in app and "playing || gracia" in app
    assert 'suave_en("lateral"' in widgets and "140.0" in widgets
    assert "Color::rgba(0.05, 0.05, 0.06, 0.55)" in widgets


def test_bandeja_en_el_codigo_instalado():
    raiz = nu.carpeta("0.1.94")
    if not (raiz / nu.OSD).is_file():
        pytest.skip("sin el código de Norbanner 0.1.94")
    osd = (raiz / nu.OSD).read_text(encoding="utf-8")
    screen = (raiz / nu.SCREEN).read_text(encoding="utf-8")
    assert "fn luna_bandeja_boton(" in osd and "tray_osd" in screen


# ---------------------------------------------------------------- Moon sale del repositorio de Luna (2026-12-21)
def _moon(carpeta, version="0.1.94"):
    (carpeta / "apps" / "shell" / "src").mkdir(parents=True)
    (carpeta / "Cargo.toml").write_text(f'[workspace.package]\nversion = "{version}"\n', encoding="utf-8")
    (carpeta / "apps" / "shell" / "src" / "main.rs").write_text("fn main() {}", encoding="utf-8")
    (carpeta / "LICENSE").write_text("MIT Norbanner contributors", encoding="utf-8")
    return carpeta


def test_el_codigo_sale_del_repositorio_de_luna_y_no_de_norbanner(tmp_path, monkeypatch):
    monkeypatch.setattr(nu, "FUENTES", tmp_path / "Fuentes")
    monkeypatch.setattr(nu.rutas, "MOON", _moon(tmp_path / "Moon"))
    (tmp_path / "Fuentes").mkdir()
    monkeypatch.setattr(nu, "norbanner_descargar", lambda *a: pytest.fail("no debe bajar Norbanner"))
    assert (nu.bajar_codigo("0.1.94") / "apps" / "shell" / "src" / "main.rs").is_file()
    with pytest.raises(RuntimeError, match="se escribe en Moon"):
        nu.bajar_codigo("9.9.9")


def test_exportar_moon_limpio_y_con_su_licencia(tmp_path):
    raiz = _moon(tmp_path / "raiz")
    for basura in ("target/release/x.exe", "apps/settings/node_modules/a.js", ".claude/a.md", ".github/ci.yml"):
        (raiz / basura).parent.mkdir(parents=True, exist_ok=True)
        (raiz / basura).write_text("x")
    destino = nu.exportar_moon(tmp_path / "Moon", raiz)
    archivos = {f.relative_to(destino).as_posix() for f in destino.rglob("*") if f.is_file()}
    assert archivos == {"Cargo.toml", "LICENSE", "README.md", "apps/shell/src/main.rs"}
    assert "Norbanner" in (destino / "README.md").read_text(encoding="utf-8")
    (tmp_path / "Otra").mkdir()
    (tmp_path / "Otra" / "mio.txt").write_text("x")
    with pytest.raises(RuntimeError):
        nu.exportar_moon(tmp_path / "Otra", raiz)
    assert (tmp_path / "Otra" / "mio.txt").is_file()


def test_registrar_moon_deja_como_quitarlo(tmp_path, monkeypatch):
    import winreg
    clave = r"Software\LunaPruebaMoon"
    monkeypatch.setattr(nu, "DESINSTALAR", clave)
    monkeypatch.setattr(norbanner, "EXE", tmp_path / "norbanner.exe")
    corridas = []
    monkeypatch.setattr(nu.subprocess, "run", lambda a, **k: corridas.append(a))
    try:
        nu.registrar_moon("0.1.94", autoarranque=True)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            assert winreg.QueryValueEx(k, "DisplayName")[0] == "Moon"
            assert "quitar-moon.ps1" in winreg.QueryValueEx(k, "QuietUninstallString")[0]
        assert (tmp_path / "quitar-moon.ps1").is_file() and corridas[0][1:] == ["--autostart", "on"]
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, clave)


def test_moon_no_trae_el_actualizador_del_autor(tmp_path):
    """2026-12-22: su «Actualizar ahora» bajaba el Norbanner original y quitaba Moon. Ya no está, y no puede volver."""
    vistos = [r for r in (nu.carpeta("0.1.94"), nu.rutas.MOON) if (r / "apps").is_dir()]
    if not vistos:
        pytest.skip("sin el código de Moon")
    for raiz in vistos:
        assert nu.actualizador_del_autor(raiz) == []
    conf = tmp_path / nu.TAURI
    conf.parent.mkdir(parents=True)
    conf.write_text('{\n  "plugins": {\n    "updater": {}\n  }\n}\n', encoding="utf-8")
    assert nu.actualizador_del_autor(tmp_path)[0][:2] == (nu.TAURI, 3)
    with pytest.raises(RuntimeError, match="encima de Moon"):
        nu.compilar_panel(tmp_path, "0.1.95")


def test_si_el_original_se_metio_primero_vuelve_moon(pc, tmp_path, monkeypatch):
    bueno = tmp_path / "bueno.exe"
    bueno.write_bytes(b"barra 088 parchada")
    norbanner.guardar_parche(bueno, "0.1.88")
    (pc / "norbanner.exe").write_bytes(b"original del autor 0.1.95")
    _, prev = nu.actualizar({}, "ultima")
    assert (Path(prev["respaldo"]) / "norbanner.exe").read_bytes() == b"barra 088 parchada"  # deshacer no trae el original
    assert (pc / "norbanner.exe").read_bytes() == b"barra 090 parchada"


def test_actualizar_pasa_primero_por_ollama(monkeypatch):
    """2026-12-22, usuario: "la actualización debe pasar por ollama primero para transcribir el código a moon"."""
    from luna import dominios, moon_actualizar
    from luna.agentes import windows
    pasos = []
    monkeypatch.setattr(moon_actualizar, "actualizar", lambda cfg, v: pasos.append(v) or ("ok", {}))
    monkeypatch.setattr(nu, "actualizar", lambda *a: pytest.fail("no se instala sin que Ollama lo escriba en Moon"))
    for v in ("ultima", "0.1.95"):
        herramientas.HERRAMIENTAS["actualizar_norbanner"]["ejecutar"]({}, {}, version=v)
    assert pasos == [None, "0.1.95"]
    for frase in ("actualiza moon", "Actualiza a Moon", "actualiza norbanner"):
        assert windows.pide_actualizar(frase) and dominios.clasificar(frase) == "diseno", frase
        assert windows.actualizar_plan(frase)["acciones"][0]["args"] == {"version": "ultima"}


def test_nada_instala_norbanner_del_autor():
    from luna import primer_arranque
    for m in (nu, primer_arranque):
        texto = Path(m.__file__).read_text(encoding="utf-8")
        assert "x64-setup" not in texto and "_instalar_oficial" not in texto
