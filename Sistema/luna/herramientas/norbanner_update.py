"""Actualizar Norbanner SIN perder el parche de la línea del borde (2026-12-15, usuario: "ya tenemos norbanner
clonado en la pc, solo hay que hacer que Luna clone las actualizaciones para que no dañe los parches").

Orden, y nada del escritorio cambia hasta que el paso 3 sale bien:
  1. Baja el código fuente de la versión nueva (el zip del tag en GitHub; git no está instalado) junto a la vieja:
     E:\\Luna\\Fuentes\\Norbanner\\Norbanner-<versión>.
  2. Le pone los parches. Cada ancla tiene que estar EXACTAMENTE una vez en el código nuevo; si el autor cambió esa
     parte, se detiene sin tocar nada (lo revisa Claude).
  3. Compila la barra (cargo build --release -p norbanner) y revisa que el exe diga la versión nueva.
  4. Respalda lo instalado en E:\\Respaldos\\Norbanner-<vieja>-antes-de-<nueva> (para deshacer).
  5. Instala la versión oficial (trae la app de Ajustes nueva) y encima pone la barra parchada.
  6. Verifica: versión nueva, barra parchada, Norbanner corriendo.
"""
import json
import os
import re  # noqa: F401
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from .sistema import carpeta_temporal
from . import norbanner
from .. import rutas

FUENTES = rutas.FUENTES / "Norbanner"
RESPALDOS = rutas.RESPALDOS
CARGO = Path(os.environ.get("USERPROFILE", "")) / ".cargo" / "bin" / "cargo.exe"
INSTALADOS = ("norbanner.exe", "norbanner-settings.exe")
VERSION = re.compile(r"\d+\.\d+\.\d+")

# Parches de Luna sobre el código de Norbanner: (archivo, ancla original, cómo queda). Mismo cambio que en la 0.1.88.
PARCHES = [
    ("apps/shell/src/screen.rs",
     "let surface = palette.surface.with_alpha(surface_alpha);",
     "let surface = palette.surface.with_alpha(surface_alpha);\n"
     "        // Parche Luna (2026-12-15): con el marco del todo transparente no se dibuja ni la línea del borde ni la\n"
     "        // sombra; solo quedan los óvalos de la barra.\n"
     "        let invisible = transparency.enabled && transparency.base <= 0.0;"),
    ("apps/shell/src/screen.rs",
     "shadow_alpha: 0.55 * (1.0 - fs),",
     "shadow_alpha: if invisible { 0.0 } else { 0.55 * (1.0 - fs) },"),
    ("apps/shell/src/screen.rs",
     "outline: if is_dark(palette) {",
     "outline: if is_dark(palette) && !invisible {"),
    # Vidrio (2026-12-15): con el marco transparente tampoco se pinta el vidrio, así el perfil de rendimiento queda
    # libre para el rendimiento automático de Luna sin que vuelva la franja de la barra.
    ("apps/shell/src/screen.rs",
     "glass: if config.appearance.glass() {",
     "glass: if config.appearance.glass() && !invisible {"),
]

# Tablero (2026-12-16): "agrega una grafica para la GPU, quita el widget de mi perfil y pon ahi solo la hora en 12h y
# donde esta el relog pon ahi los habitos". El código nuevo está en luna/norbanner_panel/tablero_luna.rs; los hábitos
# los escribe asistente.tablero_norbanner en %LOCALAPPDATA%\Norbanner\luna_habitos.txt.
DASH = "apps/shell/src/modules/dashboard.rs"
TABLERO_RS = (Path(__file__).resolve().parent.parent / "norbanner_panel" / "tablero_luna.rs").read_text(encoding="utf-8")
PARCHES_TABLERO = [
    (DASH, "fn cached_uptime(now: Instant) -> Duration {", TABLERO_RS + "fn cached_uptime(now: Instant) -> Duration {"),
    (DASH, "    user_card(ui, user);\n    date_card(ui, date);",
     "    luna_hora(ui, user);\n    luna_habitos(ui, date);"),
    (DASH, "        date_w,\n        calendar_w:", "        date_w: date_w * 1.8,\n        calendar_w:"),
    # 0.1.94: el autor lo dejó en 10.5 (en la 0.1.90 era 11.0); con la cuarta barra (GPU) hace falta más ancho.
    (DASH, "resources_w: t.font.normal * 10.5 +", "resources_w: t.font.normal * 14.5 +"),
    # 0.1.94: cada barra se reconoce por su ícono (glyphs), ya no por su texto (labels, como en la 0.1.90).
    (DASH, "    let glyphs = [icons::MEMORY, icons::MEMORY_ALT, icons::HARD_DRIVE];\n",
     "    let glyphs = [icons::MEMORY, icons::MEMORY_ALT, icons::HARD_DRIVE];\n"
     "    // Parche Luna: la cuarta barra es la GPU (ícono de control de juego).\n"
     "    let luna_g = luna_gpu(ui.now);\n"
     "    let values = [values[0], values[1], values[2], luna_g.uso];\n"
     "    let accents = [accents[0], accents[1], accents[2],\n"
     "        if luna_g.uso.is_some_and(|v| v >= 0.9) { pal.error } else { pal.inverse_primary }];\n"
     "    let glyphs = [glyphs[0], glyphs[1], glyphs[2], icons::SPORTS_ESPORTS];\n"),
    (DASH, "    let column_w = (area.w - gap * 2.0) / 3.0;\n    for index in 0..3 {",
     "    let column_w = (area.w - gap * 3.0) / 4.0;\n    for index in 0..4 {"),
    (DASH, "            2 => (usage.disk_total > 0).then_some(usage.disk_used),",
     "            2 => (usage.disk_total > 0).then_some(usage.disk_used),\n            3 => luna_g.vram,"),
    # Temperaturas (2026-12-16, "en los widgets agregame las temperaturas"): una fila más debajo de los GB, con la
    # del procesador (LibreHardwareMonitor) y la de la GPU (nvidia-smi) alineadas; en rojo si están muy calientes.
    (DASH, "        let track_top = detail_y + detail_h + t.spacing.small;",
     "        // Parche Luna: fila de temperatura (procesador y GPU).\n"
     "        let luna_temp = match index {\n"
     "            0 => luna_cpu_temp(ui.now),\n"
     "            3 => luna_g.temp,\n"
     "            _ => None,\n"
     "        };\n"
     "        if let Some(grados) = luna_temp {\n"
     "            let caliente = grados >= if index == 0 { 85.0 } else { 80.0 };\n"
     "            ui.p.text(\n"
     "                &format!(\"{grados:.0} °C\"),\n"
     "                Rect::new(tile.x + 2.0, detail_y + detail_h, tile.w - 4.0, detail_h),\n"
     "                TextStyle::new(t.font.small * 0.8).weight(600.0).center(),\n"
     "                if caliente { pal.error } else { pal.on_surface_variant },\n"
     "            );\n"
     "        }\n"
     "        let track_top = detail_y + detail_h * 2.0 + t.spacing.small;"),
    ("apps/shell/src/actions.rs", "    ToggleDashboard,\n",
     "    ToggleDashboard,\n    /// Parche Luna: palomea el hábito n (1..) del tablero.\n    LunaHabito(usize),\n"),
    ("apps/shell/src/app.rs", "            Action::OpenPath(path) => {",
     "            Action::LunaHabito(n) => {\n"
     "                crate::modules::dashboard::luna_marcar(n);\n"
     "                self.mark_all_dirty();\n"
     "            }\n"
     "            Action::OpenPath(path) => {"),
]
PARCHES = PARCHES + PARCHES_TABLERO

# Bandeja (2026-12-16): "en la parte de arriba agrega la opcion de la flechita de los iconos del sistema". Arriba del
# panel de volumen/brillo (osd.rs) va el botón ^ que abre la burbuja de iconos ocultos AL LADO del panel (como el
# mezclador); se queda abierta mientras el panel esté abierto. Sin él, esa burbuja solo vive con el mouse sobre el
# botón de la barra, que aquí está apagado.
OSD = "apps/shell/src/modules/osd.rs"
SCREEN = "apps/shell/src/screen.rs"
APP_RS = "apps/shell/src/app.rs"
BANDEJA_RS = (Path(__file__).resolve().parent.parent / "norbanner_panel" / "bandeja_luna.rs").read_text(encoding="utf-8")
PARCHES_BANDEJA = [
    (OSD, "pub fn draw(ui: &mut Ui, rect: Rect, monitor: isize, mixer_open: bool) {",
     BANDEJA_RS + "pub fn draw(ui: &mut Ui, rect: Rect, monitor: isize, mixer_open: bool, bandeja_open: bool) {\n"
     "    luna_bandeja_boton(ui, rect.inset(ui.t.padding.medium), bandeja_open);"),
    (OSD, "        + button_height(ui)\n        + t.padding.medium * 2.0;",
     "        + button_height(ui)\n        + luna_bandeja_alto(t)\n        + t.padding.medium * 2.0;"),
    (OSD, "    let mut y = rect.y + t.padding.medium;",
     "    let mut y = rect.y + t.padding.medium + luna_bandeja_alto(&t);"),
    ("apps/shell/src/actions.rs", "    LunaHabito(usize),\n",
     "    LunaHabito(usize),\n    /// Parche Luna: la flechita de iconos ocultos del panel de volumen.\n    LunaBandeja,\n"),
    (SCREEN, "    pub dashboard_pinned: bool,\n",
     "    pub dashboard_pinned: bool,\n"
     "    /// Parche Luna: la burbuja de iconos ocultos se abrió desde el panel de volumen y sale a su lado.\n"
     "    pub tray_osd: bool,\n"),
    (SCREEN, "            dashboard_pinned: false,\n", "            dashboard_pinned: false,\n            tray_osd: false,\n"),
    (SCREEN, "    pub mixer_open: Rect,\n", "    pub mixer_open: Rect,\n    pub tray_osd_open: Rect,\n"),
    # 0.1.94: la caja del mezclador va en varias líneas y depende del lado de la barra (on_left).
    (SCREEN, "                mh,\n            ),\n            bar_width: bar_w,\n",
     "                mh,\n            ),\n"
     "            tray_osd_open: {\n"
     "                let (tw, th) = tray::size(ctx);\n"
     "                Rect::new(if on_left { inner.x + ow } else { inner.right() - ow - tw }, center_y - oh / 2.0 + "
     "ctx.t.padding.medium, tw, th)\n"
     "            },\n"
     "            bar_width: bar_w,\n"),
    (SCREEN, "            tray: {\n",
     "            tray: if self.tray_osd {\n"
     "                let (tw, th) = tray::size(ctx);\n"
     # "los iconos deben salir donde esta la flechita": la burbuja arranca a la altura del botón y cuelga hacia abajo.
     "                // Parche Luna: la burbuja sale a la altura de la flechita (arriba del panel), hacia abajo.\n"
     "                let along = center_y - oh / 2.0 + ctx.t.padding.medium + th / 2.0;\n"
     "                place(mixer_inner, Edge::Right, along, tw, th, self.tray.progress(now), radius, k)\n"
     "            } else {\n"),
    (SCREEN, "        let mixer_open = self.mixer.wanted;\n",
     "        let mixer_open = self.mixer.wanted;\n        let bandeja_open = self.tray_osd && self.tray.wanted;\n"),
    (SCREEN, "osd::draw(ui, r, monitor, mixer_open);", "osd::draw(ui, r, monitor, mixer_open, bandeja_open);"),
    (APP_RS, "                let mixing = screen.mixer.wanted;\n",
     "                let mixing = screen.mixer.wanted;\n"
     "                let bandeja = screen.tray_osd && screen.tray.wanted;\n"
     "                let bandeja_r = p.tray_osd_open;\n"),
    # 0.1.94: el mezclador se mide en una sola línea y la burbuja tampoco se abre si se arrastra algo (carrying).
    (APP_RS, "                        || (mixing && at_mixer",
     "                        || (bandeja && bandeja_r.contains(x, y))\n                        || (mixing && at_mixer"),
    (APP_RS, "                let want = (over_button || over_bubble) && !panel_open && !carrying;\n",
     "                let want = if screen.tray_osd {\n"
     "                    screen.osd.wanted && !screen.mixer.wanted\n"
     "                } else {\n"
     "                    (over_button || over_bubble) && !panel_open && !carrying\n"
     "                };\n"
     "                if screen.tray_osd && !screen.tray.wanted && !screen.tray.animating(now) {\n"
     "                    screen.tray_osd = false;\n"
     "                }\n"),
    (APP_RS, "            Action::LunaHabito(n) => {\n",
     "            Action::LunaBandeja => {\n"
     "                if let Some(i) = self.pointer_screen() {\n"
     "                    let scale = self.config.appearance.anim();\n"
     "                    let now = Instant::now();\n"
     "                    let screen = &mut self.screens[i];\n"
     "                    let abrir = !(screen.tray_osd && screen.tray.wanted);\n"
     "                    screen.tray_osd = abrir || screen.tray_osd;\n"
     "                    screen.tray.set(abrir, scale, now);\n"
     "                    if abrir && screen.mixer.wanted {\n"
     "                        screen.mixer.set(false, scale, now);\n"
     "                    }\n"
     "                    screen.dirty = true;\n"
     "                    if abrir {\n"
     "                        self.request_tray();\n"
     "                    }\n"
     "                }\n"
     "            }\n"
     "            Action::LunaHabito(n) => {\n"),
]
PARCHES = PARCHES + PARCHES_BANDEJA

# Escritorios (2026-12-16): "en la parte de abajo del escritorio al acercar el mouse quiero que se muestre la ventana
# de los distintos escritorios que hay". Un cajón nuevo en el borde de abajo (escritorios_luna.rs, dentro de
# window_list.rs): una tarjeta por escritorio virtual con sus apps; clic = cambiar de escritorio.
WINLIST = "apps/shell/src/modules/window_list.rs"
ESCRITORIOS_RS = (Path(__file__).resolve().parent.parent / "norbanner_panel" / "escritorios_luna.rs").read_text(
    encoding="utf-8")
_ESC = "crate::modules::window_list::"
# 2026-12-17 ("aquí debe decir Música"): el nombre del escritorio actual sin nombre de Windows = el diseño puesto.
# Mejora del cajón ya puesto: va ANTES del parche que lo inserta (si no, ese parche lo insertaría otra vez).
ESC_TITULO_VIEJO = '        let titulo = match nombre.as_deref().map(str::trim) {\n            Some(n) if !n.is_empty() => n.to_string(),\n            _ => format!("Escritorio {}", i + 1),\n        };\n'
ESC_TITULO_NUEVO = '        // 2026-12-17 ("aquí debe decir Música"): sin nombre de Windows, el actual se llama como el diseño de Luna\n        // que está puesto (el tema guardado igual a los widgets; si Norbanner los movió, Música si trae la letra).\n        let diseno = || {\n            let desk = &ui.config.desktop;\n            desk.themes\n                .iter()\n                .find(|t| t.widgets == desk.widgets)\n                .map(|t| t.name.clone())\n                .or_else(|| desk.widgets.iter().any(|w| w.kind == "lyrics").then(|| "Música".to_string()))\n        };\n        let titulo = match nombre.as_deref().map(str::trim) {\n            Some(n) if !n.is_empty() => n.to_string(),\n            _ => aqui.then(diseno).flatten().unwrap_or_else(|| format!("Escritorio {}", i + 1)),\n        };\n'
# 2026-12-19: el cajón viejo (escritorios de Windows, + y Vista de tareas) se cambia por Juegos y Música.
ESC_PANEL_VIEJO = (Path(__file__).resolve().parent.parent / "norbanner_panel" / "escritorios_luna_antes_20261219.rs").read_text(
    encoding="utf-8")
PARCHES_ESCRITORIOS = [
    (WINLIST, ESC_TITULO_VIEJO, ESC_TITULO_NUEVO),
    (WINLIST, ESC_PANEL_VIEJO, ESCRITORIOS_RS),
    (WINLIST, "/// At most this many rows; more windows than that is unusual.",
     ESCRITORIOS_RS + "/// At most this many rows; more windows than that is unusual."),
    ("apps/shell/src/actions.rs", "    StepDesktop(i32),\n",
     "    StepDesktop(i32),\n    /// Parche Luna: el panel de escritorios de abajo.\n    LunaEscritorio(usize),\n"
     "    LunaEscritorioNuevo,\n    LunaVistaTareas,\n"),
    (APP_RS, "            Action::LunaEscritorio(n) => desktops::go_to(n),\n",
     "            Action::LunaEscritorio(n) => self.luna_poner_escritorio(n),\n"),
    (APP_RS, "            Action::StepDesktop(delta) => desktops::step(delta),\n",
     "            Action::StepDesktop(delta) => desktops::step(delta),\n"
     "            Action::LunaEscritorio(n) => self.luna_poner_escritorio(n),\n"
     f"            Action::LunaEscritorioNuevo => {_ESC}luna_escritorio_nuevo(),\n"
     "            Action::LunaVistaTareas => norbanner_shell::launcher::open_task_view(),\n"),
    (APP_RS, "    fn reload_config(&mut self) {\n",
     "    /// Parche Luna: el panel de arriba elige Juegos (0) o Música (1).\n"
     "    fn luna_poner_escritorio(&mut self, n: usize) {\n"
     "        const ELEGIBLES: [&str; 2] = [\"Juego\", \"Música\"];\n"
     "        let Some(nombre) = ELEGIBLES.get(n).copied() else { return };\n"
     "        let Some(tema) = self.config.desktop.themes.iter().find(|tema| tema.name == nombre).cloned() else {\n"
     "            return;\n"
     "        };\n"
     "        self.save_config(|c| {\n"
     "            c.desktop.widgets = tema.widgets.clone();\n"
     "            c.desktop.arrange = tema.arrange.clone();\n"
     "            c.desktop.hover_effect = tema.hover_effect.clone();\n"
     "            if !c.desktop.layout_key.is_empty() {\n"
     "                c.desktop.layouts.insert(c.desktop.layout_key.clone(), tema.widgets.clone());\n"
     "            }\n"
     "        });\n"
     "        self.sync_desks();\n"
     "        self.mark_all_dirty();\n"
     "    }\n"
     "\n"
     "    fn reload_config(&mut self) {\n"),
    (APP_RS, "            saved.desktop.arrange.clone_from(&config.desktop.arrange);\n",
     "            saved.desktop.arrange.clone_from(&config.desktop.arrange);\n"
     "            saved.desktop.hover_effect.clone_from(&config.desktop.hover_effect);\n"),
    (APP_RS, "                self.config.desktop.arrange = saved.desktop.arrange;\n",
     "                self.config.desktop.arrange = saved.desktop.arrange;\n"
     "                self.config.desktop.hover_effect = saved.desktop.hover_effect;\n"),
    (APP_RS, "            // OSD: the screen edge beside it, the drawer itself, or a recent\n",
     "            // Parche Luna: los escritorios, al acercar el mouse al borde de arriba, en medio (no con el lanzador abierto).\n"
     "            {\n"
     "                let _ = p.size;\n"
     "                let open = p.escritorios_open;\n"
     "                let shown = if screen.escritorios.wanted { open.h } else { 0.0 };\n"
     "                let dentro = !screen.launcher.wanted\n"
     "                    && pointer.is_some_and(|(x, y)| {\n"
     "                        x >= open.x - rounding\n"
     "                            && x <= open.right() + rounding\n"
     "                            && y < open.y.max(3.0) + shown\n"
     "                    });\n"
     "                if dentro != screen.escritorios.wanted {\n"
     "                    screen.escritorios.set(dentro, scale, now);\n"
     "                    screen.dirty = true;\n"
     "                }\n"
     "            }\n"
     "            // OSD: the screen edge beside it, the drawer itself, or a recent\n"),
    (SCREEN, "    pub windows: Drawer,\n",
     "    pub windows: Drawer,\n    /// Parche Luna: los escritorios virtuales, del borde de arriba.\n    pub escritorios: Drawer,\n"),
    (SCREEN, "            osd: Drawer::default(),\n", "            osd: Drawer::default(),\n            escritorios: Drawer::default(),\n"),
    (SCREEN, "            self.windows.set(false, anim_scale, now);\n",
     "            self.windows.set(false, anim_scale, now);\n            self.escritorios.set(false, anim_scale, now);\n"),
    (SCREEN, "            || self.windows.animating(now)\n",
     "            || self.windows.animating(now)\n            || self.escritorios.animating(now)\n"),
    (SCREEN, "    pub windows: Placement,\n",
     "    pub windows: Placement,\n    pub escritorios: Placement,\n    pub escritorios_open: Rect,\n"),
    (SCREEN, "            osd: osd_place,\n",
     "            escritorios: {\n"
     f"                let (ew, eh) = {_ESC}luna_escritorios_size(ctx);\n"
     "                place(inner, Edge::Top, center_x, ew, eh, self.escritorios.progress(now), radius, k)\n"
     "            },\n"
     "            escritorios_open: {\n"
     f"                let (ew, eh) = {_ESC}luna_escritorios_size(ctx);\n"
     "                Rect::new(center_x - ew / 2.0, inner.y, ew, eh)\n"
     "            },\n"
     "            osd: osd_place,\n"),
    (SCREEN, "            self.placements.windows,\n",
     "            self.placements.windows,\n            self.placements.escritorios,\n"),
    (SCREEN, "                window_list::draw(ui, r, window_app);\n            });\n",
     "                window_list::draw(ui, r, window_app);\n            });\n"
     f"            drawer(&mut ui, &placements.escritorios, {_ESC}luna_escritorios_draw);\n"),
]
def _controles_cajon_escritorios(texto):
    return (texto.replace(_ESC + "luna_escritorios_size", "crate::modules::luna_widgets::escritorios_con_controles_size")
            .replace(_ESC + "luna_escritorios_draw", "crate::modules::luna_widgets::escritorios_con_controles_draw"))


# Migra el gancho del cajón ya instalado y usa el mismo destino en instalaciones nuevas.
ESC_CAJON_MIGRACIONES = [
    (archivo, nuevo, _controles_cajon_escritorios(nuevo))
    for archivo, _, nuevo in PARCHES_ESCRITORIOS
    if archivo == SCREEN and _controles_cajon_escritorios(nuevo) != nuevo
]
PARCHES_ESCRITORIOS = ESC_CAJON_MIGRACIONES + [
    (archivo, ancla, _controles_cajon_escritorios(nuevo) if archivo == SCREEN else nuevo)
    for archivo, ancla, nuevo in PARCHES_ESCRITORIOS
]
PARCHES = PARCHES + PARCHES_ESCRITORIOS

# Widgets de Luna en el escritorio (2026-12-16): "gráficas de los hábitos y para agregar hábitos, gráficas del sistema
# GPU, CPU, RAM, discos, ventiladores, un chat donde se juntan los agentes incluyendo Luna y un menú de las
# aplicaciones separado por juegos, internet, redes". Todo el código vive en un archivo nuevo de Luna
# (norbanner_panel/luna_widgets.rs, se copia entero); en el código del autor solo van estas anclas chicas.
WIDGETS = "apps/shell/src/modules/widgets.rs"
DESK = "apps/shell/src/app/desk.rs"
NUEVOS_SHELL = {"apps/shell/src/modules/luna_widgets.rs": "luna_widgets.rs",
                "apps/shell/src/modules/luna_letra_estilos.rs": "luna_letra_estilos.rs",
                # 2026-12-18: motion graphics de la letra para las favoritas de Apple Music
                "apps/shell/src/modules/luna_letra_motion.rs": "luna_letra_motion.rs",
                # 2026-12-23: los diseños Sona y Vitrina de Música y sus ajustes
                "apps/shell/src/modules/luna_vitrina.rs": "luna_vitrina.rs",
                "apps/shell/src/modules/luna_sona_video.rs": "luna_sona_video.rs",
                "apps/shell/src/modules/luna_explorar.rs": "luna_explorar.rs",
                # 2026-12-23: Moon habla directo con su motor de música
                "apps/shell/src/modules/luna_motor.rs": "luna_motor.rs",
                # 2026-12-17: las notas musicales de lo que suena (escritorio Música: ondas y luces LED por nota)
                "crates/norbanner-shell/src/luna_notas.rs": "luna_notas.rs"}
PARCHES_WIDGETS = [
    (WIDGETS, "        if !paper {\n            card(&mut w_ui, widget, r, bounds);\n        }\n",
     # con_vidrio: los de Luna y el calendario (2026-12-16); quién lleva vidrio se decide en luna_widgets.rs
     '        if widget.background == "glass" && crate::modules::luna_widgets::con_vidrio(&widget.kind) {\n'
     "            crate::modules::luna_widgets::fondo_de_panel(&mut w_ui, r);\n"
     "        } else if !paper {\n            card(&mut w_ui, widget, r, bounds);\n        }\n"),
    ("apps/shell/src/modules/mod.rs", "pub mod lyrics;\n", "pub mod lyrics;\npub mod luna_widgets;\n"),
    (WIDGETS, '            "visualizer" => visualizer(&mut w_ui, widget, inner),\n',
     '            "visualizer" => visualizer(&mut w_ui, widget, inner),\n'
     "            kind if crate::modules::luna_widgets::vivo(kind) => {\n"
     "                crate::modules::luna_widgets::draw(&mut w_ui, widget, r, inner, i, view);\n"
     "            }\n"),
    # Anclados al FINAL de lo que puso el parche de escritorios: insertar en medio de otro parche lo partiría y la
    # siguiente actualización lo volvería a poner (duplicado). Pasó con LunaHabito/LunaBandeja (2026-12-16).
    ("apps/shell/src/actions.rs", "    LunaEscritorioNuevo,\n    LunaVistaTareas,\n",
     "    LunaEscritorioNuevo,\n    LunaVistaTareas,\n    /// Parche Luna: un clic en un widget de Luna del escritorio.\n"
     "    LunaWidget(crate::modules::luna_widgets::Accion),\n"),
    ("apps/shell/src/app.rs",
     "            Action::LunaVistaTareas => norbanner_shell::launcher::open_task_view(),\n",
     "            Action::LunaVistaTareas => norbanner_shell::launcher::open_task_view(),\n"
     "            Action::LunaWidget(a) => {\n                crate::modules::luna_widgets::hacer(a);\n"
     "                self.mark_desks_dirty();\n            }\n"),
    # Enter en el campo de un widget de Luna: agrega el hábito o manda el mensaje (y el campo queda vacío).
    (DESK, "            VK_RETURN => widget.text.push('\\n'),\n",
     "            VK_RETURN if crate::modules::luna_widgets::vivo(&widget.kind) => {\n"
     "                let texto = std::mem::take(&mut widget.text);\n"
     "                let kind = widget.kind.clone();\n"
     "                crate::modules::luna_widgets::enviar(&kind, &texto);\n"
     "                self.save_desktop();\n"
     "                self.mark_desks_dirty();\n"
     "                return true;\n"
     "            }\n"
     "            VK_RETURN => widget.text.push('\\n'),\n"),
    # Se redibujan cada segundo (las gráficas y el chat cambian solos).
    (DESK, '                    "calendar" => clock_minute_changed,\n',
     '                    "calendar" => clock_minute_changed,\n'
     "                    kind if crate::modules::luna_widgets::vivo(kind) => true,\n"),
    # El widget luna_control enseña los iconos de la bandeja: Norbanner los lee cada 10 s mientras esté (2026-12-16).
    (DESK, "        if sample {\n            self.state.usage = self.sampler.sample();\n        }\n",
     "        if sample {\n            self.state.usage = self.sampler.sample();\n        }\n"
     '        if self.config.desktop.widgets.iter().any(|w| w.kind == "luna_control")\n'
     "            && self.state.clock.second % 10 == 0\n        {\n            self.request_tray();\n        }\n"),
    # El widget luna_reloj enseña el clima: Norbanner lo trae aunque la barra ya no lo muestre (2026-12-16).
    ("apps/shell/src/app.rs", '            .any(|e| e.enabled && e.id == "weather")\n',
     '            .any(|e| e.enabled && e.id == "weather")\n'
     '            || self.config.desktop.widgets.iter().any(|w| w.kind == "luna_reloj")\n'),
]
PARCHES = PARCHES + PARCHES_WIDGETS

# Animaciones de los widgets de Luna (2026-12-16, "agrégale animaciones a los widgets"): el escritorio pide cuadros
# mientras una corre y deja de pedirlos al terminar (sin gasto en reposo). La 0.1.90 aún no tenía esta línea.
PARCHES_ANIMACION = [
    (DESK, "        music || fading || dragging || draining || flipping || live\n    }\n",
     "        let luna = self.config.desktop.widgets.iter().any(|w| crate::modules::luna_widgets::vivo(&w.kind))\n"
     "            && crate::modules::luna_widgets::animando();\n"
     "        music || fading || dragging || draining || flipping || live || luna\n    }\n"),
]
PARCHES = PARCHES + PARCHES_ANIMACION

# El menú (2026-12-16, usuario: "el menú sin las carpetas ni demás configuraciones"): abre en la lista de todas las
# apps (A-Z) en vez de las fijadas + las carpetas de categorías, y la franja de abajo deja solo apagar (sin captura,
# portapapeles, emojis, carpeta, ajustes ni volver a Windows).
LAUNCHER = "apps/shell/src/modules/launcher.rs"
PARCHES_MENU = [
    (LAUNCHER, "    #[default]\n    Categories,\n    Category(usize),\n    List,\n",
     "    Categories,\n    Category(usize),\n    #[default]\n    List,\n"),
    (LAUNCHER, "        self.view = View::Categories;\n", "        self.view = View::List;\n"),
    (LAUNCHER,
     "    let buttons = [\n"
     "        (icons::SCREENSHOT_REGION, Action::Screenshot),\n"
     "        (icons::CONTENT_PASTE, Action::ClipboardHistory),\n"
     "        (icons::MOOD, Action::EmojiPanel),\n"
     "        (\n"
     "            icons::FOLDER,\n"
     '            Action::OpenPath(PathBuf::from("explorer.exe")),\n'
     "        ),\n"
     "        (icons::SETTINGS, Action::OpenSettings),\n"
     "        // Back to Windows as it was (asks first).\n"
     "        (icons::LOGOUT, Action::ReturnToWindows),\n"
     "        (icons::POWER_SETTINGS_NEW, Action::ToggleSession),\n"
     "    ];\n",
     "    // Parche Luna: solo apagar (el menú sin carpetas ni configuraciones).\n"
     "    let buttons = [(icons::POWER_SETTINGS_NEW, Action::ToggleSession)];\n"),
]
PARCHES = PARCHES + PARCHES_MENU

# La barra (2026-12-16, usuario: "quita esto de la barra de tareas" = el + de "carpeta de apps nueva"): sin ese
# botón; las carpetas que ya haya se siguen viendo.
BARRA = "apps/shell/src/modules/bar.rs"
PARCHES_BARRA = [
    (BARRA, "    let n = ui.config.bar.folders.len() + 1;\n    n as f32 * (app_cell(ui.t) + 2.0) - 2.0\n",
     "    let n = ui.config.bar.folders.len(); // Parche Luna: sin el + de carpeta nueva\n"
     "    (n as f32 * (app_cell(ui.t) + 2.0) - 2.0).max(0.0)\n"),
    (BARRA, "        + group_gap(t) * groups.len() as f32\n",
     "        + group_gap(t) * (groups.len() as f32 - if folders > 0.0 { 0.0 } else { 1.0 })\n"),
    (BARRA, "    // The app folders and the +, after a divider.\n    let mut folder_tiles: Vec<(usize, Rect)> = Vec::new();\n"
            "    {\n        if !first {\n",
     "    // The app folders and the +, after a divider.\n    let mut folder_tiles: Vec<(usize, Rect)> = Vec::new();\n"
     "    {\n        if !first && !ui.config.bar.folders.is_empty() {\n"),
    (BARRA, "        for k in 0..=ui.config.bar.folders.len() {\n",
     "        for k in 0..ui.config.bar.folders.len() {\n"),
]
PARCHES = PARCHES + PARCHES_BARRA

# Escritorio Música (2026-12-17). Usuario: "el efecto de ondas de la música ponlas de este estilo" (mármol líquido en
# semitono) y "el widget de los iconos del sistema ... no me deja cerrarlos": el visualizador con estilo "liquido" lo
# dibuja luna_widgets.rs; y en el escritorio el clic derecho en un icono de la bandeja (widget luna_control) abre el
# menú de esa app (abrir, su propio menú, mostrar en carpeta, cerrar) en vez del menú del widget.
PARCHES_MUSICA = [
    # Norbanner cambia al cargar cualquier estilo que no está en su lista por el primero ("bars"): el líquido tiene
    # que estar en la lista (así también sale en el menú de estilos del widget). Pasó al primer intento (2026-12-17).
    ("crates/norbanner-config/src/lib.rs",
     '        "visualizer",\n        &["bars", "wave", "circle", "fluid", "minimal", "pulse"],\n',
     '        "visualizer",\n        &["bars", "wave", "circle", "fluid", "minimal", "pulse", "liquido"],\n'),
    ("apps/shell/src/strings.rs", '    ("fluid", ["Fluid", "Fluido", "Fluide", "Fluido"]),\n',
     '    ("fluid", ["Fluid", "Fluido", "Fluide", "Fluido"]),\n'
     '    ("liquido", ["Halftone liquid", "Líquido semitono", "Liquide tramé", "Líquido meio-tom"]),\n'),
    # "no abarca toda la pantalla" (2026-12-17): el mármol va sobre TODA la pantalla (`bounds`), no dentro del área
    # segura con su margen. MEJORA: en el código ya parchado cambia la línea vieja; en uno nuevo no está y se salta.
    (WIDGETS, "                crate::modules::luna_widgets::liquido(&mut w_ui, widget, inner);\n",
     "                crate::modules::luna_widgets::liquido(&mut w_ui, widget, bounds);\n"),
    (WIDGETS, '            "visualizer" => visualizer(&mut w_ui, widget, inner),\n',
     '            "visualizer" if widget.style == "liquido" => {\n'
     "                crate::modules::luna_widgets::liquido(&mut w_ui, widget, bounds);\n"
     "            }\n"
     '            "visualizer" => visualizer(&mut w_ui, widget, inner),\n'),
    # Las luces líquidas flotan también en silencio (como las luces ambientales de los videos de referencia):
    # el escritorio pide cuadros mientras haya un visualizador "liquido", no solo mientras suena música.
    (DESK, '                    || w.kind == "visualizer"\n            });\n',
     '                    || w.kind == "visualizer"\n            })\n'
     "            || self\n                .config\n                .desktop\n                .widgets\n"
     '                .iter()\n                .any(|w| w.kind == "visualizer" && w.style == "liquido");\n'),
    (DESK, "        let at = (self.desks[i].rect.left + x, self.desks[i].rect.top + y);\n"
           "        let widget = self.desks[i]\n",
     "        let at = (self.desks[i].rect.left + x, self.desks[i].rect.top + y);\n"
     "        // Parche Luna: un icono de la bandeja del widget luna_control = el menú de esa app.\n"
     "        if let Some(Action::OpenTrayApp(path)) = self.desk_action_at(i, lx, ly) {\n"
     "            return self.luna_menu_bandeja(i, &path, at);\n"
     "        }\n"
     "        let widget = self.desks[i]\n"),
    (DESK, "    fn show_menu(&self, i: usize, at: (i32, i32), entries: &[Entry]) -> Option<u32> {\n",
     "    /// Parche Luna: el menú de una app de la bandeja desde el widget luna_control (como el de la burbuja).\n"
     "    fn luna_menu_bandeja(&mut self, i: usize, path: &str, at: (i32, i32)) {\n"
     '        let mut entries = vec![Entry::Icon(1, word("open").into(), crate::icons::APPS)];\n'
     "        if crate::tray_host::has_icon(path) {\n"
     '            entries.push(Entry::Icon(4, word("app_menu").into(), crate::icons::SETTINGS));\n'
     "        }\n"
     "        entries.extend([\n"
     '            Entry::Icon(2, word("reveal").into(), crate::icons::FOLDER),\n'
     "            Entry::Separator,\n"
     "            Entry::Icon(3, strings::text().tray_close.into(), crate::icons::CLOSE),\n"
     "        ]);\n"
     "        match self.show_menu(i, at, &entries) {\n"
     "            Some(1) => self.perform(Action::OpenTrayApp(path.to_string())),\n"
     "            Some(2) => desktop_items::reveal(std::path::Path::new(path)),\n"
     "            Some(3) => self.perform(Action::CloseTrayApp(path.to_string())),\n"
     "            Some(4) => {\n"
     "                crate::tray_host::click(path, crate::tray_host::Click::Menu);\n"
     "            }\n"
     "            _ => {}\n"
     "        }\n"
     "        self.mark_desks_dirty();\n"
     "    }\n\n"
     "    fn show_menu(&self, i: usize, at: (i32, i32), entries: &[Entry]) -> Option<u32> {\n"),
]
PARCHES = PARCHES + PARCHES_MUSICA

# Notas musicales (2026-12-17, usuario: "quiero que cada color sea una nota musical en este escritorio, tanto las
# ondas como las luces LED"): el análisis de sonido de Norbanner también saca el croma (luna_notas.rs, 4096 muestras)
# y lo deja en Frame::chroma para el visualizador y en luna_notas.txt para las luces LED.
ESPECTRO = "crates/norbanner-shell/src/spectrum.rs"
PARCHES_NOTAS = [
    ("crates/norbanner-shell/src/lib.rs", "pub mod log;\n", "pub mod log;\npub mod luna_notas;\n"),
    (ESPECTRO, "    pub beat: f32,\n}\n",
     "    pub beat: f32,\n    /// Parche Luna: la fuerza de cada nota (do..si), 0–1.\n"
     "    pub chroma: [f32; crate::luna_notas::NOTAS],\n}\n"),
    (ESPECTRO, "            beat: 0.0,\n        }\n",
     "            beat: 0.0,\n            chroma: [0.0; crate::luna_notas::NOTAS],\n        }\n"),
    (ESPECTRO, "    bass_average: f32,\n}\n",
     "    bass_average: f32,\n    /// Parche Luna: las notas.\n    notas: crate::luna_notas::Notas,\n}\n"),
    (ESPECTRO, "            bass_average: 0.0,\n        }\n",
     "            bass_average: 0.0,\n            notas: crate::luna_notas::Notas::new(),\n        }\n"),
    (ESPECTRO, "        self.samples.extend_from_slice(mono);\n",
     "        self.samples.extend_from_slice(mono);\n        self.notas.push(mono);\n"),
    (ESPECTRO, "            for w in &mut f.wave {\n                *w *= 0.8;\n            }\n            return *f;\n",
     "            for w in &mut f.wave {\n                *w *= 0.8;\n            }\n"
     "            f.chroma = self.notas.apagar();\n            return *f;\n"),
    (ESPECTRO, "        self.bass_average = self.bass_average * 0.92 + bass * 0.08;\n        *f\n",
     "        self.bass_average = self.bass_average * 0.92 + bass * 0.08;\n"
     "        f.chroma = self.notas.look(self.rate);\n        *f\n"),
    (ESPECTRO, "            if let Ok(mut shared) = frame.lock() {\n                *shared = look;\n            }\n",
     "            if let Ok(mut shared) = frame.lock() {\n                *shared = look;\n            }\n"
     "            crate::luna_notas::compartir(&look.chroma, look.level, look.beat);\n"),
]
PARCHES = PARCHES + PARCHES_NOTAS


# Escritorio Música, segunda vuelta (2026-12-17). Usuario: "el reloj en todos los escritorios debe ser así [iPhone],
# la barra de música no se debe poder mover y abajo de la línea de tiempo ponle el control del volumen; a la derecha
# un widget que se esconda con el brillo y los iconos del sistema; dependiendo el género será el estilo de la letra"
# y "debe aceptar estilos propios, por eso replicamos el código". El dibujo está en luna_widgets.rs.
MEDIA = "apps/shell/src/media.rs"
PARCHES_MUSICA2 = [
    # Estilos propios: Norbanner dejaba en blanco (o en el primero de su lista) cualquier estilo que no conoce. Los de
    # Luna (los que empiezan con "luna_" y los de sus widgets "luna_...") se respetan.
    ("crates/norbanner-config/src/lib.rs",
     "            if !styles.contains(&w.style.as_str()) {\n                w.style = styles.first()",
     "            if !styles.contains(&w.style.as_str())\n"
     "                && !w.style.starts_with(\"luna_\")\n"
     "                && !w.kind.starts_with(\"luna_\")\n"
     "            {\n                w.style = styles.first()"),
    # El reproductor de vidrio deja una franja abajo para el volumen.
    (WIDGETS, '            "music" => music(&mut w_ui, widget, r, inner),\n',
     '            "music" if crate::modules::luna_widgets::con_volumen(widget) => {\n'
     '                let alto = crate::modules::luna_widgets::ALTO_VOLUMEN;\n'
     '                let arriba = Rect::new(r.x, r.y, r.w, r.h - alto);\n'
     '                let pad = w_ui.t.padding.large;\n'
     '                music(&mut w_ui, widget, arriba, arriba.inset(pad));\n'
     '                crate::modules::luna_widgets::volumen(\n'
     '                    &mut w_ui,\n'
     '                    Rect::new(inner.x, r.bottom() - alto - pad * 0.25, inner.w, alto - pad * 0.5),\n'
     '                );\n'
     '            }\n'
     '            "music" => music(&mut w_ui, widget, r, inner),\n'),
    # La letra según el género de la canción.
    (WIDGETS, '            "lyrics" => lyrics(&mut w_ui, widget, r, inner),\n',
     '            "lyrics" if widget.style == "luna_genero" => {\n'
     '                crate::modules::luna_widgets::letra_genero(&mut w_ui, widget, r);\n'
     '            }\n'
     '            "lyrics" => lyrics(&mut w_ui, widget, r, inner),\n'),
    # Los widgets fijos no se arrastran (un clic sigue siendo clic).
    (DESK, "        let Some(mut drag) = self.desks[i].drag else {\n            return;\n        };\n",
     "        let Some(mut drag) = self.desks[i].drag else {\n            return;\n        };\n"
     "        if self\n            .config\n            .desktop\n            .widgets\n            .get(drag.widget)\n"
     "            .is_some_and(crate::modules::luna_widgets::fijo)\n        {\n            return;\n        }\n"),
    # El género que manda el reproductor (Apple Music sí; Spotify casi nunca) con la canción.
    (MEDIA, "            self.artwork = properties.Thumbnail().ok().and_then(read_artwork);\n",
     "            self.artwork = properties.Thumbnail().ok().and_then(read_artwork);\n"
     "            let generos: Vec<String> = properties\n                .Genres()\n                .ok()\n"
     "                .map(|v| {\n                    (0..v.Size().unwrap_or(0))\n"
     "                        .filter_map(|k| v.GetAt(k).ok())\n"
     "                        .map(|h| h.to_string_lossy())\n                        .collect()\n                })\n"
     "                .unwrap_or_default();\n"
     "            crate::modules::luna_widgets::genero_del_reproductor(&self.title, &self.artist, &generos);\n"),
]
PARCHES = PARCHES + PARCHES_MUSICA2


# "no me deja interactuar con la línea del tiempo y el de volumen" y "no sale la letra de la canción" (2026-12-17).
# El escritorio de Norbanner no manejaba barras que se arrastran (solo sus paneles): ahora sí, con App::slide. La
# línea de tiempo (Slider::MediaSeek, que el autor dejó sin dibujar) la dibuja luna_widgets::volumen. Y Apple Music
# manda el artista como "Artista — Álbum": así lrclib no encontraba la letra; se separa al leer la canción.
UI = "apps/shell/src/ui.rs"
DESK_SOLTAR_VIEJO = (
    '        if crate::modules::luna_widgets::deslizando()\n'
    '            .lock()\n'
    '            .ok()\n'
    '            .and_then(|mut d| d.take())\n'
    '            .is_some()\n'
    '        {\n'
    '            self.desks[i].drag = None;\n'
    '            return;\n'
    '        }\n'
)
DESK_SOLTAR_APPLE = (
    '        let barra = crate::modules::luna_widgets::deslizando()\n'
    '            .lock()\n'
    '            .ok()\n'
    '            .and_then(|mut d| d.take());\n'
    '        if let Some((capa, barra)) = barra {\n'
    '            if !right\n'
    '                && capa == i\n'
    '                && barra.slider == crate::ui::Slider::MediaSeek\n'
    '                && let Some(track) = &self.state.media\n'
    '                && !track.can_seek\n'
    '                && track.app.to_ascii_lowercase().contains("applemusic")\n'
    '            {\n'
    '                let fraccion = ((lx - barra.rect.x) / barra.rect.w).clamp(0.0, 1.0);\n'
    '                crate::modules::luna_widgets::seek_apple(track, fraccion);\n'
    '            }\n'
    '            self.desks[i].drag = None;\n'
    '            return;\n'
    '        }\n'
)
PARCHES_BARRAS = [
    (DESK, DESK_SOLTAR_VIEJO, DESK_SOLTAR_APPLE),
    (DESK, "        self.desks[i].pointer = Some((lx, ly));\n        if right {\n            return;\n        }\n",
     "        self.desks[i].pointer = Some((lx, ly));\n        if right {\n            return;\n        }\n"
     "        // Parche Luna: una barra que se arrastra (línea de tiempo, volumen) bajo el mouse.\n"
     "        let barra = self.desks[i]\n            .hits\n            .iter()\n            .rev()\n"
     "            .find(|h| h.rect.contains(lx, ly))\n            .and_then(|h| match &h.kind {\n"
     "                HitKind::HSlider(s) => Some(crate::screen::Drag { rect: h.rect, slider: *s, horizontal: true }),\n"
     "                HitKind::VSlider(s) => Some(crate::screen::Drag { rect: h.rect, slider: *s, horizontal: false }),\n"
     "                _ => None,\n            });\n"
     "        if let Some(drag) = barra {\n"
     "            if let Ok(mut d) = crate::modules::luna_widgets::deslizando().lock() {\n"
     "                *d = Some((i, drag));\n            }\n"
     "            self.slide(drag, lx, ly);\n            self.desks[i].dirty = true;\n            return;\n        }\n"),
    (DESK, "        self.desks[i].pointer = Some((lx, ly));\n        if self.drag_band(i, (lx, ly))",
     "        self.desks[i].pointer = Some((lx, ly));\n"
     "        let barra = crate::modules::luna_widgets::deslizando().lock().ok().and_then(|d| *d);\n"
     "        if let Some((j, drag)) = barra\n            && j == i\n        {\n"
     "            self.slide(drag, lx, ly);\n            self.desks[i].dirty = true;\n            return;\n        }\n"
     "        if self.drag_band(i, (lx, ly))"),
    (DESK,
     '        let pressed = self.desks[i].pressed.take();\n'
     '        self.desks[i].dirty = true;\n'
     '        if let Some(drag) = self.desks[i].drag.take() {\n',
     '        let pressed = self.desks[i].pressed.take();\n'
     '        self.desks[i].dirty = true;\n'
     + DESK_SOLTAR_APPLE +
     '        if let Some(drag) = self.desks[i].drag.take() {\n'),
    (UI, '    #[expect(dead_code, reason = "no seek bar is drawn at the moment")]\n    MediaSeek,',
     "    /// (Parche Luna: la dibuja el reproductor del escritorio Música.)\n    MediaSeek,"),
    (MEDIA, "                .AlbumTitle()\n                .map(|value| value.to_string_lossy())\n                .unwrap_or_default();\n",
     "                .AlbumTitle()\n                .map(|value| value.to_string_lossy())\n                .unwrap_or_default();\n"
     "            // Parche Luna: Apple Music manda \"Artista — Álbum\" en el artista (y el álbum vacío).\n"
     "            if let Some((artista, album)) = self.artist.split_once(\" \u2014 \") {\n"
     "                if self.album.trim().is_empty() {\n                    self.album = album.trim().to_string();\n"
     "                }\n                self.artist = artista.trim().to_string();\n            }\n"),
    (WIDGETS, '    // Times and bar.\n    let y = head.bottom() + t.spacing.medium;\n    let (position, duration) = position_of(track);\n',
     '    // Times and bar.\n    let y = head.bottom() + t.spacing.medium;\n    // Parche Luna: sin "progress" (Música: la línea que se arrastra va abajo), solo los controles.\n    if !widget.shows("progress") {\n        let _ = y;\n        let row = Rect::new(r.x, r.bottom() - controls_h, r.w, controls_h);\n        transport(ui, track, row, main, p.on_surface, p.surface);\n        return;\n    }\n    let (position, duration) = position_of(track);\n'),
    # "acomoda bien esta parte" (2026-12-17): el reproductor de Música lo dibuja Luna entero.
    (WIDGETS, "            \"music\" if crate::modules::luna_widgets::con_volumen(widget) => {\n",
     "            \"music\" if crate::modules::luna_widgets::con_volumen(widget) => {\n"
     "                crate::modules::luna_widgets::reproductor(&mut w_ui, r);\n            }\n"
     "            \"music\" if crate::modules::luna_widgets::con_volumen(widget) => {\n"),
]
# Vinilo de Codex (2026-12-17): historial de lo que sonó, rueda del volumen, etc.
# 2026-12-17 modo disco: la ruedita gira el aro de canciones. Si el código ya trae la rueda de Codex sin ese brazo
# (instalado antes), se le agrega aquí; en código nuevo del autor esta ancla no está y se salta (MEJORAS).
DESK_RUEDA_VIEJO = '                self.perform(Action::Desk(Desk::ScrollNotes(index, -step)));\n            }\n            Some(Action::VolumeStep(_)) => self.perform(Action::VolumeStep(step)),\n'
DESK_RUEDA_NUEVO = '                self.perform(Action::Desk(Desk::ScrollNotes(index, -step)));\n            }\n            Some(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(_))) => {\n                // Ruedita sobre el aro de canciones del disco (2026-12-17): abajo = las que faltan.\n                self.perform(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(-step)));\n            }\n            Some(Action::VolumeStep(_)) => self.perform(Action::VolumeStep(step)),\n'
PARCHES_VINILO = [
    (DESK, DESK_RUEDA_VIEJO, DESK_RUEDA_NUEVO),
    (APP_RS,
     '            WM_MEDIA => {\n'
     '                self.state.media = self.media.as_ref().and_then(media::Watch::snapshot);\n',
     '            WM_MEDIA => {\n'
     '                self.state.media = self.media.as_ref().and_then(media::Watch::snapshot);\n'
     '                crate::modules::luna_widgets::registrar_reproduccion(self.state.media.as_ref());\n'),
    (DESK,
     '            .and_then(|h| match &h.kind {\n'
     '                HitKind::Scroll(Action::Desk(Desk::ScrollNotes(index, _))) => Some(*index),\n'
     '                _ => None,\n'
     '            });\n'
     '        if let Some(index) = target {\n'
     '            let step = if delta > 0 { -1 } else { 1 };\n'
     '            self.perform(Action::Desk(Desk::ScrollNotes(index, step)));\n'
     '        }\n',
     '            .and_then(|h| match &h.kind {\n'
     '                HitKind::Scroll(action) => Some(action.clone()),\n'
     '                _ => None,\n'
     '            });\n'
     '        let step = if delta > 0 { 1 } else { -1 };\n'
     '        match target {\n'
     '            Some(Action::Desk(Desk::ScrollNotes(index, _))) => {\n'
     '                self.perform(Action::Desk(Desk::ScrollNotes(index, -step)));\n'
     '            }\n'
     '            Some(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(_))) => {\n'
     '                // Ruedita sobre el aro de canciones del disco (2026-12-17): abajo = las que faltan.\n'
     '                self.perform(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(-step)));\n'
     '            }\n'
     '            Some(Action::VolumeStep(_)) => self.perform(Action::VolumeStep(step)),\n'
     '            _ => {}\n'
     '        }\n'),
]
PARCHES = PARCHES + PARCHES_BARRAS + PARCHES_VINILO
PARCHES_MUSICA = [
    (APP_RS, '                if let Some(pista) = &self.state.media {\n                    crate::modules::luna_widgets::registrar_historial(pista);\n                }\n',
     ''),
    (APP_RS, '        self.state.media = self.media.as_ref().and_then(media::Watch::snapshot);\n        self.update_ambient();',
     '        self.state.media = self.media.as_ref().and_then(media::Watch::snapshot);\n        crate::modules::luna_widgets::registrar_reproduccion(self.state.media.as_ref());\n        self.update_ambient();'),
    (APP_RS, '    lyrics_offsets: std::collections::HashMap<crate::lyrics::Song, i32>,',
     '    lyrics_offsets: std::collections::HashMap<String, i32>,'),
    (APP_RS, '            lyrics_offsets: std::collections::HashMap::new(),',
     '            lyrics_offsets: crate::modules::luna_widgets::ajustes_letra(),'),
    (APP_RS, 'const LYRICS_LEAD: Duration = Duration::from_millis(80);\n',
     ''),
    (APP_RS, '        let offset_ms = self.lyrics_offsets.get(&song).copied().unwrap_or(0);\n        let position = timeline.map(|timeline| {\n            let at = timeline.position_at(now) + LYRICS_LEAD;',
     '        let clave = crate::modules::luna_widgets::clave_ajuste_letra(&song);\n        let offset_ms = self.lyrics_offsets.get(&clave).copied().unwrap_or(0);\n        let position = track.and_then(|track| crate::modules::luna_widgets::posicion_reproduccion(track, now)).map(|at| {'),
    (APP_RS, '                    let offset = self.lyrics_offsets.entry(song).or_insert(0);\n                    *offset = (*offset + step * 250).clamp(-10_000, 10_000);',
     '                    let clave = crate::modules::luna_widgets::clave_ajuste_letra(&song);\n                    let offset = self.lyrics_offsets.entry(clave).or_insert(0);\n                    *offset = (*offset + step * 250).clamp(-10_000, 10_000);\n                    crate::modules::luna_widgets::guardar_ajustes_letra(&self.lyrics_offsets);'),
]
PARCHES_ESTUDIO_MUSICA = [
    ('apps/shell/src/app.rs', '    live_checked: Option<Instant>,',
     '    live_checked: Option<Instant>,\n    live_musica: bool,'),
    ('apps/shell/src/app.rs', '            live_checked: None,',
     '            live_checked: None,\n            live_musica: false,'),
    ('apps/shell/src/app.rs', '                crate::modules::luna_widgets::registrar_reproduccion(self.state.media.as_ref());\n                self.update_ambient();',
     '                crate::modules::luna_widgets::registrar_reproduccion(self.state.media.as_ref());\n                if self.escritorio_musica() || self.live_musica {\n                    self.sync_live(false);\n                }\n                self.update_ambient();'),
    ('apps/shell/src/app.rs', '        let waiting = track.is_some() && self.lyrics.is_some() && looked.is_none();',
     '        if self.escritorio_musica() && let Some(track) = track {\n            let estado = match &looked {\n                None => "buscando",\n                Some(None) => "sin_marcas",\n                Some(Some(lines)) if lines.iter().any(|l| !l.words.is_empty()) => "palabras",\n                Some(Some(_)) => "renglones",\n            };\n            crate::modules::luna_widgets::estado_letra(track, estado);\n            if let Some(fetcher) = self.lyrics.as_mut()\n                && let Some(proxima) = crate::modules::luna_widgets::letra_siguiente(track) {\n                fetcher.anticipar(proxima);\n            }\n        }\n        let waiting = track.is_some() && self.lyrics.is_some() && looked.is_none();'),
    ('apps/shell/src/app.rs', '*offset = (*offset + step * 250).clamp(-10_000, 10_000);',
     '*offset = (*offset + step * 50).clamp(-10_000, 10_000);'),
    ('apps/shell/src/app/desk.rs', '    pub(super) fn sync_live(&mut self, now: bool) {\n        let path = self.config.desktop.live_wallpaper.clone();',
     '    pub(super) fn escritorio_musica(&self) -> bool {\n        self.config.desktop.widgets.iter().any(|w| w.kind == "music" && w.style == "luna_disco")\n    }\n\n    pub(super) fn sync_live(&mut self, now: bool) {\n        use crate::modules::luna_widgets as musica;\n        let cubierto = self.desks.iter().all(|d| d.covered && !d.raised());\n        let video = if self.escritorio_musica() && !cubierto {\n            self.state.media.as_ref().and_then(musica::video_musica)\n        } else {\n            None\n        };\n        let personalizada = video.is_some();\n        let path = video.unwrap_or_else(|| self.config.desktop.live_wallpaper.clone());\n        self.live_musica = personalizada;\n        if !personalizada {\n            musica::mostrar_video_musica(false);\n        }'),
    ('apps/shell/src/app/desk.rs', "                // Not playable (moved, deleted): Windows' wallpaper again.\n                self.config.desktop.live_wallpaper.clear();\n                self.save_config(|c| c.desktop.live_wallpaper.clear());",
     '                if personalizada {\n                    musica::video_musica_fallido(path.into());\n                    self.live_musica = false;\n                    musica::mostrar_video_musica(false);\n                } else {\n                    self.config.desktop.live_wallpaper.clear();\n                    self.save_config(|c| c.desktop.live_wallpaper.clear());\n                }'),
    ('apps/shell/src/app/desk.rs', '        let covered = self.desks.iter().all(|d| d.covered && !d.raised());\n        if let Some(live) = self.live.as_mut() {\n            live.set_paused(covered);\n        }',
     '        if let Some(live) = self.live.as_mut() {\n            if personalizada {\n                if let Some(track) = &self.state.media {\n                    live.set_paused(cubierto || !track.playing);\n                    if let Some(posicion) = musica::posicion_reproduccion(track, Instant::now()) {\n                        live.sincronizar_video(posicion);\n                    }\n                }\n            } else {\n                live.set_paused(cubierto);\n            }\n        }'),
    ('apps/shell/src/app/desk.rs', '        let every = if video {\n            16',
     '        let every = if video || (playing && self.escritorio_musica()) {\n            16'),
    ('apps/shell/src/app/desk.rs', '        let live = self.live.as_ref();\n        for (i, desk)',
     '        let live = self.live.as_ref();\n        crate::modules::luna_widgets::mostrar_video_musica(\n            self.live_musica && live.is_some_and(crate::live_wallpaper::Live::video_listo));\n        for (i, desk)'),
    ('apps/shell/src/live_wallpaper.rs', 'const VIDEO: [&str; 6] = ["mp4", "webm", "mkv", "mov", "wmv", "avi"];',
     'const VIDEO: [&str; 7] = ["mp4", "m4v", "webm", "mkv", "mov", "wmv", "avi"];'),
    ('apps/shell/src/live_wallpaper.rs', '    /// Pauses (covered desktops) or plays on.',
     '    pub fn video_listo(&self) -> bool {\n        matches!(self, Self::Video(video) if video.bitmap.is_some())\n    }\n\n    pub fn sincronizar_video(&mut self, posicion: Duration) {\n        if let Self::Video(video) = self {\n            // SAFETY: El motor de video pertenece al hilo del escritorio.\n            unsafe {\n                let duracion = video.engine.GetDuration();\n                if !duracion.is_finite() || duracion <= 0.0 {\n                    return;\n                }\n                let esperado = posicion.as_secs_f64().rem_euclid(duracion);\n                let distancia = (video.engine.GetCurrentTime() - esperado).abs();\n                if distancia.min((duracion - distancia).abs()) > 0.25 {\n                    let _ = video.engine.SetCurrentTime(esperado);\n                }\n            }\n        }\n    }\n\n    /// Pauses (covered desktops) or plays on.'),
    ('apps/shell/src/lyrics.rs', '/// A finished lookup: the lyrics (`None` when the song has none), or `Err`\n/// when the service could not be reached, which is tried again later.\npub type Found = (Song, Result<Option<Arc<Vec<Line>>>, ()>);\n\npub struct Fetcher {\n    requests: SyncSender<(Song, Option<Duration>)>,\n    results: Arc<Mutex<Vec<Found>>>,\n    cache: HashMap<Song, Option<Arc<Vec<Line>>>>,\n    pending: Option<Song>,\n}\n\nimpl Fetcher {\n    /// Starts the worker; it posts `message` to `hwnd` when a lookup ends.\n    pub fn start(hwnd: HWND, message: u32) -> Option<Self> {\n        let (requests, inbox) = mpsc::sync_channel(1);\n        let results = Arc::new(Mutex::new(Vec::new()));\n        let window = hwnd.0 as isize;\n        {\n            let results = results.clone();\n            thread::Builder::new()\n                .name("norbanner-lyrics".into())\n                .spawn(move || run(&inbox, &results, window, message))\n                .ok()?;\n        }\n        Some(Self {\n            requests,\n            results,\n            cache: HashMap::new(),\n            pending: None,\n        })\n    }\n\n    /// The lyrics for `song` if they are known; otherwise starts a lookup\n    /// (one at a time) and returns `None` until it ends. Called again while\n    /// the song plays, it starts the lookup once the worker is free.\n    pub fn get(&mut self, song: &Song, length: Option<Duration>) -> Option<Option<Arc<Vec<Line>>>> {\n        if let Some(known) = self.cache.get(song) {\n            return Some(known.clone());\n        }\n        if self.pending.as_ref() != Some(song)\n            && self.requests.try_send((song.clone(), length)).is_ok()\n        {\n            self.pending = Some(song.clone());\n        }\n        None\n    }\n\n    /// Takes every finished lookup: found or not found go into the cache;\n    /// a song whose lookup failed (no network, the service too slow) is\n    /// left out, so asking again looks it up again.\n    pub fn collect(&mut self) {\n        let finished = self\n            .results\n            .lock()\n            .map(|mut results| std::mem::take(&mut *results))\n            .unwrap_or_default();\n        for (song, outcome) in finished {\n            if self.pending.as_ref() == Some(&song) {\n                self.pending = None;\n            }\n            match outcome {\n                Ok(lines) => {\n                    if lines.is_none() {\n                        norbanner_shell::log::line(&format!(\n                            "lyrics: no synced lyrics for \\"{}\\" by {}",\n                            song.title, song.artist\n                        ));\n                    }\n                    self.cache.insert(song, lines);\n                }\n                Err(()) => norbanner_shell::log::line(&format!(\n                    "lyrics: lookup failed for \\"{}\\" by {}; will try again",\n                    song.title, song.artist\n                )),\n            }\n        }\n    }\n}\n\nfn run(\n    inbox: &Receiver<(Song, Option<Duration>)>,\n    results: &Mutex<Vec<Found>>,\n    window: isize,\n    message: u32,\n) {\n    while let Ok((song, length)) = inbox.recv() {\n        let outcome = lookup(&song, length).map(|lines| lines.map(Arc::new));\n        if let Ok(mut queue) = results.lock() {\n            queue.push((song, outcome));\n        }\n        // SAFETY: Posts a notification by value to the shell\'s own window.\n        unsafe {\n            let _ = PostMessageW(Some(HWND(window as *mut _)), message, WPARAM(0), LPARAM(0));\n        }\n    }\n}\n\n/// Looks the song up on lrclib, then on Unison and Better Lyrics when lrclib\n/// has nothing that fits it (no synced version, or none as long as the\n/// song). The lookup fails (tried again later) only when a service could\n/// not be reached and none found the lyrics.\nfn lookup(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {\n    let mut failed = false;\n    for source in [lrclib, unison, better_lyrics] {\n        match source(song, length) {\n            Ok(Some(lines)) => return Ok(Some(lines)),\n            Ok(None) => {}\n            Err(()) => failed = true,\n        }\n    }\n    if failed { Err(()) } else { Ok(None) }\n}\n\n',
     '/// A provisional line-timed result can arrive before the word-timed lookup finishes.\ntype Found = (Song, Result<Option<Arc<Vec<Line>>>, ()>, bool);\n\npub struct Fetcher {\n    requests: SyncSender<Song>,\n    anticipadas: SyncSender<Song>,\n    results: Arc<Mutex<Vec<Found>>>,\n    cache: HashMap<Song, Option<Arc<Vec<Line>>>>,\n    pending: std::collections::HashSet<Song>,\n}\n\nimpl Fetcher {\n    pub fn start(hwnd: HWND, message: u32) -> Option<Self> {\n        let (requests, inbox) = mpsc::sync_channel(1);\n        let (anticipadas, proxima) = mpsc::sync_channel(1);\n        let results = Arc::new(Mutex::new(Vec::new()));\n        let window = hwnd.0 as isize;\n        for (canal, nombre, progresiva) in [(inbox, "norbanner-lyrics", true),\n                                            (proxima, "norbanner-lyrics-next", false)] {\n            let results = results.clone();\n            thread::Builder::new().name(nombre.into())\n                .spawn(move || run(&canal, &results, window, message, progresiva)).ok()?;\n        }\n        Some(Self { requests, anticipadas, results, cache: HashMap::new(), pending: Default::default() })\n    }\n\n    pub fn get(&mut self, song: &Song, length: Option<Duration>) -> Option<Option<Arc<Vec<Line>>>> {\n        if let Some(known) = self.cache.get(song) {\n            return Some(known.clone());\n        }\n        if length.is_some() && !self.pending.contains(song) && self.requests.try_send(song.clone()).is_ok() {\n            self.pending.insert(song.clone());\n        }\n        None\n    }\n\n    pub fn anticipar(&mut self, song: Song) {\n        if !self.cache.contains_key(&song) && !self.pending.contains(&song)\n            && self.anticipadas.try_send(song.clone()).is_ok() {\n            self.pending.insert(song);\n        }\n    }\n\n    pub fn collect(&mut self) {\n        let finished = self.results.lock().map(|mut r| std::mem::take(&mut *r)).unwrap_or_default();\n        for (song, outcome, finalizado) in finished {\n            if finalizado {\n                self.pending.remove(&song);\n            }\n            match outcome {\n                Ok(lines) => {\n                    if lines.is_none() {\n                        norbanner_shell::log::line(&format!("lyrics: no synced lyrics for {:?} by {}", song.title, song.artist));\n                    }\n                    self.cache.insert(song, lines);\n                }\n                Err(()) => norbanner_shell::log::line(&format!(\n                    "lyrics: lookup failed for {:?} by {}; will try again", song.title, song.artist\n                )),\n            }\n        }\n    }\n}\n\nfn run(inbox: &Receiver<Song>, results: &Mutex<Vec<Found>>, window: isize, message: u32, progresiva: bool) {\n    while let Ok(song) = inbox.recv() {\n        let publicar = |outcome: Result<Option<Vec<Line>>, ()>, finalizado| {\n            if let Ok(mut queue) = results.lock() {\n                queue.push((song.clone(), outcome.map(|lines| lines.map(Arc::new)), finalizado));\n            }\n            // SAFETY: Posts a notification by value to the shell\'s own window.\n            unsafe {\n                let _ = PostMessageW(Some(HWND(window as *mut _)), message, WPARAM(0), LPARAM(0));\n            }\n        };\n        let length = Some(Duration::from_secs(song.seconds));\n        let outcome = lookup_progressive(&song, length, |lines| {\n            if progresiva {\n                publicar(Ok(Some(lines.to_vec())), false);\n            }\n        });\n        publicar(outcome, true);\n    }\n}\n\nfn temporizada_por_palabra(lines: &[Line]) -> bool {\n    let cantadas = lines.iter().filter(|l| !l.text.trim().is_empty()).count();\n    cantadas > 0 && lines.iter().filter(|l| !l.words.is_empty()).count() * 2 >= cantadas\n}\n\nfn lookup_progressive(\n    song: &Song, length: Option<Duration>, provisional: impl FnOnce(&[Line]),\n) -> Result<Option<Vec<Line>>, ()> {\n    thread::scope(|scope| {\n        let precisa = scope.spawn(|| {\n            let mejor = better_lyrics(song, length);\n            if mejor.as_ref().is_ok_and(|r| r.as_ref().is_some_and(|l| temporizada_por_palabra(l))) {\n                return mejor;\n            }\n            let comunidad = unison(song, length);\n            if comunidad.as_ref().is_ok_and(|r| r.as_ref().is_some_and(|l| temporizada_por_palabra(l))) {\n                return comunidad;\n            }\n            match (mejor, comunidad) {\n                (Ok(Some(lines)), _) | (_, Ok(Some(lines))) => Ok(Some(lines)),\n                (Err(()), _) | (_, Err(())) => Err(()),\n                _ => Ok(None),\n            }\n        });\n        let basica = lrclib(song, length);\n        if let Ok(Some(lines)) = &basica {\n            provisional(lines);\n        }\n        match (basica, precisa.join().unwrap_or(Err(()))) {\n            (_, Ok(Some(lines))) if temporizada_por_palabra(&lines) => Ok(Some(lines)),\n            (Ok(Some(lines)), _) | (_, Ok(Some(lines))) => Ok(Some(lines)),\n            (Err(()), _) | (_, Err(())) => Err(()),\n            _ => Ok(None),\n        }\n    })\n}\n\n#[cfg(test)]\nfn lookup(song: &Song, length: Option<Duration>) -> Result<Option<Vec<Line>>, ()> {\n    lookup_progressive(song, length, |_| {})\n}\n\n'),
    ('apps/shell/src/lyrics.rs', "//! Synced lyrics for the playing song, looked up on a worker thread: on\n//! lrclib.net first, then, when it has no version that fits the song, on\n//! Unison (Better Lyrics' community lyrics, unison.betterlyrics.org) and on\n//! the Better Lyrics API (api.betterlyrics.org, by boidushya). Only the\n//! title, the artist, the album and the length are sent, and only while the\n//! user has the lyrics island on. Results (found or not) are kept for the\n//! session, so a song is looked up once.\n\n",
     '//! Lyric timing for the current recording. Line timing is available as an early fallback\n//! while an independent lookup checks for word cues. The nearby Apple Music queue can\n//! prepare the next recording on a separate worker without blocking the current one.\n\n'),
]
PARCHES_TIEMPOS_LETRA = [
    ('crates/norbanner-core/src/lyrics.rs', '/// repeated at each of them.\n#[must_use]\npub fn parse(lrc: &str) -> Vec<Line> {\n    let mut lines = Vec::new();\n    for raw in lrc.lines() {\n        let mut rest = raw.trim();\n',
     '/// repeated at each of them.\n#[must_use]\npub fn parse(lrc: &str) -> Vec<Line> {\n    parse_lrc(lrc, true)\n}\n\n/// Respeta las marcas de la fuente y deja por renglón lo que solo está marcado por renglón.\npub fn parse_cues(lrc: &str) -> Vec<Line> {\n    parse_lrc(lrc, false)\n}\n\nfn parse_lrc(lrc: &str, estimar: bool) -> Vec<Line> {\n    let mut lines = Vec::new();\n    for raw in lrc.lines() {\n        let mut rest = raw.trim();\n'),
    ('crates/norbanner-core/src/lyrics.rs', '        let (text, markers) = strip_word_tags(rest);\n        // Word tags are absolute times: they only fit a line sung once.\n        let words = if stamps.len() == 1 {\n            tagged_words(&text, &markers)\n        } else {\n            Vec::new()\n        };\n        for at in stamps {\n            lines.push(Line {\n                at,\n                text: text.clone(),\n',
     '        let (text, markers) = strip_word_tags(rest);\n        // Word tags are absolute times: they only fit a line sung once.\n        let words = if stamps.len() == 1 {\n            if estimar { tagged_words(&text, &markers) } else { segmentos_marcados(&text, &markers) }\n        } else {\n            Vec::new()\n        };\n        for at in stamps {\n            let at = if estimar { at } else { words.first().map_or(at, |word| word.at) };\n            lines.push(Line {\n                at,\n                text: text.clone(),\n'),
    ('crates/norbanner-core/src/lyrics.rs', '        }\n    }\n    lines.sort_by_key(|line| line.at);\n    estimate_words(&mut lines);\n    lines\n}\n\n/// The text without `<mm:ss.xx>` tags, and where each tag was (byte offset\n',
     '        }\n    }\n    lines.sort_by_key(|line| line.at);\n    if estimar {\n        estimate_words(&mut lines);\n    }\n    lines\n}\n\nfn segmentos_marcados(text: &str, marks: &[(usize, Duration)]) -> Vec<Word> {\n    let Some(&(start, _)) = marks.first() else { return Vec::new() };\n    if text.get(..start).is_none_or(|prefix| !prefix.trim().is_empty())\n        || marks.windows(2).any(|pair| pair[0].0 > pair[1].0 || pair[0].1 > pair[1].1)\n    {\n        return Vec::new();\n    }\n    marks.iter().enumerate().filter_map(|(i, &(start, at))| {\n        let end = marks.get(i + 1).map_or(text.len(), |next| next.0);\n        (!text.get(start..end)?.trim().is_empty()).then_some(Word { at, end })\n    }).collect()\n}\n\n/// The text without `<mm:ss.xx>` tags, and where each tag was (byte offset\n'),
    ('crates/norbanner-core/src/lyrics.rs', '/// gap.\n#[must_use]\npub fn parse_ttml(ttml: &str) -> Vec<Line> {\n    let body = ttml.find("<body").map_or(ttml, |i| &ttml[i..]);\n    let mut lrc = String::new();\n    let mut rest = body;\n',
     '/// gap.\n#[must_use]\npub fn parse_ttml(ttml: &str) -> Vec<Line> {\n    parse_ttml_impl(ttml, true)\n}\n\npub fn parse_ttml_cues(ttml: &str) -> Vec<Line> {\n    parse_ttml_impl(ttml, false)\n}\n\nfn parse_ttml_impl(ttml: &str, estimar: bool) -> Vec<Line> {\n    let body = ttml.find("<body").map_or(ttml, |i| &ttml[i..]);\n    let mut lrc = String::new();\n    let mut rest = body;\n'),
    ('crates/norbanner-core/src/lyrics.rs', '    if let Some(end) = previous_end {\n        lrc.push_str(&format!("[{}]\\n", stamp(end)));\n    }\n    parse(&lrc)\n}\n\n/// The words of a `<p>`, each timed span prefixed with an enhanced-LRC word\n',
     '    if let Some(end) = previous_end {\n        lrc.push_str(&format!("[{}]\\n", stamp(end)));\n    }\n    parse_lrc(&lrc, estimar)\n}\n\n/// The words of a `<p>`, each timed span prefixed with an enhanced-LRC word\n'),
    ('crates/norbanner-core/src/lyrics.rs', '        assert_eq!(pick(&[], None, ""), None);\n    }\n}\n',
     '        assert_eq!(pick(&[], None, ""), None);\n    }\n}\n\n\n#[cfg(test)]\nmod pruebas_cues_reales {\n    use super::*;\n\n    #[test]\n    fn lrclib_sin_marca_por_palabra_no_simula_karaoke() {\n        let original = "[00:05.00]Palabras que avanzan\\n[00:10.00]Siguiente";\n        assert!(parse_cues(original).iter().all(|l| l.words.is_empty()));\n        assert!(parse(original).iter().all(|l| !l.words.is_empty()));\n    }\n\n    #[test]\n    fn ttml_conserva_marcas_en_japones_sin_espacios() {\n        let original = "<body><p begin=\\"1s\\" end=\\"4s\\"><span begin=\\"1.2s\\">教</span><span begin=\\"2s\\">えて</span></p></body>";\n        let lineas = parse_ttml_cues(original);\n        assert_eq!(lineas[0].text, "教えて");\n        assert_eq!(lineas[0].at, Duration::from_millis(1200));\n        assert_eq!(lineas[0].words, vec![\n            Word { at: Duration::from_millis(1200), end: 3 },\n            Word { at: Duration::from_secs(2), end: 9 },\n        ]);\n    }\n}\n'),
    ('apps/shell/src/lyrics.rs', '            let Some(lines) = result\n                .get("syncedLyrics")\n                .and_then(serde_json::Value::as_str)\n                .map(lyrics::parse)\n                .filter(|lines| !lines.is_empty())\n            else {\n                continue;\n',
     '            let Some(lines) = result\n                .get("syncedLyrics")\n                .and_then(serde_json::Value::as_str)\n                .map(lyrics::parse_cues)\n                .filter(|lines| !lines.is_empty())\n            else {\n                continue;\n'),
    ('apps/shell/src/lyrics.rs', '            });\n            versions.push(lines);\n        }\n        let chosen = lyrics::pick(\n            &candidates,\n            length.map(|length| length.as_secs_f64()),\n            &song.album,\n        )?;\n        Some(versions.swap_remove(chosen))\n    });\n    match found {\n        Some(lines) => Ok(Some(lines)),\n        None if failed => Err(()),\n        None => Ok(None),\n    }\n}\n\n',
     '            });\n            versions.push(lines);\n        }\n        let chosen = grabacion_exacta(&candidates, length, &song.album)?;\n        Some(versions.swap_remove(chosen))\n    });\n    match found {\n        Some(lines) => Ok(Some(lines)),\n        None if failed => Err(()),\n        None => Ok(None),\n    }\n}\n\n/// Rechaza duraciones de otra edición antes de comparar marcas o álbumes.\nfn grabacion_exacta(candidatos: &[lyrics::Candidate], duracion: Option<Duration>, album: &str) -> Option<usize> {\n    let duracion = duracion?.as_secs_f64();\n    let album = album.trim().to_lowercase();\n    let validos: Vec<_> = candidatos.iter().enumerate().filter(|(_, c)| c.duration.is_some_and(|d|\n        d.is_finite() && (d - duracion).abs() <= 1.8)).collect();\n    let mismo_album = |c: &lyrics::Candidate| !album.is_empty() && c.album.trim().to_lowercase() == album;\n    let coincide_album = validos.iter().any(|(_, c)| mismo_album(c));\n    let elegibles: Vec<_> = validos.into_iter().filter(|(_, c)| !coincide_album || mismo_album(c)).collect();\n    let datos: Vec<_> = elegibles.iter().map(|(_, c)| (*c).clone()).collect();\n    lyrics::pick(&datos, Some(duracion), &album).map(|i| elegibles[i].0)\n}\n\n#[cfg(test)]\nmod pruebas_edicion_letra {\n    use super::*;\n    #[test]\n    fn descarta_otro_master_y_prefiere_album_si_tiene_la_duracion() {\n        let opciones = [(Some(230.0), "Disco"), (None, "Disco"), (Some(238.0), "Otro"),\n                        (Some(239.0), "Disco")].map(|(duration, album)| lyrics::Candidate {\n            duration, album: album.into(), first: Duration::from_secs(7),\n        });\n        assert_eq!(grabacion_exacta(&opciones, Some(Duration::from_secs(238)), "Disco"), Some(3));\n        assert_eq!(grabacion_exacta(&opciones[..2], Some(Duration::from_secs(238)), "Disco"), None);\n    }\n}\n\n'),
    ('apps/shell/src/lyrics.rs', '        };\n        let text = field(&data, "lyrics");\n        let lines = match field(&data, "format") {\n            "ttml" => lyrics::parse_ttml(text),\n            "lrc" => lyrics::parse(text),\n            _ => continue,\n        };\n        if lines.is_empty() {\n',
     '        };\n        let text = field(&data, "lyrics");\n        let lines = match field(&data, "format") {\n            "ttml" => lyrics::parse_ttml_cues(text),\n            "lrc" => lyrics::parse_cues(text),\n            _ => continue,\n        };\n        if lines.is_empty() {\n'),
    ('apps/shell/src/lyrics.rs', '        versions.push(lines);\n    }\n    Ok(\n        lyrics::pick(&candidates, length.map(|l| l.as_secs_f64()), &song.album)\n            .map(|chosen| versions.swap_remove(chosen)),\n    )\n}\n',
     '        versions.push(lines);\n    }\n    Ok(\n        grabacion_exacta(&candidates, length, &song.album)\n            .map(|chosen| versions.swap_remove(chosen)),\n    )\n}\n'),
    ('apps/shell/src/lyrics.rs', '    };\n    Ok(serde_json::from_slice::<serde_json::Value>(&body)\n        .ok()\n        .map(|value| lyrics::parse_ttml(field(&value, "ttml")))\n        .filter(|lines| !lines.is_empty()))\n}\n\n/// Percent-encodes a query value.\n',
     '    };\n    Ok(serde_json::from_slice::<serde_json::Value>(&body)\n        .ok()\n        .map(|value| lyrics::parse_ttml_cues(field(&value, "ttml")))\n        .filter(|lines| !lines.is_empty())\n        .filter(|lines| validas_para_duracion(lines, length)))\n}\n\nfn validas_para_duracion(lines: &[Line], length: Option<Duration>) -> bool {\n    length.is_none_or(|length| lines.iter().rev().find(|l| !l.text.is_empty()).is_some_and(|ultima| {\n        let fin = ultima.words.last().map_or(ultima.at, |w| w.at);\n        fin <= length + Duration::from_millis(1800)\n            && length.saturating_sub(fin) <= Duration::from_secs(45).max(length / 3)\n    }))\n}\n\n/// Percent-encodes a query value.\n'),
    ('apps/shell/src/app.rs', '        };\n        let clave = crate::modules::luna_widgets::clave_ajuste_letra(&song);\n        let offset_ms = self.lyrics_offsets.get(&clave).copied().unwrap_or(0);\n        let position = track.and_then(|track| crate::modules::luna_widgets::posicion_reproduccion(track, now)).map(|at| {\n            if offset_ms >= 0 {\n                at + Duration::from_millis(offset_ms.unsigned_abs().into())\n            } else {\n                at.saturating_sub(Duration::from_millis(offset_ms.unsigned_abs().into()))\n            }\n        });\n        let current =\n            position.and_then(|position| norbanner_core::lyrics::index_at(&lines, position));\n        // Whole-line animations need no word steps (and no wake-ups for them).\n',
     '        };\n        let clave = crate::modules::luna_widgets::clave_ajuste_letra(&song);\n        let offset_ms = self.lyrics_offsets.get(&clave).copied().unwrap_or(0);\n        let position = track.and_then(|track| crate::modules::luna_widgets::posicion_de_letra(track, now, offset_ms));\n        let current =\n            position.and_then(|position| norbanner_core::lyrics::index_at(&lines, position));\n        // Whole-line animations need no word steps (and no wake-ups for them).\n'),
]
PARCHES = PARCHES + PARCHES_MUSICA + PARCHES_ESTUDIO_MUSICA + PARCHES_TIEMPOS_LETRA
# 2026-12-19: al cambiar de canción, playing baja un momento y se cortaban ondas y LED.
PARCHES_ESPECTRO = [
    (APP_RS, "    spectrum: Option<norbanner_shell::spectrum::Spectrum>,\n",
     "    spectrum: Option<norbanner_shell::spectrum::Spectrum>,\n"
     "    /// Sigue analizando un momento al cambiar de canción, para no cortar ondas y LED.\n"
     "    spectrum_hasta: Option<Instant>,\n"),
    (APP_RS, "            spectrum: None,\n",
     "            spectrum: None,\n            spectrum_hasta: None,\n"),
    (APP_RS, "        let wanted = playing && shown;\n",
     "        if playing {\n"
     "            self.spectrum_hasta = Some(Instant::now() + std::time::Duration::from_secs(4));\n"
     "        }\n"
     "        let gracia = self.spectrum_hasta.is_some_and(|hasta| Instant::now() < hasta);\n"
     "        let wanted = shown && (playing || gracia);\n"),
]
PARCHES = PARCHES + PARCHES_ESPECTRO

# Luna System (2026-12-15): el panel de Ajustes con la página "Luna", sin el logo de Norbanner y con otro nombre.
# "quita el logo de norbanner del panel de control y su nombre ahora va a ser luna system". Su licencia (MIT) pide
# conservar el aviso: "Acerca de" dice que está basado en Norbanner.
NOMBRE = "Moon"
PANEL_FUENTES = Path(__file__).resolve().parent.parent / "norbanner_panel"
NUEVOS = {"apps/settings/src/LunaPage.tsx": "LunaPage.tsx", "apps/settings/src-tauri/src/luna.rs": "luna.rs",
          "apps/settings/src/assets/moon.png": "moon.png", "apps/settings/src-tauri/icons/icon.ico": "moon.ico"}
APP = "apps/settings/src/App.tsx"
TAURI = "apps/settings/src-tauri/tauri.conf.json"
PARCHES_PANEL = [
    (APP, 'import { DesktopThemes } from "./DesktopThemes";',
     'import { DesktopThemes } from "./DesktopThemes";\nimport { LunaPage } from "./LunaPage";'),
    (APP, 'export type Section = "style" | "bar" | "panels" | "look" | "performance" | "general" | "about";',
     'export type Section = "style" | "bar" | "panels" | "look" | "performance" | "general" | "about" | "luna";'),
    (APP, 'const SECTIONS: readonly Section[] = ["style", "bar", "panels", "look", "performance", "general", "about"];',
     'const SECTIONS: readonly Section[] = ["luna", "style", "bar", "panels", "look", "performance", "general", "about"];'),
    (APP, 'about: <><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5" /><circle cx="12" cy="8" r=".8" /></>,',
     'about: <><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5" /><circle cx="12" cy="8" r=".8" /></>,\n'
     '    luna: <><path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10Z" /></>,'),
    (APP, "general: t.navGeneral, about: t.navAbout,", 'general: t.navGeneral, about: t.navAbout, luna: "Luna",'),
    (APP, '    about: <>\n      <Card id="about">', '    luna: <LunaPage />,\n    about: <>\n      <Card id="about">'),
    (APP, '<img className="about-logo brand-logo" src={norbannerLogo} alt="" />', ""),
    (APP, '<h2 className="about-title">Norbanner</h2>', f'<h2 className="about-title">{NOMBRE}</h2>'),
    (APP, '<p className="about-body">{t.aboutBody}</p>',
     '<p className="about-body">Tu escritorio y tu PC, configurados por Luna. Basado en Norbanner (licencia MIT).</p>'
     '<p className="about-body" style={{ color: "#6a2cf5", fontWeight: 600 }}>En desarrollo — no es una versión '
     'estable ni beta. Si la usas, es solo para probarla.</p>'),
    (APP, '<img className="nav-logo brand-logo" src={norbannerLogo} alt="" />', ""),
    (APP, '<span className="nav-title">{t.title}</span>', f'<span className="nav-title">{NOMBRE}</span>'),
    (APP, '<span>Norbanner{version ? ` v${version}` : ""}</span>', f'<span>{NOMBRE}{{version ? ` v${{version}}` : ""}}</span>'),
    (APP, '<span className="header-eyebrow" data-tauri-drag-region>{t.title}</span>',
     f'<span className="header-eyebrow" data-tauri-drag-region>{NOMBRE}</span>'),
    # Su actualizador instalaba el Norbanner original encima de Moon: desde el 2026-12-22 no está en el código de Moon
    # (ni el aviso, ni el botón, ni la descarga). Ver actualizador_del_autor().
    ("apps/settings/src-tauri/src/main.rs", "mod wallpapers;", "mod wallpapers;\nmod luna;"),
    # 0.1.94: la lista de comandos ya no termina en list_fonts sino en install_google_font.
    ("apps/settings/src-tauri/src/main.rs", "fonts::install_google_font\n        ])",
     # luna_luces: tarjeta Luces (2026-12-16, "agrega la configuracion de luces en el panel de luna").
     "fonts::install_google_font,\n            luna::luna_plan,\n            luna::luna_aplicar,\n            luna::luna_estado,\n"
     # luna_ventiladores: tarjeta Ventiladores (2026-12-16, "agrega los ventiladores al panel de luna").
     "            luna::luna_luces,\n            luna::luna_ventiladores\n        ])"),
    (TAURI, '"title": "Norbanner",', f'"title": "{NOMBRE}",'),
]
PARCHES_MOON = [
    (APP, 'import norbannerLogo from "./assets/norbanner-logo.png";', 'import moonLogo from "./assets/moon.png";'),
    (APP, 'src={config.bar.logo ? customLogo ?? norbannerLogo : norbannerLogo}',
     'src={config.bar.logo ? customLogo ?? moonLogo : moonLogo}'),
    (APP, '<div className="about">', '<div className="about">\n          <img className="about-logo" src={moonLogo} alt="" />'),
    (APP, '<div className="nav-header" data-tauri-drag-region>',
     '<div className="nav-header" data-tauri-drag-region>\n          <img className="nav-logo" src={moonLogo} alt="" />'),
    (TAURI, '"productName": "Norbanner",', f'"productName": "{NOMBRE}",'),
    ("apps/settings/index.html", "<title>Norbanner</title>",
     f'<title>{NOMBRE}</title>\n    <link rel="icon" type="image/png" href="/src/assets/moon.png" />'),
    ("apps/shell/build.rs", 'resources.set("ProductName", "Norbanner");', f'resources.set("ProductName", "{NOMBRE}");'),
    ("apps/shell/build.rs", 'resources.set("FileDescription", "Norbanner shell");',
     f'resources.set("FileDescription", "{NOMBRE}");'),
]
NUEVOS_SHELL.update({"assets/brand/norbanner-1024.png": "moon.png", "assets/brand/norbanner.ico": "moon.ico"})
# 2026-12-20, usuario: "hay que cambiar el logo y nombre de [la barra: dragón + 'Norbanner'] ... el logo es [el cubo
# de luna] y el nombre es Moon". El texto de la barra cuando no hay ventana activa y el aviso de versión.
PARCHES_MOON += [
    ("apps/shell/src/modules/bar.rs", 'const DESKTOP_LABEL: &str = "Norbanner";', f'const DESKTOP_LABEL: &str = "{NOMBRE}";'),
    ("apps/shell/src/modules/update.rs", '&format!("Norbanner {version}"),', f'&format!("{NOMBRE} {{version}}"),'),
]

STYLES = "apps/settings/src/styles.css"
# Moon es una IA (2026-12-20, usuario: "el panel debe ser solo un chat, estadísticas del equipo, etc." y "agrega el
# registro de agentes para usar un solo chat"): las secciones son Chat, Equipo y Acerca de (MoonPages.tsx). Los
# ajustes de antes siguen en el código pero fuera del menú: esos cambios se le piden a Luna en el chat.
NUEVOS["apps/settings/src/MoonPages.tsx"] = "MoonPages.tsx"
NUEVOS["apps/settings/src/Botones.tsx"] = "Botones.tsx"  # 2026-12-22: pedidos a Luna de un toque
# Construir (2026-12-21): "que los cambios de diseño sean interactivos, como construir una casa de los Sims".
NUEVOS.update({f"apps/settings/src/{n}": n for n in ("Obra.tsx", "construirCuentas.ts", "ConstruirUsos.ts", "ConstruirPiezas.tsx", "ConstruirAjustes.tsx",
                                                       "ConstruirControles.tsx", "ConstruirFotos.tsx", "ConstruirCambiador.tsx", "ConstruirBoton.tsx", "LucesMoon.tsx", "MusicaMoon.tsx", "construir.css")})
NUEVOS["apps/settings/src-tauri/src/construir.rs"] = "construir.rs"
NUEVOS_SHELL["apps/shell/src/app/estudio.rs"] = "estudio.rs"  # 2026-12-22: las vistas previas reales de Construir
NUEVOS["apps/settings/tests/construir.test.mjs"] = "construir.test.mjs"
_ICONO_CHAT = '    chat: <><path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 3.5V16.5H5A1.5 1.5 0 0 1 3.5 15V7A1.5 1.5 0 0 1 5 5.5Z" /><path d="M8 10h8M8 13h5" /></>,'
_ICONO_EQUIPO = '    equipo: <><rect x="3.5" y="4.5" width="17" height="11" rx="1.5" /><path d="M9 19.5h6M12 15.5v4" /><path d="m7 12 2.5-3 2.5 2 3-4 2 2" /></>,'


def _moon_ia(nuevo):
    """El nuevo texto de un parche del panel con Chat y Equipo (o el mismo si no cambia)."""
    return (nuevo
            .replace('"about" | "luna";', '"about" | "luna" | "chat" | "equipo";')
            .replace('["luna", "style", "bar", "panels", "look", "performance", "general", "about"]',
                     '["chat", "equipo", "about"]')
            .replace('    luna: <><path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10Z" /></>,',
                     '    luna: <><path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10Z" /></>,\n'
                     + _ICONO_CHAT + "\n" + _ICONO_EQUIPO)
            .replace('luna: "Luna",', 'luna: "Luna", chat: "Chat", equipo: "Equipo",')
            .replace('    luna: <LunaPage />,\n', '    luna: <LunaPage />,\n    chat: <ChatPage />,\n    equipo: <EquipoPage />,\n')
            .replace('import { LunaPage } from "./LunaPage";',
                     'import { LunaPage } from "./LunaPage";\nimport { ChatPage, EquipoPage } from "./MoonPages";'))


# Las copias ya parchadas tienen el texto de antes: estas "mejoras" lo suben (si no está, se saltan).
SUBIR_MOON_IA = [(a, nuevo, _moon_ia(nuevo)) for a, _, nuevo in PARCHES_PANEL if _moon_ia(nuevo) != nuevo]
PARCHES_PANEL = [(a, ancla, _moon_ia(nuevo)) for a, ancla, nuevo in PARCHES_PANEL]
PARCHES_MOON_IA = [
    (APP, 'useState<Section>("style")', 'useState<Section>("chat")'),
    (APP, '<span className="nav-subtitle">{t.subtitle}</span>', '<span className="nav-subtitle">Tu IA local</span>'),
    # Sin ajustes a la vista, el buscador de ajustes sobra.
    (STYLES, ".sr-only {\n", "/* Moon: sin buscador de ajustes (Luna, 2026-12-20) */\n.app .header-search { display: none; }\n\n"
                             ".sr-only {\n"),
    # Sin el buscador, los botones de la ventana se iban junto al título: a la derecha.
    (STYLES, "* { box-sizing: border-box; }\n",
     "* { box-sizing: border-box; }\n.app .window-buttons { margin-left: auto; }\n"),
    ("apps/settings/src-tauri/src/main.rs", "            fonts::list_fonts,\n",
     "            fonts::list_fonts,\n            luna::luna_chat,\n            luna::luna_chat_para,\n"
     "            luna::luna_chat_leer,\n            luna::luna_chat_registros,\n            luna::luna_sistema,\n"),
]
# Estilo de póster (2026-12-20, usuario: "cambia el diseño del panel de luna por un estilo así" con tres pósters,
# "usa el color crema en un 60 %, el negro en un 30 % y morado en un 10 %" y "quita a Tlalli"). La app ya no toma los
# colores del fondo: paleta fija crema/negro/morado (clara), y moon-poster.css, cargada después de styles.css, cambia
# el resto (menú numerado, titulares condensados, chat como cielo negro).
POSTER = {
    "primary": "#6a2cf5", "onPrimary": "#ffffff", "primaryContainer": "#e4d8ff", "onPrimaryContainer": "#24104f",
    "secondary": "#16131c", "secondaryContainer": "#e2dacc", "onSecondaryContainer": "#16131c",
    "tertiary": "#9b6bff", "tertiaryContainer": "#efe4ff", "error": "#d61f45",
    "surface": "#efe9df", "surfaceContainerLow": "#f4efe7", "surfaceContainer": "#e9e2d6",
    "surfaceContainerHigh": "#e2dacc", "surfaceContainerHighest": "#d8cfbf",
    "onSurface": "#16131c", "onSurfaceVariant": "#4d4757", "outline": "#7a7385", "outlineVariant": "#c9bfb0",
}
_POSTER_TS = ", ".join(f'"--m3-{re.sub("[A-Z]", lambda m: "-" + m.group(0).lower(), k)}": "{v}"'
                       for k, v in POSTER.items())
NUEVOS["apps/settings/src/moon-poster.css"] = "moon-poster.css"
PARCHES_POSTER = [
    (APP, "function paletteStyle(palette: Palette | null): CSSProperties {\n  if (!palette) return {};",
     "// Moon: estilo de póster, crema 60 %, negro 30 %, morado 10 % (Luna, 2026-12-20).\n"
     f"const POSTER_STYLE = {{ {_POSTER_TS} }} as CSSProperties;\n"
     "const LUNA_POSTER = true;\n\n"
     "function paletteStyle(palette: Palette | null): CSSProperties {\n  if (LUNA_POSTER || !palette) return POSTER_STYLE;"),
    (APP, "function isLightPalette(palette: Palette | null): boolean {\n",
     "function isLightPalette(palette: Palette | null): boolean {\n  if (LUNA_POSTER) return true;  // el papel crema es claro\n"),
    ("apps/settings/src/main.tsx", 'import "./styles.css";\n', 'import "./styles.css";\nimport "./moon-poster.css";\n'),
]
TODOS = PARCHES + SUBIR_MOON_IA + PARCHES_PANEL + PARCHES_MOON + PARCHES_POSTER + PARCHES_MOON_IA

# Las copias ya instaladas llevan el nombre intermedio. Se puede parchar desde cualquiera de las dos marcas.
MIGRACIONES_MOON = {
    (APP, '<h2 className="about-title">Norbanner</h2>'): '<h2 className="about-title">Luna System</h2>',
    (APP, '<span className="nav-title">{t.title}</span>'): '<span className="nav-title">Luna System</span>',
    (APP, '<span>Norbanner{version ? ` v${version}` : ""}</span>'):
        '<span>Luna System{version ? ` v${version}` : ""}</span>',
    (APP, '<span className="header-eyebrow" data-tauri-drag-region>{t.title}</span>'):
        '<span className="header-eyebrow" data-tauri-drag-region>Luna System</span>',
    (TAURI, '"title": "Norbanner",'): '"title": "Luna System",',
}


def carpeta(version):
    return FUENTES / f"Norbanner-{version}"


def instalada():
    return norbanner._version(norbanner.EXE) if norbanner.EXE.is_file() else ""


def ultima():
    """La versión estable más nueva publicada ('0.1.90')."""
    rels = [r for r in norbanner._api(f"/repos/{norbanner.REPO}/releases?per_page=20") if not r.get("prerelease")]
    return max((r["tag_name"].lstrip("v") for r in rels), key=norbanner._v)


def validar(args):
    v = args.get("version", "ultima")
    if set(args) - {"version"}:
        return "Solo acepta 'version' (\"0.1.90\", \"ultima\", \"actual\" o \"github\")."
    if v == "github":  # ya viene compilado: no hace falta Rust
        return None
    if v not in ("ultima", "actual") and not (isinstance(v, str) and VERSION.fullmatch(v)):
        return "'version' debe ser como \"0.1.90\", \"ultima\" o \"actual\"."
    if not CARGO.is_file():
        return f"No encontré Rust (cargo) en {CARGO}: hace falta para compilar el parche."
    return None


def _leer(ruta):
    # newline="" conserva los saltos de línea del archivo (CRLF o LF) para que las anclas de varias líneas coincidan
    with open(ruta, encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


# Anclas que son el texto de un parche VIEJO (para mejorarlo en el código ya parchado): si no están, se saltan.
MEJORAS = {*(ancla for _, ancla, _ in ESC_CAJON_MIGRACIONES), ESC_TITULO_VIEJO, ESC_PANEL_VIEJO, DESK_SOLTAR_VIEJO, DESK_RUEDA_VIEJO, "                crate::modules::luna_widgets::liquido(&mut w_ui, widget, inner);\n",
           "            Action::LunaEscritorio(n) => desktops::go_to(n),\n"}


MEJORAS.update(ancla for archivo, ancla, nuevo in PARCHES_MUSICA + PARCHES_ESTUDIO_MUSICA
               if archivo == APP_RS and ("*offset = (*offset + step * 250)" in nuevo
                                         or "let position = track.and_then" in nuevo))
MEJORAS.add("*offset = (*offset + step * 250).clamp(-10_000, 10_000);")
MEJORAS.update(ancla for _, ancla, _ in SUBIR_MOON_IA)  # el panel de antes de Chat/Equipo: solo en copias ya parchadas

def parchar(raiz, parches=None):
    """Pone los parches en el código de `raiz` (los ya puestos se saltan) y copia los archivos nuevos de Luna
    System. Si alguna ancla no está exactamente una vez, no cambia NADA."""
    raiz = Path(raiz)
    parches = TODOS if parches is None else parches
    textos = {}
    # En orden y sobre el texto ya parchado: un parche puede anclarse en lo que puso otro (la bandeja en el tablero).
    # Nada se escribe hasta que todos entran.
    for archivo, ancla, nuevo in parches:
        t = textos.setdefault(archivo, _leer(raiz / archivo))
        if nuevo and nuevo in t:
            continue
        if not nuevo and ancla not in t:  # un parche que borra algo: ya está puesto
            continue
        if ancla in MEJORAS and ancla not in t:  # mejora de un parche viejo: en código nuevo no hay nada que mejorar
            continue
        anterior = MIGRACIONES_MOON.get((archivo, ancla))
        if ancla not in t and anterior and anterior in t:
            ancla = anterior
        if t.count(ancla) != 1:
            raise RuntimeError(f"El autor de Norbanner cambió {archivo} justo donde va el parche ('{ancla[:70]}' "
                               f"aparece {t.count(ancla)} veces). No toqué nada: pídele a Claude que lo revise.")
        textos[archivo] = t.replace(ancla, nuevo)
    for archivo, t in textos.items():
        (raiz / archivo).write_text(t, encoding="utf-8", newline="\n")
    if any(a.startswith("apps/shell") for a, _, _ in parches):
        for destino, origen in NUEVOS_SHELL.items():
            (raiz / destino).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PANEL_FUENTES / origen, raiz / destino)
    if parches is TODOS or any(a.startswith("apps/settings") for a, _, _ in parches):
        for destino, origen in NUEVOS.items():
            (raiz / destino).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PANEL_FUENTES / origen, raiz / destino)


def parchado(raiz, parches=None):
    parches = TODOS if parches is None else parches
    t = {a: _leer(Path(raiz) / a) for a, _, _ in parches}
    return all((nuevo in t[a]) if nuevo else (ancla not in t[a]) for a, ancla, nuevo in parches)


def version_codigo(raiz):
    """La versión que dice el Cargo.toml de una copia del código ("" si no hay)."""
    try:
        m = re.search(r'(?m)^version\s*=\s*"([\d.]+)"', (Path(raiz) / "Cargo.toml").read_text(encoding="utf-8"))
    except OSError:
        return ""
    return m[1] if m else ""


# Lo que no es código de Moon o es del proyecto del autor (sus agentes, su firma, sus páginas).
NO_EXPORTAR = {"target", "node_modules", "dist", ".git", ".github", ".agents", ".claude", ".signpath", "skills-lock.json",
               "README.md", "README.es.md", "README.fr.md"}
LEEME_MOON = """# Moon

El escritorio de Luna: barra, escritorios, widgets y panel de chat para Windows. Este es su código completo (Rust, Tauri y
React), ya modificado; Luna lo compila desde aquí.

Moon es una versión modificada y reescrita de [Norbanner](https://github.com/NobodyNot543/Norbanner) {version}, de sus
colaboradores, que a su vez parte de Muelle. Se distribuye con la misma licencia MIT: el aviso original está en `LICENSE`.
Solo el nombre de los programas (`norbanner.exe`) y de la carpeta de ajustes sigue igual, para no borrar la configuración de
quien ya lo usa.
"""


def exportar_moon(destino, raiz=None):
    """El código de Moon como está HOY en esta PC, limpio, para el repositorio de Luna. Reemplaza lo que había."""
    from .. import codigo_moon
    raiz, destino = Path(raiz or codigo_moon._raiz()), Path(destino)
    if destino.exists() and any(destino.iterdir()) and not (destino / "apps" / "shell").is_dir():
        raise RuntimeError(f"{destino} no parece una copia de Moon: no la reemplazo.")
    temporal = destino.with_name(destino.name + ".copiando")
    shutil.rmtree(temporal, ignore_errors=True)
    shutil.copytree(raiz, temporal, ignore=lambda _, nombres: [n for n in nombres if n in NO_EXPORTAR])
    (temporal / "README.md").write_text(LEEME_MOON.format(version=version_codigo(raiz)), encoding="utf-8", newline="\n")
    if destino.exists():
        shutil.rmtree(destino)
    temporal.rename(destino)
    return destino


def bajar_codigo(version):
    """El código de Moon de esa versión: el de esta PC o el que trae el repositorio de Luna. Nunca baja Norbanner."""
    destino = carpeta(version)
    if destino.is_dir():
        return destino
    if version_codigo(rutas.MOON) == version:  # Moon viene en el repositorio de Luna: no se baja Norbanner
        temporal = destino.with_name(destino.name + ".copiando")
        shutil.rmtree(temporal, ignore_errors=True)
        shutil.copytree(rutas.MOON, temporal)
        temporal.rename(destino)
        return destino
    raise RuntimeError(f"No tengo el código de Moon {version}: Norbanner no se instala, su actualización se escribe en Moon "
                       "(pide «actualiza Moon»).")


def norbanner_descargar(url, destino):
    from .sistema import descargar
    return descargar(url, destino)


PROGRAMA = {"moon": "norbanner.exe", "moon-settings": "norbanner-settings.exe"}  # el archivo se sigue llamando igual en cada PC


def _cargo_release(raiz, paquete):
    target = Path(raiz).resolve() / "target"
    # Los .exe van a un repositorio público: sin esto llevan dentro rutas con el nombre de usuario de quien compila.
    quita = [f"--remap-path-prefix={Path.home()}=~", f"--remap-path-prefix={Path(raiz)}=moon"]
    entorno = {**os.environ, "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(quita)}
    resultado = subprocess.run([str(CARGO), "build", "--release", "-p", paquete, "--target-dir", str(target)],
                               cwd=raiz, env=entorno, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=3600)
    return resultado, target / "release" / PROGRAMA[paquete]


def compilar(raiz, version):
    """Paso 3. Tarda varios minutos la primera vez."""
    print(f"  [norbanner] compilando {version} con el parche (tarda unos minutos)...", flush=True)
    r, exe = _cargo_release(raiz, "moon")
    if r.returncode != 0 or not exe.is_file():
        error = "\n".join(l for l in r.stderr.splitlines() if l.startswith("error") or "-->" in l)[:1500]
        raise RuntimeError(f"No compiló la versión {version} con el parche. Nada se cambió.\n{error}")
    if norbanner._version(exe) != version:
        raise RuntimeError(f"El exe compilado dice {norbanner._version(exe)}, no {version}. Nada se cambió.")
    return exe


def _npx():
    return shutil.which("npx.cmd") or shutil.which("npx")


def version_pnpm(raiz):
    """La versión de pnpm que usa el CI de Norbanner (2026-12-15: es la 11; con la 9 su pnpm-workspace.yaml falla)."""
    ci = Path(raiz) / ".github" / "workflows" / "ci.yml"
    try:
        texto = ci.read_text(encoding="utf-8")
    except OSError:
        return "11"
    m = re.search(r"pnpm/action-setup@\S+\s+with:\s+version:\s*['\"]?(\d+)", texto)
    return m.group(1) if m else "11"


DEL_AUTOR = re.compile(r"tauri[-_]plugin[-_]updater|releases/latest/download|download_and_install|\"updater\"\s*:|"
                       r"AUTHOR_UPDATES: bool = true")


def actualizador_del_autor(raiz):
    """[(archivo, renglón, texto)] donde el código volvería a bajar e instalar el Norbanner original encima de Moon."""
    salida = []
    for base in ("apps/settings/src", "apps/settings/src-tauri", "apps/shell"):
        for f in sorted((Path(raiz) / base).rglob("*")):
            partes = f.relative_to(raiz).parts
            if f.suffix not in (".rs", ".ts", ".tsx", ".toml", ".json") or {"target", "gen", "node_modules"} & set(partes):
                continue
            for i, x in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if DEL_AUTOR.search(x):
                    salida.append(("/".join(partes), i, x.strip()[:160]))
    return salida


def compilar_panel(raiz, version):
    """El panel Luna System: su página web (pnpm build: TypeScript + Vite) y luego el programa (cargo)."""
    if malo := actualizador_del_autor(raiz):
        raise RuntimeError("El código trae el actualizador del autor, que instalaría Norbanner encima de Moon: "
                           + "; ".join(f"{a}:{i}" for a, i, _ in malo[:5]) + ". Nada se cambió.")
    print(f"  [norbanner] compilando el panel {NOMBRE} {version} (tarda unos minutos)...", flush=True)
    web = Path(raiz) / "apps" / "settings"
    npx = _npx()
    if not npx:
        raise RuntimeError("No encontré Node.js (npx) para compilar el panel. Nada se cambió.")
    pnpm = f"pnpm@{version_pnpm(raiz)}"
    for paso in (["--yes", pnpm, "install", "--frozen-lockfile"], ["--yes", pnpm, "build"]):
        r = subprocess.run([npx, *paso], cwd=web, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=1800)
        if r.returncode != 0:
            fin = "\n".join((r.stdout + r.stderr).strip().splitlines()[-12:])
            raise RuntimeError(f"No compiló la página del panel ({' '.join(paso[2:])}). Nada se cambió.\n{fin}")
    r, exe = _cargo_release(raiz, "moon-settings")
    if r.returncode != 0 or not exe.is_file():
        error = "\n".join(l for l in r.stderr.splitlines() if l.startswith("error") or "-->" in l)[:1200]
        raise RuntimeError(f"No compiló el panel {NOMBRE}. Nada se cambió.\n{error}")
    return exe


INICIO = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
DESINSTALAR = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Norbanner"


def marca_windows(inicio=None, cache_iconos=None):
    """Windows también dice Moon (2026-12-20: en el buscador y en las apps seguía "Norbanner" con el dragón). El
    instalador oficial crea Norbanner.lnk y la entrada de Programas: se llaman Moon y se borran los íconos guardados
    (Moon y Windows los vuelven a sacar del exe, que ya trae la luna). Se repite sin daño."""
    inicio = Path(inicio or INICIO)
    viejo, nuevo = inicio / "Norbanner.lnk", inicio / f"{NOMBRE}.lnk"
    hecho = []
    # El ícono va en un archivo aparte (moon.ico junto al exe): Windows guarda el ícono de cada exe por su ruta y con
    # el exe de siempre seguía mostrando el dragón (2026-12-20). Un archivo que nunca vio lo lee de nuevo.
    icono = norbanner.PANEL.with_name("moon.ico")
    if norbanner.PANEL.parent.is_dir():
        shutil.copy2(PANEL_FUENTES / "moon.ico", icono)
    # Se rehace siempre: es barato y así nunca queda con otro ícono o con un destino viejo.
    q = lambda p: str(p).replace("'", "''")  # noqa: E731
    if True:
        ps = (f"$l=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(nuevo)}');"
              f"$l.TargetPath='{q(norbanner.PANEL)}';$l.IconLocation='{q(icono)},0';$l.Description='{NOMBRE}';"
              f"$l.WorkingDirectory='{q(norbanner.PANEL.parent)}';$l.Save()")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
        if r.returncode != 0 or not nuevo.is_file():
            raise RuntimeError(f"No pude crear el acceso de {NOMBRE} en Inicio: {r.stderr.strip()[:200]}")
        viejo.unlink(missing_ok=True)
        hecho.append(f"acceso de Inicio = {NOMBRE}, con la luna")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DESINSTALAR, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            if winreg.QueryValueEx(k, "DisplayName")[0] != NOMBRE:
                winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, NOMBRE)
                hecho.append(f"Programas = {NOMBRE}")
            if icono.is_file():
                winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(icono))
    except OSError:
        pass  # sin la entrada del instalador oficial no hay nada que renombrar
    cache = Path(cache_iconos or norbanner.RUTA.parent / "icons")
    borrados = 0
    for f in cache.glob("*.bin") if cache.is_dir() else ():
        try:
            f.unlink()
            borrados += 1
        except OSError:
            pass
    if borrados:
        hecho.append(f"{borrados} íconos guardados borrados")
    subprocess.run(["ie4uinit.exe", "-show"], capture_output=True, timeout=60,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return ", ".join(hecho) or "ya decía Moon"


def escribir_donde_luna():
    """luna.json: dónde está Luna, para que la página Luna del panel la encuentre (luna.rs)."""
    import sys
    raiz = Path(__file__).resolve().parents[2]
    python = raiz / ".venv" / "Scripts" / "python.exe"
    destino = Path(os.environ.get("LOCALAPPDATA", "")) / "Norbanner" / "luna.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"python": str(python if python.is_file() else Path(sys.executable)),
                                   "raiz": str(raiz)}, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
QUITAR_MOON = r"""# Quita Moon (lo instaló Luna). Tus ajustes se quedan en %APPDATA%\Norbanner.
$d = Join-Path $env:LOCALAPPDATA 'Programs\Norbanner'
Set-Location $env:TEMP
$exe = Join-Path $d 'norbanner.exe'
if (Test-Path -LiteralPath $exe) {
    Start-Process $exe '--restore' -Wait
    Start-Process $exe '--autostart off' -Wait
}
Get-Process norbanner, norbanner-settings -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
Remove-Item -LiteralPath (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Moon.lnk') -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Norbanner' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath 'HKCU:\Software\Norbanner' -Recurse -Force -ErrorAction SilentlyContinue
foreach ($n in 'norbanner.exe', 'norbanner-settings.exe', 'moon.ico', 'uninstall.exe', 'quitar-moon.ps1') {
    Remove-Item -LiteralPath (Join-Path $d $n) -Force -ErrorAction SilentlyContinue
}
if ((Test-Path -LiteralPath $d) -and -not (Get-ChildItem -LiteralPath $d -Force)) { Remove-Item -LiteralPath $d -Force }
"""


def hay_webview2():
    import winreg
    for raiz, base in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\"),
                       (winreg.HKEY_CURRENT_USER, "SOFTWARE\\")):
        try:
            with winreg.OpenKey(raiz, base + WEBVIEW2) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def poner_webview2(avance=None):
    """El panel de Moon lo necesita. Lo ponía el instalador de Norbanner; ahora lo pone Luna, del sitio de Microsoft."""
    if hay_webview2():
        return
    from .. import apps_luna
    f = apps_luna.bajar("https://go.microsoft.com/fwlink/p/?LinkId=2124703",
                        carpeta_temporal() / "MicrosoftEdgeWebview2Setup.exe", avance, "Descargando WebView2")
    apps_luna.firma(f, "Microsoft")
    apps_luna._correr([f, "/silent", "/install"])
    if not hay_webview2():
        raise RuntimeError("WebView2 de Microsoft no quedó instalado; el panel de Moon lo necesita.")


def registrar_moon(version, autoarranque=False):
    """Lo que hacía el instalador de Norbanner: la entrada de Programas (con cómo quitarlo) y el arranque con Windows."""
    import winreg
    carpeta_ = norbanner.EXE.parent
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, DESINSTALAR) as k:
        textos = {"DisplayName": NOMBRE, "DisplayVersion": version, "InstallLocation": f'"{carpeta_}"',
                  "MainBinaryName": norbanner.PANEL.name}
        if not (carpeta_ / "uninstall.exe").is_file():  # si venía del instalador de Norbanner, el suyo sirve
            script = carpeta_ / "quitar-moon.ps1"
            script.write_text(QUITAR_MOON, encoding="utf-8-sig")
            quitar = f'"powershell.exe" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script}"'
            textos |= {"Publisher": "Luna (basado en Norbanner, MIT)", "UninstallString": quitar, "QuietUninstallString": quitar}
            for n in ("NoModify", "NoRepair"):
                winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, 1)
        for n, v in textos.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
    if autoarranque:
        subprocess.run([str(norbanner.EXE), "--autostart", "on"], capture_output=True, timeout=60)


def _cerrar_todo():
    norbanner.cerrar()
    subprocess.run(["taskkill", "/IM", "norbanner-settings.exe", "/F"], capture_output=True)
    time.sleep(1)


def _poner_exe(exe, destino=None):
    destino = destino or norbanner.EXE
    destino.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(10):  # el instalador puede dejar Norbanner abierto un momento
        _cerrar_todo()
        try:
            shutil.copy2(exe, destino)
            return
        except PermissionError:
            time.sleep(2)
    raise RuntimeError(f"No pude reemplazar {destino.name} (sigue abierto).")


def guardar_compilacion(exe, panel, version):
    """Conserva los binarios para el centinela y para deshacer una actualización."""
    RESPALDOS.mkdir(parents=True, exist_ok=True)
    destino = Path(tempfile.mkdtemp(prefix=f"Norbanner-{version}-compilado-", dir=RESPALDOS))
    return tuple(Path(shutil.copy2(origen, destino / nombre))
                 for origen, nombre in zip((exe, panel), INSTALADOS))


def _regresar_moon():
    """Si el original se metió, primero vuelve Moon: así ni la versión ni el respaldo para deshacer son los del autor."""
    if norbanner._ruta_parche().is_file() and norbanner.es_original():
        print("  [Moon] " + norbanner.poner_parche(), flush=True)


def actualizar(cfg, version="ultima"):
    """version: "ultima", "0.1.90" o "actual" (vuelve a compilar la que tienes con los parches de hoy: así se
    instala Luna System sin esperar una versión nueva). Devuelve (texto, prev) para el historial."""
    _regresar_moon()
    vieja = instalada()
    nueva = vieja if version == "actual" else ultima() if version == "ultima" else version
    if version != "actual" and norbanner._v(nueva) <= norbanner._v(vieja):
        raise RuntimeError(f"Ya tienes Norbanner {vieja}; la {nueva} no es más nueva.")
    raiz = bajar_codigo(nueva)
    # Moon es el código principal (2026-12-21): se compila tal cual, sin volver a ponerle parches.
    exe, panel = compilar(raiz, nueva), compilar_panel(raiz, nueva)
    texto, prev = _instalar(cfg, exe, panel, vieja, nueva)
    return texto.replace(". Lo de antes", f". Código en {raiz}; lo de antes", 1), prev


REPO = "https://codeload.github.com/tbkl2423-dot/Luna/zip/refs/heads/main"


def desde_github(cfg):
    """2026-12-21, usuario: "sube las mejoras a github e instálalo desde github". Baja del repositorio público de Luna el Moon
    ya compilado y pone solo eso (el instalador completo también revisa drivers y reinicia)."""
    import tempfile
    import zipfile
    _regresar_moon()
    with tempfile.TemporaryDirectory() as t:
        archivo = Path(t) / "Luna.zip"
        norbanner_descargar(REPO, archivo)
        with zipfile.ZipFile(archivo) as z:
            hallados = {}
            for n in z.namelist():
                m = re.fullmatch(r"[^/]+/Instalar/Norbanner/(\d+(?:\.\d+)+)/(norbanner(?:-settings)?\.exe)", n)
                if m:
                    hallados.setdefault(m[1], {})[m[2]] = n
            completas = [v for v, x in hallados.items() if len(x) == len(INSTALADOS)]
            if not completas:
                raise RuntimeError("El repositorio de Luna no trae Moon compilado.")
            nueva, vieja = max(completas, key=norbanner._v), instalada()
            if vieja and norbanner._v(nueva) < norbanner._v(vieja):
                raise RuntimeError(f"Ya tienes Moon {vieja}; el de GitHub es {nueva}, más viejo.")
            for nombre, n in hallados[nueva].items():
                (Path(t) / nombre).write_bytes(z.read(n))
        exe, panel = (Path(t) / n for n in INSTALADOS)
        texto, prev = _instalar(cfg, exe, panel, vieja, nueva)
    return "Bajado de GitHub. " + texto, prev


def _instalar(cfg, exe, panel, vieja, nueva):
    """Pone esos dos programas con respaldo y prueba de humo; si Moon se cierra, regresa solo lo de antes."""
    exe, panel = guardar_compilacion(exe, panel, nueva)
    parche_viejo = norbanner.parche_actual()
    respaldo = RESPALDOS / f"Norbanner-{vieja}-antes-de-{nueva}" if nueva != vieja else \
        RESPALDOS / f"Norbanner-{vieja}-antes-de-luna-system-{time.strftime('%Y%m%d-%H%M%S')}"
    respaldo.mkdir(parents=True, exist_ok=True)
    for n in INSTALADOS:
        if (norbanner.EXE.parent / n).is_file():
            shutil.copy2(norbanner.EXE.parent / n, respaldo / n)
    if norbanner.RUTA.is_file():  # una versión nueva puede cambiar el formato de los ajustes
        shutil.copy2(norbanner.RUTA, respaldo / norbanner.RUTA.name)
    _cerrar_todo()
    _poner_exe(exe)
    _poner_exe(panel, norbanner.PANEL)
    if nueva != vieja:
        registrar_moon(nueva)
    norbanner.guardar_parche(exe, nueva, panel=panel, vidrio=True)
    escribir_donde_luna()
    marca_windows()  # Inicio y Programas dicen Moon, con la luna
    norbanner.abrir()
    time.sleep(3)
    problemas = []
    if instalada() != nueva:
        problemas.append(f"la versión instalada dice {instalada()}")
    if norbanner._sha(exe) != norbanner._sha(norbanner.EXE):
        problemas.append("la barra instalada no es la parchada")
    if norbanner._sha(panel) != norbanner._sha(norbanner.PANEL):
        problemas.append(f"el panel instalado no es {NOMBRE}")
    if not norbanner.corriendo():
        problemas.append("Norbanner no arrancó")
    prev = {"respaldo": str(respaldo), "version": vieja, "parche": parche_viejo, "cambio_version": nueva != vieja}
    if not problemas:
        falla = prueba_humo()
        if falla:  # que compile no basta: un índice fuera de rango truena solo al abrir el cajón
            deshacer(cfg, prev)
            raise RuntimeError(f"Instalé {nueva} pero Norbanner se cerró {falla}; regresé solo a la {vieja}.")
    if problemas:
        raise RuntimeError(f"Instalé {nueva}, pero al revisar: {'; '.join(problemas)}. Respaldo en {respaldo}.")
    texto = ((f"Moon actualizado de {vieja} a {nueva}" if nueva != vieja else f"Moon {nueva} puesto de nuevo")
             + f". Lo de antes quedó en {respaldo}.")
    texto += _reponer_fondo(cfg)
    return texto, prev


def _reponer_fondo(cfg, espera=8.0):
    """Instalar Norbanner hace que Windows recree la barra (Explorer); si pasa dos veces seguidas, Lively cierra su
    reproductor y no lo vuelve a abrir (2026-12-16, 20:17: quedó el cuadro fijo en vez del video). Se repone aquí."""
    from . import fondo
    time.sleep(espera)  # que el Explorador termine de reiniciarse
    try:
        if fondo.perdido():
            return " " + fondo.volver_a_poner(cfg)
    except Exception as e:  # noqa: BLE001 - Norbanner ya quedó instalado; esto solo se avisa
        return f" Lively perdió el video de fondo y no pude volver a ponerlo ({e}); pídemelo."
    return ""


# Lo que tocan los parches, abierto de verdad (2026-12-16: la IA dejó un código que compilaba pero que habría
# tronado al abrir el tablero). Lo que dice cada uno: apps/shell/src/app.rs (drawers/osd).
HUMO = [("al abrir el tablero", ["drawers", "open", "dashboard"]), ("al cerrar los cajones", ["drawers", "close"]),
        ("al mostrar el volumen y la bandeja", ["osd", "show"]), ("al abrir el menú", ["drawers", "open", "launcher"]),
        ("al cerrar los cajones", ["drawers", "close"])]


def prueba_humo(espera=2.5):
    """None si Norbanner sigue vivo tras abrir cada cosa parchada; si no, qué la tumbó."""
    for que, args in HUMO:
        subprocess.run([str(norbanner.EXE), "shell", *args], capture_output=True, timeout=30)
        time.sleep(espera)
        if not norbanner.corriendo():
            return que
    return None


def deshacer(cfg, prev):
    """Regresa los exes respaldados (la versión de antes, con su parche)."""
    respaldo = Path(prev["respaldo"])
    _cerrar_todo()
    for n in INSTALADOS:
        if (respaldo / n).is_file():
            shutil.copy2(respaldo / n, norbanner.EXE.parent / n)
    if prev.get("cambio_version") and (respaldo / norbanner.RUTA.name).is_file():
        shutil.copy2(respaldo / norbanner.RUTA.name, norbanner.RUTA)
    anterior = prev.get("parche") or {}
    if anterior:
        norbanner.guardar_parche(Path(anterior["exe"]), anterior["version"], anterior.get("panel"),
                                 anterior.get("vidrio", False))
    norbanner.abrir()
    return f"Regresé Norbanner a la {prev['version']} (desde {respaldo})."
