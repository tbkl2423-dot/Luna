//! Moon: los símbolos de la obra del fondo (2026-12-30, usuario: "ocupo que los widgets estén inspirados en el wallpaper, en
//! este caso es un anime... ponlo como opción 2"). Ollama reconoce la obra y escoge de aquí qué va en cada parte; todo se
//! dibuja con trazos, sin imágenes de nadie.

use std::f32::consts::{PI, TAU};

use moon_config::Widget;
use moon_core::geom::Rect;
use moon_theme::Color;

use crate::{
    render::paint::{Painter, TextStyle},
    ui::Ui,
};

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Motivos {
    /// Bajo los títulos: tentaculos, corte, rayo, ola, enredadera, cadena, venas.
    pub titulo: String,
    /// Las barras: cremallera, sangre, venas, energia, cadena.
    pub barra: String,
    /// Lo que se palomea y el día de hoy: ojo, gota, petalo, estrella, espiral, luna.
    pub marca: String,
}

impl Motivos {
    pub fn de(w: &Widget) -> Self {
        let o = |k: &str| w.option(k).to_string();
        Self { titulo: o("motivo_titulo"), barra: o("motivo_barra"), marca: o("motivo_marca") }
    }
}

fn azar(a: f32, b: usize) -> f32 {
    let x = (a * 12.9898 + b as f32 * 78.233).sin() * 43_758.547;
    x - x.floor()
}

fn mezcla(a: Color, b: Color, t: f32) -> Color {
    a.mix(b, t)
}

const NEGRO: Color = Color::rgba(0.03, 0.02, 0.03, 1.0);
const BLANCO: Color = Color::rgba(0.97, 0.96, 0.95, 1.0);

/// Un trazo que se adelgaza hacia la punta.
fn afilado(p: &mut Painter, puntos: &[(f32, f32)], de: f32, a: f32, c: Color) {
    let n = puntos.len().max(2) - 1;
    for (i, par) in puntos.windows(2).enumerate() {
        let f = i as f32 / n as f32;
        p.line(par[0], par[1], (de + (a - de) * f).max(0.6), c);
    }
}

/// Un tentáculo desde `(x, y)`: ondea y termina en punta.
///
/// Mientras va bajo las letras (`recto`) apenas ondea, para no cruzarlas; ya pasadas, se abre hacia `sube`.
fn tentaculo(p: &mut Painter, (x, y): (f32, f32), recto: f32, sale: f32, sube: f32, grueso: f32, onda: f32, c: Color, brillo: Color) {
    let n = 30;
    let puntos: Vec<(f32, f32)> = (0..=n).map(|i| {
        let d = (recto + sale) * i as f32 / n as f32;
        let f = ((d - recto) / sale).clamp(0.0, 1.0);
        let abre = f * f * (3.0 - 2.0 * f);
        (x + d, y + (d / 26.0 + onda).sin() * 1.3 + abre * sube + (f * PI * 1.6).sin() * sube * 0.35)
    }).collect();
    afilado(p, &puntos, grueso, 0.8, c);
    let lomo: Vec<(f32, f32)> = puntos.iter().map(|(a, b)| (*a, b - grueso * 0.16)).collect();
    afilado(p, &lomo[1..n * 2 / 3], grueso * 0.30, 0.5, brillo);
}

/// Venas que nacen en `(x, y)` y se parten en dos.
fn vena(p: &mut Painter, (x, y): (f32, f32), largo: f32, rumbo: f32, grueso: f32, semilla: f32, c: Color, hijas: usize) {
    let (mut a, mut r) = ((x, y), rumbo);
    let pasos = 6;
    for i in 0..pasos {
        r += (azar(semilla, i) - 0.5) * 0.75;
        let l = largo / pasos as f32;
        let b = (a.0 + r.cos() * l, a.1 + r.sin() * l);
        p.line(a, b, (grueso * (1.0 - i as f32 / pasos as f32)).max(0.7), c);
        if hijas > 0 && (i == 1 || i == 3) {
            let lado = if azar(semilla, i + 9) > 0.5 { 0.7 } else { -0.7 };
            vena(p, b, largo * 0.42, r + lado, grueso * 0.6, semilla + i as f32 + 1.3, c, hijas - 1);
        }
        a = b;
    }
}

/// Un ojo de iris encendido sobre negro, con sus venas; `mira` mueve la pupila, `abre` va de 0 (cerrado) a 1.
pub fn ojo(p: &mut Painter, cx: f32, cy: f32, radio: f32, abre: f32, mira: (f32, f32), iris: Color, venas: bool) {
    let (w, h) = (radio, radio * 0.56 * abre.max(0.06));
    if venas {
        for i in 0..7 {
            let lado = if i % 2 == 0 { 0.0 } else { PI };
            let r = lado + (azar(3.7, i) - 0.5) * 1.5;
            let de = (cx + r.cos() * w * 0.92, cy + r.sin() * h * 0.8);
            vena(p, de, radio * (0.42 + 0.30 * azar(1.1, i)), r, (radio * 0.045).max(1.0), 2.0 + i as f32, iris, 1);
        }
    }
    let orilla = |s: f32| -> Vec<(f32, f32)> {
        (0..=20).map(|i| {
            let f = i as f32 / 20.0;
            (cx - w + 2.0 * w * f, cy + s * h * (f * PI).sin().max(0.0).powf(0.85) - (f - 0.5) * h * 0.18)
        }).collect()
    };
    let (arriba, abajo) = (orilla(-1.0), orilla(0.82));
    let contorno: Vec<(f32, f32)> = arriba.iter().chain(abajo.iter().rev()).copied().collect();
    p.shape(&contorno, NEGRO, NEGRO, None);
    if abre > 0.4 {
        let ri = h * 0.74;
        let (ix, iy) = (cx + mira.0 * (w - ri) * 0.35, cy - h * 0.06 + mira.1 * h * 0.12);
        p.circle(ix, iy, ri, iris);
        p.circle(ix, iy, ri * 0.78, mezcla(iris, NEGRO, 0.28));
        for k in 0..18 {
            let a = TAU * k as f32 / 18.0;
            p.line((ix + a.cos() * ri * 0.42, iy + a.sin() * ri * 0.42), (ix + a.cos() * ri * 0.92, iy + a.sin() * ri * 0.92), (ri * 0.045).max(0.6),
                mezcla(iris, BLANCO, 0.22));
        }
        p.circle(ix, iy, ri * 0.40, NEGRO);
        p.circle(ix - ri * 0.32, iy - ri * 0.36, ri * 0.15, BLANCO);
    }
    // El párpado, más grueso al centro, y sus pestañas.
    let g = (radio * 0.07).max(1.2);
    p.polyline(&arriba, g, NEGRO);
    p.polyline(&abajo, g * 0.45, NEGRO);
    if radio > 18.0 {
        for i in [13_usize, 15, 17, 19] {
            let (x, y) = arriba[i];
            p.line((x, y), (x + radio * 0.15, y - radio * 0.13), g * 0.55, NEGRO);
        }
    }
}

fn gota(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color, lleno: bool) {
    let puntos: Vec<(f32, f32)> = (0..=24).map(|i| {
        let a = TAU * i as f32 / 24.0;
        let punta = ((1.0 - a.cos()) / 2.0).powi(5);
        (cx + a.sin() * r * 0.68 * (1.0 - punta), cy + r * 0.30 + a.cos() * r * 0.68 - punta * r * 0.55)
    }).collect();
    if lleno {
        p.shape(&puntos, c, c, None);
    } else {
        p.polyline(&puntos, (r * 0.16).max(1.2), c);
    }
}

fn petalo(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color, lleno: bool) {
    for k in 0..5 {
        let a = -PI / 2.0 + TAU * k as f32 / 5.0;
        let puntos: Vec<(f32, f32)> = (0..=12).map(|i| {
            let f = i as f32 / 12.0;
            let lado = if f < 0.5 { 1.0 } else { -1.0 };
            let u = if f < 0.5 { f * 2.0 } else { 2.0 - f * 2.0 };
            let (l, w) = (r * (0.12 + 0.88 * u), r * 0.34 * (u * PI).sin() * lado);
            (cx + a.cos() * l - a.sin() * w, cy + a.sin() * l + a.cos() * w)
        }).collect();
        if lleno { p.shape(&puntos, c, c, None) } else { p.polyline(&puntos, (r * 0.11).max(1.0), c) }
    }
}

fn estrella(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color, lleno: bool) {
    let puntos: Vec<(f32, f32)> = (0..=10).map(|i| {
        let a = -PI / 2.0 + TAU * i as f32 / 10.0;
        let l = if i % 2 == 0 { r } else { r * 0.44 };
        (cx + a.cos() * l, cy + a.sin() * l)
    }).collect();
    if lleno { p.shape(&puntos, c, c, None) } else { p.polyline(&puntos, (r * 0.14).max(1.0), c) }
}

fn espiral(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color, lleno: bool) {
    let puntos: Vec<(f32, f32)> = (0..=40).map(|i| {
        let f = i as f32 / 40.0;
        let a = f * TAU * 2.2;
        (cx + a.cos() * r * f, cy + a.sin() * r * f)
    }).collect();
    p.polyline(&puntos, (r * if lleno { 0.24 } else { 0.12 }).max(1.0), c);
}

fn luna(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color, lleno: bool) {
    let mut puntos: Vec<(f32, f32)> = (0..=16).map(|i| {
        let a = -PI * 0.62 + PI * 1.24 * i as f32 / 16.0 + PI;
        (cx + a.cos() * r, cy + a.sin() * r)
    }).collect();
    let (de, a) = (puntos[16], puntos[0]);
    puntos.extend((1..16).map(|i| {
        let f = i as f32 / 16.0;
        (de.0 + (a.0 - de.0) * f - (f * PI).sin() * r * 0.55, de.1 + (a.1 - de.1) * f)
    }));
    puntos.push(puntos[0]);
    if lleno { p.shape(&puntos, c, c, None) } else { p.polyline(&puntos, (r * 0.13).max(1.0), c) }
}

/// Un círculo de invocación.
fn sello(p: &mut Painter, cx: f32, cy: f32, r: f32, c: Color) {
    let g = (r * 0.035).max(1.0);
    for (k, w) in [(1.0, g * 1.6), (0.86, g), (0.42, g)] {
        p.arc(cx, cy, r * k, 0.0, TAU * 0.999, w, c);
    }
    for giro in [-PI / 2.0, PI / 2.0] {
        let t: Vec<(f32, f32)> = (0..=3).map(|i| {
            let a = giro + TAU * i as f32 / 3.0;
            (cx + a.cos() * r * 0.86, cy + a.sin() * r * 0.86)
        }).collect();
        p.polyline(&t, g, c);
    }
    for k in 0..24 {
        let a = TAU * k as f32 / 24.0;
        p.line((cx + a.cos() * r * 0.90, cy + a.sin() * r * 0.90), (cx + a.cos() * r * 0.96, cy + a.sin() * r * 0.96), g, c);
    }
}

/// La marca de un renglón (`hecho` o no). Falso si no hay motivo.
pub fn marca(p: &mut Painter, cx: f32, cy: f32, r: f32, hecho: bool, vivo: Color, tinta: Color) -> bool {
    let c = if hecho { vivo } else { tinta };
    match p.motivos.marca.clone().as_str() {
        "ojo" => ojo(p, cx, cy, r * 1.15, if hecho { 1.0 } else { 0.06 }, (0.0, 0.0), vivo, false),
        "gota" => gota(p, cx, cy, r, c, hecho),
        "petalo" => petalo(p, cx, cy, r, c, hecho),
        "estrella" => estrella(p, cx, cy, r, c, hecho),
        "espiral" => espiral(p, cx, cy, r, c, hecho),
        "luna" => luna(p, cx, cy, r, c, hecho),
        _ => return false,
    }
    true
}

/// Lo que rodea al día de hoy. Falso si no hay motivo.
pub fn hoy(p: &mut Painter, cx: f32, cy: f32, r: f32, vivo: Color) -> bool {
    match p.motivos.marca.clone().as_str() {
        "ojo" => {
            // El iris alrededor del número.
            p.arc(cx, cy, r * 0.94, 0.0, TAU * 0.999, r * 0.16, vivo);
            for k in 0..20 {
                let a = TAU * k as f32 / 20.0;
                p.line((cx + a.cos() * r * 0.70, cy + a.sin() * r * 0.70), (cx + a.cos() * r * 0.90, cy + a.sin() * r * 0.90), 1.0, vivo);
            }
            for i in 0..5 {
                let a = TAU * (i as f32 + 0.3) / 5.0;
                vena(p, (cx + a.cos() * r, cy + a.sin() * r), r * 0.62, a, 1.6, i as f32, vivo, 0);
            }
        }
        "" => return false,
        _ => {
            crate::modules::acabado::vuelta(p, cx, cy, r, vivo);
            let _ = marca(p, cx + r * 0.95, cy - r * 0.85, r * 0.42, true, vivo, vivo);
        }
    }
    true
}

/// Lo que va bajo un título, a lo largo de `r`. Falso si no hay motivo.
pub fn titulo(p: &mut Painter, r: Rect, vivo: Color, tinta: Color) -> bool {
    let (x, y, w) = (r.x, r.y + r.h / 2.0, r.w);
    let brillo = mezcla(vivo, BLANCO, 0.35);
    match p.motivos.titulo.clone().as_str() {
        "tentaculos" => {
            let oscuro = mezcla(vivo, NEGRO, 0.45);
            tentaculo(p, (x - 4.0, y + 2.0), w * 0.80, 62.0, 7.0, 6.0, 2.4, oscuro, vivo);
            tentaculo(p, (x - 4.0, y + 1.0), w * 0.92, 84.0, -26.0, 7.0, 0.3, vivo, brillo);
            tentaculo(p, (x - 2.0, y + 1.5), w * 0.90, 58.0, -9.0, 5.0, 4.0, vivo, brillo);
        }
        "corte" => {
            p.shape(&[(x - 8.0, y + 2.0), (x + w * 0.55, y - 2.6), (x + w * 1.25, y - 5.0), (x + w * 0.55, y + 2.0)], vivo, vivo, None);
            p.line((x + w * 0.10, y + 5.0), (x + w * 0.96, y + 0.5), 1.2, tinta);
            for k in 0..5 {
                let f = 0.35 + 0.17 * k as f32;
                p.line((x + w * f, y + 4.0 + 5.0 * azar(w, k)), (x + w * f + 6.0, y + 2.0 + 5.0 * azar(w, k)), 1.4, vivo);
            }
        }
        "rayo" => {
            let puntos: Vec<(f32, f32)> = (0..=12).map(|i| {
                let f = i as f32 / 12.0;
                (x + w * 1.15 * f, y + if i % 2 == 0 { -4.0 } else { 4.0 } * (0.5 + azar(w, i)) * (1.0 - f * 0.5))
            }).collect();
            afilado(p, &puntos, 4.5, 1.0, vivo);
        }
        "ola" => {
            for (k, c) in [(0.0, vivo), (1.0, tinta)] {
                let puntos: Vec<(f32, f32)> = (0..=60).map(|i| {
                    let f = i as f32 / 60.0;
                    (x + w * 1.1 * f, y + k * 5.0 + (f * TAU * 5.0 + k * 1.5).sin() * 3.0 * (1.0 - f * 0.7))
                }).collect();
                afilado(p, &puntos, 3.4 - k, 0.8, c);
            }
        }
        "enredadera" => {
            let punto = |f: f32| (x + w * 1.1 * f, y + (f * TAU * 2.0).sin() * 3.0);
            let puntos: Vec<(f32, f32)> = (0..=40).map(|i| punto(i as f32 / 40.0)).collect();
            p.polyline(&puntos, 1.8, tinta);
            for k in 0..6 {
                let (a, b) = punto(0.08 + 0.17 * k as f32);
                let s = if k % 2 == 0 { -1.0 } else { 1.0 };
                p.shape(&[(a, b), (a + 5.0, b + s * 7.0), (a + 14.0, b + s * 7.5), (a + 9.0, b + s * 1.5)], vivo, vivo, None);
            }
        }
        "cadena" => {
            let mut k = x;
            let mut i = 0;
            while k < x + w * 1.1 {
                if i % 2 == 0 { p.outline(Rect::new(k, y - 3.5, 13.0, 7.0), 3.5, 1.8, vivo) } else { p.line((k + 1.0, y), (k + 8.0, y), 2.6, tinta) }
                k += if i % 2 == 0 { 11.0 } else { 7.0 };
                i += 1;
            }
        }
        "venas" => {
            // Bajo las letras va derecha; se parte cuando ya las pasó.
            let raiz: Vec<(f32, f32)> = (0..=10).map(|i| (x - 3.0 + (w * 0.84 + 3.0) * i as f32 / 10.0, y + (azar(w, i) - 0.5) * 2.4)).collect();
            p.polyline(&raiz, 3.0, vivo);
            let fin = raiz[10];
            for (k, r) in [-0.35_f32, 0.12, 0.55].into_iter().enumerate() {
                vena(p, fin, 46.0 - 8.0 * k as f32, r, 2.6, w + k as f32, vivo, 1);
            }
            for k in 1..4 {
                vena(p, raiz[k * 2 + 1], 13.0, 0.9, 1.6, k as f32, vivo, 0);
            }
        }
        _ => return false,
    }
    true
}

/// Una barra llena hasta `valor`. Falso si no hay motivo.
pub fn barra(p: &mut Painter, r: Rect, valor: f32, vivo: Color, tinta: Color) -> bool {
    let cy = r.y + r.h / 2.0;
    let w = (r.w * valor).max(6.0);
    let tenue = tinta.with_alpha(0.40);
    match p.motivos.barra.clone().as_str() {
        "cremallera" => {
            // Cerrada hasta donde va; lo que falta, abierta en dos.
            let abre = |x: f32| ((x - r.x - w) / (r.w - w).max(1.0)).clamp(0.0, 1.0).sqrt() * 5.5;
            let paso = 5.0;
            let mut x = r.x;
            let mut i = 0;
            while x < r.right() {
                let a = abre(x);
                let s = if i % 2 == 0 { -1.0 } else { 1.0 };
                let c = if x <= r.x + w { tinta } else { tenue };
                p.rect(Rect::new(x, cy + s * (a + 1.6) - 2.4, 3.2, 4.8), 0.0, c);
                x += paso / 2.0 * if a > 0.5 { 1.6 } else { 1.2 };
                i += 1;
            }
            for s in [-1.0_f32, 1.0] {
                let tela: Vec<(f32, f32)> = (0..=16).map(|k| {
                    let x = r.x + r.w * k as f32 / 16.0;
                    (x, cy + s * (abre(x) + 5.2))
                }).collect();
                p.polyline(&tela, 1.2, tenue);
            }
            p.rect(Rect::new(r.x + w - 4.0, cy - 6.0, 9.0, 12.0), 2.0, vivo);
            p.outline(Rect::new(r.x + w + 4.0, cy - 2.5, 12.0, 5.0), 2.0, 1.8, vivo);
        }
        "sangre" => {
            p.rect(Rect::new(r.x, cy - 0.5, r.w, 1.0), 0.0, tenue);
            p.rect(Rect::new(r.x, cy - r.h * 0.45, w, r.h * 0.9), r.h * 0.45, vivo);
            for k in 0..((w / 17.0) as usize) {
                let x = r.x + 8.0 + 17.0 * k as f32 + 6.0 * azar(r.w, k);
                let largo = 3.0 + 9.0 * azar(r.w + 2.0, k);
                p.line((x, cy), (x, cy + r.h * 0.4 + largo), 2.4, vivo);
                p.circle(x, cy + r.h * 0.4 + largo, 2.1, vivo);
            }
        }
        "venas" => {
            p.rect(Rect::new(r.x, cy - 0.5, r.w, 1.0), 0.0, tenue);
            let puntos: Vec<(f32, f32)> = (0..=24).map(|i| (r.x + w * i as f32 / 24.0, cy + (azar(r.w, i) - 0.5) * 4.0)).collect();
            afilado(p, &puntos, 4.5, 2.0, vivo);
            for k in 1..((w / 22.0) as usize + 1) {
                let s = if k % 2 == 0 { 0.8 } else { -0.8 };
                vena(p, (r.x + 22.0 * k as f32 - 8.0, cy), 13.0, s, 1.6, k as f32, vivo, 0);
            }
        }
        "energia" => {
            p.rect(Rect::new(r.x, cy - 0.5, r.w, 1.0), 0.0, tenue);
            let n = ((w / 6.0) as usize).max(3);
            let mut llama: Vec<(f32, f32)> = (0..=n).map(|i| {
                let f = i as f32 / n as f32;
                (r.x + w * f, cy - if i % 2 == 0 { 2.0 } else { 4.0 + 5.0 * azar(r.w, i) })
            }).collect();
            llama.push((r.x + w + 7.0, cy));
            llama.extend([(r.x + w, cy + 3.0), (r.x, cy + 3.0)]);
            p.shape(&llama, mezcla(vivo, BLANCO, 0.25), vivo, None);
        }
        "cadena" => {
            let mut x = r.x;
            let mut i = 0;
            while x < r.right() - 10.0 {
                let c = if x <= r.x + w { vivo } else { tenue };
                if i % 2 == 0 { p.outline(Rect::new(x, cy - 4.0, 13.0, 8.0), 4.0, 2.0, c) } else { p.line((x + 1.0, cy), (x + 8.0, cy), 2.8, c) }
                x += if i % 2 == 0 { 11.0 } else { 7.0 };
                i += 1;
            }
        }
        _ => return false,
    }
    true
}

/// El reloj de la obra: su emblema y la hora al lado, con la fecha debajo.
pub fn reloj(ui: &mut Ui, widget: &Widget, r: Rect) {
    let pal = *ui.pal;
    let c = ui.state.clock;
    let vivo = pal.primary;
    let emblema = widget.option("motivo_emblema").to_string();
    let lado = if emblema.is_empty() { 0.0 } else { (r.h * 0.92).min(r.w * 0.40) };
    let (cx, cy) = (r.x + lado * 0.5 + r.w * 0.02, r.y + r.h * 0.5);
    let minuto = c.minute as f32 / 60.0 * TAU - PI / 2.0;
    match emblema.as_str() {
        // La pupila mira al minuto.
        "ojo" => ojo(ui.p, cx, cy, lado * 0.42, 1.0, (minuto.cos(), minuto.sin()), vivo, true),
        "sello" => sello(ui.p, cx, cy, lado * 0.46, vivo),
        "petalo" => petalo(ui.p, cx, cy, lado * 0.46, vivo, true),
        "estrella" => estrella(ui.p, cx, cy, lado * 0.46, vivo, true),
        "espiral" => espiral(ui.p, cx, cy, lado * 0.44, vivo, true),
        "luna" => luna(ui.p, cx, cy, lado * 0.44, vivo, true),
        "gota" => gota(ui.p, cx, cy, lado * 0.46, vivo, true),
        _ => {}
    }
    let x = r.x + if lado > 0.0 { lado + r.w * 0.06 } else { 0.0 };
    let hora = crate::modules::clocks::full_time(widget, &c, ui.config.services.use_twelve_hour_clock, true);
    let fecha = crate::modules::clocks::date(ui, widget, "dddd, d MMMM");
    let ancho = r.right() - x;
    let mut tam = r.h * 0.62;
    let (w, _) = ui.p.measure(&hora, TextStyle::new(tam).weight(800.0).face(&widget.font));
    if w > ancho {
        tam *= ancho / w;
    }
    let estilo = TextStyle::new(tam).weight(800.0).face(&widget.font);
    let alto = tam * 1.12;
    let alto_fecha = if fecha.is_some() { r.h * 0.20 } else { 0.0 };
    let y = r.y + (r.h - alto - alto_fecha) / 2.0;
    ui.p.text(&hora, Rect::new(x, y, ancho, alto), estilo, pal.on_surface);
    let (w, _) = ui.p.measure(&hora, estilo);
    if let Some(fecha) = fecha {
        let estilo = TextStyle::new((alto_fecha * 0.62).max(13.0)).weight(650.0);
        ui.p.text(&fecha, Rect::new(x, y + alto, ancho, alto_fecha), estilo, pal.on_surface);
    }
    let _ = titulo(ui.p, Rect::new(x, y + alto - 5.0, w * 0.82, 8.0), vivo, pal.on_surface);
}
