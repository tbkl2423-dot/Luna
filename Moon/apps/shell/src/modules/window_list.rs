//! The panel listing an app's open windows, out of the bar beside the app's
//! tile while the pointer rests on it: a picture of each window (taken when
//! the panel opens) and its title. Click a row to bring that window
//! forward, or its ✕ to close it. When the app is the one playing music,
//! the window pictures give way to a small player (the cover, the song, its
//! bars and the buttons), with the ✕ beside the app's name.

use norbanner_core::geom::Rect;

use crate::{
    actions::Action,
    icons,
    media::Track,
    render::paint::TextStyle,
    state::{DesktopApp, SystemState, image_key},
    ui::{Ctx, Ui},
};

// ---- Parche Luna (2026-12-19): el panel de arriba muestra solo los escritorios que se eligen.
// Hoy son Juegos y Música. Limpio y Home no salen aquí: Limpio es el modo suspendido cuando la PC
// no tiene actividad. Clic en una tarjeta pone ese diseño de Luna.

/// Los escritorios que se pueden elegir, en su orden (2026-12-21: los que el usuario puso en Construir) y como se leen.
pub fn luna_elegibles(config: &norbanner_config::Config) -> Vec<(String, String)> {
    let desk = &config.desktop;
    desk.switcher
        .iter()
        .filter(|nombre| desk.themes.iter().any(|tema| tema.name == **nombre))
        .map(|nombre| {
            let suyo = desk.switcher_bar.labels.get(nombre).filter(|t| !t.trim().is_empty());
            let etiqueta = match suyo {
                Some(texto) => texto.clone(),
                None if nombre == "Juego" => "Juegos".to_string(),
                None => nombre.clone(),
            };
            (nombre.clone(), etiqueta)
        })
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

/// Cómo se ven los botones de los escritorios (2026-12-22, usuario: "esta barra no la pude editar ni agregar ni quitar").
pub struct LunaEscEstilo {
    pub color: norbanner_theme::Color,
    pub letra: String,
    pub esquinas: f32,
    pub tamano: f32,
}

pub fn luna_escritorios_size(ui: &Ctx) -> (f32, f32) {
    let t = ui.t;
    let barra = &ui.config.desktop.switcher_bar;
    let n = luna_elegibles(ui.config).len();
    if n == 0 || !barra.enabled {
        return (0.0, 0.0);
    }
    let (tw, th) = luna_esc_tarjeta(t);
    let (tw, th) = (tw * barra.size, th * barra.size);
    // En un lado de la pantalla van uno sobre otro.
    let por_renglon = if matches!(barra.side, norbanner_config::Side::Left | norbanner_config::Side::Right) {
        1
    } else {
        LUNA_ESC_POR_RENGLON
    };
    let (cols, filas) = (n.min(por_renglon) as f32, n.div_ceil(por_renglon) as f32);
    let hueco = t.spacing.small;
    (
        cols * tw + (cols - 1.0) * hueco + t.padding.medium * 2.0,
        filas * th + (filas - 1.0) * hueco + t.padding.medium * 2.0,
    )
}

pub fn luna_escritorios_draw(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    let barra = &ui.config.desktop.switcher_bar;
    let color = match barra.color.as_str() {
        "secondary" => ui.pal.secondary,
        "tertiary" => ui.pal.tertiary,
        otro => norbanner_config::parse_hex(otro).map_or(ui.pal.primary, norbanner_theme::Color::from_u32),
    };
    let estilo = LunaEscEstilo { color, letra: barra.font.clone(), esquinas: barra.rounding, tamano: barra.size };
    ui.p.rect(rect, t.rounding.extra_large, ui.pal.surface.with_alpha(barra.opacity));
    luna_escritorios_tarjetas(ui, rect.inset(t.padding.medium), &estilo);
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
pub fn luna_escritorios_tarjetas(ui: &mut Ui, area: Rect, estilo: &LunaEscEstilo) {
    crate::render::paint::usar_letra(&estilo.letra);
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
        let radio = (t.rounding.large * estilo.esquinas).min(th / 2.0);
        let aqui = puesto.as_deref() == Some(nombre.as_str());
        ui.p.rect(
            tarjeta,
            radio,
            if aqui { estilo.color.with_alpha(0.28) } else { pal.surface_container_high.with_alpha(0.9) },
        );
        if aqui {
            let marca = Rect::new(tarjeta.x + tw * 0.3, tarjeta.bottom() - 4.0, tw * 0.4, 3.0);
            ui.p.rect(marca, 1.5, estilo.color);
        }
        ui.button(tarjeta, radio, pal.on_surface, Action::LunaEscritorio(i));
        ui.p.text(
            etiqueta,
            tarjeta,
            TextStyle::new((t.font.normal * estilo.tamano).min(th * 0.5))
                .weight(if aqui { 700.0 } else { 600.0 })
                .center()
                .face(&estilo.letra),
            if aqui { estilo.color } else { pal.on_surface },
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
        c.desktop.switcher_bar.labels.insert("Juego".into(), "A jugar".into());
        assert_eq!(luna_elegibles(&c)[1], ("Juego".to_string(), "A jugar".to_string()));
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
/// At most this many rows; more windows than that is unusual.
const MAX_ROWS: usize = 6;

/// The window pictures' size, 16:9.
fn thumb_size(ui: &Ctx) -> (f32, f32) {
    let k = ui.t.bar_inner / 44.0;
    (136.0 * k, 76.5 * k)
}

fn row_height(ui: &Ctx) -> f32 {
    thumb_size(ui).1 + ui.t.padding.small * 2.0
}

fn header_height(ui: &Ctx) -> f32 {
    ui.t.bar_inner * 0.85
}

fn controls_height(ui: &Ctx) -> f32 {
    ui.t.bar_inner * 2.5
}

/// What `app` is playing, when it is the app the player controls belong to.
fn playing<'a>(state: &'a SystemState, app: &DesktopApp) -> Option<&'a Track> {
    state
        .media
        .as_ref()
        .filter(|track| !track.app.is_empty() && crate::app::plays_from(&app.app_id, &track.app))
}

pub fn size(ui: &Ctx, app: Option<&DesktopApp>) -> (f32, f32) {
    let t = ui.t;
    // Narrower out of a top or bottom bar: it rises over the windows, and
    // a wide panel there reads as a strip across the screen.
    let horizontal = matches!(
        ui.config.bar.side,
        norbanner_config::Side::Top | norbanner_config::Side::Bottom
    );
    let base = if horizontal { 310.0 } else { 380.0 };
    let w = base * (t.bar_inner / 44.0) + t.padding.medium * 2.0;
    // The playing app: its name and the player, no window pictures.
    let body = if app.and_then(|a| playing(ui.state, a)).is_some() {
        controls_height(ui) + t.spacing.small
    } else {
        app.map_or(1, |a| a.windows.len().clamp(1, MAX_ROWS)) as f32 * row_height(ui)
    };
    let h = t.padding.medium * 2.0 + header_height(ui) + body;
    (w, h)
}

pub fn draw(ui: &mut Ui, rect: Rect, app: Option<&DesktopApp>) {
    let Some(app) = app else { return };
    let t = *ui.t;
    let pal = *ui.pal;
    let (a, b) = (pal.primary, pal.tertiary);
    let ctx = ui.ctx();
    let header_h = header_height(&ctx);
    let row_h = row_height(&ctx);
    let (tw, th) = thumb_size(&ctx);
    let controls_h = controls_height(&ctx);
    let area = rect.inset(t.padding.medium);

    // Header: icon and the app's name.
    let icon_side = header_h * 0.62;
    let icon = Rect::new(
        area.x + t.padding.small,
        area.y + (header_h - icon_side) / 2.0,
        icon_side,
        icon_side,
    );
    if let Some(image) = ui.state.icons.get(&app.app_id) {
        ui.p.image_fit(image_key(&app.app_id), &image, icon);
    }
    let name = ui.state.icons.name(&app.app_id).unwrap_or_else(|| {
        app.app_id
            .rsplit(['\\', '/'])
            .next()
            .unwrap_or("")
            .to_string()
    });
    let name_x = icon.right() + t.spacing.medium;
    ui.p.text(
        &name,
        Rect::new(name_x, area.y, area.right() - name_x, header_h),
        TextStyle::new(t.font.normal).weight(700.0),
        a,
    );

    // The playing app: the ✕ beside its name and the player under it.
    if let Some(track) = playing(ui.state, app) {
        if let Some(&hwnd) = app.windows.first() {
            let side = t.bar_inner * 0.6;
            let close = Rect::new(
                area.right() - side - t.padding.small,
                area.y + (header_h - side) / 2.0,
                side,
                side,
            );
            ui.icon_button(
                close,
                icons::CLOSE,
                side * 0.6,
                0.0,
                None,
                pal.on_surface_variant,
                Action::CloseWindow(hwnd),
            );
        }
        let card = Rect::new(
            area.x,
            area.y + header_h + t.spacing.small,
            area.w,
            controls_h,
        );
        ui.p.rect(card, t.rounding.large, pal.surface_container_high);
        crate::modules::widgets::player_card(ui, track, card.inset(t.padding.small * 1.5));
        return;
    }

    // One row per window.
    let front = ui.state.active.as_ref().map(|w| w.hwnd);
    let mut y = area.y + header_h;
    for &hwnd in app.windows.iter().take(MAX_ROWS) {
        let row = Rect::new(area.x, y, area.w, row_h - 2.0);
        let is_front = front == Some(hwnd);
        if is_front {
            ui.p.rect(row, t.rounding.medium, a.with_alpha(0.12));
            ui.p.rect_gradient(
                Rect::new(row.x + 4.0, row.y + row.h * 0.25, 3.0, row.h * 0.5),
                1.5,
                a,
                b,
            );
        }
        let hovered = ui.button(
            row,
            t.rounding.medium,
            pal.on_surface,
            Action::FocusWindow(hwnd),
        );
        // Close button at the row's end, pushed after the row so it wins
        // the click.
        let close_side = t.bar_inner * 0.6;
        let close = Rect::new(
            row.right() - close_side - (row.h - close_side) / 2.0,
            row.y + (row.h - close_side) / 2.0,
            close_side,
            close_side,
        );
        ui.icon_button(
            close,
            icons::CLOSE,
            close_side * 0.6,
            0.0,
            None,
            if hovered || is_front {
                pal.on_surface
            } else {
                pal.on_surface_variant.with_alpha(0.6)
            },
            Action::CloseWindow(hwnd),
        );
        // The window's picture, or the app's icon until there is one (and
        // for minimized windows, which cannot draw themselves).
        let thumb = Rect::new(row.x + t.padding.medium, row.y + (row.h - th) / 2.0, tw, th);
        match ui.state.previews.get(&hwnd) {
            Some((key, image)) => {
                let (iw, ih) = (image.width as f32, image.height as f32);
                let fit = (tw / iw).min(th / ih);
                let (w, h) = (iw * fit, ih * fit);
                let r = Rect::new(thumb.x + (tw - w) / 2.0, thumb.y + (th - h) / 2.0, w, h);
                ui.p.rect(thumb, t.rounding.small, pal.surface_container_highest);
                ui.p.image(*key, image, r, t.rounding.small);
            }
            None => {
                ui.p.rect(thumb, t.rounding.small, pal.surface_container_highest);
                if let Some(image) = ui.state.icons.get(&app.app_id) {
                    let side = th * 0.45;
                    let (cx, cy) = thumb.center();
                    ui.p.image_fit(
                        image_key(&app.app_id),
                        &image,
                        Rect::new(cx - side / 2.0, cy - side / 2.0, side, side),
                    );
                }
            }
        }
        let mut title = norbanner_shell::tracker::title(hwnd);
        if title.trim().is_empty() {
            title.clone_from(&name);
        }
        let text_x = thumb.right() + t.spacing.medium;
        ui.p.text(
            &title,
            Rect::new(
                text_x,
                row.y + t.padding.small,
                close.x - text_x - t.spacing.small,
                row.h - t.padding.small * 2.0,
            ),
            TextStyle::new(t.font.smaller)
                .weight(if is_front { 600.0 } else { 400.0 })
                .wrap(),
            if is_front {
                pal.on_surface
            } else {
                pal.on_surface_variant
            },
        );
        y += row_h;
    }
}
