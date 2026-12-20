"""Drivers oficiales y estables (2026-12-16, primer arranque; usuario eligió "Oficiales y estables").

Windows Update ofrece, para ESTE equipo, los drivers firmados (WHQL) que el fabricante publicó para su modelo: esa
es "la mejor versión para el equipo", no siempre la más nueva. Regla en código: nunca instala un driver de video
más VIEJO que el que ya tiene (Windows Update a veces ofrece uno anterior al que instaló NVIDIA/AMD).
Las apps de los fabricantes (Intel DSA, Dell/Lenovo/HP en laptops) las instala primer_arranque.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .herramientas.sistema import bitacora, como_admin, ps

BUSCAR_PS = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$r = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver' and IsHidden=0")
$SalidaJson = @($r.Updates | ForEach-Object { @{ id = $_.Identity.UpdateID; titulo = $_.Title;
  clase = "$($_.DriverClass)"; fecha = "$($_.DriverVerDate.ToString('yyyy-MM-dd'))"; modelo = "$($_.DriverModel)";
  fabricante = "$($_.DriverManufacturer)" } })
"Encontré $($SalidaJson.Count) driver(s)."
"""

INSTALAR_PS = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$r = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver' and IsHidden=0")
$lista = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($u in $r.Updates) { if ($datos -contains $u.Identity.UpdateID) { $u.AcceptEulas(); [void]$lista.Add($u) } }
if ($lista.Count -eq 0) { $SalidaJson = @{ instalados = @(); reiniciar = $false }; 'Nada que instalar.'; return }
$d = $s.CreateUpdateDownloader(); $d.Updates = $lista; [void]$d.Download()
$i = $s.CreateUpdateInstaller(); $i.Updates = $lista; $res = $i.Install()
$ok = @(); for ($k = 0; $k -lt $lista.Count; $k++) { if ($res.GetUpdateResult($k).ResultCode -eq 2) { $ok += $lista.Item($k).Title } }
$SalidaJson = @{ instalados = $ok; reiniciar = [bool]$res.RebootRequired }
"Instalados $($ok.Count) de $($lista.Count)."
"""


def _fecha(texto):
    for f in ("%Y-%m-%d", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(texto.strip()[:19], f)
        except (ValueError, AttributeError):
            continue
    return None


def elegir(ofrecidos, gpus):
    """(instalar, saltados). Un driver de video solo si es más nuevo que el de la tarjeta que ya tiene. El de video
    de NVIDIA nunca sale de Windows Update: se baja de nvidia.com después de investigarlo (nvidia())."""
    fechas_gpu = [f for f in (_fecha(g.get("fecha", "")) for g in gpus) if f]
    con_nvidia = any("nvidia" in (g.get("nombre") or "").lower() for g in gpus)
    instalar, saltados = [], []
    for d in ofrecidos:
        if con_nvidia and d.get("clase", "").lower() == "display" and "nvidia" in (
                d.get("fabricante", "") + d.get("titulo", "")).lower():
            saltados.append((d, "el de NVIDIA se baja de nvidia.com tras investigarlo"))
            continue
        if d.get("clase", "").lower() == "display" and fechas_gpu:
            nueva = _fecha(d.get("fecha", ""))
            if not nueva or nueva <= max(fechas_gpu):
                saltados.append((d, "es igual o más viejo que el driver de video que ya tienes"))
                continue
        instalar.append(d)
    return instalar, saltados


def _datos(ids):
    lista = ",".join("'" + i.replace("'", "") + "'" for i in ids)
    return f"$datos = @({lista})\n"


def buscar(admin=True):
    _, datos = (ps if admin else como_admin)(BUSCAR_PS)
    return [datos] if isinstance(datos, dict) else (datos or [])


def instalar(drivers, admin=True):
    if not drivers:
        return {"instalados": [], "reiniciar": False}
    _, r = (ps if admin else como_admin)(_datos([d["id"] for d in drivers]) + INSTALAR_PS)
    r = r or {}
    inst = r.get("instalados") or []
    return {"instalados": [inst] if isinstance(inst, str) else inst, "reiniciar": bool(r.get("reiniciar"))}


def texto(ofrecidos, saltados, resultado):
    if not ofrecidos:
        return "Los drivers ya están al día con lo que Windows Update tiene para este equipo."
    t = f"Instalé {len(resultado['instalados'])} driver(s) oficiales"
    if saltados:
        t += f"; no instalé {len(saltados)} porque eran más viejos que los que ya tenías"
    return t + (". Hay que reiniciar para terminar." if resultado["reiniciar"] else ".")



INF_PS = r"""
$ErrorActionPreference = 'Stop'
$archivoSalida = $SalidaJson
function Inventario {
    $mapa = @{}
    foreach ($d in Get-CimInstance Win32_PnPSignedDriver) {
        if ($d.DeviceID) { $mapa[$d.DeviceID] = $d }
    }
    return $mapa
}
$antes = Inventario
& "$env:windir\System32\pnputil.exe" /add-driver $datos.ruta /install
$codigo = $LASTEXITCODE
$cambios = @()
if ($codigo -in 0, 3010) {
    foreach ($d in (Inventario).Values) {
        $previo = $antes[$d.DeviceID]
        if (!$previo -or $previo.InfName -ne $d.InfName -or $previo.DriverVersion -ne $d.DriverVersion) {
            $cambios += @{ id = $d.DeviceID; nombre = $d.DeviceName; version = $d.DriverVersion;
                          proveedor = $d.DriverProviderName; firmado = [bool]$d.IsSigned }
        }
    }
}
@{ codigo = $codigo; dispositivos = $cambios } | ConvertTo-Json -Depth 4 |
    Set-Content -LiteralPath $archivoSalida -Encoding UTF8
"""


def instalar_inf(archivo):
    """Aplica los ajustes del paquete con PnPUtil y configura los modelos con integración propia."""
    from pathlib import Path
    import subprocess
    from .herramientas.sistema import datos_ps

    ruta = Path(archivo).expanduser().resolve()
    if ruta.suffix.casefold() != ".inf" or not ruta.is_file():
        return "Indica un archivo .inf de un paquete de controlador extraído."
    try:
        salida, resultado = como_admin(datos_ps({"ruta": str(ruta)}) + INF_PS)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return f"No se pudo aplicar el paquete {ruta.name}: {e}"
    if not resultado or resultado.get("codigo") not in (0, 3010):
        return f"Windows no confirmó la aplicación de {ruta.name}.\n{salida}".rstrip()
    dispositivos = resultado.get("dispositivos") or []
    lineas = [f"Windows procesó {ruta.name} para los dispositivos compatibles según su clasificación."]
    if not dispositivos:
        lineas.append("El inventario no registró cambios de controlador.")
    for d in dispositivos:
        nombre = d.get("nombre") or d["id"]
        firma = "firmado" if d.get("firmado") else "firma sin confirmar"
        lineas.append(f"{nombre}: {d.get('proveedor')}, versión {d.get('version')} ({firma}).")
    if resultado["codigo"] == 3010:
        lineas.append("Windows indicó que hace falta reiniciar para terminar.")
    elif any("VID_3151&PID_502D" in d["id"].upper() and d.get("firmado") for d in dispositivos):
        from . import vhub_teclado
        try:
            lineas.append(vhub_teclado.configurar())
        except OSError as e:
            lineas.append(f"El Neon75 HE todavía requiere configuración: {e}")
    return "\n".join(lineas)


# ---------------------------------------------------------------- NVIDIA: de nvidia.com, investigado antes
# 2026-12-16, usuario: "los drivers de nvidia descárgalos desde nvidia; antes de descargarlos Luna investiga si son
# buenos o tienen fallos".
class VeredictoNvidia(BaseModel):
    decision: Literal["INSTALAR", "ESPERAR"]
    version: str = Field("", description="la versión a instalar, copiada de la lista (vacío si ESPERAR)")
    motivo: str = Field(description="qué fallos se reportaron de cada versión y por qué eliges así; cita la URL")


def investigar_nvidia(cfg, nv, buscar=None, preguntar=None):
    """(versión elegida o None, motivo). La IA lee lo que dice internet de cada versión más nueva (y la instalada);
    el código solo acepta una versión de la lista oficial de NVIDIA."""
    from . import nucleo, web
    buscar = buscar or (lambda q: web.buscar(q, cfg))
    nuevas = nv.get("nuevas", [])[:3]
    if not nuevas:
        return None, f"Ya tiene la más nueva de nvidia.com ({nv.get('instalada')})."
    partes = []
    for v in nuevas + [{"version": nv["instalada"], "fecha": "instalada"}]:
        try:
            r = buscar(f"NVIDIA driver {v['version']} problems issues bugs crash black screen")
        except Exception as ex:  # noqa: BLE001 - sin internet no se instala a ciegas
            r = ""
            partes.append(f"[{v['version']}] no se pudo buscar ({ex})")
        partes.append(f"Internet sobre NVIDIA {v['version']} ({v['fecha']}):\n{(r or 'sin resultados')[:900]}")
    if not any("sin resultados" not in p and "no se pudo" not in p for p in partes):
        return None, "No pude investigar las versiones en internet; no instalo un driver a ciegas."
    lista = ", ".join(f"{v['version']} ({v['fecha']})" for v in nuevas)
    prompt = (f"Tarjeta {nv['componente']}, driver instalado {nv['instalada']}. Versiones más nuevas oficiales de "
              f"nvidia.com: {lista}.\n\n" + "\n\n".join(partes) + "\n\nDecide: INSTALAR la versión MÁS NUEVA de la "
              "lista que NO tenga fallos graves reportados (pantallas negras, crasheos, stuttering, juegos rotos, "
              "sobrecalentamiento); si todas los tienen o no hay datos claros, ESPERAR. Copia la versión tal cual.")
    preguntar = preguntar or (lambda p: nucleo.chat_json(cfg, cfg["agentes"]["optimizacion"]["modelo"],
                                                          [{"role": "user", "content": p}], VeredictoNvidia,
                                                          temperatura=0))
    v = preguntar(prompt)
    if v.decision == "INSTALAR" and v.version.strip() in {x["version"] for x in nuevas}:
        return next(x for x in nuevas if x["version"] == v.version.strip()), v.motivo
    if v.decision == "INSTALAR":
        return None, f"La IA eligió {v.version!r}, que no está en la lista oficial; no instalo nada."
    return None, v.motivo


def nvidia(cfg, avance=None, admin=True):
    """Investiga, descarga de nvidia.com, revisa la firma de NVIDIA e instala en silencio. Devuelve texto."""
    from .agentes import diagnostico
    nv = diagnostico._nvidia()
    if not nv:
        return "No hay tarjeta NVIDIA."
    if nv.get("error"):
        return f"{nv['componente']}: {nv['error']}"
    if avance:
        avance(0.05, "Investigando en internet si los drivers nuevos de NVIDIA tienen fallos")
    v, motivo = investigar_nvidia(cfg, nv)
    if not v:
        bitacora("driver_nvidia", "cancelado", {"instalada": nv["instalada"]}, None, motivo, origen="primer arranque")
        return f"NVIDIA: me quedo con {nv['instalada']}. {motivo}"
    destino = diagnostico.CARPETA_DESCARGA / v["url"].rsplit("/", 1)[1]
    if not destino.exists():
        diagnostico._descargar(v["url"], destino, (lambda f: avance(0.1 + 0.6 * f, f"Descargando NVIDIA {v['version']}"
                                                                    " de nvidia.com")) if avance else None)
    valido, sujeto = diagnostico._firmado_por(destino)
    if not (valido and "NVIDIA" in sujeto.upper()):
        return f"Descargué {destino}, pero no está firmado por NVIDIA ({sujeto or 'sin firma'}): NO lo instalé."
    if avance:
        avance(0.75, f"Instalando NVIDIA {v['version']} (la pantalla puede parpadear)")
    (ps if admin else como_admin)(f"Start-Process -FilePath '{destino}' -ArgumentList '-s','-noreboot','-noeula' -Wait")
    bitacora("instalar_driver", "aplicado", {"driver": f"NVIDIA {v['version']}"}, nv["instalada"], motivo,
             origen="primer arranque")
    return f"NVIDIA {v['version']} instalado desde nvidia.com (antes {nv['instalada']}). Por qué: {motivo}"


