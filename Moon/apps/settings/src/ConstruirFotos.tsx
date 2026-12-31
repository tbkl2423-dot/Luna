// Moon · Construir (2026-12-22, usuario: "no salen los diseños de los widgets, las fuentes no salen como son"): las vistas
// previas las dibuja Moon con el mismo código del escritorio (apps/shell/src/app/estudio.rs). Aquí se piden por tandas y se
// guardan; mientras llega la foto, o si Moon no contesta, sale el dibujo aproximado.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { invoke } from "@tauri-apps/api/core";
import type { Config, DeskWidget } from "./config";

export type Pide = { widgets?: DeskWidget[]; w: number; h: number; letra?: string; boton?: Config["bar"]["userButton"]; texto?: string; ancho: number };

const hechas = new Map<string, string | null>(), esperan = new Map<string, (() => void)[]>();
const oyen = new Set<() => void>();
let ocupada = false, fallas = 0, version = 0;

async function atender() {
  if (ocupada) return;
  ocupada = true;
  await new Promise((r) => setTimeout(r, 20));  // junta lo que se pide al mismo tiempo
  while (esperan.size) {
    const claves = [...esperan.keys()].slice(0, 8), avisos = claves.flatMap((k) => esperan.get(k) ?? []), de = version;
    claves.forEach((k) => esperan.delete(k));
    let fotos: (string | null)[] = [];
    if (fallas < 2) {
      try { fotos = await invoke<(string | null)[]>("construir_disenos", { fotos: claves.map((k) => JSON.parse(k) as Pide) }); fallas = 0; } catch { fallas += 1; }
    }
    // Si los colores cambiaron mientras tanto, esa foto ya no vale: quien la pidió la vuelve a pedir.
    if (de === version) claves.forEach((k, i) => hechas.set(k, fotos[i] ?? null));
    for (const k of hechas.keys()) { if (hechas.size <= 400) break; hechas.delete(k); }
    avisos.forEach((f) => f());
  }
  ocupada = false;
}

/** Cambió cómo se ve todo (colores, fondo, letra): se vuelven a pedir. */
export function refrescarFotos() {
  version += 1; fallas = 0; hechas.clear();
  oyen.forEach((f) => f());
}

/** Una foto hecha por Moon; `children` es lo que se ve si no la hay. */
export function Foto({ pide, children, clase = "mini" }: { pide: Pide | null; children?: ReactNode; clase?: string }) {
  const clave = pide ? JSON.stringify(pide) : "", [src, setSrc] = useState<string | null>(hechas.get(clave) ?? null), [vez, setVez] = useState(version);
  useEffect(() => { const f = () => setVez(version); oyen.add(f); return () => { oyen.delete(f); }; }, []);
  useEffect(() => {
    let vivo = true;
    if (!clave) { setSrc(null); return; }
    if (hechas.has(clave)) { setSrc(hechas.get(clave) ?? null); return; }
    // Se queda la foto de antes hasta que llega la nueva; con un deslizador solo se pide la última.
    const reloj = window.setTimeout(() => {
      const llega = () => { if (vivo && hechas.has(clave)) setSrc(hechas.get(clave) ?? null); };
      esperan.set(clave, [...(esperan.get(clave) ?? []), llega]);
      void atender();
    }, src ? 250 : 0);
    return () => { vivo = false; window.clearTimeout(reloj); };
  }, [clave, vez]);  // eslint-disable-line react-hooks/exhaustive-deps
  return src ? <img className={`${clase} foto`} src={src} alt="" draggable={false} /> : <>{children ?? <span className={clase} />}</>;
}

/** Estas llevan su propio estado y Moon no las fotografía: se quedan con su dibujo. */
export const conFoto = (w: DeskWidget) => !["luna_disco", "luna_genero", "liquido"].includes(w.style);

/** La pieza sola, centrada en una tarjeta de 14 × 9. */
export function fotoDe(w: DeskWidget): Pide | null {
  if (!conFoto(w)) return null;
  const h = Math.max(w.height + 32, ((w.width + 32) * 9) / 14), ancho = (h * 14) / 9;
  return { widgets: [{ ...w, screen: 0, x: (1 - w.width / ancho) / 2, y: (1 - w.height / h) / 2 }], w: ancho, h, ancho: 320 };
}
/** Un escritorio completo; `null` si lleva algo que Moon no fotografía. */
export const fotoEscritorio = (ws: DeskWidget[], W: number, H: number, nitido = false): Pide | null =>
  (ws.length && ws.every(conFoto) ? { widgets: ws.filter((w) => !w.screen), w: W, h: H, ancho: nitido ? 560 : 360, ...(nitido ? { nitido } : {}) } : null);

const TANDA = 24;
/** Todas las letras de la PC, cada una escrita con ella misma. */
export function Letras({ valor, letras, alMover, texto, deSiempre = "La de siempre" }:
  { valor: string; letras: string[]; alMover: (letra: string) => void; texto: string; deSiempre?: string | null }) {
  const [busca, setBusca] = useState(""), [cuantas, setCuantas] = useState(TANDA);
  const lista = useMemo(() => {
    const q = busca.trim().toLowerCase(), todas = [...new Set([...(valor ? [valor] : []), ...letras])];
    return [...(deSiempre !== null && !q ? [""] : []), ...todas.filter((l) => !q || l.toLowerCase().includes(q))];
  }, [busca, letras, valor, deSiempre]);
  return <div className="letras">
    <input type="search" value={busca} placeholder={`Buscar entre ${letras.length} letras`} aria-label="Buscar una letra" onChange={(e) => { setBusca(e.target.value); setCuantas(TANDA); }} />
    {lista.length === 0 && <p className="nota">No tienes una letra con ese nombre.</p>}
    <div className="muestrario">{lista.slice(0, cuantas).map((l) => <button key={l || "-"} type="button" aria-pressed={valor === l} title={l || (deSiempre ?? "")} onClick={() => alMover(l)}>
      <Foto clase="escrita" pide={{ letra: l, texto, w: 220, h: 44, ancho: 440 }}><span className="escrita" style={{ fontFamily: l ? `"${l}"` : "Rubik" }}>{texto}</span></Foto>
      <small>{l || deSiempre}</small></button>)}</div>
    {lista.length > cuantas && <button type="button" className="suave" onClick={() => setCuantas(cuantas + TANDA)}>Ver más letras ({lista.length - cuantas})</button>}
  </div>;
}
