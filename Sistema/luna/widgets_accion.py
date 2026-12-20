"""Lo que corren los widgets de Luna en el escritorio de Norbanner (pythonw -m luna.widgets_accion <orden> ...).

  habito <n>           palomea o despalomea hoy el hábito n (1..)
  habito_nuevo <texto> crea un hábito
  chat <texto>         manda un mensaje al chat de agentes
  chat_para <nombre>   elige a quién le hablas en el chat (Luna, un agente o Todos)
  apps                 vuelve a armar el menú de apps
Sin consola; lo que falle queda en widgets_accion.log (Datos).
"""
import re
import sys
import traceback
from datetime import datetime


def limpio(texto, maximo=30):
    """Para un hábito: solo letras, números y signos simples."""
    return re.sub(r"[^\w áéíóúñÁÉÍÓÚÑüÜ.,()+-]", "", texto).strip()[:maximo]


def main(args):
    from . import nucleo
    cfg = nucleo.cargar_config()
    orden = args[0] if args else ""
    if orden == "habito" and len(args) == 2 and args[1].isdigit():
        from . import asistente
        asistente.alternar_hoy(cfg, int(args[1]))
        asistente.actualizar_widget(cfg)  # todos los lugares donde se ven los hábitos
    elif orden == "habito_nuevo" and len(args) >= 2:
        from . import asistente
        nombre = limpio(" ".join(args[1:]))
        if nombre:
            asistente.crear_habito(cfg, nombre)
        asistente.actualizar_widget(cfg)
    elif orden == "chat" and len(args) >= 2:
        from . import chat_agentes
        chat_agentes.enviar(cfg, " ".join(args[1:]))
    elif orden == "chat_para" and len(args) >= 2:
        from . import chat_agentes
        chat_agentes.elegir(" ".join(args[1:]))
    elif orden == "apps":
        from . import apps_menu
        apps_menu.escribir(cfg)
    elif orden == "seek_apple" and len(args) == 3:
        seek_apple(args[1], float(args[2]))
    elif orden == "saltar_apple" and len(args) in (4, 5):
        if not saltar_apple(args[1], args[2], int(args[3]), silenciado=len(args) == 5 and args[4] == "1"):
            from . import genero
            with (genero.NORBANNER / "luna_saltos.log").open("a", encoding="utf-8") as log:
                log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} Apple Music no confirmó el salto a {args[1]!r}\n")
    elif orden == "posicion_apple":
        posicion_apple()


def seek_apple(titulo, fraccion):
    """Mueve el control accesible de Apple Music cuando su sesión de Windows no admite seek."""
    from pywinauto import Desktop

    from . import fila_musica, genero

    cancion = genero.leer_cancion()
    if not cancion or cancion[0] != titulo or not 0.0 <= fraccion <= 1.0:
        return

    for ventana in Desktop(backend="uia").windows(title="Apple Music", visible_only=False):
        pid = ventana.element_info.process_id
        if not pid or "applemusic" not in fila_musica._proceso(pid).casefold():
            continue
        for slider in ventana.descendants(control_type="Slider"):
            if slider.element_info.automation_id != "LCDScrubber":
                continue
            rango = slider.iface_range_value
            minimo, maximo = rango.CurrentMinimum, rango.CurrentMaximum
            if not rango.CurrentIsReadOnly and maximo > minimo:
                rango.SetValue(minimo + (maximo - minimo) * fraccion)
            return


def _ventana_apple():
    from pywinauto import Desktop

    from . import fila_musica
    for ventana in Desktop(backend="uia").windows(title="Apple Music", visible_only=False):
        pid = ventana.element_info.process_id
        if pid and "applemusic" in fila_musica._proceso(pid).casefold():
            return ventana
    return None


def renglon_de(items, titulo, artista):
    """El renglón (de [(textos, renglón)]) cuyo título es `titulo` y cuyo artista empieza como `artista`."""
    t = titulo.strip().casefold()
    a = artista.split(" — ")[0].strip().casefold()
    for textos, renglon in items:
        textos = [x.strip() for x in textos if x and x.strip()]
        if textos and textos[0].casefold() == t and (not a or len(textos) < 2 or textos[1].casefold().startswith(a)):
            return renglon
    return None


def saltar_apple(titulo, artista, distancia, silenciado=False, leer=None, tecla=None, esperar=1.5):
    """Avanza por Apple Music y confirma cada paso con la reproducción publicada por Windows."""
    import time

    from . import genero
    leer = leer or genero.leer_reproduccion_apple
    tecla = tecla or _tecla
    meta_titulo, meta_artista = titulo.strip().casefold(), artista.strip().casefold()

    def llego(pista):
        t, a = (pista, "") if isinstance(pista, str) else pista[:2]
        return t.strip().casefold() == meta_titulo and (not meta_artista or a.strip().casefold() == meta_artista)

    actual = leer()
    if not actual or not distancia or llego(actual):
        return bool(actual and llego(actual))
    callar = not silenciado
    if callar:
        tecla(0xAD)
    try:
        boton = 0xB0 if distancia > 0 else 0xB1
        for intento in range(min(abs(distancia), 30)):
            tecla(boton)
            inicio = time.monotonic()
            while time.monotonic() - inicio < esperar:
                time.sleep(0.06)
                nueva = leer()
                if nueva and nueva != actual:
                    if llego(nueva):
                        return True
                    actual = nueva
                    break
            else:
                if distancia > 0 or intento:
                    return False  # anterior puede reiniciar la pista en la primera pulsación
        return False
    finally:
        if callar:
            time.sleep(0.15)
            tecla(0xAD)

def _tecla(codigo):
    import ctypes
    ctypes.windll.user32.keybd_event(codigo, 0, 0, 0)
    ctypes.windll.user32.keybd_event(codigo, 0, 2, 0)


POSICION = None


def posicion_apple(cada=0.025, sin_app_s=60, ahora=None, vueltas=None):
    """Publica una muestra de la barra de Apple Music vinculada a una grabación."""
    import ctypes
    import json
    import time

    from . import genero
    ahora = ahora or time.time
    ruta = POSICION or genero.NORBANNER / "luna_posicion_apple.json"
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = kernel.CreateMutexW(None, False, "LunaPosicionAppleMusic")
    if not mutex:
        return
    duplicado = kernel.GetLastError() == 183
    try:
        if not duplicado:
            _muestrear_apple(ruta, cada, sin_app_s, ahora, vueltas, genero.leer_reproduccion_apple, time.sleep, json)
    finally:
        kernel.CloseHandle(mutex)


def _muestrear_apple(ruta, cada, sin_app_s, ahora, vueltas, leer, dormir, json):
    rango = boton = None
    visto = ahora()
    pista_anterior = muestra_anterior = None
    ancla = ultima_escritura = anterior_ms = ultima_revision = 0
    control = ruta.with_name("luna_recalibrar_reloj.txt")
    revision = None
    n = 0
    while vueltas is None or n < vueltas:
        n += 1
        pista = leer()
        if not pista:
            if ahora() - visto > sin_app_s:
                return
            pista_anterior = muestra_anterior = None
            dormir(0.25)
            continue
        pista = pista[:3]
        ms_actual = int(ahora() * 1000)
        if ms_actual - ultima_revision >= 350:
            ultima_revision = ms_actual
            try:
                pedido = control.stat().st_mtime_ns
            except OSError:
                pedido = None
            if pedido != revision or (
                muestra_anterior and muestra_anterior[2] and ancla and ms_actual - ancla > 1800
            ):
                rango = boton = None
                pista_anterior = muestra_anterior = None
                ancla = 0
            revision = pedido
        try:
            if rango is None:
                ventana = _ventana_apple()
                if ventana is not None:
                    rango = next((sl.iface_range_value for sl in ventana.descendants(control_type="Slider")
                                  if sl.element_info.automation_id == "LCDScrubber"), None)
                    boton = next((b for b in ventana.descendants(control_type="Button")
                                  if b.element_info.automation_id == "TransportControl_PlayPauseStop"), None)
            if rango is None or boton is None:
                rango = boton = None
                if ahora() - visto > sin_app_s:
                    return
                dormir(0.25)
                continue
            antes_posicion = ahora()
            valor = float(rango.CurrentValue)
            ms_posicion = int((antes_posicion + ahora()) * 500)
            duracion = float(rango.CurrentMaximum)
            nombre = boton.element_info.name or ""
            suena = nombre.casefold().startswith(("paus", "pause"))
        except Exception:  # Apple Music puede reconstruir la barra al cambiar de ventana
            rango = boton = None
            dormir(0.25)
            continue
        visto = ahora()
        ms = int(visto * 1000)
        confirmada = leer()
        if not confirmada or confirmada[:3] != pista:
            dormir(cada)
            continue
        muestra = (valor, duracion, suena)
        if pista != pista_anterior:
            pista_anterior = pista
            muestra_anterior = muestra
            ancla = 0
        elif muestra != muestra_anterior:
            cambio_regular = (suena and muestra_anterior[2] and duracion == muestra_anterior[1]
                              and valor.is_integer() and valor - muestra_anterior[0] == 1
                              and 0 < ms_posicion - anterior_ms < 120)
            ancla = (ms_posicion + anterior_ms) // 2 if cambio_regular else ms_posicion
            muestra_anterior = muestra
        elif not suena and not ancla:
            ancla = ms
        anterior_ms = ms_posicion
        if ancla and (ancla > ultima_escritura or ms - ultima_escritura >= 150):
            datos = dict(escrita=ms, ancla=ancla, segundos=valor, duracion=duracion, suena=suena, pista=pista)
            tmp = ruta.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
                tmp.replace(ruta)
                ultima_escritura = ms
            except OSError:
                pass  # Windows puede tener abierto el archivo un instante
        dormir(cada)

if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:  # noqa: BLE001 - pythonw no tiene consola: se anota
        from .herramientas.sistema import CARPETA
        with open(CARPETA / "widgets_accion.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {sys.argv[1:]}\n{traceback.format_exc()}\n")
