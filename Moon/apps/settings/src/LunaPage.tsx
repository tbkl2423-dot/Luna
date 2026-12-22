// Luna System (2026-12-15): la página "Luna" del panel de Ajustes. La escribió Luna (E:\Luna\Sistema\luna\norbanner_panel)
// y se copia al código de Norbanner cada vez que Luna lo compila con sus parches.
// Escribes lo que quieres, Luna arma su plan (validado y revisado por su verificador) y tú decides Aplicar o Cancelar.
import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Card, ColourInput, Row, Segmented, Slider } from "./controls";

type Accion = { herramienta: string; args: Record<string, unknown>; descripcion: string; revertir: string };
type Respuesta =
  | { tipo: "plan"; id: string; explicacion: string; acciones: Accion[] }
  | { tipo: "respuesta" | "aplicado" | "error"; texto: string };
export type Estado = { perfil: string; plan: string; texto: string };

// Tarjeta Luces (2026-12-16, "agrega la configuracion de luces en el panel de luna"): botones y deslizadores
// directos, sin IA. Los deslizadores se guardan al soltarlos y el efecto los toma en un segundo.
type ModoLuces = "vivo" | "pantalla" | "fijo" | "apagar" | "soltar" | "ninguno";
type AjustesLuces = { silencio: number; destello: number; vuelta_s: number; brillo: number; color: string };
type Luces = { tipo: "luces"; texto: string; modo: ModoLuces; openrgb: boolean; ajustes: AjustesLuces }
  | { tipo: "error"; texto: string };
const MODOS: readonly { value: ModoLuces; label: string }[] = [
  { value: "vivo", label: "Vivo" },
  { value: "pantalla", label: "Pantalla" },
  { value: "fijo", label: "Color fijo" },
  { value: "apagar", label: "Apagadas" },
  { value: "ninguno", label: "Libres" },
];

const DESCRIPCION: Record<ModoLuces, string> = {
  vivo: "Vivo: los colores de la pantalla giran por los ventiladores y el brillo sigue el sonido.",
  pantalla: "Pantalla: un solo color, el de lo que ves.",
  fijo: "Color fijo: el color de abajo.",
  apagar: "Apagadas.",
  soltar: "Libres: Luna no las maneja.",
  ninguno: "Libres: Luna no las maneja.",
};

export function TarjetaLuces() {
  const [luces, setLuces] = useState<Luces | null>(null);
  const [ajustes, setAjustes] = useState<AjustesLuces | null>(null);
  const [ocupada, setOcupada] = useState(false);

  const pedir = (args: string[]) => {
    setOcupada(true);
    invoke<Luces>("luna_luces", { args })
      .then((r) => { setLuces(r); if (r.tipo === "luces") setAjustes(r.ajustes); })
      .catch((error) => setLuces({ tipo: "error", texto: String(error) }))
      .finally(() => setOcupada(false));
  };
  useEffect(() => pedir([]), []);

  // Guarda un ajuste un momento después de dejar de mover el deslizador.
  const [pendiente, setPendiente] = useState<Partial<AjustesLuces> | null>(null);
  useEffect(() => {
    if (!pendiente) return;
    const t = setTimeout(() => { pedir(["ajustes", JSON.stringify(pendiente)]); setPendiente(null); }, 350);
    return () => clearTimeout(t);
  }, [pendiente]);
  const mover = (cambio: Partial<AjustesLuces>) => {
    setAjustes((a) => (a ? { ...a, ...cambio } : a));
    setPendiente((p) => ({ ...(p ?? {}), ...cambio }));
  };

  const modo = luces?.tipo === "luces" ? luces.modo : "ninguno";
  const elegir = (m: ModoLuces) => {
    if (m === "ninguno") pedir(["modo", "soltar"]);
    else if (m === "fijo") pedir(["modo", "fijo", ajustes?.color ?? "#00AAFF"]);
    else pedir(["modo", m]);
  };

  return (
    <Card id="luna-luces" title="Luces" hint="Las luces LED de la PC (placa y tarjeta de video) con OpenRGB. Vivo: los colores de la pantalla giran por los ventiladores y el brillo sigue el sonido.">
      {luces?.tipo === "error" ? (
        <Row label="No se pudo" stacked><pre className="luna-salida luna-error">{luces.texto}</pre></Row>
      ) : null}
      <Row label="Modo" hint={ocupada ? "Luna está cambiando las luces…" : luces?.tipo === "luces" && luces.texto ? luces.texto : DESCRIPCION[modo]} stacked>
        <Segmented label="Modo de las luces" value={modo} options={MODOS} onChange={elegir} />
      </Row>
      {ajustes ? (
        <>
          <Row label="Color fijo" hint="El color del modo Color fijo.">
            <ColourInput label="Color fijo" value={ajustes.color}
              onChange={(color) => { mover({ color }); if (modo === "fijo") pedir(["modo", "fijo", color]); }} />
          </Row>
          <Row label="Brillo en silencio" hint="Qué tanto brillan cuando no suena nada (modo Vivo).">
            <Slider label="Brillo en silencio" min={0} max={60} value={ajustes.silencio} unit="%"
              onChange={(silencio) => mover({ silencio })} />
          </Row>
          <Row label="Destello" hint="Qué tanto se acercan al blanco en los golpes fuertes del sonido.">
            <Slider label="Destello" min={0} max={80} value={ajustes.destello} unit="%"
              onChange={(destello) => mover({ destello })} />
          </Row>
          <Row label="Velocidad de la ola" hint="Segundos por vuelta de los colores (menos = más rápido).">
            <Slider label="Velocidad de la ola" min={1} max={30} value={ajustes.vuelta_s} unit="s"
              onChange={(vuelta_s) => mover({ vuelta_s })} />
          </Row>
          <Row label="Brillo máximo" hint="El tope de brillo de las luces.">
            <Slider label="Brillo máximo" min={10} max={100} value={ajustes.brillo} unit="%"
              onChange={(brillo) => mover({ brillo })} />
          </Row>
        </>
      ) : null}
    </Card>
  );
}

// Tarjeta Ventiladores (2026-12-16, "agrega los ventiladores al panel de luna"): el perfil de FanControl que elige
// Luna según lo que haces, o uno fijo. Todas las curvas son por temperatura.
type ModoVent = "auto" | "silencio" | "normal" | "juego";
type Perfil = "silencio" | "normal" | "juego";
type Curvas = Record<Perfil, Record<"cpu" | "gpu" | "gabinete", [number, number][]>>;
type Vent = {
  tipo: "ventiladores"; texto: string; modo: ModoVent; activo: Perfil | null; fancontrol: boolean;
  gpu: { temp: number; fan: number | null } | null; curvas: Curvas;
} | { tipo: "error"; texto: string };
const MODOS_VENT: readonly { value: ModoVent; label: string }[] = [
  { value: "auto", label: "Automático" },
  { value: "silencio", label: "Silencio" },
  { value: "normal", label: "Normal" },
  { value: "juego", label: "Juego" },
];
const PERFIL_NOMBRE: Record<Perfil, string> = { silencio: "Silencio", normal: "Normal", juego: "Juego" };
const PERFIL_DESC: Record<Perfil, string> = {
  silencio: "lo más bajo posible; la PC está sin uso.",
  normal: "uso de todos los días.",
  juego: "suben antes para adelantarse al calor del juego.",
};
const VENT_NOMBRE = { cpu: "Procesador", gabinete: "Gabinete", gpu: "Tarjeta de video" } as const;

function Curva({ puntos }: { puntos: [number, number][] }) {
  // Mini gráfica: temperatura 30-95 °C en x, velocidad 0-100 % en y.
  const x = (t: number) => ((Math.min(Math.max(t, 30), 95) - 30) / 65) * 120;
  const y = (p: number) => 36 - (p / 100) * 34;
  const todos: [number, number][] = [[30, puntos[0][1]], ...puntos, [95, 100]];
  const d = todos.map(([t, p], i) => `${i ? "L" : "M"}${x(t).toFixed(1)},${y(p).toFixed(1)}`).join(" ");
  return (
    <svg className="luna-curva" viewBox="0 0 120 38" width={120} height={38} aria-hidden>
      <path d={`${d} L120,38 L0,38 Z`} className="luna-curva-relleno" />
      <path d={d} className="luna-curva-linea" />
    </svg>
  );
}

export function TarjetaVentiladores() {
  const [vent, setVent] = useState<Vent | null>(null);
  const [ocupada, setOcupada] = useState(false);

  const pedir = (args: string[]) => {
    if (args.length) setOcupada(true);
    invoke<Vent>("luna_ventiladores", { args })
      .then(setVent)
      .catch((error) => setVent({ tipo: "error", texto: String(error) }))
      .finally(() => setOcupada(false));
  };
  useEffect(() => {
    pedir([]);
    const t = setInterval(() => pedir([]), 10000);  // temperatura y perfil al día
    return () => clearInterval(t);
  }, []);

  const v = vent?.tipo === "ventiladores" ? vent : null;
  const modo = v?.modo ?? "auto";
  const activo = v?.activo ?? null;
  let estado = "Leyendo…";
  if (ocupada) estado = "Luna está cambiando los ventiladores…";
  else if (v?.texto) estado = v.texto;
  else if (v && !v.fancontrol) estado = "FanControl no está abierto: los ventiladores van como la placa los tenga.";
  else if (v && activo) estado = `Ahora: ${PERFIL_NOMBRE[activo]}, ${PERFIL_DESC[activo]}`
    + (modo === "auto" ? " Luna lo cambia según lo que haces." : " Fijo hasta que elijas Automático.");
  else if (v) estado = "Luna pondrá el perfil en la próxima vuelta de la vigía.";

  return (
    <Card id="luna-ventiladores" title="Ventiladores" hint="Procesador, gabinete y tarjeta de video con FanControl. Automático: Juego con juegos, stream o trabajo fuerte; Silencio con la PC sin uso; Normal el resto. Siempre por temperatura: si algo se calienta, suben.">
      {vent?.tipo === "error" ? (
        <Row label="No se pudo" stacked><pre className="luna-salida luna-error">{vent.texto}</pre></Row>
      ) : null}
      <Row label="Modo" hint={estado} stacked>
        <Segmented label="Modo de los ventiladores" value={modo} options={MODOS_VENT}
          onChange={(m) => pedir(["modo", m])} />
      </Row>
      {v?.gpu ? (
        <Row label="Tarjeta de video" hint="Temperatura y ventilador ahorita (los apaga cuando está fría).">
          <span className="luna-dato">{v.gpu.temp} °C · {v.gpu.fan ?? 0} %</span>
        </Row>
      ) : null}
      {v && activo ? (
        <Row label={`Curvas de ${PERFIL_NOMBRE[activo]}`} hint="Velocidad según la temperatura (30 a 95 °C). Todas llegan a 100 % antes de 90 °C." stacked>
          <div className="luna-curvas">
            {(["cpu", "gabinete", "gpu"] as const).map((k) => (
              <div key={k} className="luna-curva-caja">
                <Curva puntos={v.curvas[activo][k]} />
                <span>{VENT_NOMBRE[k]}</span>
              </div>
            ))}
          </div>
        </Row>
      ) : null}
    </Card>
  );
}

const RAPIDOS: readonly [string, string][] = [
  ["Revisar errores", "revisa si algo del escritorio se ve mal y arreglalo"],
  ["Novedades", "que tiene de nuevo norbanner"],
  ["Actualizar", "actualiza norbanner"],
  ["Deshacer", "deshaz el ultimo cambio de norbanner"],
];

export const ESTILO = `
.luna-pedido { width: 100%; min-height: 76px; resize: vertical; box-sizing: border-box; padding: 10px 12px;
  border-radius: 14px; border: 1px solid color-mix(in srgb, var(--m3-outline-variant) 70%, transparent);
  background: color-mix(in srgb, var(--m3-surface-container-highest) 70%, transparent); color: var(--m3-on-surface);
  font: inherit; font-size: 14px; line-height: 1.45; }
.luna-pedido:focus { outline: 2px solid var(--m3-primary); outline-offset: 1px; }
.luna-botones { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.luna-chip { height: 32px; padding: 0 14px; border-radius: 999px; font-size: 13px; color: var(--m3-on-surface);
  border: 1px solid color-mix(in srgb, var(--m3-outline-variant) 70%, transparent); background: transparent; }
.luna-chip:hover:not(:disabled) { background: color-mix(in srgb, var(--m3-on-surface) 6%, transparent); }
.luna-salida { margin: 0; white-space: pre-wrap; font-size: 13px; line-height: 1.5; color: var(--m3-on-surface); }
.luna-accion { padding: 8px 0; border-top: 1px solid color-mix(in srgb, var(--m3-outline-variant) 45%, transparent); }
.luna-accion code { font-size: 12px; color: var(--m3-on-surface-variant); word-break: break-word; }
.luna-error { color: var(--m3-error); }
.luna-dato { font-size: 14px; font-variant-numeric: tabular-nums; color: var(--m3-on-surface); }
.luna-curvas { display: flex; flex-wrap: wrap; gap: 14px; }
.luna-curva-caja { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--m3-on-surface-variant); }
.luna-curva { border-radius: 8px; background: color-mix(in srgb, var(--m3-surface-container-highest) 60%, transparent); }
.luna-curva-linea { fill: none; stroke: var(--m3-primary); stroke-width: 1.6; stroke-linejoin: round; }
.luna-curva-relleno { fill: color-mix(in srgb, var(--m3-primary) 18%, transparent); }
`;

export function TarjetaRendimiento({ estado, leer }: { estado: Estado | null; leer: () => void }) {
  return (
    <Card id="luna-rendimiento" title="Rendimiento" hint="El perfil de rendimiento y el plan de energía de Windows van juntos: Luna los mantiene sincronizados en los dos sentidos.">
      <Row label="Estado" hint={estado ? estado.texto : "Luna no respondió."}>
        <button type="button" className="luna-chip" onClick={leer}>Actualizar</button>
      </Row>
    </Card>
  );
}

export function LunaPage() {  const [pedido, setPedido] = useState("");
  const [ocupada, setOcupada] = useState<"" | "pensando" | "aplicando">("");
  const [respuesta, setRespuesta] = useState<Respuesta | null>(null);
  const [estado, setEstado] = useState<Estado | null>(null);

  const leerEstado = () => {
    invoke<Estado>("luna_estado").then(setEstado).catch(() => setEstado(null));
  };
  useEffect(leerEstado, []);

  const preguntar = (texto: string) => {
    if (!texto.trim() || ocupada) return;
    setOcupada("pensando");
    setRespuesta(null);
    invoke<Respuesta>("luna_plan", { peticion: texto.trim() })
      .then(setRespuesta)
      .catch((error) => setRespuesta({ tipo: "error", texto: String(error) }))
      .finally(() => setOcupada(""));
  };

  const aplicar = (id: string) => {
    setOcupada("aplicando");
    invoke<Respuesta>("luna_aplicar", { id })
      .then(setRespuesta)
      .catch((error) => setRespuesta({ tipo: "error", texto: String(error) }))
      .finally(() => { setOcupada(""); leerEstado(); });
  };

  return (
    <>
      <style>{ESTILO}</style>
      <Card id="luna-pedir" title="Pídele a Luna" hint="Diseña el escritorio u optimiza la PC con tus palabras. Luna te muestra su plan y nada cambia hasta que le das Aplicar.">
        <Row label="¿Qué quieres?" stacked>
          <textarea className="luna-pedido" value={pedido} placeholder="Por ejemplo: pon la barra arriba y muestra el reloj"
            disabled={ocupada !== ""} onChange={(event) => setPedido(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                event.preventDefault();
                preguntar(pedido);
              }
            }} />
          <div className="luna-botones">
            <button type="button" className="tonal-button" disabled={ocupada !== "" || !pedido.trim()}
              onClick={() => preguntar(pedido)}>{ocupada === "pensando" ? "Luna está pensando…" : "Preguntar a Luna"}</button>
            {RAPIDOS.map(([nombre, texto]) => (
              <button key={nombre} type="button" className="luna-chip" disabled={ocupada !== ""}
                onClick={() => { setPedido(texto); preguntar(texto); }}>{nombre}</button>
            ))}
          </div>
        </Row>
      </Card>

      {respuesta ? (
        <Card id="luna-respuesta" title={respuesta.tipo === "plan" ? "El plan de Luna" : "Luna"}>
          {respuesta.tipo === "plan" ? (
            <Row label={respuesta.explicacion || "Esto es lo que voy a hacer:"} stacked>
              <div>
                {respuesta.acciones.map((accion, i) => (
                  <div key={i} className="luna-accion">
                    <div className="row-label">{i + 1}. {accion.herramienta}</div>
                    <code>{JSON.stringify(accion.args)}</code>
                    <div className="row-hint">Cómo revertir: {accion.revertir}</div>
                  </div>
                ))}
                <div className="luna-botones">
                  <button type="button" className="tonal-button" disabled={ocupada !== ""}
                    onClick={() => aplicar(respuesta.id)}>{ocupada === "aplicando" ? "Aplicando…" : "Aplicar"}</button>
                  <button type="button" className="luna-chip" disabled={ocupada !== ""}
                    onClick={() => setRespuesta(null)}>Cancelar</button>
                </div>
              </div>
            </Row>
          ) : (
            <Row label={respuesta.tipo === "aplicado" ? "Listo" : respuesta.tipo === "error" ? "No se pudo" : "Respuesta"} stacked>
              <pre className={respuesta.tipo === "error" ? "luna-salida luna-error" : "luna-salida"}>{respuesta.texto}</pre>
            </Row>
          )}
        </Card>
      ) : null}

      <TarjetaLuces />

      <TarjetaRendimiento estado={estado} leer={leerEstado} />


      <TarjetaVentiladores />
    </>
  );
}
