"""MiSistema se prueba solo: la × de la tarjeta "programas en ejecución" (pedido 2026-12-07: "haz que la IA haga la
prueba y verifique que funcione").

Abre un programa de prueba suyo (nunca toca tus programas), espera a que salga en la tarjeta, da un clic DE VERDAD
en su × (mueve el mouse) y mira si se cerró. Tres casos:
  - ventana: un programa normal          -> debe cerrarse
  - bandeja: vive solo en la bandeja     -> debe cerrarse (se termina)
  - guardar: responde "¿Guardar cambios?" -> NO debe forzarse
Al final la IA lee lo que pasó y da el veredicto.
"""
import configparser
import ctypes
import ctypes.wintypes as wt
import json
import re
import subprocess
import time
from pathlib import Path

import psutil

from . import nucleo, sensores, uso

CARPETA = Path(__file__).resolve().parent.parent / "pruebas"
EXE = CARPETA / "PruebaMiSistema.exe"
NOMBRE = "Prueba MiSistema"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
FUENTE = r"""
using System; using System.Drawing; using System.Windows.Forms;
class Prueba {
  [STAThread] static void Main(string[] a) {
    string modo = a.Length > 0 ? a[0] : "ventana";
    Application.EnableVisualStyles();
    if (modo == "bandeja") {
      var icono = new NotifyIcon(); icono.Icon = SystemIcons.Application; icono.Text = "Prueba MiSistema";
      icono.Visible = true; Application.Run(new ApplicationContext()); return;
    }
    var f = new Form(); f.Text = "Prueba MiSistema"; f.Width = 380; f.Height = 150;
    f.StartPosition = FormStartPosition.CenterScreen;
    f.Controls.Add(new Label { Text = "Ventana de prueba de MiSistema (" + modo + ")", AutoSize = true, Left = 20, Top = 20 });
    if (modo == "guardar")
      f.FormClosing += (s, e) => { if (e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; f.Text = "Prueba MiSistema - Guardar cambios?"; } };
    Application.Run(f);
  }
}
"""
CASOS = (("ventana", True), ("bandeja", True), ("guardar", False))  # (modo, debe cerrarse)

user32 = ctypes.windll.user32


def modelo_vision(cfg):
    """El modelo que lee capturas (qwen3.5:9b acierta mejor que gemma4:e4b los textos chicos, 2026-12-07)."""
    return cfg["vision"].get("modelo_detalle", cfg["vision"]["modelo"])


def _compilar():
    if EXE.exists():
        return
    CARPETA.mkdir(exist_ok=True)
    fuente = CARPETA / "PruebaMiSistema.cs"
    fuente.write_text(FUENTE, encoding="utf-8-sig")
    r = subprocess.run([str(CSC), "/nologo", "/target:winexe", f"/out:{EXE}", "/r:System.Windows.Forms.dll",
                        "/r:System.Drawing.dll", str(fuente)], capture_output=True, text=True)
    if not EXE.exists():
        raise RuntimeError(f"No pude compilar el programa de prueba: {r.stdout[-400:]}")


def _vivos():
    return [p for p in psutil.process_iter(["exe"]) if (p.info["exe"] or "").lower() == str(EXE).lower()]


def _matar_prueba():
    for p in _vivos():
        try:
            p.kill()
        except psutil.Error:
            pass


def _posicion_cerrar(cfg, n):
    """Dónde está en pantalla la × número n: posición del skin + X/Y del medidor en su .ini."""
    from .herramientas import diseno
    panel = next(w for w in diseno.actual()["widgets"] if w.get("tipo") == "panel")
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    archivo = diseno._carpeta_skins() / "MiSistema" / panel["id"] / f"{panel['id']}.ini"
    datos = archivo.read_bytes()
    ini.read_string(datos.decode("utf-16") if datos[:2] in (b"\xff\xfe", b"\xfe\xff") else datos.decode("utf-8-sig"))
    seccion = next(s for s in ini.sections() if re.fullmatch(rf"T\d+Cerrar{n}", s))
    x, y = int(ini[seccion]["X"]), int(ini[seccion]["Y"])  # X = borde derecho (StringAlign=Right)
    # Posición REAL de la ventana del skin: el diseño guarda x=0 y el código lo pega a la derecha al dibujarlo
    # (la 1a prueba daba clic en la esquina izquierda, 2026-12-07).
    vx, vy = _ventana_skin(archivo.name)
    return panel, vx + x - 6, vy + y + 10


def _ventana_skin(nombre_ini):
    encontrada = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cada(hwnd, _):
        h = ctypes.c_void_p(hwnd)
        c, t = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(260)
        user32.GetClassNameW(h, c, 64)
        user32.GetWindowTextW(h, t, 260)
        if c.value == "RainmeterMeterWindow" and t.value.lower().endswith("\\" + nombre_ini.lower()):
            r = wt.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            encontrada.append((r.left, r.top))
        return True

    user32.EnumWindows(cada, 0)
    if not encontrada:
        raise RuntimeError(f"No encontré la ventana del panel ({nombre_ini}): ¿está Rainmeter abierto?")
    return encontrada[0]


def _clic(x, y):
    user32.SetCursorPos(x, y)
    time.sleep(0.3)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # botón izquierdo abajo
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # arriba


def _ultima_linea_panel(cfg, desde):
    try:
        lineas = (sensores.carpeta(cfg) / "vigia.log").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return next((l for l in reversed(lineas[desde:]) if " panel: " in l), "")


def _lineas_log(cfg):
    try:
        return len((sensores.carpeta(cfg) / "vigia.log").read_text(encoding="utf-8").splitlines())
    except OSError:
        return 0


def _un_caso(cfg, modo, debe_cerrarse):
    from .herramientas import diseno
    r = {"caso": modo, "esperado": "se cierra" if debe_cerrarse else "NO se fuerza (pregunta si guardar)"}
    subprocess.Popen([str(EXE), modo])
    time.sleep(2)
    uso.escribir_programas_abiertos(cfg)
    campos = (sensores.carpeta(cfg) / "programas_panel.txt").read_text(encoding="utf-8").split("|")
    if NOMBRE not in campos[1:]:
        r.update(ok=False, paso="no apareció en la tarjeta", lista=[c for c in campos[1:] if c])
        return r
    n = campos[1:].index(NOMBRE) + 1
    time.sleep(3)  # Rainmeter relee la lista cada 2 s
    panel, x, y = _posicion_cerrar(cfg, n)
    diseno.bang(cfg, "!ShowMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    diseno.bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
    time.sleep(1)
    desde = _lineas_log(cfg)
    _clic(x, y)
    fin = time.monotonic() + 15
    while time.monotonic() < fin and (_vivos() if debe_cerrarse else not _ultima_linea_panel(cfg, desde)):
        time.sleep(0.5)
    time.sleep(1)
    cerrado = not _vivos()
    r.update(posicion=n, clic_en=[x, y], cerrado=cerrado, respuesta_del_panel=_ultima_linea_panel(cfg, desde)[20:],
             ok=cerrado == debe_cerrarse)
    _matar_prueba()
    return r


def probar_cierre(cfg):
    """Corre los 3 casos y devuelve el informe con el veredicto de la IA."""
    from pydantic import BaseModel
    from .herramientas import diseno, sistema
    _compilar()
    _matar_prueba()
    # El programa de prueba sale en la tarjeta con este nombre (la IA no tiene que clasificarlo).
    hechas = uso.decisiones_ia(cfg)
    hechas[str(CARPETA).lower()] = {"mostrar": True, "nombre": NOMBRE, "exe": EXE.name}
    (sensores.carpeta(cfg) / "programas_ia.json").write_text(json.dumps(hechas, ensure_ascii=False, indent=1),
                                                            encoding="utf-8")
    antes = wt.POINT()
    user32.GetCursorPos(ctypes.byref(antes))
    resultados = []
    try:
        for modo, debe in CASOS:
            print(f"  [prueba] caso '{modo}'...")
            try:
                resultados.append(_un_caso(cfg, modo, debe))
            except Exception as e:  # noqa: BLE001 - un caso roto no detiene los demás
                resultados.append({"caso": modo, "ok": False, "error": f"{type(e).__name__}: {e}"})
                _matar_prueba()
    finally:
        user32.SetCursorPos(antes.x, antes.y)
        panel = next((w for w in diseno.actual()["widgets"] if w.get("tipo") == "panel"), None)
        if panel:
            diseno.bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
        uso.escribir_programas_abiertos(cfg)
    todo_ok = all(r.get("ok") for r in resultados)

    class Veredicto(BaseModel):
        funciona: bool
        resumen: str

    prompt = ("Eres el verificador de Luna. Se probó la × de la tarjeta 'Programas en ejecución' del panel: "
              "se abrió un programa de prueba, se dio un clic real en su × y se miró si se cerró.\n"
              "Reglas de la función: un programa con ventana o en la bandeja DEBE cerrarse; uno que pregunta "
              "'¿Guardar cambios?' NO debe forzarse.\n"
              f"Resultados medidos:\n{json.dumps(resultados, ensure_ascii=False, indent=1)}\n\n"
              "Di si funciona (true solo si TODOS los casos dieron lo esperado) y un resumen en español de 2 o 3 "
              "frases: qué se probó y qué pasó en cada caso; si algo falló, en qué paso.")
    modelo = cfg["agentes"]["verificador"]["modelo"] if "verificador" in cfg["agentes"] else cfg["agentes"]["optimizacion"]["modelo"]
    try:
        v = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Veredicto, temperatura=0)
        funciona, resumen = v.funciona, v.resumen
    except Exception as e:  # noqa: BLE001 - sin IA queda el resultado medido
        funciona, resumen = todo_ok, f"(La IA no respondió: {e})"
    finally:
        try:
            nucleo.descargar_de_vram(cfg, modelo)
        except Exception:  # noqa: BLE001
            pass
    if funciona != todo_ok:  # la IA no puede aprobar lo que el código midió como fallo (ni al revés)
        resumen += f"\n(Ojo: lo medido dice {'que todo pasó' if todo_ok else 'que hubo un fallo'}; manda lo medido.)"
        funciona = todo_ok
    sistema.bitacora("prueba_panel", "aplicado" if funciona else "falló",
                     {"casos": [r["caso"] for r in resultados]}, resultado=resumen[:300], origen="prueba")
    filas = "\n".join(f"  {'✔' if r.get('ok') else '✘'} {r['caso']}: esperado {r.get('esperado', '?')}; "
                      + (r.get("error") or r.get("paso") or ("se cerró" if r.get("cerrado") else "siguió abierto"))
                      for r in resultados)
    return f"{'FUNCIONA' if funciona else 'NO FUNCIONA'}\n{filas}\n\nIA: {resumen}"


# ---------------- La hora del panel (pedido 2026-12-07: "haz que la IA pruebe que la hora funcione") ----------------

def _leer_ini_panel(panel):
    from .herramientas import diseno
    archivo = diseno._carpeta_skins() / "MiSistema" / panel["id"] / f"{panel['id']}.ini"
    datos = archivo.read_bytes()
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    ini.read_string(datos.decode("utf-16") if datos[:2] in (b"\xff\xfe", b"\xfe\xff") else datos.decode("utf-8-sig"))
    return archivo, ini


def probar_hora(cfg):
    """1) el código revisa que el skin tenga el formato que dice el diseño; 2) se toma una captura de la tarjeta;
    3) la IA con visión LEE la hora que se ve; 4) se compara con la hora real de la PC; 5) la IA da el veredicto."""
    import base64
    import io
    from datetime import datetime, timedelta
    from PIL import ImageGrab
    from pydantic import BaseModel
    from .herramientas import diseno, sistema

    panel = next((w for w in diseno.actual().get("widgets", []) if w.get("tipo") == "panel"), None)
    if panel is None:
        return "NO FUNCIONA\n  ✘ no hay panel en tu diseño."
    if "hora" not in panel.get("tarjetas", []):
        return "NO FUNCIONA\n  ✘ tu panel no tiene la tarjeta de la hora."
    doce = panel.get("hora") == "12h"
    casos = []
    archivo, ini = _leer_ini_panel(panel)
    formato = ini["mHora"]["Format"] if ini.has_section("mHora") else "(no hay medida mHora)"
    esperado_fmt = "%#I:%M" if doce else "%H:%M"
    casos.append({"caso": "formato en el skin", "esperado": esperado_fmt, "visto": formato,
                  "ok": formato == esperado_fmt and (ini.has_section("AmPm") == doce)})

    # Captura de la tarjeta de la hora, con el panel desplegado
    vx, vy = _ventana_skin(archivo.name)
    y0 = int(ini["FondoHora"]["Shape"].split(",")[1])
    _, _, w_, h_ = (int(v) for v in ini["FondoHora"]["Shape"].split("|")[0].split()[1].split(",")[:4])
    diseno.bang(cfg, "!ShowMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    diseno.bang(cfg, "!Redraw", f"MiSistema\\{panel['id']}")
    time.sleep(1.5)
    ahora = datetime.now()
    img = ImageGrab.grab(bbox=(vx, vy + y0, vx + w_, vy + y0 + h_), all_screens=True)
    diseno.bang(cfg, "!HideMeterGroup", "Tarjetas", f"MiSistema\\{panel['id']}")
    ruta = CARPETA / "hora_panel.png"
    CARPETA.mkdir(exist_ok=True)
    img.save(ruta)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    class Lectura(BaseModel):
        hora: str  # "8:18" tal como se ve
        am_pm: str  # "a. m.", "p. m." o "" si no aparece

    modelo = modelo_vision(cfg)
    try:
        for m in nucleo.modelos_en_vram(cfg):
            if m != modelo:
                nucleo.descargar_de_vram(cfg, m)
        print(f"  [prueba] {modelo} está leyendo la hora de la captura...")
        leido = nucleo.chat_json(cfg, modelo, [{"role": "user", "images": [base64.b64encode(buf.getvalue()).decode()],
                                                "content": "Es una tarjeta de un panel de escritorio. Copia EXACTAMENTE "
                                                "la hora grande que se ve (p. ej. '8:18' o '20:18') y, si hay, el "
                                                "texto chico a su lado ('a. m.' o 'p. m.'). No inventes: si no hay "
                                                "a. m./p. m., am_pm = ''."}], Lectura, temperatura=0)
    except Exception as e:  # noqa: BLE001
        nucleo.descargar_de_vram(cfg, modelo)
        return f"NO FUNCIONA\n  ✘ la IA no pudo leer la captura ({e}). Captura: {ruta}"

    # Lo que DEBERÍA verse en este minuto (o el anterior/siguiente: la captura pudo caer en el cambio de minuto)
    def como_se_ve(t):
        if doce:
            return f"{t.hour % 12 or 12}:{t.minute:02d}", "a. m." if t.hour < 12 else "p. m."
        return f"{t.hour:02d}:{t.minute:02d}", ""
    validas = [como_se_ve(ahora + timedelta(minutes=d)) for d in (-1, 0, 1)]
    hora_leida = leido.hora.strip().lstrip("0") or "0"
    norm = lambda s: s.replace(".", "").replace(" ", "").lower()
    coincide = any(hora_leida == h.lstrip("0") or hora_leida == h for h, _ in validas)
    ampm_ok = (not doce and not leido.am_pm.strip()) or (doce and norm(leido.am_pm) == norm(validas[1][1]))
    casos.append({"caso": "hora que se ve", "esperado": " ".join(validas[1]).strip(),
                  "visto": f"{leido.hora} {leido.am_pm}".strip(), "ok": coincide})
    casos.append({"caso": "a. m./p. m.", "esperado": validas[1][1] or "(nada, formato 24 h)",
                  "visto": leido.am_pm or "(nada)", "ok": ampm_ok})
    todo_ok = all(c["ok"] for c in casos)

    class Veredicto(BaseModel):
        funciona: bool
        resumen: str

    prompt = (f"Eres el verificador de Luna. Se probó el reloj del panel (formato pedido: "
              f"{'12 horas' if doce else '24 horas'}). Hora real de la PC al tomar la captura: "
              f"{ahora:%H:%M} (24 h). Resultados medidos (la hora que se ve la leyó la IA con visión):\n"
              f"{json.dumps(casos, ensure_ascii=False, indent=1)}\n\nDi si funciona (true solo si todo coincide) y "
              "un resumen en español de 2 frases.")
    try:
        v = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Veredicto, temperatura=0)
        funciona, resumen = v.funciona, v.resumen
    except Exception as e:  # noqa: BLE001
        funciona, resumen = todo_ok, f"(La IA no respondió: {e})"
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    if funciona != todo_ok:
        resumen += f"\n(Ojo: lo medido dice {'que todo coincide' if todo_ok else 'que algo no coincide'}; manda lo medido.)"
        funciona = todo_ok
    sistema.bitacora("prueba_hora", "aplicado" if funciona else "falló", {"formato": panel.get("hora", "24h")},
                     resultado=resumen[:300], origen="prueba")
    filas = "\n".join(f"  {'✔' if c['ok'] else '✘'} {c['caso']}: esperado {c['esperado']}; se ve {c['visto']}"
                      for c in casos)
    return f"{'FUNCIONA' if funciona else 'NO FUNCIONA'}\n{filas}\n\nIA: {resumen}\nCaptura: {ruta}"
