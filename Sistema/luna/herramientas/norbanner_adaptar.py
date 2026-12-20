"""Luna adapta SOLA sus parches de Norbanner a una versión nueva (2026-12-16, usuario: "le instalé la última
versión en Ollama: debe poder parchar las nuevas actualizaciones sola").

Cuando el autor de Norbanner cambia el código justo donde va un parche, el ancla ya no está. Entonces:
  1. Se busca dónde quedó ese pedazo en el archivo nuevo (difflib contra el código de la versión instalada).
  2. El modelo local (config norbanner_ia.modelo, qwen3.8:27b) propone la nueva ancla y el nuevo texto.
  3. El código revisa la propuesta: el ancla existe UNA vez, lo que agrega Luna sigue ahí y no borra código del autor
     de más. Si no pasa, se le dice por qué y reintenta.
  4. El juez final es el compilador de Rust: si no compila, el modelo recibe el error y corrige (norbanner_ia.rondas).
  5. Si al final no compila, el código fuente se regresa tal cual y no se instala nada.
Los parches adaptados se guardan en norbanner_parches_adaptados.json y son el punto de partida de la siguiente
versión. Jugando o en stream se espera: el modelo grande no pelea con el juego.
"""
import difflib
import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from . import norbanner_update as nu

ARCHIVO = "norbanner_parches_adaptados.json"
SISTEMA = (
    "Eres un programador de Rust y TypeScript que mantiene parches propios sobre un proyecto ajeno (Norbanner). "
    "Un parche es: 'ancla' = texto EXACTO que existe una sola vez en el archivo, y 'nuevo' = el texto que la "
    "reemplaza. El autor publicó una versión nueva y el ancla vieja ya no está. Tu trabajo: el mismo cambio en el "
    "código nuevo. Reglas: 'ancla' se copia letra por letra (espacios y sangría incluidos) del CÓDIGO NUEVO y debe "
    "ser lo más corta posible pero única; 'nuevo' = esa ancla con el mismo cambio que hacía el parche viejo (lo que "
    "agregaba Luna se conserva igual, salvo nombres que el autor haya renombrado); no borres ni reescribas código "
    "del autor que el parche viejo no tocaba. Responde solo el JSON.")


class Parche(BaseModel):
    ancla: str = Field(description="texto exacto copiado del código nuevo, único en el archivo")
    nuevo: str = Field(description="el reemplazo, con el cambio de Luna")
    razon: str = Field(description="en una línea, qué cambió el autor y cómo lo adaptaste")


class Cambio(BaseModel):
    indice: int
    ancla: str
    nuevo: str


class Arreglo(BaseModel):
    cambios: list[Cambio]
    razon: str


# ---------------- parches vigentes (los de código + los ya adaptados) ----------------

def _clave(archivo, ancla, nuevo):
    return archivo + "|" + hashlib.sha256((ancla + "\0" + nuevo).encode()).hexdigest()[:16]


def _ruta():
    from . import sistema
    return Path(sistema.CARPETA) / ARCHIVO


def leer_adaptados():
    try:
        return json.loads(_ruta().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def vigentes():
    """nu.TODOS con los parches que la IA ya adaptó (si Claude cambia el parche en el código, su clave cambia y
    vuelve a mandar el del código)."""
    ad = leer_adaptados()
    salida = []
    for a, ancla, nuevo in nu.TODOS:
        o = ad.get(_clave(a, ancla, nuevo))
        salida.append((a, o["ancla"], o["nuevo"]) if o else (a, ancla, nuevo))
    return salida


def guardar_adaptados(adaptados, version, modelo):
    """adaptados: {indice: (archivo, ancla, nuevo)} sobre nu.TODOS."""
    if not adaptados:
        return
    ad = leer_adaptados()
    for i, (a, ancla, nuevo) in adaptados.items():
        a0, an0, nv0 = nu.TODOS[i]
        ad[_clave(a0, an0, nv0)] = {"archivo": a, "ancla": ancla, "nuevo": nuevo, "version": version,
                                    "modelo": modelo, "fecha": datetime.now().isoformat(timespec="seconds")}
    _ruta().parent.mkdir(parents=True, exist_ok=True)
    _ruta().write_text(json.dumps(ad, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------- revisar una propuesta con código ----------------

def _parecida(l, otras, minimo=0.8):
    return any(difflib.SequenceMatcher(None, l, x).ratio() >= minimo for x in otras)


def _lineas_cambiadas(ancla, nuevo):
    """(agregadas, quitadas). Una línea del ancla que sigue en 'nuevo' casi igual (p. ej. solo con una coma más
    para poner algo después) no cuenta como quitada."""
    a = [l.strip() for l in ancla.splitlines() if l.strip()]
    n = [l.strip() for l in nuevo.splitlines() if l.strip()]
    agregadas = [l for l in n if l not in a]
    quitadas = [l for l in a if l not in n and not _parecida(l, n, 0.9)]
    return agregadas, quitadas


def revisar(texto, viejo, propuesta):
    """None si la propuesta sirve; si no, el motivo (se le devuelve al modelo)."""
    ancla, nuevo = propuesta
    if not ancla.strip():
        return "El ancla está vacía."
    if ancla == nuevo:
        return "'nuevo' es igual al ancla: no cambia nada."
    n = texto.count(ancla)
    if n != 1:
        return (f"El ancla aparece {n} veces en el código nuevo; debe aparecer exactamente 1. Cópiala letra por letra "
                "(con su sangría) y, si se repite, toma una línea más de contexto.")
    agregadas0, quitadas0 = _lineas_cambiadas(*viejo)
    agregadas, quitadas = _lineas_cambiadas(ancla, nuevo)
    resultado = [l.strip() for l in nuevo.splitlines() if l.strip()]  # puede que el autor ya traiga esa línea
    faltan = [l for l in agregadas0 if not _parecida(l, resultado)]
    if faltan and len(faltan) > int(len(agregadas0) * 0.3):  # se toleran pocos renombres en parches largos
        return "Se perdió lo que agrega el parche de Luna; faltan estas líneas: " + " | ".join(faltan[:5])
    # 2026-12-16: con +2 de tolerancia la IA borró dos funciones nuevas del autor (fuentes de Google) y un
    # comentario: ahora no se puede quitar NADA más de lo que quitaba el parche viejo.
    de_mas = [l for l in quitadas if not _parecida(l, quitadas0)]
    if de_mas:
        return ("Borras código del autor que el parche viejo no tocaba: " + " | ".join(de_mas[:5]) +
                ". Deja esas líneas tal cual en 'nuevo'.")
    return None


# ---------------- dónde quedó el pedazo en el código nuevo ----------------

def _region(texto_viejo, pedazo_viejo, texto_nuevo, radio=60):
    """(contexto viejo, región del archivo nuevo) alrededor de donde iba el parche."""
    viejo_l, nuevo_l = texto_viejo.splitlines(), texto_nuevo.splitlines()
    pos = texto_viejo.find(pedazo_viejo) if pedazo_viejo else -1
    if pos < 0:  # sin la versión vieja: la línea del ancla más parecida en el nuevo
        primera = next((l for l in pedazo_viejo.splitlines() if l.strip()), "")
        cerca = difflib.get_close_matches(primera, nuevo_l, n=1, cutoff=0.3)
        j = nuevo_l.index(cerca[0]) if cerca else len(nuevo_l) // 2
        return "", "\n".join(nuevo_l[max(0, j - radio):j + radio])
    i = texto_viejo.count("\n", 0, pos)
    alto = pedazo_viejo.count("\n") + 1
    contexto = "\n".join(viejo_l[max(0, i - 25):i + alto + 25])
    bloques = difflib.SequenceMatcher(None, viejo_l, nuevo_l, autojunk=False).get_matching_blocks()
    mejor = min((b for b in bloques if b.size), key=lambda b: min(abs(b.a - i), abs(b.a + b.size - i)), default=None)
    j = (mejor.b + (i - mejor.a)) if mejor else len(nuevo_l) // 2
    j = max(0, min(len(nuevo_l) - 1, j))
    return contexto, "\n".join(nuevo_l[max(0, j - radio):j + alto + radio])


# ---------------- el modelo ----------------

def _modelo(cfg):
    return cfg.get("norbanner_ia", {}).get("modelo", "qwen3.8:27b")


def _esperar_sin_juego(cfg, log):
    """Jugando o en stream la vigía guarda vigia_estado.json: el modelo grande espera a que termine."""
    from .. import sensores
    if "sensores" not in cfg:
        return
    f = sensores.carpeta(cfg) / "vigia_estado.json"
    avisado = False
    while f.exists():
        if not avisado:
            log("norbanner IA: estás jugando o en stream; espero para seguir adaptando parches")
            avisado = True
        time.sleep(60)


def preguntar(cfg, mensajes, esquema, log=print):
    from .. import nucleo
    _esperar_sin_juego(cfg, log)
    with nucleo.turno_ollama(timeout=3600):
        nucleo.solo_un_modelo(cfg)
        datos = {"model": _modelo(cfg), "stream": False, "think": False, "format": esquema.model_json_schema(),
                 "keep_alive": "5m", "messages": mensajes,
                 "options": {"temperature": 0, "num_ctx": cfg.get("norbanner_ia", {}).get("num_ctx", 12288),
                             "num_predict": 3000}}
        r = nucleo._ollama(cfg, "/api/chat", datos, timeout=cfg.get("norbanner_ia", {}).get("timeout_s", 2400))
    return esquema.model_validate_json(r["message"]["content"])


def _pedir_parche(cfg, archivo, viejo, texto_viejo, texto, log):
    ancla0, nuevo0 = viejo
    contexto, region = _region(texto_viejo, nuevo0 if nuevo0 in texto_viejo else ancla0, texto)
    usuario = (f"Archivo: {archivo}\n\nPARCHE VIEJO\n--- ancla:\n{ancla0}\n--- nuevo:\n{nuevo0}\n\n"
               + (f"CÓDIGO VIEJO (ya parchado) alrededor del parche:\n```\n{contexto}\n```\n\n" if contexto else "")
               + f"CÓDIGO NUEVO de esa zona (aquí debe ir el parche):\n```\n{region}\n```")
    mensajes = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": usuario}]
    intentos = cfg.get("norbanner_ia", {}).get("intentos", 3)
    for k in range(intentos):
        try:
            p = preguntar(cfg, mensajes, Parche, log)
        except ValueError as e:  # JSON roto
            mensajes.append({"role": "user", "content": f"Eso no fue un JSON válido ({str(e)[:200]}). Otra vez."})
            continue
        motivo = revisar(texto, viejo, (p.ancla, p.nuevo))
        if not motivo:
            log(f"norbanner IA: adapté {archivo} ({p.razon[:150]})")
            return p.ancla, p.nuevo
        log(f"norbanner IA: propuesta {k + 1} para {archivo} rechazada: {motivo[:150]}")
        mensajes += [{"role": "assistant", "content": p.model_dump_json()},
                     {"role": "user", "content": f"No sirve: {motivo} Corrígelo."}]
    raise RuntimeError(f"La IA no pudo adaptar el parche de {archivo} en {intentos} intentos.")


def adaptar(cfg, raiz, vieja, parches, log=print):
    """Aplica `parches` en orden sobre `raiz`; los que no entran se los pide al modelo. Devuelve (parches
    finales, {indice: parche adaptado}). Solo escribe si TODOS entraron."""
    raiz = Path(raiz)
    raiz_vieja = nu.carpeta(vieja)
    textos, finales, adaptados = {}, [], {}
    for i, (a, ancla, nuevo) in enumerate(parches):
        t = textos.setdefault(a, nu._leer(raiz / a))
        if (nuevo and nuevo in t) or (not nuevo and ancla not in t) or (ancla in nu.MEJORAS and ancla not in t):
            finales.append((a, ancla, nuevo))
            continue
        if t.count(ancla) != 1:
            try:
                t_viejo = nu._leer(raiz_vieja / a)
            except OSError:
                t_viejo = ""
            ancla, nuevo = _pedir_parche(cfg, a, (ancla, nuevo), t_viejo, t, log)
            adaptados[i] = (a, ancla, nuevo)
        textos[a] = t.replace(ancla, nuevo)
        finales.append((a, ancla, nuevo))
    nu.parchar(raiz, finales)
    return finales, adaptados


def corregir(cfg, raiz, originales, finales, adaptados, error, log=print):
    """No compiló: el modelo ve el error y corrige SOLO parches que adaptó. Regresa el código y vuelve a parchar."""
    raiz = Path(raiz)
    zonas = []
    for archivo, linea in re.findall(r"-->\s*([\w./\\-]+):(\d+)", error)[:3]:
        archivo = archivo.replace("\\", "/")
        p = raiz / archivo
        if p.is_file():
            l = p.read_text(encoding="utf-8", errors="replace").splitlines()
            n = int(linea)
            zonas.append(f"{archivo} (líneas {max(1, n - 15)}-{n + 15}):\n" + "\n".join(l[max(0, n - 16):n + 15]))
    lista = "\n\n".join(f"[{i}] {a}\n--- ancla:\n{an}\n--- nuevo:\n{nv}" for i, (a, an, nv) in adaptados.items())
    mensajes = [{"role": "system", "content": SISTEMA},
                {"role": "user", "content": f"Pusiste estos parches adaptados:\n\n{lista}\n\nEl compilador falló:\n"
                 f"```\n{error[:2500]}\n```\n\n" + ("Código parchado donde falla:\n```\n" + "\n\n".join(zonas) +
                                                    "\n```\n\n" if zonas else "") +
                 "Corrige los parches necesarios. 'indice' es el número entre corchetes; 'ancla' sigue siendo texto "
                 "del código nuevo SIN parchar."}]
    arreglo = preguntar(cfg, mensajes, Arreglo, log)
    for archivo, texto in originales.items():  # el código nuevo limpio otra vez
        (raiz / archivo).write_text(texto, encoding="utf-8", newline="\n")
    finales = list(finales)
    for c in arreglo.cambios:
        if c.indice not in adaptados:
            log(f"norbanner IA: ignoré un cambio al parche {c.indice} (no lo adaptó la IA)")
            continue
        a = adaptados[c.indice][0]
        # que el ancla sea única lo revisa parchar (en orden: puede ir sobre lo que puso otro parche)
        motivo = revisar(c.ancla, nu.TODOS[c.indice][1:], (c.ancla, c.nuevo))
        if motivo:
            raise RuntimeError(f"La corrección del parche {c.indice} no sirve: {motivo}")
        adaptados[c.indice] = finales[c.indice] = (a, c.ancla, c.nuevo)
    log(f"norbanner IA: corregí tras el error de compilación ({arreglo.razon[:150]})")
    nu.parchar(raiz, finales)
    return finales, adaptados


def ia_activa(cfg):
    return cfg.get("norbanner_ia", {}).get("activo", True)


def preparar(cfg, raiz, vieja, nueva, log=print):
    """Parcha y compila la barra y el panel. Devuelve (exe, panel, adaptados). Con la IA si hace falta."""
    raiz = Path(raiz)
    parches = vigentes()
    originales = {a: nu._leer(raiz / a) for a in {a for a, _, _ in parches} if (raiz / a).is_file()}
    adaptados = {}
    try:
        nu.parchar(raiz, parches)
        finales = parches
    except RuntimeError as e:
        if not ia_activa(cfg):
            raise
        log(f"norbanner IA: {e} Lo adapto con {_modelo(cfg)}.")
        finales, adaptados = adaptar(cfg, raiz, vieja, parches, log)
    rondas = cfg.get("norbanner_ia", {}).get("rondas", 2)
    try:
        for ronda in range(rondas + 1):
            _esperar_sin_juego(cfg, log)
            try:
                exe = nu.compilar(raiz, nueva)
                panel = nu.compilar_panel(raiz, nueva)
                break
            except RuntimeError as e:
                if not adaptados or ronda == rondas:
                    raise
                finales, adaptados = corregir(cfg, raiz, originales, finales, adaptados, str(e), log)
    except Exception:
        if adaptados:  # no se queda código a medio adaptar
            for archivo, texto in originales.items():
                (raiz / archivo).write_text(texto, encoding="utf-8", newline="\n")
        raise
    finally:
        if adaptados:
            try:
                from .. import nucleo
                nucleo.descargar_de_vram(cfg, _modelo(cfg))
            except Exception:  # noqa: BLE001
                pass
    guardar_adaptados(adaptados, nueva, _modelo(cfg))
    return exe, panel, adaptados
