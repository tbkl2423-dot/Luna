import assert from "node:assert/strict";
import test from "node:test";
import { falta, USOS, usoDe } from "../src/ConstruirUsos.ts";
import { borrar, conDatos, diferencia, guardado, hueco, ir, nuevoEscritorio, puesto, renombrar } from "../src/construirCuentas.ts";

const pieza = (kind) => ({ kind, style: "", x: 0, y: 0, width: 100, height: 100 });
const desk = () => ({
  widgets: [pieza("clock")], current: "Estudio", switcher: ["Juego", "Estudio"], arrange: "free", hoverEffect: "lift",
  themes: [{ name: "Juego", widgets: [] }, { name: "Estudio", widgets: [pieza("clock")] }, { name: "Copia", widgets: [pieza("clock")] }],
});
const con = (d, p) => ({ ...d, ...p });

test("el escritorio puesto es el elegido, salvo que se vea exactamente otro", () => {
  assert.equal(puesto(desk()), "Estudio");
  assert.equal(puesto(con(desk(), { widgets: [] })), "Juego");
  assert.equal(puesto(con(desk(), { widgets: [pieza("notes")] })), "Estudio");
  assert.equal(puesto(con(desk(), { widgets: [pieza("notes")], current: "" })), null);
});

test("cambiar de escritorio guarda lo que se le hizo al anterior", () => {
  const d = con(desk(), { widgets: [pieza("notes")] }), p = ir(d, "Juego");
  assert.equal(p.current, "Juego");
  assert.deepEqual(p.widgets, []);
  assert.deepEqual(p.themes.find((t) => t.name === "Estudio").widgets, [pieza("notes")]);
  assert.deepEqual(p.themes.find((t) => t.name === "Copia").widgets, [pieza("clock")]);
});

test("lo que no era de ningún escritorio se guarda en uno nuevo, sin pisar otro", () => {
  const d = con(desk(), { widgets: [pieza("notes")], current: "" });
  assert.equal(guardado(d).current, "Mi escritorio");
  d.themes.push({ name: "Mi escritorio", widgets: [] });
  assert.equal(guardado(d).current, "Mi escritorio 2");
  assert.equal(guardado(d).themes.length, 5);
});

test("nuevo, renombrar y borrar", () => {
  const n = nuevoEscritorio(desk(), "Juego", [pieza("system")]);
  assert.equal(n.current, "Juego 2");
  assert.deepEqual(n.widgets, [pieza("system")]);
  const r = renombrar(desk(), "Estudio", " Trabajo ");
  assert.equal(r.current, "Trabajo");
  assert.deepEqual(r.switcher, ["Juego", "Trabajo"]);
  assert.deepEqual(renombrar(desk(), "Juego", "Otro"), {});  // Luna lo busca por su nombre
  assert.deepEqual(borrar(desk(), "Juego"), {});
  const b = borrar(desk(), "Estudio");
  assert.equal(b.current, "Juego");
  assert.deepEqual(b.switcher, ["Juego"]);
  assert.equal(b.themes.length, 2);
});

test("deshacer regresa solo lo que cambió y no toca lo del shell", () => {
  const a = { version: 1, bar: { side: "left", pins: [1] }, desktop: { widgets: [1], iconCells: { a: 1 } } };
  const b = { version: 2, bar: { side: "top", pins: [] }, desktop: { widgets: [1], iconCells: {} } };
  assert.deepEqual(diferencia(b, a), { bar: { side: "left" } });
  assert.deepEqual(diferencia(a, a), {});
});

test("una pieza nueva cae en un hueco libre", () => {
  assert.deepEqual(hueco(300, 200, [], 1920, 1080), { x: 810, y: 264 });
  const p = [{ x: 700, y: 200, w: 500, h: 400 }], q = hueco(300, 200, p, 1920, 1080);
  assert.ok(q.x + 300 <= 700 || q.x >= 1200 || q.y + 200 <= 200 || q.y >= 600);
  assert.ok(q.x >= 0 && q.y >= 0 && q.x + 300 <= 1920 && q.y + 200 <= 1080);
  assert.ok(hueco(300, 200, [{ x: 0, y: 0, w: 1920, h: 1080 }], 1920, 1080));  // sin hueco: al centro, nunca falla
});

test("cada escritorio dice para qué es y qué le falta", () => {
  assert.equal(usoDe({ name: "Juego" }).id, "jugar");
  assert.equal(usoDe({ name: "Juego", purpose: "trabajo" }).id, "trabajo");
  assert.equal(usoDe({ name: "Mi escritorio" }), undefined);
  const jugar = USOS[0], t = { name: "X", widgets: [pieza("clock"), pieza("luna_chat")], settings: { luces: "espejo" } };
  assert.deepEqual(falta(jugar, t).piezas.map((x) => x.sirve[0]), ["luna_sistema", "luna_control"]);
  assert.deepEqual(falta(jugar, t).pone.map((x) => x[0]), ["ventiladores", "rendimiento"]);
  const p = conDatos(desk(), "Estudio", () => ({ purpose: "trabajo" }));
  assert.equal(p.themes.find((x) => x.name === "Estudio").purpose, "trabajo");
  assert.equal(ir({ ...desk(), ...p }, "Juego").themes.find((x) => x.name === "Estudio").purpose, "trabajo");
});
