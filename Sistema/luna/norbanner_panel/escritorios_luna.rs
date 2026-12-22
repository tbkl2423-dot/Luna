// ---- Parche Luna (2026-12-19): el panel de arriba muestra solo los escritorios que se eligen.
// Hoy son Juegos y Música. Limpio y Home no salen aquí: Limpio es el modo suspendido cuando la PC
// no tiene actividad. Clic en una tarjeta pone ese diseño de Luna.

/// Los escritorios que se pueden elegir, en su orden (2026-12-21: los que el usuario puso en Construir) y como se leen.
pub fn luna_elegibles(config: &norbanner_config::Config) -> Vec<(String, String)> {
    let desk = &config.desktop;
    desk.switcher
        .iter()
        .filter(|nombre| desk.themes.iter().any(|tema| tema.name == **nombre))
        .map(|nombre| (nombre.clone(), if nombre == "Juego" { "Juegos".to_string() } else { nombre.clone() }))
        .collect()
}

/// Tarjetas por renglón en el panel de arriba.
const LUNA_ESC_POR_RENGLON: usize = 5;

fn luna_esc_tarjeta(t: &crate::tokens::Tokens) -> (f32, f32) {
    let k = t.bar_inner / 44.0;
    (168.0 * k, 52.0 * k)
}

/// El diseño de Luna que está puesto: el que se eligió, uno con los mismos widgets, o los mismos tipos si se movieron.
pub fn luna_diseno_puesto(desk: &norbanner_config::Desktop) -> Option<String> {
    let actual = desk.themes.iter().find(|tema| tema.name == desk.current);
    actual
        .filter(|tema| tema.widgets == desk.widgets)
        .or_else(|| desk.themes.iter().find(|tema| tema.widgets == desk.widgets))
        .or(actual)
        .or_else(|| {
            desk.themes.iter().find(|tema| {
                tema.widgets.iter().map(|w| w.kind.as_str()).eq(desk.widgets.iter().map(|w| w.kind.as_str()))
            })
        })
        .map(|tema| tema.name.clone())
        .or_else(|| desk.widgets.iter().any(|w| w.kind == "lyrics").then(|| "Música".to_string()))
}

pub fn luna_escritorios_size(ui: &Ctx) -> (f32, f32) {
    let t = ui.t;
    let n = luna_elegibles(ui.config).len();
    if n == 0 {
        return (0.0, 0.0);
    }
    let (tw, th) = luna_esc_tarjeta(t);
    let (cols, filas) = (n.min(LUNA_ESC_POR_RENGLON) as f32, n.div_ceil(LUNA_ESC_POR_RENGLON) as f32);
    let hueco = t.spacing.small;
    (
        cols * tw + (cols - 1.0) * hueco + t.padding.medium * 2.0,
        filas * th + (filas - 1.0) * hueco + t.padding.medium * 2.0,
    )
}

pub fn luna_escritorios_draw(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    ui.p.rect(rect, t.rounding.extra_large, ui.pal.surface.with_alpha(0.78));
    luna_escritorios_tarjetas(ui, rect.inset(t.padding.medium));
}

/// En cuántas columnas caben `n` tarjetas en `w` × `h`: acostado van en fila; parado, una sobre otra.
fn luna_esc_columnas(n: usize, w: f32, h: f32) -> usize {
    (1..=n.max(1))
        .min_by(|a, b| {
            let forma = |cols: usize| {
                let filas = n.max(1).div_ceil(cols) as f32;
                ((w / cols as f32) / (h / filas) / 3.0).max(0.01).ln().abs()
            };
            forma(*a).total_cmp(&forma(*b))
        })
        .unwrap_or(1)
}

/// Las tarjetas repartidas en `area`: las usan el panel de arriba y el widget "luna_escritorios".
pub fn luna_escritorios_tarjetas(ui: &mut Ui, area: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let elegibles = luna_elegibles(ui.config);
    if elegibles.is_empty() {
        ui.p.text("Sin escritorios", area, TextStyle::new(t.font.normal).center(), pal.on_surface_variant);
        return;
    }
    let hueco = t.spacing.small;
    let cols = luna_esc_columnas(elegibles.len(), area.w, area.h);
    let filas = elegibles.len().div_ceil(cols);
    let tw = (area.w - (cols as f32 - 1.0) * hueco) / cols as f32;
    let th = (area.h - (filas as f32 - 1.0) * hueco) / filas as f32;
    let puesto = luna_diseno_puesto(&ui.config.desktop);
    for (i, (nombre, etiqueta)) in elegibles.iter().enumerate() {
        let tarjeta = Rect::new(
            area.x + (i % cols) as f32 * (tw + hueco),
            area.y + (i / cols) as f32 * (th + hueco),
            tw,
            th,
        );
        let radio = t.rounding.large.min(th / 2.0);
        let aqui = puesto.as_deref() == Some(nombre.as_str());
        ui.p.rect(
            tarjeta,
            radio,
            if aqui { pal.primary.with_alpha(0.28) } else { pal.surface_container_high.with_alpha(0.9) },
        );
        if aqui {
            let marca = Rect::new(tarjeta.x + tw * 0.3, tarjeta.bottom() - 4.0, tw * 0.4, 3.0);
            ui.p.rect(marca, 1.5, pal.primary);
        }
        ui.button(tarjeta, radio, pal.on_surface, Action::LunaEscritorio(i));
        ui.p.text(
            etiqueta,
            tarjeta,
            TextStyle::new(t.font.normal.min(th * 0.5)).weight(if aqui { 700.0 } else { 600.0 }).center(),
            if aqui { pal.primary } else { pal.on_surface },
        );
    }
}

#[cfg(test)]
mod luna_escritorios_tests {
    use norbanner_config::{Config, DesktopTheme, Widget};

    use super::*;

    #[test]
    fn el_cambiador_muestra_los_que_el_usuario_eligio_y_sabe_cual_esta_puesto() {
        let mut c = Config::default();
        let w = |kind: &str| Widget { kind: kind.into(), ..Widget::default() };
        let tema = |name: &str, kind: &str| DesktopTheme { name: name.into(), widgets: vec![w(kind)], ..DesktopTheme::default() };
        c.desktop.themes = vec![tema("Juego", "clock"), tema("Estudio", "notes"), tema("Copia", "notes")];
        c.desktop.switcher = vec!["Estudio".into(), "Borrado".into(), "Juego".into()];
        let ve: Vec<String> = luna_elegibles(&c).into_iter().map(|(_, etiqueta)| etiqueta).collect();
        assert_eq!(ve, ["Estudio", "Juegos"]);
        c.desktop.widgets = vec![w("notes")];
        c.desktop.current = "Copia".into();
        assert_eq!(luna_diseno_puesto(&c.desktop).as_deref(), Some("Copia"));
        c.desktop.widgets = vec![w("clock")]; // Luna puso Juego sin decirlo en `current`
        assert_eq!(luna_diseno_puesto(&c.desktop).as_deref(), Some("Juego"));
    }

    #[test]
    fn las_tarjetas_se_acomodan_a_la_forma_del_widget() {
        assert_eq!(luna_esc_columnas(2, 368.0, 60.0), 2);
        assert_eq!(luna_esc_columnas(3, 160.0, 200.0), 1);
        assert_eq!(luna_esc_columnas(4, 360.0, 120.0), 2);
    }
}

/// Se deja por si una acción vieja todavía lo llama. El panel ya no crea escritorios de Windows.
pub fn luna_escritorio_nuevo() {}
// ---- fin del parche Luna (escritorios) ----
