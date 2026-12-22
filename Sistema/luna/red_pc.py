"""La red del lado de la PC (2026-12-22, usuario: "aumentar su velocidad"): el servidor DNS y los ahorros de energía del cable.

No sube los megas contratados: el DNS acelera el ABRIR páginas y conectarse, y sin los ahorros el cable no se duerme entre
paquetes. Todo se mide antes, se comprueba después y se regresa solo si la PC se queda sin internet."""
import random
import socket
import statistics
import struct
import time

from .herramientas.sistema import como_admin, datos_ps, ps

DNS = {"cloudflare": ("1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"),
       "google": ("8.8.8.8", "8.8.4.4", "2001:4860:4860::8888", "2001:4860:4860::8844"),
       "quad9": ("9.9.9.9", "149.112.112.112", "2620:fe::fe", "2620:fe::9")}
SITIOS = ("wikipedia.org", "github.com", "twitch.tv", "epicgames.com", "spotify.com", "youtube.com", "roblox.com", "minecraft.net")
AHORROS = ("*EEE", "AdvancedEEE", "EnableGreenEthernet", "PowerSavingMode", "GigaLite")

LEER_PS = r"""
$i = (Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1).InterfaceIndex
$a = Get-NetAdapter -InterfaceIndex $i -ErrorAction Stop
$base = 'HKLM:\SYSTEM\CurrentControlSet\Services\{0}\Parameters\Interfaces\' + $a.InterfaceGuid
$fijo = @('Tcpip','Tcpip6') | ForEach-Object { "$((Get-ItemProperty ($base -f $_) -ErrorAction SilentlyContinue).NameServer)" }
$ah = @{}
$todos = Get-NetAdapterAdvancedProperty -Name $a.Name -ErrorAction SilentlyContinue
foreach ($k in $datos.ahorros) { $p = $todos | Where-Object { $_.RegistryKeyword -eq $k }  # «*EEE» como comodín tomaba también AdvancedEEE
  if ($p) { $ah[$k] = "$($p.RegistryValue)" } }
@{ nombre = $a.Name; indice = $i; velocidad = "$($a.LinkSpeed)"; cable = ($a.PhysicalMediaType -eq '802.3'); dns4 = $fijo[0]; dns6 = $fijo[1]
   usa = @((Get-DnsClientServerAddress -InterfaceIndex $i -AddressFamily IPv4).ServerAddresses); ahorros = $ah
} | ConvertTo-Json -Compress | Out-File -Encoding utf8 $SalidaJson
"""

PONER_PS = r"""
$n = $datos.nombre
foreach ($p in $datos.ahorros.PSObject.Properties) {
  Get-NetAdapterAdvancedProperty -Name $n | Where-Object { $_.RegistryKeyword -eq $p.Name } |
    Set-NetAdapterAdvancedProperty -RegistryValue $p.Value -NoRestart }
if ($datos.reiniciar) { Restart-NetAdapter -Name $n -Confirm:$false; Start-Sleep 6 }
if ($datos.cambiar_dns) {
  Set-DnsClientServerAddress -InterfaceAlias $n -ResetServerAddresses
  $s = @($datos.dns | Where-Object { $_ })
  if ($s.Count) { Set-DnsClientServerAddress -InterfaceAlias $n -ServerAddresses $s }
  Clear-DnsClientCache
}
'hecho'
"""


def leer():
    texto, d = ps(datos_ps({"ahorros": AHORROS}) + LEER_PS)
    if not d:
        raise RuntimeError("no pude leer la tarjeta de red: " + texto[-200:])
    return d


def consulta_dns(servidor, nombre, espera=1.0):
    """ms que tarda ese servidor en contestar, o None."""
    ident = random.randrange(65536)
    paquete = struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + b"".join(
        bytes([len(p)]) + p.encode("ascii") for p in nombre.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(espera)
        inicio = time.perf_counter()
        try:
            s.sendto(paquete, (servidor, 53))
            r = s.recv(1500)
        except OSError:
            return None
        bien = len(r) >= 12 and r[:2] == paquete[:2] and r[3] & 15 == 0
        return (time.perf_counter() - inicio) * 1000 if bien else None


def medir_dns(actuales):
    """{nombre: mediana ms}. El que falla dos o más veces no se cuenta."""
    salida = {}
    for nombre, servidor in [("el de ahora", actuales[0] if actuales else None)] + [(k, v[0]) for k, v in DNS.items()]:
        if not servidor:
            continue
        t = [consulta_dns(servidor, s) for s in SITIOS]
        buenas = [x for x in t if x is not None]
        if len(buenas) >= len(SITIOS) - 1:
            salida[nombre] = round(statistics.median(buenas), 1)
    return salida


def validar(args):
    if not args or set(args) - {"dns", "ahorro"}:
        return "red_pc lleva dns y/o ahorro."
    if "dns" in args and args["dns"] not in ("automatico", *DNS):
        return f"dns debe ser automatico, {', '.join(DNS)}."
    if "ahorro" in args and not isinstance(args["ahorro"], bool):
        return "ahorro debe ser true o false."
    return None


def _hay_internet(intentos=15):
    for _ in range(intentos):
        try:
            with socket.create_connection((socket.gethostbyname("github.com"), 443), 2):
                return True
        except OSError:
            time.sleep(1)
    return False


def _poner(nombre, ahorros, dns, cambiar_dns):
    return como_admin(datos_ps({"nombre": nombre, "ahorros": ahorros, "reiniciar": bool(ahorros), "dns": dns,
                                "cambiar_dns": cambiar_dns}) + PONER_PS)[0]


def _ip(texto):
    return [x for x in (texto or "").replace(",", " ").split() if x]


def aplicar(cfg, args):
    from . import red_router
    if red_router.en_partida_o_directo(cfg):
        raise RuntimeError("hay un juego o un directo abierto y esto corta la red unos segundos; pídemelo al terminar")
    d = leer()
    ahorros = {}
    if "ahorro" in args:
        if not d["cable"]:
            raise RuntimeError("estás por Wi-Fi: esos ahorros son del cable")
        quiere = "1" if args["ahorro"] else "0"
        # Al regresar el ahorro no se enciende AdvancedEEE: venía apagado de fábrica.
        ahorros = {k: quiere for k, v in d["ahorros"].items() if v != quiere and not (args["ahorro"] and k == "AdvancedEEE")}
    dns = [] if args.get("dns") == "automatico" else list(DNS.get(args.get("dns"), ()))
    prev = {"nombre": d["nombre"], "ahorros": {k: d["ahorros"][k] for k in ahorros}, "cambio_dns": "dns" in args,
            "dns": _ip(d["dns4"]) + _ip(d["dns6"])}
    if not ahorros and "dns" not in args:
        return "La red ya estaba así: no cambié nada.", None
    salida = _poner(d["nombre"], ahorros, dns, "dns" in args)
    if not _hay_internet():
        deshacer(cfg, prev)
        raise RuntimeError("la PC se quedó sin internet con ese cambio y lo regresé. " + salida[-150:])
    ahora = leer()
    mal = [k for k, v in ahorros.items() if ahora["ahorros"].get(k) != v]
    if mal or (dns and dns[0] not in ahora["usa"]):
        deshacer(cfg, prev)
        raise RuntimeError("Windows no conservó el cambio y lo regresé: " + (", ".join(mal) or "DNS"))
    hecho = ([f"DNS: {args['dns']}"] if "dns" in args else []) + (
        [f"{len(ahorros)} ahorros de energía del cable " + ("encendidos" if args["ahorro"] else "apagados")] if ahorros else [])
    return "Listo: " + "; ".join(hecho) + ". Internet responde bien.", prev


def deshacer(cfg, prev):
    _poner(prev["nombre"], prev["ahorros"], prev["dns"], prev["cambio_dns"])
    return "La red de la PC volvió a como estaba."


def resumen(medir=True):
    d = leer()
    tiempos = medir_dns(d["usa"]) if medir else {}
    lineas = [f"Conexión: {'cable' if d['cable'] else 'Wi-Fi'} a {d['velocidad']}. DNS "
              + ("elegido a mano" if d["dns4"] else "automático (el del proveedor)") + "."]
    if tiempos:
        lineas.append("DNS medidos (menos es mejor): " + ", ".join(f"{k} {v} ms" for k, v in sorted(tiempos.items(), key=lambda x: x[1])))
    encendidos = [k.strip("*") for k, v in d["ahorros"].items() if v == "1"]
    if d["cable"]:
        lineas.append("Ahorros de energía del cable encendidos: " + (", ".join(encendidos) or "ninguno"))
    return "\n".join(lineas)
