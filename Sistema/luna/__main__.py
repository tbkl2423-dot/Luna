"""Luna: DIAGNOSTICAR, OPTIMIZAR y DISEÑAR tu PC. Comandos (escribe `luna ayuda`):

DIAGNÓSTICO (solo lectura)
  luna test profundo              video, audio, LED, Norbanner, sensores, juego y música (solo lee)
  luna test escritorios           escritorios guardados y área de música (solo lee)
  luna test de juegos             sigue midiendo hasta que digas «para el test»; «sigues corriendo el test?»
  luna test de stream             directo, OBS y YouTube (solo lee); al terminar, «resultados del stream»
  luna test de musica             escritorio Música con video, audio y clics (solo lee)
  luna ya esta roblox puedes verlo   detecta el juego y mide; no optimiza
  luna diagnostica mi pc          eventos, pantallazos, minidumps, SMART, temperaturas, tareas, Ollama
  luna sensores                   temperaturas, uso de CPU/GPU/RAM/VRAM y procesos que más consumen
  luna informe                    informe del día (sensores, espacio, SMART, cambios)
  luna anomalias                  lo que encontró el centinela y su arreglo
  luna mejoras [activar|desactivar|ver|enviar]  reportes ANÓNIMOS y opcionales para mejorar Luna
  luna hardware                   plan de sensores y perfiles para este equipo
  luna fabricantes | luna perifericos | luna escanea-mouse
  luna driver-inf <ruta.inf>      aplica un paquete de controlador local y comprueba el dispositivo
  luna revisa mis drivers         drivers: escaneo + riesgo de actualizar (IA + verificador)
OPTIMIZACIÓN (pide confirmación)
  luna optimizar | luna inicio | luna procesos | luna limpiar-programas | luna limpiar-restos
  luna primer-arranque [deshacer]  lo que hace el instalador: escaneo, drivers, apps, optimizar, ordenar
  luna semana [iniciar|comprobar|cerrar --ya]  test de 1 semana: cómo usas la PC (juegos, sistema) y optimizar con eso
  luna perfil [nombre]            perfiles de Windows; también: perfil roblox|fortnite|minecraft <perfil>
  luna calibra fortnite para competitivo | luna prueba roblox resultado | luna mide fps
  luna configura obs              perfiles de stream y grabación (catálogo, respaldo, medición)
  luna obs medir | luna obs revertir
DISEÑO (pide confirmación)
  luna pon la barra de tareas transparente | luna agrega una tarjeta de temperatura al panel
  luna replicar-diseno <imagen o link> | luna panel auditar
INVESTIGAR (solo drivers, hardware o configuración)
  luna investiga <pregunta> | luna lee <archivo> [pregunta]
MEMORIA Y PROVEEDORES
  luna memoria buscar <tema> | luna memoria importar | luna recuerda <hecho> | luna olvida <texto>
  luna equipo | luna equipo usar <dominio> <proveedor> | luna equipo probar <proveedor> | luna modelos
HÁBITOS, PENDIENTES, RECORDATORIOS Y RESPALDO (código, sin IA)
  luna habito <nombre> [hoy|ayer|AAAA-MM-DD] | luna habitos
  luna pendiente <texto> | luna pendientes | luna hecho <n>
  luna recordatorio <día> <HH:MM> <texto> | luna recordatorio en <minutos> <texto>
  luna recordatorios | luna cancela-recordatorio <n>
  luna respaldo [carpeta]
  luna actualizar [revisar|deshacer]   pone la versión nueva de Luna y quita lo que ya no usa (también lo hace sola)
  luna bitacora [n] | luna automaticos [instalar|quitar|estado]
LUNA (el modelo de Ollama)
  luna <lo que quieras>           Ollama lo entiende, crea la herramienta que falte para esta PC y contesta
  luna chat <mensaje>             igual, sin que ninguna palabra se tome como comando
  luna herramientas [crear [n] | ver <nombre> | borrar <nombre> | deshacer]   las que Luna escribió para esta PC
  luna herramientas configurar     mide el equipo y decide su configuración (configuracion: la muestra)
  luna herramientas examen [n]     mide si decide bien con tus frases reales (no ejecuta nada)
  luna motor [recortar|restaurar]  qué usa de Ollama esta PC; recortar aparta lo que no sirve (se puede regresar)
"""
import os
import re
import subprocess
import sys

from . import nucleo


def _si(prompt):
    try:
        return input(prompt).strip().lstrip("﻿").lower() in ("s", "si", "sí")
    except EOFError:
        return False


def _letra(prompt):
    try:
        return input(prompt).strip().lstrip("﻿").lower()
    except EOFError:
        return ""


def elegir_modelo(cambiar=False):
    cfg = nucleo.cargar_config()
    roles = [n for n, a in cfg["agentes"].items() if isinstance(a, dict) and a.get("modelo")]
    print("Dominios y su modelo (principal / respaldo en CPU):")
    for i, n in enumerate(roles, 1):
        a = cfg["agentes"][n]
        print(f"  {i}. {n:13} {a['modelo']}" + (f" / {a['respaldo']}" if a.get("respaldo") else ""))
    instalados = nucleo.modelos_instalados(cfg)
    print("\nModelos instalados en Ollama:")
    for i, m in enumerate(instalados, 1):
        print(f"  {i}. {m}")
    if not cambiar:
        print("\nPara cambiar el modelo de un dominio: luna modelos cambiar")
        return
    try:
        rol = roles[int(input("\nNúmero del dominio a cambiar: ")) - 1]
        modelo = instalados[int(input("Número del modelo nuevo: ")) - 1]
        cual = input("¿Principal (p) o respaldo en CPU (r)? ").strip().lower()
    except (ValueError, IndexError, EOFError):
        sys.exit("Número no válido; no cambié nada.")
    cfg["agentes"][rol]["respaldo" if cual == "r" else "modelo"] = modelo
    nucleo.guardar_config(cfg)
    print(f"Listo: {rol} ahora usa {modelo}" + (" como respaldo." if cual == "r" else "."))


def equipo(args):
    """Una sola consola para Codex, Claude Code y Grok Build. Opcionales: si fallan, se usa el modelo local."""
    from . import dominios, proveedores_codigo

    cfg = nucleo.cargar_config()
    if not args:
        print("Proveedores: " + ", ".join(proveedores_codigo.PROVEEDORES) + " (ollama = solo local).")
        for d in dominios.DOMINIOS:
            a = cfg["agentes"][d]
            print(f"  {d:13} {a.get('proveedor', 'ollama'):7} | local: {a['modelo']}"
                  + (f", respaldo CPU: {a['respaldo']}" if a.get("respaldo") else ""))
        print("Lo externo propone con el MISMO formato y pasa por el catálogo, el verificador y tu s/N.")
        return
    accion = args[0]
    if accion == "usar" and len(args) == 3:
        dominio, proveedor = args[1], args[2]
        if dominio not in dominios.DOMINIOS:
            sys.exit(f"Dominio inválido. Opciones: {', '.join(dominios.DOMINIOS)}.")
        if proveedor not in proveedores_codigo.PROVEEDORES:
            sys.exit(f"Proveedor inválido. Opciones: {', '.join(proveedores_codigo.PROVEEDORES)}.")
        cfg["agentes"][dominio]["proveedor"] = proveedor
        nucleo.guardar_config(cfg)
        return print(f"{dominio}: {proveedor}" + ("" if proveedor == "ollama" else " (si falla, uso el modelo local)."))
    if accion == "probar" and len(args) == 2:
        proveedor = args[1]
        if proveedor not in proveedores_codigo.PROVEEDORES:
            sys.exit(f"Proveedor inválido. Opciones: {', '.join(proveedores_codigo.PROVEEDORES)}.")
        if proveedor == "ollama":
            modelo = cfg["agentes"]["optimizacion"]["modelo"]
            if modelo not in nucleo.modelos_instalados(cfg):
                sys.exit(f"{modelo} no está instalado en Ollama.")
            return print(f"Ollama disponible con {modelo}.")
        from .cadena import TextoExterno
        opciones = cfg.get("proveedores", {})
        r = proveedores_codigo.consultar({"proveedor": proveedor, "proveedores": opciones,
                                          "timeout_externo_s": opciones.get("timeout_s", 180)},
                                         "Prueba de conexión.", "Responde LISTO en el campo respuesta.", TextoExterno,
                                         rol="equipo")
        if r is None or r.respuesta.strip().upper().rstrip(".") != "LISTO":
            sys.exit(f"No se pudo verificar {proveedor}.")
        return print(f"{proveedor}: conexión verificada.")
    sys.exit("Uso: luna equipo | luna equipo usar <diagnostico|optimizacion|diseno> <ollama|codex|claude|grok> | "
             "luna equipo probar <proveedor>")


def investigar(args, cfg):
    """`luna investiga` y `luna lee`: solo si el tema es drivers, hardware o configuración (filtro en código)."""
    from . import dominios, extras
    if not args:
        sys.exit("Uso: luna investiga <pregunta o URL> | luna lee <archivo> [pregunta]")
    comando, *resto = args
    texto = " ".join(resto)
    if comando == "lee":
        if not resto:
            sys.exit("Uso: luna lee <archivo> [pregunta]")
        if not dominios.tema_tecnico(" ".join(resto)):
            return print(dominios.FUERA_DE_TEMA + " Si es un manual de hardware, dilo en la pregunta "
                          "(p. ej. «¿qué dice de la BIOS?»).")
        return print(extras.leer(resto[0], " ".join(resto[1:]), cfg))
    if not dominios.tema_tecnico(texto):
        return print(dominios.FUERA_DE_TEMA)
    url = resto[0] if resto and resto[0].startswith(("https://", "http://")) else None
    pregunta = " ".join(resto[1:] if url else resto) or "Resume la página."
    return print(extras.investigar(pregunta, cfg, url=url))


def asistente(comando, args, cfg):
    """Hábitos, pendientes y recordatorios: comandos fijos, el código hace todo (sin convertir frases con IA)."""
    from . import asistente as a
    texto = " ".join(args)
    try:
        if comando == "habito":
            if not args:
                return print("Uso: luna habito <nombre> [hoy|ayer|anteayer|AAAA-MM-DD]")
            dia = args[-1] if len(args) > 1 and re.fullmatch(r"hoy|ayer|anteayer|\d{4}-\d{2}-\d{2}", args[-1]) else "hoy"
            nombre = " ".join(args[:-1] if dia != "hoy" or args[-1] == "hoy" else args)
            r = a.registrar_habito(cfg, nombre, dia)
        elif comando == "habitos":
            r = a.ver_habitos(cfg, texto or None)
        elif comando == "pendiente":
            if not texto:
                return print("Uso: luna pendiente <texto>")
            r = a.apuntar_pendiente(cfg, texto)
        elif comando == "pendientes":
            r = a.listar_pendientes(cfg)
        elif comando == "hecho":
            r = a.completar_pendiente(cfg, int(texto.lstrip("#")))
        elif comando == "recordatorios":
            r = a.listar_recordatorios(cfg)
        elif comando == "cancela-recordatorio":
            r = a.cancelar_recordatorio(cfg, int(texto.lstrip("#")))
        else:  # recordatorio
            m = re.fullmatch(r"en\s+(\d+)\s*(m|min|minutos?|h|horas?)?\s+(.+)", texto, re.I)
            if m:
                minutos = int(m[1]) * (60 if (m[2] or "m").lower().startswith("h") else 1)
                cuando, que = a.resolver_momento(en_minutos=minutos), m[3]
            else:
                m = re.fullmatch(r"(hoy|mañana|manana|pasado mañana|lunes|martes|miércoles|miercoles|jueves|viernes|"
                                 r"sábado|sabado|domingo|\d{4}-\d{2}-\d{2})\s+(\d{1,2}:\d{2})\s+(.+)", texto, re.I)
                if not m:
                    return print("Uso: luna recordatorio <día> <HH:MM> <texto>  (día: hoy, mañana, lunes..domingo o "
                                 "AAAA-MM-DD; hora en 24 h)  |  luna recordatorio en <minutos> <texto>")
                cuando, que = a.resolver_momento(m[1], m[2]), m[3]
            print(f"Recordatorio: «{que}» el {a.bonita(cuando)}.")
            if not _si("¿Lo programo? (s/N): "):
                return print("Cancelado: no se programó.")
            r = a.crear_recordatorio(cfg, que, cuando)
        a.actualizar_widget(cfg)
        print(r)
    except ValueError as e:
        print(f"No pude: {e}")


def respaldo(args, cfg):
    from . import acciones
    carpetas = list(cfg["acciones"]["respaldo"]["carpetas"])
    if not args or args[0] not in carpetas:
        return print("Uso: luna respaldo <carpeta>. Carpetas: " + ", ".join(carpetas)
                     + f" (van a {cfg['acciones']['respaldo']['destino']}).")
    print(f"Voy a comprimir {cfg['acciones']['respaldo']['carpetas'][args[0]]} en un .zip.")
    if not _si("¿Respaldar? (s/N): "):
        return print("No respaldé nada.")
    print(acciones.respaldo(cfg, args[0]))


def obs_comando(args, cfg):
    from . import obs
    if args[:1] == ["medir"]:
        return print(obs.comparar_sesiones(cfg))
    if args[:1] == ["revertir"]:
        return print(obs.revertir(cfg, _si))
    from .cadena import preguntar_confirmacion
    respuesta, _ = obs.configurar(cfg, preguntar_confirmacion)
    print(respuesta)


def herramientas_ia(args, cfg):
    """Las herramientas que Luna (Ollama) escribió para ESTA PC."""
    from . import cerebro, taller
    sub, nombre = (args[0].casefold() if args else ""), " ".join(args[1:])
    if sub == "crear":
        try:
            with nucleo.turno_ollama():
                return print(cerebro.preparar_pc(cfg, max(1, min(12, int(nombre or 6)))))
        except (OSError, ValueError) as error:
            sys.exit(f"No pude crear herramientas: {error}")
    if sub in ("configurar", "configuracion", "configuración"):
        from . import equipo_ia
        if sub != "configurar":
            return print(equipo_ia.describir())
        try:
            with nucleo.turno_ollama():
                cerebro.pensar(cfg, [{"role": "user", "content": "hola"}], [], {"num_ctx": 4096, "num_predict": 1})
                return print(equipo_ia.configurar(cfg))
        except (OSError, ValueError) as error:
            sys.exit(f"No pude configurar el equipo: {error}")
    if sub == "examen":  # ¿decide bien con las frases reales del usuario? No ejecuta nada
        from . import aprender
        with nucleo.turno_ollama():
            bien, total, fallos = aprender.examen(cfg, con_lecciones=nombre != "sin",
                                                  semilla=int(nombre) if nombre.isdigit() else 7)
        print(f"Acerté {bien} de {total} ({100 * bien / max(1, total):.0f} %).")
        return print("\n".join(f"  ✗ {f[:80]}: esperaba {e}, eligió {d}" for f, e, d in fallos))
    if sub == "deshacer":
        return print(taller.deshacer())
    if sub == "borrar" and nombre:
        return print(taller.borrar(nombre))
    mias = taller.guardadas()
    if sub == "ver" and nombre:
        h = mias.get(taller.nombre_valido(nombre))
        return print(f"{h['descripcion']} ({h['tipo']}, {h['creada']})\n\n{h['codigo']}" if h else f"No tengo {nombre}.")
    if not mias:
        return print("Todavía no he creado herramientas en esta PC. Pídeme algo, o usa: luna herramientas crear")
    for h in mias.values():
        print(f"  {h['nombre']:32} {h['tipo']:8} {h['descripcion']}")
    for v in taller.vigias():
        print(f"  vigía: {v['herramienta']} cada {v['cada_min']} min, avisa si {v['condicion']} {v['valor']}: {v['mensaje']}")


def hablar(peticion, cfg):
    from .cadena import atender
    from .consola import formatear_respuesta
    try:
        r = atender(peticion, cfg)
    except KeyboardInterrupt:
        sys.exit("\nCancelado por ti.")
    formatear_respuesta(r["respuesta"])


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1].casefold() == "luna":  # "luna <acción>"; "ia <acción>" sigue siendo alias
        sys.argv.pop(1)
    if len(sys.argv) < 2 or sys.argv[1].casefold() in ("consola", "menu", "menú"):
        from . import consola
        if len(sys.argv) == 4 and sys.argv[2] == "--registro":
            return consola.consola(registro=sys.argv[3])
        return consola.consola()
    peticion = " ".join(sys.argv[1:])
    comando, *args = sys.argv[1:]
    comando = comando.casefold()
    if (sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty()
            and not os.environ.get("LUNA_REGISTRO_CHAT")):
        from . import consola
        codigo = consola.ejecutar_orden_terminal(sys.argv[1:], peticion)
        if codigo is not None:
            sys.exit(codigo)
    if comando in ("ayuda", "help", "-h", "--help"):
        return print(__doc__)
    if comando == "driver-inf":
        if len(args) != 1:
            return print('Uso: luna driver-inf "C:\\ruta\\controlador.inf"')
        if _letra("¿Aplicar este paquete de controlador con Windows? (s/N): ") not in ("s", "si", "sí"):
            return print("Instalación cancelada.")
        from . import drivers
        return print(drivers.instalar_inf(args[0]))
    cfg = nucleo.cargar_config()
    if comando == "panel-luna":  # Luna System: lo llama la página Luna del panel de Norbanner (luna.rs)
        from . import panel_luna
        return panel_luna.main(args, cfg)
    try:
        if comando in ("investiga", "lee"):
            return investigar(([comando] if comando == "lee" else ["investiga"]) + args, cfg)
        if comando in ("habito", "hábito", "habitos", "hábitos", "pendiente", "pendientes", "hecho", "recordatorio",
                       "recordatorios", "cancela-recordatorio"):
            return asistente(comando.replace("á", "a"), args, cfg)
        if comando == "respaldo":
            return respaldo(args, cfg)
        if comando == "obs" and args[:1] in (["medir"], ["revertir"], ["configura"], []):
            return obs_comando(args, cfg)
        if comando == "memoria":
            if args[:1] == ["importar"]:
                from . import memoria_compartida
                return print(memoria_compartida.importar(cfg))
            if args[:1] == ["buscar"] and len(args) > 1:
                from . import memoria
                with nucleo.turno_ollama():
                    return print(memoria.contexto(" ".join(args[1:]), cfg, con_fuentes=True)
                                 or "No encontré recuerdos para esa consulta.")
            sys.exit("Uso: luna memoria buscar <tema> | luna memoria importar")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Luna: {error}")

    from . import salud
    if salud.PEDIDO_DIAGNOSTICO.fullmatch(peticion.strip()):
        return print(salud.diagnostico(cfg))
    if perfil_roblox := re.fullmatch(r"(?:aplica\s+)?perfil\s+(?:de\s+)?roblox(?:\s+(?:para\s+)?(.+))?", peticion, re.I):
        from . import optimizar_roblox
        return print(optimizar_roblox.aplicar_perfil(perfil_roblox[1] or ""))
    if perfil_fortnite := re.fullmatch(r"(?:aplica\s+)?perfil\s+(?:de\s+)?fortnite(?:\s+(?:para\s+)?(.+))?", peticion, re.I):
        from . import optimizar_juego
        return print(optimizar_juego.aplicar_perfil(perfil_fortnite[1] or ""))
    if comando == "herramientas":
        return herramientas_ia(args, cfg)
    if comando == "motor" and args[:1] in ([], ["estado"], ["recortar"], ["restaurar"]):
        from . import motor
        if args[:1] in ([], ["estado"]):
            return print(motor.estado(cfg))
        texto, bien = getattr(motor, args[0])(cfg, lambda: _si("\n¿Lo hago? (s/N): "))
        return print(texto) if bien else sys.exit(texto)
    if comando == "chat" and args:
        return hablar(" ".join(args), cfg)
    if comando == "equipo":
        return equipo([a.casefold() for a in args])
    if comando == "modelos":  # solo lectura; `luna modelos cambiar` pregunta (2026-12-20: siempre preguntaba)
        return elegir_modelo(cambiar=args[:1] == ["cambiar"])
    if comando == "recuerda" and args:
        from .memoria import recordar
        return print("Guardado en", recordar(" ".join(args), cfg))
    if comando == "olvida" and args:
        from .memoria import cerrar, olvidar
        with nucleo.turno_ollama():
            try:
                return print(olvidar(" ".join(args), cfg))
            finally:
                cerrar(cfg)
    if comando == "perfil":
        from . import perfiles
        if not args:
            return print(perfiles.listar(cfg))
        from .cadena import preguntar_confirmacion
        return print(perfiles.aplicar(perfiles._normal(" ".join(args)), cfg, preguntar_confirmacion))
    if comando == "bitacora":
        from .herramientas.sistema import leer_bitacora
        for e in leer_bitacora(int(args[0]) if args and args[0].isdigit() else 20):
            print(f"{e['fecha']}  {e['estado']:9} {e['herramienta']:18} ({e['origen']})  {e['resultado'][:90]}")
            if e["antes"] is not None:
                print(f"{'':21}antes: {str(e['antes'])[:150]}")
        return
    if comando == "panel" and args[:1] == ["auditar"]:
        from .herramientas import diseno
        error = diseno.validar(diseno.actual(), cfg)
        return print(f"Hallazgo en la configuración del panel: {error}" if error else
                     "La configuración guardada del panel pasó la revisión de reglas y archivos.")
    if comando == "panel" and args[:1] in (["metricas"], ["métricas"]):
        from . import vigia
        return print(vigia.resumen_muestras(cfg, dias=7) or "Sin muestras de sensores en los últimos siete días.")
    if comando == "vigia":  # lo lanza la tarea al iniciar sesión (pythonw: sin ventana)
        from . import vigia
        return vigia.bucle()
    if comando == "observa-sesion" and len(args) == 1:
        from . import observador
        return observador.observar(etiqueta=args[0])
    if comando == "prueba-auto":  # lo lanza la vigía al detectar Fortnite con una prueba pendiente
        from . import prueba_fortnite
        return prueba_fortnite.correr_auto()
    if comando == "tecla-windows":  # lo lanza la vigía al detectar un juego (pythonw: sin ventana)
        from . import tecla_windows
        return tecla_windows.correr(cfg)
    if prueba_java := re.fullmatch(
            r"(?:prueba stream minecraft java|(?:inicia |corre )?(?:test(?:ea)?|prueba) (?:de )?minecraft(?: java)?)"
            r"(?: (?:con (?:el )?perfil )?(max-fps|competitivo|rendimiento|equilibrado|ultra))?[.!]?", peticion, re.I):
        from . import medir_stream_minecraft
        return medir_stream_minecraft.correr(perfil=prueba_java[1].lower() if prueba_java[1] else None)
    perfil_java = re.fullmatch(
        r"(?:(?:perfil|configura) minecraft(?: java)? (max-fps|competitivo|rendimiento|equilibrado|ultra)"
        r"|(?:carga|aplica|pon|activa) (?:el )?perfil (max-fps|competitivo|rendimiento|equilibrado|ultra)"
        r" (?:en|de|para) minecraft(?: java)?)[.!]?", peticion, re.I)
    if perfil_java:
        from . import optimizar_minecraft
        perfil = (perfil_java[1] or perfil_java[2]).lower()
        try:
            if optimizar_minecraft.comprobar_perfil(perfil)["perfil_guardado_correcto"]:
                return print(f"Minecraft Java ya tiene el perfil {perfil} guardado y verificado.")
            respaldo_mc = optimizar_minecraft.aplicar_perfil(perfil)
        except (OSError, RuntimeError) as error:
            return print(f"No se pudo cargar el perfil {perfil} de Minecraft Java. {error} "
                         f"Si el juego está abierto, ciérralo y repite `luna perfil minecraft {perfil}`.")
        return print(f"Perfil {perfil} aplicado. Respaldo: {respaldo_mc}" if respaldo_mc else
                     f"Minecraft Java ya tiene el perfil {perfil} verificado.")
    if re.search(r"\bminecraft\b", peticion, re.I) and re.match(
            r"(?:(?:carga|aplica|pon|activa) (?:el )?perfil |(?:perfil|configura) minecraft\b)", peticion, re.I):
        from . import optimizar_minecraft
        return print("Perfiles de Minecraft Java disponibles: " + ", ".join(optimizar_minecraft.PERFILES))
    from . import prueba_entorno, prueba_escritorios, prueba_musica, prueba_stream  # tests sin el 9B: solo leen
    texto_prueba = (prueba_entorno.atajo(peticion, cfg)  # entorno completo: video, audio, sensores
                    or prueba_escritorios.atajo(peticion, cfg)  # escritorios y área de música
                    or prueba_musica.atajo(peticion)  # escritorio Música con video y audio
                    or prueba_stream.atajo(peticion, cfg, avisar=lambda mensaje: print(mensaje, flush=True)))
    if texto_prueba:
        return print(texto_prueba)
    if youtube := re.fullmatch(r"verifica directo youtube ([A-Za-z0-9_-]{11})", peticion, re.I):
        from . import medir_stream_minecraft
        return print(medir_stream_minecraft.observar_youtube(youtube[1]))
    if peticion.lower() == "audita stream obs":
        import json
        from . import obs
        return print(json.dumps(obs.auditar_directo(), ensure_ascii=False, indent=2))
    if peticion.lower() == "comprueba stream minecraft java":
        import json
        from . import obs, optimizar_minecraft, partida
        ruta = partida.carpeta(cfg) / "minecraft-java-stream-estado.json"
        estado = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
        perfil = estado.get("perfil") or "max-fps"
        informe = {"minecraft": optimizar_minecraft.comprobar_perfil(perfil), "obs": obs.auditar_directo(),
                   "prueba": {k: estado[k] for k in ("estado", "segundos", "captura", "perfil") if k in estado}}
        return print(json.dumps(informe, ensure_ascii=False, indent=2))
    if comando == "informe":
        from . import informe
        return print(informe.generar(notificar="--notificar" in args))  # la tarea diaria pasa --notificar
    if comando == "sensores":
        from . import sensores
        m = sensores.leer(cfg.get("sensores"))
        print(f"GPU {m['gpu_temp_c']} °C, uso {m['gpu_uso_pct']} %, {m['gpu_watts']} W, VRAM {m['vram_mb']} MB | "
              f"CPU uso {m['cpu_pct']} %" + (f", {m['cpu_temp_c']} °C" if m["cpu_temp_c"] else " (temperatura no disponible sin drivers)")
              + f" | RAM {m['ram_pct']} %")
        por_ram, por_cpu = sensores.procesos()
        print("Más RAM: " + ", ".join(f"{p['nombre']} {p['ram_mb']} MB" for p in por_ram))
        print("Más CPU: " + ", ".join(f"{p['nombre']} {p['cpu_pct']} %" for p in por_cpu))
        por_gpu = sensores.procesos_gpu()
        if por_gpu:
            print("Más tarjeta de video: " + ", ".join(sensores._fila(p, "gpu_pct", " %") for p in por_gpu))
        return
    if comando == "hardware":
        from . import hardware
        from .cadena import preguntar_confirmacion
        with nucleo.turno_ollama():
            return print(hardware.generar(cfg, lambda: preguntar_confirmacion("¿Guardar este plan? (s/N): ")))
    if comando == "automaticos":
        from . import automaticos
        sub = args[0] if args else "estado"
        if sub == "instalar":
            print("Se crearán en el Programador de tareas (\\MiSistema\\): Vigia (al iniciar sesión), Informe (al iniciar "
                  "sesión y 9:00, uno por día)" + (" y SMART (pide admin una vez)" if cfg["sensores"].get("smart_diario") else "") + ".")
            if not _si("¿Instalar? (s/N): "):
                return print("No instalé nada.")
            return print(automaticos.instalar(cfg))
        return print(automaticos.quitar(cfg) if sub == "quitar" else automaticos.estado(cfg))
    if comando == "autoreparar":  # los errores de Luna que Ollama arregla: ver y aprobar | deshacer
        from . import autoreparar
        return print(autoreparar.deshacer() if args[:1] == ["deshacer"] else autoreparar.interactivo(cfg, _si))
    if comando == "actualizar" and args in ([], ["revisar"], ["deshacer"], ["--solo"]):
        from . import actualizar_luna
        return print(actualizar_luna.main(args, _si))
    if comando == "mejoras":
        from . import mejoras
        return mejoras.main(args)
    if comando == "semana":  # test de una semana de uso: ver | iniciar | cerrar [--ya]
        from . import semana_uso
        return semana_uso.main(args)
    if comando == "optimizar":
        from . import optimizar
        return print(optimizar.correr(cfg))
    if comando == "inicio":
        from . import inicio
        return print(inicio.correr(cfg))
    if comando == "procesos":
        from . import procesos
        return print(procesos.correr(cfg))
    if comando == "limpiar-programas":
        from . import limpieza
        return print(limpieza.limpiar_programas(cfg))
    if comando == "limpiar-restos":
        from . import limpieza
        return print(limpieza.limpiar_restos(cfg))
    if comando == "primer-arranque":  # lo corre el instalador; 'deshacer' regresa archivos e inicio
        from . import primer_arranque
        return primer_arranque.main(sys.argv[2:])

    from . import retirar_disco  # "luna retira el disco D:": directo, sin el 9B
    m = retirar_disco.PEDIDO.search(peticion) if comando != "retirar-disco" else None
    if comando == "retirar-disco" or m:
        letra = m.group(2) if m else (args[0][0] if args else "")
        destino = args[1] if comando == "retirar-disco" and len(args) > 1 else None
        return print(retirar_disco.correr(letra, destino) if letra else "¿Qué disco? Ej.: luna retira el disco D:")
    if re.search(r"\b(descarg|instal|baj)\w*\b.*\b(drivers?|controladores|apps?|programas?)\b.*\b(faltan|falten|"
                 r"perif[eé]ricos?|gadgets?|mouse|teclado)", peticion.lower()):
        from . import perifericos  # apps oficiales de periféricos
        return print(perifericos.instalar_faltantes(confirmar=_letra))
    if comando == "escanea-mouse" or re.search(r"\b(escane|mid|med)\w*\b.*\b(mouse|rat[oó]n)\b", peticion.lower()):
        if sys.platform != "win32":
            return print("El escáner del mouse requiere Windows.")
        from . import mouse_fabricante
        return print(mouse_fabricante.texto(mouse_fabricante.leer()))
    if re.search(r"\b(perif[eé]ricos?|gadgets?|mis aparatos)\b", peticion.lower()):
        from . import perifericos
        return print(perifericos.texto(perifericos.detectar()))
    from . import prueba_fortnite  # "luna prueba fortnite equilibrado": la IA hace toda la prueba
    if prueba_fortnite.PEDIDO_REGISTRO.search(peticion):
        return print(prueba_fortnite.preparar_registro())
    if pedido_juego := prueba_fortnite.PEDIDO.search(peticion.lower()):
        juego = "roblox" if pedido_juego[2] == "roblox" else "fortnite"
        if re.search(r"\b(resultado|informe|como (le )?fue)\b", peticion.lower()):
            return print(prueba_fortnite.ultimo_informe(juego=juego))
        objetivo = re.search(r"\bpara\s+(competitivo|entretenimiento)\b", peticion, re.I)
        if objetivo or re.search(r"\b(todos|todas|campa[nñ]a|calibra|cada perfil)\b", peticion.lower()):
            return print(prueba_fortnite.preparar_campana(objetivo=objetivo[1].lower() if objetivo else "ambos",
                                                         juego=juego))
        if juego == "roblox":
            return print(prueba_fortnite.preparar_roblox("medicion"))
        return print(prueba_fortnite.preparar(peticion))
    if re.search(r"\b(registra|graba|mide)\w*\s+(la\s+|una\s+)?partida\b", peticion.lower()):
        from . import partida  # segundo a segundo, sin el 9B
        perfil = re.search(r"\b(maximo|máximo|competitivo|rendimiento|equilibrado|calidad)\b", peticion.lower())
        etiqueta = (f"{perfil.group(1).replace('á', 'a')}_ia" if perfil else
                    "con_ia" if re.search(r"\bcon\s+(la\s+)?ia\b", peticion.lower()) else "sin_ia")
        return print(partida.registrar(etiqueta))
    if re.search(r"\bprioridad\b.*\bjuegos\b", peticion.lower()):
        from . import prioridad_juegos  # Windows arranca los juegos en prioridad alta (IFEO)
        if re.search(r"\b(quita|deshaz|normal)\w*\b", peticion.lower()):
            return print(prioridad_juegos.quitar([j["exe"] for j in prioridad_juegos.buscar()]))
        return print(prioridad_juegos.correr(confirmar=_si))
    from . import fabricantes
    if comando == "fabricantes" or re.search(fabricantes.PEDIDO, peticion.lower()):
        return print(fabricantes.texto(fabricantes.inventario()))
    if re.search(r"\boptimi[sz]\w*\s+(el\s+)?fortnite\b", peticion.lower()):
        from . import optimizar_juego  # mide la última partida; la IA elige del catálogo; el código valida y aplica
        return print(optimizar_juego.correr(elegir=lambda p: _letra(p)[:1],
                                            rehacer=bool(re.search(r"\b(de nuevo|otra vez|rehaz|rehacer|nuevos?)\b",
                                                                   peticion.lower()))))
    if re.search(r"\b(observa|vigila|captura)\w*\s+(la\s+)?partida\b", peticion.lower()):
        from . import observador
        return print(observador.observar())
    if re.search(r"\b(termina|acaba|deten|para)\w*\s+(la\s+)?partida\b", peticion.lower()):
        from . import partida
        return print(partida.detener())
    from . import fps
    if comando == "fps" or re.search(fps.PEDIDO, peticion.lower()):
        return print(fps.correr(confirmar=_si))  # prueba A/B del modo juego con PresentMon, sin el 9B
    if comando in ("anomalias", "anomalías", "resuelve"):  # centinela: ver y resolver lo que encontró
        from . import centinela
        texto, hay_salud = centinela.interactivo(cfg, _si)
        print(texto)
        if not hay_salud:
            return
        peticion = "diagnostica mi pc"
    if comando == "replicar-diseno" and args:
        peticion = "Replica el diseño de escritorio de esta imagen o link: " + " ".join(args)

    from .cadena import atender
    try:
        r = atender(peticion, cfg)
    except KeyboardInterrupt:
        sys.exit("\nCancelado por ti.")
    except OSError as e:
        sys.exit(f"\nError: no pude conectar con Ollama. ¿Está abierto? Detalle: {e}")
    if not r["aprobado"] and r["intentos"]:
        print("\n[AVISO] El verificador no aprobó la propuesta. No se aplicó nada.")
    from .consola import formatear_respuesta
    formatear_respuesta(r["respuesta"])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        from . import autoreparar
        autoreparar.anotar(error)
        raise
