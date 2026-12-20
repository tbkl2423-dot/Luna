"""`luna fabricantes`: la IA se conecta a lo que exponen las apps/drivers de los fabricantes (2026-12-09).

Usuario: "MSI y otros componentes tienen sus aplicaciones; ocupo que la IA se pueda conectar a esas apps para
generar un mejor rendimiento y configuración del sistema". (`luna hardware` es otra cosa: plan de sensores/perfiles.)

Lo que de verdad se puede (revisado en ESTA PC: MSI B550M PRO-VDH WIFI, Ryzen 7 5800X, RTX 4060 Ti):
- NVIDIA: nvidia-smi (viene con el driver) LEE límites de potencia, relojes, PCIe, Resizable BAR y por qué baja el
  reloj. ESCRIBE el límite de potencia (100-200 W, admin) — solo si lo medido dice que sirve.
- MSI BIOS por WMI (root\\WMI MSI_BiosSetting): LEE ajustes del BIOS (admin). Escribir NO: un BIOS mal puesto
  puede dejar la PC sin arrancar; eso lo hace el usuario en el BIOS con la recomendación.
- MSI Center (AI Engine, User Scenario, Mystic Light): sin API pública (todo va por su servicio interno): solo se
  DETECTA. Su AI Engine cambia perfiles solo y su aviso salió junto a bajones de FPS: choca con el modo juego.
- Windows: RAM (configurada vs. nominal = XMP).
- Realtek Audio / Maono Link: audio; nada de rendimiento.
El código junta los datos y saca hallazgos con reglas claras (sin el 9B: es medición, no opinión).
"""
import json
import subprocess
from pathlib import Path

import psutil

from . import nucleo, sensores

MSI = Path(r"C:\Program Files (x86)\MSI\MSI Center")
PEDIDO = r"\b(fabricantes|revisa\w*\s+mis\s+(apps|componentes)|conecta\w*\s+(a\s+)?(las\s+)?apps)\b"


def _ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60,
                       creationflags=sensores.SIN_VENTANA)
    return r.stdout.strip()


def _smi(campos):
    r = subprocess.run(["nvidia-smi", f"--query-gpu={campos}", "--format=csv,noheader,nounits"],
                       capture_output=True, text=True, timeout=15, creationflags=sensores.SIN_VENTANA)
    return [x.strip() for x in r.stdout.splitlines()[0].split(",")] if r.stdout.strip() else []


def nvidia():
    v = _smi("name,driver_version,power.limit,power.default_limit,power.min_limit,power.max_limit,"
             "clocks.max.graphics,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,"
             "pcie.link.width.max")
    if not v:
        return None
    bar = _ps("nvidia-smi -q -d MEMORY | Select-String -Pattern 'BAR1' -Context 0,1 | "
              "ForEach-Object { $_.Context.PostContext }")
    bar_mb = int("".join(ch for ch in bar if ch.isdigit()) or 0)
    return {"nombre": v[0], "driver": v[1], "potencia_w": float(v[2]), "potencia_fabrica_w": float(v[3]),
            "potencia_min_w": float(v[4]), "potencia_max_w": float(v[5]), "reloj_max_mhz": int(float(v[6])),
            "pcie_gen_ahora": int(v[7]), "pcie_gen_max": int(v[8]), "pcie_ancho": int(v[9]),
            "pcie_ancho_max": int(v[10]), "resizable_bar": bar_mb > 256, "bar1_mb": bar_mb}


def ram():
    datos = json.loads(_ps("Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,"
                           "ConfiguredClockSpeed,PartNumber | ConvertTo-Json") or "[]")
    datos = datos if isinstance(datos, list) else [datos]
    return [{"gb": round(d["Capacity"] / 2**30), "nominal": d["Speed"], "configurada": d["ConfiguredClockSpeed"],
             "modelo": (d["PartNumber"] or "").strip()} for d in datos]


def msi_center():
    if not MSI.exists():
        return None
    procesos = {p.info["name"] for p in psutil.process_iter(["name"])}
    modulos = sorted(d.name for d in MSI.iterdir() if d.is_dir() and d.name not in ("Lib", "Log", "Data", "Support"))
    return {"modulos": modulos, "ai_engine": "AI Engine" in modulos,
            "corriendo": sorted(p for p in procesos if p.startswith(("MSI.", "Mystic", "LEDKeeper", "AI Engine",
                                                                     "Nahimic", "DCv2")))}


def ultima_partida(cfg):
    """Lo medido jugando (partida.py): uso de GPU, potencia; PCIe/límites si la partida los trae."""
    c = sensores.carpeta(cfg) / "partidas"
    hechas = sorted(c.glob("*_ia.json"), key=lambda f: f.stat().st_mtime) if c.exists() else []
    return json.loads(hechas[-1].read_text(encoding="utf-8")) if hechas else None


def hallazgos(inv):
    """Reglas claras sobre los datos medidos."""
    h = []
    for m in inv["ram"]:
        if m["configurada"] and m["nominal"] and m["configurada"] < m["nominal"]:
            h.append({"donde": "BIOS (MSI)", "tipo": "cambiar", "que": f"La RAM va a {m['configurada']} y es de "
                      f"{m['nominal']} MT/s: activa A-XMP en el BIOS (gran diferencia en Ryzen)."})
    g = inv["nvidia"]
    if g and not g["resizable_bar"]:
        h.append({"donde": "BIOS (MSI)", "tipo": "cambiar", "que": "Resizable BAR apagado: actívalo en el BIOS "
                  "(Above 4G Decoding + Re-Size BAR)."})
    p = inv.get("partida") or {}
    gpu = (p.get("gpu_uso_pct") or {}).get("prom")
    w = (p.get("gpu_w") or {}).get("max")
    if g and w and w < 0.9 * g["potencia_w"]:
        h.append({"donde": "NVIDIA", "tipo": "no hace falta", "que": f"Jugando, la tarjeta usó máx. {w:.0f} W de "
                  f"{g['potencia_w']:.0f} W: subir el límite de potencia (hasta {g['potencia_max_w']:.0f} W) NO "
                  "daría más FPS."})
    if gpu is not None and gpu < 75:
        h.append({"donde": "Juego/CPU", "tipo": "dato", "que": f"La tarjeta iba al {gpu:.0f} % en promedio: el "
                  "límite está en el procesador o en el tope de FPS, no en la tarjeta. Bajar gráficos casi no sube "
                  "FPS; ayuda quitarle carga al procesador (programas de fondo, modo juego)."})
    m = inv["msi"]
    if m and m["ai_engine"]:
        h.append({"donde": "MSI Center", "tipo": "cambiar", "que": "AI Engine de MSI Center cambia perfiles por su "
                  "cuenta y su aviso salió junto a bajones de FPS: apágalo en MSI Center (AI Engine -> Off) para "
                  "que solo mande el modo juego de MiSistema."})
    return h


def inventario(cfg=None):
    cfg = cfg or nucleo.cargar_config()
    inv = {"placa": _ps("$b=Get-CimInstance Win32_BaseBoard; \"$($b.Manufacturer) $($b.Product)\""),
           "bios": _ps("(Get-CimInstance Win32_BIOS).SMBIOSBIOSVersion"),
           "cpu": _ps("(Get-CimInstance Win32_Processor | Select -First 1).Name"),
           "ram": ram(), "nvidia": nvidia(), "msi": msi_center(), "partida": ultima_partida(cfg),
           "conectores": {"NVIDIA (nvidia-smi)": "lee todo; cambia el límite de potencia (admin)",
                          "MSI BIOS (WMI)": "lee el BIOS (admin); no escribe (riesgo de no arrancar)",
                          "MSI Center": "sin API pública: solo se detecta",
                          "Realtek / Maono": "audio: nada de rendimiento"}}
    inv["hallazgos"] = hallazgos(inv)
    return inv


def texto(inv):
    g, m = inv["nvidia"], inv["msi"]
    lineas = [f"Placa: {inv['placa']} (BIOS {inv['bios']}) | CPU: {inv['cpu']}",
              "RAM: " + ", ".join(f"{r['gb']} GB a {r['configurada']}/{r['nominal']} MT/s" for r in inv["ram"])]
    if g:
        lineas.append(f"GPU: {g['nombre']} driver {g['driver']} | potencia {g['potencia_w']:.0f} W "
                      f"(rango {g['potencia_min_w']:.0f}-{g['potencia_max_w']:.0f}) | PCIe Gen {g['pcie_gen_ahora']}"
                      f"/{g['pcie_gen_max']} x{g['pcie_ancho']} | Resizable BAR {'sí' if g['resizable_bar'] else 'NO'}")
    if m:
        lineas.append("MSI Center: " + ", ".join(m["modulos"]) + "\n  corriendo: " + ", ".join(m["corriendo"]))
    lineas.append("Conectores: " + "; ".join(f"{k}: {v}" for k, v in inv["conectores"].items()))
    lineas.append("Hallazgos:" if inv["hallazgos"] else "Hallazgos: nada que cambiar.")
    lineas += [f"  [{x['donde']}] ({x['tipo']}) {x['que']}" for x in inv["hallazgos"]]
    return "\n".join(lineas)
