"""2026-12-21: los fallos de la instalación en la PC de prueba (Windows 11 LTSC, sin winget)."""
import ssl
import subprocess
import urllib.error
from datetime import datetime
from pathlib import Path

import pytest

from luna import apps_luna, chat_registros, ordenar, primer_arranque, rutas, semana_uso
from luna.herramientas import sistema

PS1 = rutas.INSTALAR / "Instalar-Luna.ps1"


def test_verificar_carga_sus_modulos_y_un_error_no_deja_la_pantalla_colgada(tmp_path, monkeypatch):
    monkeypatch.setattr(primer_arranque, "PASOS_VERIFICAR", [])
    assert primer_arranque.verificar({}, None)[0] is True  # moría con ImportError antes del primer paso
    final = []

    class Av:
        def __init__(self, pasos):
            pass

        def escribir(self):
            pass

        def terminar(self, ok, fallos, texto, mensaje=""):
            final.append((ok, fallos))
    monkeypatch.setattr(primer_arranque, "Avance", Av)
    monkeypatch.setattr(primer_arranque, "_abrir_pantalla", lambda: None)
    monkeypatch.setattr(primer_arranque, "VERIFICACION", tmp_path / "v.txt")
    monkeypatch.setattr(primer_arranque, "bitacora", lambda *a, **k: None)
    monkeypatch.setattr(primer_arranque.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr("luna.mejoras.enviar", lambda cfg: None)
    monkeypatch.setattr(primer_arranque, "verificar", lambda *a: 1 / 0)
    assert primer_arranque.main_verificar({}) == 1
    assert final[0][0] is False and "ZeroDivisionError" in final[0][1][0]


def test_la_tarea_de_la_semana_lleva_una_fecha_de_verdad(monkeypatch):
    guiones = []
    monkeypatch.setattr(primer_arranque, "es_admin", lambda: True)
    monkeypatch.setattr(sistema, "ps", lambda g, *a, **k: guiones.append(g) or ("ok", None))
    semana_uso.programar_tarea(datetime(2026, 12, 28, 17, 5))
    assert "-At '2026-12-28T17:05:00'" in guiones[0] and guiones[0].startswith("$ErrorActionPreference = 'Stop'")


def test_openrgb_encuentra_el_enlace_de_gitlab():
    base = "https://gitlab.com/CalcProgrammer1/OpenRGB/-/jobs/artifacts/master/download?job="
    pagina = "".join(f'<a href="{base}{x}">' for x in ("Windows 64 MSI", "Windows 64", "Windows 32", "Linux amd64 AppImage"))
    assert apps_luna._enlace_openrgb(pagina) == base + "Windows%2064"
    assert apps_luna._enlace_openrgb('<a href="/x/OpenRGB_Windows_64_a.zip">' + pagina) == \
        "https://openrgb.org/x/OpenRGB_Windows_64_a.zip"
    with pytest.raises(RuntimeError):
        apps_luna._enlace_openrgb('<a href="nada">')


def test_las_carpetas_temporales_heredan_permisos():
    d = sistema.carpeta_temporal()
    try:
        r = subprocess.run(["icacls", str(d)], capture_output=True, text=True, errors="replace").stdout
        assert "(I)" in r  # heredados de %TEMP%: el usuario normal también puede leer
    finally:
        d.rmdir()


def test_si_el_instalador_de_ollama_falla_usa_el_portatil(tmp_path, monkeypatch):
    veces = []

    def falla(args, **k):
        veces.append(args)
        raise RuntimeError("OllamaSetup.exe terminó con el código 1")
    monkeypatch.setattr(rutas, "DATOS", tmp_path)
    monkeypatch.setattr(apps_luna, "winget_o", lambda idp, directo: directo())
    monkeypatch.setattr(apps_luna, "bajar", lambda *a, **k: tmp_path / "OllamaSetup.exe")
    monkeypatch.setattr(apps_luna, "firma", lambda *a: None)
    monkeypatch.setattr(apps_luna, "_correr", falla)
    monkeypatch.setattr(apps_luna, "_ollama_portatil", lambda avance=None: "Ollama portátil puesto")
    texto = apps_luna.ollama()
    assert len(veces) == 2 and "portátil" in texto and "código 1" in texto and any("/LOG=" in str(x) for x in veces[0])


def test_un_certificado_incompleto_se_baja_con_windows(tmp_path, monkeypatch):
    def sin_intermedio(*a, **k):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("falta el intermedio"))
    monkeypatch.setattr(apps_luna.urllib.request, "urlopen", sin_intermedio)
    monkeypatch.setattr(apps_luna, "_bajar_windows", lambda url, destino: destino)
    assert apps_luna.bajar("https://x/y.exe", tmp_path / "y.exe") == tmp_path / "y.exe"


def test_historial_sin_carpeta_y_archivo_que_ya_no_esta(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_registros, "importar_historial", lambda c: 0)
    assert chat_registros.actualizar_historial(tmp_path / "c") == 0
    assert (tmp_path / "c" / "Historial" / ".ultima_actualizacion").exists()
    monkeypatch.setattr(ordenar, "REGISTRO", tmp_path / "r.json")
    r = ordenar.mover([{"de": str(tmp_path / "ya_no.exe"), "a": str(tmp_path / "x" / "ya_no.exe")}])
    assert "ya_no" not in str(r)


def test_instalador_el_aviso_de_gh_no_corta_y_nunca_instala_en_system32(tmp_path):
    t = PS1.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    (tmp_path / "gh.cmd").write_text("@echo ! This token will expire on 2026-12-22 1>&2\n"
                                     "@echo SESION_FALSA_DE_PRUEBA_123\n", encoding="ascii")
    i = t.index("            $previo = $ErrorActionPreference")
    token = t[i:t.index("$ErrorActionPreference = $previo }", i)] + "$ErrorActionPreference = $previo }"
    i = t.index("        $aqui = (Get-Location)")
    destino = t[i:t.index("$Destino = Join-Path $aqui 'Luna'", i)] + "$Destino = Join-Path $aqui 'Luna'"
    f = tmp_path / "g.ps1"
    f.write_text("\n".join(["$ErrorActionPreference='Stop'", f"$Gh='{tmp_path / 'gh.cmd'}'", token, '"T=$token"',
                            "Set-Location (Join-Path $env:SystemRoot 'System32')", destino, '"D=$Destino"',
                            f"Set-Location '{tmp_path}'", destino, '"E=$Destino"']), encoding="utf-8-sig")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)], capture_output=True,
                       text=True, errors="replace")
    assert "T=SESION_FALSA_DE_PRUEBA_123" in r.stdout, r.stdout + r.stderr
    assert f"D={Path.home() / 'Luna'}" in r.stdout and f"E={tmp_path / 'Luna'}" in r.stdout


def test_antes_de_bajar_nada_revisa_espacio_y_sitios(tmp_path):
    """2026-12-22: una PC sin Python, Ollama ni modelos se entera antes de empezar, no a media descarga. Sin internet."""
    guion = tmp_path / "revisa.ps1"
    guion.write_text(r"""param($f, $d)
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ast = [Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$null)
foreach ($n in 'Get-Libre', 'Get-Impedimentos') { . ([scriptblock]::Create(($ast.FindAll({ param($x) $x -is [Management.Automation.Language.FunctionDefinitionAst] -and $x.Name -eq $n }, $true)[0]).Extent.Text)) }
$script:vistos = @()
function Test-Sitio($Url) { $script:vistos += $Url; $Url -notmatch 'ollama' }
$env:LOCALAPPDATA = $d; $env:USERPROFILE = $d; $env:Path = "$env:windir\System32"
$GB_LUNA = 9999999; $GB_WINDOWS = 0
Get-Impedimentos (Join-Path $d 'Luna')
'VISTOS ' + ($script:vistos -join ' ')
""", encoding="utf-8-sig")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(guion), str(PS1), str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert "Luna necesita 9999999 GB" in r.stdout and "no puede llegar a Ollama" in r.stdout and "modelos de IA" in r.stdout, r.stderr
    assert "pypi.org" in r.stdout and "registry.ollama.ai" in r.stdout
    texto = PS1.read_text(encoding="utf-8-sig")
    assert texto.index("Get-Impedimentos $Destino)") < texto.index("Conectando con GitHub")
