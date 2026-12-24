// Moon · Construir: las cuentas de la obra, sin pantalla (escritorios, huecos y qué cambió). Se prueban en tests/construir.test.mjs.
import type { Config, DeskTheme, DeskWidget, Patch } from "./config";

type Datos = Record<string, unknown>;
const esGrupo = (v: unknown): v is Datos => v !== null && typeof v === "object" && !Array.isArray(v);
export const igual = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Lo que el shell lleva por su cuenta: deshacer no lo toca. */
const AJENO = new Set(["version", "launcher.settingsSeen", "desktop.layouts", "desktop.layoutKey", "desktop.iconCells", "desktop.iconCategories",
  "desktop.fences", "bar.pins", "bar.folders"]);

/** El parche que convierte `de` en `a`; vacío si ya son iguales. */
export function diferencia(de: Datos, a: Datos, antes = ""): Datos {
  const sale: Datos = {};
  for (const [k, v] of Object.entries(a)) {
    if (AJENO.has(antes + k) || igual(de[k], v)) continue;
    if (esGrupo(v) && esGrupo(de[k])) {
      const d = diferencia(de[k] as Datos, v, `${antes}${k}.`);
      if (Object.keys(d).length) sale[k] = d;
    } else sale[k] = v;
  }
  return sale;
}
export const parcheEntre = (de: Config, a: Config) => diferencia(de as unknown as Datos, a as unknown as Datos) as Patch<Config>;

// ------------------------------------------------------------ escritorios
type Escritorio = Config["desktop"];
/** Luna los busca por su nombre (al jugar, con música y en reposo): se cambian por dentro, pero no de nombre ni se borran. */
export const DE_LUNA = ["Juego", "Música", "Limpio"];

/** El escritorio que se está viendo: el elegido, salvo que lo de la pantalla sea exactamente otro. */
export function puesto(d: Escritorio): string | null {
  const temas = d.themes ?? [], w = d.widgets ?? [], elegido = temas.find((t) => t.name === d.current);
  if (elegido && igual(elegido.widgets, w)) return elegido.name;
  return temas.find((t) => igual(t.widgets, w))?.name ?? elegido?.name ?? null;
}
export function nombreLibre(temas: DeskTheme[], quiero: string): string {
  const base = quiero.trim() || "Escritorio";
  const hay = new Set(temas.map((t) => t.name.toLowerCase()));
  if (!hay.has(base.toLowerCase())) return base;
  for (let n = 2; ; n++) if (!hay.has(`${base} ${n}`.toLowerCase())) return `${base} ${n}`;
}
const foto = (d: Escritorio, name: string): DeskTheme => ({ name, widgets: d.widgets ?? [], arrange: d.arrange ?? "free", hoverEffect: d.hoverEffect ?? "lift" });

/** Lo que se ve queda guardado en su escritorio (o en uno nuevo, si no era de ninguno). */
export function guardado(d: Escritorio): { themes: DeskTheme[]; current: string } {
  const temas = d.themes ?? [], actual = puesto(d);
  if (actual) return { themes: temas.map((t) => (t.name === actual ? { ...t, ...foto(d, actual) } : t)), current: actual };
  const nombre = nombreLibre(temas, "Mi escritorio");
  return { themes: [...temas, foto(d, nombre)], current: nombre };
}
/** Cambia a otro escritorio sin perder lo que se le hizo a este. */
export function ir(d: Escritorio, nombre: string, en = guardado(d)): Patch<Escritorio> {
  const t = en.themes.find((x) => x.name === nombre);
  return t ? { themes: en.themes, current: nombre, widgets: t.widgets, arrange: t.arrange, hoverEffect: t.hoverEffect } : {};
}
export function nuevoEscritorio(d: Escritorio, quiero: string, widgets: DeskWidget[], datos: Partial<DeskTheme> = {}): Patch<Escritorio> {
  const g = guardado(d), name = nombreLibre(g.themes, quiero);
  return ir(d, name, { ...g, themes: [...g.themes, { ...foto(d, name), widgets, ...datos }] });
}
/** Cambia algo del escritorio que no son sus piezas (para qué es, qué pone Luna). */
export function conDatos(d: Escritorio, nombre: string, datos: (t: DeskTheme) => Partial<DeskTheme>): Patch<Escritorio> {
  const g = guardado(d);
  return { ...g, themes: g.themes.map((t) => (t.name === nombre ? { ...t, ...datos(t) } : t)) };
}
export function renombrar(d: Escritorio, de: string, a: string): Patch<Escritorio> {
  const g = guardado(d), limpio = a.trim();
  if (!limpio || limpio === de || DE_LUNA.includes(de)) return {};
  const nombre = nombreLibre(g.themes.filter((t) => t.name !== de), limpio);
  return { themes: g.themes.map((t) => (t.name === de ? { ...t, name: nombre } : t)), current: g.current === de ? nombre : g.current,
    switcher: (d.switcher ?? []).map((n) => (n === de ? nombre : n)) };
}
export function borrar(d: Escritorio, nombre: string): Patch<Escritorio> {
  const g = guardado(d), themes = g.themes.filter((t) => t.name !== nombre);
  if (!themes.length || DE_LUNA.includes(nombre)) return {};
  const base: Patch<Escritorio> = g.current === nombre ? ir(d, themes[0].name, { ...g, themes }) : { themes, current: g.current };
  return { ...base, switcher: (d.switcher ?? []).filter((n) => n !== nombre) };
}

// ------------------------------------------------------------ las piezas de Música
/** El reproductor de Música, que ocupa toda la pantalla. */
export const esMusica = (w: DeskWidget) => w.kind === "music" && w.style === "luna_disco";
/** El reloj, la lista y la letra que dibujaba el reproductor pasan a ser piezas, en el mismo lugar y con el mismo aspecto (las medidas
 *  son las de `lugares` en luna_vitrina.rs, para 1920 × 1080). `null` si ya lo eran o no es Música. */
export function soltarMusica(ws: DeskWidget[], W: number, H: number): DeskWidget[] | null {
  const suya = ws.find((w) => esMusica(w) && !w.screen);
  if (!suya || suya.options?.piezas === "sueltas") return null;
  const e = Math.min(W / 1920, H / 1080), en = { musica: "vitrina" };
  const caja = (x: number, y: number, ancho: number, alto: number) => ({ x: (W / 2 + (x - 960) * e) / W, y: y / 1080, width: Math.round(ancho * e), height: Math.round(alto * e) });
  const base: DeskWidget = { kind: "", style: "", color: "primary", background: "none", screen: 0, x: 0, y: 0, width: 0, height: 0, text: "", parts: [], font: "", tilt: 0, options: en };
  const letra = caja(610, 434, 700, 392), hay = ws.findIndex((w) => w.kind === "lyrics" && w.style === "luna_genero" && !w.screen);
  return [
    ...ws.map((w, i) => (w === suya ? { ...w, options: { ...w.options, piezas: "sueltas" } } : i === hay ? { ...w, ...letra, options: { ...w.options, ...en } } : w)),
    ...(hay < 0 ? [{ ...base, kind: "lyrics", style: "luna_genero", ...letra }] : []),
    { ...base, kind: "clock", style: "luna_vitrina", ...caja(560, 112, 800, 306) },
    { ...base, kind: "luna_lista", tilt: 26, ...caja(212, 292, 330, 600), options: e === 1 ? en : { ...en, contenido: String(Math.round(e * 100)) } },
  ];
}

// ------------------------------------------------------------ dónde cabe una pieza nueva
export type Caja = { x: number; y: number; w: number; h: number };
const choca = (a: Caja, b: Caja) => a.x < b.x + b.w + 8 && b.x < a.x + a.w + 8 && a.y < b.y + b.h + 8 && b.y < a.y + a.h + 8;
/** El hueco libre más cercano a la parte alta del centro (abajo está la tira). Si no hay, ese punto. */
export function hueco(ancho: number, alto: number, piezas: Caja[], W: number, H: number, margen = 24): { x: number; y: number } {
  const quiero = { x: (W - ancho) / 2, y: Math.max(margen, (H - alto) * 0.3) };
  if (!piezas.some((p) => choca({ ...quiero, w: ancho, h: alto }, p))) return quiero;
  let mejor: { x: number; y: number } | null = null, cerca = Infinity;
  for (let y = margen; y + alto <= H - margen; y += 20) for (let x = margen; x + ancho <= W - margen; x += 20) {
    const lejos = (x - quiero.x) ** 2 + (y - quiero.y) ** 2;
    if (lejos < cerca && !piezas.some((p) => choca({ x, y, w: ancho, h: alto }, p))) { mejor = { x, y }; cerca = lejos; }
  }
  return mejor ?? { x: Math.max(0, quiero.x), y: Math.max(0, quiero.y) };
}
