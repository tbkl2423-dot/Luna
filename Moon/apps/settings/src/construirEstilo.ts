// Moon · Construir (2026-12-30, usuario: "Moon me debe generar varios estilos de widgets para poderlos combinar", "no debe haber límite
// de tamaño"): cuentas de los estilos y los tamaños, sin nada de pantalla para poder probarlas.
import type { DeskWidget } from "./config";

/** Un estilo que Moon pensó para una pieza: solo su aspecto. */
export type Estilo = { nombre: string; texto: string; style?: string; font: string; color: string; background: string; options: Record<string, string> };
type Forma = { medida: [number, number]; minimo: [number, number] };
/** Lo que un estilo cambia de las opciones; lo demás (dónde se guarda, qué muestra) es de la persona. */
const DE_ESTILO = ["acabado", "esquinas", "motivo_titulo", "motivo_barra", "motivo_marca", "motivo_emblema"];

/** El tamaño al cambiar de forma: el que tenía, sin apretar la nueva más de lo que la persona ya había apretado la de antes. */
export function medidaAl(w: { width: number; height: number }, de: Forma, a: Forma) {
  const k = Math.min(1, w.width / de.minimo[0], w.height / de.minimo[1]);
  return { width: Math.max(w.width, a.minimo[0] * k), height: Math.max(w.height, a.minimo[1] * k) };
}
/** La pieza con ese estilo puesto. */
export function conEstilo(w: DeskWidget, e: Estilo, forma: (id: string) => Forma | undefined): DeskWidget {
  const suyas = Object.fromEntries(Object.entries(w.options ?? {}).filter(([k]) => !DE_ESTILO.includes(k)));
  const de = forma(w.style), a = e.style !== undefined && e.style !== w.style ? forma(e.style) : undefined;
  return { ...w, style: e.style ?? w.style, font: e.font, color: e.color, background: e.background, options: { ...suyas, ...e.options }, ...(de && a ? medidaAl(w, de, a) : {}) };
}
export const puestoEstilo = (w: DeskWidget, e: Estilo) => (e.style === undefined || e.style === w.style) && e.font === w.font && e.color === w.color && e.background === w.background
  && DE_ESTILO.every((k) => (w.options?.[k] ?? "") === (e.options[k] ?? ""));
/** Hasta dónde llega el deslizador; escribiendo el número no hay tope. */
export const alcance = (valor: number, pantalla: number) => Math.max(pantalla * 2, Math.ceil(valor));
