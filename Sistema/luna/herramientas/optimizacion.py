"""Optimización estilo AtlasOS, pero sobre el Windows oficial (nunca un ISO modificado).

Cada función aplica solo cambios de las listas de config.json -> windows, guarda los valores
anteriores y devuelve cómo deshacerlos. Tipo A: se aplican una vez y Windows los mantiene solo.
"""
import base64
import json
import os
import re
import subprocess

from .. import acciones
from .sistema import PUNTO_PS, como_admin, datos_ps, ps

# Cambia registro y servicios guardando lo anterior. Valor null en el registro = borrar el valor.
CAMBIOS_PS = r"""
$prevReg = @()
foreach ($r in $datos.registro) {
  $v = (Get-ItemProperty -Path $r.ruta -Name $r.nombre -ErrorAction SilentlyContinue).($r.nombre)
  $prevReg += [pscustomobject]@{ruta=$r.ruta; nombre=$r.nombre; valor=$v; tipo=$r.tipo}
  if ($null -eq $r.valor) { Remove-ItemProperty -Path $r.ruta -Name $r.nombre -ErrorAction SilentlyContinue }
  else {
    if (-not (Test-Path $r.ruta)) { New-Item -Path $r.ruta -Force | Out-Null }
    New-ItemProperty -Path $r.ruta -Name $r.nombre -Value $r.valor -PropertyType $r.tipo -Force | Out-Null
  }
  # 2026-12-29: decía «= 0» aunque Windows no dejó escribirlo (Widgets). Se vuelve a leer antes de decirlo.
  $q = (Get-ItemProperty -Path $r.ruta -Name $r.nombre -ErrorAction SilentlyContinue).($r.nombre)
  if ("$q" -eq "$($r.valor)") { "Registro: $($r.ruta)\$($r.nombre) = $($r.valor)" }
  else { "NO QUEDÓ PUESTO: $($r.ruta)\$($r.nombre). Windows no dejó cambiarlo; sigue en '$q'." }
}
$prevSrv = @{}
foreach ($p in $datos.servicios.PSObject.Properties) {
  $s = Get-Service -Name $p.Name -ErrorAction SilentlyContinue
  if (-not $s) { "Servicio $($p.Name): no existe en esta PC, lo salto."; continue }
  $prevSrv[$p.Name] = [string]$s.StartType
  if ($p.Value -eq 'Disabled') { Stop-Service -Name $p.Name -Force -ErrorAction SilentlyContinue }
  Set-Service -Name $p.Name -StartupType $p.Value
  "Servicio $($p.Name): $($s.StartType) -> $($p.Value)"
}
@{registro=@($prevReg); servicios=$prevSrv} | ConvertTo-Json -Depth 4 -Compress | Set-Content -Encoding utf8 $SalidaJson
"""


def _cambios(registro, servicios, extra=""):
    texto, prev = como_admin(PUNTO_PS + datos_ps({"registro": registro, "servicios": servicios}) + CAMBIOS_PS + extra)
    prev = prev or {"registro": [], "servicios": {}}
    if isinstance(prev["registro"], dict):  # PowerShell 5.1 convierte una lista de 1 en objeto
        prev["registro"] = [prev["registro"]]
    return texto, prev


def telemetria(cfg):
    t = cfg["windows"]["telemetria"]
    return _cambios(t["registro"], t["servicios"])


# 2026-12-17, usuario: "hay un error con msi center y las luces led". El AI Engine de MSI Center cambia de escenario
# solo (7 veces ese día) y cada cambio manda "Mystic Light:Off" por su servicio: apagaba los LED que maneja Luna
# (OpenRGB). Sin el servicio, MSI Center ya no toca las luces; LEDKeeper2 (lo abre COM para ese servicio) se cierra.
# 2026-12-18 ("hay un error con las luces LED, creo que viene de MSI Center"): con Mystic_Light_Service ya apagado,
# LightKeeperService (MSI Center\Mystic Light) volvía a abrir LEDKeeper2, que escribe al mismo controlador que OpenRGB.
# 2026-12-18 (más tarde): con los servicios apagados, una tarea programada de MSI (solo la ve un admin) volvió a abrir
# LEDKeeper2 como SYSTEM. Como admin se deshabilita esa tarea y se cierra el proceso; los nombres quedan en la bitácora.
_SIN_LEDKEEPER = ("Get-ScheduledTask | Where-Object { ($_.Actions | ForEach-Object { $_.Execute }) -match 'LEDKeeper' "
                  "-and $_.State -ne 'Disabled' } | ForEach-Object { Disable-ScheduledTask -TaskPath $_.TaskPath "
                  "-TaskName $_.TaskName | Out-Null; Write-Output \"Tarea de MSI deshabilitada: $($_.TaskPath)"
                  "$($_.TaskName)\" }\n"
                  "Stop-Process -Name LEDKeeper2 -Force -ErrorAction SilentlyContinue\n")
EXTRA_SERVICIO = {"Mystic_Light_Service": _SIN_LEDKEEPER,
                  "LightKeeperService": _SIN_LEDKEEPER,
                  # 2026-12-18 ("MSI tiene control de luces y rendimiento, quítaselo o vincúlalo con Luna"): el núcleo
                  # de MSI Center corre AI Engine y User Scenario (cambian solos rendimiento y ventiladores, peleando
                  # con FanControl y el rendimiento automático de Luna). MSI no deja vincularlo: se apaga.
                  "MSI_Center_Service": "Stop-Process -Name 'MSI.CentralServer','MSI.TerminalServer' -Force "
                                        "-ErrorAction SilentlyContinue\n"}
# Los servicios de MSI Center que pelean con Luna por las luces (en el orden en que se apagan).
SERVICIOS_LUCES_MSI = ("Mystic_Light_Service", "LightKeeperService")
# ...y por el rendimiento y los ventiladores (True Color y Game Highlights no tocan nada de eso: se quedan).
SERVICIOS_RENDIMIENTO_MSI = ("MSI_Center_Service", "MSI_Case_Service")


def servicios(cfg, nombres):
    tipos = cfg["windows"]["servicios_opcionales"]
    extra = "".join(EXTRA_SERVICIO.get(n, "") for n in nombres)
    return _cambios([], {n: tipos[n] for n in nombres}, extra)


def de_catalogo(cfg, ids):
    """Registro + servicios de los ajustes estilo AtlasOS elegidos (config windows.ajustes_juego.catalogo)."""
    w, registro, servicios_ = cfg["windows"], [], {}
    for i in ids:
        a = w["ajustes_juego"]["catalogo"][i]
        if a.get("usar") == "telemetria":
            registro += w["telemetria"]["registro"]
            servicios_.update(w["telemetria"]["servicios"])
        elif a.get("usar") == "servicios_opcionales":
            servicios_.update(w["servicios_opcionales"])
        else:
            registro += a["registro"]
            servicios_.update(a["servicios"])
    return registro, servicios_


# Se ejecuta en cada inicio de sesión con permisos altos. Solo vuelve a poner valores fijos (los de __DATOS__).
# 2026-12-29: anotaba como puesto lo que Windows no deja escribir (Widgets). Ahora vuelve a leer cada valor.
REVISAR_PS = r"""
$f = '__ARCHIVO__'
$datos = @'
__DATOS__
'@ | ConvertFrom-Json
$re = @(); $no = @()
foreach ($r in $datos.r) {
  $v = (Get-ItemProperty -Path $r[0] -Name $r[1] -ErrorAction SilentlyContinue).($r[1])
  if ("$v" -ne "$($r[2])") {
    if (-not (Test-Path $r[0])) { New-Item -Path $r[0] -Force | Out-Null }
    New-ItemProperty -Path $r[0] -Name $r[1] -Value $r[2] -PropertyType $r[3] -Force -ErrorAction SilentlyContinue | Out-Null
    $q = (Get-ItemProperty -Path $r[0] -Name $r[1] -ErrorAction SilentlyContinue).($r[1])
    if ("$q" -eq "$($r[2])") { $re += "$($r[1]): '$v' -> '$($r[2])'" } else { $no += "$($r[1]): sigue en '$q'" }
  }
}
foreach ($p in $datos.s.PSObject.Properties) {
  $s = Get-Service -Name $p.Name -ErrorAction SilentlyContinue
  if ($s -and [string]$s.StartType -ne $p.Value) {
    if ($p.Value -eq 'Disabled') { Stop-Service -Name $p.Name -Force -ErrorAction SilentlyContinue }
    $v = [string]$s.StartType
    Set-Service -Name $p.Name -StartupType $p.Value -ErrorAction SilentlyContinue
    $q = [string](Get-Service -Name $p.Name -ErrorAction SilentlyContinue).StartType
    if ($q -eq $p.Value) { $re += "servicio $($p.Name): $v -> $q" } else { $no += "servicio $($p.Name): sigue en $q" }
  }
}
if (Test-Path $f) { Remove-Item $f -Force }
[pscustomobject]@{ fecha = (Get-Date -Format s); reaplicados = @($re); no_quedaron = @($no) } | ConvertTo-Json | Out-File -Encoding utf8 $f
"""

TAREA_PS = r"""
$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless powershell -NoProfile -EncodedCommand $($datos.codificado)"
$t = New-ScheduledTaskTrigger -AtLogOn -User $datos.usuario; $t.Delay = 'PT30S'
$p = New-ScheduledTaskPrincipal -UserId $datos.usuario -LogonType Interactive -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskPath '\MiSistema\' -TaskName 'Optimizar' -Action $a -Principal $p -Settings $s -Force -Trigger $t | Out-Null
'Tarea Optimizar creada: al iniciar sesión vuelve a poner los ajustes si Windows los deshizo.'
"""

def archivo_estado(cfg):
    from .. import sensores
    return sensores.carpeta(cfg) / "optimizar.json"


def script_tarea(cfg, ids):
    registro, servicios = de_catalogo(cfg, ids)
    datos = {"r": [[x["ruta"], x["nombre"], x["valor"], x["tipo"]] for x in registro if x["valor"] is not None],
             "s": servicios}
    script = (REVISAR_PS.replace("__ARCHIVO__", str(archivo_estado(cfg)).replace("'", "''"))
              .replace("__DATOS__", json.dumps(datos, ensure_ascii=False, separators=(",", ":"))))
    return base64.b64encode(script.encode("utf-16-le")).decode()


def _tarea(cfg, ids):
    return datos_ps({"codificado": script_tarea(cfg, ids),
                     "usuario": f"{os.environ.get('USERDOMAIN', '')}\\{os.environ['USERNAME']}".lstrip("\\")}) + TAREA_PS


def como_estaba(cfg, ids):
    """(registro, servicios, sin_dato): los valores de antes de poner esos ajustes, sacados del historial. Sin historial, una
    directiva (\\Policies\\) se borra, que es como viene Windows; de lo demás no se inventa el valor: va en sin_dato."""
    from . import sistema
    antes_r, antes_s = {}, {}
    for e in sistema.historial():  # del más viejo al más nuevo: gana el último valor distinto al del ajuste
        d = e.get("deshacer")
        if e["deshecho"] or not isinstance(d, dict) or e["herramienta"] not in ("ajustes_juego", "telemetria", "servicios"):
            continue
        for r in d.get("registro") or []:
            antes_r.setdefault((r["ruta"], r["nombre"]), []).append(r["valor"])
        for s, tipo in (d.get("servicios") or {}).items():
            antes_s.setdefault(s, []).append(tipo)
    registro, servicios_ = de_catalogo(cfg, ids)
    poner_r, poner_s, sin_dato = [], {}, []
    for r in registro:
        otros = [v for v in antes_r.get((r["ruta"], r["nombre"]), []) if str(v) != str(r["valor"])]
        if otros or "\\policies\\" in r["ruta"].lower():
            poner_r.append({**r, "valor": otros[-1] if otros else None})
        else:
            sin_dato.append(r["nombre"])
    for s, tipo in servicios_.items():
        otros = [v for v in antes_s.get(s, []) if v != tipo]
        if otros:
            poner_s[s] = otros[-1]
        else:
            sin_dato.append(s)
    return poner_r, poner_s, sin_dato


def quitar_ajustes(cfg, ids):
    """Regresa SOLO esos ajustes a como estaban; la tarea Optimizar sigue cuidando los demás (2026-12-29: «vuelve a poner bing»
    proponía quitarlo otra vez, porque no había forma de regresar uno solo)."""
    from .. import metricas
    registro, servicios_, _ = como_estaba(cfg, ids)
    return _cambios(registro, servicios_, extra=_tarea(cfg, [i for i in metricas.windows_puestos(cfg) if i not in ids]))


def ajustes_juego(cfg, ids):
    """Un solo UAC: punto de restauración + ajustes (guardando lo anterior) + tarea Optimizar, que al iniciar sesión
    vuelve a poner los que Windows deshaga. Su script va DENTRO de la tarea (como SMART), no en un archivo editable."""
    from .. import metricas
    # 2026-12-29: la tarea cuida también los que ya estaban puestos; al poner uno suelto se olvidaba de los demás.
    cuida = list(dict.fromkeys([*ids, *metricas.windows_puestos(cfg)]))
    return _cambios(*de_catalogo(cfg, ids), extra=_tarea(cfg, cuida))


QUITAR_TAREA_PS = ("\nUnregister-ScheduledTask -TaskPath '\\MiSistema\\' -TaskName 'Optimizar' -Confirm:$false "
                   "-ErrorAction SilentlyContinue; 'Tarea Optimizar quitada (si existía).'\n")


def deshacer_ajustes(prev):
    """También quita la tarea Optimizar: si no, volvería a poner los ajustes en el siguiente inicio."""
    return _cambios(prev["registro"], prev["servicios"], extra=QUITAR_TAREA_PS)[0]


def deshacer_cambios(prev):
    texto, _ = _cambios(prev["registro"], prev["servicios"])
    return texto


QUITAR_APPS_PS = r"""
$quitadas = @()
foreach ($nombre in $datos) {
  $p = Get-AppxPackage -Name $nombre
  if (-not $p) { "$nombre no está instalada."; continue }
  $quitadas += [pscustomobject]@{nombre=$nombre; manifiesto="$($p.InstallLocation)\AppxManifest.xml"}
  Remove-AppxPackage -Package $p.PackageFullName
  "Quitada: $nombre"
}
ConvertTo-Json -InputObject @($quitadas) -Compress | Set-Content -Encoding utf8 $SalidaJson
"""


def apps_instaladas(cfg):
    """De la lista de apps quitables, las que de verdad están en esta PC."""
    nombres = list(cfg["windows"]["apps_quitables"])
    texto, datos = ps(datos_ps(nombres) + "ConvertTo-Json -InputObject @($datos | Where-Object { Get-AppxPackage -Name $_ }) "
                      "-Compress | Set-Content -Encoding utf8 $SalidaJson")
    return datos or []


def quitar_apps(cfg, apps):
    # Elevado solo para poder crear el punto de restauración antes; quita las apps de tu usuario.
    texto, quitadas = como_admin(PUNTO_PS + datos_ps(apps) + QUITAR_APPS_PS)
    return texto, quitadas or []


def deshacer_apps(quitadas):
    # Sin Microsoft Store (LTSC), solo se puede volver a registrar si Windows aún guarda sus archivos.
    script = datos_ps(quitadas) + r"""
foreach ($a in $datos) {
  try { Add-AppxPackage -Register $a.manifiesto -DisableDevelopmentMode -ErrorAction Stop; "Restaurada: $($a.nombre)" }
  catch { "No se pudo restaurar $($a.nombre): Windows ya borró sus archivos." }
}"""
    return ps(script)[0]


def plan_activo():
    resultado = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True)
    if resultado.returncode:
        return None
    guid = re.search(rb"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", resultado.stdout, re.I)
    return guid[0].decode("ascii") if guid else None


def plan_energia(cfg, modo):
    guid = plan_activo()
    c = cfg["acciones"]["perfil_juego"]
    if modo == "ahorro":  # 2026-12-16: Economizador cuando la PC lleva rato casi sin uso
        if not c.get("plan_ahorro"):
            raise RuntimeError("No hay plan_ahorro en la configuración.")
        subprocess.run(["powercfg", "/setactive", c["plan_ahorro"]], check=True)
        return "Plan de energía: Economizador.", {"plan": guid}
    return acciones.perfil_juego(cfg, modo == "juego"), {"plan": guid}


def deshacer_plan(prev):
    subprocess.run(["powercfg", "/setactive", prev["plan"]], check=True)
    return "Plan de energía restaurado."
