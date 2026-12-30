"""Luna (Ollama) aprende de los registros del usuario (2026-12-21: "entrena a ollama para que haga todo lo que hacía
luna... de acuerdo a esos registros y verifica que lo haga perfecto").

Lecciones = cada frase real del usuario y qué se hizo con ella. Al llegar un mensaje se le muestran las más parecidas:
así decide como ya le enseñaron. (No cambia los pesos del modelo: con 8 GB de VRAM no se puede reentrenar un 9B aquí.)

examen(): frases reales que NO se le enseñan en ese momento; mide si decide bien. No ejecuta nada."""
import json
import re

from .herramientas import sistema

# Frases de tus chats y de la ayuda con lo que corresponde. area = pedir_sistema; las demás, su función.
CHAT = [
    ("corre un test de juegos y de stream", "pruebas"), ("tambien un test continuo del Stream", "pruebas"),
    ("como va el test", "pruebas"), ("deten el test", "pruebas"), ("termina el test", "pruebas"),
    ("haz un test profundo del entorno de luna", "pruebas"), ("resultados del test profundo", "pruebas"),
    ("ya esta roblox puedes verlo", "pruebas"), ("haz un test de música", "pruebas"),
    ("arregla obs para el stream", "obs"), ("configura OBS", "obs"), ("silencia discord en obs", "controlar:obs_vivo"),
    ("revisa mi canal, que se vea y se escuche", "obs"),
    ("a cuántos dpi está mi mouse", "drivers"), ("haz un diagnóstico de mi pc", "drivers"),
    ("baja los programas oficiales de mi teclado", "drivers"), ("qué programas arrancan con windows", "optimizar"),
    ("calibra fortnite para competitivo", "pruebas"), ("quiero sacar el disco F", "optimizar"), ("los widgets están encimados", "escritorio"), ("un widget tapa a otro", "escritorio"),
    ("que roblox se vea mejor", "optimizar"), ("regresa obs como estaba antes", "obs"), ("cómo salió mi directo", "pruebas"),
    ("revisa mis drivers", "drivers"), ("conviene actualizar el driver de nvidia", "drivers"),
    ("optimiza mi pc para juegos", "optimizar"), ("quita servicios innecesarios del arranque", "optimizar"),
    ("pon los ventiladores en silencio", "controlar:ventiladores"), ("desinstala todo lo de Adobe", "optimizar"),
    ("limpia mi compu", "optimizar"), ("optimiza fortnite para más fps", "optimizar"),
    ("por qué va lenta mi pc", "leer_registros"), ("se me apagó sola la compu ayer", "leer_registros"),
    ("qué has cambiado hoy", "leer_registros"), ("qué pendientes tengo", "leer_registros"),
    ("qué recuerdas de mí", "leer_registros"), ("tuve pantallazos azules esta semana", "leer_registros"),
    ("cómo funcionan los parches de norbanner", "leer_registros"), ("en qué archivo está hecho el menú de moon", "leer_registros"),
    ("apúntame comprar pasta térmica", "anotar"), ("recuérdame mañana a las 9 pagar la luz", "anotar"),
    ("ya hice ejercicio hoy", "anotar"),
    ("cuánto espacio libre tiene cada disco", "crear_herramienta"), ("qué versión de bios tengo", "crear_herramienta"),
    ("cuánta vram uso", "crear_herramienta"), ("cuántas horas lleva prendida la pc", "crear_herramienta"),
    ("avísame si la gpu pasa de 85 grados", "crear_vigia"),
    ("cambia las configuraciones del panel de nvidia", "controlar:grafica"), ("sube los watts de la tarjeta de video", "controlar:grafica"),
    ("que mis juegos se vean mejor desde nvidia", "controlar:grafica"), ("quita la sincronización vertical", "controlar:grafica"),
    ("pon un dns más rápido", "controlar:red_pc"), ("conéctate al router y aumenta su velocidad", "controlar:router"),
    ("cambia el canal del wifi en el router", "controlar:router"), ("prueba el router", "pruebas"),
    ("configura mi wifi", "controlar:router"), ("escanea mi internet y ajusta el router", "controlar:router"), ("no sé el usuario ni la clave de mi router", "controlar:router"),
    ("configura mis componentes de acuerdo a las métricas que tengo", "toda_la_pc"),
    ("optimiza windows de acuerdo a lo que pusiste a mis componentes", "toda_la_pc"),
    ("revisa que todo en mi computadora funcione de verdad", "aparatos"), ("mi pc tiene alguna falla que windows no ve", "aparatos"),
    ("mis discos están bien o se van a morir", "aparatos"), ("prueba si sirve mi micrófono", "aparatos"), ("el wifi no jala", "aparatos"),
    ("hola", "platica"), ("gracias", "platica"), ("qué es la vram", "platica"), ("quién eres", "platica"),
]


def _raices(texto):
    from .dominios import normal
    vacias = {"para", "como", "esta", "este", "esto", "todo", "todos", "tiene", "debe", "deben", "cuando", "donde", "porque"}
    return {p[:5] for p in re.findall(r"\w{3,}", normal(texto)) if p not in vacias}


def _area_del_plan(plan):
    from .herramientas import DOMINIO
    from .mando import MANDOS
    h = [a["herramienta"] for a in plan]
    if h and all(x in MANDOS for x in h):
        return f"controlar:{h[0]}"
    if "obs_vivo" in h:
        return "obs"
    return "optimizar" if any(x in DOMINIO["optimizacion"] and x not in DOMINIO["diseno"] for x in h) else "escritorio"


def lecciones():
    """[(frase, destino, grupo)]. grupo = el mismo pedido dicho de varias formas (para no hacer trampa en el examen)."""
    from .agentes import windows
    salida = [(f, d, f"chat{i}") for i, (f, d) in enumerate(CHAT)]
    for i, p in enumerate(windows.pedidos()):
        if not p.get("plan") and not p.get("atajo"):
            continue
        destino = _area_del_plan(p["plan"]) if p.get("plan") else "escritorio"
        salida += [(f, destino, f"pedido{i}") for f in [p["frase"], *p.get("tambien", [])]]
    try:  # lo que aprendió hablando contigo (solo lo que salió bien)
        for i, x in enumerate((sistema.CARPETA / "lecciones_ia.jsonl").read_text(encoding="utf-8").splitlines()[-300:]):
            d = json.loads(x)
            salida.append((d["frase"], d["destino"], f"vivo{i}"))
    except (OSError, ValueError, KeyError):
        pass
    return salida


def anotar_leccion(frase, destino):
    """Una petición que terminó bien se vuelve lección."""
    if not 6 <= len(frase) <= 200 or any(frase == f for f, _, _ in lecciones()):
        return
    with (sistema.CARPETA / "lecciones_ia.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"frase": frase, "destino": destino}, ensure_ascii=False) + "\n")


def parecidas(peticion, n=4, sin_grupo=None, todas=None):
    r = _raices(peticion)
    if not r:
        return []
    puntos = []
    for frase, destino, grupo in todas or lecciones():
        if grupo == sin_grupo:
            continue
        f = _raices(frase)
        comunes = len(r & f)
        if comunes:
            puntos.append((comunes / (len(r | f) ** 0.5), frase, destino))
    puntos.sort(key=lambda x: -x[0])
    return [(f, d) for _, f, d in puntos[:n]]


def texto(peticion, sin_grupo=None, todas=None):
    from .cerebro import AREAS
    lineas = []
    for frase, d in parecidas(peticion, sin_grupo=sin_grupo, todas=todas):
        que = f"controlar mando={d[10:]}" if d.startswith("controlar:") else f"pedir_sistema area={d}" if d in AREAS else "contestar directo" if d == "platica" else d
        lineas.append(f"- «{frase[:110]}» -> {que}")
    return "Lo que el usuario ya te enseñó (pedidos parecidos y qué hacer):\n" + "\n".join(lineas) if lineas else ""


def destino_de(mensaje):
    """Qué decidió el modelo en su primer paso."""
    ll = mensaje.get("tool_calls") or []
    if not ll:
        return "platica"
    n, a = ll[0]["function"]["name"], ll[0]["function"].get("arguments") or {}
    return a.get("area") if n == "pedir_sistema" else f"controlar:{a.get('mando')}" if n == "controlar" else n


def acepta(esperado, dado):
    """Para un dato de la PC vale leer sus registros o su herramienta: las dos miden."""
    mide = {"crear_herramienta", "usar_herramienta", "leer_registros"}
    if esperado.startswith("controlar:"):  # el sistema grande de esa área también lo sabe hacer
        from .mando import MANDOS
        return dado in (esperado, MANDOS[esperado[10:]][1])
    if esperado == "crear_vigia":  # si aún no tiene con qué medirlo, primero crea la herramienta
        return dado in ("crear_vigia", "crear_herramienta")
    return esperado == dado or (esperado in mide and dado in mide)


def decidir(cfg, frase, ayuda, mias, opciones):
    """Qué haría Luna con esa frase, con los mismos pasos que cerebro.atender (sin ejecutar nada)."""
    from . import cerebro
    mensajes = [{"role": "system", "content": cerebro._sistema(mias, ayuda)}, {"role": "user", "content": frase}]
    m = cerebro.pensar(cfg, mensajes, cerebro._herramientas(mias), opciones)
    if not m.get("tool_calls") and (mas := cerebro._empujon(cfg, frase, m.get("content") or "")):
        m = cerebro.pensar(cfg, mensajes + mas, cerebro._herramientas(mias), opciones)
    return destino_de(m)


def examen(cfg, maximo=70, con_lecciones=True, segundos=70, semilla=7):
    """(aciertos, total, fallos). Solo decide: no se ejecuta ninguna herramienta."""
    import random
    import time
    from . import cerebro, taller
    todas = lecciones()
    chat = [x for x in todas if x[2].startswith("chat")]
    otras = [x for x in todas if x[2].startswith("pedido")]
    random.Random(semilla).shuffle(otras)
    preguntas = chat + otras[:max(0, maximo - len(chat))]
    random.Random(semilla).shuffle(preguntas)
    mias, opciones = taller.guardadas(), {**cerebro._opciones(cfg), "temperature": 0, "num_predict": 350}  # con 60 cortaba la llamada
    fin, bien, total, fallos = time.monotonic() + segundos, 0, 0, []
    for frase, esperado, grupo in preguntas:
        if time.monotonic() > fin:
            break
        ayuda = texto(frase, sin_grupo=grupo, todas=todas) if con_lecciones else ""
        dado = decidir(cfg, frase, ayuda, mias, opciones)
        total += 1
        if acepta(esperado, dado):
            bien += 1
        else:
            fallos.append((frase, esperado, dado))
    return bien, total, fallos
