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
  ["diseno", "Diseño de Moon", "Cada parte con el efecto y los colores que Moon pensó para tu fondo. Al jugar o trabajar no gastan nada; con videos y música cambian como Moon decidió"],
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
/** Los diseños de luces que Ollama pensó para el fondo (2026-12-30, usuario: "también en las luces LED me debe generar estilos y diseños"). */
/** `velocidad` y `brillo`: la palabra que escogió Moon, o de 0 a 100 si la persona los movió. `solo`: lo que hace el aparato al jugar o trabajar. */
type Luz = { efecto: string; colores: string[]; velocidad: string | number; brillo: string | number; rgb: number[][]; al_reves?: boolean; solo?: string };
type Partes = Record<string, Luz>;
type Estilos = { tipo: "luces_estilos"; fondo: string; conjuntos: { nombre: string; partes: Partes }[]; partes: { id: string; nombre: string }[]; diseno: Partes; mezcla: Partes;
  efectos: Record<string, string>; solos: Record<string, [string, string][]>; solas: Record<string, string>; generados: number; haciendo: boolean };
const estilos = async (...args: string[]) => {
  const r = await invoke<Estilos | { tipo: "error"; texto: string }>("luna_luces", { args });
  if (r.tipo === "error") throw new Error(r.texto);
  return r;
};
let alAbrir: { modo: string; ajustes: Ajustes } | null = null, tocadas = false, mezclaAlAbrir: Partes | null = null, pedidasPara = "", pendientes: Promise<void> = Promise.resolve();
/** Cancelar la obra: las luces como estaban al abrir Construir. */
export async function regresarLuces() {
  // Lo último que se movió todavía puede ir en camino: se espera para que no pise lo que se regresa.
  await new Promise((r) => setTimeout(r, 300));
  await pendientes;
  if (mezclaAlAbrir) await estilos("combinar", JSON.stringify(mezclaAlAbrir));
  if (!alAbrir || !tocadas) return;
  await correr(["ajustes", JSON.stringify(alAbrir.ajustes)]);
  if (alAbrir.modo === "fijo") await correr(["modo", "fijo", alAbrir.ajustes.color]);
  else await correr(["modo", alAbrir.modo === "ninguno" ? "soltar" : alAbrir.modo]);
}

const igual = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const Tinta = ({ luces }: { luces: Luz[] }) => <span className="tiritas">{[...new Set(luces.flatMap((l) => l.rgb.map((c) => `rgb(${c.join(",")})`)))].slice(0, 5).map((c) => <i key={c} style={{ background: c }} />)}</span>;

// Las palabras de Moon, como número para los deslizadores (los mismos valores que luces_diseno.py).
const VELOCIDADES: Record<string, number> = { lenta: 25, media: 44, rapida: 62 }, BRILLOS: Record<string, number> = { tenue: 35, medio: 65, fuerte: 100 };
const numero = (v: string | number, de: Record<string, number>) => (typeof v === "number" ? v : de[v] ?? 50);
const aHex = (c: number[]) => `#${c.map((x) => x.toString(16).padStart(2, "0")).join("")}`;
const aRgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

/** Todo lo de una parte, a mano: efecto, colores, brillo, velocidad, sentido y lo que hace al jugar o trabajar. */
function AjustesDeParte({ parte, luz, e, cambiar, enTodas, deMoon }: { parte: string; luz: Luz; e: Estilos; cambiar: (l: Partial<Luz>) => void; enTodas: () => void; deMoon: (() => void) | null }) {
  const teclado = parte === "teclado", solos = e.solos[parte] ?? [], colores = (rgb: number[][]) => cambiar({ rgb, colores: rgb.map(aHex) });
  const efectos = Object.entries(e.efectos).filter(([k]) => k.startsWith("teclado.") === teclado).map(([k, n]) => [teclado ? k.slice(8) : k, n[0].toUpperCase() + n.slice(1)]);
  return <>
    <div className="fila"><h3>Efecto y colores</h3>
      <div className="renglon"><span>Efecto</span><select aria-label="Efecto" value={luz.efecto} onChange={(x) => cambiar({ efecto: x.target.value })}>{efectos.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></div>
      <div className="fichas">{luz.rgb.map((c, i) => <span key={i} className="tinte"><Color nombre={teclado ? (i ? "Color de los costados" : "Color de las teclas") : `Color ${i + 1}`} valor={aHex(c)} alMover={(v) => colores(luz.rgb.map((x, k) => (k === i ? aRgb(v) : x)))} />
        {luz.rgb.length > 1 && <button type="button" aria-label={`Quitar el color ${i + 1}`} onClick={() => colores(luz.rgb.filter((_, k) => k !== i))}>×</button>}</span>)}
        {luz.rgb.length < (teclado ? 2 : 6) && <button type="button" onClick={() => colores([...luz.rgb, [255, 255, 255]])}>Agregar color</button>}</div>
      {teclado ? <p className="nota">El primer color es el de las teclas y el último, el de los costados.</p> : <p className="nota">Negro es apagado.</p>}</div>
    <div className="fila"><h3>Brillo y movimiento</h3>
      <Deslizador nombre="Brillo" valor={numero(luz.brillo, BRILLOS)} min={0} max={100} paso={1} unidad=" %" alMover={(brillo) => cambiar({ brillo })} />
      <Deslizador nombre="Velocidad" valor={numero(luz.velocidad, VELOCIDADES)} min={0} max={100} paso={1} unidad=" %" alMover={(velocidad) => cambiar({ velocidad })} />
      {teclado ? <p className="nota">Tu teclado tiene 5 niveles de brillo y 5 de velocidad: se usa el más cercano.</p>
        : <Llave nombre="Al revés" valor={!!luz.al_reves} alMover={(al_reves) => cambiar({ al_reves })} />}</div>
    <div className="fila"><h3>Al jugar o trabajar</h3>
      {solos.length > 0 ? <div className="renglon"><span>Efecto que hace sola</span><select aria-label="Efecto al jugar o trabajar" value={luz.solo ?? e.solas[parte] ?? ""} onChange={(x) => cambiar({ solo: x.target.value })}>
        {!(luz.solo ?? e.solas[parte]) && <option value="">Quieta</option>}{solos.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></div> : null}
      <p className="nota">{solos.length ? `Lo mueve su propio chip, con estos colores, y no le quita nada a la PC.${parte === "placa" ? " También mueve los ventiladores y las tiras, con la velocidad de los ventiladores." : ""}`
        : teclado ? "El teclado hace su efecto solo todo el tiempo." : "Aquí manda el efecto que elijas en Placa madre, con los colores de esta parte."}</p>
      <div className="fichas"><button type="button" title="Copia los colores, el brillo y la velocidad, y el efecto donde se pueda" onClick={enTodas}>Poner esto en todas</button>
        {deMoon && <button type="button" onClick={deMoon}>Como la diseñó Moon</button>}</div></div></>;
}

/** Diseños completos y, abajo, cada parte con sus estilos y sus ajustes. */
function EstilosDeLuces() {
  const [e, setE] = useState<Estilos | null>(null), [pensando, setPensando] = useState(false), [falla, setFalla] = useState(""), [cual, setCual] = useState("");
  const vivo = useRef(true), cola = useRef(Promise.resolve()), guardando = useRef(0), ultima = useRef<Partes>({}), reloj = useRef(0);
  // Lo que se acaba de escoger no se pisa con una respuesta de antes.
  const recibir = (x: Estilos) => { if (vivo.current) setE((y) => (y && guardando.current ? { ...x, mezcla: y.mezcla } : x)); };
  const mal = (x: unknown) => { if (vivo.current) setFalla(x instanceof Error ? x.message : String(x)); };
  const mas = () => {
    setPensando(true); setFalla("");
    void estilos("estilos", "mas").then(recibir).catch(mal).finally(() => vivo.current && setPensando(false));
  };
  useEffect(() => {
    vivo.current = true;
    estilos("estilos").then((x) => {
      mezclaAlAbrir ??= x.mezcla;
      recibir(x);
      if (vivo.current && x.fondo && !x.generados && !x.haciendo && pedidasPara !== x.fondo) { pedidasPara = x.fondo; mas(); }
    }).catch(mal);
    return () => { vivo.current = false; };
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const haciendo = pensando || !!e?.haciendo;
  useEffect(() => {
    if (!haciendo) return;
    const t = window.setInterval(() => void estilos("estilos").then(recibir).catch(() => undefined), 4000);
    return () => window.clearInterval(t);
  }, [haciendo]);
  if (!e) return <p className="nota">{falla || "Buscando los diseños de tus luces…"}</p>;
  const ahora: Partes = { ...e.diseno, ...e.mezcla };
  const combinar = (mezcla: Partes) => {
    setE({ ...e, mezcla }); setFalla(""); guardando.current += 1; ultima.current = mezcla;
    window.clearTimeout(reloj.current);
    // Al arrastrar un deslizador solo se guarda donde se quedó.
    reloj.current = window.setTimeout(() => {
      const van = guardando.current;
      cola.current = cola.current.then(async () => { try { await estilos("combinar", JSON.stringify(ultima.current)); } catch (x) { mal(x); } guardando.current -= van; });
      pendientes = cola.current;
    }, 250);
  };
  const efecto = (parte: string, l: Luz) => { const n = e.efectos[parte === "teclado" ? `teclado.${l.efecto}` : l.efecto] ?? l.efecto; return n[0].toUpperCase() + n.slice(1); };
  const parte = e.partes.some((p) => p.id === cual) ? cual : e.partes[0]?.id ?? "";
  const enTodas = () => {
    const { efecto: ef, rgb, colores, brillo, velocidad, al_reves } = ahora[parte], existe = (p: string) => (p === "teclado" ? `teclado.${ef}` : ef) in e.efectos;
    combinar({ ...e.mezcla, ...Object.fromEntries(e.partes.filter((p) => ahora[p.id]).map((p) => [p.id, { ...ahora[p.id], rgb, colores, brillo, velocidad, al_reves: !!al_reves, ...(existe(p.id) ? { efecto: ef } : {}) }])) });
  };
  const de = (parte: string) => e.conjuntos.map((c) => c.partes[parte]).filter((l, i, t) => l && t.findIndex((x) => x && x.efecto === l.efecto && igual(x.rgb, l.rgb)) === i);
  return <>
    <div className="fila todo"><h3>Diseños completos</h3><div className="fichas">{e.conjuntos.map((c, i) => <button key={i} type="button" aria-pressed={Object.entries(c.partes).every(([p, l]) => igual(ahora[p], l))}
      title={e.partes.filter((p) => c.partes[p.id]).map((p) => `${p.nombre}: ${efecto(p.id, c.partes[p.id]).toLowerCase()}`).join(". ")} onClick={() => combinar({ ...e.mezcla, ...c.partes })}><Tinta luces={Object.values(c.partes)} />{c.nombre}</button>)}</div>
      {falla && <p className="nota" role="status">{falla}</p>}
      {haciendo ? <p className="nota" role="status">Moon está pensando más diseños de luces. Van apareciendo aquí.</p>
        : <div className="fichas"><button type="button" onClick={mas}>Más diseños</button>{Object.keys(e.mezcla).length > 0 && <button type="button" onClick={() => combinar({})}>Como el diseño del escritorio</button>}</div>}</div>
    <div className="fila todo"><h3>Cada parte</h3><div className="fichas" role="tablist" aria-label="Parte de la PC">{e.partes.map((p) => <button key={p.id} type="button" role="tab" aria-selected={parte === p.id} aria-pressed={parte === p.id} onClick={() => setCual(p.id)}>
      {ahora[p.id] && <Tinta luces={[ahora[p.id]]} />}{p.nombre}</button>)}</div></div>
    {parte && <div className="fila todo"><h3>Estilos de Moon para esta parte</h3><div className="fichas">{de(parte).map((l, i) => <button key={i} type="button" aria-pressed={igual(ahora[parte], l)}
      onClick={() => combinar({ ...e.mezcla, [parte]: l })}><Tinta luces={[l]} />{efecto(parte, l)}</button>)}</div></div>}
    {parte && ahora[parte] && <AjustesDeParte key={parte} parte={parte} luz={ahora[parte]} e={e} cambiar={(l) => combinar({ ...e.mezcla, [parte]: { ...ahora[parte], ...l } })} enTodas={enTodas}
      deMoon={e.mezcla[parte] ? () => { const { [parte]: _, ...resto } = e.mezcla; combinar(resto); } : null} />}
  </>;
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
    {modo === "diseno" && <><EstilosDeLuces /><div className="fila"><h3>Todas las luces</h3>
      <Deslizador nombre="Brillo general" valor={a.brillo} min={10} max={100} paso={1} unidad=" %" alMover={(v) => mover({ brillo: v })} />{limpio}</div></>}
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
