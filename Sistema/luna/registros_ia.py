"""Todos los datos y registros de Luna, para que los lea ella misma, el modelo de Ollama (2026-12-21, usuario: "es la IA
que debe tener todos los datos y registros"). Todo se queda en la PC."""
import re
from pathlib import Path

MAX = 2600


def _cambios(cfg, buscar):
    from .herramientas.sistema import leer_bitacora
    filas = [f"{e['fecha']} {e['estado']} {e['herramienta']} ({e['origen']}): {str(e.get('resultado') or '')}"
             for e in leer_bitacora(10 ** 9)]
    return _filtrar(filas, buscar)


def _filtrar(filas, buscar):
    palabras = [p[:5] for p in re.findall(r"\w{4,}", (buscar or "").lower())]
    con = [f for f in filas if any(p in f.lower() for p in palabras)] if palabras else []
    return "\n".join(con or filas)  # sin tope: lo largo se lee completo por partes (lectura.py)


def _historial(cfg, _):
    from . import vigia
    return "\n".join(filter(None, [vigia.historial_texto(cfg, horas=24), vigia.resumen_muestras(cfg, dias=7)]))


def _vigia(cfg, buscar):
    ruta = Path(cfg["sensores"]["carpeta"]) / "vigia.log"
    return _filtrar(ruta.read_text(encoding="utf-8", errors="replace").splitlines(), buscar)


MIO = re.compile(r"\bgpu\b|vram|tarjeta (de video|gr[aá]fica)|ollama|llama-server|lively|fondo animado|nvidia", re.I)


def sin_lo_mio(reporte):
    """Quita los renglones de GPU de AHORA: mientras Luna piensa miden a Luna, no a la PC."""
    return "\n".join(x for x in reporte.splitlines() if not MIO.search(x))


def _consumo(cfg, _):
    from . import sensores, vigia
    # 2026-12-21: dijo «va lenta por la GPU al 95 %» y era ella misma pensando.
    historial = vigia.historial_texto(cfg, horas=24)
    return ("El uso de GPU de este momento no se incluye: lo causas tú al pensar. Si CPU, RAM y el historial se ven "
            "normales, di que ahora no ves una causa y pregunta cuándo se pone lenta.\n"
            + (f"Historial 24 h:\n{historial}\n\n" if historial else "") + "Ahora:\n" + sin_lo_mio(sensores.reporte_consumo(cfg)))


def _salud(cfg, _):
    from . import salud
    return salud.diagnostico(cfg)


def _anomalias(cfg, _):
    from . import centinela
    return "\n".join(f"{k}: {v}" for k, v in centinela.cargar_estado(cfg).items())


def _memoria(cfg, buscar):
    from . import memoria
    try:
        return memoria.contexto(buscar or "usuario y su PC", cfg)
    finally:
        memoria.cerrar(cfg)


def _personal(cfg, _):
    from . import asistente as a
    return "\n".join([a.listar_pendientes(cfg), "Hábitos:\n" + a.ver_habitos(cfg), a.listar_recordatorios(cfg)])


def _chats(cfg, buscar):
    from . import chat_registros, historiales
    carpeta = chat_registros.carpeta_compartida()
    archivos = sorted(carpeta.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    lineas = [x.strip() for f in reversed(archivos)
              for x in historiales.depurar(f.read_text(encoding="utf-8", errors="replace")).splitlines() if x.strip()]
    return _filtrar(lineas, buscar)


# Un solo sistema (2026-12-21): Luna también lee a Moon (Norbanner), su motor y los escáneres que ya existían.
def _moon(cfg, _):
    from . import panel_luna, prueba_entorno
    from .herramientas import norbanner
    r = prueba_entorno.revisar_norbanner(cfg)
    lineas = [norbanner.resumen().replace("Norbanner:", "Moon (antes Norbanner):", 1), panel_luna.estado(cfg)["texto"]]
    lineas.append("Fallas: " + ("; ".join(map(str, r["fallos"])) or "ninguna"))
    if r["mejoras"]:
        lineas.append("Notas: " + "; ".join(map(str, r["mejoras"])))
    return "\n".join(lineas)


def _motor(cfg, _):
    from . import motor
    return motor.estado(cfg)


def _perifericos(cfg, _):
    from . import perifericos
    return perifericos.texto(perifericos.detectar(cfg))


def _marcas(cfg, _):
    from . import fabricantes
    return fabricantes.texto(fabricantes.inventario(cfg))


def _red(cfg, _):
    from datetime import datetime

    from . import red_router
    u, r = red_router.ultima(cfg), red_router.resumen_reciente(cfg)
    lineas = []
    if u:
        lineas.append(f"Última medición {datetime.fromtimestamp(u['t']):%Y-%m-%d %H:%M} por {u.get('tipo')}: "
                      f"router {u['lan'].get('ms')} ms, pérdida {u['lan'].get('perdida_pct')} %; internet "
                      f"{u['wan'].get('ms')} ms, variación {u['wan'].get('jitter_ms')} ms, pérdida {u['wan'].get('perdida_pct')} %")
    if r:
        lineas.append(f"Últimos {r['minutos']} min ({r['muestras']} muestras): {r['ms']} ms, variación {r['jitter_ms']} ms, "
                      f"pico {r['pico_ms']} ms, pérdida {r['perdida_pct']} %")
    return "\n".join(lineas)


def _uso(cfg, _):
    from . import semana_uso, uso
    juntos = {}  # Roblox y Java cambian de carpeta en cada versión: es el mismo programa
    for p in uso.registrado(cfg):
        j = juntos.setdefault(p["nombre"].lower(), {"nombre": p["nombre"], "foco_min": 0, "ultima": "", "exe": p.get("exe", "")})
        j["foco_min"] += p.get("foco_min", 0)
        j["ultima"] = max(j["ultima"], p["ultima"])
    filas = sorted((p for p in juntos.values() if p["foco_min"] >= 1), key=lambda p: -p["foco_min"])
    juegos, otros = [], []
    for p in filas:
        (juegos if semana_uso.categoria(cfg, p["nombre"], p["exe"]) == "juegos" else otros).append(
            f"{p['nombre']}: {p['foco_min'] / 60:.1f} h al frente, última vez {p['ultima'][:10]}")
    return "JUEGOS:\n" + ("\n".join(juegos) or "ninguno") + "\nPROGRAMAS (no son juegos):\n" + ("\n".join(otros) or "ninguno")


def _aplicaciones(cfg, _):
    """Las aplicaciones que Luna maneja: instalada, corriendo y con qué área de pedir_sistema se usa."""
    import psutil

    from . import apps_luna, luces, rutas, ventiladores
    from .herramientas import fondo, norbanner
    corriendo = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    lista = (("Moon (Norbanner)", norbanner.EXE, "norbanner.exe", "barra, escritorios y widgets; área escritorio"),
             ("Ollama", apps_luna.ollama_exe(cfg), "ollama.exe", "eres tú; áreas motor_recortar y motor_restaurar"),
             ("OpenRGB", luces.OPENRGB, "openrgb.exe", "luces LED; área escritorio"),
             ("FanControl", ventiladores.EXE, "fancontrol.exe", "ventiladores; área optimizar"),
             ("LibreHardwareMonitor", rutas.PROGRAMAS / "LibreHardwareMonitor" / "LibreHardwareMonitor.exe",
              "librehardwaremonitor.exe", "sensores; registro consumo"),
             ("Lively", "lively" if fondo.lively_instalado(cfg) else None, "lively.exe", "fondo de video; área escritorio"),
             ("OBS", apps_luna.obs_exe(), "obs64.exe", "directos y grabaciones; área obs"),
             ("ffmpeg", rutas.PROGRAMAS / "ffmpeg" / "ffmpeg.exe", None, "medir directos; área obs"))
    filas = []
    for nombre, exe, proceso, uso in lista:
        esta = bool(exe) and (exe == "lively" or Path(exe).is_file())
        como = "NO instalada" if not esta else "instalada" if not proceso else \
            "corriendo" if proceso in corriendo or (nombre == "Lively" and any("lively" in c for c in corriendo)) else "instalada, cerrada"
        filas.append(f"{nombre}: {como}. {uso}")
    return "\n".join(filas)


def _codigo_moon(cfg, buscar):
    from . import codigo_moon
    return codigo_moon.buscar(buscar or "")


def _sona(cfg, _):
    from . import sona_salud
    return sona_salud.informe()


def _ajustes_windows(cfg, _):
    """2026-12-29: «qué ajustes tienes puestos» lo contestaba de memoria y decía que los widgets estaban activados."""
    from . import metricas
    cat, puestos = cfg["windows"]["ajustes_juego"]["catalogo"], metricas.windows_puestos(cfg)
    corta = {k: re.split(r"[.:] ", v["descripcion"])[0][:110] for k, v in cat.items()}
    return ("Leído ahora mismo en Windows.\nPUESTOS:\n" + ("\n".join(f"- {k}: {corta[k]}" for k in puestos) or "ninguno")
            + "\nSIN PONER:\n" + ("\n".join(f"- {k}: {corta[k]}" for k in cat if k not in puestos) or "ninguno"))


REGISTROS = {
    "ajustes_windows": ("qué ajustes de Windows están puestos y cuáles no", _ajustes_windows),
    "codigo_moon": ("cómo está hecho Moon (Norbanner): código, parches, compilación; buscar = tema en español e inglés", _codigo_moon),
    "aplicaciones": ("apps que manejas: OBS, OpenRGB, FanControl, Lively, Moon", _aplicaciones),
    "moon": ("SOLO consultar cómo está la barra, el escritorio y los widgets", _moon),
    "sona": ("Sona, el motor de Música: métricas, fallos y qué arreglos funcionaron", _sona),
    "motor": ("tu motor Ollama: modelo cargado y partes de más", _motor),
    "perifericos": ("mouse, teclado, monitor, audio", _perifericos),
    "marcas": ("placa, BIOS, RAM, driver, MSI Center", _marcas),
    "red": ("ping, variación y pérdida", _red),
    "uso": ("horas de uso por programa y por juego", _uso),
    "consumo": ("CPU, GPU, RAM, temperaturas y procesos de ahora", _consumo),
    "historial": ("mediciones de 24 h y 7 días", _historial),
    "salud": ("errores de Windows, pantallazos, discos", _salud),
    "anomalias": ("lo que encontró el centinela", _anomalias),
    "vigia": ("log de la vigía", _vigia),
    "cambios": ("bitácora de cambios", _cambios),
    "memoria": ("lo que sabes del usuario", _memoria),
    "personal": ("pendientes, hábitos, recordatorios", _personal),
    "chats": ("conversaciones anteriores", _chats),
}


def leer(cfg, cual, buscar="", completo=False):
    """completo=True: sin cortar (el modelo lo lee por partes, lectura.py)."""
    if cual not in REGISTROS:
        return ("ERROR: ese registro no existe. Los tests y sus resultados se piden con pedir_sistema area=pruebas, y los directos o "
                "el canal con area=obs. Registros: " + ", ".join(REGISTROS) + ".")
    try:
        texto = (REGISTROS[cual][1](cfg, buscar) or "").strip()
    except Exception as e:  # noqa: BLE001 - un registro que falta no tumba la conversación
        return f"ERROR al leer {cual}: {type(e).__name__}: {str(e)[:200]}"
    if completo or len(texto) <= MAX:
        return texto or f"El registro {cual} está vacío."
    corto = texto[-(MAX - 60):] if cual in ("cambios", "vigia", "chats") else texto[:MAX - 60]  # esos van de viejo a nuevo
    return corto + f"\n(Cortado: faltan {len(texto) - MAX + 60} letras.)"


def anotar(cfg, args, confirmar):
    """Pendiente, hábito, recordatorio o recuerdo. Los recordatorios crean una tarea de Windows: piden s/N."""
    from . import asistente as a
    tipo, texto = args.get("tipo"), str(args.get("texto") or "").strip()
    dia, hora = args.get("dia") or None, args.get("hora") or None
    if not texto:
        return "ERROR: falta el texto."
    try:
        if tipo == "pendiente":
            r = a.apuntar_pendiente(cfg, texto)
        elif tipo == "hecho":
            r = a.completar_pendiente(cfg, int(re.sub(r"\D", "", texto) or 0))
        elif tipo == "habito":
            r = a.registrar_habito(cfg, texto, dia or "hoy")
        elif tipo == "recuerdo":
            from . import memoria
            memoria.recordar(texto, cfg)
            return f"Lo recordaré: {texto}"
        elif tipo == "recordatorio":
            cuando = a.resolver_momento(dia, hora)
            print(f"\nPlan: recordarte «{texto}» el {a.bonita(cuando)}\n\n[1/1] recordatorio: aviso de Windows a esa hora")
            print(f"  Argumentos: {texto} | {cuando:%Y-%m-%d %H:%M}")
            r = a.crear_recordatorio(cfg, texto, cuando) if confirmar() else "Cancelado: no se programó."
        else:
            return "ERROR: tipo desconocido."
        a.actualizar_widget(cfg)
        return r
    except (ValueError, RuntimeError) as e:
        return f"ERROR: {e}"
