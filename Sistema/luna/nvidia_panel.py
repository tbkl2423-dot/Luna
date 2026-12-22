"""El Panel de control de NVIDIA, manejado por Luna (2026-12-22, usuario: "debe cambiar las configuraciones de nvidia panel").

Usa NVAPI (nvapi64.dll, viene con el driver): la misma puerta que el panel. Los números de cada ajuste y sus valores se
comprobaron preguntándoselos al driver 610.88 (DRS_EnumAvailableSettingIds/Values), no son de memoria.

Global = lo que en el panel es «Configuración global». Con `juego` se cambia el perfil de ese programa; si NVIDIA no lo
conoce se crea uno. Cada cambio devuelve lo que había para poder regresarlo."""
import ctypes as C
import os
from contextlib import contextmanager

U, V, TEXTO = C.c_uint32, C.c_void_p, C.c_uint16 * 2048
NO_ESTA, SIN_PERFIL = -160, -166
DE_FABRICA = "fabrica"

# nombre: (número, valores con nombre, para qué sirve)
AJUSTES = {
    "energia": (0x1057EB71, {"optima": 5, "adaptable": 0, "maxima": 1},
                "maxima = no baja los relojes mientras juegas (más calor y watts); optima = la de fábrica"),
    "baja_latencia": (0x007BA09E, {"no": 0, "si": 1}, "si = menos retraso del mouse cuando la tarjeta va al 100 %"),
    "vsync": (0x00A879CF, {"juego": 0x60925292, "no": 0x08416747, "si": 0x47814940},
              "no = menos retraso; si = sin cortes en la imagen; juego = lo decide el juego"),
    "texturas": (0x00CE2691, {"calidad_alta": 0xFFFFFFF6, "calidad": 0, "rendimiento": 0xA, "alto_rendimiento": 0x14},
                 "filtrado de texturas: alto_rendimiento da algo más de FPS; calidad_alta se ve mejor"),
    "hilos": (0x20C1221E, {"auto": 0, "si": 1, "no": 2}, "optimización con subprocesos"),
    "tope_fps": (0x10835002, None, "0 = sin tope, o de 20 a 1000 FPS; un tope igual o mayor a los Hz del monitor quita calor sin que se note"),
    "cache_gb": (0x00AC8497, None, "espacio para sombreadores ya compilados, de 1 a 100 GB; fábrica 16: menos de eso da MÁS tirones"),
}
NOMBRE_DE = {"energia": "Modo de energía", "baja_latencia": "Baja latencia", "vsync": "Sincronización vertical",
             "texturas": "Filtrado de texturas", "hilos": "Subprocesos", "tope_fps": "Tope de FPS",
             "cache_gb": "Caché de sombreadores"}


class ErrorNvidia(RuntimeError):
    pass


class _Ajuste(C.Structure):
    _fields_ = [("version", U), ("nombre", TEXTO), ("id", U), ("tipo", U), ("lugar", U), ("es_fabrica", U),
                ("hay_fabrica", U), ("fabrica", U * 1025), ("actual", U * 1025)]


class _App(C.Structure):
    _fields_ = [("version", U), ("fabrica", U), ("app", TEXTO), ("amigo", TEXTO), ("lanzador", TEXTO),
                ("en_carpeta", TEXTO), ("banderas", U), ("linea", TEXTO)]


class _Perfil(C.Structure):
    _fields_ = [("version", U), ("nombre", TEXTO), ("gpu", U), ("fabrica", U), ("apps", U), ("ajustes", U)]


def _w(texto):
    b = TEXTO()
    for i, c in enumerate(texto[:2047]):
        b[i] = ord(c)
    return b


def _t(b):
    return "".join(map(chr, b)).split("\0")[0]


def valor(nombre, v):
    """El número que entiende el driver. None = de fábrica. ValueError si no existe."""
    if nombre not in AJUSTES:
        raise ValueError(f"no existe el ajuste {nombre!r}; hay: {', '.join(AJUSTES)}")
    if v == DE_FABRICA:
        return None
    opciones = AJUSTES[nombre][1]
    if opciones is not None:
        if not isinstance(v, str) or v not in opciones:
            raise ValueError(f"{nombre} debe ser uno de: {', '.join(opciones)} o {DE_FABRICA}")
        return opciones[v]
    minimo, maximo = (20, 1000) if nombre == "tope_fps" else (1, 100)
    if isinstance(v, bool) or not isinstance(v, int) or not (minimo <= v <= maximo or (nombre == "tope_fps" and v == 0)):
        raise ValueError(f"{nombre} debe ser un entero de {minimo} a {maximo}" + (" (0 = sin tope)" if nombre == "tope_fps" else ""))
    return v * 1024 if nombre == "cache_gb" else v


DE_FABRICA_ES = {"energia": 5, "baja_latencia": 0, "vsync": 0x60925292, "texturas": 0, "hilos": 0, "tope_fps": 0, "cache_gb": 16384}


def sin_lo_puesto(cambios, juegos=()):
    """Los cambios sin los que ya valen eso en todos lados. Los que no existen se dejan: los rechaza la validación."""
    ahora = [estado(j) for j in (list(juegos) or [None])]
    base = estado() if juegos else {}
    def igual(k, v):
        try:
            quiere = valor(k, v)
        except ValueError:
            return False
        def es(d):  # lo que de verdad vale ahí: lo suyo, lo global o lo de fábrica
            x = d[k] if d[k] is not None else base.get(k)
            return DE_FABRICA_ES[k] if x is None else x
        return all(d[k] is None if quiere is None else es(d) == quiere for d in ahora)
    return {k: v for k, v in cambios.items() if not igual(k, v)}


def legible(nombre, crudo):
    if crudo is None:
        return "de fábrica"
    opciones = AJUSTES[nombre][1]
    if opciones is None:
        return f"{crudo / 1024:.0f} GB" if nombre == "cache_gb" else (f"{crudo} FPS" if crudo else "sin tope")
    return next((k for k, x in opciones.items() if x == crudo), hex(crudo))


class Panel:
    """Una sesión abierta con el driver. Nada se guarda hasta `guardar()`."""

    def __init__(self):
        try:
            self._q = C.WinDLL("nvapi64.dll").nvapi_QueryInterface
        except (OSError, AttributeError) as e:
            raise ErrorNvidia("esta PC no tiene el driver de NVIDIA (nvapi64.dll)") from e
        self._q.restype, self._q.argtypes = V, [U]
        self._bien(self._f(0x0150E828)(), "abrir NVAPI")
        self.s = V()
        self._bien(self._f(0x0694D52E, C.POINTER(V))(C.byref(self.s)), "abrir la sesión")
        try:
            self._bien(self._f(0x375DBD6B, V)(self.s), "leer los ajustes")
        except ErrorNvidia:
            self.cerrar()
            raise

    def _f(self, numero, *args):
        p = self._q(numero)
        if not p:
            raise ErrorNvidia(f"este driver no ofrece la función {numero:#x}")
        return C.CFUNCTYPE(C.c_int, *args)(p)

    @staticmethod
    def _bien(codigo, que):
        if codigo:
            extra = " (hace falta administrador)" if codigo == -137 else ""
            raise ErrorNvidia(f"NVIDIA no dejó {que}: error {codigo}{extra}")

    def cerrar(self):
        self._f(0xDAD9CFF8, V)(self.s)

    def guardar(self):
        self._bien(self._f(0xFCBC7E14, V)(self.s), "guardar los ajustes")

    def base(self):
        p = V()
        self._bien(self._f(0xDA8466A0, V, C.POINTER(V))(self.s, C.byref(p)), "abrir la configuración global")
        return p

    def de_juego(self, exe):
        """El perfil de ese programa o None si NVIDIA no lo conoce."""
        p, a = V(), _App()
        a.version = C.sizeof(_App) | (4 << 16)
        r = self._f(0xEEE566B2, V, TEXTO, C.POINTER(V), C.POINTER(_App))(self.s, _w(exe.lower()), C.byref(p), C.byref(a))
        if r == SIN_PERFIL:
            return None
        self._bien(r, f"buscar el perfil de {exe}")
        return p

    def crear(self, exe):
        p, info = V(), _Perfil()
        info.version, info.nombre = C.sizeof(_Perfil) | (1 << 16), _w(f"Luna - {exe}")
        info.gpu = 1  # GeForce
        self._bien(self._f(0xCC176068, V, C.POINTER(_Perfil), C.POINTER(V))(self.s, C.byref(info), C.byref(p)),
                   f"crear el perfil de {exe}")
        a = _App()
        a.version, a.app, a.amigo = C.sizeof(_App) | (4 << 16), _w(exe.lower()), _w(exe)
        self._bien(self._f(0x4347A9DE, V, V, C.POINTER(_App))(self.s, p, C.byref(a)), f"agregar {exe} a su perfil")
        return p

    def borrar_creado(self, exe):
        """Solo borra un perfil que hizo Luna."""
        p = self.de_juego(exe)
        if p is None:
            return
        info = _Perfil()
        info.version = C.sizeof(_Perfil) | (1 << 16)
        self._bien(self._f(0x61CD6FD6, V, V, C.POINTER(_Perfil))(self.s, p, C.byref(info)), "leer el perfil")
        if _t(info.nombre) != f"Luna - {exe}":
            raise ErrorNvidia(f"el perfil de {exe} no lo creó Luna: no lo borro")
        self._bien(self._f(0x17093206, V, V)(self.s, p), "borrar el perfil")

    def leer(self, perfil, nombre):
        """El número puesto en ESE perfil, o None si está de fábrica (o lo hereda del global)."""
        x = _Ajuste()
        x.version = C.sizeof(_Ajuste) | (1 << 16)
        r = self._f(0x73BF8338, V, V, U, C.POINTER(_Ajuste))(self.s, perfil, AJUSTES[nombre][0], C.byref(x))
        if r == NO_ESTA:
            return None
        self._bien(r, f"leer {nombre}")
        return None if x.lugar != 0 or x.es_fabrica else x.actual[0]

    def poner(self, perfil, nombre, crudo):
        numero = AJUSTES[nombre][0]
        if crudo is None:
            r = self._f(0x53F0381E, V, V, U)(self.s, perfil, numero)
            if r not in (0, NO_ESTA):
                self._bien(r, f"regresar {nombre} a fábrica")
        else:
            x = _Ajuste()
            x.version, x.id, x.tipo = C.sizeof(_Ajuste) | (1 << 16), numero, 0
            x.actual[0] = crudo
            self._bien(self._f(0x577DD202, V, V, C.POINTER(_Ajuste))(self.s, perfil, C.byref(x)), f"cambiar {nombre}")


@contextmanager
def abrir():
    p = Panel()
    try:
        yield p
    finally:
        p.cerrar()


def exe_valido(exe):
    return isinstance(exe, str) and exe.lower().endswith(".exe") and os.path.basename(exe) == exe and 4 < len(exe) < 120


def estado(juego=None):
    """{ajuste: número o None}."""
    with abrir() as p:
        perfil = p.de_juego(juego) if juego else p.base()
        return {k: None if perfil is None else p.leer(perfil, k) for k in AJUSTES}


def aplicar(cambios, juegos=()):
    """cambios = {ajuste: valor}. juegos = [] cambia lo global. Devuelve [{juego, creado, antes}] para deshacer.
    Todo se guarda junto y se vuelve a leer: si algo no quedó, se dice."""
    crudos = {k: valor(k, v) for k, v in cambios.items()}
    previo = []
    with abrir() as p:
        for j in (list(juegos) or [None]):
            perfil, creado = (p.de_juego(j) if j else p.base()), False
            if perfil is None:
                if all(v is None for v in crudos.values()):
                    continue  # ya está de fábrica
                perfil, creado = p.crear(j), True
            previo.append({"juego": j, "creado": creado, "antes": {k: p.leer(perfil, k) for k in crudos}})
            for k, v in crudos.items():
                p.poner(perfil, k, v)
        p.guardar()
    try:
        for d in previo:
            ahora = estado(d["juego"])
            mal = [NOMBRE_DE[k] for k, v in crudos.items() if v is not None and ahora[k] not in (v, None)
                   or v is not None and ahora[k] is None and d["antes"][k] is not None]
            if mal:
                raise ErrorNvidia("NVIDIA no conservó: " + ", ".join(mal))
    except ErrorNvidia:
        deshacer(previo)
        raise
    return previo


def deshacer(previo):
    with abrir() as p:
        for d in previo:
            if d["creado"]:
                p.borrar_creado(d["juego"])
                continue
            perfil = p.de_juego(d["juego"]) if d["juego"] else p.base()
            if perfil is None:
                continue  # el driver nuevo ya no trae ese perfil
            for k, v in d["antes"].items():
                p.poner(perfil, k, v)
        p.guardar()
