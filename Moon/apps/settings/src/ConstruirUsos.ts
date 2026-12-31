// Moon · Construir: para qué es cada escritorio y qué debe tener (2026-12-21, usuario: "debes poner para qué está pensado cada
// escritorio y qué configuración debe tener"). Los ajustes los pone Luna al entrar (luna/escritorio_uso.py: mismos nombres).
import type { DeskTheme } from "./config";

export type Pide = { nombre: string; sirve: string[] };
export type Uso = { id: string; nombre: string; para: string; piezas: Pide[]; pone: Record<string, string> };
const p = (nombre: string, ...sirve: string[]): Pide => ({ nombre, sirve });
export const USOS: Uso[] = [
  { id: "jugar", nombre: "Jugar y stream", para: "Ver de un vistazo cómo va tu PC y tener a la mano volumen, chat y hora mientras juegas o transmites.",
    piezas: [p("Temperaturas y uso", "luna_sistema", "system"), p("Hora", "luna_reloj", "clock"), p("Volumen y brillo", "luna_control"), p("Chat de Luna", "luna_chat")],
    pone: { luces: "diseno", ventiladores: "juego", rendimiento: "max" } },
  { id: "musica", nombre: "Escuchar música", para: "La canción al centro, con su letra y ondas que siguen el sonido.",
    piezas: [p("Ondas de sonido", "visualizer"), p("La canción", "music"), p("La letra", "lyrics"), p("Volumen", "luna_control")],
    pone: { luces: "vivo", ventiladores: "normal", rendimiento: "visual" } },
  { id: "diario", nombre: "Uso diario", para: "Tus programas, el día y tus hábitos, para lo que sea que vayas a hacer.",
    piezas: [p("Hora", "luna_reloj", "clock"), p("Calendario", "calendar"), p("Tus programas", "luna_apps"), p("Hábitos", "luna_habitos")],
    pone: { ventiladores: "normal", rendimiento: "balanced" } },
  { id: "trabajo", nombre: "Trabajar o estudiar", para: "Concentrarte: la hora, el calendario y tus notas, sin ruido.",
    piezas: [p("Hora", "luna_reloj", "clock"), p("Calendario", "calendar"), p("Notas", "notes"), p("Tus programas", "luna_apps")],
    pone: { ventiladores: "silencio", rendimiento: "balanced" } },
  { id: "peliculas", nombre: "Ver películas", para: "Pantalla despejada y luces que siguen la imagen, con los ventiladores callados.",
    piezas: [p("Volumen y brillo", "luna_control")],
    pone: { luces: "diseno", ventiladores: "silencio", rendimiento: "balanced" } },
  { id: "descanso", nombre: "Descansar", para: "Nada en pantalla y la PC gastando lo menos posible.",
    piezas: [],
    pone: { luces: "apagar", ventiladores: "silencio", rendimiento: "balanced" } },
];
/** Lo que Luna puede poner al entrar; "" = como siempre. */
export const PONE: { id: string; nombre: string; opciones: [string, string][] }[] = [
  { id: "luces", nombre: "Luces", opciones: [["", "Como siempre"], ["diseno", "Las que diseñó Moon"], ["espejo", "Reflejan la pantalla"], ["vivo", "Música y pantalla"], ["efecto", "Mi efecto"], ["pantalla", "Un solo color"], ["apagar", "Apagadas"]] },
  { id: "ventiladores", nombre: "Ventiladores", opciones: [["", "Como siempre"], ["silencio", "Silencio"], ["normal", "Normal"], ["juego", "Juego"]] },
  { id: "rendimiento", nombre: "Rendimiento", opciones: [["", "Como siempre"], ["balanced", "Equilibrado"], ["visual", "Visual"], ["max", "Máximo"]] },
];
const DE_SIEMPRE: Record<string, string> = { Juego: "jugar", "Música": "musica", Limpio: "descanso", Home: "diario" };
/** Para qué es: lo que el usuario dijo o, si no ha dicho, lo que ya hacen los de Luna. */
export const usoDe = (t: Pick<DeskTheme, "name" | "purpose">) => USOS.find((u) => u.id === (t.purpose || DE_SIEMPRE[t.name]));
/** Lo recomendado que todavía no tiene. */
export function falta(uso: Uso, t: Pick<DeskTheme, "name" | "widgets" | "settings">): { piezas: Pide[]; pone: [string, string][] } {
  return {
    piezas: uso.piezas.filter((x) => !t.widgets.some((w) => x.sirve.includes(w.kind))),
    // Limpio ya lo lleva Luna por su cuenta: apaga las luces y baja todo.
    pone: t.name === "Limpio" ? [] : Object.entries(uso.pone).filter(([k, v]) => t.settings?.[k] !== v),
  };
}
