// Moon · Construir: tu botón de la barra (2026-12-22, usuario: "estos dos botones deben ser uno solo y deben de poder modificar
// su diseño"). Antes eran dos, «Logo o tu foto» y «Apagar»; ahora es `bar.userButton`, y norbanner-config une los de antes.
import type { ReactNode } from "react";
import { pickImage, type Config, type Palette } from "./config";
import { Color, Deslizador, Fichas, Llave } from "./ConstruirControles";
import { Foto } from "./ConstruirFotos";

export type Boton = NonNullable<Config["bar"]["userButton"]>;
const DE_FABRICA: Boton = { picture: "photo", shape: "round", ring: true, beat: true, size: 1, color: "primary", click: "menu", hover: true };
type Aspecto = Pick<Boton, "picture" | "shape" | "ring" | "beat">;
const DISENOS: [string, string, Aspecto][] = [
  ["Latido", "Tu foto con un aro que late", { picture: "photo", shape: "round", ring: true, beat: true }],
  ["Foto redonda", "Tu foto, quieta y sin aro", { picture: "photo", shape: "round", ring: false, beat: false }],
  ["Foto suave", "Esquinas suaves y un aro", { picture: "photo", shape: "soft", ring: true, beat: false }],
  ["Foto cuadrada", "Esquinas rectas, sin aro", { picture: "photo", shape: "square", ring: false, beat: false }],
  ["Moon", "El logo de Moon, solo", { picture: "logo", shape: "none", ring: false, beat: false }],
  ["Moon con aro", "El logo de Moon en un círculo", { picture: "logo", shape: "round", ring: true, beat: false }],
  ["Encendido", "El símbolo de apagar en un aro", { picture: "power", shape: "round", ring: true, beat: false }],
  ["Encendido suave", "El símbolo en un cuadro suave", { picture: "power", shape: "soft", ring: false, beat: false }],
  ["Solo el símbolo", "Sin círculo ni aro", { picture: "power", shape: "none", ring: false, beat: false }],
];
const COLORES: [string, string][] = [["primary", "Principal"], ["secondary", "Secundario"], ["tertiary", "De acento"]];

export function MiBoton({ config, paleta, poner }: { config: Config; paleta: Palette; poner: (pone: Record<string, unknown>, texto?: string, clave?: string) => void }) {
  const b: Boton = { ...DE_FABRICA, ...config.bar.userButton }, esta = config.bar.entries.some((e) => e.id === "power" && e.enabled), hex = b.color.startsWith("#");
  const pon = (x: Partial<Boton>, texto = "", clave = "") => poner(Object.fromEntries(Object.entries(x).map(([k, v]) => [`bar.userButton.${k}`, v])), texto, clave && `boton.${clave}`);
  const ver = (n: boolean) => poner({ "bar.entries": config.bar.entries.some((e) => e.id === "power") ? config.bar.entries.map((e) => (e.id === "power" ? { ...e, enabled: n } : e)) : [...config.bar.entries, { id: "power", enabled: n }] }, n ? "Tu botón: puesto en la barra." : "Tu botón: quitado de la barra.");
  // La imagen elegida (`bar.logo`) la carga Moon: una foto de muestra solo vale para la que ya está puesta.
  const muestra = (x: Aspecto): ReactNode => <Foto pide={{ boton: { ...b, ...x, size: 1 }, w: 112, h: 72, ancho: 320 }} />;
  const imagen = () => void pickImage("Imágenes").then((ruta) => { if (ruta) poner({ "bar.logo": ruta, "bar.userButton.picture": "image" }, "Tu botón lleva tu imagen."); });
  if (!esta) return <div className="fila todo"><h3>Tu botón</h3><p className="nota">Abre tus programas y el panel de apagar. Ahora no está en la barra.</p>
    <div className="fichas"><button type="button" onClick={() => ver(true)}>Ponerlo</button></div></div>;
  return <>
    <div className="fila todo"><h3>Tu botón: diseño</h3><div className="estante">{DISENOS.map(([n, dice, x]) => <button key={n} type="button" className="articulo"
      aria-pressed={(Object.keys(x) as (keyof Aspecto)[]).every((k) => b[k] === x[k])} onClick={() => pon(x, `Tu botón: ${n.toLowerCase()}.`)}>{muestra(x)}<strong>{n}</strong><small>{dice}</small></button>)}</div></div>
    <div className="fila"><h3>Tu botón: qué lleva</h3><div className="fichas">
      {([["photo", "Tu foto"], ["logo", "Logo de Moon"], ["power", "Símbolo de apagar"]] as const).map(([id, n]) => <button key={id} type="button" aria-pressed={b.picture === id} onClick={() => pon({ picture: id })}>{n}</button>)}
      <button type="button" aria-pressed={b.picture === "image"} onClick={imagen}>Otra imagen…</button></div>
      <Fichas nombre="Forma del botón" valor={b.shape} opciones={[["round", "Círculo"], ["soft", "Suave"], ["square", "Cuadrada"], ["none", "Sin forma"]]} alMover={(shape) => pon({ shape: shape as Boton["shape"] })} /></div>
    <div className="fila"><h3>Tu botón: detalles</h3>
      {b.shape !== "none" && <Llave nombre="Aro de color" valor={b.ring} alMover={(ring) => pon({ ring })} />}
      <Llave nombre="Late como un corazón" valor={b.beat} alMover={(beat) => pon({ beat })} />
      <Deslizador nombre="Tamaño" valor={Math.round(b.size * 100)} min={50} max={110} paso={5} unidad=" %" alMover={(v) => pon({ size: v / 100 }, "", "size")} />
      <div className="fichas">{COLORES.map(([id, n]) => <button key={id} type="button" aria-pressed={b.color === id} onClick={() => pon({ color: id })}><i style={{ background: paleta[id] }} />{n}</button>)}
        <button type="button" aria-pressed={hex} onClick={() => pon({ color: hex ? b.color : paleta[b.color] ?? "#c9a6ff" })}>Otro</button>{hex && <Color nombre="Color" valor={b.color} alMover={(color) => pon({ color }, "", "color")} />}</div></div>
    <div className="fila"><Fichas nombre="Tu botón: al tocarlo abre" valor={b.click} opciones={[["menu", "Tus programas"], ["session", "Apagar y salir"]]} alMover={(click) => pon({ click: click as Boton["click"] })} />
      <Llave nombre="Al acercar el mouse sale Apagar" valor={b.hover} alMover={(hover) => pon({ hover })} />
      <div className="fichas"><button type="button" onClick={() => ver(false)}>Quitarlo de la barra</button></div></div>
  </>;
}
