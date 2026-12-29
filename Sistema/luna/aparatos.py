"""Revivir un aparato que Windows ve trabado (Bluetooth, Wi-Fi, sonido, USB...).

2026-12-27: "arregla el bluetooth" acababa en el revisor del escritorio ("todo está como dice tu diseño"), y además el
usuario había apagado y encendido, pero con Inicio rápido: Windows no arranca de cero y el aparato siguió trabado.

Usuario: "luna es Ollama, Ollama debe hacer los Py". Aquí solo se MIDE y se COMPRUEBA; el arreglo lo escribe Luna en
taller.py, que solo deja reiniciar un aparato que esté fallando (nunca el concentrador: ahí van teclado y mouse).
"""
import time
from typing import Literal

from pydantic import BaseModel, Field, create_model

from . import informe, nucleo, pruebas_reales, salud

ARRANQUE_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$e = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Boot'; Id=27} -MaxEvents 1
@{tipo=[int]$e.Properties[0].Value; fecha=$e.TimeCreated.ToString('yyyy-MM-dd HH:mm');
  completo=(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('yyyy-MM-dd HH:mm')} | ConvertTo-Json -Compress
"""

def leer():
    """Lo que Windows da por malo MÁS lo que Windows da por bueno pero reprobó la prueba de Luna."""
    d = (salud._ps(salud.APARATOS_PS) or [None])[0]
    if d:
        d["mal"] += [{"id": x["id"], "nombre": x["nombre"], "codigo": 0, "rutas": [], "prueba": x["prueba"], "falla": x["texto"]}
                     for x in pruebas_reales.fallando(nucleo.cargar_config()) if x["id"] not in [m["id"] for m in d["mal"]]]
    return d


def probar(cuales=("wifi", "bluetooth", "internet")):
    """Las pruebas reales de lo que se conecta. Las guarda: `leer` toma de ahí lo que falló."""
    if "discos" in cuales:  # 2026-12-27: dijo «todo funciona bien» sin mirar los discos, y D: tiene sectores dañados
        cfg = nucleo.cargar_config()
        discos = [(ok, t) for ok, t in salud.discos_smart(cfg)] + [(ok, t) for ok, t, _ in informe.espacio_disco(cfg)]
        malos = "\n".join(f"- {'AVISO' if ok is False else 'NO LO SÉ'}: {t}" for ok, t in discos if not ok)
        otras = tuple(c for c in cuales if c != "discos")
        resto = probar(otras) if otras else ""
        if malos:  # lo malo va primero: con el aviso al final, Luna empezaba con «todo funciona»
            return f"ESTA PC TIENE PROBLEMAS EN LOS DISCOS, dilo primero:\n{malos}\n{resto}".strip()
        return "\n".join(x for x in (resto, malos or ("- Discos: sanos según sus propios datos." if discos else
                                      "- NO LO SÉ: no hay lectura de los discos.")) if x)
    if len(cuales) <= 3:
        return pruebas_reales.texto(nucleo.cargar_config(), cuales, print)
    from . import permiso_pruebas  # muchas piezas: el resumen que escribió Ollama, para que le quepa
    return "Probado por Luna, sin creerle a Windows:\n" + permiso_pruebas.resumen(
        pruebas_reales.correr(nucleo.cargar_config(), cuales, print), pruebas_reales.NOMBRES).strip()


def _con_permiso(piezas, confirmar):
    """(piezas que sí, aviso). 2026-12-27: con «checa si mi compu tiene algo descompuesto» el modelo encendió micrófono y cámara."""
    from . import permiso_pruebas

    def pide(privadas):
        print(f"\nPlan: para revisar eso también probaría: {privadas}. Suena un tono o se enciende unos segundos; no guardo nada.")
        return bool(confirmar and confirmar())
    si = permiso_pruebas.permitidas(piezas, pide)
    faltan = [pruebas_reales.NOMBRES[p] for p in dict.fromkeys(piezas) if p not in si]
    return si, f"\nNo probé {', '.join(faltan)}: no me dio permiso. Si quiere, que me escriba, por ejemplo: prueba mi micrófono." if faltan else ""


def arranque():
    """Aviso si el último encendido fue con Inicio rápido (tipo 1): apagar y encender no reinicia Windows de cero."""
    try:
        a = (salud._ps(ARRANQUE_PS) or [{}])[0]
    except (OSError, RuntimeError, ValueError):
        return ""
    if a.get("tipo") != 1:
        return ""
    return (f"Ojo: el encendido del {a['fecha']} fue con Inicio rápido, no de cero. El último arranque completo de Windows "
            f"fue el {a['completo']}, así que apagar y encender normal no cuenta como reinicio.")


def _textos(d):
    de_windows = {**d, "mal": [m for m in d["mal"] if not m.get("falla")]}
    return [t for _, t, _ in salud.aparatos({}, leer=lambda: de_windows)] + [
        f"{m['nombre']} NO pasó la prueba de Luna aunque Windows dice que está bien: {m['falla']}." for m in d["mal"] if m.get("falla")]


def fallando():
    """Ids de los aparatos que Windows reporta mal AHORA: los únicos que una herramienta de Luna puede reiniciar."""
    d = leer()
    if not d:
        raise RuntimeError("no pude leer la lista de aparatos de Windows")
    return [m["id"] for m in d["mal"]]


def nombres(ids):
    """El nombre medido de cada id, para que el usuario vea qué se va a reiniciar aunque Luna lo describa mal."""
    d = leer() or {"mal": [], "antes": []}
    r = []
    for m in d["mal"]:
        if m["id"].lower() in [i.lower() for i in ids]:
            era = salud._era(m["rutas"], d["antes"])
            r.append(era["nombre"] if era else m["nombre"])
    return r or ["ninguno, solo busca aparatos otra vez"]


REDES_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = @(Get-NetAdapter -Physical | ForEach-Object { @{nombre="$($_.Name)"; pieza="$($_.InterfaceDescription)"; estado="$($_.Status)"} })
ConvertTo-Json -InputObject $r -Compress
"""
ESTADOS = {"Up": "conectada", "Disconnected": "encendida pero sin conectar", "Disabled": "desactivada",
           "Not Present": "no aparece"}


def redes():
    try:
        return [f"{x['pieza']} ({x['nombre']}): {ESTADOS.get(x['estado'], x['estado'])}" for x in salud._ps(REDES_PS)]
    except (OSError, RuntimeError, ValueError, KeyError):
        return []


def _pedido(preguntar, peticion, fallan):
    """Los que fallan Y pidió el usuario. Lo decide el modelo. 2026-12-27: con «el wifi no jala» proponía reiniciar el Bluetooth."""
    lista = "\n".join(f"{n}. {x}" for n, x in enumerate(fallan, 1))
    esquema = create_model("Pedido", __base__=BaseModel, aparato_que_pidio=(str, Field(max_length=60)),
                           numeros=(list[Literal[tuple(range(1, len(fallan) + 1))]], Field(description="[] si ninguno es ese")))
    r = preguntar([
        {"role": "system", "content": "Di qué aparato quiere arreglar el usuario y qué números de la lista son ESE aparato. Una misma "
                                      "tarjeta puede traer Wi-Fi y Bluetooth, pero son aparatos distintos: si pidió Wi-Fi y en la lista "
                                      "solo hay Bluetooth, numeros es []. Audífonos o controles inalámbricos usan el Bluetooth. Si no "
                                      "dijo cuál, van todos."},
        {"role": "user", "content": f"Pidió: {peticion}\n\nAparatos que fallan:\n{lista}"}], esquema)
    return {n - 1 for n in r.numeros}


def _que_probar(preguntar, peticion):
    """Qué piezas probar según lo que dijo el usuario. Lo decide el modelo; micrófono, cámara y tono solo si los pidió."""
    opciones = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth, audífonos o controles inalámbricos", "internet": "conexión a internet",
                "usb": "aparatos o puertos USB, teclado, mouse, memoria USB", "memoria": "memoria RAM", "video": "tarjeta de video",
                "placa": "fuente de poder, voltajes, ventiladores", "discos": "discos duros, SSD, si se puede perder información",
                "sonido": "bocinas o audífonos: que se oiga (toca un tono)",
                "microfono": "micrófono: que capte (graba 2 segundos, sin guardar)", "camara": "cámara web (toma fotos, sin guardar)"}
    esquema = create_model("Pruebas", __base__=BaseModel, piezas=(list[Literal[tuple(opciones)]], Field(description="solo las que pidió")))
    r = preguntar([
        {"role": "system", "content": "El usuario quiere saber si algo de su PC funciona, o que lo arregles. Di qué piezas hay que probar:\n"
                                      + "\n".join(f"- {k}: {v}" for k, v in opciones.items())
                                      + "\nSolo las que mencionó. Si no dijo cuál o pidió revisar todo: wifi, bluetooth, internet, usb, "
                                        "memoria, video, placa, discos. sonido, microfono y camara ÚNICAMENTE si los nombró."},
        {"role": "user", "content": peticion}], esquema)
    return tuple(dict.fromkeys(r.piezas)) or ("wifi", "bluetooth", "internet", "usb")


def datos(preguntar, peticion, confirmar=None):
    """Lo medido, para que Luna escriba con eso su herramienta. Solo recibe el id de lo que el usuario pidió."""
    piezas, aviso = _con_permiso(_que_probar(preguntar, peticion), confirmar)
    probado = probar(piezas) + aviso
    d = leer()
    if not d:
        return "ERROR: no pude leer la lista de aparatos de Windows."
    red = ("Redes medidas ahora (no hablan del Bluetooth):\n" + "\n".join(f"- {x}" for x in redes())
           if {"wifi", "internet"} & set(piezas) else "")
    if not d["mal"] or ("FALLA" in probado or "PROBLEMAS" in probado) and not any(m.get("falla") for m in d["mal"]):
        return (f"{probado}\nNo hay nada que reiniciar. Dile al usuario qué probaste tú y qué salió; "
                f"lo que diga NO LO SÉ, dilo así, y no des por bueno lo que no probaste. Si dice que no hay ninguno conectado, di que no "
                f"está conectado: eso NO es una falla. Si hay AVISO, empieza por eso y no digas que todo está bien.\n{red}")
    fallan = [nombres([m["id"]])[0] for m in d["mal"]]
    pedidos = _pedido(preguntar, peticion, fallan)
    if not pedidos:
        return (f"Medido: lo que pidió el usuario NO aparece fallando. No crees ninguna herramienta. Dile cómo está lo que pidió y que "
                f"lo que sí falla es: {', '.join(fallan)}, por si quiere que arregles eso. No agregues causas que no estén aquí.\n{probado}\n{red}")
    suyos = {**d, "mal": [m for n, m in enumerate(d["mal"]) if n in pedidos]}
    ids = "\n".join(f"- {m['id']}" for m in suyos["mal"])
    return ("Medido ahora:\n" + "\n".join(f"- {t}" for t in _textos(suyos)) + f"\n{arranque()}\nIds que fallan:\n{ids}\n"
            "Escribe TÚ el arreglo con crear_herramienta tipo cambiar (PowerShell). Para aparatos puedes usar "
            "pnputil /restart-device \"ID\" con el id literal entre comillas, y pnputil /scan-devices. Nada más.")


def comprobar(espera=8):
    """(revivió, texto) después de correr la herramienta de Luna."""
    time.sleep(espera)
    probado = probar(("wifi", "bluetooth"))
    d = leer()
    if not d:
        return False, "La corrí, pero no pude comprobar si quedó bien."
    if not d["mal"]:
        return True, f"La corrí. Windows ya no reporta fallas.\n{probado}"
    return False, "\n".join(["La corrí y sigue fallando:"] + [f"- {t}" for t in _textos(d)] + [arranque()]).strip()
