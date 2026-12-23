"""El código de Moon dice Moon, no Norbanner (2026-12-22, usuario: "quita norbanner y ponle moon en el codigo").

El código que publica el autor sigue diciendo norbanner_config, crates/norbanner-shell...: antes de comparar o escribir algo suyo en
Moon pasa por aquí, y así los dos hablan de los mismos archivos y nombres.

Se conservan solo los nombres que ya están en las PC de la gente (programa, carpetas de ajustes, registro, avisos entre programas):
cambiarlos les borraría su configuración. También el aviso de la licencia MIT, que es obligatorio."""
import re

SE_QUEDA = re.compile(
    r"github\.com/NobodyNot543/Norbanner"
    r"|Norbanner contributors|Basado en Norbanner"
    r"|norbanner(?:-settings)?\.exe|norbanner\.log"
    r"|(?<=join\()\"Norbanner\"|%(?:LOCAL)?APPDATA%\\+Norbanner"
    r"|Software\\+Norbanner(?!\w)|RUN_VALUE: PCWSTR = w!\(\"Norbanner\"\)"
    r"|(?:Global|Local)\\+Norbanner\.|\"Norbanner \(\{"
    r"|NorbannerShellControl|Norbanner\.ConfigChanged|app\.norbanner\.settings"
    r"|\bnorbanner: \"Moon\"|luna[\\/]+norbanner_panel")  # herramienta y carpeta de Luna, no de Moon
NOMBRE = re.compile("norbanner|Norbanner|NORBANNER")
NUEVO = {"norbanner": "moon", "Norbanner": "Moon", "NORBANNER": "MOON"}


def texto(t):
    salida, i = [], 0
    for m in SE_QUEDA.finditer(t):
        salida += [NOMBRE.sub(lambda x: NUEVO[x[0]], t[i:m.start()]), m[0]]
        i = m.end()
    return "".join(salida) + NOMBRE.sub(lambda x: NUEVO[x[0]], t[i:])


def ruta(r):
    return NOMBRE.sub(lambda x: NUEVO[x[0]], r)


def archivo(r, b):
    """(ruta, bytes) como los llama Moon. Las imágenes y fuentes no se tocan por dentro."""
    if r.rsplit("/", 1)[-1].startswith("LICENSE"):
        return r, b
    try:
        return ruta(r), texto(b.decode("utf-8")).encode("utf-8")
    except UnicodeDecodeError:
        return ruta(r), b
