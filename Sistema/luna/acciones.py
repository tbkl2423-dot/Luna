"""Lista CERRADA de acciones que el ejecutor puede proponer.

La IA nunca escribe comandos: solo elige el nombre de una acción de aquí y sus
argumentos (validados abajo). Sus rutas y planes salen de config.json -> acciones.
Para agregar una acción: escribe la función, valida sus argumentos y añádela a ACCIONES.
"""
import shutil
import subprocess
from datetime import datetime
from pathlib import Path


NO_RESPALDAR = {"$recycle.bin", "system volume information"}  # carpetas de sistema en la raíz de un disco


def respaldo(cfg, carpeta):
    """Comprime una carpeta permitida (por nombre) en UN .zip dentro de la carpeta de respaldos.

    2026-12-08: el disco D: tiene sectores dañados; un archivo ilegible ya no tumba todo el respaldo (antes
    shutil.make_archive fallaba completo): se salta, se avisa cuál fue y el .zip queda con lo demás.
    """
    import os
    import zipfile
    c = cfg["acciones"]["respaldo"]
    ruta_cfg = c["carpetas"][carpeta]
    if ruta_cfg is None:
        from .ordenar import carpetas

        ruta_cfg = carpetas().get(carpeta)
        if ruta_cfg is None:
            raise FileNotFoundError(f"No encontré la carpeta de {carpeta} de este usuario.")
    origen = Path(ruta_cfg)
    destino = Path(c["destino"])
    if destino.resolve().drive.lower() == origen.resolve().drive.lower() and origen.resolve().parent == origen.resolve():
        raise ValueError(f"El respaldo de todo {origen} no puede guardarse en el mismo disco ({destino}).")
    destino.mkdir(parents=True, exist_ok=True)
    final = destino / f"{carpeta}_{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    parcial = final.with_suffix(".zip.parcial")  # si se corta a la mitad no queda un .zip que parezca completo
    usado = 0
    for raiz, dirs, archivos in os.walk(origen):
        dirs[:] = [d for d in dirs if d.lower() not in NO_RESPALDAR and not Path(raiz, d).resolve().is_relative_to(destino.resolve())]
        usado += sum(Path(raiz, a).stat().st_size for a in archivos if Path(raiz, a).exists())
    libre = shutil.disk_usage(destino).free
    if usado > libre:
        raise OSError(f"No cabe: hay {usado / 2**30:.1f} GB que respaldar y {libre / 2**30:.1f} GB libres en {destino}.")
    n, fallaron = 0, []
    with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for raiz, dirs, archivos in os.walk(origen):
            dirs[:] = [d for d in dirs if d.lower() not in NO_RESPALDAR and not Path(raiz, d).resolve().is_relative_to(destino.resolve())]
            for a in archivos:
                p = Path(raiz, a)
                try:
                    z.write(p, p.relative_to(origen))
                    n += 1
                except OSError as ex:  # sector dañado, archivo en uso, ruta rara
                    fallaron.append(f"{p} ({type(ex).__name__}: {ex.strerror or ex})")
    parcial.rename(final)
    texto = (f"Respaldo creado: {final} ({n} archivos, {usado / 2**30:.2f} GB de origen, "
             f"{final.stat().st_size / 2**30:.2f} GB comprimido).")
    if fallaron:
        lista = final.with_suffix(".no-se-pudieron-leer.txt")
        lista.write_text("\n".join(fallaron), encoding="utf-8")
        texto += (f"\nNO se pudieron leer {len(fallaron)} archivos (pueden estar en sectores dañados); lista en {lista}:\n"
                  + "\n".join(f"- {x}" for x in fallaron[:10]) + ("\n- ..." if len(fallaron) > 10 else ""))
    return texto


def perfil_juego(cfg, activar):
    """Cambia el plan de energía de Windows (Máximo rendimiento para jugar / tu plan normal)."""
    c = cfg["acciones"]["perfil_juego"]
    plan = c["plan_juego"] if activar else c["plan_normal"]
    subprocess.run(["powercfg", "/setactive", plan], check=True)
    return "Perfil de juego " + ("activado" if activar else "desactivado")


ACCIONES = {
    "respaldo": {
        "funcion": respaldo,
        "descripcion": "Comprime una carpeta en un .zip de respaldo.",
        "args": lambda cfg: {"carpeta": list(cfg["acciones"]["respaldo"]["carpetas"])},
    },
    "perfil_juego": {
        "funcion": perfil_juego,
        "descripcion": "Activa (true) o desactiva (false) el perfil de energía para jugar.",
        "args": lambda cfg: {"activar": [True, False]},
    },
}


def catalogo(cfg):
    """Texto que se le da al ejecutor para que sepa qué puede elegir."""
    return "\n".join(f'- {n}: {a["descripcion"]} Argumentos permitidos: {a["args"](cfg)}'
                     for n, a in ACCIONES.items())


def validar(cfg, propuesta):
    """Devuelve None si la propuesta es válida, o el motivo por el que no lo es."""
    nombre, args = propuesta.get("funcion"), propuesta.get("args") or {}
    if nombre not in ACCIONES:
        return f"La función '{nombre}' no está en la lista permitida."
    permitidos = ACCIONES[nombre]["args"](cfg)
    if set(args) != set(permitidos):
        return f"Argumentos incorrectos para {nombre}: se esperaban {list(permitidos)}."
    for k, v in args.items():
        if v not in permitidos[k] or type(v) is not type(permitidos[k][0]):
            return f"Valor no permitido para {k}: {v!r}. Opciones: {permitidos[k]}."
    return None


def ejecutar(cfg, propuesta):
    """Solo llamar tras validar(), el verificador y la confirmación del usuario."""
    assert validar(cfg, propuesta) is None
    return ACCIONES[propuesta["funcion"]]["funcion"](cfg, **propuesta["args"])
