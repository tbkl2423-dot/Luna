"""Agente de DIAGNÓSTICO (drivers y salud): revisa drivers y salud de la PC, busca problemas conocidos en internet
(solo de drivers/hardware: el filtro de tema vive en el código) y recomienda si instalar.

Orden:
  1. escanear()  -> Python lee (sin cambiar nada) dispositivos con error, drivers clave y los
                    drivers pendientes de Windows Update; busca cada uno en internet.
  2. la IA       -> con esos datos y tu memoria, recomienda INSTALAR o ESPERAR para cada uno.
  3. verificador -> revisa que la recomendación cuadre con los datos.
  4. entregar()  -> eliges qué números instalar; se instalan SOLO updates del escaneo (nunca algo
                    que escriba la IA), con UAC y punto de restauración antes.
Drivers del fabricante (2026-12-08, pedido del usuario: "tiene que poder descargarlos"):
  - NVIDIA: las versiones salen de la API oficial de nvidia.com (no de la IA). La IA busca en internet
    los fallos reportados de cada versión nueva y elige cuál instalar (o ESPERAR); el código solo acepta
    una versión de la lista oficial. MiSistema la DESCARGA a Descargas\\Drivers, revisa que el .exe esté
    firmado por NVIDIA y abre su instalador (con tu confirmación).
  - MSI (placa): msi.com bloquea a los programas (403), así que solo se abre la página oficial de tu placa
    para que descargues desde el navegador. No se intenta saltar ese bloqueo.
"""
import json
import os
import re
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import memoria, salud, sensores, web
from ..herramientas.sistema import PUNTO_PS, bitacora, como_admin, datos_ps

NOMBRE = "diagnostico"

CLASES = {"DISPLAY", "NET", "MEDIA", "SYSTEM", "HDC", "SCSIADAPTER", "BLUETOOTH", "USB", "BIOS", "FIRMWARE"}
GENERICOS = ("(Standard", "Standard", "Microsoft", "Generic", "(Est")
CODIGOS = {  # Códigos del Administrador de dispositivos más comunes
    1: "no está bien configurado", 3: "driver dañado o poca memoria", 10: "el dispositivo no puede iniciar",
    18: "hay que reinstalar el driver", 22: "desactivado", 24: "no presente o sin driver",
    28: "sin driver instalado", 31: "Windows no puede cargar el driver", 39: "driver dañado o ausente",
    43: "Windows lo detuvo porque informó problemas", 45: "desconectado", 52: "firma del driver no válida",
    56: "Windows aún está configurando la clase del dispositivo",
}

ESCANEO_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$err = Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } |
  ForEach-Object { @{nombre=$_.Name; codigo=[int]$_.ConfigManagerErrorCode} }
$drv = Get-CimInstance Win32_PnPSignedDriver | Where-Object DeviceName | ForEach-Object {
  @{clase=$_.DeviceClass; nombre=$_.DeviceName; fabricante=$_.Manufacturer; version=$_.DriverVersion;
    fecha=$(if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') })} }
$pend = @()
$r = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'")
foreach ($u in $r.Updates) { $pend += @{titulo=$u.Title; id=$u.Identity.UpdateID; clase=$u.DriverClass;
  fecha=$(if ($u.DriverVerDate) { ([datetime]$u.DriverVerDate).ToString('yyyy-MM-dd') })} }
@{errores=@($err); drivers=@($drv); pendientes=@($pend)} | ConvertTo-Json -Depth 4 -Compress
"""

_escaneo = {}  # el último escaneo: entregar() instala solo lo que salió de aquí


def escanear():
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ESCANEO_PS], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=300)
    datos = json.loads(p.stdout)
    vistos, clave = set(), []
    for d in datos["drivers"]:
        if (d["clase"] or "").upper() in CLASES and not (d["fabricante"] or "").startswith(GENERICOS):
            k = (d["nombre"], d["version"])
            if k not in vistos:  # los AMD PCI, NVMe, etc. salen repetidos
                vistos.add(k)
                clave.append(d)
    try:
        fab = fabricantes()
    except Exception as ex:  # sin internet o el sitio cambió: el resto del escaneo sigue
        fab = {"error": str(ex)}
    return {"errores": datos["errores"], "drivers": clave, "pendientes": datos["pendientes"], "fabricante": fab}


# ---------- drivers del fabricante ----------
NV_PRODUCTOS = "https://www.nvidia.com/Download/API/lookupValueSearch.aspx?TypeID=3"
NV_BUSCAR = ("https://gfwsl.geforce.com/services_toolkit/services/com/nvidia/services/AjaxDriverService.php"
             "?func=DriverManualLookup&psid={psid}&pfid={pfid}&osID=135&languageCode=1033&isWHQL=1&dch=1"
             "&sort1=0&numberOfResults=4")  # osID 135 = Windows 11 64-bit; las 4 últimas, por si la nueva falla
CARPETA_DESCARGA = Path.home() / "Downloads" / "Drivers"  # solo Windows: Descargas no se comparte con Linux


def _leer(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "MiSistema"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _version_nvidia(driver_version):
    """'32.0.16.1088' (versión de Windows) -> '610.88' (versión de NVIDIA)."""
    p = driver_version.split(".")
    d = (p[-2] + p[-1].zfill(4))[-5:]
    return f"{d[:3]}.{d[3:]}"


def _num(v):
    return tuple(int(x) for x in v.split("."))


def _nvidia():
    ps = "Get-CimInstance Win32_VideoController | Where-Object Name -like 'NVIDIA*' | Select-Object -First 1 Name,DriverVersion | ConvertTo-Json"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60).stdout
    if not out.strip():
        return None
    gpu = json.loads(out)
    nombre, instalada = gpu["Name"].strip(), _version_nvidia(gpu["DriverVersion"])
    prod = None
    for v in ET.fromstring(_leer(NV_PRODUCTOS)).iter("LookupValue"):
        n = (v.findtext("Name") or "").strip()
        if n.lower() == nombre.lower() or n.lower() == nombre.lower().replace("nvidia ", ""):
            prod = (v.get("ParentID"), v.findtext("Value"))
            break
    if not prod:
        return {"componente": nombre, "instalada": instalada, "error": "NVIDIA no tiene ese modelo en su lista"}
    versiones = []
    for x in json.loads(_leer(NV_BUSCAR.format(psid=prod[0], pfid=prod[1])))["IDS"]:
        i = x["downloadInfo"]
        versiones.append({"version": i["Version"], "titulo": urllib.request.unquote(i["Name"]),
                          "fecha": i["ReleaseDateTime"], "url": i["DownloadURL"],
                          "tamano": i.get("DownloadURLFileSize", "")})
    nuevas = [v for v in versiones if _num(v["version"]) > _num(instalada)]
    return {"componente": nombre, "instalada": instalada, "nueva": versiones[0]["version"],
            "versiones": versiones, "nuevas": nuevas, "hay_nueva": bool(nuevas)}


def _placa():
    ps = "Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product | ConvertTo-Json"
    b = json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                  text=True, timeout=60).stdout)
    fab, prod = (b.get("Manufacturer") or "").strip(), (b.get("Product") or "").strip()
    if "micro-star" in fab.lower() or fab.upper().startswith("MSI"):
        modelo = prod.split(" (")[0].strip()  # 'B550M PRO-VDH WIFI (MS-7C95)' -> 'B550M PRO-VDH WIFI'
        return {"componente": f"Placa MSI {modelo}",
                "pagina": f"https://www.msi.com/Motherboard/{modelo.replace(' ', '-')}/support#driver"}
    return {"componente": f"Placa {fab} {prod}", "pagina": None}


def fabricantes():
    return {"nvidia": _nvidia(), "placa": _placa()}


def _texto_fabricante(f):
    if not f or f.get("error"):
        return [f"- no se pudo consultar ({(f or {}).get('error', 'sin datos')})"]
    t = []
    nv = f.get("nvidia")
    if nv and nv.get("error"):
        t.append(f"- {nv['componente']}: instalada {nv['instalada']}; {nv['error']}")
    elif nv:
        t.append(f"- {nv['componente']}: instalada {nv['instalada']}. Últimas en nvidia.com: " +
                 "; ".join(f"{v['version']} ({v['fecha']})" for v in nv["versiones"]) +
                 (". Más nuevas que la instalada: " + ", ".join(v["version"] for v in nv["nuevas"]) +
                  ". MiSistema puede descargar e instalar la que elijas." if nv["hay_nueva"] else ". Ya tiene la más nueva."))
    p = f.get("placa")
    if p:
        t.append(f"- {p['componente']}: drivers en {p['pagina']} (el sitio no deja descargar a programas; "
                 "se abre la página para el usuario)" if p.get("pagina") else f"- {p['componente']}: sin página conocida")
    return t or ["- ninguno"]


def _descargar(url, destino, progreso=None):
    """Descarga por partes (el driver de NVIDIA pesa ~1 GB) mostrando el avance (progreso(fracción) si se da)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    req = urllib.request.Request(url, headers={"User-Agent": "MiSistema"})
    with urllib.request.urlopen(req, timeout=120) as r, open(parcial, "wb") as f:
        total, hecho, ultimo = int(r.headers.get("Content-Length") or 0), 0, -1
        while bloque := r.read(1 << 20):
            f.write(bloque)
            hecho += len(bloque)
            if progreso and total:
                progreso(hecho / total)
            pct = hecho * 100 // total if total else -1
            if pct != ultimo and pct % 10 == 0:
                print(f"  descargando... {pct}% ({hecho >> 20} MB)", flush=True)
                ultimo = pct
    if total and hecho != total:
        raise RuntimeError(f"descarga incompleta ({hecho} de {total} bytes)")
    shutil.move(parcial, destino)
    return destino


def _firmado_por(archivo):
    ps = f"$s = Get-AuthenticodeSignature -LiteralPath '{archivo}'; \"$($s.Status)|$($s.SignerCertificate.Subject)\""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=120).stdout.strip()
    estado, _, sujeto = out.partition("|")
    return estado == "Valid", sujeto


def descargar_nvidia(v, instalada, confirmar):
    """Descarga el driver oficial, revisa la firma y abre el instalador. Devuelve el texto del resultado."""
    destino = CARPETA_DESCARGA / v["url"].rsplit("/", 1)[1]
    if not destino.exists():
        print(f"\nDescargando {v['titulo']} {v['version']} ({v['tamano']}) de nvidia.com a {destino.parent}")
        try:
            _descargar(v["url"], destino)
        except Exception as ex:
            bitacora("descargar_driver", "falló", {"driver": f"NVIDIA {v['version']}"}, instalada, ex, origen="drivers")
            return f"No se pudo descargar el driver de NVIDIA: {ex}"
    valido, sujeto = _firmado_por(destino)
    if not (valido and "NVIDIA" in sujeto.upper()):
        bitacora("descargar_driver", "falló", {"driver": f"NVIDIA {v['version']}"}, instalada,
                 f"firma no válida: {sujeto}", origen="drivers")
        return f"Descargué {destino}, pero su firma no es válida de NVIDIA ({sujeto or 'sin firma'}): NO lo abrí."
    print(f"Descargado y firmado por NVIDIA: {destino}")
    print("El instalador de NVIDIA pedirá permiso de administrador; la pantalla parpadea al instalar.")
    if not confirmar():
        bitacora("descargar_driver", "aplicado", {"driver": f"NVIDIA {v['version']}"}, instalada,
                 f"descargado en {destino}, instalador no abierto", origen="drivers")
        return f"Quedó descargado en {destino}; no abrí el instalador. Ábrelo cuando quieras."
    os.startfile(destino)
    bitacora("instalar_driver", "aplicado", {"driver": f"NVIDIA {v['version']}"}, instalada,
             f"instalador abierto: {destino}", origen="drivers")
    return f"Abrí el instalador de NVIDIA {v['version']} ({destino}). Termina los pasos en su ventana."


def resumen(e, cfg):
    """Texto para la IA: datos del escaneo + lo que dice internet de cada problema o pendiente."""
    t = ["Dispositivos con error:"]
    t += [f"- {x['nombre']}: código {x['codigo']} ({CODIGOS.get(x['codigo'], 'otro')})" for x in e["errores"]] or ["- ninguno"]
    t += ["", "Drivers instalados de los componentes principales:"]
    t += [f"- [{d['clase']}] {d['nombre']} ({d['fabricante']}): versión {d['version']}, fecha {d['fecha']}" for d in e["drivers"]]
    t += ["", "Drivers pendientes en Windows Update:"]
    t += [f"{i}. {u['titulo']} (clase {u['clase']}, fecha {u['fecha']})" for i, u in enumerate(e["pendientes"], 1)] or ["- ninguno"]
    t += ["", "Drivers del fabricante (datos oficiales, NO de internet ni inventados):"] + _texto_fabricante(e.get("fabricante"))

    d_cfg = cfg["drivers"]
    nombres = " ".join([x["nombre"] for x in e["errores"]] + [u["titulo"] for u in e["pendientes"]])
    recuerdos = memoria.contexto(nombres + " drivers", cfg)[:d_cfg["max_caracteres_memoria"]]
    if recuerdos:
        t += ["", "Lo que sabes del usuario (memoria; respeta lo que dejó así a propósito):", recuerdos]

    if cfg["internet"]["activo"]:
        corto = {**cfg, "internet": {**cfg["internet"], "max_resultados": d_cfg["resultados_por_busqueda"]}}
        # NVIDIA primero: antes de instalar hay que saber si la versión salió con fallos (pedido del usuario).
        nv = (e.get("fabricante") or {}).get("nvidia") or {}
        consultas_nv = [f"NVIDIA driver {v['version']} problems issues bugs" for v in nv.get("nuevas", [])[:3]]
        if nv.get("instalada"):
            consultas_nv.append(f"NVIDIA driver {nv['instalada']} problems issues")
        consultas = (consultas_nv + [f"{x['nombre']} error código {x['codigo']} driver" for x in e["errores"]] +
                     [f"{u['titulo']} problemas" for u in e["pendientes"]] +
                     [f"{d['nombre']} latest driver version" for d in e["drivers"] if d["clase"].upper() in ("DISPLAY", "NET")])
        for q in consultas[:d_cfg["max_busquedas"]]:
            r = web.buscar(q, corto)
            if r:
                t += ["", f"Internet sobre «{q}»:", r]
    # El contexto del modelo es de 4096 tokens: lo que pase del tope (la web, al final) se recorta.
    return "\n".join(t)[:d_cfg["max_caracteres"]]


def prompt(peticion, cfg, correccion=None, dominio="diagnostico"):
    if correccion is None or not _escaneo:
        print("  [drivers] escaneando la PC y Windows Update (sin cambiar nada; ~20-60 s)...")
        _escaneo.clear()
        _escaneo.update(escanear())
        _escaneo["texto"] = resumen(_escaneo, cfg)
        _escaneo["sensores"] = sensores.bloque_ia(cfg)  # p. ej. GPU caliente o VRAM llena pesan al decidir un driver
        print("  [drivers] revisando la salud del sistema (tareas de MiSistema, Ollama, optimización, errores de Windows)...")
        try:
            _escaneo["salud_lineas"] = salud.revisar(cfg)
            _escaneo["salud"] = "\n\nSalud del sistema (leída por código):\n" + salud.para_ia(_escaneo["salud_lineas"])
        except Exception as ex:
            _escaneo["salud_lineas"], _escaneo["salud"] = [], f"\n\nSalud del sistema: no se pudo revisar ({ex})."
    descripcion = (f"Petición del usuario:\n{peticion}\n\nDatos reales de su PC (Windows 11):\n{_escaneo['texto']}"
                   f"{_escaneo['salud']}{_escaneo['sensores']}\n\n"
                   "Para cada dispositivo con error y cada driver pendiente, di en una línea: qué pasa, "
                   "si conviene INSTALAR, ESPERAR o NO TOCAR, y por qué (cita la URL si viene de internet). "
                   "Si un driver principal tiene versión más nueva en el sitio del fabricante según internet, "
                   "dilo con el enlace. No inventes versiones que no estén en los datos. No escribas comandos.\n"
                   "NVIDIA: revisa lo que dice internet de CADA versión más nueva (y de la instalada). Si la más "
                   "nueva tiene fallos reportados (pantallas negras, crasheos, stuttering, juegos rotos), elige una "
                   "versión anterior de la lista que no los tenga, o ESPERAR si todas fallan. Termina con UNA línea "
                   "exactamente así: 'NVIDIA: INSTALAR <versión>' o 'NVIDIA: ESPERAR' o 'NVIDIA: NO TOCAR', y "
                   "antes explica qué fallos encontraste citando la URL. Si la instalada también tiene reportes, "
                   "dilo; no la llames 'estable' sin datos.\n"
                   "Salud: al final, una sección 'Salud del sistema' con cada PROBLEMA en una línea: qué arruina "
                   "(la autonomía de MiSistema o la optimización) y qué hacer (usa el comando que viene en el dato "
                   "si hay uno). Si un error de Windows apunta a un driver (video, disco, NVMe), relaciónalo con "
                   "ese driver. No inventes problemas que no estén en la lista. Usa solo URLs que aparezcan "
                   "arriba, copiadas tal cual.")
    if correccion:
        descripcion += f"\n\nTu respuesta anterior fue rechazada. Corrige esto:\n{correccion}"
    return descripcion


DRIVERS = re.compile(r"driver|controlador|nvidia.{0,30}(versi|actualiz)|actualiz.{0,40}(riesgo|conviene|segur)|"
                     r"pawnio|bluetooth|dispositivo|amarillo", re.I)
LENTA = re.compile(r"lent[ao]|por qu[eé]|traba|congela|tiron|stutter|cuello de botella", re.I)


def atajo(peticion, cfg, confirmar, dominio=None):
    """Diagnóstico = MEDIR, no opinar. Todo lo que no sea de drivers se contesta con código y sensores (salud,
    eventos, minidumps, SMART, consumo e historial de la Vigía). Los drivers sí pasan por el modelo: hay que
    sopesar reportes de fallos en internet."""
    if DRIVERS.search(peticion):
        return None
    from .. import vigia
    partes = []
    if LENTA.search(peticion):
        partes.append(sensores.reporte_consumo(cfg))
        historial = vigia.historial_texto(cfg, horas=24)
        if historial:
            partes.append(f"Historial (Vigía):\n{historial}")
    partes.append(salud.diagnostico(cfg))
    return {"agente": NOMBRE, "respuesta": "\n\n".join(partes), "aprobado": True, "intentos": 0}


def nota_verificador(cfg):
    return ("Nota: el especialista recomienda sobre drivers con datos reales del escaneo, que siguen:\n"
            f"{_escaneo.get('texto', '')}{_escaneo.get('salud', '')}{_escaneo.get('sensores', '')}\n"
            "La sección de salud debe nombrar solo problemas de la lista 'Salud del sistema' (rechaza si inventa). "
            "Apruébalo si cada recomendación cuadra con esos datos y no inventa versiones ni enlaces. "
            "Para NVIDIA debe terminar con 'NVIDIA: INSTALAR <versión>' (una de la lista oficial), "
            "'NVIDIA: ESPERAR' o 'NVIDIA: NO TOCAR'. Recházalo si dice INSTALAR una versión para la que internet "
            "reporta fallos graves sin explicarlo, o si dice que el driver está al día cuando los datos oficiales "
            "dicen que hay más nuevas. "
            "No ejecuta nada: el usuario elige después qué instalar.")


INSTALAR_PS = r"""
$quiero = @($datos)
$s = New-Object -ComObject Microsoft.Update.Session
$r = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'")
$c = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($u in $r.Updates) { if ($quiero -contains $u.Identity.UpdateID) { [void]$c.Add($u); "Instalando: $($u.Title)" } }
if ($c.Count -gt 0) {
  $d = $s.CreateUpdateDownloader(); $d.Updates = $c; [void]$d.Download()
  $i = $s.CreateUpdateInstaller(); $i.Updates = $c; $res = $i.Install()
  "Resultado: $($res.ResultCode) (2 = correcto). Reiniciar: $($res.RebootRequired)"
} else { 'Ya no están pendientes; no instalé nada.' }
"""


def instalar(ids):
    """Instala con UAC los updates de Windows Update con esos IDs (salidos del escaneo)."""
    try:
        return como_admin(PUNTO_PS + datos_ps(ids) + INSTALAR_PS)[0]
    except PermissionError:
        return "No se instaló nada (¿cancelaste el permiso de administrador?)."


def elegir(pendientes, texto):
    """'1,3' -> los IDs de esos pendientes; ignora lo que no sea un número de la lista."""
    nums = {int(n) for n in texto.replace(" ", "").split(",") if n.isdigit()}
    return [pendientes[n - 1]["id"] for n in sorted(nums) if 1 <= n <= len(pendientes)]


# 'NVIDIA: ESPERAR', '**NVIDIA GeForce RTX 4060 Ti: INSTALAR 621.40**'... (el 9B no siempre copia el formato exacto)
VEREDICTO_NV = re.compile(r"NVIDIA[^\n:]{0,40}:\s*\**\s*(INSTALAR|ESPERAR|NO TOCAR)\**\s*(?:la\s+)?(?:versi[oó]n\s+)?(\d{3}\.\d{2})?", re.I)


def veredicto_nvidia(respuesta, nv):
    """La versión que eligió la IA, solo si está en la lista oficial y es más nueva que la instalada; si no, None."""
    ms = VEREDICTO_NV.findall(respuesta)
    if not ms:  # sin el formato pedido: el último verbo de la línea que habla de NVIDIA
        for linea in respuesta.splitlines():
            if "nvidia" in linea.lower():
                v = re.findall(r"(INSTALAR|ESPERAR|NO TOCAR)(?:\s+(?:la\s+)?(?:versi[oó]n\s+)?(\d{3}\.\d{2}))?", linea)
                ms += v[-1:]
    if not ms:
        return None, "la IA no dio veredicto para NVIDIA"
    accion, version = ms[-1]
    if accion.upper() != "INSTALAR":
        return None, f"la IA dijo {accion.upper()} para NVIDIA"
    v = next((x for x in nv.get("nuevas", []) if x["version"] == version), None)
    return (v, "") if v else (None, f"la IA eligió {version or 'una versión'} que no está entre las nuevas oficiales")


ARREGLO_BT_PS = r"""
if ($datos.bt) {
  $pm = @(Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable)
  foreach ($d in Get-PnpDevice -Class Bluetooth -PresentOnly | Where-Object { $_.InstanceId -match '^(USB|PCI)\\' }) {
    foreach ($p in $pm | Where-Object { $_.InstanceName -like "$($d.InstanceId)*" -and $_.Enable }) {
      Set-CimInstance -InputObject $p -Property @{Enable=$false}
      "Ahorro de energía quitado: $($d.FriendlyName)" } } }
foreach ($n in $datos.apagar) {
  foreach ($d in Get-PnpDevice -PresentOnly -FriendlyName $n | Where-Object Status -eq 'OK') {
    Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false
    "Deshabilitado: $n" } }
"""


def nucleo_cfg():
    from .. import nucleo
    return nucleo.cargar_config()


def _si(pregunta):
    from ..consola import entrada  # sin terminal contesta No en vez de tronar
    return entrada(pregunta).strip().lower() in ("s", "si", "sí")


def _fabricante(respuesta, confirmar):
    fab = _escaneo.get("fabricante") or {}
    salida = []
    inventadas = [u for u in re.findall(r"https?://[^\s)\]'\"<>]+", respuesta)
                  if u.rstrip(".,;") not in _escaneo.get("texto", "")]
    if inventadas:  # el 9B a veces arma enlaces que no vinieron en la búsqueda (2026-12-08)
        print("\nOjo: estos enlaces NO salieron de la búsqueda, la IA los inventó; no les hagas caso:\n" +
              "\n".join(f"- {u}" for u in inventadas))
    olvidados = salud.no_mencionados(_escaneo.get("salud_lineas", []), respuesta)
    if olvidados:
        print("\nTambién encontré (la IA no los mencionó):\n" + "\n".join(f"- {x}" for x in olvidados))
    nv = fab.get("nvidia") or {}
    if nv.get("hay_nueva"):
        v, motivo = veredicto_nvidia(respuesta, nv)
        if v:
            print(f"\nNVIDIA: la IA revisó los fallos reportados y eligió {v['version']} ({v['fecha']}, {v['tamano']}); "
                  f"tienes {nv['instalada']}.")
            salida.append(descargar_nvidia(v, nv["instalada"], confirmar) if _si("¿La descargo? (s/N): ")
                          else "No descargué el driver de NVIDIA.")
        else:
            salida.append(f"NVIDIA: no descargo nada ({motivo}).")
    placa = fab.get("placa") or {}
    if placa.get("pagina"):
        print(f"\n{placa['componente']}: MSI no deja que los programas descarguen de su sitio.")
        if _si("¿Abro la página oficial de drivers de tu placa en el navegador? (s/N): "):
            os.startfile(placa["pagina"])
            salida.append(f"Abrí {placa['pagina']} (ahí están chipset, LAN, audio y Wi-Fi/BT de tu placa).")
    lineas = _escaneo.get("salud_lineas", [])
    if any("FALTA el driver PawnIO" in x or ("Tarea Sensores CPU" in x and "NO EXISTE" in x) for x in lineas):
        # PawnIO es un driver: lo instala este agente (2026-12-08, "instala los drivers que faltan").
        print("\nTemperatura del CPU: falta el driver PawnIO y/o la tarea de LibreHardwareMonitor.")
        if _si("¿Los instalo? Pide permiso de administrador y LibreHardwareMonitor ofrece PawnIO: acéptalo (s/N): "):
            from .. import nucleo
            from ..herramientas import programas
            try:
                texto, prev = programas.instalar(nucleo.cargar_config(), "librehardwaremonitor")
                bitacora("instalar_programa", "aplicado", {"programa": "librehardwaremonitor"}, None, texto, origen="drivers")
                salida.append(texto)
            except Exception as ex:
                bitacora("instalar_programa", "falló", {"programa": "librehardwaremonitor"}, None, ex, origen="drivers")
                salida.append(f"No se pudo instalar LibreHardwareMonitor/PawnIO: {ex}")
    # 2026-12-08: audífonos Bluetooth que se cortan. salud.py detecta; aquí se ofrece arreglar (UAC + s/N).
    bt = any(x.startswith("- Adaptador Bluetooth") and "ahorrar energía" in x for x in lineas)
    apagar = [n for n in (nucleo_cfg().get("salud", {}).get("deben_estar_apagados") or {})
              if any(x.startswith(f"- {n} está ENCENDIDO") for x in lineas)]
    if bt or apagar:
        print("\nBluetooth/audio: " + "; ".join((["quitar el ahorro de energía del adaptador Bluetooth"] if bt else []) +
                                                [f"deshabilitar {n}" for n in apagar]) + ".")
        if _si("¿Lo arreglo? Pide permiso de administrador (s/N): "):
            try:
                texto = como_admin(datos_ps({"bt": bt, "apagar": apagar}) + ARREGLO_BT_PS)[0]
                bitacora("arreglar_bluetooth", "aplicado", {"ahorro_bt": bt, "apagar": apagar},
                         {"ahorro_bt_estaba": bt, "encendidos": apagar}, texto, origen="drivers")
                salida.append("Bluetooth/audio:\n" + texto)
            except Exception as ex:
                bitacora("arreglar_bluetooth", "falló", {"ahorro_bt": bt, "apagar": apagar}, None, ex, origen="drivers")
                salida.append(f"No se pudo arreglar el Bluetooth/audio: {ex}")
    if salud.faltan_automaticos(lineas):
        print("\nAutonomía: faltan las tareas automáticas de MiSistema (vigía, informe, SMART).")
        if _si("¿Las reinstalo? SMART pide permiso de administrador (s/N): "):
            from .. import automaticos
            from .. import nucleo
            salida.append("Tareas automáticas:\n" + automaticos.instalar(nucleo.cargar_config()))
    return salida


def entregar(respuesta, cfg, confirmar):
    pendientes = _escaneo.get("pendientes", [])
    if not pendientes:
        print(respuesta)
        return "\n".join(["No hay drivers pendientes en Windows Update."] + _fabricante(respuesta, confirmar))
    print(respuesta + "\n\nDrivers pendientes en Windows Update:")
    for i, u in enumerate(pendientes, 1):
        print(f"  {i}. {u['titulo']}")
    from ..consola import entrada
    ids = elegir(pendientes, entrada("¿Cuáles instalo? (números separados por coma; Enter = ninguno): "))
    elegidos = [u["titulo"] for u in pendientes if u["id"] in ids]
    if not ids or not confirmar():
        if ids:
            bitacora("instalar_drivers", "cancelado", {"drivers": elegidos}, origen="drivers")
        return "\n".join(["No se instaló nada de Windows Update."] + _fabricante(respuesta, confirmar))
    # antes = los drivers que había (versión y fecha), para saber qué reemplazó la actualización
    antes = [f"[{d['clase']}] {d['nombre']} {d['version']} ({d['fecha']})" for d in _escaneo.get("drivers", [])]
    resultado = instalar(ids)
    bitacora("instalar_drivers", "aplicado", {"drivers": elegidos}, antes, resultado, origen="drivers")
    return "\n".join(["Resultado:\n" + resultado] + _fabricante(respuesta, confirmar))
