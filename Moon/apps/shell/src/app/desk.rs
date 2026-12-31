//! The app's side of the desktop: one layer per screen, drawn only when
//! something on it changed and windows do not cover it; editing (drag,
//! resize, restyle, add, remove) and writing notes.

use std::{sync::Arc, thread, time::Instant};

use moon_config::{WIDGET_LEAST, WIDGET_PARTS, WIDGET_STYLES, Widget, widget_size};
use moon_core::geom::Rect;
use moon_shell::desktop_items::{self, DesktopItem};
use windows::Win32::{
    Foundation::POINT,
    UI::{
        Input::KeyboardAndMouse::{VIRTUAL_KEY, VK_BACK, VK_ESCAPE, VK_RETURN, VK_V},
        WindowsAndMessaging::{GetCursorPos, SetForegroundWindow},
    },
};

use super::{App, Work, wake};

use crate::{
    actions::{Action, Desk},
    desktop::{DesktopLayer, Drag, Grab},
    menu::Entry,
    modules::widgets::{self, DeskIcon, DeskView, GRID},
    screen::BarDrop,
    strings::{self, word},
    tokens::Tokens,
    ui::{HitKind, Ui},
};

/// Balances a successful COM apartment initialization on this worker thread.
struct ComApartment;

impl Drop for ComApartment {
    fn drop(&mut self) {
        // SAFETY: This guard is created only after CoInitializeEx succeeds.
        unsafe {
            windows::Win32::System::Com::CoUninitialize();
        }
    }
}

const COLORS: [&str; 3] = ["primary", "secondary", "tertiary"];
const BACKGROUNDS: [&str; 4] = ["glass", "liquid", "solid", "none"];
/// Icons of the widget kinds, in `widgets::KINDS` order.
const WIDGET_GLYPHS: [char; widgets::KINDS.len()] = [
    crate::icons::SCHEDULE,
    crate::icons::MUSIC_NOTE,
    crate::icons::CHAT,
    crate::icons::APPS,
    crate::icons::CONTENT_PASTE,
    crate::icons::MEMORY,
    crate::icons::TERMINAL,
    crate::icons::GRAPHIC_EQ,
];

/// Vertical tilt presets of the widget menu: degrees and their words.
const PITCHES: [(f32, &str); 5] = [
    (0.0, "tilt_none"),
    (12.0, "tilt_top"),
    (22.0, "tilt_top_strong"),
    (-12.0, "tilt_bottom"),
    (-22.0, "tilt_bottom_strong"),
];

/// Tilt presets of the widget menu: degrees and their words.
const TILTS: [(f32, &str); 5] = [
    (0.0, "tilt_none"),
    (14.0, "tilt_left"),
    (26.0, "tilt_left_strong"),
    (-14.0, "tilt_right"),
    (-26.0, "tilt_right_strong"),
];

/// The widget a press at `(x, y)` chooses while editing: the corner of the
/// one already chosen, else the smallest there, so a piece as big as the
/// screen does not cover the others.
fn widget_under(placed: &[(usize, Rect)], focus: Option<usize>, (x, y): (f32, f32)) -> Option<(usize, Rect)> {
    let grip = placed
        .iter()
        .find(|(n, r)| Some(*n) == focus && widgets::grip(*r).contains(x, y));
    grip.or_else(|| {
        placed
            .iter()
            .rev()
            .filter(|(_, r)| r.contains(x, y))
            .min_by(|(_, a), (_, b)| (a.w * a.h).total_cmp(&(b.w * b.h)))
    })
    .copied()
}

#[cfg(test)]
mod widget_under_tests {
    use super::*;

    #[test]
    fn a_big_piece_does_not_swallow_the_small_one() {
        let placed = [
            (0, Rect::new(100.0, 100.0, 200.0, 100.0)),
            (1, Rect::new(0.0, 0.0, 1920.0, 1080.0)),
        ];
        let which = |focus, at| widget_under(&placed, focus, at).map(|(n, _)| n);
        assert_eq!(which(None, (150.0, 150.0)), Some(0));
        assert_eq!(which(Some(1), (150.0, 150.0)), Some(0));
        assert_eq!(which(None, (900.0, 900.0)), Some(1));
        assert_eq!(which(None, (3000.0, 0.0)), None);
        let (cx, cy) = widgets::grip(placed[0].1).center();
        assert_eq!(which(Some(0), (cx, cy)), Some(0));
    }
}

impl App {
    /// Creates, moves or removes desktop layers to match the screens (none
    /// while the desktop is turned off).
    pub(super) fn sync_desks(&mut self) {
        if !self.config.desktop.enabled {
            self.desks.clear();
            self.desk_editing = false;
            self.desk_note = None;
            return;
        }
        let screens: Vec<(isize, windows::Win32::Foundation::RECT, f32)> = self
            .screens
            .iter()
            .map(|s| (s.monitor, s.rect, s.scale))
            .collect();
        self.desks
            .retain(|d| screens.iter().any(|(m, _, _)| *m == d.monitor));
        for (monitor, rect, scale) in screens {
            if let Some(desk) = self.desks.iter_mut().find(|d| d.monitor == monitor) {
                if (desk.rect != rect || (desk.scale - scale).abs() > f32::EPSILON)
                    && let Err(error) = desk.relocate(&self.gpu, rect, scale)
                {
                    moon_shell::log::line(&format!("desktop: {error:#}"));
                }
            } else {
                match DesktopLayer::new(&self.gpu, monitor, rect, scale) {
                    Ok(desk) => self.desks.push(desk),
                    Err(error) => {
                        moon_shell::log::line(&format!("desktop: {error:#}"));
                    }
                }
            }
        }
        self.keep_desks_low();
        self.follow_screen_layout();
        for desk in &mut self.desks {
            desk.check_covered();
            desk.dirty = true;
        }
        if self.state.wallpaper.is_none() {
            self.load_backdrop(self.wallpaper_generation);
        }
        self.request_desk_items();
    }

    /// The logical sizes of the desktop's screens, main first.
    fn screen_sizes(&self) -> Vec<(f32, f32)> {
        let mut sizes: Vec<(u32, (f32, f32))> = (0..self.desks.len())
            .map(|i| (self.desk_number(i), self.desks[i].logical_size()))
            .collect();
        sizes.sort_by_key(|(number, _)| *number);
        sizes.into_iter().map(|(_, size)| size).collect()
    }

    /// Each arrangement of screens keeps its own widgets. When it changes
    /// (a monitor plugged in or out, another resolution), the current
    /// widgets stay with the old one and the new one's come back; the first
    /// time, the current ones fitted to the new screens.
    fn follow_screen_layout(&mut self) {
        let sizes = self.screen_sizes();
        if sizes.is_empty() {
            return;
        }
        let key = widgets::screens_key(&sizes);
        let old = self.config.desktop.layout_key.clone();
        if old == key {
            return;
        }
        let current = self.config.desktop.widgets.clone();
        let next = if old.is_empty() {
            // The first time: these widgets are this arrangement's; only
            // ones on a screen that is not here move.
            if current.iter().any(|w| w.screen as usize >= sizes.len()) {
                widgets::fit_layout(&current, &sizes, &sizes)
            } else {
                current.clone()
            }
        } else if let Some(saved) = self.config.desktop.layouts.get(&key) {
            saved.clone()
        } else {
            let from = widgets::key_sizes(&old);
            widgets::fit_layout(&current, &from, &sizes)
        };
        self.desk_focus = None;
        self.save_config(move |c| {
            if !old.is_empty() {
                c.desktop.layouts.insert(old, current);
            }
            c.desktop.widgets = next;
            c.desktop.layout_key = key;
        });
        self.mark_desks_dirty();
    }

    /// Copies this arrangement's widgets, fitted, to every other one saved.
    fn sync_layouts(&mut self) {
        let key = self.config.desktop.layout_key.clone();
        let from = widgets::key_sizes(&key);
        let current = self.config.desktop.widgets.clone();
        let others: Vec<String> = self
            .config
            .desktop
            .layouts
            .keys()
            .filter(|k| **k != key)
            .cloned()
            .collect();
        self.save_config(move |c| {
            for other in others {
                let to = widgets::key_sizes(&other);
                c.desktop
                    .layouts
                    .insert(other, widgets::fit_layout(&current, &from, &to));
            }
        });
    }

    /// Lists the Desktop folder off the UI thread (and, the first time,
    /// where Windows' desktop shows each item).
    pub(super) fn request_desk_items(&mut self) {
        if self.desks.is_empty() || !self.config.desktop.icons {
            return;
        }
        self.desk_items_stamp = desktop_items::stamp();
        let tx = self.work_tx.clone();
        let control = self.control.0 as isize;
        let first = self.config.desktop.icon_cells.is_empty();
        let _ = thread::Builder::new()
            .name("desktop-items".into())
            .spawn(move || {
                // SAFETY: COM for this worker thread only.
                let _com = unsafe {
                    windows::Win32::System::Com::CoInitializeEx(
                        None,
                        windows::Win32::System::Com::COINIT_APARTMENTTHREADED,
                    )
                }
                .ok()
                .map(|()| ComApartment);
                let items = desktop_items::list();
                let layout = if first {
                    desktop_items::windows_layout()
                } else {
                    Vec::new()
                };
                let _ = tx.send(Work::DeskItems(items, layout));
                wake(control);
            });
    }

    /// The Desktop folder's items arrived: places new ones, the first time
    /// where Windows' desktop had them.
    pub(super) fn desk_items_arrived(
        &mut self,
        items: Vec<DesktopItem>,
        layout: &[(String, i32, i32)],
    ) {
        if !layout.is_empty()
            && self.config.desktop.icon_cells.is_empty()
            && let Some(main) = (0..self.desks.len()).find(|&i| self.desk_number(i) == 0)
        {
            {
                let desk = &self.desks[main];
                let work = desk.work_area();
                let s = desk.scale;
                let cell = widgets::icon_cell(self.config.desktop.icon_size_px());
                for (id, x, y) in layout {
                    let lx = *x as f32 / s - work.x;
                    let ly = *y as f32 / s - work.y;
                    let col = (lx / cell.0).round().max(0.0) as u32;
                    let row = (ly / cell.1).round().max(0.0) as u32;
                    self.config
                        .desktop
                        .icon_cells
                        .entry(id.to_lowercase())
                        .or_insert([col, row]);
                }
                self.save_icon_cells();
            }
        }
        for item in &items {
            let _ = self.state.icons.get(&item.id);
        }
        self.desk_items = items;
        self.mark_desks_dirty();
    }

    /// Which cells of the main screen's icon grid widgets cover.
    /// A screen's whole area, and the part of it widgets can use (without
    /// the bar and the frame).
    pub(super) fn widget_space(&self, desk: &DesktopLayer) -> (Rect, Rect) {
        let bounds = desk.bounds();
        let tokens = Tokens::for_scale(&self.config, desk.scale);
        (bounds, widgets::safe_area(&self.config, &tokens, bounds))
    }

    /// Where desktop icons go: Windows' work area, but never under the bar
    /// or the frame even when Windows has just dropped the reservation.
    pub(super) fn icon_area(&self, desk: &DesktopLayer) -> Rect {
        let work = desk.work_area();
        let (_, safe) = self.widget_space(desk);
        let left = work.x.max(safe.x);
        let top = work.y.max(safe.y);
        let right = work.right().min(safe.right()).max(left + 1.0);
        let bottom = work.bottom().min(safe.bottom()).max(top + 1.0);
        Rect::new(left, top, right - left, bottom - top)
    }

    pub(super) fn widget_cells(
        &self,
        desk: &DesktopLayer,
        work: Rect,
        cols: u32,
        rows: u32,
    ) -> Vec<bool> {
        let (bounds, safe) = self.widget_space(desk);
        let rects: Vec<Rect> = self
            .config
            .desktop
            .widgets
            .iter()
            .filter(|w| w.screen == 0 && w.option("oculto") != "si" && w.edge().is_empty())
            .map(|w| widgets::rect_of(w, bounds, safe))
            .collect();
        widgets::blocked_cells(
            (work.x, work.y),
            cols,
            rows,
            &rects,
            widgets::icon_cell(self.config.desktop.icon_size_px()),
        )
    }

    pub(super) fn save_icon_cells(&mut self) {
        let cells = self.config.desktop.icon_cells.clone();
        self.save_config(|c| c.desktop.icon_cells = cells);
    }

    /// Reads Claude Code's logs on a worker (only what is new since the
    /// last time) and sends the totals back.
    pub(super) fn request_claude(&self) {
        use std::sync::atomic::Ordering;
        if self.claude_busy.swap(true, Ordering::AcqRel) {
            return;
        }
        let tracker = Arc::clone(&self.claude);
        let busy = Arc::clone(&self.claude_busy);
        let tx = self.work_tx.clone();
        let control = self.control.0 as isize;
        let spawned = thread::Builder::new()
            .name("claude-usage".into())
            .spawn(move || {
                let usage = tracker.lock().ok().map(|mut tracker| {
                    tracker.refresh(
                        std::time::SystemTime::now(),
                        moon_shell::claude_usage::local_offset(),
                    )
                });
                busy.store(false, Ordering::Release);
                if let Some(usage) = usage {
                    let _ = tx.send(Work::Claude(usage));
                    wake(control);
                }
            });
        if spawned.is_err() {
            self.claude_busy.store(false, Ordering::Release);
        }
    }

    /// Keeps the wash of colour of the playing song's cover up to date.
    pub(super) fn update_ambient(&mut self) {
        let art = self.state.media.as_ref().and_then(|t| t.artwork.clone());
        let id = art.as_ref().map_or(0, |a| Arc::as_ptr(a) as usize);
        if self.state.ambient.as_ref().map(|(k, _)| *k) == Some(id)
            || (id == 0 && self.state.ambient.is_none())
        {
            return;
        }
        self.state.ambient = art.map(|art| (id, Arc::new(crate::backdrop::ambient(&art))));
        self.state.cover_color = self
            .state
            .ambient
            .as_ref()
            .and_then(|(_, wash)| crate::backdrop::cover_color(wash));
        self.mark_desks_dirty();
    }

    /// Whether something on a shown layer moves on its own now: a music
    /// widget while a song plays, or a hover or drop effect fading.
    fn desk_moving(&self, now: Instant) -> bool {
        let playing = self.state.media.as_ref().is_some_and(|t| t.playing);
        let shown = self.desks.iter().any(|d| !d.covered || d.raised());
        if !shown {
            return false;
        }
        let music = playing
            && self.config.desktop.widgets.iter().any(|w| {
                (w.kind == "music"
                    && matches!(
                        w.style.as_str(),
                        "crystal" | "wave" | "vinyl" | "pill" | "spectrum" | "record" | "drip"
                    ))
                    || w.kind == "lyrics"
                    || w.kind == "visualizer"
            })
            || self
                .config
                .desktop
                .widgets
                .iter()
                .any(|w| w.kind == "visualizer" && w.style == "liquido");
        let fading = self
            .desk_hover
            .as_ref()
            .is_some_and(|(_, since)| now.duration_since(*since) < widgets::HOVER_TIME)
            || self
                .desk_hover_left
                .as_ref()
                .is_some_and(|(_, since)| now.duration_since(*since) < widgets::HOVER_TIME);
        let dragging = self.desk_icon_drag.as_ref().is_some_and(|d| d.moved)
            || self.desk_fence_drag.as_ref().is_some_and(|d| d.moved);
        let draining = !self.state.drip.draining.is_empty();
        // A flip clock turning its cards.
        let flipping = self
            .config
            .desktop
            .widgets
            .iter()
            .any(|w| w.kind == "clock" && crate::modules::clocks::flipping(w));
        let live = self
            .live
            .as_ref()
            .is_some_and(crate::live_wallpaper::Live::moving);
        let luna = self.config.desktop.widgets.iter().any(|w| crate::modules::luna_widgets::vivo(&w.kind) || !w.edge().is_empty())
            && crate::modules::luna_widgets::animando();
        let own = crate::modules::motion::moving(&self.config.desktop.widgets, playing);
        // In a program or a game, only what the person is touching moves.
        if !self.escritorio_musica() && super::working() {
            return fading || dragging || crate::modules::luna_widgets::cambiando();
        }
        // Parche Luna: trabajando o jugando la música solo se escucha (luna/perfil_musica.py).
        if self.escritorio_musica() && crate::modules::luna_widgets::luna_explorar::solo_audio() {
            return fading || dragging || crate::modules::luna_widgets::cambiando();
        }
        music || fading || dragging || draining || flipping || live || luna || own
    }

    /// Starts, changes or stops the animated wallpaper to match the
    /// settings: never while Wallpaper Engine runs (looked at every few
    /// seconds, or now when `now`), paused while every desktop is covered.
    pub(super) fn escritorio_musica(&self) -> bool {
        self.config.desktop.widgets.iter().any(|w| w.kind == "music" && w.style == "luna_disco")
    }

    pub(super) fn sync_live(&mut self, now: bool) {
        use crate::modules::luna_widgets as musica;
        // Al entrar a Música (también al arrancar ahí) se abre Sona; al entrar y al salir se elige de nuevo a quién seguir.
        let en_musica = self.escritorio_musica();
        if musica::poner_en_musica(en_musica) {
            if en_musica {
                musica::abrir_musica();
            }
            if let Some(watch) = &self.media {
                watch.volver_a_elegir();
            }
        }
        musica::luna_motor::revisar(en_musica);
        let cubierto = self.desks.iter().all(|d| d.covered && !d.raised());
        let video = if self.escritorio_musica() && !cubierto {
            self.state.media.as_ref().and_then(musica::video_musica)
        } else {
            None
        };
        let personalizada = video.is_some();
        let path = video.unwrap_or_else(|| self.config.desktop.live_wallpaper.clone());
        self.live_musica = personalizada;
        if !personalizada {
            musica::mostrar_video_musica(false);
        }
        if path.is_empty() {
            if let Some(live) = self.live.take() {
                live.forget();
                self.mark_desks_dirty();
            }
            return;
        }
        let stale = self
            .live_checked
            .is_none_or(|at| at.elapsed() >= std::time::Duration::from_secs(5));
        if now || stale {
            self.live_checked = Some(Instant::now());
            let blocked = moon_shell::wallpaper::engine_running();
            if blocked != self.live_blocked {
                self.live_blocked = blocked;
                moon_shell::log::line(if blocked {
                    "live wallpaper: Wallpaper Engine runs; it comes first"
                } else {
                    "live wallpaper: Wallpaper Engine is gone; playing again"
                });
            }
        }
        let want = !self.live_blocked && !self.desks.is_empty();
        let same = self
            .live
            .as_ref()
            .is_some_and(|l| l.path() == std::path::Path::new(&path));
        if (!want || !same)
            && let Some(live) = self.live.take()
        {
            live.forget();
            self.mark_desks_dirty();
        }
        if want && self.live.is_none() {
            self.live = crate::live_wallpaper::Live::open(&path, &self.gpu);
            if self.live.is_none() {
                if personalizada {
                    musica::video_musica_fallido(path.into());
                    self.live_musica = false;
                    musica::mostrar_video_musica(false);
                } else {
                    self.config.desktop.live_wallpaper.clear();
                    self.save_config(|c| c.desktop.live_wallpaper.clear());
                }
            }
            self.mark_desks_dirty();
        }
        // Moon designs its widgets for each wallpaper, not while they are being arranged by hand.
        if !personalizada && self.live.is_some() && !self.desk_editing {
            crate::modules::luna_widgets::adaptar_al_fondo(&self.config.desktop.live_wallpaper);
        }
        if let Some(live) = self.live.as_mut() {
            if personalizada {
                if let Some(track) = &self.state.media {
                    live.set_paused(cubierto || !track.playing);
                    if let Some(posicion) = musica::posicion_reproduccion(track, Instant::now()) {
                        live.sincronizar_video(posicion);
                    }
                }
            } else {
                live.set_paused(cubierto || if en_musica { musica::luna_explorar::solo_audio() } else { super::working() });
            }
        }
    }

    /// Moves the drip widgets' liquid on: while a song plays it drips and
    /// rises, at the fastest rhythm of each screen's drip widgets; a screen
    /// being cleaned up drains. Saved now and then, so it is still there
    /// after a restart.
    pub(super) fn drip_tick(&mut self, now: Instant) {
        use crate::modules::drip;
        let dt = self.drip_last.map_or(0.0, |last| {
            now.saturating_duration_since(last).as_secs_f32()
        });
        self.drip_last = Some(now);
        let playing = self.state.media.as_ref().is_some_and(|t| t.playing);
        let mut changed = false;
        if playing {
            let mut fills: Vec<(u32, f32)> = Vec::new();
            for w in &self.config.desktop.widgets {
                if w.kind == "music" && w.style == "drip" {
                    let fill = drip::fill_time(&w.drip);
                    match fills.iter_mut().find(|(s, _)| *s == w.screen) {
                        Some((_, f)) => *f = f.min(fill),
                        None => fills.push((w.screen, fill)),
                    }
                }
            }
            if !fills.is_empty() {
                self.state.drip.clock += dt.min(0.25);
            }
            for (screen, fill) in fills {
                if self.state.drip.draining.contains_key(&screen) {
                    continue;
                }
                let level = self.state.drip.levels.entry(screen).or_insert(0.0);
                let next = (*level + dt.min(30.0) / fill * drip::MAX_LEVEL).min(drip::MAX_LEVEL);
                changed |= next != *level;
                *level = next;
            }
        }
        let mut drained = Vec::new();
        for (&screen, &(from, since)) in &self.state.drip.draining {
            let k =
                (now.saturating_duration_since(since).as_secs_f32() / drip::DRAIN_TIME).min(1.0);
            self.state.drip.levels.insert(screen, from * (1.0 - k * k));
            if k >= 1.0 {
                drained.push(screen);
            }
        }
        for screen in drained {
            self.state.drip.draining.remove(&screen);
            self.state.drip.levels.remove(&screen);
            drip::save(&self.state.drip.levels);
            self.mark_desks_dirty();
        }
        if changed && now.saturating_duration_since(self.drip_saved).as_secs() >= 20 {
            self.drip_saved = now;
            drip::save(&self.state.drip.levels);
        }
    }

    /// Starts or stops the desktop's animation timer (about 30 frames a
    /// second, only while something moves).
    pub(super) fn keep_desk_animating(&mut self, now: Instant) {
        let want = self.desk_moving(now);
        // Beautiful lyrics glide at 60 frames a second; the rest needs 30.
        let playing = self.state.media.as_ref().is_some_and(|t| t.playing);
        let smooth = playing
            && self
                .config
                .desktop
                .widgets
                .iter()
                .any(|w| w.kind == "lyrics" && w.style == "beautiful");
        // Moon: a video is asked for frames at 60 a second (see `Live::tick`);
        // the desktop is redrawn at the performance profile's pace.
        let video = self
            .live
            .as_ref()
            .is_some_and(|l| matches!(l, crate::live_wallpaper::Live::Video(_)) && l.moving());
        let every = if playing && self.escritorio_musica() {
            crate::modules::luna_widgets::luna_explorar::ms_por_cuadro()
        } else if video {
            15
        } else {
            self.config.appearance.frame_ms(smooth)
        };
        if want == self.desk_anim && (!want || every == self.desk_anim_ms) {
            return;
        }
        self.desk_anim = want;
        self.desk_anim_ms = every;
        // SAFETY: Starts, retimes or stops a timer on our own window.
        unsafe {
            if want {
                windows::Win32::UI::WindowsAndMessaging::SetTimer(
                    Some(self.control),
                    super::TIMER_DESK_ANIM,
                    every,
                    None,
                );
            } else {
                let _ = windows::Win32::UI::WindowsAndMessaging::KillTimer(
                    Some(self.control),
                    super::TIMER_DESK_ANIM,
                );
            }
        }
    }

    /// A frame of the desktop's animation: redraw the layers that show.
    pub(super) fn desk_anim_tick(&mut self) {
        let now = Instant::now();
        let musica = self.escritorio_musica() && self.state.media.as_ref().is_some_and(|t| t.playing);
        if let Some(live) = self.live.as_ref()
            && !musica
            && matches!(live, crate::live_wallpaper::Live::Video(_))
        {
            // Half a timer step of slack, so 33 ms is every second tick.
            let every = u64::from(self.config.appearance.frame_ms(false)).saturating_sub(8);
            if now.duration_since(self.desk_drawn) < std::time::Duration::from_millis(every) {
                live.tick();
                return;
            }
        }
        self.desk_drawn = now;
        for desk in &mut self.desks {
            if !desk.covered || desk.raised() {
                desk.dirty = true;
            }
        }
    }

    /// Whether a widget on the desktop shows what is playing.
    pub(super) fn desk_shows_media(&self) -> bool {
        !self.desks.is_empty()
            && self
                .config
                .desktop
                .widgets
                .iter()
                .any(|w| w.kind == "music" || w.kind == "lyrics")
    }

    /// Whether a widget on the desktop shows lyrics.
    pub(super) fn desk_wants_lyrics(&self) -> bool {
        !self.desks.is_empty()
            && self
                .config
                .desktop
                .widgets
                .iter()
                .any(|w| w.kind == "lyrics" || (w.kind == "music" && w.shows("lyrics")))
    }

    fn desk_ids(&self) -> Vec<isize> {
        // The bars sit among the layers when windows go over them.
        self.desks
            .iter()
            .map(DesktopLayer::id)
            .chain(self.screens.iter().map(|s| s.hwnd.0 as isize))
            .collect()
    }

    /// Puts each layer back right in front of Windows' desktop.
    pub(super) fn keep_desks_low(&self) {
        let ids = self.desk_ids();
        for desk in &self.desks {
            desk.keep_low(&ids);
        }
    }

    /// Which screen number (0 = main, then left to right) a layer shows,
    /// the number widgets are stored with.
    pub(super) fn desk_number(&self, index: usize) -> u32 {
        let main = |d: &DesktopLayer| {
            d.rect.left <= 0 && d.rect.top <= 0 && d.rect.right > 0 && d.rect.bottom > 0
        };
        let mut order: Vec<usize> = (0..self.desks.len()).collect();
        order.sort_by_key(|&i| {
            (
                !main(&self.desks[i]),
                self.desks[i].rect.left,
                self.desks[i].rect.top,
            )
        });
        order.iter().position(|&i| i == index).unwrap_or(0) as u32
    }

    pub(super) fn desk_index(&self, hwnd: isize) -> Option<usize> {
        self.desks.iter().position(|d| d.id() == hwnd)
    }

    pub(super) fn mark_desks_dirty(&mut self) {
        for desk in &mut self.desks {
            desk.dirty = true;
        }
    }

    /// Whether a layer has something to draw now.
    pub(super) fn desk_wants_frame(&self) -> bool {
        self.desks
            .iter()
            .any(|d| d.dirty && (!d.covered || d.raised()))
    }

    /// Once a second: what changes with time redraws, the load is sampled
    /// for a system widget, and layers learn whether windows cover them.
    pub(super) fn desk_second(&mut self, clock_minute_changed: bool) {
        if self.desks.is_empty() {
            return;
        }
        for desk in &mut self.desks {
            desk.check_covered();
        }
        self.sync_live(false);
        if self.config.desktop.icons && desktop_items::stamp() != self.desk_items_stamp {
            self.request_desk_items();
        }
        // Claude Code's tokens: every half minute while a widget shows them.
        let claude_shown = self
            .config
            .desktop
            .widgets
            .iter()
            .any(|w| w.kind == "claude")
            && self.desks.iter().any(|d| !d.covered || d.raised());
        if claude_shown
            && (self.state.claude.is_none() || self.state.clock.second.is_multiple_of(30))
        {
            self.request_claude();
        }
        let playing = self.state.media.as_ref().is_some_and(|t| t.playing);
        let numbers: Vec<u32> = (0..self.desks.len()).map(|i| self.desk_number(i)).collect();
        let mut sample = false;
        // Moon: in a program or a game the live numbers change every 5 seconds.
        let turn = self.escritorio_musica() || !super::working() || self.state.clock.second.is_multiple_of(5);
        for (i, desk) in self.desks.iter_mut().enumerate() {
            if desk.covered && !desk.raised() {
                continue;
            }
            let shown = self
                .config
                .desktop
                .widgets
                .iter()
                .enumerate()
                .filter(|(n, w)| w.screen == numbers[i] && !crate::modules::luna_widgets::guardada(w, *n))
                .map(|(_, w)| w);
            let mut needs = false;
            for widget in shown {
                needs |= match widget.kind.as_str() {
                    "clock" => widget.shows("seconds") || clock_minute_changed,
                    "music" => playing,
                    "calendar" => clock_minute_changed,
                    kind if crate::modules::luna_widgets::vivo(kind) => turn,
                    "system" if !turn => false,
                    "system" => {
                        sample = true;
                        true
                    }
                    _ => false,
                };
            }
            desk.dirty |= needs;
        }
        if sample {
            self.state.usage = self.sampler.sample();
        }
        if self.config.desktop.widgets.iter().any(|w| w.kind == "luna_control")
            && self.state.clock.second % 10 == 0
        {
            self.request_tray();
        }
    }

    /// Draws the layers that changed and show.
    pub(super) fn draw_desks(&mut self, now: Instant) {
        let view = DeskView {
            editing: self.desk_editing,
            note: self.desk_note,
            screen: 0,
            caret: true,
            focus: self.desk_focus,
            catalogue: self.desk_catalogue,
        };
        let numbers: Vec<u32> = (0..self.desks.len()).map(|i| self.desk_number(i)).collect();
        let palette = self.theme.palette;
        let other = self.theme_other.palette;
        let dark = self.theme.dark;
        // Only the layers drawn now need their items laid out (this runs on
        // every frame of anything, the bar's included).
        // Moon: the launcher has no background; the widgets under it step aside while it is open.
        let menu = self.screens.iter().find_map(|s| s.launcher.wanted.then_some(s.placements.launcher.content));
        if crate::modules::luna_widgets::poner_menu(menu) {
            for desk in &mut self.desks {
                desk.dirty = true;
            }
        }
        let drawn: Vec<bool> = self
            .desks
            .iter()
            .map(|desk| desk.dirty && (!desk.covered || desk.raised()))
            .collect();
        if !drawn.contains(&true) {
            return;
        }
        let icon_sets: Vec<(Vec<DeskIcon>, Vec<widgets::Fence>)> = self
            .desks
            .iter()
            .enumerate()
            .map(|(i, desk)| {
                if drawn[i] && numbers[i] == 0 {
                    self.icon_layout(desk)
                } else {
                    (Vec::new(), Vec::new())
                }
            })
            .collect();
        let bands: Vec<Option<Rect>> = (0..self.desks.len())
            .map(|i| if drawn[i] { self.band_on(i) } else { None })
            .collect();
        let places: Vec<_> = (0..self.desks.len())
            .map(|i| {
                if drawn[i] {
                    self.drop_places(i)
                } else {
                    (Vec::new(), Vec::new(), None, 0.0)
                }
            })
            .collect();
        let fade = |since: &Instant| {
            (now.duration_since(*since).as_secs_f32() / widgets::HOVER_TIME.as_secs_f32())
                .clamp(0.0, 1.0)
        };
        let hover = self
            .desk_hover
            .as_ref()
            .map(|(id, since)| (id.clone(), fade(since)));
        let hover_left = self
            .desk_hover_left
            .as_ref()
            .map(|(id, since)| (id.clone(), 1.0 - fade(since)));
        let dragged_icon = self.desk_icon_drag.clone().filter(|d| d.moved);
        // The animated wallpaper's newest frame, once for every layer.
        if let Some(live) = self.live.as_mut() {
            live.advance(&self.gpu);
        }
        let live = self.live.as_ref();
        crate::modules::luna_widgets::mostrar_video_musica(
            self.live_musica && live.is_some_and(crate::live_wallpaper::Live::video_listo));
        crate::modules::luna_widgets::poner_cuadro_video(
            live.filter(|_| self.live_musica).and_then(crate::live_wallpaper::Live::cuadro));
        for (i, desk) in self.desks.iter_mut().enumerate() {
            if !drawn[i] {
                continue;
            }
            let (icons, fences) = &icon_sets[i];
            let band = bands[i];
            // Dragged items follow the pointer together.
            let dragged = dragged_icon.as_ref().and_then(|drag| {
                let (px, py) = desk.pointer?;
                let moving: Vec<usize> = icons
                    .iter()
                    .enumerate()
                    .filter(|(_, icon)| drag.ids.contains(&icon.id))
                    .map(|(n, _)| n)
                    .collect();
                Some((moving, (px - drag.from.0, py - drag.from.1)))
            });
            desk.dirty = false;
            let tokens = Tokens::for_scale(&self.config, desk.scale);
            let bounds = desk.bounds();
            let pointer = desk.pointer;
            let pressed = desk.pressed.is_some() || desk.drag.is_some();
            let scale = desk.scale;
            let mut hits = Vec::new();
            let mut placed = Vec::new();
            let config = &self.config;
            let state = &self.state;
            let view = DeskView {
                screen: numbers[i],
                ..view
            };
            let drawn = self.gpu.frame_clear(desk.surface(), 96.0 * scale, |p| {
                // The animated wallpaper first, under everything.
                if let Some(live) = live {
                    live.paint(p, bounds, now);
                }
                let mut ui = Ui {
                    p,
                    pal: &palette,
                    t: &tokens,
                    config,
                    state,
                    hits: &mut hits,
                    pointer,
                    pressed,
                    now,
                    layer: palette.surface_container,
                };
                placed = widgets::draw(
                    &mut ui,
                    bounds,
                    &config.desktop.widgets,
                    view,
                    widgets::DeskExtras {
                        live: live.is_some(),
                        icons,
                        fences,
                        band,
                        dragged,
                        hover: hover.clone(),
                        hover_left: hover_left.clone(),
                        slots: &places[i].0,
                        targets: &places[i].1,
                        drop_fence: places[i].2.as_deref(),
                        drop_fade: places[i].3,
                        palettes: (palette, other, dark),
                    },
                );
            });
            desk.icons = icons
                .iter()
                .map(|icon| (icon.id.clone(), icon.rect))
                .collect();
            desk.fences = fences
                .iter()
                .map(|fence| (fence.key.to_string(), fence.rect))
                .collect();
            if let Err(error) = drawn {
                moon_shell::log::line(&format!("could not draw the desktop: {error:#}"));
            }
            desk.hits = hits;
            desk.placed = placed;
        }
    }

    /// Follows the pointer over the layers: whether they take the mouse,
    /// and hover feedback.
    pub(super) fn desk_poll(&mut self) {
        self.barra_puntero();
        if self.desks.is_empty() {
            return;
        }
        self.tell_focus();
        let mut point = POINT::default();
        // SAFETY: Out-pointer is a valid local.
        if unsafe { GetCursorPos(&mut point) }.is_err() {
            return;
        }
        for desk in &mut self.desks {
            let r = desk.rect;
            let inside =
                point.x >= r.left && point.x < r.right && point.y >= r.top && point.y < r.bottom;
            let logical = inside.then(|| desk.to_logical(point.x - r.left, point.y - r.top));
            let before = desk.pointer.and_then(|(x, y)| {
                desk.hits
                    .iter()
                    .rev()
                    .find(|h| h.rect.contains(x, y))
                    .map(|h| h.rect)
            });
            let after = logical.and_then(|(x, y)| {
                desk.hits
                    .iter()
                    .rev()
                    .find(|h| h.rect.contains(x, y))
                    .map(|h| h.rect)
            });
            // Entering or leaving a box redraws it too: an auto-hidden box
            // expands while the pointer is over it and rolls up when it
            // leaves.
            let fence_before = desk.pointer.and_then(|(x, y)| {
                desk.fences
                    .iter()
                    .find(|(_, r)| r.contains(x, y))
                    .map(|(key, _)| key.clone())
            });
            let fence_after = logical.and_then(|(x, y)| {
                desk.fences
                    .iter()
                    .find(|(_, r)| r.contains(x, y))
                    .map(|(key, _)| key.clone())
            });
            if before != after || fence_before != fence_after {
                desk.dirty = true;
            }
            desk.pointer = logical;
            desk.update_transparency(logical, point);
        }
        // Which item the pointer rests on, for the hover effect.
        let dragging = self.desk_icon_drag.is_some() || self.desk_band.is_some();
        let under = (!dragging)
            .then(|| {
                self.desks.iter().find_map(|desk| {
                    let (x, y) = desk.pointer?;
                    if desk.placed.iter().any(|(_, r)| r.contains(x, y)) {
                        return None;
                    }
                    desk.icons
                        .iter()
                        .find(|(_, r)| r.contains(x, y))
                        .map(|(id, _)| id.clone())
                })
            })
            .flatten();
        if under.as_deref() != self.desk_hover.as_ref().map(|(id, _)| id.as_str()) {
            let now = Instant::now();
            self.desk_hover_left = self.desk_hover.take().map(|(id, _)| (id, now));
            self.desk_hover = under.map(|id| (id, now));
            self.mark_desks_dirty();
        }
    }

    fn desk_action_at(&self, i: usize, x: f32, y: f32) -> Option<Action> {
        let action = self.desk_hit(i, x, y);
        // Editing, a press takes the widget; its own buttons do nothing.
        // In Construir there is no toolbar either: a note's own buttons would
        // take the press and the note could not be chosen.
        action.filter(|a| !self.desk_editing || (!self.desk_catalogue && matches!(a, Action::Desk(_))))
    }

    /// Tells Construir which widget is chosen.
    fn tell_focus(&mut self) {
        if !self.desk_catalogue {
            return;
        }
        // Construir went away without ending (closed by force): the
        // toolbar comes back, with its own way out.
        // SAFETY: Only looks for a window by its title.
        let gone = unsafe {
            windows::Win32::UI::WindowsAndMessaging::FindWindowW(
                None,
                windows::core::w!("Moon Construir"),
            )
        }
        .is_err();
        if gone {
            self.desk_catalogue = false;
            self.mark_desks_dirty();
            return;
        }
        if self.desk_told == Some(self.desk_focus) {
            return;
        }
        self.desk_told = Some(self.desk_focus);
        let Some(base) = std::env::var_os("LOCALAPPDATA") else {
            return;
        };
        let focus = self.desk_focus.map_or_else(|| "null".to_string(), |n| n.to_string());
        let path = std::path::Path::new(&base).join("Norbanner").join("luna_construir.json");
        let _ = std::fs::write(path, format!("{{\"foco\":{focus}}}"));
    }

    fn desk_hit(&self, i: usize, x: f32, y: f32) -> Option<Action> {
        self.desks[i]
            .hits
            .iter()
            .rev()
            .find(|h| h.rect.contains(x, y))
            .and_then(|h| match &h.kind {
                HitKind::Click(action) => Some(action.clone()),
                _ => None,
            })
    }

    pub(super) fn desk_mouse_move(&mut self, i: usize, x: i32, y: i32) {
        let (lx, ly) = self.desks[i].to_logical(x, y);
        let fence_before = self.desks[i].pointer.and_then(|(px, py)| {
            self.desks[i]
                .fences
                .iter()
                .find(|(_, r)| r.contains(px, py))
                .map(|(key, _)| key.clone())
        });
        let fence_after = self.desks[i]
            .fences
            .iter()
            .find(|(_, r)| r.contains(lx, ly))
            .map(|(key, _)| key.clone());
        if fence_before != fence_after {
            self.desks[i].dirty = true;
        }
        self.desks[i].pointer = Some((lx, ly));
        let barra = crate::modules::luna_widgets::deslizando().lock().ok().and_then(|d| *d);
        if let Some((j, drag)) = barra
            && j == i
        {
            self.slide(drag, lx, ly);
            self.desks[i].dirty = true;
            return;
        }
        if self.drag_band(i, (lx, ly)) || self.drag_fence(i, (lx, ly)) {
            return;
        }
        if let Some(drag) = &mut self.desk_icon_drag
            && drag.layer == i
        {
            let (dx, dy) = (lx - drag.from.0, ly - drag.from.1);
            if drag.moved || dx * dx + dy * dy > 36.0 {
                if !drag.moved {
                    drag.since = Some(Instant::now());
                }
                drag.moved = true;
                self.desks[i].dirty = true;
            }
            let held = drag.moved.then(|| (drag.ids.clone(), drag.anchor.clone()));
            // Over the bar or a folder (another window): it lights up where
            // they land, and the item is drawn there.
            let over = held.and_then(|(ids, anchor)| {
                let (n, drop, at) = self.bar_under(i, x, y)?;
                ids.iter()
                    .any(|id| super::lands(drop, id))
                    .then_some((n, drop, (anchor, at)))
            });
            for (n, screen) in self.screens.iter_mut().enumerate() {
                let (drop, ghost) = match &over {
                    Some((s, drop, ghost)) if *s == n => (Some(*drop), Some(ghost.clone())),
                    _ => (None, None),
                };
                if screen.bar_drop != drop || screen.desk_ghost != ghost {
                    screen.bar_drop = drop;
                    screen.desk_ghost = ghost;
                    screen.dirty = true;
                }
            }
            return;
        }
        let Some(mut drag) = self.desks[i].drag else {
            return;
        };
        // Moon: a desktop finished in Construir stays as it is.
        if self.config.desktop.locked && !self.desk_editing {
            return;
        }
        if self
            .config
            .desktop
            .widgets
            .get(drag.widget)
            .is_some_and(|w| {
                if self.desk_editing {
                    crate::modules::luna_widgets::clavado(w)
                } else {
                    crate::modules::luna_widgets::fijo(w)
                }
            })
        {
            return;
        }
        if !drag.moved {
            let (dx, dy) = (lx - drag.from.0, ly - drag.from.1);
            if dx * dx + dy * dy < 25.0 {
                return;
            }
            drag.moved = true;
            self.desks[i].drag = Some(drag);
            // Pressed on one of the widget's buttons but dragged: it moves
            // the widget, and the button does nothing on release.
            if self.desks[i].pressed.take().is_some() {
                self.desks[i].dirty = true;
            }
        }
        let (bounds, safe) = self.widget_space(&self.desks[i]);
        let Some(widget) = self.config.desktop.widgets.get_mut(drag.widget) else {
            return;
        };
        let (dx, dy) = (lx - drag.from.0, ly - drag.from.1);
        let snap = |v: f32| (v / GRID).round() * GRID;
        match drag.grab {
            Grab::Move => {
                // Never under the bar or the frame, on any edge.
                let (x0, x1) = widgets::reach(safe.x, safe.right(), drag.start.w);
                let (y0, y1) = widgets::reach(safe.y, safe.bottom(), drag.start.h);
                let x = snap(drag.start.x + dx).clamp(x0, x1);
                let y = snap(drag.start.y + dy).clamp(y0, y1);
                widget.x = x / bounds.w;
                widget.y = y / bounds.h;
            }
            Grab::Resize => {
                // Moon: as small or as large as wanted.
                widget.width = snap(drag.start.w + dx).max(WIDGET_LEAST);
                widget.height = snap(drag.start.h + dy).max(WIDGET_LEAST);
            }
        }
        self.desks[i].dirty = true;
    }

    pub(super) fn desk_mouse_down(&mut self, i: usize, x: i32, y: i32, right: bool) {
        let (lx, ly) = self.desks[i].to_logical(x, y);
        self.desks[i].pointer = Some((lx, ly));
        if right {
            return;
        }
        // Parche Luna: una barra que se arrastra (línea de tiempo, volumen) bajo el mouse.
        let barra = self.desks[i]
            .hits
            .iter()
            .rev()
            .find(|h| !self.desk_editing && h.rect.contains(lx, ly))
            .and_then(|h| match &h.kind {
                HitKind::HSlider(s) => Some(crate::screen::Drag { rect: h.rect, slider: *s, horizontal: true }),
                HitKind::VSlider(s) => Some(crate::screen::Drag { rect: h.rect, slider: *s, horizontal: false }),
                _ => None,
            });
        if let Some(drag) = barra {
            if let Ok(mut d) = crate::modules::luna_widgets::deslizando().lock() {
                *d = Some((i, drag));
            }
            self.slide(drag, lx, ly);
            self.desks[i].dirty = true;
            return;
        }
        if let Some(action) = self.desk_action_at(i, lx, ly) {
            self.desks[i].pressed = Some(action);
            self.desks[i].dirty = true;
            // On a widget, the press may still become a drag that moves it
            // (a click opens the player; dragging the player moves it).
            if !self.desk_editing
                && let Some((widget, r)) = self.desks[i]
                    .placed
                    .iter()
                    .rev()
                    .find(|(_, r)| r.contains(lx, ly))
                    .copied()
            {
                self.desks[i].drag = Some(Drag {
                    widget,
                    grab: Grab::Move,
                    from: (lx, ly),
                    start: r,
                    moved: false,
                });
            }
            return;
        }
        if !self.desk_editing {
            // A widget moves by dragging it, without editing the desktop.
            if let Some((widget, r)) = self.desks[i]
                .placed
                .iter()
                .rev()
                .find(|(_, r)| r.contains(lx, ly))
                .copied()
            {
                self.desks[i].drag = Some(Drag {
                    widget,
                    grab: Grab::Move,
                    from: (lx, ly),
                    start: r,
                    moved: false,
                });
                return;
            }
            // A box's title or corner comes first, even over an icon.
            if self.press_fence(i, (lx, ly)) {
                return;
            }
            let icon = self.desks[i]
                .icons
                .iter()
                .find(|(_, r)| r.contains(lx, ly))
                .map(|(id, _)| id.clone());
            match icon {
                Some(id) => self.press_icon(i, id, (lx, ly)),
                None => self.press_empty(i, (lx, ly)),
            }
            return;
        }
        let under = widget_under(&self.desks[i].placed, self.desk_focus, (lx, ly));
        // A press on bare desktop while editing closes the inspector.
        if under.is_none() {
            self.desk_focus = None;
            self.desks[i].dirty = true;
        }
        if let Some((widget, r)) = under {
            self.desk_focus = Some(widget);
            let grab = if widgets::grip(r).contains(lx, ly) {
                Grab::Resize
            } else {
                Grab::Move
            };
            self.desks[i].drag = Some(Drag {
                widget,
                grab,
                from: (lx, ly),
                start: r,
                moved: false,
            });
        }
    }

    /// The screen whose bar (or open folder) is under the point (`x`, `y`)
    /// of desktop layer `i` (its window's pixels), where a drop there lands,
    /// and the point in that screen's logical pixels.
    fn bar_under(&self, i: usize, x: i32, y: i32) -> Option<(usize, BarDrop, (f32, f32))> {
        let rect = self.desks[i].rect;
        let (px, py) = (rect.left + x, rect.top + y);
        let side = self.config.bar.side;
        self.screens.iter().enumerate().find_map(|(n, s)| {
            let inside =
                px >= s.rect.left && px < s.rect.right && py >= s.rect.top && py < s.rect.bottom;
            if !inside {
                return None;
            }
            let (lx, ly) = s.to_logical(px - s.rect.left, py - s.rect.top);
            s.drop_at(lx, ly, side).map(|drop| (n, drop, (lx, ly)))
        })
    }

    pub(super) fn desk_mouse_up(&mut self, i: usize, x: i32, y: i32, right: bool) {
        let (lx, ly) = self.desks[i].to_logical(x, y);
        let pressed = self.desks[i].pressed.take();
        self.desks[i].dirty = true;
        let barra = crate::modules::luna_widgets::deslizando()
            .lock()
            .ok()
            .and_then(|mut d| d.take());
        if let Some((capa, barra)) = barra {
            if !right
                && capa == i
                && barra.slider == crate::ui::Slider::MediaSeek
                && let Some(track) = &self.state.media
                && !track.can_seek
                && crate::modules::luna_widgets::es_sona(&track.app)
            {
                let fraccion = ((lx - barra.rect.x) / barra.rect.w).clamp(0.0, 1.0);
                crate::modules::luna_widgets::ir_sona(fraccion);
            }
            self.desks[i].drag = None;
            return;
        }
        if let Some(drag) = self.desks[i].drag.take() {
            if drag.moved {
                self.settle_widget(i, drag);
                self.save_desktop();
                return;
            }
            if pressed.is_none() {
                if self.desk_note.is_some() {
                    self.finish_note();
                }
                return;
            }
            // Not moved, on a button: a plain click, handled below.
        }
        if self.desk_band.take().is_some() {
            self.mark_desks_dirty();
            return;
        }
        if self.drop_fence() {
            return;
        }
        if let Some(drag) = self.desk_icon_drag.take() {
            for screen in &mut self.screens {
                if screen.bar_drop.take().is_some() | screen.desk_ghost.take().is_some() {
                    screen.dirty = true;
                }
            }
            // Let go over the bar: pinned (or put in the folder under the
            // pointer), not moved on the desktop.
            if drag.moved
                && let Some((_, drop, _)) = self.bar_under(i, x, y)
            {
                self.drop_on_bar(drop, &drag.ids);
                self.mark_desks_dirty();
                return;
            }
            if drag.moved {
                self.drop_icons(i, &drag, (lx, ly));
            } else {
                self.click_icon(&drag.anchor);
            }
            return;
        }
        if right {
            self.desk_menu(i, lx, ly, x, y);
            return;
        }
        let released = self.desk_action_at(i, lx, ly);
        if let (Some(pressed), Some(released)) = (pressed, released)
            && pressed == released
        {
            self.perform(pressed);
        } else if self.desk_note.is_some() {
            // A click elsewhere ends writing.
            self.finish_note();
        }
    }

    /// Scrolls the box under the pointer on desktop `i` (the wheel's
    /// coordinates are the screen's, not the window's).
    pub(super) fn desk_scroll(&mut self, i: usize, x: i32, y: i32, delta: i32) {
        let rect = self.desks[i].rect;
        let (lx, ly) = self.desks[i].to_logical(x - rect.left, y - rect.top);
        let Some((key, _)) = self.desks[i]
            .fences
            .iter()
            .find(|(_, r)| r.contains(lx, ly))
            .cloned()
        else {
            return;
        };
        // A notch of the wheel moves a row; the layout clamps the rest.
        let step = -delta as f32 / 120.0 * widgets::icon_cell(self.config.desktop.icon_size_px()).1;
        let offset = self.fence_scroll.entry(key).or_insert(0.0);
        *offset = (*offset + step).max(0.0);
        self.desks[i].dirty = true;
    }

    /// A right-click on the desktop: the menu of the widget or item under
    /// the pointer, or the desktop's own.
    fn desk_menu(&mut self, i: usize, lx: f32, ly: f32, x: i32, y: i32) {
        let at = (self.desks[i].rect.left + x, self.desks[i].rect.top + y);
        // Parche Luna: un icono de la bandeja del widget luna_control = el menú de esa app.
        if let Some(Action::OpenTrayApp(path)) = self.desk_action_at(i, lx, ly) {
            return self.luna_menu_bandeja(i, &path, at);
        }
        let widget = self.desks[i]
            .placed
            .iter()
            .rev()
            .find(|(_, r)| r.contains(lx, ly))
            .map(|(w, _)| *w);
        if let Some(widget) = widget {
            return self.widget_menu(i, widget, at);
        }
        let icon = self.desks[i]
            .icons
            .iter()
            .find(|(_, r)| r.contains(lx, ly))
            .map(|(id, _)| id.clone());
        if let Some(id) = icon {
            if !self.desk_selected.contains(&id) {
                self.desk_selected = vec![id];
                self.mark_desks_dirty();
            }
            return self.icon_menu(i, at);
        }
        let fence = self.desks[i]
            .fences
            .iter()
            .find(|(_, r)| r.contains(lx, ly))
            .map(|(key, _)| key.clone());
        if let Some(key) = fence {
            return self.fence_menu(i, &key, at);
        }
        self.desktop_menu(i, at);
    }

    /// Parche Luna: el menú de una app de la bandeja desde el widget luna_control (como el de la burbuja).
    fn luna_menu_bandeja(&mut self, i: usize, path: &str, at: (i32, i32)) {
        let mut entries = vec![Entry::Icon(1, word("open").into(), crate::icons::APPS)];
        if crate::tray_host::has_icon(path) {
            entries.push(Entry::Icon(4, word("app_menu").into(), crate::icons::SETTINGS));
        }
        entries.extend([
            Entry::Icon(2, word("reveal").into(), crate::icons::FOLDER),
            Entry::Separator,
            Entry::Icon(3, strings::text().tray_close.into(), crate::icons::CLOSE),
        ]);
        match self.show_menu(i, at, &entries) {
            Some(1) => self.perform(Action::OpenTrayApp(path.to_string())),
            Some(2) => desktop_items::reveal(std::path::Path::new(path)),
            Some(3) => self.perform(Action::CloseTrayApp(path.to_string())),
            Some(4) => {
                crate::tray_host::click(path, crate::tray_host::Click::Menu);
            }
            _ => {}
        }
        self.mark_desks_dirty();
    }

    fn show_menu(&self, i: usize, at: (i32, i32), entries: &[Entry]) -> Option<u32> {
        crate::menu::show_entries(self.menu_ctx(), self.desks[i].hwnd, at.0, at.1, entries)
    }

    /// A widget's menu: its style, the pieces it shows, its colour,
    /// background and tilt; editing the desktop; removing it.
    fn widget_menu(&mut self, i: usize, index: usize, at: (i32, i32)) {
        let Some(widget) = self.config.desktop.widgets.get(index).cloned() else {
            return;
        };
        let s = strings::text();
        let styles: &[&str] = WIDGET_STYLES
            .iter()
            .find(|(k, _)| *k == widget.kind)
            .map_or(&[], |(_, styles)| styles);
        let parts: &[(&str, bool)] = WIDGET_PARTS
            .iter()
            .find(|(k, _)| *k == widget.kind)
            .map_or(&[], |(_, parts)| parts);
        let mut entries = Vec::new();
        if styles.len() > 1 {
            entries.push(Entry::SubIcon(
                word("menu_style").into(),
                crate::icons::BRUSH,
                styles
                    .iter()
                    .enumerate()
                    .map(|(n, style)| {
                        Entry::Check(100 + n as u32, word(style).into(), widget.style == *style)
                    })
                    .collect(),
            ));
        }
        if !parts.is_empty() {
            entries.push(Entry::SubIcon(
                word("menu_show").into(),
                crate::icons::APPS,
                parts
                    .iter()
                    .enumerate()
                    .map(|(n, (part, _))| {
                        Entry::Check(200 + n as u32, word(part).into(), widget.shows(part))
                    })
                    .collect(),
            ));
        }
        entries.push(Entry::SubIcon(
            word("menu_color").into(),
            crate::icons::PALETTE,
            COLORS
                .iter()
                .enumerate()
                .map(|(n, c)| Entry::Check(300 + n as u32, word(c).into(), widget.color == *c))
                .collect(),
        ));
        entries.push(Entry::SubIcon(
            word("menu_background").into(),
            crate::icons::WALLPAPER,
            BACKGROUNDS
                .iter()
                .enumerate()
                .map(|(n, b)| Entry::Check(400 + n as u32, word(b).into(), widget.background == *b))
                .collect(),
        ));
        if matches!(widget.kind.as_str(), "clock" | "lyrics") {
            let mut fonts = vec![Entry::Check(
                600,
                word("font_theme").into(),
                widget.font.is_empty(),
            )];
            // Windows' picks and the fonts the user installed (ids 601…699).
            fonts.extend(
                crate::render::paint::faces()
                    .into_iter()
                    .take(99)
                    .enumerate()
                    .map(|(n, f)| {
                        let chosen = widget.font == f;
                        Entry::Check(601 + n as u32, f, chosen)
                    }),
            );
            entries.push(Entry::SubIcon(
                word("menu_font").into(),
                crate::icons::SORT_BY_ALPHA,
                fonts,
            ));
        }
        let drip = widget.kind == "music" && widget.style == "drip";
        if drip {
            entries.push(Entry::SubIcon(
                word("drip_rate").into(),
                crate::icons::WATER_DROP,
                crate::modules::drip::RATES
                    .iter()
                    .enumerate()
                    .map(|(n, rate)| {
                        Entry::Check(
                            700 + n as u32,
                            word(&format!("drip_{rate}")).into(),
                            widget.drip == *rate,
                        )
                    })
                    .collect(),
            ));
            if self.state.drip.level(widget.screen) > 0.0 {
                entries.push(Entry::Icon(
                    3,
                    word("drip_clean").into(),
                    crate::icons::CLEANING_SERVICES,
                ));
            }
        }
        entries.push(Entry::SubIcon(
            word("menu_tilt").into(),
            crate::icons::DEPLOYED_CODE,
            TILTS
                .iter()
                .enumerate()
                .map(|(n, (deg, key))| {
                    Entry::Check(
                        500 + n as u32,
                        word(key).into(),
                        (widget.tilt - deg).abs() < 0.5,
                    )
                })
                .collect(),
        ));
        entries.push(Entry::SubIcon(
            word("menu_tilt_y").into(),
            crate::icons::DEPLOYED_CODE,
            PITCHES
                .iter()
                .enumerate()
                .map(|(n, (deg, key))| {
                    Entry::Check(
                        800 + n as u32,
                        word(key).into(),
                        (widget.tilt_y - deg).abs() < 0.5,
                    )
                })
                .collect(),
        ));
        entries.push(Entry::Separator);
        entries.push(Entry::Icon(
            1,
            (if self.desk_editing {
                s.desk_done
            } else {
                s.desk_edit
            })
            .into(),
            crate::icons::BRUSH,
        ));
        if widget.kind == "notes" {
            entries.push(Entry::Icon(
                4,
                word("notes_folder").into(),
                crate::icons::FOLDER,
            ));
        }
        entries.push(Entry::Icon(2, s.desk_remove.into(), crate::icons::CLOSE));
        let Some(chosen) = self.show_menu(i, at, &entries) else {
            return;
        };
        match chosen {
            1 => self.perform(Action::Desk(Desk::Edit(!self.desk_editing))),
            2 => self.perform(Action::Desk(Desk::Remove(index))),
            3 => self.perform(Action::CleanDrip(widget.screen)),
            4 => self.perform(Action::Desk(Desk::NotesFolder)),
            n => {
                let Some(w) = self.config.desktop.widgets.get_mut(index) else {
                    return;
                };
                let k = (n % 100) as usize;
                match n / 100 {
                    1 => {
                        if let Some(style) = styles.get(k) {
                            w.style = (*style).to_string();
                            // Each style has its own designed size.
                            let (width, height) = widget_size(&w.kind, style);
                            w.width = width;
                            w.height = height;
                        }
                    }
                    2 => {
                        if let Some((part, _)) = parts.get(k) {
                            let on = w.shows(part);
                            w.set_part(part, !on);
                        }
                    }
                    3 => {
                        if let Some(c) = COLORS.get(k) {
                            w.color = (*c).to_string();
                        }
                    }
                    4 => {
                        if let Some(b) = BACKGROUNDS.get(k) {
                            w.background = (*b).to_string();
                        }
                    }
                    5 => {
                        if let Some((deg, _)) = TILTS.get(k) {
                            w.tilt = *deg;
                        }
                    }
                    8 => {
                        if let Some((deg, _)) = PITCHES.get(k) {
                            w.tilt_y = *deg;
                        }
                    }
                    7 => {
                        if let Some(rate) = crate::modules::drip::RATES.get(k) {
                            w.drip = (*rate).to_string();
                        }
                    }
                    6 => {
                        w.font = match k {
                            0 => String::new(),
                            k => crate::render::paint::faces()
                                .get(k - 1)
                                .cloned()
                                .unwrap_or_default(),
                        };
                    }
                    _ => return,
                }
                // A widget that grew may now sit on another: it moves aside.
                self.settle_after_resize(i, index);
                self.save_desktop();
                // Lyrics may have just been asked for.
                self.sync_lyrics();
                self.mark_desks_dirty();
            }
        }
    }

    /// The desktop's own menu: widgets, icons, the wallpaper and settings
    /// first, then Windows' (New, Paste, Display settings, Personalize…).
    fn desktop_menu(&mut self, i: usize, at: (i32, i32)) {
        let s = strings::text();
        let names: [&str; widgets::KINDS.len()] = [
            s.w_clock,
            s.w_music,
            word("lyrics"),
            s.w_calendar,
            s.w_notes,
            s.w_system,
            "Claude",
            word("visualizer"),
        ];
        let entries = vec![
            Entry::SubIcon(
                word("add_widget").into(),
                crate::icons::APPS,
                names
                    .iter()
                    .zip(WIDGET_GLYPHS)
                    .enumerate()
                    .map(|(n, (name, glyph))| Entry::Icon(600 + n as u32, (*name).into(), glyph))
                    .collect(),
            ),
            Entry::Icon(
                1,
                (if self.desk_editing {
                    s.desk_done
                } else {
                    s.desk_edit
                })
                .into(),
                crate::icons::BRUSH,
            ),
            Entry::Check(5, word("show_icons").into(), self.config.desktop.icons),
            Entry::Check(
                11,
                word("neon_frame").into(),
                self.config.appearance.neon_frame,
            ),
            self.organize_entry(),
            Entry::Separator,
            Entry::Icon(3, word("refresh").into(), crate::icons::CACHED),
            Entry::Icon(4, word("open_desktop_folder").into(), crate::icons::FOLDER),
            Entry::Icon(6, word("wallpapers").into(), crate::icons::WALLPAPER),
            Entry::Icon(12, word("live_wallpaper").into(), crate::icons::WALLPAPER),
            Entry::Icon(8, word("moon_settings").into(), crate::icons::SETTINGS),
        ];
        // With more than one arrangement of screens saved: copy this one.
        let mut entries = entries;
        if !self.config.desktop.live_wallpaper.is_empty()
            && let Some(at) = entries
                .iter()
                .position(|e| matches!(e, Entry::Icon(12, ..)))
        {
            entries.insert(
                at + 1,
                Entry::Icon(13, word("live_wallpaper_off").into(), crate::icons::CLOSE),
            );
        }
        let number = self.desk_number(i);
        if self.state.drip.level(number) > 0.0 {
            entries.insert(
                4,
                Entry::Icon(
                    10,
                    word("drip_clean").into(),
                    crate::icons::CLEANING_SERVICES,
                ),
            );
        }
        if self
            .config
            .desktop
            .layouts
            .keys()
            .any(|k| *k != self.config.desktop.layout_key)
        {
            entries.insert(
                entries.len() - 1,
                Entry::Icon(9, word("sync_layouts").into(), crate::icons::CACHED),
            );
        }
        let choice = crate::menu::show_shell(
            self.menu_ctx(),
            self.desks[i].hwnd,
            at.0,
            at.1,
            &crate::menu::ShellTarget::Background,
            &entries,
            true,
        );
        let crate::menu::ShellChoice::Ours(chosen) = choice else {
            // A new file or a paste shows in the folder within a moment.
            self.request_desk_items();
            return;
        };
        if self.organize(chosen) {
            return;
        }
        match chosen {
            n if (600..607).contains(&n) => {
                let kind = widgets::KINDS[(n - 600) as usize].to_string();
                self.perform(Action::Desk(Desk::Add(kind, number)));
            }
            1 => self.perform(Action::Desk(Desk::Edit(!self.desk_editing))),
            3 => {
                self.request_desk_items();
                self.wallpaper_changed(true);
            }
            4 => {
                if let Some(folder) = desktop_items::folders().into_iter().next() {
                    open_item(folder.to_string_lossy().to_string());
                }
            }
            5 => {
                let on = !self.config.desktop.icons;
                self.config.desktop.icons = on;
                self.save_config(|c| c.desktop.icons = on);
                self.request_desk_items();
                self.mark_desks_dirty();
            }
            6 => {
                self.perform(Action::ToggleLauncher);
                self.launcher.query = format!("{}wallpaper ", self.config.launcher.action_prefix);
                self.launcher.refresh(&self.state.apps, &self.config);
                self.mark_all_dirty();
            }
            8 => self.perform(Action::OpenSettings),
            9 => self.sync_layouts(),
            10 => self.perform(Action::CleanDrip(number)),
            11 => self.perform(Action::ToggleNeon),
            // An animated wallpaper: a GIF or a video, behind everything.
            12 => {
                let owner = windows::Win32::Foundation::HWND(self.desks[i].id() as *mut _);
                if let Some(path) = crate::picker::animation(owner, word("live_wallpaper"))
                    .filter(|p| crate::live_wallpaper::playable(p))
                {
                    self.config.desktop.live_wallpaper.clone_from(&path);
                    self.save_config(|c| c.desktop.live_wallpaper = path);
                    self.sync_live(true);
                    if self.live_blocked {
                        moon_shell::log::line(
                            "live wallpaper: saved; it plays once Wallpaper Engine closes",
                        );
                    }
                }
            }
            13 => {
                self.config.desktop.live_wallpaper.clear();
                self.save_config(|c| c.desktop.live_wallpaper.clear());
                self.sync_live(true);
            }
            _ => {}
        }
    }

    /// After a widget changed size from the inspector: on the screen it
    /// shows on, moved aside if it now touches another.
    fn settle_on_screen(&mut self, index: usize) {
        let Some(screen) = self.config.desktop.widgets.get(index).map(|w| w.screen) else {
            return;
        };
        if let Some(i) = (0..self.desks.len()).find(|&i| self.desk_number(i) == screen) {
            self.settle_after_resize(i, index);
        }
    }

    /// A widget that grew (a new style needs more room) and now touches
    /// another moves to the nearest free place.
    fn settle_after_resize(&mut self, i: usize, index: usize) {
        let Some(r) = self.config.desktop.widgets.get(index).map(|w| {
            let (bounds, safe) = self.widget_space(&self.desks[i]);
            widgets::rect_of(w, bounds, safe)
        }) else {
            return;
        };
        self.settle_widget(
            i,
            Drag {
                widget: index,
                grab: Grab::Move,
                from: (0.0, 0.0),
                start: r,
                moved: true,
            },
        );
    }

    /// After a move or resize: a widget that ended up on another moves to
    /// the nearest free place, if there is one. Resized, it stays as it was
    /// left: going back to its size was a limit (Moon, 2026-12-30).
    fn settle_widget(&mut self, i: usize, drag: Drag) {
        let (bounds, safe) = self.widget_space(&self.desks[i]);
        let number = self.desk_number(i);
        let others: Vec<Rect> = self
            .config
            .desktop
            .widgets
            .iter()
            .enumerate()
            // The visualizer goes behind the others: it is in nobody's way.
            .filter(|(n, w)| *n != drag.widget && w.screen == number && w.kind != "visualizer" && w.option("oculto") != "si" && w.edge().is_empty())
            .map(|(_, w)| widgets::rect_of(w, bounds, safe))
            .collect();
        let Some(widget) = self.config.desktop.widgets.get_mut(drag.widget) else {
            return;
        };
        let r = widgets::rect_of(widget, bounds, safe);
        if widget.kind == "visualizer" || !widgets::overlaps(r, &others) {
            return;
        }
        match drag.grab {
            Grab::Move => {
                if let Some(spot) = widgets::free_spot(r, safe, &others) {
                    widget.x = spot.x / bounds.w;
                    widget.y = spot.y / bounds.h;
                }
            }
            Grab::Resize => {}
        }
        self.desks[i].dirty = true;
    }

    pub(super) fn desk_perform(&mut self, action: Desk) {
        match action {
            Desk::Edit(on) => {
                if !self.config.desktop.enabled {
                    return;
                }
                // Moon: editing is done with Construir. Asked for here, it
                // opens; until it answers, the toolbar serves.
                if on && !self.desk_catalogue {
                    open_construir("--construir");
                } else if !on && self.desk_catalogue {
                    // Its strip saves and closes, and then ends the editing.
                    open_construir("--construir-fin");
                    return;
                }
                self.desk_told = None;
                self.finish_note();
                self.desk_editing = on;
                self.desk_focus = None;
                let ids = self.desk_ids();
                for desk in &mut self.desks {
                    desk.set_raised(on, &ids);
                    if !on {
                        // The edit frame must be painted away even when
                        // something "covers" the desktop and the usual draw
                        // would skip it: otherwise the toolbar stays on
                        // screen, still answering clicks.
                        desk.covered = false;
                        desk.dirty = true;
                    }
                }
                if on {
                    self.close_keyboard_drawers();
                } else {
                    self.save_desktop();
                }
            }
            Desk::Add(kind, screen) => {
                let style = WIDGET_STYLES
                    .iter()
                    .find(|(k, _)| *k == kind)
                    .and_then(|(_, styles)| styles.first())
                    .copied()
                    .unwrap_or_default();
                let (width, height) = widget_size(&kind, style);
                // New widgets cascade from the middle, so they never stack.
                let n = self
                    .config
                    .desktop
                    .widgets
                    .iter()
                    .filter(|w| w.screen == screen)
                    .count() as f32;
                let offset = (n % 6.0) * 0.03;
                let mut widget = Widget {
                    kind,
                    style: style.to_string(),
                    screen,
                    x: 0.35 + offset,
                    y: 0.25 + offset,
                    width,
                    height,
                    ..Widget::default()
                };
                // Never on top of another widget.
                if let Some(i) = (0..self.desks.len()).find(|&i| self.desk_number(i) == screen) {
                    let (bounds, safe) = self.widget_space(&self.desks[i]);
                    let others: Vec<Rect> = self
                        .config
                        .desktop
                        .widgets
                        .iter()
                        .filter(|w| w.screen == screen && w.option("oculto") != "si" && w.edge().is_empty())
                        .map(|w| widgets::rect_of(w, bounds, safe))
                        .collect();
                    if let Some(spot) =
                        widgets::free_spot(widgets::rect_of(&widget, bounds, safe), safe, &others)
                    {
                        widget.x = spot.x / bounds.w;
                        widget.y = spot.y / bounds.h;
                    }
                }
                self.config.desktop.widgets.push(widget);
                self.save_desktop();
            }
            Desk::Remove(index) => {
                if index < self.config.desktop.widgets.len() {
                    // Its note stays kept: any notes widget can open it.
                    self.keep_note(index);
                    self.state.notes.scroll.clear();
                    self.config.desktop.widgets.remove(index);
                    self.desk_focus = None;
                    self.desk_note = None;
                    self.save_desktop();
                }
            }
            Desk::Select(index) => {
                self.desk_focus = index.filter(|&i| i < self.config.desktop.widgets.len());
            }
            Desk::SetStyle(index, style) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    let (width, height) = widget_size(&w.kind, &style);
                    w.style = style;
                    w.width = width;
                    w.height = height;
                    self.settle_on_screen(index);
                    self.save_desktop();
                    self.sync_lyrics();
                }
            }
            Desk::SetColor(index, color) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.color = color;
                    self.save_desktop();
                }
            }
            Desk::SetBackground(index, background) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.background = background;
                    self.save_desktop();
                }
            }
            Desk::SetTilt(index, degrees) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.tilt = degrees as f32;
                    self.save_desktop();
                }
            }
            Desk::SetTiltY(index, degrees) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.tilt_y = degrees as f32;
                    self.save_desktop();
                }
            }
            Desk::SetFont(index, font) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.font = font;
                    self.save_desktop();
                }
            }
            Desk::TogglePart(index, part) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    let on = w.shows(&part);
                    w.set_part(&part, !on);
                    self.save_desktop();
                }
            }
            Desk::ResetSize(index) => {
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    let (width, height) = widget_size(&w.kind, &w.style);
                    w.width = width;
                    w.height = height;
                    self.settle_on_screen(index);
                    self.save_desktop();
                }
            }
            Desk::OpenNote(index, id) => {
                self.finish_note();
                self.keep_note(index);
                let Some(text) = self.state.notes.get(id).map(|n| n.text.clone()) else {
                    return;
                };
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.note = id;
                    w.text = text;
                }
                self.state.notes.scroll.remove(&index);
                self.save_desktop();
                self.perform(Action::Desk(Desk::WriteNote(index)));
            }
            Desk::NewNote(index) => {
                self.finish_note();
                self.keep_note(index);
                if let Some(w) = self.config.desktop.widgets.get_mut(index) {
                    w.note = 0;
                    w.text.clear();
                }
                self.save_desktop();
                self.perform(Action::Desk(Desk::WriteNote(index)));
            }
            Desk::DeleteNote(id) => {
                self.state.notes.remove(id);
                let mut shown = false;
                for w in &mut self.config.desktop.widgets {
                    if w.kind == "notes" && w.note == id {
                        w.note = 0;
                        w.text.clear();
                        shown = true;
                    }
                }
                if shown {
                    self.save_desktop();
                }
            }
            Desk::ScrollNotes(index, step) => {
                let Some(w) = self.config.desktop.widgets.get(index) else {
                    return;
                };
                let others = self
                    .state
                    .notes
                    .list
                    .iter()
                    .filter(|n| n.id != w.note)
                    .count();
                let reach = (others as f32 * (widgets::NOTE_CHIP + widgets::NOTE_GAP)
                    - (w.width - 80.0))
                    .max(0.0);
                let at = self.state.notes.scroll.entry(index).or_insert(0.0);
                *at = (*at + step as f32 * (widgets::NOTE_CHIP + widgets::NOTE_GAP))
                    .clamp(0.0, reach);
            }
            Desk::NotesFolder => {
                let folder = crate::notes::Notes::folder();
                let _ = std::fs::create_dir_all(&folder);
                let _ = std::process::Command::new("explorer.exe")
                    .arg(folder)
                    .spawn();
            }
            Desk::WriteNote(index) => {
                if self.desk_note == Some(index) {
                    return;
                }
                self.finish_note();
                let Some(widget) = self.config.desktop.widgets.get(index) else {
                    return;
                };
                let screen = widget.screen;
                let Some(i) = (0..self.desks.len()).find(|&i| self.desk_number(i) == screen) else {
                    return;
                };
                crate::modules::luna_widgets::va_a_escribir(&widget.kind);
                self.desk_note = Some(index);
                let desk = &mut self.desks[i];
                desk.set_activatable(true);
                // SAFETY: Takes the keyboard for our own window.
                unsafe {
                    let _ = SetForegroundWindow(desk.hwnd);
                }
            }
        }
        self.mark_desks_dirty();
    }

    /// Ends writing a note and keeps what was written.
    pub(super) fn finish_note(&mut self) {
        let Some(index) = self.desk_note.take() else {
            return;
        };
        self.keep_note(index);
        for desk in &mut self.desks {
            desk.set_activatable(false);
        }
        self.save_desktop();
        self.mark_desks_dirty();
    }

    /// A key while a note is being written; `true` if the note took it.
    pub(super) fn note_key(&mut self, vk: u16, ctrl: bool) -> bool {
        let Some(index) = self.desk_note else {
            return false;
        };
        let vk = VIRTUAL_KEY(vk);
        let Some(widget) = self.config.desktop.widgets.get_mut(index) else {
            self.desk_note = None;
            return false;
        };
        match vk {
            VK_ESCAPE => {
                self.finish_note();
                return true;
            }
            VK_BACK => {
                if ctrl {
                    // A whole word, as text boxes do.
                    let trimmed = widget.text.trim_end().len();
                    let cut = widget.text[..trimmed]
                        .rfind(char::is_whitespace)
                        .map_or(0, |at| at + 1);
                    widget.text.truncate(cut);
                } else {
                    widget.text.pop();
                }
            }
            VK_RETURN if crate::modules::luna_widgets::vivo(&widget.kind) => {
                let texto = std::mem::take(&mut widget.text);
                let kind = widget.kind.clone();
                crate::modules::luna_widgets::enviar(&kind, &texto);
                self.save_desktop();
                self.mark_desks_dirty();
                return true;
            }
            VK_RETURN => widget.text.push('\n'),
            VK_V if ctrl => {
                if let Some(pasted) = super::clipboard_text(self.control) {
                    widget.text.push_str(&pasted.replace("\r\n", "\n"));
                }
            }
            _ => return true,
        }
        self.keep_note(index);
        self.mark_desks_dirty();
        true
    }

    /// A typed character while a note is being written.
    pub(super) fn note_char(&mut self, c: char) -> bool {
        let Some(index) = self.desk_note else {
            return false;
        };
        if c.is_control() {
            return true;
        }
        if let Some(widget) = self.config.desktop.widgets.get_mut(index)
            && widget.text.chars().count() < 4000
        {
            widget.text.push(c);
        }
        self.keep_note(index);
        self.mark_desks_dirty();
        true
    }

    /// Keeps notes widget `index`'s text in the notes store (saved at once,
    /// so nothing written is lost), giving a new note its identity.
    pub(super) fn keep_note(&mut self, index: usize) {
        if let Some(w) = self.config.desktop.widgets.get_mut(index)
            && w.kind == "notes"
        {
            w.note = self.state.notes.keep(w.note, &w.text);
        }
    }

    /// Puts every notes widget's text in the notes store (at start: older
    /// widgets had their note only in themselves).
    pub(super) fn adopt_notes(&mut self) {
        let mut changed = false;
        for w in &mut self.config.desktop.widgets {
            if w.kind == "notes" {
                let id = self.state.notes.keep(w.note, &w.text);
                changed |= id != w.note;
                w.note = id;
            }
        }
        if changed {
            self.save_desktop();
        }
    }

    /// The wheel over the desktop: scrolls a notes widget's strip.
    pub(super) fn desk_wheel(&mut self, i: usize, x: i32, y: i32, delta: i32) {
        let desk = &self.desks[i];
        // Wheel coordinates are screen coordinates.
        let (lx, ly) = desk.to_logical(x - desk.rect.left, y - desk.rect.top);
        let target = desk
            .hits
            .iter()
            .rev()
            .find(|h| h.rect.contains(lx, ly) && matches!(h.kind, HitKind::Scroll(_)))
            .and_then(|h| match &h.kind {
                HitKind::Scroll(action) => Some(action.clone()),
                _ => None,
            });
        let step = if delta > 0 { 1 } else { -1 };
        match target {
            Some(Action::Desk(Desk::ScrollNotes(index, _))) => {
                self.perform(Action::Desk(Desk::ScrollNotes(index, -step)));
            }
            Some(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(_))) => {
                // Ruedita sobre el aro de canciones del disco (2026-12-17): abajo = las que faltan.
                self.perform(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarVinilo(-step)));
            }
            Some(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarLista(cual, _))) => {
                // Hacia abajo, las que siguen; hacia arriba, las que ya sonaron.
                self.perform(Action::LunaWidget(crate::modules::luna_widgets::Accion::GirarLista(cual, -step)));
            }
            Some(Action::VolumeStep(_)) => self.perform(Action::VolumeStep(step)),
            Some(a) => self.barra_rueda(&a, step),
            _ => {}
        }
    }

    // ---- Parche Luna: la barra musical (luna_explorar.rs) ------------------

    /// La pone, la acomoda o la quita según lo que suene y lo que estés haciendo.
    pub(super) fn barra_acomodar(&mut self) {
        use crate::modules::luna_widgets::luna_explorar as musica;
        let quiere = musica::barra_visible(self.state.media.as_ref(), self.escritorio_musica())
            && !self.desk_editing && !super::full_screen_app();
        let base = (0..self.desks.len()).find(|&i| self.desk_number(i) == 0).filter(|_| quiere);
        let Some(base) = base else {
            if self.barra.take().is_some() {
                musica::dejar_de_escribir();
            }
            return;
        };
        let desk = &self.desks[base];
        let (s, r) = (desk.scale, musica::lugar_barra(desk.work_area()));
        let px = |v: f32| (v * s).round() as i32;
        let (left, top) = (desk.rect.left + px(r.x), desk.rect.top + px(r.y));
        let rect = windows::Win32::Foundation::RECT { left, top, right: left + px(r.w), bottom: top + px(r.h) };
        let hecho = match &mut self.barra {
            Some(b) if b.rect == rect && b.monitor == desk.monitor => Ok(()),
            Some(b) => b.relocate(&self.gpu, rect, s),
            None => DesktopLayer::new(&self.gpu, desk.monitor, rect, s).map(|mut b| {
                b.encima();
                self.barra = Some(b);
            }),
        };
        if let Err(error) = hecho {
            moon_shell::log::line(&format!("barra musical: {error:#}"));
            self.barra = None;
        }
        if let Some(b) = &mut self.barra {
            b.dirty = true;
        }
    }

    pub(super) fn barra_es(&self, hwnd: isize) -> bool {
        self.barra.as_ref().is_some_and(|b| b.id() == hwnd)
    }

    pub(super) fn barra_dibujar(&mut self, now: Instant) {
        let Some(mut b) = self.barra.take() else { return };
        if b.dirty {
            b.dirty = false;
            let tokens = Tokens::for_scale(&self.config, b.scale);
            let (r, scale, pointer, pressed) = (b.bounds(), b.scale, b.pointer, b.pressed.is_some());
            let (palette, mut hits) = (self.theme.palette, Vec::new());
            let (config, state) = (&self.config, &self.state);
            let hecho = self.gpu.frame_clear(b.surface(), 96.0 * scale, |p| {
                let mut ui = Ui { p, pal: &palette, t: &tokens, config, state, hits: &mut hits, pointer, pressed, now,
                    layer: palette.surface_container };
                crate::modules::luna_widgets::luna_explorar::dibujar_barra(&mut ui, r);
            });
            if let Err(error) = hecho {
                moon_shell::log::line(&format!("barra musical: {error:#}"));
            }
            b.hits = hits;
            b.dirty |= crate::modules::luna_widgets::cambiando();
        }
        self.barra = Some(b);
    }

    fn barra_puntero(&mut self) {
        let Some(b) = &mut self.barra else { return };
        let mut p = POINT::default();
        // SAFETY: Out-pointer is a valid local.
        if unsafe { GetCursorPos(&mut p) }.is_err() {
            return;
        }
        let r = b.rect;
        let dentro = (p.x >= r.left && p.x < r.right && p.y >= r.top && p.y < r.bottom)
            .then(|| b.to_logical(p.x - r.left, p.y - r.top));
        let sobre = |p: Option<(f32, f32)>| p.and_then(|(x, y)| b.hits.iter().rposition(|h| h.rect.contains(x, y)));
        if sobre(b.pointer) != sobre(dentro) {
            b.dirty = true;
        }
        b.pointer = dentro;
    }

    fn barra_en(&self, x: f32, y: f32) -> Option<HitKind> {
        self.barra.as_ref()?.hits.iter().rev().find(|h| h.rect.contains(x, y)).map(|h| h.kind.clone())
    }

    pub(super) fn barra_raton(&mut self, evento: &super::Event) {
        use super::Event;
        const CAPA: usize = usize::MAX; // no es ninguno de los escritorios
        let Some(b) = &mut self.barra else { return };
        match *evento {
            Event::MouseMove { x, y, .. } => {
                let (lx, ly) = b.to_logical(x, y);
                let arrastra = crate::modules::luna_widgets::deslizando().lock().ok().and_then(|d| *d);
                if let Some((CAPA, drag)) = arrastra {
                    b.pointer = Some((lx, ly));
                    b.dirty = true;
                    self.slide(drag, lx, ly);
                } else {
                    self.barra_puntero();
                }
            }
            Event::MouseDown { x, y, right: false, .. } => {
                let (lx, ly) = b.to_logical(x, y);
                (b.pointer, b.dirty) = (Some((lx, ly)), true);
                let rect = b.hits.iter().rev().find(|h| h.rect.contains(lx, ly)).map(|h| h.rect);
                match self.barra_en(lx, ly) {
                    Some(HitKind::HSlider(slider)) => {
                        let drag = crate::screen::Drag { rect: rect.unwrap_or_default(), slider, horizontal: true };
                        if let Ok(mut d) = crate::modules::luna_widgets::deslizando().lock() {
                            *d = Some((CAPA, drag));
                        }
                        self.slide(drag, lx, ly);
                    }
                    Some(HitKind::Click(accion)) => if let Some(b) = &mut self.barra {
                        b.pressed = Some(accion);
                    },
                    _ => {}
                }
            }
            Event::MouseUp { x, y, right: false, .. } => {
                let (lx, ly) = b.to_logical(x, y);
                let apretado = b.pressed.take();
                b.dirty = true;
                let arrastra = crate::modules::luna_widgets::deslizando().lock().ok().and_then(|mut d| d.take());
                if let Some((_, drag)) = arrastra {
                    if drag.slider == crate::ui::Slider::MediaSeek
                        && let Some(track) = &self.state.media
                        && !track.can_seek
                        && crate::modules::luna_widgets::es_sona(&track.app)
                    {
                        crate::modules::luna_widgets::ir_sona(((lx - drag.rect.x) / drag.rect.w).clamp(0.0, 1.0));
                    }
                } else if let (Some(a), Some(HitKind::Click(suelto))) = (apretado, self.barra_en(lx, ly))
                    && a == suelto
                {
                    self.perform(a);
                }
            }
            Event::Wheel { x, y, delta, .. } => {
                let (lx, ly) = b.to_logical(x - b.rect.left, y - b.rect.top);
                let objetivo = b.hits.iter().rev().find_map(|h| match &h.kind {
                    HitKind::Scroll(a) if h.rect.contains(lx, ly) => Some(a.clone()),
                    _ => None,
                });
                if let Some(a) = objetivo {
                    self.barra_rueda(&a, if delta > 0 { 1 } else { -1 });
                }
            }
            _ => {}
        }
    }

    fn barra_rueda(&mut self, objetivo: &Action, step: i32) {
        use crate::modules::luna_widgets::Accion;
        match objetivo {
            Action::LunaWidget(Accion::Explorar(orden, _)) if orden == "rueda" => {
                self.perform(Action::LunaWidget(Accion::Explorar("rueda".into(), (-step).to_string())));
            }
            Action::VolumeStep(_) => self.perform(Action::VolumeStep(step)),
            Action::AppVolumeStep(id, _) => self.perform(Action::AppVolumeStep(*id, step)),
            _ => {}
        }
    }

    /// Tras un clic del buscador: la ventana donde está toma el teclado solo mientras se escribe, y lo suelta después.
    pub(super) fn barra_teclado(&mut self) {
        let escribe = crate::modules::luna_widgets::luna_explorar::escribiendo();
        let en_escritorio = self.barra.is_none();
        let musica = self.config.desktop.widgets.iter().find(|w| w.kind == "music" && w.style == "luna_disco").map(|w| w.screen);
        let i = (0..self.desks.len()).find(|&i| Some(self.desk_number(i)) == musica);
        let capa = match &mut self.barra {
            Some(b) => Some(b),
            None => i.and_then(|i| self.desks.get_mut(i)),
        };
        if escribe && en_escritorio && self.desk_note.is_some() {
            return;
        }
        if let Some(capa) = capa {
            capa.set_activatable(escribe);
            capa.dirty = true;
            if escribe {
                // SAFETY: Takes the keyboard for our own window.
                unsafe {
                    let _ = SetForegroundWindow(capa.hwnd);
                }
            }
        }
    }

    /// Writes the widgets to `shell.json`.
    pub(super) fn save_desktop(&mut self) {
        let widgets = self.config.desktop.widgets.clone();
        self.save_config(|c| c.desktop.widgets = widgets);
    }
}

/// Moon: Construir lives in the settings program.
fn open_construir(arg: &str) {
    if let Some(path) = super::settings_exe()
        && let Err(error) = std::process::Command::new(path).arg(arg).spawn()
    {
        moon_shell::log::line(&format!("could not open Construir: {error}"));
    }
}

/// Opens a desktop item (or a folder, or a settings page) as Explorer
/// would, off the UI thread: some take a moment to start.
pub(super) fn open_item(id: String) {
    let _ = thread::Builder::new().name("open".into()).spawn(move || {
        // SAFETY: COM for this worker thread only.
        let _ = unsafe {
            windows::Win32::System::Com::CoInitializeEx(
                None,
                windows::Win32::System::Com::COINIT_APARTMENTTHREADED,
            )
        };
        desktop_items::open(&id);
    });
}
