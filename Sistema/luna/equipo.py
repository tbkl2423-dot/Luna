"""Qué equipo es (2026-12-16, usuario: "si es laptop no descarga cosas de PC de escritorio y viceversa").

Lo usa el primer arranque de Luna para decidir qué descargar, qué drivers buscar, qué perfil de optimización usar y
cómo diseñar Norbanner. Solo lee (WMI, psutil, nvidia-smi): no cambia nada.
"""
import json
import shutil
import subprocess

import psutil

# Tipos de chasis de WMI (Win32_SystemEnclosure.ChassisTypes) que son portátiles
CHASIS_LAPTOP = {8, 9, 10, 11, 12, 14, 18, 21, 30, 31, 32}
MARCAS_RGB = ("msi", "micro-star", "asus", "gigabyte", "asrock")


def _wmi():
    script = (
        "$cs = Get-CimInstance Win32_ComputerSystem; $bb = Get-CimInstance Win32_BaseBoard;"
        "$en = Get-CimInstance Win32_SystemEnclosure; $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1;"
        "$gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object { @{nombre=$_.Name; driver=$_.DriverVersion;"
        " fecha=\"$($_.DriverDate)\"; pnp=$_.PNPDeviceID} });"
        "@{fabricante=$cs.Manufacturer; modelo=$cs.Model; placa=\"$($bb.Manufacturer) $($bb.Product)\";"
        " chasis=@($en.ChassisTypes); cpu=$cpu.Name; cpu_fab=$cpu.Manufacturer; nucleos=$cpu.NumberOfCores; gpus=$gpu}"
        " | ConvertTo-Json -Depth 4")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60, creationflags=0x08000000)
    return json.loads(r.stdout or "{}")


def _vram_nvidia_mb():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        r = subprocess.run([smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True,
                           text=True, timeout=20, creationflags=0x08000000)
        return int(r.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def tipo(chasis, bateria):
    """'laptop' o 'escritorio'. La batería manda; si no hay, el chasis."""
    if bateria:
        return "laptop"
    return "laptop" if set(chasis or []) & CHASIS_LAPTOP else "escritorio"


VEN_PCI = {"VEN_10DE": "nvidia", "VEN_1002": "amd", "VEN_1022": "amd", "VEN_8086": "intel"}


def vendedor(nombre, pnp=""):
    """Por el nombre o, si Windows aún no tiene su driver ("Adaptador de pantalla básico de Microsoft"), por el
    fabricante PCI del dispositivo (2026-12-20: en una PC recién instalada no se reconocía la NVIDIA)."""
    n = (nombre or "").lower()
    por_nombre = ("nvidia" if "nvidia" in n else "amd" if ("amd" in n or "radeon" in n) else "intel" if "intel" in n
                  else "")
    return por_nombre or next((v for k, v in VEN_PCI.items() if k in (pnp or "").upper()), "")


def leer(wmi=None, bateria=None, vram_mb=None):
    """Ficha del equipo (dict). Los parámetros son para pruebas."""
    w = wmi if wmi is not None else _wmi()
    bat = bateria if bateria is not None else psutil.sensors_battery()
    todas = [g for g in (w.get("gpus") or []) if g.get("nombre")]
    gpus = [g for g in todas if "basic" not in g["nombre"].lower() and "básico" not in g["nombre"].lower()]
    vendedores = sorted({vendedor(g["nombre"], g.get("pnp", "")) for g in todas} - {""})
    sin_driver_video = [vendedor("", g.get("pnp", "")) or g["nombre"] for g in todas if g not in gpus]
    vram = vram_mb if vram_mb is not None else (_vram_nvidia_mb() if "nvidia" in vendedores else None)
    t = tipo(w.get("chasis"), bat)
    placa = (w.get("placa") or "").lower()
    fab = (w.get("fabricante") or "").strip()
    return {
        "tipo": t,
        "fabricante": fab, "modelo": (w.get("modelo") or "").strip(), "placa": (w.get("placa") or "").strip(),
        "cpu": (w.get("cpu") or "").strip(), "nucleos": w.get("nucleos"),
        "ram_gb": round(psutil.virtual_memory().total / 2 ** 30),
        "gpus": gpus, "gpu_vendedores": vendedores, "vram_mb": vram, "sin_driver_video": sin_driver_video,
        "cpu_vendedor": vendedor(f"{w.get('cpu_fab') or ''} {w.get('cpu') or ''}".replace("GenuineIntel", "intel")
                                 .replace("AuthenticAMD", "amd")),
        # Dedicada = NVIDIA o AMD Radeon (no la integrada de Intel/AMD): decide HAGS y los ajustes de GPU.
        "gpu_dedicada": any(vendedor(g["nombre"], g.get("pnp", "")) == "nvidia" or "radeon rx" in g["nombre"].lower()
                            for g in todas),
        # RGB por la placa: solo escritorios con placa de marca gamer (OpenRGB habla con ellas)
        "rgb_probable": t == "escritorio" and any(m in placa for m in MARCAS_RGB),
        "bateria": bool(bat),
    }


def resumen(e):
    g = ", ".join(x["nombre"] for x in e["gpus"]) or "sin tarjeta de video dedicada"
    vram = f" ({e['vram_mb'] // 1024} GB)" if e.get("vram_mb") else ""
    return (f"{'Laptop' if e['tipo'] == 'laptop' else 'PC de escritorio'} {e['fabricante']} {e['modelo']}".strip()
            + f" · {e['cpu']} · {e['ram_gb']} GB de RAM · {g}{vram}")


