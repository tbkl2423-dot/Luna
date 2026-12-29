"""Informe de la mañana + auditor. SIN IA, solo lectura, una vez al día al iniciar sesión.

Auditor: ¿siguen en pie los cambios aplicados (registro, servicios, archivos del diseño, programas)?
¿Windows se actualizó? ¿Cambió el hardware (huella distinta: toca volver a correr `luna hardware`)?
Informe: sensores desde el último informe, espacio en disco, SMART (si la tarea diaria lo leyó),
cambios hechos y UNA sola sugerencia. Va a D:\\IA\\Sensores\\informes\\AAAA-MM-DD.txt y a UNA notificación.
"""
import base64
import json
import os
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from . import nucleo, sensores

NOTIFICAR = Path(__file__).resolve().parent / "notificar.ps1"


# ---------------- Auditor ----------------

def _registro(ruta_ps, nombre):
    import winreg
    raiz, sub = ruta_ps.split(":\\", 1)
    try:
        with winreg.OpenKey({"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[raiz], sub) as k:
            return winreg.QueryValueEx(k, nombre)[0]
    except OSError:
        return None


def _inicio_servicio(nombre):
    import psutil
    try:
        return psutil.win_service_get(nombre).start_type()  # automatic | manual | disabled
    except psutil.Error:
        return "no existe"


def _esperado_servicios(cfg, entrada):
    if entrada["herramienta"] == "telemetria":
        return cfg["windows"]["telemetria"]["servicios"]
    return {n: cfg["windows"]["servicios_opcionales"][n] for n in entrada["args"]["servicios"]}


def auditar(cfg, estado):
    """Lista de (bien, texto). Solo lee."""
    from .herramientas import diseno, programas, sistema
    r = []
    activos = [e for e in sistema.historial() if not e["deshecho"]]
    if any(e["herramienta"] == "telemetria" for e in activos):
        malos = [f"{x['nombre']}={_registro(x['ruta'], x['nombre'])}" for x in cfg["windows"]["telemetria"]["registro"]
                 if _registro(x["ruta"], x["nombre"]) != x["valor"]]
        r.append((not malos, "Telemetría: registro en su lugar." if not malos else
                  f"Telemetría: alguien (¿una actualización?) cambió {', '.join(malos)}. Reaplica con 'reaplicar_todo'."))
    for e in activos:
        if e["herramienta"] in ("telemetria", "servicios"):
            for n, tipo in _esperado_servicios(cfg, e).items():
                real = _inicio_servicio(n)
                if real not in (tipo.lower(), "no existe"):
                    r.append((False, f"Servicio {n}: está en '{real}', se había dejado en '{tipo}'."))
        if e["herramienta"] == "instalar_programa" and not programas.instalado(cfg, e["args"]["programa"]):
            r.append((False, f"{e['args']['programa']} ya no está instalado (estaba en el historial)."))
    d = diseno.actual()
    if d != diseno.VACIO:
        error = diseno.validar(d, cfg)
        r.append((not error, "Diseño: pasa la revisión de esquema y rangos." if not error else
                  f"Diseño guardado ya no es seguro/válido: {error}"))
        en_juego = (sensores.carpeta(cfg) / "vigia_estado.json").exists()
        if d.get("barra") and not programas.corriendo("TranslucentTB.exe"):
            r.append((False, "TranslucentTB no está corriendo: la barra se ve normal."))
        if d.get("barra") and programas.instalado(cfg, "translucenttb"):
            f = programas.exe(cfg, "translucenttb").parent / "settings.json"
            try:
                igual = json.loads(f.read_text(encoding="utf-8")) == diseno.ttb_settings(d["barra"])
            except (OSError, ValueError):
                igual = False
            if not igual:
                r.append((False, "La barra de tareas se cambió fuera de Luna (settings.json de TranslucentTB). "
                                 "Reaplica con 'reaplicar_todo' o pídeme el diseño nuevo."))
        if d.get("widgets") and not en_juego and not programas.corriendo("Rainmeter.exe"):
            r.append((False, "Rainmeter no está corriendo: no se ven los widgets."))
        if d.get("widgets") and programas.instalado(cfg, "rainmeter"):
            base = diseno._carpeta_skins() / "MiSistema"
            distintos = [w["id"] for w in d["widgets"] if not (base / w["id"] / f"{w['id']}.ini").exists()
                         or (base / w["id"] / f"{w['id']}.ini").read_text(encoding="utf-16") != diseno.skin_ini(w)]
            if distintos:
                r.append((False, f"Skins cambiados o borrados fuera de Luna: {distintos}."))
    build = _registro(r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuildNumber"), \
        _registro(r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "UBR")
    build = f"{build[0]}.{build[1]}"
    if estado.get("build") and estado["build"] != build:
        r.append((True, f"Windows se actualizó ({estado['build']} -> {build}); los puntos de arriba ya lo consideran."))
    estado["build"] = build
    huella = cfg["sensores"].get("huella")
    if huella:
        actual = sensores.huella(sensores.descubrir())
        if actual != huella:
            r.append((False, "Cambió tu hardware: corre `luna hardware` para que la IA rehaga perfiles y alertas."))
    else:
        r.append((False, "La IA aún no planeó tu hardware: corre `luna hardware`."))
    return r


# ---------------- SMART (lo escribe la tarea diaria con admin) ----------------

def juzgar_disco(d):
    """Los datos crudos del disco, juzgados por Luna (2026-12-27: Windows decía «Healthy» y 0 % de desgaste en todos)."""
    if d.get("fuente") != "disco":
        return d
    a = {x["id"]: x["crudo"] for x in d.get("atributos") or []}
    cuenta = lambda i: a.get(i, 0) & 0xFFFFFFFF  # noqa: E731 - algunos discos guardan otra cosa en los bytes altos
    graves, avisos, suben = [], [], {}
    if d.get("nvme"):
        errores, usado = a.get(14, 0), a.get(5)
        if a.get(1):
            graves.append(f"el propio disco avisa de una falla (código {a[1]})")
        if 3 in a and a[3] < a.get(4, 0):
            graves.append(f"le queda {a[3]} % de bloques de repuesto")
        suben["freno"] = a.get(28, 0) + a.get(29, 0)
        if suben["freno"] >= 3600:
            avisos.append(f"se ha calentado y frenado solo unas {suben['freno'] // 3600} h en toda su vida; le falta aire o disipador")
    else:
        errores, usado = cuenta(197) + cuenta(198), None if d.get("vida") is None else 100 - d["vida"]
        if cuenta(5):
            graves.append(f"ya cambió {cuenta(5)} sectores dañados por los de repuesto")
        graves += [f"{x['nombre']} llegó a su límite de falla" for x in d.get("atributos") or [] if 0 < x["actual"] <= x["umbral"]]
        suben["transmision"] = cuenta(199)
        if cuenta(199) >= 100:
            avisos.append(f"{cuenta(199)} errores de transmisión en toda su vida: suele ser el cable SATA; cámbialo si siguen subiendo")
    if d.get("estado") == "Bad":
        graves.append("sus propios datos dicen que está mal")
    return {**d, "tipo": "SSD" if d.get("ssd") else "HDD", "salud": "; ".join(graves) or "Healthy", "avisos": avisos, "suben": suben,
            "Temperature": d.get("temp"), "Wear": usado, "PowerOnHours": d.get("horas") or d.get("horas2"),
            "ReadErrorsUncorrected": errores}


def espacio_disco(cfg):
    """[(ok, texto, letra)]: lo libre según el mapa del propio disco, contra lo que dice Windows. ok=None si no se pudo contar."""
    try:
        datos = json.loads((sensores.carpeta(cfg) / "espacio_disco.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    r = []
    for d in datos if isinstance(datos, list) else [datos]:
        if d.get("libre") is None:
            r.append((None, f"Espacio en {d['letra']}: no pude contarlo en el disco ({d.get('falla')}).", d["letra"]))
            continue
        mio, suyo = d["libre"] / 2**30, d["windows"] / 2**30
        igual = abs(d["libre"] - d["windows"]) <= max(2 * 2**30, d["total"] * 0.01)
        r.append((igual, f"Espacio en {d['letra']}: conté {mio:.0f} GB libres en el mapa del disco"
                  + (f"; Windows dice {suyo:.0f} GB, dentro de lo normal." if igual else f", pero Windows dice {suyo:.0f} GB: el sistema de archivos puede estar "
                     f"dañado; conviene revisar {d['letra']}: con chkdsk."), d["letra"]))
    return r


def smart(cfg):
    f = sensores.carpeta(cfg) / "smart.json"
    if not f.exists():
        return None, None
    datos = json.loads(f.read_text(encoding="utf-8-sig"))
    return [juzgar_disco(d) for d in (datos if isinstance(datos, list) else [datos])], datetime.fromtimestamp(f.stat().st_mtime)


# ---------------- Informe ----------------

def _sugerencia(cfg, auditoria, stats, espacio, discos):
    """UNA sola, la más importante. Prioridad: disco en riesgo > algo roto > lleno > calor > RAM.
    (2026-12-09: antes "algo roto" iba primero y el informe sugirió "Rainmeter no corre" con un disco de 952 errores.)"""
    u = cfg["sensores"].get("umbrales", {"gpu_temp_c": 83, "ram_pct": 90, "disco_libre_pct": 10})
    for d in discos or []:
        if (d.get("ReadErrorsUncorrected") or 0) > 0 or (d.get("Wear") or 0) >= 80:
            return (f"Disco {d.get('nombre')}: {d.get('ReadErrorsUncorrected') or 0} errores sin corregir "
                    f"(desgaste {d.get('Wear') or 0} %). Respalda lo importante y planea cambiarlo.")
    rotos = [t for ok, t in auditoria if not ok]
    if rotos:
        return rotos[0]
    for unidad, e in espacio.items():
        if e["libre_pct"] <= u["disco_libre_pct"]:
            return f"{unidad} tiene solo {e['libre_pct']} % libre ({e['libre_gb']} GB)."
    if stats and stats["gpu_temp_max"] and stats["gpu_temp_max"] >= u["gpu_temp_c"]:
        return f"La GPU llegó a {stats['gpu_temp_max']} °C: revisa polvo y el flujo de aire del gabinete."
    if stats and stats["ram_prom"] and stats["ram_prom"] >= u["ram_pct"]:
        return f"RAM promedio {stats['ram_prom']} %: pregunta `luna qué se come la RAM`."
    return None


def generar(cfg=None, hoy=None, notificar=True):
    from . import vigia
    from .herramientas import sistema
    cfg = cfg or nucleo.cargar_config()
    hoy = hoy or date.today()
    c = sensores.carpeta(cfg)
    carpeta = c / "informes"
    carpeta.mkdir(exist_ok=True)
    archivo = carpeta / f"{hoy.isoformat()}.txt"
    if archivo.exists():
        return archivo.read_text(encoding="utf-8")  # uno al día: si inicias sesión otra vez, no repite
    f_estado = c / "informe_estado.json"
    estado = json.loads(f_estado.read_text(encoding="utf-8")) if f_estado.exists() else {}
    desde = estado.get("ultimo") or (datetime.now() - timedelta(days=1)).isoformat()

    auditoria = auditar(cfg, estado)
    stats = vigia.estadisticas(cfg, desde)
    espacio = sensores.espacio()
    discos, fecha_smart = smart(cfg)
    cambios = [e for e in sistema.leer_bitacora(500) if e["fecha"] >= desde[:19]]

    t = [f"Informe {hoy:%d/%m/%Y} (desde {desde[:16].replace('T', ' ')})", ""]
    if stats:
        t.append(f"Sensores ({stats['muestras']} muestras): GPU máx {stats['gpu_temp_max']} °C, prom {stats['gpu_temp_prom']} °C; "
                 f"CPU uso máx {stats['cpu_max']} %; RAM prom {stats['ram_prom']} % (máx {stats['ram_max']} %); "
                 f"VRAM máx {stats['vram_max']} MB" + (f"; CPU máx {stats['cpu_temp_max']} °C" if stats["cpu_temp_max"] else "")
                 + (f"; {stats['en_juego']} muestras jugando" if stats["en_juego"] else "") + ".")
    else:
        t.append("Sensores: sin muestras desde el último informe (¿la vigía estaba apagada?).")
    t.append("Espacio libre: " + ", ".join(f"{u} {e['libre_gb']} GB ({e['libre_pct']} %)" for u, e in espacio.items()))
    if discos:
        vieja = fecha_smart < datetime.now() - timedelta(days=2)
        t.append("SMART" + (" (lectura vieja)" if vieja else "") + ": " + "; ".join(
            f"{d.get('nombre')} {d.get('Temperature') or '?'} °C, desgaste {d.get('Wear') if d.get('Wear') is not None else '?'} %, "
            f"{d.get('PowerOnHours') or '?'} h encendido, errores sin corregir {d.get('ReadErrorsUncorrected') or 0}"
            for d in discos))
    from . import optimizar
    reaplicado = optimizar.novedades(cfg, desde)
    if reaplicado:
        t.append(reaplicado)
    t.append("")
    t.append("Auditor:")
    t += [f"  {'OK ' if ok else '!! '} {texto}" for ok, texto in auditoria] or ["  nada aplicado que revisar."]
    aplicados = [e for e in cambios if e["estado"] == "aplicado"]
    fallidos = [e for e in cambios if e["estado"] == "falló"]
    t.append(f"\nCambios desde el último informe: {len(aplicados)} aplicados, {len(fallidos)} fallidos (`luna bitacora`).")
    sugerencia = _sugerencia(cfg, auditoria, stats, espacio, discos)
    t.append(f"\nSugerencia: {sugerencia or 'ninguna; todo en orden.'}")

    texto = "\n".join(t)
    archivo.write_text(texto, encoding="utf-8")
    estado["ultimo"] = datetime.now().isoformat(timespec="seconds")
    f_estado.write_text(json.dumps(estado), encoding="utf-8")

    if notificar and os.name == "nt":
        problemas = sum(1 for ok, _ in auditoria if not ok)
        corto = (f"{'Todo en orden' if not problemas else f'{problemas} aviso(s) del auditor'}. "
                 + (f"GPU máx {stats['gpu_temp_max']} °C. " if stats else "") + (sugerencia or "")
                 + f"\nCompleto: {archivo}")
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NOTIFICAR),
                        "-Texto64", base64.b64encode(corto[:400].encode()).decode(), "-Titulo", "Informe de MiSistema"],
                       creationflags=sensores.SIN_VENTANA, timeout=60)
    return texto
