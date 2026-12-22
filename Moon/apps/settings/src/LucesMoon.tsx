// Luces LED (2026-12-21, usuario: "las luces leds ocupo que me deje configurar más opciones, como los modos, las animaciones,
// los colores"). Lo usan Construir y la página Equipo. Todo va directo a Luna (`panel-luna luces`): las luces cambian al momento.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Color, Deslizador, Llave } from "./ConstruirControles";
import "./construir.css";

type Ajustes = {
  silencio: number; destello: number; vuelta_s: number; brillo: number; sin_musica: number; transicion_s: number; abajo: number;
  cada_led: number; efecto: string; paleta: string[]; al_reves: number; juntos: number; con_musica: number; apagar_limpio: number; color: string;
};
type Efecto = { id: string; nombre: string; dice: string; colores: boolean; mueve: boolean };
type Respuesta = { tipo: "luces"; texto: string; modo: string; openrgb: boolean; ajustes: Ajustes; efectos: Efecto[] } | { tipo: "error"; texto: string };

const MODOS: [string, string, string][] = [
  ["espejo", "Reflejan la pantalla", "Cada luz copia su propia parte de lo que ves, con su propio color"],
  ["efecto", "Mi efecto", "La animación y los colores que tú elijas"],
  ["vivo", "Música y pantalla", "Con música, los colores del álbum; sin música, los de tu pantalla"],
  ["pantalla", "Un color de la pantalla", "Todas del color que más se ve"],
  ["apagar", "Apagadas", "Sin luz"],
  ["ninguno", "Libres", "Luna no las toca; las maneja otro programa"],
];
const PALETAS: [string, string[]][] = [
  ["Moon", ["#6A2CF5", "#C9A6FF", "#FF2D95"]], ["Neón", ["#FF00E5", "#00F0FF", "#7CFF00"]], ["Fuego", ["#7A0000", "#FF3D00", "#FFB300"]],
  ["Mar", ["#003CFF", "#00C2FF", "#00FFC8"]], ["Bosque", ["#0B6E1F", "#5CFF3B", "#D4FF00"]], ["Atardecer", ["#FF5E00", "#FF0066", "#6A00FF"]],
  ["Hielo", ["#FFFFFF", "#8FD8FF", "#2B6BFF"]], ["Dulce", ["#FF7AC8", "#8AF0FF", "#FFF27A"]],
];

const correr = (args: string[]) => invoke<Respuesta>("luna_luces", { args });
let alAbrir: { modo: string; ajustes: Ajustes } | null = null, tocadas = false;
/** Cancelar la obra: las luces como estaban al abrir Construir. */
export async function regresarLuces() {
  if (!alAbrir || !tocadas) return;
  await correr(["ajustes", JSON.stringify(alAbrir.ajustes)]);
  if (alAbrir.modo === "fijo") await correr(["modo", "fijo", alAbrir.ajustes.color]);
  else await correr(["modo", alAbrir.modo === "ninguno" ? "soltar" : alAbrir.modo]);
}

export function PanelLuces() {
  const [r, setR] = useState<Respuesta | null>(null);
  const [a, setA] = useState<Ajustes | null>(null);
  const [ocupada, setOcupada] = useState(false);
  const pendiente = useRef<Partial<Ajustes>>({}), reloj = useRef(0), cola = useRef(Promise.resolve());

  const pedir = (args: string[]) => {
    if (args.length) { tocadas = true; setOcupada(true); }
    cola.current = cola.current.then(async () => {
      try {
        const x = await correr(args);
        setR(x);
        if (x.tipo === "luces") {
          alAbrir ??= { modo: x.modo, ajustes: x.ajustes };
          setA({ ...x.ajustes, ...pendiente.current });  // lo que se sigue moviendo no brinca hacia atrás
        }
      } catch (e) { setR({ tipo: "error", texto: String(e) }); }
      setOcupada(false);
    });
  };
  useEffect(() => { pedir([]); return () => window.clearTimeout(reloj.current); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const mover = (cambio: Partial<Ajustes>) => {
    setA((x) => x && { ...x, ...cambio });
    pendiente.current = { ...pendiente.current, ...cambio };
    window.clearTimeout(reloj.current);
    reloj.current = window.setTimeout(() => { const va = pendiente.current; pendiente.current = {}; pedir(["ajustes", JSON.stringify(va)]); }, 250);
  };

  if (r?.tipo === "error" && !a) return <p className="nota">No pude leer las luces: {r.texto}</p>;
  if (!r || !a) return <p className="nota">Buscando tus luces…</p>;
  const luces = r.tipo === "luces" ? r : null, modo = luces?.modo === "fijo" ? "efecto" : luces?.modo ?? "ninguno";
  const efectos = luces?.efectos ?? [], efecto = efectos.find((e) => e.id === a.efecto);
  const paleta = (p: string[]) => mover({ paleta: p });
  const giro = <Deslizador nombre="Segundos por vuelta (menos = más rápido)" valor={a.vuelta_s} min={1} max={60} paso={1} unidad=" s" alMover={(vuelta_s) => mover({ vuelta_s })} />;
  const brillo = <Deslizador nombre="Brillo" valor={a.brillo} min={10} max={100} paso={1} unidad=" %" alMover={(v) => mover({ brillo: v })} />;
  const sonido = <>
    <Deslizador nombre="Brillo entre golpes de la música" valor={a.silencio} min={0} max={60} paso={1} unidad=" %" alMover={(silencio) => mover({ silencio })} />
    <Deslizador nombre="Brillo cuando no suena nada" valor={a.sin_musica} min={0} max={100} paso={1} unidad=" %" alMover={(sin_musica) => mover({ sin_musica })} /></>;
  const limpio = <Llave nombre="Se apagan en el escritorio Limpio" valor={!!a.apagar_limpio} alMover={(v) => mover({ apagar_limpio: v ? 1 : 0 })} />;

  return <div className="luces ajustes">
    <div className="fila todo"><h3>Qué hacen las luces</h3>
      <div className="fichas">{MODOS.map(([id, n, dice]) => <button key={id} type="button" title={dice} aria-pressed={modo === id}
        onClick={() => pedir(id === "efecto" ? ["modo", "efecto", a.efecto] : ["modo", id === "ninguno" ? "soltar" : id])}>{n}</button>)}</div>
      <p className="nota" role="status">{r.tipo === "error" ? `No se pudo: ${r.texto}` : ocupada ? "Cambiando las luces…"
        : !r.openrgb ? "Falta OpenRGB: sin él Luna no puede mover las luces." : MODOS.find((m) => m[0] === modo)?.[2]}</p></div>
    {modo === "efecto" && <>
      <div className="fila todo"><h3>Animación</h3><div className="fichas">{efectos.map((e) => <button key={e.id} type="button" title={e.dice} aria-pressed={a.efecto === e.id && luces?.modo === "efecto"}
        onClick={() => { setA({ ...a, efecto: e.id }); pedir(["modo", "efecto", e.id]); }}>{e.nombre}</button>)}</div>
        <p className="nota">{efecto?.dice}</p></div>
      {efecto?.colores !== false && <div className="fila todo"><h3>Colores</h3><div className="fichas">
        {a.paleta.map((c, i) => <span key={i} className="tinte"><Color nombre={`Color ${i + 1}`} valor={c} alMover={(v) => paleta(a.paleta.map((x, k) => (k === i ? v : x)))} />
          {a.paleta.length > 1 && <button type="button" aria-label={`Quitar el color ${i + 1}`} onClick={() => paleta(a.paleta.filter((_, k) => k !== i))}>×</button>}</span>)}
        {a.paleta.length < 6 && <button type="button" onClick={() => paleta([...a.paleta, "#FFFFFF"])}>Agregar color</button>}</div>
        <div className="fichas">{PALETAS.map(([n, p]) => <button key={n} type="button" aria-pressed={JSON.stringify(p) === JSON.stringify(a.paleta)} onClick={() => paleta(p)}>
          <span className="tiritas">{p.map((c) => <i key={c} style={{ background: c }} />)}</span>{n}</button>)}</div></div>}
      <div className="fila">{efecto?.mueve && giro}{brillo}</div>
      <div className="fila">
        <Llave nombre="Al revés" valor={!!a.al_reves} alMover={(v) => mover({ al_reves: v ? 1 : 0 })} />
        <Llave nombre="Un solo efecto entre todos los ventiladores" valor={!!a.juntos} alMover={(v) => mover({ juntos: v ? 1 : 0 })} />{limpio}</div>
      <div className="fila"><Llave nombre="El brillo sigue la música" valor={!!a.con_musica} alMover={(v) => mover({ con_musica: v ? 1 : 0 })} />{!!a.con_musica && sonido}</div>
    </>}
    {(modo === "pantalla" || modo === "espejo") && <div className="fila">{brillo}{limpio}</div>}
    {modo === "vivo" && <>
      <div className="fila">{giro}{brillo}<Deslizador nombre="Segundos para cambiar de color" valor={a.transicion_s} min={0.5} max={10} paso={0.5} unidad=" s" alMover={(transicion_s) => mover({ transicion_s })} /></div>
      <div className="fila">{sonido}<Deslizador nombre="Destello blanco en los golpes" valor={a.destello} min={0} max={80} paso={1} unidad=" %" alMover={(destello) => mover({ destello })} /></div>
      <div className="fila"><Deslizador nombre="Brillo de la parte de abajo del ventilador" valor={a.abajo} min={10} max={100} paso={1} unidad=" %" alMover={(abajo) => mover({ abajo })} />
        <Llave nombre="Cada luz de un color distinto" valor={!!a.cada_led} alMover={(v) => mover({ cada_led: v ? 1 : 0 })} />{limpio}</div>
    </>}
  </div>;
}
