//! Moon · Construir, del lado del shell (2026-12-22, usuario: "no salen los diseños de los widgets, las fuentes no salen
//! como son, esta barra no la pude editar"): las vistas previas las dibuja el mismo código que pinta el escritorio, así
//! que son iguales a lo que va a quedar; y las dos barras se eligen tocándolas.
//!
//! La tira deja lo que quiere ver en `disenos.json` y manda `desktop designs`; aquí se dibuja y queda en `disenos.bin`:
//! el número del pedido (u32), cuántas fotos (u32) y, por cada una, ancho y alto (u32) y sus píxeles BGRA. Una foto que
//! no se pudo hacer lleva 0 × 0.

use std::{
    path::PathBuf,
    sync::{
        Arc, OnceLock,
        atomic::{AtomicU32, Ordering},
    },
    time::{Duration, Instant},
};

use moon_config::{Config, UserButton, Widget};
use moon_core::{
    geom::Rect,
    lyrics::{Line, Word},
};
use moon_shell::icons::IconImage;
use moon_theme::{Color, Palette};
use serde::Deserialize;

use super::App;
use crate::{
    media::Track,
    modules::widgets::{self, DeskExtras, DeskView},
    render::{
        Gpu,
        paint::{TextStyle, usar_letra},
    },
    state::{LyricsView, SystemState},
    tokens::Tokens,
    ui::Ui,
};

/// Las fotos no son de ninguna pantalla: así sus animaciones no se mezclan con las del escritorio.
const PANTALLA: u32 = 990;
const MAXIMO: usize = 40;

#[derive(Deserialize)]
struct Pedido {
    id: u32,
    fotos: Vec<Foto>,
}

#[derive(Deserialize)]
#[serde(default)]
struct Foto {
    /// Lo que se dibuja, en un escritorio de `w` × `h`.
    widgets: Vec<Widget>,
    w: f32,
    h: f32,
    /// En lugar de piezas: un texto con esta letra ("" = la de Moon).
    letra: Option<String>,
    /// O el botón de la barra, con este diseño.
    boton: Option<UserButton>,
    texto: String,
    /// Cuántos píxeles mide la foto a lo ancho.
    ancho: u32,
    /// Sobre el fondo tal cual, no el desenfocado del vidrio.
    nitido: bool,
}

impl Default for Foto {
    fn default() -> Self {
        Self { widgets: Vec::new(), w: 320.0, h: 180.0, letra: None, boton: None, texto: String::new(), ancho: 280, nitido: false }
    }
}

fn carpeta() -> PathBuf {
    PathBuf::from(std::env::var_os("LOCALAPPDATA").unwrap_or_default()).join("Norbanner")
}

/// Estas llevan su propio estado (historial, fondo líquido, letra que se exporta): una foto lo cambiaría.
fn se_puede(w: &Widget) -> bool {
    !matches!(w.style.as_str(), "luna_disco" | "luna_genero" | "liquido") && w.kind != "claude"
}

/// La pieza quieta, en la pantalla de las fotos.
fn quieta(mut w: Widget) -> Widget {
    w.screen = PANTALLA;
    for k in ["entra", "mueve"] {
        w.options.remove(k);
    }
    if w.kind == "luna_control" {
        // Los otros dos salen de una orilla; por dentro son iguales.
        w.style = String::new();
    }
    w
}

/// Una portada de mentira: un degradado con un sol.
fn portada() -> Arc<IconImage> {
    static PORTADA: OnceLock<Arc<IconImage>> = OnceLock::new();
    PORTADA
        .get_or_init(|| {
            const L: usize = 160;
            let mut bgra = Vec::with_capacity(L * L * 4);
            for y in 0..L {
                for x in 0..L {
                    let (fx, fy) = (x as f32 / L as f32, y as f32 / L as f32);
                    let sol = (fx - 0.64).hypot(fy - 0.36) < 0.2;
                    let (r, g, b) = if sol {
                        (255.0, 214.0, 150.0)
                    } else {
                        (90.0 + 150.0 * fy, 60.0 + 40.0 * fx, 190.0 - 70.0 * fy)
                    };
                    bgra.extend([b as u8, g as u8, r as u8, 255]);
                }
            }
            Arc::new(IconImage { width: L as u32, height: L as u32, bgra })
        })
        .clone()
}

/// Tres renglones ya empezados: el de en medio es el que suena.
fn letra_de_muestra(track: &Track, ahora: Instant) -> Option<LyricsView> {
    let va = track.timeline?.position_at(ahora);
    let renglon = |texto: &str, at: Duration| Line { at, text: texto.to_string(), words: Vec::new() };
    let hace = |ms: u64| va.saturating_sub(Duration::from_millis(ms));
    let mut suena = renglon("La que suena ahora", hace(2000));
    suena.words = [(hace(2000), 3), (hace(1400), 7), (hace(150), 13), (va + Duration::from_millis(900), 18)]
        .into_iter()
        .map(|(at, end)| Word { at, end })
        .collect();
    Some(LyricsView {
        lines: Arc::new(vec![
            renglon("La línea que ya pasó", va.saturating_sub(Duration::from_secs(6))),
            suena,
            renglon("Y la que sigue", va + Duration::from_secs(3)),
        ]),
        current: Some(1),
        previous: Some(0),
        changed: ahora.checked_sub(Duration::from_secs(2)).unwrap_or(ahora),
        words: 3,
        previous_words: 0,
        word_changed: ahora.checked_sub(Duration::from_millis(150)).unwrap_or(ahora),
        offset_ms: 0,
        offset_changed: None,
    })
}

fn sonido_de_muestra() -> moon_shell::spectrum::Frame {
    let mut f = moon_shell::spectrum::Frame { level: 0.6, beat: 0.5, ..Default::default() };
    for (i, b) in f.bands.iter_mut().enumerate() {
        let i = i as f32;
        *b = 0.2 + 0.7 * ((i * 0.9).sin() * (i * 0.37).cos()).abs();
    }
    for (i, v) in f.wave.iter_mut().enumerate() {
        let i = i as f32;
        *v = (i * 0.11).sin() * 0.55 + (i * 0.31).sin() * 0.25;
    }
    for (i, n) in f.chroma.iter_mut().enumerate() {
        *n = if i % 4 == 0 { 0.8 } else { 0.25 };
    }
    f
}

/// El fondo de ahora sin desenfocar: lo deja Luna al diseñar (`luna_disenos.fondo`: 960 × 540, BGRA).
fn fondo_nitido() -> Option<IconImage> {
    let bgra = std::fs::read(carpeta().join("luna_disenos.fondo")).ok()?;
    (bgra.len() == 960 * 540 * 4).then_some(IconImage { width: 960, height: 540, bgra })
}

/// Dibuja una foto: su ancho, su alto y sus píxeles.
fn una_foto(
    gpu: &Gpu,
    state: &SystemState,
    config: &Config,
    colores: (Palette, Palette, bool),
    foto: &Foto,
    ahora: Instant,
) -> anyhow::Result<(u32, u32, Vec<u8>)> {
    let (w, h) = (foto.w.clamp(40.0, 8000.0), foto.h.clamp(20.0, 8000.0));
    let ancho = foto.ancho.clamp(40, 960);
    let escala = ancho as f32 / w;
    let alto = ((h * escala).round() as u32).clamp(10, 960);
    let palette = colores.0;
    let bounds = Rect::new(0.0, 0.0, w, h);
    if let Some(letra) = &foto.letra {
        usar_letra(letra);
        let pixeles = gpu.picture(ancho, alto, 96.0 * escala, |p| {
            p.rect(bounds, 0.0, Color::rgba(1.0, 1.0, 1.0, 1.0));
            let mut estilo = TextStyle::new(h * 0.52).weight(500.0).face(letra);
            let (tw, _) = p.measure(&foto.texto, estilo);
            if tw > w - 16.0 {
                estilo = TextStyle::new(h * 0.52 * (w - 16.0) / tw).weight(500.0).face(letra);
            }
            p.text(&foto.texto, Rect::new(8.0, 0.0, w - 8.0, h), estilo, Color::rgba(0.086, 0.075, 0.11, 1.0));
        })?;
        return Ok((ancho, alto, pixeles));
    }
    // Sin marco ni barra: la pieza queda donde la foto dice, no donde cabría en el escritorio.
    let mut config = config.clone();
    config.border.thickness = 0.0;
    config.bar.persistent = false;
    config.desktop.wallpaper = false;
    if let Some(boton) = &foto.boton {
        config.bar.user_button = boton.clone();
    }
    let piezas: Vec<Widget> = foto.widgets.iter().filter(|w| se_puede(w)).cloned().map(quieta).collect();
    let tokens = Tokens::for_scale(&config, 1.0);
    let mut hits = Vec::new();
    let nitido = foto.nitido.then(fondo_nitido).flatten();
    let pixeles = gpu.picture(ancho, alto, 96.0 * escala, |p| {
        p.rect(bounds, 0.0, palette.surface);
        if let Some(image) = &nitido {
            // La clave cambia con la imagen: con otro fondo no sale el de antes.
            let suma = image.bgra.iter().step_by(4099).fold(0_u64, |a, b| a.wrapping_mul(31).wrapping_add(u64::from(*b)));
            p.image(crate::state::image_key(&format!("fondo-nitido:{suma}")), image, bounds, 0.0);
        } else if let Some((generation, image)) = &state.backdrop {
            let key = crate::state::image_key(&format!("desk-glass:{generation}"));
            p.image(key, image, bounds, 0.0);
        }
        let mut ui = Ui {
            p,
            pal: &palette,
            t: &tokens,
            config: &config,
            state,
            hits: &mut hits,
            pointer: None,
            pressed: false,
            now: ahora,
            layer: palette.surface_container,
        };
        if foto.boton.is_some() {
            let lado = h * 0.72;
            crate::modules::bar::user_button(&mut ui, bounds.centered(lado, lado));
            return;
        }
        widgets::draw(
            &mut ui,
            bounds,
            &piezas,
            DeskView { screen: PANTALLA, ..DeskView::default() },
            DeskExtras {
                live: true,
                icons: &[],
                fences: &[],
                band: None,
                dragged: None,
                hover: None,
                hover_left: None,
                slots: &[],
                targets: &[],
                drop_fence: None,
                drop_fade: 0.0,
                palettes: colores,
            },
        );
    })?;
    Ok((ancho, alto, pixeles))
}

impl App {
    /// Contesta el pedido que dejó la tira.
    pub(super) fn dibujar_disenos(&mut self) {
        let Ok(texto) = std::fs::read_to_string(carpeta().join("disenos.json")) else {
            return;
        };
        let pedido: Pedido = match serde_json::from_str(&texto) {
            Ok(p) => p,
            Err(error) => {
                moon_shell::log::line(&format!("Construir: disenos.json: {error}"));
                return;
            }
        };
        let ahora = Instant::now();
        // Con una canción de verdad se usa esa; si no, una de muestra, solo mientras se dibuja.
        let suena = self.state.media.is_some();
        let muestra = Track::de_muestra(Some(portada()));
        let letra = letra_de_muestra(&muestra, ahora);
        let habia = (
            self.state.media.take(),
            self.state.lyrics.take(),
            std::mem::replace(&mut self.state.spectrum, sonido_de_muestra()),
            std::mem::take(&mut self.state.drip),
            self.state.cover_color,
        );
        self.state.media = if suena { habia.0.clone() } else { Some(muestra.clone()) };
        if !suena {
            self.state.cover_color = Some(self.theme.palette.primary);
        }
        let mut salida = Vec::new();
        let fotos = &pedido.fotos[..pedido.fotos.len().min(MAXIMO)];
        salida.extend(pedido.id.to_le_bytes());
        salida.extend((fotos.len() as u32).to_le_bytes());
        for foto in fotos {
            // La letra va con la canción de muestra: la de verdad puede no tener.
            let con_letra = foto.widgets.iter().any(|w| w.kind == "lyrics");
            let antes = con_letra.then(|| self.state.media.replace(muestra.clone()));
            self.state.lyrics = if con_letra { letra.clone() } else { None };
            let colores = (self.theme.palette, self.theme_other.palette, self.theme.dark);
            let hecha = una_foto(&self.gpu, &self.state, &self.config, colores, foto, ahora);
            if let Some(media) = antes {
                self.state.media = media;
            }
            match hecha {
                Ok((w, h, pixeles)) => {
                    salida.extend(w.to_le_bytes());
                    salida.extend(h.to_le_bytes());
                    salida.extend(pixeles);
                }
                Err(error) => {
                    moon_shell::log::line(&format!("Construir: vista previa: {error:#}"));
                    salida.extend([0; 8]);
                }
            }
        }
        (
            self.state.media,
            self.state.lyrics,
            self.state.spectrum,
            self.state.drip,
            self.state.cover_color,
        ) = habia;
        // Entero o nada: la tira no lee uno a medias.
        let (nuevo, listo) = (carpeta().join("disenos.tmp"), carpeta().join("disenos.bin"));
        if let Err(error) = std::fs::write(&nuevo, salida).and_then(|()| std::fs::rename(&nuevo, &listo)) {
            moon_shell::log::line(&format!("Construir: disenos.bin: {error}"));
        }
    }

    /// La barra que se está cambiando en Construir se queda a la vista.
    pub(super) fn poner_zona(&mut self, zona: &str) {
        self.obra_zona = if zona == "none" { String::new() } else { zona.to_string() };
        self.hover(Instant::now());
        self.mark_all_dirty();
    }

    /// Construyendo: la barra que está en ese punto de la pantalla `i`.
    pub(super) fn zona_en(&self, i: usize, (x, y): (f32, f32)) -> Option<&'static str> {
        if !self.desk_catalogue || !self.desk_editing {
            return None;
        }
        let screen = &self.screens[i];
        let a_la_vista = (self.config.bar.persistent && !screen.bar_covered) || screen.bar_hovered;
        (a_la_vista && screen.over_bar(x, y, self.config.bar.side)).then_some("barra")
    }

    /// Un clic en una de las barras, construyendo, la elige. `true` si así fue.
    pub(super) fn elegir_zona(&mut self, i: usize, punto: (f32, f32)) -> bool {
        static VEZ: AtomicU32 = AtomicU32::new(0);
        let Some(zona) = self.zona_en(i, punto) else {
            return false;
        };
        self.desk_focus = None;
        self.desk_told = Some(None);
        let vez = VEZ.fetch_add(1, Ordering::Relaxed) + 1;
        let _ = std::fs::write(
            carpeta().join("luna_construir.json"),
            format!("{{\"foco\":null,\"zona\":\"{zona}\",\"vez\":{vez}}}"),
        );
        self.poner_zona(zona);
        self.mark_desks_dirty();
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moon_theme::{Theme, Variant};

    fn dibuja(state: &SystemState, gpu: &Gpu, foto: &Foto) -> (u32, u32, Vec<u8>) {
        let tema = |dark| Theme::from_source(0x6a_2cf5, dark, Variant::Vibrant).palette;
        una_foto(gpu, state, &Config::default(), (tema(true), tema(false), true), foto, Instant::now()).expect("la foto")
    }

    fn estado() -> SystemState {
        let track = Track::de_muestra(Some(portada()));
        SystemState {
            lyrics: letra_de_muestra(&track, Instant::now()),
            media: Some(track),
            spectrum: sonido_de_muestra(),
            ..SystemState::default()
        }
    }

    /// Con `MOON_FOTOS=<carpeta>` deja ahí las fotos (`.bmp`) para verlas.
    fn guardar(nombre: &str, (w, h, bgra): &(u32, u32, Vec<u8>)) {
        let Some(carpeta) = std::env::var_os("MOON_FOTOS") else { return };
        let mut bmp = b"BM".to_vec();
        for n in [54 + bgra.len() as u32, 0, 54, 40, *w, (*h as i32).wrapping_neg() as u32, 1 | (32 << 16), 0, bgra.len() as u32, 0, 0, 0, 0] {
            bmp.extend(n.to_le_bytes());
        }
        bmp.extend(bgra);
        std::fs::write(PathBuf::from(carpeta).join(format!("{nombre}.bmp")), bmp).expect("guardar la foto");
    }

    #[test]
    fn cada_diseno_sale_distinto_de_un_fondo_vacio() {
        let Ok(gpu) = Gpu::new() else { return };
        let state = estado();
        let vacia = dibuja(&state, &gpu, &Foto { ancho: 280, ..Foto::default() }).2;
        for (kind, styles) in moon_config::WIDGET_STYLES {
            for style in *styles {
                let (w, h) = moon_config::widget_size(kind, style);
                let widget = Widget { kind: (*kind).into(), style: (*style).into(), width: w, height: h, ..Widget::default() };
                if !se_puede(&widget) {
                    continue;
                }
                // La foto guarda la forma 14:9 de las tarjetas de la tira, con la pieza en medio.
                let alto = (h + 32.0).max((w + 32.0) * 9.0 / 14.0);
                let ancho = alto * 14.0 / 9.0;
                let widget = Widget { x: (1.0 - w / ancho) / 2.0, y: (1.0 - h / alto) / 2.0, background: "none".into(), ..widget };
                let foto = Foto { widgets: vec![widget], w: ancho, h: alto, ..Foto::default() };
                let hecha = dibuja(&state, &gpu, &foto);
                guardar(&format!("{kind}-{style}"), &hecha);
                assert_ne!(hecha.2, vacia, "{kind}/{style} salió vacío");
            }
        }
    }

    #[test]
    fn el_boton_de_la_barra_sale_con_su_diseno() {
        // SAFETY: COM solo para este hilo de prueba; el logo de Moon se lee con WIC.
        let _ = unsafe { windows::Win32::System::Com::CoInitializeEx(None, windows::Win32::System::Com::COINIT_APARTMENTTHREADED) };
        let Ok(gpu) = Gpu::new() else { return };
        let state = SystemState { avatar: Some(portada()), logo: Some(portada()), ..SystemState::default() };
        let mut vistas = std::collections::HashSet::new();
        for picture in ["photo", "logo", "image", "power"] {
            for shape in ["round", "soft", "square", "none"] {
                for ring in [true, false] {
                    let boton = UserButton { picture: picture.into(), shape: shape.into(), ring, beat: false, ..UserButton::default() };
                    let foto = Foto { boton: Some(boton), w: 112.0, h: 72.0, ancho: 320, ..Foto::default() };
                    let hecha = dibuja(&state, &gpu, &foto);
                    guardar(&format!("boton-{picture}-{shape}-{}", if ring { "aro" } else { "solo" }), &hecha);
                    // Tu foto y tu imagen son aquí la misma; sin forma no hay aro.
                    if picture != "image" && (shape != "none" || !ring) {
                        assert!(vistas.insert(hecha.2), "{picture}/{shape}/{ring} salió igual que otro");
                    }
                }
            }
        }
    }

    /// Sin límite de tamaño: chica se dibuja completa y sus botones quedan donde se ven.
    #[test]
    fn una_pieza_muy_chica_sale_completa_con_sus_botones_en_su_lugar() {
        let Ok(gpu) = Gpu::new() else { return };
        let (state, config) = (estado(), Config::default());
        let tokens = Tokens::for_scale(&config, 1.0);
        let tema = |dark| Theme::from_source(0x6a_2cf5, dark, Variant::Vibrant).palette;
        let colores = (tema(true), tema(false), true);
        let bounds = Rect::new(0.0, 0.0, 1920.0, 1080.0);
        for (kind, style) in [("luna_apps", ""), ("luna_habitos", ""), ("luna_musica", ""), ("music", "crystal")] {
            for lado in [90.0, 1500.0] {
                let pieza = Widget { kind: kind.into(), style: style.into(), x: 0.2, y: 0.2, width: lado, height: lado, ..Widget::default() };
                let mut hits = Vec::new();
                let mut placed = Vec::new();
                gpu.picture(1920, 1080, 96.0, |p| {
                    let mut ui = Ui {
                        p, pal: &colores.0, t: &tokens, config: &config, state: &state, hits: &mut hits, pointer: None, pressed: false,
                        now: Instant::now(), layer: colores.0.surface_container,
                    };
                    placed = widgets::draw(&mut ui, bounds, &[pieza], DeskView::default(), DeskExtras {
                        live: true, icons: &[], fences: &[], band: None, dragged: None, hover: None, hover_left: None, slots: &[],
                        targets: &[], drop_fence: None, drop_fade: 0.0, palettes: colores,
                    });
                }).expect("foto");
                let caja = placed[0].1;
                let de_mas = lado * 0.04;  // un renglón sobresale un poco también en su tamaño normal
                assert_eq!((caja.w, caja.h), (lado, lado), "{kind}");
                for h in &hits {
                    let r = h.rect;
                    assert!(r.x >= caja.x - de_mas && r.y >= caja.y - de_mas && r.right() <= caja.right() + de_mas && r.bottom() <= caja.bottom() + de_mas,
                            "{kind} de {lado}: {r:?} se sale de {caja:?}");
                }
            }
        }
    }

    /// Un escritorio entero sobre un fondo, para verlo sin tocar la pantalla: `MOON_FONDO` (BGRA de 1920×1080 en crudo),
    /// `MOON_WIDGETS` (JSON) y `MOON_FOTOS`.
    #[test]
    fn un_escritorio_entero_sobre_su_fondo() {
        let (Some(fondo), Some(piezas)) = (std::env::var_os("MOON_FONDO"), std::env::var_os("MOON_WIDGETS")) else { return };
        let bgra = std::fs::read(fondo).expect("fondo");
        let piezas: Vec<Widget> = serde_json::from_slice(&std::fs::read(piezas).expect("widgets")).expect("json");
        let (w, h) = (1920_u32, 1080_u32);
        let pixeles: Vec<u32> = bgra.chunks_exact(4).step_by(97).map(|p| u32::from(p[2]) << 16 | u32::from(p[1]) << 8 | u32::from(p[0])).collect();
        let l = moon_theme::Llamativos::de(&pixeles).expect("colores");
        let tema = |oscuro| moon_theme::Theme::del_fondo(l, oscuro, moon_theme::Variant::Llamativos).palette;
        let colores = (tema(true), tema(false), true);
        let mut state = estado();
        state.media = None;
        state.backdrop = Some((1, Arc::new(IconImage { width: w, height: h, bgra })));
        let mut config = Config::default();
        config.border.thickness = 0.0;
        config.bar.persistent = false;
        config.desktop.wallpaper = false;
        let tokens = Tokens::for_scale(&config, 1.0);
        let gpu = Gpu::new().expect("gpu");
        let bounds = Rect::new(0.0, 0.0, w as f32, h as f32);
        let mut hits = Vec::new();
        for _ in 0..2 {
            hits.clear();
            let foto = gpu.picture(w, h, 96.0, |p| {
                if let Some((_, image)) = &state.backdrop {
                    p.image(crate::state::image_key("escritorio-entero"), image, bounds, 0.0);
                }
                let mut ui = Ui {
                    p, pal: &colores.0, t: &tokens, config: &config, state: &state, hits: &mut hits, pointer: None, pressed: false,
                    now: Instant::now(), layer: colores.0.surface_container,
                };
                widgets::draw(&mut ui, bounds, &piezas, DeskView::default(), DeskExtras {
                    live: true, icons: &[], fences: &[], band: None, dragged: None, hover: None, hover_left: None, slots: &[],
                    targets: &[], drop_fence: None, drop_fade: 0.0, palettes: colores,
                });
            }).expect("foto");
            guardar("escritorio", &(w, h, foto));
            std::thread::sleep(std::time::Duration::from_millis(1500));
        }
    }

    #[test]
    fn una_letra_de_windows_que_no_esta_en_la_lista_corta_si_se_usa() {
        let Ok(gpu) = Gpu::new() else { return };
        let state = SystemState::default();
        let foto = |letra: &str| dibuja(&state, &gpu, &Foto {
            letra: Some(letra.into()), texto: "Moon 12:45".into(), w: 260.0, h: 48.0, ..Foto::default()
        });
        let (tema, courier) = (foto(""), foto("Courier New"));
        guardar("letra-tema", &tema);
        guardar("letra-courier", &courier);
        assert_ne!(tema.2, courier.2);
    }
}
