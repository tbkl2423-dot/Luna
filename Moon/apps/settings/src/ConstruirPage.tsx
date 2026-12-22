// Moon · Construir (2026-12-21, usuario: "que los cambios de diseño sean interactivos, como si estuviera construyendo una casa
// de los Sims: que me diga qué puedo cambiar, cómo cambia, dónde lo puedo poner... con diseños ya establecidos").
//
// El plano es la pantalla a escala. Se elige una casa completa o una pieza del catálogo, el plano marca dónde cabe y se coloca.
// Nada llega al escritorio hasta «Terminar y fijar»: ahí Luna guarda los ajustes como lo nuevo fijo, Moon traba las piezas
// (desktop.locked) y el conjunto queda guardado como «Mi escritorio». Siempre se puede regresar a como estaba.
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as Puntero } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listFonts, loadWallpaperPreview, logoPreview, pickBackground, pickImage, schemePreview, VARIANTS, type Config, type DeskWidget, type Entry, type Palette, type Patch } from "./config";
import { PRESETS } from "./DesktopThemes";
import { diseno, mueble, MUEBLES, muestra, PARTES, Pieza, type Diseno, type Mueble } from "./ConstruirPiezas";
import { Barra, CASAS_LUNA, demas, EN_BARRA, GRUPOS_AJUSTES, leer, LISTAS, Marco, nombreDe, PALABRAS, parche, puesta, seccionDe, type Ajustes, type Lado } from "./ConstruirAjustes";
import "./construir.css";

/** fondo: el que se eligió aquí; "" = el que ya está puesto. */
type Plan = { piezas: DeskWidget[]; a: Ajustes; fondo: string };
type Fondo = { nombre: string; ruta: string; tipo: "imagen" | "video"; mini: string };
type Respuesta = { tipo: string; texto?: string; antes?: string; video?: string; fondos?: Fondo[] };
const pedir = async (...args: string[]) => {
  const r = await invoke<Respuesta>("luna_construir", { args });
  if (r.tipo === "error") throw new Error(r.texto);
  return r;
};
type Caja = { x: number; y: number; w: number; h: number };
type Props = { config: Config; change: (patch: Patch<Config>) => void };

const MARGEN = 24, IMAN = 14, BARRA = 64;
const CASAS: Record<string, [string, string]> = {
  minimal: ["Minimalista", "Un reloj grande y un reproductor pequeño"], neon: ["Neón", "Colores vivos y letras que brillan"],
  editorial: ["Revista", "Letra elegante, portada tipo póster y calendario"], zen: ["Zen", "Tonos calmados, reloj de manecillas y la letra"],
  retro: ["Retro", "Un vinilo y notas a mano"], cyber: ["Cyber 3D", "Piezas inclinadas en 3D"], studio: ["Estudio", "Calendario, notas y uso del equipo"],
};
const TONOS: Record<string, [string, string]> = {
  tonalSpot: ["Suave", "Colores tranquilos de tu fondo"], vibrant: ["Vivo", "Los mismos colores, más fuertes"],
  expressive: ["Expresivo", "Mezcla colores distintos"], neutral: ["Neutro", "Casi gris, con un toque de color"],
  monochrome: ["Blanco y negro", "Sin color"], fidelity: ["Fiel", "Lo más parecido a tu fondo"], content: ["Del fondo", "Toma el color principal del fondo"],
  rainbow: ["Arcoíris", "Fondo gris y acentos de colores"], fruitSalad: ["Frutal", "Dos colores muy distintos"],
};
const COLORES: [string, string][] = [["primary", "Principal"], ["secondary", "Secundario"], ["tertiary", "De acento"]];
const FONDOS: [string, string, string][] = [["glass", "Vidrio", "Deja ver el fondo borroso"], ["solid", "Sólido", "Se lee mejor"], ["none", "Sin fondo", "Solo la pieza"]];
const LETRAS: [string, string][] = [["", "Normal"], ["Bahnschrift", "Bahnschrift"], ["Georgia", "Georgia"], ["Impact", "Impact"], ["Consolas", "Consolas"], ["Segoe Print", "A mano"], ["Gabriola", "Gabriola"]];
const TAMANOS: [string, number][] = [["Chico", 0.8], ["Normal", 1], ["Grande", 1.3]];
const LUGARES = ["Arriba a la izquierda", "Arriba al centro", "Arriba a la derecha", "A la izquierda", "Al centro", "A la derecha", "Abajo a la izquierda", "Abajo al centro", "Abajo a la derecha"];

const nueva = (m: Mueble, dis: Diseno): DeskWidget => ({
  kind: m.kind, style: dis.id, color: "primary", background: m.detras || m.kind === "luna_reloj" || m.kind === "lyrics" || dis.id === "luna_disco" ? "none" : "glass",
  screen: 0, x: 0, y: 0, width: dis.medida[0], height: dis.medida[1], text: "", parts: [], font: "", tilt: 0,
});
const entre = (v: number, a: number, b: number) => Math.min(Math.max(v, a), Math.max(a, b));
const choca = (a: Caja, b: Caja) => a.x < b.x + b.w - 1 && b.x < a.x + a.w - 1 && a.y < b.y + b.h - 1 && b.y < a.y + a.h - 1;
const igual = (a: Plan, b: Plan) => JSON.stringify(a) === JSON.stringify(b);
const GUARDADO = "moon.construir.antes", MIO = "Mi escritorio";

export function ConstruirPage({ config, change }: Props) {
  const W = window.screen.width || 1920, H = window.screen.height || 1080;
  const real: Plan = useMemo(() => ({ piezas: config.desktop?.widgets ?? [], a: leer(config), fondo: "" }), [config]);

  const [historia, setHistoria] = useState<Plan[]>([real]);
  const [paso, setPaso] = useState(0);
  const plan = historia[paso];
  const lado = plan.a["bar.side"] as Lado, fija = !!plan.a["bar.persistent"];
  const suelo: Caja = useMemo(() => {  // una barra que se esconde no quita lugar
    const b = fija ? BARRA : 0;
    return { x: MARGEN + (lado === "left" ? b : 0), y: MARGEN + (lado === "top" ? b : 0),
      w: W - 2 * MARGEN - (lado === "left" || lado === "right" ? b : 0), h: H - 2 * MARGEN - (lado === "top" || lado === "bottom" ? b : 0) };
  }, [W, H, lado, fija]);
  const [grupo, setGrupo] = useState("Casas");
  const [mueveBarra, setMueveBarra] = useState<Lado | null>(null);
  const [tipo, setTipo] = useState<string | null>(null);
  const [elegida, setElegida] = useState<number | null>(null);
  const [mano, setMano] = useState<DeskWidget | null>(null);       // pieza del catálogo por colocar
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const [arrastre, setArrastre] = useState<{ i: number; dx: number; dy: number; x: number; y: number; movido: boolean } | null>(null);
  const [estira, setEstira] = useState<{ i: number; w: number; h: number } | null>(null);
  const [fondos, setFondos] = useState<Fondo[] | null>(null);
  const [minis, setMinis] = useState<Record<string, string>>({});
  const [letras, setLetras] = useState<string[]>([]);
  const [prueba, setPrueba] = useState<{ plan: Plan; dice: string } | null>(null);  // se ve al pasar el mouse, sin elegir
  const [antes, setAntes] = useState(false);
  const [aviso, setAviso] = useState("");
  const [paleta, setPaleta] = useState<Palette>({});
  const [fondo, setFondo] = useState<string | null>(null);
  const plano = useRef<SVGSVGElement>(null);

  useEffect(() => { loadWallpaperPreview().then(setFondo); }, []);
  // Si el escritorio cambió desde fuera (Luna, otro modo) y aquí no hay nada empezado, el plano lo sigue.
  useEffect(() => { setHistoria((h) => (h.length === 1 && !igual(h[0], real) ? [real] : h)); }, [real]);

  useEffect(() => {
    if (grupo === "Todo lo demás" && !letras.length) listFonts().then(setLetras).catch(() => undefined);
    if (grupo !== "Fondo" || fondos) return;
    let vivo = true;
    pedir("fondos").then(async (r) => {
      if (vivo) setFondos(r.fondos ?? []);
      for (const x of r.fondos ?? []) { const d = await logoPreview(x.mini).catch(() => null); if (!vivo) return; if (d) setMinis((m) => ({ ...m, [x.ruta]: d })); }
    }).catch((e) => { if (vivo) { setFondos([]); setAviso(`No pude leer tus fondos: ${e instanceof Error ? e.message : String(e)}`); } });
    return () => { vivo = false; };
  }, [grupo]);  // eslint-disable-line react-hooks/exhaustive-deps
  const visto: Plan = antes ? real : prueba?.plan ?? (mueveBarra ? { ...plan, a: { ...plan.a, "bar.side": mueveBarra } } : plan);
  const { "theme.mode": modo, "theme.source": origen, "theme.sourceColor": propio, "theme.variant": tono } = visto.a as Record<string, string>;
  useEffect(() => {
    let vivo = true;
    schemePreview({ mode: modo, source: origen, sourceColor: propio, variant: tono } as Config["theme"]).then((p) => vivo && setPaleta(p)).catch(() => undefined);
    return () => { vivo = false; };
  }, [modo, origen, propio, tono]);

  const poner = useCallback((p: Plan, dice = "") => {
    setPrueba(null);
    setAviso(dice);
    if (igual(p, plan)) return;
    setHistoria((h) => [...h.slice(0, paso + 1), p].slice(-60));
    setPaso(Math.min(paso + 1, 59));
  }, [plan, paso]);

  // ------------------------------------------------------------ dónde cabe
  const caja = useCallback((w: DeskWidget): Caja => ({ x: w.x * W, y: w.y * H, w: w.width, h: w.height }), [W, H]);
  const estorba = useCallback((c: Caja, w: DeskWidget, sin: number | null) => {
    if (mueble(w.kind)?.detras) return undefined;  // el visualizador va detrás de las demás
    return plan.piezas.find((o, i) => i !== sin && o.screen === 0 && !mueble(o.kind)?.detras && choca(c, caja(o)));
  }, [plan, caja]);
  const lugares = useCallback((w: DeskWidget, sin: number | null) => LUGARES.map((nombre, i) => {
    const x = suelo.x + [0, (suelo.w - w.width) / 2, suelo.w - w.width][i % 3], y = suelo.y + [0, (suelo.h - w.height) / 2, suelo.h - w.height][Math.floor(i / 3)];
    const c = { x, y, w: w.width, h: w.height };
    return { nombre, c, libre: w.width <= suelo.w && w.height <= suelo.h && !estorba(c, w, sin) };
  }), [suelo, estorba]);
  /** Se pega a las orillas, al centro y a las otras piezas. */
  const iman = useCallback((x: number, y: number, w: DeskWidget, sin: number | null) => {
    const otras = plan.piezas.filter((o, i) => i !== sin && o.screen === 0).map(caja);
    const pega = (v: number, puntos: number[]) => puntos.reduce((m, p) => (Math.abs(p - v) < Math.min(IMAN, Math.abs(m - v) || IMAN) ? p : m), v + IMAN) as number;
    const cerca = (v: number, puntos: number[]) => { const p = pega(v, puntos); return Math.abs(p - v) < IMAN ? p : v; };
    const px = [suelo.x, suelo.x + suelo.w - w.width, (W - w.width) / 2, ...otras.flatMap((o) => [o.x, o.x + o.w - w.width, o.x + o.w + 16, o.x - w.width - 16])];
    const py = [suelo.y, suelo.y + suelo.h - w.height, (H - w.height) / 2, ...otras.flatMap((o) => [o.y, o.y + o.h - w.height, o.y + o.h + 16, o.y - w.height - 16])];
    return { x: cerca(entre(x, suelo.x, suelo.x + suelo.w - w.width), px), y: cerca(entre(y, suelo.y, suelo.y + suelo.h - w.height), py) };
  }, [plan, caja, suelo, W, H]);
  const punto = (e: Puntero | PointerEvent) => {
    const m = plano.current?.getScreenCTM()?.inverse();
    if (!m) return { x: 0, y: 0 };
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m);
    return { x: p.x, y: p.y };
  };

  const colocar = (w: DeskWidget, x: number, y: number, donde = "") => {
    const c = { x, y, w: w.width, h: w.height }, o = estorba(c, w, null);
    if (o) { setAviso(`Ahí ya está ${mueble(o.kind)?.nombre ?? "otra pieza"}. Elige un lugar verde.`); return; }
    const pieza = { ...w, x: x / W, y: y / H };
    const piezas = mueble(w.kind)?.detras ? [pieza, ...plan.piezas] : [...plan.piezas, pieza];
    poner({ ...plan, piezas }, `Colocaste ${mueble(w.kind)?.nombre}${donde ? ` · ${donde.toLowerCase()}` : ""}.`);
    setMano(null);
    setElegida(mueble(w.kind)?.detras ? 0 : piezas.length - 1);
  };
  const tomar = (m: Mueble, dis: Diseno) => { setElegida(null); setPrueba(null); setAviso(""); setCursor(null); setMano(nueva(m, dis)); };

  const conAjuste = useCallback((pone: Ajustes): Plan => ({ ...plan, a: { ...plan.a, ...pone } }), [plan]);
  /** La barra se arrastra a la orilla más cercana. */
  const tomarBarra = (e: Puntero) => {
    if (mano || antes || terminado) return;
    e.stopPropagation();
    setElegida(null); setAviso(""); setGrupo("Barra"); setTipo(null);
    let va = lado;
    const mover = (m: PointerEvent) => {
      const p = punto(m), d: [Lado, number][] = [["left", p.x / W], ["right", 1 - p.x / W], ["top", p.y / H], ["bottom", 1 - p.y / H]];
      va = d.sort((x, y) => x[1] - y[1])[0][0];
      setMueveBarra(va);
    };
    const soltar = () => {
      window.removeEventListener("pointermove", mover); window.removeEventListener("pointerup", soltar);
      setMueveBarra(null);
      if (va !== lado) poner(conAjuste({ "bar.side": va }), "Moviste la barra.");
    };
    window.addEventListener("pointermove", mover); window.addEventListener("pointerup", soltar);
  };

  const conCambio = useCallback((i: number, c: Partial<DeskWidget>): Plan => {
    const w = { ...plan.piezas[i], ...c };
    const x = entre(w.x * W, suelo.x, suelo.x + suelo.w - w.width), y = entre(w.y * H, suelo.y, suelo.y + suelo.h - w.height);
    // Solo se recorre si cambió de tamaño: una pieza que ya estaba en la orilla se queda ahí.
    const listo = c.width || c.height ? { ...w, x: x / W, y: y / H } : w;
    return { ...plan, piezas: plan.piezas.map((o, k) => (k === i ? listo : o)) };
  }, [plan, W, H, suelo]);
  const quitar = useCallback((i: number) => {
    const n = mueble(plan.piezas[i].kind)?.nombre ?? "La pieza";
    poner({ ...plan, piezas: plan.piezas.filter((_, k) => k !== i) }, `${n}: quitado. Puedes regresar con Deshacer.`);
    setElegida(null);
  }, [plan, poner]);
  const ir = useCallback((n: number) => { if (n >= 0 && n < historia.length) { setPaso(n); setElegida(null); setMano(null); setPrueba(null); setAviso(""); } }, [historia.length]);

  /** Estirar de la esquina: nunca más chica de lo que su diseño aguanta ni fuera de la pantalla. */
  const tomarEsquina = (e: Puntero, i: number) => {
    e.stopPropagation();
    const o = plan.piezas[i], min = diseno(o).minimo;
    let t = { i, w: o.width, h: o.height };
    const mover = (m: PointerEvent) => {
      const p = punto(m);
      t = { i, w: Math.round(entre(p.x - o.x * W, min[0], W - o.x * W)), h: Math.round(entre(p.y - o.y * H, min[1], H - o.y * H)) };
      setEstira(t);
    };
    const soltar = () => {
      window.removeEventListener("pointermove", mover); window.removeEventListener("pointerup", soltar);
      setEstira(null);
      const estorbo = estorba({ x: o.x * W, y: o.y * H, w: t.w, h: t.h }, o, i);
      if (estorbo) setAviso(`Topa con ${mueble(estorbo.kind)?.nombre ?? "otra pieza"}: la dejé como estaba.`);
      else poner({ ...plan, piezas: plan.piezas.map((v, k) => (k === i ? { ...v, width: t.w, height: t.h } : v)) }, `Ahora mide ${t.w} × ${t.h}.`);
    };
    window.addEventListener("pointermove", mover); window.addEventListener("pointerup", soltar);
  };

  // ------------------------------------------------------------ mouse y teclado
  useEffect(() => {
    if (!arrastre) return;
    const w = plan.piezas[arrastre.i];
    const mover = (e: PointerEvent) => {
      const p = punto(e), q = iman(p.x - arrastre.dx, p.y - arrastre.dy, w, arrastre.i);
      if (arrastre.movido || Math.hypot(p.x - arrastre.dx - arrastre.x, p.y - arrastre.dy - arrastre.y) > 8) setArrastre({ ...arrastre, ...q, movido: true });
    };
    const soltar = () => {
      setArrastre(null);
      if (!arrastre.movido) return;
      const o = estorba({ x: arrastre.x, y: arrastre.y, w: w.width, h: w.height }, w, arrastre.i);
      if (o) setAviso(`Ahí ya está ${mueble(o.kind)?.nombre ?? "otra pieza"}: la regresé a su lugar.`);
      else poner({ ...plan, piezas: plan.piezas.map((v, k) => (k === arrastre.i ? { ...v, x: arrastre.x / W, y: arrastre.y / H } : v)) }, "Movida.");
    };
    window.addEventListener("pointermove", mover);
    window.addEventListener("pointerup", soltar);
    return () => { window.removeEventListener("pointermove", mover); window.removeEventListener("pointerup", soltar); };
  }, [arrastre, plan, iman, estorba, poner, W, H]);
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select")) return;
      const k = e.key.toLowerCase();
      if (k === "escape") { setMano(null); setElegida(null); setPrueba(null); }
      else if (e.ctrlKey && k === "z") { e.preventDefault(); ir(paso - 1); }
      else if (e.ctrlKey && k === "y") { e.preventDefault(); ir(paso + 1); }
      else if (elegida !== null && k === "delete") quitar(elegida);
      else if (elegida !== null && k.startsWith("arrow")) {
        e.preventDefault();
        const n = e.shiftKey ? 40 : 8, o = plan.piezas[elegida];
        const x = entre(o.x * W + (k === "arrowleft" ? -n : k === "arrowright" ? n : 0), 0, W - o.width), y = entre(o.y * H + (k === "arrowup" ? -n : k === "arrowdown" ? n : 0), 0, H - o.height);
        if (!estorba({ x, y, w: o.width, h: o.height }, o, elegida)) poner({ ...plan, piezas: plan.piezas.map((v, i) => (i === elegida ? { ...v, x: x / W, y: y / H } : v)) }, "Movida.");
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [elegida, paso, ir, quitar, plan, poner, estorba, W, H]);

  // ------------------------------------------------------------ al escritorio
  const cambios = !igual(plan, real);
  const [guardado, setGuardado] = useState<Plan | null>(() => { try { return JSON.parse(localStorage.getItem(GUARDADO) ?? "null") as Plan | null; } catch { return null; } });
  /** Primero Luna aprende que esto es lo nuevo fijo (si no, su vigía regresaría lo de antes) y luego Moon lo pone. */
  const aplicar = async (p: Plan, fijo: boolean) => {
    const a = Object.fromEntries(Object.entries(p.a).filter(([r, v]) => JSON.stringify(v) !== JSON.stringify(real.a[r])));
    // El fondo va primero: es lo que puede fallar y así no queda nada a medias. Los videos los reproduce Moon, no Lively.
    const puesto = p.fondo ? await pedir("fondo", p.fondo) : null;
    if (Object.keys(a).length) await pedir("fijar", JSON.stringify(a));
    const ajustes = parche(a), otros = (config.desktop?.themes ?? []).filter((t) => t.name !== MIO);
    const mio = { name: MIO, widgets: p.piezas, arrange: (p.a["desktop.arrange"] ?? "free") as "free", hoverEffect: (p.a["desktop.hoverEffect"] ?? "lift") as "lift" };
    change({ ...ajustes, desktop: { ...ajustes.desktop, ...(puesto ? { liveWallpaper: puesto.video ?? "" } : {}), widgets: p.piezas, locked: fijo, themes: fijo ? [...otros, mio] : otros } });
    return puesto?.antes ?? "";
  };
  const [ocupado, setOcupado] = useState(false);
  const llevar = async (p: Plan, despues: Plan | null, fijo: boolean, dice: string) => {
    setOcupado(true); setElegida(null); setAviso("Poniéndolo en tu escritorio…");
    try {
      const fondoAntes = await aplicar(p, fijo);
      if (p.fondo) setFondo(minis[p.fondo] ?? fondo);
      if (despues && fondoAntes) despues = { ...despues, fondo: fondoAntes };
      if (despues) localStorage.setItem(GUARDADO, JSON.stringify(despues)); else localStorage.removeItem(GUARDADO);
      setGuardado(despues); setHistoria([{ ...p, fondo: "" }]); setPaso(0); setAviso(dice); setAbierta(false);
    } catch (e) { setAviso(`No se pudo, tu escritorio sigue igual. ${e instanceof Error ? e.message : String(e)}`); }
    setOcupado(false);
  };
  const fijo = !!config.desktop?.locked;
  const [abierta, setAbierta] = useState(false);
  const terminado = fijo && !abierta && !cambios;  // la obra se cierra: el plano solo se mira hasta «Volver a construir»
  const estrenar = () => llevar(plan, cambios ? real : guardado, true, "Terminado: tu escritorio quedó puesto y fijo.");
  const soltar = () => { change({ desktop: { locked: false } }); setAviso("Suelto: ya puedes mover las piezas directo en el escritorio."); setAbierta(true); };
  const regresar = () => guardado && llevar({ piezas: guardado.piezas, a: { ...real.a, ...guardado.a }, fondo: guardado.fondo ?? "" }, null, false, "Tu escritorio volvió a como estaba antes.");

  // ------------------------------------------------------------ lo que se ve
  const sel = elegida !== null ? plan.piezas[elegida] : null, selM = sel && mueble(sel.kind), selD = sel && diseno(sel);
  const sitios = mano ? lugares(mano, null) : arrastre?.movido ? lugares(plan.piezas[arrastre.i], arrastre.i) : [];
  const fantasma = mano && cursor ? iman(cursor.x - mano.width / 2, cursor.y - mano.height / 2, mano, null) : null;
  const mal = mano && fantasma ? estorba({ ...fantasma, w: mano.width, h: mano.height }, mano, null) : undefined;
  const guia = antes ? "Así está tu escritorio ahora." : prueba?.dice
    ?? (mano ? (sitios.some((s) => s.libre) ? `Toca un lugar verde para poner ${mueble(mano.kind)?.nombre}, o cualquier espacio libre. Esc para soltarlo.` : "No cabe en los lugares sugeridos: quita o achica una pieza, o busca un hueco.")
      : aviso || (terminado ? "Tu escritorio está terminado y fijo." : sel ? `${selM?.nombre ?? "Esta pieza"}: arrástrala para moverla, estírala de la esquina o cámbiala abajo.` : "Toca una pieza o la barra para cambiarla, o elige algo del catálogo."));
  const casas: { id: string; nombre: string; dice: string; plan: Plan }[] = [
    ...CASAS_LUNA.map((k) => ({ ...k, plan: { ...plan, piezas: k.piezas, a: { ...plan.a, ...k.a } } })),
    ...PRESETS.map((p) => ({ id: p.id, nombre: CASAS[p.id]?.[0] ?? p.id, dice: CASAS[p.id]?.[1] ?? "", plan: { ...plan, piezas: p.theme.widgets.filter((w) => w.kind !== "claude"), a: { ...plan.a, "theme.variant": p.variant } } })),
    ...(config.desktop?.themes ?? []).map((t) => ({ id: `mio-${t.name}`, nombre: t.name, dice: "Guardada por ti", plan: { ...plan, piezas: t.widgets } })),
  ];
  const grupos = ["Casas", "Fondo", "Barra", "Colores", ...new Set(MUEBLES.map((m) => m.grupo)), "Menús", "Marco y efectos", "Iconos", "Todo lo demás"];
  const barra = (plan.a["bar.entries"] as Entry[]) ?? [];
  const conBarra = (e: Entry[]) => conAjuste({ "bar.entries": e });
  const elegirFondo = async (x: Fondo) => {
    if (!minis[x.ruta]) { const d = await logoPreview(x.mini).catch(() => null); if (d) setMinis((m) => ({ ...m, [x.ruta]: d })); }
    poner({ ...plan, fondo: x.ruta }, `Fondo: ${x.nombre}.${plan.a["theme.source"] === "wallpaper" ? " Los colores se acomodan a él al terminar." : ""}`);
  };
  const otroFondo = async () => {
    const ruta = await pickBackground("Imágenes y videos");
    if (!ruta) return;
    try { const x = (await pedir("mini", ruta)).fondos?.[0]; if (x) await elegirFondo(x); }
    catch (e) { setAviso(`No pude abrir ese archivo: ${e instanceof Error ? e.message : String(e)}`); }
  };
  /** Un ajuste cualquiera, según lo que guarda. */
  const control = (r: string) => {
    const v = plan.a[r], n = nombreDe(r), pon = (x: unknown) => poner(conAjuste({ [r]: x }), `${n}: listo.`);
    const palabras = PALABRAS[r] ?? (r.startsWith("appearance.font.family") && r !== "appearance.font.family.material" && letras.length ? [...new Set([String(v), ...letras])].map((x) => [x, x] as [string, string]) : null);
    if (typeof v === "boolean") return <button type="button" className="llave" role="switch" aria-checked={v} aria-label={n} onClick={() => pon(!v)}><i /></button>;
    if (palabras) return <select aria-label={n} value={String(v)} onChange={(e) => pon(e.target.value)}>{palabras.map(([id, x]) => <option key={id} value={id}>{x}</option>)}</select>;
    if (r === "bar.logo") return <button type="button" onClick={() => void pickImage("Imágenes").then((x) => x && pon(x))}>Elegir imagen</button>;
    const num = typeof v === "number";
    return <input key={String(v)} type={num ? "number" : "text"} step="any" min={num ? 0 : undefined} aria-label={n} defaultValue={String(v)}
      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
      onBlur={(e) => { const x = num ? Number(e.target.value) : e.target.value; if (x !== v && (!num || (e.target.value !== "" && Number.isFinite(x)))) pon(x); }} />;
  };
  const lista = (r: string) => {
    const cosas = LISTAS[r].cosas, v = (plan.a[r] as (Entry | string)[]) ?? [], entradas = r === "bar.statusIcons";
    return <div key={r} className="fila todo"><h3>{LISTAS[r].nombre}</h3><div className="fichas">{Object.entries(cosas).map(([id, n]) => {
      const esta = entradas ? (v as Entry[]).some((e) => e.id === id && e.enabled) : (v as string[]).includes(id);
      const nuevo = entradas ? ((v as Entry[]).some((e) => e.id === id) ? (v as Entry[]).map((e) => (e.id === id ? { ...e, enabled: !esta } : e)) : [...v, { id, enabled: true }]) : esta ? v.filter((x) => x !== id) : [...v, id];
      return <button key={id} type="button" aria-pressed={esta} disabled={!entradas && esta && v.length === 1} onClick={() => poner(conAjuste({ [r]: nuevo }), `${n}: ${esta ? "quitado" : "puesto"}.`)}>{n}</button>; })}</div></div>;
  };
  const pasar = (i: number, d: number) => { const e = [...barra]; [e[i], e[i + d]] = [e[i + d], e[i]]; return e; };
  const abierto = tipo ? mueble(tipo) : null;
  const ver = (p: Plan, dice: string) => ({ onPointerEnter: () => setPrueba({ plan: p, dice }), onPointerLeave: () => setPrueba(null), onFocus: () => setPrueba({ plan: p, dice }), onBlur: () => setPrueba(null) });
  const mini = (w: DeskWidget) => <svg className="mini" viewBox={`-8 -8 ${w.width + 16} ${w.height + 16}`} aria-hidden="true"><Pieza w={w} palette={paleta} /></svg>;

  return (
    <div className="construir">
      <div className="obra">
        <p className={`guia${mal ? " mal" : ""}`} role="status">{mal ? `Ahí estorba ${mueble(mal.kind)?.nombre ?? "otra pieza"}.` : guia}</p>
        <div className="herramientas">
          <button type="button" onClick={() => ir(paso - 1)} disabled={!paso} title="Ctrl+Z">Deshacer</button>
          <button type="button" onClick={() => ir(paso + 1)} disabled={paso >= historia.length - 1} title="Ctrl+Y">Rehacer</button>
          <button type="button" aria-pressed={antes} disabled={!cambios} onClick={() => setAntes(!antes)}>{antes ? "Ver el nuevo" : "Ver el de ahora"}</button>
        </div>
      </div>

      <svg ref={plano} className={`plano${mano ? " colocando" : ""}${terminado ? " terminado" : ""}`} viewBox={`0 0 ${W} ${H}`} style={{ aspectRatio: `${W} / ${H}`, width: `min(100%, calc(62vh * ${W / H}))` }} role="group" aria-label="Plano de tu escritorio"
        onPointerMove={(e) => mano && setCursor(punto(e))} onPointerLeave={() => setCursor(null)}
        onPointerDown={() => !mano && setElegida(null)}
        onClick={(e) => { if (mano) { const p = punto(e as unknown as Puntero), q = iman(p.x - mano.width / 2, p.y - mano.height / 2, mano, null); colocar(mano, q.x, q.y); } }}>
        <defs><linearGradient id="noche" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#1d1730" /><stop offset="1" stopColor="#45307a" /></linearGradient></defs>
        <rect width={W} height={H} fill="url(#noche)" />
        {(visto.fondo ? minis[visto.fondo] : fondo) && <image href={(visto.fondo ? minis[visto.fondo] : fondo) ?? undefined} width={W} height={H} preserveAspectRatio="xMidYMid slice" />}
        {visto.piezas.map((o, i) => {
          if (o.screen !== 0) return null;
          const w = estira?.i === i ? { ...o, width: estira.w, height: estira.h } : o;
          const va = !antes && !prueba && arrastre?.i === i && arrastre.movido, x = va ? arrastre.x : w.x * W, y = va ? arrastre.y : w.y * H;
          const choque = va && estorba({ x, y, w: w.width, h: w.height }, w, i);
          return (
            <g key={i} transform={`translate(${x} ${y})`} className={`pieza${elegida === i && !antes && !prueba ? " elegida" : ""}${choque ? " choca" : ""}`}
              tabIndex={antes || prueba || mano || terminado ? -1 : 0} role="button" aria-label={`${mueble(w.kind)?.nombre ?? w.kind}, ${diseno(w).nombre}`}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setElegida(i); } }}
              onPointerDown={(e) => {
                if (mano || antes || terminado) return;
                e.stopPropagation();
                const p = punto(e);
                setElegida(i); setAviso(""); setArrastre({ i, dx: p.x - w.x * W, dy: p.y - w.y * H, x: w.x * W, y: w.y * H, movido: false });
              }}>
              <Pieza w={w} palette={paleta} />
              <rect className="marco" x={-6} y={-6} width={w.width + 12} height={w.height + 12} rx={26} />
              {elegida === i && !antes && !prueba && !mano && <circle className="esquina" cx={w.width} cy={w.height} r={20} onPointerDown={(e) => tomarEsquina(e, i)}><title>Estirar</title></circle>}
            </g>
          );
        })}
        <Marco a={visto.a} p={paleta} W={W} H={H} menus={grupo === "Menús" && !sel && !antes} />
        <g className={`barra${grupo === "Barra" && !sel && !antes ? " elegida" : ""}`} role="button" tabIndex={antes || prueba || mano || terminado ? -1 : 0} aria-label="Barra"
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setElegida(null); setGrupo("Barra"); } }} onPointerDown={tomarBarra}><Barra a={visto.a} p={paleta} W={W} H={H} /></g>
        {!antes && sitios.map((s) => s.libre && (
          <g key={s.nombre} className="lugar" transform={`translate(${s.c.x} ${s.c.y})`}
            onClick={(e) => { if (mano) { e.stopPropagation(); colocar(mano, s.c.x, s.c.y, s.nombre); } }}
            onPointerEnter={() => mano && setAviso(s.nombre)}>
            <title>{s.nombre}</title><rect width={s.c.w} height={s.c.h} rx={24} />
          </g>
        ))}
        {mano && fantasma && <g className={`fantasma${mal ? " choca" : ""}`} transform={`translate(${fantasma.x} ${fantasma.y})`}>
          <Pieza w={mano} palette={paleta} /><rect className="marco" x={-6} y={-6} width={mano.width + 12} height={mano.height + 12} rx={26} /></g>}
      </svg>

      <div className="estreno">
        {terminado
          ? <><button type="button" className="tonal-button" onClick={() => { setAbierta(true); setAviso(""); }}>Volver a construir</button>
            <button type="button" className="suave" onClick={soltar}>Soltar las piezas</button></>
          : <button type="button" className="tonal-button" disabled={ocupado || (!cambios && fijo)} onClick={estrenar}>Terminar y fijar</button>}
        {guardado && !cambios ? <button type="button" className="suave" disabled={ocupado} onClick={regresar}>Regresar al de antes</button> : null}
        <span>{cambios ? "Tu escritorio todavía no cambia." : terminado ? "Nada se mueve hasta que vuelvas a construir." : "Esto es lo que tienes ahora."}</span>
      </div>

      {terminado ? null : sel && selD && elegida !== null ? (
        <section className="cambiar" aria-label={`Qué puedes cambiar de ${selM?.nombre ?? "la pieza"}`}>
          <header><h2>{selM?.nombre ?? sel.kind}</h2><p>{selM?.que}</p>
            <button type="button" className="suave" onClick={() => quitar(elegida)}>Quitar</button>
            <button type="button" className="suave" onClick={() => setElegida(null)}>Volver al catálogo</button></header>
          {selM && selM.disenos.length > 1 && <div className="fila"><h3>Diseño</h3><div className="estante">
            {selM.disenos.map((dis) => {
              const p = conCambio(elegida, { style: dis.id, width: dis.medida[0], height: dis.medida[1] });
              return <button key={dis.id} type="button" className="articulo" aria-pressed={dis.id === selD.id} {...ver(p, `${dis.nombre}: ${dis.cambia.toLowerCase()}.`)}
                onClick={() => poner(p, `${dis.nombre}: ${dis.cambia.toLowerCase()}.`)}>{mini(p.piezas[elegida])}<strong>{dis.nombre}</strong><small>{dis.cambia}</small></button>;
            })}</div></div>}
          <div className="opciones">
            <div className="fila"><h3>Tamaño</h3><div className="fichas">{TAMANOS.map(([n, k]) => {
              const width = Math.round(Math.max(selD.medida[0] * k, selD.minimo[0])), height = Math.round(Math.max(selD.medida[1] * k, selD.minimo[1]));
              const p = conCambio(elegida, { width, height });
              return <button key={n} type="button" aria-pressed={Math.abs(sel.width - width) < 3 && Math.abs(sel.height - height) < 3} {...ver(p, `Tamaño ${n.toLowerCase()}: ${width} × ${height}.`)} onClick={() => poner(p, `Tamaño ${n.toLowerCase()}.`)}>{n}</button>;
            })}</div></div>
            <div className="fila"><h3>Color</h3><div className="fichas">{COLORES.map(([id, n]) => { const p = conCambio(elegida, { color: id });
              return <button key={id} type="button" aria-pressed={sel.color === id} {...ver(p, `Color ${n.toLowerCase()} de tu tema.`)} onClick={() => poner(p, `Color ${n.toLowerCase()}.`)}><i style={{ background: paleta[id] }} />{n}</button>; })}</div></div>
            <div className="fila"><h3>Fondo de la pieza</h3><div className="fichas">{FONDOS.map(([id, n, que]) => { const p = conCambio(elegida, { background: id });
              return <button key={id} type="button" aria-pressed={sel.background === id} {...ver(p, `${n}: ${que.toLowerCase()}.`)} onClick={() => poner(p, `${n}: ${que.toLowerCase()}.`)}>{n}</button>; })}</div></div>
            {selM?.letra && <div className="fila"><h3>Letra</h3><div className="fichas">{LETRAS.map(([id, n]) => { const p = conCambio(elegida, { font: id });
              return <button key={n} type="button" style={{ fontFamily: id || undefined }} aria-pressed={(sel.font || "") === id} {...ver(p, `Letra ${n}.`)} onClick={() => poner(p, `Letra ${n}.`)}>{n}</button>; })}</div></div>}
            <div className="fila"><h3>Inclinación</h3><div className="fichas">{([["Recta", 0, 0], ["A la izquierda", 22, 0], ["A la derecha", -22, 0], ["Hacia arriba", 0, 22], ["Hacia abajo", 0, -22]] as const).map(([n, tilt, tiltY]) => { const p = conCambio(elegida, { tilt, tiltY });
              return <button key={n} type="button" aria-pressed={sel.tilt === tilt && (sel.tiltY ?? 0) === tiltY} {...ver(p, `Inclinación: ${n.toLowerCase()}.`)} onClick={() => poner(p, `Inclinación: ${n.toLowerCase()}.`)}>{n}</button>; })}</div></div>
            {PARTES[sel.kind] && <div className="fila"><h3>Qué muestra</h3><div className="fichas">{PARTES[sel.kind].map(([id, n]) => { const ya = muestra(sel), esta = ya.includes(id), p = conCambio(elegida, { parts: esta ? ya.filter((x) => x !== id) : [...ya, id] });
              return <button key={id} type="button" aria-pressed={esta} disabled={esta && ya.length === 1} onClick={() => poner(p, `${n}: ${esta ? "oculto" : "a la vista"}.`)}>{n}</button>; })}</div></div>}
            {sel.kind === "music" && sel.style === "drip" && <div className="fila"><h3>Qué tan rápido escurre</h3><div className="fichas">{[["slow", "Lento"], ["normal", "Normal"], ["fast", "Rápido"]].map(([id, n]) => <button key={id} type="button" aria-pressed={(sel.drip ?? "normal") === id} onClick={() => poner(conCambio(elegida, { drip: id }), `Escurre ${n.toLowerCase()}.`)}>{n}</button>)}</div></div>}
          </div>
        </section>
      ) : (
        <section className="catalogo" aria-label="Catálogo">
          <div className="pestanas" role="tablist">{grupos.map((g) => <button key={g} type="button" role="tab" aria-selected={grupo === g} onClick={() => { setGrupo(g); setTipo(null); setMano(null); }}>{g === "Casas" ? "Escritorios completos" : g}</button>)}</div>
          {grupo === "Casas" ? <div className="estante">{casas.map((c) => (
            <button key={c.id} type="button" className="articulo ancho" {...ver(c.plan, `${c.nombre}: ${c.dice.toLowerCase()}.`)} onClick={() => { poner(c.plan, `${c.nombre} en el plano. Mueve o cambia lo que quieras.`); setMano(null); }}>
              <svg className="mini" viewBox={`0 0 ${W} ${H}`} aria-hidden="true"><rect width={W} height={H} fill="url(#noche)" />{c.plan.piezas.filter((w) => !w.screen).map((w, i) => <g key={i} transform={`translate(${w.x * W} ${w.y * H})`}><Pieza w={w} palette={paleta} /></g>)}<Barra a={c.plan.a} p={paleta} W={W} H={H} /></svg>
              <strong>{c.nombre}</strong><small>{c.dice}</small></button>))}</div>
          : grupo === "Fondo" ? <>
            <button type="button" className="suave" onClick={() => void otroFondo()}>Buscar una imagen o video en mi PC…</button>
            {fondos === null ? <p className="nota">Buscando imágenes y videos en tus carpetas…</p> : !fondos.length ? <p className="nota">No encontré imágenes ni videos en Videos, Imágenes, Descargas o Escritorio.</p>
              : <div className="estante">{fondos.map((x) => <button key={x.ruta} type="button" className="articulo ancho" aria-pressed={plan.fondo === x.ruta} title={x.ruta} onClick={() => void elegirFondo(x)}>
                {minis[x.ruta] ? <img className="mini" src={minis[x.ruta]} alt="" /> : <span className="mini" />}<strong>{x.nombre}</strong><small>{x.tipo === "video" ? "Animado" : "Imagen"}</small></button>)}</div>}</>
          : grupo === "Todo lo demás" ? <div className="ajustes">{[...new Set(demas(plan.a).map(seccionDe))].map((g) => <div key={g} className="fila"><h3>{g}</h3>
              {demas(plan.a).filter((r) => seccionDe(r) === g).map((r) => <div key={r} className="renglon"><span>{nombreDe(r)}</span>{control(r)}</div>)}</div>)}</div>
          : GRUPOS_AJUSTES[grupo] ? <div className="ajustes">
            {grupo === "Barra" && <div className="fila todo"><h3>Qué lleva la barra, en orden</h3><div className="fichas">{barra.map((e, i) => {
              const n = e.id === "spacer" ? "Espacio" : EN_BARRA[e.id] ?? e.id, p = conBarra(barra.map((x, k) => (k === i ? { ...x, enabled: !x.enabled } : x)));
              return <span key={i} className="ficha" data-puesta={e.enabled}>
                <button type="button" aria-label={`${n}: antes`} disabled={!i} onClick={() => poner(conBarra(pasar(i, -1)), `${n}: un lugar antes.`)}>‹</button>
                <button type="button" aria-pressed={e.enabled} {...ver(p, e.enabled ? `Quitar ${n} de la barra.` : `Poner ${n} en la barra.`)} onClick={() => poner(p, e.enabled ? `${n}: quitado de la barra.` : `${n}: puesto en la barra.`)}>{n}</button>
                <button type="button" aria-label={`${n}: después`} disabled={i === barra.length - 1} onClick={() => poner(conBarra(pasar(i, 1)), `${n}: un lugar después.`)}>›</button></span>; })}</div></div>}
            {GRUPOS_AJUSTES[grupo].map((t) => <div key={t.id} className="fila"><h3>{t.nombre}</h3><div className="fichas">{t.opciones.map((x) => { const p = conAjuste(x.pone);
              return <button key={x.nombre} type="button" aria-pressed={puesta(plan.a, x)} {...ver(p, `${t.nombre}: ${x.dice.toLowerCase()}.`)} onClick={() => poner(p, `${x.dice}.`)}>{x.nombre}</button>; })}
              {t.id === "origen" && plan.a["theme.source"] === "custom" && <input type="color" aria-label="Tu color" value={propio} onChange={(e) => poner(conAjuste({ "theme.sourceColor": e.target.value }), "Tu color.")} />}</div></div>)}
            {Object.keys(LISTAS).filter((r) => LISTAS[r].grupo === grupo).map(lista)}
            {grupo === "Colores" && <div className="fila todo"><h3>Combinación</h3><div className="estante">{VARIANTS.map((v) => { const [n, que] = TONOS[v], p = conAjuste({ "theme.variant": v });
              return <button key={v} type="button" className="articulo" aria-pressed={plan.a["theme.variant"] === v} {...ver(p, `${n}: ${que.toLowerCase()}.`)} onClick={() => poner(p, `${n}: ${que.toLowerCase()}.`)}>
                <Muestra tema={{ mode: plan.a["theme.mode"], source: plan.a["theme.source"], sourceColor: plan.a["theme.sourceColor"], variant: v } as Config["theme"]} /><strong>{n}</strong><small>{que}</small></button>; })}</div></div>}
          </div>
          : abierto && abierto.grupo === grupo ? <>
            <button type="button" className="suave" onClick={() => { setTipo(null); setMano(null); }}>← {grupo}</button>
            <div className="estante">{abierto.disenos.map((dis) => <button key={dis.id} type="button" className="articulo" aria-pressed={mano?.kind === abierto.kind && mano.style === dis.id} onClick={() => tomar(abierto, dis)}>{mini(nueva(abierto, dis))}<strong>{dis.nombre}</strong><small>{dis.cambia}</small></button>)}</div></>
          : <div className="estante">{MUEBLES.filter((m) => m.grupo === grupo).map((m) => {
            const ya = plan.piezas.filter((w) => w.kind === m.kind).length;
            return <button key={m.kind} type="button" className="articulo" aria-pressed={mano?.kind === m.kind} onClick={() => (m.disenos.length > 1 ? setTipo(m.kind) : tomar(m, m.disenos[0]))}>{mini(nueva(m, m.disenos[0]))}<strong>{m.nombre}</strong><small>{m.disenos.length > 1 ? `${m.disenos.length} diseños` : m.que}{ya ? " · ya tienes" : ""}</small></button>; })}</div>}
        </section>
      )}
    </div>
  );
}

/** Los colores de una combinación, tal como los calcula Moon. */
function Muestra({ tema }: { tema: Config["theme"] }) {
  const [p, setP] = useState<Palette>({}), clave = JSON.stringify(tema);
  useEffect(() => { let vivo = true; schemePreview(JSON.parse(clave) as Config["theme"]).then((x) => vivo && setP(x)).catch(() => undefined); return () => { vivo = false; }; }, [clave]);
  return <span className="muestra" aria-hidden="true">{["primary", "secondary", "tertiary", "surfaceContainerHighest"].map((k) => <i key={k} style={{ background: p[k] }} />)}</span>;
}
