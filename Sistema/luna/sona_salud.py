"""Las métricas de Sona y sus fallos, para que Ollama los detecte y los corrija (2026-12-23).

Usuario: "Moon debe recibir métricas de Sona y sus errores para que después Ollama las detecte y las corrija" y "Ollama
tiene conexión con Moon, no hace falta que esté prendido". El ayudante de Sona (sona_video.py) mide desde fuera, sin IA,
y lo publica en luna_sona_metricas.json: Moon lo enseña y Luna lo lee como un registro más (registros_ia, «sona»).

Ollama solo se despierta cuando hay un fallo: recibe las métricas, los errores y qué arreglos ya fallaron, y elige UNO de
una lista cerrada. Se aplica, se mide si el fallo se fue y queda guardado: el que funcionó se repite sin despertarlo; el
que falló no se vuelve a intentar por unas horas. Jugando no corre (el ayudante no está). Aquí no se lee la cuenta de
Sona ni sus archivos."""
import json
import os
import threading
import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from . import genero

METRICAS = genero.NORBANNER / "luna_sona_metricas.json"
PUBLICA_S = 5
SIN_VIDEO_S, COLGADA_S, FILA_S = 20, 12, 90  # cuánto debe durar algo para llamarlo fallo
RECIENTE_S = 600
ENTRE_PREGUNTAS_S = 120
OLVIDO_S = 6 * 3600  # un arreglo que falló se puede volver a intentar después
MB_ALTO = 2500

ARREGLOS = {
    "repetir_video": "vuelve a tocar el botón Video de Sona en esta canción. No corta la música.",
    "reacomodar_ventana": "coloca otra vez la ventana escondida de Sona a su tamaño, para que el video, los clics y la captura "
                          "caigan en su lugar. No corta la música.",
    "releer_fila": "lee de nuevo la lista de canciones de Sona. No corta la música.",
    "reiniciar_sona": "cierra y abre Sona. CORTA la música: solo si está colgada o con memoria muy alta.",
    "avisar": "ningún arreglo sirve o hace falta el usuario (internet, iniciar sesión en Sona): se le dice qué pasa.",
}
FALLOS = {
    "colgada": "Sona no responde",
    "sin_video": "la canción tiene video en Sona pero no se pone",
    "video_se_corta": "el video se quita y vuelve varias veces en la misma canción",
    "clic_falla": "tocar canciones de la lista no las pone",
    "fila_vacia": "no se puede leer la lista de canciones de Sona",
    "memoria": "Sona ocupa demasiada memoria",
}
# Qué arreglos caben en cada fallo. A una ventana colgada no se le toca nada: el ayudante se quedaría colgado con ella.
CABEN = {
    "colgada": ("reiniciar_sona",),
    "memoria": ("reiniciar_sona",),
    "sin_video": ("repetir_video", "reacomodar_ventana"),
    "video_se_corta": ("repetir_video", "reacomodar_ventana"),
    "clic_falla": ("reacomodar_ventana", "releer_fila"),
    "fila_vacia": ("releer_fila", "reacomodar_ventana"),
}
ESPERA = {"reiniciar_sona": 45}  # segundos antes de juzgar un arreglo
SISTEMA = (
    "Eres Luna y cuidas a Sona, el reproductor que da música y video al escritorio Moon. Su ventana está escondida y se maneja "
    "sola. Recibes un fallo detectado, las métricas medidas y los arreglos que ya se intentaron. Elige UN arreglo de los "
    "permitidos, el más leve que explique lo medido. Arreglos:\n" + "\n".join(f"- {k}: {v}" for k, v in ARREGLOS.items())
    + "\nPrimero escribe la causa probable en una frase corta en español apoyada en un dato de los que recibes, sin inventar "
      "cifras; luego el arreglo.")


def _errores():
    from .herramientas.sistema import CARPETA
    return CARPETA / "sona_errores.jsonl"


def _lecciones():
    from .herramientas.sistema import CARPETA
    return CARPETA / "sona_arreglos.json"


def anotar(tipo, bien, detalle=""):
    """Un hecho visto por cualquier proceso de Luna que toque a Sona (un clic que no hizo nada, un error)."""
    ruta = _errores()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.exists() and ruta.stat().st_size > 300_000:
        ruta.write_text("\n".join(ruta.read_text(encoding="utf-8").splitlines()[-500:]) + "\n", encoding="utf-8")
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(time.time(), 1), "tipo": tipo, "bien": bool(bien), "detalle": str(detalle)[:200]},
                           ensure_ascii=False) + "\n")


def _hechos(desde):
    try:
        lineas = _errores().read_text(encoding="utf-8").splitlines()[-200:]
    except OSError:
        return []
    salida = []
    for x in lineas:
        try:
            d = json.loads(x)
            if d["t"] >= desde:
                salida.append(d)
        except (ValueError, KeyError, TypeError):
            continue
    return salida


def _leer(ruta):
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _escribir(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.replace(tmp, ruta)
    except OSError:
        pass  # Moon la está leyendo: en la siguiente vuelta


def permitidos(fallo, ahora):
    """Los arreglos que tienen sentido para ese fallo, sin los que ya fallaron hace poco."""
    fallaron = {x["arreglo"] for x in _leer(_lecciones()).get(fallo, []) if not x["bien"] and ahora - x["t"] < OLVIDO_S}
    return [a for a in CABEN[fallo] if a not in fallaron] + ["avisar"]


def aprendido(fallo, ahora):
    """El arreglo que ya funcionó para ese fallo (y no ha fallado después), o None."""
    for x in reversed(_leer(_lecciones()).get(fallo, [])):
        if x["arreglo"] in permitidos(fallo, ahora) and x["bien"]:
            return x
    return None


def _formato(opciones):
    class Arreglo(BaseModel):
        causa: str = Field(min_length=8, max_length=220)
        arreglo: Literal[tuple(opciones)]
    return Arreglo


def preguntar(cfg, fallo, metricas, opciones):
    """(arreglo, causa) según Ollama. Se enciende para esto y suelta la tarjeta al contestar."""
    from . import cerebro, nucleo
    antes = [f"{x['arreglo']}: {'funcionó' if x['bien'] else 'NO funcionó'}" for x in _leer(_lecciones()).get(fallo, [])[-6:]]
    texto = (f"Fallo: {FALLOS[fallo]}.\nMétricas: {json.dumps(metricas, ensure_ascii=False)}\n"
             f"Arreglos ya intentados con este fallo: {'; '.join(antes) or 'ninguno'}\nPermitidos ahora: {', '.join(opciones)}")
    ajustes = cerebro.equipo_ia.ajustes(cfg)
    with nucleo.turno_ollama(timeout=0):
        d = nucleo.chat_json(cfg, cerebro._modelo(cfg), [{"role": "system", "content": SISTEMA}, {"role": "user", "content": texto}],
                             _formato(opciones), options={"num_ctx": ajustes.get("num_ctx", 4096), "num_predict": 220}, keep_alive=0)
    causa = d.causa.strip()
    return d.arreglo, FALLOS[fallo] if cerebro._numeros_sin_dato(causa, texto) else causa


class Salud:
    """La lleva el ayudante de Sona: `mira` en cada vuelta y hace lo que devuelva."""

    def __init__(self, cfg, preguntar=preguntar, ahora=time.time, aparte=True):
        self.cfg, self._preguntar, self.ahora, self.aparte = cfg, preguntar, ahora, aparte
        t = ahora()
        self.pista, self.desde, self.tardo, self.cortes, self.tuvo = None, t, None, 0, False
        self.colgada, self.fila, self.publicado, self.medido = None, t, 0.0, 0.0
        self.proceso, self.cpu, self.mb, self.dicho = None, None, None, "bien"
        self.hilo, self.respuesta, self.pregunto, self.curso, self.avisado = None, None, -1e9, None, {}
        self.tiempos, self.vista = [], None

    # ------------------------------------------------------------ medir

    def _equipo(self, v, t):
        if t - self.medido < 5:
            return
        self.medido = t
        import psutil
        try:
            if self.proceso is None:
                pid = v.pid()
                self.proceso = psutil.Process(pid) if pid else None
            if self.proceso:
                self.cpu = round(self.proceso.cpu_percent() / (psutil.cpu_count() or 1), 1)
                self.mb = round(self.proceso.memory_info().rss / 2 ** 20)
        except psutil.Error:
            self.proceso = None

    def mira(self, v, pista, quiere_video, vista, listo, fila_ok=None):
        """Mide esta vuelta y devuelve el arreglo que toca hacer ya, o None."""
        t = self.ahora()
        if pista != self.pista:
            self.pista, self.desde, self.tardo, self.cortes, self.tuvo, self.vista = pista, t, None, 0, False, None
        self.vista = vista or self.vista
        if listo and not self.tuvo and self.tardo is None:
            self.tardo = round(t - self.desde, 1)
            self.tiempos = (self.tiempos + [self.tardo])[-10:]
        if self.tuvo and not listo and quiere_video:
            self.cortes += 1
        self.tuvo = bool(listo)
        self.colgada = (self.colgada or t) if v.colgada() else None
        if fila_ok or fila_ok is None or not pista:
            self.fila = t
        self._equipo(v, t)
        fallo = self.fallo(t, pista, quiere_video, listo)
        orden = self._atender(fallo, t)
        if t - self.publicado >= PUBLICA_S or orden:
            self.publicar(t, fallo)
        return orden

    def fallo(self, t, pista, quiere_video, listo):
        if self.colgada and t - self.colgada >= COLGADA_S:
            return "colgada"
        # «sin_video» = Sona no ofrece el botón Video: esa canción no tiene, no es un fallo.
        if pista and quiere_video and not listo and self.vista in ("cancion", "inicio", "tapada") and t - self.desde >= SIN_VIDEO_S:
            return "sin_video"
        if self.cortes >= 3:
            return "video_se_corta"
        clics = [h for h in _hechos(t - RECIENTE_S) if h["tipo"] == "clic"][-2:]
        if len(clics) == 2 and not any(h["bien"] for h in clics) and clics[-1]["t"] > (self.avisado.get("clic_falla") or 0):
            return "clic_falla"
        if t - self.fila >= FILA_S:
            return "fila_vacia"
        if self.mb and self.mb >= MB_ALTO:
            return "memoria"
        return None

    # ------------------------------------------------------------ corregir

    def _atender(self, fallo, t):
        if self.curso:
            self._juzgar(fallo, t)
            return None
        if not fallo:
            if not (self.hilo and self.hilo.is_alive()):
                self.respuesta, self.dicho = None, "bien"
            return None
        if self.avisado.get(fallo, -1e9) > t - RECIENTE_S:
            return None  # ya se dijo y no hay más que hacer por ahora
        if self.respuesta and self.respuesta[0] == fallo:
            _, arreglo, causa, quien = self.respuesta
            self.respuesta = None
            return self._empezar(fallo, arreglo, causa, quien, t)
        if x := aprendido(fallo, t):
            return self._empezar(fallo, x["arreglo"], x["causa"], "lo aprendido", t)
        if not (self.hilo and self.hilo.is_alive()) and t - self.pregunto >= ENTRE_PREGUNTAS_S:
            self.pregunto, self.dicho = t, "pensando"
            datos, opciones = self.metricas(t, fallo), permitidos(fallo, t)
            if self.aparte:
                self.hilo = threading.Thread(target=self._pensar, args=(fallo, datos, opciones), name="sona-ollama", daemon=True)
                self.hilo.start()
            else:
                self._pensar(fallo, datos, opciones)
        return None

    def _pensar(self, fallo, datos, opciones):
        try:
            arreglo, causa = self._preguntar(self.cfg, fallo, datos, opciones)
        except Exception as e:  # noqa: BLE001 - ocupado o sin modelo: se vuelve a intentar después
            self.dicho = f"Ollama no contestó ({type(e).__name__})"
            return
        self.respuesta = (fallo, arreglo, causa, "Ollama")

    def _empezar(self, fallo, arreglo, causa, quien, t):
        if arreglo not in permitidos(fallo, t):
            return None
        if arreglo == "avisar":
            self.avisado[fallo], self.dicho = t, "aviso: " + causa
            self._bitacora("aviso", fallo, arreglo, f"{causa} ({quien})")
            return None
        self.curso = {"fallo": fallo, "arreglo": arreglo, "causa": causa, "quien": quien, "t": t, "cortes": self.cortes,
                      "pista": self.pista}
        self.dicho = f"corrigiendo: {causa}"
        # Lo que se cuenta empieza de cero, para medir si el arreglo sirvió.
        self.cortes, self.desde, self.fila = 0, t, t
        if arreglo == "reiniciar_sona":
            self.proceso, self.mb, self.colgada = None, None, None
        return arreglo

    def _juzgar(self, fallo, t):
        c = self.curso
        if c["fallo"] == "clic_falla":
            nuevos = [h["bien"] for h in _hechos(c["t"]) if h["tipo"] == "clic"]
            if not nuevos:  # hasta que alguien vuelva a tocar una canción no se sabe
                if t - c["t"] >= RECIENTE_S:
                    self.curso = None
                return
            bien = nuevos[-1]
        elif c["fallo"] == "sin_video":
            if not self.tuvo and t - c["t"] < SIN_VIDEO_S + 2:
                return
            if not self.tuvo and self.pista != c["pista"]:
                self.curso = None  # cambió la canción antes de saberlo
                return
            bien = self.tuvo
        else:
            if t - c["t"] < ESPERA.get(c["arreglo"], FILA_S + 5 if c["fallo"] == "fila_vacia" else 25):
                return
            bien = fallo != c["fallo"]
        todas = _leer(_lecciones())
        todas[c["fallo"]] = (todas.get(c["fallo"], []) + [{"arreglo": c["arreglo"], "causa": c["causa"], "bien": bool(bien), "t": round(t),
                                                          "por": c["quien"]}])[-20:]
        _escribir(_lecciones(), todas)
        self._bitacora("aplicado" if bien else "falló", c["fallo"], c["arreglo"], f"{c['causa']} ({c['quien']})")
        self.curso, self.pregunto = None, -1e9
        self.dicho = "bien" if bien else "ese arreglo no sirvió; busco otro"

    @staticmethod
    def _bitacora(estado, fallo, arreglo, texto):
        from .herramientas.sistema import bitacora
        bitacora("sona", estado, {"fallo": FALLOS[fallo], "arreglo": arreglo}, None, texto, origen="ollama")

    # ------------------------------------------------------------ contarlo

    def metricas(self, t, fallo=None):
        errores = [h for h in _hechos(t - RECIENTE_S) if not h["bien"]]
        clics = [h["bien"] for h in _hechos(t - RECIENTE_S) if h["tipo"] == "clic"]
        return {"cancion": self.pista[0] if self.pista else None, "responde": not self.colgada, "pantalla_de_sona": self.vista,
                "video_puesto": self.tuvo, "video_tardo_s": self.tardo, "video_tardo_antes_s": self.tiempos[-5:],
                "segundos_en_esta_cancion": round(t - self.desde), "video_se_corto": self.cortes, "cpu_pct": self.cpu, "memoria_mb": self.mb,
                "clics_en_10_min": len(clics), "clics_que_sirvieron": sum(clics), "segundos_sin_leer_la_lista": round(t - self.fila),
                "errores_en_10_min": [f"{h['tipo']}: {h['detalle']}" for h in errores][-6:]}

    def publicar(self, t, fallo):
        self.publicado = t
        m = self.metricas(t, fallo)
        if self.dicho != "bien":
            linea = self.dicho if not fallo or self.dicho.startswith(("aviso", "corr")) else f"{FALLOS[fallo]}: {self.dicho}"
        else:
            partes = [f"video en {m['video_tardo_s']} s" if m["video_tardo_s"] is not None else "", f"CPU {m['cpu_pct']} %" if m["cpu_pct"] is not None else "",
                      f"{m['memoria_mb']} MB" if m["memoria_mb"] else ""]
            linea = " · ".join(["bien"] + [p for p in partes if p])
        _escribir(METRICAS, {"escrita": round(t * 1000), "linea": "Sona: " + linea[:150], "fallo": fallo, "metricas": m})


def informe_propio(carpeta=None):
    """Lo que nuestra Sona escribe de sí misma: su estado y sus últimos fallos. No lleva cuentas ni direcciones."""
    from . import genero, perfil_musica
    carpeta = carpeta or genero.NORBANNER
    d = _leer(carpeta / "luna_musica_motor.json")
    try:
        fallos = [json.loads(x) for x in (carpeta / "luna_musica_errores.jsonl").read_text(encoding="utf-8").splitlines()[-6:]]
    except (OSError, ValueError):
        fallos = []
    if not d:
        return "Luna Musica todavía no se ha abierto: la abre Moon al entrar al escritorio Música."
    abierta = time.time() - (d.get("cuando") or 0) / 1000 < 10
    estado = {k: d.get(k) for k in ("fase", "titulo", "artista", "segundo", "dura", "video", "cuenta", "memoria_mb", "errores")}
    return "\n".join([f"Luna Musica (nuestra Sona) {'está abierta' if abierta else 'está cerrada; esto fue lo último'}.",
                      "Estado: " + json.dumps(estado, ensure_ascii=False), perfil_musica.informe(),
                      "Últimos fallos:", *([f"{f.get('cuando', '')[:19]} {f.get('donde')}: {f.get('error')}" for f in fallos] or ["ninguno"])])


def informe(_cfg=None, _buscar=""):
    """Para que Ollama lo lea como un registro más."""
    from . import perfil_musica, plataforma_musica
    if plataforma_musica.propia():
        return informe_propio()
    d = _leer(METRICAS)
    if not d:
        return "Sona todavía no ha dado métricas: se miden al estar en el escritorio Música."
    cuando = f"{datetime.fromtimestamp(d['escrita'] / 1000):%Y-%m-%d %H:%M:%S}"
    arreglos = [f"{FALLOS.get(f, f)} -> {x['arreglo']}: {'funcionó' if x['bien'] else 'no funcionó'} ({x['causa']})"
                for f, lista in _leer(_lecciones()).items() for x in lista[-4:]]
    return "\n".join([f"Medido {cuando}. {d.get('linea')}", f"Fallo de ahora: {FALLOS.get(d.get('fallo'), 'ninguno')}",
                      "Métricas: " + json.dumps(d.get("metricas"), ensure_ascii=False), perfil_musica.informe(), "Arreglos hechos:", *(arreglos or ["ninguno"])])
