"""Supervisa el escritorio Música con los datos locales de Luna y Norbanner."""

import json
import math
import os
import threading
import time
from functools import partial

from . import diagnostico_musica, genero, luces

ESTADO = luces.ESTADO.with_name("vigia_musica.json")
_estado = {"revision": -math.inf, "reparaciones": {}, "firma": None}


def _leer(ruta):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _reciente(dato, ahora, segundos):
    fecha = dato.get("escrita")
    return isinstance(fecha, (int, float)) and 0 <= ahora - fecha / 1000 <= segundos


def observar(ahora):
    carpeta = genero.NORBANNER
    cancion = genero.leer_cancion()
    pista = list(cancion[:3]) if cancion else []
    apple = bool(pista and genero.leer_reproduccion_apple())
    lectura = _leer(carpeta / "luna_posicion_apple.json")
    notas = luces.leer_notas(ahora_ms=ahora * 1000, vieja_s=2.5)
    ondas = luces.leer_ondas(ahora_ms=ahora * 1000, vieja_s=2.5)
    reloj = "sin pista Apple Music"
    if apple:
        corresponde = lectura.get("pista") == pista
        duracion = lectura.get("duracion")
        valida = corresponde and isinstance(duracion, (int, float)) and math.isfinite(duracion) and duracion > 0
        if valida and _reciente(lectura, ahora, 2.5) and lectura.get("suena") is False:
            reloj = "pausa"
        elif valida and _reciente(lectura, ahora, 2.5) and lectura.get("suena") is True and (
            0 <= ahora * 1000 - lectura.get("ancla", -math.inf) < 1800
        ):
            reloj = "en sincronía"
        elif (corresponde and lectura.get("suena") is True) or (
            not corresponde and notas is not None and notas[0] > 0.035
        ):
            reloj = "requiere reloj"
        else:
            reloj = "esperando posición"
    estado_letra = _leer(carpeta / "luna_letra_estado.json")
    letra = estado_letra.get("estado") if pista and estado_letra.get("pista") == pista else None
    letra = letra or ("esperando" if pista else "sin pista")
    led = luces.leer_estado()
    pulso = _leer(luces.PULSO_LED)
    bien_led = led.get("token") and pulso.get("token") == led["token"] and _reciente(pulso, ahora, 9)
    modo = led.get("modo")
    if modo == "vivo":
        salidas = "enviando colores" if bien_led and pulso.get("leds", 0) > 0 else "esperando OpenRGB"
    else:
        salidas = modo or "manual"
    sensores = _leer(carpeta / "luna_sistema.json")
    temperaturas = {k: sensores[k] for k in ("cpu_temp", "gpu_temp")
                    if isinstance(sensores.get(k), (int, float)) and 0 < sensores[k] < 130}
    return {
        "activa": True, "escrita": int(ahora * 1000), "pista": pista, "reloj": reloj, "letra": letra,
        "colores": "ondas" if ondas else "notas" if notas else (pulso.get("origen") or "sin muestra") if bien_led else "sin muestra",
        "led": salidas, "modo_led": modo, "origen_led": pulso.get("origen") if bien_led else None,
        "leds": pulso.get("leds", 0) if bien_led else 0, "temperaturas": temperaturas,
    }


def _guardar(datos):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ESTADO.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ESTADO)


def _reparar(tipo, ahora, accion, log):
    estado = _estado["reparaciones"].get(tipo)
    if estado and (ahora - estado[0] < 150 or estado[1].is_alive()):
        return

    def intento():
        try:
            mensaje = accion()
            if mensaje:
                log("Música: " + mensaje)
        except (OSError, RuntimeError, ValueError) as error:
            log(f"Música: {tipo} quedó pendiente ({error})")

    hilo = threading.Thread(target=intento, name=f"vigia-musica-{tipo}", daemon=True)
    _estado["reparaciones"][tipo] = (ahora, hilo)
    hilo.start()


def _recuperar_led(pendiente_desde):
    """Tolera la enumeración de OpenRGB y respeta un modo cambiado manualmente."""
    import psutil

    if not luces.escritorio_musica() or luces.leer_estado().get("modo") != "vivo":
        return None
    pid = luces.leer_estado().get("pid")
    if pid and psutil.pid_exists(pid):
        try:
            proceso = psutil.Process(pid)
            if proceso.cmdline()[1:4] != ["-m", "luna.luces", "vivo"]:
                return None
            if time.time() - max(proceso.create_time(), pendiente_desde) < 125:
                return None
        except psutil.AccessDenied:
            return None
        except psutil.NoSuchProcess:
            pass
    return luces.iniciar("vivo")


def tick(activa, log=print, ahora=time.time):
    momento = ahora()
    if momento - _estado["revision"] < 3:
        return
    _estado["revision"] = momento
    if not activa:
        if _estado["firma"] is not None or _leer(ESTADO).get("activa"):
            _guardar({"activa": False, "escrita": int(momento * 1000)})
            log("Música: vigilia en espera hasta volver al escritorio Música.")
        _estado["firma"] = None
        _estado.pop("pista", None)
        _estado.pop("sin_led", None)
        return

    datos = observar(momento)
    firma = (tuple(datos["pista"]), datos["reloj"], datos["letra"], datos["led"])
    if _estado.get("pista") != firma[0]:
        _estado.update(pista=firma[0], desde=momento)
    if _estado["firma"] != firma or momento - _estado.get("guardada", 0) >= 9:
        _guardar(datos)
        _estado["guardada"] = momento
    if _estado["firma"] != firma:
        cancion = f"«{datos['pista'][0]}»" if datos["pista"] else "sin canción"
        log(f"Música: vigilia activa, {cancion}, LED {datos['led']}, reloj {datos['reloj']}, letra {datos['letra']}.")
        _estado["firma"] = firma
    if datos["reloj"] == "requiere reloj" and momento - _estado.get("desde", momento) >= 9:
        _reparar("reloj", momento, diagnostico_musica.reparar_reloj, log)
    if datos["modo_led"] == "vivo" and datos["led"] != "enviando colores":
        desde = _estado.setdefault("sin_led", momento)
        if momento - desde >= 12:
            _reparar("LED", momento, partial(_recuperar_led, desde), log)
    else:
        _estado.pop("sin_led", None)


def informe(ahora=time.time):
    datos = _leer(ESTADO)
    if not _reciente(datos, ahora(), 18):
        return "La Vigía de Música todavía no publicó un estado reciente."
    if not datos.get("activa"):
        return "La Vigía se activa al entrar al escritorio Música."
    pista = datos.get("pista") or []
    texto = f"Reproducción «{pista[0]}» de {pista[1]}." if pista else "En espera de una canción."
    leds = datos.get("leds", 0)
    led = f"LED {datos['led']}" + (f" en {leds} LED por OpenRGB" if leds else "")
    origen = datos.get("origen_led")
    fuente = f", siguiendo {origen}" if origen else ""
    letras = {"palabras": "por palabra", "renglones": "por renglón", "sin_marcas": "sin tiempos disponibles",
              "buscando": "en búsqueda"}.get(datos["letra"], datos["letra"])
    temperaturas = datos.get("temperaturas", {})
    grados = " y ".join(f"{chip} {temperaturas[k]:.0f} °C"
                       for k, chip in (("cpu_temp", "CPU"), ("gpu_temp", "GPU")) if k in temperaturas)
    colores = "Sin una muestra reciente de color." if datos["colores"] == "sin muestra" else f"Colores de {datos['colores']}."
    return (f"La Vigía está activa en Música. {texto} {led}{fuente}. "
            f"{colores} Reloj {datos['reloj']}. Letra {letras}."
            + (f" Sensores {grados}." if grados else ""))
