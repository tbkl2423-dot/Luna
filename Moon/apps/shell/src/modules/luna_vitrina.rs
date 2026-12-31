//! Música · los estilos «Vitrina» y «Sona», y los ajustes de los tres (2026-12-23).
//!
//! Usuario: "mi idea del perfil musical es esta [@bennyboo753]", "constrúyelo como segundo estilo y conserva el disco",
//! "quiero agregar el estilo de la configuración, los videos de fondo en lugar de los edits y los estilos de letra" y
//! "tener una personalización más". Diseño propio de Luna: luz en la orilla de la pantalla con los colores del álbum,
//! reloj alto y delgado, carátulas en abanico, la lista a la izquierda, la letra grande y una barra delgada abajo. Detrás
//! va el video musical de la canción si lo hay; si no, los colores del álbum.
//!
//! "El disco es un diseño, Sona otro, el que duplicamos otro": «Sona» se inspira en la pantalla de ese reproductor
//! (portada grande, onda de colores, pestañas de lo que sigue y la letra), dibujada aquí desde cero.
//!
//! Todo se cambia en el panel del engrane o pidiéndoselo a Luna (luna/estilo_musica.py): los dos escriben el mismo
//! %LOCALAPPDATA%\Norbanner\luna_musica.json. Cada estilo guarda su propio fondo y su propia letra, así el disco sigue
//! con sus edits aunque Vitrina use videos.
use super::{
    fecha_de, a_hsl, album, cuadro_del_video, avisar_ondas, boton_volumen, brillante, carpeta, colores_actuales, colores_fondo,
    con_sombra, de_hsl, ease, edit_sonando, es_motor, es_sona, guardar_estado_musica, linea_cantada, linea_de_tiempo,
    luna_letra_estilos, luna_motor, perfil_musical, portada_actual, portada_de, recorrido_vinilo, saltando, suave_en, suena_vinilo,
    tiempo, titulo_real, Accion, LineaCantada, HAY_VIDEO, VIDEO_MUSICA,
};
use crate::{actions::Action, icons, render::paint::TextStyle, ui::Ui};
use moon_config::Widget;
use moon_core::geom::Rect;
use moon_shell::icons::IconImage;
use moon_theme::Color;
use serde::{Deserialize, Serialize};
use std::{
    sync::{atomic::{AtomicBool, AtomicI32, Ordering}, Arc, Mutex},
    time::{Duration, Instant, SystemTime},
};

/// La busca Luna en el exe para saber si este Moon ya trae el estilo.
pub(super) const MARCA: &str = "musica_estilos_luna_v13";
const ARCHIVO: &str = "luna_musica.json";

const ESTILOS: [(&str, &str); 3] = [("disco", "Disco"), ("sona", "Sona"), ("vitrina", "Vitrina")];
pub(super) const FONDOS: [(&str, &str); 3] = [("videos", "Video"), ("edits", "Edit"), ("album", "Álbum")];
/// Sona no pone el video de fondo: lo enseña en el lugar de la portada, con su onda detrás.
const MUESTRA_SONA: [(&str, &str); 2] = [("album", "Canción"), ("videos", "Video")];
/// La letra de Sona es una sola (la lista que se desliza); lo que cambia es dónde se apoya.
const LETRAS_SONA: [(&str, &str); 2] = [("izquierda", "Izquierda"), ("centro", "Al centro")];
/// Cuánto se mueven la letra y los controles (en centésimas de la pantalla) y su tamaño en %.
/// 2026-12-23, usuario: "que los controles y letras se puedan modificar en cuanto a diseño, posición, etc.".
const LUGARES: [&str; 6] = ["letra_x", "letra_y", "letra_tam", "controles_x", "controles_y", "controles_tam"];
const CENTROS: [(&str, &str); 3] = [("letra", "Letra"), ("portada", "Portada"), ("albumes", "Álbumes")];
const COLORES: [(&str, &str, u32); 8] = [
    ("album", "Álbum", 0), ("fondo", "Wallpaper", 0), ("rosa", "Rosa", 0xff3d8b), ("rojo", "Rojo", 0xff4438),
    ("naranja", "Naranja", 0xff9a3d), ("verde", "Verde", 0x8cf03c), ("azul", "Azul", 0x3d9bff), ("morado", "Morado", 0x9b5cff),
];

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Perfil {
    pub fondo: String,
    pub letra: String,
    pub color: String,
    pub oscuro: i32,
    pub letra_x: i32,
    pub letra_y: i32,
    pub letra_tam: i32,
    pub controles_x: i32,
    pub controles_y: i32,
    pub controles_tam: i32,
}

impl Perfil {
    /// Los seis valores de `LUGARES`, en ese orden.
    fn lugares(&mut self) -> [&mut i32; 6] {
        [&mut self.letra_x, &mut self.letra_y, &mut self.letra_tam, &mut self.controles_x, &mut self.controles_y,
         &mut self.controles_tam]
    }
}

impl Default for Perfil {
    fn default() -> Self {
        Self { fondo: "edits".into(), letra: "auto".into(), color: "album".into(), oscuro: 35, letra_x: 0, letra_y: 0, letra_tam: 100,
               controles_x: 0, controles_y: 0, controles_tam: 100 }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Ajustes {
    pub estilo: String,
    pub disco: Perfil,
    pub sona: Perfil,
    pub vitrina: Perfil,
    /// Lo que enseña Sona a la derecha: «cola» o «letra».
    pub pestana: String,
    /// Dónde van los botones de Sona: «normales» (a la izquierda) o «centrados».
    pub controles: String,
    /// La onda de Sona: «viva» (se mueve con la música) o «quieta».
    pub onda: String,
    pub borde: bool,
    pub fuerza: i32,
    pub grosor: i32,
    pub reloj: bool,
    pub lista: bool,
    /// Lo que va al centro de Vitrina: «letra», «portada» (la portada junto a la letra) o «albumes».
    pub centro: String,
    /// Los LED en Música: «musica» (los colores del diseño, con las notas) o «pantalla» (el espejo). Los lee luna/luces.py.
    pub luces: String,
    /// Cuánto gasta: «auto» (según lo que hagas), «completo» o «audio» (luna/perfil_musica.py).
    pub uso: String,
    /// Dónde va la barra musical (luna_explorar.rs), o «no».
    pub barra: String,
    /// Las piezas de Sona en el escritorio (luna_motor.rs): qué tan opacas, qué tan redondas, su letra y cuáles se ven.
    pub sona_opaco: i32,
    pub sona_radio: i32,
    pub sona_texto: i32,
    pub sona_menu: bool,
    pub sona_buscador: bool,
    pub sona_reproductor: bool,
    /// Cuánto se corrió cada pieza («menu_x», «buscador_y»…), en centésimas de la pantalla.
    pub mover: std::collections::BTreeMap<String, i32>,
}

impl Default for Ajustes {
    fn default() -> Self {
        Self {
            estilo: "disco".into(),
            disco: Perfil::default(),
            sona: Perfil { fondo: "videos".into(), letra: "izquierda".into(), ..Perfil::default() },
            vitrina: Perfil { fondo: "videos".into(), letra: "pez".into(), oscuro: 15, ..Perfil::default() },
            pestana: "letra".into(),
            controles: "normales".into(),
            onda: "viva".into(),
            borde: true,
            fuerza: 70,
            grosor: 50,
            reloj: true,
            lista: true,
            centro: "letra".into(),
            luces: "musica".into(),
            uso: "auto".into(),
            barra: "abajo".into(),
            sona_opaco: 82,
            sona_radio: 18,
            sona_texto: 100,
            sona_menu: true,
            sona_buscador: true,
            sona_reproductor: true,
            mover: Default::default(),
        }
    }
}

impl Ajustes {
    /// Lo que no se reconoce vuelve a su valor de siempre: un archivo mal escrito no deja la pantalla rara.
    fn sanos(self) -> Self {
        let letra = if self.sona.letra == "centro" { "centro" } else { "izquierda" };
        let mut a = self.sanos_comunes();
        a.sona.letra = letra.into();
        if a.sona.fondo != "album" {
            a.sona.fondo = "videos".into(); // los edits son del disco y de Vitrina
        }
        a
    }

    fn sanos_comunes(mut self) -> Self {
        let base = Self::default();
        if !ESTILOS.iter().any(|(k, _)| *k == self.estilo) {
            self.estilo = base.estilo;
        }
        if !matches!(self.pestana.as_str(), "cola" | "letra") {
            self.pestana = base.pestana;
        }
        if !matches!(self.controles.as_str(), "normales" | "centrados") {
            self.controles = base.controles;
        }
        if !CENTROS.iter().any(|(k, _)| *k == self.centro) {
            self.centro = base.centro;
        }
        if !matches!(self.luces.as_str(), "musica" | "pantalla") {
            self.luces = base.luces;
        }
        if !matches!(self.uso.as_str(), "auto" | "completo" | "audio") {
            self.uso = base.uso;
        }
        if !matches!(self.barra.as_str(), "abajo" | "izquierda" | "derecha" | "arriba" | "no") {
            self.barra = base.barra;
        }
        if !matches!(self.onda.as_str(), "viva" | "quieta") {
            self.onda = base.onda;
        }
        for (p, b) in [(&mut self.disco, base.disco), (&mut self.sona, base.sona), (&mut self.vitrina, base.vitrina)] {
            if !FONDOS.iter().any(|(k, _)| *k == p.fondo) {
                p.fondo = b.fondo;
            }
            if !matches!(p.letra.as_str(), "auto" | "sube" | "pez") && luna_letra_estilos::indice(&p.letra).is_none() {
                p.letra = b.letra;
            }
            if !COLORES.iter().any(|(k, _, _)| *k == p.color) {
                p.color = b.color;
            }
            p.oscuro = p.oscuro.clamp(0, 80);
            for (k, v) in LUGARES.iter().zip(p.lugares()) {
                *v = if k.ends_with("_tam") { (*v).clamp(50, 180) } else { (*v).clamp(-90, 90) };
            }
        }
        self.sona_opaco = self.sona_opaco.clamp(0, 100);
        self.sona_radio = self.sona_radio.clamp(0, 46);
        self.sona_texto = self.sona_texto.clamp(70, 160);
        self.mover.retain(|k, v| {
            *v = (*v).clamp(-90, 90);
            *v != 0 && k.strip_suffix("_x").or(k.strip_suffix("_y")).is_some_and(|p| luna_motor::PIEZAS.iter().any(|(n, _)| *n == p))
        });
        for v in [&mut self.fuerza, &mut self.grosor] {
            *v = (*v).clamp(10, 100);
        }
        self
    }

    pub(super) fn perfil(&self) -> &Perfil {
        match self.estilo.as_str() {
            "vitrina" => &self.vitrina,
            "sona" => &self.sona,
            _ => &self.disco,
        }
    }

    /// Un clic del panel.
    fn cambiar(mut self, clave: &str, valor: &str) -> Self {
        let paso: i32 = valor.parse().unwrap_or(0);
        match clave {
            "estilo" => self.estilo = valor.into(),
            _ if matches!(clave, "fondo" | "letra" | "color" | "oscuro" | "sin_mover") || LUGARES.contains(&clave) => {
                let en_sona = self.estilo == "sona";
                let en_disco = self.estilo == "disco";
                let p = match self.estilo.as_str() {
                    "vitrina" => &mut self.vitrina,
                    "sona" => &mut self.sona,
                    _ => &mut self.disco,
                };
                match clave {
                    "fondo" => p.fondo = valor.into(),
                    "letra" if en_sona => p.letra = valor.into(),
                    "letra" => p.letra = letra_vecina(&p.letra, paso, !en_disco),
                    "oscuro" => p.oscuro += paso,
                    "sin_mover" => p.lugares().into_iter().zip([0, 0, 100, 0, 0, 100]).for_each(|(v, b)| *v = b),
                    _ if LUGARES.contains(&clave) => {
                        let i = LUGARES.iter().position(|k| *k == clave).unwrap_or(0);
                        *p.lugares()[i] += paso;
                    }
                    _ => {
                        let i = COLORES.iter().position(|(k, _, _)| *k == p.color).unwrap_or(0) as i32;
                        p.color = COLORES[(i + paso).rem_euclid(COLORES.len() as i32) as usize].0.into();
                    }
                }
            }
            "pestana" => self.pestana = valor.into(),
            "controles" => self.controles = valor.into(),
            "onda" => self.onda = valor.into(),
            "luces" => self.luces = valor.into(),
            "uso" => self.uso = valor.into(),
            "barra" => self.barra = valor.into(),
            "borde" => self.borde = !self.borde,
            "reloj" => self.reloj = !self.reloj,
            "lista" => self.lista = !self.lista,
            "centro" => self.centro = valor.into(),
            "fuerza" => self.fuerza += paso,
            "grosor" => self.grosor += paso,
            "sona_opaco" => self.sona_opaco += paso,
            "sona_radio" => self.sona_radio += paso,
            "sona_texto" => self.sona_texto += paso,
            "sona_menu" => self.sona_menu = !self.sona_menu,
            "sona_buscador" => self.sona_buscador = !self.sona_buscador,
            "sona_reproductor" => self.sona_reproductor = !self.sona_reproductor,
            "sona_en_su_lugar" => self.mover.clear(),
            _ if clave.starts_with("mover_") => *self.mover.entry(clave["mover_".len()..].into()).or_insert(0) += paso,
            _ => {}
        }
        self.sanos()
    }
}

/// Las letras que se pueden elegir, en orden. «Sube» necesita un espacio libre que el disco no tiene.
fn letras(con_sube: bool) -> Vec<&'static str> {
    let mut v = vec!["auto"];
    if con_sube {
        v.extend(["sube", "pez"]);
    }
    v.extend(luna_letra_estilos::nombres());
    v
}

fn letra_vecina(actual: &str, paso: i32, con_sube: bool) -> String {
    let v = letras(con_sube);
    let i = v.iter().position(|n| *n == actual).unwrap_or(0) as i32;
    v[(i + paso).rem_euclid(v.len() as i32) as usize].to_string()
}

fn nombre_letra(letra: &str) -> &str {
    match letra {
        "auto" => "Según el género",
        "sube" => "Renglones que suben",
        "pez" => "Ojo de pez",
        otro => otro,
    }
}

struct Leidos {
    cuando: Instant,
    sello: Option<SystemTime>,
    valor: Ajustes,
}

static AJUSTES: Mutex<Option<Leidos>> = Mutex::new(None);

/// Los ajustes de ahora. El archivo se revisa cada 400 ms (Luna también lo escribe).
pub(super) fn ajustes() -> Ajustes {
    let Ok(mut leidos) = AJUSTES.lock() else { return Ajustes::default() };
    if let Some(l) = leidos.as_ref() && l.cuando.elapsed() < Duration::from_millis(400) {
        return l.valor.clone();
    }
    let ruta = carpeta().join(ARCHIVO);
    let sello = std::fs::metadata(&ruta).and_then(|m| m.modified()).ok();
    let antes = leidos.take();
    let valor = match antes {
        Some(l) if l.sello == sello => l.valor,
        _ => std::fs::read(&ruta).ok().and_then(|b| serde_json::from_slice::<Ajustes>(&b).ok())
            .unwrap_or_default().sanos(),
    };
    *leidos = Some(Leidos { cuando: Instant::now(), sello, valor: valor.clone() });
    valor
}

pub(super) fn cambiar(clave: &str, valor: &str) {
    if clave == "hoja" {
        return HOJA.store(match valor { "lugar" => 1, "piezas" => 2, _ => 0 }, Ordering::Relaxed);
    }
    if clave == "pieza" {
        let n = luna_motor::PIEZAS.len() as i32;
        return PIEZA.store((PIEZA.load(Ordering::Relaxed) + valor.parse::<i32>().unwrap_or(0)).rem_euclid(n), Ordering::Relaxed);
    }
    let nuevos = ajustes().cambiar(clave, valor);
    if let Ok(bytes) = serde_json::to_vec_pretty(&nuevos) {
        guardar_estado_musica(ARCHIVO, &bytes);
    }
    if let Ok(mut leidos) = AJUSTES.lock() {
        let sello = std::fs::metadata(carpeta().join(ARCHIVO)).and_then(|m| m.modified()).ok();
        *leidos = Some(Leidos { cuando: Instant::now(), sello, valor: nuevos });
    }
}

/// ¿Está puesto uno de los estilos de este archivo? (si no, el disco).
pub(super) fn activa() -> bool {
    std::hint::black_box(MARCA);
    ajustes().estilo != "disco"
}

/// El estilo de letra elegido a mano, si no es el del género.
pub(super) fn letra_elegida() -> Option<usize> {
    luna_letra_estilos::indice(&ajustes().perfil().letra)
}

/// Sin canción: un botón que abre el buscador del escritorio (luna_explorar.rs).
fn sin_cancion(ui: &mut Ui, caja: Rect, e: f32) {
    let b = Rect::new(caja.center().0 - 170.0 * e, caja.center().1 - 26.0 * e, 340.0 * e, 52.0 * e);
    cristal(ui, b, b.h / 2.0, if ui.hovered(b) { 0.80 } else { 0.55 });
    centrado(ui, "Elige qué escuchar", b, TextStyle::new(17.0 * e).weight(650.0).center(), BLANCO);
    elegir_musica(ui, b);
}

fn elegir_musica(ui: &mut Ui, zona: Rect) {
    ui.click(zona, Action::LunaWidget(Accion::Explorar("abrir".into(), String::new())));
}

/// `caja` movida (centésimas de la pantalla) y agrandada desde su centro, sin salirse; y cuánto creció de verdad.
fn acomodar(caja: Rect, r: Rect, x: i32, y: i32, tam: i32) -> (Rect, f32) {
    let k = (tam as f32 / 100.0).min(r.w * 0.98 / caja.w).min(r.h * 0.98 / caja.h);
    let (w, h) = (caja.w * k, caja.h * k);
    let (cx, cy) = caja.center();
    let px = (cx + x as f32 / 100.0 * r.w - w / 2.0).min(r.right() - w).max(r.x);
    let py = (cy + y as f32 / 100.0 * r.h - h / 2.0).min(r.bottom() - h).max(r.y);
    (Rect::new(px, py, w, h), k)
}

/// La hoja del panel: lo general (0), dónde van la letra y los controles (1) o las piezas de Sona (2).
static HOJA: AtomicI32 = AtomicI32::new(0);
/// La pieza que se está moviendo.
static PIEZA: AtomicI32 = AtomicI32::new(0);
static PANEL: AtomicBool = AtomicBool::new(false);
/// Dónde quedó el panel: una pieza que lo pise no se dibuja encima.
static CAJA_PANEL: Mutex<Option<Rect>> = Mutex::new(None);

pub(super) fn alternar_panel() {
    PANEL.fetch_xor(true, Ordering::Relaxed);
    luna_motor::revisar(true); // Sona aparta en el momento lo que lo taparía
}

pub(super) fn panel_abierto() -> bool {
    PANEL.load(Ordering::Relaxed)
}

/// Dónde queda la pieza que se está moviendo: «Lista» y «Sonando» casi siempre están cerradas y no se veía nada al moverlas.
fn silueta(ui: &mut Ui, r: Rect, a: &Ajustes, e: f32) {
    let (clave, nombre) = luna_motor::PIEZAS[PIEZA.load(Ordering::Relaxed) as usize % luna_motor::PIEZAS.len()];
    let va = |eje: &str| a.mover.get(&format!("{clave}_{eje}")).copied().unwrap_or(0) as f32 / 100.0;
    let caja = lugar_pieza(clave, r, va("x"), va("y"));
    ui.p.rect(caja, a.sona_radio as f32, BLANCO.with_alpha(0.07));
    ui.p.outline(caja, a.sona_radio as f32, 2.0, BLANCO.with_alpha(0.75));
    centrado(ui, nombre, Rect::new(caja.x, caja.y + 14.0 * e, caja.w, 30.0 * e), TextStyle::new(16.0 * e).weight(700.0).center(), BLANCO);
}

/// Los mismos lugares que Sona les da a sus piezas (su ventana deja 2 px a los lados y 14 arriba).
fn lugar_pieza(cual: &str, r: Rect, dx: f32, dy: f32) -> Rect {
    let a = Rect::new(r.x + 2.0, r.y + 14.0, r.w - 4.0, r.h - 16.0);
    let (x, y, w, h): (f32, f32, f32, f32) = match cual {
        "buscador" => (a.w / 2.0 - 480.0, 20.0, 960.0, 72.0),
        "pantalla" => (a.w / 2.0 - 480.0, 104.0, 960.0, a.h - 244.0),
        "sonando" => (a.w / 2.0 - 620.0, 104.0, 1240.0, a.h - 244.0),
        "cola" => (a.w - 364.0, 104.0, 340.0, a.h - 244.0),
        _ => (a.w / 2.0 - 620.0, a.h - 116.0, 1240.0, 92.0),
    };
    let (w, h) = (w.min(a.w), h.min(a.h));
    Rect::new(a.x + (x + dx * a.w).clamp(0.0, a.w - w), a.y + (y + dy * a.h).clamp(0.0, a.h - h), w, h)
}

// ---------------------------------------------------------------- colores

/// Más vivo, pero un gris se queda gris (subirle la saturación lo volvía rojo).
pub(super) fn vivo(c: Color, l: f32) -> Color {
    let (h, s, _) = a_hsl(c);
    de_hsl(h, if s < 0.09 { s } else { s.max(0.60) }, l)
}

pub(super) fn colores(ui: &Ui, a: &Ajustes) -> [Color; 4] {
    match COLORES.iter().find(|(k, _, _)| *k == a.perfil().color) {
        Some((_, _, hex)) if *hex != 0 => {
            let c = Color::from_u32(*hex);
            let (h, s, l) = a_hsl(c);
            [c, de_hsl((h + 0.05).rem_euclid(1.0), s, l), de_hsl(h, s, (l + 0.12).min(0.8)),
             de_hsl((h - 0.05).rem_euclid(1.0), s, l)]
        }
        Some(("fondo", _, _)) => colores_fondo(ui.pal),
        _ => colores_actuales(ui),
    }
}

pub(super) const BLANCO: Color = Color { r: 1.0, g: 1.0, b: 1.0, a: 1.0 };
const NEGRO: Color = Color { r: 0.0, g: 0.0, b: 0.0, a: 1.0 };

// ---------------------------------------------------------------- el fondo

/// Detrás de Sona y Vitrina mientras suena: el video (oscurecido lo que se pida) o los colores del álbum.
pub(super) fn fondo(ui: &mut Ui, r: Rect) {
    let a = ajustes();
    avisar_ondas(&colores(ui, &a).map(|c| vivo(c, 0.52))); // los LED siguen usando los colores de la pantalla
    if edit_sonando() {
        return;
    }
    let oscuro = a.perfil().oscuro as f32 / 100.0;
    if a.estilo == "sona" {
        onda(ui, r, &colores(ui, &a), oscuro, a.onda == "viva");
        return;
    }
    // El video de la canción es el fondo mientras suena; si no hay, se queda tu wallpaper.
    if VIDEO_MUSICA.load(Ordering::Relaxed) || a.perfil().fondo == "videos" {
        ui.p.rect(r, 0.0, NEGRO.with_alpha(oscuro));
        return;
    }
    if let Some((_, img)) = album(ui) {
        let titulo = ui.state.media.as_ref().map(|t| format!("{}\t{}", t.title, t.artist)).unwrap_or_default();
        let clave = crate::state::image_key(&format!("luna_album_fondo:{titulo}"));
        let lado = r.w.max(r.h);
        let (cx, cy) = r.center();
        ui.p.image(clave, &img, Rect::new(cx - lado / 2.0, cy - lado / 2.0, lado, lado), 0.0);
        ui.p.rect(r, 0.0, NEGRO.with_alpha((0.22 + oscuro * 0.8).min(0.85)));
    }
}

/// La onda de Sona: casi negro, y desde abajo suben anillos anchos de los colores del álbum que se abren con el golpe.
fn onda(ui: &mut Ui, r: Rect, paleta: &[Color; 4], oscuro: f32, viva: bool) {
    let sonido = crate::modules::motion::sound(ui.state.spectrum);
    let (golpe, t) = if viva { (sonido.beat.clamp(0.0, 1.0), tiempo()) } else { (0.0, 0.0) };
    let base = Color::rgba(0.030, 0.030, 0.042, 1.0);
    ui.p.rect(r, 0.0, base);
    ui.p.clip(r);
    let fuerza = 1.0 - oscuro * 0.7;
    for (i, (x, y, tam)) in [(0.42, 1.22, 0.62), (0.80, 1.30, 0.50), (0.12, 1.28, 0.44)].into_iter().enumerate() {
        let f = i as f32;
        let cx = r.x + r.w * (x + 0.05 * (t * 0.13 + f * 2.1).sin());
        let cy = r.y + r.h * (y + 0.05 * (t * 0.17 + f * 1.3).cos());
        let radio = r.w * tam * (1.0 + 0.05 * golpe + 0.03 * (t * 0.21 + f).sin());
        let (a, b) = (vivo(paleta[i], 0.42), vivo(paleta[(i + 1) % 4], 0.30));
        let alfa = fuerza * (0.80 - 0.18 * f);
        ui.p.radial(cx, cy, radio, &[(0.0, base.with_alpha(alfa * 0.6)), (0.34, b.with_alpha(alfa * 0.55)),
            (0.60, a.with_alpha(alfa)), (0.80, b.with_alpha(alfa * 0.62)), (0.92, a.with_alpha(alfa * 0.22)),
            (1.0, a.with_alpha(0.0))]);
    }
    ui.p.unclip();
}

/// La luz de la orilla: una llama de los colores del álbum, casi blanca en el filo, que se ensancha y se encoge con la
/// música, y chispas que flotan cerca.
fn luz(ui: &mut Ui, r: Rect, a: &Ajustes, paleta: &[Color; 4], e: f32, presencia: f32) {
    if presencia <= 0.01 {
        return;
    }
    const N: usize = 240;
    const VUELTA: f32 = std::f32::consts::TAU;
    let sonido = crate::modules::motion::sound(ui.state.spectrum);
    let golpe = sonido.beat.clamp(0.0, 1.0);
    let nivel = sonido.level.clamp(0.0, 1.0);
    let fuerza = (a.fuerza as f32 / 70.0).min(1.25) * presencia;
    let grueso = (8.0 + 24.0 * a.grosor as f32 / 100.0) * e;
    let (t, corre) = (tiempo(), tiempo() * 0.030);
    // El resplandor que baña la pantalla, tenue.
    for i in 0..36 {
        let f = i as f32 / 36.0;
        let (x, y) = orilla(r, f);
        let c = vivo(mezcla(paleta, f + corre), 0.50);
        let alfa = (0.10 + 0.08 * golpe + 0.04 * nivel) * fuerza;
        ui.p.halo(x, y, 230.0 * e, c, alfa, &[(0.0, 1.0), (0.5, 0.35), (1.0, 0.0)]);
    }
    for i in 0..N {
        let f = i as f32 / N as f32;
        let (x, y) = orilla(r, f);
        // Ondas enteras en la vuelta: no hay un salto donde se junta.
        let onda = (f * VUELTA * 5.0 + t * 0.7).sin() * 0.5 + (f * VUELTA * 11.0 - t * 1.1).sin() * 0.3
            + (f * VUELTA * 23.0 + t * 1.7).sin() * 0.2;
        let b = ((f * 2.0 - 1.0).abs() * (sonido.bands.len() - 1) as f32) as usize;
        let banda = sonido.bands[b].clamp(0.0, 1.0);
        let radio = (grueso * (1.0 + 0.45 * onda + 0.55 * banda + 0.45 * golpe)).max(10.0 * e) * 2.3;
        let c = vivo(mezcla(paleta, f + corre), 0.60);
        // Muchas y muy juntas: se suman en una franja pareja, sin que se note cada una.
        let alfa = (fuerza * (0.34 + 0.20 * golpe)).min(1.0);
        ui.p.halo(x, y, radio, c, alfa, &[(0.0, 1.0), (0.40, 0.62), (0.70, 0.18), (1.0, 0.0)]);
    }
    // El filo, casi blanco: marcos cada vez más delgados, sin juntas.
    let blanco = BLANCO.mix(vivo(mezcla(paleta, corre), 0.66), 0.20);
    let hondo = grueso * (0.42 + 0.30 * golpe);
    for k in 1..=9 {
        ui.p.outline(r, 0.0, 2.0 * hondo * k as f32 / 9.0, blanco.with_alpha((0.17 * fuerza).min(1.0)));
    }
    for i in 0..54 {
        let azar = |k: f32| ((i as f32 * 12.9898 + k * 78.233).sin() * 43_758.547).fract().abs();
        let f = azar(1.0) + t * 0.002 * (azar(2.0) - 0.5);
        let (x, y) = orilla(r, f);
        let hondo = (14.0 + 70.0 * azar(3.0)) * e;
        let x = if x <= r.x { x + hondo } else if x >= r.right() { x - hondo } else { x };
        let y = if y <= r.y { y + hondo } else if y >= r.bottom() { y - hondo } else { y };
        let brilla = (0.5 + 0.5 * (t * (0.8 + 1.8 * azar(4.0)) + azar(5.0) * VUELTA).sin()).powi(2);
        let c = BLANCO.mix(vivo(mezcla(paleta, f + corre), 0.70), 0.45);
        ui.p.circle(x, y, (1.1 + 1.3 * azar(6.0)) * e, c.with_alpha((brilla * fuerza * 0.9).min(1.0)));
    }
}

/// El punto de la orilla a la fracción `f` del perímetro, desde arriba al centro y a favor del reloj.
fn orilla(r: Rect, f: f32) -> (f32, f32) {
    let vuelta = 2.0 * (r.w + r.h);
    let mut d = f.rem_euclid(1.0) * vuelta + r.w / 2.0;
    if d >= vuelta {
        d -= vuelta;
    }
    if d < r.w {
        (r.x + d, r.y)
    } else if d < r.w + r.h {
        (r.right(), r.y + d - r.w)
    } else if d < 2.0 * r.w + r.h {
        (r.right() - (d - r.w - r.h), r.bottom())
    } else {
        (r.x, r.bottom() - (d - 2.0 * r.w - r.h))
    }
}

fn mezcla(paleta: &[Color; 4], f: f32) -> Color {
    let x = f.rem_euclid(1.0) * 4.0;
    let i = x as usize % 4;
    paleta[i].mix(paleta[(i + 1) % 4], x.fract())
}

// ---------------------------------------------------------------- la vitrina

/// Dónde va cada cosa, en una pantalla de 1920 × 1080 y luego a la de verdad.
struct Lugares {
    e: f32,
    reloj: Rect,
    lista: Rect,
    caratulas: Rect,
    letra: Rect,
    barra: Rect,
}

fn lugares(r: Rect, a: &Ajustes) -> Lugares {
    let e = (r.w / 1920.0).min(r.h / 1080.0);
    let (cx, _) = r.center();
    let de = |x: f32, y: f32, w: f32, h: f32| {
        // x desde el centro, y desde arriba: en una pantalla más ancha todo sigue al centro.
        Rect::new(cx + (x - 960.0) * e, r.y + (y / 1080.0) * r.h, w * e, h * e)
    };
    // Arriba va el buscador de Sona: lo de en medio baja para dejarle su lugar.
    let baja = if a.sona_buscador && luna_motor::propio() { 50.0 } else { 0.0 };
    // Sin la portada, la letra queda sola al centro, debajo del reloj.
    let letra = if a.centro == "portada" { de(870.0, 392.0 + baja, 560.0, 384.0) } else { de(610.0, 384.0 + baja, 700.0, 392.0) };
    Lugares {
        e,
        reloj: de(560.0, 62.0 + baja, 800.0, 306.0),
        lista: de(212.0, 292.0, 330.0, 600.0),
        caratulas: if a.centro == "portada" { de(588.0, 400.0 + baja, 262.0, 336.0) } else { de(556.0, 392.0 + baja, 808.0, 372.0) },
        letra,
        barra: de(560.0, 822.0 + baja, 800.0, 74.0),
    }
}

/// Lo que ya sonó (la más reciente primero) y lo que sigue.
fn vecinas(ui: &Ui) -> (Vec<Vecina>, Vec<Vecina>) {
    let (anteriores, siguientes) = recorrido_vinilo(ui);
    // El salto es la distancia desde la que suena.
    (anteriores.into_iter().enumerate()
        .map(|(i, (titulo, artista, portada))| Vecina { salto: -(i as i32) - 2, titulo, artista, portada }).collect(),
     siguientes.into_iter().enumerate()
        .map(|(i, (titulo, artista, _, ruta))| Vecina { salto: i as i32 + 1, titulo, artista, portada: portada_de(&ruta) })
        .collect())
}

pub(super) fn dibujar(ui: &mut Ui, r: Rect) {
    let a = ajustes();
    if a.estilo == "sona" { sona(ui, r, &a) } else { vitrina(ui, r, a) }
}

/// Con las piezas de Sona, el engrane va suelto en la esquina: la barra que lo traía ya no se dibuja.
pub(super) fn con_piezas(ui: &mut Ui, r: Rect) {
    if !luna_motor::propio() {
        return;
    }
    let a = ajustes();
    luna_motor::color(vivo(colores(ui, &a)[0], 0.10));
    if a.estilo != "disco" {
        let e = (r.w / 1920.0).min(r.h / 1080.0).max(0.5);
        engrane(ui, (r.right() - 46.0 * e, r.y + 66.0 * e), e * 1.15);
    }
}

/// Portada grande a la izquierda; a la derecha, lo que sigue o la letra; abajo, los controles a todo lo ancho.
fn sona(ui: &mut Ui, r: Rect, a: &Ajustes) {
    let e = (r.w / 1920.0).min(r.h / 1080.0);
    if e <= 0.1 {
        return;
    }
    let Some(track) = ui.state.media.clone().filter(|t| titulo_real(&t.title)) else {
        let caja = Rect::new(r.center().0 - 440.0 * e, r.y + 950.0 / 1080.0 * r.h, 880.0 * e, 72.0 * e);
        return sin_cancion(ui, caja, e);
    };
    let suena = suena_vinilo(Some(&track));
    let baja = if a.sona_buscador && luna_motor::propio() { 44.0 } else { 0.0 };
    let (cx, y) = (r.center().0, |y: f32| r.y + (y + baja) / 1080.0 * r.h);
    let paleta = colores(ui, a);
    if suena {
        // La portada cuadrada, o en su lugar el video a lo ancho; se pasa de una a otro estirándose.
        let video = cuadro_del_video().filter(|_| a.perfil().fondo == "videos" && VIDEO_MUSICA.load(Ordering::Relaxed));
        let abre = suave_en("sona_video", if video.is_some() { 1.0 } else { 0.0 }, 240.0);
        let (lado, alto) = ((600.0 + 400.0 * abre) * e, (600.0 - 37.5 * abre) * e);
        let foto = Rect::new(cx - 830.0 * e, y(120.0), lado, alto);
        ui.p.rect(Rect::new(foto.x + 4.0 * e, foto.y + 14.0 * e, lado, alto), 14.0 * e, NEGRO.with_alpha(0.35));
        if let Some(cuadro) = &video {
            let z = super::luna_sona_video::zoom();
            let (cx, cy) = foto.center();
            ui.p.clip(foto);
            ui.p.bitmap_cover(cuadro, Rect::new(cx - foto.w * z / 2.0, cy - foto.h * z / 2.0, foto.w * z, foto.h * z));
            ui.p.unclip();
            ui.p.outline(foto, 2.0 * e, 1.0, BLANCO.with_alpha(0.10));
        } else {
            let img = portada_actual(&track);
            let ancho_img = img.as_ref().map_or(0, |i| i.width);
            let cuadrada = Rect::new(foto.x, foto.y, alto.min(lado), alto.min(lado));
            portada(ui, img.as_ref(), &format!("luna_sona:{}:{}:{ancho_img}", track.title, track.artist), cuadrada, 10.0 * e);
        }
        if HAY_VIDEO.load(Ordering::Relaxed) {
            // Siempre en el mismo lugar: si siguiera a la foto, se correría debajo del mouse al cambiar.
            let caja = Rect::new(foto.x + 180.0 * e, foto.y - 56.0 * e, 240.0 * e, 40.0 * e);
            pestanas(ui, caja, e, &MUESTRA_SONA, &a.perfil().fondo, "fondo");
        }
        let (e1, e2) = (TextStyle::new(34.0 * e).weight(800.0), TextStyle::new(20.0 * e).weight(550.0));
        let artista = track.artist.split(" — ").next().unwrap_or("").trim();
        let (t, ar) = (corto(ui, &track.title, e1, lado), corto(ui, artista, e2, lado));
        con_sombra(ui, &t, Rect::new(foto.x, foto.bottom() + 24.0 * e, lado, 46.0 * e), e1, BLANCO);
        con_sombra(ui, &ar, Rect::new(foto.x, foto.bottom() + 72.0 * e, lado, 28.0 * e), e2, BLANCO.with_alpha(0.70));
        let ancho_derecha = (920.0 - 300.0 * abre) * e; // con el video, el panel de la derecha se angosta
        let caja = Rect::new(cx + 830.0 * e - ancho_derecha, y(110.0), ancho_derecha, 740.0 * e);
        let en_cola = a.pestana == "cola";
        let tabs = Rect::new(caja.right() - 420.0 * e, caja.y, 420.0 * e, 44.0 * e);
        pestanas(ui, tabs, e, &[("cola", "A continuación"), ("letra", "Letra")], &a.pestana, "pestana");
        let dentro = Rect::new(caja.x, caja.y + 70.0 * e, caja.w, caja.h - 70.0 * e);
        if en_cola {
            let (atras, adelante) = vecinas(ui);
            let derecha = Rect::new(caja.right() - caja.w.min(640.0 * e), dentro.y, caja.w.min(640.0 * e), dentro.h);
            cristal(ui, derecha, 18.0 * e, 0.50);
            let salta = es_motor(&track.app) && !saltando();
            let largo = track.timeline.map(|t| t.duration.as_secs()).filter(|s| *s > 0).map(|s| format!("{}:{:02}", s / 60, s % 60));
            let c = Canciones { actual: &de_la_que_suena(&track), atras: &atras, adelante: &adelante, salta, muestra: false };
            cola_sona(ui, derecha.inset(18.0 * e), e, &c, largo.as_deref());
        } else {
            // Solo crece el texto: la columna ya ocupa todo su lado.
                let p = a.perfil();
                let (donde, _) = acomodar(dentro, r, p.letra_x, p.letra_y, 100);
                letra_sona(ui, donde, e * p.letra_tam as f32 / 100.0, &track, p.letra == "centro", vivo(paleta[0], 0.66));
        }
    }
    if luna_motor::propio() {
        return; // abajo va el reproductor de Sona, el de verdad
    }
    let ancho = if suena { 1660.0 } else { 880.0 } * e;
    let caja = Rect::new(cx - ancho / 2.0, y(950.0), ancho, 72.0 * e);
    let p = a.perfil();
    let (caja, k) = acomodar(caja, r, p.controles_x, p.controles_y, p.controles_tam);
    let e = e * k;
    // Sona es blanco y negro: el color lo pone el álbum.
    con_acento(ui, BLANCO, |ui| {
        if suena && a.controles == "centrados" {
            barra_centrada(ui, caja, e, &track);
        } else {
            barra(ui, caja, e, 18.0 * e, &track, suena);
        }
    });
}

fn vitrina(ui: &mut Ui, r: Rect, a: Ajustes) {
    let (atras, adelante) = if suena_vinilo(ui.state.media.as_ref()) { vecinas(ui) } else { Default::default() };
    let l = lugares(r, &a);
    if l.e <= 0.1 {
        return;
    }
    let track = ui.state.media.clone();
    let suena = suena_vinilo(track.as_ref());
    let paleta = colores(ui, &a);
    let presencia = suave_en("vitrina_luz", if suena && a.borde { 1.0 } else { 0.0 }, 400.0);
    luz(ui, r, &a, &paleta, l.e, presencia);
    let sueltas = sueltas(ui); // el reloj, la lista y la letra son piezas del escritorio: se dibujan aparte
    if a.reloj && !sueltas {
        let (w, color) = (Widget { kind: "clock".into(), ..Widget::default() }, if suena { vivo(paleta[0], LUZ_RELOJ) } else { BLANCO });
        reloj(ui, l.reloj, l.e, &fecha_de(ui, &w), &hora_de(ui, &w), color, "");
    }
    let Some(track) = track.filter(|t| titulo_real(&t.title)) else { return sin_cancion(ui, l.barra, l.e) };
    if suena && !luna_motor::abierta() {
        let salta = es_motor(&track.app) && !saltando();
        if a.lista && !sueltas {
            let giro = ui.p.begin_tilt(l.lista, 26.0, 0.0);
            let c = Canciones { actual: &de_la_que_suena(&track), atras: &atras, adelante: &adelante, salta, muestra: false };
            lista(ui, l.lista, l.e, &c, &paleta, BLANCO);
            ui.p.end_tilt(giro);
        }
        if !edit_sonando() {
            match a.centro.as_str() {
                "albumes" => {
                    let c = Canciones { actual: &de_la_que_suena(&track), atras: &atras, adelante: &adelante, salta, muestra: false };
                    caratulas(ui, l.caratulas, l.e, &c, &paleta);
                }
                _ if sueltas => {}
                centro => {
                    if centro == "portada" {
                        let giro = ui.p.begin_tilt(l.caratulas, 14.0, 0.0);
                        tarjeta(ui, l.caratulas, l.e, &de_la_que_suena(&track), &paleta, 1.0);
                        ui.p.end_tilt(giro);
                    }
                    let p = a.perfil();
                    let (donde, k) = acomodar(l.letra, r, p.letra_x, p.letra_y, p.letra_tam);
                    letra(ui, donde, l.e * k, &track, &a, &paleta);
                }
            }
        }
    }
    if luna_motor::propio() {
        return; // los controles son los del reproductor de Sona
    }
    let p = a.perfil();
    let (barra, k) = acomodar(l.barra, r, p.controles_x, p.controles_y, p.controles_tam);
    con_acento(ui, vivo(paleta[0], 0.70), |ui| capsula(ui, barra, l.e * k, &track, suena, &a.centro));
}

fn de_la_que_suena(track: &crate::media::Track) -> Vecina {
    Vecina { salto: 0, titulo: track.title.clone(), artista: track.artist.split(" — ").next().unwrap_or("").trim().into(),
        portada: portada_actual(track) }
}

/// Las dos opciones de Sona en una cápsula (Canción/Video, A continuación/Letra).
fn pestanas(ui: &mut Ui, r: Rect, e: f32, opciones: &[(&str, &str)], actual: &str, clave: &str) {
    cristal(ui, r, 12.0 * e, 0.62);
    let w = (r.w - 8.0 * e) / opciones.len() as f32;
    for (i, (valor, texto)) in opciones.iter().enumerate() {
        let zona = Rect::new(r.x + 4.0 * e + i as f32 * w, r.y + 4.0 * e, w, r.h - 8.0 * e);
        let puesta = *valor == actual;
        if puesta || ui.hovered(zona) {
            ui.p.rect(zona, 9.0 * e, BLANCO.with_alpha(if puesta { 0.92 } else { 0.12 }));
        }
        let tinta = if puesta { Color::rgba(0.06, 0.06, 0.08, 1.0) } else { BLANCO.with_alpha(0.75) };
        centrado(ui, texto, zona, TextStyle::new(14.0 * e).weight(700.0).center(), tinta);
        ui.click(zona, Action::LunaWidget(Accion::AjusteMusica(clave.into(), (*valor).into())));
    }
}

/// La lista de Sona: la que suena arriba, marcada, y debajo las que siguen (o las que acabas de oír).
fn cola_sona(ui: &mut Ui, r: Rect, e: f32, c: &Canciones, largo: Option<&str>) {
    let seccion = |ui: &mut Ui, texto: &str, y: f32| {
        con_sombra(ui, texto, Rect::new(r.x + 8.0 * e, y, r.w, 22.0 * e), TextStyle::new(13.0 * e).weight(700.0), BLANCO.with_alpha(0.55));
    };
    seccion(ui, "Sonando", r.y);
    let alto = 62.0 * e;
    fila_sona(ui, Rect::new(r.x, r.y + 28.0 * e, r.w, alto), e, c.actual, true, false, largo);
    if c.atras.is_empty() && c.adelante.is_empty() {
        return;
    }
    let y0 = r.y + 28.0 * e + alto + 16.0 * e;
    let zona = Rect::new(r.x, y0 + 28.0 * e, r.w, r.bottom() - y0 - 28.0 * e);
    let v = Ventana::nueva(c, (zona.h / alto).max(0.0) as usize);
    seccion(ui, v.pie, y0);
    v.cada(ui, zona, alto, |ui, v, fila, _| {
        fila_sona(ui, Rect::new(fila.x, fila.y, fila.w - 8.0 * e, fila.h), e, v, false, c.salta, None);
    });
}

fn fila_sona(ui: &mut Ui, r: Rect, e: f32, v: &Vecina, actual: bool, salta: bool, largo: Option<&str>) {
    let sobre = salta && ui.hovered(r);
    if actual || sobre {
        ui.p.rect(r, 7.0 * e, BLANCO.with_alpha(if actual { 0.10 } else { 0.06 }));
    }
    let foto = Rect::new(r.x + 8.0 * e, r.y + 7.0 * e, r.h - 14.0 * e, r.h - 14.0 * e);
    let ancho_img = v.portada.as_ref().map_or(0, |i| i.width);
    portada(ui, v.portada.as_ref(), &format!("luna_sona_cola:{}:{}:{ancho_img}", v.titulo, v.artista), foto, 4.0 * e);
    if actual || sobre {
        ui.p.rect(foto, 4.0 * e, NEGRO.with_alpha(0.52));
        ui.p.icon(if actual { icons::VOLUME_UP } else { icons::PLAY_ARROW }, foto.center().0, foto.center().1, 24.0 * e, 1.0, BLANCO);
    }
    let x = foto.right() + 14.0 * e;
    let ancho = r.right() - x - if largo.is_some() { 74.0 } else { 12.0 } * e;
    let (e1, e2) = (TextStyle::new(15.5 * e).weight(if actual { 700.0 } else { 600.0 }), TextStyle::new(13.0 * e));
    let (t, ar) = (corto(ui, &v.titulo, e1, ancho), corto(ui, &v.artista, e2, ancho));
    con_sombra(ui, &t, Rect::new(x, r.y + 10.0 * e, ancho, 22.0 * e), e1, BLANCO);
    con_sombra(ui, &ar, Rect::new(x, r.y + 33.0 * e, ancho, 18.0 * e), e2, BLANCO.with_alpha(0.60));
    if let Some(largo) = largo {
        centrado(ui, largo, Rect::new(r.right() - 66.0 * e, r.y, 58.0 * e, r.h), TextStyle::new(13.0 * e).center(), BLANCO.with_alpha(0.60));
    }
    v.clic(ui, r, salta);
}

/// Un texto en los renglones que hagan falta para caber en `ancho`.
pub(super) fn partir(ui: &mut Ui, texto: &str, estilo: TextStyle, ancho: f32) -> Vec<String> {
    if ui.p.measure(texto, estilo).0 <= ancho {
        return vec![texto.to_string()];
    }
    let mut filas = vec![String::new()];
    for palabra in texto.split_whitespace() {
        let fila = filas.last_mut().expect("siempre hay una");
        let junta = if fila.is_empty() { palabra.to_string() } else { format!("{fila} {palabra}") };
        if fila.is_empty() || ui.p.measure(&junta, estilo).0 <= ancho { *fila = junta } else { filas.push(palabra.to_string()) }
    }
    filas
}

/// La letra de Sona: toda la canción en una lista que se desliza sola. El renglón que suena va en blanco, sobre una
/// placa tenue con una rayita del color del álbum; los demás, apagados. Un clic en un renglón lleva la canción ahí.
fn letra_sona(ui: &mut Ui, r: Rect, e: f32, track: &crate::media::Track, al_centro: bool, acento: Color) {
    if sin_letra(ui, r, e, track) {
        return;
    }
    let Some(view) = ui.state.lyrics.clone() else { return };
    let actual = linea_cantada(ui, track).map(|l| l.indice);
    let ultimo = view.lines.len() - 1;
    let foco = suave_en("sona_letra", actual.unwrap_or(0) as f32, 320.0).clamp(0.0, ultimo as f32);
    let estilo = TextStyle::new(28.0 * e).weight(700.0);
    let (renglon, margen) = (40.0 * e, 14.0 * e);
    let base = foco as usize;
    let desde = base.saturating_sub(8);
    let filas: Vec<Vec<String>> = view.lines[desde..=(base + 16).min(ultimo)].iter().map(|l| {
        let texto = l.text.trim();
        partir(ui, if texto.is_empty() { "• • •" } else { texto }, estilo, r.w - 48.0 * e)
    }).collect();
    let alto = |f: &Vec<String>| f.len() as f32 * renglon + margen * 2.0;
    let antes: f32 = filas[..base - desde].iter().map(alto).sum();
    let mut y = r.y + r.h * 0.36 - alto(&filas[base - desde]) * (foco.fract() + 0.5) - antes;
    let puede = track.can_seek || es_sona(&track.app);
    let op = ui.p.opacity;
    ui.p.clip(r);
    for (k, textos) in filas.iter().enumerate() {
        let (i, h) = (desde + k, alto(textos));
        let caja = Rect::new(r.x, y + 3.0 * e, r.w, h - 6.0 * e);
        y += h;
        if caja.bottom() <= r.y || caja.y >= r.bottom() {
            continue;
        }
        let visible = Rect::new(caja.x, caja.y.max(r.y), caja.w, caja.bottom().min(r.bottom()) - caja.y.max(r.y));
        let sobre = puede && ui.hovered(visible);
        let suena = actual == Some(i);
        // Arriba y abajo se desvanece.
        ui.p.opacity = op * ((caja.center().1 - r.y).min(r.bottom() - caja.center().1) / (110.0 * e)).clamp(0.0, 1.0);
        if suena {
            ui.p.rect(caja, 10.0 * e, BLANCO.with_alpha(0.08));
            ui.p.rect(Rect::new(caja.x, caja.y + 8.0 * e, 3.0 * e, caja.h - 16.0 * e), 1.5 * e, acento);
        }
        let alfa = if suena { 1.0 } else if sobre { 0.70 } else if actual.is_some_and(|a| i < a) { 0.26 } else { 0.40 };
        for (n, texto) in textos.iter().enumerate() {
            let fila = Rect::new(caja.x + 20.0 * e, caja.y + margen - 3.0 * e + n as f32 * renglon, caja.w - 40.0 * e, renglon);
            con_sombra(ui, texto, fila, if al_centro { estilo.center() } else { estilo }, BLANCO.with_alpha(alfa));
        }
        ui.p.opacity = op;
        if puede {
            ui.click(visible, Action::LunaWidget(Accion::IrALetra(view.lines[i].at.as_millis() as u64)));
        }
    }
    ui.p.unclip();
    ui.p.opacity = op;
}

struct Vecina {
    salto: i32,
    titulo: String,
    artista: String,
    portada: Option<Arc<IconImage>>,
}

impl Vecina {
    fn clic(&self, ui: &mut Ui, zona: Rect, salta: bool) {
        if salta {
            let silencio = ui.state.volume.is_some_and(|v| v.muted);
            ui.click(zona, Action::LunaWidget(Accion::SaltarA(self.salto, self.titulo.clone(), self.artista.clone(), silencio)));
        }
    }
}

pub(super) fn cristal(ui: &mut Ui, r: Rect, radio: f32, fuerza: f32) {
    ui.p.rect(r, radio, Color::rgba(0.055, 0.055, 0.075, fuerza));
    ui.p.outline(r, radio, 1.0, BLANCO.with_alpha(0.14));
}

/// La portada, o un vinilo si todavía no hay.
pub(super) fn portada(ui: &mut Ui, img: Option<&Arc<IconImage>>, clave: &str, r: Rect, radio: f32) {
    match img {
        Some(img) => ui.p.image(crate::state::image_key(clave), img, r, radio),
        None => {
            ui.p.rect(r, radio, Color::rgba(0.10, 0.10, 0.13, 0.95));
            let (x, y) = r.center();
            ui.p.icon(icons::MUSIC_NOTE, x, y, r.w * 0.4, 1.0, BLANCO.with_alpha(0.45));
        }
    }
}

/// Texto que no se sale de `ancho`: se corta con puntos.
pub(super) fn corto(ui: &mut Ui, texto: &str, estilo: TextStyle, ancho: f32) -> String {
    if ui.p.measure(texto, estilo).0 <= ancho {
        return texto.to_string();
    }
    let letras: Vec<char> = texto.chars().collect();
    let (mut lo, mut hi) = (0, letras.len());
    while lo < hi {
        let m = (lo + hi).div_ceil(2);
        let t: String = letras[..m].iter().collect::<String>().trim_end().to_string() + "…";
        if ui.p.measure(&t, estilo).0 <= ancho { lo = m } else { hi = m - 1 }
    }
    letras[..lo].iter().collect::<String>().trim_end().to_string() + "…"
}

/// Qué tan claro va el reloj con el color del álbum: con menos no se leía sobre los videos.
const LUZ_RELOJ: f32 = 0.80;

/// El reloj de Vitrina: la fecha y, debajo, la hora delgada y estirada. `letra` vacía = la suya.
fn reloj(ui: &mut Ui, r: Rect, e: f32, fecha: &str, texto: &str, color: Color, letra: &str) {
    con_sombra(ui, fecha, Rect::new(r.x, r.y, r.w, 26.0 * e), TextStyle::new(20.0 * e).weight(650.0).center(), color);
    // Una letra delgada estirada a lo alto.
    let (cx, cy) = (r.center().0, r.y + 30.0 * e + (r.h - 30.0 * e) / 2.0);
    let letra = if letra.is_empty() { "Bahnschrift" } else { letra };
    let mide = ui.p.measure(texto, TextStyle::new(152.0 * e).face(letra).weight(300.0)).0 * 0.66;
    let tam = 152.0 * e * (r.w * 0.97 / mide.max(1.0)).min(1.0); // con segundos o AM, que quepa
    let caja = Rect::new(r.x - r.w / 2.0, cy - tam * 0.66, r.w * 2.0, tam * 1.32);
    let estilo = TextStyle::new(tam).face(letra).weight(300.0).center();
    ui.p.estirado(0.66, 2.45, cx, cy, |p| {
        p.text(texto, Rect::new(caja.x + 2.0 * e, caja.y + 1.5 * e, caja.w, caja.h), estilo, NEGRO.with_alpha(0.30));
        // Un filo claro, como vidrio de color.
        p.text(texto, Rect::new(caja.x - 1.3 * e, caja.y - 0.6 * e, caja.w, caja.h), estilo, BLANCO.mix(color, 0.45).with_alpha(0.70));
        p.text(texto, caja, estilo, color.with_alpha(0.94));
    });
}

// ---------------------------------------------------------------- las canciones, con la rueda

/// Lo que suena y lo que tiene a los lados: `atras`, la más reciente primero; `adelante`, en su orden.
struct Canciones<'a> {
    actual: &'a Vecina,
    atras: &'a [Vecina],
    adelante: &'a [Vecina],
    salta: bool,
    /// De mentira (las fotos de Construir): no toca lo que se recorrió en la de verdad.
    muestra: bool,
}

/// Cuánto se recorrió con la rueda y en qué canción: la lista (0) y los álbumes (1).
static GIROS: Mutex<[(String, i32); 2]> = Mutex::new([(String::new(), 0), (String::new(), 0)]);

pub(super) fn girar(cual: usize, d: i32) {
    if let Ok(mut g) = GIROS.lock() && let Some(g) = g.get_mut(cual) {
        g.1 += d;
    }
}

/// Cuánto va, entre `min` (las que ya sonaron) y `max` (las que siguen). Al cambiar de canción vuelve a la que suena.
fn giro(cual: usize, cancion: &str, min: i32, max: i32) -> i32 {
    let Ok(mut g) = GIROS.lock() else { return 0 };
    let g = &mut g[cual];
    if g.0 != cancion {
        *g = (cancion.to_string(), 0);
    }
    g.1 = g.1.clamp(min, max.max(min));
    g.1
}

/// Lo que se ve de la lista: las que ya sonaron (de la más vieja a la última) y luego las que siguen.
struct Ventana<'a> {
    filas: Vec<&'a Vecina>,
    /// Cuántas del principio ya sonaron.
    pasadas: usize,
    /// La primera fila que se ve (con decimales mientras se desliza).
    visto: f32,
    pie: &'static str,
}

impl<'a> Ventana<'a> {
    fn nueva(c: &Canciones<'a>, caben: usize) -> Self {
        // Mientras no se sabe lo que sigue, salen las de hace poco, la última primero.
        let pasadas = if c.adelante.is_empty() { 0 } else { c.atras.len() };
        let filas: Vec<&Vecina> = if pasadas == 0 && c.adelante.is_empty() { c.atras.iter().collect() }
            else { c.atras.iter().rev().chain(c.adelante).collect() };
        let max = filas.len() as i32 - pasadas as i32 - caben as i32;
        let va = if c.muestra { 0 } else { giro(0, &format!("{}\t{}", c.actual.titulo, c.actual.artista), -(pasadas as i32), max.max(0)) };
        let pie = if c.adelante.is_empty() { "Escuchaste hace poco" } else if va < 0 { "Ya sonaron" } else { "A continuación" };
        let inicio = (pasadas as i32 + va) as f32;
        Self { visto: if c.muestra { inicio } else { suave_en("musica_lista", inicio, 170.0) }, filas, pasadas, pie }
    }

    /// Cada fila que asoma en `zona`, con lo que se desvanece en las orillas; la rueda las recorre.
    fn cada(&self, ui: &mut Ui, zona: Rect, alto: f32, mut pinta: impl FnMut(&mut Ui, &'a Vecina, Rect, bool)) {
        ui.scroll(zona, Action::LunaWidget(Accion::GirarLista(0, 0)));
        let caben = zona.h / alto;
        let op = ui.p.opacity;
        for i in self.visto.floor() as usize..self.filas.len().min((self.visto + caben).ceil() as usize) {
            let y = i as f32 - self.visto;
            // La que va entrando o saliendo no se corta: aparece y desaparece.
            let asoma = (1.0 + y.min(0.0)).min(caben - y).clamp(0.0, 1.0);
            if asoma < 0.4 {
                continue;
            }
            let paso = i < self.pasadas;
            ui.p.opacity = op * ((asoma - 0.4) / 0.6).min(1.0) * if paso { 0.62 } else { 0.96 - 0.4 * (y / caben).max(0.0) };
            pinta(ui, self.filas[i], Rect::new(zona.x, zona.y + y * alto, zona.w, alto), paso);
        }
        ui.p.opacity = op;
        // Una rayita dice en qué parte vas, si no caben todas.
        let n = self.filas.len() as f32;
        if n > caben && caben >= 1.0 {
            let largo = (zona.h * caben / n).max(18.0);
            let y = zona.y + (zona.h - largo) * (self.visto / (n - caben.floor()).max(1.0)).clamp(0.0, 1.0);
            ui.p.rect(Rect::new(zona.right() - 3.0, y, 3.0, largo), 1.5, BLANCO.with_alpha(if ui.hovered(zona) { 0.45 } else { 0.18 }));
        }
    }
}

/// Un renglón: la portada (si `foto`), el nombre y el artista.
#[allow(clippy::too_many_arguments)]
fn renglon(ui: &mut Ui, v: &Vecina, fila: Rect, e: f32, salta: bool, foto: bool, tinta: Color) {
    let sobre = salta && ui.hovered(fila);
    if sobre {
        ui.p.opacity = ui.p.opacity.max(0.9);
        ui.p.rect(fila, 10.0 * e, tinta.with_alpha(0.12));
    }
    let mut x = fila.x + 6.0 * e;
    if foto {
        let caja = Rect::new(x, fila.y + 5.0 * e, 42.0 * e, 42.0 * e);
        portada(ui, v.portada.as_ref(), &clave_de("luna_vit_lista", v), caja, 5.0 * e);
        x = caja.right() + 12.0 * e;
    }
    let ancho = fila.right() - x - 10.0 * e;
    let (e1, e2) = (TextStyle::new(14.5 * e).weight(600.0), TextStyle::new(12.0 * e));
    let (t, ar) = (corto(ui, &v.titulo, e1, ancho), corto(ui, &v.artista, e2, ancho));
    let y = fila.y + if foto { 6.0 } else { 2.0 } * e;
    con_sombra(ui, &t, Rect::new(x, y, ancho, 20.0 * e), e1, tinta.with_alpha(0.92));
    con_sombra(ui, &ar, Rect::new(x, y + 20.0 * e, ancho, 17.0 * e), e2, tinta.with_alpha(0.60));
    v.clic(ui, fila, salta);
}

/// La lista: arriba la que suena, salida hacia el frente en una placa de vidrio; debajo las demás.
fn lista(ui: &mut Ui, r: Rect, e: f32, c: &Canciones, paleta: &[Color; 4], tinta: Color) {
    let placa = Rect::new(r.x + 4.0 * e, r.y + 66.0 * e, r.w - 12.0 * e, 76.0 * e);
    let (y0, alto) = (placa.bottom() + 10.0 * e, 56.0 * e);
    let zona = Rect::new(r.x + 16.0 * e, y0, r.w - 34.0 * e, r.bottom() - y0);
    let v = Ventana::nueva(c, (zona.h / alto) as usize);
    let x0 = r.x + 22.0 * e;
    // Cuatro portadas juntas, como la de una lista.
    let mosaico = Rect::new(x0, r.y + 6.0 * e, 50.0 * e, 50.0 * e);
    let otras = if c.adelante.is_empty() { c.atras } else { c.adelante };
    for (i, w) in std::iter::once(c.actual).chain(otras).take(4).enumerate() {
        let m = 25.0 * e;
        let caja = Rect::new(mosaico.x + (i % 2) as f32 * m, mosaico.y + (i / 2) as f32 * m, m, m);
        portada(ui, w.portada.as_ref(), &clave_de("luna_vit_mos", w), caja, 2.0 * e);
    }
    let x = mosaico.right() + 12.0 * e;
    con_sombra(ui, "Sigue sonando", Rect::new(x, r.y + 9.0 * e, r.right() - x, 24.0 * e), TextStyle::new(17.0 * e).weight(750.0), tinta);
    con_sombra(ui, v.pie, Rect::new(x, r.y + 32.0 * e, r.right() - x, 18.0 * e), TextStyle::new(12.5 * e), tinta.with_alpha(0.72));
    // La que suena.
    let acento = vivo(paleta[0], 0.66);
    ui.p.rect(Rect::new(placa.x + 1.0 * e, placa.y + 5.0 * e, placa.w, placa.h), 13.0 * e, acento.with_alpha(0.85));
    ui.p.rect(placa, 13.0 * e, vivo(paleta[2], 0.36).mix(Color::rgba(0.42, 0.42, 0.44, 1.0), 0.55));
    ui.p.outline(placa, 13.0 * e, 1.6, acento.mix(BLANCO, 0.35).with_alpha(0.80));
    let foto = Rect::new(placa.x + 12.0 * e, placa.y + 11.0 * e, 54.0 * e, 54.0 * e);
    portada(ui, c.actual.portada.as_ref(), &clave_de("luna_vit_lista", c.actual), foto, 7.0 * e);
    let x = foto.right() + 13.0 * e;
    let ancho = placa.right() - x - 44.0 * e;
    let (e1, e2) = (TextStyle::new(16.0 * e).weight(700.0), TextStyle::new(13.0 * e));
    let (t, ar) = (corto(ui, &c.actual.titulo, e1, ancho), corto(ui, &c.actual.artista, e2, ancho));
    con_sombra(ui, &t, Rect::new(x, placa.y + 15.0 * e, ancho, 23.0 * e), e1, vivo(paleta[0], 0.76));
    con_sombra(ui, &ar, Rect::new(x, placa.y + 39.0 * e, ancho, 19.0 * e), e2, tinta.with_alpha(0.82));
    let bandas = ui.state.spectrum.bands;
    for i in 0..4 { // las barritas que bailan
        let h = (4.0 + 15.0 * bandas[(i * 5 + 1) % bandas.len()].clamp(0.0, 1.0)) * e;
        ui.p.rect(Rect::new(placa.right() - (34.0 - 6.0 * i as f32) * e, placa.y + 54.0 * e - h, 3.4 * e, h), 1.5 * e, acento);
    }
    v.cada(ui, zona, alto, |ui, v, fila, _| {
        renglon(ui, v, Rect::new(fila.x, fila.y, fila.w - 6.0 * e, fila.h - 4.0 * e), e, c.salta, true, tinta);
    });
}

/// Solo los nombres, sin portadas: ocupa poco.
fn lista_de_nombres(ui: &mut Ui, r: Rect, e: f32, c: &Canciones, paleta: &[Color; 4], tinta: Color) {
    let acento = vivo(paleta[0], 0.72);
    let actual = Rect::new(r.x, r.y + 6.0 * e, r.w, 44.0 * e);
    ui.p.rect(Rect::new(r.x + 2.0 * e, actual.y + 4.0 * e, 3.0 * e, 34.0 * e), 1.5 * e, acento);
    renglon(ui, c.actual, Rect::new(actual.x + 6.0 * e, actual.y, actual.w - 6.0 * e, actual.h), e, false, false, acento);
    let y0 = actual.bottom() + 26.0 * e;
    let zona = Rect::new(r.x + 6.0 * e, y0, r.w - 6.0 * e, r.bottom() - y0);
    let v = Ventana::nueva(c, (zona.h / (44.0 * e)) as usize);
    con_sombra(ui, v.pie, Rect::new(r.x + 12.0 * e, y0 - 20.0 * e, r.w, 16.0 * e), TextStyle::new(11.5 * e).weight(650.0), tinta.with_alpha(0.55));
    v.cada(ui, zona, 44.0 * e, |ui, v, fila, _| {
        renglon(ui, v, Rect::new(fila.x, fila.y, fila.w - 6.0 * e, fila.h - 2.0 * e), e, c.salta, false, tinta);
    });
}

// ---------------------------------------------------------------- las piezas que se diseñan en Construir
// 2026-12-23, usuario: "el reloj y los demás widgets me deben dejar modificar su diseño con Construir de Moon". El reloj, la
// lista y la letra de Vitrina son piezas del escritorio como cualquier otra: Construir les cambia diseño, letra, color, tamaño,
// lugar y animación. Al abrir Construir en Música, la tira las suelta (Obra.tsx) y el reproductor deja de dibujar las suyas.

/// ¿El reloj, la lista y la letra ya son piezas aparte?
pub(super) fn sueltas(ui: &Ui) -> bool {
    ui.config.desktop.widgets.iter().any(|w| w.kind == "music" && w.style == "luna_disco" && w.option("piezas") == "sueltas")
}

fn se_pisan(a: Rect, b: Rect) -> bool {
    a.x < b.right() && b.x < a.right() && a.y < b.bottom() && b.y < a.bottom()
}

/// Una pieza de Música que ahora no va: es de otro diseño, no suena nada, se apagó en los ajustes o taparía su panel.
pub(super) fn escondida(ui: &Ui, w: &Widget, r: Rect, editando: bool) -> bool {
    let a = ajustes();
    let suya = w.kind == "lyrics" && w.style == "luna_genero";
    let en = match w.option("musica") {
        "" if suya && sueltas(ui) => "vitrina",
        otro => otro,
    };
    if !en.is_empty() && en != a.estilo {
        return true;
    }
    if editando || (suya && !sueltas(ui)) {
        return false;
    }
    // 2026-12-30: las estadísticas y el buscador de Sona tapaban media lista de canciones.
    if (!en.is_empty() || matches!(w.kind.as_str(), "luna_lista" | "lyrics")) && luna_motor::abierta() {
        return true;
    }
    let suena = suena_vinilo(ui.state.media.as_ref());
    let callada = match w.kind.as_str() {
        "clock" | "luna_reloj" => en == "vitrina" && !a.reloj,
        "luna_lista" => !suena || (en == "vitrina" && !a.lista),
        "lyrics" if !en.is_empty() => !suena || edit_sonando() || (en == "vitrina" && a.centro == "albumes"),
        _ => false,
    };
    let tapa = || PANEL.load(Ordering::Relaxed) && CAJA_PANEL.lock().is_ok_and(|c| c.is_some_and(|c| se_pisan(c, r)));
    callada || (!matches!(w.kind.as_str(), "music" | "visualizer") && tapa())
}

/// El color que se le puso a la pieza; `None` = el del álbum.
fn color_propio(ui: &Ui, w: &Widget) -> Option<Color> {
    match w.color.as_str() {
        "primary" | "" => None,
        "secondary" => Some(ui.pal.secondary),
        "tertiary" => Some(ui.pal.tertiary),
        hex => moon_config::parse_hex(hex).map(Color::from_u32),
    }
}

fn tinta_de(w: &Widget) -> Color {
    moon_config::parse_hex(w.option("texto")).map_or(BLANCO, Color::from_u32)
}

/// Los colores del álbum, con los que se le hayan puesto a la pieza.
fn paleta_de(ui: &Ui, w: &Widget, a: &Ajustes) -> [Color; 4] {
    let mut p = colores(ui, a);
    if let Some(c) = color_propio(ui, w) {
        p = [c; 4];
    }
    if let Some(c) = moon_config::parse_hex(w.option("color2")).map(Color::from_u32) {
        (p[1], p[2]) = (c, c);
    }
    p
}

fn hora_de(ui: &Ui, w: &Widget) -> String {
    crate::modules::clocks::full_time(w, &ui.state.clock, ui.config.services.use_twelve_hour_clock, false)
}

pub fn reloj_pieza(ui: &mut Ui, w: &Widget, r: Rect) {
    let e = (r.w / 800.0).min(r.h / 306.0);
    let alto = 306.0 * e;
    let caja = Rect::new(r.x, r.y + (r.h - alto) / 2.0, r.w, alto);
    let color = color_propio(ui, w).unwrap_or_else(|| {
        if suena_vinilo(ui.state.media.as_ref()) { vivo(colores(ui, &ajustes())[0], LUZ_RELOJ) } else { tinta_de(w) }
    });
    let (fecha, hora) = (fecha_de(ui, w), hora_de(ui, w));
    reloj(ui, caja, e, &fecha, &hora, color, &w.font);
}

fn de_muestra() -> [Vecina; 7] {
    ["Tu canción", "La que sigue", "Otra más", "Y otra", "Una tranquila", "La de siempre", "Para cerrar"]
        .map(|t| Vecina { salto: 0, titulo: t.into(), artista: "Artista".into(), portada: None })
}

/// `muestra`: es una vista previa de Construir, con canciones de mentira.
pub(super) fn lista_pieza(ui: &mut Ui, w: &Widget, r: Rect, muestra: bool) {
    let a = ajustes();
    let (paleta, tinta) = (paleta_de(ui, w, &a), tinta_de(w));
    let e = w.number("contenido").map_or(1.0, |v| (v / 100.0).clamp(0.4, 2.0));
    let track = ui.state.media.clone().filter(|t| !muestra && titulo_real(&t.title));
    let falsas = de_muestra();
    let (actual, atras, adelante, salta) = match &track {
        Some(t) => {
            let (atras, adelante) = vecinas(ui);
            (Some(de_la_que_suena(t)), atras, adelante, es_motor(&t.app) && !saltando())
        }
        None => (None, Vec::new(), Vec::new(), false),
    };
    let c = match &actual {
        Some(actual) => Canciones { actual, atras: &atras, adelante: &adelante, salta, muestra: false },
        None => Canciones { actual: &falsas[0], atras: &falsas[5..], adelante: &falsas[1..], salta: false, muestra: true },
    };
    match w.style.as_str() {
        "abanico" => caratulas(ui, r, (r.w / 808.0).min(r.h / 372.0), &c, &paleta),
        "nombres" => lista_de_nombres(ui, r, e, &c, &paleta, tinta),
        "sona" => cola_sona(ui, r.inset(10.0 * e), e, &c, None),
        _ => lista(ui, r, e, &c, &paleta, tinta),
    }
}

/// La letra de Vitrina en su pieza. Lo que se mueva en el panel del engrane también cuenta.
pub(super) fn letra_pieza(ui: &mut Ui, w: &Widget, r: Rect, pantalla: Rect, editando: bool) {
    let a = ajustes();
    let paleta = paleta_de(ui, w, &a);
    let p = a.perfil();
    let (mut donde, _) = acomodar(r, pantalla, p.letra_x, p.letra_y, p.letra_tam);
    let mut e = (donde.w / 700.0).min(donde.h / 392.0);
    let track = ui.state.media.clone().filter(|t| t.playing && titulo_real(&t.title));
    let Some(track) = track else {
        if editando {
            let estilo = TextStyle::new(54.0 * e).weight(800.0).center();
            centrado(ui, "Aquí va la letra", donde, estilo, vivo(paleta[1], 0.70));
        }
        return;
    };
    if a.estilo == "vitrina" && a.centro == "portada" {
        // La portada a la izquierda y la letra en lo que queda.
        let ancho = (donde.w * 1.2).min(pantalla.w);
        donde = Rect::new((donde.center().0 - ancho / 2.0).max(pantalla.x), donde.y, ancho, donde.h);
        let foto = Rect::new(donde.x, donde.center().1 - 168.0 * e, 262.0 * e, 336.0 * e);
        let giro = ui.p.begin_tilt(foto, 14.0, 0.0);
        tarjeta(ui, foto, e, &de_la_que_suena(&track), &paleta, 1.0);
        ui.p.end_tilt(giro);
        donde = Rect::new(foto.right() + 20.0 * e, donde.y, donde.right() - foto.right() - 20.0 * e, donde.h);
        e = e.min(donde.w / 520.0);
    }
    letra(ui, donde, e, &track, &a, &paleta);
}

fn clave_de(donde: &str, v: &Vecina) -> String {
    format!("{donde}:{}:{}:{}", v.titulo, v.artista, v.portada.as_ref().map_or(0, |i| i.width))
}

/// Una tarjeta de cristal: la portada y, debajo, su nombre sobre el color del álbum.
fn tarjeta(ui: &mut Ui, r: Rect, e: f32, v: &Vecina, paleta: &[Color; 4], tam: f32) {
    let k = e * tam;
    let radio = 20.0 * k;
    ui.p.rect(r, radio, vivo(paleta[2], 0.24).mix(Color::rgba(0.20, 0.21, 0.23, 1.0), 0.45).with_alpha(0.94));
    ui.p.outline(r, radio, 1.6, vivo(paleta[1], 0.66).mix(BLANCO, 0.45).with_alpha(0.62));
    let m = 11.0 * k;
    let foto = Rect::new(r.x + m, r.y + m, r.w - 2.0 * m, r.w - 2.0 * m);
    portada(ui, v.portada.as_ref(), &clave_de("luna_vit_tarjeta", v), foto, 11.0 * k);
    let (e1, e2) = (TextStyle::new(17.5 * k).weight(700.0).center(), TextStyle::new(14.0 * k).center());
    let ancho = r.w - 28.0 * k;
    let (t, ar) = (corto(ui, &v.titulo, e1, ancho), corto(ui, &v.artista, e2, ancho));
    let y = foto.bottom() + (r.bottom() - foto.bottom() - 46.0 * k) / 2.0;
    con_sombra(ui, &t, Rect::new(r.x + 14.0 * k, y, ancho, 25.0 * k), e1, BLANCO);
    con_sombra(ui, &ar, Rect::new(r.x + 14.0 * k, y + 25.0 * k, ancho, 20.0 * k), e2, BLANCO.with_alpha(0.76));
}

/// Las portadas en abanico: la que suena al frente; a la izquierda las que ya pasaron y a la derecha las que siguen. La
/// rueda trae al frente las de un lado o del otro; un clic en la del frente, si no es la que suena, la pone.
fn caratulas(ui: &mut Ui, r: Rect, e: f32, c: &Canciones, paleta: &[Color; 4]) {
    let (cx, cy) = r.center();
    let base = c.atras.len();
    let clave = format!("{}\t{}", c.actual.titulo, c.actual.artista);
    let va = if c.muestra { 0 } else { giro(1, &clave, -(base as i32), c.adelante.len() as i32) };
    let todas: Vec<&Vecina> = c.atras.iter().rev().chain([c.actual]).chain(c.adelante).collect();
    let frente = (base as i32 + va) as usize;
    let (mut izquierda, mut derecha): (Vec<&Vecina>, Vec<&Vecina>) =
        (todas[..frente].iter().rev().copied().collect(), todas[frente + 1..].to_vec());
    if c.adelante.is_empty() && va == 0 {
        // Si todavía no se sabe lo que sigue, las anteriores llenan los dos lados.
        izquierda = c.atras.iter().step_by(2).collect();
        derecha = c.atras.iter().skip(1).step_by(2).collect();
    }
    ui.scroll(r, Action::LunaWidget(Accion::GirarLista(1, 0)));
    for i in (0..2).rev() {
        for (lado, vecinas) in [(-1.0_f32, &izquierda), (1.0, &derecha)] {
            let Some(v) = vecinas.get(i) else { continue };
            let n = i as f32;
            let tam = 0.88 - 0.13 * n;
            let (w, h) = (262.0 * tam * e, 336.0 * tam * e);
            let caja = Rect::new(cx + lado * (184.0 + 116.0 * n) * e - w / 2.0, cy - h / 2.0, w, h);
            let giro = ui.p.begin_tilt(caja, -lado * (30.0 + 10.0 * n), 0.0);
            tarjeta(ui, caja, e, v, paleta, tam);
            ui.p.rect(caja, 20.0 * tam * e, NEGRO.with_alpha(0.12 + 0.14 * n));
            ui.p.end_tilt(giro);
            // Solo la parte que asoma: lo demás lo tapa la de enfrente.
            let asoma = 92.0 * e;
            let zona = if lado < 0.0 { Rect::new(caja.x, caja.y, asoma, caja.h) } else { Rect::new(caja.right() - asoma, caja.y, asoma, caja.h) };
            v.clic(ui, zona, c.salta && !std::ptr::eq(*v, c.actual));
        }
    }
    let caja = Rect::new(cx - 131.0 * e, cy - 168.0 * e, 262.0 * e, 336.0 * e);
    ui.p.glow(caja, 20.0 * e, NEGRO.with_alpha(0.75), 26.0 * e);
    tarjeta(ui, caja, e, todas[frente], paleta, 1.0);
    todas[frente].clic(ui, caja, c.salta && va != 0);
}

/// Los controles en una cápsula: botones, portada, nombre con el tiempo debajo, y a la derecha la letra, el volumen y
/// los ajustes.
fn capsula(ui: &mut Ui, r: Rect, e: f32, track: &crate::media::Track, suena: bool, centro: &str) {
    ui.p.rect(r, r.h / 2.0, Color::rgba(0.20, 0.20, 0.215, 0.80));
    ui.p.outline(r, r.h / 2.0, 1.0, BLANCO.with_alpha(0.16));
    let cy = r.center().1;
    let mut x = r.x + 42.0 * e;
    for (icono, control, tam) in [
        (icons::SKIP_PREVIOUS, crate::media::Control::Previous, 28.0),
        (if suena { icons::PAUSE } else { icons::PLAY_ARROW }, crate::media::Control::PlayPause, 34.0),
        (icons::SKIP_NEXT, crate::media::Control::Next, 28.0),
    ] {
        let b = Rect::new(x - 22.0 * e, cy - 22.0 * e, 44.0 * e, 44.0 * e);
        ui.p.icon(icono, x, cy, (if ui.hovered(b) { tam + 3.0 } else { tam }) * e, 1.0, BLANCO);
        ui.click(b, Action::Media(control));
        x += 48.0 * e;
    }
    let actual = de_la_que_suena(track);
    let foto = Rect::new(x - 8.0 * e, r.y + 12.0 * e, r.h - 24.0 * e, r.h - 24.0 * e);
    portada(ui, actual.portada.as_ref(), &clave_de("luna_vit_barra", &actual), foto, 7.0 * e);
    let tx = foto.right() + 13.0 * e;
    let fin = r.right() - 236.0 * e;
    let ancho = fin - tx;
    let estilo = TextStyle::new(14.5 * e).weight(700.0);
    let nombre = corto(ui, &track.title, estilo, ancho * 0.62);
    let w = ui.p.measure(&nombre, estilo).0;
    con_sombra(ui, &nombre, Rect::new(tx, r.y + 13.0 * e, ancho, 21.0 * e), estilo, BLANCO);
    let e2 = TextStyle::new(13.0 * e);
    let resto = ancho - w - 12.0 * e;
    let autor = corto(ui, &actual.artista, e2, resto);
    con_sombra(ui, &autor, Rect::new(tx + w + 10.0 * e, r.y + 13.5 * e, resto, 20.0 * e), e2, BLANCO.with_alpha(0.68));
    linea_de_tiempo(ui, Rect::new(tx, r.y + 39.0 * e, ancho, 20.0 * e));
    // La letra: sola o junto a la portada (los álbumes se eligen en los ajustes).
    let b = Rect::new(fin + 16.0 * e, cy - 18.0 * e, 36.0 * e, 36.0 * e);
    let puesta = centro != "albumes";
    if puesta || ui.hovered(b) {
        ui.p.rect(b, 18.0 * e, BLANCO.with_alpha(if puesta { 0.20 } else { 0.10 }));
    }
    ui.p.icon(icons::CHAT, b.center().0, b.center().1, 21.0 * e, if puesta { 1.0 } else { 0.0 }, BLANCO);
    let sigue = if centro == "letra" { "portada" } else { "letra" };
    ui.click(b, Action::LunaWidget(Accion::AjusteMusica("centro".into(), sigue.into())));
    boton_volumen(ui, Rect::new(b.right() + 8.0 * e, cy - 16.0 * e, (r.right() - 92.0 * e - b.right() - 8.0 * e).min(122.0 * e), 32.0 * e));
    lupa(ui, (r.right() - 72.0 * e, cy), e);
    engrane(ui, (r.right() - 36.0 * e, cy), e);
}

/// ¿No hay letra que mostrar? Lo dice en su lugar, en vez de poner otra cosa (2026-12-23: "en la parte de en medio salen
/// los discos en vez de las letras").
fn sin_letra(ui: &mut Ui, r: Rect, e: f32, track: &crate::media::Track) -> bool {
    if ui.state.lyrics.as_ref().is_some_and(|l| !l.lines.is_empty()) {
        return false;
    }
    let texto = if super::letra_descartada(track) { "Esta versión no tiene letra sincronizada" } else { "Buscando la letra…" };
    centrado(ui, texto, r, TextStyle::new(20.0 * e).weight(550.0).center(), BLANCO.with_alpha(0.55));
    true
}

fn letra(ui: &mut Ui, r: Rect, e: f32, track: &crate::media::Track, a: &Ajustes, paleta: &[Color; 4]) {
    if sin_letra(ui, r, e, track) {
        return;
    }
    let Some(linea) = linea_cantada(ui, track) else { return };
    let acento = vivo(paleta[1], 0.66);
    if a.perfil().letra == "pez" {
        ojo_de_pez(ui, r, e, &linea, acento);
        return;
    }
    if a.perfil().letra == "sube" {
        renglones(ui, r, e, &linea, acento);
        return;
    }
    if linea.edades.iter().any(Option::is_some) {
        let perfil = perfil_musical(ui);
        let genero = super::estilo_de(&track.title, &track.artist);
        luna_letra_estilos::dibujar(ui, r.inset(10.0 * e), &linea, &genero, perfil, brillante(acento, 0.66), letra_elegida());
    }
}

/// Reparte las palabras en renglones que caben en `ancho`: (renglón, x) de cada una y cuántos renglones son.
fn repartir(anchos: &[f32], espacio: f32, ancho: f32) -> (Vec<(usize, f32)>, usize) {
    let (mut fila, mut x) = (0, 0.0);
    let lugares = anchos.iter().map(|w| {
        if x > 0.0 && x + w > ancho {
            fila += 1;
            x = 0.0;
        }
        let aqui = (fila, x);
        x += w + espacio;
        aqui
    }).collect();
    (lugares, fila + 1)
}

/// Las palabras en renglones cortos (`tope` letras), los que hagan falta para que no pasen de cinco.
fn renglones_cortos(largos: &[usize]) -> Vec<Vec<usize>> {
    for tope in 10.. {
        let mut filas: Vec<(usize, Vec<usize>)> = Vec::new();
        for (i, n) in largos.iter().enumerate() {
            match filas.last_mut() {
                Some((usado, fila)) if *usado + 1 + n <= tope => {
                    *usado += 1 + n;
                    fila.push(i);
                }
                _ => filas.push((*n, vec![i])),
            }
        }
        if filas.len() <= 5 {
            return filas.into_iter().map(|(_, f)| f).collect();
        }
    }
    Vec::new()
}

/// «Ojo de pez»: el renglón apilado en palabras gruesas, hinchado como visto por una lente; cada palabra brota al cantarse.
fn ojo_de_pez(ui: &mut Ui, r: Rect, e: f32, linea: &LineaCantada, acento: Color) {
    if linea.palabras.is_empty() {
        return;
    }
    let largos: Vec<usize> = linea.palabras.iter().map(|p| p.chars().count()).collect();
    let filas = renglones_cortos(&largos);
    let mut tam = (r.h / filas.len() as f32 * 0.92).min(92.0 * e);
    let medir = |ui: &mut Ui, fila: &[usize], tam: f32| -> f32 {
        let estilo = TextStyle::new(tam).weight(900.0);
        fila.iter().map(|i| ui.p.measure(&linea.palabras[*i], estilo).0).sum::<f32>() + (fila.len() - 1) as f32 * tam * 0.26
    };
    let ancho = filas.iter().map(|f| medir(ui, f, tam)).fold(1.0_f32, f32::max);
    tam *= (r.w * 0.86 / ancho).min(1.0);
    let estilo = TextStyle::new(tam).weight(900.0);
    let alto = tam * 0.98;
    let (cx, cy) = r.center();
    let (rx, ry) = ((ancho.min(r.w * 0.86) / 2.0).max(tam * 1.6), (alto * filas.len() as f32 / 2.0).max(tam));
    let op = ui.p.opacity;
    // Un rato después de la última palabra se va, como en las partes sin letra.
    let ultima = linea.edades.last().copied().flatten().unwrap_or(0.0);
    ui.p.opacity = op * (1.0 - ((ultima - 5.0) / 0.8).clamp(0.0, 1.0));
    for (n, fila) in filas.iter().enumerate() {
        let y = (n as f32 - (filas.len() - 1) as f32 / 2.0) * alto;
        let mut x = -medir(ui, fila, tam) / 2.0;
        for i in fila {
            // Sin tiempos por palabra, entran una tras otra.
            let edad = linea.edades[*i].map(|s| if linea.por_palabra { s } else { s - *i as f32 * 0.11 }).filter(|s| *s >= 0.0);
            for letra in linea.palabras[*i].chars() {
                let letra = letra.to_string();
                let w = ui.p.measure(&letra, estilo).0;
                let medio = x + w / 2.0;
                x += w;
                let Some(edad) = edad else { continue };
                let (u, v) = ((medio / rx).clamp(-1.2, 1.2), y / ry);
                // La lente: crece al centro y los renglones de arriba y abajo se curvan alrededor.
                let crece = 1.16 - 0.24 * u * u - 0.10 * v * v;
                let brota = ease(edad / 0.20);
                let (px, py) = (cx + medio * (1.08 - 0.10 * u * u), cy + y * (1.10 - 0.30 * u * u));
                let gira = (-0.60 * u * y / rx).atan().to_degrees();
                let caja = Rect::new(px - w, py - tam * 0.75, w * 2.0, tam * 1.5);
                let centrada = estilo.center();
                ui.p.push_motion(0.0, (1.0 - brota) * 16.0 * e, gira, crece * (0.80 + 0.20 * brota), px, py);
                let resplandor = 0.10 + 0.25 * (-edad / 0.5).exp();
                for d in [2.5, 5.0] {
                    for (dx, dy) in [(-d, 0.0), (d, 0.0), (0.0, -d), (0.0, d)] {
                        ui.p.text(&letra, Rect::new(caja.x + dx * e, caja.y + dy * e, caja.w, caja.h), centrada,
                            BLANCO.mix(acento, 0.35).with_alpha(resplandor * 0.45 * brota));
                    }
                }
                ui.p.text(&letra, Rect::new(caja.x, caja.y + 3.0 * e, caja.w, caja.h), centrada, NEGRO.with_alpha(0.28 * brota));
                ui.p.text(&letra, caja, centrada, BLANCO.with_alpha(brota));
                ui.p.pop_transform();
            }
            x += tam * 0.26;
        }
    }
    ui.p.opacity = op;
}

/// «Renglones que suben»: el que se canta grande, encendiéndose palabra por palabra; arriba el que pasó y abajo los que
/// vienen. Al cambiar de renglón todo sube.
fn renglones(ui: &mut Ui, r: Rect, e: f32, linea: &LineaCantada, acento: Color) {
    let Some(view) = ui.state.lyrics.clone() else { return };
    let edad = linea.edades.iter().flatten().copied().fold(0.0_f32, f32::max);
    let sube = (1.0 - ease(edad / 0.42)) * 46.0 * e;
    let grande = TextStyle::new(50.0 * e).weight(800.0);
    let chico = TextStyle::new(27.0 * e).weight(650.0);
    let anchos: Vec<f32> = linea.palabras.iter().map(|p| ui.p.measure(p, grande).0).collect();
    let (puestos, filas) = repartir(&anchos, 13.0 * e, r.w);
    let alto = 60.0 * e;
    let y0 = r.center().1 - alto * filas.min(4) as f32 / 2.0 + sube;
    let op = ui.p.opacity;
    ui.p.clip(r);
    for ((palabra, cuando), ((fila, x), w)) in linea.palabras.iter().zip(&linea.edades).zip(puestos.iter().zip(&anchos)) {
        let caja = Rect::new(r.x + x, y0 + *fila as f32 * alto, w + 12.0 * e, alto);
        match cuando {
            Some(s) => {
                let luz = (-s / 0.5).exp();
                con_sombra(ui, palabra, caja, grande, BLANCO.mix(acento, 0.75 * luz));
            }
            None => con_sombra(ui, palabra, caja, grande, BLANCO.with_alpha(0.32)),
        }
    }
    let otro = |ui: &mut Ui, i: Option<usize>, y: f32, alfa: f32| {
        let Some(texto) = i.and_then(|i| view.lines.get(i)).map(|l| l.text.trim().to_string()).filter(|t| !t.is_empty())
            else { return };
        let texto = corto(ui, &texto, chico, r.w);
        con_sombra(ui, &texto, Rect::new(r.x, y, r.w, 38.0 * e), chico, BLANCO.with_alpha(alfa));
    };
    otro(ui, linea.indice.checked_sub(1), y0 - 58.0 * e, 0.36);
    let abajo = y0 + filas as f32 * alto + 18.0 * e;
    otro(ui, Some(linea.indice + 1), abajo, 0.50);
    otro(ui, Some(linea.indice + 2), abajo + 44.0 * e, 0.26);
    ui.p.unclip();
    ui.p.opacity = op;
}

/// Dibuja `f` con el color de cada diseño en las barras que se arrastran (antes salían con el del tema de Moon).
pub(super) fn con_acento(ui: &mut Ui, acento: Color, f: impl FnOnce(&mut Ui)) {
    let mut pal = *ui.pal;
    (pal.primary, pal.secondary, pal.on_surface) = (acento, acento, BLANCO);
    let mut propia = Ui { p: &mut *ui.p, pal: &pal, t: ui.t, config: ui.config, state: ui.state, hits: &mut *ui.hits,
        pointer: ui.pointer, pressed: ui.pressed, now: ui.now, layer: ui.layer };
    f(&mut propia);
}

/// Los controles centrados de Sona: la canción a la izquierda, los botones y el tiempo en medio, el volumen a la derecha.
fn barra_centrada(ui: &mut Ui, r: Rect, e: f32, track: &crate::media::Track) {
    cristal(ui, r, 18.0 * e, 0.62);
    let (cx, cy) = r.center();
    let lado = r.h - 20.0 * e;
    let foto = Rect::new(r.x + 14.0 * e, r.y + 10.0 * e, lado, lado);
    let img = portada_actual(track);
    let ancho_img = img.as_ref().map_or(0, |i| i.width);
    portada(ui, img.as_ref(), &format!("luna_vit_barra:{}:{}:{ancho_img}", track.title, track.artist), foto, 9.0 * e);
    let (x, ancho) = (foto.right() + 14.0 * e, 380.0 * e);
    let (e1, e2) = (TextStyle::new(14.5 * e).weight(650.0), TextStyle::new(12.5 * e));
    let (t, ar) = (corto(ui, &track.title, e1, ancho), corto(ui, track.artist.split(" — ").next().unwrap_or("").trim(), e2, ancho));
    con_sombra(ui, &t, Rect::new(x, r.y + 15.0 * e, ancho, 22.0 * e), e1, BLANCO);
    con_sombra(ui, &ar, Rect::new(x, r.y + 38.0 * e, ancho, 20.0 * e), e2, BLANCO.with_alpha(0.70));
    for (i, (icono, control)) in [(icons::SKIP_PREVIOUS, crate::media::Control::Previous), (icons::PAUSE, crate::media::Control::PlayPause),
        (icons::SKIP_NEXT, crate::media::Control::Next)].into_iter().enumerate() {
        let bx = cx + (i as f32 - 1.0) * 52.0 * e;
        let b = Rect::new(bx - 20.0 * e, r.y + 4.0 * e, 40.0 * e, 36.0 * e);
        ui.p.icon(icono, bx, b.center().1, (if ui.hovered(b) { 31.0 } else { 28.0 }) * e, 1.0, BLANCO);
        ui.click(b, Action::Media(control));
    }
    linea_de_tiempo(ui, Rect::new(cx - 300.0 * e, r.y + 44.0 * e, 600.0 * e, 20.0 * e));
    boton_volumen(ui, Rect::new(r.right() - 232.0 * e, cy - 15.0 * e, 140.0 * e, 30.0 * e));
    lupa(ui, (r.right() - 72.0 * e, cy), e);
    engrane(ui, (r.right() - 34.0 * e, cy), e);
}

fn barra(ui: &mut Ui, r: Rect, e: f32, radio: f32, track: &crate::media::Track, suena: bool) {
    cristal(ui, r, radio, 0.62);
    let cy = r.center().1;
    let mut x = r.x + 40.0 * e;
    for (icono, control, tam) in [
        (icons::SKIP_PREVIOUS, crate::media::Control::Previous, 26.0),
        (if suena { icons::PAUSE } else { icons::PLAY_ARROW }, crate::media::Control::PlayPause, 34.0),
        (icons::SKIP_NEXT, crate::media::Control::Next, 26.0),
    ] {
        let b = Rect::new(x - 21.0 * e, cy - 21.0 * e, 42.0 * e, 42.0 * e);
        let sobre = ui.hovered(b);
        ui.p.icon(icono, x, cy, (if sobre { tam + 3.0 } else { tam }) * e, 1.0, BLANCO);
        ui.click(b, Action::Media(control));
        x += 46.0 * e;
    }
    let lado = r.h - 20.0 * e;
    let foto = Rect::new(x - 6.0 * e, r.y + 10.0 * e, lado, lado);
    let img = portada_actual(track);
    let ancho_img = img.as_ref().map_or(0, |i| i.width);
    portada(ui, img.as_ref(), &format!("luna_vit_barra:{}:{}:{ancho_img}", track.title, track.artist), foto, 9.0 * e);
    let tx = foto.right() + 14.0 * e;
    let derecha = r.right() - 246.0 * e;
    let ancho = derecha - tx;
    let estilo = TextStyle::new(14.5 * e).weight(650.0);
    let texto = format!("{} · {}", track.title, track.artist.split(" — ").next().unwrap_or("").trim());
    let texto = corto(ui, &texto, estilo, ancho);
    con_sombra(ui, &texto, Rect::new(tx, r.y + 11.0 * e, ancho, 22.0 * e), estilo, BLANCO);
    linea_de_tiempo(ui, Rect::new(tx, r.y + 37.0 * e, ancho, 22.0 * e));
    boton_volumen(ui, Rect::new(derecha + 14.0 * e, cy - 15.0 * e, 140.0 * e, 30.0 * e));
    lupa(ui, (r.right() - 72.0 * e, cy), e);
    engrane(ui, (r.right() - 34.0 * e, cy), e);
}

/// El botón que abre el buscador, las playlists y la plataforma (luna_explorar.rs), junto al engrane en los tres diseños.
pub(super) fn lupa(ui: &mut Ui, (x, y): (f32, f32), e: f32) {
    let b = Rect::new(x - 17.0 * e, y - 17.0 * e, 34.0 * e, 34.0 * e);
    let sobre = ui.hovered(b);
    super::sombra_icono(ui, icons::SEARCH, x, y, 24.0 * e, BLANCO.with_alpha(if sobre { 1.0 } else { 0.85 }));
    elegir_musica(ui, b);
}

/// El botón que abre los ajustes (también lo lleva el disco).
pub(super) fn engrane(ui: &mut Ui, (x, y): (f32, f32), e: f32) {
    let b = Rect::new(x - 17.0 * e, y - 17.0 * e, 34.0 * e, 34.0 * e);
    let sobre = ui.hovered(b) || PANEL.load(Ordering::Relaxed);
    super::sombra_icono(ui, icons::SETTINGS, x, y, 23.0 * e, BLANCO.with_alpha(if sobre { 1.0 } else { 0.72 }));
    ui.click(b, Action::LunaWidget(Accion::PanelMusica));
}

// ---------------------------------------------------------------- los ajustes

/// Los ajustes, con el aspecto y las opciones de cada diseño: Sona plano y en blanco y negro; Vitrina de vidrio teñido
/// con el álbum; el disco, sencillo. Va encima de todo.
pub(super) fn panel(ui: &mut Ui, r: Rect) {
    let p = suave_en("vitrina_panel", if PANEL.load(Ordering::Relaxed) { 1.0 } else { 0.0 }, 180.0);
    if p <= 0.01 {
        return;
    }
    let a = ajustes();
    let (vitrina, sona) = (a.estilo == "vitrina", a.estilo == "sona");
    let e = (r.w / 1920.0).min(r.h / 1080.0).max(0.5);
    let propio = luna_motor::propio();
    let hoja = HOJA.load(Ordering::Relaxed);
    let (lugar, piezas) = (hoja == 1 && (vitrina || sona), hoja == 2 && propio);
    let filas = if piezas { 9.0 } else if propio && !vitrina && !sona && !lugar { 6.4 } else if lugar && propio { 5.0 } else if lugar { 8.0 } else if vitrina { 12.4 } else if sona { 11.4 } else { 5.4 };
    let (w, h) = (400.0 * e, (74.0 + Filas::ALTO * filas) * e);
    // La orilla de arriba no se mueve al cambiar de hoja: las pestañas quedan donde se tocaron.
    let arriba = (r.bottom() - (74.0 + Filas::ALTO * 12.4 + 150.0) * e).max(r.y + 8.0 * e);
    let caja = Rect::new(r.right() - w - 44.0 * e, arriba + (1.0 - p) * 18.0 * e, w, h);
    let op = ui.p.opacity;
    ui.p.opacity = op * p;
    if piezas {
        silueta(ui, r, &a, e);
    }
    let acento = if vitrina { vivo(colores(ui, &a)[0], 0.74) } else { BLANCO.with_alpha(0.92) };
    let (radio, fondo, filo) = if vitrina {
        (30.0 * e, vivo(acento, 0.11).with_alpha(0.965), acento.with_alpha(0.45))
    } else if sona {
        (14.0 * e, Color::rgba(0.062, 0.062, 0.070, 1.0), BLANCO.with_alpha(0.09))
    } else {
        (24.0 * e, Color::rgba(0.055, 0.055, 0.075, 0.975), BLANCO.with_alpha(0.14))
    };
    ui.p.rect(caja, radio, fondo);
    ui.p.outline(caja, radio, 1.2, filo);
    if let Ok(mut c) = CAJA_PANEL.lock() {
        *c = Some(caja);
    }
    if p > 0.9 {
        // Un clic en un hueco del panel no toca lo que hay debajo.
        ui.click(caja, Action::LunaWidget(Accion::AjusteMusica(String::new(), String::new())));
    }
    let (x, ancho) = (caja.x + 22.0 * e, w - 44.0 * e);
    let titulo = if vitrina { "Ajustes de Vitrina" } else if sona { "Ajustes de Sona" } else { "Ajustes del disco" };
    ui.p.text(titulo, Rect::new(x, caja.y + 16.0 * e, ancho, 28.0 * e), TextStyle::new(18.0 * e).weight(750.0), BLANCO);
    let cerrar = Rect::new(caja.right() - 46.0 * e, caja.y + 14.0 * e, 32.0 * e, 32.0 * e);
    ui.p.icon(icons::CLOSE, cerrar.center().0, cerrar.center().1, 20.0 * e, 1.0, BLANCO.with_alpha(0.8));
    if p > 0.9 {
        ui.click(cerrar, Action::LunaWidget(Accion::PanelMusica));
    }
    let mut fila = Filas { x, y: caja.y + 58.0 * e, ancho, e, activo: p > 0.9, acento, radio: if sona { 8.0 * e } else { 17.0 * e } };
    let puesta = if piezas { "piezas" } else if lugar { "lugar" } else { "diseno" };
    match (vitrina || sona, propio) {
        (true, true) => fila.opciones(ui, "Ajustar", "hoja", &[("diseno", "Diseño"), ("lugar", "Letra"), ("piezas", "Piezas")], puesta),
        (true, false) => fila.opciones(ui, "Ajustar", "hoja", &[("diseno", "Diseño"), ("lugar", "Posición")], puesta),
        (false, true) => fila.opciones(ui, "Ajustar", "hoja", &[("diseno", "Diseño"), ("piezas", "Piezas")], puesta),
        _ => {}
    }
    if piezas {
        fila.numero(ui, "Qué tan opacas", "sona_opaco", a.sona_opaco);
        fila.pasos(ui, "Esquinas", "sona_radio", &a.sona_radio.to_string(), "4", ["−", "+"]);
        fila.numero(ui, "Su letra", "sona_texto", a.sona_texto);
        fila.interruptores(ui, &[("sona_menu", "Opciones", a.sona_menu), ("sona_buscador", "Buscador", a.sona_buscador),
                                 ("sona_reproductor", "Reproductor", a.sona_reproductor)]);
        let (clave, nombre) = luna_motor::PIEZAS[PIEZA.load(Ordering::Relaxed) as usize % luna_motor::PIEZAS.len()];
        let va = |eje: &str| a.mover.get(&format!("{clave}_{eje}")).copied().unwrap_or(0);
        fila.flechas(ui, "Mover", "pieza", nombre);
        fila.pasos(ui, "A los lados", &format!("mover_{clave}_x"), &format!("{:+}", va("x")), "2", ["‹", "›"]);
        fila.pasos(ui, "Arriba o abajo", &format!("mover_{clave}_y"), &format!("{:+}", -va("y")), "2", ["↑", "↓"]);
        fila.interruptores(ui, &[("sona_en_su_lugar", "Todas a su lugar", false)]);
        ui.p.opacity = op;
        return;
    }
    if lugar {
        let p = a.perfil();
        for (nombre, clave, x, y, tam) in [("Letra", "letra", p.letra_x, p.letra_y, p.letra_tam),
                                           ("Botones", "controles", p.controles_x, p.controles_y, p.controles_tam)]
            .into_iter().take(if propio { 1 } else { 2 }) {
            fila.pasos(ui, &format!("{nombre}: lado"), &format!("{clave}_x"), &format!("{x:+}"), "2", ["‹", "›"]);
            fila.pasos(ui, &format!("{nombre}: altura"), &format!("{clave}_y"), &format!("{:+}", -y), "2", ["↑", "↓"]);
            fila.numero(ui, &format!("{nombre}: tamaño"), &format!("{clave}_tam"), tam);
        }
        fila.interruptores(ui, &[("sin_mover", "Volver a su lugar", false)]);
        ui.p.opacity = op;
        return;
    }
    fila.opciones(ui, "Estilo", "estilo", &ESTILOS, &a.estilo);
    if sona {
        fila.opciones(ui, "Mostrar", "fondo", &MUESTRA_SONA, &a.perfil().fondo);
        fila.opciones(ui, "Letra", "letra", &LETRAS_SONA, &a.perfil().letra);
    } else {
        fila.opciones(ui, "Fondo", "fondo", &FONDOS, &a.perfil().fondo);
        fila.flechas(ui, "Letra", "letra", nombre_letra(&a.perfil().letra));
    }
    fila.opciones(ui, "Luces del PC", "luces", &[("musica", "Música"), ("pantalla", "Pantalla")], &a.luces);
    if vitrina || sona {
        let color = COLORES.iter().find(|(k, _, _)| *k == a.perfil().color).map_or("", |(_, n, _)| n);
        fila.flechas(ui, "Color", "color", color);
        fila.numero(ui, "Oscurecer", "oscuro", a.perfil().oscuro);
    }
    if sona {
        fila.opciones(ui, "A la derecha", "pestana", &[("cola", "Lista"), ("letra", "Letra")], &a.pestana);
        if !propio {
            fila.opciones(ui, "Controles", "controles", &[("normales", "Izquierda"), ("centrados", "Al centro")], &a.controles);
        }
        fila.opciones(ui, "Onda", "onda", &[("viva", "Viva"), ("quieta", "Quieta")], &a.onda);
    }
    if vitrina {
        fila.opciones(ui, "Al centro", "centro", &CENTROS, &a.centro);
        fila.numero(ui, "Fuerza de la luz", "fuerza", a.fuerza);
        fila.numero(ui, "Grosor de la luz", "grosor", a.grosor);
        fila.interruptores(ui, &[("borde", "Luz", a.borde), ("reloj", "Reloj", a.reloj), ("lista", "Lista", a.lista)]);
    }
    let zona = Rect::new(x, fila.y + 6.0 * e, ancho, 36.0 * e);
    fila.boton(ui, zona, if propio { "Cuentas de música" } else { "Buscar música" }, false, "", "");
    if p > 0.9 && propio {
        ui.click(zona, Action::LunaWidget(Accion::Explorar("cuentas".into(), String::new())));
    } else if p > 0.9 {
        elegir_musica(ui, zona);
    }
    let estilo = TextStyle::new(11.5 * e).weight(500.0).center();
    let linea = corto(ui, &metricas_sona(), estilo, ancho);
    centrado(ui, &linea, Rect::new(x, zona.bottom() + 4.0 * e, ancho, 22.0 * e), estilo, BLANCO.with_alpha(0.55));
    ui.p.opacity = op;
}

/// Cómo está Sona según lo que mide Luna (luna/sona_salud.py): bien, qué falla o qué está corrigiendo Ollama.
fn metricas_sona() -> String {
    if luna_motor::propio() {
        return luna_motor::linea();
    }
    static LEIDA: Mutex<Option<(Instant, String)>> = Mutex::new(None);
    let Ok(mut leida) = LEIDA.lock() else { return String::new() };
    if let Some((cuando, linea)) = leida.as_ref() && cuando.elapsed() < Duration::from_secs(2) {
        return linea.clone();
    }
    let ahora = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64);
    let linea = std::fs::read_to_string(super::carpeta().join("luna_sona_metricas.json")).ok()
        .and_then(|t| linea_sona(&t, ahora)).unwrap_or_else(|| "Sona: sin métricas todavía".into());
    *leida = Some((Instant::now(), linea.clone()));
    linea
}

/// La línea, si es de hace menos de 30 s: una vieja diría que todo va bien cuando ya nadie mide.
fn linea_sona(texto: &str, ahora: u64) -> Option<String> {
    let v = serde_json::from_str::<serde_json::Value>(texto).ok()?;
    (ahora.saturating_sub(v["escrita"].as_u64()?) < 30_000).then(|| v["linea"].as_str().map(str::to_owned))?
}

struct Filas {
    x: f32,
    y: f32,
    ancho: f32,
    e: f32,
    activo: bool,
    /// El color de lo elegido y lo redondo de los botones: cambian con el diseño.
    acento: Color,
    radio: f32,
}

impl Filas {
    const ALTO: f32 = 54.0;

    fn etiqueta(&mut self, ui: &mut Ui, texto: &str) -> Rect {
        let e = self.e;
        let fila = Rect::new(self.x, self.y, self.ancho, 38.0 * e);
        self.y += Self::ALTO * e;
        centrado(ui, texto, Rect::new(fila.x, fila.y, fila.w, fila.h), TextStyle::new(14.0 * e).weight(550.0),
                 BLANCO.with_alpha(0.78));
        fila
    }

    fn clic(&self, ui: &mut Ui, zona: Rect, clave: &str, valor: &str) {
        if self.activo {
            ui.click(zona, Action::LunaWidget(Accion::AjusteMusica(clave.into(), valor.into())));
        }
    }

    fn boton(&self, ui: &mut Ui, zona: Rect, texto: &str, elegido: bool, clave: &str, valor: &str) {
        let sobre = ui.hovered(zona);
        let fondo = if elegido { self.acento } else { BLANCO.with_alpha(if sobre { 0.20 } else { 0.09 }) };
        ui.p.rect(zona, self.radio.min(zona.h / 2.0), fondo);
        let tinta = if elegido { Color::rgba(0.06, 0.06, 0.08, 1.0) } else { BLANCO };
        centrado(ui, texto, zona, TextStyle::new(13.0 * self.e).weight(650.0).center(), tinta);
        self.clic(ui, zona, clave, valor);
    }

    fn opciones(&mut self, ui: &mut Ui, nombre: &str, clave: &str, lista: &[(&str, &str)], actual: &str) {
        let e = self.e;
        let fila = self.etiqueta(ui, nombre);
        let w = 84.0 * e;
        let mut x = fila.right() - (w + 6.0 * e) * lista.len() as f32 + 6.0 * e;
        for (valor, texto) in lista {
            self.boton(ui, Rect::new(x, fila.y + 2.0 * e, w, 34.0 * e), texto, *valor == actual, clave, valor);
            x += w + 6.0 * e;
        }
    }

    fn pasos(&mut self, ui: &mut Ui, nombre: &str, clave: &str, valor: &str, paso: &str, signos: [&str; 2]) {
        let e = self.e;
        let fila = self.etiqueta(ui, nombre);
        let caja = Rect::new(fila.right() - 230.0 * e, fila.y + 2.0 * e, 230.0 * e, 34.0 * e);
        let lado = caja.h;
        self.boton(ui, Rect::new(caja.x, caja.y, lado, lado), signos[0], false, clave, &format!("-{paso}"));
        self.boton(ui, Rect::new(caja.right() - lado, caja.y, lado, lado), signos[1], false, clave, paso);
        let medio = Rect::new(caja.x + lado + 4.0 * e, caja.y, caja.w - 2.0 * lado - 8.0 * e, lado);
        let estilo = TextStyle::new(13.5 * e).weight(650.0).center();
        let texto = corto(ui, valor, estilo, medio.w);
        centrado(ui, &texto, medio, estilo, BLANCO);
    }

    fn flechas(&mut self, ui: &mut Ui, nombre: &str, clave: &str, valor: &str) {
        self.pasos(ui, nombre, clave, valor, "1", ["‹", "›"]);
    }

    fn numero(&mut self, ui: &mut Ui, nombre: &str, clave: &str, valor: i32) {
        self.pasos(ui, nombre, clave, &format!("{valor} %"), "10", ["−", "+"]);
    }

    fn interruptores(&mut self, ui: &mut Ui, lista: &[(&str, &str, bool)]) {
        let e = self.e;
        let hueco = 6.0 * e;
        let w = (self.ancho - hueco * (lista.len() - 1) as f32) / lista.len() as f32;
        for (i, (clave, texto, si)) in lista.iter().enumerate() {
            let zona = Rect::new(self.x + i as f32 * (w + hueco), self.y + 6.0 * e, w, 36.0 * e);
            self.boton(ui, zona, texto, *si, clave, "");
        }
        self.y += Self::ALTO * e;
    }
}

/// Texto en medio de lo alto de `r`.
pub(super) fn centrado(ui: &mut Ui, texto: &str, r: Rect, estilo: TextStyle, c: Color) {
    let h = ui.p.measure(texto, estilo).1.max(1.0);
    ui.p.text(texto, Rect::new(r.x, r.y + (r.h - h) / 2.0, r.w, h), estilo, c);
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn la_rueda_recorre_las_canciones_y_las_fotos_de_construir_no_la_mueven() {
        let v = de_muestra();
        let real = Canciones { actual: &v[0], atras: &v[4..], adelante: &v[1..4], salta: true, muestra: false };
        let _ = Ventana::nueva(&real, 1);
        girar(0, -9); // mas alla de la primera: se queda en ella
        assert_eq!(Ventana::nueva(&real, 1).pie, "Ya sonaron");
        let foto = Ventana::nueva(&Canciones { muestra: true, salta: false, ..real }, 1);
        assert_eq!((foto.visto, foto.pasadas, foto.pie), (3.0, 3, "A continuación"));
        assert_eq!(GIROS.lock().unwrap()[0].1, -3);
        assert_eq!(giro(0, "otra cancion", -3, 2), 0);
    }

    #[test]
    fn el_disco_sigue_como_estaba_y_vitrina_usa_videos() {
        let a = Ajustes::default();
        assert_eq!((a.estilo.as_str(), a.perfil().fondo.as_str(), a.perfil().letra.as_str()), ("disco", "edits", "auto"));
        let v = a.cambiar("estilo", "vitrina");
        assert_eq!((v.perfil().fondo.as_str(), v.perfil().letra.as_str()), ("videos", "pez"));
        let s = v.clone().cambiar("estilo", "sona").cambiar("fondo", "album").cambiar("pestana", "cola");
        assert_eq!((s.sona.fondo.as_str(), s.vitrina.fondo.as_str(), s.pestana.as_str()), ("album", "videos", "cola"));
        let v = v.cambiar("fondo", "album").cambiar("estilo", "disco");
        assert_eq!((v.disco.fondo.as_str(), v.vitrina.fondo.as_str()), ("edits", "album"));
    }

    /// "respeta el diseño y configuración de cada uno" (2026-12-23).
    #[test]
    fn el_color_y_lo_oscuro_son_de_cada_diseno() {
        let a = Ajustes::default().cambiar("estilo", "sona").cambiar("color", "5").cambiar("oscuro", "20")
            .cambiar("controles", "centrados").cambiar("estilo", "vitrina");
        assert_eq!((a.sona.color.as_str(), a.sona.oscuro, a.controles.as_str()), ("verde", 55, "centrados"));
        assert_eq!((a.vitrina.color.as_str(), a.vitrina.oscuro), ("album", 15));
        assert_eq!(a.cambiar("color", "2").cambiar("estilo", "sona").perfil().color, "verde");
    }

    /// "deja sus propias personalizaciones de letra, efectos, cómo manejan la playlist" (2026-12-23).
    #[test]
    fn sona_no_usa_las_letras_ni_los_edits_de_los_otros() {
        let a = Ajustes::default().cambiar("estilo", "sona").cambiar("letra", "centro").cambiar("fondo", "edits");
        assert_eq!((a.sona.letra.as_str(), a.sona.fondo.as_str()), ("centro", "videos"));
        assert_eq!(a.clone().cambiar("letra", "Neón").sona.letra, "izquierda");
        assert_eq!((a.vitrina.letra.as_str(), a.disco.letra.as_str()), ("pez", "auto"));
        // Lo guardado antes de este cambio.
        let a: Ajustes = serde_json::from_str(r#"{"sona":{"fondo":"videos","letra":"sube"}}"#).unwrap();
        assert_eq!(a.sanos().sona.letra, "izquierda");
    }

    #[test]
    fn el_ojo_de_pez_apila_pocas_palabras_y_no_pierde_ninguna() {
        assert_eq!(renglones_cortos(&[3, 5, 4]), vec![vec![0, 1], vec![2]]);
        let filas = renglones_cortos(&[6; 24]);
        assert!(filas.len() <= 5 && filas.concat() == (0..24).collect::<Vec<_>>());
        assert_eq!(renglones_cortos(&[40]), vec![vec![0]]);
    }

    #[test]
    fn la_letra_y_los_controles_se_mueven_en_cada_diseno_sin_salirse() {
        let a = Ajustes::default().cambiar("estilo", "vitrina").cambiar("letra_x", "-20").cambiar("controles_tam", "30");
        assert_eq!((a.vitrina.letra_x, a.vitrina.controles_tam, a.sona.letra_x, a.sona.controles_tam), (-20, 130, 0, 100));
        assert_eq!(a.clone().cambiar("letra_tam", "900").vitrina.letra_tam, 180);
        let b = a.cambiar("sin_mover", "");
        assert_eq!((b.vitrina.letra_x, b.vitrina.controles_tam, b.vitrina.letra.as_str()), (0, 100, "pez"));
        let r = Rect::new(0.0, 0.0, 1920.0, 1080.0);
        let caja = Rect::new(560.0, 822.0, 800.0, 74.0);
        assert_eq!(acomodar(caja, r, 0, 0, 100), (caja, 1.0));
        for (x, y, tam) in [(90, 90, 180), (-90, -90, 50), (90, -90, 100)] {
            let (m, _) = acomodar(caja, r, x, y, tam);
            assert!(m.x >= 0.0 && m.y >= 0.0 && m.right() <= 1920.1 && m.bottom() <= 1080.1);
        }
    }

    #[test]
    fn las_piezas_de_sona_se_mueven_y_se_esconden() {
        let a = Ajustes::default().cambiar("sona_opaco", "-10").cambiar("sona_menu", "").cambiar("mover_cola_y", "4").cambiar("mover_cola_y", "2")
            .cambiar("mover_inventada_x", "9");
        assert_eq!((a.sona_opaco, a.sona_menu, a.sona_buscador), (72, false, true));
        assert_eq!(a.mover.iter().map(|(k, v)| (k.as_str(), *v)).collect::<Vec<_>>(), [("cola_y", 6)]);
        assert!(a.cambiar("sona_en_su_lugar", "").mover.is_empty());
    }

    #[test]
    fn un_archivo_raro_no_rompe_nada() {
        let a: Ajustes = serde_json::from_str(r#"{"estilo":"x","fuerza":900,"vitrina":{"letra":"zzz","oscuro":-4}}"#).unwrap();
        let a = a.sanos();
        assert_eq!((a.estilo.as_str(), a.fuerza, a.vitrina.oscuro), ("disco", 100, 0));
        assert!(luna_letra_estilos::indice(&a.vitrina.letra).is_none());
        assert_eq!(a.clone().cambiar("inventada", "1"), a);
        assert_eq!(a.luces, "musica");
        assert_eq!(a.clone().cambiar("luces", "pantalla").cambiar("luces", "x").luces, "musica");
    }

    #[test]
    fn las_flechas_recorren_todas_las_letras_y_regresan() {
        for (en_vitrina, total) in [(true, 33), (false, 31)] {
            let mut l = "auto".to_string();
            for _ in 0..total {
                l = letra_vecina(&l, 1, en_vitrina);
                assert!(en_vitrina || !matches!(l.as_str(), "sube" | "pez"));
            }
            assert_eq!(l, "auto");
        }
        assert_eq!(letra_vecina("auto", -1, true), "Revista mixta");
    }

    #[test]
    fn la_orilla_da_la_vuelta_y_los_renglones_caben() {
        let r = Rect::new(0.0, 0.0, 1920.0, 1080.0);
        assert_eq!(orilla(r, 0.0), (960.0, 0.0));
        let (x, y) = orilla(r, 0.5);
        assert!((x - 960.0).abs() < 0.1 && (y - 1080.0).abs() < 0.1);
        let (p, filas) = repartir(&[50.0, 60.0, 40.0], 10.0, 120.0);
        assert_eq!((p, filas), (vec![(0, 0.0), (0, 60.0), (1, 0.0)], 2));
    }

    #[test]
    fn las_metricas_de_sona_solo_valen_recientes() {
        let t = r#"{"escrita": 1000, "linea": "Sona: bien"}"#;
        assert_eq!(linea_sona(t, 20_000).as_deref(), Some("Sona: bien"));
        assert!(linea_sona(t, 40_000).is_none() && linea_sona("{", 0).is_none() && linea_sona("{}", 0).is_none());
    }

    #[test]
    fn la_silueta_va_donde_sona_pone_la_pieza() {
        let r = Rect::new(0.0, 0.0, 1920.0, 1080.0);
        assert_eq!(lugar_pieza("cola", r, 0.0, 0.0), Rect::new(1554.0, 118.0, 340.0, 820.0));
        assert_eq!(lugar_pieza("cola", r, 0.5, 0.0).right(), 1918.0);
        for (cual, _) in luna_motor::PIEZAS {
            for (w, h) in [(1366.0, 768.0), (1080.0, 1920.0), (3440.0, 1440.0)] {
                let c = lugar_pieza(cual, Rect::new(0.0, 0.0, w, h), -1.0, 1.0);
                assert!(c.x >= 0.0 && c.y >= 0.0 && c.right() <= w && c.bottom() <= h, "{cual} {w}x{h}");
            }
        }
    }

    #[test]
    fn nada_se_encima_en_ninguna_pantalla() {
        for (w, h) in [(1920.0, 1080.0), (1366.0, 768.0), (2560.0, 1440.0), (3440.0, 1440.0)] {
            let r = Rect::new(0.0, 0.0, w, h);
            for centro in ["letra", "portada", "albumes"] {
                let l = lugares(r, &Ajustes { centro: centro.into(), ..Ajustes::default() });
                assert!(l.letra.right() <= w && l.lista.x >= 0.0 && l.barra.bottom() <= h);
                assert!(l.reloj.bottom() <= l.letra.y && l.letra.bottom() <= l.barra.y, "{w}x{h}");
                assert!(l.lista.right() <= l.letra.x.min(l.caratulas.x) && l.caratulas.bottom() <= l.barra.y);
                assert!(centro != "portada" || l.caratulas.right() <= l.letra.x);
            }
        }
    }

    /// `MOON_FOTOS=<carpeta>` deja ahí cómo se ve (.bmp). Usa una carpeta de datos aparte: no toca los tuyos.
    #[test]
    #[ignore = "cambia LOCALAPPDATA: córrela sola"]
    fn fotos() {
        use crate::{render::Gpu, state::{LyricsView, SystemState}, tokens::Tokens};
        use moon_core::lyrics::{Line, Word};
        let Some(salida) = std::env::var_os("MOON_FOTOS").map(std::path::PathBuf::from) else { return };
        let datos = salida.join("datos");
        std::fs::create_dir_all(datos.join("Norbanner")).unwrap();
        // SAFETY: esta prueba corre sola, en un solo hilo.
        unsafe { std::env::set_var("LOCALAPPDATA", &datos) };
        let gpu = Gpu::new().unwrap();
        let imagen = |r: f32, g: f32, b: f32| {
            let mut bgra = Vec::new();
            for y in 0..160 {
                for x in 0..160 {
                    let (fx, fy) = (x as f32 / 160.0, y as f32 / 160.0);
                    let k = if (fx - 0.6).hypot(fy - 0.4) < 0.22 { 1.5 } else { 0.55 + 0.5 * fy };
                    bgra.extend([(b * k * 255.0).min(255.0) as u8, (g * k * 255.0).min(255.0) as u8,
                                 ((r * k + 0.2 * fx) * 255.0).min(255.0) as u8, 255]);
                }
            }
            Arc::new(IconImage { width: 160, height: 160, bgra })
        };
        let mut track = crate::media::Track::de_muestra(Some(imagen(0.85, 0.25, 0.45)));
        track.app = "Sona.exe".into();
        track.title = "Canción de prueba con nombre largo".into();
        for i in 0..5 {
            let mut t = crate::media::Track::de_muestra(Some(imagen(0.2 * i as f32, 0.6, 0.9 - 0.15 * i as f32)));
            t.title = format!("Anterior {i}");
            t.app = "Sona.exe".into();
            super::super::registrar_reproduccion(Some(&t));
        }
        let ahora = Instant::now();
        let va = track.timeline.unwrap().position_at(ahora);
        let ms = Duration::from_millis;
        let renglon = |t: &str, at| Line { at, text: t.into(), words: vec![] };
        let mut canta = renglon("Este es el renglón que se canta ahora", va - ms(1500));
        canta.words = [(1500, 4), (1200, 7), (900, 10), (700, 19), (400, 23)].iter()
            .map(|(m, end)| Word { at: va - ms(*m), end: *end })
            .chain([(500, 26), (900, 32), (1300, 38)].iter().map(|(m, end)| Word { at: va + ms(*m), end: *end })).collect();
        let lineas = vec![renglon("El renglón que ya pasó", va - ms(6000)), canta,
                          renglon("Luego viene este otro", va + ms(4000)), renglon("Y después el último", va + ms(8000))];
        let mut spectrum = moon_shell::spectrum::Frame { level: 0.6, beat: 0.6, ..Default::default() };
        for (i, b) in spectrum.bands.iter_mut().enumerate() {
            *b = 0.3 + 0.6 * ((i as f32) * 0.5).sin().abs();
        }
        let state = SystemState {
            lyrics: Some(LyricsView { lines: Arc::new(lineas), current: Some(1), previous: Some(0), changed: ahora, words: 5,
                previous_words: 0, word_changed: ahora, offset_ms: 0, offset_changed: None }),
            media: Some(track), spectrum, clock: crate::state::Clock::now(), ..SystemState::default()
        };
        let config = moon_config::Config::default();
        let pal = moon_theme::Theme::from_source(0x6a_2cf5, true, moon_theme::Variant::Vibrant).palette;
        let tokens = Tokens::for_scale(&config, 1.0);
        // MOON_VIDEO=<un video>: para ver a Sona con el video en el lugar de la portada.
        let mut live = std::env::var("MOON_VIDEO").ok().and_then(|v| crate::live_wallpaper::Live::open(&v, &gpu));
        if let Some(live) = &mut live {
            for _ in 0..100 {
                live.tick();
                live.advance(&gpu);
                std::thread::sleep(ms(30));
            }
            assert!(live.video_listo());
        }
        let casos: [(&str, &str, f32, f32, bool, &[(&str, &str)]); 20] = [
            ("b-disco-diseno", "disco", 1920.0, 1080.0, true, &[]),
            ("b-disco-piezas", "disco", 1920.0, 1080.0, true, &[("hoja", "piezas")]),
            ("b-sona-diseno", "sona", 1920.0, 1080.0, true, &[]),
            ("b-sona-lugar", "sona", 1920.0, 1080.0, true, &[("hoja", "lugar")]),
            ("b-sona-piezas", "sona", 1920.0, 1080.0, true, &[("hoja", "piezas")]),
            ("b-vitrina-lugar", "vitrina", 1920.0, 1080.0, true, &[("hoja", "lugar")]),
            ("sona-video", "sona", 1920.0, 1080.0, false, &[]),
            ("sona-video-cola", "sona", 1366.0, 768.0, true, &[("pestana", "cola")]),
            ("sona", "sona", 1920.0, 1080.0, false, &[]),
            ("sona-cola-panel", "sona", 1920.0, 1080.0, true, &[("pestana", "cola"), ("controles", "centrados")]),
            ("sona-chica", "sona", 1366.0, 768.0, false, &[("letra", "centro")]),
            ("vitrina", "vitrina", 1920.0, 1080.0, false, &[]),
            ("vitrina-video-panel", "vitrina", 1920.0, 1080.0, true, &[("centro", "albumes")]),
            ("vitrina-portada", "vitrina", 1920.0, 1080.0, false, &[("centro", "portada"), ("color", "4")]),
            ("vitrina-chica", "vitrina", 1366.0, 768.0, true, &[]),
            ("vitrina-sin-lista", "vitrina", 2560.0, 1080.0, false, &[("lista", ""), ("fondo", "album"), ("letra", "-1")]),
            ("vitrina-movida", "vitrina", 1920.0, 1080.0, true, &[("hoja", "lugar"), ("letra_x", "14"), ("letra_tam", "30"),
                ("controles_y", "-60"), ("controles_tam", "30")]),
            ("sona-movida", "sona", 1920.0, 1080.0, false, &[("letra_tam", "40"), ("controles_y", "-88"), ("controles_tam", "-30")]),
            ("disco-panel", "disco", 1920.0, 1080.0, true, &[]),
            ("vitrina-piezas", "vitrina", 1920.0, 1080.0, true, &[("hoja", "piezas"), ("mover_buscador_x", "6"), ("sona_menu", "")]),
        ];
        for (nombre, estilo, w, h, abierto, cambios) in casos {
            let _ = std::fs::remove_file(datos.join("Norbanner").join(ARCHIVO));
            *AJUSTES.lock().unwrap() = None;
            cambiar("estilo", estilo);
            cambiar("hoja", "diseno");
            PIEZA.store(1, Ordering::Relaxed);
            cambios.iter().for_each(|(k, v)| cambiar(k, v));
            PANEL.store(abierto, Ordering::Relaxed);
            let cuadro = live.as_ref().filter(|_| nombre.contains("video")).and_then(crate::live_wallpaper::Live::cuadro);
            VIDEO_MUSICA.store(cuadro.is_some(), Ordering::Relaxed);
            HAY_VIDEO.store(cuadro.is_some(), Ordering::Relaxed);
            super::super::poner_cuadro_video(cuadro);
            super::super::OPCIONES_VINILO.store(estilo == "disco", Ordering::Relaxed);
            let r = Rect::new(0.0, 0.0, w, h);
            let mut pixeles = Vec::new();
            for _ in 0..2 { // la segunda ya terminó de aparecer
                let mut hits = Vec::new();
                pixeles = gpu.picture(w as u32, h as u32, 96.0, |p| {
                    let mut ui = Ui { p, pal: &pal, t: &tokens, config: &config, state: &state, hits: &mut hits, pointer: None,
                        pressed: false, now: Instant::now(), layer: pal.surface_container };
                    ui.p.rect_vgradient(r, 0.0, Color::rgba(0.10, 0.16, 0.20, 1.0), Color::rgba(0.30, 0.24, 0.20, 1.0)); // el wallpaper
                    if let Some(c) = cuadro_del_video() {
                        ui.p.bitmap_cover(&c, r);
                    }
                    if estilo != "disco" { fondo(&mut ui, r); } else { ui.p.rect(r, 0.0, pal.surface); }
                    super::super::reproductor(&mut ui, r);
                }).unwrap();
                std::thread::sleep(ms(500));
                // Todos los botones de ese estilo, con su lugar: así se prueban uno por uno en el escritorio.
                let botones: Vec<String> = hits.iter()
                    .map(|h| format!("{}\t{}\t{}\t{}\t{:?}", h.rect.x, h.rect.y, h.rect.w, h.rect.h, h.kind)).collect();
                std::fs::write(salida.join(format!("{nombre}.botones.txt")), botones.join("\n")).unwrap();
            }
            let mut bmp = b"BM".to_vec();
            for n in [54 + pixeles.len() as u32, 0, 54, 40, w as u32, (h as i32).wrapping_neg() as u32, 1 | (32 << 16), 0,
                      pixeles.len() as u32, 0, 0, 0, 0] {
                bmp.extend(n.to_le_bytes());
            }
            bmp.extend(pixeles);
            std::fs::write(salida.join(format!("{nombre}.bmp")), bmp).unwrap();
        }
    }
}
