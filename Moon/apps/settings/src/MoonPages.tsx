// Moon (2026-12-20): las páginas del panel. Usuario: "moon es una IA, así que el panel debe ser solo un chat,
// estadísticas del equipo, etc." y "agrega el registro de agentes para usar un solo chat".
// La escribió Luna (luna/norbanner_panel) y se copia al código de Norbanner cada vez que Luna compila Moon.
//
// - Chat: el MISMO chat que el widget del escritorio (Luna + los agentes instalados; Luna cambia algo solo después de
//   tu «sí»). Los registros de los agentes (Claude Code, Codex, Grok, Luna...) se abren aquí mismo, de solo lectura.
// - Equipo: CPU, GPU, RAM, VRAM, temperaturas, discos y ventiladores en vivo, y las tarjetas de Luces, Ventiladores y
//   Rendimiento.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Card } from "./controls";
import { ESTILO, Estado, TarjetaLuces, TarjetaRendimiento, TarjetaVentiladores } from "./LunaPage";

// ---------------------------------------------------------------- chat
type Mensaje = { de: string; texto: string; hora?: string; terminal?: boolean };
type ChatDatos = { agentes?: ({ nombre: string } | string)[]; para?: string; mensajes?: Mensaje[]; escribiendo?: string };
type Registro = { archivo: string; agente: string; fecha: string; titulo: string };
type Abierto = { archivo: string; agente: string; mensajes: Mensaje[] };

// Póster (2026-12-20, usuario: "crema 60 %, negro 30 %, morado 10 %"): cada agente es un tono de morado o crema.
const COLOR: Record<string, string> = {
  Luna: "#6a2cf5", "Luna (panel)": "#6a2cf5", "Claude Code": "#9b6bff", Codex: "#c9a6ff", Grok: "#efe9df",
  OpenCode: "#ddd0f5", Gemini: "#8457f0", Terminal: "#a39cab", "Chat grupal": "#ddd0f5",
};
const color = (de: string) => COLOR[de] ?? "#a39cab";
const CLAROS = new Set(["#c9a6ff", "#efe9df", "#ddd0f5", "#a39cab"]);
const letra = (de: string) => (CLAROS.has(color(de)) ? "#16131c" : "#fff");
const inicial = (de: string) => (de === "Terminal" ? ">" : (de || "?").slice(0, 1).toUpperCase());

const SUGERENCIAS: readonly string[] = [
  "¿Cómo está mi PC?",
  "Optimiza la PC para jugar",
  "Revisa si hay drivers nuevos",
  "Cambia el fondo de pantalla",
];

const nombres = (agentes: ChatDatos["agentes"]) =>
  (agentes ?? []).map((a) => (typeof a === "string" ? a : a.nombre));

function Burbuja({ m }: { m: Mensaje }) {
  const mio = m.de === "Tú";
  return (
    <div className={mio ? "moon-msg moon-mio" : "moon-msg"}>
      {mio ? null : <span className="moon-avatar" style={{ background: color(m.de), color: letra(m.de) }}>{inicial(m.de)}</span>}
      <div className="moon-burbuja" style={mio ? undefined : { borderColor: color(m.de) }}>
        {mio ? null : <div className="moon-de" style={{ color: color(m.de) }}>{m.de}{m.hora ? <small> · {m.hora}</small> : null}</div>}
        <div className={m.terminal ? "moon-texto moon-terminal" : "moon-texto"}>{m.texto}</div>
      </div>
    </div>
  );
}

export function ChatPage() {
  const [chat, setChat] = useState<ChatDatos>({});
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");
  const [vista, setVista] = useState<"chat" | "registros" | "registro">("chat");
  const [registros, setRegistros] = useState<Registro[] | null>(null);
  const [abierto, setAbierto] = useState<Abierto | null>(null);
  const fondo = useRef<HTMLDivElement>(null);

  const leer = () => {
    invoke<ChatDatos | null>("luna_chat_leer").then((d) => { if (d) setChat(d); }).catch(() => undefined);
  };
  useEffect(() => {
    invoke<ChatDatos>("luna_chat_para", { nombre: "Luna" })  // prepara el chat y lista los agentes instalados
      .then(() => leer()).catch(() => leer());
  }, []);
  useEffect(() => {  // también lo escribe el widget del escritorio: se lee seguido, más mientras alguien escribe
    const t = setInterval(leer, enviando ? 1000 : 4000);
    return () => clearInterval(t);
  }, [enviando]);
  const mensajes = chat.mensajes ?? [];
  useEffect(() => {
    if (vista === "chat") fondo.current?.scrollTo({ top: fondo.current.scrollHeight, behavior: "smooth" });
  }, [mensajes.length, chat.escribiendo, vista]);

  const enviar = (t: string) => {
    const limpio = t.trim();
    if (!limpio || enviando) return;
    setVista("chat");
    setTexto("");
    setError("");
    setEnviando(true);
    setChat((c) => ({ ...c, mensajes: [...(c.mensajes ?? []), { de: "Tú", texto: limpio }] }));
    invoke<ChatDatos>("luna_chat", { texto: limpio })
      .then((d) => { if ((d as { tipo?: string }).tipo === "error") setError((d as { texto?: string }).texto ?? ""); else setChat((c) => ({ ...c, ...d })); })
      .catch((e) => setError(String(e)))
      .finally(() => { setEnviando(false); leer(); });
  };

  const elegir = (nombre: string) => {
    setChat((c) => ({ ...c, para: nombre }));
    invoke("luna_chat_para", { nombre }).then(leer).catch(() => undefined);
  };

  const verRegistros = () => {
    setVista("registros");
    invoke<{ registros?: Registro[]; texto?: string }>("luna_chat_registros", { args: ["registros"] })
      .then((r) => setRegistros(r.registros ?? []))
      .catch((e) => { setRegistros([]); setError(String(e)); });
  };
  const abrir = (r: Registro) => {
    setAbierto({ archivo: r.archivo, agente: r.agente, mensajes: [] });
    setVista("registro");
    invoke<Abierto & { tipo: string; texto?: string }>("luna_chat_registros", { args: ["registro", r.archivo] })
      .then((d) => (d.tipo === "registro" ? setAbierto(d) : setError(d.texto ?? "")))
      .catch((e) => setError(String(e)));
  };

  const agentes = nombres(chat.agentes);
  const para = chat.para ?? "Luna";
  const escribiendo = enviando ? (chat.escribiendo || para) : "";

  return (
    <div className="moon-chat">
      <style>{ESTILO_MOON}</style>
      <div className="moon-chat-barra">
        <div className="moon-chips" role="tablist" aria-label="A quién le hablas">
          {[...(agentes.length ? agentes : ["Luna"]), ...(agentes.length > 1 ? ["Todos"] : [])].map((a) => (
            <button key={a} type="button" className="moon-chip" aria-pressed={para === a}
              style={para === a ? { background: "#16131c", color: "#efe9df", borderColor: "#16131c", boxShadow: `inset 0 -3px 0 ${color(a === "Todos" ? "Luna" : a)}` } : undefined}
              onClick={() => elegir(a)}>{a}</button>
          ))}
        </div>
        <button type="button" className="moon-chip moon-registros-boton" aria-pressed={vista !== "chat"}
          onClick={() => (vista === "chat" ? verRegistros() : setVista("chat"))}>
          {vista === "chat" ? "Registro de agentes" : "Volver al chat"}
        </button>
      </div>

      <div className="moon-mensajes" ref={fondo}>
        {vista === "registros" ? (
          registros === null ? <p className="moon-vacio">Buscando los registros…</p>
            : registros.length === 0 ? <p className="moon-vacio">Todavía no hay registros de agentes. Escribe /terminal claude (o codex, grok, luna) para abrir uno con registro.</p>
              : registros.map((r) => (
                <button key={r.archivo} type="button" className="moon-registro" onClick={() => abrir(r)}>
                  <span className="moon-avatar" style={{ background: color(r.agente), color: letra(r.agente) }}>{inicial(r.agente)}</span>
                  <span className="moon-registro-texto"><strong>{r.titulo}</strong><small>{r.agente} · {r.fecha}</small></span>
                </button>
              ))
        ) : vista === "registro" && abierto ? (
          <>
            <div className="moon-aviso">Registro de {abierto.agente} · solo lectura. Lo que escribas abajo va al chat.</div>
            {abierto.mensajes.length ? abierto.mensajes.map((m, i) => <Burbuja key={i} m={m} />)
              : <p className="moon-vacio">Abriendo…</p>}
          </>
        ) : mensajes.length === 0 ? (
          <div className="moon-bienvenida">
            <h2>Hola, soy Luna</h2>
            <p>Pregúntame lo que quieras de tu PC. Si algo cambia la PC, primero te digo el plan y lo hago solo cuando me digas «sí».</p>
            <div className="moon-chips">
              {SUGERENCIAS.map((s) => <button key={s} type="button" className="moon-chip" onClick={() => enviar(s)}>{s}</button>)}
            </div>
          </div>
        ) : (
          mensajes.map((m, i) => <Burbuja key={i} m={m} />)
        )}
        {vista === "chat" && escribiendo ? (
          <div className="moon-escribiendo"><span /><span /><span /> {escribiendo} está escribiendo…</div>
        ) : null}
      </div>

      {error ? <div className="moon-error">{error}</div> : null}
      <div className="moon-entrada">
        <textarea value={texto} rows={1} placeholder={`Escríbele a ${para}…  (Enter envía, Shift+Enter nueva línea)`}
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviar(texto); } }} />
        <button type="button" className="moon-enviar" disabled={enviando || !texto.trim()} onClick={() => enviar(texto)}
          aria-label="Enviar">➤</button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- equipo
type Sistema = {
  series: Record<"cpu" | "gpu" | "ram" | "vram", number[]>;
  hay_gpu: boolean; cpu_temp: number | null; gpu_temp: number | null; ram_txt: string; vram_txt: string;
  discos: { nombre: string; uso: number; texto: string }[]; lee_mb: number; escribe_mb: number;
  ventiladores: { nombre: string; rpm: number }[];
};

function Linea({ datos, tono }: { datos: number[]; tono: string }) {
  const n = Math.max(datos.length - 1, 1);
  const pts = datos.map((v, i) => `${((i / n) * 100).toFixed(1)},${(30 - (Math.min(Math.max(v, 0), 100) / 100) * 28).toFixed(1)}`);
  return (
    <svg className="moon-linea" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden>
      <polyline points={`0,30 ${pts.join(" ")} 100,30`} fill={tono} fillOpacity={0.18} stroke="none" />
      <polyline points={pts.join(" ")} fill="none" stroke={tono} strokeWidth={1.6} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function Medidor({ nombre, datos, tono, extra, temp }: { nombre: string; datos: number[]; tono: string; extra?: string; temp?: number | null }) {
  const ahora = datos.length ? datos[datos.length - 1] : 0;
  const caliente = temp != null && temp >= 80;
  return (
    <div className="moon-medidor">
      <div className="moon-medidor-arriba">
        <span className="moon-medidor-nombre">{nombre}</span>
        {temp != null ? <span className={caliente ? "moon-temp moon-caliente" : "moon-temp"}>{Math.round(temp)} °C</span> : null}
      </div>
      <div className="moon-medidor-valor">{Math.round(ahora)}<small>%</small></div>
      <Linea datos={datos} tono={tono} />
      {extra ? <div className="moon-medidor-extra">{extra}</div> : null}
    </div>
  );
}

export function EquipoPage() {
  const [s, setS] = useState<Sistema | null>(null);
  const [esperando, setEsperando] = useState(0);
  const [estado, setEstado] = useState<Estado | null>(null);
  const leerEstado = () => { invoke<Estado>("luna_estado").then(setEstado).catch(() => setEstado(null)); };

  useEffect(() => {
    const leer = () => invoke<Sistema | null>("luna_sistema")
      .then((d) => { if (d) { setS(d); setEsperando(0); } else setEsperando((n) => n + 1); })
      .catch(() => setEsperando((n) => n + 1));
    leer();
    leerEstado();
    const t = setInterval(leer, 2000);
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <style>{ESTILO + ESTILO_MOON}</style>
      <Card id="moon-equipo" title="Ahora mismo" hint="Se actualiza cada 2 segundos con lo que mide Luna.">
        {!s ? (
          <p className="moon-vacio">{esperando > 6 ? "La vigía de Luna no está midiendo. Reinicia Luna o tu sesión." : "Luna está empezando a medir tu equipo…"}</p>
        ) : (
          <>
            <div className="moon-medidores">
              <Medidor nombre="Procesador" datos={s.series.cpu} tono="#6a2cf5" temp={s.cpu_temp} />
              {s.hay_gpu ? <Medidor nombre="Tarjeta de video" datos={s.series.gpu} tono="#6a2cf5" temp={s.gpu_temp} /> : null}
              <Medidor nombre="Memoria RAM" datos={s.series.ram} tono="#6a2cf5" extra={s.ram_txt} />
              {s.hay_gpu ? <Medidor nombre="Memoria de video" datos={s.series.vram} tono="#6a2cf5" extra={s.vram_txt} /> : null}
            </div>
            <div className="moon-seccion">Discos <small>lee {s.lee_mb} MB/s · escribe {s.escribe_mb} MB/s</small></div>
            {s.discos.map((d) => (
              <div key={d.nombre} className="moon-disco">
                <span className="moon-disco-nombre">{d.nombre}</span>
                <span className="moon-barra"><span style={{ width: `${Math.round(d.uso * 100)}%`, background: d.uso > 0.9 ? "#6a2cf5" : "#16131c" }} /></span>
                <span className="moon-disco-texto">{d.texto}</span>
              </div>
            ))}
            {s.ventiladores.length ? (
              <>
                <div className="moon-seccion">Ventiladores</div>
                <div className="moon-chips">
                  {s.ventiladores.map((v, i) => <span key={i} className="moon-chip moon-dato">{v.nombre} · {v.rpm} rpm</span>)}
                </div>
              </>
            ) : null}
          </>
        )}
      </Card>
      <TarjetaRendimiento estado={estado} leer={leerEstado} />
      <TarjetaVentiladores />
      <TarjetaLuces />
    </>
  );
}

// Estilo de póster (2026-12-20): el chat es un cielo negro con el horizonte morado y estrellas; las tarjetas del equipo
// son recuadros de línea fina con números grandes condensados. El resto del panel está en moon-poster.css.
const ESTILO_MOON = `
.moon-chat { display: flex; flex-direction: column; height: calc(100vh - 182px); min-height: 320px; gap: 10px; }
.moon-chat-barra { display: flex; align-items: center; gap: 10px; justify-content: space-between; flex-wrap: wrap; }
.moon-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.moon-chip { height: 28px; padding: 0 12px; border-radius: 999px; font-size: 11px; font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase; color: var(--moon-tinta); border: 1px solid var(--moon-tinta); background: transparent;
  display: inline-flex; align-items: center; gap: 6px; }
.moon-chip:hover { background: color-mix(in srgb, var(--moon-tinta) 8%, transparent); }
.moon-chip[aria-pressed="true"] { color: #fff; }
.moon-registros-boton::after { content: "↗"; font-weight: 400; font-size: 13px; }
.moon-registros-boton[aria-pressed="true"] { background: var(--moon-tinta); color: var(--moon-papel); }
.moon-registros-boton[aria-pressed="true"]::after { content: "←"; }
.moon-mensajes { flex: 1; overflow-y: auto; padding: 16px; border-radius: 4px; display: flex; flex-direction: column; gap: 12px;
  color: #f1ebff; border: 1px solid var(--moon-tinta);
  background:
    var(--moon-grano),
    radial-gradient(1.2px 1.2px at 12% 18%, #fff 50%, transparent 51%), radial-gradient(1px 1px at 78% 12%, #fff 50%, transparent 51%),
    radial-gradient(1.4px 1.4px at 62% 34%, #e9dcff 50%, transparent 51%), radial-gradient(1px 1px at 30% 52%, #fff 50%, transparent 51%),
    radial-gradient(1.2px 1.2px at 88% 58%, #fff 50%, transparent 51%), radial-gradient(1px 1px at 44% 8%, #fff 50%, transparent 51%),
    radial-gradient(ellipse 110% 20% at 50% 112%, #f4e9ff 0, var(--moon-lila) 20%, var(--moon-morado) 46%, rgba(42, 13, 110, .45) 70%, transparent 86%),
    #0d0b12;
  background-attachment: local, scroll, scroll, scroll, scroll, scroll, scroll, scroll, scroll; scrollbar-color: #6a2cf5 transparent; }
.moon-msg { display: flex; gap: 9px; align-items: flex-start; max-width: 92%; }
.moon-mio { align-self: flex-end; flex-direction: row-reverse; }
.moon-avatar { flex: none; width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; font-weight: 700;
  font-size: 13px; color: #fff; }
.moon-burbuja { padding: 9px 13px; border-radius: 4px; background: rgba(22, 19, 28, .78); border: 0; border-left: 3px solid;
  min-width: 0; backdrop-filter: blur(6px); }
.moon-mio .moon-burbuja { background: linear-gradient(135deg, #f4ecff, var(--moon-lila)); color: var(--moon-tinta); border-left: 0;
  border-right: 3px solid var(--moon-morado); }
.moon-de { font-size: 10.5px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; margin-bottom: 4px; }
.moon-de small { font-weight: 400; letter-spacing: .04em; color: #b8aed0; }
.moon-texto { white-space: pre-wrap; word-break: break-word; font-size: 13.5px; line-height: 1.5; user-select: text; }
.moon-terminal { font-family: "Cascadia Code", Consolas, monospace; font-size: 12px; }
.moon-escribiendo { font-size: 12px; color: #d9c8ff; display: flex; align-items: center; gap: 4px; letter-spacing: .04em; }
.moon-escribiendo span { width: 6px; height: 6px; border-radius: 50%; background: var(--moon-lila); animation: moon-punto 1s infinite; }
.moon-escribiendo span:nth-child(2) { animation-delay: .15s; } .moon-escribiendo span:nth-child(3) { animation-delay: .3s; }
@keyframes moon-punto { 0%, 100% { opacity: .25; transform: translateY(0); } 50% { opacity: 1; transform: translateY(-3px); } }
.moon-bienvenida { margin: auto; text-align: center; max-width: 440px; display: flex; flex-direction: column; gap: 12px; align-items: center; }
.moon-bienvenida h2 { margin: 0; font-family: var(--moon-titular); font-stretch: 75%; font-variation-settings: "wdth" 75, "wght" 700;
  font-weight: 700; font-size: 46px; line-height: .9; text-transform: uppercase;
  background: linear-gradient(180deg, #fff 30%, var(--moon-lila) 75%, var(--moon-morado)); -webkit-background-clip: text;
  background-clip: text; color: transparent; }
.moon-bienvenida p { margin: 0; color: #cfc4e6; font-size: 13px; line-height: 1.5; }
.moon-bienvenida .moon-chips { justify-content: center; }
.moon-bienvenida .moon-chip, .moon-mensajes .moon-chip { color: #f1ebff; border-color: rgba(241, 235, 255, .55); }
.moon-bienvenida .moon-chip:hover { background: rgba(201, 166, 255, .16); }
.moon-vacio { color: #b8aed0; font-size: 13px; text-align: center; margin: auto; }
.moon-aviso { font-size: 10.5px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; padding: 6px 12px; border-radius: 999px;
  background: rgba(106, 44, 245, .3); border: 1px solid var(--moon-lila); align-self: center; color: #f1ebff; }
.moon-registro { display: grid; grid-template-columns: 34px 28px 1fr auto; gap: 10px; align-items: center; text-align: left;
  padding: 10px 4px; border-radius: 0; border: 0; border-bottom: 1px solid rgba(241, 235, 255, .22); background: transparent;
  color: #f1ebff; counter-increment: moon-registro; }
.moon-mensajes:has(.moon-registro) { counter-reset: moon-registro; gap: 0; }
.moon-registro::before { content: counter(moon-registro, decimal-leading-zero); font-weight: 700; font-size: 13px;
  font-variant-numeric: tabular-nums; }
.moon-registro::after { content: "↗"; font-size: 15px; transition: transform .2s; }
.moon-registro:hover { color: var(--moon-lila); }
.moon-registro:hover::after { transform: translate(2px, -2px); }
.moon-registro-texto { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.moon-registro-texto strong { font-size: 12.5px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; }
.moon-registro-texto small { font-size: 11px; color: #b8aed0; }
.moon-error { font-size: 12.5px; color: #d61f45; white-space: pre-wrap; }
.moon-entrada { display: flex; gap: 8px; align-items: flex-end; }
.moon-entrada textarea { flex: 1; resize: none; max-height: 140px; min-height: 44px; padding: 11px 14px; border-radius: 4px;
  border: 1px solid var(--moon-tinta); background: color-mix(in srgb, #fff 45%, transparent); color: var(--moon-tinta); font: inherit;
  font-size: 14px; field-sizing: content; }
.moon-entrada textarea::placeholder { color: #6b6478; }
.moon-entrada textarea:focus { outline: 2px solid var(--moon-morado); outline-offset: 1px; }
.moon-enviar { width: 44px; height: 44px; border-radius: 50%; background: var(--moon-tinta); color: var(--moon-papel); font-size: 18px;
  border: 0; transition: background .2s, transform .2s; }
.moon-enviar:not(:disabled):hover { background: var(--moon-morado); transform: rotate(-35deg); }
.moon-enviar:disabled { opacity: .45; }
.moon-medidores { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 0; counter-reset: moon-medidor;
  border-top: 1px solid var(--moon-tinta); border-left: 1px solid var(--moon-tinta); }
.moon-medidor { padding: 12px 14px 10px; display: flex; flex-direction: column; gap: 2px; counter-increment: moon-medidor;
  border-right: 1px solid var(--moon-tinta); border-bottom: 1px solid var(--moon-tinta); }
.moon-medidor-arriba { display: flex; justify-content: space-between; align-items: baseline; }
.moon-medidor-nombre { font-size: 11px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--moon-tinta); }
.moon-medidor-nombre::before { content: counter(moon-medidor, decimal-leading-zero) "  —  "; white-space: pre; }
.moon-temp { font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.moon-caliente { color: #d61f45; }
.moon-medidor-valor { font-family: var(--moon-titular); font-stretch: 75%; font-variation-settings: "wdth" 75, "wght" 700; font-weight: 700;
  font-size: 54px; line-height: .95; font-variant-numeric: tabular-nums; }
.moon-medidor-valor small { font-size: 22px; margin-left: 2px; }
.moon-linea { width: 100%; height: 30px; }
.moon-medidor-extra { font-size: 11.5px; color: #4d4757; letter-spacing: .04em; }
.moon-seccion { margin: 18px 0 8px; padding-bottom: 6px; border-bottom: 1px solid var(--moon-tinta); font-family: var(--moon-titular);
  font-stretch: 75%; font-variation-settings: "wdth" 75, "wght" 700; font-weight: 700; font-size: 18px; text-transform: uppercase; }
.moon-seccion small { font-family: inherit; font-variation-settings: normal; font-stretch: normal; font-size: 11px; font-weight: 500;
  letter-spacing: .06em; text-transform: none; color: #4d4757; margin-left: 8px; }
.moon-disco { display: grid; grid-template-columns: 96px 1fr auto; gap: 12px; align-items: center; margin: 8px 0; font-size: 12px; }
.moon-disco-nombre { font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }
.moon-barra { height: 8px; background: color-mix(in srgb, var(--moon-tinta) 12%, transparent); overflow: hidden; }
.moon-barra span { display: block; height: 100%; }
.moon-disco-texto { color: #4d4757; font-variant-numeric: tabular-nums; }
.moon-dato { font-variant-numeric: tabular-nums; }
`;