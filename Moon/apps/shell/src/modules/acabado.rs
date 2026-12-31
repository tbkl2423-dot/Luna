//! Moon: con qué trazo se dibujan los widgets (2026-12-30, usuario: "el diseño de los widgets no encaja con el wallpaper",
//! "también rediseña los widgets"). Un acabado cambia títulos, botones, renglones, barras, gráficas y el día de hoy; cuál le
//! queda a cada fondo lo elige Ollama al mirarlo.

use moon_core::geom::Rect;
use moon_theme::Color;

use super::motivos;
use crate::{
    render::paint::{Painter, TextStyle},
    ui::Ui,
};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Acabado {
    /// Pastillas redondeadas: el de siempre.
    #[default]
    Suave,
    /// Pinceladas de tinta seca, para dibujo a mano, anime y acuarela.
    Tinta,
    /// Solo líneas finas y mucho aire.
    Lineas,
    /// Segmentos y esquinas de tablero.
    Tecnico,
}

impl Acabado {
    pub fn de(nombre: &str) -> Self {
        match nombre {
            "tinta" => Self::Tinta,
            "lineas" => Self::Lineas,
            "tecnico" => Self::Tecnico,
            _ => Self::Suave,
        }
    }
}

/// Un número de 0 a 1 que siempre sale igual para lo mismo: la pincelada no tiembla entre cuadros.
fn azar(a: f32, b: usize) -> f32 {
    let x = (a * 12.9898 + b as f32 * 78.233).sin() * 43_758.547;
    x - x.floor()
}

/// Una pincelada de izquierda a derecha: cerdas juntas que empiezan parejas y se separan al final.
pub fn pincelada(p: &mut Painter, r: Rect, c: Color) {
    if r.w < 2.0 || r.h < 1.0 {
        return;
    }
    let cerdas = ((r.h / 1.8).ceil() as usize).clamp(3, 14);
    let grueso = (r.h / cerdas as f32) * 1.55;
    let semilla = r.w.round() + r.h;
    for k in 0..cerdas {
        let f = k as f32 / (cerdas - 1) as f32;
        let orilla = (f - 0.5).abs() * 2.0;
        let y = r.y + grueso / 2.0 + (r.h - grueso) * f;
        let entra = r.h * (0.10 + 0.35 * orilla * azar(semilla, k));
        let sale = (r.w * 0.16).min(r.h * 1.6) * azar(semilla, k + 40) * (0.35 + 0.65 * orilla);
        let (x0, x1) = (r.x + entra, r.right() - sale);
        if x1 > x0 {
            let sube = (azar(semilla, k + 80) - 0.5) * r.h * 0.10;
            p.line((x0, y), (x1, y + sube), grueso, c);
        }
    }
}

/// Una vuelta de pincel que no cierra del todo (como un ensō), alrededor de lo de hoy.
pub fn vuelta(p: &mut Painter, cx: f32, cy: f32, radio: f32, c: Color) {
    use std::f32::consts::TAU;
    for k in 0..4 {
        let f = k as f32 / 3.0;
        p.arc(cx, cy, radio * (0.90 + 0.12 * f), -0.18 * TAU + 0.10 * f, TAU * (0.92 - 0.10 * f), radio * 0.10, c);
    }
}

/// El título de un widget. Devuelve dónde empieza lo que sigue.
pub fn titulo(ui: &mut Ui, r: Rect, texto: &str, derecha: &str) -> f32 {
    let (t, pal) = (*ui.t, *ui.pal);
    let chico = TextStyle::new(t.font.smaller).weight(500.0);
    let (wd, _) = ui.p.measure(derecha, chico);
    let (alto, fin) = match ui.p.acabado {
        Acabado::Tinta => {
            let estilo = TextStyle::new(t.font.normal * 1.55).weight(800.0);
            let h = t.font.normal * 2.1;
            let (w, _) = ui.p.measure(texto, estilo);
            ui.p.text(texto, Rect::new(r.x, r.y, r.w * 0.7, h), estilo, pal.on_surface);
            let raya = Rect::new(r.x - 4.0, r.y + h - 3.0, w + 26.0, 5.5);
            if motivos::titulo(ui.p, raya, pal.primary, pal.on_surface) {
                (h, 14.0)
            } else {
                pincelada(ui.p, raya, pal.primary);
                (h, 10.0)
            }
        }
        Acabado::Lineas => {
            let estilo = TextStyle::new(t.font.normal * 1.15).weight(400.0);
            let h = t.font.normal * 1.9;
            ui.p.text(texto, Rect::new(r.x, r.y, r.w * 0.7, h), estilo, pal.on_surface);
            ui.p.rect(Rect::new(r.x, r.y + h, r.w, 1.0), 0.0, pal.on_surface.with_alpha(0.55));
            ui.p.rect(Rect::new(r.x, r.y + h - 0.5, 34.0, 2.0), 0.0, pal.primary);
            (h, 9.0)
        }
        _ => {
            let estilo = TextStyle::new(t.font.normal * 1.1).weight(700.0);
            let h = t.font.normal * 1.9;
            let texto = texto.to_uppercase();
            let (w, _) = ui.p.measure(&texto, estilo);
            ui.p.rect(Rect::new(r.x, r.y + h * 0.22, 4.0, h * 0.56), 0.0, pal.primary);
            ui.p.text(&texto, Rect::new(r.x + 12.0, r.y, r.w * 0.7, h), estilo, pal.on_surface);
            let mut x = r.x + 12.0 + w + 12.0;
            while x < r.right() - wd - 14.0 {
                ui.p.rect(Rect::new(x, r.y + h / 2.0 - 1.0, 5.0, 2.0), 0.0, pal.on_surface.with_alpha(0.35));
                x += 10.0;
            }
            (h, 6.0)
        }
    };
    if !derecha.is_empty() {
        ui.p.text(derecha, Rect::new(r.right() - wd - 2.0, r.y, wd + 2.0, alto), chico, pal.on_surface);
    }
    r.y + alto + fin
}

/// Lo de atrás de un botón (pestañas, agentes, ventiladores). Devuelve el color de su texto.
pub fn boton(ui: &mut Ui, r: Rect, elegido: bool) -> Color {
    let pal = *ui.pal;
    let tenue = pal.on_surface.with_alpha(0.45);
    match (ui.p.acabado, elegido) {
        (Acabado::Suave, _) => {
            ui.p.rect(r, r.h / 2.0, if elegido { pal.primary } else { pal.on_surface.with_alpha(0.08) });
        }
        (Acabado::Tinta, true) => {
            pincelada(ui.p, Rect::new(r.x - 3.0, r.y + 1.0, r.w + 8.0, r.h - 2.0), pal.primary);
            ui.p.anota_caja(r, pal.primary);
        }
        (Acabado::Tinta, false) => {}
        (Acabado::Lineas, true) => {
            ui.p.rect(Rect::new(r.x + 8.0, r.bottom() - 3.0, r.w - 16.0, 2.0), 0.0, pal.primary);
            return pal.on_surface;
        }
        (Acabado::Lineas, false) => {}
        (Acabado::Tecnico, true) => ui.p.rect(r, 2.0, pal.primary),
        (Acabado::Tecnico, false) => ui.p.outline(r.inset(0.5), 2.0, 1.0, tenue),
    }
    if elegido { pal.on_primary } else { pal.on_surface }
}

/// Lo de atrás de un renglón de una lista.
pub fn renglon(ui: &mut Ui, r: Rect, hecho: bool, sobre: bool) {
    let pal = *ui.pal;
    match ui.p.acabado {
        Acabado::Suave => {
            let c = if hecho {
                pal.primary.with_alpha(0.18)
            } else {
                pal.on_surface.with_alpha(if sobre { 0.08 } else { 0.04 })
            };
            ui.p.rect(r, r.h / 2.0, c);
        }
        acabado => {
            if sobre {
                ui.p.rect(r, 4.0, pal.on_surface.with_alpha(0.08));
            }
            let c = pal.on_surface.with_alpha(if acabado == Acabado::Tinta { 0.22 } else { 0.30 });
            ui.p.rect(Rect::new(r.x, r.bottom(), r.w, 1.0), 0.0, c);
        }
    }
}

/// La marca de un renglón: hecho o por hacer.
pub fn marca(ui: &mut Ui, cx: f32, cy: f32, radio: f32, hecho: bool) {
    let pal = *ui.pal;
    if motivos::marca(ui.p, cx, cy, radio, hecho, pal.primary, pal.on_surface) {
        return;
    }
    match ui.p.acabado {
        Acabado::Tinta if hecho => {
            ui.p.line((cx - radio * 0.7, cy), (cx - radio * 0.1, cy + radio * 0.65), 3.2, pal.primary);
            ui.p.line((cx - radio * 0.1, cy + radio * 0.65), (cx + radio * 1.1, cy - radio * 0.9), 2.6, pal.primary);
        }
        Acabado::Tinta => vuelta(ui.p, cx, cy, radio * 0.72, pal.on_surface.with_alpha(0.75)),
        Acabado::Lineas => {
            ui.p.outline(Rect::new(cx - radio * 0.7, cy - radio * 0.7, radio * 1.4, radio * 1.4), radio * 0.7, 1.4, pal.on_surface);
            if hecho {
                ui.p.circle(cx, cy, radio * 0.42, pal.primary);
            }
        }
        Acabado::Tecnico => {
            let c = Rect::new(cx - radio * 0.65, cy - radio * 0.65, radio * 1.3, radio * 1.3);
            ui.p.outline(c, 1.0, 1.4, pal.on_surface);
            if hecho {
                ui.p.rect(c.inset(3.0), 0.0, pal.primary);
            }
        }
        Acabado::Suave => {}
    }
}

/// Una barra de cuánto va: `valor` de 0 a 1.
pub fn medida(ui: &mut Ui, r: Rect, valor: f32, c: Color) {
    let pal = *ui.pal;
    if motivos::barra(ui.p, r, valor, pal.primary, pal.on_surface) {
        return;
    }
    let cy = r.y + r.h / 2.0;
    let w = (r.w * valor).max(4.0);
    match ui.p.acabado {
        Acabado::Tinta => {
            ui.p.rect(Rect::new(r.x, cy - 0.5, r.w, 1.0), 0.0, pal.on_surface.with_alpha(0.35));
            pincelada(ui.p, Rect::new(r.x, cy - r.h * 0.6, w, r.h * 1.2), c);
        }
        Acabado::Lineas => {
            ui.p.rect(Rect::new(r.x, cy - 0.5, r.w, 1.0), 0.0, pal.on_surface.with_alpha(0.40));
            ui.p.rect(Rect::new(r.x, cy - 1.5, w, 3.0), 0.0, c);
            ui.p.circle(r.x + w, cy, 4.0, c);
        }
        _ => {
            let paso = 8.0;
            let n = (r.w / paso).floor().max(1.0) as usize;
            for i in 0..n {
                let lleno = (i as f32 + 0.5) / n as f32 <= valor || i == 0;
                let c = if lleno { c } else { pal.on_surface.with_alpha(0.16) };
                ui.p.rect(Rect::new(r.x + paso * i as f32, r.y, paso - 2.5, r.h), 0.0, c);
            }
        }
    }
}

/// El panel propio de este diseño, detrás de un widget o de la barra (2026-12-30, usuario: "también el estilo, si
/// transparente, glass, o hace un diseño único"). `adorno`: con el símbolo de la obra en una orilla.
pub fn panel(ui: &mut Ui, r: Rect, radio: f32, adorno: bool) {
    let pal = *ui.pal;
    let fondo = pal.surface;
    match ui.p.acabado {
        Acabado::Tinta => {
            // Una mancha de tinta: orilla dispareja, cerdas secas que se salen a los lados y gotas alrededor.
            let semilla = r.w.round() + r.h.round() * 1.7;
            let mut orilla: Vec<(f32, f32)> = Vec::new();
            let mut lado = |de: (f32, f32), a: (f32, f32), nx: f32, ny: f32, base: usize| {
                let largo = (a.0 - de.0).hypot(a.1 - de.1);
                let n = (largo / 16.0).ceil().max(2.0) as usize;
                for i in 0..n {
                    let f = i as f32 / n as f32;
                    let sale = (azar(semilla, base + i) - 0.35) * 7.0;
                    orilla.push((de.0 + (a.0 - de.0) * f + nx * sale, de.1 + (a.1 - de.1) * f + ny * sale));
                }
            };
            let c = 9.0;
            lado((r.x + c, r.y), (r.right() - c, r.y), 0.0, -1.0, 0);
            lado((r.right(), r.y + c), (r.right(), r.bottom() - c), 1.0, 0.0, 200);
            lado((r.right() - c, r.bottom()), (r.x + c, r.bottom()), 0.0, 1.0, 400);
            lado((r.x, r.bottom() - c), (r.x, r.y + c), -1.0, 0.0, 600);
            let tinta = fondo.with_alpha(0.86);
            ui.p.shape(&orilla, tinta, tinta, None);
            for k in 0..3 {
                let y = r.y + r.h * (0.10 + 0.80 * azar(semilla, 800 + k));
                let (a, b) = (4.0 + 8.0 * azar(semilla, 820 + k), 4.0 + 10.0 * azar(semilla, 840 + k));
                ui.p.line((r.x + 1.0, y), (r.x - a, y + 1.5), 2.6, tinta);
                ui.p.line((r.right() - 1.0, y), (r.right() + b, y - 1.5), 2.6, tinta);
            }
            if adorno {
                for k in 0..6 {
                    let (x, y) = (r.right() - r.w * 0.30 * azar(semilla, 860 + k), r.y - 4.0 - 14.0 * azar(semilla, 880 + k));
                    ui.p.circle(x, y, 1.4 + 2.6 * azar(semilla, 900 + k), pal.primary);
                }
                let raya = Rect::new(r.right() - r.w * 0.46, r.bottom() - 3.0, r.w * 0.36, 6.0);
                if !motivos::titulo(ui.p, raya, pal.primary, pal.on_surface) {
                    pincelada(ui.p, raya, pal.primary);
                }
            }
        }
        Acabado::Lineas => {
            ui.p.rect(r, radio.min(6.0), fondo.with_alpha(0.62));
            ui.p.outline(r.inset(5.0), radio.min(4.0), 1.0, pal.on_surface.with_alpha(0.45));
            let l = 18.0;
            for (x, y, sx, sy) in [(r.x, r.y, 1.0, 1.0), (r.right(), r.y, -1.0, 1.0), (r.x, r.bottom(), 1.0, -1.0), (r.right(), r.bottom(), -1.0, -1.0)] {
                ui.p.line((x, y), (x + sx * l, y), 2.2, pal.primary);
                ui.p.line((x, y), (x, y + sy * l), 2.2, pal.primary);
            }
        }
        Acabado::Tecnico => {
            let c = 18.0_f32.min(r.w * 0.2).min(r.h * 0.2);
            let puntos = [(r.x + c, r.y), (r.right(), r.y), (r.right(), r.bottom() - c), (r.right() - c, r.bottom()), (r.x, r.bottom()), (r.x, r.y + c)];
            ui.p.shape(&puntos, fondo.with_alpha(0.84), fondo.with_alpha(0.84), None);
            let mut vuelta: Vec<(f32, f32)> = puntos.to_vec();
            vuelta.push(puntos[0]);
            ui.p.polyline(&vuelta, 1.4, pal.primary.with_alpha(0.75));
            ui.p.rect(Rect::new(r.x + c + 6.0, r.y - 1.5, (r.w * 0.24).min(90.0), 3.0), 0.0, pal.primary);
        }
        Acabado::Suave => {
            ui.p.rect(r, radio, fondo.with_alpha(0.80));
            ui.p.outline(r.inset(4.0), (radio - 4.0).max(0.0), 2.0, pal.primary.with_alpha(0.55));
        }
    }
}

/// La pestañita de lo que está guardado en una orilla.
pub fn pestana(ui: &mut Ui, r: Rect, orilla: &str, icono: char, sobre: bool) {
    let pal = *ui.pal;
    let (cx, cy) = r.center();
    let c = if sobre { pal.primary } else { pal.primary.with_alpha(0.86) };
    if ui.p.acabado == Acabado::Tinta {
        // Un brochazo que sale de la orilla y se adelgaza.
        let de_lado = matches!(orilla, "izquierda" | "derecha");
        let largo = if de_lado { r.h } else { r.w };
        let n = 18;
        let puntos: Vec<(f32, f32)> = (0..=n).map(|i| {
            let f = i as f32 / n as f32;
            let sale = (f * std::f32::consts::PI).sin().max(0.0).powf(0.45) * (0.90 + 0.14 * azar(largo + cy.round(), i));
            let a = (f - 0.5) * largo;
            match orilla {
                "izquierda" => (r.x + r.w * sale, cy + a),
                "derecha" => (r.right() - r.w * sale, cy + a),
                "arriba" => (cx + a, r.y + r.h * sale),
                _ => (cx + a, r.bottom() - r.h * sale),
            }
        }).collect();
        ui.p.shape(&puntos, c, c, None);
        ui.p.anota_caja(r, c);
    } else {
        ui.p.rect(r, r.w.min(r.h) * 0.32, c);
    }
    ui.p.icon(icono, cx, cy, 20.0, 1.0, pal.on_primary);
}
