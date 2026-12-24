// Moon · Construir (2026-12-21): cómo se dibuja cada pieza en el plano. Son dibujos aproximados de los widgets reales
// (los pinta apps/shell); aquí solo sirven para elegir. Las medidas son las de moon-config (widget_size, widget_min_size).
import type { ReactNode } from "react";
import type { DeskWidget, Palette } from "./config";

type Medida = [ancho: number, alto: number];
export type Diseno = { id: string; nombre: string; cambia: string; medida: Medida; minimo: Medida };
export type Mueble = { kind: string; nombre: string; que: string; grupo: string; disenos: Diseno[]; letra?: boolean; detras?: boolean };

const d = (id: string, nombre: string, cambia: string, medida: Medida, minimo: Medida): Diseno => ({ id, nombre, cambia, medida, minimo });

export const MUEBLES: Mueble[] = [
  { kind: "clock", nombre: "Reloj", que: "La hora y la fecha", grupo: "Relojes", letra: true, disenos: [
    d("digital", "Digital", "Hora grande en una línea", [340, 160], [230, 120]),
    d("analog", "De manecillas", "Un reloj redondo de pared", [240, 240], [170, 170]),
    d("stacked", "Apilado", "La hora arriba y los minutos abajo", [220, 300], [160, 210]),
    d("flip", "De tablero", "Tarjetas que giran, como en un aeropuerto", [380, 180], [250, 120]),
    d("neon", "Neón", "Los números brillan como un letrero", [360, 170], [230, 120]),
    d("words", "En palabras", "La hora escrita con letras", [300, 290], [230, 220]),
    d("rings", "Anillos", "Aros que se llenan con el día", [340, 200], [240, 140]),
    d("dots", "Puntos", "Números hechos de puntos", [380, 160], [250, 110]),
    d("orbit", "Órbita", "Las horas giran como planetas", [260, 260], [180, 180]),
    d("gradient", "Degradado", "Números grandes que cambian de tono", [380, 190], [230, 120]),
    d("lcd", "Pantalla LCD", "Como un despertador digital", [340, 150], [230, 120]),
    d("outline", "Contorno", "Solo la orilla de los números", [380, 190], [230, 120]),
    d("luna_vitrina", "Vitrina", "Alto y delgado, del color del álbum", [800, 306], [300, 116]),
  ] },
  { kind: "luna_reloj", nombre: "Reloj de Luna", que: "El reloj grande del centro", grupo: "Relojes", letra: true, disenos: [
    d("", "De Luna", "Hora enorme de vidrio, con la fecha", [720, 260], [540, 195]),
  ] },
  { kind: "music", nombre: "Música", que: "La canción que suena y sus botones", grupo: "Música", disenos: [
    d("crystal", "Cristal", "Portada a un lado y botones al otro", [380, 180], [330, 150]),
    d("wave", "Onda", "El avance de la canción es una onda", [420, 180], [360, 160]),
    d("vinyl", "Vinilo", "La portada sobre un disco que asoma", [480, 200], [400, 170]),
    d("poster", "Póster", "La portada llena toda la pieza", [260, 380], [230, 320]),
    d("pill", "Píldora", "Una tira delgada que ocupa poco", [360, 84], [280, 76]),
    d("spectrum", "Espectro", "Barras que saltan con el sonido", [420, 170], [360, 150]),
    d("record", "Tocadiscos", "Un disco girando con su aguja", [480, 200], [400, 170]),
    d("front", "Portada al frente", "Portada grande con los datos debajo", [260, 380], [220, 320]),
    d("drip", "Goteo", "El color de la portada escurre", [300, 470], [240, 380]),
    d("luna_disco", "Disco de Luna", "El disco que reacciona a la música", [620, 620], [420, 420]),
  ] },
  { kind: "luna_lista", nombre: "Lista de canciones", que: "Las que ya sonaron y las que siguen, con la rueda", grupo: "Música", letra: true, disenos: [
    d("", "Con portadas", "La que suena en una placa y debajo las demás", [330, 600], [240, 260]),
    d("nombres", "Solo nombres", "Sin portadas; ocupa poco", [280, 420], [180, 180]),
    d("sona", "De Sona", "Renglones grandes, en blanco y negro", [420, 560], [280, 240]),
    d("abanico", "Álbumes en abanico", "Las portadas de frente, como en una vitrina", [808, 372], [400, 184]),
  ] },
  { kind: "lyrics", nombre: "Letra", que: "La letra de la canción al ritmo", grupo: "Música", letra: true, disenos: [
    d("beautiful", "Destacada", "Varias líneas; la actual resalta", [520, 320], [320, 200]),
    d("karaoke", "Karaoke", "Las palabras se van pintando", [480, 130], [280, 100]),
    d("pop", "Pop", "Cada palabra salta al cantarse", [480, 130], [280, 100]),
    d("wave", "Onda", "Las letras se mueven como olas", [480, 130], [280, 100]),
    d("neon", "Neón", "La letra brilla como un letrero", [480, 130], [280, 100]),
    d("typewriter", "Máquina de escribir", "Aparece letra por letra", [480, 130], [280, 100]),
    d("lines", "Líneas", "La de antes, la actual y la que sigue", [480, 180], [300, 140]),
    d("luna_genero", "Según el género", "Luna elige el estilo por la canción", [900, 360], [480, 200]),
  ] },
  { kind: "visualizer", nombre: "Visualizador", que: "Formas que se mueven con el sonido", grupo: "Música", detras: true, disenos: [
    d("bars", "Barras", "Barras que suben y bajan", [380, 160], [160, 70]),
    d("wave", "Onda", "Una línea que ondula", [380, 160], [160, 70]),
    d("circle", "Círculo", "Rayos alrededor de un aro", [240, 240], [150, 150]),
    d("fluid", "Fluido", "Manchas suaves que se mezclan", [380, 160], [160, 70]),
    d("minimal", "Mínimo", "Unas pocas barras delgadas", [220, 100], [160, 70]),
    d("pulse", "Pulso", "Aros que laten con el ritmo", [240, 240], [150, 150]),
    d("liquido", "Mármol líquido", "El fondo líquido de Luna", [960, 540], [320, 180]),
  ] },
  { kind: "system", nombre: "Sistema", que: "Procesador, memoria y gráfica", grupo: "Equipo", disenos: [
    d("rings", "Anillos", "Un aro por cada parte", [330, 150], [270, 130]),
    d("bars", "Barras", "Una barra por cada parte", [300, 180], [250, 160]),
  ] },
  { kind: "luna_sistema", nombre: "Equipo de Luna", que: "Uso y temperaturas con detalle", grupo: "Equipo", disenos: [
    d("", "De Luna", "Todo tu equipo en una tarjeta", [460, 540], [380, 440]),
  ] },
  { kind: "luna_control", nombre: "Controles", que: "Volumen, brillo y accesos", grupo: "Equipo", disenos: [
    d("", "Tarjeta", "Siempre a la vista", [260, 370], [240, 330]),
    d("luna_lateral", "En la orilla", "Sale al llevar el mouse a la orilla derecha", [260, 370], [240, 330]),
    d("luna_cajon", "Arriba, con los escritorios", "Sale junto al cambiador de la orilla de arriba", [260, 370], [240, 330]),
  ] },
  { kind: "calendar", nombre: "Calendario", que: "El mes, con el día de hoy marcado", grupo: "Día a día", disenos: [
    d("month", "Mes", "El mes completo", [280, 280], [240, 240]),
  ] },
  { kind: "notes", nombre: "Notas", que: "Para apuntar lo que quieras", grupo: "Día a día", letra: true, disenos: [
    d("paper", "Hoja", "Una hoja con renglones", [260, 220], [190, 150]),
    d("list", "Lista", "Pendientes con casillas", [260, 220], [190, 150]),
    d("sticky", "Pegatina", "Un papelito de color", [240, 240], [180, 180]),
    d("terminal", "Terminal", "Texto sobre fondo negro", [320, 200], [220, 140]),
  ] },
  { kind: "luna_habitos", nombre: "Hábitos", que: "Marca lo que haces cada día", grupo: "Día a día", disenos: [
    d("", "Semana", "Tus hábitos y la semana", [460, 450], [380, 360]),
  ] },
  { kind: "luna_chat", nombre: "Chat con Luna", que: "Pídele cosas desde el escritorio", grupo: "Día a día", disenos: [
    d("", "Chat", "La conversación y dónde escribir", [460, 450], [380, 360]),
  ] },
  { kind: "luna_escritorios", nombre: "Cambiador de escritorios", que: "Pasa de un escritorio a otro con un clic", grupo: "Día a día", letra: true, disenos: [
    d("", "Tarjetas", "Un botón por escritorio", [368, 72], [120, 48]),
  ] },
  { kind: "luna_apps", nombre: "Tus programas", que: "Abre tus programas con un clic", grupo: "Día a día", disenos: [
    d("", "Cuadrícula", "Los iconos en una tarjeta", [460, 540], [380, 400]),
  ] },
];

export const mueble = (kind: string) => MUEBLES.find((m) => m.kind === kind);
/** Piezas que sirven para lo mismo: al elegir diseño salen los de todas. */
const FAMILIAS = [["luna_reloj", "clock"], ["luna_sistema", "system"]];
export const disenosPara = (kind: string): { kind: string; x: Diseno }[] =>
  (FAMILIAS.find((f) => f.includes(kind)) ?? [kind]).flatMap((k) => (mueble(k)?.disenos ?? []).map((x) => ({ kind: k, x })));
/** El diseño de una pieza; uno que no está en el catálogo se conserva tal cual. */
export const diseno = (w: DeskWidget): Diseno => {
  const lista = mueble(w.kind)?.disenos ?? [];
  return lista.find((x) => x.id === w.style) ?? ((w.style === "" && lista[0]) || null)
    ?? d(w.style, w.style || "Actual", "", [w.width, w.height], [w.width, w.height]);
};

/** Lo que cada pieza puede mostrar u ocultar (WIDGET_PARTS de moon-config) y si sale de fábrica. */
export const PARTES: Record<string, [string, string, boolean][]> = {
  clock: [["date", "Fecha", true], ["weather", "Clima", false], ["seconds", "Segundos", false]],
  luna_reloj: [["date", "Fecha", true], ["weather", "Clima", true], ["seconds", "Segundos", false]],
  system: [["cpu", "Procesador", true], ["memory", "Memoria", true], ["disk", "Disco", true]],
  luna_sistema: [["cpu", "Procesador", true], ["gpu", "Tarjeta de video", true], ["ram", "Memoria", true], ["vram", "Memoria de video", true], ["discos", "Discos", true], ["ventiladores", "Ventiladores", true]],
  luna_control: [["volumen", "Volumen", true], ["brillo", "Brillo", true], ["iconos", "Iconos de programas", true]],
  music: [["cover", "Portada", true], ["title", "Título", true], ["artist", "Artista", true], ["progress", "Avance", true], ["time", "Tiempo", true], ["controls", "Botones", true]],
  lyrics: [["title", "Título", true]],
};
/** Lo que tiene cada pieza para ella sola (`Widget::options` en moon-config). "" = lo general. `solo`: en qué diseños aplica. */
type Suya = { id: string; nombre: string; opciones: [string, string][]; solo?: string[] };
const CON_HORA = ["", "digital", "neon", "gradient", "outline"];
const RELOJ: Suya[] = [
  { id: "hora", nombre: "Horas", opciones: [["", "Como Moon"], ["12", "12 horas"], ["24", "24 horas"]], solo: [...CON_HORA, "stacked", "flip", "rings", "dots", "orbit", "lcd"] },
  { id: "ampm", nombre: "AM y PM (con 12 horas)", opciones: [["", "Sin letras"], ["si", "Con AM y PM"]], solo: CON_HORA },
  { id: "ceros", nombre: "Cero antes de la hora", opciones: [["", "Como el diseño"], ["si", "09:41"], ["no", "9:41"]], solo: CON_HORA },
  { id: "fecha", nombre: "Cómo se escribe la fecha", opciones: [["", "Como el diseño"], ["larga", "Lunes, 21 diciembre"], ["completa", "Con el año"], ["corta", "Lun 21 dic"], ["numeros", "21/12/2026"], ["dia", "Solo el día"]] },
  { id: "grados", nombre: "Clima en", opciones: [["", "Como Moon"], ["c", "Celsius"], ["f", "Fahrenheit"]] },
];
/** En el escritorio Música: con qué diseño se ve la pieza (luna_vitrina.rs, `escondida`). */
export const EN_MUSICA: Suya = { id: "musica", nombre: "Se ve en", opciones: [["", "Todos los diseños"], ["vitrina", "Vitrina"], ["sona", "Sona"], ["disco", "Disco"]] };
export const OPCIONES: Record<string, Suya[]> = {
  clock: RELOJ, luna_reloj: RELOJ,
  calendar: [{ id: "semana", nombre: "La semana empieza en", opciones: [["", "Como Windows"], ["lunes", "Lunes"], ["domingo", "Domingo"]] }],
};
/** A estas se les puede cambiar el tamaño de lo de adentro. */
export const ESCALA = new Set(["luna_lista", "clock", "luna_reloj", "calendar", "system", "lyrics", "visualizer"]);
export const muestra = (w: DeskWidget) => (w.parts.length ? w.parts : (PARTES[w.kind] ?? []).filter((x) => x[2]).map((x) => x[0]));

const GRUESA = "Bahnschrift, 'Segoe UI', sans-serif";
type T = { x: number; y: number; t: number; c: string; f?: string; w?: number; a?: "start" | "middle" | "end"; o?: number; children: ReactNode; filter?: string };
const Texto = ({ x, y, t, c, f = GRUESA, w = 600, a = "start", o = 1, children, filter }: T) =>
  <text x={x} y={y} fontSize={t} fill={c} fontFamily={f} fontWeight={w} textAnchor={a} opacity={o} style={filter ? { filter } : undefined}>{children}</text>;
/** Alturas fijas que parecen sonido: el plano no se mueve solo. */
const onda = (i: number) => 0.25 + 0.75 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.63));
const arco = (cx: number, cy: number, r: number, parte: number) => {
  const a = Math.min(parte, 0.999) * 2 * Math.PI;
  return `M ${cx} ${cy - r} A ${r} ${r} 0 ${parte > 0.5 ? 1 : 0} 1 ${cx + r * Math.sin(a)} ${cy - r * Math.cos(a)}`;
};

function Dibujo({ w, p, W, H }: { w: DeskWidget; p: Palette; W: number; H: number }) {
  const c = p[w.color] ?? p.primary ?? "#c9a6ff";
  const on = p.onSurface ?? "#eee", gris = p.onSurfaceVariant ?? "#bbb", alto = p.surfaceContainerHighest ?? "#3a3540";
  const fondo = p.surface ?? "#16131c", c2 = p.tertiary ?? c;
  const f = w.font || GRUESA, m = Math.min(W, H);
  const ahora = new Date(), hh = String(ahora.getHours() % 12 || 12), mm = String(ahora.getMinutes()).padStart(2, "0");
  const fecha = ahora.toLocaleDateString("es-MX", { weekday: "long", day: "numeric", month: "long" });
  const cabe = (texto: string, max = 0.62) => Math.min(H * max, (W * 0.88) / (texto.length * 0.56));
  const hora = `${hh}:${mm}`, brillo = `drop-shadow(0 0 ${m * 0.05}px ${c})`;
  const portada = (x: number, y: number, l: number, r = 14) => <g>
    <rect x={x} y={y} width={l} height={l} rx={r} fill={c} /><circle cx={x + l * 0.68} cy={y + l * 0.34} r={l * 0.2} fill={fondo} opacity={0.45} />
    <path d={`M ${x} ${y + l * 0.8} Q ${x + l * 0.35} ${y + l * 0.45} ${x + l * 0.65} ${y + l * 0.75} T ${x + l} ${y + l * 0.7} V ${y + l - r} Q ${x + l} ${y + l} ${x + l - r} ${y + l} H ${x + r} Q ${x} ${y + l} ${x} ${y + l - r} Z`} fill={c2} opacity={0.8} />
  </g>;
  const disco = (cx: number, cy: number, r: number) => <g>
    <circle cx={cx} cy={cy} r={r} fill="#0c0a10" />{[0.86, 0.72, 0.58].map((k) => <circle key={k} cx={cx} cy={cy} r={r * k} fill="none" stroke="#fff" strokeOpacity={0.14} strokeWidth={1.5} />)}
    <circle cx={cx} cy={cy} r={r * 0.42} fill={c} /><circle cx={cx} cy={cy} r={r * 0.07} fill="#0c0a10" />
  </g>;
  const botones = (cx: number, y: number, t: number, col = on) => <g fill={col}>
    <path d={`M ${cx - t * 1.6} ${y} l ${-t * 0.8} ${t * 0.5} l ${t * 0.8} ${t * 0.5} Z`} /><circle cx={cx} cy={y + t * 0.5} r={t * 0.85} fill={c} />
    <path d={`M ${cx - t * 0.28} ${y + t * 0.1} h ${t * 0.2} v ${t * 0.8} h ${-t * 0.2} Z M ${cx + t * 0.1} ${y + t * 0.1} h ${t * 0.2} v ${t * 0.8} h ${-t * 0.2} Z`} fill={fondo} />
    <path d={`M ${cx + t * 1.6} ${y} l ${t * 0.8} ${t * 0.5} l ${-t * 0.8} ${t * 0.5} Z`} />
  </g>;
  const avance = (x: number, y: number, l: number) => <g><rect x={x} y={y} width={l} height={6} rx={3} fill={alto} /><rect x={x} y={y} width={l * 0.42} height={6} rx={3} fill={c} /></g>;
  const cancion = (x: number, y: number, t: number, a: "start" | "middle" = "start") => <>
    <Texto x={x} y={y} t={t} c={on} a={a}>Tu canción</Texto><Texto x={x} y={y + t * 1.05} t={t * 0.72} c={gris} w={400} a={a}>Artista</Texto></>;

  switch (`${w.kind}/${w.style}`) {
    case "clock/analog": case "clock/orbit": {
      const r = m * 0.42, x = W / 2, y = H / 2, orbita = w.style === "orbit";
      const punta = (a: number, l: number): [number, number] => [x + Math.sin(a) * r * l, y - Math.cos(a) * r * l];
      const ah = ((ahora.getHours() % 12) + ahora.getMinutes() / 60) * Math.PI / 6, am = ahora.getMinutes() * Math.PI / 30;
      if (orbita) return <g fill="none" stroke={gris} strokeOpacity={0.4} strokeWidth={2}>
        <circle cx={x} cy={y} r={r * 0.6} /><circle cx={x} cy={y} r={r} /><circle cx={x} cy={y} r={r * 0.24} fill={c} stroke="none" />
        <circle cx={punta(ah, 0.6)[0]} cy={punta(ah, 0.6)[1]} r={r * 0.13} fill={on} stroke="none" /><circle cx={punta(am, 1)[0]} cy={punta(am, 1)[1]} r={r * 0.09} fill={c2} stroke="none" /></g>;
      return <g strokeLinecap="round"><circle cx={x} cy={y} r={r} fill="none" stroke={gris} strokeOpacity={0.5} strokeWidth={3} />
        {Array.from({ length: 12 }, (_, i) => { const [a, b] = punta(i * Math.PI / 6, 0.88); return <circle key={i} cx={a} cy={b} r={i % 3 ? 2.5 : 5} fill={on} />; })}
        <line x1={x} y1={y} x2={punta(ah, 0.5)[0]} y2={punta(ah, 0.5)[1]} stroke={on} strokeWidth={9} /><line x1={x} y1={y} x2={punta(am, 0.76)[0]} y2={punta(am, 0.76)[1]} stroke={c} strokeWidth={6} /></g>;
    }
    case "clock/stacked": { const t = Math.min(H * 0.42, W * 0.72); return <><Texto x={W / 2} y={H * 0.44} t={t} c={c} f={f} a="middle" w={700}>{hh.padStart(2, "0")}</Texto><Texto x={W / 2} y={H * 0.82} t={t} c={on} f={f} a="middle" w={700}>{mm}</Texto><Texto x={W / 2} y={H * 0.94} t={H * 0.055} c={gris} w={400} a="middle">{fecha}</Texto></>; }
    case "clock/flip": { const a = W * 0.2, g = W * 0.02; return <>{[...hh.padStart(2, "0"), ...mm].map((n, i) => { const x = W * 0.06 + i * (a + g) + (i > 1 ? W * 0.04 : 0); return <g key={i}><rect x={x} y={H * 0.16} width={a} height={H * 0.68} rx={12} fill={alto} /><Texto x={x + a / 2} y={H * 0.68} t={H * 0.5} c={c} f={f} a="middle" w={700}>{n}</Texto><rect x={x} y={H * 0.495} width={a} height={3} fill={fondo} /></g>; })}</>; }
    case "clock/words": return <>{["SON LAS", "DOCE", "Y MEDIA", "DE LA TARDE"].map((l, i) => <Texto key={l} x={W * 0.09} y={H * (0.26 + i * 0.2)} t={Math.min(H * 0.17, W * 0.13)} c={i === 1 || i === 2 ? c : gris} o={i === 1 || i === 2 ? 1 : 0.6} f={f} w={700}>{l}</Texto>)}</>;
    case "clock/rings": { const r = H * 0.34; return <g fill="none" strokeWidth={H * 0.06} strokeLinecap="round">{[[1, 0.55, c], [0.74, 0.35, c2], [0.48, 0.75, on]].map(([k, q, col], i) => <g key={i}><circle cx={H * 0.5} cy={H / 2} r={r * (k as number)} stroke={alto} /><path d={arco(H * 0.5, H / 2, r * (k as number), q as number)} stroke={col as string} /></g>)}<g stroke="none"><Texto x={H * 0.98} y={H * 0.56} t={Math.min(H * 0.3, (W - H) * 0.42)} c={on} f={f}>{hora}</Texto></g></g>; }
    case "clock/dots": return <g fill={c}>{Array.from({ length: 15 * 7 }, (_, i) => { const x = i % 15, y = Math.floor(i / 15), si = onda(x * 3 + y * 5) > 0.55 && x !== 7; return <circle key={i} cx={W * 0.1 + x * W * 0.057} cy={H * 0.2 + y * H * 0.1} r={Math.min(W, H * 2.2) * 0.017} opacity={si || (x === 7 && (y === 2 || y === 4)) ? 1 : 0.14} />; })}</g>;
    case "clock/lcd": return <><rect x={W * 0.05} y={H * 0.1} width={W * 0.9} height={H * 0.8} rx={14} fill={c} opacity={0.2} /><Texto x={W / 2} y={H * 0.66} t={cabe(hora, 0.55)} c={c} f="Consolas, monospace" a="middle" w={700}>{hora}</Texto></>;
    case "clock/luna_vitrina": return <><Texto x={W / 2} y={H * 0.09} t={H * 0.07} c={c} a="middle">{fecha}</Texto>
      <text transform={`translate(${W / 2} ${H * 0.93}) scale(0.42 1.5)`} fontSize={H * 0.72} fontFamily={f} fontWeight={300} textAnchor="middle" fill={c}>{hora}</text></>;
    case "clock/outline": return <text x={W / 2} y={H * 0.66} fontSize={cabe(hora, 0.6)} fontFamily={f} fontWeight={700} textAnchor="middle" fill="none" stroke={c} strokeWidth={3}>{hora}</text>;
    case "clock/gradient": return <><defs><linearGradient id={`g${w.color}`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={c} /><stop offset="1" stopColor={c2 === c ? on : c2} /></linearGradient></defs><Texto x={W / 2} y={H * 0.66} t={cabe(hora, 0.6)} c={`url(#g${w.color})`} f={f} a="middle" w={700}>{hora}</Texto></>;
    case "clock/neon": return <Texto x={W / 2} y={H * 0.66} t={cabe(hora, 0.55)} c={on} f={f} a="middle" filter={brillo}>{hora}</Texto>;
    case "music/vinyl": return <>{disco(H * 1.02, H / 2, H * 0.4)}{portada(H * 0.1, H * 0.1, H * 0.8)}{cancion(H * 1.52, H * 0.36, Math.min(H * 0.14, W * 0.06))}{botones(H * 1.52 + (W - H * 1.6) / 2, H * 0.68, H * 0.12)}</>;
    case "music/record": return <>{disco(H * 0.52, H / 2, H * 0.42)}<path d={`M ${H * 1.02} ${H * 0.1} L ${H * 0.98} ${H * 0.45} L ${H * 0.76} ${H * 0.62}`} fill="none" stroke={gris} strokeWidth={7} strokeLinecap="round" />{cancion(H * 1.2, H * 0.36, Math.min(H * 0.14, W * 0.06))}{botones(H * 1.2 + (W - H * 1.3) / 2, H * 0.68, H * 0.12)}</>;
    case "music/poster": case "music/front": { const lleno = w.style === "poster", l = W - (lleno ? 0 : W * 0.14), y = lleno ? 0 : W * 0.07; return <>{lleno && <rect width={W} height={H} rx={24} fill={c2} opacity={0.55} />}{portada((W - l) / 2, y, l, 24)}{cancion(W / 2, y + l + W * 0.13, W * 0.09, "middle")}{botones(W / 2, H - W * 0.17, W * 0.08)}</>; }
    case "music/drip": return <><path d={`M 0 24 Q 0 0 24 0 H ${W - 24} Q ${W} 0 ${W} 24 V ${H * 0.62} q ${-W * 0.06} ${H * 0.16} ${-W * 0.12} 0 q ${-W * 0.05} ${-H * 0.06} ${-W * 0.12} 0 q ${-W * 0.07} ${H * 0.34} ${-W * 0.16} 0 q ${-W * 0.08} ${-H * 0.07} ${-W * 0.16} 0 q ${-W * 0.08} ${H * 0.2} ${-W * 0.16} 0 q ${-W * 0.06} ${-H * 0.05} ${-W * 0.12} 0 q ${-W * 0.09} ${H * 0.28} ${-W * 0.16} 0 Z`} fill={c} opacity={0.75} />{portada(W * 0.14, W * 0.12, W * 0.72)}{cancion(W / 2, W * 0.98, W * 0.08, "middle")}</>;
    case "music/pill": return <>{portada(H * 0.14, H * 0.14, H * 0.72, H * 0.36)}{cancion(H * 1.05, H * 0.46, H * 0.24)}{botones(W - H * 0.95, H * 0.36, H * 0.28)}</>;
    case "music/wave": case "music/spectrum": return <>{portada(H * 0.1, H * 0.1, H * 0.44)}{cancion(H * 0.64, H * 0.3, H * 0.15)}{w.style === "wave"
      ? <path d={`M ${W * 0.05} ${H * 0.74} ${Array.from({ length: 12 }, (_, i) => `q ${W * 0.0188} ${i % 2 ? H * 0.16 : -H * 0.16} ${W * 0.0375} 0`).join(" ")} H ${W * 0.95}`} fill="none" stroke={c} strokeWidth={6} strokeLinecap="round" />
      : <g fill={c}>{Array.from({ length: 28 }, (_, i) => <rect key={i} x={W * 0.05 + i * W * 0.0325} y={H * 0.92 - onda(i) * H * 0.32} width={W * 0.02} height={onda(i) * H * 0.32} rx={3} />)}</g>}{botones(W - H * 0.45, H * 0.24, H * 0.13)}</>;
    case "music/luna_disco": return <g><g fill={c} opacity={0.8}>{Array.from({ length: 48 }, (_, i) => <rect key={i} x={W / 2 - 4} y={H / 2 - m * (0.36 + onda(i) * 0.13)} width={8} height={m * onda(i) * 0.13} rx={4} transform={`rotate(${i * 7.5} ${W / 2} ${H / 2})`} />)}</g>{disco(W / 2, H / 2, m * 0.34)}</g>;
    case "music/": case "music/crystal": return <>{portada(H * 0.12, H * 0.12, H * 0.76)}{cancion(H, H * 0.32, Math.min(H * 0.15, W * 0.07))}{avance(H, H * 0.55, W - H * 1.14)}{botones(H + (W - H * 1.14) / 2, H * 0.69, H * 0.13)}</>;
    case "calendar/month": case "calendar/": { const n = new Date(ahora.getFullYear(), ahora.getMonth() + 1, 0).getDate(), ini = (new Date(ahora.getFullYear(), ahora.getMonth(), 1).getDay() + 6) % 7, q = W * 0.125; return <><Texto x={W * 0.08} y={H * 0.13} t={W * 0.075} c={c}>{ahora.toLocaleDateString("es-MX", { month: "long", year: "numeric" })}</Texto>{Array.from({ length: n }, (_, i) => { const k = i + ini, x = W * 0.125 + (k % 7) * q, y = H * 0.27 + Math.floor(k / 7) * H * 0.125, hoy = i + 1 === ahora.getDate(); return <g key={i}>{hoy && <circle cx={x} cy={y - W * 0.018} r={W * 0.055} fill={c} />}<Texto x={x} y={y} t={W * 0.05} c={hoy ? fondo : on} w={500} a="middle">{i + 1}</Texto></g>; })}</>; }
    case "notes/sticky": return <><rect width={W} height={H} rx={6} fill={c} /><path d={`M ${W} ${H * 0.8} L ${W * 0.8} ${H} H ${W} Z`} fill={fondo} opacity={0.35} />{["Comprar pan", "Llamar a mamá", "¡No olvidar!"].map((l, i) => <Texto key={l} x={W * 0.1} y={H * (0.24 + i * 0.2)} t={W * 0.1} c={fondo} f={w.font || "Segoe Print, cursive"}>{l}</Texto>)}</>;
    case "notes/terminal": return <><rect width={W} height={H} rx={14} fill="#0a0a0d" />{["> nota de hoy", "> probar Moon", "> _"].map((l, i) => <Texto key={l} x={W * 0.07} y={H * (0.26 + i * 0.22)} t={W * 0.065} c={c} f="Consolas, monospace" w={400}>{l}</Texto>)}</>;
    case "notes/list": return <>{["Tarea", "Ejercicio", "Editar video"].map((l, i) => <g key={l}><rect x={W * 0.09} y={H * (0.16 + i * 0.26)} width={W * 0.09} height={W * 0.09} rx={6} fill={i ? "none" : c} stroke={c} strokeWidth={3} /><Texto x={W * 0.25} y={H * (0.16 + i * 0.26) + W * 0.075} t={W * 0.085} c={i ? on : gris} f={f} w={500}>{l}</Texto></g>)}</>;
    case "notes/paper": case "notes/": return <>{[0, 1, 2, 3, 4].map((i) => <line key={i} x1={W * 0.08} x2={W * 0.92} y1={H * (0.26 + i * 0.16)} y2={H * (0.26 + i * 0.16)} stroke={gris} strokeOpacity={0.35} strokeWidth={2} />)}<Texto x={W * 0.08} y={H * 0.23} t={W * 0.085} c={c} f={f}>Mis notas</Texto><Texto x={W * 0.08} y={H * 0.39} t={W * 0.07} c={on} f={f} w={400}>Escribe aquí…</Texto></>;
    case "luna_control/": case "luna_control/luna_lateral": case "luna_control/luna_cajon": return <>{[0.72, 0.45].map((q, i) => <g key={i}><rect x={W * (0.16 + i * 0.4)} y={H * 0.08} width={W * 0.28} height={H * 0.55} rx={W * 0.12} fill={alto} /><rect x={W * (0.16 + i * 0.4)} y={H * (0.08 + 0.55 * (1 - q))} width={W * 0.28} height={H * 0.55 * q} rx={W * 0.12} fill={i ? c2 : c} /></g>)}{[0, 1, 2].map((i) => <circle key={i} cx={W * (0.22 + i * 0.28)} cy={H * 0.8} r={W * 0.1} fill={i ? alto : c} />)}</>;
    case "luna_escritorios/": return <>{["Juegos", "Música"].map((l, i) => <g key={l}><rect x={W * (0.03 + i * 0.48)} y={H * 0.12} width={W * 0.46} height={H * 0.76} rx={H * 0.24} fill={i ? alto : c} fillOpacity={i ? 1 : 0.35} /><Texto x={W * (0.26 + i * 0.48)} y={H * 0.6} t={H * 0.28} c={i ? on : c} a="middle">{l}</Texto></g>)}</>;
    case "luna_lista/": case "luna_lista/sona": case "luna_lista/nombres": return <>{["Tu canción", "La que sigue", "Otra más", "Y otra", "La de siempre"].map((l, i) => { const h = H / 5.4, foto = w.style !== "nombres", x = foto ? h * 0.95 : W * 0.06;
      return <g key={l} opacity={i ? 0.95 - i * 0.12 : 1}>{!i && <rect x={2} y={H * 0.03} width={W - 4} height={h * 0.92} rx={12} fill={c} opacity={0.28} />}{foto && <rect x={W * 0.03} y={H * 0.03 + i * h + h * 0.1} width={h * 0.72} height={h * 0.72} rx={6} fill={i ? alto : c} />}
        <Texto x={x} y={H * 0.03 + i * h + h * 0.45} t={h * 0.24} c={i ? on : c}>{l}</Texto><Texto x={x} y={H * 0.03 + i * h + h * 0.74} t={h * 0.19} c={gris} w={400}>Artista</Texto></g>; })}</>;
    case "luna_lista/abanico": return <>{[-2, 2, -1, 1, 0].map((k) => { const l = H * (0.8 - Math.abs(k) * 0.13); return <g key={k} opacity={1 - Math.abs(k) * 0.25}>{portada(W / 2 + k * W * 0.18 - l / 2, H / 2 - l / 2, l)}</g>; })}</>;
    case "luna_apps/": return <>{Array.from({ length: 20 }, (_, i) => <rect key={i} x={W * (0.09 + (i % 4) * 0.22)} y={H * (0.08 + Math.floor(i / 4) * 0.175)} width={W * 0.15} height={W * 0.15} rx={18} fill={[c, alto, c2, p.secondary ?? gris][(i * 7) % 4]} opacity={0.85} />)}</>;
    case "luna_habitos/": return <><Texto x={W * 0.07} y={H * 0.13} t={W * 0.065} c={on}>Hábitos</Texto>{["Agua", "Ejercicio", "Leer", "Dormir"].map((l, i) => <g key={l}><Texto x={W * 0.07} y={H * (0.31 + i * 0.18)} t={W * 0.05} c={gris} w={500}>{l}</Texto>{[0, 1, 2, 3, 4, 5, 6].map((k) => <circle key={k} cx={W * (0.4 + k * 0.085)} cy={H * (0.295 + i * 0.18)} r={W * 0.03} fill={onda(i * 7 + k) > 0.5 ? c : alto} />)}</g>)}</>;
    case "luna_chat/": return <><Texto x={W * 0.07} y={H * 0.13} t={W * 0.065} c={on}>Luna</Texto><rect x={W * 0.32} y={H * 0.2} width={W * 0.61} height={H * 0.13} rx={20} fill={c} /><Texto x={W * 0.37} y={H * 0.285} t={W * 0.045} c={fondo} w={500}>¿Cómo está mi PC?</Texto><rect x={W * 0.07} y={H * 0.39} width={W * 0.68} height={H * 0.24} rx={20} fill={alto} /><Texto x={W * 0.12} y={H * 0.49} t={W * 0.045} c={on} w={400}>Todo bien. Aquí te</Texto><Texto x={W * 0.12} y={H * 0.56} t={W * 0.045} c={on} w={400}>aviso si algo falla.</Texto><rect x={W * 0.07} y={H * 0.83} width={W * 0.86} height={H * 0.11} rx={H * 0.055} fill="none" stroke={gris} strokeWidth={2} /></>;
  }
  if (w.kind === "clock" || w.kind === "luna_reloj") return <><Texto x={W / 2} y={H * 0.62} t={cabe(hora, w.kind === "clock" ? 0.55 : 0.72)} c={w.kind === "clock" ? c : on} f={f} a="middle" w={700}>{hora}</Texto><Texto x={W / 2} y={H * 0.86} t={Math.min(H * 0.12, W * 0.055)} c={gris} w={400} a="middle">{fecha}</Texto></>;
  if (w.kind === "system" || w.kind === "luna_sistema") {
    const datos: [string, number][] = [["CPU", 0.34], ["GPU", 0.58], ["RAM", 0.71]];
    if (w.style === "rings") return <>{datos.map(([n, q], i) => { const x = W * (0.19 + i * 0.31), r = Math.min(H * 0.32, W * 0.12); return <g key={n}><g fill="none" strokeWidth={r * 0.2} strokeLinecap="round"><circle cx={x} cy={H * 0.44} r={r} stroke={alto} /><path d={arco(x, H * 0.44, r, q)} stroke={i === 1 ? c2 : c} /></g><Texto x={x} y={H * 0.44 + r * 0.17} t={r * 0.5} c={on} a="middle">{Math.round(q * 100)}</Texto><Texto x={x} y={H * 0.93} t={r * 0.42} c={gris} w={500} a="middle">{n}</Texto></g>; })}</>;
    const filas: [string, number][] = w.kind === "luna_sistema" ? [...datos, ["VRAM", 0.44], ["Disco", 0.62]] : datos, paso = 0.82 / filas.length;
    return <>{filas.map(([n, q], i) => { const y = H * (0.2 + i * paso), t = Math.min(W * 0.065, H * paso * 0.4); return <g key={n}><Texto x={W * 0.08} y={y} t={t} c={on} w={500}>{n}</Texto><Texto x={W * 0.92} y={y} t={t} c={gris} a="end" w={500}>{Math.round(q * 100)} %</Texto><rect x={W * 0.08} y={y + t * 0.5} width={W * 0.84} height={t * 0.4} rx={t * 0.2} fill={alto} /><rect x={W * 0.08} y={y + t * 0.5} width={W * 0.84 * q} height={t * 0.4} rx={t * 0.2} fill={i % 2 ? c2 : c} /></g>; })}</>;
  }
  if (w.kind === "lyrics") {
    const t = Math.min(H * 0.34, W * 0.085), y = H * 0.6, x = W / 2;
    if (["beautiful", "lines", "luna_genero", ""].includes(w.style)) return <>{["La línea que pasó", "La que suena ahora", "Y la que sigue"].map((l, i) => <Texto key={l} x={w.style === "beautiful" || !w.style ? W * 0.06 : x} y={H * (0.28 + i * 0.27)} t={Math.min(H * 0.17, W * 0.075) * (i === 1 ? 1.25 : 0.9)} c={i === 1 ? c : on} o={i === 1 ? 1 : 0.4} f={f} a={w.style === "beautiful" || !w.style ? "start" : "middle"} w={700}>{l}</Texto>)}</>;
    if (w.style === "karaoke") return <text x={x} y={y} fontSize={t} fontFamily={f} fontWeight={700} textAnchor="middle"><tspan fill={c}>La letra se </tspan><tspan fill={on} opacity={0.45}>va pintando</tspan></text>;
    if (w.style === "wave" || w.style === "pop") return <g>{[..."Canta conmigo"].map((l, i) => <Texto key={i} x={W * 0.16 + i * W * 0.056} y={y + (w.style === "wave" ? Math.sin(i * 0.9) * H * 0.13 : i > 5 && i < 9 ? -H * 0.1 : 0)} t={t * (w.style === "pop" && i > 5 && i < 9 ? 1.25 : 1)} c={w.style === "pop" && i > 5 && i < 9 ? c2 : c} f={f} a="middle" w={700}>{l}</Texto>)}</g>;
    return <Texto x={x} y={y} t={t} c={w.style === "neon" ? on : c} f={w.style === "typewriter" ? "Consolas, monospace" : f} a="middle" filter={w.style === "neon" ? brillo : undefined}>{w.style === "typewriter" ? "Letra por let▌" : "Letra de neón"}</Texto>;
  }
  if (w.kind === "visualizer") {
    const x = W / 2, y = H / 2;
    if (w.style === "circle") return <g fill={c}>{Array.from({ length: 36 }, (_, i) => <rect key={i} x={x - 3} y={y - m * (0.26 + onda(i) * 0.2)} width={6} height={m * onda(i) * 0.2} rx={3} transform={`rotate(${i * 10} ${x} ${y})`} />)}</g>;
    if (w.style === "pulse") return <g fill="none" stroke={c} strokeWidth={5}>{[0.15, 0.27, 0.4].map((k, i) => <circle key={k} cx={x} cy={y} r={m * k} opacity={1 - i * 0.3} />)}</g>;
    if (w.style === "fluid" || w.style === "liquido") return <g><ellipse cx={W * 0.32} cy={H * 0.5} rx={W * 0.26} ry={H * 0.32} fill={c} opacity={0.6} /><ellipse cx={W * 0.6} cy={H * 0.42} rx={W * 0.24} ry={H * 0.28} fill={c2} opacity={0.55} /><ellipse cx={W * 0.54} cy={H * 0.66} rx={W * 0.32} ry={H * 0.2} fill={p.secondary ?? c} opacity={0.45} /></g>;
    if (w.style === "wave") return <path d={`M ${W * 0.04} ${y} ${Array.from({ length: 10 }, (_, i) => `q ${W * 0.023} ${(i % 2 ? 1 : -1) * H * 0.7 * onda(i)} ${W * 0.092} 0`).join(" ")}`} fill="none" stroke={c} strokeWidth={6} strokeLinecap="round" />;
    const n = w.style === "minimal" ? 9 : 26;
    return <g fill={c}>{Array.from({ length: n }, (_, i) => <rect key={i} x={W * 0.05 + (i * W * 0.9) / n} y={H * 0.92 - onda(i) * H * 0.78} width={(W * 0.9) / n * (w.style === "minimal" ? 0.3 : 0.62)} height={onda(i) * H * 0.78} rx={4} />)}</g>;
  }
  return <Texto x={W / 2} y={H / 2} t={Math.min(W * 0.09, H * 0.3)} c={on} a="middle">{w.kind}</Texto>;
}

/** Una pieza en su tamaño real: se mete en un <svg> con las medidas de la pantalla (plano) o de la pieza (catálogo). */
export function Pieza({ w, palette }: { w: DeskWidget; palette: Palette }) {
  const pastilla = w.style === "pill" ? w.height / 2 : 24;
  // La inclinación real es en 3D; aquí basta para ver hacia dónde va.
  return <g transform={w.tilt || w.tiltY ? `skewX(${(w.tiltY ?? 0) / 4}) skewY(${-w.tilt / 4})` : undefined}>
    {w.background !== "none" && <rect width={w.width} height={w.height} rx={pastilla} fill={palette.surfaceContainer ?? "#211d29"}
      fillOpacity={w.background === "solid" ? 1 : 0.62} stroke={palette.outlineVariant ?? "#555"} strokeOpacity={0.5} strokeWidth={2} />}
    <Dibujo w={w} p={palette} W={w.width} H={w.height} />
  </g>;
}
