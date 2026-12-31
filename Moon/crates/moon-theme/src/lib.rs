//! Material You colours for the shell.
//!
//! A source colour (picked from the wallpaper, Windows' accent colour or a
//! fixed value) becomes a full Material 3 scheme: surfaces, containers and
//! the primary/secondary/tertiary roles with their "on" colours. Everything
//! the shell draws picks a role from [`Palette`], never a literal colour, so
//! changing the wallpaper recolours the whole shell.

use material_colors::{
    color::Rgb, dynamic_color::Variant as McVariant, image::extract_color, scheme::Scheme,
    theme::ThemeBuilder,
};
use serde::{Deserialize, Serialize};

/// A straight (non-premultiplied) RGBA colour, each channel in 0–1.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Color {
    pub r: f32,
    pub g: f32,
    pub b: f32,
    pub a: f32,
}

impl Color {
    #[must_use]
    pub const fn rgba(r: f32, g: f32, b: f32, a: f32) -> Self {
        Self { r, g, b, a }
    }

    #[must_use]
    pub fn from_u32(rgb: u32) -> Self {
        Self::rgba(
            ((rgb >> 16) & 0xff) as f32 / 255.0,
            ((rgb >> 8) & 0xff) as f32 / 255.0,
            (rgb & 0xff) as f32 / 255.0,
            1.0,
        )
    }

    fn from_rgb(rgb: Rgb) -> Self {
        Self::rgba(
            f32::from(rgb.red) / 255.0,
            f32::from(rgb.green) / 255.0,
            f32::from(rgb.blue) / 255.0,
            1.0,
        )
    }

    #[must_use]
    pub fn with_alpha(self, a: f32) -> Self {
        Self { a, ..self }
    }

    /// Mixes `amount` of `other` into this colour.
    #[must_use]
    pub fn mix(self, other: Self, amount: f32) -> Self {
        let l = |a: f32, b: f32| a + (b - a) * amount;
        Self::rgba(
            l(self.r, other.r),
            l(self.g, other.g),
            l(self.b, other.b),
            l(self.a, other.a),
        )
    }

    /// Material state layer: `layer` drawn over this colour at `opacity`.
    #[must_use]
    pub fn state(self, layer: Self, opacity: f32) -> Self {
        let a = self.a;
        self.mix(layer.with_alpha(a), opacity)
    }

    #[must_use]
    pub fn hex(self) -> String {
        let c = |v: f32| (v.clamp(0.0, 1.0) * 255.0).round() as u8;
        format!("{:02x}{:02x}{:02x}", c(self.r), c(self.g), c(self.b))
    }
}

/// The Material 3 colour roles the shell uses.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Palette {
    pub primary: Color,
    pub on_primary: Color,
    pub primary_container: Color,
    pub on_primary_container: Color,
    pub secondary: Color,
    pub on_secondary: Color,
    pub secondary_container: Color,
    pub on_secondary_container: Color,
    pub tertiary: Color,
    pub on_tertiary: Color,
    pub tertiary_container: Color,
    pub on_tertiary_container: Color,
    pub error: Color,
    pub on_error: Color,
    pub error_container: Color,
    pub on_error_container: Color,
    pub surface: Color,
    pub surface_dim: Color,
    pub surface_bright: Color,
    pub surface_container_lowest: Color,
    pub surface_container_low: Color,
    pub surface_container: Color,
    pub surface_container_high: Color,
    pub surface_container_highest: Color,
    pub on_surface: Color,
    pub on_surface_variant: Color,
    pub outline: Color,
    pub outline_variant: Color,
    pub inverse_surface: Color,
    pub inverse_on_surface: Color,
    pub inverse_primary: Color,
    pub shadow: Color,
    pub scrim: Color,
}

impl Palette {
    fn from_scheme(s: &Scheme) -> Self {
        let c = Color::from_rgb;
        Self {
            primary: c(s.primary),
            on_primary: c(s.on_primary),
            primary_container: c(s.primary_container),
            on_primary_container: c(s.on_primary_container),
            secondary: c(s.secondary),
            on_secondary: c(s.on_secondary),
            secondary_container: c(s.secondary_container),
            on_secondary_container: c(s.on_secondary_container),
            tertiary: c(s.tertiary),
            on_tertiary: c(s.on_tertiary),
            tertiary_container: c(s.tertiary_container),
            on_tertiary_container: c(s.on_tertiary_container),
            error: c(s.error),
            on_error: c(s.on_error),
            error_container: c(s.error_container),
            on_error_container: c(s.on_error_container),
            surface: c(s.surface),
            surface_dim: c(s.surface_dim),
            surface_bright: c(s.surface_bright),
            surface_container_lowest: c(s.surface_container_lowest),
            surface_container_low: c(s.surface_container_low),
            surface_container: c(s.surface_container),
            surface_container_high: c(s.surface_container_high),
            surface_container_highest: c(s.surface_container_highest),
            on_surface: c(s.on_surface),
            on_surface_variant: c(s.on_surface_variant),
            outline: c(s.outline),
            outline_variant: c(s.outline_variant),
            inverse_surface: c(s.inverse_surface),
            inverse_on_surface: c(s.inverse_on_surface),
            inverse_primary: c(s.inverse_primary),
            shadow: c(s.shadow),
            scrim: c(s.scrim),
        }
    }
}

/// How the scheme spreads the source colour over the roles.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Variant {
    #[default]
    TonalSpot,
    Vibrant,
    Expressive,
    Neutral,
    Monochrome,
    Fidelity,
    Content,
    Rainbow,
    FruitSalad,
    /// Moon: the wallpaper's most striking colours as they are, see [`Llamativos`].
    Llamativos,
}

impl Variant {
    pub const ALL: [Self; 10] = [
        Self::TonalSpot,
        Self::Vibrant,
        Self::Expressive,
        Self::Neutral,
        Self::Monochrome,
        Self::Fidelity,
        Self::Content,
        Self::Rainbow,
        Self::FruitSalad,
        Self::Llamativos,
    ];

    const fn material(self) -> McVariant {
        match self {
            Self::TonalSpot => McVariant::TonalSpot,
            Self::Vibrant | Self::Llamativos => McVariant::Vibrant,
            Self::Expressive => McVariant::Expressive,
            Self::Neutral => McVariant::Neutral,
            Self::Monochrome => McVariant::Monochrome,
            Self::Fidelity => McVariant::Fidelity,
            Self::Content => McVariant::Content,
            Self::Rainbow => McVariant::Rainbow,
            Self::FruitSalad => McVariant::FruitSalad,
        }
    }

    #[must_use]
    pub const fn id(self) -> &'static str {
        match self {
            Self::TonalSpot => "tonalSpot",
            Self::Vibrant => "vibrant",
            Self::Expressive => "expressive",
            Self::Neutral => "neutral",
            Self::Monochrome => "monochrome",
            Self::Fidelity => "fidelity",
            Self::Content => "content",
            Self::Rainbow => "rainbow",
            Self::FruitSalad => "fruitSalad",
            Self::Llamativos => "llamativos",
        }
    }
}

/// A resolved colour theme.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Theme {
    pub source: Color,
    pub dark: bool,
    pub variant: Variant,
    pub palette: Palette,
}

impl Theme {
    /// Builds the scheme for `source` (0xRRGGBB).
    #[must_use]
    pub fn from_source(source: u32, dark: bool, variant: Variant) -> Self {
        let theme = ThemeBuilder::with_source(Rgb::from_u32(source))
            .variant(variant.material())
            .build();
        let scheme = if dark {
            &theme.schemes.dark
        } else {
            &theme.schemes.light
        };
        Self {
            source: Color::from_u32(source),
            dark,
            variant,
            palette: Palette::from_scheme(scheme),
        }
    }
}

/// Moon, 2026-12-30: "los colores deben ser los mas llamativos del wallpaper, en este caso rojo, blanco y negro". Material
/// You mixes every colour of the picture into one and mutes it (a red, white and black wallpaper gave peach and olive);
/// here each one is taken as it is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Llamativos {
    /// Material You's own pick, for the other variants.
    pub fuente: u32,
    /// The most striking colour; `None` in a picture without colour.
    pub vivo: Option<u32>,
    /// Another one, of a clearly different hue, when it stands out nearly as much.
    pub segundo: Option<u32>,
    pub claro: u32,
    pub oscuro: u32,
}

impl Llamativos {
    /// Among `pixels` (0xRRGGBB each), as in [`source_from_pixels`].
    #[must_use]
    pub fn de(pixels: &[u32]) -> Option<Self> {
        const TONOS: usize = 24;
        let fuente = source_from_pixels(pixels)?;
        let mut por_luz = pixels.to_vec();
        por_luz.sort_by(|a, b| luminancia(Color::from_u32(*a)).total_cmp(&luminancia(Color::from_u32(*b))));
        let punta = (pixels.len() / 25).max(1);
        // How much each hue calls the eye: its pixels, counted by how far from grey they are.
        let tono = |p: u32| ((matiz(p) * TONOS as f32) as usize).min(TONOS - 1);
        let mut peso = [0.0_f32; TONOS];
        let mut con_color = 0;
        for &p in pixels.iter().filter(|&&p| chroma(p) > 60) {
            peso[tono(p)] += (chroma(p) as f32 / 255.0).powi(2);
            con_color += 1;
        }
        let junto = |i: usize| peso[(i + TONOS - 1) % TONOS] + peso[i] + peso[(i + 1) % TONOS];
        let lejos = |a: usize, b: usize| {
            let d = a.abs_diff(b);
            d.min(TONOS - d)
        };
        let mejor = |vale: &dyn Fn(usize) -> bool| {
            (0..TONOS).filter(|&i| vale(i)).max_by(|&a, &b| junto(a).total_cmp(&junto(b)))
        };
        // The most vivid pixels of that hue: their edges are washed out.
        let color = |i: usize| {
            let mut suyos: Vec<u32> = pixels.iter().copied().filter(|&p| chroma(p) > 60 && lejos(tono(p), i) <= 1).collect();
            suyos.sort_by_key(|&p| std::cmp::Reverse(chroma(p)));
            suyos.truncate((suyos.len() / 3).max(1));
            promedio(&suyos)
        };
        let primero = (con_color * 200 >= pixels.len()).then(|| mejor(&|_| true)).flatten();
        let otro = primero.and_then(|i| mejor(&|j| lejos(i, j) >= 4).filter(|&j| junto(j) >= junto(i) * 0.35));
        Some(Self {
            fuente,
            vivo: primero.map(color),
            segundo: otro.map(color),
            claro: promedio(&por_luz[por_luz.len() - punta..]),
            oscuro: promedio(&por_luz[..punta]),
        })
    }

    /// From a single colour (the accent, a fixed one).
    #[must_use]
    pub fn de_uno(rgb: u32) -> Self {
        Self { fuente: rgb, vivo: Some(rgb), segundo: None, claro: 0xff_ff_ff, oscuro: 0 }
    }
}

fn promedio(pixels: &[u32]) -> u32 {
    let n = (pixels.len() as u64).max(1);
    let canal = |d: u32| (pixels.iter().map(|p| u64::from((p >> d) & 0xff)).sum::<u64>() / n) as u32;
    (canal(16) << 16) | (canal(8) << 8) | canal(0)
}

/// A 0xRRGGBB colour's hue, 0-1.
fn matiz(p: u32) -> f32 {
    let (r, g, b) = (((p >> 16) & 0xff) as f32, ((p >> 8) & 0xff) as f32, (p & 0xff) as f32);
    let (max, min) = (r.max(g).max(b), r.min(g).min(b));
    let d = (max - min).max(1.0);
    let h = if max == r {
        (g - b) / d
    } else if max == g {
        2.0 + (b - r) / d
    } else {
        4.0 + (r - g) / d
    };
    (h / 6.0).rem_euclid(1.0)
}

/// WCAG's relative luminance.
#[must_use]
pub fn luminancia(c: Color) -> f32 {
    let l = |v: f32| if v <= 0.040_45 { v / 12.92 } else { ((v + 0.055) / 1.055).powf(2.4) };
    0.2126 * l(c.r) + 0.7152 * l(c.g) + 0.0722 * l(c.b)
}

/// WCAG's contrast between two luminances, 1-21.
#[must_use]
pub fn contraste(a: f32, b: f32) -> f32 {
    (a.max(b) + 0.05) / (a.min(b) + 0.05)
}

const BLANCO: Color = Color::rgba(1.0, 1.0, 1.0, 1.0);
const NEGRO: Color = Color::rgba(0.0, 0.0, 0.0, 1.0);

/// `c`, taken towards white or black only as far as it needs to stand out over `fondo`.
fn que_se_note(c: Color, fondo: Color, minimo: f32) -> Color {
    let l = luminancia(fondo);
    let hacia = if l < 0.18 { BLANCO } else { NEGRO };
    (0..=20)
        .map(|k| c.mix(hacia, k as f32 / 20.0))
        .find(|c| contraste(luminancia(*c), l) >= minimo)
        .unwrap_or(hacia)
}

fn encima(c: Color) -> Color {
    let l = luminancia(c);
    if contraste(1.0, l) >= contraste(l, 0.0) { BLANCO } else { NEGRO }
}

impl Theme {
    /// The scheme for a wallpaper's colours: with [`Variant::Llamativos`] its own, with the rest Material You's.
    #[must_use]
    pub fn del_fondo(l: Llamativos, dark: bool, variant: Variant) -> Self {
        let mut theme = Self::from_source(l.fuente, dark, variant);
        if variant != Variant::Llamativos {
            return theme;
        }
        // Black and white of the picture, never too grey to read with.
        let (claro, oscuro) = (Color::from_u32(l.claro), Color::from_u32(l.oscuro));
        let claro = (0..=20).map(|k| claro.mix(BLANCO, k as f32 / 20.0)).find(|c| luminancia(*c) >= 0.80).unwrap_or(BLANCO);
        let oscuro = (0..=20).map(|k| oscuro.mix(NEGRO, k as f32 / 20.0)).find(|c| luminancia(*c) <= 0.012).unwrap_or(NEGRO);
        let (fondo, tinta) = if dark { (oscuro, claro) } else { (claro, oscuro) };
        let vivo = l.vivo.map_or(tinta, |c| que_se_note(Color::from_u32(c), fondo, 3.0));
        let segundo = l.segundo.map_or(tinta, |c| que_se_note(Color::from_u32(c), fondo, 3.0));
        let capa = |k: f32| fondo.mix(tinta, k);
        let caja = |c: Color| fondo.mix(c, if dark { 0.45 } else { 0.30 });
        let p = &mut theme.palette;
        theme.source = Color::from_u32(l.vivo.unwrap_or(l.fuente));
        (p.primary, p.on_primary) = (vivo, encima(vivo));
        (p.secondary, p.on_secondary) = (tinta, encima(tinta));
        (p.tertiary, p.on_tertiary) = (segundo, encima(segundo));
        for (c, lleno, texto) in [
            (vivo, &mut p.primary_container, &mut p.on_primary_container),
            (tinta, &mut p.secondary_container, &mut p.on_secondary_container),
            (segundo, &mut p.tertiary_container, &mut p.on_tertiary_container),
        ] {
            *lleno = caja(c);
            *texto = encima(*lleno);
        }
        (p.surface, p.surface_dim, p.surface_bright) = (fondo, fondo, capa(0.16));
        p.surface_container_lowest = fondo;
        p.surface_container_low = capa(0.04);
        p.surface_container = capa(0.06);
        p.surface_container_high = capa(0.10);
        p.surface_container_highest = capa(0.14);
        (p.on_surface, p.on_surface_variant) = (tinta, capa(0.90));
        (p.outline, p.outline_variant) = (capa(0.50), capa(0.25));
        (p.inverse_surface, p.inverse_on_surface) = (tinta, fondo);
        p.inverse_primary = l.vivo.map_or(fondo, |c| que_se_note(Color::from_u32(c), tinta, 3.0));
        theme
    }
}

impl Default for Theme {
    fn default() -> Self {
        // Caelestia's signature blue, used until a wallpaper is read.
        Self::from_source(DEFAULT_SOURCE, true, Variant::TonalSpot)
    }
}

pub const DEFAULT_SOURCE: u32 = 0x9c_cb_fb;

/// The most suitable source colour among `pixels` (0xRRGGBB each).
/// Downscale the image to about 128×128 first: quantising takes time in
/// proportion to the pixel count.
#[must_use]
pub fn source_from_pixels(pixels: &[u32]) -> Option<u32> {
    if pixels.is_empty() {
        return None;
    }
    // A picture that is mostly pale (a wallpaper with a white sky) would
    // give a washed-out scheme: when enough pixels carry colour, pick
    // among those, as Material You scores colours by how much they stand
    // out and not only by how many pixels they take.
    let colourful: Vec<u32> = pixels.iter().copied().filter(|&p| chroma(p) > 38).collect();
    let pick: &[u32] = if colourful.len() * 10 >= pixels.len() {
        &colourful
    } else {
        pixels
    };
    let rgb: Vec<Rgb> = pick.iter().map(|&p| Rgb::from_u32(p)).collect();
    Some(extract_color(&rgb).as_u32())
}

/// How far a 0xRRGGBB colour is from grey, in 0-255 steps.
fn chroma(p: u32) -> u32 {
    let (r, g, b) = ((p >> 16) & 0xff, (p >> 8) & 0xff, p & 0xff);
    r.max(g).max(b) - r.min(g).min(b)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dark_scheme_has_dark_surface_and_light_text() {
        let theme = Theme::from_source(0x4285f4, true, Variant::TonalSpot);
        let p = theme.palette;
        assert!(p.surface.r + p.surface.g + p.surface.b < 0.6);
        assert!(p.on_surface.r + p.on_surface.g + p.on_surface.b > 2.0);
    }

    #[test]
    fn light_scheme_is_light() {
        let theme = Theme::from_source(0x4285f4, false, Variant::Vibrant);
        let p = theme.palette;
        assert!(p.surface.r + p.surface.g + p.surface.b > 2.4);
    }

    /// The user's wallpaper: grey and white, a yellow light, black, and red splashes in a small part.
    fn rojo_blanco_y_negro() -> Vec<u32> {
        let mut pixels = vec![0xb8_b4_b0u32; 6400];
        for (c, n) in [(0xff_f8_f2, 1500), (0x02_00_02, 1100), (0xd0_10_18, 420), (0x80_08_10, 180), (0xe8_dc_a0, 400)] {
            pixels.extend(std::iter::repeat_n(c, n));
        }
        pixels
    }

    #[test]
    fn toma_los_colores_mas_llamativos_del_fondo() {
        let l = Llamativos::de(&rojo_blanco_y_negro()).expect("hay pixeles");
        let vivo = l.vivo.expect("tiene rojo");
        assert!(vivo >> 16 > 0xb0 && (vivo >> 8) & 0xff < 0x30 && vivo & 0xff < 0x30, "{vivo:06x}");
        assert_eq!(l.segundo, None, "el amarillo claro no es un segundo color");
        for dark in [true, false] {
            let p = Theme::del_fondo(l, dark, Variant::Llamativos).palette;
            assert!(p.primary.r > 0.6 && p.primary.g < 0.25 && p.primary.b < 0.25, "{}", p.primary.hex());
            let (fondo, tinta) = (luminancia(p.surface), luminancia(p.on_surface));
            assert!(if dark { fondo < 0.02 && tinta > 0.7 } else { tinta < 0.02 && fondo > 0.7 });
            // Every pair that is drawn one over the other can be read.
            for (a, b, minimo) in [(p.on_surface, p.surface, 7.0), (p.on_surface_variant, p.surface, 4.5), (p.primary, p.surface, 3.0),
                (p.on_primary, p.primary, 4.5), (p.on_primary_container, p.primary_container, 4.5),
                (p.on_secondary, p.secondary, 4.5), (p.on_surface, p.surface_container_highest, 4.5)] {
                assert!(contraste(luminancia(a), luminancia(b)) >= minimo, "{} sobre {}", a.hex(), b.hex());
            }
        }
    }

    #[test]
    fn un_fondo_de_dos_colores_da_los_dos_y_uno_gris_ninguno() {
        let mut pixels = vec![0x10_20_e0u32; 500];
        pixels.extend(std::iter::repeat_n(0xf0_80_10u32, 400));
        let l = Llamativos::de(&pixels).expect("hay pixeles");
        assert!(l.vivo.is_some() && l.segundo.is_some());
        let gris = Llamativos::de(&vec![0x77_77_77; 400]).expect("hay pixeles");
        assert_eq!((gris.vivo, gris.segundo), (None, None));
        let p = Theme::del_fondo(gris, true, Variant::Llamativos).palette;
        assert!(contraste(luminancia(p.primary), luminancia(p.surface)) > 7.0);
        assert!(Llamativos::de(&[]).is_none());
    }

    #[test]
    fn picks_dominant_colour() {
        let mut pixels = vec![0x20_40_d0u32; 900];
        pixels.extend(std::iter::repeat_n(0xff_ff_ffu32, 100));
        let source = source_from_pixels(&pixels).unwrap_or_default();
        let blue = source & 0xff;
        let red = source >> 16;
        assert!(blue > red, "{source:06x}");
    }

    #[test]
    fn a_pale_picture_keeps_its_colour() {
        // Mostly pale, with a real colour in a tenth of it (a wallpaper
        // with a white sky and pink blossoms).
        let mut pixels = vec![0xff_ff_ffu32; 900];
        pixels.extend(std::iter::repeat_n(0xe0_70_a0u32, 100));
        let source = source_from_pixels(&pixels).unwrap_or_default();
        let (red, green) = (source >> 16, (source >> 8) & 0xff);
        assert!(red > green, "{source:06x}");
    }
}
