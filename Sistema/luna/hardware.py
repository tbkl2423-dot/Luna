"""`luna hardware`: la IA mira el hardware real de ESTA PC y decide cómo vigilarlo y qué perfiles crear.

1. sensores.descubrir(): inventario y qué fuentes se pueden leer sin drivers (código, medición real).
2. La IA (salida con esquema) decide: cada cuánto medir, si vale la pena leer SMART a diario con
   admin, umbrales de alerta para este hardware y 2-5 perfiles con herramientas de la lista cerrada.
3. El código revisa: rangos seguros (esquema), reglas de cada rol, cada perfil con validar_plan y las
   afirmaciones del motivo que el modelo suele inventar. Si algo falla, la IA corrige (hasta 3 intentos).
   Nombre y descripción de cada perfil los escribe el código a partir de sus acciones.
4. Te muestra todo y lo guarda en config.json solo si confirmas. Queda anotado en la bitácora.
Si cambias de hardware, el informe diario lo nota (huella distinta) y te sugiere volver a correrlo.
"""
import copy
import json
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import nucleo, perfiles, sensores
from .herramientas import validar_plan
from .herramientas.revisar import EFECTOS as EFECTOS_BARRA
from .herramientas.sistema import bitacora


# Cada ROL fija qué herramientas puede usar el perfil. La IA elige roles, opciones y números; el CÓDIGO escribe
# el nombre y la descripción a partir de las acciones reales. Así un perfil no puede llamarse "ahorro" y poner
# Máximo rendimiento, ni describir algo que no hace (un modelo de 9B no es fiable revisando texto libre:
# probado el 2026-12-07, con y sin razonamiento aprobó o inventó errores).
ROLES = {
    "jugar": ({"modo_juego"}, "Para jugar"),
    "normal": ({"modo_juego"}, "Vuelta a lo normal"),
    "optimizacion_unica": ({"telemetria", "servicios"}, "Optimización de una sola vez (cambios permanentes, reversibles)"),
    "escritorio_limpio": ({"diseno"}, "Escritorio limpio"),
}


class Perfil(BaseModel):
    """El rol fija la herramienta; la IA solo elige las opciones de ESE rol (el resto se ignora).
    Orden de campos = orden en que Ollama los obliga a escribir."""
    rol: Literal[tuple(ROLES)]
    pausar_widgets: Optional[bool] = Field(None, description="solo jugar")
    telemetria: Optional[bool] = Field(None, description="solo optimizacion_unica")
    servicios: Optional[list[str]] = Field(None, description="solo optimizacion_unica")
    barra_efecto: Optional[Literal[EFECTOS_BARRA]] = Field(None, description="solo escritorio_limpio")
    quitar_widgets: Optional[bool] = Field(None, description="solo escritorio_limpio")


class Umbrales(BaseModel):
    gpu_temp_c: int = Field(ge=80, le=90)
    ram_pct: int = Field(ge=60, le=98)
    disco_libre_pct: int = Field(ge=5, le=30)


class Plan(BaseModel):
    motivo: str = Field(min_length=120, max_length=900, description="Por qué estas decisiones para este hardware")
    minutos_entre_muestras: int = Field(ge=5, le=60)
    smart_diario: bool
    umbrales: Umbrales
    perfiles: list[Perfil] = Field(min_length=2, max_length=4)


def acciones_de(p):
    """Rol + opciones -> acciones de la lista cerrada (las valida después validar_plan)."""
    if p.rol == "jugar":
        return [{"herramienta": "modo_juego", "args": {"activar": True, "pausar_widgets": bool(p.pausar_widgets)}}]
    if p.rol == "normal":
        return [{"herramienta": "modo_juego", "args": {"activar": False, "pausar_widgets": False}}]
    if p.rol == "optimizacion_unica":
        return ([{"herramienta": "telemetria", "args": {}}] if p.telemetria else []) + \
               ([{"herramienta": "servicios", "args": {"servicios": p.servicios}}] if p.servicios else [])
    parcial = {**({"barra": {"efecto": p.barra_efecto, "color": "#00000000"}} if p.barra_efecto else {}),
               **({"widgets": []} if p.quitar_widgets else {})}
    return [{"herramienta": "diseno", "args": {"diseno": parcial}}] if parcial else []


def describir(accion, cfg):
    """Qué hace una acción, escrito por el código (no puede mentir)."""
    h, a = accion["herramienta"], accion["args"]
    if h == "modo_juego":
        if a.get("activar"):
            return ("saca los modelos de IA de la VRAM y pone el plan Máximo rendimiento"
                    + (", y pausa los widgets" if a.get("pausar_widgets") else ""))
        return "vuelve a tu plan de energía normal y reabre los widgets"
    if h == "telemetria":
        return "apaga la telemetría y la publicidad de Windows"
    if h == "servicios":
        tipos = cfg["windows"]["servicios_opcionales"]
        return "pone " + ", ".join(f"{n} en {tipos.get(n, '?')}" for n in a.get("servicios") or [])
    d = a["diseno"]
    partes = ([f"barra de tareas {d['barra']['efecto']}"] if d.get("barra") else []) + \
             (["quita los widgets (conserva fondo y mods)"] if d.get("widgets") == [] else [])
    return " y ".join(partes)


def convertir(plan, cfg):
    r = {}
    for p in plan.perfiles:
        acciones = acciones_de(p)
        texto = "; ".join(filter(None, (describir(a, cfg) for a in acciones)))
        r[p.rol] = {"descripcion": f"{ROLES[p.rol][1]}: {texto}.", "acciones": acciones}
    return r


def revisar(plan, cfg, ctx):
    """None si el plan cumple las reglas de los roles y de las herramientas; si no, el motivo para la IA."""
    roles = [p.rol for p in plan.perfiles]
    if len(set(roles)) != len(roles):
        return "Hay roles repetidos: cada rol va una sola vez."
    if not {"jugar", "normal"} <= set(roles):
        return "Faltan los roles 'jugar' y 'normal' (son obligatorios)."
    nuevos = convertir(plan, cfg)
    prueba = copy.deepcopy(cfg)
    prueba["perfiles"] = nuevos
    for rol, p in nuevos.items():
        if not p["acciones"]:
            return {"optimizacion_unica": "Rol optimizacion_unica: pon telemetria=true y/o una lista de servicios.",
                    "escritorio_limpio": "Rol escritorio_limpio: pon barra_efecto y/o quitar_widgets=true."}[rol]
        error = validar_plan(perfiles.plan(rol, prueba, ctx), cfg, ctx)
        if error:
            return f"Rol {rol}: {error}"
    return None


def hechos_falsos(plan, inv):
    """Revisa en el motivo lo que el modelo suele inventar: marca vs. tipo de disco y minutos vs. segundos."""
    import re
    discos = {d["nombre"].split()[0].lower(): d for d in inv.get("discos", [])}
    # Dos búsquedas aparte: en una sola, "un HDD" se come el HDD de "HDD Samsung" y no se revisa.
    pares = [(m.group(1), m.group(2), m.group(0)) for m in re.finditer(r"\b(HDD|SSD)\s+(?:de\s+)?([A-Za-z]+)", plan.motivo)]
    pares += [(m.group(2), m.group(1), m.group(0)) for m in re.finditer(r"\b([A-Za-z]+)\s+(HDD|SSD)\b", plan.motivo)]
    for tipo, marca, texto in pares:
        d = discos.get(marca.lower())
        if d and d["tipo"].upper() != tipo.upper():
            return f"El motivo dice '{texto}', pero el {d['nombre']} es {d['tipo']}. Revisa el inventario."
    # "el HDD en F:" -> ¿hay un disco de ese tipo con esa letra?
    for m in re.finditer(r"\b(HDD|SSD)\b[^.;]{0,40}?\b([A-Z]):", plan.motivo):
        if not any(d["tipo"].upper() == m.group(1) and f"{m.group(2)}:" in (d.get("letras") or "") for d in inv.get("discos", [])):
            return f"El motivo dice '{m.group(0)}', pero no hay un {m.group(1)} en {m.group(2)}:. Revisa el inventario."
    # "tres SSD NVMe", "dos HDD": ¿cuadra el conteo con el inventario?
    numeros = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}
    for m in re.finditer(r"\b(un|una|uno|dos|tres|cuatro|cinco|\d)\s+(?:discos?\s+)?(SSD|HDD|NVMe)(?:\s+(NVMe|SATA))?\b",
                         plan.motivo, re.I):
        n = numeros.get(m.group(1).lower()) or int(m.group(1))
        tipo, bus = m.group(2).upper(), (m.group(3) or ("NVME" if m.group(2).upper() == "NVME" else "")).upper()
        real = sum(1 for d in inv.get("discos", []) if (tipo == "NVME" or d["tipo"].upper() == tipo)
                   and (not bus or d["bus"].upper() == bus))
        if n != real:
            return f"El motivo dice '{m.group(0)}', pero hay {real}. Revisa el inventario."
    jugar = next((p for p in plan.perfiles if p.rol == "jugar"), None)
    if jugar and not jugar.pausar_widgets and re.search(r"paus\w*\s+(?:los\s+|de\s+)?widgets", plan.motivo, re.I):
        return "El motivo dice que se pausan los widgets, pero en jugar elegiste pausar_widgets=false."
    if re.search(r"\b(correcci|corregid|restricci|cumpliendo|se purifica)", plan.motivo, re.I):
        return "El motivo habla de la corrección o de las reglas; explica solo las decisiones para el hardware."
    if re.search(rf"\b{plan.minutos_entre_muestras}\s*(s|seg|segundos)\b", plan.motivo):
        return f"El motivo habla de {plan.minutos_entre_muestras} segundos, pero minutos_entre_muestras está en MINUTOS."
    return None


def _prompt(cfg, inv, historial):
    servicios = cfg["windows"]["servicios_opcionales"]
    return (
        "Eres el planificador de hardware de MiSistema, una IA local que corre en esta misma PC.\n\n"
        f"HARDWARE REAL (medido ahora):\n{sensores.texto_inventario(inv)}\n\n"
        f"Historial de sensores: {historial or 'aún no hay'}\n\n"
        "Contexto: los modelos de IA locales ocupan hasta ~6.6 GB de la VRAM mientras responden y se descargan al "
        "terminar; para jugar conviene asegurar que no quede ninguno. La vigía es un proceso pequeño sin IA que YA "
        "activa el modo juego sola al detectar un juego; los perfiles son para cuando el usuario elige uno.\n"
        "Datos útiles: en GPUs de escritorio, jugar a 65-80 °C es normal y bajan frecuencia cerca de 88-90 °C; la "
        "alerta debe avisar cuando algo anda mal (polvo, ventilador), no en cada partida. Si la temperatura del CPU "
        "no se puede leer, la de la GPU es la única alerta térmica. Un HDD (y más uno de laptop) es el disco con "
        "más riesgo de fallar.\n\n"
        "Decide (motivo: 3-5 frases que expliquen POR QUÉ cada número y cada perfil; NO repitas el inventario, ya se "
        "muestra aparte):\n"
        "1. minutos_entre_muestras (5-60): cada cuántos MINUTOS guardar una muestra de sensores. Lo mínimo útil: más lecturas = más "
        "trabajo. El informe diario y la detección de juegos no dependen de esto.\n"
        "2. smart_diario: true si vale la pena leer la salud SMART de los discos una vez al día (pide admin una vez "
        "para crear la tarea). Recomendable si hay un HDD o discos con datos importantes.\n"
        "3. umbrales de alerta para ESTE hardware: gpu_temp_c (80-90), ram_pct (60-98), disco_libre_pct (5-30).\n"
        "4. perfiles (2 a 4): cada uno es un rol con SUS opciones (las de otros roles déjalas en null):\n"
        "   - jugar (obligatorio): saca la IA de la VRAM y pone Máximo rendimiento. Opción: pausar_widgets.\n"
        "   - normal (obligatorio): revierte lo de jugar. Sin opciones.\n"
        f"   - optimizacion_unica (opcional): telemetria true y/o servicios (lista de {list(servicios)}; tipos: "
        f"{servicios}). Cambios permanentes; inclúyelo solo si conviene para este equipo.\n"
        f"   - escritorio_limpio (opcional): barra_efecto ({', '.join(EFECTOS_BARRA)}) y/o quitar_widgets true.\n"
        "Si el motivo menciona una opción (p. ej. pausar widgets), debe coincidir con lo que elegiste.\n"
        "Responde en español.")


def _historial(cfg):
    try:
        from . import vigia
        return vigia.resumen_muestras(cfg, dias=7)
    except Exception:
        return ""


def generar(cfg, confirmar, inv=None):
    from .agentes import windows as disenador
    inv = inv or sensores.descubrir()
    print("  [hardware] inventario listo; la IA decide el plan...")
    disenador._ctx.clear()
    disenador._ctx.update(disenador.preparar("", cfg))
    modelo = cfg["agentes"]["optimizacion"]["modelo"]
    mensajes = [{"role": "user", "content": _prompt(cfg, inv, _historial(cfg))}]
    try:
        for intento in range(3):
            plan = nucleo.chat_json(cfg, modelo, mensajes, Plan, temperatura=0.2)
            error = revisar(plan, cfg, disenador._ctx) or hechos_falsos(plan, inv)
            if not error:
                break
            print(f"  [hardware] intento {intento + 1} rechazado: {error}")
            mensajes += [{"role": "assistant", "content": plan.model_dump_json()},
                         {"role": "user", "content": f"Ese plan no pasa la validación: {error}. Corrígelo. En 'motivo' "
                                                     "explica las decisiones para el hardware (no hables de la corrección)."}]
        else:
            return f"La IA no logró un plan válido: {error}. No cambié nada."
    finally:
        nucleo.descargar_de_vram(cfg, modelo)

    nuevos = convertir(plan, cfg)
    print(f"\nPlan para tu hardware:\n{plan.motivo}\n\nMuestreo cada {plan.minutos_entre_muestras} min · SMART diario: "
          f"{'sí' if plan.smart_diario else 'no'} · alertas: GPU ≥ {plan.umbrales.gpu_temp_c} °C, RAM ≥ "
          f"{plan.umbrales.ram_pct} %, disco libre ≤ {plan.umbrales.disco_libre_pct} %\n\nPerfiles:")
    for n, p in nuevos.items():
        print(f"- {n}: {p['descripcion']}\n    {json.dumps(p['acciones'], ensure_ascii=False)}")
    if not confirmar():
        bitacora("plan_hardware", "cancelado", {"perfiles": nuevos}, origen="hardware")
        return "No guardé nada."
    antes = {"perfiles": cfg.get("perfiles"), "sensores": copy.deepcopy(cfg["sensores"])}
    cfg["perfiles"] = nuevos
    cfg["sensores"].update(muestreo_min=plan.minutos_entre_muestras, smart_diario=plan.smart_diario,
                           umbrales=plan.umbrales.model_dump(), motivo=plan.motivo, huella=sensores.huella(inv),
                           temp_cpu=inv.get("temp_cpu"), smart=inv.get("smart"), fecha=date.today().isoformat())
    nucleo.guardar_config(cfg)
    bitacora("plan_hardware", "aplicado", {"perfiles": nuevos, "sensores": cfg["sensores"]}, antes,
             "Plan guardado en config.json", origen="hardware")
    return "Guardado. Los perfiles se aplican con `luna perfil <nombre>`; los automáticos usan este plan."
