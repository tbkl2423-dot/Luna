"""Investigaciones guardadas, evidencia y métricas de cada etapa."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from filelock import FileLock

from . import cache_web_luna, extras, fuentes, registro_luna, sensores, web


def _tablas(con):
    con.execute("""CREATE TABLE IF NOT EXISTS investigaciones (
        id TEXT PRIMARY KEY, fecha TEXT, pregunta TEXT, url TEXT, etapa TEXT,
        hallazgos TEXT, respuesta TEXT, error TEXT, reanudaciones INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS evidencias (
        id TEXT, posicion INTEGER, contenido TEXT NOT NULL, sha256 TEXT NOT NULL,
        PRIMARY KEY (id, posicion))""")
    con.execute("""CREATE TABLE IF NOT EXISTS tokens_etapa_luna (
        id TEXT, rol TEXT, modelo TEXT, entrada INTEGER, salida INTEGER)""")
    con.execute("""CREATE TABLE IF NOT EXISTS modelos_etapa_luna (
        metrica INTEGER PRIMARY KEY, proveedor TEXT NOT NULL, modelo TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS borradores_luna (
        id TEXT PRIMARY KEY, hash_fuentes TEXT NOT NULL, contenido TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS fuentes_expediente (
        id TEXT, posicion INTEGER, url TEXT, fecha TEXT, metodo TEXT,
        PRIMARY KEY (id, posicion))""")
    con.execute("""CREATE TABLE IF NOT EXISTS metricas_luna (
        id TEXT, fecha TEXT, etapa TEXT, rol TEXT, estado TEXT, segundos REAL)""")


def crear(pregunta, url, cfg):
    with registro_luna.abrir(cfg) as con:
        return encolar(con, pregunta, url)


def encolar(con, pregunta, url):
    _tablas(con)
    id_trabajo = uuid4().hex[:12]
    con.execute("""INSERT INTO investigaciones (id, fecha, pregunta, url, etapa)
                   VALUES (?, ?, ?, ?, 'plan')""",
                (id_trabajo, datetime.now().isoformat(timespec="seconds"), pregunta, url))
    return id_trabajo


class PresupuestoAgotado(RuntimeError):
    pass


def _cargar(id_trabajo, cfg):
    with registro_luna.abrir(cfg) as con:
        _tablas(con)
        trabajo = con.execute("SELECT * FROM investigaciones WHERE id=?", (id_trabajo,)).fetchone()
    if trabajo is None:
        raise ValueError("No existe esa investigación.")
    return trabajo


def _hash(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


def continuar(id_trabajo, cfg, reanudada=False):
    if len(id_trabajo) != 12 or any(c not in "0123456789abcdef" for c in id_trabajo):
        raise ValueError("Identificador de investigación inválido.")
    candado = sensores.carpeta(cfg) / f"luna-investiga-{id_trabajo}.lock"
    with FileLock(candado, timeout=0):
        trabajo = _cargar(id_trabajo, cfg)
        if trabajo["etapa"] == "informe":
            return trabajo["respuesta"]
        if not cfg["internet"]["activo"]:
            raise ValueError("La búsqueda en internet está desactivada en Luna.")
        with registro_luna.abrir(cfg) as con:
            con.execute("UPDATE investigaciones SET reanudaciones=reanudaciones+?, error=NULL WHERE id=?",
                        (int(reanudada), id_trabajo))
        pregunta = trabajo["pregunta"]
        opciones = cfg.get("investigaciones", {})
        plazo = monotonic() + max(1, int(opciones.get("segundos_por_turno", 300)))
        paginas_max = min(4, max(1, int(opciones.get("max_paginas", 3))))
        llamadas = max(2, int(opciones.get("max_llamadas_ollama", 4)))

        def antes_llamada():
            nonlocal llamadas
            if monotonic() >= plazo or not llamadas:
                raise PresupuestoAgotado("Presupuesto de investigación agotado.")
            llamadas -= 1

        def medir(etapa, rol, estado, segundos):
            with registro_luna.abrir(cfg) as con:
                evento = con.execute("INSERT INTO metricas_luna VALUES (?, ?, ?, ?, ?, ?)",
                                     (id_trabajo, datetime.now().isoformat(timespec="seconds"),
                                      etapa, rol, estado, segundos))
                modelo = cfg.get("agentes", {}).get(rol, {}).get("modelo")
                if rol in ("tutor", "verificador") and modelo:
                    con.execute("INSERT INTO modelos_etapa_luna VALUES (?, ?, ?)",
                                (evento.lastrowid, "ollama", modelo))

        def registrar_tokens(rol, modelo, datos):
            entrada, salida = datos.get("prompt_eval_count"), datos.get("eval_count")
            if type(entrada) is int and type(salida) is int:
                with registro_luna.abrir(cfg) as con:
                    con.execute("INSERT INTO tokens_etapa_luna VALUES (?,?,?,?,?)",
                                (id_trabajo, rol, modelo, entrada, salida))

        etapa = trabajo["etapa"]
        inicio = monotonic()
        try:
            if trabajo["hallazgos"] is None:
                hallazgos = ([{"href": trabajo["url"], "body": ""}] if trabajo["url"]
                             else web.resultados(pregunta, cfg)[:paginas_max])
                if not hallazgos:
                    raise RuntimeError("La búsqueda no devolvió resultados. Puedes volver a intentarlo.")
                with registro_luna.abrir(cfg) as con:
                    con.execute("UPDATE investigaciones SET hallazgos=?, etapa='recoleccion' WHERE id=?",
                                (json.dumps(hallazgos), id_trabajo))
                medir("plan", "buscador", "ok", monotonic() - inicio)
            else:
                hallazgos = json.loads(trabajo["hallazgos"])
            etapa, inicio = "recoleccion", monotonic()
            fragmentos = _recolectar(cfg, id_trabajo, pregunta, hallazgos, medir, plazo)
            huella_fuentes = _hash(json.dumps(fragmentos, ensure_ascii=False))
            with registro_luna.abrir(cfg) as con:
                anterior = con.execute("SELECT contenido FROM borradores_luna WHERE id=? AND hash_fuentes=?",
                                       (id_trabajo, huella_fuentes)).fetchone()
                etapa, inicio = ("verificacion" if anterior else "sintesis"), monotonic()
                con.execute("UPDATE investigaciones SET etapa=? WHERE id=?", (etapa, id_trabajo))

            def guardar_borrador(borrador):
                nonlocal etapa, inicio
                etapa, inicio = "verificacion", monotonic()
                with registro_luna.abrir(cfg) as con:
                    con.execute("INSERT OR REPLACE INTO borradores_luna VALUES (?,?,?)",
                                (id_trabajo, huella_fuentes, json.dumps(borrador, ensure_ascii=False)))
                    con.execute("UPDATE investigaciones SET etapa=? WHERE id=?", (etapa, id_trabajo))

            respuesta = fuentes.responder(
                pregunta, fragmentos, cfg, informar=medir, antes_llamada=antes_llamada,
                borrador=json.loads(anterior["contenido"]) if anterior else None, guardar=guardar_borrador,
                tokens=registrar_tokens,
            )
            with registro_luna.abrir(cfg) as con:
                con.execute("UPDATE investigaciones SET etapa='informe', respuesta=? WHERE id=?",
                            (respuesta, id_trabajo))
            medir("informe", "Luna", "ok", monotonic() - inicio)
            return respuesta
        except (Exception, KeyboardInterrupt) as error:
            with registro_luna.abrir(cfg) as con:
                con.execute("UPDATE investigaciones SET error=? WHERE id=?",
                            (type(error).__name__, id_trabajo))
            if isinstance(error, PresupuestoAgotado):
                medir(etapa, "Luna", "pausa", monotonic() - inicio)
                with registro_luna.abrir(cfg) as con:
                    urls = [f["url"] for f in con.execute(
                        "SELECT url FROM fuentes_expediente WHERE id=? ORDER BY posicion", (id_trabajo,)
                    )]
                texto = f"{error} Retoma con luna investiga retomar {id_trabajo}."
                return texto + ("\n\nFuentes guardadas\n" + "\n".join(urls) if urls else "")
            medir(etapa, "Luna", "fallo", monotonic() - inicio)
            raise


def _recolectar(cfg, id_trabajo, pregunta, hallazgos, medir, plazo):
    fragmentos = []
    for posicion, resultado in enumerate(hallazgos):
        with registro_luna.abrir(cfg) as con:
            fila = con.execute("SELECT contenido, sha256 FROM evidencias WHERE id=? AND posicion=?",
                               (id_trabajo, posicion)).fetchone()
        if fila is not None:
            if _hash(fila["contenido"]) != fila["sha256"]:
                raise ValueError("Una evidencia guardada no coincide con su huella.")
            fragmentos.extend(json.loads(fila["contenido"]))
            continue
        if monotonic() >= plazo:
            raise PresupuestoAgotado("Presupuesto agotado durante la recolección.")
        inicio = monotonic()
        url = resultado["href"]
        cache_habilitada = (cfg.get("investigaciones", {}).get("cache_condicional", False)
                            and cfg["internet"].get("extractor", "crawl4ai") == "crawl4ai")
        datos = cache_web_luna.extraer(url, cfg) if cache_habilitada else None
        if datos:
            destino, texto, metodo = datos
            nuevos = [(destino, extras._pasajes(texto, pregunta))]
        else:
            nuevos = extras.recolectar(pregunta, cfg, [resultado])
            metodo = ("fragmento" if nuevos and nuevos[0][0].endswith(" (fragmento del buscador)")
                      else "html")
        if not nuevos:
            medir("recoleccion", "extractor", "sin_fuente", monotonic() - inicio)
            continue
        serial = json.dumps(nuevos, ensure_ascii=False)
        with registro_luna.abrir(cfg) as con:
            con.execute("INSERT INTO evidencias VALUES (?, ?, ?, ?)",
                        (id_trabajo, posicion, serial, _hash(serial)))
            con.execute("INSERT INTO fuentes_expediente VALUES (?,?,?,?,?)", (
                id_trabajo, posicion, url, datetime.now().isoformat(timespec="seconds"), metodo,
            ))
        medir("recoleccion", "extractor", metodo, monotonic() - inicio)
        fragmentos.extend(nuevos)
    if not fragmentos:
        raise RuntimeError("No se pudo recuperar ninguna fuente. Puedes reanudar la investigación.")
    return fragmentos


def listar(cfg):
    with registro_luna.abrir(cfg) as con:
        _tablas(con)
        filas = con.execute("SELECT id, fecha, pregunta, etapa, error FROM investigaciones ORDER BY fecha DESC LIMIT 20")
        return "\n".join(
            f"{r['id']}  {r['etapa']}  {r['fecha']}  {r['pregunta'][:90]}"
            + (f" ({r['error']})" if r["error"] else "") for r in filas
        ) or "Todavía no hay investigaciones guardadas."


def metricas(cfg):
    with registro_luna.abrir(cfg) as con:
        _tablas(con)
        intentos = con.execute("SELECT COUNT(*), COALESCE(SUM(reanudaciones),0) FROM investigaciones").fetchone()
        filas = con.execute("""SELECT etapa, rol, estado, COUNT(*) AS veces, AVG(segundos) AS promedio
                               FROM metricas_luna GROUP BY etapa, rol, estado
                               ORDER BY etapa, rol, estado""").fetchall()
    lineas = [f"Investigaciones: {intentos[0]} | Reanudaciones: {intentos[1]}"]
    lineas += [f"{r['etapa']} / {r['rol']} / {r['estado']}: {r['veces']} eventos, {r['promedio']:.1f} s de media"
               for r in filas]
    return "\n".join(lineas)

def exportar(id_trabajo, salida, cfg):
    """Exporta el informe y la evidencia guardada, también si el trabajo sigue pendiente."""
    ruta = Path(salida).expanduser().resolve()
    formato = ruta.suffix.casefold()
    if formato not in (".md", ".json"):
        raise ValueError("Usa una ruta de salida .md o .json.")
    with registro_luna.abrir(cfg) as con:
        _tablas(con)
        trabajo = con.execute("SELECT * FROM investigaciones WHERE id=?", (id_trabajo,)).fetchone()
        if trabajo is None:
            raise ValueError("No existe esa investigación.")
        datos = dict(trabajo)
        datos["hallazgos"] = json.loads(datos["hallazgos"] or "[]")
        datos["evidencias"] = []
        for fila in con.execute("""SELECT e.*, f.url, f.fecha, f.metodo FROM evidencias e
                                   LEFT JOIN fuentes_expediente f ON f.id=e.id AND f.posicion=e.posicion
                                   WHERE e.id=? ORDER BY e.posicion""", (id_trabajo,)):
            if _hash(fila["contenido"]) != fila["sha256"]:
                raise ValueError("Una evidencia guardada no coincide con su huella.")
            datos["evidencias"].append({
                "posicion": fila["posicion"], "sha256": fila["sha256"],
                "url": fila["url"], "fecha": fila["fecha"], "metodo": fila["metodo"],
                "fragmentos": json.loads(fila["contenido"]),
            })
        datos["metricas"] = [dict(fila) for fila in con.execute(
            """SELECT e.fecha, e.etapa, e.rol, e.estado, e.segundos, m.proveedor, m.modelo
               FROM metricas_luna e LEFT JOIN modelos_etapa_luna m ON m.metrica=e.rowid
               WHERE e.id=? ORDER BY e.rowid""", (id_trabajo,)
        )]
        datos["tokens"] = [dict(fila) for fila in con.execute(
            "SELECT rol, modelo, entrada, salida FROM tokens_etapa_luna WHERE id=? ORDER BY rowid", (id_trabajo,)
        )]
    if formato == ".json":
        texto = json.dumps(datos, ensure_ascii=False, indent=2)
    else:
        contenido = [
            f"# Investigación {id_trabajo}", f"Pregunta: {datos['pregunta']}",
            f"Fecha: {datos['fecha']} | Etapa: {datos['etapa']} | Reanudaciones: {datos['reanudaciones']}",
            "## Informe", datos["respuesta"] or "Informe pendiente.",
            "## Evidencia guardada",
        ]
        if datos["error"]:
            contenido.insert(3, f"Último error: {datos['error']}")
        for evidencia in datos["evidencias"]:
            for origen, fragmento in evidencia["fragmentos"]:
                fecha = evidencia["fecha"] or "sin registrar"
                metodo = evidencia["metodo"] or "sin registrar"
                contenido.extend((f"### {origen}", f"Fecha: {fecha} | Método: {metodo} | SHA-256: {evidencia['sha256']}", fragmento))
        contenido.append("## Métricas")
        contenido.extend(
            f"- {m['etapa']} / {m['rol']} / {m['estado']}: {m['segundos']:.1f} s"
            + (f" ({m['proveedor']}/{m['modelo']})" if m["modelo"] else "")
            for m in datos["metricas"]
        )
        contenido.extend(
            f"- {t['rol']} ({t['modelo']}): {t['entrada']} tokens de entrada, {t['salida']} de salida"
            for t in datos["tokens"]
        )
        texto = "\n\n".join(contenido)
    with ruta.open("x", encoding="utf-8") as archivo:
        archivo.write(texto + "\n")
    return str(ruta)

