"""Lo que corren los widgets de Luna en el escritorio de Norbanner (pythonw -m luna.widgets_accion <orden> ...).

  habito <n>           palomea o despalomea hoy el hábito n (1..)
  habito_nuevo <texto> crea un hábito
  chat <texto>         manda un mensaje al chat de agentes
  chat_despierta       Luna se va cargando mientras escribes en el chat
  chat_para <nombre>   elige a quién le hablas en el chat (Luna, un agente o Todos)
  apps                 vuelve a armar el menú de apps
  adaptar_al_fondo <ruta>  Moon tiene un fondo nuevo: Ollama lo mira y diseña los widgets para él
Sin consola; lo que falle queda en widgets_accion.log (Datos).
"""
import re
import sys
import traceback
from datetime import datetime


def limpio(texto, maximo=30):
    """Para un hábito: solo letras, números y signos simples."""
    return re.sub(r"[^\w áéíóúñÁÉÍÓÚÑüÜ.,()+-]", "", texto).strip()[:maximo]


def main(args):
    from . import nucleo
    cfg = nucleo.cargar_config()
    orden = args[0] if args else ""
    if orden == "habito" and len(args) == 2 and args[1].isdigit():
        from . import asistente
        asistente.alternar_hoy(cfg, int(args[1]))
        asistente.actualizar_widget(cfg)  # todos los lugares donde se ven los hábitos
    elif orden == "habito_nuevo" and len(args) >= 2:
        from . import asistente
        nombre = limpio(" ".join(args[1:]))
        if nombre:
            asistente.crear_habito(cfg, nombre)
        asistente.actualizar_widget(cfg)
    elif orden == "chat" and len(args) >= 2:
        from . import chat_agentes
        chat_agentes.enviar(cfg, " ".join(args[1:]))
    elif orden == "chat_despierta":
        from . import cerebro, chat_agentes
        if cerebro.activo(cfg) and chat_agentes._leer().get("para", "Luna") in ("Luna", "Todos"):
            cerebro.despertar(cfg)
    elif orden == "chat_para" and len(args) >= 2:
        from . import chat_agentes
        chat_agentes.elegir(" ".join(args[1:]))
    elif orden == "adaptar_al_fondo" and len(args) == 2:
        from .herramientas import widgets_fondo
        widgets_fondo.fondo_nuevo(cfg, args[1])
    elif orden == "apps":
        from . import apps_menu
        apps_menu.escribir(cfg)
    elif orden == "sona_video":
        from . import sona_video
        sona_video.main()
    elif orden == "abrir_musica":
        from . import plataforma_musica, sona_video
        plataforma_musica.abrir()
        if args[1:] == ["ver"]:
            sona_video.mostrar()
        sona_video.main()
    elif orden == "sona_ir" and len(args) == 2:
        from . import sona_panel
        sona_panel.ir(float(args[1]))
    elif orden == "sona_poner" and len(args) == 4:
        from . import explorar_musica, sona_panel, sona_salud
        puso = sona_panel.poner(args[1], args[2], int(args[3]))
        sona_salud.anotar("clic", puso, args[1])
        if not puso:  # ya no está en la fila (las que «escuchaste hace poco»): se busca y se pone
            explorar_musica.pedir("poner", f"{args[1]}\t{args[2]}")
        if not puso:
            from .herramientas.sistema import CARPETA
            with open(CARPETA / "widgets_accion.log", "a", encoding="utf-8") as log:
                log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {args[1]!r} no estaba en la fila de Sona: la busco\n")



if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:  # noqa: BLE001 - pythonw no tiene consola: se anota
        from .herramientas.sistema import CARPETA
        with open(CARPETA / "widgets_accion.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {sys.argv[1:]}\n{traceback.format_exc()}\n")
