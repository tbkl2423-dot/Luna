"""Ollama configura la PC según sus métricas (2026-12-22, usuario: "dile a ollama que los configure de acuerdo a las métricas que
tengo" y "que optimice Windows de acuerdo a las configuraciones que puso a mis componentes").

Aquí no hay valores: por cada componente el modelo lee su manual, su estado de ahora y lo medido, y decide si cambia algo y qué.
Windows va al final, sabiendo lo que ya decidió para los componentes. Sale UN plan, con tu s/N, que se puede deshacer."""
import json
import subprocess
import winreg
from typing import Literal

import psutil
from pydantic import BaseModel, Field, create_model

from . import mando, nucleo

COMPONENTES = ("grafica", "red_pc", "ventiladores", "rendimiento_automatico", "ajustes_juego")
NOMBRES = {"grafica": "Tarjeta de video", "red_pc": "Red", "ventiladores": "Ventiladores", "rendimiento_automatico": "Rendimiento",
           "ajustes_juego": "Windows"}
RAICES = {"HKCU:": winreg.HKEY_CURRENT_USER, "HKLM:": winreg.HKEY_LOCAL_MACHINE}
INTENTOS = 3


class Decision(BaseModel):
    lo_medido: str = Field(max_length=220, description="el dato medido que manda en esta decisión, con su número")
    args: dict = Field(description="los args EXACTOS que vas a aplicar; {} = se queda como está")
    por_que: str = Field(max_length=220, description="UNA frase corta para el usuario, máximo 20 palabras: solo lo que cambia y su dato, o por qué se queda igual")


class _Ventiladores(BaseModel):
    modo: Literal["auto", "silencio", "normal", "juego"]


class _Rendimiento(BaseModel):
    activo: bool


# Con dos o tres valores posibles, el formato mismo impide inventar otros. Repetir el de ahora = se queda igual.
FORMATO = {c: create_model("Decision", __base__=Decision, args=(m, ...)) for c, m in (("ventiladores", _Ventiladores),
                                                                                    ("rendimiento_automatico", _Rendimiento))}


class Alcance(BaseModel):
    componentes: list[Literal["grafica", "red_pc", "ventiladores", "rendimiento_automatico", "ajustes_juego"]]


def _valor(ruta, nombre):
    raiz, _, clave = ruta.partition("\\")
    try:
        with winreg.OpenKey(RAICES[raiz], clave) as k:
            return winreg.QueryValueEx(k, nombre)[0]
    except OSError:
        return None


def _servicio(nombre):
    try:
        return {"disabled": "Disabled", "manual": "Manual", "automatic": "Automatic"}.get(psutil.win_service_get(nombre).start_type())
    except (psutil.Error, OSError):
        return None  # no existe en esta PC


def windows_puestos(cfg):
    """Los ajustes de Windows del catálogo que YA están puestos en esta PC."""
    from .herramientas import optimizacion
    puestos = []
    for i in cfg["windows"]["ajustes_juego"]["catalogo"]:
        registro, servicios = optimizacion.de_catalogo(cfg, [i])
        if all(str(_valor(r["ruta"], r["nombre"])) == str(r["valor"]) for r in registro) and all(
                _servicio(s) in (None, tipo) for s, tipo in servicios.items()):
            puestos.append(i)
    return puestos


def _equipo():
    from . import equipo
    try:
        return equipo.leer()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}  # sin ficha no se filtra nada


def _manual_windows(cfg, e=None):
    from . import equipo
    puestos, (poner, quitar) = windows_puestos(cfg), equipo.ajustes_por_componentes(e)
    faltan = {k: v["descripcion"] + (" CONVIENE por los componentes de esta PC." if k in poner else "")
              for k, v in cfg["windows"]["ajustes_juego"]["catalogo"].items() if k not in puestos and k not in quitar}
    return ("MANUAL de ajustes de Windows: elige los que ayuden a cómo usa la PC y a lo que ya decidiste para sus componentes.\n"
            "Ya puestos (no los repitas): " + (", ".join(puestos) or "ninguno") + "\nDisponibles:\n"
            + ("\n".join(f"- {k}: {v}" for k, v in faltan.items()) or "ninguno: no cambies nada")
            + '\nargs: {"ajustes": ["nombre", ...]} con nombres EXACTOS de los disponibles.')


def medido(cfg):
    import sqlite3

    from . import vigia
    try:
        texto = _medido(cfg, vigia)
    except (OSError, sqlite3.Error):
        texto = ""
    return texto or "Todavía no hay métricas (Luna es nueva aquí): decide por el equipo y el uso, solo con lo que casi siempre conviene."


def _medido(cfg, vigia):
    return "\n".join(x for x in (vigia.resumen_muestras(cfg, dias=7), vigia.historial_texto(cfg, horas=24).split("\nEventos:")[0]) if x)


def lo_nuevo(componente, args, cfg):
    """Los args sin lo que ya está puesto: no se propone un cambio que no cambia nada."""
    if len(args) == 1 and isinstance(args.get(componente), dict):  # a veces los manda envueltos: {"ventiladores": {"modo": ...}}
        args = args[componente]
    if componente == "grafica":
        from . import grafica, nvidia_panel
        lim, args = grafica.limites(), dict(args)
        if args.get("juego") in ("", None, "todos") and not grafica.juegos(cfg):
            args.pop("juego", None)  # PC nueva, sin juegos vistos: va a lo global, que también cubre los que instale después
        if isinstance(args.get("panel"), dict):
            args["panel"] = nvidia_panel.sin_lo_puesto(args["panel"], grafica._juegos_de(args, cfg))
            if not args["panel"]:
                del args["panel"]
        if lim and args.get("potencia_w") == lim["ahora"]:
            del args["potencia_w"]
        if args.get("ventanas") is grafica.ventanas():
            del args["ventanas"]
        return {} if set(args) == {"juego"} else args
    if componente == "ajustes_juego" and args.get("ajustes") == []:
        return {}
    if componente == "red_pc":
        from . import red_pc
        d, args = red_pc.leer(), dict(args)
        if args.get("dns") == "automatico" and not d["dns4"]:
            del args["dns"]
        if "ahorro" in args and (not d["cable"] or args["ahorro"] is False and "1" not in d["ahorros"].values()):
            del args["ahorro"]  # por Wi-Fi no existe, o ya están apagados
    if componente in ("ventiladores", "rendimiento_automatico"):
        from . import panel_luna
        est = panel_luna.leer_estado()
        ahora = {"modo": est.get("ventiladores_fijo") or "auto"} if componente == "ventiladores" else {"activo": est.get("automatico", True)}
        return {} if args == ahora else args
    return args


def _revisar(componente, d, cfg, puestos, e=None):
    """(acción, None) o (None, qué está mal)."""
    from . import herramientas
    args = d.args
    if componente == "ajustes_juego" and isinstance(args.get("ajustes"), list):
        nuevos = [a for a in args["ajustes"] if a not in puestos]
        if not nuevos:
            return None, "todos esos ya están puestos: args={}."
        from . import equipo
        if malos := [a for a in nuevos if a in equipo.ajustes_por_componentes(e)[1]]:
            return None, f"{', '.join(malos)} no es para los componentes de esta PC."
        args = {"ajustes": puestos + nuevos}  # la tarea que los cuida se rehace con la lista completa
    mal = herramientas.HERRAMIENTAS[componente]["validar"](args, cfg, {})
    return (None, mal) if mal else ({"herramienta": componente, "args": args}, None)


def alcance(cfg, peticion, opciones):
    """Qué componentes abarca el pedido: «todos mis juegos» no es toda la PC."""
    from . import cerebro
    r = nucleo.chat_json(cfg, cerebro._modelo(cfg), [
        {"role": "system", "content": "Di qué componentes debe configurar Luna según el pedido. grafica = tarjeta de video, panel de NVIDIA, "
                                      "watts, FPS e imagen de los juegos; red_pc = DNS y cable; ventiladores; rendimiento_automatico = modo de "
                                      "energía de la PC; ajustes_juego = Windows. Si pide sus componentes o su PC en general, pon los cinco. "
                                      "Si nombra uno, solo ese."},
        {"role": "user", "content": peticion}], Alcance, options={**opciones, "num_predict": 80})
    return [c for c in COMPONENTES if c in r.componentes]


def _uso(cfg):
    """Para qué usa la PC: lo que marcó al instalar o lo que confirmó la semana de uso."""
    from . import primer_arranque
    usos = set((cfg.get("uso_equipo") or {}).get("usos") or [])
    if usos and not usos & {"juegos", "stream"}:
        return f"Usa la PC para: {primer_arranque.texto_usos(sorted(usos))}. Quiere que vaya fluida, fresca y callada: nada de ajustes de juego."
    return "Juega y hace streams: quiere más FPS y menos retraso sin calentar ni hacer ruido de más."


def decidir(cfg, avisar=print, peticion="Configura todos mis componentes y Windows de acuerdo a mis métricas", componentes=None, equipo=""):
    """([acciones], [renglones con lo que decidió Ollama y por qué])."""
    from . import cerebro
    opciones = {**{k: v for k, v in cerebro._opciones(cfg).items() if k != "temperature"}, "num_predict": 500}
    datos, puestos = medido(cfg), windows_puestos(cfg)
    acciones, renglones = [], []
    for c in componentes or alcance(cfg, peticion, opciones):
        avisar(f"  [Luna] miro tus métricas y decido: {NOMBRES[c].lower()}")
        e = _equipo() if c == "ajustes_juego" else {}
        if e and not equipo:
            from .equipo import resumen
            equipo = resumen(e)
        manual = _manual_windows(cfg, e) if c == "ajustes_juego" else mando.manual(c, "", cfg, final=False)
        mensajes = [
            {"role": "system", "content":
                "Eres Luna, la IA que configura esta PC. El usuario te deja elegir los valores según sus métricas: tienes "
                "su permiso y él aprueba el plan al final, así que nunca pidas instrucciones ni dejes algo igual por falta de "
                f"una petición. {_uso(cfg)} Decides UN "
                "componente con lo MEDIDO: qué juego llega al límite, qué temperatura sobra, qué ya está bien. Reglas: si un dato dice que ya está bien o que el cambio no ayuda, args={}. No repitas lo que ya está "
                "puesto. No inventes datos: si falta una medida, dilo en lo_medido. No prometas mejoras que nadie midió. Pon SOLO los ajustes que un dato respalde; los demás no los menciones."},
            {"role": "user", "content": f"Pedido del usuario: {peticion}\n\n" + (f"Equipo: {equipo}\n" if equipo else "") + f"Métricas de esta PC:\n{datos}\n\nLo que TÚ decidiste antes para los otros:\n" + ("\n".join(renglones) or "(nada todavía)")
                                        + f"\n\n{manual}\n\nDecide {NOMBRES[c]}."}]
        for _ in range(INTENTOS):
            d = nucleo.chat_json(cfg, cerebro._modelo(cfg), mensajes, FORMATO.get(c, Decision), options=opciones)
            if isinstance(d.args, BaseModel):
                d = Decision(lo_medido=d.lo_medido, args=d.args.model_dump(), por_que=d.por_que)
            d.args = lo_nuevo(c, d.args, cfg)
            if not d.args:
                renglones.append(f"{NOMBRES[c]}: lo dejo igual. {d.por_que}")
                break
            accion, mal = _revisar(c, d, cfg, puestos, e)
            if accion:
                acciones.append(accion)
                renglones.append(f"{NOMBRES[c]}: {d.por_que}")
                break
            avisar(f"  [Luna] corrijo mi decisión ({str(mal)[:120]}; propuse {json.dumps(d.args, ensure_ascii=False)[:120]})")
            mensajes += [{"role": "assistant", "content": json.dumps(d.model_dump(), ensure_ascii=False)},
                         {"role": "user", "content": f"No se puede: {mal} Corrige tu decisión."}]
        else:
            renglones.append(f"{NOMBRES[c]}: no logré una decisión válida, no la toco.")
    return acciones, renglones


def configurar(cfg, confirmar, peticion="Configura la PC según sus métricas"):
    from . import cerebro
    acciones, renglones = decidir(cfg, peticion=peticion)
    texto = "\n".join(renglones)
    if not acciones:
        return cerebro._r("Revisé tus métricas y no hace falta cambiar nada:\n" + texto)
    plan = {"dominio": "mando", "acciones": acciones, "peticion": peticion}
    error, hecho = mando.aplicar(acciones, peticion, cfg, confirmar, "Según tus métricas:\n" + texto)
    if error:
        return cerebro._r(f"No apliqué nada: {error}", False)
    return cerebro._r(hecho[0] + "\n\nPor qué:\n" + texto, hecho[1], plan=plan)


def _cambio(args):
    """Lo que de verdad se va a poner, para que la casilla no dependa de cómo lo explique el modelo."""
    planos = [(k, v) for x in args.items() for k, v in (x[1].items() if isinstance(x[1], dict) else [x])]
    return ", ".join(f"{k} = {'sí' if v is True else 'no' if v is False else v}" for k, v in planos)


def de_la_semana(cfg, usos, equipo="", avisar=lambda *_: None):
    """[(acción, por qué)] al cumplirse la semana de uso (usuario 2026-12-22: en una PC nueva Ollama solo configura Windows; mide una
    semana y con esos registros configura juegos, red y componentes). Solo propone: aplica la pantalla lo que dejes marcado."""
    from . import grafica, primer_arranque, ventiladores
    lista = ["red_pc"]
    if primer_arranque.juega({"usos": usos}) and grafica.hay_nvidia():  # si no juega, la tarjeta se queda de fábrica
        lista.insert(0, "grafica")
    if ventiladores.EXE.is_file():
        lista.append("ventiladores")
    acciones, renglones = decidir({**cfg, "uso_equipo": {"usos": usos}}, avisar,
                                  "Configura mis juegos, mi red y mis componentes según mi semana de uso", lista, equipo)
    return [(a, next(r for r in renglones if r.startswith(NOMBRES[a["herramienta"]] + ":")) + f" Cambia: {_cambio(a['args'])}.") for a in acciones]
