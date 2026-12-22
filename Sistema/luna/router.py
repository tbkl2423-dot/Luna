"""Luna entra al router del usuario y cambia sus ajustes (2026-12-22, usuario: "que se conecte al router y lo pueda modificar").

- La clave la escribe el usuario en SU ventana (`python -m luna.router`); se guarda cifrada con su sesión de Windows (DPAPI)
  y solo se manda al mismo router (misma dirección MAC). El modelo nunca la ve.
- Lee las páginas del router y sus formularios: no supone la marca. Solo se cambian ajustes de velocidad (canal, ancho,
  WMM/QoS, UPnP...). Claves, firewall, puertos, internet del proveedor, reinicio y firmware quedan fuera SIEMPRE.
- Cada cambio se vuelve a leer: si el router no lo conservó, se dice."""
import base64
import ctypes
import ctypes.wintypes as wt
import http.cookiejar
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from . import nucleo, red_router, rutas, sensores

MAX_PAGINAS = 45
# Un enlace GET así puede reiniciar, borrar o cerrar la sesión: ni se abre.
NO_ABRIR = re.compile(r"log_?out|salir|reboot|restart|reset|restore|backup|default|factory|firmware|upgrade|update|delete|remove|"
                      r"clear|diag|ping|trace|disconnect|release|renew|\.(?:cfg|bin|css|js|gif|jpe?g|png|bmp|ico)(?:$|\?)", re.I)
PROHIBIDO = re.compile(r"pass|contrase|clave|user|usuario|key|psk|wep|\bpin\b|wps|radius|secret|reset|restore|factory|reboot|firmware|"
                       r"upgrade|remote|remot|telnet|ssh|snmp|firewall|dmz|forward|trigger|filter|parental|wan|mac|ssid|gateway|"
                       r"subnet|dhcp|addr|\bip\b|vpn|ipsec|pptp|access|encrypt|cifrad|securi|segurid|wpa", re.I)
PERMITIDO = re.compile(r"chan|canal|bandwidth|ancho|width|side_?band|qos|wmm|wme|upnp|preamble|beacon|802\.?11|11[nac]|nmode|gmode|"
                       r"phy_?mode|wireless ?mode|mimo|beamform|output ?power|tx ?power|potencia|airtime|aggreg|guard|interval|rate|dtim|"
                       r"fragment|rts|prioriz|priority", re.I)
DATOS_UTILES = re.compile(r"model|hardware|software|firmware|downstream|upstream|snr|dbmv|docsis|channel|canal|link|uptime|velocidad|speed", re.I)


class ErrorRouter(RuntimeError):
    pass


# ---------------------------------------------------------------- clave cifrada
class _Blob(ctypes.Structure):
    _fields_ = [("largo", wt.DWORD), ("datos", ctypes.POINTER(ctypes.c_char))]


def _dpapi(datos, abrir=False):
    entrada, salida = _Blob(len(datos), ctypes.create_string_buffer(datos, len(datos))), _Blob()
    f = ctypes.windll.crypt32.CryptUnprotectData if abrir else ctypes.windll.crypt32.CryptProtectData
    if not f(ctypes.byref(entrada), None, None, None, None, 1, ctypes.byref(salida)):
        raise ErrorRouter("Windows no pudo " + ("abrir" if abrir else "cifrar") + " la clave guardada")
    try:
        return ctypes.string_at(salida.datos, salida.largo)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(salida.datos, ctypes.c_void_p))


def _ruta(cfg, nombre):
    return sensores.carpeta(cfg) / nombre


def mac_de(ip):
    r = subprocess.run(["arp", "-a", ip], capture_output=True, text=True, errors="replace", timeout=10, creationflags=sensores.SIN_VENTANA)
    m = re.search(rf"{re.escape(ip)}\s+((?:[0-9a-f]{{2}}-){{5}}[0-9a-f]{{2}})", r.stdout, re.I)
    return m[1].lower() if m else ""


def guardar_clave(cfg, ip, usuario, clave):
    dato = base64.b64encode(_dpapi(json.dumps([usuario, clave]).encode("utf-8"))).decode()
    _ruta(cfg, "router_clave.json").write_text(json.dumps({"ip": ip, "mac": mac_de(ip), "dato": dato}), encoding="utf-8")


def hay_clave(cfg):
    return _ruta(cfg, "router_clave.json").is_file()


def _clave(cfg):
    try:
        d = json.loads(_ruta(cfg, "router_clave.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ErrorRouter("todavía no estoy conectada al router") from None
    ip = red_router.puerta_enlace()
    if ip != d["ip"] or not d["mac"] or mac_de(ip) != d["mac"]:  # otra red: la clave no sale de aquí
        raise ErrorRouter("este no es el router donde guardaste la clave: no se la mando")
    return ip, *json.loads(_dpapi(base64.b64decode(d["dato"]), abrir=True))


# ---------------------------------------------------------------- leer sus páginas
class Pagina(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.formas, self.enlaces, self.texto = [], [], []
        self._forma = self._select = self._opcion = None
        self._cerca, self._mudo = "", 0
        # muchos arman el menú o redirigen con JavaScript: sus páginas van entre comillas
        self.enlaces += re.findall(r"""["']([\w./-]+\.(?:asp|html?|php|cgi|lp))["']""", html, re.I)
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, a):
        a = {k: v or "" for k, v in a}
        if tag in ("script", "style"):
            self._mudo += 1
        elif tag in ("a", "area", "frame", "iframe") and (a.get("href") or a.get("src")):
            self.enlaces.append(a.get("href") or a.get("src"))
        elif tag == "form":
            self._forma = {"accion": a.get("action", ""), "metodo": a.get("method", "get").lower(), "campos": []}
            self.formas.append(self._forma)
        elif self._forma is not None and tag == "input" and a.get("name"):
            tipo = a.get("type", "text").lower()
            self._forma["campos"].append({"nombre": a["name"], "tipo": tipo, "valor": a.get("value", "on" if tipo in ("checkbox", "radio") else ""),
                                          "marcado": "checked" in a, "etiqueta": self._cerca[-60:].strip(),
                                          "apagado": "disabled" in a})
        elif self._forma is not None and tag == "select" and a.get("name"):
            self._select = {"nombre": a["name"], "tipo": "select", "valor": None, "opciones": [], "etiqueta": self._cerca[-60:].strip(),
                            "apagado": "disabled" in a}
            self._forma["campos"].append(self._select)
        elif tag == "option" and self._select is not None:
            self._opcion = [a.get("value"), ""]
            self._select["opciones"].append(self._opcion)
            if "selected" in a or self._select["valor"] is None:
                self._select["_puesta"] = self._opcion
                self._select["valor"] = ""
        if tag in ("tr", "br", "p", "div"):
            self.texto.append("\n")
            self._cerca = ""

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._mudo = max(0, self._mudo - 1)
        elif tag == "form":
            self._forma = None
        elif tag == "select" and self._select is not None:
            for o in self._select["opciones"]:
                o[1] = o[1].strip()
                o[0] = o[1] if o[0] is None else o[0]
            puesta = self._select.pop("_puesta", None)
            self._select["valor"] = puesta[0] if puesta else ""
            self._select = self._opcion = None

    def handle_data(self, d):
        if self._mudo:
            return
        if self._opcion is not None:
            self._opcion[1] += d
        elif d.strip():
            self.texto.append(" " + d.strip())
            self._cerca += " " + d.strip()

    def renglones(self):
        return [r for x in "".join(self.texto).split("\n") if (r := " ".join(x.split()))]


def es_login(p):
    return any(c["tipo"] == "password" for f in p.formas for c in f["campos"]) and len(p.formas) == 1 and sum(
        c["tipo"] not in ("submit", "hidden", "button") for c in p.formas[0]["campos"]) <= 3


def enviar_de(forma, cambios=None, boton=True):
    """Lo que mandaría el navegador con esos cambios."""
    cambios, salida, botones = cambios or {}, [], []
    for c in forma["campos"]:
        n, tipo = c["nombre"], c["tipo"]
        if tipo in ("submit", "button", "reset", "image", "file"):
            if tipo == "submit":
                botones.append((n, c["valor"]))
            continue
        if c.get("apagado"):
            continue
        if tipo == "radio":
            if (str(cambios[n]) == c["valor"]) if n in cambios else c["marcado"]:
                salida.append((n, c["valor"]))
        elif tipo == "checkbox":
            if cambios.get(n, c["marcado"]) is True:
                salida.append((n, c["valor"]))
        else:
            salida.append((n, str(cambios.get(n, c["valor"]))))
    if boton and len(botones) == 1:
        salida.append(botones[0])
    return salida


class Sesion:
    def __init__(self, ip, usuario, clave):
        self.ip = ip
        self.base = f"http://{ip}/"
        gestor = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        gestor.add_password(None, self.base, usuario, clave)  # los que piden la clave sin formulario
        self._abrir = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SoloEsteRouter(ip), urllib.request.HTTPCookieProcessor(
            http.cookiejar.CookieJar()), urllib.request.HTTPBasicAuthHandler(gestor), urllib.request.HTTPDigestAuthHandler(gestor)).open
        url, p = self.ver(self.base)
        if es_login(p):
            campos, puesto = p.formas[0]["campos"], {}
            for c in campos:
                if c["tipo"] == "password":
                    puesto[c["nombre"]] = clave
                elif c["tipo"] not in ("hidden", "submit", "button", "checkbox", "radio", "select"):
                    puesto[c["nombre"]] = usuario
            url, p = self.ver(urllib.parse.urljoin(url, p.formas[0]["accion"]), enviar_de(p.formas[0], puesto), antes=url)
            if es_login(p):
                url, p = self.ver(self.base)
            if es_login(p):
                raise ErrorRouter("el router no aceptó ese usuario y clave")
        self.inicio = [(url, p)]
        if url != self.base:  # la página que sale al entrar a veces no trae el menú
            self.inicio.append(self.ver(self.base))

    def ver(self, url, datos=None, antes=None):
        pedido = urllib.request.Request(url, headers={"Referer": antes or self.base},
                                        data=None if datos is None else urllib.parse.urlencode(datos).encode())
        try:
            with self._abrir(pedido, timeout=12) as r:
                cuerpo = r.read(600_000)
                return r.geturl(), Pagina(cuerpo.decode(r.headers.get_content_charset() or "utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise ErrorRouter("el router no aceptó ese usuario y clave" if e.code in (401, 403) else f"el router contestó {e.code}") from None
        except OSError as e:
            raise ErrorRouter(f"el router no contestó ({e})") from None

    def recorrer(self):
        """{ruta: Pagina} siguiendo sus menús, solo con GET y sin tocar nada peligroso."""
        vistas, cola = {}, list(self.inicio)
        pedidas = {urllib.parse.urlsplit(u).path for u, _ in cola}
        while cola and len(vistas) < MAX_PAGINAS:
            url, p = cola.pop(0)
            vistas[urllib.parse.urlsplit(url).path or "/"] = p
            for e in p.enlaces:
                destino = urllib.parse.urlsplit(urllib.parse.urljoin(url, e))
                if (destino.scheme != "http" or destino.hostname != self.ip or destino.query or destino.path in pedidas
                        or "goform" in destino.path.lower() or NO_ABRIR.search(destino.path)):
                    continue
                pedidas.add(destino.path)
                try:
                    cola.append(self.ver(destino.geturl(), antes=url))
                except ErrorRouter:
                    continue
        return vistas


class _SoloEsteRouter(urllib.request.HTTPRedirectHandler):
    """Un redireccionamiento a otro sitio no se sigue: ahí iría la sesión."""

    def __init__(self, ip):
        self.ip = ip

    def redirect_request(self, req, fp, code, msg, headers, nueva):
        if urllib.parse.urlsplit(nueva).hostname != self.ip:
            raise ErrorRouter("el router quiso mandarme a otra dirección")
        return super().redirect_request(req, fp, code, msg, headers, nueva)


def ajustables(paginas):
    """{"/pagina.asp::campo": {valor, opciones, etiqueta}} solo de velocidad."""
    salida = {}
    for ruta, p in paginas.items():
        for i, f in enumerate(p.formas):
            if f["metodo"] != "post":
                continue
            for c in f["campos"]:
                nombre = f"{c['nombre']} {c['etiqueta']}"
                if c["tipo"] in ("hidden", "password", "submit", "button", "reset", "file", "image", "text") or c.get("apagado"):
                    continue  # los de texto libre no tienen una lista de valores buenos: no se tocan
                if PROHIBIDO.search(c["nombre"]) or PROHIBIDO.search(c["etiqueta"]) or not PERMITIDO.search(nombre):
                    continue
                d = salida.setdefault(f"{ruta}::{c['nombre']}", {"forma": i, "tipo": c["tipo"], "etiqueta": c["etiqueta"],
                                                                 "valor": None, "opciones": []})
                if c["tipo"] == "checkbox":
                    d["valor"], d["opciones"] = c["marcado"], [True, False]
                elif c["tipo"] == "radio":
                    d["opciones"].append(c["valor"])
                    d["valor"] = c["valor"] if c["marcado"] else d["valor"]
                else:
                    d["valor"], d["opciones"] = c["valor"], [o[0] for o in c["opciones"]]
                    d["nombres"] = {o[0]: o[1] for o in c["opciones"]}
    return salida


def leer(cfg):
    """Entra, recorre y guarda lo visto (sin claves) para el manual."""
    s = Sesion(*_clave(cfg))
    paginas = s.recorrer()
    datos = []
    for p in paginas.values():
        datos += [r[:160] for r in p.renglones() if DATOS_UTILES.search(r) and re.search(r"\d", r) and not re.search(r"pass|key|psk|ssid", r, re.I)]
    foto = {"paginas": len(paginas), "ajustes": ajustables(paginas), "datos": list(dict.fromkeys(datos))[:60]}
    _ruta(cfg, "router_visto.json").write_text(json.dumps(foto, ensure_ascii=False), encoding="utf-8")
    return foto


def visto(cfg):
    try:
        return json.loads(_ruta(cfg, "router_visto.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def validar(args, cfg):
    if args == {"conectar": True}:
        return None if red_router.puerta_enlace() else "no hay un router conectado."
    cambios = args.get("cambios") if set(args) == {"cambios"} else None
    if not isinstance(cambios, dict) or not cambios:
        return 'router lleva {"conectar": true} o {"cambios": {"pagina::ajuste": valor}}.'
    if not hay_clave(cfg):
        return 'todavía no estoy conectada al router: usa {"conectar": true}.'
    foto = visto(cfg) or {"ajustes": {}}
    if not foto["ajustes"]:
        return "este router no me mostró ningún ajuste de velocidad que se pueda cambiar. Dilo así, sin inventar."
    if len({k.split("::")[0] for k in cambios}) > 1:
        return "cambia los ajustes de una sola página por vez."
    for k, v in cambios.items():
        a = foto["ajustes"].get(k)
        if not a:
            return f"{k!r} no es un ajuste de este router que pueda tocar."
        if v not in a["opciones"] or isinstance(v, bool) != (a["tipo"] == "checkbox"):
            return f"{k} acepta: {a['opciones'][:30]}."
        if v == a["valor"]:
            return f"{k} ya está en {v!r}: quítalo."
    return None


def _cambiar(cfg, cambios):
    """{ajuste: valor de antes}."""
    s = Sesion(*_clave(cfg))
    ruta = next(iter(cambios)).split("::")[0]
    url, p = s.ver(urllib.parse.urljoin(s.base, ruta))
    ahora = ajustables({ruta: p})
    if any(k not in ahora or v not in ahora[k]["opciones"] for k, v in cambios.items()):
        raise ErrorRouter("la página del router cambió desde que la leí; vuelve a pedírmelo")
    formas = {ahora[k]["forma"] for k in cambios}
    if len(formas) != 1:
        raise ErrorRouter("esos ajustes van en formularios distintos: pídemelos por separado")
    forma = p.formas[formas.pop()]
    destino = urllib.parse.urljoin(url, forma["accion"])
    if urllib.parse.urlsplit(destino).hostname != s.ip:
        raise ErrorRouter("ese formulario no es del router")
    antes = {k: ahora[k]["valor"] for k in cambios}
    s.ver(destino, enviar_de(forma, {k.split("::")[1]: v for k, v in cambios.items()}), antes=url)
    quedo = ajustables({ruta: Sesion(*_clave(cfg)).ver(urllib.parse.urljoin(s.base, ruta))[1]})
    mal = [k.split("::")[1] for k, v in cambios.items() if quedo.get(k, {}).get("valor") != v]
    if mal:
        raise ErrorRouter("el router recibió el cambio pero no lo conservó: " + ", ".join(mal) + ". Revísalo en su página")
    return antes


def aplicar(cfg, args):
    if args.get("conectar"):
        subprocess.Popen([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "luna.router"], cwd=rutas.SISTEMA,
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
        return "Abrí una ventana: escribe ahí el usuario y la clave de tu router. A mí no me la digas por el chat.", None
    if red_router.en_partida_o_directo(cfg):
        raise ErrorRouter("hay un juego o un directo abierto y el router puede cortar la red un momento; pídemelo al terminar")
    antes = _cambiar(cfg, args["cambios"])
    leer(cfg)
    return "El router guardó: " + ", ".join(f"{k.split('::')[1]} de {antes[k]} a {v}" for k, v in args["cambios"].items()) + ".", {"cambios": antes}


def deshacer(cfg, prev):
    _cambiar(cfg, prev["cambios"])
    leer(cfg)
    return "El router volvió a sus ajustes de antes."


def resumen(cfg):
    if not hay_clave(cfg):
        return ('No conectada: falta que el usuario escriba su clave. Llama controlar con args {"conectar": true}, que le abre '
                "la ventana. No le pidas la clave por el chat.")
    try:
        foto = leer(cfg)
    except ErrorRouter as e:
        return f"No pude entrar: {e}. Si cambió la clave, usa {{\"conectar\": true}}."
    lineas = [f"Conectada. Leí {foto['paginas']} páginas. Ajustes que puedo cambiar (ajuste = valor de ahora; opciones):"]
    for k, a in foto["ajustes"].items():
        nombres = a.get("nombres", {})
        opciones = ", ".join(f"{o}={nombres[o]}" if nombres.get(o, o) != o else str(o) for o in a["opciones"][:14])
        lineas.append(f"- {k} ({a['etiqueta'][-30:]}) = {a['valor']}; {opciones}")
    if not foto["ajustes"]:
        lineas.append("ninguno de velocidad: díselo tal cual.")
    return "\n".join(lineas + ["Datos: " + " | ".join(foto["datos"][:12])])


def main():
    import getpass
    cfg = nucleo.cargar_config()
    ip = red_router.puerta_enlace()
    print(f"\n  Conectar a Luna con tu router ({ip or 'no encontrado'})\n")
    if not ip:
        input("  No encontré un router. Enter para cerrar.")
        return
    print("  Es el usuario y la clave de la PÁGINA del router (no la del Wi-Fi).\n  Suele venir en la etiqueta de abajo del aparato."
          "\n  Se guarda cifrada en esta PC. Al escribir la clave no se ve nada: es normal.\n")
    for _ in range(3):  # pocos intentos: varios routers se bloquean
        usuario = input("  Usuario: ").strip()
        clave = getpass.getpass("  Clave: ")
        try:
            Sesion(ip, usuario, clave)
        except ErrorRouter as e:
            print(f"\n  No entré: {e}.\n")
            continue
        guardar_clave(cfg, ip, usuario, clave)
        print("\n  Entré. Leyendo sus páginas (no cambio nada)...")
        try:
            foto = leer(cfg)
            print(f"  Listo: {foto['paginas']} páginas y {len(foto['ajustes'])} ajustes de velocidad que puedo cambiar.")
        except ErrorRouter as e:
            print(f"  Entré, pero no pude leerlo todo: {e}.")
        break
    input("\n  Enter para cerrar.")


if __name__ == "__main__":
    main()
