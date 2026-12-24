"""El motor de Luna: de Ollama solo se usa lo que sirve en ESTA PC (2026-12-21, usuario: "solo usar las cosas que nos
sirven de ollama y conectarlo a norbanner para hacer un solo sistema").

Ollama trae motores para todas las tarjetas (CUDA 12 y 13, AMD, Vulkan) y su propia ventana. Luna mide la tarjeta, deja
el motor que le toca y APARTA los demás en Respaldos (no borra nada: restaurar() los regresa). Los modelos no se tocan.
Una actualización de Ollama los vuelve a traer: estado() lo dice y se recorta otra vez."""
import json
import os
import shutil
import socket
import subprocess
from datetime import datetime
from pathlib import Path

from . import rutas

MOTORES = ("cuda_v12", "cuda_v13", "rocm", "vulkan", "mlx")  # inicio del nombre de cada carpeta de lib\ollama


def _guardado():
    return rutas.RESPALDOS / "motor-ollama"


def _carpeta_para(ruta):
    """Una carpeta solo se mueve al instante dentro de su disco: si Ollama está en otro (lo normal: Ollama en C: y Luna
    en D:), se guarda en los datos de Luna de ese disco (2026-12-23)."""
    otra = Path(os.environ.get("LOCALAPPDATA", "")) / "Luna" / "motor-ollama"
    fuera = ruta.is_dir() and ruta.drive.casefold() != _guardado().drive.casefold()
    return otra if fuera and otra.drive.casefold() == ruta.drive.casefold() else _guardado()


def _registro():
    return _guardado() / "apartado.json"


def _leer_registro():
    try:
        return json.loads(_registro().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _escribir_registro(lista):
    _registro().parent.mkdir(parents=True, exist_ok=True)
    _registro().write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")


def _tarjetas():
    """[(driver, compute_cap)] de nvidia-smi; [] si no hay NVIDIA o no contesta."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=driver_version,compute_cap", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=15, creationflags=0x08000000 if os.name == "nt" else 0)
        return [tuple(float(x.strip().split(".")[0]) if i == 0 else float(x) for i, x in enumerate(f.split(",")))
                for f in r.stdout.splitlines() if f.strip()] if r.returncode == 0 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def motor_de(tarjetas):
    """El motor que le toca a esta PC, o None si no es seguro decidirlo (entonces no se aparta nada)."""
    if not tarjetas:
        return None  # sin NVIDIA puede necesitar AMD o Vulkan: se deja todo
    # CUDA 13 pide driver 580+ y ya no trae las tarjetas anteriores a Turing (compute 7.5).
    nuevas = [driver >= 580 and compute >= 7.5 for driver, compute in tarjetas]
    return "cuda_v13" if all(nuevas) else "cuda_v12" if not any(nuevas) else None


def _lib(cfg):
    from . import apps_luna
    exe = apps_luna.ollama_exe(cfg)
    return exe.parent / "lib" / "ollama" if exe else None


def _acceso():
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Ollama.lnk"


def _mb(ruta):
    return sum(f.stat().st_size for f in ([ruta] if ruta.is_file() else ruta.rglob("*")) if f.is_file()) / 2**20


def sobra(cfg):
    """(motor que se queda, [rutas que se pueden apartar])."""
    from . import ollama_vida
    lib = _lib(cfg)
    queda = motor_de(_tarjetas()) if lib and lib.is_dir() else None
    fuera = []
    if queda and (lib / queda).is_dir():  # si falta el motor bueno, los otros no se tocan
        fuera = [d for d in sorted(lib.iterdir()) if d.is_dir() and d.name.startswith(MOTORES) and d.name != queda]
    if ollama_vida.al_pedir(cfg) and _acceso().is_file():  # Luna ya lo enciende cuando le hablas
        fuera.append(_acceso())
    return queda, fuera


def _prendido(cfg):
    from urllib.parse import urlparse
    u = urlparse(cfg.get("ollama_url") or "http://localhost:11434")
    try:
        with socket.create_connection(("127.0.0.1" if u.hostname == "localhost" else u.hostname, u.port or 11434), 0.3):
            return True
    except OSError:
        return False


def linea(cfg):
    """Una línea para el panel de Moon: rápida, sin despertar al modelo."""
    from . import equipo_ia, nucleo
    c = equipo_ia.ajustes(cfg)
    if not _prendido(cfg):
        return f"Motor de Luna: descansando ({c.get('modelo')}); despierta cuando le hablas."
    try:
        cargados = nucleo._ollama(cfg, "/api/ps", timeout=2).get("models", [])
    except (OSError, ValueError):
        cargados = []
    if not cargados:
        return f"Motor de Luna: listo, sin modelo cargado ({c.get('modelo')})."
    return "Motor de Luna: " + ", ".join(
        f"{m['name']} cargado ({m.get('size_vram', 0) / 2**30:.1f} GB en la tarjeta)" for m in cargados) + "."


def estado(cfg):
    queda, fuera = sobra(cfg)
    lineas = [linea(cfg), f"Motor para esta tarjeta: {queda or 'no lo pude decidir, dejo todos'}."]
    lineas.append("De más: " + ", ".join(f"{r.name} ({_mb(r):.0f} MB)" for r in fuera) + "." if fuera
                  else "No hay partes de más.")
    if apartado := [a for a in _leer_registro() if Path(a["guardado"]).exists()]:
        lineas.append("Apartado en Respaldos: " + ", ".join(Path(a["origen"]).name for a in apartado) + ".")
    return "\n".join(lineas)


def _mover(origen, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(origen, destino)  # mismo disco: al instante y todo o nada
    except OSError:
        if origen.is_dir():  # otro disco o en uso: una carpeta a medias dejaría roto el motor
            raise
        shutil.move(origen, destino)


def recortar(cfg, confirmar):
    """(texto, bien). Aparta lo que no sirve en esta PC, con tu s/N."""
    from .herramientas.sistema import bitacora
    queda, fuera = sobra(cfg)
    if not fuera:
        return "No hay nada que recortar.\n" + estado(cfg), True
    print(f"\nPlan: dejar de Ollama solo lo que sirve en esta PC (motor {queda or 'actual'}, modelos sin tocar).")
    for i, r in enumerate(fuera, 1):
        que = "no abrir la ventana de Ollama con Windows" if r == _acceso() else "motor de otra tarjeta"
        print(f"\n[{i}/{len(fuera)}] {que}: {r} ({_mb(r):.0f} MB)")
    print(f"\n  Se mueve a {_carpeta_para(fuera[0])}, no se borra.\n  Cómo revertir: luna motor restaurar")
    if not confirmar():
        return "Cancelado: no moví nada.", True
    fecha = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    registro, hechos, fallas = _leer_registro(), [], []
    for r in fuera:
        destino = _carpeta_para(r) / fecha / r.name
        try:
            _mover(r, destino)
        except OSError as e:
            fallas.append(f"{r.name}: {e.strerror or e}")
            continue
        registro.append({"origen": str(r), "guardado": str(destino)})
        _escribir_registro(registro)  # tras cada uno: si se corta la luz, se sabe dónde quedó
        hechos.append(r.name)
    texto = (f"Aparté {', '.join(hechos)}." if hechos else "No aparté nada.") + (
        " No pude con " + "; ".join(fallas) + " (puede estar en uso)." if fallas else "")
    bitacora("motor", "falló" if fallas else "aplicado", {"apartado": hechos, "queda": queda}, None, texto, "Luna")
    return texto, not fallas


def restaurar(cfg, confirmar):
    """(texto, bien). Regresa lo apartado; si Ollama ya trajo otra copia, esa se queda."""
    from .herramientas.sistema import bitacora
    registro = _leer_registro()
    # El último primero: es el que corresponde a la versión más reciente.
    posibles = [a for a in reversed(registro) if Path(a["guardado"]).exists() and not Path(a["origen"]).exists()]
    vistos, lista = set(), []
    for a in posibles:
        if a["origen"] not in vistos:
            vistos.add(a["origen"])
            lista.append(a)
    if not lista:
        return "No hay nada que regresar.", True
    print("\nPlan: regresar a Ollama lo que aparté.")
    for i, a in enumerate(lista, 1):
        print(f"\n[{i}/{len(lista)}] {a['origen']}")
    if not confirmar():
        return "Cancelado: no moví nada.", True
    hechos, fallas = [], []
    for a in lista:
        try:
            _mover(Path(a["guardado"]), Path(a["origen"]))
        except OSError as e:
            fallas.append(f"{Path(a['origen']).name}: {e.strerror or e}")
            continue
        registro.remove(a)
        _escribir_registro(registro)
        hechos.append(Path(a["origen"]).name)
    texto = (f"Regresé {', '.join(hechos)}." if hechos else "No regresé nada.") + (
        " No pude con " + "; ".join(fallas) + "." if fallas else "")
    bitacora("motor", "falló" if fallas else "aplicado", {"regresado": hechos}, None, texto, "Luna")
    return texto, not fallas
