"""`luna prioridad juegos`: la IA busca los juegos instalados y le dice a Windows que los arranque en prioridad ALTA.

2026-12-09. El modo juego no puede subirle la prioridad a Fortnite: el antitrampas (EAC) protege el proceso y
Windows niega el cambio (psutil AccessDenied). Lo que sí funciona sin tocar el juego ni el antitrampas: Windows
mismo lo arranca en alta con Image File Execution Options\\<exe>\\PerfOptions\\CpuPriorityClass = 3.
Usuario: "que la IA le diga a Windows que los juegos instalados tienen esa prioridad" + "la IA debe buscar los juegos".

- buscar(): bibliotecas de Steam (libraryfolders.vdf), Epic, Xbox, Riot, GOG, EA, Ubisoft y \\Games de cada disco,
  más los de vigia.exes_juego. Por juego, su exe principal: *-Win64-Shipping.exe (Unreal) o el .exe más grande que
  no sea launcher/antitrampas/instalador.
- aplicar(): admin (1 UAC), guarda qué había antes, bitácora. quitar() lo deshace (borra solo PerfOptions).
"""
import os
import re
import string
from pathlib import Path

from . import nucleo

IFEO = r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
NO_ES_JUEGO = re.compile(r"crash|redist|setup|unins|vc_?redist|dxsetup|prereq|easyanticheat|battleye|launcher|"
                         r"helper|report|webhelper|cefprocess|update|install|eac_|_eac|bootstrapper|benchmark", re.I)
CARPETAS = [r"Program Files\Epic Games", "Epic Games", "XboxGames", "Riot Games", "GOG Games", "EA Games",
            r"Program Files\EA Games", r"Program Files (x86)\Ubisoft\Ubisoft Game Launcher\games", "Games",
            r"SteamLibrary\steamapps\common", r"Program Files (x86)\Steam\steamapps\common",
            r"Program Files\Steam\steamapps\common"]


def _bibliotecas_steam():
    vdf = Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    if not vdf.exists():
        return []
    rutas = re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace"))
    return [Path(r.replace("\\\\", "\\")) / "steamapps" / "common" for r in rutas]


def raices():
    discos = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    r = [Path(d) / c for d in discos for c in CARPETAS] + _bibliotecas_steam()
    r.append(Path.home() / "Epic Games")
    vistas, unicas = set(), []
    for x in r:
        k = str(x).lower()
        if k not in vistas and x.is_dir():
            vistas.add(k)
            unicas.append(x)
    return unicas


def exe_principal(carpeta):
    exes = []
    for raiz, dirs, archivos in os.walk(carpeta):
        if raiz.count(os.sep) - str(carpeta).count(os.sep) > 5:
            dirs[:] = []
            continue
        for a in archivos:
            if a.lower().endswith(".exe") and not NO_ES_JUEGO.search(a):
                p = Path(raiz) / a
                try:
                    exes.append((p, p.stat().st_size))
                except OSError:
                    pass
    unreal = [e for e in exes if e[0].name.lower().endswith("-win64-shipping.exe")]
    if unreal:
        return max(unreal, key=lambda e: e[1])[0]
    grandes = [e for e in exes if e[1] > 5 * 2**20]
    return max(grandes, key=lambda e: e[1])[0] if grandes else None


def buscar(cfg=None):
    cfg = cfg or nucleo.cargar_config()
    juegos = {}
    for raiz in raices():
        for d in sorted(p for p in raiz.iterdir() if p.is_dir()):
            if d.name.lower().startswith(("steamworks", "directx", "epic online services", "launcher")):
                continue
            exe = exe_principal(d)
            if exe:
                juegos[exe.name.lower()] = {"juego": d.name, "exe": exe.name, "ruta": str(exe)}
    for n in cfg["vigia"].get("exes_juego", []):  # los que la IA ya conocía (Roblox, Minecraft...)
        juegos.setdefault(n.lower(), {"juego": Path(n).stem, "exe": n, "ruta": None})
    return sorted(juegos.values(), key=lambda j: j["juego"].lower())


def aplicar(juegos, cfg=None):
    from .herramientas.sistema import bitacora, como_admin, datos_ps
    exes = [j["exe"] for j in juegos]
    texto, antes = como_admin(datos_ps({"ifeo": IFEO, "exes": exes}) + r"""
$antes = @{}
foreach ($e in $datos.exes) {
  $k = Join-Path $datos.ifeo "$e\PerfOptions"
  $antes[$e] = if (Test-Path $k) { (Get-ItemProperty $k -ErrorAction SilentlyContinue).CpuPriorityClass } else { $null }
  New-Item -Path $k -Force | Out-Null
  New-ItemProperty -Path $k -Name CpuPriorityClass -Value 3 -PropertyType DWord -Force | Out-Null
  "$e -> prioridad alta"
}
$antes | ConvertTo-Json | Out-File -FilePath $SalidaJson -Encoding utf8
""")
    bitacora("prioridad_juegos", "aplicado", {"exes": exes, "CpuPriorityClass": 3}, antes, texto, origen="prioridad")
    return texto


def quitar(exes):
    from .herramientas.sistema import bitacora, como_admin, datos_ps
    texto, _ = como_admin(datos_ps({"ifeo": IFEO, "exes": exes}) + r"""
foreach ($e in $datos.exes) {
  $k = Join-Path $datos.ifeo "$e\PerfOptions"
  if (Test-Path $k) { Remove-Item $k -Recurse -Force; "$e -> prioridad normal" }
}
""")
    bitacora("prioridad_juegos", "deshecho", {"exes": exes}, None, texto, origen="prioridad")
    return texto


def correr(confirmar=None, avisar=print):
    juegos = buscar()
    if not juegos:
        return "No encontré juegos instalados."
    avisar("Juegos que encontré (Windows los arrancará en prioridad ALTA):")
    for j in juegos:
        avisar(f"  - {j['juego']}: {j['exe']}" + (f"   ({j['ruta']})" if j["ruta"] else "   (conocido por nombre)"))
    avisar("Cómo: Image File Execution Options -> PerfOptions -> CpuPriorityClass=3. No toca los juegos ni el "
           "antitrampas; se deshace con: ia quita prioridad juegos.")
    if confirmar and not confirmar("¿Lo aplico? (pide permiso de administrador) (s/N): "):
        return "Cancelado: no cambié nada."
    return aplicar(juegos) + "\nListo: surte efecto la próxima vez que abras cada juego."
