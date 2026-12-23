"""Las actualizaciones del autor se ESCRIBEN en Moon (2026-12-21, usuario: "si tenemos a Moon modificado no ocupamos que haga
parches, solo que lea el código de las actualizaciones y las escriba en Moon").

Moon es el código principal. Norbanner no se instala ni se vuelve a parchar: de su versión nueva solo se lee QUÉ cambió
respecto a la versión de la que partió Moon.
  0. Ollama revisa TODO el código nuevo, parte por parte y sin tope: dice qué trae y avisa de lo que no le conviene a Moon.
  1. Lo que el autor cambió en archivos que Moon no tocó se escribe exacto (copiarlo a mano solo metería errores).
  2. En los archivos que sí son distintos en Moon se une palabra por palabra lo que no se contradice (unir.py).
  3. Lo que choca con lo nuestro lo escribe Ollama, sin borrar código de Moon; o dice por qué no aplica.
  4. El compilador revisa y Ollama corrige sus errores. Si no se puede, no se cambia nada y se dice qué faltó.
Todo pasa en una carpeta aparte (Fuentes\\Moon-nueva). Con tu «sí» se instala, con respaldo y prueba de humo."""
import difflib
import json
import re
import shutil
import zipfile
from collections import Counter
from contextlib import nullcontext
from contextvars import ContextVar
from pathlib import Path

from pydantic import BaseModel, Field

from . import codigo_moon, moon_nombre, parchador, rutas, unir

INTENTOS, RONDAS = 4, 8
CONTEXTO = 15
_turno = ContextVar("moon_turno", default=nullcontext)  # el chat ya tiene el turno de Ollama; la vigía lo pide en cada pregunta
IGNORA = {"target", "node_modules", "dist", ".git"}
# Lo que Moon quitó del autor y no vuelve aunque lo publique con otro archivo (2026-12-22): sus fondos, capturas y páginas, y las
# pantallas Start y Game Over. Sus DISEÑOS (widgets, relojes, temas, tarjetas) sí entran.
NO_ENTRA = re.compile(r"(^|/)(wallpapers|screenshots|installer)/|^\.|^README|^CHANGELOG|^scripts/|/modules/overlay\.rs$")
SISTEMA = ("Eres Luna y mantienes Moon, un escritorio para Windows (Rust, React) que partió del código de Norbanner y ya es distinto. "
           "Lees un cambio que hizo el autor y lo escribes en el código de Moon. 'desde' y 'hasta' = números de los renglones de MOON que se "
           "reemplazan (los menos posibles); 'nuevo' = cómo quedan, completos, con su sangría y sin números. Conserva TODO lo que es de Moon. "
           "No inventes nombres: usa los que ves.")


class Union(BaseModel):
    autor: str = Field(max_length=300, description="qué quiso lograr el autor con su cambio")
    luna: str = Field(max_length=300, description="qué tiene Moon distinto ahí")
    codigo: str = Field(description="el trozo de Moon completo ya con el cambio del autor")


class Escrito(BaseModel):
    aplica: bool = Field(description="false si Moon ya quitó o reemplazó esa parte, o ya lo tiene")
    razon: str
    desde: int
    hasta: int
    nuevo: str


def _preguntar(*args):
    with _turno.get()():
        return parchador._preguntar(*args)


# ---------------------------------------------------------------- mezclar
def _texto(b):
    try:
        return None if b is None else b.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def del_autor(version):
    """{ruta: bytes} del código del autor con los nombres de Moon (solo se lee del zip; nunca se instala)."""
    from .herramientas import norbanner_luna
    with zipfile.ZipFile(norbanner_luna.zip_limpio(version)) as z:
        return dict(moon_nombre.archivo(n.split("/", 1)[1], z.read(n)) for n in z.namelist()
                    if "/" in n and not n.endswith("/") and n.split("/", 1)[1])


def de_moon(raiz):
    return {f.relative_to(raiz).as_posix(): f.read_bytes() for f in Path(raiz).rglob("*")
            if f.is_file() and not IGNORA & set(f.relative_to(raiz).parts)}


def pedazos(archivo, a, b, contexto=3):
    """Los cambios del autor en un archivo: [{archivo, renglon (en su versión vieja), antes, despues, texto}]."""
    from .herramientas import norbanner_luna
    al, bl, salida = a.splitlines(keepends=True), b.splitlines(keepends=True), []
    for g in difflib.SequenceMatcher(None, al, bl, autojunk=False).get_grouped_opcodes(1):
        i1, i2, j1, j2 = g[0][1], g[-1][2], g[0][3], g[-1][4]
        for _ in range(contexto - 1):
            if i1 > 0 and j1 > 0 and al[i1 - 1] == bl[j1 - 1]:
                i1, j1 = i1 - 1, j1 - 1
            if i2 < len(al) and j2 < len(bl) and al[i2] == bl[j2]:
                i2, j2 = i2 + 1, j2 + 1
        antes, despues = "".join(al[i1:i2]), "".join(bl[j1:j2])
        if archivo.endswith("tauri.conf.json") and norbanner_luna._prohibido(antes + despues):
            continue  # el actualizador del autor instalaría Norbanner encima de Moon
        salida.append({"archivo": archivo, "renglon": i1, "antes": antes, "despues": despues,
                       "texto": "".join(x if x.endswith("\n") else x + "\n" for x in list(difflib.unified_diff(al[i1:i2], bl[j1:j2], n=contexto))[3:])})
    return salida


def mezclar(viejo, nuevo, moon):
    """({ruta: bytes} de Moon con la actualización, {ruta: [texto o choque]}, cuenta). Los choques los decide Ollama."""
    from .herramientas import norbanner_luna
    salida, piezas = dict(moon), {}
    cuenta = {"iguales": 0, "unidos": 0, "nuevos": 0, "borrados": 0, "chocan": 0}
    for ruta in sorted(set(viejo) | set(nuevo)):
        v, n, m = viejo.get(ruta), nuevo.get(ruta), moon.get(ruta)
        if v == n or (v is not None and m is None):  # sin cambios, o Moon lo quitó a propósito
            continue
        vt, nt, mt = _texto(v), _texto(n), _texto(m)
        igual = m == v or (mt is not None and mt == vt)
        if n is None:
            if igual:
                del salida[ruta]
                cuenta["borrados"] += 1
        elif v is None:
            if m is None and not NO_ENTRA.search(ruta):
                salida[ruta] = n
                cuenta["nuevos"] += 1
        elif igual:
            salida[ruta] = n
            cuenta["iguales"] += 1
        elif None not in (vt, nt, mt):
            if ruta.endswith("tauri.conf.json") and norbanner_luna._prohibido("".join(set(nt.splitlines()) - set(vt.splitlines()))):
                continue  # el actualizador del autor instalaría Norbanner encima de Moon
            piezas[ruta] = unir.unir(vt, nt, mt)
            cuenta["unidos"] += 1
            cuenta["chocan"] += sum(isinstance(p, dict) for p in piezas[ruta])
            salida[ruta] = _junta(piezas[ruta]).encode()
    return salida, piezas, cuenta


def _junta(piezas):
    """El texto del archivo; donde sigue habiendo un choque queda lo de Moon."""
    return "".join(p["moon"] if isinstance(p, dict) else p for p in piezas)


# ---------------------------------------------------------------- Ollama revisa todo el código nuevo
BORRA = re.compile(r"\b(remove_dir_all|remove_file|remove_dir|DeleteFileW|SHFileOperationW|unlinkSync|rmSync)\b")


def riesgos(cambios, moon):
    """Lo delicado lo busca el código, no el modelo (qwen marcó «borra archivos» en todo, 2026-12-21): sitios de internet que Moon no
    visitaba y borrados nuevos."""
    conocidos = {d for b in moon.values() for d in re.findall(r"https?://([\w.-]+)", _texto(b) or "")}
    salida = []
    for p in cambios:
        if not p["archivo"].endswith((".rs", ".ts", ".tsx", ".json", ".toml", ".html")) or re.search(r"/i18n/|/tests?[./]", p["archivo"]):
            continue
        for x in parchador.cambio(p["antes"], p["despues"])[1]:
            nuevos = set(re.findall(r"https?://([\w.-]+)", x)) - conocidos - {"example.com", "www.github.com", "ipc.localhost"}
            if (nuevos or BORRA.search(x)) and not x.strip().startswith(("//", "*", "use ")):
                salida.append({"archivo": p["archivo"], "por": (f"se conecta a {', '.join(sorted(nuevos))}" if nuevos else "borra archivos o carpetas")
                               + f": {x.strip()[:160]}"})
    return salida


class Novedad(BaseModel):
    cambio: int = Field(description="número del cambio")
    hace: str = Field(max_length=160, description="qué hace, en una frase corta en español para quien usa el programa; sin nombres de archivos ni código")


class Revision(BaseModel):
    cambios: list[Novedad] = Field(max_length=20, description="lo importante de esta parte; las traducciones, juntas en uno solo")


def lo_nuevo(viejo, nuevo):
    """Todos los cambios de texto del autor, también los archivos nuevos completos."""
    salida = []
    for a in sorted(nuevo):
        v, n = _texto(viejo.get(a)), _texto(nuevo[a])
        if n is None or viejo.get(a) == nuevo[a] or a.endswith((".lock", "pnpm-lock.yaml", ".svg")) or a.startswith((".github/", ".agents/", ".claude/")):
            continue
        salida += pedazos(a, v, n) if v is not None else [{"archivo": a, "renglon": 0, "antes": "", "despues": n, "texto": "(archivo nuevo)\n" + n}]
    return salida


def revisar_codigo(cfg, m, cambios, log=print):
    """Qué trae. Lee todos los cambios; si una respuesta sale cortada, divide esa parte y la relee."""
    trae = []
    filas = [(k, f"[{k}] {p['archivo']}" if i < 0 else x) for k, p in enumerate(cambios)
             for i, x in enumerate(["", *p["texto"].splitlines()], -1)]

    def leer(parte):
        cuerpo = "\n".join(x for _, x in parte)
        if parte and not parte[0][1].startswith("["):
            cuerpo = f"[{parte[0][0]}] {cambios[parte[0][0]]['archivo']} (sigue)\n" + cuerpo
        try:
            r = _preguntar(cfg, m, [{"role": "system", "content":
                "Eres Luna. Revisas el código nuevo que publicó el autor del proyecto del que partió Moon, antes de escribirlo en Moon. Cada cambio "
                "empieza con [número] archivo; - es lo que quitó y + lo que agregó. Di solo lo que se ve en el código."},
                {"role": "user", "content": cuerpo + "\n\n---\nExplica en español qué hacen esos cambios. No copies el código."}], Revision, 1500)
        except ValueError:
            if len(parte) > 1:
                leer(parte[:len(parte) // 2])
                leer(parte[len(parte) // 2:])
            return
        aqui = {k for k, _ in parte}
        trae.extend(n.hace for n in r.cambios if n.cambio in aqui and "/i18n/" not in cambios[n.cambio]["archivo"])

    from .lectura import _en_partes
    partes = _en_partes(filas, 9000)
    log(f"  [Moon] reviso todo el código nuevo: {len(cambios)} cambios en {len(partes)} partes")
    for k, parte in enumerate(partes, 1):
        leer(parte)
        if k % 10 == 0 and k < len(partes):
            log(f"  [Moon] revisé {k} de {len(partes)}")
    return list(dict.fromkeys(trae))


# ---------------------------------------------------------------- lo que choca lo escribe Ollama
def _numerada(texto, a, b):
    lineas = texto.splitlines()
    a, b = max(0, a), min(len(lineas), b)
    return "\n".join(f"{i}| {x}" for i, x in enumerate(lineas[a:b], a + 1))


def escribir(cfg, m, archivo, piezas, k, log=print):
    """(el trozo escrito, None) o (None, por qué no). Ollama no busca el lugar: recibe el trozo exacto y lo devuelve completo."""
    p = piezas[k]
    antes, despues = _junta(piezas[:k]).splitlines(), _junta(piezas[k + 1:]).splitlines()
    dif = "\n".join(list(difflib.unified_diff(p["base"].splitlines(), p["autor"].splitlines(), n=99, lineterm=""))[3:])
    mensajes = [{"role": "system", "content":
                 "Eres Luna y mantienes Moon, un escritorio para Windows (Rust, React) que partió del código de Norbanner y ya es distinto. El autor "
                 "cambió un trozo que Moon también había cambiado. Escribe ese trozo de Moon con lo nuevo del autor: conserva todo lo que es de Moon, "
                 "agrega lo que el autor agregó, sobre todo sus diseños nuevos, y no regreses lo que Moon había quitado (nunca su actualizador: instalaría "
                 "el original encima de Moon; ni sus pantallas Start y Game Over; ni sus fondos). No inventes nombres ni comentes el código."},
                {"role": "user", "content":
                 f"Archivo {archivo}, dentro de «{parchador.dentro([*antes, ''], len(antes) + 1)}»\n\nARRIBA (no lo repitas):\n" + "\n".join(antes[-CONTEXTO:])
                 + f"\n\nCÓMO ERA:\n{p['base']}\n\nQUÉ CAMBIÓ EL AUTOR (- quitó, + agregó):\n{dif}\n\nCÓMO ESTÁ EN MOON:\n{p['moon'] or '(Moon lo quitó)'}"
                 + "\n\nABAJO (no lo repitas):\n" + "\n".join(despues[:CONTEXTO]) + "\n\nEscribe el trozo de Moon ya actualizado."}]
    motivo = "no salió"
    for _ in range(INTENTOS):
        try:
            e = _preguntar(cfg, m, mensajes, Union, 1200 + (len(p["autor"]) + len(p["moon"])) // 2)
        except ValueError:
            motivo = "la respuesta salió cortada"
            continue
        codigo = e.codigo.strip("\n") + "\n" if e.codigo.strip() else ""
        motivo = unir.perdido(p["base"], p["autor"], p["moon"], codigo)
        if not motivo:
            return codigo, None
        mensajes = mensajes[:2] + [{"role": "assistant", "content": e.model_dump_json()},
                                   {"role": "user", "content": f"No sirve: {motivo}. Escribe otra vez el trozo completo, corregido."}]
    return None, f"no lo supe escribir ({motivo})"


# ---------------------------------------------------------------- compilar y corregir
def compilar(copia):
    """[(archivo, renglón, error)] de la página del panel y de los dos programas; vacío si todo compila."""
    from .herramientas import norbanner_update as nu
    web = copia / "apps" / "settings"
    errores = [(a, n, f"error: quita esto, es el actualizador del autor e instalaría Norbanner encima de Moon: {x}")
               for a, n, x in nu.actualizador_del_autor(copia)]
    pnpm = [nu._npx(), "--yes", f"pnpm@{nu.version_pnpm(copia)}"]
    r = parchador._correr([*pnpm, "install", "--frozen-lockfile"], web)
    if r.returncode:
        raise RuntimeError("No pude preparar el panel: " + (r.stdout + r.stderr)[-400:])
    r = parchador._correr([*pnpm, "build"], web)
    if r.returncode:
        salida = r.stdout + r.stderr
        errores = [(f"apps/settings/{a}", int(n), t) for a, n, t in re.findall(r"(?m)^(\S+?)\((\d+),\d+\): (error .+)$", salida)]
        if not errores:
            errores = [("apps/settings", 0, salida[-1500:])]
        (web / "dist").mkdir(exist_ok=True)  # para que los programas también se revisen
    r = parchador._correr([nu.CARGO, "check", "--message-format", "json", "-p", "moon", "-p", "moon-settings",
                           "--target-dir", copia / "target"], copia)
    if r.returncode:
        antes = len(errores)
        for linea in r.stdout.splitlines():
            try:
                d = json.loads(linea)
            except ValueError:
                continue
            msg = d.get("message") or {}
            if d.get("reason") == "compiler-message" and msg.get("level") == "error" and msg.get("spans"):
                s = next((x for x in msg["spans"] if x.get("is_primary")), msg["spans"][0])
                errores.append((s["file_name"].replace("\\", "/"), s["line_start"], msg.get("rendered") or msg["message"]))
        if len(errores) == antes:
            errores.append(("", 0, r.stderr[-1500:]))
    return list(dict.fromkeys(errores))


def pistas(error, cambios):
    """Lo que el autor cambió con los nombres que menciona el error (p. ej. una función que ahora pide otro dato)."""
    nombres = {n for n in re.findall(r"[`']([A-Za-z_][A-Za-z0-9_]*)", error) if len(n) > 3}
    salida = []
    for p in cambios:
        for x in p["texto"].splitlines():
            if x[:1] in "+-" and any(re.search(rf"\b{n}\b", x) for n in nombres):
                salida.append(f"{p['archivo']}: {x[:200]}")
    salida = list(dict.fromkeys(salida))
    # primero donde se define: ahí se ve qué pide ahora
    return sorted(salida, key=lambda x: not re.search(r"\b(fn|struct|enum|const|type|pub|function|interface)\b", x))


def corregir(cfg, m, copia, errores, cambios, fallidos=()):
    """Una vuelta: Ollama arregla cada error donde está, de abajo hacia arriba para no mover los renglones. [(archivo, error)] escritos."""
    hechos, usados = [], []
    for archivo, renglon, error in sorted(errores, key=lambda e: (e[0], -e[1])):
        ruta = copia / archivo
        if (archivo, error) in fallidos or not renglon or not ruta.is_file() or any(a == archivo and abs(renglon - n) < 8 for a, n in usados):
            continue  # un error por zona y por vuelta: los de junto suelen ser el mismo
        usados.append((archivo, renglon))
        texto = ruta.read_text(encoding="utf-8").replace("\r\n", "\n")
        ayuda = "\n".join(pistas(error, cambios)[:25])
        try:
            e = _preguntar(cfg, m, [{"role": "system", "content": SISTEMA + " Ahora corriges un error del compilador después de meter "
                                               "la actualización: cambia lo mínimo, sin quitar funciones de Moon."},
                {"role": "user", "content": f"{archivo}\n\nERROR:\n{error[:1800]}\n\nCAMBIOS DEL AUTOR CON ESOS NOMBRES:\n{ayuda or '(ninguno)'}\n\n"
                                            f"CÓDIGO (número antes de |):\n{_numerada(texto, renglon - 25, renglon + 20)}\n\nEscribe la corrección."}],
                Escrito, 1500)
        except ValueError:
            continue
        ancla, nuevo = parchador.armar(texto, e.desde, e.hasta, e.nuevo) if e.aplica else ("", "")
        if not ancla.strip() or ancla == nuevo or not nuevo.strip() or texto.count(ancla) != 1:
            continue
        quita, pone = parchador.cambio(ancla, nuevo)
        if len(quita) > len(pone) + 1 or re.search(r"\btodo!|\bunimplemented!|@ts-ignore|as any\b", "\n".join(pone)):
            continue  # tapar el error borrando o silenciando no es corregirlo
        ruta.write_text(texto.replace(ancla, nuevo), encoding="utf-8", newline="\n")
        hechos.append((archivo, error))
    return hechos


SINTAXIS = re.compile(r"error TS1\d{3}|unclosed delimiter|unexpected closing|mismatched closing|^error: expected", re.M)


def _peor(antes, ahora):
    """Un arreglo que rompe la sintaxis esconde los demás errores: menos errores no siempre es mejor."""
    return len(ahora) >= len(antes) or len(SINTAXIS.findall("\n".join(e[2] for e in ahora))) > len(SINTAXIS.findall("\n".join(e[2] for e in antes)))


def dejar_compilando(cfg, m, copia, cambios, log=print):
    """Los errores que quedan. Cada vuelta que no mejora se deshace y esos arreglos no se repiten."""
    errores, fallidos = compilar(copia), set()
    for r in range(1, RONDAS + 1):
        if not errores:
            break
        log(f"  [Moon] vuelta {r}: {len(errores)} errores del compilador, los corrige Ollama")
        antes = {a: (copia / a).read_bytes() for a in {e[0] for e in errores} if (copia / a).is_file()}
        hechos = corregir(cfg, m, copia, errores, cambios, fallidos)
        if not hechos:
            break
        ahora = compilar(copia)
        if _peor(errores, ahora):
            log(f"  [Moon] vuelta {r}: no mejoró ({len(ahora)} errores); la deshago")
            for a, b in antes.items():
                (copia / a).write_bytes(b)
            fallidos.update(hechos)
        else:
            errores = ahora
    return errores


# ---------------------------------------------------------------- calificar
def medir(viejo, nuevo, moon, resultado):
    """Renglón por renglón: qué de Luna se conservó y qué del autor quedó. Un renglón adaptado cuenta como faltante: hay que verlo."""
    def renglones(archivos, a):
        return Counter(x.strip() for x in (_texto(archivos.get(a)) or "").splitlines() if len(x.strip()) > 3)
    r = {"luna": 0, "luna_faltan": [], "autor": 0, "autor_faltan": []}
    for a in sorted(set(moon) | set(nuevo)):
        v, fin = renglones(viejo, a), renglones(resultado, a)
        nuestro = renglones(moon, a) - v
        suyo = renglones(nuevo, a) - v if a in moon or a not in viejo else Counter()  # lo que Moon quitó no cuenta
        for clave, quien in (("luna", nuestro), ("autor", suyo)):
            r[clave] += quien.total()
            r[clave + "_faltan"] += [f"{a}: {x}" for x in (quien - fin).elements()]
    return r


# ---------------------------------------------------------------- todo junto
def _modelo(cfg):
    return (cfg.get("moon_actualizar") or {}).get("modelo") or parchador.modelo(cfg)


def preparar(cfg, hasta, log=print, con=None):
    """Escribe la versión `hasta` del autor en una copia de Moon y la compila. Moon no se toca. Devuelve el resumen."""
    raiz, base, m = codigo_moon._raiz(), codigo_moon._version(), con or _modelo(cfg)
    viejo, nuevo = del_autor(base), del_autor(hasta)
    archivos, piezas, cuenta = mezclar(viejo, nuevo, de_moon(raiz))
    log(f"  [Moon] {base} → {hasta}: {cuenta['iguales']} archivos entran tal cual, {cuenta['unidos']} se unen con los de Moon y hay "
        f"{cuenta['nuevos']} nuevos; {cuenta['chocan']} cambios se contradicen con lo nuestro y los escribe Ollama")
    escritos, fuera, hechos = [], [], 0
    todo = lo_nuevo(viejo, nuevo)
    trae, avisos = revisar_codigo(cfg, m, todo, log), riesgos(todo, de_moon(raiz))
    for a, partes in piezas.items():
        for k, p in enumerate(partes):
            if not isinstance(p, dict):
                continue
            hechos += 1
            codigo, motivo = escribir(cfg, m, a, partes, k, log)
            log(f"  [Moon] {hechos}/{cuenta['chocan']} {a}: {'escrito' if codigo is not None else 'fuera: ' + motivo[:140]}")
            if codigo is None:
                fuera.append({"archivo": a, "por": motivo, "cambio": p["autor"]})
                partes[k] = p["moon"]
            else:
                escritos.append({"archivo": a, "antes": p["moon"], "ahora": codigo})
                partes[k] = codigo
        archivos[a] = _junta(partes).encode()
    copia = rutas.FUENTES / "Moon-nueva" / hasta
    _volcar(copia, archivos)
    cambios = [c for a in nuevo if a in viejo and viejo[a] != nuevo[a] and None not in (_texto(viejo[a]), _texto(nuevo[a]))
               for c in pedazos(a, _texto(viejo[a]), _texto(nuevo[a]))]
    errores = dejar_compilando(cfg, m, copia, cambios, log)
    return {"base": base, "version": hasta, "carpeta": str(copia), "modelo": m, "cuenta": cuenta, "trae": trae, "avisos": avisos, "escritos": escritos, "fuera": fuera,
            "errores": [f"{a}:{n}: {e.splitlines()[0]}" for a, n, e in errores], "compila": not errores,
            "medida": medir(viejo, nuevo, de_moon(raiz), de_moon(copia))}


def _volcar(copia, archivos):
    """Deja en `copia` exactamente esos archivos (conserva target y node_modules para compilar rápido)."""
    copia.mkdir(parents=True, exist_ok=True)
    for f in de_moon(copia):
        if f not in archivos:
            (copia / f).unlink()
    for ruta, b in archivos.items():
        d = copia / ruta
        if not d.is_file() or d.read_bytes() != b:
            d.parent.mkdir(parents=True, exist_ok=True)
            d.write_bytes(b)


def texto(r):
    c = r["cuenta"]
    lineas = [f"Moon {r['base']} → {r['version']}: {c['iguales']} archivos del autor entraron tal cual, {c['unidos']} se unieron con los de Moon y "
              f"hay {c['nuevos']} nuevos; Ollama escribió {len(r['escritos'])} de los {c['chocan']} cambios que se contradecían con lo nuestro."]
    if d := r.get("medida"):
        lineas.append(f"De Luna se conservaron {d['luna'] - len(d['luna_faltan'])} de {d['luna']} renglones; del autor quedaron "
                      f"{d['autor'] - len(d['autor_faltan'])} de {d['autor']}.")
    if r["avisos"]:
        lineas.append("OJO, el código nuevo hace esto que Moon no hacía:\n" + "\n".join(f"- {a['archivo']}: {a['por']}" for a in r["avisos"]))
    if r["fuera"]:
        lineas.append("Quedaron fuera:\n" + "\n".join(f"- {f['archivo']}: {f['por'][:200]}" for f in r["fuera"]))
    lineas.append("Compila completo." if r["compila"] else f"NO compila todavía ({len(r['errores'])} errores), así que no se puede instalar:\n"
                  + "\n".join("- " + e[:200] for e in r["errores"][:10]))
    return "\n".join(lineas)


# ---------------------------------------------------------------- instalar
def _ficha(version):
    return rutas.FUENTES / "Moon-nueva" / f"{version}.json"


def lista(version):
    """La actualización ya escrita y compilada, si sigue sirviendo (Moon no cambió desde entonces)."""
    try:
        r = json.loads(_ficha(version).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return r if r["compila"] and r["huella"] == huella() and Path(r["carpeta"]).is_dir() else None


def huella():
    import hashlib
    h = hashlib.sha256()
    for ruta, b in sorted(de_moon(codigo_moon._raiz()).items()):
        h.update(ruta.encode() + b)
    return h.hexdigest()


def dejar_lista(cfg, version, log=print):
    r = lista(version)
    if not r:
        antes = huella()
        r = {**preparar(cfg, version, log), "huella": antes}
        _ficha(version).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return r


def actualizar(cfg, version=None, log=print):
    """(texto, previo para deshacer). El usuario ya dijo que sí. Si no compila o algo se ve mal, Moon queda igual."""
    from .herramientas import norbanner, norbanner_luna, norbanner_update as nu
    version = version or nu.ultima()
    if norbanner._v(version) <= norbanner._v(codigo_moon._version()):
        raise RuntimeError(f"Moon ya tiene lo de la {codigo_moon._version()}; no hay nada nuevo.")
    ya = lista(version)
    r = ya or dejar_lista(cfg, version, log)
    if not r["compila"]:
        raise RuntimeError(texto(r) + "\nMoon no se tocó.")
    if r["avisos"] and not ya:
        raise RuntimeError(texto(r) + "\nLa dejé lista SIN instalar para que lo veas. Si estás de acuerdo, pídeme otra vez «actualiza Moon».")
    destino, copia = nu.carpeta(version), Path(r["carpeta"])
    if destino.exists():
        raise RuntimeError(f"Ya existe {destino}; no la reemplazo.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    copia.rename(destino)
    try:
        hecho, prev = nu.actualizar(cfg, version)
    except BaseException:
        destino.rename(copia)  # Moon sigue siendo el de antes
        raise
    est = norbanner_luna.leer_estado()
    est.update(revisada=version, base_autor=version, pendientes=[])
    norbanner_luna.guardar_estado(est)
    return texto(r) + "\n" + hecho, prev
