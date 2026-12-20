// ---- Parche Luna (2026-12-16): "en la parte de abajo del escritorio al acercar el mouse quiero que se muestre la
// ventana de los distintos escritorios que hay". Panel que sale del borde de abajo: una tarjeta por escritorio
// virtual (su nombre y los íconos de sus apps abiertas; el actual resaltado). Clic en la tarjeta: cambia a ese
// escritorio; clic en un ícono: trae esa app. A la derecha: escritorio nuevo y la Vista de tareas de Windows.

/// Íconos por tarjeta: dos filas.
const LUNA_ESC_COLUMNAS: usize = 5;

fn luna_esc_k(t: &crate::tokens::Tokens) -> f32 {
    t.bar_inner / 44.0
}

fn luna_esc_icono(t: &crate::tokens::Tokens) -> f32 {
    30.0 * luna_esc_k(t)
}

fn luna_esc_tarjeta(t: &crate::tokens::Tokens) -> (f32, f32) {
    let lado = luna_esc_icono(t);
    let w = lado * LUNA_ESC_COLUMNAS as f32 + 4.0 * (LUNA_ESC_COLUMNAS as f32 - 1.0) + t.padding.medium * 2.0;
    let h = t.font.normal * 2.0 + lado * 2.0 + 4.0 + t.padding.medium * 2.0;
    (w, h)
}

fn luna_esc_boton(t: &crate::tokens::Tokens) -> f32 {
    40.0 * luna_esc_k(t)
}

pub fn luna_escritorios_size(ui: &Ctx) -> (f32, f32) {
    let t = ui.t;
    let n = ui.state.desktops.list.len().max(1) as f32;
    let (tw, th) = luna_esc_tarjeta(t);
    let w = n * tw + n * t.spacing.small + luna_esc_boton(t) + t.padding.medium * 2.0;
    let h = th + t.padding.medium * 2.0;
    (w, h)
}

pub fn luna_escritorios_draw(ui: &mut Ui, rect: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    // Fondo propio: con el marco transparente, lo de atrás no debe colarse.
    ui.p.rect(rect, t.rounding.extra_large, pal.surface.with_alpha(0.78));
    let area = rect.inset(t.padding.medium);
    let (tw, th) = luna_esc_tarjeta(&t);
    let lado = luna_esc_icono(&t);
    let actual = ui.state.desktops.current;
    let escritorios: Vec<Option<String>> = ui.state.desktops.list.iter().map(|d| d.name.clone()).collect();
    let escritorios = if escritorios.is_empty() { vec![None] } else { escritorios };
    for (i, nombre) in escritorios.iter().enumerate() {
        let tarjeta = Rect::new(area.x + i as f32 * (tw + t.spacing.small), area.y, tw, th);
        let aqui = i == actual;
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
        let dentro = tarjeta.inset(t.padding.medium);
        // 2026-12-17 ("aquí debe decir Música"): sin nombre de Windows, el actual se llama como el diseño de Luna
        // que está puesto (el tema guardado igual a los widgets; si Norbanner los movió, Música si trae la letra).
        let diseno = || {
            let desk = &ui.config.desktop;
            desk.themes
                .iter()
                .find(|t| t.widgets == desk.widgets)
                .map(|t| t.name.clone())
                .or_else(|| desk.widgets.iter().any(|w| w.kind == "lyrics").then(|| "Música".to_string()))
        };
        let titulo = match nombre.as_deref().map(str::trim) {
            Some(n) if !n.is_empty() => n.to_string(),
            _ => aqui.then(diseno).flatten().unwrap_or_else(|| format!("Escritorio {}", i + 1)),
        };
        ui.p.text(
            &titulo,
            Rect::new(dentro.x, dentro.y, dentro.w, t.font.normal * 1.6),
            TextStyle::new(t.font.small).weight(if aqui { 700.0 } else { 600.0 }).center(),
            if aqui { pal.primary } else { pal.on_surface },
        );
        let apps: Vec<DesktopApp> = ui
            .state
            .desktop_apps
            .get(i)
            .map(|a| a.iter().filter(|app| !app.windows.is_empty()).cloned().collect())
            .unwrap_or_default();
        let arriba = dentro.y + t.font.normal * 2.0;
        if apps.is_empty() {
            ui.p.text(
                "Vacío",
                Rect::new(dentro.x, arriba, dentro.w, lado * 2.0),
                TextStyle::new(t.font.small * 0.9).center(),
                pal.on_surface_variant,
            );
            continue;
        }
        let maximo = LUNA_ESC_COLUMNAS * 2;
        let mostrados = apps.len().min(maximo);
        for (j, app) in apps.iter().take(mostrados).enumerate() {
            let fila = j / LUNA_ESC_COLUMNAS;
            let en_fila = if fila == 0 { mostrados.min(LUNA_ESC_COLUMNAS) } else { mostrados - LUNA_ESC_COLUMNAS };
            let col = j % LUNA_ESC_COLUMNAS;
            let ancho_fila = en_fila as f32 * lado + (en_fila as f32 - 1.0) * 4.0;
            let x = dentro.x + (dentro.w - ancho_fila) / 2.0 + col as f32 * (lado + 4.0);
            let celda = Rect::new(x, arriba + fila as f32 * (lado + 4.0), lado, lado);
            // El último lugar dice cuántas más hay.
            if j == maximo - 1 && apps.len() > maximo {
                ui.p.text(
                    &format!("+{}", apps.len() - maximo + 1),
                    celda,
                    TextStyle::new(t.font.small * 0.9).weight(600.0).center(),
                    pal.on_surface_variant,
                );
                continue;
            }
            ui.button(
                celda,
                lado * 0.24,
                pal.on_surface,
                Action::ActivateApp {
                    desktop: i,
                    windows: app.windows.clone(),
                },
            );
            let icono = celda.inset(lado * 0.1);
            if let Some(imagen) = ui.state.icons.get(&app.app_id) {
                let opacidad = if aqui { 1.0 } else { 0.8 };
                ui.p.faded(opacidad, |p| {
                    p.image_fit(image_key(&app.app_id), &imagen, icono);
                });
            } else {
                let (cx, cy) = celda.center();
                ui.p.circle(cx, cy, lado / 6.0, pal.outline);
            }
        }
    }
    // Escritorio nuevo y Vista de tareas, uno sobre otro a la derecha.
    let b = luna_esc_boton(&t);
    let x = area.x + escritorios.len() as f32 * (tw + t.spacing.small);
    let medio = area.y + th / 2.0;
    ui.icon_button(
        Rect::new(x, medio - b - t.spacing.extra_small, b, b),
        icons::ADD,
        t.icon.small,
        0.0,
        Some(pal.surface_container_high.with_alpha(0.9)),
        pal.on_surface,
        Action::LunaEscritorioNuevo,
    );
    ui.icon_button(
        Rect::new(x, medio + t.spacing.extra_small, b, b),
        icons::APPS,
        t.icon.small,
        0.0,
        Some(pal.surface_container_high.with_alpha(0.9)),
        pal.on_surface,
        Action::LunaVistaTareas,
    );
}

/// Escritorio nuevo: Win+Ctrl+D (Windows lo crea y se cambia a él).
pub fn luna_escritorio_nuevo() {
    use windows::Win32::UI::Input::KeyboardAndMouse::{
        INPUT, INPUT_0, INPUT_KEYBOARD, KEYBD_EVENT_FLAGS, KEYBDINPUT, KEYEVENTF_KEYUP, SendInput, VIRTUAL_KEY, VK_D,
        VK_LCONTROL, VK_LWIN,
    };
    let tecla = |vk: VIRTUAL_KEY, flags: KEYBD_EVENT_FLAGS| INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            ki: KEYBDINPUT {
                wVk: vk,
                dwFlags: flags,
                ..Default::default()
            },
        },
    };
    let teclas = [VK_LWIN, VK_LCONTROL, VK_D];
    let entradas: Vec<INPUT> = teclas
        .iter()
        .map(|&vk| tecla(vk, KEYBD_EVENT_FLAGS(0)))
        .chain(teclas.iter().rev().map(|&vk| tecla(vk, KEYEVENTF_KEYUP)))
        .collect();
    // SAFETY: el arreglo vive durante la llamada.
    unsafe {
        SendInput(&entradas, size_of::<INPUT>() as i32);
    }
}
// ---- fin del parche Luna (escritorios) ----
