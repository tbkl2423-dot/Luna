//! Moon: each desktop widget's own motion (2026-12-21): how it comes in, how
//! it moves while it is there, how fast its own animation runs and how much
//! the music moves it. The user picks them in Construir; they are kept in
//! `Widget::options` (`entra`, `entra_ms`, `mueve`, `velocidad`,
//! `intensidad`, `reaccion`).

use std::{
    cell::Cell,
    collections::HashMap,
    f32::consts::TAU,
    sync::{Mutex, OnceLock},
    time::{Duration, Instant},
};

use norbanner_config::Widget;
use norbanner_shell::spectrum::Frame;

thread_local! {
    /// Speed and reaction to sound of the widget being drawn.
    static NOW_DRAWING: Cell<(f32, f32)> = const { Cell::new((1.0, 1.0)) };
}

/// When the desktop's own animations began.
pub fn start() -> Instant {
    static START: OnceLock<Instant> = OnceLock::new();
    *START.get_or_init(Instant::now)
}

fn share(widget: &Widget, key: &str, max: f32) -> f32 {
    widget
        .number(key)
        .map_or(1.0, |v| (v / 100.0).clamp(0.0, max))
}

pub fn enter_widget(widget: &Widget) {
    NOW_DRAWING.set((
        share(widget, "velocidad", 4.0),
        share(widget, "reaccion", 3.0),
    ));
}

pub fn leave_widget() {
    NOW_DRAWING.set((1.0, 1.0));
}

/// How fast the widget being drawn runs its animation (1 = as designed).
pub fn speed() -> f32 {
    NOW_DRAWING.get().0
}

/// The sound as the widget being drawn feels it.
pub fn sound(mut frame: Frame) -> Frame {
    let feels = NOW_DRAWING.get().1;
    frame.level = (frame.level * feels).min(1.0);
    frame.beat = (frame.beat * feels).min(1.0);
    for band in &mut frame.bands {
        *band = (*band * feels).min(1.0);
    }
    frame
}

/// The moment the widget lives in: time passes at its own speed.
pub fn own_now(widget: &Widget, now: Instant) -> Instant {
    let speed = share(widget, "velocidad", 4.0);
    start() + now.saturating_duration_since(start()).mul_f32(speed)
}

/// Where a widget is this frame, from its place.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Motion {
    pub dx: f32,
    pub dy: f32,
    pub turn: f32,
    pub scale: f32,
    pub opacity: f32,
}

const STILL: Motion = Motion {
    dx: 0.0,
    dy: 0.0,
    turn: 0.0,
    scale: 1.0,
    opacity: 1.0,
};

/// The way in, at `t` (0 just appeared – 1 in its place).
fn coming_in(way: &str, t: f32, strength: f32) -> Motion {
    let left = (1.0 - t.clamp(0.0, 1.0)).powi(3);
    let far = 90.0 * left * strength;
    let mut m = Motion {
        opacity: 1.0 - left,
        ..STILL
    };
    match way {
        "aparecer" => {}
        "crecer" => m.scale = 1.0 - 0.6 * left,
        "encoger" => m.scale = 1.0 + 0.6 * left,
        "subir" => m.dy = far,
        "bajar" => m.dy = -far,
        "izquierda" => m.dx = -far,
        "derecha" => m.dx = far,
        "girar" => {
            m.turn = -120.0 * left * strength;
            m.scale = 1.0 - 0.5 * left;
        }
        _ => return STILL,
    }
    m
}

/// The movement it keeps, at `time` seconds of its own.
fn staying(way: &str, time: f32, strength: f32, beat: f32, index: usize) -> Motion {
    // Each widget a little out of step with the others.
    let turn = (time / 4.0 + index as f32 * 0.17) * TAU;
    let mut m = STILL;
    match way {
        "flotar" => m.dy = turn.sin() * 8.0 * strength,
        "respirar" => m.scale = 1.0 + turn.sin() * 0.025 * strength,
        "mecer" => m.turn = turn.sin() * 2.5 * strength,
        "vagar" => {
            m.dx = turn.sin() * 9.0 * strength;
            m.dy = (turn * 0.7).cos() * 6.0 * strength;
        }
        "desvanecer" => {
            m.opacity = 1.0 - (0.5 - turn.cos() * 0.5) * (0.5 * strength).min(0.9);
        }
        "latir" => m.scale = 1.0 + beat.clamp(0.0, 1.0) * 0.05 * strength,
        _ => {}
    }
    m
}

type Seen = HashMap<(u32, usize), (String, Instant, Instant)>;

fn seen() -> &'static Mutex<Seen> {
    static SEEN: OnceLock<Mutex<Seen>> = OnceLock::new();
    SEEN.get_or_init(|| Mutex::new(HashMap::new()))
}

fn length(widget: &Widget) -> f32 {
    widget.number("entra_ms").unwrap_or(600.0).clamp(50.0, 5000.0)
}

/// The motion of the widget drawn as number `index`.
pub fn of(widget: &Widget, index: usize, now: Instant, beat: f32) -> Motion {
    let strength = share(widget, "intensidad", 3.0);
    let way = widget.option("entra");
    let mut m = STILL;
    if !way.is_empty()
        && let Ok(mut seen) = seen().lock()
    {
        // Another widget in this place, or another way in: it starts again.
        let what = format!("{}/{}/{way}/{}", widget.kind, widget.style, length(widget));
        let entry = seen
            .entry((widget.screen, index))
            .or_insert_with(|| (what.clone(), now, now));
        if entry.0 != what || now.saturating_duration_since(entry.2) > Duration::from_secs(5) {
            *entry = (what, now, now);
        }
        entry.2 = now;
        let ms = now.saturating_duration_since(entry.1).as_secs_f32() * 1000.0;
        m = coming_in(way, ms / length(widget), strength);
    }
    let way = widget.option("mueve");
    if !way.is_empty() {
        let time = own_now(widget, now)
            .saturating_duration_since(start())
            .as_secs_f32();
        let beat = beat * share(widget, "reaccion", 3.0);
        let s = staying(way, time, strength, beat, index);
        m.dx += s.dx;
        m.dy += s.dy;
        m.turn += s.turn;
        m.scale *= s.scale;
        m.opacity *= s.opacity;
    }
    m
}

/// Whether some widget needs frames for its own motion.
pub fn moving(widgets: &[Widget], playing: bool) -> bool {
    let now = Instant::now();
    widgets.iter().enumerate().any(|(i, w)| {
        let stays = match w.option("mueve") {
            "" => false,
            "latir" => playing,
            _ => share(w, "velocidad", 4.0) > 0.0,
        };
        stays
            || (!w.option("entra").is_empty()
                && seen().lock().is_ok_and(|seen| {
                    seen.get(&(w.screen, i)).is_some_and(|(_, since, _)| {
                        now.saturating_duration_since(*since).as_secs_f32() * 1000.0
                            < length(w) + 100.0
                    })
                }))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_way_in_ends_in_its_place_and_every_movement_stays_near() {
        for way in [
            "aparecer", "crecer", "encoger", "subir", "bajar", "izquierda", "derecha", "girar",
        ] {
            assert_ne!(coming_in(way, 0.0, 1.0), STILL, "{way}");
            assert_eq!(coming_in(way, 1.0, 1.0), STILL, "{way}");
        }
        for way in ["flotar", "respirar", "mecer", "vagar", "desvanecer", "latir"] {
            let all: Vec<Motion> = (0..80)
                .map(|t| staying(way, t as f32 / 10.0, 1.0, 1.0, 0))
                .collect();
            assert!(all.iter().any(|m| *m != STILL), "{way}");
            assert!(all.iter().all(|m| m.dx.abs() < 20.0
                && m.dy.abs() < 20.0
                && m.turn.abs() < 10.0
                && (0.9..1.1).contains(&m.scale)
                && m.opacity > 0.05));
        }
    }

    #[test]
    fn a_widget_feels_the_sound_and_the_time_its_own_way() {
        let mut w = Widget::default();
        w.options.insert("velocidad".into(), "0".into());
        w.options.insert("reaccion".into(), "50".into());
        let later = start() + Duration::from_secs(10);
        assert_eq!(own_now(&w, later), start());
        enter_widget(&w);
        let mut frame = Frame::default();
        frame.level = 0.8;
        assert!((sound(frame).level - 0.4).abs() < 0.001);
        assert_eq!(speed(), 0.0);
        leave_widget();
        assert_eq!(speed(), 1.0);
        assert!(!moving(std::slice::from_ref(&w), true));
        w.options.insert("mueve".into(), "latir".into());
        assert!(moving(std::slice::from_ref(&w), true));
        assert!(!moving(std::slice::from_ref(&w), false));
    }
}
