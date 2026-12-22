// Moon · Construir: todo lo que no es una pieza (barra, menús, colores, marco, efectos). 2026-12-21, usuario: "el modo construir
// debe dejarme configurar todo, hasta la barra de tareas y el modo oscuro: es construir mi propio escritorio".
// Cada opción dice qué ajustes pone; agregar una es agregar un renglón aquí.
import type { ReactNode } from "react";
import type { Config, DeskWidget, Entry, Palette, Patch } from "./config";

export type Ajustes = Record<string, unknown>;
export type Opcion = { nombre: string; dice: string; pone: Ajustes };
export type Tema = { id: string; nombre: string; opciones: Opcion[] };
export type Lado = "left" | "right" | "top" | "bottom";

const o = (nombre: string, dice: string, pone: Ajustes): Opcion => ({ nombre, dice, pone });
const si = (ruta: string, siDice: string, noDice: string): Opcion[] => [o("Sí", siDice, { [ruta]: true }), o("No", noDice, { [ruta]: false })];
const lados = (ruta: string, que: string): Opcion[] => ([["left", "Izquierda"], ["right", "Derecha"], ["top", "Arriba"], ["bottom", "Abajo"]] as const)
  .map(([v, n]) => o(n, `${que} ${n === "Arriba" || n === "Abajo" ? n.toLowerCase() : `a la ${n.toLowerCase()}`}`, { [ruta]: v }));

export const GRUPOS_AJUSTES: Record<string, Tema[]> = {
  Barra: [
    { id: "lado", nombre: "Lugar", opciones: lados("bar.side", "La barra queda") },
    { id: "forma", nombre: "Forma", opciones: [o("Isla al centro", "Una barra corta con todo junto", { "bar.centered": true }), o("De orilla a orilla", "Ocupa todo el lado", { "bar.centered": false })] },
    { id: "ocultar", nombre: "Cuándo se ve", opciones: [o("Siempre", "Aparta su lugar en la pantalla", { "bar.persistent": true }), o("Se esconde", "Sale al acercar el mouse", { "bar.persistent": false, "bar.showOnHover": true })] },
    { id: "windows", nombre: "Barra de Windows", opciones: [o("Solo la de Moon", "Esconde la de Windows", { "general.replaceTaskbar": true }), o("Las dos", "Deja también la de Windows", { "general.replaceTaskbar": false })] },
    { id: "escritorios", nombre: "Escritorios a la vista", opciones: [1, 2, 3, 4, 5].map((n) => o(String(n), `Muestra ${n} ${n === 1 ? "escritorio" : "escritorios"}`, { "bar.workspaces.shown": n })) },
    { id: "ventanas", nombre: "Ventanas abiertas en la barra", opciones: si("bar.workspaces.showWindows", "Se ven los iconos de lo abierto", "Solo los escritorios") },
    { id: "fecha", nombre: "Fecha en el reloj", opciones: si("bar.clock.showDate", "El reloj dice también el día", "Solo la hora") },
    { id: "segundos", nombre: "Segundos en el reloj", opciones: si("bar.clock.showSeconds", "Cuenta los segundos", "Solo hora y minutos") },
  ],
  Menús: [
    { id: "menu", nombre: "Menú de programas: de dónde sale", opciones: lados("launcher.side", "El menú sale") },
    { id: "tecla", nombre: "Menú: con qué tecla", opciones: [o("Windows", "Con la tecla Windows", { "launcher.hotkey": "super" }), o("Alt + Espacio", "Con Alt y Espacio", { "launcher.hotkey": "alt+space" }), o("Ctrl + Espacio", "Con Ctrl y Espacio", { "launcher.hotkey": "ctrl+space" }), o("Ninguna", "Solo con el mouse", { "launcher.hotkey": "none" })] },
    { id: "cuantos", nombre: "Menú: programas a la vista", opciones: [5, 7, 9].map((n) => o(String(n), `Muestra ${n} programas`, { "launcher.maxShown": n })) },
    { id: "tablero", nombre: "Tablero: de dónde sale", opciones: lados("dashboard.side", "El tablero sale") },
    { id: "tableroSolo", nombre: "Tablero: sale al acercar el mouse", opciones: si("dashboard.showOnHover", "Sale solo al acercarte", "No sale solo") },
    { id: "tableroTam", nombre: "Tablero: tamaño", opciones: [["Chico", 0.85], ["Normal", 1], ["Grande", 1.2]].map(([n, v]) => o(n as string, `Tablero ${(n as string).toLowerCase()}`, { "dashboard.scale": v })) },
    { id: "tableroMusica", nombre: "Tablero: cómo se ve la canción", opciones: [o("Portada llena", "La portada cubre la tarjeta", { "dashboard.mediaStyle": "front" }), o("Redonda", "La portada en un círculo", { "dashboard.mediaStyle": "classic" })] },
    { id: "tableroEquipo", nombre: "Tablero: medidores", opciones: [o("Anillos", "Aros", { "dashboard.performanceStyle": "rings" }), o("Cuadros", "Tarjetas con números", { "dashboard.performanceStyle": "tiles" }), o("Caelestia", "Medidores grandes", { "dashboard.performanceStyle": "caelestia" })] },
    { id: "letra", nombre: "Isla con la letra", opciones: si("dashboard.lyrics", "Una isla con la letra de la canción", "Sin isla de letra") },
    { id: "osd", nombre: "Aviso de volumen y brillo", opciones: si("osd.enabled", "Sale al subir o bajar", "No sale nada") },
  ],
  Colores: [
    { id: "modo", nombre: "Modo", opciones: [o("Oscuro", "Fondos oscuros en barra, menús y piezas", { "theme.mode": "dark" }), o("Claro", "Fondos claros en barra, menús y piezas", { "theme.mode": "light" }), o("Como Windows", "Cambia junto con Windows", { "theme.mode": "system" })] },
    { id: "origen", nombre: "De dónde salen los colores", opciones: [o("Del fondo", "Toma los colores de tu imagen", { "theme.source": "wallpaper" }), o("De Windows", "Usa el color de Windows", { "theme.source": "accent" }), o("El que yo elija", "Escoge un color abajo", { "theme.source": "custom" })] },
  ],
  "Marco y efectos": [
    { id: "marco", nombre: "Marco de la pantalla", opciones: [["Sin marco", 0], ["Fino", 2], ["Medio", 10], ["Grueso", 18]].map(([n, v]) => o(n as string, v ? `Marco de ${v} puntos` : "Nada alrededor", { "border.thickness": v })) },
    { id: "esquinas", nombre: "Esquinas del marco", opciones: [["Rectas", 0], ["Suaves", 12], ["Redondas", 25]].map(([n, v]) => o(n as string, `Esquinas ${(n as string).toLowerCase()}`, { "border.rounding": v })) },
    { id: "vidrio", nombre: "Barra y marco", opciones: [
      o("Transparentes", "Solo se ven los iconos", { "appearance.transparency.enabled": true, "appearance.transparency.base": 0 }),
      o("Vidrio", "Se ve un poco lo de atrás", { "appearance.transparency.enabled": true, "appearance.transparency.base": 0.6 }),
      o("Sólidos", "Color liso", { "appearance.transparency.enabled": false })] },
    { id: "neon", nombre: "Luz de neón en el marco", opciones: si("appearance.neonFrame", "El marco brilla con la música", "Sin luz") },
    { id: "bordes", nombre: "Bordes de menús", opciones: [["Rectos", 0.4], ["Normales", 1], ["Muy redondos", 1.5]].map(([n, v]) => o(n as string, `Bordes ${(n as string).toLowerCase()}`, { "appearance.rounding.scale": v })) },
    { id: "animar", nombre: "Animaciones", opciones: [["Ninguna", 0], ["Rápidas", 0.6], ["Normales", 1], ["Lentas", 1.5]].map(([n, v]) => o(n as string, v ? `Movimientos: ${(n as string).toLowerCase()}` : "Todo cambia de golpe", { "appearance.animScale": v })) },
    { id: "esfuerzo", nombre: "Prioridad", opciones: [o("Rendimiento", "Menos efectos, más ligero", { "appearance.performance": "max" }), o("Equilibrado", "Un punto medio", { "appearance.performance": "balanced" }), o("Apariencia", "Todos los efectos", { "appearance.performance": "visual" })] },
    { id: "inicio", nombre: "Animación al encender", opciones: si("appearance.startupAnimation", "Sale una animación al iniciar", "Entra directo") },
    { id: "apagar", nombre: "Animación al apagar", opciones: si("appearance.shutdownAnimation", "Sale una animación al apagar", "Apaga directo") },
  ],
  Iconos: [
    { id: "iconos", nombre: "Iconos en el escritorio", opciones: si("desktop.icons", "Se ven tus accesos directos", "Escritorio despejado") },
    { id: "tamano", nombre: "Tamaño", opciones: [["Chicos", "small"], ["Medianos", "medium"], ["Grandes", "large"]].map(([n, v]) => o(n, `Iconos ${n.toLowerCase()}`, { "desktop.iconSize": v })) },
    { id: "orden", nombre: "Orden", opciones: [o("Libre", "Donde tú los pongas", { "desktop.arrange": "free" }), o("Por categoría", "Agrupados por tipo", { "desktop.arrange": "categories" })] },
    { id: "encima", nombre: "Al pasar el mouse", opciones: [["Se levantan", "lift"], ["Brillan", "glow"], ["Se marcan", "tile"], ["Nada", "none"]].map(([n, v]) => o(n, n === "Nada" ? "No hacen nada" : `Los iconos ${n.toLowerCase()}`, { "desktop.hoverEffect": v })) },
    { id: "carpetas", nombre: "Carpetas", opciones: [o("Del tema", "Con los colores de Moon", { "desktop.themedFolders": true }), o("Amarillas", "Como en Windows", { "desktop.themedFolders": false })] },
  ],
};

export const EN_BARRA: Record<string, string> = {
  workspaces: "Escritorios", activeWindow: "Ventana activa", music: "Canción", tray: "Programas ocultos",
  weather: "Clima", clock: "Reloj", statusIcons: "Red, sonido y batería", power: "Tu botón",
};

/** Cada animación de Moon, junta (2026-12-21, usuario: "todo el escritorio debe ser modificable con detalle, cada animación"). Las de una pieza van en la pieza. */
export const ANIMACIONES: [string, string[]][] = [
  ["Todas", ["appearance.animScale", "appearance.bounce", "appearance.startupAnimation", "appearance.shutdownAnimation"]],
  ["Cuánto tarda cada una (1 = normal, 0 = de golpe)", ["launcher", "dashboard", "windows", "desktops", "mixer", "osd", "tray"].map((k) => `appearance.paces.${k}`)],
  ["Y estas", ["session", "network", "battery", "keyboard", "folder", "lyrics", "update"].map((k) => `appearance.paces.${k}`)],
  ["Luz de neón del marco", ["appearance.neonFrame", "appearance.neonSpeed", "appearance.neonExpand", "appearance.neonWidth", "appearance.neonHeight", "appearance.neonIntensity"]],
  ["Otras", ["dashboard.lyricsAnimation", "desktop.hoverEffect", "launcher.galleryAnimation", "osd.hideDelay"]],
];
/** Los números que se mueven con deslizador: mínimo, máximo, paso y unidad (los mismos topes que norbanner-config). */
export const RANGOS: Record<string, [number, number, number, string]> = {
  "appearance.animScale": [0, 3, 0.05, " ×"], "appearance.neonSpeed": [0.25, 4, 0.05, " ×"], "appearance.neonWidth": [0.25, 4, 0.05, " ×"], "appearance.neonHeight": [0.25, 4, 0.05, " ×"],
  "appearance.neonExpand": [0, 3, 0.05, " ×"], "appearance.neonIntensity": [0.2, 2, 0.05, " ×"], "osd.hideDelay": [500, 8000, 100, " ms"],
  ...Object.fromEntries(["launcher", "dashboard", "windows", "desktops", "mixer", "osd", "tray", "session", "network", "battery", "keyboard", "folder", "lyrics", "update"].map((k) => [`appearance.paces.${k}`, [0, 5, 0.05, " ×"]])),
  "appearance.spacing.scale": [0.25, 3, 0.05, " ×"], "appearance.padding.scale": [0.25, 3, 0.05, " ×"], "appearance.font.size.scale": [0.5, 2, 0.05, " ×"],
  "appearance.transparency.layers": [0, 1, 0.05, ""], "border.smoothing": [0, 80, 1, " px"], "services.maxVolume": [0.1, 1, 0.05, ""], "desktop.customIconSize": [16, 64, 1, " px"],
};

/** La barra de escritorios tiene su propia sección (ConstruirCambiador). */
const CAMBIADOR = ["enabled", "side", "place", "always", "size", "opacity", "rounding", "color", "font"].map((k) => `desktop.switcherBar.${k}`);
/** Y tu botón, la suya (ConstruirBoton). */
const BOTON = ["bar.logo", ...["picture", "shape", "ring", "beat", "size", "color", "click", "hover"].map((k) => `bar.userButton.${k}`)];
const PROPIAS = new Set(["bar.entries", ...BOTON, ...CAMBIADOR, "appearance.font.family.sans", ...ANIMACIONES.flatMap((x) => x[1]), "bar.statusIcons", "dashboard.sections", "theme.variant", "theme.sourceColor",
  ...Object.values(GRUPOS_AJUSTES).flat().flatMap((t) => t.opciones.flatMap((x) => Object.keys(x.pone)))]);
/** Lo único que no se construye: datos internos de Moon, y su actualizador viejo (instalaría Norbanner encima). Las piezas van aparte. */
const INTERNO = /^(version|launcher\.settingsSeen|general\.(autoUpdate|checkUpdates)|dashboard\.mascot|desktop\.(layoutKey|locked|liveWallpaper|widgets|layouts|themes|current|switcher|switcherBar\.labels|iconCells|iconCategories|fences)|bar\.(pins|folders))(\.|$)/;

/** Todos los ajustes de Moon, por ruta. Sale de la configuración real: un ajuste nuevo aparece solo. */
export function leer(config: Config): Ajustes {
  const a: Ajustes = {};
  const baja = (d: Record<string, unknown>, antes: string) => {
    for (const [k, v] of Object.entries(d)) {
      const ruta = antes + k;
      if (INTERNO.test(ruta)) continue;
      if (v !== null && typeof v === "object" && !Array.isArray(v)) baja(v as Record<string, unknown>, `${ruta}.`);
      else if (v !== null && v !== undefined && (!Array.isArray(v) || PROPIAS.has(ruta))) a[ruta] = v;
    }
  };
  baja(config as unknown as Record<string, unknown>, "");
  return a;
}

/** Los que no tienen un lugar propio en las pestañas: van en «Todo lo demás». */
export const demas = (a: Ajustes) => Object.keys(a).filter((r) => !PROPIAS.has(r));

const SECCION: Record<string, string> = { appearance: "Apariencia", general: "General", border: "Marco", bar: "Barra", dashboard: "Tablero", launcher: "Menú de programas", osd: "Avisos", session: "Apagar y salir", services: "Clima, hora y volumen", paths: "Carpetas", desktop: "Escritorio", theme: "Colores" };
const NOMBRE: Record<string, string> = {
  "appearance.animScale": "Duración de todas", "appearance.bounce": "Rebote al abrir", "appearance.startupAnimation": "Animación al encender", "appearance.shutdownAnimation": "Animación al apagar", "appearance.neonFrame": "Encendida", "desktop.hoverEffect": "Iconos al pasar el mouse",
  "appearance.paces.launcher": "Menú de programas", "appearance.paces.dashboard": "Tablero", "appearance.paces.windows": "Vistas de ventanas", "appearance.paces.desktops": "Cambiador de escritorios", "appearance.paces.mixer": "Volumen por programa", "appearance.paces.osd": "Aviso de volumen y brillo", "appearance.paces.tray": "Programas ocultos",
  "appearance.paces.session": "Panel de apagar", "appearance.paces.network": "Red y Bluetooth", "appearance.paces.battery": "Batería", "appearance.paces.keyboard": "Teclado", "appearance.paces.folder": "Carpetas", "appearance.paces.lyrics": "Isla de la letra", "appearance.paces.update": "Aviso de versión nueva",
  "appearance.spacing.scale": "Espacio entre elementos", "appearance.padding.scale": "Aire dentro de los paneles", "appearance.font.family.sans": "Letra de todo Moon",
  "appearance.font.family.mono": "Letra de números y código", "appearance.font.family.material": "Letra de los iconos", "appearance.font.size.scale": "Tamaño de la letra",
  "appearance.neonSpeed": "Neón: velocidad", "appearance.neonWidth": "Neón: grosor", "appearance.neonHeight": "Neón: alcance", "appearance.neonExpand": "Neón: cuánto sigue la música", "appearance.neonIntensity": "Neón: brillo",
  "appearance.transparency.layers": "Opacidad de las tarjetas (0 a 1)", "border.smoothing": "Suavidad al salir los paneles", "general.language": "Idioma", "general.reserveSpace": "Ventanas dentro del marco",
  "bar.dragThreshold": "Cuánto jalar para abrir", "bar.workspaces.activeIndicator": "Marcar el escritorio actual", "bar.workspaces.maxWindowIcons": "Máximo de iconos por escritorio",
  "bar.clock.showIcon": "Icono junto al reloj", "bar.scrollActions.workspaces": "Rueda del mouse: cambia de escritorio", "bar.scrollActions.volume": "Rueda del mouse: volumen", "bar.scrollActions.brightness": "Rueda del mouse: brillo",
  "bar.popouts.activeWindow": "Globo de la ventana activa", "bar.popouts.tray": "Globo de programas ocultos", "bar.popouts.statusIcons": "Globo de red y sonido",
  "dashboard.enabled": "Usar el tablero", "dashboard.dragThreshold": "Cuánto jalar para abrir", "dashboard.resourceUpdateInterval": "Actualizar medidores cada (ms)", "dashboard.lyricsAnimation": "Cómo se mueve la letra",
  "launcher.enabled": "Usar el menú", "launcher.showOnHover": "Sale al acercar el mouse", "launcher.dragThreshold": "Cuánto jalar para abrir", "launcher.actionPrefix": "Signo para órdenes", "launcher.enableCalculator": "Calculadora en el menú", "launcher.galleryStyle": "Galería de fondos", "launcher.galleryAnimation": "Galería con movimiento",
  "osd.hideDelay": "Cuánto dura el aviso (ms)", "osd.enableBrightness": "Aviso de brillo", "osd.enableMicrophone": "Aviso de micrófono", "osd.enableMixer": "Volumen de cada programa",
  "session.enabled": "Usar el panel de apagar", "session.dragThreshold": "Cuánto jalar para abrir", "session.hotkey": "Teclas para abrirlo", "services.useTwelveHourClock": "Reloj de 12 horas", "services.maxVolume": "Volumen máximo (1 = 100 %)",
  "services.audioIncrement": "Cuánto sube el volumen", "services.brightnessIncrement": "Cuánto sube el brillo", "services.weatherLocation": "Ciudad del clima", "services.useFahrenheit": "Clima en Fahrenheit", "paths.wallpaperDir": "Carpeta de fondos",
  "desktop.enabled": "Usar el escritorio de Moon", "desktop.wallpaper": "Moon dibuja el fondo (tapa los videos)", "desktop.sampleScreen": "Colores tomados de la pantalla", "desktop.customIconSize": "Tamaño propio de iconos (16 a 64)",
};
export const nombreDe = (ruta: string) => NOMBRE[ruta] ?? ruta.split(".").slice(1).join(" · ").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
export const seccionDe = (ruta: string) => SECCION[ruta.split(".")[0]] ?? ruta.split(".")[0];
/** Los textos que solo aceptan ciertas palabras (las mismas que valida Luna). */
export const PALABRAS: Record<string, [string, string][]> = {
  "general.language": [["system", "El de Windows"], ["es", "Español"], ["en", "Inglés"], ["fr", "Francés"], ["pt", "Portugués"], ["zh", "Chino"], ["hi", "Hindi"], ["ar", "Árabe"], ["bn", "Bengalí"]],
  "desktop.hoverEffect": [["lift", "Se levantan"], ["glow", "Brillan"], ["tile", "Se marcan"], ["none", "Nada"]],
  "launcher.galleryStyle": [["cinematic", "Cine"], ["minimal", "Mínima"], ["neon", "Neón"]],
  "dashboard.lyricsAnimation": [["beautiful", "Destacada"], ["sweep", "Se pinta"], ["word", "Por palabra"], ["line", "Por línea"], ["fade", "Se desvanece"]],
};
export const LISTAS: Record<string, { nombre: string; grupo: string; cosas: Record<string, string> }> = {
  "bar.statusIcons": { nombre: "Qué lleva el grupo de red, sonido y batería", grupo: "Barra", cosas: { lockStatus: "Mayúsculas", audio: "Sonido", microphone: "Micrófono", kbLayout: "Teclado", network: "Red", bluetooth: "Bluetooth", battery: "Batería" } },
  "dashboard.sections": { nombre: "Tablero: páginas", grupo: "Menús", cosas: { dashboard: "Inicio", media: "Música", performance: "Equipo", weather: "Clima", workspaces: "Escritorios", terminal: "Terminal" } },
};

/** Los ajustes por ruta como los guarda Moon ({"bar.side": x} → {bar: {side: x}}). */
export function parche(a: Ajustes): Patch<Config> {
  const salida: Record<string, unknown> = {};
  for (const [ruta, valor] of Object.entries(a)) {
    const partes = ruta.split(".");
    let d = salida;
    for (const k of partes.slice(0, -1)) d = (d[k] ??= {}) as Record<string, unknown>;
    d[partes[partes.length - 1]] = valor;
  }
  return salida as Patch<Config>;
}

export const puesta = (a: Ajustes, x: Opcion) => Object.entries(x.pone).every(([r, v]) =>
  (typeof v === "number" && typeof a[r] === "number" ? Math.abs((a[r] as number) - v) < 0.001 : a[r] === v));

/** La barra tal como está armada: qué lleva, dónde y de qué forma. */
export function Barra({ a, p, W, H }: { a: Ajustes; p: Palette; W: number; H: number }) {
  const lado = a["bar.side"] as Lado, vertical = lado === "left" || lado === "right", centrada = !!a["bar.centered"];
  const largo = vertical ? H : W, G = 48, base = a["appearance.transparency.enabled"] ? Number(a["appearance.transparency.base"]) : 1;
  const c = p.primary ?? "#c9a6ff", on = p.onSurface ?? "#eee", alto = p.surfaceContainerHighest ?? "#3a3540";
  const nEsc = Number(a["bar.workspaces.shown"] ?? 3);
  const lista = ((a["bar.entries"] as Entry[]) ?? []).filter((e) => e.enabled && (e.id !== "spacer" || !centrada));
  const mide = (id: string) => (({ workspaces: nEsc * 40 + 10, activeWindow: 150, music: 130, tray: 60, clock: 84, statusIcons: 124, spacer: 0 } as Record<string, number>)[id] ?? 46);
  const usado = lista.reduce((s, e) => s + mide(e.id) + 8, 8), huecos = lista.filter((e) => e.id === "spacer").length;
  const total = centrada ? usado : largo - 20, aire = huecos ? Math.max(0, total - usado) / huecos : 0;
  let pos = 8;
  const dibujo = (id: string, l: number): ReactNode => {
    const m = G / 2, punto = (k: number, r: number, col: string) => <circle key={k} cx={vertical ? m : k} cy={vertical ? k : m} r={r} fill={col} />;
    if (id === "workspaces") return Array.from({ length: nEsc }, (_, i) => punto(25 + i * 40, i ? 9 : 14, i ? alto : c));
    if (id === "statusIcons") return [0, 1, 2].map((i) => punto(22 + i * 40, 8, on));
    if (id === "power") return <circle cx={vertical ? m : 23} cy={vertical ? 23 : m} r={15} fill={alto} stroke={c} strokeWidth={4} />;
    if (id === "weather") return <>{punto(20, 11, p.tertiary ?? c)}{punto(30, 8, on)}</>;
    if (id === "clock" && !vertical) return <text x={l / 2} y={m + 8} fontSize={22} fontWeight={700} textAnchor="middle" fill={on}>9:41</text>;
    if (id === "clock") return <><text x={m} y={36} fontSize={22} fontWeight={700} textAnchor="middle" fill={on}>09</text><text x={m} y={62} fontSize={22} fontWeight={700} textAnchor="middle" fill={c}>41</text></>;
    return vertical ? <rect x={G * 0.26} y={4} width={G * 0.48} height={l - 8} rx={10} fill={alto} /> : <rect x={4} y={G * 0.26} width={l - 8} height={G * 0.48} rx={10} fill={alto} />;
  };
  const ini = centrada ? (largo - total) / 2 : 10, x = vertical ? (lado === "left" ? 10 : W - G - 10) : ini, y = vertical ? ini : lado === "top" ? 10 : H - G - 10;
  return <g transform={`translate(${x} ${y})`}>
    <rect className="toque" x={-10} y={-10} width={(vertical ? G : total) + 20} height={(vertical ? total : G) + 20} rx={30} />
    <rect width={vertical ? G : total} height={vertical ? total : G} rx={24} fill={p.surface ?? "#16131c"} fillOpacity={Math.max(base, 0.3)} stroke={on} strokeOpacity={0.35} strokeWidth={2} strokeDasharray={a["bar.persistent"] ? undefined : "14 10"} />
    {lista.map((e, i) => { const l = e.id === "spacer" ? aire : mide(e.id), va = pos; pos += l + 8; return e.id === "spacer" ? null : <g key={i} transform={vertical ? `translate(0 ${va})` : `translate(${va} 0)`}>{dibujo(e.id, l)}</g>; })}
  </g>;
}

/** Escritorios completos de Luna: barra, menús, colores y piezas juntos. */
const w = (kind: string, style: string, x: number, y: number, width: number, height: number, extra: Partial<DeskWidget> = {}): DeskWidget =>
  ({ kind, style, color: "primary", background: "glass", screen: 0, x, y, width, height, text: "", parts: [], font: "", tilt: 0, ...extra });
const lleva = (...ids: string[]) => [...ids, ...Object.keys(EN_BARRA).filter((k) => !ids.includes(k))].map((id, i) => ({ id, enabled: i < ids.length }));
export const CASAS_LUNA: { id: string; nombre: string; dice: string; piezas: DeskWidget[]; a: Ajustes }[] = [
  { id: "muelle", nombre: "Muelle", dice: "Barra al centro abajo, reloj grande", piezas: [w("luna_reloj", "", 0.3125, 0.24, 720, 260, { background: "none" }), w("music", "pill", 0.40625, 0.54, 360, 84)],
    a: { "bar.side": "bottom", "bar.centered": true, "bar.persistent": true, "bar.entries": lleva("power", "workspaces", "music", "clock", "statusIcons"), "launcher.side": "bottom", "dashboard.side": "top", "border.thickness": 0, "appearance.transparency.enabled": true, "appearance.transparency.base": 0.6 } },
  { id: "clasico", nombre: "Clásico", dice: "Barra completa abajo, como Windows", piezas: [w("clock", "digital", 0.81, 0.06, 340, 160), w("calendar", "month", 0.841, 0.25, 280, 280)],
    a: { "bar.side": "bottom", "bar.centered": false, "bar.persistent": true, "bar.entries": lleva("power", "workspaces", "activeWindow", "spacer", "tray", "statusIcons", "clock"), "launcher.side": "bottom", "desktop.icons": true, "border.thickness": 0, "appearance.transparency.enabled": false } },
  { id: "despejado", nombre: "Despejado", dice: "Nada a la vista; la barra se esconde", piezas: [],
    a: { "bar.side": "left", "bar.centered": true, "bar.persistent": false, "bar.showOnHover": true, "desktop.icons": false, "border.thickness": 0, "appearance.neonFrame": false } },
  { id: "concierto", nombre: "Concierto", dice: "Todo para la música, con luz de neón", piezas: [w("visualizer", "bars", 0.05, 0.72, 1728, 240, { background: "none", color: "tertiary" }), w("music", "record", 0.375, 0.1, 480, 200), w("lyrics", "beautiful", 0.302, 0.34, 760, 340, { background: "none" })],
    a: { "bar.side": "left", "bar.centered": true, "bar.persistent": false, "bar.showOnHover": true, "theme.mode": "dark", "theme.variant": "vibrant", "border.thickness": 2, "appearance.neonFrame": true } },
  { id: "diaClaro", nombre: "Día claro", dice: "Modo claro, calendario y notas", piezas: [w("clock", "stacked", 0.05, 0.08, 220, 300), w("calendar", "month", 0.05, 0.4, 280, 280), w("notes", "list", 0.215, 0.4, 260, 280, { background: "solid" }), w("system", "bars", 0.05, 0.7, 300, 180)],
    a: { "theme.mode": "light", "theme.variant": "tonalSpot", "bar.side": "top", "bar.centered": false, "bar.persistent": true, "bar.entries": lleva("power", "workspaces", "spacer", "clock", "spacer", "music", "statusIcons"), "launcher.side": "left", "border.thickness": 0, "appearance.transparency.enabled": false } },
];
