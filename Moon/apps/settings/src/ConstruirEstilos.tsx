// Moon · Construir: los estilos que Moon (Ollama) piensa para cada pieza, inspirados en el fondo, para combinarlos (2026-12-30).
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { invoke } from "@tauri-apps/api/core";
import type { DeskWidget } from "./config";
import { mueble } from "./ConstruirPiezas";
import { conEstilo, puestoEstilo, type Estilo } from "./construirEstilo";

type Respuesta = { tipo: string; texto?: string; fondo?: string; estilos?: Estilo[]; generados?: number; haciendo?: boolean };
const dice = (e: unknown) => (e instanceof Error ? e.message : String(e));
const pedir = async (...args: string[]) => {
  const r = await invoke<Respuesta>("luna_construir", { args });
  if (r.tipo === "error") throw new Error(r.texto);
  return r;
};
/** Las que llenan la pantalla o salen solas de una orilla no son un estilo. */
const formasDe = (kind: string) => (mueble(kind)?.disenos ?? []).filter((x) => !x.id.startsWith("luna_") && x.id !== "liquido");
/** Las piezas para las que ya se pidieron estilos desde que se abrió Construir, por fondo. */
const pedidas = new Set<string>();

export function EstilosMoon({ sel, fondo, mini, poner }: { sel: DeskWidget; fondo: string; mini: (w: DeskWidget) => ReactNode; poner: (w: DeskWidget, texto: string) => void }) {
  const [r, setR] = useState<Respuesta | null>(null), [pensando, setPensando] = useState(false), [falla, setFalla] = useState("");
  const vivo = useRef(true), kind = sel.kind;
  const leer = useCallback(() => pedir("estilos", kind).then((x) => { if (vivo.current) setR(x); return x; }), [kind]);
  const mas = useCallback(() => {
    setPensando(true); setFalla("");
    pedir("mas_estilos", kind, JSON.stringify(Object.fromEntries(formasDe(kind).map((x) => [x.id, x.nombre])))).then((x) => vivo.current && setR(x))
      .catch((e) => vivo.current && setFalla(dice(e))).finally(() => vivo.current && setPensando(false));
  }, [kind]);
  useEffect(() => {
    vivo.current = true;
    leer().then((x) => {
      const clave = `${x.fondo}|${kind}`;
      if (vivo.current && x.fondo && !x.generados && !x.haciendo && !pedidas.has(clave)) { pedidas.add(clave); mas(); }
    }).catch((e) => vivo.current && setFalla(dice(e)));
    return () => { vivo.current = false; };
  }, [kind, fondo, leer, mas]);
  const haciendo = pensando || !!r?.haciendo;
  useEffect(() => {  // van saliendo de tres en tres
    if (!haciendo) return;
    const t = window.setInterval(() => void leer().catch(() => undefined), 3000);
    return () => window.clearInterval(t);
  }, [haciendo, leer]);

  if (r && !r.fondo) return <p className="nota">Pon un fondo de pantalla y Moon te dará estilos inspirados en él.</p>;
  const forma = (id: string) => mueble(kind)?.disenos.find((x) => x.id === id), estilos = r?.estilos ?? [];
  return <div className="fila"><h3>Estilos de Moon para tu fondo</h3>
    <div className="estante">{estilos.map((e, i) => { const w = conEstilo(sel, e, forma);
      return <button key={i} type="button" className="articulo" title={e.texto} aria-pressed={puestoEstilo(sel, e)} onClick={() => poner(w, `${e.nombre}: puesto en esta pieza. Las demás se quedan como están.`)}>{mini(w)}<strong>{e.nombre}</strong><small>{e.texto}</small></button>; })}</div>
    {falla && <p className="nota" role="status">No pude pensar más estilos: {falla}</p>}
    {haciendo ? <p className="nota" role="status">Moon está pensando más estilos para esta pieza. Van apareciendo aquí.</p>
      : <div className="fichas"><button type="button" disabled={!r} onClick={mas}>Más estilos</button></div>}</div>;
}
