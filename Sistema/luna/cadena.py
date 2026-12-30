"""Entrada de Luna. Con config.json -> cerebro.activo, atender() le da TODO a Ollama (cerebro.py): él decide y crea
sus herramientas. Lo de abajo son los sistemas grandes que él puede usar, y la cadena anterior (cerebro apagado).

Cadena: router en CÓDIGO -> agente con el tool set del dominio -> verificador -> confirmación s/N.

1. respuesta_directa(): lo que se contesta con código y sensores, sin IA (consumo, red, salud, OBS).
2. dominios.clasificar(): diagnóstico | optimización | diseño | None ("no sé": no actúa).
3. El agente del dominio propone (modelo local o, si se eligió, un proveedor externo con el MISMO formato).
4. validar() en código + verificador (segunda pasada del mismo modelo: no hay recarga).
5. entregar(): muestra cada acción con cómo revertirla y pide confirmación una por una.

Nunca hay dos modelos en VRAM: el respaldo fuerte corre en el procesador (num_gpu 0).
Memoria en cada turno: RECUPERAR (antes) -> pensar -> GUARDAR (después, solo si se aprobó y se verificó).
"""
import json
import re
import urllib.error
from datetime import date

from filelock import Timeout as TurnoOcupado
from pydantic import BaseModel, Field

from . import dominios, memoria, nucleo
from .agentes import AGENTES, verificador


def preguntar_confirmacion(prompt="¿Ejecutar esta acción? (s/N): "):
    # lstrip BOM: PowerShell 5.1 lo antepone a lo que llega por tubería ("s" llegaba como "﻿s", 2026-12-09).
    try:
        return input(prompt).strip().lstrip("﻿").lower() in ("s", "si", "sí")
    except EOFError:
        return False


def _r(agente, respuesta, aprobado=True, intentos=1):
    return {"agente": agente, "respuesta": respuesta, "aprobado": aprobado, "intentos": intentos}


OBS = re.compile(r"\bobs\b", re.I)
OBS_AUDIO_ARCHIVO = re.compile(r"(?P<ruta>(?:[A-Z]:\\|\\\\)[^\r\n\"<>|?*]+?\.(?:mkv|mp4|mov|flv|webm))", re.I)
RED = re.compile(r"(velocidad|estado|c[oó]mo (est[aá]|va)|revisa|mide|escane).{0,20}\b(internet|red|conexi[oó]n|wi-?fi|ping)\b|"
                 r"\b(latencia|jitter|ping|test de velocidad|speed ?test)\b", re.I)
DRIVERS = re.compile(r"driver|controlador|nvidia.{0,30}(versi|actualiz)|actualiz.{0,30}(riesgo|conviene)|pawnio|"
                     r"bluetooth|dispositivo", re.I)


def respuesta_directa(peticion, cfg, confirmar):
    """Rutas fijas en código (sin el modelo): son más confiables que cualquier modelo de 9B para estas preguntas."""
    from . import prueba_entorno, prueba_escritorios, prueba_musica, prueba_stream, salud, sensores
    # Los tests los resuelve el código, antes del modelo: «ya esta roblox puedes verlo» no es optimizar.
    prueba = (prueba_entorno.atajo(peticion, cfg) or prueba_escritorios.atajo(peticion, cfg)
              or prueba_musica.atajo(peticion) or prueba_stream.atajo(peticion, cfg))
    if prueba:
        return _r("diagnostico", prueba, intentos=0)
    if re.search(r"\b(dpi|attack shark|hz del mouse|frecuencia del mouse)\b", peticion, re.I):
        from . import mouse_fabricante
        from .herramientas import norbanner, reparar
        mouse = mouse_fabricante.texto(mouse_fabricante.leer())
        try:
            problema = reparar._problema_ocultar(norbanner.leer())
        except (OSError, ValueError, AttributeError):
            problema = None
        extra = (" La barra de Norbanner reemplaza a la de Windows. Que aparezca al pasar el mouse "
                 "solo se confirma con el mouse real, en la orilla.")
        if problema:
            extra = " " + problema["texto"]
        return _r("diagnostico", mouse + extra, intentos=0)
    if salud.PEDIDO_DIAGNOSTICO.fullmatch(peticion.strip()):
        return _r("diagnostico", salud.diagnostico(cfg), intentos=0)
    if peticion.casefold().startswith("driver-inf "):
        from . import drivers
        archivo = peticion.split(maxsplit=1)[1].strip().strip('"')
        if not confirmar(f"¿Aplicar el paquete {archivo} con Windows? (s/N): "):
            return _r("optimizacion", "Instalación cancelada.", aprobado=False, intentos=0)
        return _r("optimizacion", drivers.instalar_inf(archivo), intentos=0)
    if (re.search(r"\b(vgn|v\s*hub|neon\s*75)\b", peticion, re.I)
            and re.search(r"\b(configur|instal|baj|descarg)\w*", peticion, re.I)):
        from . import perifericos
        return _r("optimizacion", perifericos.bajar_y_configurar(), intentos=0)
    # Canal del usuario (2026-12-21): «mi canal es <url>» lo guarda; «revisa mi canal» mide si se ve y se escucha.
    url_canal = re.search(r"\bmi canal (?:es|de youtube es)\s+(\S+)", peticion, re.I)
    if url_canal:
        from . import canal
        return _r("optimizacion", canal.guardar_canal(cfg, url_canal.group(1)), intentos=0)
    if (re.search(r"\b(canal|(?:mis|los|esos) (?:directos|streams|videos))\b", peticion, re.I)
            and re.search(r"revis|escane|analiz|se (?:ve|escucha|oye)|comprueb|verific|mid[ae]|volumen", peticion, re.I)
            and not re.search(r"\bobs\b", peticion, re.I)):
        from . import canal
        # 2026-12-21: «verifica bien los directos y mide el volumen ... para ver cómo configurar el audio» (+ video):
        # a fondo = todos los directos, más muestras, cruce con OBS, calidad de video y plan de audio/video.
        a_fondo = bool(re.search(r"\bbien\b|a fondo|todos|volumen|audio|video|configur", peticion, re.I))
        print("  [canal] leyendo tus directos del canal y midiendo imagen y sonido (muestras)"
              + (", a fondo: puede tardar" if a_fondo else "") + "...")
        cache = canal.cargar_cache(cfg)  # lo ya medido (también por la revisión en segundo plano) no se vuelve a bajar
        texto = canal.revisar_canal(cfg, a_fondo=a_fondo, confirmar=confirmar, cache=cache)
        canal.guardar_cache(cfg, cache)
        return _r("diagnostico", texto, not texto.startswith(("No ", "No sé")), intentos=0)
    # OBS en vivo (escena, audios, fuentes) por obs-websocket, sin IA y basado en los registros del directo.
    from . import obs_vivo
    if obs_vivo.pedido(peticion):
        texto = obs_vivo.atender(peticion, cfg, confirmar)
        if texto:
            return _r("optimizacion", texto, not texto.startswith(("No ", "El servidor", "OBS no")))
    # OBS: audio de una grabación (medición digital, no intuición)
    if OBS.search(peticion) and re.search(r"audio|pista|volumen|satur|clip", peticion, re.I):
        from . import obs
        try:
            ruta = OBS_AUDIO_ARCHIVO.search(peticion)
            archivo = ruta.group("ruta").strip() if ruta else obs.ultima_grabacion(cfg)
            analisis = obs.analizar_audio(archivo)
            informe = f"Grabación analizada: {analisis['archivo']}\n" + "\n".join(analisis["hallazgos"])
            if re.search(r"configur|ajust|baj|corrig|aplic", peticion, re.I):
                informe += "\n" + obs.aplicar_niveles_audio(analisis)
            return _r("optimizacion", informe)
        except (OSError, RuntimeError, ValueError) as error:
            return _r("optimizacion", f"No pude analizar o configurar el audio: {error}", False)
    # OBS: perfiles de stream y grabación desde el catálogo (código: mide, respalda, escribe y comprueba)
    # 2026-12-20: «arregla obs para el stream» caía en el agente de diseño («revisé el escritorio...»).
    if OBS.search(peticion) and re.search(r"configur|perfil|calidad|ajust|optimi|prepar|mejor|arregl|corrig|repar"
                                          r"|escane|analiz",
                                          peticion, re.I):
        from . import obs
        respuesta, verificado = obs.configurar(cfg, confirmar)
        return _r("optimizacion", respuesta, verificado)
    if OBS.search(peticion) and re.search(r"mide|medir|compar|revis|como (va|quedo)|fotogramas|frames", peticion, re.I):
        from . import obs
        return _r("optimizacion", obs.comparar_sesiones(cfg))
    if RED.search(peticion) and not re.search(r"\b(instala|desinstal|borra|configur)", peticion, re.I):
        print("  [sensores] red: latencia, jitter, pérdida y prueba de velocidad")
        return _r("diagnostico", sensores.red_ia(cfg, medir_velocidad=True))
    # "¿Qué está jalando recursos? / ¿por qué va lenta?": datos reales + historial de la Vigía, sin IA.
    if sensores.CONSUMO.search(peticion) and not re.search(r"\b(instala|desinstal|borra|limpi)", peticion, re.I):
        from . import vigia
        print("  [sensores] qué consume recursos: respuesta directa con los sensores")
        historial = vigia.historial_texto(cfg, horas=24)
        return _r("diagnostico", sensores.reporte_consumo(cfg) + (f"\n\nHistorial (Vigía):\n{historial}" if historial else ""))
    return None


def atender(peticion, cfg=None, confirmar=preguntar_confirmacion):
    cfg = cfg or nucleo.cargar_config()
    try:
        with nucleo.turno_ollama():
            from . import cerebro
            if cerebro.activo(cfg):
                contexto = _contexto_terminal()
                if contexto and not cerebro.historia.get():
                    marca = cerebro.historia.set((("user", "[Conversación anterior, solo contexto]\n" + contexto[-900:]),))
                    try:
                        return cerebro.atender(peticion, cfg, confirmar)
                    finally:
                        cerebro.historia.reset(marca)
                return cerebro.atender(peticion, cfg, confirmar)
            directa = respuesta_directa(peticion, cfg, confirmar)
            if directa:
                return directa
            dominio = dominios.clasificar(peticion)
            if dominio is None:
                return _r("luna", dominios.NO_SE, intentos=0)
            print(f"  [router] -> {dominio}")
            return con_limpieza(peticion, cfg, confirmar, dominio)
    except TurnoOcupado:
        return _r("luna", "Luna está atendiendo otra solicitud.", False, 0)
    except (urllib.error.URLError, TimeoutError) as error:
        return _r("luna", f"Ahora no puedo pensar: no pude encenderme (Ollama no contesta). Detalle: {error}", False, 0)
    except Exception as error:  # se anota para que Luna se repare sola (autoreparar.py); el error sigue su camino
        from . import autoreparar
        autoreparar.anotar(error)
        raise


def con_limpieza(peticion, cfg, confirmar, dominio):
    """_atender, y al final libera la VRAM (si falló) y la memoria. El llamador ya tiene el turno de Ollama."""
    try:
        return _atender(peticion, cfg, confirmar, dominio)
    except BaseException:
        try:
            nucleo.solo_un_modelo(cfg)
        except Exception:
            pass
        raise
    finally:
        try:
            memoria.cerrar(cfg)
        except Exception as error:
            print(f"  [memoria] no se pudo cerrar: {error}")


# ---------------- Proveedores externos (opcionales): mismo formato, mismas validaciones ----------------

class AccionExterna(BaseModel):
    herramienta: str
    args_json: str = Field(description="Los argumentos de la herramienta como texto JSON, p. ej. {\"modo\": \"juego\"}")


class PlanExterno(BaseModel):
    acciones: list[AccionExterna]
    explicacion: str


class TextoExterno(BaseModel):
    respuesta: str


def _externo(cfg, dominio, sistema, texto):
    """Propuesta de Codex / Claude Code / Grok Build, o None (no configurado o falló): entonces se usa el local.
    Lo externo recibe el prompt del dominio (estado del equipo y catálogo), nunca la memoria."""
    perfil = cfg["agentes"][dominio]
    if perfil.get("proveedor", "ollama") == "ollama":
        return None
    from . import proveedores_codigo
    esquema = TextoExterno if dominio == "diagnostico" else PlanExterno
    opciones = cfg.get("proveedores", {})
    r = proveedores_codigo.consultar({"proveedor": perfil["proveedor"], "proveedores": opciones,
                                      "timeout_externo_s": opciones.get("timeout_s", 180)},
                                     texto, sistema, esquema, rol=dominio)
    if r is None:
        return None
    if isinstance(r, TextoExterno):
        return r.respuesta
    acciones = []
    for a in r.acciones:
        try:
            args = json.loads(a.args_json or "{}")
        except ValueError:
            args = {"_args_invalidos": a.args_json}  # validar() lo rechaza: no se "arregla" a ciegas
        acciones.append({"herramienta": a.herramienta, "args": args})
    return json.dumps({"acciones": acciones, "explicacion": r.explicacion}, ensure_ascii=False)


def _contexto_terminal():
    import os
    from pathlib import Path

    ruta = os.environ.get("LUNA_REGISTRO_CHAT")
    if not ruta:
        return ""
    from . import historiales

    carpeta = Path(ruta).parent
    textos = []
    previos = sorted(carpeta.glob("2*.txt"), reverse=True)[:3]
    for archivo in dict.fromkeys((carpeta / "chat-grupal.txt", *previos, Path(ruta))):
        try:
            with archivo.open("rb") as contenido:
                contenido.seek(max(0, archivo.stat().st_size - 6000))
                texto = contenido.read(6000).decode("utf-8", errors="replace")
        except OSError:
            continue
        if limpio := historiales.depurar(texto):
            textos.append(limpio[-800:])
    return "\n\n".join(textos)


def _atender(peticion, cfg, confirmar, dominio):
    agente = AGENTES[dominio]
    perfil = cfg["agentes"][dominio]
    from .agentes import windows
    grupo = windows.GRUPO.get()  # lo que escogió el modelo; None = cerebro apagado
    r = agente.atajo(peticion, cfg, confirmar, dominio) if grupo is None else None
    if r:
        return r

    original = peticion
    nota = ""
    contexto = _contexto_terminal()
    if contexto:
        peticion += f"\n\n[Conversaciones anteriores de Luna, solo contexto]\n{contexto}"
        nota += f"\n\nConversación previa de la terminal:\n{contexto}"
    if perfil.get("memoria"):
        recuerdos = memoria.contexto(original, cfg)
        if recuerdos:
            peticion += f"\n\n[Lo que sabes del usuario y su PC (memoria)]\n{recuerdos}"
            nota += f"\n\nRecuerdos de la memoria que tuvo el agente:\n{recuerdos}"
    hoy = f"\n\n(Hoy es {date.today():%Y-%m-%d}.)"  # los modelos no saben qué día es
    peticion, original_con_fecha = peticion + hoy, original + hoy

    peticion_contexto = peticion
    modelo, respaldo = nucleo.modelo_de(cfg, dominio)
    modelo_ver = cfg["agentes"]["verificador"]["modelo"]
    sistema = perfil["prompt_sistema"]
    correccion, aprobado, motivo, respuesta, intento = None, False, "no cupo en el contexto del modelo", "", 0
    for intento in range(1, cfg["max_intentos"] + 1):
        # Último intento con el respaldo fuerte en CPU (si hay): no pelea por los 8 GB de VRAM.
        en_cpu = bool(respaldo) and intento == cfg["max_intentos"] and intento > 1
        try:
            respuesta = None
            if intento == 1 and perfil.get("proveedor", "ollama") != "ollama":
                # Lo externo recibe la petición SIN la memoria (la memoria es local y no sale de la PC).
                respuesta = _externo(cfg, dominio, sistema, agente.prompt(original_con_fecha, cfg, None, dominio))
                if respuesta is not None:
                    peticion_contexto = original_con_fecha
            if respuesta is None:
                if correccion is None:
                    peticion_contexto = peticion  # con esta se preparó el contexto: repetir_plan la reusa
                texto = agente.prompt(peticion, cfg, correccion, dominio)
                usar = respaldo if en_cpu else modelo
                print(f"  [{dominio}] intento {intento} con {usar}{' (CPU)' if en_cpu else ''}...")
                respuesta = nucleo.chat(cfg, usar, sistema, texto, temperatura=perfil.get("temperatura", 0.3),
                                        cpu=en_cpu, formato=None if dominio == "diagnostico" else "json")
                if usar != modelo_ver:
                    nucleo.descargar_de_vram(cfg, usar)
            error = getattr(agente, "validar", lambda r, c: None)(respuesta, cfg)
            if error:
                aprobado, motivo = False, error
            else:
                datos = getattr(agente, "nota_verificador", lambda c: "")(cfg)
                tras = getattr(agente, "nota_tras", None)
                if tras:
                    try:
                        datos += "\n\n" + tras(respuesta, cfg)
                    except Exception as error_nota:
                        print(f"  [cadena] nota para el verificador no calculada: {error_nota}")
                # Lo que se juzga es lo que SE APLICARÍA (el plan ya arreglado por el código), no el borrador del
                # modelo: el verificador rechazaba ajustes repetidos que el código ya había quitado (2026-12-15).
                a_juzgar = getattr(agente, "para_verificar", lambda r: r)(respuesta)
                aprobado, motivo = verificador.revisar(cfg, original_con_fecha, a_juzgar, datos, nota)
        except Exception as e:
            # 4096 tokens es lo que cabe entero en 8 GB (con 8192, ~750 MB se van a la RAM y todo se alenta).
            if "context length" not in str(e):
                raise
            nucleo.solo_un_modelo(cfg)
            if peticion == original_con_fecha:
                return _r(dominio, "La respuesta salió demasiado larga para la memoria del modelo (4096 tokens). "
                                   "Pídelo en partes más pequeñas. No se aplicó nada.", False, intento)
            print("  [cadena] no cupo en el contexto: repito sin los datos de memoria")
            peticion, nota = original_con_fecha, ""
            continue
        print(f"  [verificador] intento {intento}: {'APROBADO' if aprobado else 'RECHAZADO'} {motivo[:120]}")
        if aprobado:
            break
        correccion = motivo

    try:
        if aprobado and perfil.get("aprender"):
            aprendidos = memoria.aprender(original, respuesta, cfg, dominio)
            if aprendidos:
                print(f"  [memoria] aprendí: {'; '.join(aprendidos)[:200]}")
    except Exception as e:  # la memoria nunca debe tumbar la respuesta
        print(f"  [memoria] no pude guardar ({type(e).__name__}: {e})")
    finally:
        nucleo.solo_un_modelo(cfg)

    if not aprobado:  # se dice claro y NO se aplica nada
        return _r(dominio, f"No quedó aprobado por el verificador tras {intento} intentos: {motivo[:300]}\n"
                           "No se aplicó nada.", False, intento)
    r = _r(dominio, agente.entregar(respuesta, cfg, confirmar), True, intento)
    if dominio in REPETIBLES:
        r["plan"] = {"dominio": dominio, "respuesta": respuesta, "peticion": peticion_contexto}
        if grupo is not None:
            r["plan"]["grupo"] = list(grupo)
    return r


# 2026-12-20: al decir «sí» en el chat se volvía a preguntar al 9B, que armaba OTRO plan, y salía «El plan cambió
# desde que te lo mostré». Ahora se guarda la respuesta aprobada y el «sí» aplica ESA, sin modelo.
REPETIBLES = {"optimizacion", "diseno"}


def repetir_plan(plan, cfg, confirmar):
    """Aplica el plan aprobado que ya se mostró. Rehace el contexto con código (sin modelo) y lo vuelve a validar
    con el estado de ahora: si algo cambió de verdad en la PC, lo dice y no aplica nada."""
    dominio, respuesta = plan.get("dominio"), plan.get("respuesta")
    if dominio in ("creada", "sistema", "anotar", "mando"):  # lo que propuso el cerebro
        from . import cerebro
        try:
            with nucleo.turno_ollama():
                return cerebro.repetir_plan(plan, cfg, confirmar)
        except TurnoOcupado:
            return _r("luna", "Luna está atendiendo otra solicitud. Responde «sí» otra vez en un momento.", False, 0)
    if dominio not in REPETIBLES or not isinstance(respuesta, str):
        return _r("luna", "No tengo guardado ese plan. Pídemelo otra vez.", False, 0)
    agente = AGENTES[dominio]
    from .agentes import windows
    marca = windows.GRUPO.set(tuple(plan["grupo"]) if "grupo" in plan else None)
    try:
        with nucleo.turno_ollama():
            agente.prompt(plan.get("peticion") or "", cfg, None, dominio)
            error = getattr(agente, "validar", lambda r, c: None)(respuesta, cfg)
            if error:
                return _r(dominio, f"Ya no puedo aplicar ese plan tal cual: {error}\nNo se aplicó nada.", False, 0)
            return _r(dominio, agente.entregar(respuesta, cfg, confirmar), True, 0)
    except TurnoOcupado:
        return _r("luna", "Luna está atendiendo otra solicitud. Responde «sí» otra vez en un momento.", False, 0)
    finally:
        windows.GRUPO.reset(marca)
