// Moon (2026-12-22): "agrégale botones con configuraciones preestablecidas como test, optimizaciones". La escribió Luna.
//
// Un botón NO lleva valores: es un pedido para Luna (Ollama). Ella lee cómo está la PC, decide y propone; nada cambia
// hasta que el usuario le da Aplicar. ("ollama debe gestionar esas configuraciones, no un Py".)
import { useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";

type Accion = { herramienta: string; args: Record<string, unknown>; descripcion: string; revertir: string };
type Respuesta =
  | { tipo: "plan"; id: string; explicacion: string; acciones: Accion[] }
  | { tipo: "respuesta" | "aplicado" | "error"; texto: string };
type Boton = { titulo: string; detalle: string; pedido: string; ver?: string };
type Grupo = { titulo: string; nota: string; botones: readonly Boton[] };

export const GRUPOS: readonly Grupo[] = [
  { titulo: "Según tus métricas", nota: "Luna decide con lo que ha medido en tu PC", botones: [
    { titulo: "Configurar todo", detalle: "Tarjeta, red, ventiladores y Windows en un solo plan", pedido: "Configura todos mis componentes y Windows de acuerdo a mis métricas" },
  ] },
  { titulo: "Pruebas", nota: "Solo miden, no cambian nada", botones: [
    { titulo: "Internet", detalle: "Velocidad y retraso con la red ocupada", pedido: "prueba el router bajo carga" },
    { titulo: "Juegos", detalle: "Mide mientras juegas", pedido: "haz un test de juegos", ver: "cómo va el test de juegos" },
    { titulo: "Stream", detalle: "OBS, red y equipo antes del directo", pedido: "haz un test de stream" },
    { titulo: "Música", detalle: "Letra, disco y luces a tiempo", pedido: "haz un test de música", ver: "resultados del test de música" },
    { titulo: "Escritorios", detalle: "Widgets y fluidez, 20 segundos", pedido: "haz un test de los escritorios", ver: "resultados del test de los escritorios" },
    { titulo: "Todo el entorno", detalle: "Pantalla, audio, luces y sensores", pedido: "haz un test profundo del entorno", ver: "resultados del test profundo del entorno" },
  ] },
  { titulo: "Tarjeta de video", nota: "Panel de NVIDIA y watts", botones: [
    { titulo: "Máximos FPS", detalle: "Más cuadros y menos retraso en tus juegos", pedido: "Ajusta el panel de NVIDIA para que todos mis juegos den los máximos FPS con el menor retraso" },
    { titulo: "Mejor imagen", detalle: "Que tus juegos se vean lo mejor posible", pedido: "Ajusta el panel de NVIDIA para que todos mis juegos se vean con la mejor calidad de imagen y sin cortes" },
    { titulo: "Watts", detalle: "Revisa si a tu tarjeta le falta potencia", pedido: "Revisa si el límite de watts de mi tarjeta de video frena mis juegos y, si es así, ajústalo" },
    { titulo: "De fábrica", detalle: "Regresa NVIDIA a lo original en tus juegos", pedido: "Regresa a fábrica todos los ajustes del panel de NVIDIA en todos mis juegos" },
  ] },
  { titulo: "Internet", nota: "Tu PC y tu router", botones: [
    { titulo: "DNS más rápido", detalle: "Mide varios y elige el mejor para ti", pedido: "Mide los DNS y pon en esta PC el más rápido, si de verdad conviene" },
    { titulo: "Cable despierto", detalle: "Que la red no se duerma entre paquetes", pedido: "Quita los ahorros de energía del cable de red de esta PC" },
    { titulo: "Conectar router", detalle: "Tú escribes la clave en una ventana", pedido: "Conéctate a mi router" },
    { titulo: "Mejorar router", detalle: "Lee sus ajustes y propone", pedido: "Lee los ajustes de mi router y cambia el que más ayude a la velocidad" },
  ] },
  { titulo: "Modos", nota: "Varias cosas de un toque", botones: [
    { titulo: "Automático", detalle: "Rendimiento y ventiladores según lo que haces", pedido: "Pon en automático el rendimiento y los ventiladores" },
    { titulo: "Jugar", detalle: "Escritorio y ventiladores para jugar", pedido: "Pon el escritorio Juego y los ventiladores en juego" },
    { titulo: "Música", detalle: "Escritorio Música y luces al ritmo", pedido: "Pon el escritorio Música y que las luces sigan la música" },
    { titulo: "Silencio", detalle: "Escritorio Limpio y ventiladores bajos", pedido: "Pon el escritorio Limpio y los ventiladores en silencio" },
  ] },
  { titulo: "Optimizar", nota: "Luna revisa y te propone", botones: [
    { titulo: "Toda la PC", detalle: "Busca lo que la frena", pedido: "Optimiza la PC" },
    { titulo: "Drivers", detalle: "Si hay nuevos y si conviene", pedido: "Revisa si hay drivers nuevos y si conviene actualizarlos" },
    { titulo: "Reparar escritorio", detalle: "Encuentra lo que falla y lo arregla", pedido: "Revisa si algo del escritorio se ve mal y arréglalo" },
  ] },
];

const NOMBRES: Record<string, string> = {
  grafica: "Tarjeta de video", red_pc: "Red de la PC", router: "Router", ventiladores: "Ventiladores", escritorio: "Escritorio", luces: "Luces",
  ajustar_luces: "Luces", rendimiento_automatico: "Rendimiento automático", plan_energia: "Plan de energía", reparar: "Reparar",
  servicios: "Servicios de Windows", ajustes_juego: "Ajustes de Windows para jugar", quitar_inicio: "Programas al iniciar", norbanner: "Moon",
};
const PALABRAS: Record<string, string> = {
  panel: "", energia: "modo de energía", baja_latencia: "baja latencia", vsync: "sincronización vertical", texturas: "texturas", hilos: "subprocesos",
  tope_fps: "tope de FPS", cache_gb: "caché de sombreadores (GB)", juego: "en", potencia_w: "límite de watts", ventanas: "juegos en ventana",
  dns: "DNS", ahorro: "ahorro de energía", conectar: "abrir la ventana para tu clave", nombre: "", modo: "modo", activo: "activado", cambios: "",
};
const VALORES: Record<string, string> = {
  maxima: "máxima", optima: "óptima", alto_rendimiento: "alto rendimiento", calidad_alta: "calidad alta", fabrica: "de fábrica", si: "sí",
  automatico: "automático", todos: "todos tus juegos",
};

/** Los argumentos del plan en palabras: "modo de energía: máxima · en: todos tus juegos". */
export function enPalabras(args: Record<string, unknown>): string[] {
  return Object.entries(args).flatMap(([k, v]) => {
    if (v && typeof v === "object" && !Array.isArray(v)) return enPalabras(v as Record<string, unknown>);
    const nombre = PALABRAS[k] ?? k.split("::").pop() ?? k;
    const valor = Array.isArray(v) ? v.join(", ") : typeof v === "boolean" ? (v ? "sí" : "no") : VALORES[String(v)] ?? String(v);
    return [nombre ? `${nombre}: ${valor}` : valor];
  });
}

export function BotonesPage() {
  const [ocupada, setOcupada] = useState("");  // el título del botón que se está atendiendo
  const [aplicando, setAplicando] = useState(false);
  const [de, setDe] = useState<Boton | null>(null);
  const [respuesta, setRespuesta] = useState<Respuesta | null>(null);
  const salida = useRef<HTMLDivElement>(null);
  const mostrar = (r: Respuesta) => {
    setRespuesta(r);
    requestAnimationFrame(() => salida.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }));
  };

  const pedir = (b: Boton, pedido: string) => {
    if (ocupada) return;
    setOcupada(b.titulo);
    setDe(b);
    setRespuesta(null);
    invoke<Respuesta>("luna_plan", { peticion: pedido })
      .then(mostrar)
      .catch((e) => mostrar({ tipo: "error", texto: String(e) }))
      .finally(() => setOcupada(""));
  };
  const aplicar = (id: string) => {
    setAplicando(true);
    invoke<Respuesta>("luna_aplicar", { id })
      .then(mostrar)
      .catch((e) => mostrar({ tipo: "error", texto: String(e) }))
      .finally(() => setAplicando(false));
  };

  return (
    <div className="botones">
      <style>{ESTILO_BOTONES}</style>
      <div className="botones-salida" ref={salida} data-vacia={!ocupada && !respuesta} aria-live="polite">
        {ocupada ? (
          <p className="botones-pensando"><span /><span /><span /> Luna está con «{ocupada}»</p>
        ) : !respuesta ? (
          <p>Toca un botón. Luna mira tu PC, decide y te enseña su plan: <strong>nada cambia hasta que le des Aplicar.</strong></p>
        ) : respuesta.tipo === "plan" ? (
          <>
            <h2>{de?.titulo}: el plan de Luna</h2>
            {respuesta.explicacion.startsWith("Según tus métricas") ? <pre>{respuesta.explicacion}</pre> : null}
            <ul>
              {respuesta.acciones.map((a, i) => (
                <li key={i}>
                  <strong>{NOMBRES[a.herramienta] ?? a.herramienta.replace(/_/g, " ")}</strong>
                  <span>{enPalabras(a.args).join(" · ")}</span>
                  <small>{a.revertir}</small>
                </li>
              ))}
            </ul>
            <div className="botones-fila">
              <button type="button" className="botones-si" disabled={aplicando} onClick={() => aplicar(respuesta.id)}>
                {aplicando ? "Aplicando…" : "Aplicar"}</button>
              <button type="button" className="botones-no" disabled={aplicando} onClick={() => setRespuesta(null)}>Cancelar</button>
            </div>
          </>
        ) : (
          <>
            <h2>{respuesta.tipo === "aplicado" ? "Listo" : respuesta.tipo === "error" ? "No se pudo" : de?.titulo}</h2>
            <pre>{respuesta.texto}</pre>
            <div className="botones-fila">
              {de?.ver ? <button type="button" className="botones-si" onClick={() => pedir(de, de.ver!)}>Ver resultados</button> : null}
              <button type="button" className="botones-no" onClick={() => setRespuesta(null)}>Cerrar</button>
            </div>
          </>
        )}
      </div>

      {GRUPOS.map((g) => (
        <section key={g.titulo} aria-label={g.titulo}>
          <header><h2>{g.titulo}</h2><span>{g.nota}</span></header>
          <div className="botones-rejilla">
            {g.botones.map((b) => (
              <button key={b.titulo} type="button" disabled={ocupada !== "" || aplicando} data-activo={de === b && (ocupada !== "" || respuesta !== null)}
                onClick={() => pedir(b, b.pedido)}>
                <strong>{b.titulo}</strong>
                <span>{b.detalle}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

const ESTILO_BOTONES = `
.botones { display: flex; flex-direction: column; gap: 26px; padding-bottom: 20px; }
.botones h2 { margin: 0; font-family: var(--moon-titular); font-stretch: 75%; font-variation-settings: "wdth" 75, "wght" 700; font-weight: 700;
  font-size: 24px; line-height: 1; text-transform: uppercase; }
.botones section header { display: flex; align-items: baseline; gap: 12px; padding-bottom: 8px; }
.botones section header span { font-size: 12.5px; color: #4d4757; }
.botones-rejilla { display: grid; grid-template-columns: repeat(auto-fill, minmax(188px, 1fr)); gap: 8px; }
.botones-rejilla button { min-height: 78px; padding: 12px 14px; text-align: left; display: flex; flex-direction: column; gap: 5px; border-radius: 4px;
  border: 1px solid var(--moon-tinta); background: color-mix(in srgb, #fff 34%, transparent); color: var(--moon-tinta); cursor: pointer;
  transition: background .16s, color .16s; }
.botones-rejilla strong { font-size: 14.5px; font-weight: 700; line-height: 1.15; }
.botones-rejilla span { font-size: 12px; line-height: 1.35; color: #4d4757; }
.botones-rejilla button:hover:not(:disabled), .botones-rejilla button[data-activo="true"] { background: var(--moon-tinta); color: var(--moon-papel); }
.botones-rejilla button:hover:not(:disabled) span, .botones-rejilla button[data-activo="true"] span { color: #cfc4e6; }
.botones-rejilla button:disabled { cursor: default; }
.botones-rejilla button:disabled:not([data-activo="true"]) { opacity: .5; }
.botones button:focus-visible { outline: 2px solid var(--moon-morado); outline-offset: 2px; }
.botones-salida { padding: 18px 20px; border-radius: 4px; background: #0d0b12; color: #f1ebff; display: flex; flex-direction: column; gap: 12px; }
.botones-salida p { margin: 0; font-size: 13.5px; line-height: 1.5; color: #cfc4e6; }
.botones-salida p strong { color: #fff; }
.botones-salida ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 12px; }
.botones-salida li { display: flex; flex-direction: column; gap: 3px; font-size: 13.5px; line-height: 1.45; }
.botones-salida li strong { color: var(--moon-lila); }
.botones-salida li small { font-size: 12px; color: #b8aed0; }
.botones-salida pre { margin: 0; max-height: 300px; overflow: auto; white-space: pre-wrap; word-break: break-word; font: inherit; font-size: 13px;
  line-height: 1.5; user-select: text; scrollbar-color: #6a2cf5 transparent; }
.botones-fila { display: flex; gap: 8px; flex-wrap: wrap; }
.botones-fila button { height: 36px; padding: 0 18px; border-radius: 999px; font-size: 13px; font-weight: 700; cursor: pointer; }
.botones-si { border: 0; background: var(--moon-morado); color: #fff; }
.botones-no { border: 1px solid rgba(241, 235, 255, .55); background: transparent; color: #f1ebff; }
.botones-fila button:disabled { opacity: .55; cursor: default; }
.botones-pensando { display: flex; align-items: center; gap: 5px; }
.botones-pensando span { width: 6px; height: 6px; border-radius: 50%; background: var(--moon-lila); animation: botones-punto 1s infinite; }
.botones-pensando span:nth-child(2) { animation-delay: .15s; } .botones-pensando span:nth-child(3) { animation-delay: .3s; margin-right: 6px; }
@keyframes botones-punto { 0%, 100% { opacity: .25; } 50% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .botones-pensando span { animation: none; } .botones-rejilla button { transition: none; } }
`;
