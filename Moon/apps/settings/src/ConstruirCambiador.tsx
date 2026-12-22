// Moon · Construir: la barra de escritorios, "Juegos | Música" (2026-12-22, usuario: "esta barra no la pude editar ni agregar
// ni quitar"). Lo que se escoge aquí es `desktop.switcher` (cuáles y en qué orden) y `desktop.switcherBar` (cómo y dónde).
import type { Config, Palette, Patch } from "./config";
import { Color, Deslizador, Fichas, Llave } from "./ConstruirControles";
import { Letras } from "./ConstruirFotos";
import { guardado } from "./construirCuentas";

type Desk = Config["desktop"];
export type BarraEscritorios = NonNullable<Desk["switcherBar"]>;
const DE_FABRICA: BarraEscritorios = { enabled: true, side: "top", place: 0.5, always: false, size: 1, opacity: 0.78, rounding: 1, color: "primary", font: "", labels: {} };
const COLORES: [string, string][] = [["primary", "Principal"], ["secondary", "Secundario"], ["tertiary", "De acento"]];

export function Cambiador({ config, letras, paleta, poner }: { config: Config; letras: string[]; paleta: Palette; poner: (f: (d: Desk) => Patch<Desk>, texto?: string, clave?: string) => void }) {
  const d = config.desktop, b = { ...DE_FABRICA, ...d.switcherBar }, temas = guardado(d).themes.map((t) => t.name), salen = (d.switcher ?? []).filter((n) => temas.includes(n));
  const pon = (x: Partial<BarraEscritorios>, texto = "", clave = "") => poner(() => ({ switcherBar: x as BarraEscritorios }), texto, clave);
  if (!b.enabled) return <div className="vacio"><h2>No tienes la barra de escritorios</h2><p className="nota">Es la que cambia entre tus escritorios con un clic.</p>
    <button type="button" className="fuerte" onClick={() => pon({ enabled: true }, "Barra de escritorios: puesta.")}>Ponerla</button></div>;
  const elegir = (switcher: string[], texto: string) => poner((x) => ({ themes: guardado(x).themes, current: guardado(x).current, switcher }), texto);
  const vertical = b.side === "left" || b.side === "right", hex = b.color.startsWith("#");
  const dice = (n: string) => b.labels[n] ?? (n === "Juego" ? "Juegos" : n);
  return <div className="ajustes">
    <div className="fila todo"><h3>Qué escritorios salen</h3>
      <div className="botones-barra">{[...salen, ...temas.filter((n) => !salen.includes(n))].map((n) => {
        const i = salen.indexOf(n), esta = i >= 0;
        const pasar = (k: number) => { const s = [...salen]; [s[i], s[i + k]] = [s[i + k], s[i]]; elegir(s, `${n}: cambió de lugar.`); };
        return <div key={n} className="boton-barra" data-puesta={esta}>
          <input key={dice(n)} type="text" maxLength={24} aria-label={`Qué dice el botón de ${n}`} title={`Escritorio ${n}: escribe qué dice su botón`} defaultValue={dice(n)} disabled={!esta} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
            onBlur={(e) => { const t = e.target.value.trim(); if (t && t !== dice(n)) pon({ labels: { ...b.labels, [n]: t } }, `El botón de ${n} dice ${t}.`); else e.target.value = dice(n); }} />
          <span>{esta && <><button type="button" aria-label={`${n}: antes`} disabled={!i} onClick={() => pasar(-1)}>‹</button><button type="button" aria-label={`${n}: después`} disabled={i === salen.length - 1} onClick={() => pasar(1)}>›</button></>}
            <button type="button" onClick={() => elegir(esta ? salen.filter((x) => x !== n) : [...salen, n], `${n}: ${esta ? "quitado de" : "puesto en"} la barra.`)}>{esta ? "Quitar" : "Agregar"}</button></span></div>; })}</div></div>
    <div className="fila"><Fichas nombre="De qué lado sale" valor={b.side} opciones={[["top", "Arriba"], ["bottom", "Abajo"], ["left", "Izquierda"], ["right", "Derecha"]]} alMover={(side) => pon({ side: side as BarraEscritorios["side"] }, "La barra cambió de lado.")} />
      <Deslizador nombre={vertical ? "De arriba a abajo" : "De izquierda a derecha"} valor={Math.round(b.place * 100)} min={0} max={100} paso={1} unidad=" %" alMover={(v) => pon({ place: v / 100 }, "", "place")} />
      <Llave nombre="Siempre a la vista" valor={b.always} alMover={(always) => pon({ always }, always ? "La barra se queda a la vista." : "La barra sale al acercar el mouse.")} /></div>
    <div className="fila"><h3>Cómo se ve</h3>
      <Deslizador nombre="Tamaño" valor={Math.round(b.size * 100)} min={60} max={200} paso={5} unidad=" %" alMover={(v) => pon({ size: v / 100 }, "", "size")} />
      <Deslizador nombre="Qué tanto tapa el fondo" valor={Math.round(b.opacity * 100)} min={0} max={100} paso={1} unidad=" %" alMover={(v) => pon({ opacity: v / 100 }, "", "opacity")} />
      <Deslizador nombre="Esquinas redondas" valor={Math.round(b.rounding * 100)} min={0} max={200} paso={5} unidad=" %" alMover={(v) => pon({ rounding: v / 100 }, "", "rounding")} /></div>
    <div className="fila"><h3>Color del escritorio puesto</h3><div className="fichas">{COLORES.map(([id, n]) => <button key={id} type="button" aria-pressed={b.color === id} onClick={() => pon({ color: id })}><i style={{ background: paleta[id] }} />{n}</button>)}
      <button type="button" aria-pressed={hex} onClick={() => pon({ color: hex ? b.color : paleta[b.color] ?? "#c9a6ff" })}>Otro</button>{hex && <Color nombre="Color" valor={b.color} alMover={(color) => pon({ color }, "", "color")} />}</div>
      <div className="fichas"><button type="button" onClick={() => pon({ ...DE_FABRICA, labels: b.labels }, "Como venía.")}>Dejarla como venía</button>
        <button type="button" onClick={() => pon({ enabled: false }, "Barra quitada. Aquí mismo la puedes volver a poner.")}>Quitar la barra</button></div></div>
    <div className="fila todo"><h3>Letra</h3><Letras valor={b.font} letras={letras} texto={salen.slice(0, 2).map(dice).join("  ") || "Escritorios"} alMover={(font) => pon({ font }, font ? `Letra: ${font}.` : "La letra de siempre.")} /></div>
  </div>;
}
