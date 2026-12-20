// ---- Parche Luna (2026-12-16): la flechita de los iconos ocultos, arriba del panel de volumen ----
// Pedido: "en la parte de arriba agrega la opcion de la flechita de los iconos del sistema".

/// El alto del botón de arriba (con su espacio).
fn luna_bandeja_alto(t: &Tokens) -> f32 {
    t.icon.small * 1.6 + t.spacing.large
}

/// El botón ^: abre o cierra la burbuja de iconos ocultos al lado del panel; encendido mientras está abierta.
fn luna_bandeja_boton(ui: &mut Ui, rect: Rect, open: bool) {
    let t = *ui.t;
    let pal = *ui.pal;
    let side = t.icon.small * 1.6;
    let (cx, _) = rect.center();
    let b = Rect::new(cx - side / 2.0, rect.y, side, side);
    let over = ui.hovered(b);
    let fill = if open {
        pal.primary
    } else if over {
        pal.on_surface.with_alpha(0.12)
    } else {
        pal.on_surface.with_alpha(0.06)
    };
    ui.p.rect(b, side / 2.0, fill);
    ui.click(b, Action::LunaBandeja);
    let ink = if open { pal.on_primary } else { pal.primary };
    let (bx, by) = b.center();
    ui.p.icon(icons::EXPAND_LESS, bx, by, t.icon.small * 1.15, 0.0, ink);
}

