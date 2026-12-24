// Moon · Construir · Música (2026-12-23, usuario: "el reloj y los demás widgets me deben dejar modificar su diseño con Construir de
// Moon"). El reloj, la lista y la letra son piezas del escritorio y se cambian como cualquier otra. Aquí va lo demás: el diseño, la luz
// y las piezas de Sona. Es el mismo archivo que cambia el engrane del escritorio (luna_vitrina.rs), así que se ve al momento.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Deslizador, Fichas, Llave } from "./ConstruirControles";

type Perfil = { fondo: string; letra: string; color: string; oscuro: number; letra_tam: number };
type Musica = {
  estilo: "disco" | "sona" | "vitrina"; disco: Perfil; sona: Perfil; vitrina: Perfil; pestana: string; onda: string; centro: string; luces: string; uso: string; barra: string;
  borde: boolean; reloj: boolean; lista: boolean; fuerza: number; grosor: number;
  sona_opaco: number; sona_radio: number; sona_texto: number; sona_menu: boolean; sona_buscador: boolean; sona_reproductor: boolean; mover: Record<string, number>;
};
type Cambio = Partial<Omit<Musica, "disco" | "sona" | "vitrina">> & { disco?: Partial<Perfil>; sona?: Partial<Perfil>; vitrina?: Partial<Perfil> };

/** Los de fábrica de `Ajustes::default` (luna_vitrina.rs), por si el archivo todavía no existe. */
const PERFIL: Perfil = { fondo: "videos", letra: "auto", color: "album", oscuro: 35, letra_tam: 100 };
const BASE: Musica = {
  estilo: "disco", disco: { ...PERFIL, fondo: "edits" }, sona: { ...PERFIL, letra: "izquierda" }, vitrina: { ...PERFIL, letra: "pez", oscuro: 15 },
  pestana: "letra", onda: "viva", centro: "letra", luces: "musica", uso: "auto", barra: "abajo", borde: true, reloj: true, lista: true, fuerza: 70, grosor: 50,
  sona_opaco: 82, sona_radio: 18, sona_texto: 100, sona_menu: true, sona_buscador: true, sona_reproductor: true, mover: {},
};
type Par = [string, string][];
const COLORES: Par = [["album", "Álbum"], ["fondo", "Wallpaper"], ["rosa", "Rosa"], ["rojo", "Rojo"], ["naranja", "Naranja"], ["verde", "Verde"], ["azul", "Azul"], ["morado", "Morado"]];
/** Las de luna_letra_estilos.rs, en su orden (una prueba de Luna revisa que sean las mismas). */
export const LETRAS = ["Editorial", "Cinta", "Neón", "Capitular", "Arco", "Órbita", "Estrofa", "Tinta", "Aparador", "Eco", "Bloques", "Contratiempo", "Persiana", "Terminal", "Rótulo",
  "Recorte", "Contorno", "Reflejo", "Cristal", "Vértice", "Cascada", "Prisma", "Multipista", "Cinemático", "Cartel partido", "Pliegue isométrico", "Túnel elástico", "Fanzine",
  "Pegatina luminosa", "Revista mixta"];
const PIEZAS: Par = [["buscador", "Buscador"], ["reproductor", "Reproductor"], ["cola", "Lista"], ["pantalla", "Resultados"], ["sonando", "Sonando"]];

const correr = (cambios?: Cambio, entero = false) => invoke<Partial<Musica>>("construir_musica", { cambios: cambios ?? null, entero });
let alAbrir: Partial<Musica> | null = null, tocada = false;
/** Cancelar la obra: Música como estaba al abrir Construir. */
export async function regresarMusica() {
  if (alAbrir && tocada) await correr(alAbrir as Cambio, true);
  alAbrir = null; tocada = false;
}

export function PanelMusica() {
  const [m, setM] = useState<Musica | null>(null), [falla, setFalla] = useState(""), [pieza, setPieza] = useState("buscador");
  const pendiente = useRef<Cambio>({}), reloj = useRef(0);
  const juntar = (a: Musica, c: Cambio): Musica => ({ ...a, ...c, disco: { ...a.disco, ...c.disco }, sona: { ...a.sona, ...c.sona }, vitrina: { ...a.vitrina, ...c.vitrina }, mover: { ...a.mover, ...c.mover } });
  const mandar = () => {
    const va = pendiente.current;
    pendiente.current = {};
    if (Object.keys(va).length) correr(va).then(() => setFalla("")).catch((e) => setFalla(String(e)));
  };
  useEffect(() => {
    correr().then((r) => { alAbrir ??= r; setM(juntar(BASE, r as Cambio)); }).catch((e) => setFalla(String(e)));
    return () => { window.clearTimeout(reloj.current); mandar(); };  // lo último que se movió también queda
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!m) return <p className="nota">{falla ? `No pude leer los ajustes de Música: ${falla}` : "Leyendo tu Música…"}</p>;

  const poner = (c: Cambio) => {
    tocada = true;
    setM((x) => x && juntar(x, c));
    const p = pendiente.current;
    pendiente.current = { ...p, ...c, ...(c.mover && { mover: { ...p.mover, ...c.mover } }),
      ...Object.fromEntries((["disco", "sona", "vitrina"] as const).filter((k) => c[k]).map((k) => [k, { ...p[k], ...c[k] }])) };
    window.clearTimeout(reloj.current);
    reloj.current = window.setTimeout(mandar, 80);
  };
  const p = m[m.estilo], suyo = (c: Partial<Perfil>) => poner({ [m.estilo]: c }), vitrina = m.estilo === "vitrina", sona = m.estilo === "sona";
  const lugar = (eje: "x" | "y") => m.mover[`${pieza}_${eje}`] ?? 0;
  const letras: Par = sona ? [["izquierda", "Izquierda"], ["centro", "Al centro"]]
    : [["auto", "Según el género"], ...(vitrina ? [["sube", "Renglones que suben"], ["pez", "Ojo de pez"]] as Par : []), ...LETRAS.map((x) => [x, x] as [string, string])];

  return <div className="ajustes">
    {falla && <p className="nota" role="status">No se pudo guardar: {falla}</p>}
    <div className="fila todo">
      <Fichas nombre="Diseño" valor={m.estilo} opciones={[["disco", "Disco"], ["sona", "Sona"], ["vitrina", "Vitrina"]]} alMover={(v) => poner({ estilo: v as Musica["estilo"] })} />
      <p className="nota">{vitrina ? "El reloj, la lista y la letra son piezas: tócalas en tu escritorio para cambiar su diseño, letra, color y lugar." : "El reloj y la lista son piezas del diseño Vitrina. Para verlos aquí, en cada uno usa «Qué muestra»."}</p></div>
    <Fichas nombre={sona ? "Mostrar" : "Detrás"} valor={p.fondo} opciones={sona ? [["album", "Canción"], ["videos", "Video"]] : [["videos", "Video"], ["edits", "Edit"], ["album", "Álbum"]]} alMover={(fondo) => suyo({ fondo })} />
    <div className="fila"><h3>Letra</h3>
      <div className="renglon"><span>Cómo se mueve</span><select aria-label="Cómo se mueve la letra" value={p.letra} onChange={(e) => suyo({ letra: e.target.value })}>{letras.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select></div>
      {m.estilo !== "disco" && <Deslizador nombre="Tamaño" valor={p.letra_tam} min={50} max={180} paso={5} unidad=" %" alMover={(letra_tam) => suyo({ letra_tam })} />}</div>
    {m.estilo !== "disco" && <><Fichas nombre="Color" valor={p.color} opciones={COLORES} alMover={(color) => suyo({ color })} />
      <div className="fila"><h3>Fondo</h3><Deslizador nombre="Oscurecer" valor={p.oscuro} min={0} max={80} paso={1} unidad=" %" alMover={(oscuro) => suyo({ oscuro })} /></div></>}
    {vitrina && <><Fichas nombre="Al centro" valor={m.centro} opciones={[["letra", "Letra"], ["portada", "Letra y portada"], ["albumes", "Álbumes"]]} alMover={(centro) => poner({ centro })} />
      <div className="fila"><h3>Se ve</h3><Llave nombre="Reloj" valor={m.reloj} alMover={(reloj) => poner({ reloj })} /><Llave nombre="Lista de canciones" valor={m.lista} alMover={(lista) => poner({ lista })} /></div>
      <div className="fila"><h3>Luz de la orilla</h3><Llave nombre="Encendida" valor={m.borde} alMover={(borde) => poner({ borde })} />
        {m.borde && <><Deslizador nombre="Fuerza" valor={m.fuerza} min={10} max={100} paso={1} unidad=" %" alMover={(fuerza) => poner({ fuerza })} />
          <Deslizador nombre="Grosor" valor={m.grosor} min={10} max={100} paso={1} unidad=" %" alMover={(grosor) => poner({ grosor })} /></>}</div></>}
    {sona && <><Fichas nombre="A la derecha" valor={m.pestana} opciones={[["letra", "Letra"], ["cola", "Lista"]]} alMover={(pestana) => poner({ pestana })} />
      <Fichas nombre="Onda" valor={m.onda} opciones={[["viva", "Viva"], ["quieta", "Quieta"]]} alMover={(onda) => poner({ onda })} /></>}
    <div className="fila"><h3>Buscador y reproductor</h3>
      <Deslizador nombre="Qué tan opacos" valor={m.sona_opaco} min={0} max={100} paso={1} unidad=" %" alMover={(sona_opaco) => poner({ sona_opaco })} />
      <Deslizador nombre="Esquinas" valor={m.sona_radio} min={0} max={46} paso={1} unidad=" px" alMover={(sona_radio) => poner({ sona_radio })} />
      <Deslizador nombre="Tamaño del texto" valor={m.sona_texto} min={70} max={160} paso={5} unidad=" %" alMover={(sona_texto) => poner({ sona_texto })} />
      <Llave nombre="Buscador" valor={m.sona_buscador} alMover={(sona_buscador) => poner({ sona_buscador })} />
      <Llave nombre="Reproductor" valor={m.sona_reproductor} alMover={(sona_reproductor) => poner({ sona_reproductor })} />
      <Llave nombre="Inicio, Explorar, Biblioteca…" valor={m.sona_menu} alMover={(sona_menu) => poner({ sona_menu })} /></div>
    <div className="fila"><h3>Moverlos</h3><div className="fichas">{PIEZAS.map(([id, n]) => <button key={id} type="button" aria-pressed={pieza === id} onClick={() => setPieza(id)}>{n}</button>)}</div>
      <Deslizador nombre="A los lados" valor={lugar("x")} min={-90} max={90} paso={1} alMover={(v) => poner({ mover: { [`${pieza}_x`]: v } })} />
      <Deslizador nombre="Hacia abajo" valor={lugar("y")} min={-90} max={90} paso={1} alMover={(v) => poner({ mover: { [`${pieza}_y`]: v } })} />
      <div className="fichas"><button type="button" onClick={() => poner({ mover: Object.fromEntries(Object.keys(m.mover).map((k) => [k, 0])) })}>Todos a su lugar</button></div></div>
    <Fichas nombre="Barra musical (al trabajar o jugar)" valor={m.barra} opciones={[["abajo", "Abajo"], ["arriba", "Arriba"], ["izquierda", "Izquierda"], ["derecha", "Derecha"], ["no", "Sin barra"]]} alMover={(barra) => poner({ barra })} />
    <Fichas nombre="Cuánto usa de la PC" valor={m.uso} opciones={[["auto", "Según lo que hagas"], ["completo", "Todo siempre"], ["audio", "Solo audio"]]} alMover={(uso) => poner({ uso })} />
    <Fichas nombre="Luces con música" valor={m.luces} opciones={[["musica", "Siguen la música"], ["pantalla", "Siguen la pantalla"]]} alMover={(luces) => poner({ luces })} />
  </div>;
}
