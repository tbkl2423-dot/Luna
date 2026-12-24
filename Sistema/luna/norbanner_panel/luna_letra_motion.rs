//! Edits de motion graphics YA RENDERIZADOS para las favoritas de Apple Music (2026-12-18).
//!
//! Usuario: "sin Moon, lo tienes que crear tú por tu cuenta, luego lo pones forzado en Moon... pon el edit
//! ya preestablecido para que Luna solo ponga la canción de fondo y el edit esté como fondo, así le exigimos menos a
//! Luna" y "si se puede que el disco interactúe con los edits".
//!
//! Luna (luna/ediciones) renderiza un video por favorita y escribe en %LOCALAPPDATA%\Norbanner\luna_letra_motion.json
//! {"ediciones": {"título\tartista": {"video", "eventos", "acento"}}}. Aquí no se dibuja letra: solo se elige el video
//! (lo pone el fondo animado sincronizado con Apple Music) y se leen sus golpes para que el disco reaccione: tiembla y
//! se le enciende un aro del color del edit cuando entra cada palabra. Las que no son favoritas siguen igual.
use super::datos;
use moon_theme::Color;
use std::sync::Mutex;

pub(super) const MARCA: &str = "ediciones_video_favoritas_v1";

/// Igual que `recetas.clave` en Python: solo letras y números, en minúsculas.
pub(super) fn clave(texto: &str) -> String {
    texto.chars().flat_map(char::to_lowercase).filter(|c| c.is_alphanumeric()).collect()
}

/// Apple Music a veces manda "Artista — Álbum" en el artista.
fn solo_artista(artista: &str) -> &str {
    artista.split(" — ").next().unwrap_or(artista).trim()
}

fn entrada(titulo: &str, artista: &str) -> Option<serde_json::Value> {
    let (t, a) = (clave(titulo), clave(solo_artista(artista)));
    if t.is_empty() {
        return None;
    }
    let v = datos("luna_letra_motion.json");
    let e = v.get("ediciones")?;
    e.get(format!("{t}\t{a}")).or_else(|| e.get(&t)).cloned()
}

/// El video del edit de la canción, si es favorita y ya está renderizado.
pub(super) fn video(titulo: &str, artista: &str) -> Option<String> {
    std::hint::black_box(MARCA);
    let e = entrada(titulo, artista)?;
    let ruta = e.get("video")?.as_str()?;
    std::path::Path::new(ruta).is_file().then(|| ruta.to_owned())
}

/// El video de la canción que Sona ya guardó en esta PC (2026-12-23, luna/sona.py).
pub(super) fn video_sona(titulo: &str, artista: &str) -> Option<String> {
    let v = datos("luna_videos_sona.json");
    let ruta = v.get(format!("{}\t{}", clave(titulo), clave(solo_artista(artista))))?.as_str()?;
    std::path::Path::new(ruta).is_file().then(|| ruta.to_owned())
}

struct Golpes {
    ruta: String,
    lista: Vec<(f32, f32)>,
    acento: Color,
}

static GOLPES: Mutex<Option<Golpes>> = Mutex::new(None);

fn color_hex(texto: &str) -> Option<Color> {
    let h = texto.trim().trim_start_matches('#');
    if h.len() != 6 {
        return None;
    }
    let canal = |k: usize| u8::from_str_radix(&h[k..k + 2], 16).ok().map(|v| f32::from(v) / 255.0);
    Some(Color::rgba(canal(0)?, canal(2)?, canal(4)?, 1.0))
}

/// Suma de golpes recientes (cada uno se apaga en `vida` s), como `motor.energia` en Python.
pub(super) fn energia(lista: &[(f32, f32)], t: f32, vida: f32) -> f32 {
    let desde = lista.partition_point(|g| g.0 < t - vida * 4.0);
    lista[desde..].iter().take_while(|g| g.0 <= t)
        .map(|&(tg, f)| f * (-(t - tg) / vida).exp()).sum::<f32>().min(1.5)
}

/// (energía 0..1.5, color del edit) en el segundo `posicion` de la canción.
pub(super) fn reaccion(titulo: &str, artista: &str, posicion: f32) -> Option<(f32, Color)> {
    let e = entrada(titulo, artista)?;
    let ruta = e.get("eventos")?.as_str()?.to_owned();
    let mut cache = GOLPES.lock().ok()?;
    if cache.as_ref().is_none_or(|g| g.ruta != ruta) {
        let v: serde_json::Value = serde_json::from_slice(&std::fs::read(&ruta).ok()?).ok()?;
        let lista = v.get("golpes")?.as_array()?.iter().filter_map(|g| {
            Some((g.get(0)?.as_f64()? as f32, g.get(1)?.as_f64()? as f32))
        }).collect();
        let acento = v.get("acento").and_then(|a| a.as_str()).and_then(color_hex)
            .unwrap_or(Color::rgba(1.0, 1.0, 1.0, 1.0));
        *cache = Some(Golpes { ruta, lista, acento });
    }
    let g = cache.as_ref()?;
    Some((energia(&g.lista, posicion, 0.35), g.acento))
}

#[cfg(test)]
mod pruebas_ediciones {
    use super::*;

    #[test]
    fn la_clave_es_la_misma_que_en_python() {
        assert_eq!(clave("Can’t Stop"), "cantstop");
        assert_eq!(clave("Ex;Curse Velvet (2026 Ver)"), "excursevelvet2026ver");
        assert_eq!(clave("ビッケブランカ"), "ビッケブランカ");
        assert_eq!(solo_artista("Zoé — MTV Unplugged"), "Zoé");
    }

    #[test]
    fn la_energia_sube_con_el_golpe_y_se_apaga() {
        let g = [(1.0, 1.0), (3.0, 0.3)];
        assert_eq!(energia(&g, 0.5, 0.35), 0.0);
        assert!((energia(&g, 1.0, 0.35) - 1.0).abs() < 1e-4);
        assert!(energia(&g, 1.7, 0.35) < 0.2);
        assert!(energia(&g, 3.0, 0.35) > 0.29);
    }

    #[test]
    fn color_del_edit() {
        let c = color_hex("#ff0080").unwrap();
        assert!((c.r - 1.0).abs() < 1e-3 && c.g.abs() < 1e-3);
        assert!(color_hex("rojo").is_none());
    }
}
