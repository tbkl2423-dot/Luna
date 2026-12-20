"""Renderiza los edits a video (sin Norbanner) y deja lo que Norbanner necesita para ponerlos de fondo.

    python -m luna.ediciones.render muestra "unravel"      -> hoja de 6 cuadros (PNG) para revisar el diseño
    python -m luna.ediciones.render video "unravel"        -> un video
    python -m luna.ediciones.render todas [--procesos 6]   -> los que falten

Salida en Datos\\Musica\\Ediciones: <artista - título>.mp4 + .json (golpes para que el disco reaccione) e
ediciones.json (índice que Luna copia a luna_letra_motion.json para Norbanner).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

from . import capas as C
from . import composiciones as K
from . import letras, recetas
from .motor import ABAJO, CX, CY, FPS, H, RD, W, Linea, Token, ancho, construir, golpes, img_texto, pegar, suave

CARPETA = letras.CARPETA
INDICE = CARPETA / "ediciones.json"
EXTRA_S = 8  # el video dura un poco más que la canción


class Ctx:
    def __init__(self, receta, letra):
        self.r = receta
        self.titulo, self.artista = receta["titulo"], receta["artista"]
        self.pal = recetas.PALETAS[receta["pal"]]
        self.fuente = receta["fuente"]
        self.mayus = receta["mayus"]
        self.entrada = receta["entrada"]
        self.maximo = receta["maximo"]
        self.trazo = receta["trazo"]
        self.sombra = receta["sombra"]
        self.var = sum(map(ord, self.titulo)) % 7
        self.signo = 1 if self.var % 2 == 0 else -1
        self.duracion = float(letra.get("duracion") or 240) + EXTRA_S
        self.lineas = construir(letra, self.duracion, receta.get("claves", ()))
        if not self.lineas and receta.get("frases"):
            self.lineas = frases_como_letra(receta["frases"], self.duracion)
        self.ev = golpes(self.lineas)
        self.base = C.fondo_base(self.pal, receta.get("papel", False), self.var)
        self.comp = K.COMPOSICIONES[receta["comp"]]
        capas = list(receta["capas"])
        if "collage" not in capas:
            capas = ["collage"] + capas
        self.capas = [C.CAPAS[c] for c in capas]
        self.post = receta["post"]
        primera = self.lineas[0].t0 if self.lineas else self.duracion
        self.intro = min(primera - 0.3, 9.0)

    def cuadro(self, t):
        img = self.base.copy()
        draw = ImageDraw.Draw(img, "RGBA")
        for capa in self.capas:
            capa(self, img, draw, t)
        self.tarjeta(img, t)
        self.comp(self, img, t)
        return C.post(self, img, t, self.post)

    def tarjeta(self, img, t):
        """Título enorme detrás del disco al inicio (y en silencios largos, tenue) + artista abajo."""
        alfa = 0.0
        if t < self.intro:
            alfa = suave(t / 0.8) * (1 - suave((t - (self.intro - 0.8)) / 0.8))
        elif not any(ln.t0 - 0.3 <= t < ln.t1 + 0.3 for ln in self.lineas):
            antes = [ln for ln in self.lineas if ln.t1 <= t]
            despues = [ln for ln in self.lineas if ln.t0 > t]
            if antes and despues and despues[0].t0 - antes[-1].t1 > 12:
                a0, a1 = antes[-1].t1, despues[0].t0
                alfa = 0.35 * suave((t - a0 - 2) / 1.5) * (1 - suave((t - (a1 - 2)) / 1.5))
            elif not despues and antes and t - antes[-1].t1 > 3:
                alfa = 0.6 * suave((t - antes[-1].t1 - 3) / 2)
        if alfa <= 0.02:
            return
        tit = self.titulo.upper() if self.mayus else self.titulo
        a = {"alfa": alfa * 0.92, "escala": 1.0, "dx": 0.0, "dy": 0.0, "ang": 0.0, "revela": 1.0, "letras": None,
             "glitch": 0.0, "quiebre": 0.0, "brillo": 0.0, "humo": 0.0}
        K.alrededor(img, tit, self.fuente, self.pal["texto"], a, 0, 300)
        art = self.artista.upper()
        t2 = min(1400 / max(1, ancho(art, "segoe_sl")) * 100, 54)
        pegar(img, img_texto(art, "segoe_sl", int(t2), self.pal["acento"]), CX, ABAJO[1] + ABAJO[3] / 2, alfa)


def frases_como_letra(frases, duracion):
    """Sin letra publicada: las frases de la receta entran cada ~9 s como golpes tipográficos."""
    salida, t, k = [], 7.0, 0
    while t < duracion - 6:
        texto = frases[k % len(frases)]
        partes = texto.split()
        toks = [Token(p, t + j * 0.45, clave=(j == len(partes) - 1)) for j, p in enumerate(partes)]
        salida.append(Linea(len(salida), t, t + 5.0, texto, toks))
        t += 9.0
        k += 1
    return salida


def nombre_archivo(r):
    limpio = lambda s: "".join("_" if c in '\\/:*?"<>|' else c for c in s).strip(" .")
    return f"{limpio(r['artista'])} - {limpio(r['titulo'])}"


def eventos(ctx):
    return {"titulo": ctx.titulo, "artista": ctx.artista, "acento": "#%02x%02x%02x" % ctx.pal["acento"][:3],
            "golpes": [[round(t, 2), round(f, 2)] for t, f in ctx.ev]}


def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def video(receta, salida=None, log=print, fps=FPS):
    letra = letras.asegurar(receta["titulo"], receta["artista"]) or {"lineas": [], "duracion": 240}
    ctx = Ctx(receta, letra)
    CARPETA.mkdir(parents=True, exist_ok=True)
    final = Path(salida) if salida else CARPETA / f"{nombre_archivo(receta)}.mp4"
    tmp = final.with_suffix(".tmp.mp4")
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r",
           str(fps), "-i", "-", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "27", "-b:v", "0",
           "-maxrate", "12M", "-bufsize", "24M", "-g", str(fps * 2), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           str(tmp)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=0x08000000)
    total = int(ctx.duracion * fps)
    inicio = time.monotonic()
    try:
        for n in range(total):
            proc.stdin.write(ctx.cuadro(n / fps).tobytes())
            if n and n % (fps * 30) == 0:
                v = n / (time.monotonic() - inicio)
                log(f"  {receta['titulo']}: {n // fps}/{int(ctx.duracion)} s ({v:.0f} cuadros/s)")
    finally:
        proc.stdin.close()
        codigo = proc.wait()
    if codigo != 0:
        raise RuntimeError(f"ffmpeg terminó con código {codigo}")
    tmp.replace(final)
    final.with_suffix(".json").write_text(json.dumps(eventos(ctx), ensure_ascii=False), encoding="utf-8")
    return final


def muestra(receta, ruta=None, tiempos=None, disco=True):
    """Hoja 3x2 de cuadros (con el disco dibujado encima, como se verá) para revisar el diseño."""
    letra = letras.asegurar(receta["titulo"], receta["artista"]) or {"lineas": [], "duracion": 240}
    ctx = Ctx(receta, letra)
    if tiempos is None:
        ls = ctx.lineas
        tiempos = [2.0]
        for k in (0.12, 0.3, 0.5, 0.7, 0.88):
            if ls:
                ln = ls[min(len(ls) - 1, int(len(ls) * k))]
                tiempos.append(min(ln.t1 - 0.35, ln.tokens[-1].t + 0.35 if ln.tokens else ln.t0 + 1))
            else:
                tiempos.append(ctx.duracion * k)
    hoja = Image.new("RGB", (1920, 720))
    for j, t in enumerate(tiempos[:6]):
        im = ctx.cuadro(t)
        if disco:
            d = ImageDraw.Draw(im, "RGBA")
            d.ellipse((CX - RD, CY - RD, CX + RD, CY + RD), fill=(18, 18, 20, 255), outline=(60, 60, 64, 255), width=3)
            d.ellipse((CX - 110, CY - 110, CX + 110, CY + 110), fill=(70, 70, 76, 255))
        hoja.paste(im.resize((640, 360)), ((j % 3) * 640, (j // 3) * 360))
    ruta = Path(ruta) if ruta else CARPETA / "muestras" / f"{nombre_archivo(receta)}.png"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    hoja.save(ruta)
    return ruta


NUEVAS = CARPETA / "recetas_nuevas.json"  # favoritas que no estaban en la lista diseñada (receta genérica)


def recetas_nuevas():
    try:
        return json.loads(NUEVAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def agregar_nuevas(favoritas, genero_de=lambda t, a: ""):
    """Recetas genéricas (por género) para favoritas que no tienen receta diseñada. Devuelve las agregadas."""
    previas = recetas_nuevas()
    conocidas = {recetas.clave(r["titulo"]) for r in list(recetas.RECETAS) + previas}
    nuevas = []
    for titulo, artista in favoritas:
        if recetas.clave(titulo) and recetas.clave(titulo) not in conocidas:
            nuevas.append(recetas.generica(titulo, artista, genero_de(titulo, artista)))
            conocidas.add(recetas.clave(titulo))
    if nuevas:
        NUEVAS.parent.mkdir(parents=True, exist_ok=True)
        NUEVAS.write_text(json.dumps(previas + nuevas, ensure_ascii=False, indent=1), encoding="utf-8")
    return nuevas


def renderizando(ahora=None, carpeta=None):
    """Otro proceso está escribiendo un edit (su .tmp.mp4 cambió hace menos de 2 min): no se lanza otro render."""
    ahora = ahora or time.time()
    try:
        return any(ahora - p.stat().st_mtime < 120 for p in (carpeta or CARPETA).glob("*.tmp.mp4"))
    except OSError:
        return False


def todas_las_recetas():
    return list(recetas.RECETAS) + recetas_nuevas()


def indice():
    """{"título\\tartista" (claves): {video, eventos, acento}} de los videos que ya existen."""
    sal = {}
    for r in todas_las_recetas():
        v = CARPETA / f"{nombre_archivo(r)}.mp4"
        if v.is_file():
            ev = v.with_suffix(".json")
            acento = json.loads(ev.read_text(encoding="utf-8")).get("acento") if ev.is_file() else None
            sal[f"{recetas.clave(r['titulo'])}\t{recetas.clave(r['artista'].split(' — ')[0])}"] = {
                "titulo": r["titulo"], "artista": r["artista"], "video": str(v), "eventos": str(ev),
                "acento": acento}
    INDICE.write_text(json.dumps(sal, ensure_ascii=False, indent=1), encoding="utf-8")
    return sal


def _uno(r):
    try:
        t0 = time.monotonic()
        final = video(r, log=lambda m: print(m, flush=True))
        return f"OK {r['titulo']} en {time.monotonic() - t0:.0f} s -> {final.name}"
    except Exception as e:  # noqa: BLE001
        return f"ERROR {r['titulo']}: {type(e).__name__}: {e}"


def todas(procesos=6, rehacer=False):
    from multiprocessing import Pool
    faltan = [r for r in todas_las_recetas() if rehacer or not (CARPETA / f"{nombre_archivo(r)}.mp4").is_file()]
    print(f"{len(faltan)} edits por renderizar con {procesos} procesos", flush=True)
    with Pool(procesos) as pool:
        for m in pool.imap_unordered(_uno, faltan):
            print(m, flush=True)
    indice()


def _buscar(texto):
    k = recetas.clave(texto)
    return [r for r in todas_las_recetas() if k in recetas.clave(r["titulo"])]


if __name__ == "__main__":
    orden, *resto = sys.argv[1:] or ["ayuda"]
    if orden == "muestra":
        for r in _buscar(resto[0]) if resto else recetas.RECETAS:
            print(muestra(r))
    elif orden == "video":
        for r in _buscar(resto[0]):
            print(video(r))
        indice()
    elif orden == "todas":
        n = int(resto[resto.index("--procesos") + 1]) if "--procesos" in resto else 6
        todas(n, "--rehacer" in resto)
    else:
        print(__doc__)
