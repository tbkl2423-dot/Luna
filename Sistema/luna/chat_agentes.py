"""Chat donde se juntan los agentes (2026-12-16, usuario: "un chat donde se juntan los agentes incluyendo Luna; si
no tiene agentes el usuario, solo Luna"). Elección del usuario: Luna + los agentes instalados en el equipo.

- Agentes: siempre Luna; además los que Luna DETECTA instalados (Claude Code, Codex, OpenCode, Gemini CLI, Grok Build).
- Le escribes a uno (el chip elegido en el widget, o @nombre en el texto) o a Todos. Cada agente ve la
  conversación reciente: así se "juntan" y pueden responderse.
- Los agentes externos corren en modo de SOLO LECTURA (planear/sandbox): en el chat platican, no cambian la PC.
- Luna responde con su flujo de siempre. Si lo que pides cambia algo, primero dice el plan y solo lo hace cuando
  respondes "sí" (y el plan sigue siendo el mismo que te mostró).

Historial: chat_agentes.json (Datos). El widget lee luna_chat.json (los últimos mensajes y quién escribe).
"""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from filelock import FileLock

from . import chat_registros, historiales
from .herramientas.sistema import CARPETA

HISTORIAL = CARPETA / "chat_agentes.json"
CANDADO = CARPETA / "chat_agentes.lock"
MOSTRAR = 30
CONTEXTO = 24
TIEMPO_S = 240
COMANDO_TERMINAL = re.compile(r"^/(ps|cd|salida|terminal|registros)(?:\s+([\s\S]*))?$", re.I)
NO = re.compile(r"^\s*(no|nel|cancela(lo)?|mejor no|no lo hagas|d[ée]jalo( as[ií])?)(,? gracias)?[\s.!]*$", re.I)
SI = re.compile(r"^\s*(s[ií]|sí, hazlo|hazlo|dale|ok|va|adelante|claro)\b[\s.!]*$", re.I)

def _comando_grok(exe, prompt, _salida, modelo="auto"):
    return [exe, "--model", modelo, "--no-memory", "--no-subagents", "--permission-mode", "plan",
            "--tools", "list_dir", "--deny", "*", "--disable-web-search", "-p", prompt]


# nombre en el chat, ejecutable, cómo se le pide UNA respuesta en solo lectura
EXTERNOS = {
    "Claude Code": ("claude", lambda exe, p, salida: [exe, "-p", p, "--permission-mode", "plan"]),
    "Codex": ("codex", lambda exe, p, salida: [exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check",
                                                "--output-last-message", str(salida), p]),
    "OpenCode": ("opencode", lambda exe, p, salida: [exe, "run", "--agent", "plan", p]),
    "Gemini": ("gemini", lambda exe, p, salida: [exe, "-p", p, "--approval-mode", "default"]),
    "Grok": ("grok", _comando_grok),
}
ALIAS = {"luna": "Luna", "claude": "Claude Code", "claude code": "Claude Code", "codex": "Codex",
         "opencode": "OpenCode", "gemini": "Gemini", "grok": "Grok", "todos": "Todos"}


def _exe(comando):
    """La ruta del agente si está instalado (npm deja .cmd/.ps1: se usa el .cmd)."""
    ruta = shutil.which(comando)
    if ruta and ruta.lower().endswith(".ps1"):
        cmd = Path(ruta).with_suffix(".cmd")
        ruta = str(cmd) if cmd.is_file() else shutil.which(comando + ".cmd")
    if not ruta and comando == "grok":
        local = Path.home() / ".grok" / "bin" / "grok.exe"
        ruta = str(local) if local.is_file() else None
    return ruta


def agentes(buscar=_exe):
    """['Luna', ...los instalados]."""
    return ["Luna"] + [n for n, (c, _) in EXTERNOS.items() if buscar(c)]


def _leer():
    try:
        return json.loads(HISTORIAL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"mensajes": [], "para": "Luna", "pendiente": None}


def _guardar(h, escribiendo=""):
    from . import widgets_datos
    HISTORIAL.parent.mkdir(parents=True, exist_ok=True)
    HISTORIAL.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    widgets_datos.escribir("luna_chat.json", {
        "agentes": [{"nombre": n} for n in h.get("agentes") or agentes()],
        "para": h.get("para", "Luna"), "mensajes": h["mensajes"][-MOSTRAR:], "escribiendo": escribiendo,
        "accion": widgets_datos.accion()})


def _agregar(h, de, texto, terminal=False):
    mensaje = {"de": de, "texto": texto.strip()[:4000], "hora": f"{datetime.now():%H:%M}"}
    if terminal:
        mensaje["terminal"] = True
    h["mensajes"].append(mensaje)


def destinatarios(texto, para, disponibles):
    """A quién va: @menciones en el texto mandan; si no, el chip elegido. 'Todos' = todos los disponibles."""
    mencion = [ALIAS[m.lower()] for m in re.findall(r"@(claude code|claude|codex|opencode|gemini|grok|luna|todos)",
                                                     texto, re.I)]
    elegidos = mencion or [para]
    if "Todos" in elegidos:
        return list(disponibles)
    return [a for a in dict.fromkeys(elegidos) if a in disponibles] or ["Luna"]


def _carpeta_registros():
    return HISTORIAL.parent / "RegistrosChat"


def _texto_grupal(h):
    for mensaje in h["mensajes"]:
        if not mensaje.get("terminal") and (texto := historiales.depurar(mensaje["texto"])):
            yield f"{mensaje['de']}: {texto}"


def _publicar_grupal(h):
    chat_registros.publicar(_carpeta_registros() / "chat-grupal.txt", "\n\n".join(_texto_grupal(h)) + "\n")


def conversacion(h, n=CONTEXTO):
    mensajes = list(_texto_grupal(h))
    return "\n".join(mensajes[-n:])[-8500:]


def _historial_txt():
    """Extractos de Historial: el chat grupal solo no alcanza para ver lo que ya hicieron los otros agentes."""
    carpeta = _carpeta_registros() / "Historial"
    if not carpeta.is_dir():
        return ""
    archivos = sorted(carpeta.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)[:4]
    partes = []
    for archivo in archivos:
        try:
            texto = archivo.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        partes.append(f"{archivo.name}:\n{texto[-1200:]}")
    return "\n\n".join(partes)


def _contexto_compartido(h):
    reciente = conversacion(h)
    historial = _historial_txt()
    terminales = chat_registros.recientes(_carpeta_registros(), h.get("registros_terminal", []))
    bloques = []
    if historial:
        bloques.append("Historial anterior (TXT, solo contexto):\n" + historial)
    if terminales:
        bloques.append("Registros anteriores de terminal (solo contexto):\n" + terminales)
    bloques.append("Chat grupal:\n" + reciente)
    return "\n\n".join(bloques)


def _prompt_externo(nombre, h, otros):
    return (f"Estás en un chat grupal en la PC del usuario. Participan el usuario (\"Tú\"), Luna (la IA local que "
            f"diagnostica, optimiza y diseña esta PC) y estos agentes: {', '.join(otros)}. Tú eres {nombre}. "
            "Responde SOLO tu siguiente mensaje del chat, en español, breve (máximo 6 líneas), sin cambiar nada en "
            "la PC: si hace falta un cambio, dile al usuario que se lo pida a Luna.\n\nConversación:\n"
            + _contexto_compartido(h))


def responder_externo(nombre, h, otros, correr=subprocess.run):
    comando, armar = EXTERNOS[nombre]
    exe = _exe(comando)
    if not exe:
        return f"({nombre} ya no está instalado.)"
    carpeta = CARPETA / "chat_agentes"  # carpeta vacía: no leen proyectos del usuario al responder
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = Path(tempfile.mkdtemp()) / "respuesta.txt"
    prompt = _prompt_externo(nombre, h, otros)
    opciones = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=TIEMPO_S, cwd=str(carpeta), creationflags=0x08000000)
    try:
        r = correr(armar(exe, prompt, salida), **opciones)
        if nombre == "Grok" and r.returncode and "cannot use this model: auto" in (r.stderr or "").lower():
            r = correr(_comando_grok(exe, prompt, salida, modelo="grok-4.7-medium"), **opciones)
    except subprocess.TimeoutExpired:
        return f"(No respondí en {TIEMPO_S // 60} minutos.)"
    except OSError as e:
        return f"(No pude correr: {e})"
    texto = salida.read_text(encoding="utf-8", errors="replace") if salida.is_file() else (r.stdout or "")
    texto = texto.strip()
    if not texto:
        return f"(No respondió; código {r.returncode}. {(r.stderr or '').strip()[:200]})"
    return texto[-3000:]


# ---------------------------------------------------------------- Luna
class _Plan:
    """Corre a Luna sin aplicar nada y anota cada acción que propondría (para mostrarla y luego confirmarla)."""

    def __init__(self):
        self.acciones = []
        self.buf = io.StringIO()

    def confirmar(self, *a, **k):
        texto = self.buf.getvalue()
        self.acciones.append(texto.count("Argumentos:"))
        return False


def _limpiar_salida(texto):
    """De lo que imprime Luna, solo el plan y las acciones (sin las descripciones largas)."""
    utiles = []
    for linea in texto.splitlines():
        l = linea.strip()
        if l.startswith(("Plan:", "Argumentos:")) or re.match(r"^\[\d+/\d+\]", l):
            utiles.append(l if not re.match(r"^\[\d+/\d+\]", l) else l.split(":")[0] + ": " + l.split(":", 1)[1][:90])
        elif l.startswith("Cómo revertir:") and "luna herramientas" in l:
            utiles.append(l)
    return "\n".join(utiles)


def _firma(texto):
    return [l.strip() for l in texto.splitlines() if l.strip().startswith("Argumentos:") or
            re.match(r"^\s*\[\d+/\d+\]", l)]


def responder_luna(cfg, h, texto, atender=None, charlar=None, repetir=None):
    """(respuesta, pendiente). pendiente = {peticion, firma} si Luna propone cambios y espera tu 'sí'."""
    from . import cadena, cerebro, dominios, nucleo
    ollama_es_luna = cerebro.activo(cfg)
    atender = atender or cadena.atender
    pend = h.get("pendiente")
    if pend and NO.match(texto):  # 2026-12-30: lo tomaba como otro pedido y volvía a proponer lo mismo
        return "Está bien, no hice nada.", None
    if pend and SI.match(texto):
        buf = io.StringIO()
        llamadas = {"n": 0}

        def confirmar(*a, **k):
            llamadas["n"] += 1
            # Solo si lo que Luna va a hacer es lo mismo que te mostró.
            return _firma(buf.getvalue()) == pend["firma"][:len(_firma(buf.getvalue()))]

        with contextlib.redirect_stdout(buf):
            if pend.get("plan"):  # el plan que te mostré, sin volver a preguntarle al modelo
                r = (repetir or cadena.repetir_plan)(pend["plan"], cfg, confirmar)
            else:
                r = atender(pend["peticion"], cfg, confirmar)
        if not r.get("aprobado", True) and not llamadas["n"]:
            return (r.get("respuesta") or "No se aplicó nada.").strip()[:3000], None
        if _firma(buf.getvalue()) != pend["firma"]:
            return ("El plan cambió desde que te lo mostré, así que no hice nada. Pídemelo otra vez.", None)
        return (r.get("respuesta") or "Listo.").strip()[:3000], None
    try:  # cerebro apagado: los tests los hace el código. Con el cerebro, decide Ollama (pedir_sistema: pruebas)
        from . import prueba_entorno, prueba_escritorios, prueba_musica, prueba_stream
        prueba = None if ollama_es_luna else (prueba_entorno.atajo(texto, cfg) or prueba_escritorios.atajo(texto, cfg)
                  or prueba_musica.atajo(texto) or prueba_stream.atajo(texto, cfg))
    except Exception as e:  # noqa: BLE001
        prueba = f"No pude hacer el test: {e}"
    if prueba:
        return prueba[:3000], None
    plan = _Plan()
    previos = [m for m in h.get("mensajes", []) if not m.get("terminal")]
    if previos and previos[-1]["de"] == "Tú" and previos[-1]["texto"] == texto.strip()[:4000]:
        previos = previos[:-1]
    marca = cerebro.historia.set(tuple(("assistant", m["texto"]) if m["de"] == "Luna" else
                                       ("user", m["texto"] if m["de"] == "Tú" else f"[{m['de']}] {m['texto']}")
                                       for m in previos[-6:]))
    try:
        with contextlib.redirect_stdout(plan.buf):
            r = atender(texto, cfg, plan.confirmar)
    finally:
        cerebro.historia.reset(marca)
    salida = plan.buf.getvalue()
    respuesta = (r.get("respuesta") or "").strip()
    if plan.acciones:
        resumen = _limpiar_salida(salida)
        pendiente = {"peticion": texto, "firma": _firma(salida)}
        if r.get("plan"):
            pendiente["plan"] = r["plan"]
        return (f"{resumen}\n\n¿Lo hago? Responde «sí».", pendiente)
    if not ollama_es_luna and (not respuesta or respuesta == dominios.NO_SE):
        charlar = charlar or (lambda p: nucleo.chat(cfg, cfg["agentes"]["optimizacion"]["modelo"],
                                                    "Eres Luna, la IA local de esta PC, en un chat grupal con el "
                                                    "usuario y otros agentes. Responde breve y en español.", p))
        respuesta = charlar(_contexto_compartido(h)[-4000:])
    return respuesta[:3000], None


def _terminal(h, accion, argumento):
    from . import chat_terminal

    if accion == "registros":
        _publicar_grupal(h)
        carpeta = _carpeta_registros()
        chat_registros.recientes(carpeta, h.get("registros_terminal", []))
        nuevos = chat_registros.actualizar_historial(carpeta, intervalo=0)
        return f"Registros en {carpeta}\nTXT de historial actualizados: {nuevos}."

    directorio = chat_terminal.carpeta(h)
    if accion == "cd":
        return chat_terminal.cambiar_carpeta(h, argumento)
    if accion == "ps":
        h["terminal_salida"] = chat_terminal.powershell(argumento, directorio)
        return chat_terminal.pagina(h["terminal_salida"])
    if accion == "salida":
        if argumento and (not argumento.isdecimal() or len(argumento) > 4):
            return "Escribe /salida seguido del número de página."
        return chat_terminal.pagina(h.get("terminal_salida", ""), int(argumento or "1"))

    destino = argumento.casefold().lstrip("@")
    nombre = ALIAS.get(destino)
    args = []
    if destino in ("", "powershell", "ps"):
        nombre = "PowerShell"
        exe = shutil.which("powershell.exe")
    elif nombre == "Luna":
        exe = str(Path(sys.executable).with_name("python.exe"))
        args = ["-m", "luna", "consola"]
        directorio = Path(__file__).resolve().parents[1]
    elif nombre in EXTERNOS:
        exe = _exe(EXTERNOS[nombre][0])
        if nombre == "Grok":
            args = ["--model", "auto"]
    else:
        disponibles = ", ".join(["PowerShell", *h["agentes"]])
        return f"Escribe /terminal seguido de un nombre. Disponibles: {disponibles}."
    if not exe:
        return f"No encontré {nombre}."
    if nombre == "Luna" or nombre in EXTERNOS:
        _publicar_grupal(h)
        carpeta = _carpeta_registros()
        registro = chat_registros.nueva(carpeta, nombre)
        registros = h.setdefault("registros_terminal", [])
        chat_registros.recientes(carpeta, registros)
        if carpeta == chat_registros.carpeta_compartida():
            chat_registros.actualizar_historial(carpeta)
        if nombre == "Luna":
            args += ["--registro", str(carpeta / registro["archivo"])]
        if nombre in ("Grok", "Claude Code"):
            args += ["--session-id", registro["id"]]
        if nombre in ("Grok", "Claude Code", "Codex"):
            args += ["--add-dir", str(carpeta)]
        opcion = {"OpenCode": "--prompt", "Gemini": "--prompt-interactive"}.get(nombre)
        if opcion:
            args.append(opcion)
        if nombre != "Luna":
            args.append(chat_registros.indicaciones(registro, carpeta))
        chat_terminal.abrir(exe, directorio, args)
        registros.append(registro)
        return f"Abrí {nombre} en una terminal con registro TXT."
    chat_terminal.abrir(exe, directorio, args)
    return f"Abrí {nombre} en una terminal."


# ---------------------------------------------------------------- entrada desde el widget
def enviar(cfg, texto, responder_ext=responder_externo, luna=responder_luna):
    with FileLock(str(CANDADO), timeout=600):
        h = _leer()
        h["agentes"] = agentes()
        comando = COMANDO_TERMINAL.fullmatch(texto.strip())
        if comando:
            accion = comando[1].lower()
            argumento = (comando[2] or "").strip()
            _agregar(h, "Tú", texto, terminal=True)
            _guardar(h, escribiendo="Terminal")
            try:
                respuesta = _terminal(h, accion, argumento)
            except (OSError, ValueError) as error:
                respuesta = f"No pude ejecutar el comando: {error}"
            _agregar(h, "Terminal", respuesta, terminal=True)
            _guardar(h)
            return h
        _agregar(h, "Tú", texto)
        quienes = destinatarios(texto, h.get("para", "Luna"), h["agentes"])
        _guardar(h, escribiendo=quienes[0])
        for k, quien in enumerate(quienes):
            _guardar(h, escribiendo=quien)
            try:
                if quien == "Luna":
                    respuesta, h["pendiente"] = luna(cfg, h, texto)
                else:
                    respuesta = responder_ext(quien, h, [a for a in h["agentes"] if a != quien])
            except Exception as e:  # noqa: BLE001 - el chat sigue aunque un agente falle
                respuesta = f"(Falló: {type(e).__name__}: {e})"
            _agregar(h, quien, respuesta)
        _guardar(h)
        _publicar_grupal(h)
        return h


def elegir(nombre):
    h = _leer()
    h["agentes"] = agentes()
    if nombre in h["agentes"] or nombre == "Todos":
        h["para"] = nombre
    _guardar(h)
    return h


def preparar():
    """Escribe luna_chat.json (al iniciar la vigía y al poner el widget)."""
    h = _leer()
    h["agentes"] = agentes()
    _guardar(h)
