"""Luna se repara sola (2026-12-27, usuario: "quiero que ollama o luna sean auto reparables", "las pruebas las debe hacer
ollama", "porque no todos los equipos son iguales").

Cuando el código de Luna truena en ESTA PC, el error se anota con sus datos reales. Después, sin juego abierto, Ollama escribe
la prueba que lo reproduce Y la función corregida. Este archivo no sabe arreglar nada: solo mide y pone límites.

  1. La prueba de Ollama debe FALLAR con el código viejo y PASAR con el nuevo (si no, no demuestra nada).
  2. Se ensaya en una copia, con un guardia que no deja lanzar programas, borrar, usar internet ni escribir fuera del ensayo.
  3. No puede romper ninguna prueba que antes pasaba.
  4. Se respalda, se cambia UNA función, se comprueba que carga; si no carga, se regresa sola.
Si la función lanza programas, borra o cambia Windows, no se aplica sin permiso. Los archivos que ponen los límites no se tocan.
"""
import ast
import builtins
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field

from . import nucleo, rutas, taller_py
from .herramientas import sistema

RAIZ = Path(__file__).resolve().parent.parent
APRENDIDOS = Path(__file__).with_name("arreglos_aprendidos.json")
RUTA = None  # las pruebas ponen aquí un archivo temporal
PROTEGIDOS = {"autoreparar", "taller", "taller_py", "cerebro", "consola", "nucleo", "rutas", "permiso_pruebas", "moon_actualizar",
              "sistema", "__main__"}
# Errores de programación. Los de red, permisos o tiempo no se arreglan cambiando el código.
DE_CODIGO = (TypeError, LookupError, AttributeError, NameError, ArithmeticError, ValueError, AssertionError)
RIESGO = {"subprocess", "Popen", "system", "startfile", "unlink", "remove", "rmtree", "rmdir", "rename", "replace_file", "winreg",
          "ctypes", "como_admin", "_ps", "socket", "urlopen", "write_text", "write_bytes", "open", "kill", "terminate"}
GUARDAS = {"confirmar", "preguntar", "preguntar_confirmacion", "_si", "entrada", "bitacora", "revisar"}
SEGUROS = (set(dir(builtins)) - {"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals",
                                 "vars", "input", "breakpoint"}) | taller_py.ATRIBUTOS
MAX_INTENTOS, REINTENTO_DIAS = 4, 7
SIN = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)

GUARDIA = r'''
import os, sys
RAIZ = os.path.normcase(os.path.abspath(os.environ["LUNA_ENSAYO"]))
NO = {"subprocess.Popen", "os.system", "os.startfile", "os.remove", "os.rename", "os.rmdir", "shutil.rmtree", "socket.connect",
      "winreg.SetValue", "winreg.CreateKey", "winreg.DeleteKey", "winreg.DeleteValue", "os.kill"}
def _guardia(evento, args):
    if evento in NO:
        ruta = args[0] if args else ""
        if evento in ("os.remove", "os.rename", "os.rmdir", "shutil.rmtree") and isinstance(ruta, (str, os.PathLike)) \
                and os.path.normcase(os.path.abspath(ruta)).startswith(RAIZ):
            return
        raise PermissionError(f"el ensayo no permite {evento}")
    if evento == "open" and isinstance(args[0], (str, os.PathLike)) and isinstance(args[2], int) \
            and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
        ruta = os.path.normcase(os.path.abspath(args[0]))
        if not ruta.startswith(RAIZ) and not ruta.endswith(("\\nul", "\\conout$", "\\conin$")):
            raise PermissionError(f"el ensayo no permite escribir en {args[0]}")
sys.addaudithook(_guardia)
'''


class Arreglo(BaseModel):
    causa: str = Field(max_length=300, description="por qué truena, en español y en una frase")
    prueba: str = Field(description="archivo pytest completo con UNA función test_ que reproduce el error")
    funcion: str = Field(description="la función completa corregida, sin nada más")


# ---------------------------------------------------------------- anotar lo que truena
def _ruta():
    return Path(RUTA) if RUTA else sistema.CARPETA / "errores_luna.json"


def errores():
    try:
        return json.loads(_ruta().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar(todo):
    _ruta().write_text(json.dumps(todo, ensure_ascii=False, indent=1), encoding="utf-8")


def anotar(error, raiz=None):
    """Guarda un error del código de Luna con los datos que lo causaron. Nunca truena ni tapa el error original."""
    if not RUTA and "PYTEST_CURRENT_TEST" in os.environ or not isinstance(error, DE_CODIGO):
        return None
    try:
        base = (Path(raiz or RAIZ) / "luna").resolve()
        marcos = [(f, n) for f, n in traceback.walk_tb(error.__traceback__) if base in Path(f.f_code.co_filename).resolve().parents]
        if not marcos:
            return None
        marco, linea = marcos[-1]
        archivo = Path(marco.f_code.co_filename).resolve().relative_to(base).as_posix()
        funcion = _funcion_en((base / archivo).read_text(encoding="utf-8"), linea=linea)
        if not funcion or Path(archivo).stem in PROTEGIDOS:
            return None
        clave = f"{archivo}:{funcion.name}:{type(error).__name__}"
        todo = errores()
        previo = todo.get(clave, {})
        todo[clave] = {"archivo": archivo, "funcion": funcion.name, "error": f"{type(error).__name__}: {error}"[:400],
                       "linea": (base / archivo).read_text(encoding="utf-8").splitlines()[linea - 1].strip()[:200],
                       "datos": {k: repr(v)[:200] for k, v in list(marco.f_locals.items())[:12]},
                       "veces": previo.get("veces", 0) + 1, "ultimo": f"{datetime.now():%Y-%m-%dT%H:%M:%S}",
                       "estado": "pendiente" if previo.get("estado") in (None, "arreglado") else previo["estado"],
                       "intento": previo.get("intento")}
        _guardar(todo)
        return clave
    except Exception:  # noqa: BLE001 - anotar un error no puede causar otro
        return None


# ---------------------------------------------------------------- leer y revisar código
def _funcion_en(codigo, nombre=None, linea=None):
    """La función de primer nivel con ese nombre, o la que contiene esa línea."""
    for n in ast.parse(codigo).body:
        if isinstance(n, ast.FunctionDef) and (n.name == nombre or linea and n.lineno <= linea <= n.end_lineno):
            return n
    return None


def _trozo(codigo, n):
    ini = min([n.lineno, *(d.lineno for d in n.decorator_list)])
    return "\n".join(codigo.splitlines()[ini - 1:n.end_lineno])


def _cambiar(codigo, nombre, nueva):
    n, lineas = _funcion_en(codigo, nombre), codigo.splitlines()
    ini = min([n.lineno, *(d.lineno for d in n.decorator_list)])
    return "\n".join(lineas[:ini - 1] + nueva.strip("\n").splitlines() + lineas[n.end_lineno:]) + "\n"


def _palabras(n):
    r = set()
    for x in ast.walk(n):
        if isinstance(x, ast.Name):
            r.add(x.id)
        elif isinstance(x, ast.Attribute):
            r.add(x.attr)
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            r |= {p for a in x.names for p in a.name.split(".")} | set((getattr(x, "module", "") or "").split("."))
    return r - {""}


def _cuenta(n, que):
    return sum(isinstance(x, ast.Call) and (getattr(x.func, "id", None) or getattr(x.func, "attr", None)) in que for x in ast.walk(n))


def _llamadas(n):
    return {getattr(x.func, "id", None) or getattr(x.func, "attr", None) for x in ast.walk(n) if isinstance(x, ast.Call)} - {None}


def _tapan(n):
    return sum(isinstance(x, ast.ExceptHandler) and (x.type is None or getattr(x.type, "id", "") in ("Exception", "BaseException"))
               for x in ast.walk(n))


def riesgosa(n):
    return bool(_palabras(n) & RIESGO)


def revisar(nueva, vieja):
    """None si el cambio está permitido; si no, el motivo (se le regresa a Ollama)."""
    try:
        cuerpo = ast.parse(nueva).body
    except (SyntaxError, ValueError) as e:
        return f"error de sintaxis en funcion: {e}"
    if len(cuerpo) != 1 or not isinstance(cuerpo[0], ast.FunctionDef) or cuerpo[0].name != vieja.name:
        return f"funcion debe traer solo la función {vieja.name}, completa y sin imports afuera"
    n = cuerpo[0]
    if ast.dump(n.args) != ast.dump(vieja.args) or [ast.dump(d) for d in n.decorator_list] != [ast.dump(d) for d in vieja.decorator_list]:
        return "no cambies los parámetros ni los decoradores"
    if ast.dump(n) == ast.dump(vieja):
        return "la función quedó igual, no arreglaste nada"
    propios = {x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)} | {
        x.arg for x in ast.walk(n) if isinstance(x, ast.arg)} | {x.name for x in ast.walk(n) if isinstance(x, ast.ExceptHandler) and x.name}
    if raros := _palabras(n) - _palabras(vieja) - propios - SEGUROS:
        return f"no puedes agregar: {', '.join(sorted(raros))}. Arréglalo con lo que la función ya usaba"
    if _cuenta(n, GUARDAS) < _cuenta(vieja, GUARDAS):
        return "no quites las preguntas al usuario, las revisiones ni el registro en la bitácora"
    if faltan := _llamadas(vieja) - _llamadas(n) - SEGUROS:  # 2026-12-27: aceptó un arreglo que dejó de revisar is_running()
        return f"quitaste {', '.join(sorted(faltan))}: conserva todo lo que la función ya hacía"
    if _tapan(n) > _tapan(vieja):
        return "no escondas el error con except Exception: corrige la causa"
    return None


def sin_imports(nueva, fuente):
    """Quita los imports de arriba que el archivo ya tiene: Ollama los repite y no cambian nada. Lo demás se deja para `revisar`."""
    try:
        cuerpo, tiene = ast.parse(nueva).body, {ast.dump(n) for n in ast.parse(fuente).body if isinstance(n, (ast.Import, ast.ImportFrom))}
    except (SyntaxError, ValueError):
        return nueva
    sobran = [n for n in cuerpo if ast.dump(n) in tiene]
    if not sobran or len(cuerpo) - len(sobran) != 1 or cuerpo[-1] in sobran:
        return nueva
    return _trozo(nueva, cuerpo[-1]) + "\n" if isinstance(cuerpo[-1], ast.FunctionDef) else nueva


def revisar_prueba(prueba, modulo):
    try:
        arbol = ast.parse(prueba)
    except (SyntaxError, ValueError) as e:
        return f"error de sintaxis en prueba: {e}"
    pruebas = [n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    if len(pruebas) != 1 or not any(isinstance(x, ast.Assert) or getattr(x, "attr", "") == "raises" for x in ast.walk(pruebas[0])):
        return "prueba debe tener UNA función test_ con al menos un assert"
    if any(isinstance(x, ast.Try) for x in ast.walk(arbol)):
        return "la prueba no puede llevar try/except: llama a la función, deja que el error salga solo y compara el resultado con assert"
    for n in ast.walk(arbol):
        # time, psutil y SimpleNamespace no dan nada nuevo: ya se llega a ellos por el módulo, y las palabras de riesgo se revisan igual.
        if isinstance(n, ast.Import) and any(a.name not in ("pytest", "time", "psutil") for a in n.names) or isinstance(n, ast.ImportFrom) and not (
                n.module == "types" and all(a.name == "SimpleNamespace" for a in n.names) or n.module == f"luna.{modulo}" or n.module == "luna" and all(a.name == modulo for a in n.names)):
            return f"la prueba solo puede importar pytest y luna.{modulo}"
    if malas := _palabras(arbol) & (RIESGO | {"exec", "eval", "compile", "__import__", "globals", "os", "sys", "skip", "xfail"}):
        return f"la prueba no puede usar: {', '.join(sorted(malas))}"
    return None


# ---------------------------------------------------------------- ensayo en una copia
def _python():
    p = Path(sys.executable)
    return str(p.with_name("python.exe") if p.name.lower() == "pythonw.exe" else p)


def _pytest(copia, que, guardia=False, tiempo=900):
    entorno = {**os.environ, "PYTHONPATH": str(copia), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    entorno.pop("PYTEST_CURRENT_TEST", None)
    extra = []
    if guardia:
        (copia / "luna_guardia_ensayo.py").write_text(GUARDIA, encoding="utf-8")
        entorno["LUNA_ENSAYO"] = str(copia)
        extra = ["-p", "luna_guardia_ensayo", f"--basetemp={copia / '_tmp'}"]
    r = subprocess.run([_python(), "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra, *que], cwd=copia, env=entorno, timeout=tiempo,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=SIN)
    return r.returncode, r.stdout + r.stderr


def _porque(salida):
    """Lo que Ollama necesita leer para corregirse: las líneas del error, no los adornos de pytest."""
    return "\n".join([x for x in salida.splitlines() if x.startswith(("E ", ">"))][-14:])[-900:] or salida[-700:]


def _fallan(salida):
    return set(re.findall(r"^(?:FAILED|ERROR) (\S+)", salida, re.M))


def ensayar(raiz, archivo, nombre, arreglo):
    """None si el arreglo demuestra servir; si no, qué falló."""
    copia = raiz.parent / f"{raiz.name}-ensayo"
    shutil.rmtree(copia, ignore_errors=True)
    try:
        shutil.copytree(raiz, copia, ignore=shutil.ignore_patterns(".venv*", "__pycache__", ".git", ".pytest_cache", "*.log"))
        destino, prueba = copia / "luna" / archivo, copia / "tests" / nombre_prueba(archivo, arreglo, raiz)
        viejo = destino.read_text(encoding="utf-8")
        prueba.parent.mkdir(exist_ok=True)
        prueba.write_text(arreglo["prueba"], encoding="utf-8")
        cod, salida = _pytest(copia, [str(prueba)], guardia=True, tiempo=120)
        if cod == 0:
            return "tu prueba pasa con el código viejo: no reproduce el error"
        if cod != 1 or arreglo["tipo"] not in salida:
            return f"tu prueba no reproduce el error {arreglo['tipo']}:\n{_porque(salida)}"
        destino.write_text(_cambiar(viejo, nombre, arreglo["funcion"]), encoding="utf-8")
        cod, salida = _pytest(copia, [str(prueba)], guardia=True, tiempo=120)
        if cod:
            return f"con tu función la prueba sigue fallando:\n{_porque(salida)}"
        cod, salida = _pytest(copia, ["tests"])
        if cod:
            nuevas = _fallan(salida)
            destino.write_text(viejo, encoding="utf-8")
            antes = _fallan(_pytest(copia, ["tests", f"--ignore={prueba}"])[1])
            if not nuevas or nuevas - antes:
                return f"tu función rompe otras pruebas: {', '.join(sorted(nuevas - antes)[:4]) or salida[-500:]}"
        return None
    except subprocess.TimeoutExpired:
        return "el ensayo tardó demasiado: puede ser un ciclo sin fin"
    finally:
        shutil.rmtree(copia, ignore_errors=True)


def nombre_prueba(archivo, arreglo, raiz):
    base = f"test_reparado_{Path(archivo).stem}_{arreglo['nombre']}"
    n = 1
    while (raiz / "tests" / f"{base}_{n}.py").exists():
        n += 1
    return f"{base}_{n}.py"


# ---------------------------------------------------------------- Ollama escribe
SISTEMA = """Eres Luna y reparas tu propio código Python en esta PC. Te doy un error REAL, la función donde truena y los datos que tenía.
Escribe:
- causa: por qué truena.
- prueba: un archivo pytest con UNA función test_ que llame a {modulo}.{nombre} con datos como los reales, de modo que HOY truene con ese
  mismo error, y con assert del resultado correcto. No uses pytest.raises para el error: después del arreglo la función NO debe tronar.
  Importa solo así: from luna import {modulo}. Usa monkeypatch para reemplazar lo que consulte a la PC.
- funcion: la función {nombre} completa y corregida. Mismos parámetros. Cambia lo menos posible, no agregues imports ni escondas el error."""


def lecciones(error, funcion):
    """Arreglos ya demostrados que se parecen a este (2026-12-27, usuario: "enséñale a ollama cómo lo arreglaste"). Solo se enseñan
    si coinciden el tipo de error y lo que usa la función: en los demás casos el pedido no cambia."""
    try:
        todas = json.loads(APRENDIDOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    tipo, palabras = error.split(":")[0], _palabras(funcion)
    return "".join(f"\n\nUn error parecido que ya se arregló (es OTRA función: aprende la idea, no la copies).\nCausa: {x['causa']}\n"
                   f"Arreglo: {x['arreglo']}\nCómo probarlo: {x['como_probarlo']}\nAntes:\n{x['antes']}\nDespués:\n{x['despues']}\n"
                   f"Su prueba:\n{x['prueba']}" for x in todas if x["error"] == tipo and set(x["usa"]) <= palabras)


def proponer(cfg, e, fuente, funcion, fallos):
    from . import cerebro
    modulo = Path(e["archivo"]).stem
    texto = (f"Error: {e['error']}\nLínea: {e['linea']}\nDatos en ese momento: {json.dumps(e['datos'], ensure_ascii=False)[:1500]}\n\n"
             f"Función en luna/{e['archivo']}:\n{_trozo(fuente, funcion)}{lecciones(e['error'], funcion)}")
    mensajes = [{"role": "system", "content": SISTEMA.format(modulo=modulo, nombre=funcion.name)}, {"role": "user", "content": texto}]
    if fallos:
        a, motivo = fallos[-1]
        mensajes += [{"role": "assistant", "content": json.dumps({k: a[k] for k in ("causa", "prueba", "funcion")}, ensure_ascii=False)},
                     {"role": "user", "content": f"No sirvió: {motivo}\nCorrígelo y manda las tres partes completas."}]
    with nucleo.turno_ollama(timeout=5):
        r = nucleo.chat_json(cfg, cerebro._modelo(cfg), mensajes, Arreglo,
                             options={"num_ctx": 8192, "num_predict": 2600, "temperature": 0.1 + 0.2 * len(fallos)})
    return r.model_dump()


# ---------------------------------------------------------------- aplicar, deshacer
def _huella(b):
    return hashlib.sha256(b).hexdigest()


def _carga(raiz, archivo):
    modulo = "luna." + archivo[:-3].replace("/", ".")
    return subprocess.run([_python(), "-c", f"import {modulo}"], cwd=raiz, env={**os.environ, "PYTHONPATH": str(raiz)}, timeout=120,
                          capture_output=True, stdin=subprocess.DEVNULL, creationflags=SIN).returncode == 0


def aplicar(raiz, archivo, huella, arreglo):
    destino = raiz / "luna" / archivo
    original = destino.read_bytes()
    if _huella(original) != huella:
        return False, "el archivo cambió mientras lo ensayaba; lo intento otro día"
    respaldo = (rutas.RESPALDOS if raiz == RAIZ else raiz / "respaldos") / "autoreparar" / f"{datetime.now():%Y%m%d-%H%M%S}"
    respaldo.mkdir(parents=True, exist_ok=True)
    (respaldo / destino.name).write_bytes(original)
    nuevo = _cambiar(original.decode("utf-8").replace("\r\n", "\n"), arreglo["nombre"], arreglo["funcion"])
    if b"\r\n" in original:
        nuevo = nuevo.replace("\n", "\r\n")
    temporal = destino.with_suffix(".nuevo")
    temporal.write_bytes(nuevo.encode("utf-8"))
    os.replace(temporal, destino)
    if not _carga(raiz, archivo):
        destino.write_bytes(original)
        return False, "al ponerlo no cargó; regresé el archivo como estaba"
    prueba = raiz / "tests" / nombre_prueba(archivo, arreglo, raiz)
    prueba.write_text(arreglo["prueba"], encoding="utf-8")
    (respaldo / "datos.json").write_text(json.dumps({"archivo": str(destino), "prueba": str(prueba), "puesto": _huella(destino.read_bytes()),
                                                     "causa": arreglo["causa"]}, ensure_ascii=False), encoding="utf-8")
    return True, f"arreglé {archivo} ({arreglo['nombre']}): {arreglo['causa']}"


def deshacer(raiz=None):
    raiz = raiz or RAIZ
    carpeta = (rutas.RESPALDOS if raiz == RAIZ else raiz / "respaldos") / "autoreparar"
    for r in sorted(carpeta.glob("*/datos.json"), reverse=True):
        d = json.loads(r.read_text(encoding="utf-8"))
        destino = Path(d["archivo"])
        if _huella(destino.read_bytes()) != d["puesto"]:
            return f"{destino.name} cambió después de mi arreglo: no lo piso. La copia de antes está en {r.parent}"
        destino.write_bytes((r.parent / destino.name).read_bytes())
        Path(d["prueba"]).unlink(missing_ok=True)
        r.rename(r.with_name("deshecho.json"))
        return f"Regresé {destino.name} a como estaba antes de mi arreglo."
    return "No hay ningún arreglo mío que deshacer."


def reparar(cfg, clave, raiz=None, confirmar=None, proponer_fn=proponer, log=print):
    """(arreglado, texto). Sin `confirmar`, lo riesgoso se queda pendiente de permiso."""
    raiz = Path(raiz or RAIZ)
    todo = errores()
    e = todo[clave]

    def fin(estado, ok, texto):
        d = errores()
        d.setdefault(clave, e).update(estado=estado, intento=f"{datetime.now():%Y-%m-%dT%H:%M:%S}", detalle=texto[:300])
        _guardar(d)
        return ok, texto
    if Path(e["archivo"]).stem in PROTEGIDOS:
        return fin("protegido", False, f"{e['archivo']} pone mis límites: no lo cambio yo sola")
    crudo = (raiz / "luna" / e["archivo"]).read_bytes()
    fuente = crudo.decode("utf-8").replace("\r\n", "\n")
    funcion = _funcion_en(fuente, e["funcion"])
    if not funcion:
        return fin("arreglado", False, "esa función ya no existe")
    if len(_trozo(fuente, funcion)) > 7000:
        return fin("no pude", False, f"{e['funcion']} es demasiado larga para repararla sola")
    if riesgosa(funcion) and not confirmar:
        return fin("permiso", False, f"{e['funcion']} toca Windows o archivos: la arreglo con tu permiso (`luna autoreparar`)")
    fallos = []
    for n in range(1, MAX_INTENTOS + 1):
        try:
            a = proponer_fn(cfg, e, fuente, funcion, fallos)
        except ValueError as mal:  # respuesta sin forma (JSON cortado): cuenta como intento, no tumba la reparación
            log(f"  [autoreparar] intento {n}: {str(mal)[:160]}")
            continue
        a["funcion"] = sin_imports(a["funcion"], fuente)
        a.update(nombre=e["funcion"], tipo=e["error"].split(":")[0])
        motivo = (revisar(a["funcion"], funcion) or revisar_prueba(a["prueba"], Path(e["archivo"]).stem)
                  or ensayar(raiz, e["archivo"], e["funcion"], a))
        if not motivo:
            break
        log(f"  [autoreparar] intento {n}: {motivo.splitlines()[0][:160]}")
        fallos.append((a, motivo[:900]))
    else:
        return fin("no pude", False, f"no logré arreglar {e['funcion']} ({e['error'][:120]}); no cambié nada")
    if riesgosa(funcion):
        log(f"\nCausa: {a['causa']}\nCambio en luna/{e['archivo']}:\n{a['funcion']}")
        if not confirmar(f"¿Aplicar este arreglo a {e['funcion']}? (s/N): "):
            return fin("permiso", False, "No lo apliqué.")
    ok, texto = aplicar(raiz, e["archivo"], _huella(crudo), a)
    sistema.bitacora("autoreparar", "aplicado" if ok else "falló", {"error": e["error"], "archivo": e["archivo"]}, None, texto, origen="luna")
    return fin("arreglado" if ok else "pendiente", ok, texto)


def ciclo(cfg, log=print, ahora=None):
    """Un error por vuelta, el que más se repite. Devuelve el texto para avisar, o ""."""
    if not cfg.get("vigia", {}).get("autoreparar", True):
        return ""
    limite = ((ahora or datetime.now()) - timedelta(days=REINTENTO_DIAS)).isoformat()
    tocan = [k for k, e in errores().items() if e["estado"] == "pendiente" or e["estado"] == "no pude" and (e.get("intento") or "") < limite]
    if not tocan:
        return ""
    clave = max(tocan, key=lambda k: errores()[k]["veces"])
    ok, texto = reparar(cfg, clave, log=log)
    log(f"autoreparar: {texto}")
    return f"Me reparé sola: {texto}. Para regresar: `luna autoreparar deshacer`" if ok else ""


def interactivo(cfg, confirmar):
    todo = {k: e for k, e in errores().items() if e["estado"] != "arreglado"}
    if not todo:
        return "No tengo errores míos anotados."
    r = []
    for k, e in todo.items():
        print(f"- luna/{e['archivo']}, {e['funcion']}: {e['error'][:160]} ({e['veces']} veces, {e['estado']})")
    for k in todo:
        if todo[k]["estado"] != "protegido" and confirmar(f"¿Intento reparar {todo[k]['funcion']}? (s/N): "):
            r.append(reparar(cfg, k, confirmar=confirmar)[1])
    return "\n".join(r) or "No cambié nada."
