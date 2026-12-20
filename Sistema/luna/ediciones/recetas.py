"""Las 63 recetas: una edición distinta por canción favorita, diseñada con la atmósfera, el contexto y la letra.

Campos: comp (composiciones.py), entrada (motor.animar), capas (capas.py; "halo" = aro del disco), post (efectos
finales), pal (PALETAS), fuente (motor.ARCHIVOS), mayus, claves (palabras que se resaltan), maximo (tamaño tope),
frases (para las que no tienen letra publicada), papel (textura de papel en el fondo).
"""


def _c(h):
    h = h.lstrip("#")
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4)) + (255,)


def P(f1, f2, texto, acento, brillo=None, segundo=None, **extra):
    p = {"fondo1": _c(f1), "fondo2": _c(f2), "texto": _c(texto), "acento": _c(acento)}
    if brillo:
        p["brillo"] = _c(brillo)
    if segundo:
        p["segundo"] = _c(segundo)
    p.update({k: _c(v) for k, v in extra.items()})
    return p


PALETAS = {
    "kaneki": P("000000", "0d0b10", "f4f4f4", "c8102e", "ff2a4a", "ffffff", flash="ffffff"),
    "grimorio": P("020403", "0c1a10", "ffffff", "2fe07a", "6bff9e", "d9ffe8"),
    "velvet": P("080206", "2a0716", "ffe6f0", "ff3d7f", "ff7aa8", "8a0f2e"),
    "neon_suave": P("060816", "171a3a", "ffffff", "7ad7ff", "a8e6ff", "ff8ad8"),
    "hielo": P("02060c", "0b1a2b", "e6f4ff", "6fc3ff", "a6dcff", "ffffff"),
    "rasta": P("050b04", "13200c", "f6f0d6", "f0c419", "ffe066", "2fa84f", flash="f0c419"),
    "atardecer_rasta": P("120804", "3b1d0b", "fff2dc", "ffb238", "ffd27a", "3fbf5f"),
    "humo_verde": P("030904", "0f2414", "eaf7e2", "7fd46e", "b6f2a6", "f0d060", humo="4a7d45"),
    "piedra_fuego": P("0a0807", "2a201a", "f3ede6", "ff6a1a", "ff9a4a", "ffd34a"),
    "fuego": P("0a0300", "2a0a00", "fff0dc", "ff5a00", "ff8c3a", "ffd000"),
    "valle": P("040a05", "17301a", "f2f7e8", "9ad06a", "c9f09a", "e8c66a", humo="3d5d3a"),
    "noche_azul": P("02030c", "0b1236", "e8ecff", "6f8cff", "a5b7ff", "ffd6f0"),
    "noir": P("030303", "141414", "eeeeee", "b9a27a", "e0cfa8", "ffffff", humo="3a3a3a"),
    "monarca": P("0b0703", "2c1a08", "fff4e2", "ff8a1e", "ffb35c", "2b2b2b"),
    "fuego2": P("0c0101", "3a0606", "fff3ea", "ff2a1a", "ff6644", "ffb01a"),
    "sangre": P("040000", "1c0204", "f5f5f5", "e0001b", "ff2a3a", "ffffff"),
    "pop": P("0c0710", "2a1440", "ffffff", "ffcf1a", "ffe27a", "ff3fa4"),
    "neon": P("07020f", "1d0a33", "ffffff", "ff2fd0", "ff7ae4", "22e8ff"),
    "noche_metal": P("010205", "0b0f1e", "e8edf5", "8aa6d8", "c0d2f0", "ffffff", humo="1e2638"),
    "militar": P("0b0c07", "262a17", "e9e5cf", "a8b84a", "d0dd7a", "c43a2a"),
    "sangre_vhs": P("050002", "200308", "ffffff", "ff1638", "ff5a70", "22e8ff"),
    "obsidiana": P("050405", "1a1418", "f2e6d0", "d4a23a", "f2c86a", "3ad4c0"),
    "gris_rojo": P("08080a", "1d1d22", "ededed", "e8342a", "ff6a5a", "bdbdbd"),
    "azul_balada": P("02040a", "0e1a33", "eef3ff", "8fb4ff", "c2d6ff", "ffe2b0"),
    "manson": P("030303", "161010", "ffffff", "d10f0f", "ff3a3a", "9a9a9a", flash="ffffff"),
    "lucifer": P("05020a", "1c0c2a", "f3eaff", "a46bff", "c9a6ff", "ff4a6a"),
    "blanco_rojo": P("0c0c0c", "202020", "ffffff", "ff0022", "ff4a5a", "ffffff"),
    "ceniza": P("060607", "18181b", "d8d8d8", "8c8c8c", "bdbdbd", "ffffff", humo="2e2e33"),
    "toxico": P("020602", "0b1a06", "e8ffe0", "9dff2e", "c8ff7a", "ffffff"),
    "hielo_gris": P("040608", "141c24", "e4edf5", "9fb8cc", "cfe0ee", "ffffff"),
    "ambar": P("0a0603", "2a1808", "fff1de", "ffae3a", "ffd08a", "ff5a7a"),
    "gris": P("070708", "1b1c1f", "d6d8dc", "8b93a1", "b8c0cc", "ffffff", humo="2c3038"),
    "sangre_negro": P("000000", "140000", "ffffff", "ff0000", "ff4040", "ffffff"),
    "tbilisi": P("05070a", "1a2028", "dfe6ee", "c9b27a", "e8d8a8", "8fa6c0", humo="2a323d"),
    "sepia": P("120c06", "3a2a18", "f1e3c6", "c48a42", "e8b878", "fff6e0"),
    "ceniza_roja": P("070505", "1e1515", "e6e0e0", "b02a2a", "e05050", "ffffff"),
    "hospital": P("030706", "0f201d", "e6fffa", "5fe0c8", "a0f2e2", "ffffff"),
    "blanco_negro": P("000000", "111111", "ffffff", "ffffff", "ffffff", "888888", flash="ffffff"),
    "vacio": P("000000", "08080a", "c8c8cc", "6e6e78", "a0a0aa", "ffffff"),
    "envidia": P("020603", "0d1f12", "e4f5e8", "4fd18b", "8af0b8", "ffffff"),
    "hielo_negro": P("010204", "0a121a", "e0ecf5", "7aa6c8", "b0cfe6", "ffffff"),
    "sangre_vieja": P("070203", "220a0c", "eadcdc", "8c1c24", "c04048", "ffffff"),
    "azul_roto": P("02040a", "0c1830", "e2ecff", "5a8cff", "9ab8ff", "ffffff"),
    "carmesi": P("080204", "28080e", "ffeef0", "e0344a", "ff7080", "ffd0a0"),
    "inocencia": P("0a0a0c", "2a2a36", "fbf6ea", "f0d080", "fff0c0", "a8d8ff"),
    "oro": P("080604", "1d1508", "fff4d6", "ffc23d", "ffdd88", "ffffff"),
    "dorado_humo": P("070604", "1f1a10", "f6efe0", "d6b25a", "f0d690", "8ac06a", humo="3a3426"),
    "verde_dinero": P("020a04", "0a2a10", "f2fff0", "3cff7a", "8affb0", "ffd23a", flash="3cff7a"),
    "papel": P("cfc2a4", "ece3cd", "231b12", "8c2a18", None, "3a5a8c"),
    "azul_llamada": P("020610", "0a1a38", "eef4ff", "3aa0ff", "8ac8ff", "ffffff"),
    "rosa": P("0f0408", "2e0d1a", "ffe8ef", "ff5c8a", "ff9ab4", "ffd0dc"),
    "retro": P("140c06", "3a2412", "fff0d8", "ff8c3a", "ffb878", "3ab8b0"),
    "selva": P("020904", "0d3318", "f0ffe8", "ffcc33", "ffe08a", "3fd16a"),
    "sugar": P("0c0604", "2e1a0e", "fff0e0", "ff9a4a", "ffc08a", "b48aff"),
    "disco": P("06020c", "1e0838", "ffffff", "ff3fd0", "ff8ae6", "3ad8ff", flash="ff3fd0"),
    "violeta_luna": P("05030c", "1a1236", "f2ecff", "b8a0ff", "d8ccff", "ffe8b0"),
    "eclipse_oro": P("030201", "140c04", "fff3dc", "ffb020", "ffd070", "ffffff"),
    "miel": P("0a0602", "2a1a08", "fff3dc", "ffb43a", "ffd58a", "6ad0ff"),
    "cielo": P("0b2a4a", "4f8cc4", "ffffff", "ffd36b", "fff0b8", "ffffff"),
    "papel_rojo": P("d6c6a8", "f0e6d0", "2a1810", "b0182a", None, "6a4a2a"),
    "colors_show": P("06060a", "1a1a24", "ffffff", "ff9a1a", "ffc06a", "3ad0ff", flash="ffffff"),
    "humo_verde2": P("020604", "0c2016", "e8fff0", "5fe0a0", "a6f5cf", "e8f060", humo="2f5a45"),
}

_BASE = {"halo": True, "post": ["grano"], "mayus": False, "maximo": 130, "claves": [], "trazo": 0, "sombra": True}


def R(t, a, atmosfera, pal, fuente, comp, entrada, capas, post=("grano",), **kw):
    r = dict(_BASE)
    r.update({"titulo": t, "artista": a, "atmosfera": atmosfera, "pal": pal, "fuente": fuente, "comp": comp,
              "entrada": entrada, "capas": ["halo"] + list(capas), "post": list(post)})
    r.update(kw)
    return r


RECETAS = [
    R("unravel", "TK from Ling tosite sigure",
      "Opening de Tokyo Ghoul. Kaneki se parte entre humano y ghoul: «enséñame cómo funciona, ¿quién está dentro de "
      "mí?», «roto, roto en este mundo», todo se congela (freeze). Vidrio que se quiebra, blanco y rojo, lirios rojos, "
      "cortes a blanco como en el MV del 10.º aniversario.",
      "kaneki", "yu_l", "columnas", "quiebre", ["grietas", "petalos"], ["flash", "aberracion", "sacudida", "grano"],
      claves=["壊れた", "壊れ", "freeze", "僕", "教えて", "狂え"], maximo=92),
    R("Black Catcher", "ビッケブランカ",
      "Opening 10 de Black Clover: Asta, el grimorio de cinco hojas y la antimagia negra; «Get up, despierta / Get "
      "down», sirenas que son un SOS. Energía shōnen: negro con verde brillante, líneas de velocidad, golpes.",
      "grimorio", "impact", "gigante", "golpe", ["velocidad", "chispas"], ["sacudida", "flash", "franjas"],
      mayus=True, claves=["get", "up", "down", "黒", "sos"]),
    R("Ex;Curse Velvet (2026 Ver)", "愛探眼影",
      "J-pop alternativo con voz sintética: fantasmas bebidos hasta vomitar, dispositivos que de prácticos pasan a "
      "armas, «palabras con ego que saltan del cerebro a la boca» y la razón que se rompe (Break). Terciopelo carmesí "
      "con interferencia digital y caracteres que caen.",
      "velvet", "yu_m", "dispersa", "glitch", ["codigo", "estatica"], ["aberracion", "grano"],
      claves=["break", "words", "like", "愛", "影", "眼"], maximo=110),
    R("TELL ME", "Cloud Pham",
      "Pop electrónico luminoso: «dime algo en qué creer, dame una sonrisa que no se pueda romper». Ciudad de noche "
      "desenfocada, neón suave, ecualizador alrededor del disco.",
      "neon_suave", "bahn_b", "marquesina", "ola", ["bokeh", "barras"], mayus=True,
      claves=["tell", "smile", "believe", "broken"], maximo=120),
    R("RUN TO YOU", "MC Imprint",
      "Hip-hop urgente (no hay letra publicada en ningún catálogo): correr hacia alguien de noche por la carretera; el "
      "título hace de coro.",
      "hielo", "impact", "escalera", "desliza", ["carretera", "velocidad"], ["sacudida", "grano"], mayus=True,
      frases=["RUN", "RUN TO YOU", "DON'T STOP", "ALL NIGHT", "RUN TO YOU"]),
    R("Herbalist", "Alborosie",
      "Reggae/dancehall de Alborosie: Babilonia le roba la hierba, el herbolario especialista en «high grade», "
      "contrabando, dinero lavado. Humo verde, hojas, rojo-oro-verde rasta.",
      "rasta", "trebuc_b", "marquesina", "humo", ["humo", "hojas"], mayus=True,
      claves=["herb", "babylon", "herbalist", "green", "specialist"]),
    R("Strolling (feat. Protoje)", "Alborosie",
      "El rastaman «paseando por la ciudad» con Protoje: sobre montañas y mares, místico en la brisa, el hombre de "
      "fuego llega. Atardecer cálido, notas que flotan, paso tranquilo.",
      "atardecer_rasta", "print_b", "lados", "desliza", ["notas", "polvo"],
      claves=["strolling", "rastaman", "mystically", "breeze", "fyah"]),
    R("Natural Mystic (feat. Ky Mani Marley)", "Alborosie",
      "Versión del clásico de Bob Marley con su hijo Ky-Mani: «esta podría ser la primera trompeta, o la última», el "
      "templo del Altísimo, Babilonia aprieta el gatillo. Profecía mística: estrellas, humo verde, palabras que el "
      "disco absorbe.",
      "humo_verde", "gabriola", "espiral", "desenfoque", ["estrellas", "humo"],
      claves=["trumpet", "most", "high", "mystic", "god", "temple"], maximo=120),
    R("Rock Stone (feat. Capleton & Sizzla)", "Stephen Marley",
      "«La piedra era mi almohada»: pobreza, ollas vacías, soldados y policía que aterrorizan; el fuego de Capleton y "
      "Sizzla. Piedra, fuego, ondas de golpe desde el disco.",
      "piedra_fuego", "impact", "poster", "golpe", ["ondas", "chispas"], ["sacudida", "grano"], mayus=True,
      claves=["rock", "stone", "pillow", "beast", "fire", "meek"]),
    R("Chase The Devil", "Max Romeo & The Upsetters",
      "Clásico roots de 1976 producido por Lee «Scratch» Perry: ponerse la camisa de hierro y perseguir a Satanás "
      "hasta mandarlo al espacio. Fuego abajo, rayos de luz de Jah detrás del disco.",
      "fuego", "georgia_b", "dispersa", "cae", ["fuego", "rayos"], mayus=True,
      claves=["devil", "satan", "lucifer", "iron", "shirt", "space", "jah"]),
    R("Natural Collie", "Freddie McGregor",
      "Roots reggae: fumando «natural collie» en el valle, inspiración que se esparce por la nación, pero «vivimos en "
      "la pobreza, este dolor es demasiado». Valle verde, polvo dorado, hojas.",
      "valle", "candara_b", "carta", "tinta", ["polvo", "hojas"],
      claves=["valley", "collie", "nation", "poverty", "inspiration"], maximo=58),
    R("Where Do We Go?", "Leon Blane",
      "Pop alternativo íntimo: «dime qué ves cuando cierras los ojos de noche... no nos sentimos solos». Viaje interior "
      "hacia el sueño: las palabras caen girando dentro del disco entre estrellas.",
      "noche_azul", "segoe_l", "espiral", "humo", ["estrellas", "bokeh"],
      claves=["dream", "eyes", "night", "alone", "go"]),
    R("Noir", "anoufie",
      "Pieza corta de blues/lo-fi nocturno (sin letra publicada): cine negro, lluvia en la ventana, humo de cigarro, "
      "franjas de cine.",
      "noir", "georgia_i", "arriba_abajo", "desenfoque", ["lluvia", "humo"], ["grano", "franjas"],
      frases=["noir", "midnight", "smoke", "rain on the window", "noir"]),
    R("milkweed butterfly", "smush",
      "Indie delicado (sin letra publicada): la monarca y el algodoncillo (milkweed), la migración y la metamorfosis. "
      "Mariposas naranjas que cruzan alrededor del disco.",
      "monarca", "gabriola", "orbita", "giro", ["mariposas", "petalos"],
      frases=["milkweed", "butterfly", "metamorphosis", "fly south", "milkweed butterfly"]),
    R("Carolina Reaper", "The Orphan The Poet",
      "Rock alternativo caliente: el chile más picante del mundo como seducción peligrosa: «cabeza rapada, labial "
      "rojo, ola de calor, nuestros pies pueden prender fuego... soy un Carolina Reaper». Fuego rojo, la palabra "
      "estalla detrás del disco.",
      "fuego2", "impact", "gigante", "quiebre", ["fuego"], ["sacudida", "aberracion", "grano"], mayus=True,
      claves=["reaper", "carolina", "heat", "fire", "cobra"]),
    R("Chop Suey!", "System Of A Down",
      "Nu metal caótico de 2001: maquillaje para esconder las cicatrices, «Father, into your hands I commend my "
      "spirit», cómo se juzga a los que se quitan la vida. Cortes bruscos, rojo, relámpagos, el disco se agrieta.",
      "sangre", "impact", "poster", "glitch", ["relampago", "grietas"], ["sacudida", "flash", "aberracion"],
      mayus=True, claves=["suicide", "wake", "trust", "angels", "father", "spirit", "die"]),
    R("Can’t Stop", "Red Hot Chili Peppers",
      "Funk rock imparable de 2002: «can't stop, addicted to the shindig», juegos de palabras, escribe tu mensaje en "
      "el pavimento. Colores de cómic, semitono, ecualizador.",
      "pop", "bahn_b", "escalera", "golpe", ["semitono", "barras"], ["sacudida"], mayus=True,
      claves=["stop", "win", "pavement", "message", "big"]),
    R("Punkrocker (feat. Iggy Pop)", "Teddybears",
      "Electro-punk con Iggy Pop: manejar sin manos mientras viene la policía, «I'm a punk rocker, yes I am». "
      "Carretera de neón, estática, actitud.",
      "neon", "arial_b", "dispersa", "zoom", ["carretera", "estatica"], ["sacudida", "aberracion"], mayus=True,
      claves=["punk", "rocker", "cops", "music", "fear"]),
    R("Enter Sandman", "Metallica",
      "Pesadilla de cuna (1991): «di tus oraciones», el hombre de arena, «Exit light, enter night», duerme con un ojo "
      "abierto. Noche, niebla, estrellas; la palabra enorme asoma detrás del disco como un monstruo.",
      "noche_metal", "georgia_b", "gigante", "humo", ["humo", "estrellas"], ["franjas", "grano"], mayus=True,
      claves=["exit", "light", "enter", "night", "sandman", "prayers"]),
    R("Disposable Heroes", "Metallica",
      "Thrash de Master of Puppets sobre la guerra: soldados de barro, «21, hijo único», «Back to the front!», cuerpos "
      "en los campos. Verde militar, ceniza, relámpagos de artillería.",
      "militar", "impact", "poster", "cae", ["ceniza", "relampago"], ["sacudida", "grano", "franjas"], mayus=True,
      claves=["front", "soldier", "kill", "death", "heroes", "clay"]),
    R("Last Resort", "Papa Roach",
      "Himno nu metal del 2000 sobre el borde del suicidio: «cut my life into pieces, this is my last resort». VHS "
      "roto, rojo, asfixia.",
      "sangre_vhs", "impact", "escalera", "glitch", ["estatica", "tv"], ["aberracion", "sacudida"], mayus=True,
      claves=["resort", "pieces", "breathing", "bleeding", "suicide"]),
    R("Los Dioses Ocultos", "Caifanes",
      "Rock mexicano místico (1990): «¿por qué no puedo andar a gatas como los locos, aullarlo todo como los lobos?... "
      "¿serán los dioses ocultos o serás tú?». Obsidiana y oro prehispánico, rayos detrás del disco como un sol "
      "ceremonial, las palabras giran a su alrededor.",
      "obsidiana", "gabriola", "orbita", "tinta", ["rayos", "polvo"],
      claves=["dioses", "ocultos", "lobos", "locos", "mortal"]),
    R("Given Up", "LINKIN PARK",
      "Minutes to Midnight (2007): despertar sudando, atrapado en la cabeza, «I'm my own worst enemy», el grito largo. "
      "Encierro: grietas y ondas desde el disco.",
      "gris_rojo", "bahn_b", "lados", "quiebre", ["grietas", "ondas"], ["sacudida", "flash"], mayus=True,
      claves=["given", "up", "enemy", "escape", "away"]),
    R("Don't Cry", "Guns N' Roses",
      "Balada de 1991: «don't you cry tonight, there's a heaven above you», despedida con amor. Lluvia y cielo "
      "estrellado, letra escrita con tinta.",
      "azul_balada", "print", "arriba_abajo", "tinta", ["lluvia", "estrellas"],
      claves=["cry", "tonight", "heaven", "love"]),
    R("Front Toward Enemy", "Marilyn Manson",
      "Industrial de Holy Wood: «Get up and fight!», moretones negros, el séptimo sello, «las leyes son para cobardes». "
      "Propaganda: eco de palabras hacia el disco, relámpagos, líneas de velocidad.",
      "manson", "impact", "eco", "golpe", ["relampago", "velocidad"], ["sacudida", "flash", "grano"], mayus=True,
      claves=["fight", "enemy", "seal", "cowards", "fist"]),
    R("Lucifer's Teardrop", "Marilyn Manson",
      "Lento y oscuro: «los pequeños dioses siguen en los árboles», «mi corazón es una pistola cargada», «soy un ángel "
      "caído buscando el camino a casa». Morado, ceniza que cae, eclipse en el disco.",
      "lucifer", "georgia_i", "orbita", "humo", ["eclipse", "ceniza"],
      claves=["angel", "fallen", "heart", "gun", "lucifer", "home"]),
    R("Unalive", "Marilyn Manson",
      "One Assassination Under God (2024): «no vengo por ti, ya llegué», espadas en círculo hasta que todos estén "
      "«unalive». Ritual: sangre que escurre, ondas, la palabra parpadea detrás del disco.",
      "blanco_rojo", "times_b", "gigante", "parpadeo", ["sangre", "ondas"], ["flash", "grano"], mayus=True,
      claves=["unalive", "enemy", "sword", "circle", "alive"]),
    R("Intro II", "Psychonaut 4",
      "Intro instrumental del black metal depresivo georgiano: el vacío antes de la tormenta; niebla y ceniza, solo "
      "el nombre parpadea.",
      "ceniza", "georgia", "columnas", "parpadeo", ["humo", "ceniza"], mayus=True,
      frases=["PSYCHONAUT 4", "INTRO II", "TBILISI", "…"]),
    R("Pseudo", "Psychonaut 4",
      "DSBM de Psychonaut 4 (sin letra publicada): lo «pseudo», la felicidad falsa, la máscara. Verde tóxico, "
      "grietas.",
      "toxico", "consolas_b", "dispersa", "parpadeo", ["grietas", "polvo"], ["aberracion", "grano"], mayus=True,
      frases=["PSEUDO", "PSEUDO HAPPINESS", "PSEUDO LIFE", "MASK", "PSEUDO"]),
    R("Drop by Drop", "Psychonaut 4",
      "En ruso: «me golpeaban la cara con palabras... me emborracho, no me juzgues... me corto con cuchillos, no me "
      "juzgues»; la vida se va gota a gota. Gotas que caen y hacen ondas, frío.",
      "hielo_gris", "georgia", "columnas", "cae", ["gotas"],
      claves=["суди", "слабым", "жизнь", "смерть", "плачь"], maximo=96),
    R("Hangover", "Psychonaut 4",
      "La ciudad celebra su día en la calle y él no siente nada: «¿qué celebran?... no es de mañana». Ciudad de "
      "noche, ventanas, luces borrosas, palabras mareadas.",
      "ambar", "ink", "lados", "ola", ["ciudad", "bokeh"],
      claves=["celebration", "time", "morning", "people", "celebrating"]),
    R("And Sorrow, Again", "Psychonaut 4",
      "Instrumental de nueve minutos: la tristeza que regresa. Niebla y lluvia lenta; la frase se escribe a máquina "
      "una y otra vez.",
      "gris", "georgia_i", "carta", "maquina", ["humo", "lluvia"],
      frases=["and sorrow,", "again.", "and sorrow, again", "again.", "and again"], maximo=60),
    R("Wor(l)d of Pain and Hate", "Psychonaut 4",
      "Odio al mundo en inglés y ruso: «soy la píldora amarga llamada anti-mundo, soy la mejor forma de morir». Rojo "
      "violento, sangre, grietas, glitch.",
      "sangre_negro", "impact", "eco", "glitch", ["grietas", "sangre"], ["sacudida", "aberracion", "flash"],
      mayus=True, claves=["hate", "anti-world", "die", "pain", "мир"]),
    R("Tbilisi (The City That Loves You)", "Psychonaut 4",
      "«Lluvia, lluvia interminable... esta ciudad realmente me \"ama\"», gris para siempre; en ruso: «siento que eché "
      "raíces en ti, ciudad odiada, tu aire está envenenado». Tbilisi gris bajo la lluvia, edificios con ventanas.",
      "tbilisi", "georgia", "arriba_abajo", "humo", ["ciudad", "lluvia"],
      claves=["rain", "grey", "city", "loves", "ненавистный"]),
    R("In Good Movies Hero Always Dies", "Psychonaut 4",
      "El héroe muere al final: «quería un final hermoso para su vida, pero su muerte fue un número más para las "
      "estadísticas». Cinta de cine vieja, sepia, letra a máquina como créditos.",
      "sepia", "courier_b", "lados", "maquina", ["cine", "polvo"], ["grano", "franjas"],
      claves=["hero", "dies", "end", "death", "statistics"]),
    R("Frustrated", "Blade and Bath",
      "DSBM: «no soy nada, una nada solitaria... ¿por qué todavía duele?». Grito y vacío: la palabra explota detrás del "
      "disco, grietas y ceniza.",
      "ceniza_roja", "ink", "gigante", "zoom", ["grietas", "ceniza"], ["sacudida", "grano"], mayus=True,
      claves=["nothing", "why", "hurt", "failed"]),
    R("Trouble Sleeping", "Blade and Bath",
      "Insomnio y antipsicóticos: «tomo mis medicinas, solo me dan efectos secundarios... fuck you Aripiprazole». "
      "Pastillas que caen, luz de hospital, pantalla vieja, palabras que parpadean.",
      "hospital", "consolas", "lados", "parpadeo", ["pastillas", "tv"],
      claves=["meds", "sleep", "aripiprazole", "depression", "cured"]),
    R("Shot", "Blade and Bath",
      "Pensamiento suicida explícito: «me iré lejos, lejos de este mundo». El eco de un disparo: ondas desde el disco, "
      "flash blanco y después silencio de polvo.",
      "blanco_negro", "impact", "arriba_abajo", "golpe", ["ondas", "polvo"], ["flash", "sacudida"], mayus=True,
      claves=["end", "far", "away", "world", "tired"]),
    R("Misanthrope", "Blade and Bath",
      "Sin esperanza ni empatía: «deseo destruir este mundo, demoler la humanidad... la vida se comió mi alma». Verde "
      "tóxico, demolición: el cartel se quiebra.",
      "toxico", "consolas_b", "poster", "quiebre", ["grietas", "estatica"], ["aberracion", "sacudida"], mayus=True,
      claves=["destroy", "humanity", "soul", "hope", "demolish"]),
    R("Eternal Nothingness", "Blade and Bath",
      "«Mi vida diaria es dolor... la nada eterna, eso es lo que quiero... me río de mi miseria». Vacío negro: las "
      "palabras se hunden despacio en el disco entre polvo.",
      "vacio", "segoe_l", "espiral", "parpadeo", ["polvo"],
      claves=["nothingness", "eternal", "pain", "misery", "mindless"]),
    R("Jealous", "Blade and Bath & Decalius",
      "«Me duele cada vez que los veo reír... la envidia me come por dentro, estoy en la multitud y nadie se fija, "
      "soy como un fantasma». Verde envidia, luces de multitud borrosas, palabras fantasma.",
      "envidia", "ink", "dispersa", "humo", ["bokeh", "grietas"],
      claves=["jealousy", "ghost", "happy", "loneliness", "laughing"]),
    R("Misanthropy", "Decalius",
      "Black metal depresivo casi instrumental (sin letra publicada): misantropía, frío, soledad. Columnas que fallan "
      "como señal perdida.",
      "hielo_negro", "times_b", "columnas", "glitch", ["ceniza", "estatica"], mayus=True,
      frases=["MISANTHROPY", "HUMANITY", "COLD", "ALONE", "MISANTHROPY"]),
    R("A Miserable Life...", "Decalius",
      "«Nada puede herirme ya... mi vida no es más que una vida miserable... sus vidas hermosas restregadas en mi cara "
      "con un cuchillo». Carta escrita mientras escurre la sangre.",
      "sangre_vieja", "print", "carta", "tinta", ["sangre"],
      claves=["miserable", "life", "knife", "crazy", "soul"], maximo=56),
    R("Broken", "Sorry...",
      "DSBM griego (Innocence.Love.Sadness): «nuestro trágico descenso está completo... el amor solo te deja roto, "
      "hueco». Cristal roto azul bajo la lluvia.",
      "azul_roto", "georgia", "lados", "quiebre", ["grietas", "lluvia"],
      claves=["broken", "hollow", "love", "hopeless", "death"]),
    R("Love", "Sorry...",
      "Lo único luminoso del disco: «me liberaste de la tormenta... bajo un árbol en la cima de una colina, las hojas "
      "carmesí caían, la luna iluminaba el horizonte gris». Hojas rojas y luna alrededor del disco.",
      "carmesi", "gabriola", "orbita", "desenfoque", ["petalos", "estrellas"],
      claves=["love", "angels", "moon", "crimson", "embrace", "innocence"]),
    R("Innocence", "Sorry...",
      "«El espejo revela la cáscara de quien fui... la inocencia parecía durar para siempre; soñaba con prados "
      "vibrantes y la brisa de verano». Recuerdo de luz que se apaga: nubes y polvo dorado.",
      "inocencia", "constantia_i", "arriba_abajo", "desenfoque", ["nubes", "polvo"],
      claves=["innocence", "happier", "summer", "dream", "meadows"]),
    R("Hombre Libre", "La Adictiva",
      "Banda sinaloense: «lamento ser el hombre de tu vida y no formar parte de tu familia», el amante que no puede "
      "ser. Fiesta de banda: oro, rayos detrás del disco, destellos.",
      "oro", "georgia_b", "marquesina", "golpe", ["rayos", "bokeh"], ["sacudida"], mayus=True,
      claves=["lamento", "libre", "vida", "hombre", "familia"]),
    R("Tranquilito", "Gerardo Ortiz",
      "Corrido: «tranquilito, despacito, voy subiendo a mi ritmo... el que visualiza lo materializa». La calma del que "
      "va ganando: humo, billetes que caen despacio.",
      "dorado_humo", "bahn", "lados", "sube", ["humo", "billetes"], mayus=True,
      claves=["tranquilito", "despacito", "ritmo", "comienzo", "materializa"]),
    R("Dijeron Que No La Iba Lograr", "Chino Pacas & Fuerza Regida",
      "Corrido tumbado de revancha: «y ahorita todos están callados», LA, TJ, el RZR; presumir que sí se logró. "
      "Dinero cayendo, la palabra enorme cae detrás del disco.",
      "verde_dinero", "impact", "gigante", "cae", ["billetes", "velocidad"], ["sacudida", "flash"], mayus=True,
      claves=["lograr", "dijeron", "callados", "la", "tj"]),
    R("El Ruido de Tus Zapatos", "La Arrolladora Banda el Limón de René Camacho",
      "Banda romántica: el amor a escondidas, «seremos discretos, nadie va a enterarse, te doy mi palabra»; esperar el "
      "ruido de tus zapatos. Carta en papel de cuaderno, notas, palabras que caen como pasos.",
      "papel", "print_b", "carta", "cae", ["papel", "notas"], [], papel=True, sombra=False,
      claves=["zapatos", "extrañas", "discretos", "palabra", "niña"], maximo=56),
    R("Tengo Que Colgar", "Banda MS de Sergio Lizárraga",
      "Ruptura por teléfono: «hubiera preferido decirlo en persona... tengo que colgar». Ondas de llamada desde el "
      "disco, señal que se corta.",
      "azul_llamada", "segoe_b", "dispersa", "desliza", ["ondas", "estatica"],
      claves=["colgar", "persona", "feliz", "desorden", "corazón"]),
    R("Solo Con Verte", "Banda MS de Sergio Lizárraga",
      "Despecho romántico: «los besos de mi boca no fueron suficientes... me vas a extrañar, vas a llorar». Rosas, "
      "pétalos y rayos cálidos alrededor del disco.",
      "rosa", "script_b", "orbita", "zoom", ["petalos", "rayos"],
      claves=["verte", "besos", "extrañar", "llorar", "amaba"]),
    R("Hole in My Pocket", "St. Julien",
      "Indie soul juguetón: «tengo un hoyo en el bolsillo un domingo en la noche, el tobillo roto, camino chistoso a "
      "casa». Semitono retro y notas.",
      "retro", "candara_b", "escalera", "ola", ["notas", "semitono"],
      claves=["pocket", "sunday", "money", "beetle", "hole"]),
    R("Life Is A Jungle", "TOBi",
      "«Soy artista, perdón, no lo puedo evitar, soy sensible a mi entorno... la vida es una selva, un laberinto, "
      "abundante, da gracias». Selva: hojas, rayos de luz entre los árboles.",
      "selva", "bahn_b", "dispersa", "sube", ["hojas", "rayos"], mayus=True,
      claves=["jungle", "maze", "abundant", "thanks", "light", "artist"]),
    R("Sugar Man", "Black Pumas",
      "Cover soul psicodélico del clásico de Rodríguez: «Sugar man, apúrate, estoy cansado de estas escenas... "
      "devuélveme los colores a mis sueños». Psicodelia cálida: las palabras giran hacia el disco.",
      "sugar", "georgia_bi", "espiral", "ola", ["bokeh", "semitono"],
      claves=["sugar", "man", "colors", "dreams", "silver"]),
    R("Contact (feat. TOBi)", "Purple Disco Machine & Yung Bae",
      "Nu-disco: «class in session... fantasies», ganar con las horas que trabajé. Synthwave: el disco es el sol sobre "
      "la rejilla, ecualizador, flash.",
      "disco", "bahn_b", "arriba_abajo", "zoom", ["rejilla", "barras"], ["flash"], mayus=True,
      claves=["contact", "fantasies", "win", "waiting"]),
    R("Just Us In The Room", "TOBi",
      "R&B: «no veo a nadie... nos movemos como si fuéramos solo nosotros en la habitación, ese brillo en tus ojos "
      "como la luna; Hallelujah». Intimidad: luz tenue, luna, estrellas.",
      "violeta_luna", "georgia_i", "lados", "desenfoque", ["bokeh", "estrellas"],
      claves=["room", "moon", "hallelujah", "nobody", "twinkle"]),
    R("Black Moon Rising", "Black Pumas",
      "Soul psicodélico: «bajo el fuego del sol rabioso... cada vez que te vistes de negro... es la luna negra que "
      "sale». El disco ES la luna negra: corona de eclipse.",
      "eclipse_oro", "georgia_b", "orbita", "golpe", ["eclipse", "estrellas"], mayus=True,
      claves=["black", "moon", "rising", "sunshine", "fire"]),
    R("Know You Better", "Black Pumas",
      "«Flotemos en esta nave nodriza... el vuelo del abejorro, mi miel... quiero conocerte mejor». Espacio cálido y "
      "chispas de hoguera.",
      "miel", "cambria", "marquesina", "desenfoque", ["estrellas", "chispas"],
      claves=["mothership", "honey", "better", "fire", "weather"]),
    R("Touch the Sky", "Black Pumas",
      "«Bájame de tu pedestal, tengo un nombre... déjame tocar el cielo, hermano». Cielo abierto, nubes y luz dorada.",
      "cielo", "bahn_l", "arriba_abajo", "sube", ["nubes", "rayos"], [], mayus=True,
      claves=["sky", "touch", "name", "pedestal", "prayer"]),
    R("Duele el Amor", "Aleks Syntek",
      "Pop latino con Ana Torroja: «duele el amor sin ti, duele hasta matar... se apagó la luz del cielo». Carta de "
      "amor herido al estilo de los videos de Sabina: papel, tinta, letra a mano, pétalos.",
      "papel_rojo", "print", "carta", "tinta", ["papel", "petalos"], [], papel=True, sombra=False,
      claves=["duele", "amor", "matar", "sol", "luz", "fragilidad"], maximo=56),
    R("CRACCED - A COLORS SHOW", "BigXthaPlug",
      "Rap de Texas en COLORS: «nadie lo rompe como yo... cuando lo rompo, pega fuerte»; desde abajo. La pantalla se "
      "agrieta con cada golpe, eco de palabras, flash.",
      "colors_show", "impact", "eco", "quiebre", ["grietas", "barras"], ["sacudida", "flash", "aberracion"],
      mayus=True, claves=["crack", "hard", "bottom", "plug", "big"]),
    R("CANNA", "PACIFIKO K",
      "Hip-hop chill (sin letra publicada): «canna», humo verde y calma; las palabras flotan alrededor del disco.",
      "humo_verde2", "bahn_b", "orbita", "humo", ["humo", "hojas"], mayus=True,
      frases=["CANNA", "SMOKE", "GREEN", "SLOW DOWN", "CANNA"]),
]


def clave(texto):
    return "".join(c for c in (texto or "").lower() if c.isalnum())


def de(titulo, artista):
    k = clave(titulo)
    for r in RECETAS:
        if clave(r["titulo"]) == k:
            return r
    return None


# Para favoritas nuevas: plantilla por género (luego se puede afinar a mano)
_PLANTILLAS = [
    (("metal", "rock", "punk", "grunge"), ("gris_rojo", "impact", "poster", "golpe", ["grietas", "ondas"])),
    (("hip", "rap", "trap"), ("colors_show", "impact", "eco", "golpe", ["barras", "velocidad"])),
    (("reggae", "ska", "dancehall"), ("rasta", "trebuc_b", "marquesina", "humo", ["humo", "notas"])),
    (("regional", "mexican", "banda", "corrido", "norte"), ("oro", "georgia_b", "lados", "golpe", ["rayos", "bokeh"])),
    (("soul", "funk", "r&b", "disco", "jazz", "blues"), ("sugar", "georgia_b", "orbita", "ola", ["bokeh", "semitono"])),
    (("anime", "j-pop", "j-rock", "k-pop", "opening", "japon", "chino", "electr", "dance"),
     ("neon", "bahn_b", "gigante", "glitch", ["collage", "velocidad", "estatica", "papel", "rayos"])),
    (("pop", "latin", "balad", "folk", "singer"), ("papel_rojo", "print", "carta", "tinta", ["papel", "petalos"])),
]


def generica(titulo, artista, genero=""):
    g = (genero or "").lower()
    pal, fuente, comp, entrada, capas = ("noche_azul", "bahn_b", "lados", "desenfoque", ["estrellas", "bokeh"])
    for claves_, plantilla in _PLANTILLAS:
        if any(c in g for c in claves_):
            pal, fuente, comp, entrada, capas = plantilla
            break
    extra = {"papel": True, "sombra": False, "maximo": 56} if pal.startswith("papel") else {}
    return R(titulo, artista, f"Favorita nueva ({genero or 'género desconocido'}): plantilla por género.", pal, fuente,
             comp, entrada, capas, mayus=comp in ("poster", "gigante", "eco"), **extra)
