"""`luna optimiza fortnite`: la IA decide cómo optimizar Fortnite a partir de lo MEDIDO en una partida (2026-12-09).

Usuario: "haz que la IA optimice Fortnite" + "la IA debe medir eso". Reparto (como el resto de MiSistema):
- El CÓDIGO mide: la última partida registrada (partida.py + PresentMon + observador.py) y la configuración actual
  de Fortnite (GameUserSettings.ini) y de Windows. Números, no impresiones.
- La IA (9B) decide qué cambiar y por qué, SOLO entre ajustes permitidos y valores válidos (AJUSTES).
- El código valida, añade lo que la IA omita si es claro (GPU crash debugging encendido = modo de depuración que
  cuesta rendimiento), muestra el plan, pregunta, respalda el .ini, aplica y lo anota en la bitácora.
- Se aplica con Fortnite CERRADO: al salir, el juego reescribe el .ini y borraría el cambio. Si está abierto, espera.
Después: otra partida con `luna registra partida con ia` para medir si mejoró.
"""
import csv
import json
import os
import re
import shutil
import statistics
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import psutil

from . import fps, nucleo, partida, sensores

INI = Path(os.path.expandvars(r"%LOCALAPPDATA%\FortniteGame\Saved\Config\WindowsClient\GameUserSettings.ini"))
PROCESO = "FortniteClient-Win64-Shipping.exe"
CALIDAD = {"0", "1", "2", "3"}
# clave del .ini -> (valores válidos, qué es; la IA lo lee)
AJUSTES = {
    "FrameRateLimit": ({"0", "60", "120", "144", "160", "165", "240"},
                       "tope de FPS (0 = sin tope). Con pantalla de N Hz, un tope un poco abajo de N da cuadros parejos"),
    "bUseGPUCrashDebugging": ({"False", "True"}, "depuración de fallas de GPU (Fortnite la prende tras un crash)"),
    "bUseDynamicResolution": ({"False", "True"}, "resolución dinámica (baja la resolución sola cuando cae el FPS)"),
    "bShowGrass": ({"False", "True"}, "pasto"),
    "sg.ViewDistanceQuality": (CALIDAD, "distancia de visión 0-3"),
    "sg.FoliageQuality": (CALIDAD, "follaje 0-3"),
    "sg.TextureQuality": (CALIDAD, "texturas 0-3 (usa memoria de video)"),
    "sg.ShadingQuality": (CALIDAD, "sombreado 0-3"),
    "sg.LandscapeQuality": (CALIDAD, "terreno 0-3"),
    "sg.AntiAliasingQuality": (CALIDAD, "suavizado 0-3"),
    "sg.ShadowQuality": (CALIDAD, "sombras 0-3 (0 = sin sombras; 2-3 prende sombras virtuales: MUY caro)"),
    "sg.GlobalIlluminationQuality": (CALIDAD, "iluminación global 0-3 (2-3 prende Lumen: MUY caro)"),
    "sg.ReflectionQuality": (CALIDAD, "reflejos 0-3 (2-3 prende reflejos Lumen: caro)"),
    "sg.PostProcessQuality": (CALIDAD, "posproceso 0-3 (barato)"),
    "sg.EffectsQuality": (CALIDAD, "efectos 0-3 (explosiones, humo: cuesta en peleas)"),
    "sg.ResolutionQuality": ({"50", "67", "75", "100"}, "porcentaje de resolución 3D (OJO: con DLSS activo lo ignora: "
                             "manda el rango de DLSS)"),
    # Usuario (2026-12-09): "busca más configuraciones que se pueden cambiar antes de armar el plan".
    "LatencyTweak2": ({"0", "1", "2"}, "NVIDIA Reflex: 0 apagado, 1 encendido, 2 encendido + boost (sube relojes de la "
                                       "GPU para bajar latencia cuando el límite es el procesador; gasta un poco más)"),
    "DisplayGamma": ({"2.0", "2.2", "2.4", "2.6"}, "brillo (2.2 = normal; más alto = más claro: ayuda a ver en zonas "
                                                   "oscuras, demasiado alto lava los colores)"),
    "UserInterfaceContrast": ({"0.8", "1.0", "1.2"}, "contraste de la interfaz/HUD (1.0 = normal)"),
    "bUseNanite": ({"False", "True"}, "geometría virtualizada Nanite (más detalle a distancia; usa memoria de video y "
                                      "GPU; SOLO para el plan Calidad)"),
}
# Ajustes que la IA VE pero no cambia (inflan la medición o su significado no está comprobado en esta PC):
SOLO_LECTURA = {
    "FortAntiAliasingMethod": "método de suavizado/escalado (DLSS, TSR...)",
    "DLSSQuality": "modo de DLSS (número interno de Fortnite)",
    "bEnableDLSSFrameGeneration": "generación de cuadros DLSS: duplica los FPS mostrados pero son cuadros inventados "
                                  "y sube la latencia; no se usa en las pruebas porque engaña la medición",
    "bUseVSync": "sincronización vertical", "bMotionBlur": "desenfoque de movimiento",
    "FullscreenMode": "0 = pantalla completa exclusiva", "ResolutionSizeX": "ancho", "ResolutionSizeY": "alto",
    "LastCPUBenchmarkResult": "puntaje del procesador según la prueba propia de Fortnite",
    "LastGPUBenchmarkResult": "puntaje de la tarjeta según la prueba propia de Fortnite",
    "bIsEnergySavingEnabledFocusLoss": "ahorra energía (≈30 FPS) cuando Fortnite no está al frente",
    # Preferencias visuales/accesibilidad (2026-12-09): la IA las VE pero no las cambia sola. Son del usuario
    # (vista, accesibilidad); el modo daltónico puede ser una necesidad, no un gusto.
    "bUseHDRDisplayOutput": "HDR",
}
LOG = INI.parents[2] / "Logs" / "FortniteGame.log"


# Modo daltónico por perfil (usuario 2026-12-09: "competitivo usa daltonismo"). Profesionales: Protanope 5-7
# (dotesports/theglobalgaming/progameguides; no cambia los FPS). Vive en la cuenta de Epic: Fortnite compara su
# copia local con la del servidor al iniciar y la reemplaza si no coincide, así que editar el archivo no sirve y
# arriesga toda la configuración. La IA lo REVISA y dice qué poner en el menú (se guarda en la cuenta).
DALTONICO = {"Competitivo": ("Protanope", 6.0), "Rendimiento": ("Off", None), "Equilibrado": ("Off", None),
             "Calidad": ("Off", None)}  # Máximo rendimiento: no importa (no cambia los FPS)


def aviso_daltonico(nombre, actual=None):
    """Qué cambiar a mano en Video > Modo daltónico para este perfil, o "" si ya está bien."""
    if nombre not in DALTONICO:
        return ""
    actual = actual if actual is not None else preferencias_visuales()
    modo, fuerza = DALTONICO[nombre]
    tiene = actual.get("modo_daltonico", "")
    if modo == "Off":
        return "" if tiene.startswith("Off") else (f"En Fortnite > Video pon Modo daltónico: Apagado (tienes {tiene}): "
                                                   f"{nombre} busca los colores reales.")
    if tiene == modo and actual.get("intensidad_daltonico") in (5.0, 6.0, 7.0):
        return ""
    return (f"En Fortnite > Video pon Modo daltónico: {modo}, intensidad {int(fuerza)} (lo que usan los profesionales "
            f"en competitivo; tienes {tiene}). Se guarda en tu cuenta.")


def preferencias_visuales():
    """Modo daltónico e intensidad: viven en ClientSettings.Sav (cuenta de Epic, comprimido con zlib). Solo lectura:
    ese archivo se sube a los servidores de Epic y escribirlo mal puede borrar toda la configuración del usuario."""
    import glob
    import struct
    import zlib
    salida = {}
    for p in glob.glob(str(INI.parents[2] / "Cloud" / "*" / "ClientSettings.Sav")):
        try:
            d = zlib.decompress(Path(p).read_bytes()[16:])
        except (OSError, zlib.error):
            continue
        modo = re.search(rb"EColorBlindMode::(\w+)", d)
        # Fortnite solo guarda lo que NO está en su valor normal: si no aparece, está apagado (2026-12-09: estaba
        # Protanope 7 y desapareció del archivo al cambiarlo en el juego).
        salida["modo_daltonico"] = modo.group(1).decode() if modo else "Off (normal)"
        j = d.find(b"ColorBlindStrength\x00")
        if j >= 0:
            pos = d.find(b"FloatProperty\x00", j) + len(b"FloatProperty\x00")
            try:  # tamaño (int64) + 1 byte de tag, luego el float
                salida["intensidad_daltonico"] = round(struct.unpack("<f", d[pos + 9:pos + 13])[0], 1)
            except struct.error:
                pass
    return salida


RECOMENDADO = "recomendado-fortnite.json"


def recomendado_fortnite():
    """Lo que eligió el botón "Ajustar calidad automáticamente" de Fortnite para esta PC (la IA no puede apretarlo:
    lo aprieta el usuario y `guardar_recomendado` lo lee del .ini)."""
    from . import nucleo
    f = sensores.carpeta(nucleo.cargar_config()) / "fortnite" / RECOMENDADO
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def guardar_recomendado(ini=INI):
    from . import nucleo
    actual = leer_ini(ini)
    rec = {"fecha": datetime.now().isoformat(timespec="seconds"),
           "config": {k: _normal(k, v) for k, v in actual.items() if k in AJUSTES or k in ("FortAntiAliasingMethod",
                                                                                          "DLSSQuality")},
           "nota": "autoajuste de Fortnite (usa su prueba de CPU/GPU). Equilibrado parte de aquí."}
    f = sensores.carpeta(nucleo.cargar_config()) / "fortnite" / RECOMENDADO
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def contexto_juego(ini=INI, log=LOG):
    """Lo que la IA debe SABER del juego aunque no lo cambie: ajustes de solo lectura + lo que Fortnite decidió al
    arrancar según su propio log (API gráfica, rango real de resolución de DLSS, ajustes por modo)."""
    texto = ini.read_text(encoding="utf-8-sig", errors="replace") if ini.exists() else ""
    ctx = {k: {"valor": m.group(1).strip(), "que_es": d} for k, d in SOLO_LECTURA.items()
           for m in [re.search(rf"^{re.escape(k)}=(.*)$", texto, re.M)] if m}
    try:  # periféricos (2026-12-10): monitor/Hz, mouse y su config de Windows, audio, controles
        from . import nucleo as _n
        pf = sensores.carpeta(_n.cargar_config()) / "perifericos.json"
        if pf.exists():
            ctx["perifericos"] = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    rec = recomendado_fortnite()
    if rec:
        ctx["recomendado_por_fortnite"] = rec  # base de Equilibrado (usuario 2026-12-09)
    ctx["preferencias_visuales_del_usuario"] = {**preferencias_visuales(),
                                                "nota": "accesibilidad/gusto del usuario: no se cambian, solo se "
                                                        "toman en cuenta (p. ej. claridad en Competitivo)"}
    try:
        lg = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ctx
    for clave, patron in {"api_grafica": r"RHI (\S+ with Feature Level \S+) is supported and will be used",
                          "dlss_activo": r"Applying r\.NGX\.DLSS\.Enable=(\d)",
                          "resolucion_dinamica_real": r"Setting dynamic resolution to \[([^\]]+)\]",
                          "porcentaje_3d_real": r"Overriding user's sg\.ResolutionQuality with r\.ScreenPercentage=([\d.]+)",
                          "ajustes_del_modo": r"Applied SubMode settings - ([^\r\n]+)"}.items():
        hallado = re.findall(patron, lg)
        if hallado:
            ctx[clave] = hallado[-1]
    return ctx
PLANES = ("Rendimiento", "Equilibrado", "Calidad")
# Usuario (2026-12-09): "deja los FPS ilimitados para todos los modos y tener una estimación mejorada": con tope
# la medición no muestra cuánto da de verdad la PC. Todos los planes van con FrameRateLimit=0, diga lo que diga el 9B.
TOPE_FPS = "0"


def leer_ini(ini=INI):
    texto = ini.read_text(encoding="utf-8-sig", errors="replace")
    claves = [*AJUSTES, *(e for par in ESPEJOS.values() for e in par), *RHI, "FortAntiAliasingMethod", "DLSSQuality", *VISUALES]
    salida = {k: m.group(1).strip() for k in claves
              for m in [re.search(rf"^{re.escape(k)}=(.*)$", texto, re.M)] if m}
    for k, bus in VOLUMENES.items():
        m = re.search(rf'^UserMixCurrentValues=\(BusName="{bus}",Volume=([\d.]+)\)', texto, re.M)
        if m:
            salida[k] = m.group(1)
    return salida


# Audio (usuario 2026-12-09: "también configura el audio"). Los volúmenes están en el .ini normal
# ([/Script/FortniteUIAudio.FortAudioUserMixGameUserSettings], 0.0-1.0). Sonido 3D para audífonos y "visualizar
# efectos de sonido" NO están en el .ini (cuenta de Epic): la IA los recomienda, no los escribe.
# Los 10 volúmenes que guarda la cuenta (BusNameVolumesMap del ClientSettings.Sav, leídos 2026-12-09). Fortnite
# copia los de la cuenta ENCIMA del .ini al abrir: el .ini no sirve para cambiarlos (se probó). La IA los LEE de la
# cuenta y dice cuáles mover en el menú.
VOLUMENES = {"Vol.Principal": "CB_Slider_Main", "Vol.Musica": "CB_Slider_Music", "Vol.Efectos": "CB_Slider_SFX",
             "Vol.Dialogos": "CB_Slider_Dialogue", "Vol.Chat": "CB_Slider_Chat"}
NOMBRE_VOLUMEN = {"CB_Slider_Main": "Volumen principal", "CB_Slider_Music": "Música", "CB_Slider_SFX": "Efectos de sonido",
                  "CB_Slider_Dialogue": "Diálogos", "CB_Slider_Cinematics": "Cinemáticas", "CB_Slider_Chat": "Chat de voz",
                  "CB_Slider_PIP": "Imagen en imagen", "CB_Slider_LobbyMusic": "Música de la sala",
                  "CB_Slider_Pilgrim_Music": "Música de Festival", "CB_Slider_DelMar_Music": "Música de Rocket Racing"}
# Por perfil (0-100). Guías competitivas (prosettings.net, 1v9.gg, videogamer): música abajo, efectos arriba
# (pasos, cofres, disparos), diálogos bajos para que no tapen pasos. Festival y Rocket Racing son otros modos: se
# dejan como estén. Máximo rendimiento: el audio no cambia los FPS; se deja el del usuario.
AUDIO = {
    "Competitivo": {"CB_Slider_Main": 100, "CB_Slider_Music": 0, "CB_Slider_SFX": 100, "CB_Slider_Dialogue": 25,
                    "CB_Slider_Cinematics": 50, "CB_Slider_Chat": 80, "CB_Slider_PIP": 0, "CB_Slider_LobbyMusic": 30},
    "Rendimiento": {"CB_Slider_Main": 100, "CB_Slider_Music": 30, "CB_Slider_SFX": 80, "CB_Slider_Dialogue": 50,
                    "CB_Slider_Cinematics": 80, "CB_Slider_Chat": 100, "CB_Slider_LobbyMusic": 50},
    "Equilibrado": {"CB_Slider_Main": 100, "CB_Slider_Music": 40, "CB_Slider_SFX": 70, "CB_Slider_Dialogue": 60,
                    "CB_Slider_Cinematics": 100, "CB_Slider_Chat": 100, "CB_Slider_LobbyMusic": 70},
    "Calidad": {"CB_Slider_Main": 100, "CB_Slider_Music": 60, "CB_Slider_SFX": 80, "CB_Slider_Dialogue": 70,
                "CB_Slider_Cinematics": 100, "CB_Slider_Chat": 100, "CB_Slider_LobbyMusic": 100}}


def volumenes_cuenta():
    """{bus: 0-100} de la cuenta de Epic (solo lectura)."""
    import glob
    import struct
    import zlib
    for p in glob.glob(str(INI.parents[2] / "Cloud" / "*" / "ClientSettings.Sav")):
        try:
            d = zlib.decompress(Path(p).read_bytes()[16:])
        except (OSError, zlib.error):
            continue
        return {m.group(1).decode(): round(struct.unpack("<f", d[m.end():m.end() + 4])[0] * 100)
                for m in re.finditer(rb"(CB_Slider_\w+)\x00", d) if len(d) >= m.end() + 4}
    return {}


def aviso_audio(nombre, actuales=None):
    """Qué volúmenes mover en Fortnite > Audio para este perfil ("" si ya están)."""
    meta = AUDIO.get(nombre)
    if not meta:
        return ""
    actuales = volumenes_cuenta() if actuales is None else actuales
    mover = [f"{NOMBRE_VOLUMEN[b]} {v}" + (f" (tienes {actuales[b]})" if b in actuales else "")
             for b, v in meta.items() if actuales.get(b) != v]
    return ("En Fortnite > Audio pon: " + ", ".join(mover) + ".") if mover else ""
AUDIO_MANUAL = {"Competitivo": "En Fortnite > Audio: Sonido 3D para audífonos ENCENDIDO y Visualizar efectos de "
                               "sonido ENCENDIDO (ver de dónde vienen pasos y disparos)."}


def _normal(k, v):
    if v in ("", None):
        return v
    if k in VOLUMENES:
        return f"{float(v):.2f}"
    if k in VISUALES:
        return f"{float(v):.1f}"
    return str(int(float(v))) if k in DECIMALES else v


def hz_pantalla():
    try:
        import subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_VideoController | Select -First 1).CurrentRefreshRate"],
                           capture_output=True, text=True, timeout=30, creationflags=sensores.SIN_VENTANA)
        return int(r.stdout.strip())
    except (ValueError, OSError):
        return None


def ultima_sesion(cfg):
    c = partida.carpeta(cfg)
    hechas = sorted(c.glob("*-sin_ia.json"))  # la base: partida SIN la IA (los perfiles se miden contra ella)
    return hechas[-1].with_suffix("") if hechas else None


def medir(cfg, base, proceso=PROCESO, validos_fn=None):
    """Mediciones de la partida `base` (ruta sin extensión). Solo cuenta los segundos con Fortnite AL FRENTE: con
    otra ventana encima Fortnite se limita solo a ~30 FPS y eso no es rendimiento."""
    res = json.loads(base.with_suffix(".json").read_text(encoding="utf-8-sig"))
    pm = Path(str(base) + "-fps.csv")
    cuadros = fps.leer_cuadros(pm, proceso) if pm.exists() else []
    if not cuadros or not res.get("inicio"):
        return None
    inicio = _inicio_presentmon(pm, res)
    act_f = Path(str(base) + "-actividad.csv")
    frente = {}
    if act_f.exists():
        for r in csv.DictReader(open(act_f, encoding="utf-8")):
            frente[r["hora"][11:19]] = r["proceso_al_frente"].lower() == proceso.lower()
    por_seg = {}
    for t, ms in cuadros:
        por_seg.setdefault(int(t), []).append(ms)
    seg_hora = {k: (inicio + timedelta(seconds=k)).strftime("%H:%M:%S") for k in por_seg}
    # sin observador: se toman los segundos > 40 FPS como "al frente" (en segundo plano Fortnite va a ~30)
    fin = _fin_presentmon(inicio, res)
    validos = (validos_fn or segundos_validos)(inicio, por_seg, inicio, fin)
    al_frente = [k for k in por_seg if k in validos
                 and frente.get(seg_hora[k], proceso == PROCESO and 1000 * len(por_seg[k]) / sum(por_seg[k]) > 40)]
    if not al_frente:
        return None
    ms_frente = [m for k in al_frente for m in por_seg[k]]
    fps_seg = sorted(1000 * len(por_seg[k]) / sum(por_seg[k]) for k in al_frente)
    q = lambda p: round(fps_seg[min(len(fps_seg) - 1, int(p * len(fps_seg)))])
    horas_medidas = {seg_hora[k] for k in al_frente}
    with base.with_suffix(".csv").open(encoding="utf-8") as archivo:
        filas = [f for f in csv.DictReader(archivo) if f.get("hora", "")[11:19] in horas_medidas]
    if not filas:
        return None
    num = lambda k: [float(f[k]) for f in filas if f.get(k) not in (None, "", "None")]
    ev_f = Path(str(base) + "-eventos.jsonl")
    apariciones = {}
    if ev_f.exists():
        ruido = ("conhost", "nvidia-smi", "svchost", "runtimebroker", "backgroundtask", "dllhost", "wmiprvse",
                 "powershell", "python", "searchprotocol", "searchfilter", "audiodg", "cmd.exe", "vssvc")
        bajos = {seg_hora[k] for k in al_frente if 1000 * len(por_seg[k]) / sum(por_seg[k]) < 0.6 * q(0.5)}
        for linea in open(ev_f, encoding="utf-8"):
            e = json.loads(linea)
            if e["tipo"] == "programa_abierto" and not e["nombre"].lower().startswith(ruido):
                h = datetime.fromisoformat(e["hora"])
                # ±3 s: la hora de PresentMon y la del observador se separan 1-2 s (arrancan en procesos distintos)
                cerca = any((h + timedelta(seconds=d)).strftime("%H:%M:%S") in bajos for d in range(-3, 7))
                a = apariciones.setdefault(e["nombre"], {"veces": 0, "con_bajon": 0})
                a["veces"] += 1
                a["con_bajon"] += cerca
    r = fps.resumen(ms_frente)
    return {"partida": base.name, "segundos_medidos": len(al_frente), "minutos_al_frente": round(len(al_frente) / 60, 1),
            "fps_promedio": r["fps"], "fps_1pc_bajo": r["fps_1pc_bajo"],
            "fps_por_segundo": {"p5": q(0.05), "mediana": q(0.5), "p95": q(0.95)},
            # Usuario (2026-12-09): "guarda FPS estables, máxima baja y máxima alta también".
            # Estables = % de segundos dentro de ±10 % de la mediana (más alto = más parejo) + variación (desv/prom).
            # el mínimo absoluto cae en pantallas de carga o al reaparecer (1-16 FPS en todas las partidas): por eso
            # también el "mínimo jugable" = el 1 % de segundos más bajos.
            "fps_minimo_seg": round(fps_seg[0]), "fps_minimo_jugable": q(0.01), "fps_maximo_seg": round(fps_seg[-1]),
            "fps_estables_pct": round(100 * sum(abs(f - q(0.5)) <= 0.1 * q(0.5) for f in fps_seg) / len(fps_seg)),
            "fps_variacion_pct": round(100 * statistics.pstdev(fps_seg) / statistics.mean(fps_seg), 1),
            "gpu_uso_pct_prom": round(statistics.mean(num("gpu_uso_pct")), 1),
            "gpu_temp_max_c": max(num("gpu_temp_c")), "vram_max_mb": max(num("vram_mb")), "vram_total_mb": 8188,
            "cpu_total_pct_prom": round(statistics.mean(num("cpu_pct")), 1),
            "cpu_fortnite_pct_prom": round(statistics.mean(num("juego_cpu_pct")), 1),
            # lo que gasta la propia medición (PresentMon, observador, registro): jugando sin medir habría algo más
            "medicion_cpu_pct_prom": round(statistics.mean(num("medicion_cpu_pct")), 2) if num("medicion_cpu_pct")
            else "no medido (partida anterior a 2026-12-09 22:50)",
            **_segundo_plano(num, filas, r["fps"]),
            "programas_que_aparecieron": apariciones}


def plan_ia(cfg, medicion, actuales, hz):
    from pydantic import BaseModel, Field

    class Cambio(BaseModel):
        clave: str
        valor: str
        motivo: str = Field(max_length=400)

    class Opcion(BaseModel):
        nombre: str
        cambios: list[Cambio]
        que_esperar: str = Field(max_length=500)

    class Plan(BaseModel):
        planes: list[Opcion]
        recomendaciones: list[str]
        resumen: str = Field(max_length=700)

    permitidos = "\n".join(f"- {k}: {sorted(v)} — {d}" for k, (v, d) in AJUSTES.items())
    prompt = (
        "Configura Fortnite en la PC del usuario (RTX 4060 Ti 8 GB, DLSS) con base SOLO en estas mediciones reales "
        "de una partida suya (segundos con Fortnite al frente).\n"
        f"Pantalla: {hz} Hz.\nMediciones:\n{json.dumps(medicion, ensure_ascii=False, indent=1)}\n"
        f"Configuración actual:\n{json.dumps(actuales, ensure_ascii=False)}\n"
        f"Lo que el juego decidió y ajustes que NO puedes cambiar (solo para entender):\n"
        f"{json.dumps(contexto_juego(), ensure_ascii=False)}\n"
        f"Ajustes que puedes cambiar (clave: valores válidos — qué es):\n{permitidos}\n"
        "FrameRateLimit va SIEMPRE en 0 (sin tope; el usuario lo pidió): no lo cambies.\n"
        "Da EXACTAMENTE 3 planes, en este orden, hasta donde llega ESTA PC sin exagerar (el usuario lo pidió así):\n"
        f"1. Rendimiento: lo más fluido; FPS parejos cerca de los {hz} Hz y el '1 % bajo' (tirones) lo más alto. "
        "BAJA los gráficos que cuestan FPS y procesador (distancia de visión, follaje, efectos, sombras, "
        "posproceso, terreno, sombreado); el usuario lo pidió: 'que cambie los gráficos para más rendimiento'. "
        "Las texturas pueden quedarse si sobra memoria de video. Sin exagerar: que se siga viendo nítido "
        "(resolución 3D al menos 75).\n"
        "2. Equilibrado: rendimiento y calidad; se ve bien y no baja de ~120 FPS en lo normal.\n"
        "3. Calidad: lo más bonito que esta PC aguanta jugando cómodo (que casi nunca baje de ~90 FPS).\n"
        "Para medir el margen usa los números: el uso promedio de la GPU (si va lejos del 100 % hay margen para "
        "calidad), la memoria de video usada contra la total (texturas), el FPS p5/mediana/p95 y el 1 % bajo. "
        "'Sin exagerar' = nada que la medición diga que no aguanta (p. ej. Lumen o sombras virtuales en 3 con "
        "poco margen). En cada cambio, el motivo en UNA frase corta con un número medido. 'que_esperar': qué notará y que es un "
        "cálculo hasta medirlo en otra partida.\n"
        "Si un programa aparece junto a bajones, ponlo en 'recomendaciones' (no se cambia aquí). "
        "No inventes claves ni valores. Responde en español.")
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    try:
        return nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Plan, intentos=3,
                                # la respuesta de 3 planes pasa de 9 000 caracteres: con el límite normal de Ollama
                                # se cortaba a la mitad ("EOF while parsing", 2026-12-09)
                                options={"temperature": 0, "num_ctx": 16384, "num_predict": 8192})
    finally:
        nucleo.descargar_de_vram(cfg, modelo)


def plan_calidad(cfg, hz, previo, avisar=print):
    """Rehace SOLO el plan Calidad encima de Equilibrado, con la medición REAL de la partida Equilibrado.
    Usuario (2026-12-09): "la configuración tiene que partir de la que le quede al PC" + "busca más configuraciones
    antes de armar el plan". Rendimiento y Equilibrado no se tocan: ya están medidos."""
    from pydantic import BaseModel, Field

    sesiones = sorted((sensores.carpeta(cfg) / "partidas").glob("*-equilibrado_ia.json"))
    if not sesiones:
        return None
    base_eq = sesiones[-1].with_suffix("")
    medicion = medir(cfg, base_eq)
    if medicion is None:
        return None
    eq_cambios, _ = validar(previo["plan"]["planes"][1], previo["actuales"], "Equilibrado")
    config_eq = {**previo["actuales"], **{k: v for k, (v, _) in eq_cambios.items()}, "FrameRateLimit": TOPE_FPS}

    class Cambio(BaseModel):
        clave: str
        valor: str
        motivo: str = Field(max_length=300)

    class Opcion(BaseModel):
        nombre: str
        cambios: list[Cambio]
        que_esperar: str = Field(max_length=500)

    permitidos = "\n".join(f"- {k}: {sorted(v)} — {d}" for k, (v, d) in AJUSTES.items() if k != "FrameRateLimit")
    prompt = (
        "Arma SOLO el plan 'Calidad' de Fortnite para esta PC (Ryzen 7 5800X, RTX 4060 Ti 8 GB, DLSS). Parte de la "
        "configuración EQUILIBRADO, que ya se jugó y midió. Calidad = Equilibrado + subir gráficos donde la medición "
        "diga que sobra margen; NUNCA bajes nada de Equilibrado.\n"
        f"Pantalla: {hz} Hz. FPS sin tope (no toques FrameRateLimit).\n"
        f"Medición real de la partida Equilibrado:\n{json.dumps(medicion, ensure_ascii=False, indent=1)}\n"
        f"Configuración Equilibrado (punto de partida):\n{json.dumps(config_eq, ensure_ascii=False)}\n"
        f"Lo que el juego decidió y ajustes que NO puedes cambiar (solo para entender):\n"
        f"{json.dumps(contexto_juego(), ensure_ascii=False)}\n"
        f"Ajustes que puedes cambiar:\n{permitidos}\n"
        "Objetivo: lo más bonito que aguante jugando cómodo (que casi nunca baje de ~90 FPS). Usa los números: si el "
        "uso de GPU va lejos del 100 % hay margen; la memoria de video usada contra la total decide Nanite y texturas. "
        "Considera iluminación global, reflejos, sombras, Nanite y Reflex. Sin exagerar: no pongas Lumen y sombras "
        "virtuales en 3 a la vez con 8 GB. Cada motivo en UNA frase con un número medido. No inventes claves. Español.")
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    avisar("La IA arma el plan Calidad encima de Equilibrado con lo medido en esa partida...")
    try:
        op = nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Opcion, intentos=3,
                              options={"temperature": 0, "num_ctx": 16384, "num_predict": 4096}).model_dump()
    finally:
        nucleo.descargar_de_vram(cfg, modelo)
    op["nombre"] = "Calidad"
    op["_desde"] = base_eq.name
    return op


def validar(opcion, actuales, nombre=""):
    """Solo claves y valores permitidos, y solo lo que cambia de verdad. + lo que la IA omita y es claro.
    Rendimiento nunca SUBE una calidad: el 9B puso sg.EffectsQuality 0 -> 2 diciendo "se bajan a 2" (2026-12-09)."""
    cambios, descartes = {}, []
    for c in opcion["cambios"]:
        k, v = str(c["clave"]).strip(), str(c["valor"]).strip()
        if k in ("FrameRateLimit",):
            v = v.split(".")[0]
        if v.lower() in ("true", "false"):
            v = v.capitalize()
        if k not in AJUSTES or v not in AJUSTES[k][0]:
            descartes.append(f"{k}={v} (no permitido)")
        elif k == "FrameRateLimit" and v != TOPE_FPS:
            descartes.append(f"{k}={v} (pediste FPS ilimitados en todos los modos)")
        elif nombre == "Rendimiento" and k.startswith("sg.") and k != "sg.ResolutionQuality" \
                and actuales.get(k, "").isdigit() and int(v) > int(actuales[k]):
            descartes.append(f"{k}={v} (subía la calidad en el plan de rendimiento)")
        elif k == "bUseNanite" and v == "True" and nombre != "Calidad":
            descartes.append(f"{k}={v} (Nanite solo va en el plan Calidad)")
        elif k == "sg.ResolutionQuality" and int(v) < 75:
            descartes.append(f"{k}={v} (borroso: mínimo 75)")
        elif _normal(k, actuales.get(k, "")) != v:
            cambios[k] = (v, c["motivo"])
    if actuales.get("bUseGPUCrashDebugging") == "True" and "bUseGPUCrashDebugging" not in cambios:
        cambios["bUseGPUCrashDebugging"] = ("False", "Agregado por el código: es un modo de depuración que Fortnite "
                                            "deja prendido tras un crash y cuesta rendimiento.")
    return cambios, descartes


def objetivo_plan(base_ini, validos, i):
    """Configuración completa del plan i. Rendimiento y Equilibrado parten de la base; Calidad parte de
    EQUILIBRADO (lo que ya se midió que le queda a la PC) y nunca baja ningún gráfico respecto a él.
    Usuario (2026-12-09): "la configuración tiene que partir de la que le quede al PC, no de la que tenía"
    (Calidad volvía los efectos de 2 a 0 porque partía del .ini original)."""
    objetivo = {k: (_normal(k, v), "valor de la partida base") for k, v in base_ini.items()}
    if PLANES[i] == "Calidad" and len(validos) > 1:
        objetivo.update(validos[PLANES.index("Equilibrado")][1])
        for k, (v, motivo) in validos[i][1].items():
            previo = objetivo.get(k, ("", ""))[0]
            if k.startswith("sg.") and previo.isdigit() and v.isdigit() and int(v) < int(previo):
                continue  # Calidad no baja lo que Equilibrado ya subió
            objetivo[k] = (v, motivo)
        return objetivo
    objetivo.update(validos[i][1])
    return objetivo


# Fortnite guarda aparte los valores "deseados" de iluminación global y reflejos (Lumen) y, al entrar a cada modo
# ("Applied SubMode settings - Nanite 0 | GlobalIllumination 0 | Reflection 0" en su log), los copia ENCIMA de
# sg.*. Si solo se cambia sg.*, el juego lo regresa (2026-12-09: Calidad pedía GI 1 / reflejos 2 y quedaron en 0).
ESPEJOS = {"sg.GlobalIlluminationQuality": ("DesiredGlobalIlluminationQuality", "PreNaniteGlobalIlluminationQuality"),
           "sg.ReflectionQuality": ("DesiredReflectionQuality", "PreNaniteReflectionQuality"),
           # 2026-12-09: en modo Rendimiento (sin escalador) Fortnite usa NeverUpscaledResolutionQuality y regresó
           # sg.ResolutionQuality de 50 a 100 al abrir. Van en formato 100.000000.
           "sg.ResolutionQuality": ("NeverUpscaledResolutionQuality", "PotentiallyUpscaledResolutionQuality")}
DECIMALES = {"FrameRateLimit", "NeverUpscaledResolutionQuality", "PotentiallyUpscaledResolutionQuality"}
# Usuario (2026-12-09): "haz que la IA también modifique esos ajustes [brillo, contraste...] para cada perfil".
# Brillo = DisplayGamma (2.2 normal; más alto = más claro), contraste de la interfaz = UserInterfaceContrast (1.0).
VISUALES = {"DisplayGamma": (1.8, 3.0), "UserInterfaceContrast": (0.5, 1.5)}  # rango que el código acepta


def con_espejos(cambios):
    """Agrega las claves 'Desired*'/'PreNanite*' de Fortnite para que respete GI y reflejos."""
    todo = dict(cambios)
    for k, (v, motivo) in cambios.items():
        for espejo in ESPEJOS.get(k, ()):
            todo[espejo] = (v, f"{motivo} (copia que Fortnite usa al entrar a cada modo)")
    return todo


# Modo de renderizado. Epic (30-abr-2026): "Modo Renderizado > Rendimiento. Usa DirectX 12 y desactiva la mayoría de
# las funciones de renderizado para reducir el uso de memoria y aligerar la carga de la CPU y la GPU". En el log de
# Fortnite se llama DX12ES31. Va en [D3DRHIPreference]; "" = quitar la línea = DirectX 12 normal (hoy: "D3D12 with
# Feature Level SM6"). Se comprueba en el log tras abrir el juego.
RHI = ("PreferredRHI", "PreferredFeatureLevel")
MODO_RENDIMIENTO = {"PreferredRHI": "dx12", "PreferredFeatureLevel": "es31"}
MODO_NORMAL = {"PreferredFeatureLevel": ""}


def _poner_rhi(texto, k, v):
    texto = re.sub(rf"^{k}=.*(\r?\n)?", "", texto, flags=re.M)
    if v:
        nuevo, n = re.subn(r"^\[D3DRHIPreference\]\r?\n", lambda m: f"{m.group(0)}{k}={v}\n", texto, count=1,
                           flags=re.M)
        texto = nuevo if n else texto.rstrip("\n") + f"\n[D3DRHIPreference]\n{k}={v}\n"
    return texto


def aplicar(cambios, ini=INI):
    texto = ini.read_text(encoding="utf-8-sig", errors="replace")
    respaldo = ini.with_name(f"GameUserSettings.antes-ia-{datetime.now():%Y%m%d-%H%M%S}.ini")
    shutil.copy2(ini, respaldo)
    for k, (v, _) in con_espejos(cambios).items():
        if k in RHI:
            texto = _poner_rhi(texto, k, v)
            continue
        if k in VOLUMENES:
            texto, n = re.subn(rf'^(UserMixCurrentValues=\(BusName="{VOLUMENES[k]}",Volume=)[\d.]+\)',
                               lambda m: f"{m.group(1)}{float(v):.6f})", texto, flags=re.M)
            if n == 0:
                raise RuntimeError(f"No encontré el volumen {k} en el .ini; no cambié nada.")
            continue
        v_ini = f"{v}.000000" if k in DECIMALES else f"{float(v):.6f}" if k in VISUALES else v
        texto, n = re.subn(rf"^{re.escape(k)}=.*$", f"{k}={v_ini}", texto, flags=re.M)
        if n == 0:
            raise RuntimeError(f"No encontré {k} en el .ini; no cambié nada.")
    ini.write_text(texto, encoding="utf-8")
    return respaldo


def _abierto():
    return any((p.info["name"] or "").lower() == PROCESO.lower() for p in psutil.process_iter(["name"]))


# ======================= Planes v4 (2026-12-09) =======================
# Usuario: "hay que hacer todos los planes otra vez ya con las métricas que tenemos y las nuevas configuraciones,
# pero esta vez agregar modo competitivo (la configuración que usan los mejores jugadores) y un plan de máximo
# rendimiento que deja de lado qué tan bien se ve y lo configura todo en bajo para jugar a máximos FPS".
# - Máximo rendimiento y Competitivo: reglas FIJAS en el código (no los decide el 9B: "todo en bajo" y "lo que usan
#   los pros" son hechos, no opiniones).
# - Rendimiento / Equilibrado / Calidad: los decide la IA con las mediciones de TODAS las partidas jugadas y la
#   configuración con que se jugó cada una. El código impone el escalón Rendimiento <= Equilibrado <= Calidad.
PERFILES = ("Máximo rendimiento", "Competitivo", "Rendimiento", "Equilibrado", "Calidad")
TOPES_PARA_JUGAR = {
    "Máximo rendimiento": "165",
    "Competitivo": "144",
    "Rendimiento": "144",
    "Equilibrado": "120",
    "Calidad": "60",
}
PERFIL_ENTRETENIMIENTO = "Equilibrado"
DE_LA_IA = ("Rendimiento", "Equilibrado", "Calidad")
GRAFICOS_SG = [k for k in AJUSTES if k.startswith("sg.") and k != "sg.ResolutionQuality"]
SIEMPRE = {"FrameRateLimit": TOPE_FPS, "bUseGPUCrashDebugging": "False"}
# Usuario (2026-12-09): "el perfil competitivo es para jugar en competencias o torneos, no para mejorar los FPS".
# Objetivo: VER a los enemigos con claridad, latencia mínima y FPS PAREJOS (sin tirones), no el máximo de FPS
# (eso es Máximo rendimiento). Se evalúa por 1 % bajo y tirones/min, no por el promedio.
COMPETITIVO_FUENTE = (
    "torneos: guía oficial de Epic (30-abr-2026: modo Rendimiento, pantalla completa, sin sincronización vertical, "
    "resolución 3D 100 %, texturas y mallas en Bajo, Reflex + boost) y configuraciones de profesionales "
    "(prosettings/esports.net: distancia de visión Media como Peterbot y Bugha; con Cerca las construcciones al borde "
    "se ven semitransparentes - hone.gg). Sin pasto (puede tapar enemigos). Imagen nítida al 100 %: ver claro importa "
    "más que unos FPS de más")
COMPETITIVO = {"sg.ViewDistanceQuality": "1", "sg.TextureQuality": "0", "sg.ShadowQuality": "0",
               "sg.GlobalIlluminationQuality": "0", "sg.ReflectionQuality": "0", "sg.ResolutionQuality": "100",
               "bShowGrass": "False", "bUseNanite": "False", "LatencyTweak2": "2", "bUseDynamicResolution": "False",
               # Profesionales: brillo alto (FaZe Sway al máximo, sportskeeda) para ver en interiores y sombras.
               "DisplayGamma": "2.6", "UserInterfaceContrast": "1.0",
               **MODO_RENDIMIENTO, **SIEMPRE}# El usuario pidió DLSS en Máximo rendimiento y en Competitivo; después pidió "investiga bien cuándo usar DLSS u otra
# cosa para cada perfil". Resultado: el modo Rendimiento NO permite DLSS (ver GUIA_ESCALADO), así que esos dos
# perfiles van sin escalado: es lo que da más FPS y menos latencia. DLSS queda para los perfiles en DirectX 12.
# Máximo rendimiento = Competitivo + TODO lo demás al mínimo, sin pasto y resolución 3D 75 % (Epic: "si no
# conseguís los FPS que queréis, reducidla un 10 %"; aquí se baja más porque la vista no importa en este perfil).
# Usuario (2026-12-09): "Máximo rendimiento es el único al que no le importa que se vea bonito; lo que importa son los
# FPS" => resolución 3D al mínimo que acepta Fortnite (50 %). En los demás perfiles el mínimo sigue siendo 75.
MAXIMO = {**{k: "0" for k in GRAFICOS_SG}, "sg.ResolutionQuality": "50", "bShowGrass": "False", "bUseNanite": "False",
          "LatencyTweak2": "2", "bUseDynamicResolution": "False", **MODO_RENDIMIENTO, **SIEMPRE}

# Lo que la IA debe tener claro sobre escalado (investigado 2026-12-09). Usuario: "toda esta información la debe saber
# la IA porque probablemente existan computadoras que no tienen tarjeta gráfica o tienen otra tarjeta gráfica".
# Por eso es GENERAL (cualquier PC) y el hardware se DETECTA (equipo()), no se escribe a mano.
ESCALADOS = ("DLAA", "DLSS Calidad", "DLSS Equilibrado", "DLSS Rendimiento", "TSR", "XeSS", "ninguno")
GUIA_ESCALADO = """\
ESCALADO Y SUAVIZADO EN FORTNITE (hechos comprobados, sirven para CUALQUIER PC; decide 'escalado' con ellos):
1. Modo de renderizado 'Rendimiento' de Epic (DirectX 12 ligero): NO permite DLSS, TSR, XeSS ni suavizado. Es el
   que da más FPS y menos latencia y el que menos carga al procesador; Epic lo recomienda para competitivo y es el
   indicado para PC sin tarjeta dedicada (gráficos integrados) o tarjetas viejas/débiles.
2. En DirectX 12 normal, según la tarjeta (ayuda de Epic: TSR, DLSS, XeSS, FXAA, SMAA o TAA; FSR NO está en Fortnite):
   - NVIDIA RTX (2000 o más nueva): DLSS. DLAA = 100 % de resolución con suavizado por IA (la mejor imagen);
     DLSS Calidad = 66.7 %, Equilibrado = 58 %, Rendimiento = 50 %, Ultra rendimiento = 33 % de la resolución.
   - NVIDIA GTX (sin núcleos RTX), AMD Radeon: NO tienen DLSS. Usar TSR (el escalador de Unreal Engine, sirve en
     cualquier tarjeta) o XeSS.
   - Intel Arc: XeSS (el suyo) o TSR.
   - Gráficos integrados (Intel UHD/Iris, AMD Radeon de procesador): mejor el modo Rendimiento de Epic (punto 1).
3. Bajar la resolución interna (DLSS Calidad/Equilibrado/Rendimiento, TSR o XeSS bajos) SOLO sube los FPS si el
   límite es la TARJETA. Si el límite es el PROCESADOR, los FPS no suben y el escalador hasta gasta un poco de
   procesador (Tom's Hardware: si Calidad y Rendimiento dan los mismos FPS, el límite es el procesador).
4. Cómo saber el límite con las mediciones: uso de la tarjeta cerca de 95-100 % = límite la TARJETA (ahí escalar
   ayuda mucho); uso de la tarjeta lejos de eso (p. ej. 40-70 %) y FPS que casi no cambian al bajar gráficos =
   límite el PROCESADOR (ahí conviene DLAA/TSR a 100 %: mejor imagen sin perder FPS).
5. Memoria de video poca (4 GB o menos): texturas bajas y nada de Nanite/Lumen.
6. Generación de cuadros (Frame Generation): NO; inventa cuadros, sube la latencia y engaña la medición.
7. Resolución dinámica de DLSS/TSR: baja la resolución sola (hasta 50 %); si el límite es el procesador solo se
   ve borroso sin ganar FPS.
"""


def equipo():
    """Procesador, tarjetas, RAM y tipo de tarjeta principal: la IA no puede asumir que todas las PC son iguales."""
    import subprocess
    # Usuario (2026-12-09): "investiga todo tipo de configuraciones que puede tener una PC ... mañana hacemos pruebas
    # con computadoras diferentes": lo que conocimiento/fortnite_pc.md dice que importa, medido aquí.
    ps = r"""
$p=Get-CimInstance Win32_Processor|Select -First 1
$m=@(Get-CimInstance Win32_PhysicalMemory)
$v=Get-CimInstance Win32_VideoController|? CurrentHorizontalResolution|Select -First 1
$b=Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue|Select -First 1
$disco=$null; try { $n=(Get-Partition -DriveLetter ($env:SystemDrive.TrimEnd(':')) -ErrorAction Stop).DiskNumber
  $disco=(Get-PhysicalDisk|? DeviceId -eq "$n"|Select -First 1).MediaType } catch {}
$hags=(Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' -ErrorAction SilentlyContinue).HwSchMode
$gm=(Get-ItemProperty 'HKCU:\Software\Microsoft\GameBar' -ErrorAction SilentlyContinue).AutoGameModeEnabled
@{cpu=$p.Name; nucleos=$p.NumberOfCores; hilos=$p.NumberOfLogicalProcessors
  gpus=@(Get-CimInstance Win32_VideoController|% Name)
  ram_gb=[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)
  ram_modulos=$m.Count; ram_mhz=($m|Measure ConfiguredClockSpeed -Maximum).Maximum
  pantalla="$($v.CurrentHorizontalResolution)x$($v.CurrentVerticalResolution)@$($v.CurrentRefreshRate)Hz"
  laptop=[bool]$b; en_bateria=[bool]($b -and $b.BatteryStatus -eq 1)
  disco_sistema="$disco"; hags=($hags -eq 2); modo_juego=($gm -ne 0)
  plan_energia=((powercfg /getactivescheme) -replace '.*\((.*)\).*','$1')}|ConvertTo-Json -Compress
"""
    try:
        datos = json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                          timeout=60, creationflags=sensores.SIN_VENTANA).stdout)
    except (ValueError, OSError):
        datos = {"cpu": None, "gpus": [], "ram_gb": None}
    gpus = [g for g in (datos.get("gpus") or []) if g and "basic" not in g.lower() and "virtual" not in g.lower()]
    texto = " ".join(gpus).lower()
    tipo = ("nvidia_rtx" if re.search(r"rtx", texto) else "nvidia_gtx" if "nvidia" in texto else
            "intel_arc" if "arc" in texto else
            "amd" if re.search(r"radeon (rx|pro)", texto) else
            "integrada" if gpus else "ninguna")
    vram = None
    if tipo.startswith("nvidia"):
        try:
            vram = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True, timeout=30,
                                      creationflags=sensores.SIN_VENTANA).stdout.split()[0])
        except (ValueError, IndexError, OSError):
            pass
    extra = {k: datos.get(k) for k in ("nucleos", "hilos", "ram_modulos", "ram_mhz", "pantalla", "laptop",
                                       "en_bateria", "disco_sistema", "hags", "modo_juego", "plan_energia")}
    return {"cpu": (datos.get("cpu") or "").strip() or None, "tarjetas": gpus, "ram_gb": datos.get("ram_gb"),
            "tipo_tarjeta": tipo, "vram_mb": vram, **extra}


CONOCIMIENTO = Path(__file__).parent / "conocimiento" / "fortnite_pc.md"
EXPERIENCIAS = "experiencias.jsonl"  # en <sensores>/fortnite: lo medido en CADA PC; se puede copiar entre PC


def conocimiento():
    return CONOCIMIENTO.read_text(encoding="utf-8") if CONOCIMIENTO.exists() else GUIA_ESCALADO


def guardar_experiencias(cfg, partidas, eq_pc):
    """Cada partida medida queda como experiencia (equipo + configuración + resultado), una sola vez. Al llevar
    MiSistema a otra PC, copiar experiencias.jsonl junta lo aprendido en todas."""
    archivo = sensores.carpeta(cfg) / "fortnite" / EXPERIENCIAS
    archivo.parent.mkdir(parents=True, exist_ok=True)
    vistas = set()
    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            try:
                vistas.add(json.loads(linea)["partida"])
            except (ValueError, KeyError):
                pass
    with archivo.open("a", encoding="utf-8") as f:
        for nombre, d in partidas.items():
            if nombre not in vistas:
                f.write(json.dumps({"partida": nombre, "perfil": nombre.split("-", 2)[-1], "equipo": eq_pc,
                                    "config": d["config"], "medicion": d["medicion"]}, ensure_ascii=False) + "\n")


def experiencias_de_otras_pc(cfg, eq_pc, maximo=12):
    archivo = sensores.carpeta(cfg) / "fortnite" / EXPERIENCIAS
    if not archivo.exists():
        return []
    otras = []
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(linea)
        except ValueError:
            continue
        if (e["equipo"].get("cpu"), e["equipo"].get("tarjetas")) != (eq_pc.get("cpu"), eq_pc.get("tarjetas")):
            m = e["medicion"]
            otras.append({"equipo": {k: e["equipo"].get(k) for k in ("cpu", "tarjetas", "ram_gb", "laptop")},
                          "perfil": e["perfil"], "fps": m.get("fps_promedio"), "1pc_bajo": m.get("fps_1pc_bajo"),
                          "gpu_uso": m.get("gpu_uso_pct_prom"), "tirones_50ms_min": m.get("tirones_50ms_por_min")})
    return otras[-maximo:]


# Número que Fortnite guarda en DLSSQuality para cada modo. Solo lo COMPROBADO se aplica (2026-12-09 22:06: el usuario
# eligió DLAA en el menú -> DLSSQuality=5 y el log: DLSS 1920x1080 -> 1920x1080, ScaleX=1.0). Lo demás, sin comprobar.
DLSS_NUMERO = {"DLAA": "5"}


def escalado_a_ini(escalado):
    """Claves del .ini para el escalado elegido; {} si no está comprobado (entonces se deja lo que el usuario tenga)."""
    if escalado in DLSS_NUMERO:
        return {"FortAntiAliasingMethod": "DLSS", "DLSSQuality": DLSS_NUMERO[escalado]}
    return {}


def escalados_posibles(tipo):
    """Qué escalados existen en DirectX 12 para ese tipo de tarjeta (guía, punto 2)."""
    return {"nvidia_rtx": ESCALADOS, "intel_arc": ("XeSS", "TSR", "ninguno")}.get(tipo, ("TSR", "XeSS", "ninguno"))


# Los primeros minutos tras abrir Fortnite son carga + compilación de shaders (DirectX 12 los recompila al cambiar
# la configuración): 2026-12-09 Rendimiento y Equilibrado tuvieron 40-50 FPS y ~1,400 tirones/min en los minutos
# 0-2 y casi cero después. Eso no es el rendimiento del perfil: se descartan los primeros 3 minutos de la grabación.
CALENTAMIENTO_S = 180


# Usuario (2026-12-09): "no tomes en cuenta los FPS cuando carga partida". El log de Fortnite dice en qué fase está:
# "NewPhase = EAthenaGamePhase::Aircraft" (autobús: empieza la partida) ... "LogLoad: LoadMap:" (vuelve al menú o
# carga otro mapa). Solo cuenta lo de en medio, menos MARGEN_CARGA_S al inicio (aún cargan personajes y edificios).
# Las horas del log van en UTC. El log se reescribe cada vez que abre el juego: también se leen los respaldos.
MARGEN_CARGA_S = 20
_RE_HORA_LOG = re.compile(r"^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):\d+\]")


def tramos_en_partida(desde, hasta, carpeta_logs=None):
    """[(inicio, fin)] en hora local de los tramos jugando una partida (sin menú, sala ni cargas) entre desde y
    hasta. [] si el log no lo dice (entonces se usa CALENTAMIENTO_S)."""
    from datetime import timezone
    carpeta_logs = carpeta_logs or LOG.parent
    eventos = []
    for f in carpeta_logs.glob("FortniteGame*.log"):
        try:
            if datetime.fromtimestamp(f.stat().st_mtime) < desde:
                continue
            with open(f, encoding="utf-8", errors="replace") as h:
                ultima = None
                for linea in h:
                    if linea.startswith("["):
                        ultima = linea
                    es_inicio = "NewPhase = EAthenaGamePhase::Aircraft" in linea
                    if not es_inicio and "LogLoad: LoadMap:" not in linea:
                        continue
                    m = _RE_HORA_LOG.match(linea)
                    if m:
                        t = datetime(*map(int, m.groups()), tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
                        if desde - timedelta(hours=1) <= t <= hasta:
                            eventos.append((t, es_inicio))
                m = _RE_HORA_LOG.match(ultima or "")
                if m:  # fin de ese log (el juego se cerró): cierra un tramo que haya quedado abierto
                    t = datetime(*map(int, m.groups()), tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
                    if t < hasta - timedelta(seconds=60):
                        eventos.append((t, False))
        except OSError:
            continue
    tramos, abierto = [], None
    for t, es_inicio in sorted(eventos):
        if es_inicio:
            abierto = t
        elif abierto:
            tramos.append((abierto + timedelta(seconds=MARGEN_CARGA_S), t))
            abierto = None
    if abierto:
        tramos.append((abierto + timedelta(seconds=MARGEN_CARGA_S), hasta))
    return [(max(a, desde), b) for a, b in tramos if b > max(a, desde)]


def segundos_validos(inicio, segundos, desde, hasta):
    """Qué segundos k (desde `inicio` de la grabación) cuentan: los de partida si el log los da; si no, todo menos
    el calentamiento."""
    tramos = tramos_en_partida(desde, hasta)
    if not tramos:
        return {k for k in segundos if k >= CALENTAMIENTO_S}
    return {k for k in segundos if any(a <= inicio + timedelta(seconds=k) < b for a, b in tramos)}


def _segundo_plano(num, filas, fps_prom):
    """Lo que corría además del juego (ventanas y programas en segundo plano) y un estimado de FPS sin ello.
    Estimado = techo: en una PC limitada por el procesador, cada % de CPU total que se libera da a lo más ~1 % de
    FPS (con 16 hilos casi todo el fondo corre en otros núcleos, así que lo real suele ser menos)."""
    otros = num("otros_cpu_pct")
    if not otros:
        return {}
    fondo = statistics.mean(otros) + (statistics.mean(num("medicion_cpu_pct")) if num("medicion_cpu_pct") else 0)
    cuenta = {}
    for f in filas:
        for parte in (f.get("otros_top") or "").split("; "):
            if parte.strip():
                n, _, c = parte.rpartition(" ")
                cuenta[n] = cuenta.get(n, 0.0) + float(c)
    top = sorted(cuenta.items(), key=lambda x: -x[1])[:5]
    return {"segundo_plano_cpu_pct_prom": round(statistics.mean(otros), 2),
            "segundo_plano_programas": [f"{n} ~{c / len(filas):.1f} %" for n, c in top],
            "fps_estimado_sin_fondo_techo": round(fps_prom * (1 + fondo / 100), 1)}


def _inicio_presentmon(csv_pm, registro):
    marca = csv_pm.with_suffix(".csv.inicio")
    if marca.exists():
        return datetime.fromisoformat(marca.read_text(encoding="ascii").strip())
    return datetime.fromisoformat(registro["inicio"]) - timedelta(seconds=1)


def _fin_presentmon(inicio, registro):
    if registro.get("fin"):
        return datetime.fromisoformat(registro["fin"]) + timedelta(seconds=1)
    return inicio + timedelta(seconds=registro.get("segundos", 0) + 60)


def _tirones(cfg, base, *, proceso=PROCESO, validos_fn=None):
    """Tirones por minuto con el juego al frente (cuadros de más de 25 y 50 ms)."""
    j = json.loads(base.with_suffix(".json").read_text(encoding="utf-8-sig"))
    if not j.get("inicio"):
        return {}
    csv_pm = Path(f"{base}-fps.csv")
    ini = _inicio_presentmon(csv_pm, j)
    actividad = Path(f"{base}-actividad.csv")
    if not actividad.exists():
        return {}
    frente = {r["hora"][11:19]: r.get("proceso_al_frente") for r in csv.DictReader(open(actividad, encoding="utf-8"))}
    por_seg = {}
    for t, ms in fps.leer_cuadros(csv_pm, proceso):
        por_seg.setdefault(int(t), []).append(ms)
    cuadros = []
    validos = (validos_fn or segundos_validos)(ini, por_seg, ini, _fin_presentmon(ini, j))
    prefijo = proceso.split("-", 1)[0].split(".", 1)[0].lower()
    for k, ms in por_seg.items():
        if k not in validos:
            continue
        al_frente = frente.get((ini + timedelta(seconds=k)).strftime("%H:%M:%S"))
        if (al_frente or "").lower().startswith(prefijo) or (
            al_frente is None and proceso == PROCESO and 1000 * len(ms) / sum(ms) > 40
        ):
            cuadros += ms
    minutos = sum(cuadros) / 60000
    if minutos < 1:
        return {}
    return {"tirones_25ms_por_min": round(sum(m > 25 for m in cuadros) / minutos, 1),
            "tirones_50ms_por_min": round(sum(m > 50 for m in cuadros) / minutos, 1)}


def _config_jugada(base):
    """Con qué configuración se jugó: el respaldo que la IA hizo justo DESPUÉS de esa partida (al aplicar el plan
    siguiente) o, si no hubo, el .ini actual."""
    j = json.loads(base.with_suffix(".json").read_text(encoding="utf-8-sig"))
    if isinstance(j.get("config_juego"), dict):
        return j["config_juego"]
    fin = datetime.fromisoformat(j["inicio"]) + timedelta(seconds=j.get("segundos", 0))
    respaldos = []
    for r in INI.parent.glob("GameUserSettings.antes-ia-*.ini"):
        try:
            cuando = datetime.strptime(r.stem.rsplit("-", 2)[-2] + r.stem.rsplit("-", 2)[-1], "%Y%m%d%H%M%S")
        except ValueError:
            continue
        if cuando >= fin:
            respaldos.append((cuando, r))
    return leer_ini(min(respaldos)[1] if respaldos else INI)


def partidas_medidas(cfg):
    """Todas las partidas completas con FPS: medición + tirones + configuración con que se jugaron."""
    carpeta = sensores.carpeta(cfg) / "partidas"
    salida = {}
    for js in sorted(carpeta.glob("*_ia.json")):
        base = js.with_suffix("")
        if re.search(r"incomplet|tope\d", base.name) or not Path(f"{base}-fps.csv").exists():
            continue
        m = medir(cfg, base)
        if not m or not m.get("fps_promedio"):
            continue
        m.pop("programas_que_aparecieron", None)
        m.update(_tirones(cfg, base))
        salida[base.name] = {"medicion": m, "config": _config_jugada(base)}
    return salida


def _plan_ia_v4(cfg, partidas, hz, eq_pc=None):
    eq_pc = eq_pc or equipo()
    from pydantic import BaseModel, Field

    class Valor(BaseModel):
        clave: str
        valor: str

    class Perfil(BaseModel):
        nombre: str
        valores: list[Valor]
        escalado: Literal[ESCALADOS]
        por_que_escalado: str = Field(max_length=300)
        por_que: str = Field(max_length=700)
        que_esperar: str = Field(max_length=400)

    class Planes(BaseModel):
        lectura: str = Field(max_length=900)
        planes: list[Perfil]
        recomendaciones: list[str]

    permitidos = "\n".join(f"- {k}: {sorted(v)} — {d}" for k, (v, d) in AJUSTES.items() if k != "FrameRateLimit")
    prompt = (
        f"Configura Fortnite en ESTA PC (detectada: {json.dumps(eq_pc, ensure_ascii=False)}) con base SOLO en las "
        "partidas que el usuario YA jugó y se midieron (segundos con Fortnite al frente). Cada partida trae la "
        "configuración EXACTA con que se jugó: compara cuál cambio movió qué número.\n"
        f"Pantalla: {hz} Hz. FPS siempre sin tope (no toques FrameRateLimit).\n"
        f"Partidas medidas:\n{json.dumps(partidas, ensure_ascii=False, indent=1)}\n"
        f"Lo que el juego decidió y ajustes que NO puedes cambiar:\n{json.dumps(contexto_juego(), ensure_ascii=False)}\n"
        f"Ajustes que puedes cambiar:\n{permitidos}\n"
        f"CONOCIMIENTO (investigado; lo medido en esta PC manda sobre esto):\n{conocimiento()}\n"
        f"Lo que se midió en OTRAS PC (para comparar; no es esta PC):\n"
        f"{json.dumps(experiencias_de_otras_pc(cfg, eq_pc), ensure_ascii=False) or 'ninguna todavía'}\n"
        f"Estos 3 perfiles van en DirectX 12: elige su 'escalado' SOLO entre {list(escalados_posibles(eq_pc['tipo_tarjeta']))} "
        "(lo que existe para esta tarjeta) con la guía de arriba y los números medidos, y "
        "explícalo en 'por_que_escalado' (una frase con un número).\n"
        "Da EXACTAMENTE 3 perfiles en este orden, cada uno con el valor de TODOS los ajustes de la lista:\n"
        "1. Rendimiento: lo más fluido sin que se vea mal (1 % bajo alto, pocos tirones).\n"
        # Usuario (2026-12-09): "equilibrado debe ser una combinación de recomendado por Fortnite; la idea es disfrutar
        # el juego sin exigirle a la PC, que se vea bien, tampoco un competitivo: algo disfrutable y estable, estable".
        "2. Equilibrado: para DISFRUTAR el juego. Parte de lo que RECOMIENDA Fortnite para esta PC (su autoajuste, si "
        "está en el contexto) y quita solo lo que exige de más; que se vea bien SIN exigirle a la PC (GPU y procesador "
        "con margen, temperatura baja). Se evalúa por ESTABILIDAD: % de FPS estables, variación y tirones; NO por "
        "FPS máximos. No es Competitivo.\n"
        "3. Calidad: lo más bonito que aguanta jugando cómodo (casi nunca bajo ~90 FPS); considera iluminación "
        "global, reflejos, sombras, Nanite; sin exagerar con 8 GB de video.\n"
        "Cada perfil debe tener IGUAL o MÁS calidad que el anterior. Lee los números: uso de GPU lejos del 100 % = "
        "margen gráfico; si el FPS casi no cambia al bajar gráficos, el límite es el procesador. 'por_que': qué "
        "números te llevaron a eso. 'lectura': qué dicen las mediciones en conjunto. No inventes claves. Español.")
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    try:
        return nucleo.chat_json(cfg, modelo, [{"role": "user", "content": prompt}], Planes, intentos=3,
                                options={"temperature": 0, "num_ctx": 16384, "num_predict": 8192}).model_dump()  # 24576: error 500
    finally:
        nucleo.descargar_de_vram(cfg, modelo)


def armar_planes(cfg, hz, avisar=print):
    """Los 5 perfiles como configuraciones COMPLETAS, validadas."""
    partidas = partidas_medidas(cfg)
    if not partidas:
        return None
    eq = [p for n, p in partidas.items() if "equilibrado" in n]
    internas = {e for par in ESPEJOS.values() for e in par} | set(RHI)  # las pone el código, no son ajustes
    punto = {k: v for k, v in (eq[-1] if eq else list(partidas.values())[-1])["config"].items() if k not in internas}
    avisar(f"La IA lee {len(partidas)} partidas medidas: {', '.join(partidas)}")
    eq_pc = equipo()
    guardar_experiencias(cfg, partidas, eq_pc)
    ia = _plan_ia_v4(cfg, partidas, hz, eq_pc)
    sin_escalado = {"escalado": "ninguno (el modo Rendimiento no permite DLSS, TSR ni XeSS)",
                    "por_que_escalado": "Epic: los escaladores solo existen en DirectX 12; el modo Rendimiento da más "
                                        "FPS y menos latencia y es el que menos carga al procesador."}
    planes = {"Máximo rendimiento": {"config": {**punto, **MAXIMO}, "notas": [], **sin_escalado,
                                     "por_que": "Regla fija (solo importan los FPS): todos los gráficos al mínimo, sin pasto "
                                                "ni Nanite, resolución 3D 50 %, modo Rendimiento de Epic, Reflex + boost.",
                                     "que_esperar": "Los FPS más altos que da esta PC; se verá simple."},
              "Competitivo": {"config": {**punto, **COMPETITIVO}, "notas": [], **sin_escalado,
                              "por_que": "Para torneos: " + COMPETITIVO_FUENTE,
                              "que_esperar": "Para competir: ver enemigos y construcciones claro (100 %, sin pasto ni "
                                             "sombras), latencia mínima y FPS parejos. Se mide por 1 % bajo y "
                                             "tirones, no por el promedio de FPS."}}
    for nombre, op in zip(DE_LA_IA, ia["planes"][:3]):
        config, notas = dict(punto), []
        for par in op["valores"]:
            k, v = par["clave"].strip(), par["valor"].strip()
            v = v.capitalize() if v.lower() in ("true", "false") else v.split(".")[0] if k == "sg.ResolutionQuality" else v
            if k in internas:
                continue
            if k not in AJUSTES or v not in AJUSTES[k][0] or k == "FrameRateLimit":
                notas.append(f"{k}={v} descartado (no permitido)")
            elif k == "bUseNanite" and v == "True" and nombre != "Calidad":
                notas.append("Nanite descartado (solo en Calidad)")
            elif k == "sg.ResolutionQuality" and int(v) < 75:
                notas.append(f"resolución {v} descartada (mínimo 75 fuera de Máximo rendimiento)")
            else:
                config[k] = v
        config.update({**SIEMPRE, **MODO_NORMAL})
        planes[nombre] = {"config": config, "notas": notas, "por_que": op["por_que"], "que_esperar": op["que_esperar"],
                          "escalado": op["escalado"], "por_que_escalado": op["por_que_escalado"]}
        if op["escalado"] not in escalados_posibles(eq_pc["tipo_tarjeta"]):
            planes[nombre]["escalado"] = "TSR"
            notas.append(f"{op['escalado']} no existe en esta tarjeta ({eq_pc['tipo_tarjeta']}): se usa TSR")
    if not all(n in planes for n in DE_LA_IA):
        return None
    # Escalón: Rendimiento <= Equilibrado <= Calidad en cada gráfico.
    r, e, c = (planes[n]["config"] for n in DE_LA_IA)
    if all(int(c[k]) <= int(e[k]) for k in GRAFICOS_SG):  # 2026-12-09: el 9B dio Calidad = Equilibrado
        c["sg.ShadowQuality"] = str(max(2, int(e["sg.ShadowQuality"])))
        planes["Calidad"]["notas"].append("la IA dejó Calidad igual que Equilibrado: el código subió las sombras a 2 "
                                          "(la GPU tiene margen)")
    for k in GRAFICOS_SG:
        if int(r[k]) > int(e[k]):
            planes["Rendimiento"]["notas"].append(f"{k} bajado a {e[k]} (no puede pasar a Equilibrado)")
            r[k] = e[k]
        if int(c[k]) < int(e[k]):
            planes["Calidad"]["notas"].append(f"{k} subido a {e[k]} (Calidad no baja de Equilibrado)")
            c[k] = e[k]
    return {"creado": datetime.now().isoformat(timespec="seconds"), "partidas": partidas, "hz": hz,
            "lectura": ia["lectura"], "recomendaciones": ia["recomendaciones"], "planes": planes}


def aplicar_perfil(pedido):
    nombres = {nombre.lower().replace("á", "a"): nombre for nombre in PERFILES}
    nombres["entretenimiento"] = PERFIL_ENTRETENIMIENTO
    perfil = nombres.get(pedido.strip().lower().replace("á", "a"))
    if not perfil:
        return "Perfiles de Fortnite disponibles: " + ", ".join((*PERFILES, "Entretenimiento"))
    return correr(elegir=lambda _: str(PERFILES.index(perfil) + 1), avisar=lambda *_: None)


def correr(cfg=None, elegir=None, avisar=print, esperar_min=30, rehacer=False, *, calibracion=False):
    from .herramientas.sistema import bitacora
    cfg = cfg or nucleo.cargar_config()
    if not INI.exists():
        return f"No encuentro la configuración de Fortnite ({INI})."
    guardado = sensores.carpeta(cfg) / "fortnite" / "planes-v4.json"
    guardado.parent.mkdir(exist_ok=True)
    datos = None if rehacer or not guardado.exists() else json.loads(guardado.read_text(encoding="utf-8"))
    if _abierto():
        avisar(f"Fortnite está abierto: al salir reescribe su configuración. Ciérralo; espero hasta {esperar_min} min "
               "(así la IA tampoco le quita memoria de video al juego mientras piensa).")
        fin = time.monotonic() + esperar_min * 60
        while _abierto() and time.monotonic() < fin:
            time.sleep(5)
        if _abierto():
            return "Fortnite siguió abierto; no cambié nada. Pídemelo otra vez con el juego cerrado."
        time.sleep(5)  # que termine de escribir su .ini
    if datos is None:
        avisar("La IA está armando los 5 perfiles con todas las partidas medidas...")
        datos = armar_planes(cfg, hz_pantalla(), avisar)
        if datos is None:
            return "No hay partidas medidas o la IA no dio los 3 perfiles; no cambié nada. Pídemelo otra vez."
        guardado.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        avisar(f"(Perfiles que la IA armó el {datos['creado']}; pide 'optimiza fortnite de nuevo' para rehacerlos.)")
    actuales = leer_ini()
    topes = dict.fromkeys(PERFILES, TOPE_FPS) if calibracion else TOPES_PARA_JUGAR
    lineas = [f"Lo que dicen las mediciones: {datos['lectura']}"]
    for i, nombre in enumerate(PERFILES, 1):
        p = datos["planes"][nombre]
        lineas.append(f"\n[{i}] {nombre.upper()} — {p['que_esperar']}\n    Por qué: {p['por_que']}")
        lineas.append("    FPS: " + ("sin tope" if calibracion else f"{topes[nombre]} FPS como máximo"))
        if nombre in DALTONICO:
            modo, fuerza = DALTONICO[nombre]
            lineas.append(f"    Modo daltónico: {modo}{f' {int(fuerza)}' if fuerza else ''} (a mano en el menú; la IA lo revisa)")
        if nombre in AUDIO:
            lineas.append("    Audio: " + ", ".join(f"{NOMBRE_VOLUMEN[b]} {v}" for b, v in AUDIO[nombre].items())
                          + " (a mano; la IA lo revisa)")
        if p.get("escalado"):
            lineas.append(f"    Escalado: {p['escalado']} — {p.get('por_que_escalado', '')}")
        lineas.append("    " + ", ".join(f"{k.replace('sg.', '').replace('Quality', '')}={v}"
                                          for k, v in p["config"].items() if k != "FrameRateLimit"))
        if p["notas"]:
            lineas.append("    Corregido por el código: " + "; ".join(p["notas"]))
    if datos["recomendaciones"]:
        lineas.append("\nRecomendaciones (no las aplico yo):\n" + "\n".join(f"  - {r}" for r in datos["recomendaciones"]))
    avisar("\n".join(lineas))
    menu = " / ".join(f"{i} {n}" for i, n in enumerate(PERFILES, 1))
    eleccion = elegir(f"¿Cuál aplico? ({menu} / N ninguno): ") if elegir else "n"
    if eleccion not in [str(i) for i in range(1, len(PERFILES) + 1)]:
        bitacora("optimizar_fortnite", "cancelado", {n: datos["planes"][n]["config"] for n in PERFILES},
                 actuales, "no eligió perfil", origen="optimizar_juego")
        return "Cancelado: no cambié nada."
    nombre = PERFILES[int(eleccion) - 1]
    # Sin AUDIO: 2026-12-09 22:29 se escribieron música 0.40 / efectos 0.70 / diálogos 0.60 en el .ini y al abrir
    # Fortnite los regresó a 0.25 / 0.50 / 0.50 desde la cuenta de Epic (MusicVolume/SoundFXVolume/DialogVolume del
    # ClientSettings.Sav). El audio va a mano, como el modo daltónico: la IA dice qué poner.
    objetivo = {**datos["planes"][nombre]["config"], **escalado_a_ini(datos["planes"][nombre].get("escalado", "")),
                "FrameRateLimit": topes[nombre]}
    cambios = {k: (v, nombre) for k, v in objetivo.items()
               if _normal(k, actuales.get(k, "")) != v or any(actuales.get(e, v) != v for e in ESPEJOS.get(k, ()))}
    if not cambios:
        return f"El perfil {nombre} es igual a lo que ya tienes: nada que aplicar."
    if _abierto():
        return "Abriste Fortnite otra vez; no cambié nada (lo reescribiría al salir)."
    respaldo = aplicar(cambios)
    bitacora("optimizar_fortnite", "aplicado", {"plan": nombre, **{k: v for k, (v, _) in cambios.items()}},
             {k: actuales.get(k) for k in cambios}, json.dumps({"respaldo": str(respaldo)}), origen="optimizar_juego")
    despues = leer_ini()
    ok = all(_normal(k, despues.get(k, "")) == v for k, (v, _) in con_espejos(cambios).items())
    etiqueta = nombre.split()[0].lower().replace("á", "a")
    manual = "\n  ".join(x for x in (aviso_daltonico(nombre), aviso_audio(nombre), AUDIO_MANUAL.get(nombre, "")) if x)
    return ((f"Perfil {nombre} aplicado y comprobado en el .ini." if ok else "OJO: el .ini no quedó como esperaba.")
            + (f"\nFalta a mano (la IA no puede escribirlo): {manual}" if manual else "")
            + f"\nRespaldo: {respaldo}\nPara medirlo: abre Fortnite y pide `luna registra partida {etiqueta}`.")
