// Moon · Construir: los controles de la tira (deslizador con número, interruptor, color y opciones).
import { useEffect, useState } from "react";

const redondo = (v: number) => Math.round(v * 1000) / 1000;

/** Un deslizador con su número: se arrastra o se escribe el valor exacto. `sinTope`: escrito puede pasar de `max`. */
export function Deslizador({ nombre, valor, min, max, paso, unidad = "", sinTope = false, alMover }:
  { nombre: string; valor: number; min: number; max: number; paso: number; unidad?: string; sinTope?: boolean; alMover: (v: number) => void }) {
  const [texto, setTexto] = useState(String(redondo(valor)));
  useEffect(() => setTexto(String(redondo(valor))), [valor]);
  const dejar = () => {
    const v = Number(texto);
    if (texto.trim() === "" || !Number.isFinite(v)) setTexto(String(redondo(valor)));
    else { const va = Math.min(Math.max(v, min), sinTope ? Infinity : max); setTexto(String(redondo(va))); if (redondo(va) !== redondo(valor)) alMover(va); }
  };
  return <div className="desliza"><span>{nombre}</span>
    <input type="range" aria-label={nombre} min={min} max={max} step={paso} value={valor} onChange={(e) => alMover(Number(e.target.value))} />
    <label><input type="text" inputMode="decimal" aria-label={`${nombre}, número`} value={texto} onChange={(e) => setTexto(e.target.value)} onBlur={dejar}
      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />{unidad}</label></div>;
}

export function Llave({ nombre, valor, alMover }: { nombre: string; valor: boolean; alMover: (v: boolean) => void }) {
  return <div className="renglon"><span>{nombre}</span><button type="button" className="llave" role="switch" aria-checked={valor} aria-label={nombre} onClick={() => alMover(!valor)}><i /></button></div>;
}

export function Color({ nombre, valor, alMover }: { nombre: string; valor: string; alMover: (v: string) => void }) {
  return <input type="color" aria-label={nombre} title={nombre} value={valor} onChange={(e) => alMover(e.target.value)} />;
}

/** Opciones de las que se elige una. */
export function Fichas({ nombre, valor, opciones, alMover }: { nombre: string; valor: string; opciones: [id: string, texto: string][]; alMover: (v: string) => void }) {
  return <div className="fila"><h3>{nombre}</h3><div className="fichas">{opciones.map(([id, n]) => <button key={id} type="button" aria-pressed={valor === id} onClick={() => alMover(id)}>{n}</button>)}</div></div>;
}
