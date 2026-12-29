"""Cuánto gasta la música según lo que estés haciendo (2026-12-23).

Usuario: "que existan perfiles dependiendo del uso: si es solo escuchar música, que se usen los recursos para escuchar
música; si es música con trabajo o jugar, que se reduzca a solo escuchar, sin efectos" y "Ollama debe configurar Sona de
acuerdo a los componentes de la PC para no esforzarla: entre más liviano, mejor".

  completo  estás viendo el escritorio Música: video y movimiento, hasta donde diga Ollama para esta PC.
  audio     otras ventanas tapan más de media pantalla, o juegas: Sona se queda en canción (sin video), Moon no anima ni analiza el
            sonido y queda la barra musical (Moon/apps/shell/src/modules/luna_explorar.rs).

Detectar el uso es una regla sin IA (se mira a cada momento). Ollama decide una vez por equipo qué aguanta el completo, y
otra vez si la PC se satura con él puesto. Lo publica en luna_musica_perfil.json; Moon lo obedece."""
import ctypes as c
import json
import threading
import time
from ctypes import wintypes as w
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from . import estilo_musica, genero

PUBLICO = genero.NORBANNER / "luna_musica_perfil.json"
A_AUDIO, A_COMPLETO = 4.0, 0.0  # segundos con otra ventana enfrente para aligerar, y de vuelta en el escritorio para animar
SATURADA, VECES, ENTRE = 80, 6, 1800  # % de CPU, cuántas medidas seguidas (cada 10 s) y cada cuánto se puede volver a decidir
TAPADO = 0.5  # si las apps tapan más de esto de la pantalla, la música solo acompaña
ESCRITORIO = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
DE_PASO = {"Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "ForegroundStaging", "MultitaskingViewFrame", "MoonMenu"}
BARRA = "Moon Musica"  # la ventana de la barra musical: usarla no cambia lo que estás haciendo


class Decision(BaseModel):
    video: bool
    cuadros: Literal[60, 30, 20]
    motivo: str = Field(min_length=20, max_length=320)


SISTEMA = (
    "Eres Luna y configuras la música del escritorio de ESTA PC para que se vea bien sin esforzarla: entre dos opciones que se "
    "vean bien, la más liviana. Decides solo el modo completo, cuando la persona nada más escucha música (trabajando o jugando ya "
    "se apaga todo). video: el video musical de fondo; en la PC donde se midió, reproducirlo costó 4.6 % de CPU más que solo audio, "
    "y necesita tarjeta de video dedicada o un procesador holgado. cuadros por segundo de las animaciones: 60 solo si hay tarjeta "
    "dedicada y procesador de sobra; 30 es lo normal; 20 para equipos modestos o portátiles con batería. "
    "Si te digo que se saturó, baja algo respecto a lo de ahora. Motivo en español, una o dos frases, solo con datos que recibes.")


def _guardado():
    from .herramientas.sistema import CARPETA
    return CARPETA / "perfil_musica.json"


def _leer():
    try:
        d = json.loads(_guardado().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def provisional():
    """Mientras Ollama no ha decidido: lo prudente."""
    return {"video": True, "cuadros": 30, "motivo": "Todavía no lo decide Ollama."}


def decidir(cfg, saturada=None):
    """Ollama decide para los componentes de esta PC y se guarda. `saturada`: el % de CPU medido, si se está volviendo a decidir."""
    from . import cerebro, equipo, equipo_ia, nucleo
    texto = "Componentes: " + equipo.resumen(equipo.leer())
    if saturada:
        antes = _leer() or provisional()
        texto += (f"\nSe saturó: CPU al {saturada} % por un minuto con video={'sí' if antes['video'] else 'no'} y {antes['cuadros']} cuadros "
                  "por segundo.")
    ajustes = cerebro.equipo_ia.ajustes(cfg)
    with nucleo.turno_ollama(timeout=0):
        d = nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "system", "content": SISTEMA}, {"role": "user", "content": texto}], Decision,
                             options={"num_ctx": ajustes.get("num_ctx", 4096), "num_predict": 260}, keep_alive=0).model_dump()
    if saturada:  # saturada solo puede bajar, y algo tiene que bajar
        d["video"], d["cuadros"] = d["video"] and antes["video"], min(d["cuadros"], antes["cuadros"])
        if (d["video"], d["cuadros"]) == (antes["video"], antes["cuadros"]):
            d["video"] = antes["video"] and antes["cuadros"] > 20
            d["cuadros"] = {60: 30}.get(antes["cuadros"], 20)
    if cerebro._numeros_sin_dato(d["motivo"], texto + SISTEMA):
        d["motivo"] = "Decidido por los componentes: " + texto.split("\n")[0].removeprefix("Componentes: ")
    d.update(huella=equipo_ia._huella(), fecha=f"{datetime.now():%Y-%m-%d %H:%M}", saturada=saturada)
    _guardado().parent.mkdir(parents=True, exist_ok=True)
    _guardado().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    from .herramientas.sistema import bitacora
    bitacora("musica", "aplicado", {"video": d["video"], "cuadros": d["cuadros"]}, None, d["motivo"], origen="ollama")
    return d


class Enfrente:
    """«musica» si el escritorio se ve, «otra» si lo que se ve son apps, None si no se sabe. Se mira qué ventana hay en 40 puntos
    de la pantalla principal. No sirve preguntar quién tiene el foco: tocar el escritorio de Moon no se lo quita a la app
    anterior (2026-12-23: por eso el video se quitó estando en Música)."""
    PUNTOS = [((c_ + 0.5) / 8, (f + 0.5) / 5) for c_ in range(8) for f in range(5)]

    def __init__(self):
        u = self.u = c.WinDLL("user32")
        u.WindowFromPoint.restype = u.GetAncestor.restype = u.GetForegroundWindow.restype = w.HWND
        for f, a in ((u.GetClassNameW, [w.HWND, w.LPWSTR, c.c_int]), (u.GetWindowTextW, [w.HWND, w.LPWSTR, c.c_int]),
                     (u.WindowFromPoint, [w.POINT]), (u.GetAncestor, [w.HWND, w.UINT]), (u.GetPropW, [w.HWND, w.LPCWSTR])):
            f.argtypes = a
        u.GetPropW.restype = w.HANDLE

    def _que(self, h):
        clase, titulo = c.create_unicode_buffer(120), c.create_unicode_buffer(120)
        self.u.GetClassNameW(h, clase, 120)
        self.u.GetWindowTextW(h, titulo, 120)
        return clasificar(clase.value, titulo.value, bool(self.u.GetPropW(h, "LunaMusicaWeb")))

    def __call__(self):
        an, al = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        ventanas = [self.u.GetAncestor(self.u.WindowFromPoint(w.POINT(int(x * an), int(y * al))), 2) for x, y in self.PUNTOS]
        cuales = {h: self._que(h) if h else "musica" for h in set(ventanas)}
        return resumir([cuales[h] for h in ventanas])


def resumir(puntos):
    apps, escritorio = puntos.count("otra"), puntos.count("musica")
    if not apps and not escritorio:
        return None  # algo de paso lo tapa todo
    return "otra" if apps > TAPADO * len(puntos) else "musica"


def clasificar(clase, titulo, web=False):
    if clase in ESCRITORIO or titulo == "Moon Desktop" or clase == "LUNA_MUSICA_WINDOW":  # las piezas de Sona son el escritorio
        return "musica"
    if clase in DE_PASO or titulo == BARRA or web or clase == "FLUTTER_RUNNER_WIN32_WINDOW" or (not titulo and not clase):
        return None  # elegir música o iniciar sesión es parte de escuchar
    return "otra"


class Perfil:
    """La lleva el ayudante de la música: `mira` en cada vuelta."""

    def __init__(self, cfg, enfrente=None, decidir=decidir, ahora=time.monotonic, cpu=None, aparte=True):
        self.cfg, self.enfrente, self._decidir, self.ahora, self.aparte = cfg, enfrente or Enfrente(), decidir, ahora, aparte
        self.actual, self.visto, self.desde = "completo", None, ahora()
        self.hilo, self.intento, self.medido, self.altas, self.dicho, self.mirado = None, -1e9, ahora(), 0, None, -1e9
        if cpu is None:
            import psutil
            psutil.cpu_percent()
            cpu = psutil.cpu_percent
        self.cpu = cpu
        self.decision = {**provisional(), **_leer()}

    def _aguanta(self, t):
        """Pide a Ollama lo que falte decidir. Nunca espera: contesta en otro hilo."""
        from . import equipo_ia
        if self.hilo and self.hilo.is_alive():
            return
        saturada = None
        if self.actual == "completo" and t - self.medido >= 10:
            self.medido = t
            uso = self.cpu()
            self.altas = self.altas + 1 if uso >= SATURADA else 0
            saturada = round(uso) if self.altas >= VECES else None
        minimo = self.decision["cuadros"] == 20 and not self.decision["video"]
        falta = self.decision.get("huella") != equipo_ia._huella()
        if not (falta or (saturada and not minimo)) or t - self.intento < (120 if falta else ENTRE):
            return
        self.intento, self.altas = t, 0

        def pensar():
            try:
                self.decision = self._decidir(self.cfg, saturada)
            except Exception:  # noqa: BLE001 - Ollama ocupado o sin modelo: sigue lo de antes y se reintenta
                pass
        if self.aparte:
            self.hilo = threading.Thread(target=pensar, name="perfil-musica", daemon=True)
            self.hilo.start()
        else:
            pensar()

    def mira(self, jugando=False):
        """«completo» o «audio»; lo publica si cambió."""
        t, modo = self.ahora(), estilo_musica.leer()["uso"]
        if jugando:
            que = "otra"
        elif t - self.mirado >= 1:
            self.mirado, que = t, self.enfrente()
        else:
            que = None
        if que is not None and que != self.visto:
            self.visto, self.desde = que, t
        if jugando or modo == "audio":
            self.actual = "audio"
        elif modo == "completo":
            self.actual = "completo"
        elif self.visto == "otra" and t - self.desde >= A_AUDIO:
            self.actual = "audio"
        elif self.visto == "musica" and t - self.desde >= A_COMPLETO:
            self.actual = "completo"
        if not jugando:
            self._aguanta(t)
        self.publicar()
        return self.actual

    def con_video(self):
        return self.actual == "completo" and self.decision["video"]

    def publicar(self):
        d = {"perfil": self.actual, **{k: self.decision[k] for k in ("video", "cuadros", "motivo")}}
        if d == self.dicho:
            return
        from .explorar_musica import escribir
        escribir(PUBLICO, d)
        self.dicho = d


def informe():
    """Para Ollama y para quien pregunte: qué perfil está puesto y por qué."""
    from .explorar_musica import leer_json
    d = leer_json(PUBLICO)
    if not d:
        return "Perfil de música: todavía no se ha medido."
    return (f"Perfil de música ahora: {d.get('perfil')}. En completo: video {'sí' if d.get('video') else 'no'}, {d.get('cuadros')} cuadros por "
            f"segundo. Motivo: {d.get('motivo')}")
