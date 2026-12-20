"""Pantalla de primer arranque. Lee el porcentaje en JSON y muestra la fase lunar correspondiente.

Esc minimiza la ventana mientras Luna sigue trabajando.
"""
import json
import math
import sys
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps, ImageFilter, ImageGrab, ImageTk

TAM = 184
FASES = 8
ICONO = Path(__file__).resolve().parent / "norbanner_panel" / "moon.png"


def fondo(ancho, alto):
    """La pantalla de ahora, muy desenfocada y oscurecida (como la imagen del usuario)."""
    try:
        img = ImageGrab.grab(all_screens=False).convert("RGB")
    except OSError:
        img = Image.new("RGB", (ancho, alto), (40, 42, 40))
    chica = img.resize((max(1, ancho // 16), max(1, alto // 16)), Image.BILINEAR)
    chica = chica.filter(ImageFilter.GaussianBlur(6))
    img = chica.resize((ancho, alto), Image.BICUBIC).filter(ImageFilter.GaussianBlur(8))
    return ImageEnhance.Brightness(img).enhance(0.55)


def fase_lunar(pct):
    """Luna nueva al 0 %, fases crecientes mientras instala y luna llena al 100 %."""
    if pct <= 0:
        return 0
    if pct >= 100:
        return FASES
    return 1 + (pct - 1) * (FASES - 1) // 99


def imagen_lunar(icono, fase):
    """La máscara de luz usa la misma cuadrícula de píxeles para todas las fases."""
    tam = 32
    luna = icono.convert("RGBA")
    contorno = luna.getchannel("A").point(lambda alfa: 255 if alfa >= 128 else 0).getbbox()
    luna = ImageOps.contain(luna.crop(contorno), (tam - 4, tam - 4), Image.Resampling.LANCZOS)
    completa = Image.new("RGBA", (tam, tam))
    completa.alpha_composite(luna, ((tam - luna.width) // 2, (tam - luna.height) // 2))
    if fase == 0:
        completa = Image.new("RGBA", (tam, tam))
    elif fase < FASES:
        sombra = ImageEnhance.Brightness(completa).enhance(0.20)
        luz = Image.new("L", (tam, tam))
        pixeles = luz.load()
        angulo = math.pi * (fase + 0.25) / FASES
        for y in range(tam):
            altura = (y + 0.5 - tam / 2) / (tam * 0.40)
            radio = tam * 0.40 * math.sqrt(max(0.0, 1.0 - altura * altura))
            limbo = tam / 2 + math.cos(angulo) * radio
            for x in range(max(0, math.ceil(limbo)), tam):
                pixeles[x, y] = 255
        completa = Image.composite(completa, sombra, luz)
    return completa.resize((TAM, TAM), Image.Resampling.NEAREST)


def texto_eta(segundos):
    if segundos is None:
        return "Calculando el tiempo…"
    if segundos < 60:
        return "Falta menos de un minuto"
    m = round(segundos / 60)
    if m < 60:
        return f"Faltan unos {m} min"
    return f"Faltan unas {m // 60} h {m % 60:02d} min"


def leer(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main(ruta):
    raiz = tk.Tk()
    raiz.title("Luna")
    raiz.attributes("-fullscreen", True)
    raiz.configure(bg="black", cursor="none")
    ancho, alto = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
    base = fondo(ancho, alto)
    lienzo = tk.Canvas(raiz, width=ancho, height=alto, highlightthickness=0, bg="black")
    lienzo.pack(fill="both", expand=True)
    foto_fondo = ImageTk.PhotoImage(base)
    lienzo.create_image(0, 0, image=foto_fondo, anchor="nw")
    cx, cy = ancho // 2, alto // 2 - 40
    with Image.open(ICONO) as icono:
        fotos = [ImageTk.PhotoImage(imagen_lunar(icono, fase)) for fase in range(FASES + 1)]
    id_luna = lienzo.create_image(cx, cy - 22, anchor="center", image=fotos[0])
    fuente = "Segoe UI Variable Display"
    id_pct = lienzo.create_text(cx, cy + TAM // 2 + 13, text="0%", fill="white", font=(fuente, 24))
    id_eta = lienzo.create_text(cx, cy + TAM // 2 + 51, text="", fill="#E8E8E8", font=(fuente, 15))
    id_paso = lienzo.create_text(cx, cy + TAM // 2 + 81, text="", fill="#B9B9B9", font=(fuente, 12))
    id_marca = lienzo.create_text(cx, alto - 60, text="Luna está preparando tu equipo", fill="#9A9A9A",
                                  font=(fuente, 11))
    raiz.bind("<Escape>", lambda e: raiz.iconify())

    def cuadro():
        d = leer(ruta)
        pct = max(0, min(100, int(d.get("pct", 0))))
        lienzo.itemconfigure(id_luna, image=fotos[fase_lunar(pct)])
        lienzo.itemconfigure(id_pct, text=f"{pct}%")
        lienzo.itemconfigure(id_eta, text="Listo" if d.get("fin") else texto_eta(d.get("eta_s")))
        lienzo.itemconfigure(id_paso, text=d.get("paso", "Preparando…"))
        if d.get("aviso"):
            lienzo.itemconfigure(id_marca, text=d["aviso"])
        if d.get("fin"):
            raiz.after(1400, raiz.destroy)
        else:
            raiz.after(250, cuadro)

    cuadro()
    raiz.mainloop()


def aprobar(duplicados, programas):
    """Lo que BORRA se aprueba al final con un clic (decisión del usuario). Nada viene marcado: tú eliges.
    Devuelve (índices de duplicados, índices de programas) o None si cierras sin quitar nada."""
    from .ordenar import tamano
    raiz = tk.Tk()
    raiz.title("Luna: ¿quito esto?")
    raiz.configure(bg="#1b1c1b")
    raiz.geometry("860x620")
    fuente = "Segoe UI Variable Display"
    tk.Label(raiz, text="Luna terminó. Esto se BORRA o se DESINSTALA solo si lo marcas:", bg="#1b1c1b", fg="white",
             font=(fuente, 14)).pack(anchor="w", padx=22, pady=(18, 4))
    tk.Label(raiz, text="Los duplicados van a la Papelera (se pueden recuperar). Se queda siempre una copia.",
             bg="#1b1c1b", fg="#A8A8A8", font=(fuente, 10)).pack(anchor="w", padx=22)
    marco = tk.Frame(raiz, bg="#1b1c1b")
    marco.pack(fill="both", expand=True, padx=18, pady=10)
    lienzo = tk.Canvas(marco, bg="#1b1c1b", highlightthickness=0)
    barra = tk.Scrollbar(marco, command=lienzo.yview)
    lista = tk.Frame(lienzo, bg="#1b1c1b")
    lista.bind("<Configure>", lambda e: lienzo.configure(scrollregion=lienzo.bbox("all")))
    lienzo.create_window((0, 0), window=lista, anchor="nw")
    lienzo.configure(yscrollcommand=barra.set)
    lienzo.pack(side="left", fill="both", expand=True)
    barra.pack(side="right", fill="y")
    lienzo.bind_all("<MouseWheel>", lambda e: lienzo.yview_scroll(-e.delta // 120, "units"))
    estilo = dict(bg="#1b1c1b", fg="#E8E8E8", selectcolor="#2d2f2d", activebackground="#1b1c1b",
                  activeforeground="white", anchor="w", justify="left", font=(fuente, 10), wraplength=780)
    v_dup, v_prog = [], []
    if duplicados:
        tk.Label(lista, text=f"Archivos duplicados ({len(duplicados)})", bg="#1b1c1b", fg="white",
                 font=(fuente, 12, "bold")).pack(anchor="w", pady=(6, 2))
        for g in duplicados:
            v = tk.BooleanVar(value=False)
            v_dup.append(v)
            texto = (f"{tamano(g['bytes'])} · quitar {len(g['quitar'])} copia(s): " + " | ".join(g["quitar"][:3])
                     + f"\n      se queda: {g['queda']}")
            tk.Checkbutton(lista, text=texto, variable=v, **estilo).pack(anchor="w", fill="x", pady=2)
    if programas:
        tk.Label(lista, text=f"Programas que la IA propone quitar ({len(programas)})", bg="#1b1c1b", fg="white",
                 font=(fuente, 12, "bold")).pack(anchor="w", pady=(14, 2))
        for x in programas:
            v = tk.BooleanVar(value=False)
            v_prog.append(v)
            tk.Checkbutton(lista, text=f"{x['programa']['nombre']}: {x['motivo']}  [{x['uso']}]", variable=v,
                           **estilo).pack(anchor="w", fill="x", pady=2)
    resultado = {"r": None}

    def quitar():
        resultado["r"] = ([i for i, v in enumerate(v_dup) if v.get()], [i for i, v in enumerate(v_prog) if v.get()])
        raiz.destroy()

    def marcar_dup():
        for v in v_dup:
            v.set(True)

    botones = tk.Frame(raiz, bg="#1b1c1b")
    botones.pack(fill="x", padx=18, pady=(0, 16))
    b = dict(bg="#2d2f2d", fg="white", activebackground="#3a3d3a", activeforeground="white", relief="flat",
             font=(fuente, 11), padx=16, pady=6)
    tk.Button(botones, text="Quitar lo marcado", command=quitar, **{**b, "bg": "#e8e8e8", "fg": "#111"}).pack(
        side="right")
    tk.Button(botones, text="No quitar nada", command=raiz.destroy, **b).pack(side="right", padx=8)
    if v_dup:
        tk.Button(botones, text="Marcar todos los duplicados", command=marcar_dup, **b).pack(side="left")
    raiz.mainloop()
    return resultado["r"]


if __name__ == "__main__":
    main(sys.argv[1])
