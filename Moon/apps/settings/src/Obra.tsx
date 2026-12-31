// Moon · Construir (2026-12-21, usuario: "construir es un botón y me debe dejar construir en el escritorio, no en el sistema de
// Moon", "agregar escritorios o modificar los que ya están hechos", "debo poder editar hasta lo más mínimo", "cada animación").
//
// La tira de herramientas que flota sobre el escritorio de verdad. Las piezas se mueven y estiran ahí mismo (lo hace el shell);
// aquí se escoge qué poner y cómo es. Cada cambio se ve al momento. «Terminar» lo deja fijo; «Cancelar» regresa todo.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { listFonts, loadConfig, logoPreview, merge, pickBackground, saveConfig, schemePreview, VARIANTS, type Config, type DeskWidget, type Entry, type Palette, type Patch } from "./config";
import { PRESETS } from "./DesktopThemes";
import { diseno, disenosPara, mueble, MUEBLES, muestra, OPCIONES, PARTES, Pieza, EN_MUSICA, ESCALA, type Diseno, type Mueble } from "./ConstruirPiezas";
import { Foto, fotoDe, fotoEscritorio, Letras, refrescarFotos } from "./ConstruirFotos";
import { ANIMACIONES, Barra, CASAS_LUNA, demas, EN_BARRA, GRUPOS_AJUSTES, leer, LISTAS, nombreDe, PALABRAS, parche, puesta, RANGOS, seccionDe, type Ajustes } from "./ConstruirAjustes";
import { MiBoton } from "./ConstruirBoton";
import { EstilosMoon } from "./ConstruirEstilos";
import { alcance, medidaAl } from "./construirEstilo";
import { Color, Deslizador, Fichas, Llave } from "./ConstruirControles";
import { falta, PONE, usoDe, USOS, type Uso } from "./ConstruirUsos";
import { borrar, conDatos, DE_LUNA, esMusica, soltarMusica, guardado, hueco, igual, ir, nuevoEscritorio, parcheEntre, puesto, renombrar } from "./construirCuentas";
import { PanelLuces, regresarLuces } from "./LucesMoon";
import { PanelMusica, regresarMusica } from "./MusicaMoon";
import "./construir.css";

type Fondo = { nombre: string; ruta: string; tipo: "imagen" | "video"; mini: string };
type Respuesta = { tipo: string; texto?: string; antes?: string; video?: string; fondo?: string; fondos?: Fondo[]; propuestas?: Propuesta[]; puesta?: string | null; haciendo?: boolean };
/** Un diseño que Ollama pensó para el fondo de ahora. */
type Propuesta = { opcion: string; nombre: string; texto: string; ajustes?: Ajustes; escritorios: Record<string, DeskWidget[]> };
const pedir = async (...args: string[]) => {
  const r = await invoke<Respuesta>("luna_construir", { args });
  if (r.tipo === "error") throw new Error(r.texto);
  return r;
};
const dice = (e: unknown) => (e instanceof Error ? e.message : String(e));
type Cambio = (c: Config) => Patch<Config>;
/** fondo: el que se puso aquí; null = el que había al abrir. */
type Paso = { config: Config; fondo: string | null };

const CASAS: Record<string, string> = { minimal: "Minimalista", neon: "Neón", editorial: "Revista", zen: "Zen", retro: "Retro", cyber: "Cyber 3D", studio: "Estudio" };
const TONOS: Record<string, string> = { tonalSpot: "Suave", vibrant: "Vivo", expressive: "Expresivo", neutral: "Neutro", monochrome: "Blanco y negro", fidelity: "Fiel al fondo", content: "Del fondo", rainbow: "Arcoíris", fruitSalad: "Frutal", llamativos: "Llamativos" };
const TEMA: [string, string][] = [["primary", "Principal"], ["secondary", "Secundario"], ["tertiary", "De acento"]];
/** Las secciones de la izquierda: siempre a la vista. El dibujo es un trazo de 24 × 24. */
const SECCIONES: [string, string][] = [
  ["Escritorios", "M3 4h18v12H3zM9 20h6M12 16v4"],
  ["Diseños", "M12 3l2.200 5.800L20 11l-5.800 2.200L12 19l-2.200-5.800L4 11l5.800-2.200zM19 16v4M17 18h4"],
  ["Piezas", "M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z"],
  ["Barra de tareas", "M3 4h18v16H3zM3 15.5h18M6 18h.01M9 18h.01M12 18h.01"],
  ["Fondo de pantalla", "M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M16 9h.01"],
  ["Colores y letra", "M12 3a9 9 0 1 0 0 18c2 0 1.5-2 1-3s.5-2 2-2h3a3 3 0 0 0 3-3c0-5.500-4-10-9-10zM7.500 11h.01M11 7.500h.01M15.500 9h.01"],
  ["Luces", "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.500 10.900V15h7v-1.100A6 6 0 0 0 12 3z"],
  ["Más", "M5 12h.01M12 12h.01M19 12h.01"],
];
/** Solo en el escritorio que lleva el reproductor de Música. */
const MUSICA: [string, string] = ["Música", "M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z"];
const MAS = ["Menús", "Animaciones", "Marco y efectos", "Iconos", "Todo lo demás"];
/** Las secciones de una barra: Moon la deja a la vista mientras se cambia. */
const ZONAS: Record<string, string> = { "Barra de tareas": "barra" };
const HOJAS = ["Diseño", "Color", "Letra", "Tamaño", "Qué muestra", "Movimiento"];
type Elegido = { foco: number | null; zona?: string; vez?: number };
const ENTRA: [string, string][] = [["", "De golpe"], ["aparecer", "Aparece"], ["crecer", "Crece"], ["encoger", "Se encoge"], ["subir", "Desde abajo"], ["bajar", "Desde arriba"], ["izquierda", "Desde la izquierda"], ["derecha", "Desde la derecha"], ["girar", "Girando"]];
/** Guardada en una orilla, sale al acercar el mouse, como una barra de tareas que se esconde. */
const ORILLAS: [string, string][] = [["", "Siempre a la vista"], ["izquierda", "Guardada a la izquierda"], ["derecha", "Guardada a la derecha"], ["arriba", "Guardada arriba"], ["abajo", "Guardada abajo"]];
const MUEVE: [string, string][] = [["", "Quieta"], ["flotar", "Flota"], ["respirar", "Respira"], ["mecer", "Se mece"], ["vagar", "Vaga"], ["desvanecer", "Se desvanece"], ["latir", "Late con la música"]];

const W = window.screen.width || 1920, H = window.screen.height || 1080;
const nueva = (m: Mueble, d: Diseno): DeskWidget => ({
  kind: m.kind, style: d.id, color: "primary", background: m.detras || m.kind === "luna_reloj" || m.kind === "lyrics" || m.kind === "luna_lista" || d.id === "luna_disco" || d.id === "luna_vitrina" ? "none" : "glass",
  screen: 0, x: 0, y: 0, width: d.medida[0], height: d.medida[1], text: "", parts: [], font: "", tilt: 0, options: {},
});

/** La pieza en el hueco libre que mejor le queda; las que van detrás no estorban. */
function colocar(ws: DeskWidget[], m: Mueble, w: DeskWidget): DeskWidget[] {
  const cajas = ws.filter((p) => !p.screen && !mueble(p.kind)?.detras && p.options?.oculto !== "si").map((p) => ({ x: p.x * W, y: p.y * H, w: p.width, h: p.height }));
  const q = hueco(w.width, w.height, m.detras ? [] : cajas, W, H), pieza = { ...w, x: q.x / W, y: q.y / H };
  return m.detras ? [pieza, ...ws] : [...ws, pieza];
}
/** Las piezas que pide un uso y todavía no están. */
const completar = (ws: DeskWidget[], faltan: Uso["piezas"]) => faltan.reduce((l, x) => {
  const m = mueble(x.sirve[0]);
  return m ? colocar(l, m, nueva(m, m.disenos[0])) : l;
}, ws);

export function Obra() {
  const [config, setConfig] = useState<Config | null>(null);
  const [historia, setHistoria] = useState<Paso[]>([]);
  const [paso, setPaso] = useState(0);
  const [elegida, setElegida] = useState<number | null>(null);
  const [pestana, setPestana] = useState("Escritorios");
  const [mas, setMas] = useState(MAS[0]);
  const [hoja, setHoja] = useState("Diseño");
  const [arriba, setArriba] = useState(false);
  const [cuales, setCuales] = useState("");
  const [aviso, setAviso] = useState("");
  const [chica, setChica] = useState(false);
  const [ocupada, setOcupada] = useState(false);
  const [paleta, setPaleta] = useState<Palette>({});
  const [letras, setLetras] = useState<string[]>([]);
  const [fondos, setFondos] = useState<Fondo[] | null>(null);
  const [disenos, setDisenos] = useState<Respuesta | null>(null);
  const [minis, setMinis] = useState<Record<string, string>>({});
  // Lo último, para las esperas y el reloj (no dependen de cuándo se dibujó).
  const vivo = useRef<Config | null>(null), pasos = useRef<{ lista: Paso[]; i: number }>({ lista: [], i: 0 });
  const espera = useRef<Cambio[]>([]), reloj = useRef(0), cola = useRef<Promise<void>>(Promise.resolve()), guardando = useRef(false);
  const toque = useRef({ clave: "", cuando: 0 }), fondoAlAbrir = useRef<string | null>(null), cerrando = useRef(false);

  const ver = useCallback((c: Config) => { vivo.current = c; setConfig(c); }, []);
  const anotar = useCallback((c: Config, clave: string, fondo?: string) => {
    const p = pasos.current, ahora = Date.now();
    const sigue = clave !== "" && toque.current.clave === clave && ahora - toque.current.cuando < 900 && p.i > 0;
    toque.current = { clave, cuando: ahora };
    const uno: Paso = { config: c, fondo: fondo ?? p.lista[p.i]?.fondo ?? null };
    const lista = [...p.lista.slice(0, p.i + (sigue ? 0 : 1)), uno];
    // Se queda siempre el primero: es a donde regresa Cancelar.
    pasos.current = { lista: lista.length > 80 ? [lista[0], ...lista.slice(-79)] : lista, i: Math.min(lista.length, 80) - 1 };
    setHistoria(pasos.current.lista); setPaso(pasos.current.i);
  }, []);

  // ------------------------------------------------------------ guardar: siempre sobre lo que hay en ese momento
  const guardar = useCallback(() => {
    window.clearTimeout(reloj.current);
    cola.current = cola.current.then(async () => {
      const cambios = espera.current;
      if (!cambios.length) return;
      espera.current = []; guardando.current = true;
      try {
        let c = await loadConfig(), p: Patch<Config> = {};
        for (const f of cambios) { const uno = f(c); p = merge(p as Config, uno) as Patch<Config>; c = merge(c, uno); }
        const quedo = await saveConfig(p);
        if (!espera.current.length) ver(quedo);
      } catch (e) { setAviso(`No se pudo guardar: ${dice(e)}`); }
      guardando.current = false;
    });
    return cola.current;
  }, [ver]);
  /** Todo cambio pasa por aquí. `clave` junta en un solo paso lo que se arrastra con un deslizador. */
  const poner = useCallback((f: Cambio, texto = "", clave = "") => {
    if (!vivo.current || cerrando.current) return;
    const c = merge(vivo.current, f(vivo.current));
    if (igual(c, vivo.current)) return;
    ver(c); anotar(c, clave);
    if (texto) setAviso(texto);
    espera.current.push(f);
    window.clearTimeout(reloj.current);
    reloj.current = window.setTimeout(() => void guardar(), 50);
  }, [anotar, guardar, ver]);

  // ------------------------------------------------------------ abrir, y seguir lo que se mueve en el escritorio
  const elegir = useCallback((i: number | null) => { setElegida(i); void invoke("construir_elegir", { pieza: i }); }, []);
  useEffect(() => {
    let sigue = true;
    loadConfig().then(async (c) => {
      // Desde aquí Moon sabe cuál se está cambiando: si no, al mover algo ya no se parecería a ninguno y se guardaría en otro.
      const cual = puesto(c.desktop);
      if (cual && cual !== c.desktop.current) c = await saveConfig({ desktop: { current: cual } });
      if (!sigue) return;
      if (!pasos.current.lista.length) { pasos.current = { lista: [{ config: c, fondo: null }], i: 0 }; setHistoria(pasos.current.lista); }
      ver(c);
      return invoke("construir_listo");
    }).catch((e) => setAviso(dice(e)));
    listFonts().then((l) => sigue && setLetras(l)).catch(() => undefined);
    let foco: number | null = null, vez = 0;
    const mirar = window.setInterval(async () => {
      if (cerrando.current) return;
      const e = await invoke<Elegido | null>("construir_foco").catch(() => null);
      if (sigue && e?.vez && e.vez !== vez) {
        // Se tocó una de las barras: se abre su sección.
        vez = e.vez; foco = null; setElegida(null); setAviso("");
        setPestana(Object.keys(ZONAS).find((k) => ZONAS[k] === e.zona) ?? "Escritorios");
      } else if (sigue && e && !e.vez && e.foco !== foco) { foco = e.foco; setElegida(foco); setAviso(""); }
      if (guardando.current || espera.current.length) return;
      const c = await loadConfig().catch(() => null);
      if (!sigue || !c || !vivo.current || guardando.current || espera.current.length || igual(c, vivo.current)) return;
      if (!igual(c.desktop.widgets, vivo.current.desktop.widgets)) anotar(c, "");
      ver(c);
    }, 500);
    return () => { sigue = false; window.clearInterval(mirar); };
  }, [anotar, ver]);
  const tema = config?.theme, claveTema = JSON.stringify(tema);
  useEffect(() => { if (tema) schemePreview(tema).then(setPaleta).catch(() => undefined); }, [claveTema, config?.desktop.liveWallpaper]);  // eslint-disable-line react-hooks/exhaustive-deps
  // Las fotos llevan los colores y la letra de Moon: cuando cambian y Moon ya los puso, se hacen otra vez.
  const aspecto = JSON.stringify([tema, config?.desktop.liveWallpaper, config?.appearance.font, config?.appearance.rounding, config?.services.useTwelveHourClock]), primera = useRef("");
  useEffect(() => {
    if (!config || primera.current === aspecto) return;
    const abre = !primera.current;
    primera.current = aspecto;
    if (abre) return;
    const t = window.setTimeout(refrescarFotos, 1200);
    return () => window.clearTimeout(t);
  }, [aspecto]);  // eslint-disable-line react-hooks/exhaustive-deps
  // Música: su reloj, su lista y su letra pasan a ser piezas que se pueden tocar. Se ve igual, así que no es un paso que deshacer.
  const sueltas = useRef(new Set<string>());
  useEffect(() => {
    const d = vivo.current?.desktop, nombre = d ? puesto(d) ?? "" : "";
    if (!d || cerrando.current || sueltas.current.has(nombre) || !soltarMusica(d.widgets ?? [], W, H)) return;
    sueltas.current.add(nombre);
    const f: Cambio = (c) => ({ desktop: { widgets: soltarMusica(c.desktop.widgets ?? [], W, H) ?? c.desktop.widgets } });
    const c = merge(vivo.current!, f(vivo.current!)), p = pasos.current;
    pasos.current = { ...p, lista: p.lista.map((x, i) => (i === p.i ? { ...x, config: c } : x)) };
    ver(c); setHistoria(pasos.current.lista);
    espera.current.push(f);
    void guardar();
  }, [config, guardar, ver]);
  const zona = config && elegida === null ? ZONAS[pestana] ?? "none" : "none";
  useEffect(() => { if (vivo.current) void invoke("construir_zona", { zona }); }, [zona]);
  useEffect(() => {
    if (pestana !== "Fondo de pantalla" || fondos) return;
    pedir("fondos").then(mostrarFondos).catch((e) => { setFondos([]); setAviso(`No pude leer tus fondos: ${dice(e)}`); });
  }, [pestana]);  // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ diseños: los piensa Ollama mirando el fondo
  const pideDisenos = useRef(false);
  useEffect(() => {
    if (pestana !== "Diseños") return;
    let sigue = true, completo = false;
    const ver1 = () => pedir("disenos").then((r) => {
      if (!sigue) return;
      completo = !r.haciendo && (r.propuestas?.length ?? 0) >= 4;
      setDisenos(r);
      if (r.fondo && !r.haciendo && (r.propuestas?.length ?? 0) < 4 && !pideDisenos.current) { pideDisenos.current = true; void pedir("proponer").catch(() => undefined); }
    }).catch((e) => sigue && setAviso(`No pude leer los diseños: ${dice(e)}`));
    void ver1();
    const t = window.setInterval(() => { if (!completo || pideDisenos.current) { if (completo) pideDisenos.current = false; void ver1(); } }, 4000);
    return () => { sigue = false; window.clearInterval(t); };
  }, [pestana, config?.desktop.liveWallpaper]);
  const ponerDiseno = async (p: Propuesta) => {
    setOcupada(true); setAviso(`Poniendo «${p.nombre}»…`);
    try {
      await guardar();
      setDisenos(await pedir("diseno", p.opcion));
      const c = await loadConfig(); ver(c); anotar(c, "");
      setAviso(`${p.nombre}: puesto. Con Deshacer regresa el de antes.`);
    } catch (e) { setAviso(`No se pudo poner: ${dice(e)}`); }
    setOcupada(false);
  };
  const otrosDisenos = () => {
    pideDisenos.current = true; setDisenos((d) => (d ? { ...d, propuestas: [], haciendo: true } : d)); setAviso("Ollama está mirando tu fondo otra vez.");
    void pedir("proponer", "otras").then(setDisenos).catch((e) => setAviso(`No se pudo: ${dice(e)}`));
  };

  // ------------------------------------------------------------ fondo, deshacer, terminar
  const ponerFondo = useCallback(async (ruta: string) => {
    const r = await pedir("fondo", ruta);
    fondoAlAbrir.current ??= r.antes ?? "";
    return r.video ?? "";
  }, []);
  /** Los fondos son solo los que sube el usuario: Moon no busca en sus carpetas (2026-12-22). */
  const mostrarFondos = async (r: Respuesta) => {
    setFondos(r.fondos ?? []);
    for (const x of r.fondos ?? []) { const d = x.mini ? await logoPreview(x.mini).catch(() => null) : null; if (d) setMinis((m) => ({ ...m, [x.ruta]: d })); }
  };
  const subirFondo = async () => {
    const ruta = await pickBackground("Imágenes y videos").catch(() => null);
    if (!ruta) return;
    const nombre = ruta.split(/[\\/]/).pop() ?? ruta;
    setOcupada(true); setAviso(`Subiendo ${nombre}…`);
    try { void mostrarFondos(await pedir("subir", ruta)); } catch (e) { setAviso(`No se pudo subir: ${dice(e)}`); setOcupada(false); return; }
    await elegirFondo(ruta, nombre);
  };
  const quitarFondo = async (x: Fondo) => {
    setOcupada(true);
    try { void mostrarFondos(await pedir("quitar", x.ruta)); setAviso(`${x.nombre}: quitado de tus fondos. El archivo sigue en tu PC.`); }
    catch (e) { setAviso(`No se pudo quitar: ${dice(e)}`); }
    setOcupada(false);
  };
  const elegirFondo = async (ruta: string, nombre: string) => {
    setOcupada(true); setAviso(`Poniendo ${nombre}…`);
    try {
      const video = await ponerFondo(ruta);
      await cola.current;
      const quedo = await saveConfig({ desktop: { liveWallpaper: video } });
      ver(quedo); anotar(quedo, "", ruta); setAviso(`Fondo: ${nombre}.`);
    } catch (e) { setAviso(`No se pudo poner ese fondo: ${dice(e)}`); }
    setOcupada(false);
  };
  const volverA = useCallback(async (p: Paso, desde: Paso) => {
    await guardar();
    const ahora = await loadConfig();
    if (p.fondo !== desde.fondo) { const ruta = p.fondo ?? fondoAlAbrir.current; if (ruta) await ponerFondo(ruta); }
    ver(await saveConfig(parcheEntre(ahora, p.config)));
  }, [guardar, ponerFondo, ver]);
  const mover = useCallback(async (d: number) => {
    const p = pasos.current, i = p.i + d;
    if (i < 0 || i >= p.lista.length || cerrando.current) return;
    toque.current = { clave: "", cuando: 0 };
    pasos.current = { ...p, i }; setPaso(i); setAviso(d < 0 ? "Deshecho." : "Rehecho.");
    try { await volverA(p.lista[i], p.lista[p.i]); } catch (e) { setAviso(`No se pudo: ${dice(e)}`); }
  }, [volverA]);

  const terminar = useCallback(async () => {
    if (cerrando.current) return;
    cerrando.current = true; setOcupada(true); setAviso("Dejándolo fijo…");
    try {
      window.clearTimeout(reloj.current); await guardar();
      const c = await loadConfig(), antes = leer(pasos.current.lista[0].config), a = leer(c);
      const nuevos = Object.fromEntries(Object.entries(a).filter(([r, v]) => !igual(v, antes[r])));
      // Primero Luna aprende que esto es lo nuevo fijo; si no, regresaría lo de antes.
      if (Object.keys(nuevos).length) await pedir("fijar", JSON.stringify(nuevos));
      await saveConfig({ desktop: { ...guardado(c.desktop), locked: true } });
      await invoke("construir_cerrar");
    } catch (e) { cerrando.current = false; setAviso(`No se pudo terminar: ${dice(e)}`); }
    setOcupada(false);
  }, [guardar]);
  const cancelar = async () => {
    if (cerrando.current) return;
    cerrando.current = true; setOcupada(true); setAviso("Regresando todo a como estaba…");
    try {
      const p = pasos.current;
      await volverA(p.lista[0], p.lista[p.i]);
      await regresarLuces();
      await regresarMusica();
      await invoke("construir_cerrar");
    } catch (e) { cerrando.current = false; setAviso(`No se pudo regresar todo: ${dice(e)}`); }
    setOcupada(false);
  };
  useEffect(() => {
    const oye = [listen("construir-terminar", () => void terminar()), getCurrentWindow().onCloseRequested((e) => { e.preventDefault(); void terminar(); })];
    return () => { oye.forEach((o) => void o.then((f) => f())); };
  }, [terminar]);

  // ------------------------------------------------------------ piezas
  const piezas = config?.desktop.widgets ?? [], sel = elegida !== null ? piezas[elegida] ?? null : null;
  const cambiar = useCallback((c: Partial<DeskWidget> | ((w: DeskWidget) => Partial<DeskWidget>), texto = "", clave = "") => {
    if (elegida === null) return;
    poner((x) => ({ desktop: { widgets: (x.desktop.widgets ?? []).map((w, i) => (i === elegida ? { ...w, ...(typeof c === "function" ? c(w) : c) } : w)) } }), texto, clave && `${elegida}.${clave}`);
  }, [elegida, poner]);
  /** Una opción propia de la pieza; "" la regresa a lo general. */
  const opcion = useCallback((k: string, v: string | number, clave = "") => cambiar((w) => {
    const o = { ...(w.options ?? {}) };
    if (v === "") delete o[k]; else o[k] = String(v);
    return { options: o };
  }, "", clave), [cambiar]);
  const agregar = async (m: Mueble, w: DeskWidget, texto: string) => {
    poner((c) => ({ desktop: { widgets: colocar(c.desktop.widgets ?? [], m, w) } }), texto);
    await guardar();
    setHoja("Diseño");
    elegir(m.detras ? 0 : (vivo.current?.desktop.widgets?.length ?? 1) - 1);
  };
  const quitar = useCallback(() => {
    if (elegida === null) return;
    poner((c) => ({ desktop: { widgets: (c.desktop.widgets ?? []).filter((_, i) => i !== elegida) } }), "Quitada. Puedes regresarla con Deshacer.");
    void guardar().then(() => elegir(null));
  }, [elegida, elegir, guardar, poner]);
  const capa = (hacia: "atras" | "enfrente") => {
    if (elegida === null) return;
    const i = elegida;
    poner((c) => { const l = [...(c.desktop.widgets ?? [])], [w] = l.splice(i, 1); if (hacia === "atras") l.unshift(w); else l.push(w); return { desktop: { widgets: l } }; }, hacia === "atras" ? "Al fondo." : "Al frente.");
    void guardar().then(() => elegir(hacia === "atras" ? 0 : piezas.length - 1));
  };

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input:not([type=range]):not([type=color]), textarea, select")) return;
      const k = e.key.toLowerCase();
      if (e.ctrlKey && k === "z") { e.preventDefault(); void mover(-1); }
      else if (e.ctrlKey && k === "y") { e.preventDefault(); void mover(1); }
      else if (k === "escape") elegir(null);
      else if (k === "delete") quitar();
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [mover, quitar, elegir]);

  // ------------------------------------------------------------ lo que se ve
  const a: Ajustes = useMemo(() => (config ? leer(config) : {}), [config]);
  if (!config) return <main className="tira construir"><p className="nota">{aviso || "Abriendo Construir…"}</p></main>;
  const ajuste = (pone: Ajustes, texto = "", clave = "") => poner(() => parche(pone), texto, clave);
  const encoger = (si: boolean) => { setChica(si); void invoke("construir_alto", { alto: si ? 48 : null, arriba }); };
  const llevar = () => { setArriba(!arriba); void invoke("construir_lugar", { arriba: !arriba }); };
  const selM = sel ? mueble(sel.kind) : undefined, nombreSel = selM?.nombre ?? "Pieza";
  const enMusica = piezas.some(esMusica), deMusica = !!sel && esMusica(sel);
  const hojas = sel ? [...(deMusica ? ["Música"] : []), ...HOJAS].filter((h) => (h === "Música" || (h === "Diseño" && deMusica) ? h === "Música" : h === "Diseño" ? !!selM : h === "Letra" ? selM?.letra || sel.font !== ""
    : true)) : HOJAS;
  const hojaVista = hojas.includes(hoja) ? hoja : hojas[0];
  const guia = aviso || (sel ? "Arrástrala en tu escritorio para moverla, o jala su esquina para cambiar el tamaño." : "Toca lo que quieras cambiar en tu escritorio, o elige una sección.");

  const control = (r: string): ReactNode => {
    const v = a[r], n = nombreDe(r), pon = (x: unknown, clave = "") => ajuste({ [r]: x }, "", clave);
    if (typeof v === "boolean") return <Llave key={r} nombre={n} valor={v} alMover={pon} />;
    if (typeof v === "number" && RANGOS[r]) return <Deslizador key={r} nombre={n} valor={v} min={RANGOS[r][0]} max={RANGOS[r][1]} paso={RANGOS[r][2]} unidad={RANGOS[r][3]} alMover={(x) => pon(x, r)} />;
    const palabras = PALABRAS[r] ?? (r.startsWith("appearance.font.family") && r !== "appearance.font.family.material" && letras.length ? [...new Set([String(v), ...letras])].map((x) => [x, x] as [string, string]) : null);
    const num = typeof v === "number";
    return <div key={r} className="renglon"><span>{n}</span>{palabras
      ? <select aria-label={n} value={String(v)} onChange={(e) => pon(e.target.value)}>{palabras.map(([id, x]) => <option key={id} value={id}>{x}</option>)}</select>
      : <input key={String(v)} type={num ? "number" : "text"} step="any" min={num ? 0 : undefined} aria-label={n} defaultValue={String(v)} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
          onBlur={(e) => { const x = num ? Number(e.target.value) : e.target.value; if (x !== v && (!num || (e.target.value !== "" && Number.isFinite(x)))) pon(x); }} />}</div>;
  };
  const temas = (g: string) => GRUPOS_AJUSTES[g].map((t) => <div key={t.id} className="fila"><h3>{t.nombre}</h3><div className="fichas">{t.opciones.map((x) =>
    <button key={x.nombre} type="button" title={x.dice} aria-pressed={puesta(a, x)} onClick={() => ajuste(x.pone, `${x.dice}.`)}>{x.nombre}</button>)}
    {t.id === "origen" && a["theme.source"] === "custom" && <Color nombre="Tu color" valor={String(a["theme.sourceColor"])} alMover={(c) => ajuste({ "theme.sourceColor": c }, "", "color")} />}</div></div>);
  const lista = (r: string) => {
    const cosas = LISTAS[r].cosas, v = (a[r] as (Entry | string)[]) ?? [], entradas = r === "bar.statusIcons";
    return <div key={r} className="fila todo"><h3>{LISTAS[r].nombre}</h3><div className="fichas">{Object.entries(cosas).map(([id, n]) => {
      const esta = entradas ? (v as Entry[]).some((e) => e.id === id && e.enabled) : (v as string[]).includes(id);
      const nuevo = entradas ? ((v as Entry[]).some((e) => e.id === id) ? (v as Entry[]).map((e) => (e.id === id ? { ...e, enabled: !esta } : e)) : [...v, { id, enabled: true }]) : esta ? v.filter((x) => x !== id) : [...v, id];
      return <button key={id} type="button" aria-pressed={esta} disabled={!entradas && esta && v.length === 1} onClick={() => ajuste({ [r]: nuevo }, `${n}: ${esta ? "quitado" : "puesto"}.`)}>{n}</button>; })}</div></div>;
  };
  const mini = (w: DeskWidget) => <Foto pide={fotoDe(w)}><svg className="mini" viewBox={`-8 -8 ${w.width + 16} ${w.height + 16}`} aria-hidden="true"><Pieza w={w} palette={paleta} /></svg></Foto>;
  const plano = (ws: DeskWidget[], b: Ajustes, nitido = false) => <span className="mini plano"><Foto clase="cuadro" pide={fotoEscritorio(ws, W, H, nitido)}><svg className="cuadro" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">{ws.filter((w) => !w.screen).map((w, i) => <g key={i} transform={`translate(${w.x * W} ${w.y * H})`}><Pieza w={w} palette={paleta} /></g>)}</svg></Foto>
    <svg className="cuadro" viewBox={`0 0 ${W} ${H}`} aria-hidden="true"><Barra a={b} p={paleta} W={W} H={H} /></svg></span>;

  const cuerpo = (): ReactNode => {
    if (deMusica && hojaVista === "Música") return <PanelMusica />;
    if (sel && elegida !== null) return <Editor key={`${elegida}${sel.kind}`} {...{ sel, hoja: hojaVista, cambiar, opcion, letras, paleta, mini, config, capa, enMusica: enMusica && !deMusica }} />;
    if (pestana === "Escritorios") return <Escritorios {...{ config, plano, a }} poner={(f, t) => { elegir(null); poner((c) => ({ desktop: f(c.desktop) }), t); }}
      casa={(nombre, ws, pone) => { elegir(null); poner((c) => merge(parche(pone) as Config, { desktop: nuevoEscritorio(c.desktop, nombre, ws) } as Patch<Config>) as Patch<Config>, `${nombre}: escritorio nuevo. Muévele lo que quieras.`); }} />;
    if (pestana === "Diseños") {
      const hay = disenos?.propuestas ?? [], cual = config.desktop.current ?? "", falta = 4 - hay.length;
      if (disenos && !disenos.fondo) return <p className="nota">Primero pon un fondo de pantalla: los diseños salen de él.</p>;
      return <><div className="estante disenos">{hay.map((p) => <button key={p.opcion} type="button" className="articulo ancho" disabled={ocupada} title={p.texto} aria-pressed={disenos?.puesta === p.opcion} onClick={() => void ponerDiseno(p)}>
        {plano((p.escritorios[cual] ?? Object.values(p.escritorios)[0] ?? []).filter((w) => w.options?.oculto !== "si"), { ...a, ...p.ajustes }, true)}<strong>{p.opcion}. {p.nombre}</strong><small>{p.texto}</small></button>)}</div>
        {falta > 0 && (!disenos || disenos.haciendo) ? <p className="nota">Ollama está mirando tu fondo. {hay.length ? `Faltan ${falta}.` : "El primero tarda unos segundos."}</p>
          : <div className="fichas"><button type="button" disabled={ocupada} onClick={otrosDisenos}>Proponer otros</button></div>}</>;
    }
    const ocultas = piezas.map((w, i) => ({ w, i })).filter((x) => x.w.options?.oculto === "si");
    /** Una pieza oculta vuelve en un hueco libre y queda elegida. */
    const regresar = async (i: number) => {
      const w = piezas[i], m = mueble(w.kind), { oculto: _, ...options } = w.options ?? {};
      const q = m ? colocar(piezas.filter((_x, k) => k !== i), m, { ...w, options }).find((x) => x.kind === w.kind && x.options?.oculto !== "si" && x.width === w.width && x.height === w.height) : null;
      poner((c) => ({ desktop: { widgets: (c.desktop.widgets ?? []).map((x, k) => (k === i ? { ...x, options, ...(q ? { x: q.x, y: q.y } : {}) } : x)) } }), `${m?.nombre ?? "La pieza"}: de regreso en tu escritorio.`);
      await guardar();
      elegir(i);
    };
    if (pestana === "Piezas") return <>{ocultas.length > 0 && <div className="fila"><h3>Ocultas en este escritorio</h3><div className="fichas">{ocultas.map(({ w, i }) =>
      <button key={i} type="button" title="Volver a mostrarla" onClick={() => void regresar(i)}>{mueble(w.kind)?.nombre ?? w.kind}</button>)}</div></div>}
      <div className="estante">{MUEBLES.map((m) =>
      <button key={m.kind} type="button" className="articulo" title={m.que} onClick={() => void agregar(m, nueva(m, m.disenos[0]), `${m.nombre}: ya está en tu escritorio.`)}>{mini(nueva(m, m.disenos[0]))}<strong>{m.nombre}</strong>
        <small>{m.disenos.length > 1 ? `${m.disenos.length} diseños` : m.que}</small></button>)}</div></>;
    if (pestana === "Fondo de pantalla") return <><div className="fichas"><button type="button" className="subir" disabled={ocupada} onClick={() => void subirFondo()}>Subir imagen o video…</button>
      {!!fondos?.length && [["", "Todos"], ["imagen", "Imágenes"], ["video", "Animados"]].map(([id, n]) => <button key={n} type="button" aria-pressed={cuales === id} onClick={() => setCuales(id)}>{n}</button>)}</div>
      {fondos === null ? <p className="nota">Abriendo tus fondos…</p> : !fondos.length ? <p className="nota">Aquí salen solo los fondos que tú subas.</p>
        : <div className="estante">{fondos.filter((x) => !cuales || x.tipo === cuales).map((x) => <div key={x.ruta} className="subido"><button type="button" className="articulo" disabled={ocupada} title={x.ruta} aria-pressed={historia[paso]?.fondo === x.ruta || (!historia[paso]?.fondo && config.desktop.liveWallpaper === x.ruta)}
          onClick={() => void elegirFondo(x.ruta, x.nombre)}>{minis[x.ruta] ? <img className="mini" src={minis[x.ruta]} alt="" /> : <span className="mini" />}<strong>{x.nombre}</strong><small>{x.tipo === "video" ? "Animado" : "Imagen"}</small></button>
          <button type="button" className="suave" disabled={ocupada} aria-label={`Quitar ${x.nombre} de tus fondos`} onClick={() => void quitarFondo(x)}>Quitar</button></div>)}</div>}</>;
    if (pestana === "Luces") return <PanelLuces />;
    if (pestana === "Música" && enMusica) return <PanelMusica />;
    if (pestana === "Más") return <><div className="fichas" role="tablist" aria-label="Más ajustes">{MAS.map((g) => <button key={g} type="button" role="tab" aria-selected={mas === g} aria-pressed={mas === g} onClick={() => setMas(g)}>{g}</button>)}</div>{ajustes(mas)}</>;
    return ajustes(pestana === "Barra de tareas" ? "Barra" : "Colores");
  };
  const ajustes = (pestana: string): ReactNode => {
    if (pestana === "Animaciones") return <div className="ajustes">{ANIMACIONES.map(([g, rutas]) => <div key={g} className="fila"><h3>{g}</h3>{rutas.filter((r) => r in a).map(control)}</div>)}</div>;
    if (pestana === "Todo lo demás") return <div className="ajustes">{[...new Set(demas(a).map(seccionDe))].map((g) => <div key={g} className="fila"><h3>{g}</h3>{demas(a).filter((r) => seccionDe(r) === g).map(control)}</div>)}</div>;
    const barra = ((a["bar.entries"] as Entry[]) ?? []).filter((e) => e.id !== "logo"), pasar = (i: number, d: number) => { const e = [...barra]; [e[i], e[i + d]] = [e[i + d], e[i]]; return e; };
    return <div className="ajustes">
      {pestana === "Barra" && <div className="fila todo"><h3>Qué lleva la barra, en orden</h3><div className="fichas">{barra.map((e, i) => {
        const n = e.id === "spacer" ? "Espacio" : EN_BARRA[e.id] ?? e.id;
        return <span key={i} className="ficha" data-puesta={e.enabled}><button type="button" aria-label={`${n}: antes`} disabled={!i} onClick={() => ajuste({ "bar.entries": pasar(i, -1) })}>‹</button>
          <button type="button" aria-pressed={e.enabled} onClick={() => ajuste({ "bar.entries": barra.map((x, k) => (k === i ? { ...x, enabled: !x.enabled } : x)) }, `${n}: ${e.enabled ? "quitado de" : "puesto en"} la barra.`)}>{n}</button>
          <button type="button" aria-label={`${n}: después`} disabled={i === barra.length - 1} onClick={() => ajuste({ "bar.entries": pasar(i, 1) })}>›</button></span>; })}</div></div>}
      {pestana === "Barra" && <MiBoton config={config} paleta={paleta} poner={ajuste} />}
      {temas(pestana)}
      {Object.keys(LISTAS).filter((r) => LISTAS[r].grupo === pestana).map(lista)}
      {pestana === "Colores" && <div className="fila todo"><h3>Combinación</h3><div className="estante">{VARIANTS.map((v) => <button key={v} type="button" className="articulo" aria-pressed={a["theme.variant"] === v} onClick={() => ajuste({ "theme.variant": v }, `Colores: ${TONOS[v].toLowerCase()}.`)}>
        <Muestra tema={{ ...config.theme, variant: v }} /><strong>{TONOS[v]}</strong></button>)}</div></div>}
      {pestana === "Colores" && <div className="fila todo"><h3>Letra de todo Moon</h3><Letras valor={String(a["appearance.font.family.sans"] ?? "")} letras={letras} deSiempre={null} texto="Moon 12:45" alMover={(l) => ajuste({ "appearance.font.family.sans": l }, `Letra de Moon: ${l}.`)} /></div>}
    </div>;
  };

  return <main className={`tira construir${chica ? " chica" : ""}`}>
    <header className="mando" data-tauri-drag-region>
      <strong data-tauri-drag-region>Construir</strong>
      <p className="guia" role="status" data-tauri-drag-region>{guia}</p>
      <div className="herramientas">
        <button type="button" disabled={!paso || ocupada} title="Ctrl+Z" onClick={() => void mover(-1)}>Deshacer</button>
        <button type="button" disabled={paso >= historia.length - 1 || ocupada} title="Ctrl+Y" onClick={() => void mover(1)}>Rehacer</button>
        <button type="button" onClick={llevar}>{arriba ? "Bajar" : "Subir"}</button>
        <button type="button" aria-expanded={!chica} onClick={() => encoger(!chica)}>{chica ? "Abrir" : "Encoger"}</button>
        <button type="button" disabled={ocupada} onClick={() => void cancelar()}>Cancelar</button>
        <button type="button" className="listo" disabled={ocupada} onClick={() => void terminar()}>Terminar</button>
      </div>
    </header>
    {!chica && <div className="cuerpo">
      <nav className="secciones" aria-label="Qué construir">{[...SECCIONES.slice(0, 2), ...(enMusica ? [MUSICA] : []), ...SECCIONES.slice(2)].map(([g, trazo]) => <button key={g} type="button" aria-current={!sel && pestana === g ? "page" : undefined} onClick={() => { if (sel) elegir(null); setPestana(g); setAviso(""); }}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d={trazo} /></svg>{g}</button>)}</nav>
      <div className="lado">
        {sel && <div className="elegida"><h2>{nombreSel}</h2>
          <div className="hojas" role="tablist" aria-label={nombreSel}>{hojas.map((h) => <button key={h} type="button" role="tab" aria-selected={hojaVista === h} onClick={() => setHoja(h)}>{h}</button>)}</div>
          <button type="button" className="suave" onClick={() => selM && void agregar(selM, { ...sel, options: { ...(sel.options ?? {}) } }, `${nombreSel}: duplicado.`)}>Duplicar</button>
          <button type="button" className="suave" onClick={quitar}>Quitar</button><button type="button" className="suave" onClick={() => elegir(null)}>Listo</button></div>}
        <section className="taller" key={sel ? `p${elegida}${hojaVista}` : pestana + mas}>{cuerpo()}</section>
      </div>
    </div>}
  </main>;
}

// ---------------------------------------------------------------- escritorios
type Desk = Config["desktop"];
function Escritorios({ config, a, plano, poner, casa }: { config: Config; a: Ajustes; plano: (w: DeskWidget[], a: Ajustes) => ReactNode;
  poner: (f: (d: Desk) => Patch<Desk>, texto: string) => void; casa: (nombre: string, w: DeskWidget[], a: Ajustes) => void }) {
  const d = config.desktop, actual = puesto(d), temas = guardado(d).themes, nombre = actual ?? guardado(d).current;
  const fijo = DE_LUNA.includes(nombre);
  const este = temas.find((t) => t.name === nombre)!, uso = usoDe(este), le = uso ? falta(uso, este) : { piezas: [], pone: [] };
  const dice = (k: string, v: string) => PONE.find((x) => x.id === k)?.opciones.find((o) => o[0] === v)?.[1] ?? v;
  const ponle = (faltan: Uso["piezas"], pone: [string, string][], texto: string) => poner((x) => {
    const widgets = completar(x.widgets ?? [], faltan);
    return { ...conDatos({ ...x, widgets }, nombre, (t) => ({ purpose: uso?.id, settings: { ...t.settings, ...Object.fromEntries(pone) } })), widgets };
  }, texto);
  return <>
    <div className="fila"><h3>Tus escritorios</h3><div className="estante">{temas.map((t) => <button key={t.name} type="button" className="articulo" aria-pressed={t.name === nombre} onClick={() => poner((x) => ir(x, t.name), `Escritorio ${t.name}: lo que cambies se guarda en él.`)}>
      {plano(t.name === nombre ? d.widgets ?? [] : t.widgets, a)}<strong>{t.name}</strong><small>{t.name === nombre ? "Lo estás cambiando" : usoDe(t)?.nombre ?? `${t.widgets.length} ${t.widgets.length === 1 ? "pieza" : "piezas"}`}</small></button>)}</div></div>
    <div className="ajustes">
      <div className="fila"><h3>Para qué es {nombre}</h3><div className="fichas">{USOS.map((u) => <button key={u.id} type="button" title={u.para} aria-pressed={uso?.id === u.id}
        onClick={() => poner((x) => conDatos(x, nombre, () => ({ purpose: u.id })), `${nombre}: ${u.nombre.toLowerCase()}. Al lado está lo que debe tener.`)}>{u.nombre}</button>)}</div>
        <p className="nota">{uso ? uso.para : "Elige para qué lo quieres y te digo qué debe tener."}</p></div>
      {uso && <div className="fila"><h3>Qué debe tener</h3>
        {uso.piezas.map((x) => <div key={x.nombre} className="renglon"><span>{x.nombre}</span>{le.piezas.includes(x)
          ? <button type="button" onClick={() => ponle([x], [], `${x.nombre}: puesto.`)}>Poner</button> : <span className="tiene">Ya lo tiene</span>}</div>)}
        {nombre !== "Limpio" && Object.entries(uso.pone).map(([k, v]) => <div key={k} className="renglon"><span>{PONE.find((x) => x.id === k)?.nombre}: {dice(k, v).toLowerCase()}</span>{le.pone.some((y) => y[0] === k)
          ? <button type="button" onClick={() => ponle([], [[k, v]], "Luna lo pondrá al entrar a este escritorio.")}>Poner</button> : <span className="tiene">Ya lo tiene</span>}</div>)}
        {nombre === "Limpio" && <p className="nota">Luna ya lo hace sola: apaga las luces, baja los ventiladores y ahorra energía.</p>}
        {le.piezas.length + le.pone.length > 1 && <div className="fichas"><button type="button" onClick={() => ponle(le.piezas, le.pone, `${nombre} ya tiene todo lo recomendado.`)}>Poner todo lo que falta</button></div>}</div>}
      {nombre !== "Limpio" && <div className="fila"><h3>Qué pone Luna al entrar</h3>
        {PONE.map((x) => <div key={x.id} className="renglon"><span>{x.nombre}</span><select aria-label={x.nombre} value={este.settings?.[x.id] ?? ""}
          onChange={(e) => { const v = e.target.value; poner((y) => conDatos(y, nombre, (t) => { const s = { ...t.settings }; if (v) s[x.id] = v; else delete s[x.id]; return { settings: s }; }), `${x.nombre}: ${dice(x.id, v).toLowerCase()}, al entrar a ${nombre}.`); }}>
          {x.opciones.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</select></div>)}
        <p className="nota">Empieza cuando toques Terminar. Al salir vuelve lo de siempre.</p></div>}
    </div>
    <div className="ajustes">
      <div className="fila"><h3>Este escritorio</h3>
        <div className="renglon"><span>Nombre</span><input key={nombre} type="text" maxLength={20} aria-label="Nombre del escritorio" disabled={fijo} defaultValue={nombre} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
          onBlur={(e) => { const n = e.target.value; if (n.trim() && n !== nombre) poner((x) => renombrar(x, nombre, n), `Ahora se llama ${n.trim()}.`); else e.target.value = nombre; }} /></div>
        <div className="fichas"><button type="button" disabled={fijo || temas.length < 2} onClick={() => poner((x) => borrar(x, nombre), `Borraste ${nombre}. Puedes regresarlo con Deshacer.`)}>Borrar</button>
          <button type="button" onClick={() => poner((x) => nuevoEscritorio(x, `${nombre} copia`.slice(0, 20), x.widgets ?? [], { purpose: uso?.id, settings: este.settings }), "Copia lista: esta es la que cambias ahora.")}>Duplicar</button></div>
        {fijo && <p className="nota">Luna pone este escritorio sola, por eso conserva su nombre. Por dentro lo cambias como quieras.</p>}</div>
      <div className="fila"><h3>Uno nuevo</h3><div className="fichas"><button type="button" onClick={() => poner((x) => nuevoEscritorio(x, "Escritorio", []), "Escritorio vacío. Ponle piezas en la sección Piezas.")}>Vacío</button>
        {USOS.map((u) => <button key={u.id} type="button" title={u.para} onClick={() => poner((x) => nuevoEscritorio(x, u.nombre, completar([], u.piezas), { purpose: u.id, settings: u.pone }), `${u.nombre}: escritorio nuevo, con lo que debe tener.`)}>{u.nombre}</button>)}</div></div>
    </div>
    <div className="fila"><h3>Uno nuevo ya armado</h3><div className="estante">
      {CASAS_LUNA.map((k) => <button key={k.id} type="button" className="articulo" title={k.dice} onClick={() => casa(k.nombre, k.piezas, k.a)}>{plano(k.piezas, { ...a, ...k.a })}<strong>{k.nombre}</strong><small>{k.dice}</small></button>)}
      {PRESETS.map((p) => { const ws = p.theme.widgets.filter((w) => w.kind !== "claude"); return <button key={p.id} type="button" className="articulo" onClick={() => casa(CASAS[p.id] ?? p.id, ws, { "theme.variant": p.variant })}>{plano(ws, a)}<strong>{CASAS[p.id] ?? p.id}</strong><small>Piezas y colores</small></button>; })}</div></div>
  </>;
}

// ---------------------------------------------------------------- una pieza, hasta lo más mínimo
type PropsEditor = {
  enMusica: boolean; sel: DeskWidget; hoja: string; letras: string[]; paleta: Palette; config: Config; mini: (w: DeskWidget) => ReactNode; capa: (hacia: "atras" | "enfrente") => void;
  cambiar: (c: Partial<DeskWidget> | ((w: DeskWidget) => Partial<DeskWidget>), texto?: string, clave?: string) => void; opcion: (k: string, v: string | number, clave?: string) => void;
};
function Editor({ enMusica, sel, hoja, letras, paleta, mini, cambiar, opcion, config, capa }: PropsEditor) {
  const m = mueble(sel.kind), d = diseno(sel), o = sel.options ?? {}, num = (k: string, base: number) => (o[k] === undefined || o[k] === "" ? base : Number(o[k]));
  const propia = (k: string, nombre: string, base: number, min: number, max: number, paso: number, unidad: string) =>
    <Deslizador nombre={nombre} valor={num(k, base)} min={min} max={max} paso={paso} unidad={unidad} alMover={(v) => opcion(k, v === base ? "" : v, k)} />;
  const hex = sel.color.startsWith("#");

  // La pieza sin su orilla: guardada, en la foto solo saldría la pestaña.
  const suelta = (w: DeskWidget): DeskWidget => { const { orilla: _, oculto: _o, ...options } = w.options ?? {}; return { ...w, options }; };
  if (hoja === "Diseño" && m) return <><EstilosMoon sel={sel} fondo={config.desktop.liveWallpaper ?? ""} mini={(w) => mini(suelta(w))} poner={(w, texto) => cambiar(w, texto)} />
    {disenosPara(sel.kind).length > 1 && <div className="fila"><h3>Formas</h3><div className="estante">{disenosPara(sel.kind).map(({ kind, x }) => {
    const mismo = kind === sel.kind, w = { ...suelta(sel), kind, style: x.id, width: x.medida[0], height: x.medida[1], tilt: 0, tiltY: 0, parts: mismo ? sel.parts : [] };
    // De un diseño chico a uno enorme (o al revés) se toma su medida; entre parecidos se respeta la que ya tenía.
    const mide = mismo ? medidaAl(sel, d, x) : { kind, parts: [], width: x.medida[0], height: x.medida[1] };
    return <button key={kind + x.id} type="button" className="articulo" title={x.cambia} aria-pressed={mismo && x.id === d.id} onClick={() => cambiar({ style: x.id, ...mide }, `${x.nombre}: ${x.cambia.toLowerCase()}.`)}>{mini(w)}<strong>{x.nombre}</strong><small>{x.cambia}</small></button>; })}</div></div>}</>;

  if (hoja === "Letra") return <Letras valor={sel.font} letras={letras} texto={sel.kind === "lyrics" ? "La letra suena así" : sel.kind === "notes" ? "Mis notas" : "12:45"}
    alMover={(font) => cambiar({ font }, font ? `Letra: ${font}.` : "La letra de siempre.")} />;

  if (hoja === "Tamaño") return <div className="ajustes">
    <div className="fila"><h3>Tamaño</h3>
      <Deslizador nombre="Ancho" valor={sel.width} min={8} max={alcance(sel.width, W)} paso={1} unidad=" px" sinTope alMover={(width) => cambiar({ width }, "", "ancho")} />
      <Deslizador nombre="Alto" valor={sel.height} min={8} max={alcance(sel.height, H)} paso={1} unidad=" px" sinTope alMover={(height) => cambiar({ height }, "", "alto")} />
      <Deslizador nombre="Tamaño de lo de adentro" valor={num("contenido", 100)} min={1} max={Math.max(400, num("contenido", 100))} paso={1} unidad=" %" sinTope alMover={(v) => cambiar((w) => {
        const { contenido: _, ...options } = w.options ?? {}, con = v === 100 ? options : { ...options, contenido: String(v) };
        return ESCALA.has(w.kind) ? { options: con } : { options: con, width: Math.max(w.width, Math.ceil(d.minimo[0] * v / 100)), height: Math.max(w.height, Math.ceil(d.minimo[1] * v / 100)) };
      }, "", "contenido")} />
      <div className="fichas"><button type="button" onClick={() => cambiar({ width: d.medida[0], height: d.medida[1] }, "Tamaño original.")}>Tamaño original</button></div></div>
    <div className="fila"><h3>Lugar</h3>
      <Deslizador nombre="Desde la izquierda" valor={Math.round(sel.x * W)} min={Math.min(0, W - sel.width)} max={Math.max(0, W - sel.width)} paso={1} unidad=" px" alMover={(x) => cambiar({ x: x / W }, "", "x")} />
      <Deslizador nombre="Desde arriba" valor={Math.round(sel.y * H)} min={Math.min(0, H - sel.height)} max={Math.max(0, H - sel.height)} paso={1} unidad=" px" alMover={(y) => cambiar({ y: y / H }, "", "y")} />
      <div className="fichas"><button type="button" onClick={() => cambiar((w) => ({ x: (W - w.width) / 2 / W }), "Centrada a lo ancho.")}>Centrar a lo ancho</button><button type="button" onClick={() => cambiar((w) => ({ y: (H - w.height) / 2 / H }), "Centrada a lo alto.")}>Centrar a lo alto</button>
        <button type="button" onClick={() => capa("enfrente")}>Al frente</button><button type="button" onClick={() => capa("atras")}>Al fondo</button></div></div>
    <div className="fila"><h3>Inclinación</h3>
      <Deslizador nombre="Hacia los lados" valor={sel.tilt} min={-35} max={35} paso={1} unidad="°" alMover={(tilt) => cambiar({ tilt }, "", "tilt")} />
      <Deslizador nombre="Hacia arriba o abajo" valor={sel.tiltY ?? 0} min={-35} max={35} paso={1} unidad="°" alMover={(tiltY) => cambiar({ tiltY }, "", "tiltY")} />
      <div className="fichas"><button type="button" onClick={() => cambiar({ tilt: 0, tiltY: 0 }, "Recta.")}>Recta</button></div></div></div>;

  if (hoja === "Color") return <div className="ajustes">
    <div className="fila"><h3>Color</h3><div className="fichas">{TEMA.map(([id, n]) => <button key={id} type="button" aria-pressed={sel.color === id} onClick={() => cambiar({ color: id })}><i style={{ background: paleta[id] }} />{n}</button>)}
      <button type="button" aria-pressed={hex} onClick={() => cambiar({ color: hex ? sel.color : paleta[sel.color] ?? "#c9a6ff" })}>Otro</button>{hex && <Color nombre="Color de la pieza" valor={sel.color} alMover={(color) => cambiar({ color }, "", "color")} />}</div>
      <Propio nombre="Segundo color" valor={o.color2} base={paleta.tertiary} alMover={(v) => opcion("color2", v, "color2")} />
      <Propio nombre="Color del texto" valor={o.texto} base={paleta.onSurface} alMover={(v) => opcion("texto", v, "texto")} /></div>
    <div className="fila"><Fichas nombre="Fondo de la pieza" valor={sel.background} opciones={[["glass", "Vidrio"], ["liquid", "Cristal"], ["solid", "Sólido"], ["none", "Sin fondo"], ["obra", "Del diseño"]]} alMover={(background) => cambiar({ background })} />
      {sel.background !== "none" && propia("fondo", "Qué tanto tapa el fondo", 100, 0, 100, 1, " %")}
      <Deslizador nombre="Esquinas redondas" valor={num("esquinas", 25 * config.appearance.rounding.scale)} min={0} max={100} paso={1} unidad=" px" alMover={(v) => opcion("esquinas", v, "esquinas")} />
      {propia("opacidad", "Qué tanto se ve la pieza", 100, 5, 100, 1, " %")}</div></div>;

  if (hoja === "Qué muestra") {
    const partes = PARTES[sel.kind] ?? [], ya = muestra(sel), suyas = [...(enMusica ? [EN_MUSICA] : []), ...(OPCIONES[sel.kind] ?? [])].filter((x) => !x.solo || x.solo.includes(sel.style));
    return <div className="ajustes">
      <div className="fila"><h3>En el escritorio</h3><Llave nombre="Se ve" valor={o.oculto !== "si"} alMover={(v) => opcion("oculto", v ? "" : "si")} />
        {o.oculto !== "si" && <Fichas nombre="Dónde" valor={o.orilla ?? ""} opciones={ORILLAS} alMover={(v) => opcion("orilla", v)} />}
        {o.orilla && o.oculto !== "si" && propia("pestana", "Lugar de su pestaña", 50, 5, 95, 1, " %")}
        {o.oculto === "si" && <p className="nota">Para regresarla: Piezas, «Ocultas en este escritorio».</p>}</div>
      {partes.length > 0 && <div className="fila"><h3>Se ve</h3>{partes.map(([id, n]) => <Llave key={id} nombre={n} valor={ya.includes(id)} alMover={(v) => { const p = v ? [...ya, id] : ya.filter((x) => x !== id); if (p.length) cambiar({ parts: p }); }} />)}</div>}
      {suyas.map((x) => <Fichas key={x.id} nombre={x.nombre} valor={o[x.id] ?? ""} opciones={x.opciones} alMover={(v) => opcion(x.id, v)} />)}
      {sel.kind === "music" && sel.style === "drip" && <Fichas nombre="Qué tan rápido escurre" valor={sel.drip ?? "normal"} opciones={[["slow", "Lento"], ["normal", "Normal"], ["fast", "Rápido"]]} alMover={(drip) => cambiar({ drip })} />}</div>;
  }

  return <div className="ajustes">
    <div className="fila"><Fichas nombre="Cómo entra" valor={o.entra ?? ""} opciones={ENTRA} alMover={(v) => opcion("entra", v)} />
      {o.entra && <>{propia("entra_ms", "Cuánto tarda en entrar", 600, 100, 4000, 50, " ms")}
        <div className="fichas"><button type="button" onClick={() => opcion("entra_ms", num("entra_ms", 600) + (num("entra_ms", 600) % 2 ? -1 : 1), "entra_ms")}>Verla entrar otra vez</button></div></>}</div>
    <div className="fila"><Fichas nombre="Cómo se mueve" valor={o.mueve ?? ""} opciones={MUEVE} alMover={(v) => opcion("mueve", v)} />
      {(o.mueve || o.entra) && propia("intensidad", "Fuerza del movimiento", 100, 0, 300, 5, " %")}</div>
    <div className="fila"><h3>Su propia animación</h3>
      {propia("velocidad", "Velocidad (0 la detiene)", 100, 0, 400, 5, " %")}
      {(m?.grupo === "Música" || o.mueve === "latir") && propia("reaccion", "Cuánto sigue la música", 100, 0, 300, 5, " %")}</div></div>;
}

/** Un color que normalmente sale del tema y se puede cambiar por uno propio. */
function Propio({ nombre, valor, base, alMover }: { nombre: string; valor?: string; base?: string; alMover: (v: string) => void }) {
  return <div className="renglon"><span>{nombre}</span><span className="fichas">{valor ? <><Color nombre={nombre} valor={valor} alMover={alMover} /><button type="button" onClick={() => alMover("")}>Del tema</button></>
    : <button type="button" onClick={() => alMover(base ?? "#ffffff")}><i style={{ background: base }} />Del tema</button>}</span></div>;
}

/** Los colores de una combinación, tal como los calcula Moon. */
function Muestra({ tema }: { tema: Config["theme"] }) {
  const [p, setP] = useState<Palette>({}), clave = JSON.stringify(tema);
  useEffect(() => { let vivo = true; schemePreview(JSON.parse(clave) as Config["theme"]).then((x) => vivo && setP(x)).catch(() => undefined); return () => { vivo = false; }; }, [clave]);
  return <span className="muestra" aria-hidden="true">{["primary", "secondary", "tertiary", "surfaceContainerHighest"].map((k) => <i key={k} style={{ background: p[k] }} />)}</span>;
}
