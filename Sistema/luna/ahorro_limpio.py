"""Ahorro temporal de Limpio, con restauración del plan y ajustes originales."""
import json
import os
import re
import subprocess
from pathlib import Path

from . import sensores

BRILLO = 20
ESTADO = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "ahorro_limpio.json"
AJUSTES = {"VIDEONORMALLEVEL": "SUB_VIDEO", "VIDEOIDLE": "SUB_VIDEO", "STANDBYIDLE": "SUB_SLEEP"}
_HEX = re.compile(r"0x[0-9a-fA-F]+")


def _powercfg(*args):
    r = subprocess.run(["powercfg", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=sensores.SIN_VENTANA, timeout=15)
    if r.returncode:
        raise OSError(f"powercfg {args[0]}: {r.stderr.strip() or r.stdout.strip() or r.returncode}")
    return r.stdout


def leer_ajuste(plan, ajuste):
    salida = _powercfg("/q", plan, AJUSTES[ajuste], ajuste)
    indices = _HEX.findall(salida)
    if len(indices) < 2:
        raise OSError(f"Windows no devolvió los valores CA y CC de {ajuste}")
    return tuple(int(n, 16) for n in indices[-2:])


def poner_ajuste(plan, ajuste, valores):
    if leer_ajuste(plan, ajuste) == tuple(valores):
        return False
    for prefijo, valor in zip(("/setacvalueindex", "/setdcvalueindex"), valores):
        _powercfg(prefijo, plan, AJUSTES[ajuste], ajuste, str(valor))
    if leer_ajuste(plan, ajuste) != tuple(valores):
        raise OSError(f"Windows no confirmó {ajuste} en el plan {plan}")
    return True


def _leer_estado():
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _guardar(datos):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ESTADO.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ESTADO)


def puesto():
    return bool(_leer_estado().get("puesto"))


def _plan_ahorro(cfg):
    return (cfg.get("acciones") or {}).get("perfil_juego", {}).get("plan_ahorro")


def aplicar(cfg, log=print, *, suspender_s):
    """suspender_s=None: Limpio ahorra igual, pero la suspensión se queda como la tenía Windows."""
    from . import panel_luna, ventiladores
    from .herramientas import optimizacion

    estado = _leer_estado()
    if estado.get("puesto") and not estado.get("plan_ajustes"):
        soltar(cfg, log)
        estado = _leer_estado()
        if estado.get("puesto"):
            return None
    nuevo = not estado.get("puesto")
    if nuevo:
        plan = _plan_ahorro(cfg)
        anterior = optimizacion.plan_activo()
        if not plan or not anterior:
            raise OSError("No pude identificar Economizador y el plan activo.")
        estado = {
            "puesto": True,
            "plan": anterior,
            "plan_ajustes": plan,
            "ajustes": {ajuste: leer_ajuste(plan, ajuste) for ajuste in AJUSTES},
            "ventiladores": panel_luna.leer_estado().get("ventiladores"),
            "rendimiento": panel_luna.perfil_norbanner(),
        }
        _guardar(estado)

    plan = estado["plan_ajustes"]
    brillo = tuple(min(BRILLO, valor) for valor in estado["ajustes"]["VIDEONORMALLEVEL"])
    suspender = tuple(estado["ajustes"]["STANDBYIDLE"]) if suspender_s is None else (suspender_s, suspender_s)
    errores, cambios = [], []
    for ajuste, valores in (("VIDEONORMALLEVEL", brillo), ("VIDEOIDLE", (0, 0)), ("STANDBYIDLE", suspender)):
        try:
            cambios.append(poner_ajuste(plan, ajuste, valores))
        except (OSError, subprocess.TimeoutExpired) as e:
            errores.append(str(e))
    try:
        actual = (optimizacion.plan_activo() or "").lower()
        if nuevo or any(cambios) or actual != plan.lower() or estado.get("pendiente"):
            _powercfg("/setactive", plan)
        if (optimizacion.plan_activo() or "").lower() != plan.lower():
            raise OSError("Windows no confirmó el plan Economizador.")
    except (OSError, subprocess.TimeoutExpired) as e:
        errores.append(str(e))

    if nuevo:
        try:
            log(ventiladores.cambiar("silencio"))
        except (RuntimeError, OSError, ValueError) as e:
            log(f"Limpio, ventiladores: {e}")
        if estado["rendimiento"] and estado["rendimiento"] != "balanced":
            try:
                panel_luna.poner_perfil("balanced")
            except (OSError, ValueError) as e:
                log(f"Limpio, Norbanner: {e}")
    if errores != estado.get("pendiente", []) or nuevo:
        estado["pendiente"] = errores
        _guardar(estado)
        texto = ("Limpio, cambios pendientes: " + " ".join(errores) if errores else
                 "Limpio: Economizador activo; la suspensión se queda como la tiene Windows (semana de uso)."
                 if suspender_s is None else
                 f"Limpio: Economizador activo y suspensión de Windows tras {suspender_s} s de inactividad.")
        log(texto)
        return texto
    return None


def soltar(cfg, log=print):
    from . import panel_luna, ventiladores
    from .herramientas import optimizacion

    guardado = _leer_estado()
    if not guardado.get("puesto"):
        return None

    plan = guardado.get("plan")
    plan_ajustes = guardado.get("plan_ajustes")
    ajustes = guardado.get("ajustes", {})
    if not plan_ajustes:
        plan_ajustes = _plan_ahorro(cfg)
        if plan and plan_ajustes and plan.lower() == plan_ajustes.lower():
            ajustes = {k: guardado[v] for k, v in (("VIDEONORMALLEVEL", "brillo"), ("VIDEOIDLE", "espera"))
                       if guardado.get(v)}
        else:
            log("Limpio: el registro anterior no guardó los valores originales del Economizador.")

    errores = []
    for ajuste, valores in ajustes.items():
        try:
            poner_ajuste(plan_ajustes, ajuste, valores)
        except (OSError, subprocess.TimeoutExpired) as e:
            errores.append(str(e))
    try:
        actual = (optimizacion.plan_activo() or "").lower()
        if plan and (not actual or actual in {plan.lower(), (plan_ajustes or "").lower()}):
            _powercfg("/setactive", plan)
            if (optimizacion.plan_activo() or "").lower() != plan.lower():
                raise OSError("Windows no confirmó la restauración del plan de energía.")
    except (OSError, subprocess.TimeoutExpired) as e:
        errores.append(str(e))
    perfil = guardado.get("ventiladores")
    if perfil in ventiladores.PERFILES:
        try:
            log(ventiladores.cambiar(perfil))
            guardado.pop("ventiladores", None)
        except (RuntimeError, OSError, ValueError) as e:
            errores.append(f"ventiladores: {e}")
    rendimiento = guardado.get("rendimiento")
    if rendimiento:
        try:
            if rendimiento != panel_luna.perfil_norbanner():
                panel_luna.poner_perfil(rendimiento)
            guardado.pop("rendimiento", None)
        except (OSError, ValueError) as e:
            errores.append(f"Norbanner: {e}")
    if guardado.get("teclado"):
        from . import vhub_teclado
        try:
            if not vhub_teclado.poner_luces(guardado["teclado"]):
                raise OSError("el Neon75 HE no confirmó el cambio")
            guardado.pop("teclado", None)
        except OSError as e:
            errores.append(f"teclado: {e}")
    if errores:
        if errores != guardado.get("error_restauracion"):
            log("Salió de Limpio, restauración pendiente: " + " ".join(errores))
        guardado["error_restauracion"] = errores
        _guardar(guardado)
        return None
    _guardar({"puesto": False})
    texto = "Salió de Limpio. Se restauraron los ajustes guardados."
    log(texto)
    return texto


def seguir(cfg, limpio, log=print, *, suspender_s):
    if limpio:
        return aplicar(cfg, log, suspender_s=suspender_s)
    return soltar(cfg, log)
