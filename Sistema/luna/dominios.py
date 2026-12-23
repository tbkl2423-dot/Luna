"""Router de Luna, en CÓDIGO (sin orquestador LLM): cada petición va a UNO de los tres dominios o a ninguno.

  diagnostico  -> sensores, por qué va lenta, errores del Visor de eventos, minidumps, SMART, drivers, riesgo de
                  actualizar.
  optimizacion -> ajustes de Windows del catálogo, servicios, inicio, prioridades, perfiles, juegos y OBS.
  diseno       -> escritorio, barra, panel de tarjetas, temas, widgets, replicar un diseño.

Si no cae en ninguno, Luna dice "no sé" y no actúa (regla 5). Para agregar palabras: una entrada en PALABRAS.
"""
import re
import unicodedata

DOMINIOS = ("diagnostico", "optimizacion", "diseno")

# Cada patrón suma 1 punto a su dominio. Gana el que más puntos tenga; en empate, el orden de DESEMPATE.
PALABRAS = {
    "diagnostico": [
        r"\bdiagnost", r"\bdrivers?\b", r"\bcontroladores?\b", r"\bvisor de eventos\b", r"\bminidump", r"\bbsod\b",
        r"pantallazo", r"pantalla azul", r"\bcrash", r"se (cierra|traba|congela|reinicia|apaga)", r"\bcongela",
        r"\blent[ao]\b", r"\bpor que\b", r"\bque (pasa|paso|tiene)\b", r"\btemperatura", r"\bcalient", r"\bsensores?\b",
        r"\bsmart\b", r"salud", r"disco.{0,20}(falla|danad|muere|sector)", r"\berror(es)?\b", r"\bconsum",
        r"\bjala(ndo)?\b", r"\bse come\b", r"\brecursos\b", r"\bvram\b", r"\b(uso|usa) de (cpu|gpu|ram)\b",
        r"actualiza(r|cion).{0,30}(riesgo|conviene|segur)", r"\bconviene actualizar\b", r"\bperifericos?\b",
        r"\bfabricantes\b", r"\binforme\b", r"\banomal", r"\bcuello de botella\b", r"\bnvidia\b.{0,20}\bversion\b",
    ],
    "optimizacion": [
        r"\boptimi", r"\bacelera", r"\brendimiento\b", r"\bfps\b", r"\bjueg", r"\bjugar\b", r"\bmodo juego\b",
        r"\bservicios?\b", r"\barranque\b", r"inicio de windows", r"arranca(n)? con windows", r"\btelemetr",
        r"\bprioridad", r"\bperfil", r"\bdlss\b", r"\bfsr\b", r"\bnitidez\b", r"\bsharpen", r"\breflex\b",
        r"bajo retraso", r"\binput lag\b", r"\bobs\b", r"\bstream", r"\bdirecto\b", r"\bgrabaci", r"\bbitrate\b",
        r"\bnvenc\b", r"\blimpi", r"\brestos\b", r"\bbasura\b", r"\bdesinstal", r"\benergia\b", r"\bdebloat",
        r"\bfortnite\b", r"\broblox\b", r"\bminecraft\b", r"\bcalibra",
        r"\bventilador", r"\bfans?\b", r"\bfancontrol\b", r"\bautomatico\b",  # 2026-12-16: lo del panel, Luna también
    ],
    "diseno": [
        r"\bdisen", r"\bescritorio\b", r"barra de tareas", r"\btaskbar\b", r"\bpanel\b", r"\btarjetas?\b",
        r"\bwidgets?\b", r"\btema\b", r"modo (oscuro|claro)", r"\bfondo\b", r"\bwallpaper\b", r"\bcolor",
        r"\bbordes?\b", r"\bcristal\b", r"\bglass\b", r"\btransparen", r"\bacrylic\b", r"\bvidrio\b",
        r"\breloj\b", r"menu (de )?inicio", r"\brainmeter\b", r"\bwindhawk\b", r"\btranslucent", r"\breplica",
        r"\biconos?\b", r"\bdock\b", r"\bapariencia\b", r"\bse ve\b", r"\brecuadro\b",
        r"\bnorbanner\b", r"\bmoon\b", r"\bactualiza\w* (a )?moon\b", r"\bbarra\b", r"menu de (apps|aplicaciones)", r"\blauncher\b", r"boton de(l)? usuario",
        r"pantalla completa", r"maximiza", r"\bhueco\b",  # 2026-12-15: maximizadas que no llenan la pantalla
        r"luna\s*s[iy]st?em", r"panel de (control|ajustes)",  # 2026-12-15: el panel Luna System
        r"\bdesha(z|cer|ce|ga)\b", r"\brevierte\b", r"\breaplica",  # deshacer/reaplicar está en ambos tool sets
        r"\bluces\b", r"\bleds?\b", r"\brgb\b", r"\bopenrgb\b", r"\bdegradado", r"\bilumina",  # 2026-12-16: las luces
        # 2026-12-16: widgets de Luna (gráficas de hábitos/sistema, chat de agentes, menú de apps); valen doble
        # para ganarle a "ventiladores"/"CPU" de optimización cuando se piden como gráficas en el escritorio.
        # 2026-12-16: "el limpio es el escritorio principal, se llama home": nombres de escritorios, no limpiar la PC
        r"\bse llama\b", r"\bescritorio (principal|de obs|limpio|de juego)", r"\brenombr",
        r"\bgraficas?\b", r"\bgraficas?\b.{0,80}\b(sistema|habitos|cpu|gpu|ram)",
        r"chat\b.{0,30}agentes", r"menu de (las )?(apps|aplicaciones).{0,40}(separad|categor|juegos|internet|redes)",
        # 2026-12-17: el escritorio Música ("se tiene que ver el video de atrás, las ondas se tienen que ver como
        # parte del video"; "se ve pixeleado")
        r"\bh?ondas\b", r"\bvisuali[sz]ador", r"\bmusica\b", r"\bpixelead", r"\bvideo de atras\b", r"\bmarmol\b", r"\blista de canciones\b", r"\bacomoda bien esta parte\b", r"\bl[ií]nea de m[uú]sica\b", r"al darle cli(c|ck) que salga", r"\bdisco girando\b", r"\bdisco debe estar\b", r"sube del todo el disco", r"alrededor deben salir", r"m[aá]s canciones a su alrededor", r"canciones que ya pasaron", r"la ejecut[oó] mal", r"el dise[nñ]o que hizo", r"disco tambi[eé]n est[aá] cortado", r"relo[jg] no est[aá] en ?medio", r"reloj de arena", r"est[aá] mal puesto esto", r"flecha[rs]? arr[eé]gla", r"animaci[oó]n del disco", r"asomar la mitad", r"disco est[aá] oculto", r"colores de cada nota", r"experiencia musical", r"colores deben ser los (que est[aá]n )?de(l)? fondo", r"se reprodu[sz]ca una canci[oó]n", r"slime", r"quitas todo menos el disco", r"rodear todo el disco", r"botones no funcionan", r"efecto de slime", r"l[ií]nea del? tiempo se traba", r"mism[ao]s que las ondas", r"dise[ñn]o del slime", r"efecto de slime se tiene que ver", r"reflejos deben ser del reflejo", r"desfa[sc]e de canci[oó]n", r"pasa por todas las canciones", r"salga justo cuando se escucha", r"me imagino las letras", r"parte de arri[bv]a y abajo",
        # 2026-12-18: motion graphics de la letra según las Favoritas de Apple Music
        r"\bmotion\b", r"\bsubtitulos\b", r"efectos visuales", r"canciones favoritas", r"favoritas de apple",
    ],
}
DESEMPATE = ("diseno", "optimizacion", "diagnostico")

# "prueba / verifica que la × de la tarjeta cierre programas": Luna se prueba sola (pruebas_panel).
PRUEBA_PANEL = re.compile(r"(?=.*\b(prueb|verific|comprueb|testea|checa))(?=.*(cerra|cierr|×|tarjeta|panel|widget|hora|reloj))",
                          re.I | re.S)

# Investigación web y lectura de documentos: SOLO drivers, hardware o configuración (Windows, OBS, juegos).
# El filtro es código: si el tema no cuadra, la herramienta no está disponible (no se le pide al modelo que se porte bien).
TEMA_TECNICO = [
    r"\bdrivers?\b", r"\bcontrolador", r"\bnvidia\b", r"\bgeforce\b", r"\brtx\b", r"\bradeon\b", r"\bamd\b",
    r"\bryzen\b", r"\bintel\b", r"\bgpu\b", r"\bcpu\b", r"\bprocesador", r"tarjeta (de video|grafica|madre)",
    r"\bplaca\b", r"\bmotherboard\b", r"\bbios\b", r"\buefi\b", r"\bchipset\b", r"\bssd\b", r"\bnvme\b", r"\bhdd\b",
    r"\bdisco", r"\bram\b", r"\bmemoria ram\b", r"\bmonitor\b", r"\bhz\b", r"\bfirmware\b", r"\bwindows\b",
    r"\bregistro\b", r"\bregedit\b", r"\bservicio", r"\bpolitica de grupo\b", r"\bobs\b", r"\bnvenc\b",
    r"\bbitrate\b", r"\bcodificador", r"\bencoder\b", r"\bfps\b", r"\bdlss\b", r"\bfsr\b", r"\breflex\b",
    r"\bnitidez\b", r"\bajuste", r"\bconfigura", r"\bmanual\b", r"\bpawnio\b", r"\bsmart\b", r"\bbluetooth\b",
    r"\bwi-?fi\b", r"\bethernet\b", r"\bperiferic", r"\bmouse\b", r"\bteclado\b", r"\baudifonos\b", r"\bminidump",
    r"\bvisor de eventos\b", r"\bpantallazo", r"\bbsod\b", r"\bfortnite\b", r"\broblox\b", r"\bminecraft\b",
    r"\bjuegos?\b", r"\bsteam\b", r"\brainmeter\b", r"\bwindhawk\b", r"\btranslucenttb\b",
]


def normal(texto):
    """minúsculas y sin acentos, para que las palabras no dependan de cómo se escribió."""
    t = unicodedata.normalize("NFD", str(texto).lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def puntos(peticion):
    t = normal(peticion)
    return {d: sum(1 for p in PALABRAS[d] if re.search(p, t)) for d in DOMINIOS}


def clasificar(peticion):
    """El dominio de la petición, o None si no es de ninguno (Luna dice "no sé")."""
    from .diagnostico_musica import corresponde

    if corresponde(peticion):
        return "diseno"
    p = puntos(peticion)
    mejor = max(p.values())
    if mejor == 0:
        return None
    return next(d for d in DESEMPATE if p[d] == mejor)


def tema_tecnico(texto):
    """True si el tema es drivers, hardware o configuración. Solo entonces hay búsqueda web o lectura de documentos."""
    t = normal(texto)
    return any(re.search(p, t) for p in TEMA_TECNICO)


NO_SE = ("No sé hacer eso. Luna diagnostica la PC, la optimiza, diseña el escritorio y hace tests de solo lectura: "
         "juegos (sigue hasta que digas que pares), stream, YouTube, música, escritorios y el entorno. "
         "No actué. Escribe `luna ayuda` para ver los comandos.")
FUERA_DE_TEMA = ("Solo investigo o leo documentos sobre drivers, hardware o configuración (Windows, OBS, juegos). "
                 "Ese tema no es de esos, así que no busqué nada.")
