"""¿Lo que dice Luna es real? (2026-12-21, usuario: "debe comprobar que los datos sean reales").

Mide lo mismo por OTRA vía (psutil y nvidia-smi, no el script que escribió el modelo) y lo compara. Una herramienta que
no coincide no se guarda y una respuesta que no coincide se corrige. Si no hay segunda vía para un dato, se dice."""
import re
import subprocess

import psutil

NUM = r"\d+(?:[.,]\d+)?"


def _numeros(texto):
    """Números del texto; entiende 1,234.5 y 1234,5."""
    n = []
    for x in re.findall(r"\d[\d.,]*", texto):
        x = x.rstrip(".,")
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", x):
            x = x.replace(",", "")
        try:
            n.append(float(x.replace(",", ".")))
        except ValueError:
            continue
    return n


def _aparece(gb, numeros, tol=0.03, margen=0.6):
    """¿Está ese tamaño en alguna unidad (bytes, MB, GB o TB; de 1000 o de 1024)?"""
    b = gb * 2**30
    formas = [b, b / 2**20, b / 1e6, b / 2**30, b / 1e9, b / 2**40, b / 1e12]
    holgura = [margen * 2**30, margen * 1024, margen * 1024, margen, margen, 0.006, 0.006]
    return any(abs(n - f) <= max(f * tol, h) for f, h in zip(formas, holgura) for n in numeros)


def _gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,memory.used,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10,
                           creationflags=0x08000000 if hasattr(subprocess, "STARTUPINFO") else 0)
        return [float(x) for x in r.stdout.splitlines()[0].split(",")]
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def _discos():
    d = {}
    for p in psutil.disk_partitions():
        if "fixed" in p.opts or not p.opts:
            try:
                u = psutil.disk_usage(p.mountpoint)
                d[p.mountpoint[0].upper()] = (u.free / 2**30, u.total / 2**30)
            except OSError:
                continue
    return d


def comprobar(texto, gpu=_gpu, discos=_discos, ram=psutil.virtual_memory):
    """(contradicciones, confirmados): dos listas de textos. Vacías si no habla de nada que se pueda medir aparte."""
    t, malas, buenas = texto.lower(), [], []

    def anotar(bien, que):
        (buenas if bien else malas).append(que)

    if re.search(r"libre|free|sizeremaining|disponible", t) and re.search(r"disco|disk|volum|unidad|drive|\b[a-z]:", t):
        reales = discos()
        for letra, (libre, total) in reales.items():
            renglones = [x for x in texto.splitlines() if re.search(rf"(?<![A-Za-z]){letra}(?![A-Za-z])", x)]
            if renglones:
                anotar(_aparece(libre, _numeros(" ".join(renglones))), f"{letra}: {libre:.1f} GB libres de {total:.1f}")
        if reales and not malas and not buenas and _numeros(texto):  # sin letras (p. ej. por modelo de disco)
            n = _numeros(texto)
            if not any(_aparece(libre, n) for libre, _ in reales.values()):
                anotar(False, "; ".join(f"{k}: {v[0]:.1f} GB libres de {v[1]:.1f}" for k, v in reales.items()))

    habla_vram = re.search(r"vram|memory\.used|memoria (de|del|de la) (video|gpu|tarjeta)", t)
    habla_temp = re.search(r"temperatur|°\s*c|\bgrados\b|temperature\.gpu", t) and re.search(
        r"gpu|tarjeta|gr[aá]fica|nvidia|rtx|gtx", t)
    g = gpu() if habla_vram or habla_temp else None
    if g and habla_temp:
        anotar(any(abs(n - g[0]) <= 8 for n in _numeros(texto)), f"GPU a {g[0]:.0f} °C")
    if g and habla_vram and re.search(r"us[aoó]|used|ocup", t):
        usada, total = g[1] / 1024, g[2] / 1024
        zona = re.sub(r"\*", "", " ".join(x for x in t.splitlines() if re.search(r"vram|memor|mib|mb|gb", x)))
        dicho = re.search(rf"(?:us[aoó]\w*|ocup\w*)[^\d.]{{0,30}}({NUM})\s*(mi?b|gi?b)", zona)
        bien = _aparece(usada, _numeros(texto), 0.12, 0.5)
        if dicho and usada < total * 0.97:
            v = float(dicho[1].replace(",", ".")) / (1024 if dicho[2].startswith("m") else 1)
            bien = bien and not (abs(v - total) < 0.1 < abs(v - usada))  # volteó usada y total
        anotar(bien, f"VRAM usada {g[1]:.0f} de {g[2]:.0f} MB")
    if re.search(r"\bram\b", t) and re.search(r"total|instalad", t):
        anotar(_aparece(ram().total / 2**30, _numeros(texto), 0.03, 0.7), f"RAM total {ram().total / 2**30:.1f} GB")
    return malas, buenas
