// ---- Parche Luna (2026-12-19): el panel de arriba muestra solo los escritorios que se eligen.
// Hoy son Juegos y Música. Limpio y Home no salen aquí: Limpio es el modo suspendido cuando la PC
// no tiene actividad. Clic en una tarjeta pone ese diseño de Luna.

/// Los escritorios que se pueden elegir, en el orden del panel. El nombre guardado de Juego es "Juego".
const LUNA_ESC_ELEGIBLES: [(&str, &str); 2] = [("Juego", "Juegos"), ("Música", "Música")];

fn luna_esc_k(t: &crate::tokens::Tokens) -> f32 {
    t.bar_inner / 44.0
}

fn luna_esc_tarjeta(t: &crate::tokens::Tokens) -> (f32, f32) {
    (168.0 * luna_esc_k(t), 52.0 * luna_esc_k(t))
}

/// El diseño de Luna que está puesto: widgets iguales, o los mismos tipos si se movieron.
fn luna_diseno_puesto(ui: &Ui) -> Option<String> {
    let desk = &ui.config.desktop;
    if let Some(tema) = desk.themes.iter().find(|tema| tema.widgets == desk.widgets) {
        return Some(tema.name.clone());
    }
    let kinds: Vec<&str> = desk.widgets.iter().map(|w| w.kind.as_str()).collect();
    if let Some(tema) = desk.themes.iter().find(|tema| {
        tema.widgets.iter().map(|w| w.kind.as_str()).eq(kinds.iter().copied())
    }) {
        return Some(tema.name.clone());
    }
    desk.widgets.iter().any(|w| w.kind == "lyrics").then(|| "Música".to_string())
}

pub fn luna_escritorios_size(ui: &Ctx) -> (f32, f32) {
    let t = ui.t;
    let n = LUNA_ESC_ELEGIBLES.len() as f32;
    let (tw, th) = luna_esc_tarjeta(t);
    let w = n * tw + (n - 1.0) * t.spacing.small + t.padding.medium * 2.0;
    let h = th + t.padding.medium * 2.0;
    (w, h)
}

pub fn luna_escritorios_draw(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    ui.p.rect(rect, t.rounding.extra_large, pal.surface.with_alpha(0.78));
    let area = rect.inset(t.padding.medium);
    let (tw, th) = luna_esc_tarjeta(&t);
    let puesto = luna_diseno_puesto(ui);
    for (i, (nombre, etiqueta)) in LUNA_ESC_ELEGIBLES.iter().enumerate() {
        let tarjeta = Rect::new(area.x + i as f32 * (tw + t.spacing.small), area.y, tw, th);
        let aqui = puesto.as_deref() == Some(*nombre);
        ui.p.rect(
            tarjeta,
            t.rounding.large,
            if aqui { pal.primary.with_alpha(0.28) } else { pal.surface_container_high.with_alpha(0.9) },
        );
        if aqui {
            let marca = Rect::new(tarjeta.x + tw * 0.3, tarjeta.bottom() - 4.0, tw * 0.4, 3.0);
            ui.p.rect(marca, 1.5, pal.primary);
        }
        ui.button(tarjeta, t.rounding.large, pal.on_surface, Action::LunaEscritorio(i));
        ui.p.text(
            etiqueta,
            tarjeta,
            TextStyle::new(t.font.normal).weight(if aqui { 700.0 } else { 600.0 }).center(),
            if aqui { pal.primary } else { pal.on_surface },
        );
    }
}

/// Se deja por si una acción vieja todavía lo llama. El panel ya no crea escritorios de Windows.
pub fn luna_escritorio_nuevo() {}
// ---- fin del parche Luna (escritorios) ----
