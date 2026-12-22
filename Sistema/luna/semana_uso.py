"""Test de 1 semana de uso (2026-12-21).

Usuario: "al instalar luna debe hacer un test de 1 semana de uso para ver cómo el usuario usa el equipo; basado en eso
ya saca métricas de juegos, del sistema, etc. y lo puede volver a optimizar ... las preguntas y el testeo son para
saber cómo el usuario usa su PC y, basado en eso, que se descarguen las cosas que ocupa el usuario".

- iniciar(): al terminar el primer arranque. Guarda cfg["test_semana"] y programa una tarea (como administrador, para
  poder optimizar) que corre `python -m luna.semana_uso cerrar` al cumplirse la semana (o al entrar, si la PC estaba
  apagada ese día).
- registrar(): la vigía lo llama cada minuto mientras dura el test. Anota en sensores.db (tabla uso_semana) los
  minutos de cada programa AL FRENTE por día, hora y categoría (juegos, stream, oficina, creación, programación,
  general). Solo código, sin IA; nada sale de la PC. Sin actividad (>5 min sin teclado ni ratón) no cuenta.
- cerrar(): con la semana cumplida, abre la pantalla de Luna con las métricas (uso, juegos, sistema), propone instalar
  lo que de verdad usas, configurar juegos, red y componentes (lo decide Ollama con esos registros; al instalar solo se
  configuró Windows) y volver a optimizar Windows con ese uso. Solo se hace lo que dejes marcado.
"""
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import sensores

DIAS = 7
INACTIVO_S = 300
TAREA = "\\Luna\\Luna test de una semana"
CATEGORIAS = {"juegos": "Jugar", "stream": "Streams y grabar (OBS abierto)", "oficina": "Oficina y escuela",
              "creacion": "Editar fotos, video o música", "programacion": "Programar",
              "general": "Navegar, videos y música", "otro": "Otros programas"}
# Qué es cada programa (por el nombre de su .exe). Lo que no está aquí cuenta como "otro".
EXES = {
    "stream": {"obs64.exe", "obs32.exe", "streamlabs obs.exe", "streamlabs desktop.exe", "xsplit.core.exe",
               "twitchstudio.exe", "meld studio.exe"},
    "oficina": {"winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe", "olk.exe", "onenote.exe", "ms-teams.exe",
                "teams.exe", "zoom.exe", "acrobat.exe", "acrord32.exe", "soffice.bin", "swriter.exe", "scalc.exe",
                "notion.exe", "thunderbird.exe", "foxitpdfreader.exe", "wps.exe"},
    "creacion": {"photoshop.exe", "adobe premiere pro.exe", "afterfx.exe", "illustrator.exe", "lightroom.exe",
                 "resolve.exe", "blender.exe", "audacity.exe", "fl64.exe", "fl.exe", "ableton live 12 suite.exe",
                 "gimp-2.10.exe", "krita.exe", "capcut.exe", "vegas200.exe", "figma.exe", "reaper.exe",
                 "davinci resolve.exe", "clipchamp.exe", "inkscape.exe", "canva.exe"},
    "programacion": {"code.exe", "cursor.exe", "devenv.exe", "idea64.exe", "pycharm64.exe", "studio64.exe",
                     "windowsterminal.exe", "rider64.exe", "webstorm64.exe", "sublime_text.exe", "notepad++.exe",
                     "githubdesktop.exe", "unity.exe", "unrealeditor.exe", "godot.exe"},
    "general": {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "opera_gx.exe", "brave.exe", "vivaldi.exe",
                "spotify.exe", "vlc.exe", "netflix.exe", "discord.exe", "whatsapp.exe", "telegram.exe",
                "mpc-hc64.exe", "applemusic.exe", "music.ui.exe"},
}


# ---------------------------------------------------------------- estado del test
def estado(cfg):
    return (cfg or {}).get("test_semana") or {}


def activo(cfg):
    return estado(cfg).get("estado") == "midiendo"


def iniciar(cfg, usos, ahora=None, programar=True):
    """Empieza el test (o lo vuelve a empezar). Guarda en cfg; quien llama guarda el config."""
    from .herramientas.sistema import bitacora
    ahora = ahora or datetime.now()
    fin = ahora + timedelta(days=DIAS)
    cfg["test_semana"] = {"estado": "midiendo", "inicio": ahora.isoformat(timespec="seconds"),
                          "fin": fin.isoformat(timespec="seconds"), "usos_declarados": list(usos or [])}
    texto = "Test de una semana iniciado."
    if programar:
        try:
            texto += " " + programar_tarea(fin)
        except Exception as ex:  # noqa: BLE001 - sin tarea, la vigía lo recuerda (tick) y `luna semana cerrar` sirve
            texto += f" No pude programar la tarea ({ex}); al cumplirse la semana corre: luna semana cerrar"
    bitacora("test_semana", "aplicado", {"fin": cfg["test_semana"]["fin"]}, None, texto, origen="primer arranque")
    return texto


def programar_tarea(fin):
    """Tarea de Windows: una vez al cumplirse la semana + al entrar (si la PC estaba apagada). Como administrador."""
    from . import rutas
    from .herramientas.sistema import como_admin, ps
    from .primer_arranque import es_admin
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.is_file() else Path(sys.executable)
    script = ("$ErrorActionPreference = 'Stop'\n"
              f"$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '-m luna.semana_uso cerrar' "
              f"-WorkingDirectory '{rutas.BASE / 'Sistema'}'\n"
              f"$t1 = New-ScheduledTaskTrigger -Once -At '{fin:%Y-%m-%dT%H:%M:%S}'\n"
              "$t2 = New-ScheduledTaskTrigger -AtLogOn -User \"$env:USERDOMAIN\\$env:USERNAME\"\n"
              "$p = New-ScheduledTaskPrincipal -UserId \"$env:USERDOMAIN\\$env:USERNAME\" -LogonType Interactive "
              "-RunLevel Highest\n"
              "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries "
              "-DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 14)\n"
              "Register-ScheduledTask -TaskPath '\\Luna\\' -TaskName 'Luna test de una semana' -Action $a "
              "-Trigger $t1,$t2 -Principal $p -Settings $s -Force | Out-Null\n'Tarea del test programada.'")
    return (ps if es_admin() else como_admin)(script)[0].strip()


def borrar_tarea():
    subprocess.run(["schtasks", "/delete", "/tn", TAREA, "/f"], capture_output=True, creationflags=0x08000000)


# ---------------------------------------------------------------- lo que anota la vigía
def _db(cfg):
    con = sqlite3.connect(sensores.carpeta(cfg) / "sensores.db")
    con.execute("CREATE TABLE IF NOT EXISTS uso_semana (dia TEXT, hora INTEGER, categoria TEXT, exe TEXT, "
                "minutos REAL DEFAULT 0, PRIMARY KEY (dia, hora, categoria, exe))")
    return con


def categoria(cfg, nombre, exe="", pid=None):
    nombre = (nombre or "").lower()
    try:
        from .vigia import es_juego
        if es_juego(cfg, nombre, exe, pid):
            return "juegos"
    except Exception:  # noqa: BLE001 - sin config de la vigía se sigue con la tabla
        pass
    return next((c for c, exes in EXES.items() if nombre in exes), "otro")


def _al_frente():
    """(nombre, exe, pid) del programa al frente, o None."""
    import psutil
    from .uso import _pid_al_frente
    pid = _pid_al_frente()
    if not pid:
        return None
    try:
        p = psutil.Process(pid)
        return p.name(), p.exe(), pid
    except psutil.Error:
        return None


def _inactivo_s():
    try:
        from .vigia import segundos_sin_actividad
        return segundos_sin_actividad()
    except Exception:  # noqa: BLE001
        return 0


def registrar(cfg, minutos=1.0, stream=None, ahora=None, frente=None, inactivo=None):
    """Suma `minutos` al programa al frente (y a OBS si está abierto). No hace nada si el test no está activo."""
    if not activo(cfg):
        return False
    inactivo = _inactivo_s() if inactivo is None else inactivo
    juega = False
    filas = []
    frente = _al_frente() if frente is None else frente
    if frente:
        nombre, exe, pid = frente
        cat = categoria(cfg, nombre, exe, pid)
        juega = cat == "juegos"
        if inactivo < INACTIVO_S or juega:  # jugando con mando no hay teclado ni ratón
            filas.append((cat, nombre.lower()))
    if stream:
        filas.append(("stream", str(stream).lower()))
    if not filas:
        return False
    ahora = ahora or datetime.now()
    minutos = max(0.0, min(float(minutos), 5.0))  # tras una suspensión no se suman horas de golpe
    with _db(cfg) as con:
        for cat, exe in dict.fromkeys(filas):
            con.execute("INSERT INTO uso_semana VALUES (?,?,?,?,?) ON CONFLICT(dia, hora, categoria, exe) DO UPDATE "
                        "SET minutos = minutos + excluded.minutos", (f"{ahora:%Y-%m-%d}", ahora.hour, cat, exe, minutos))
    return True


def tick(cfg, stream=None, minutos=1.0, log=print):
    """Desde la vigía cada minuto. Si la semana ya pasó y la tarea no lo cerró, lanza el cierre (una vez)."""
    if not activo(cfg):
        return
    registrar(cfg, minutos, stream)
    if datetime.now() >= datetime.fromisoformat(estado(cfg)["fin"]) and not estado(cfg).get("cierre_lanzado"):
        from . import nucleo
        datos = nucleo.cargar_config()
        datos.setdefault("test_semana", {})["cierre_lanzado"] = datetime.now().isoformat(timespec="seconds")
        nucleo.guardar_config(datos)
        cfg["test_semana"] = datos["test_semana"]
        pyw = Path(sys.executable).with_name("pythonw.exe")
        subprocess.Popen([str(pyw if pyw.is_file() else sys.executable), "-m", "luna.semana_uso", "cerrar"],
                         cwd=str(Path(__file__).resolve().parents[1]), creationflags=0x08000000)
        log("Test de una semana: se cumplió la semana, abro el resultado.")


# ---------------------------------------------------------------- métricas
def metricas(cfg, desde=None, hasta=None):
    """Todo lo medido en la semana: minutos por categoría y por programa, horas del día, juegos y sistema."""
    st = estado(cfg)
    desde = desde or st.get("inicio") or (datetime.now() - timedelta(days=DIAS)).isoformat()
    hasta = hasta or datetime.now().isoformat()
    d0, d1 = desde[:10], hasta[:10]
    with _db(cfg) as con:
        filas = con.execute("SELECT dia, hora, categoria, exe, minutos FROM uso_semana WHERE dia >= ? AND dia <= ?",
                            (d0, d1)).fetchall()
    por_cat, por_exe, por_hora, dias = {}, {}, [0.0] * 24, set()
    for dia, hora, cat, exe, m in filas:
        por_cat[cat] = por_cat.get(cat, 0) + m
        por_exe[(cat, exe)] = por_exe.get((cat, exe), 0) + m
        if cat != "stream":  # OBS abierto se cuenta aparte del programa al frente
            por_hora[hora] += m
        dias.add(dia)
    activo_min = sum(m for c, m in por_cat.items() if c != "stream")
    juegos = sorted(((e, m) for (c, e), m in por_exe.items() if c == "juegos"), key=lambda x: -x[1])
    programas = sorted(((e, c, m) for (c, e), m in por_exe.items() if c != "stream"), key=lambda x: -x[2])
    sistema, por_juego = None, {}
    try:
        from . import vigia
        sistema = vigia.estadisticas(cfg, desde)
        with vigia._db(cfg) as con:
            for j, n, gt, gtm, cpu, cput in con.execute(
                    "SELECT juego, COUNT(*), AVG(gpu_temp_c), MAX(gpu_temp_c), AVG(cpu_pct), MAX(cpu_temp_c) "
                    "FROM muestras WHERE fecha >= ? AND juego IS NOT NULL GROUP BY juego", (desde,)):
                por_juego[j.lower()] = {"muestras": n, "gpu_temp_prom": gt and round(gt), "gpu_temp_max": gtm,
                                        "cpu_prom": cpu and round(cpu), "cpu_temp_max": cput}
    except Exception:  # noqa: BLE001 - sin muestras de la vigía igual hay métricas de uso
        pass
    try:
        from . import registro
        continuo = registro.resumen(cfg, desde)
    except (sqlite3.Error, OSError):
        continuo = ""
    pico = max(range(24), key=lambda h: por_hora[h]) if activo_min else None
    return {"desde": desde, "hasta": hasta, "dias_con_uso": len(dias), "activo_min": round(activo_min),
            "por_categoria": {c: round(m) for c, m in sorted(por_cat.items(), key=lambda x: -x[1])},
            "juegos": [{"exe": e, "min": round(m), **por_juego.get(e, {})} for e, m in juegos[:10]],
            "programas": [{"exe": e, "categoria": c, "min": round(m)} for e, c, m in programas[:15]],
            "hora_pico": pico, "sistema": sistema, "registro": continuo}


def usos_medidos(m, minimo_min=60, minimo_pct=0.05):
    """Los usos (claves de primer_arranque.USOS) que la semana confirma con minutos de verdad."""
    total = max(1, m["activo_min"])
    usos = [c for c, minutos in m["por_categoria"].items()
            if c in ("juegos", "stream", "oficina", "creacion", "programacion", "general")
            and minutos >= minimo_min and (c == "stream" or minutos >= total * minimo_pct)]
    orden = ("juegos", "stream", "oficina", "creacion", "programacion", "general")
    return [u for u in orden if u in usos]


def _h(minutos):
    return f"{minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"{minutos} min"


def texto_metricas(m, declarados=()):
    lineas = [f"Uso activo: {_h(m['activo_min'])} en {m['dias_con_uso']} día(s)"
              + (f"; la hora en que más usas la PC: {m['hora_pico']}:00" if m["hora_pico"] is not None else "") + "."]
    if m["por_categoria"]:
        lineas.append("Por tipo: " + ", ".join(f"{CATEGORIAS.get(c, c)} {_h(v)}" for c, v in m["por_categoria"].items()
                                               if v) + ".")
    if m["juegos"]:
        lineas.append("Juegos: " + "; ".join(
            f"{j['exe']} {_h(j['min'])}" + (f" (GPU prom {j['gpu_temp_prom']} °C, máx {j['gpu_temp_max']} °C)"
                                            if j.get("gpu_temp_max") else "") for j in m["juegos"][:5]) + ".")
    if m["programas"]:
        lineas.append("Lo que más usaste: " + ", ".join(f"{p['exe']} {_h(p['min'])}" for p in m["programas"][:6]) + ".")
    s = m.get("sistema")
    if s:
        lineas.append(f"Sistema: CPU uso máx {s['cpu_max']} %, RAM prom {s['ram_prom']} % (máx {s['ram_max']} %), "
                      f"GPU máx {s['gpu_temp_max']} °C" + (f", CPU máx {s['cpu_temp_max']} °C" if s.get("cpu_temp_max")
                                                          else "") + ".")
    if m.get("registro"):
        lineas.append(m["registro"])
    medidos = usos_medidos(m)
    if declarados:
        nuevos = [u for u in medidos if u not in declarados]
        sin_uso = [u for u in declarados if u not in medidos]
        if nuevos:
            lineas.append("Usas la PC también para: " + ", ".join(CATEGORIAS[u].lower() for u in nuevos) + ".")
        if sin_uso:
            lineas.append("Marcaste pero casi no usaste: " + ", ".join(CATEGORIAS[u].lower() for u in sin_uso) + ".")
    return "\n".join(lineas)


# ---------------------------------------------------------------- el cierre: pantalla, preguntas y aplicar
PASOS = [("medir", "Leyendo tu semana de uso", 10), ("apps", "Descargando lo que usas", 300),
         ("componentes", "Configurando tus juegos, tu red y tus componentes", 90),
         ("optimizar", "Optimizando según tu uso real", 600)]
MIN_DATOS = 120  # con menos de 2 h de uso medido no se cambia nada: se repite la semana


def plan(cfg, m, equipo):
    """(usos_finales, apps_nuevas[(nombre, f)]) según lo medido. Las apps nuevas son las que pide el uso REAL y no
    pedía el que marcaste al instalar (p. ej. OBS si la semana muestra que haces streams)."""
    from . import primer_arranque
    declarados = estado(cfg).get("usos_declarados") or (cfg.get("uso_equipo") or {}).get("usos") or []
    medidos = usos_medidos(m)
    usos = medidos or list(declarados)
    antes = {n for n, _ in primer_arranque.apps_para({**equipo, "usos": declarados})} if equipo else set()
    apps = [(n, f) for n, f in primer_arranque.apps_para({**equipo, "usos": usos}) if n not in antes] if equipo else []
    return usos, apps


def _equipo():
    from . import primer_arranque
    try:
        return json.loads(primer_arranque.ESTADO.read_text(encoding="utf-8")).get("equipo") or {}
    except (OSError, ValueError):
        from . import equipo
        return equipo.leer()


def cerrar(cfg, forzar=False, esperar_juego=True):
    """Al cumplirse la semana. Devuelve el texto del resultado."""
    from . import nucleo, primer_arranque
    from .herramientas.sistema import CARPETA, bitacora
    st = estado(cfg)
    if not activo(cfg):
        borrar_tarea()
        return "No hay un test de una semana en curso."
    if not forzar and datetime.now() < datetime.fromisoformat(st["fin"]):
        return f"El test de una semana termina el {st['fin'][:16].replace('T', ' ')}."
    if esperar_juego:  # no interrumpir una partida ni un directo: se espera (hasta 12 h)
        from . import vigia
        for _ in range(144):
            if not (vigia.detectar_juego(cfg) or vigia.detectar_stream(cfg)):
                break
            time.sleep(300)
    av = primer_arranque.Avance(PASOS)
    av.aviso = "Terminó tu semana de prueba: Luna revisa cómo usas tu PC"
    av.escribir()
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
    except (AttributeError, OSError):
        pass
    primer_arranque._abrir_pantalla()
    for _ in range(40):  # la pantalla tarda unos segundos en abrir
        if av.pantalla_viva():
            break
        time.sleep(0.5)
    av.empezar(0, PASOS[0][1])
    m = metricas(cfg)
    declarados = st.get("usos_declarados") or []
    reporte = texto_metricas(m, declarados)
    eq = _equipo()
    resultado = {"metricas": m, "fecha": datetime.now().isoformat(timespec="seconds")}
    if m["activo_min"] < MIN_DATOS:
        # Casi sin uso: otra semana (la PC pudo estar apagada). No se cambia nada.
        iniciar(cfg, declarados)
        nucleo.guardar_config(cfg)
        texto = (f"Solo medí {_h(m['activo_min'])} de uso en la semana: es poco para decidir. Luna mide otra "
                 "semana y no cambié nada.")
        av.terminar(True, [], reporte + "\n\n" + texto, mensaje=texto, titulo="Tu semana con Luna")
        return texto
    usos, apps = plan(cfg, m, eq)
    grupos, componentes, nota = [], [], ""
    av(0.3, "Ollama decide tus juegos, tu red y tus componentes con lo que midió")
    try:
        from . import equipo as eq_mod, metricas as decisor
        primer_arranque.requiere_ollama(cfg)
        componentes = decisor.de_la_semana(cfg, usos, (eq_mod.resumen(eq) if eq.get("ram_gb") else "") + "\nSu semana: " + ((m.get("registro") or "") + "\n" + reporte.replace(m.get("registro") or "\0", ""))[:1300])
    except Exception as ex:  # noqa: BLE001 - sin Ollama igual se ofrece lo demás
        nota = f"\n\nOllama no pudo decidir tus componentes ({type(ex).__name__}: {str(ex)[:120]}). Pídeselo a Luna: «configura mi PC según mis métricas»."
    if apps:
        grupos.append({"clave": "apps", "titulo": "Descargar lo que usas",
                       "items": [{"texto": n, "marcado": True} for n, _ in apps]})
    if componentes:
        grupos.append({"clave": "componentes", "titulo": "Configurar juegos, red y componentes",
                       "items": [{"texto": t, "marcado": True} for _, t in componentes]})
    grupos.append({"clave": "optimizar", "titulo": "Optimizar otra vez",
                   "items": [{"texto": "Volver a optimizar Windows con tu uso real ("
                                       + primer_arranque.texto_usos(usos) + "); se puede deshacer con «deshaz»",
                              "marcado": True}]})
    r = primer_arranque.preguntar(av, {
        "titulo": "Tu semana con Luna", "texto": reporte + nota + "\n\nSolo se hace lo que dejes marcado.",
        "grupos": grupos,
        "botones": [{"id": "nada", "texto": "No cambiar nada"},
                    {"id": "aplicar", "texto": "Hacer lo marcado", "principal": True, "requiere_marca": True}],
    }, defecto={"boton": "nada", "elegidos": {}}, espera_sin_pantalla=60)
    elegidos = (r.get("elegidos") or {}) if r.get("boton") == "aplicar" else {}
    hechos, fallos = [], []
    av.empezar(1, PASOS[1][1])
    elegidas = [apps[i] for i in elegidos.get("apps", []) if 0 <= i < len(apps)]
    for k, (nombre, f) in enumerate(elegidas):
        av(k / len(elegidas), f"Descargando {nombre}")
        try:
            hechos.append(f"{nombre}: {f(cfg, lambda fr, t=None, k=k: av((k + fr) / len(elegidas), t))}")
        except Exception as ex:  # noqa: BLE001
            hechos.append(f"{nombre}: falló ({ex})")
            fallos.append(nombre)
    av.empezar(2, PASOS[2][1])
    from . import herramientas
    for i in elegidos.get("componentes", []):
        if 0 <= i < len(componentes):
            accion, por_que = componentes[i]
            try:
                hechos.append(str(herramientas.ejecutar(cfg, {}, accion, origen="test de una semana")))
            except Exception as ex:  # noqa: BLE001 - uno que falla no detiene a los demás
                hechos.append(f"{por_que.split(':')[0]}: falló ({ex})")
                fallos.append(por_que.split(":")[0])
    av.empezar(3, PASOS[3][1])
    if 0 in elegidos.get("optimizar", []):
        try:
            hechos.append(primer_arranque._optimizar(cfg, av, {**eq, "usos": usos}))
        except Exception as ex:  # noqa: BLE001
            hechos.append(f"Optimizar: falló ({ex})")
            fallos.append("Optimizar según tu uso")
    cfg["uso_equipo"] = {"usos": usos, "fecha": f"{datetime.now():%Y-%m-%d}", "fuente": "test de una semana",
                         "declarados": declarados}
    cfg["test_semana"] = {**st, "estado": "terminado", "terminado": resultado["fecha"],
                          "usos_medidos": usos_medidos(m)}
    nucleo.guardar_config(cfg)
    borrar_tarea()
    resultado.update(usos=usos, hechos=hechos)
    texto = reporte + "\n\n" + ("\n".join(hechos) if hechos else "No cambié nada (no marcaste nada).")
    (CARPETA / "test_semana.txt").write_text(texto, encoding="utf-8")
    (CARPETA / "test_semana.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1, default=str),
                                              encoding="utf-8")
    bitacora("test_semana", "aplicado" if not fallos else "falló", {"usos": usos, "fallos": fallos}, None,
             texto[:900], origen="test de una semana")
    av.terminar(not fallos, fallos, texto, titulo="Tu semana con Luna",
                mensaje="Luna ya sabe cómo usas tu PC y la ajustó a eso. Escribe «luna semana» para ver tus métricas.")
    return texto


def ver(cfg):
    """`luna semana`: cómo va el test, o el resultado."""
    st = estado(cfg)
    if not st:
        return "No hay test de una semana. Empieza uno con: luna semana iniciar"
    m = metricas(cfg)
    if activo(cfg):
        fin = datetime.fromisoformat(st["fin"])
        falta = max(0, (fin - datetime.now()).total_seconds())
        cab = (f"Test de una semana en curso: faltan {falta // 86400:.0f} día(s) y {falta % 86400 // 3600:.0f} h "
               f"(termina el {st['fin'][:16].replace('T', ' ')}).")
    else:
        cab = f"Test de una semana terminado el {str(st.get('terminado', ''))[:16].replace('T', ' ')}."
    return cab + "\n" + texto_metricas(m, st.get("usos_declarados") or [])


def main(argv):
    from . import nucleo
    cfg = nucleo.cargar_config()
    if argv[:1] == ["cerrar"]:
        print(cerrar(cfg, forzar="--ya" in argv))
    elif argv[:1] == ["comprobar"]:
        from . import registro
        print(registro.comprobar(cfg))
    elif argv[:1] == ["iniciar"]:
        usos = (cfg.get("uso_equipo") or {}).get("usos") or []
        from . import equipo, registro
        texto = registro.planear(cfg, equipo.resumen(equipo.leer()), usos) + "\n" + iniciar(cfg, usos)
        nucleo.guardar_config(cfg)
        print(texto)
    else:
        print(ver(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
