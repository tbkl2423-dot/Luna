//! Parche Luna (2026-12-16): los widgets de Luna en el escritorio de Moon.
//!
//! Usuario: "agrega al escritorio gráficas de los hábitos y para agregar hábitos, gráficas del sistema GPU, CPU,
//! RAM, los discos, ventiladores, etc., un chat donde se juntan los agentes incluyendo Luna, y un menú de las
//! aplicaciones separado por juegos, internet, redes, etc.".
//!
//! Aquí solo se DIBUJA. Los datos los escribe Luna (luna/widgets_datos.py, apps_menu.py, chat_agentes.py) en
//! %LOCALAPPDATA%\Norbanner\luna_*.json; un clic o un Enter corre `pythonw -m luna.widgets_accion ...`.
//! Tipos: luna_habitos, luna_sistema, luna_chat, luna_apps. Escribir usa lo mismo que las notas (Desk::WriteNote).

use super::acabado::{self, Acabado};
use std::{
    collections::HashMap,
    path::PathBuf,
    sync::{Arc, Mutex, OnceLock},
    time::{Duration, Instant, SystemTime},
};

use moon_config::Widget;
use moon_core::geom::Rect;
use moon_theme::Color;
use serde_json::Value;

#[path = "luna_letra_estilos.rs"]
mod luna_letra_estilos;
#[path = "luna_letra_motion.rs"]
mod luna_letra_motion;
#[path = "luna_vitrina.rs"]
pub mod luna_vitrina;
#[path = "luna_sona_video.rs"]
pub mod luna_sona_video;
#[path = "luna_explorar.rs"]
pub mod luna_explorar;
#[path = "luna_motor.rs"]
pub mod luna_motor;

use super::widgets::DeskView;
use crate::{
    actions::{Action, Desk},
    icons,
    render::paint::TextStyle,
    state,
    ui::Ui,
};

/// Lo que hace un clic en un widget de Luna.
#[derive(Clone, Debug, PartialEq)]
pub enum Accion {
    /// Solo ocupa su lugar: que el mouse no le llegue a lo de atrás.
    Nada,
    /// Corre `luna.widgets_accion` con estos argumentos.
    Luna(Vec<String>),
    /// Abre una app (su acceso directo).
    Abrir(String),
    /// Elige la pestaña `1` del menú de apps del widget `0`.
    Pestana(usize, usize),
    /// Avanza (+1) o regresa (-1) la página del menú de apps del widget `0`.
    Pagina(usize, i32),
    /// Abre la barra del volumen del reproductor de Música (el botón de la bocina).
    Volumen,
    /// Abre o cierra la lista de lo que viene (el botón de lista del reproductor de Música).
    Fila,
    /// Un clic en el vinilo abre o cierra los controles, independientemente de la reproducción.
    OpcionesVinilo,
    /// Salta a una canción por su distancia respecto a la actual.
    Saltar(i32),
    /// Salta DIRECTO a esa canción (distancia, título, artista): Luna la reproduce desde la fila de Sona
    /// (2026-12-17: "al cambiar canción pasa por todas las canciones en lugar de saltarla"); si no está, teclas.
    SaltarA(i32, String, String, bool),
    GirarVinilo(i32),
    /// Recorre las canciones de Música con la rueda: (0 = la lista, 1 = los álbumes; +1 = las que siguen).
    GirarLista(usize, i32),
    /// Gira el disco de la lista (+1 = las que siguen).
    Girar(i32),
    /// Buscar, playlists, plataforma y la barra musical (luna_explorar.rs): (qué, dato).
    Explorar(String, String),
    /// Abre o cierra los ajustes de Música (el engrane).
    PanelMusica,
    /// Lleva la canción al renglón de la letra que empieza en ese milisegundo (lo hace app.rs, que tiene el reproductor).
    IrALetra(u64),
    /// Cambia un ajuste de Música: (cuál, valor o paso).
    AjusteMusica(String, String),
}

fn carpeta() -> PathBuf {
    PathBuf::from(std::env::var("LOCALAPPDATA").unwrap_or_default()).join("Norbanner")
}

struct Leido {
    cuando: Instant,
    sello: Option<SystemTime>,
    valor: Value,
}

/// El JSON `nombre` de Luna; se revisa a lo más cada 400 ms y solo se vuelve a leer si cambió.
fn datos(nombre: &'static str) -> Value {
    static CACHE: OnceLock<Mutex<HashMap<&'static str, Leido>>> = OnceLock::new();
    let Ok(mut cache) = CACHE.get_or_init(|| Mutex::new(HashMap::new())).lock() else {
        return Value::Null;
    };
    let ahora = Instant::now();
    if let Some(l) = cache.get(nombre)
        && ahora.saturating_duration_since(l.cuando) < Duration::from_millis(400)
    {
        return l.valor.clone();
    }
    let ruta = carpeta().join(nombre);
    let sello = std::fs::metadata(&ruta).and_then(|m| m.modified()).ok();
    let mismo = cache.get(nombre).is_some_and(|l| l.sello == sello && sello.is_some());
    let valor = if mismo {
        cache.get(nombre).map(|l| l.valor.clone()).unwrap_or(Value::Null)
    } else {
        std::fs::read_to_string(&ruta)
            .ok()
            .and_then(|t| serde_json::from_str(&t).ok())
            .unwrap_or(Value::Null)
    };
    cache.insert(
        nombre,
        Leido {
            cuando: ahora,
            sello,
            valor: valor.clone(),
        },
    );
    valor
}

/// Que el siguiente cuadro vuelva a leer (tras un clic, Luna reescribe el archivo).
fn olvidar() {
    // Basta con esperar: el sello del archivo cambia y `datos` lo nota en <400 ms.
}

fn ui_estado() -> &'static Mutex<HashMap<usize, (usize, i32)>> {
    static E: OnceLock<Mutex<HashMap<usize, (usize, i32)>>> = OnceLock::new();
    E.get_or_init(|| Mutex::new(HashMap::new()))
}

/// pythonw y la carpeta de Luna, de cualquier archivo de Luna que los traiga.
fn lanzador() -> Option<(String, String)> {
    for nombre in ["luna_habitos.json", "luna_chat.json", "luna_apps.json"] {
        let v = datos(nombre);
        if let (Some(py), Some(raiz)) = (v["accion"]["python"].as_str(), v["accion"]["raiz"].as_str()) {
            return Some((py.to_string(), raiz.to_string()));
        }
    }
    None
}

fn correr(args: &[String]) {
    let _ = lanzar(args);
}

fn lanzar(args: &[String]) -> Option<std::process::Child> {
    use std::os::windows::process::CommandExt;
    let (python, raiz) = lanzador()?;
    std::process::Command::new(python)
        .arg("-m")
        .arg("luna.widgets_accion")
        .args(args)
        .current_dir(raiz)
        .creation_flags(0x0800_0000)
        .spawn().ok()
}

struct Salto {
    titulo: String,
    artista: String,
    limite: Instant,
    proceso: std::process::Child,
}

static SALTO: Mutex<Option<Salto>> = Mutex::new(None);

/// 2026-12-23, usuario: "desconecta Apple, todas las conexiones deben venir de Sona". ¿Es Sona la app `fuente`?
pub fn es_sona(fuente: &str) -> bool {
    let f = fuente.to_ascii_lowercase();
    f == "sona" || f == "sona.exe" || f.ends_with("\\sona.exe") || luna_motor::es_propia(fuente)
}

/// ¿Es `fuente` la Sona que hace la música aquí? La nuestra, si esta PC la tiene.
pub fn es_motor(fuente: &str) -> bool {
    if luna_motor::propio() { luna_motor::es_propia(fuente) } else { es_sona(fuente) }
}

/// Se está en el escritorio Música: ahí solo cuenta lo que suena en Sona.
static EN_MUSICA: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Anota si se está en Música; true si acaba de cambiar.
pub fn poner_en_musica(si: bool) -> bool {
    EN_MUSICA.swap(si, std::sync::atomic::Ordering::Relaxed) != si
}

pub fn en_musica() -> bool {
    EN_MUSICA.load(std::sync::atomic::Ordering::Relaxed)
}

fn coincide(track: &crate::media::Track, titulo: &str, artista: &str) -> bool {
    track.title.trim().to_lowercase() == titulo.trim().to_lowercase()
        && (artista.is_empty() || track.artist.trim().to_lowercase() == artista.trim().to_lowercase())
}

fn saltando() -> bool {
    let Ok(mut salto) = SALTO.lock() else { return false };
    let Some(activo) = salto.as_mut() else { return false };
    if activo.proceso.try_wait().is_ok_and(|resultado| resultado.is_some()) {
        *salto = None;
        return false;
    }
    Instant::now() <= activo.limite
}

pub fn posicion_reproduccion(track: &crate::media::Track, ahora: Instant) -> Option<Duration> {
    track.timeline.map(|tl| tl.position_at(ahora))
}

/// La posición de la canción con el ajuste guardado para su letra.
pub fn posicion_de_letra(track: &crate::media::Track, ahora: Instant, ajuste_ms: i32) -> Option<Duration> {
    let posicion = posicion_reproduccion(track, ahora)?;
    let delta = Duration::from_millis(u64::from(ajuste_ms.unsigned_abs()));
    let posicion = if ajuste_ms >= 0 { posicion.saturating_add(delta) } else { posicion.saturating_sub(delta) };
    Some(match aprendida(track) {
        Some(a) => Duration::from_millis(corregir_ms(posicion.as_millis() as i64, &a).max(0) as u64),
        None => posicion,
    })
}

/// Lo que Moon aprendió ESCUCHANDO la voz (2026-12-19, luna/letra_oido.py + luna_notas::oir_voz): para cada
/// renglón (inicio en ms según la letra) cuánto después (+) o antes (−) entra de verdad la voz.
#[derive(serde::Deserialize, Default, Clone, Debug, PartialEq)]
pub struct Aprendida {
    #[serde(default)]
    pub global: i64,
    #[serde(default)]
    pub lineas: Vec<(i64, i64)>,
}

#[derive(serde::Deserialize, Default)]
struct Aprendidas {
    #[serde(default)]
    base: i64,
    #[serde(default)]
    canciones: HashMap<String, Aprendida>,
}

pub fn clave_cancion(titulo: &str, artista: &str) -> String {
    format!("{}\t{}", titulo.trim(), artista.split(" — ").next().unwrap_or("").trim()).to_lowercase()
}

fn aprendida(track: &crate::media::Track) -> Option<Aprendida> {
    static LEIDO: Mutex<Option<(Instant, Option<Aprendidas>)>> = Mutex::new(None);
    let mut leido = LEIDO.lock().ok()?;
    if leido.as_ref().is_none_or(|(cuando, _)| cuando.elapsed() >= Duration::from_secs(1)) {
        let datos = std::fs::read(carpeta().join("luna_letra_aprendida.json")).ok()
            .and_then(|b| serde_json::from_slice::<Aprendidas>(&b).ok());
        *leido = Some((Instant::now(), datos));
    }
    let todas = leido.as_ref()?.1.as_ref()?;
    match todas.canciones.get(&clave_cancion(&track.title, &track.artist)) {
        Some(a) => Some(a.clone()),
        // Canción nunca oída: lo que suele tardar la voz en todas las demás.
        None if todas.base != 0 => Some(Aprendida { global: todas.base, lineas: Vec::new() }),
        None => None,
    }
}

/// Mueve el reloj de la letra para que cada renglón cambie cuando de verdad entra la voz: entre dos renglones
/// aprendidos el tiempo se estira o encoge en línea recta (también las palabras de adentro).
pub fn corregir_ms(p: i64, a: &Aprendida) -> i64 {
    // Esquinas (inicio en la letra, momento real), siempre en orden.
    let mut esquinas: Vec<(i64, i64)> = Vec::with_capacity(a.lineas.len());
    for &(s, d) in &a.lineas {
        let real = s + d.clamp(-1500, 1500);
        if esquinas.last().is_none_or(|&(s0, r0)| s > s0 && real > r0) {
            esquinas.push((s, real));
        }
    }
    let Some(&(s0, r0)) = esquinas.first() else { return p - a.global.clamp(-1500, 1500) };
    if p < r0 {
        return p - (r0 - s0);
    }
    for par in esquinas.windows(2) {
        let ((sa, ra), (sb, rb)) = (par[0], par[1]);
        if p < rb {
            return sa + (p - ra) * (sb - sa) / (rb - ra).max(1);
        }
    }
    let &(sn, rn) = esquinas.last().unwrap_or(&(s0, r0));
    p - (rn - sn)
}

/// Los renglones que usa Moon para la canción que suena, para que Luna aprenda con los MISMOS tiempos
/// (luna_letra_actual.json; se escribe una vez por canción).
pub fn exportar_letra(track: &crate::media::Track, lines: &[moon_core::lyrics::Line]) {
    static ULTIMA: Mutex<Option<(String, usize)>> = Mutex::new(None);
    let clave = clave_cancion(&track.title, &track.artist);
    let Ok(mut ultima) = ULTIMA.lock() else { return };
    if ultima.as_ref().is_some_and(|(c, n)| *c == clave && *n == lines.len()) {
        return;
    }
    *ultima = Some((clave.clone(), lines.len()));
    drop(ultima);
    let datos = serde_json::json!({
        "clave": clave,
        "titulo": track.title,
        "artista": track.artist,
        "inicios": lines.iter().map(|l| l.at.as_millis() as u64).collect::<Vec<_>>(),
        "textos": lines.iter().map(|l| l.text.clone()).collect::<Vec<_>>(),
    });
    if let Ok(bytes) = serde_json::to_vec(&datos) {
        guardar_estado_musica("luna_letra_actual.json", &bytes);
    }
}

pub fn ajustes_letra() -> std::collections::HashMap<String, i32> {
    std::fs::read(carpeta().join("luna_ajustes_letra.json")).ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok()).unwrap_or_default()
}

pub fn clave_ajuste_letra(song: &crate::lyrics::Song) -> String {
    serde_json::to_string(&[&song.title, &song.artist, &song.album, &song.seconds.to_string()])
        .unwrap_or_default()
}

pub fn guardar_ajustes_letra(ajustes: &std::collections::HashMap<String, i32>) {
    if let Ok(bytes) = serde_json::to_vec(ajustes) {
        guardar_estado_musica("luna_ajustes_letra.json", &bytes);
    }
}

/// Qué parte de la canción (0 a 1) es ese milisegundo de su letra: lo contrario de `posicion_de_letra`.
pub fn fraccion_de_letra(track: &crate::media::Track, ms: u64, ajuste_ms: i32) -> Option<f32> {
    let largo = track.timeline?.duration.as_millis() as f32;
    (largo > 0.0).then(|| ((ms as f32 - ajuste_ms as f32) / largo).clamp(0.0, 1.0))
}

/// Lleva la canción de Sona a esa parte (0 a 1): Sona no deja que Windows la adelante (luna/sona_panel.py).
pub fn ir_sona(fraccion: f32) {
    if luna_motor::propio() {
        return luna_motor::pedir("ir", &[("f", &fraccion.to_string())]);
    }
    correr(&["sona_ir".to_string(), fraccion.to_string()]);
}

/// Abre Sona si está cerrada y la deja fuera de la vista (luna/plataforma_musica.py y sona_video.py).
pub fn abrir_musica() {
    if luna_motor::propio() {
        luna_motor::asegurar();
    }
    correr(&["abrir_musica".to_string()]);
}

/// Lo que hace un clic (lo llama app.rs).
pub fn hacer(a: Accion) {
    match a {
        Accion::Nada => {}
        Accion::Luna(args) => {
            correr(&args);
            olvidar();
        }
        Accion::Abrir(id) => {
            let _ = moon_shell::launcher::open(&id);
        }
        Accion::Pestana(w, tab) => {
            if let Ok(mut e) = ui_estado().lock() {
                e.insert(w, (tab, 0));
            }
        }
        Accion::Pagina(w, d) => {
            if let Ok(mut e) = ui_estado().lock() {
                let x = e.entry(w).or_insert((0, 0));
                x.1 = (x.1 + d).max(0);
            }
        }
        Accion::Volumen => VOLUMEN_ABIERTO.store(true, std::sync::atomic::Ordering::Relaxed),
        Accion::Fila => {
            FILA_ABIERTA.fetch_xor(true, std::sync::atomic::Ordering::Relaxed);
            if let Ok(mut giro) = GIRO_VINILO.lock() {
                *giro = 0;
            }
        }
        Accion::OpcionesVinilo => {
            let abiertas = !OPCIONES_VINILO.fetch_xor(true, std::sync::atomic::Ordering::Relaxed);
            FILA_ABIERTA.store(abiertas, std::sync::atomic::Ordering::Relaxed);
            if abiertas {
                if let Ok(mut giro) = GIRO_VINILO.lock() {
                    *giro = 0;
                }
            } else {
                VOLUMEN_ABIERTO.store(false, std::sync::atomic::Ordering::Relaxed);
            }
        }
        Accion::PanelMusica => luna_vitrina::alternar_panel(),
        Accion::Explorar(orden, dato) => luna_explorar::hacer(&orden, &dato),
        Accion::IrALetra(_) => {}
        Accion::AjusteMusica(clave, valor) => {
            if !clave.is_empty() {
                luna_vitrina::cambiar(&clave, &valor);
            }
        }
        Accion::Saltar(n) => saltar(n),
        Accion::SaltarA(n, titulo, artista, _) if luna_motor::propio() => {
            luna_motor::pedir("poner", &[("titulo", &titulo), ("artista", &artista), ("n", &n.to_string())]);
            if let Ok(mut giro) = GIRO_VINILO.lock() {
                *giro = 0;
            }
            FILA_ABIERTA.store(false, std::sync::atomic::Ordering::Relaxed);
        }
        Accion::SaltarA(n, titulo, artista, _) => {
            let Ok(mut salto) = SALTO.lock() else { return };
            if salto.as_mut().is_some_and(|s| !s.proceso.try_wait().is_ok_and(|r| r.is_some())) {
                return;
            }
            let limite = Instant::now() + Duration::from_secs(u64::from(n.unsigned_abs().min(30)) * 2 + 6);
            let args = ["sona_poner".to_string(), titulo.clone(), artista.clone(), n.to_string()];
            *salto = lanzar(&args).map(|proceso| Salto { titulo, artista, limite, proceso });
            if let Ok(mut g) = fila_giro().lock() {
                *g = 0;
            }
            if let Ok(mut giro) = GIRO_VINILO.lock() {
                *giro = 0;
            }
            FILA_ABIERTA.store(false, std::sync::atomic::Ordering::Relaxed);
        }
        Accion::GirarLista(cual, d) => luna_vitrina::girar(cual, d),
        Accion::GirarVinilo(d) => {
            if let Ok(mut giro) = GIRO_VINILO.lock() {
                *giro += d;
            }
        }
        Accion::Girar(d) => {
            if let Ok(mut g) = fila_giro().lock() {
                *g = (*g + d).max(0);
            }
        }
    }
}

/// La barra del volumen de Música está abierta (se abrió con el botón; se cierra al sacar el mouse).
static VOLUMEN_ABIERTO: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
/// La lista de lo que viene está desplegada.
static FILA_ABIERTA: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
static OPCIONES_VINILO: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

fn opciones_vinilo() -> bool {
    OPCIONES_VINILO.load(std::sync::atomic::Ordering::Relaxed)
}

fn suena_vinilo(track: Option<&crate::media::Track>) -> bool {
    track.is_some_and(|track| track.playing)
}

/// Enter en el campo de un widget de Luna (lo llama desk.rs): agrega el hábito o manda el mensaje.
pub fn enviar(kind: &str, texto: &str) {
    let texto = texto.trim();
    if texto.is_empty() {
        return;
    }
    match kind {
        "luna_habitos" => correr(&["habito_nuevo".into(), texto.into()]),
        "luna_chat" => correr(&["chat".into(), texto.into()]),
        _ => {}
    }
}

/// ¿Hay que redibujar este segundo? (los de Luna cambian solos: sí).
#[must_use]
pub fn vivo(kind: &str) -> bool {
    kind.starts_with("luna_")
}

// ---------------------------------------------------------------- animaciones
// 2026-12-16, usuario: "agrégale animaciones a los widgets". Cortas y solo mientras algo se mueve (el escritorio de
// Moon pide cuadros mientras `animando()`): al aparecer, las barras crecen en cascada y las filas se deslizan;
// cuando un valor cambia (un hábito, el volumen, un disco) llega a su lugar suavemente en vez de saltar.

const ENTRADA_MS: f32 = 900.0;
const CAMBIO_MS: f32 = 450.0;

struct Anim {
    inicio: Instant,
    /// clave -> (desde, hacia, desde cuándo)
    valores: HashMap<String, (f32, f32, Instant)>,
}

fn anim() -> &'static Mutex<Anim> {
    static A: OnceLock<Mutex<Anim>> = OnceLock::new();
    A.get_or_init(|| Mutex::new(Anim { inicio: Instant::now(), valores: HashMap::new() }))
}

fn ease(x: f32) -> f32 {
    let x = x.clamp(0.0, 1.0);
    1.0 - (1.0 - x).powi(3)
}

/// De 0 a 1 al aparecer los widgets, empezando `retraso_ms` después (para la cascada).
fn entrada(retraso_ms: f32) -> f32 {
    let Ok(a) = anim().lock() else { return 1.0 };
    let ms = a.inicio.elapsed().as_secs_f32() * 1000.0;
    ease((ms - retraso_ms) / ENTRADA_MS)
}

/// El valor que se ve de `clave`, camino a `objetivo`.
fn suave(clave: &str, objetivo: f32) -> f32 {
    suave_en(clave, objetivo, CAMBIO_MS)
}

/// Igual que `suave`, con su propia duración. El panel derecho y la cola del disco responden al clic.
fn suave_en(clave: &str, objetivo: f32, ms: f32) -> f32 {
    let Ok(mut a) = anim().lock() else { return objetivo };
    let ahora = Instant::now();
    let actual = |e: &(f32, f32, Instant)| {
        let p = ahora.saturating_duration_since(e.2).as_secs_f32() * 1000.0 / ms;
        e.0 + (e.1 - e.0) * ease(p)
    };
    let e = a.valores.entry(clave.to_string()).or_insert((objetivo, objetivo, ahora));
    if (e.1 - objetivo).abs() > 1e-4 {
        *e = (actual(e), objetivo, ahora);
    }
    actual(e)
}

/// ¿Hay una animación de Luna en curso? (el escritorio sigue pidiendo cuadros mientras sí).
#[must_use]
pub fn animando() -> bool {
    let Ok(a) = anim().lock() else { return false };
    let ahora = Instant::now();
    a.inicio.elapsed().as_secs_f32() * 1000.0 < ENTRADA_MS + 1500.0
        || a.valores.values().any(|e| (e.1 - e.0).abs() > 1e-4
            && ahora.saturating_duration_since(e.2).as_secs_f32() * 1000.0 < CAMBIO_MS)
}

/// ¿Un valor va de camino a otro? (la barra musical pide cuadros solo mientras sí).
pub fn cambiando() -> bool {
    let Ok(a) = anim().lock() else { return false };
    let ahora = Instant::now();
    a.valores.values().any(|e| (e.1 - e.0).abs() > 1e-4 && ahora.saturating_duration_since(e.2).as_secs_f32() * 1000.0 < CAMBIO_MS)
}

/// El vidrio del panel superior deja ver el escritorio a trav?s del color de la tarjeta.
pub fn fondo_de_panel(ui: &mut Ui, r: Rect) {
    let transparencia = &ui.config.appearance.transparency;
    let color = if ui.state.backdrop.is_some() {
        ui.pal.surface_container_highest.with_alpha(0.45)
    } else if transparencia.enabled {
        ui.pal.surface_container.with_alpha(transparencia.layers.max(transparencia.base * 0.6))
    } else {
        ui.pal.surface_container
    };
    ui.p.rect(r, ui.t.rounding.extra_large, color);
}

/// Las vistas previas de Construir (app/estudio.rs) se dibujan en una pantalla con este número o mayor.
const FOTOS: u32 = 900;

/// Dónde está el menú de Inicio mientras está abierto.
static MENU: Mutex<Option<Rect>> = Mutex::new(None);

/// Anota el lugar del menú; dice si cambió.
pub fn poner_menu(r: Option<Rect>) -> bool {
    let Ok(mut m) = MENU.lock() else { return false };
    let igual = match (*m, r) {
        (None, None) => true,
        (Some(a), Some(b)) => (a.x - b.x).abs() + (a.y - b.y).abs() + (a.w - b.w).abs() + (a.h - b.h).abs() < 1.0,
        _ => false,
    };
    *m = r;
    !igual
}

/// 2026-12-30: el menú no lleva fondo y sus letras se encimaban con las de los widgets de abajo.
fn bajo_el_menu(r: Rect) -> bool {
    MENU.lock().is_ok_and(|m| m.is_some_and(|m| m.x < r.right() && r.x < m.right() && m.y < r.bottom() && r.y < m.bottom()))
}

static ABIERTOS: Mutex<Option<HashMap<usize, bool>>> = Mutex::new(None);

/// Las piezas sin fondo que están fuera de su orilla (2026-12-30, usuario: "la barra musical arriba sin marco"): como no llevan
/// nada detrás, lo que tienen debajo se quita mientras están afuera.
static SIN_FONDO: Mutex<Option<HashMap<usize, Rect>>> = Mutex::new(None);

fn bajo_una_pieza(r: Rect) -> bool {
    SIN_FONDO.lock().is_ok_and(|s| {
        s.as_ref().is_some_and(|s| s.values().any(|m| m.x < r.right() && r.x < m.right() && m.y < r.bottom() && r.y < m.bottom()))
    })
}

/// ¿Está guardada en su orilla? Entonces no hay nada que volver a dibujar aunque sus datos cambien.
pub fn guardada(widget: &Widget, i: usize) -> bool {
    !widget.edge().is_empty()
        && !ABIERTOS.lock().is_ok_and(|a| a.as_ref().is_some_and(|a| a.get(&i).copied().unwrap_or(false)))
}

/// Lo guardado en una orilla (2026-12-30, usuario: "al ocultarlos me refería a que los pusiera como la barra de tareas, que
/// se oculta"): queda una pestañita y la pieza sale al acercar el mouse. Devuelve qué tan afuera está (0 a 1) y su pestaña.
pub fn cajon(ui: &mut Ui, widget: &Widget, i: usize, r: Rect, bounds: Rect, view: DeskView) -> (f32, Rect) {
    let orilla = widget.edge();
    let (largo, grueso) = (78.0, 30.0);
    let f = widget.number("pestana").map_or_else(
        || if matches!(orilla, "izquierda" | "derecha") { r.center().1 / bounds.h } else { r.center().0 / bounds.w },
        |v| (v / 100.0).clamp(0.05, 0.95),
    );
    let pestana = match orilla {
        "izquierda" => Rect::new(bounds.x, bounds.y + bounds.h * f - largo / 2.0, grueso, largo),
        "derecha" => Rect::new(bounds.right() - grueso, bounds.y + bounds.h * f - largo / 2.0, grueso, largo),
        "arriba" => Rect::new(bounds.x + bounds.w * f - largo / 2.0, bounds.y, largo, grueso),
        _ => Rect::new(bounds.x + bounds.w * f - largo / 2.0, bounds.bottom() - grueso, largo, grueso),
    };
    if view.screen >= FOTOS {
        return (0.0, pestana);
    }
    if view.editing {
        return (if view.focus == Some(i) { 1.0 } else { 0.0 }, pestana);
    }
    // Desde la orilla hasta el final de la pieza, para que no se cierre en el camino.
    let x0 = r.x.min(pestana.x);
    let y0 = r.y.min(pestana.y);
    let todo = Rect::new(x0, y0, r.right().max(pestana.right()) - x0, r.bottom().max(pestana.bottom()) - y0).inset(-10.0);
    let abierto = {
        let Ok(mut a) = ABIERTOS.lock() else { return (0.0, pestana) };
        let e = a.get_or_insert_default().entry(i).or_insert(false);
        *e = if *e { ui.hovered(todo) || ui.pressed } else { ui.hovered(pestana) };
        *e
    };
    if let Ok(mut s) = SIN_FONDO.lock() {
        let s = s.get_or_insert_default();
        if abierto && widget.background == "none" {
            s.insert(i, r);
        } else {
            s.remove(&i);
        }
    }
    // Los cuadros siguen al mouse por estas zonas: entrar o salir de una vuelve a dibujar.
    ui.click(if abierto { todo } else { pestana }, Action::LunaWidget(Accion::Nada));
    (suave_en(&format!("cajon{i}"), if abierto { 1.0 } else { 0.0 }, 220.0), pestana)
}

/// Cuánto se corre la pieza hacia su orilla cuando le falta `falta` (0 a 1) para salir.
pub fn corrida(orilla: &str, r: Rect, bounds: Rect, falta: f32) -> (f32, f32) {
    match orilla {
        "izquierda" => (-(r.right() - bounds.x + 30.0) * falta, 0.0),
        "derecha" => ((bounds.right() - r.x + 30.0) * falta, 0.0),
        "arriba" => (0.0, -(r.bottom() - bounds.y + 30.0) * falta),
        _ => (0.0, (bounds.bottom() - r.y + 30.0) * falta),
    }
}

/// El icono de la pestaña de cada pieza.
pub fn icono_de(kind: &str) -> char {
    match kind {
        "luna_habitos" => icons::CHECK,
        "luna_sistema" | "system" => icons::MEMORY,
        "luna_chat" => icons::CHAT,
        "luna_control" => icons::VOLUME_UP,
        "luna_musica" | "music" => icons::MUSIC_NOTE,
        "clock" | "luna_reloj" | "calendar" => icons::SCHEDULE,
        "notes" => icons::CONTENT_PASTE,
        _ => icons::APPS,
    }
}

/// ¿Esta pieza no se ve ahora? (es de otro diseño de Música, no suena nada, o tiene el menú encima).
#[must_use]
pub fn escondida(ui: &Ui, widget: &Widget, r: Rect, view: DeskView) -> bool {
    // Lo que el diseño decidió no enseñar. Tampoco al construir (se encimaba con lo demás): se regresa desde «Ocultas».
    if widget.option("oculto") == "si" {
        return true;
    }
    let fondo = widget.kind == "visualizer" || (widget.kind == "music" && widget.style == "luna_disco");
    if view.screen < FOTOS && !view.editing && !fondo && (bajo_el_menu(r) || (widget.edge().is_empty() && bajo_una_pieza(r))) {
        return true;
    }
    view.screen < FOTOS && modo_disco(ui) && luna_vitrina::escondida(ui, widget, r, view.editing)
}

pub fn draw(ui: &mut Ui, widget: &Widget, card: Rect, r: Rect, index: usize, view: DeskView) {
    match widget.kind.as_str() {
        "luna_habitos" => habitos(ui, widget, r, index, view),
        "luna_sistema" => sistema(ui, widget, r),
        "luna_chat" => chat(ui, widget, r, index, view),
        "luna_apps" => apps(ui, r, index, view),
        "luna_reloj" => reloj(ui, widget, r),
        "luna_lista" => luna_vitrina::lista_pieza(ui, widget, card, view.screen >= FOTOS),
        "luna_control" if widget.style == "luna_cajon" => {},
        "luna_control" if widget.style == "luna_lateral" => lateral(ui, r),
        "luna_control" => control(ui, widget, r),
        "luna_musica" => luna_explorar::barra_pieza(ui, r),
        _ => {}
    }
    let _ = card;
}

// ---------------------------------------------------------------- reloj y clima / brillo y sonido
// 2026-12-16, usuario: "la barra de tareas en medio del escritorio y el reloj y el clima arriba, abajo el calendario
// y los ajustes de brillo, sonido y la pestaña de los iconos del sistema" (columna central de Home).

/// El `remove` de Material Symbols (Moon no lo trae en icons.rs).
const MENOS: char = '\u{e15b}';

/// ¿Este widget lleva el vidrio del panel superior? Los de Luna y el calendario (2026-12-16, usuario: "el
/// calendario, el fondo debe ser transparente como los demás widgets").
#[must_use]
pub fn con_vidrio(kind: &str) -> bool {
    vivo(kind) || kind == "calendar"
}

/// 2026-12-17, usuario: "el reloj en todos los escritorios debe ser así" [foto de la pantalla de bloqueo del iPhone:
/// la fecha chica arriba ("Thu 30 Apr") y la hora ENORME de vidrio, que deja ver el fondo]. La fecha en español con
/// los grados; la hora con un relleno de vidrio (blanco translúcido que se desvanece hacia abajo), un filo claro y una
/// sombra suave para que se lea sobre cualquier fondo. Clic en la fecha = el clima de Moon.
fn reloj(ui: &mut Ui, widget: &Widget, r: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let c = ui.state.clock;
    let doce = ui.config.services.use_twelve_hour_clock;
    let hora = crate::modules::clocks::full_time(widget, &c, doce, false);
    let fecha = fecha_de(ui, widget);
    let blanco = moon_config::parse_hex(widget.option("texto")).map_or(Color::rgba(1.0, 1.0, 1.0, 1.0), Color::from_u32);
    let letra = if widget.font.is_empty() { "Segoe UI Variable Display" } else { widget.font.as_str() };
    let alto_fecha = (r.h * 0.13).max(t.font.normal);
    let caja_fecha = Rect::new(r.x, r.y, r.w, if fecha.is_empty() { 0.0 } else { alto_fecha * 1.35 });
    let estilo_fecha = TextStyle::new(alto_fecha).weight(600.0).center();
    ui.p.text(&fecha, Rect::new(caja_fecha.x + 1.0, caja_fecha.y + 2.0, caja_fecha.w, caja_fecha.h), estilo_fecha,
              pal.shadow.with_alpha(0.35));
    ui.p.text(&fecha, caja_fecha, estilo_fecha, blanco.with_alpha(0.92));
    if !fecha.is_empty() {
        ui.click(caja_fecha, Action::OpenWeather);
    }
    // La hora: tan alta como quepa (el reloj del iPhone ocupa casi todo el ancho).
    let mut alto_hora = (r.h - caja_fecha.h) * 0.98;
    let mut estilo = TextStyle::new(alto_hora).weight(600.0).center().face(letra);
    let (ancho, _) = ui.p.measure(&hora, estilo);
    if ancho > r.w * 0.98 {
        alto_hora *= r.w * 0.98 / ancho;
        estilo = TextStyle::new(alto_hora).weight(600.0).center().face(letra);
    }
    let caja = Rect::new(r.x, caja_fecha.bottom() - alto_hora * 0.12, r.w, alto_hora * 1.15);
    ui.p.text(&hora, Rect::new(caja.x, caja.y + 4.0, caja.w, caja.h), estilo, pal.shadow.with_alpha(0.18));
    ui.p.text_gradient(&hora, caja, estilo, blanco.with_alpha(0.62), blanco.with_alpha(0.22));
    ui.p.text_outline(&hora, caja, estilo, 1.4, blanco.with_alpha(0.55), false);
}

/// «Mié 23 dic  ·  21°», o como la pida esta pieza.
fn fecha_de(ui: &Ui, widget: &Widget) -> String {
    const DIAS: [&str; 7] = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
    const MESES: [&str; 12] = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
    let c = ui.state.clock;
    if widget.option("fecha").is_empty() {
        let mut partes = Vec::new();
        if widget.shows("date") {
            partes.push(format!(
                "{} {} {}",
                DIAS[(c.weekday % 7) as usize],
                c.day,
                MESES[(c.month.clamp(1, 12) - 1) as usize]
            ));
        }
        if widget.shows("weather") {
            partes.extend(crate::modules::clocks::degrees(ui));
        }
        partes.join("  ·  ")
    } else {
        crate::modules::clocks::date(ui, widget, "ddd d MMM").unwrap_or_default()
    }
}

/// Un botón redondo con icono.
fn boton(ui: &mut Ui, r: Rect, icono: char, accion: Action) {
    let pal = *ui.pal;
    let fondo = if ui.hovered(r) {
        pal.on_surface.with_alpha(0.16)
    } else {
        pal.on_surface.with_alpha(0.07)
    };
    ui.p.rect(r, r.h / 2.0, fondo);
    let (cx, cy) = r.center();
    if icono == MENOS {
        // La fuente de iconos de Moon no trae "remove": salía un cuadrito. Se dibuja la raya.
        let l = r.h * 0.38;
        ui.p.rect(Rect::new(cx - l / 2.0, cy - 1.0, l, 2.0), 1.0, pal.on_surface);
    } else {
        ui.p.icon(icono, cx, cy, r.h * 0.55, 1.0, pal.on_surface);
    }
    ui.click(r, accion);
}

/// Una columna: + arriba, la barra vertical que se llena hacia arriba (la rueda del mouse también la mueve), − abajo,
/// el icono (clic = su acción) y el porcentaje.
#[allow(clippy::too_many_arguments)]
fn columna(ui: &mut Ui, r: Rect, valor: f32, color: Color, icono: char, al_icono: Action, mas: Action, menos: Action,
           rueda: Action) {
    let t = *ui.t;
    let pal = *ui.pal;
    let b = r.w.min(34.0);
    let cx = r.x + r.w / 2.0;
    boton(ui, Rect::new(cx - b / 2.0, r.y, b, b), icons::ADD, mas);
    let pie = b + t.font.small * 1.6;
    let barra_r = Rect::new(cx - 6.0, r.y + b + 8.0, 12.0, (r.h - b * 2.0 - pie - 16.0).max(20.0));
    ui.p.rect(barra_r, 6.0, pal.on_surface.with_alpha(0.10));
    let valor = suave(&format!("columna{:.0}", r.x), valor.clamp(0.0, 1.0)) * entrada(200.0);
    let lleno = barra_r.h * valor;
    if lleno > 0.0 {
        ui.p.rect(Rect::new(barra_r.x, barra_r.bottom() - lleno, barra_r.w, lleno.max(barra_r.w)), 6.0, color);
    }
    ui.scroll(Rect::new(r.x, barra_r.y, r.w, barra_r.h), rueda);
    boton(ui, Rect::new(cx - b / 2.0, barra_r.bottom() + 8.0, b, b), MENOS, menos);
    let y_icono = barra_r.bottom() + 8.0 + b + 4.0;
    let icono_r = Rect::new(cx - b / 2.0, y_icono, b, b);
    ui.p.icon(icono, cx, icono_r.center().1, b * 0.62, 1.0, pal.on_surface);
    ui.click(icono_r, al_icono);
    ui.p.text(
        &format!("{:.0}%", valor * 100.0),
        Rect::new(r.x - 10.0, icono_r.bottom(), r.w + 20.0, t.font.small * 1.5),
        TextStyle::new(t.font.small).weight(600.0).center(),
        pal.on_surface_variant,
    );
}

/// Volumen y brillo en vertical, y los iconos del sistema (las apps de la bandeja) en una columna, sin la flechita
/// (2026-12-16: "el volumen y brillo deben estar en vertical y los iconos deben estar igual en vertical").
fn control(ui: &mut Ui, widget: &Widget, r: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let ancho_col = 52.0;
    let iconos_w = 52.0;
    let espacio = ((r.w - ancho_col * 2.0 - iconos_w) / 2.0).max(6.0);
    // Volumen
    let (con_vol, con_bri) = (widget.shows("volumen"), widget.shows("brillo"));
    // Un monitor que no deja cambiar el brillo no ocupa lugar, si hay otra cosa que enseñar.
    let con_bri = con_bri && (!ui.state.brightness.is_empty() || !(con_vol || widget.shows("iconos")));
    let vol = Rect::new(r.x, r.y, if con_vol { ancho_col } else { 0.0 }, r.h);
    if let Some(v) = ui.state.volume.filter(|_| con_vol) {
        let icono = if v.muted || v.percent == 0 { icons::VOLUME_OFF } else { icons::VOLUME_UP };
        let valor = if v.muted { 0.0 } else { f32::from(v.percent) / 100.0 };
        columna(ui, vol, valor, pal.primary, icono, Action::ToggleMute, Action::VolumeStep(1), Action::VolumeStep(-1),
                Action::VolumeStep(0));
    }
    // Brillo (por DDC/CI: no todos los monitores dejan cambiarlo desde Windows)
    let bri = Rect::new(vol.right() + if con_vol { espacio } else { 0.0 }, r.y, if con_bri { ancho_col } else { 0.0 }, r.h);
    let brillo = ui.state.brightness.iter().next().map(|(m, v)| (*m, *v));
    if !con_bri {
        // Este panel no lleva brillo.
    } else if let Some((monitor, valor)) = brillo {
        let icono = if valor < 0.34 { icons::BRIGHTNESS_LOW } else { icons::BRIGHTNESS_HIGH };
        columna(ui, bri, valor, pal.tertiary, icono, Action::BrightnessStep(monitor, 0),
                Action::BrightnessStep(monitor, 1), Action::BrightnessStep(monitor, -1),
                Action::BrightnessStep(monitor, 0));
    } else {
        ui.p.icon(icons::BRIGHTNESS_LOW, bri.center().0, bri.y + 20.0, 22.0, 1.0, pal.on_surface_variant);
        ui.p.text(
            "Tu monitor no deja cambiar el brillo desde Windows",
            Rect::new(bri.x - 8.0, bri.y + 40.0, bri.w + 16.0, bri.h - 40.0),
            TextStyle::new(t.font.smaller).center().wrap(),
            pal.on_surface_variant,
        );
    }
    // Los iconos del sistema en columnas, de arriba abajo. 2026-12-17, usuario: "el widget de los iconos del sistema
    // no salen todos": con una sola columna cabían 8 y había 10. Ahora usan todo el ancho que dejan volumen y brillo
    // y, si aun así no caben, se hacen más chicos (hasta 24 px). Clic derecho en uno = su menú (abrir, cerrar...).
    if !widget.shows("iconos") {
        return;
    }
    let apps = ui.state.tray.clone();
    let hueco = 6.0;
    let izq = bri.right() + espacio.min(12.0);
    let col = Rect::new(izq, r.y, (r.right() - izq).max(iconos_w), r.h);
    let n = apps.len().max(1);
    let mut lado: f32 = 40.0;
    while lado > 24.0 {
        let filas = ((col.h + hueco) / (lado + hueco)).floor().max(1.0) as usize;
        let columnas = ((col.w + hueco) / (lado + hueco)).floor().max(1.0) as usize;
        if filas * columnas >= n {
            break;
        }
        lado -= 2.0;
    }
    let paso = lado + hueco;
    let filas = ((col.h + hueco) / paso).floor().max(1.0) as usize;
    let columnas = ((col.w + hueco) / paso).floor().max(1.0) as usize;
    let usadas = n.div_ceil(filas).min(columnas);
    // Pegadas a la derecha, como estaba la columna.
    let x_der = col.right() - usadas as f32 * paso + hueco;
    for (i, app) in apps.iter().take(filas * columnas).enumerate() {
        let (cx_i, fy) = (i / filas, i % filas);
        let tile = Rect::new(x_der + cx_i as f32 * paso, col.y + fy as f32 * paso, lado, lado);
        let over = ui.hovered(tile);
        ui.p.rect(tile, lado * 0.3, pal.on_surface.with_alpha(if over { 0.14 } else { 0.06 }));
        ui.click(tile, Action::OpenTrayApp(app.path.clone()));
        let side = lado * if over { 0.64 } else { 0.58 };
        let (cx, cy) = tile.center();
        let icon_rect = Rect::new(cx - side / 2.0, cy - side / 2.0, side, side);
        // 2026-12-18 ("hay iconos que no tienen imagen"): primero la foto que Windows guarda del icono de la bandeja;
        // el del .exe solo si falta. Ollama, MSI Center y WhatsApp no traen icono en el .exe y salía el genérico.
        if let Some(icon) = &app.icon {
            ui.p.image_fit(app.key, icon, icon_rect);
        } else if let Some(icon) = ui.state.icons.get(&app.path) {
            ui.p.image_fit(state::image_key(&app.path), &icon, icon_rect);
        } else {
            ui.p.icon(icons::APPS, cx, cy, side, 0.0, pal.on_surface_variant);
        }
    }
}

// ---------------------------------------------------------------- visualizador "liquido"
// 2026-12-17, usuario (escritorio Música). Primero: "el efecto de ondas de la música ponlas de este estilo" (imagen
// de mármol líquido). Después: "la idea es que el efecto líquido sea en TODA la pantalla y que tenga los colores del
// fondo de pantalla pero en desvanecido", con dos videos de referencia de luces ambientales ("Abstract Fire Motion",
// "Red Glow mood lights": manchas de luz grandes y borrosas que se mueven lento). Aquí: 7 manchas de luz (degradados
// radiales que se apagan hacia la orilla) con los colores de la paleta, que Moon saca del fondo de pantalla;
// flotan solas y despacio (también en silencio); con música cada una crece y brilla con su banda del espectro y el
// golpe las hincha. Translúcidas: el video del fondo se sigue viendo debajo. Estilo del widget visualizer: "liquido".

// Luego: "quiero que cada color sea una nota musical ... tanto las ondas como las luces LED" (12 manchas por nota).
// Los LED se quedaron por nota (luces.py lee luna_notas.txt). Y al final (mismo día), para la PANTALLA: "hazlas de
// este estilo [imagen de mármol líquido morado: bandas claras y oscuras que se tuercen, con brillos finos en las
// orillas] y con colores del fondo de pantalla". Aquí: un campo de mármol (el espacio torcido tres veces sobre sí
// mismo, "domain warping", con senos en vez de ruido) se calcula en una imagen chica (160×90) y Direct2D la estira a
// toda la pantalla con interpolación cúbica: las bandas quedan lisas. Colores = la paleta que Moon saca del
// fondo (oscuro → color principal → claro → brillo casi blanco). La música lo mueve: el volumen acelera el flujo y lo
// tuerce más; cada golpe lo empuja y suelta una onda clara que se abre. Lo oscuro deja ver un poco el video.

/// Marca para widgets_luna.soporta: el exe ya dibuja el mármol líquido (marcas anteriores: semitono, luces con la
/// paleta, luces por nota).
pub const LIQUIDO: &str = "marmol_notas_fondo_luna_v15";

/// Ondas vivas: (cuándo nació, centro x, centro y).
fn ondas() -> &'static Mutex<Vec<(Instant, f32, f32)>> {
    static O: OnceLock<Mutex<Vec<(Instant, f32, f32)>>> = OnceLock::new();
    O.get_or_init(|| Mutex::new(Vec::new()))
}

const VIDA_ONDA: f32 = 1.8; // segundos
// "se ve pixeleado y no abarca toda la pantalla" (2026-12-17): la imagen pasó de 160×90 a 320×180 (cada punto mide
// 6 px en vez de 12 y Direct2D la estira con interpolación cúbica) y se calcula en su PROPIO hilo, con senos rápidos,
// para no trabar la pantalla ni gastar más CPU. Y el widget se dibuja sobre toda la pantalla (`bounds` en el parche
// de widgets.rs), no dentro del área segura con su margen.
// Luego: "se ve pixeleado, quiero que esté en mejor calidad, como en vector": 480×270 (cada punto 4 px), repartida
// en 4 hilos, y dibujada con DrawBitmap cúbico (image_fit): el pincel de image() estiraba en bloques.
// Y: "debe ser 1920x1080, ese es el tamaño de la pantalla": cubre los 1920×1080; se calcula a la mitad exacta
// (960×540, cada punto = 2×2 pixeles, invisible con el estirado cúbico). Los 2 millones de puntos completos
// 25 veces por segundo en el procesador trabarían la PC: eso sería un shader en la tarjeta de video.
const MARMOL_W: usize = 960;
const MARMOL_H: usize = 540;
const HILOS_MARMOL: usize = 8;
/// La imagen del mármol en el caché de Moon (se olvida y se sube otra cada vez que cambia).
const CLAVE_MARMOL: u64 = 0x4C55_4E41_4D41_524D;
/// Cada cuánto calcula el hilo una imagen nueva (25 por segundo: el flujo es lento, más no se nota).
const CADA_MARMOL: Duration = Duration::from_millis(40);

/// Lo que la pantalla le pide al hilo del mármol.
#[derive(Clone, Copy)]
struct Pedido {
    paleta: [Color; 4],
    fase: f32,
    torcer: f32,
    golpe: f32,
    visto: Instant,
}

struct Marmol {
    fase: f32,
    antes: Instant,
    pedido: Option<Pedido>,
    /// Los 2 tonos de las notas, suavizados.
    tonos: Option<(Color, Color)>,
    /// La última imagen del hilo: (número, imagen).
    hecha: Option<(u64, std::sync::Arc<moon_shell::icons::IconImage>)>,
    subida: u64,
}

fn marmol() -> &'static Mutex<Marmol> {
    static M: OnceLock<Mutex<Marmol>> = OnceLock::new();
    M.get_or_init(|| {
        // El hilo: calcula mientras la pantalla lo pida (se duerme si el escritorio Música no está a la vista).
        std::thread::Builder::new()
            .name("luna-marmol".into())
            .spawn(|| {
                let mut numero = 0u64;
                loop {
                    let inicio = Instant::now();
                    let pedido = marmol().lock().ok().and_then(|m| m.pedido);
                    match pedido {
                        Some(p) if inicio.duration_since(p.visto) < Duration::from_secs(1) => {
                            let imagen = pintar_marmol(&p.paleta, p.fase, p.torcer, p.golpe);
                            numero += 1;
                            if let Ok(mut m) = marmol().lock() {
                                m.hecha = Some((numero, std::sync::Arc::new(imagen)));
                            }
                            std::thread::sleep(CADA_MARMOL.saturating_sub(inicio.elapsed()));
                        }
                        _ => std::thread::sleep(Duration::from_millis(250)),
                    }
                }
            })
            .ok();
        Mutex::new(Marmol { fase: 0.0, antes: Instant::now(), pedido: None, tonos: None, hecha: None, subida: 0 })
    })
}

/// Seno rápido (parábola corregida, error < 0.1 %): el mármol hace ~30 por punto.
fn seno(x: f32) -> f32 {
    let x = x * (0.5 * std::f32::consts::FRAC_1_PI);
    let x = x - x.round(); // -0.5..0.5 de vuelta
    let y = 8.0 * x - 16.0 * x * x.abs();
    0.225 * (y * y.abs() - y) + y
}

fn coseno(x: f32) -> f32 {
    seno(x + std::f32::consts::FRAC_PI_2)
}

/// Senos rotados en 3 escalas: un "ruido" liso, de -1 a 1 más o menos.
fn ondulado(mut x: f32, mut y: f32, t: f32) -> f32 {
    let mut v = 0.0;
    let mut a = 0.55;
    for i in 0..3 {
        v += a * (seno(x + t * 0.7) * coseno(y * 1.3 - t * 0.5));
        let (nx, ny) = (1.6 * x - 1.2 * y, 1.2 * x + 1.6 * y);
        x = nx + 1.7 * i as f32;
        y = ny - 0.9 * i as f32;
        a *= 0.5;
    }
    v
}

fn suavizado(a: f32, b: f32, x: f32) -> f32 {
    let t = ((x - a) / (b - a)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// El color del mármol en `v` (0..1): oscuro → principal → claro → brillo.
fn color_marmol(paleta: &[Color; 4], v: f32) -> Color {
    let v = v.clamp(0.0, 1.0) * 3.0;
    let i = (v.floor() as usize).min(2);
    let f = suavizado(0.0, 1.0, v - i as f32);
    paleta[i].mix(paleta[i + 1], f)
}

/// Aleja el color del gris de su misma luz (`k` > 1 = más vivo).
/// El color de cada nota (2026-12-17: "los colores de cada nota deben ser diferentes" y luego "los colores deben ser
/// los que están de fondo de pantalla"): los 4 colores del fondo, cada uno en 3 luces (oscuro, medio, claro) = 12
/// colores distintos, todos del fondo. Notas vecinas cambian de color del fondo; cada 4 notas, de luz. Nunca gris,
/// negro ni blanco. Igual que luces.notas_del_fondo.
fn color_nota(fondo: &[Color; 4], n: usize) -> Color {
    let (h, s, _) = a_hsl(fondo[n % 4]);
    de_hsl(h, s.clamp(0.35, 0.85), [0.34, 0.5, 0.66][(n / 4) % 3])
}

/// Los 4 colores del fondo (la paleta que Moon sacó una vez del cuadro del video).
fn colores_fondo(pal: &moon_theme::Palette) -> [Color; 4] {
    [pal.primary, pal.secondary, pal.tertiary, pal.primary_container]
}

fn a_hsl(c: Color) -> (f32, f32, f32) {
    let (max, min) = (c.r.max(c.g).max(c.b), c.r.min(c.g).min(c.b));
    let l = (max + min) / 2.0;
    if (max - min).abs() < 1e-6 {
        return (0.0, 0.0, l);
    }
    let d = max - min;
    let s = if l > 0.5 { d / (2.0 - max - min) } else { d / (max + min) };
    let h = if max == c.r {
        ((c.g - c.b) / d).rem_euclid(6.0)
    } else if max == c.g {
        (c.b - c.r) / d + 2.0
    } else {
        (c.r - c.g) / d + 4.0
    };
    (h / 6.0, s, l)
}

fn de_hsl(h: f32, s: f32, l: f32) -> Color {
    let q = if l < 0.5 { l * (1.0 + s) } else { l + s - l * s };
    let p = 2.0 * l - q;
    let canal = |mut t: f32| {
        t = t.rem_euclid(1.0);
        if t < 1.0 / 6.0 {
            p + (q - p) * 6.0 * t
        } else if t < 0.5 {
            q
        } else if t < 2.0 / 3.0 {
            p + (q - p) * (2.0 / 3.0 - t) * 6.0
        } else {
            p
        }
    };
    Color::rgba(canal(h + 1.0 / 3.0), canal(h), canal(h - 1.0 / 3.0), 1.0)
}

fn saturar(c: Color, k: f32) -> Color {
    let gris = 0.3 * c.r + 0.59 * c.g + 0.11 * c.b;
    let s = |x: f32| (gris + (x - gris) * k).clamp(0.0, 1.0);
    Color::rgba(s(c.r), s(c.g), s(c.b), c.a)
}

fn pintar_marmol(paleta: &[Color; 4], fase: f32, torcer: f32, golpe: f32) -> moon_shell::icons::IconImage {
    let mut bgra = vec![0u8; MARMOL_W * MARMOL_H * 4];
    let aspecto = MARMOL_W as f32 / MARMOL_H as f32;
    let sombra_c = paleta[0].mix(paleta[1], 0.15); // las orillas oscuras: el tono oscuro, nunca negro
    let filas = MARMOL_H.div_ceil(HILOS_MARMOL);
    std::thread::scope(|s| {
        for (parte, trozo) in bgra.chunks_mut(filas * MARMOL_W * 4).enumerate() {
            s.spawn(move || pintar_filas(trozo, parte * filas, paleta, sombra_c, aspecto, fase, torcer, golpe));
        }
    });
    moon_shell::icons::IconImage { width: MARMOL_W as u32, height: MARMOL_H as u32, bgra }
}

#[allow(clippy::too_many_arguments)]
fn pintar_filas(
    bgra: &mut [u8],
    primera: usize,
    paleta: &[Color; 4],
    sombra_c: Color,
    aspecto: f32,
    fase: f32,
    torcer: f32,
    golpe: f32,
) {
    for jj in 0..bgra.len() / (MARMOL_W * 4) {
        let j = primera + jj;
        for i in 0..MARMOL_W {
            let px = i as f32 / MARMOL_W as f32 * 2.6 * aspecto;
            let py = j as f32 / MARMOL_H as f32 * 2.6;
            // El espacio torcido tres veces: de ahí las vueltas del mármol.
            let qx = ondulado(px, py, fase);
            let qy = ondulado(px + 5.2, py + 1.3, fase);
            let rx = ondulado(px + 3.0 * qx + 1.7, py + 3.0 * qy + 9.2, fase * 1.3);
            let ry = ondulado(px + 3.0 * qx + 8.3, py + 3.0 * qy + 2.8, fase * 1.3);
            let f = ondulado(px + torcer * 3.2 * rx + golpe * 0.4, py + torcer * 3.2 * ry, fase * 0.8);
            // Contraste de pintura: las bandas se separan (suavizado) en vez de quedar en un gris medio.
            let v = suavizado(0.0, 1.0, 0.45 + 0.9 * f + 0.3 * qx);
            let mut c = color_marmol(paleta, v);
            // Brillo fino donde lo claro toca lo de en medio, y una orilla oscura donde lo de en medio toca lo oscuro
            // (las líneas de la pintura).
            let brillo = (-((v - 0.70) / 0.04).powi(2)).exp();
            let sombra = (-((v - 0.30) / 0.04).powi(2)).exp();
            c = c.mix(paleta[3], brillo * 0.8).mix(sombra_c, sombra * 0.6);
            // "se tiene que ver el video de atrás, las ondas se tienen que ver como parte del video" (2026-12-17):
            // el relleno de las bandas es un tinte (15-40 %) y lo que se marca son los brillos y las orillas oscuras,
            // así las ondas quedan dibujadas SOBRE el video, no lo tapan.
            let alfa = (0.15 + 0.25 * v * v + 0.6 * brillo + 0.5 * sombra).min(0.9);
            let k = (jj * MARMOL_W + i) * 4;
            bgra[k] = (c.b * alfa * 255.0) as u8;
            bgra[k + 1] = (c.g * alfa * 255.0) as u8;
            bgra[k + 2] = (c.r * alfa * 255.0) as u8;
            bgra[k + 3] = (alfa * 255.0) as u8;
        }
    }
}

/// El fondo de Música se activa con la reproducción. La cola y los controles tienen su propia visibilidad.
pub fn liquido(ui: &mut Ui, widget: &Widget, r: Rect) {
    if !modo_disco(ui) {
        liquido_marmol(ui, widget, r);
        return;
    }
    static SIN_PALETA: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
    if !suena_vinilo(ui.state.media.as_ref()) {
        if ui.state.media.is_none() && !SIN_PALETA.swap(true, std::sync::atomic::Ordering::Relaxed) {
            let _ = std::fs::remove_file(carpeta().join("luna_paleta_album.txt"));
        }
        // 2026-12-18, usuario: "cuando no suena nada de música conserva el wallpaper que tengo, no dejes una
        // pantalla en negro". Sin música no se pinta nada (se ve el fondo de Lively); solo se tapa el último cuadro
        // del video de la canción mientras el motor todavía lo enseña tras la pausa.
        if VIDEO_MUSICA.load(std::sync::atomic::Ordering::Relaxed) {
            ui.p.rect(r, 0.0, Color::rgba(0.035, 0.038, 0.046, 1.0));
        }
        return;
    }
    SIN_PALETA.store(false, std::sync::atomic::Ordering::Relaxed);
    if luna_vitrina::activa() {
        luna_vitrina::fondo(ui, r);
        return;
    }
    // 2026-12-18: con el edit de la favorita de fondo no se oscurece ni se pintan ondas: el edit es el fondo entero.
    if edit_sonando() {
        return;
    }
    let op = ui.p.opacity;
    let portada_fondo = album(ui);
    let video = VIDEO_MUSICA.load(std::sync::atomic::Ordering::Relaxed);
    if !video && let Some((_, img)) = portada_fondo {
        let titulo = ui.state.media.as_ref().map(|t| format!("{}\t{}", t.title, t.artist)).unwrap_or_default();
        let clave = crate::state::image_key(&format!("luna_album_fondo:{titulo}"));
        // "el fondo de pantalla debe ser del color del álbum pero en pantalla completa" (2026-12-17): la portada
        // estirada como cuadro del lado mayor (cubre todo; image_fit dejaba franjas del fondo a los lados).
        let lado = r.w.max(r.h);
        let (fx, fy) = r.center();
        ui.p.image(clave, &img, Rect::new(fx - lado / 2.0, fy - lado / 2.0, lado, lado), 0.0);
        ui.p.rect(r, 0.0, Color::rgba(0.0, 0.0, 0.0, 0.28));
    }
    if video {
        ui.p.rect(r, 0.0, Color::rgba(0.0, 0.0, 0.0, 0.33));
        ui.p.opacity *= 0.27;
    }
    liquido_marmol(ui, widget, r);
    if video {
        ui.p.opacity = op * 0.55;
    }
    escena_musical(ui, r);
    ui.p.opacity = op;
}

/// Los 4 colores con que se pintan las ondas, para que los LED usen los mismos (2026-12-17: "los colores de las LED
/// deben ser los mismos que las ondas"): «ms r g b;r g b;r g b;r g b» en luna_color_ondas.txt, 10 veces por segundo.
fn avisar_ondas(paleta: &[Color; 4]) {
    static ANTES: Mutex<Option<Instant>> = Mutex::new(None);
    let Ok(mut antes) = ANTES.lock() else { return };
    if antes.is_some_and(|a| a.elapsed() < Duration::from_millis(100)) {
        return;
    }
    *antes = Some(Instant::now());
    let ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_millis());
    let colores: Vec<String> = paleta.iter()
        .map(|c| format!("{} {} {}", (c.r * 255.0).round(), (c.g * 255.0).round(), (c.b * 255.0).round()))
        .collect();
    let _ = std::fs::write(carpeta().join("luna_color_ondas.txt"), format!("{ms} {}", colores.join(";")));
}

fn liquido_marmol(ui: &mut Ui, widget: &Widget, r: Rect) {
    std::hint::black_box(LIQUIDO); // que la marca quede en el exe
    let _ = widget;
    let sonido = crate::modules::motion::sound(ui.state.spectrum);
    let nivel = sonido.level.clamp(0.0, 1.0);
    let golpe = sonido.beat.clamp(0.0, 1.0);
    let negro = Color::rgba(0.0, 0.0, 0.0, 1.0);
    let blanco = Color::rgba(1.0, 1.0, 1.0, 1.0);
    // "los colores de las ondas cambian dependiendo de las notas musicales de la canción, pero sin llegar a blanco o
    // negro absoluto: deben ser degradados de los colores del wallpaper" (2026-12-17). Los 4 colores del fondo (la
    // paleta que Moon sacó UNA vez del cuadro del video) dan 12 tonos, uno por nota (como los LED); el mármol va
    // del tono de la nota que más suena al de la segunda, y sus oscuros y claros son esos tonos más oscuros o claros,
    // nunca negro ni blanco.
    // 2026-12-17 ("los colores de cada nota deben ser diferentes, solo las LED deben tener difuminado"): cada nota su
    // propio color (color_nota) y el mármol va en el color de la nota que más suena, sin degradado a otra nota.
    let fondo = colores_actuales(ui); // con música en modo disco, los del álbum
    let tono = |n: usize| color_nota(&fondo, n);
    let croma = sonido.chroma;
    let mut orden: Vec<usize> = (0..12).collect();
    orden.sort_by(|a, b| croma[*b].total_cmp(&croma[*a]));
    let suena = nivel > 0.01 && croma[orden[0]] > 0.1;
    let objetivo_a = if suena { tono(orden[0]) } else { tono(0) };
    let objetivo_b = objetivo_a;
    let (a, b) = {
        let Ok(mut m) = marmol().lock() else { return };
        // Cambio suave de una nota a otra (~0.3 s), no de golpe.
        let (pa, pb) = m.tonos.unwrap_or((objetivo_a, objetivo_b));
        let nuevos = (pa.mix(objetivo_a, 0.25), pb.mix(objetivo_b, 0.25));
        m.tonos = Some(nuevos);
        nuevos
    };
    let paleta = [
        a.mix(negro, 0.55),          // oscuro: el tono, no negro
        a,
        a.mix(b, 0.5).mix(blanco, 0.2),
        b.mix(blanco, 0.45),         // brillo: el tono claro, no blanco (b = a: un solo color, el de la nota)
    ];
    avisar_ondas(&paleta);
    let ahora = Instant::now();
    let impulso = if modo_disco(ui) { perfil_musical(ui).movimiento } else { 1.0 };
    let imagen = {
        let Ok(mut m) = marmol().lock() else { return };
        let dt = ahora.duration_since(m.antes).as_secs_f32().min(0.1);
        m.antes = ahora;
        // El flujo corre despacio en silencio y más rápido con la música (sin saltos: se acumula).
        m.fase += dt * (0.05 + 0.30 * nivel + 0.25 * golpe) * impulso * crate::modules::motion::speed();
        let pedido = Pedido { paleta, fase: m.fase, torcer: 1.0 + 0.6 * nivel, golpe, visto: ahora };
        m.pedido = Some(pedido);
        match m.hecha.clone() {
            Some((numero, imagen)) => {
                if numero != m.subida {
                    m.subida = numero;
                    crate::render::paint::forget_image(CLAVE_MARMOL);
                }
                Some(imagen)
            }
            None => None,
        }
    };
    if let Some(imagen) = imagen {
        ui.p.image_fit(CLAVE_MARMOL, &imagen, r);
    }
    // Las ondas: en cada golpe, un anillo claro que se abre desde un punto que va cambiando.
    if let Ok(mut vivas) = ondas().lock() {
        let reciente = vivas.last().is_some_and(|o| ahora.duration_since(o.0).as_secs_f32() < 0.25);
        if nivel > 0.01 && golpe > 0.9 && !reciente {
            let t = tiempo();
            let cx = r.x + r.w * (0.5 + 0.35 * (t * 0.37).sin());
            let cy = r.y + r.h * (0.5 + 0.30 * (t * 0.29).cos());
            vivas.push((ahora, cx, cy));
        }
        vivas.retain(|o| ahora.duration_since(o.0).as_secs_f32() < VIDA_ONDA);
        let lado = r.w.max(r.h);
        for &(nacio, cx, cy) in vivas.iter() {
            let edad = ahora.duration_since(nacio).as_secs_f32() / VIDA_ONDA;
            let radio = lado * (0.05 + 0.55 * edad.sqrt());
            let grueso = 14.0 * (1.0 - edad) + 2.0;
            let alfa = 0.6 * (1.0 - edad).powf(1.5);
            ui.p.outline(
                Rect::new(cx - radio, cy - radio, radio * 2.0, radio * 2.0),
                radio,
                grueso,
                paleta[3].with_alpha(alfa),
            );
        }
    }
}

fn tiempo() -> f32 {
    static INICIO: OnceLock<Instant> = OnceLock::new();
    INICIO.get_or_init(Instant::now).elapsed().as_secs_f32()
}

// ---------------------------------------------------------------- piezas comunes

fn encabezado(ui: &mut Ui, r: Rect, icono: char, titulo: &str, derecha: &str) -> f32 {
    let t = *ui.t;
    let pal = *ui.pal;
    if ui.p.acabado != Acabado::Suave {
        return acabado::titulo(ui, r, titulo, derecha);
    }
    let h = t.font.normal * 1.7;
    ui.p.icon(icono, r.x + 10.0, r.y + h / 2.0, 18.0, 1.0, pal.primary);
    ui.p.text(
        titulo,
        Rect::new(r.x + 26.0, r.y, r.w * 0.65, h),
        TextStyle::new(t.font.normal).weight(650.0),
        pal.on_surface,
    );
    if !derecha.is_empty() {
        let estilo = TextStyle::new(t.font.smaller).weight(500.0);
        let (w, _) = ui.p.measure(derecha, estilo);
        ui.p.text(
            derecha,
            Rect::new(r.right() - w - 2.0, r.y, w + 2.0, h),
            estilo,
            pal.on_surface_variant,
        );
    }
    r.y + h + t.spacing.small
}

fn texto_derecha(ui: &mut Ui, texto: &str, derecha: f32, y: f32, h: f32, estilo: TextStyle, c: Color) {
    let (w, _) = ui.p.measure(texto, estilo);
    ui.p.text(texto, Rect::new(derecha - w - 1.0, y, w + 2.0, h), estilo, c);
}

/// Campo para escribir (como las notas): un clic empieza a escribir; Enter lo manda.
fn campo(ui: &mut Ui, widget: &Widget, r: Rect, index: usize, view: DeskView, vacio: &str) {
    let t = *ui.t;
    let pal = *ui.pal;
    let escribiendo = view.note == Some(index);
    let fondo = if escribiendo {
        pal.primary.with_alpha(0.16)
    } else {
        pal.on_surface.with_alpha(0.07)
    };
    if ui.p.acabado == Acabado::Suave {
        ui.p.rect(r, r.h / 2.0, fondo);
    } else {
        ui.p.rect(Rect::new(r.x, r.bottom() - 4.0, r.w, 1.5), 0.0, if escribiendo { pal.primary } else { pal.on_surface });
    }
    if escribiendo && ui.p.acabado == Acabado::Suave {
        ui.p.outline(r, r.h / 2.0, 1.0, pal.primary.with_alpha(0.6));
    }
    ui.p.icon(icons::ADD, r.x + r.h / 2.0 + 2.0, r.y + r.h / 2.0, 18.0, 1.0, pal.primary);
    let mut texto = widget.text.replace('\n', " ");
    let vacio_ahora = texto.is_empty();
    if escribiendo && view.caret {
        texto.push('▏');
    }
    let (mostrar, color) = if vacio_ahora && !escribiendo {
        (vacio.to_string(), pal.on_surface_variant)
    } else {
        (texto, pal.on_surface)
    };
    let x = r.x + r.h + 4.0;
    ui.p.text(
        &mostrar,
        Rect::new(x, r.y, (r.right() - x - 10.0).max(1.0), r.h),
        TextStyle::new(t.font.smaller),
        color,
    );
    if escribiendo && !vacio_ahora {
        texto_derecha(
            ui,
            "Enter ↵",
            r.right() - 10.0,
            r.y,
            r.h,
            TextStyle::new(t.font.small),
            pal.on_surface_variant,
        );
    }
    if !view.editing {
        ui.click(r, Action::Desk(Desk::WriteNote(index)));
    }
}

/// Una gráfica de línea con relleno suave; `serie` en 0–100.
fn grafica(ui: &mut Ui, r: Rect, serie: &[f32], color: Color) {
    if serie.len() < 2 || r.w < 4.0 || r.h < 4.0 {
        return;
    }
    let pal = *ui.pal;
    if ui.p.acabado == Acabado::Suave {
        ui.p.rect(r, 6.0, pal.on_surface.with_alpha(0.05));
    } else {
        ui.p.rect(Rect::new(r.x, r.bottom(), r.w, 1.0), 0.0, pal.on_surface.with_alpha(0.45));
    }
    let relleno = if ui.p.acabado == Acabado::Lineas { 0.0 } else { 0.16 };
    let paso = r.w / (serie.len() - 1) as f32;
    let sube = entrada(150.0 + r.x * 0.2); // al aparecer, la gráfica sube desde abajo
    let punto =
        move |i: usize, v: f32| (r.x + paso * i as f32, r.bottom() - r.h * (v / 100.0).clamp(0.0, 1.0) * sube);
    for (i, v) in serie.iter().enumerate().skip(1) {
        let (x, y) = punto(i, *v);
        let ancho = paso.max(1.0);
        ui.p.rect(Rect::new(x - ancho, y, ancho + 0.5, (r.bottom() - y).max(0.0)), 0.0, color.with_alpha(relleno));
    }
    let puntos: Vec<(f32, f32)> = serie.iter().enumerate().map(|(i, v)| punto(i, *v)).collect();
    ui.p.polyline(&puntos, match ui.p.acabado { Acabado::Tinta => 3.0, Acabado::Lineas => 1.5, _ => 2.0 }, color);
    if let Some(&(x, y)) = puntos.last() {
        ui.p.circle(x, y, 3.0, color);
    }
}

fn barra(ui: &mut Ui, r: Rect, valor: f32, color: Color) {
    let pal = *ui.pal;
    let valor = suave(&format!("barra{:.0}_{:.0}", r.x, r.y), valor.clamp(0.0, 1.0)) * entrada(300.0 + r.y * 0.3);
    if ui.p.acabado != Acabado::Suave {
        return acabado::medida(ui, r, valor, color);
    }
    ui.p.rect(r, r.h / 2.0, pal.on_surface.with_alpha(0.10));
    let w = (r.w * valor).max(r.h);
    ui.p.rect(Rect::new(r.x, r.y, w, r.h), r.h / 2.0, color);
}

fn sin_datos(ui: &mut Ui, r: Rect, texto: &str) {
    let t = *ui.t;
    let pal = *ui.pal;
    ui.p.text(
        texto,
        r,
        TextStyle::new(t.font.smaller).center().wrap(),
        pal.on_surface_variant,
    );
}

fn num(v: &Value) -> f32 {
    v.as_f64().unwrap_or(0.0) as f32
}

// ---------------------------------------------------------------- hábitos

fn habitos(ui: &mut Ui, widget: &Widget, r: Rect, index: usize, view: DeskView) {
    let t = *ui.t;
    let pal = *ui.pal;
    let d = datos("luna_habitos.json");
    let lista = d["habitos"].as_array().cloned().unwrap_or_default();
    let hechos = lista.iter().filter(|h| h["hoy"].as_bool().unwrap_or(false)).count();
    let y = encabezado(
        ui,
        r,
        icons::CHECK,
        "Hábitos",
        &format!("{hechos}/{} hoy", lista.len()),
    );
    let campo_h = t.font.normal * 2.2;
    let campo_r = Rect::new(r.x, r.bottom() - campo_h, r.w, campo_h);
    campo(ui, widget, campo_r, index, view, "Agregar hábito…");
    let abajo = campo_r.y - t.spacing.small;
    if lista.is_empty() {
        sin_datos(ui, Rect::new(r.x, y, r.w, abajo - y), "Aún no tienes hábitos. Escribe uno abajo.");
        return;
    }
    // El mes (2026-12-16, usuario: "una gráfica por mes, no por semana"): cuántos hábitos hiciste cada día del mes;
    // los días que faltan (-1) quedan vacíos. Debajo, los números 1, 5, 10… y el de hoy.
    let total = lista.len().max(1) as f32;
    let graf_h = ((abajo - y) * 0.30).clamp(50.0, 120.0);
    let letra_h = t.font.small * 1.4;
    let barras = Rect::new(r.x, y, r.w, graf_h - letra_h);
    let mes: Vec<f32> = d["mes"].as_array().map(|a| a.iter().map(num).collect()).unwrap_or_default();
    let hoy_dia = d["hoy_dia"].as_u64().unwrap_or(0) as usize;
    let n = mes.len().max(1);
    let col = barras.w / n as f32;
    let ancho = (col * 0.62).max(3.0);
    for (i, v) in mes.iter().enumerate() {
        let dia = i + 1;
        let hoy = dia == hoy_dia;
        let x = barras.x + col * i as f32 + (col - ancho) / 2.0;
        ui.p.rect(Rect::new(x, barras.y, ancho, barras.h), ancho / 2.0, pal.on_surface.with_alpha(0.05));
        if *v >= 0.0 {
            let crece = entrada(i as f32 * 22.0); // cascada de izquierda a derecha
            let alto = barras.h * suave(&format!("mes{i}"), v / total) * crece;
            if alto > 0.5 {
                let alto = alto.max(ancho.min(4.0));
                let color = if hoy { pal.primary } else { pal.primary.with_alpha(0.5) };
                ui.p.rect(Rect::new(x, barras.bottom() - alto, ancho, alto), ancho / 2.0, color);
            }
        }
        // Sin encimarse con el de hoy (el 15 y el 16 salían pegados).
        if hoy || ((dia == 1 || dia % 5 == 0) && (hoy_dia == 0 || dia.abs_diff(hoy_dia) > 2)) {
            ui.p.text(
                &dia.to_string(),
                Rect::new(barras.x + col * i as f32 - 8.0, barras.bottom() + 2.0, col + 16.0, letra_h),
                TextStyle::new(t.font.smaller).center().weight(if hoy { 700.0 } else { 400.0 }),
                if hoy { pal.on_surface } else { pal.on_surface_variant },
            );
        }
    }
    // La lista: palomear hoy, y los últimos 7 días en puntitos. Al aparecer, cada fila entra deslizándose.
    let top = y + graf_h + t.spacing.medium;
    let fila = t.font.normal * if ui.p.acabado == Acabado::Suave { 2.1 } else { 1.9 };
    let caben = (((abajo - top) / fila).floor() as usize).max(1);
    for (i, h) in lista.iter().take(caben).enumerate() {
        let desliza = (1.0 - entrada(250.0 + i as f32 * 70.0)) * 28.0;
        let fr = Rect::new(r.x + desliza, top + fila * i as f32, r.w, fila - 3.0);
        let hecho = h["hoy"].as_bool().unwrap_or(false);
        let hover = ui.hovered(fr) && !view.editing;
        acabado::renglon(ui, fr, hecho, hover);
        let dd = fr.h * 0.62;
        let cx = fr.x + 6.0 + dd / 2.0;
        let cy = fr.y + fr.h / 2.0;
        if ui.p.acabado != Acabado::Suave {
            acabado::marca(ui, cx, cy, dd / 2.0, hecho);
        } else if hecho {
            ui.p.circle(cx, cy, dd / 2.0, pal.primary);
            ui.p.icon(icons::CHECK, cx, cy, dd * 0.8, 1.0, pal.on_primary);
        } else {
            ui.p.circle(cx, cy, dd / 2.0, pal.on_surface.with_alpha(0.16));
        }
        let puntos = h["dias"].as_array().cloned().unwrap_or_default();
        let paso = 9.0;
        let ancho_puntos = paso * puntos.len() as f32;
        for (k, p) in puntos.iter().enumerate() {
            let px = fr.right() - 10.0 - ancho_puntos + paso * k as f32 + paso / 2.0;
            let lleno = p.as_i64().unwrap_or(0) > 0;
            ui.p.circle(
                px,
                cy,
                3.0,
                if lleno { pal.primary } else { pal.on_surface.with_alpha(0.15) },
            );
        }
        let racha = h["racha"].as_i64().unwrap_or(0);
        let nombre = h["nombre"].as_str().unwrap_or("");
        let etiqueta = if racha >= 2 { format!("{nombre}  · {racha} días") } else { nombre.to_string() };
        let tx = cx + dd / 2.0 + 8.0;
        ui.p.text(
            &etiqueta,
            Rect::new(tx, fr.y, (fr.right() - tx - ancho_puntos - 16.0).max(1.0), fr.h),
            TextStyle::new(t.font.smaller).weight(if hecho { 600.0 } else { 400.0 }),
            if hecho { pal.on_surface } else { pal.on_surface_variant },
        );
        if !view.editing {
            ui.click(fr, Action::LunaWidget(Accion::Luna(vec!["habito".into(), (i + 1).to_string()])));
        }
    }
}

// ---------------------------------------------------------------- sistema

fn sistema(ui: &mut Ui, widget: &Widget, r: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let d = datos("luna_sistema.json");
    let y = encabezado(ui, r, icons::MEMORY, "Sistema", "");
    if d.is_null() {
        sin_datos(ui, Rect::new(r.x, y, r.w, r.bottom() - y), "Luna está midiendo el equipo…");
        return;
    }
    let serie = |k: &str| -> Vec<f32> {
        d["series"][k].as_array().map(|a| a.iter().map(num).collect()).unwrap_or_default()
    };
    let ultimo = |s: &Vec<f32>| s.last().copied().unwrap_or(0.0);
    let grados = |v: &Value| v.as_f64().map(|g| format!("  {g:.0}°")).unwrap_or_default();
    let mut tarjetas: Vec<(String, Vec<f32>, String, Color)> = Vec::new();
    let cpu = serie("cpu");
    tarjetas.push(("CPU".into(), cpu.clone(), format!("{:.0}%{}", ultimo(&cpu), grados(&d["cpu_temp"])), pal.primary));
    if d["hay_gpu"].as_bool().unwrap_or(false) {
        let gpu = serie("gpu");
        tarjetas.push(("GPU".into(), gpu.clone(), format!("{:.0}%{}", ultimo(&gpu), grados(&d["gpu_temp"])), pal.tertiary));
    }
    let ram = serie("ram");
    tarjetas.push((
        "RAM".into(),
        ram.clone(),
        d["ram_txt"].as_str().unwrap_or("").to_string(),
        pal.secondary,
    ));
    if d["hay_gpu"].as_bool().unwrap_or(false) {
        let vram = serie("vram");
        tarjetas.push((
            "VRAM".into(),
            vram.clone(),
            d["vram_txt"].as_str().unwrap_or("").to_string(),
            pal.tertiary.with_alpha(0.8),
        ));
    }
    tarjetas.retain(|(nombre, ..)| widget.shows(&nombre.to_lowercase()));
    let lista = |k: &str| widget.shows(k).then(|| d[k].as_array().cloned()).flatten().unwrap_or_default();
    let discos = lista("discos");
    let fans = lista("ventiladores");
    let fila = t.font.smaller * 2.3;
    let alto_discos = if discos.is_empty() { 0.0 } else { fila * (discos.len() as f32 + 1.0) };
    let alto_fans = if fans.is_empty() { 0.0 } else { fila * 2.2 };
    let alto_graf = (r.bottom() - y - alto_discos - alto_fans - t.spacing.medium * 2.0).max(80.0);
    // Las gráficas, de dos en dos.
    let cols = 2;
    let filas_g = tarjetas.len().div_ceil(cols).max(1);
    let tw = (r.w - t.spacing.medium) / cols as f32;
    let th = alto_graf / filas_g as f32;
    for (i, (nombre, s, valor, color)) in tarjetas.iter().enumerate() {
        let tx = r.x + (tw + t.spacing.medium) * (i % cols) as f32;
        let ty = y + th * (i / cols) as f32;
        let cab = t.font.smaller * 1.7;
        ui.p.text(
            nombre,
            Rect::new(tx, ty, tw * 0.4, cab),
            TextStyle::new(t.font.smaller).weight(650.0),
            pal.on_surface,
        );
        texto_derecha(ui, valor, tx + tw, ty, cab, TextStyle::new(t.font.smaller), pal.on_surface_variant);
        grafica(ui, Rect::new(tx, ty + cab, tw, th - cab - t.spacing.small), s, *color);
    }
    let mut yy = y + if tarjetas.is_empty() { 0.0 } else { alto_graf + t.spacing.medium };
    if !discos.is_empty() {
        let lee = num(&d["lee_mb"]);
        let escribe = num(&d["escribe_mb"]);
        ui.p.icon(icons::HARD_DRIVE, r.x + 8.0, yy + fila / 2.0, 16.0, 1.0, pal.primary);
        ui.p.text(
            "Discos",
            Rect::new(r.x + 22.0, yy, r.w * 0.4, fila),
            TextStyle::new(t.font.smaller).weight(650.0),
            pal.on_surface,
        );
        texto_derecha(
            ui,
            &format!("↓ {lee:.1} MB/s   ↑ {escribe:.1} MB/s"),
            r.right(),
            yy,
            fila,
            TextStyle::new(t.font.small),
            pal.on_surface_variant,
        );
        yy += fila;
        // 2026-12-18 ("agrega los distintos tipos de discos"): "C: NVMe", "D: HDD"... la columna del nombre mide lo
        // que mide el nombre más largo (antes 34 px fijos: solo cabía "C:" y con el tipo salía "C:...").
        let estilo_nombre = TextStyle::new(t.font.smaller).weight(600.0);
        let ancho_nombre = discos
            .iter()
            .map(|d| ui.p.measure(d["nombre"].as_str().unwrap_or(""), estilo_nombre).0)
            .fold(34.0_f32, f32::max)
            .min(r.w * 0.4);
        for disco in &discos {
            let uso = num(&disco["uso"]);
            let color = if uso >= 0.9 { pal.error } else { pal.secondary };
            ui.p.text(
                disco["nombre"].as_str().unwrap_or(""),
                Rect::new(r.x, yy, ancho_nombre + 2.0, fila),
                estilo_nombre,
                pal.on_surface,
            );
            let texto = disco["texto"].as_str().unwrap_or("");
            let estilo = TextStyle::new(t.font.small);
            let (tw2, _) = ui.p.measure(texto, estilo);
            let x_barra = r.x + ancho_nombre + 8.0;
            barra(ui, Rect::new(x_barra, yy + fila * 0.38, (r.right() - x_barra - 12.0 - tw2).max(10.0), fila * 0.26), uso, color);
            texto_derecha(ui, texto, r.right(), yy, fila, estilo, pal.on_surface_variant);
            yy += fila;
        }
        yy += t.spacing.small;
    }
    if !fans.is_empty() {
        ui.p.text(
            "Ventiladores",
            Rect::new(r.x, yy, r.w, fila),
            TextStyle::new(t.font.smaller).weight(650.0),
            pal.on_surface,
        );
        yy += fila;
        let cw = r.w / fans.len() as f32;
        for (i, f) in fans.iter().enumerate() {
            let cx = r.x + cw * i as f32;
            let chip = Rect::new(cx + 2.0, yy, cw - 4.0, fila * 1.1);
            let _ = acabado::boton(ui, chip, false);
            ui.p.text(
                &format!("{}  {} rpm", f["nombre"].as_str().unwrap_or(""), f["rpm"].as_i64().unwrap_or(0)),
                chip,
                TextStyle::new(t.font.small).center(),
                pal.on_surface,
            );
        }
    }
}

// ---------------------------------------------------------------- chat de agentes

fn color_agente(ui: &Ui, i: usize) -> Color {
    let pal = *ui.pal;
    [pal.primary, pal.tertiary, pal.secondary, pal.error][i % 4]
}

/// Cuántas líneas ocupa `texto` en `ancho` (aproximado: el ancho medido entre el disponible).
fn lineas(ui: &mut Ui, texto: &str, ancho: f32, estilo: TextStyle) -> f32 {
    texto
        .split('\n')
        .map(|parte| {
            let (w, _) = ui.p.measure(if parte.is_empty() { " " } else { parte }, estilo);
            (w / ancho.max(1.0)).ceil().max(1.0)
        })
        .sum()
}

/// Sin las marcas de Markdown que escribe el modelo («**52 °C**»): aquí no se dibujan negritas.
fn sin_marcas(texto: &str) -> String {
    texto.lines().map(|l| {
        let l = l.trim_end().replace("**", "").replace("__", "").replace('`', "");
        let dentro = l.trim_start();
        let sangria = &l[..l.len() - dentro.len()];
        if let Some(titulo) = dentro.strip_prefix('#') {
            titulo.trim_start_matches('#').trim_start().to_string()
        } else if let Some(punto) = dentro.strip_prefix("* ").or_else(|| dentro.strip_prefix("- ")) {
            format!("{sangria}• {}", punto.trim_start())
        } else {
            l
        }
    }).collect::<Vec<_>>().join("\n")
}

/// El principio de `texto` que ocupa `caben` líneas, con «…».
fn que_quepa(ui: &mut Ui, texto: &str, ancho: f32, estilo: TextStyle, caben: f32) -> String {
    let letras: Vec<char> = texto.chars().collect();
    let corta = |n: usize| letras[..n].iter().collect::<String>().trim_end().to_string() + "…";
    let (mut lo, mut hi) = (0, letras.len());
    while lo < hi {
        let m = (lo + hi).div_ceil(2);
        if lineas(ui, &corta(m), ancho, estilo) <= caben { lo = m } else { hi = m - 1 }
    }
    corta(lo)
}

/// 2026-12-30, usuario: "que moon diseñe los widgets dependiendo el wallpaper", "eso lo debe hacer moon". Con un fondo que no
/// ha visto, Moon le pide a Ollama que lo mire y elija letra, reloj y formas, y acomoda sus widgets donde no hay dibujo. Una
/// vez por fondo: lo que la persona cambie después en Construir se queda hasta el próximo.
pub fn adaptar_al_fondo(fondo: &str) {
    static PEDIDO: Mutex<String> = Mutex::new(String::new());
    let Ok(mut pedido) = PEDIDO.lock() else { return };
    if cfg!(test) || fondo.is_empty() || *pedido == fondo {
        return;
    }
    *pedido = fondo.to_string();
    if datos("luna_fondo_adaptado.json")["fondo"] != fondo {
        moon_shell::log::line("diseño: fondo nuevo, Ollama lo está mirando para adaptar los widgets");
        correr(&["adaptar_al_fondo".into(), fondo.to_string()]);
    }
}

/// Al empezar a escribir en el chat, Luna se va cargando: para cuando mandas el mensaje ya está despierta.
pub fn va_a_escribir(kind: &str) {
    if kind == "luna_chat" {
        correr(&["chat_despierta".into()]);
    }
}

fn chat(ui: &mut Ui, widget: &Widget, r: Rect, index: usize, view: DeskView) {
    let t = *ui.t;
    let pal = *ui.pal;
    let d = datos("luna_chat.json");
    let agentes: Vec<String> = d["agentes"]
        .as_array()
        .map(|a| a.iter().filter_map(|x| x["nombre"].as_str().map(str::to_string)).collect())
        .unwrap_or_else(|| vec!["Luna".to_string()]);
    let para = d["para"].as_str().unwrap_or("Luna").to_string();
    let y = encabezado(ui, r, icons::CHAT, "Chat de agentes", "");
    // A quién le hablas: un chip por agente, y Todos si hay más de uno.
    let mut chips: Vec<String> = agentes.clone();
    if agentes.len() > 1 {
        chips.push("Todos".into());
    }
    let chip_h = t.font.smaller * 2.0;
    let mut cx = r.x;
    let mut cy = y;
    let estilo = TextStyle::new(t.font.smaller).weight(550.0);
    for nombre in &chips {
        let (w, _) = ui.p.measure(nombre, estilo);
        let cw = w + 22.0;
        if cx + cw > r.right() {
            cx = r.x;
            cy += chip_h + 4.0;
        }
        let rect = Rect::new(cx, cy, cw, chip_h);
        let color = acabado::boton(ui, rect, *nombre == para);
        ui.p.text(nombre, rect, estilo.center(), color);
        if !view.editing {
            ui.click(rect, Action::LunaWidget(Accion::Luna(vec!["chat_para".into(), nombre.clone()])));
        }
        cx += cw + 6.0;
    }
    let arriba = cy + chip_h + t.spacing.medium;
    let campo_h = t.font.normal * 2.2;
    let campo_r = Rect::new(r.x, r.bottom() - campo_h, r.w, campo_h);
    let vacio = if para == "Todos" { "Escribe a todos…".to_string() } else { format!("Escribe a {para}…") };
    campo(ui, widget, campo_r, index, view, &vacio);
    let mut abajo = campo_r.y - t.spacing.small;
    if let Some(quien) = d["escribiendo"].as_str().filter(|s| !s.is_empty()) {
        let puntos = ".".repeat(1 + (ui.now.elapsed().as_millis() / 400 % 3) as usize);
        let h = t.font.small * 1.6;
        ui.p.text(
            &format!("{quien} está escribiendo{puntos}"),
            Rect::new(r.x + 4.0, abajo - h, r.w, h),
            TextStyle::new(t.font.small),
            pal.on_surface_variant,
        );
        abajo -= h + 2.0;
    }
    let mensajes = d["mensajes"].as_array().cloned().unwrap_or_default();
    if mensajes.is_empty() {
        sin_datos(
            ui,
            Rect::new(r.x, arriba, r.w, abajo - arriba),
            "Aquí platican Luna y tus agentes. Elige a quién le hablas y escribe abajo.",
        );
        return;
    }
    // De abajo hacia arriba: los últimos que quepan.
    let texto_estilo = TextStyle::new(t.font.smaller).wrap();
    let nombre_estilo = TextStyle::new(t.font.small).weight(700.0);
    let nombre_h = t.font.small * 1.5;
    let linea_h = t.font.smaller * 1.45;
    let ancho_burbuja = r.w * 0.82;
    let mut yb = abajo;
    for m in mensajes.iter().rev() {
        let de = m["de"].as_str().unwrap_or("");
        let texto = &sin_marcas(m["texto"].as_str().unwrap_or(""));
        let mio = de == "Tú";
        let extra = 14.0 + if mio { 0.0 } else { nombre_h };
        let mut n = lineas(ui, texto, ancho_burbuja - 20.0, texto_estilo);
        let mut recortado = String::new();
        if yb - (n * linea_h + extra) < arriba {
            // Lo último que se dijo siempre se ve: si no cabe, su principio (2026-12-30: el chat quedaba vacío).
            let caben = ((yb - arriba - extra) / linea_h).floor();
            if yb < abajo || caben < 1.0 {
                break;
            }
            recortado = que_quepa(ui, texto, ancho_burbuja - 20.0, texto_estilo, caben);
            n = lineas(ui, &recortado, ancho_burbuja - 20.0, texto_estilo);
        }
        let texto = if recortado.is_empty() { texto } else { &recortado };
        let alto = n * linea_h + extra;
        yb -= alto;
        let (w_txt, _) = ui.p.measure(texto.lines().max_by_key(|l| l.len()).unwrap_or(""), texto_estilo);
        let autor = (!mio).then(|| {
            let hora = m["hora"].as_str().unwrap_or("");
            format!("{de}  {hora}")
        });
        let ancho_autor = autor.as_deref().map_or(0.0, |s| ui.p.measure(s, nombre_estilo).0);
        let w = (w_txt.max(ancho_autor) + 22.0).max(60.0).min(ancho_burbuja);
        let x = if mio { r.right() - w } else { r.x };
        let burbuja = Rect::new(x, yb, w, alto - 6.0);
        let idx = agentes.iter().position(|a| a == de).unwrap_or(0);
        let color = color_agente(ui, idx);
        ui.p.rect(
            burbuja,
            12.0,
            if mio { pal.primary.mix(pal.surface, 0.62).with_alpha(0.80) } else { pal.surface.with_alpha(0.62) },
        );
        let mut ty = burbuja.y + 6.0;
        if let Some(autor) = &autor {
            ui.p.text(
                autor,
                Rect::new(burbuja.x + 10.0, ty, burbuja.w - 20.0, nombre_h),
                nombre_estilo,
                color,
            );
            ty += nombre_h;
        }
        ui.p.text(
            texto,
            Rect::new(burbuja.x + 10.0, ty, burbuja.w - 20.0, burbuja.bottom() - ty),
            texto_estilo,
            pal.on_surface,
        );
        yb -= 2.0;
    }
}

// ---------------------------------------------------------------- menú de apps por categoría

fn apps(ui: &mut Ui, r: Rect, index: usize, view: DeskView) {
    let t = *ui.t;
    let pal = *ui.pal;
    let d = datos("luna_apps.json");
    let y = encabezado(ui, r, icons::APPS, "Aplicaciones", "");
    let cats = d["categorias"].as_array().cloned().unwrap_or_default();
    if cats.is_empty() {
        sin_datos(ui, Rect::new(r.x, y, r.w, r.bottom() - y), "Luna está ordenando tus aplicaciones…");
        return;
    }
    let (tab, pagina) = ui_estado()
        .lock()
        .ok()
        .and_then(|e| e.get(&index).copied())
        .unwrap_or((0, 0));
    let tab = tab.min(cats.len() - 1);
    // Pestañas.
    let chip_h = t.font.smaller * 2.0;
    let estilo = TextStyle::new(t.font.smaller).weight(550.0);
    let (mut cx, mut cy) = (r.x, y);
    for (i, c) in cats.iter().enumerate() {
        let nombre = c["nombre"].as_str().unwrap_or("");
        let etiqueta = format!("{nombre} {}", c["apps"].as_array().map_or(0, Vec::len));
        let (w, _) = ui.p.measure(&etiqueta, estilo);
        let cw = w + 22.0;
        if cx + cw > r.right() {
            cx = r.x;
            cy += chip_h + 4.0;
        }
        let rect = Rect::new(cx, cy, cw, chip_h);
        let color = acabado::boton(ui, rect, i == tab);
        ui.p.text(&etiqueta, rect, estilo.center(), color);
        if !view.editing {
            ui.click(rect, Action::LunaWidget(Accion::Pestana(index, i)));
        }
        cx += cw + 6.0;
    }
    let arriba = cy + chip_h + t.spacing.medium;
    let lista = cats[tab]["apps"].as_array().cloned().unwrap_or_default();
    // La cuadrícula, por páginas.
    let celda = (84.0_f32, 86.0_f32);
    let pie = chip_h + 4.0;
    let cols = ((r.w / celda.0).floor() as usize).max(1);
    let filas = (((r.bottom() - arriba - pie) / celda.1).floor() as usize).max(1);
    let por_pagina = cols * filas;
    let paginas = lista.len().div_ceil(por_pagina).max(1);
    let pagina = (pagina.max(0) as usize).min(paginas - 1);
    let sobra = (r.w - celda.0 * cols as f32) / 2.0;
    for (k, app) in lista.iter().skip(pagina * por_pagina).take(por_pagina).enumerate() {
        let id = app["id"].as_str().unwrap_or("");
        let nombre = app["nombre"].as_str().unwrap_or("");
        let celda_r = Rect::new(
            r.x + sobra + celda.0 * (k % cols) as f32,
            arriba + celda.1 * (k / cols) as f32,
            celda.0,
            celda.1,
        );
        if ui.hovered(celda_r) && !view.editing {
            ui.p.rect(celda_r.inset(2.0), 12.0, pal.on_surface.with_alpha(0.08));
        }
        let lado = 40.0;
        let img = Rect::new(celda_r.x + (celda_r.w - lado) / 2.0, celda_r.y + 8.0, lado, lado);
        match ui.state.icons.get(id) {
            Some(imagen) => ui.p.image_fit(state::image_key(id), &imagen, img),
            None => {
                ui.p.rect(img, 10.0, pal.primary.with_alpha(0.25));
                let inicial: String = nombre.chars().take(1).collect();
                ui.p.text(
                    &inicial,
                    img,
                    TextStyle::new(t.font.normal).weight(700.0).center(),
                    pal.on_surface,
                );
            }
        }
        ui.p.text(
            nombre,
            Rect::new(celda_r.x + 3.0, img.bottom() + 4.0, celda_r.w - 6.0, celda_r.bottom() - img.bottom() - 4.0),
            TextStyle::new(t.font.small).center().wrap(),
            pal.on_surface,
        );
        if !view.editing && !id.is_empty() {
            ui.click(celda_r, Action::LunaWidget(Accion::Abrir(id.to_string())));
        }
    }
    if paginas > 1 {
        let py = r.bottom() - chip_h;
        let texto = format!("{} / {paginas}", pagina + 1);
        ui.p.text(
            &texto,
            Rect::new(r.x, py, r.w, chip_h),
            TextStyle::new(t.font.small).center(),
            pal.on_surface_variant,
        );
        let izq = Rect::new(r.x + r.w / 2.0 - 70.0, py, chip_h, chip_h);
        let der = Rect::new(r.x + r.w / 2.0 + 70.0 - chip_h, py, chip_h, chip_h);
        for (rect, glifo, delta, activo) in [
            (izq, icons::CHEVRON_LEFT, -1, pagina > 0),
            (der, icons::CHEVRON_RIGHT, 1, pagina + 1 < paginas),
        ] {
            let c = if activo { pal.on_surface } else { pal.on_surface.with_alpha(0.25) };
            ui.p.rect(rect, chip_h / 2.0, pal.on_surface.with_alpha(if activo { 0.08 } else { 0.03 }));
            ui.p.icon(glifo, rect.x + rect.w / 2.0, rect.y + rect.h / 2.0, 18.0, 1.0, c);
            if activo && !view.editing {
                ui.click(rect, Action::LunaWidget(Accion::Pagina(index, delta)));
            }
        }
    }
}

// ---------------------------------------------------------------- escritorio Música (2026-12-17, segunda vuelta)
// Usuario: "la barra de música no se debe poder mover y en un espacio abajo de la línea de tiempo ponle el control
// del volumen; en la parte derecha pon un widget que se esconda donde esté el control de brillo y los iconos del
// sistema; revisa la letra de las canciones: dependiendo el género será el estilo de la letra" [carteles de
// tipografía: palabras gigantes en las esquinas, renglones en escalera, una palabra repetida, letras sueltas
// giradas, texto en círculo, renglones en diagonal, un renglón y su reflejo de cabeza].

/// Marca para widgets_luna.soporta (reloj de vidrio, volumen en la barra, panel lateral, letra por género).
pub const MUSICA2: &str = "musica_genero_luna_v43";

/// Alto de la franja del volumen debajo de la línea de tiempo del reproductor.
/// (línea de tiempo arriba, volumen abajo).
pub const ALTO_VOLUMEN: f32 = 80.0;

/// ¿El reproductor lleva el volumen abajo? El de vidrio (el del escritorio Música); la píldora del Juego no.
#[must_use]
pub fn con_volumen(widget: &Widget) -> bool {
    std::hint::black_box(MUSICA2);
    widget.kind == "music" && matches!(widget.style.as_str(), "" | "crystal" | "luna_disco")
}

/// Widgets que no se arrastran: el reproductor del escritorio Música, el mármol que cubre la pantalla, el panel
/// lateral y la letra por género (ocupan su lugar del diseño).
#[must_use]
pub fn fijo(widget: &Widget) -> bool {
    con_volumen(widget)
        || (widget.kind == "visualizer" && widget.style == "liquido")
        || (widget.kind == "luna_control" && matches!(widget.style.as_str(), "luna_lateral" | "luna_cajon"))
        || (widget.kind == "lyrics" && widget.style == "luna_genero")
}

/// Lo que ni construyendo se mueve: lo que cubre toda la pantalla o sale solo de la orilla.
#[must_use]
pub fn clavado(widget: &Widget) -> bool {
    (widget.kind == "visualizer" && widget.style == "liquido")
        || (widget.kind == "luna_control" && matches!(widget.style.as_str(), "luna_lateral" | "luna_cajon"))
}

/// Barra que se está arrastrando en el escritorio: (escritorio, barra). El escritorio de Moon no tenía barras
/// que se arrastren (solo sus paneles); el parche de desk.rs las maneja con esto y `App::slide`.
pub fn deslizando() -> &'static Mutex<Option<(usize, crate::screen::Drag)>> {
    static D: OnceLock<Mutex<Option<(usize, crate::screen::Drag)>>> = OnceLock::new();
    D.get_or_init(|| Mutex::new(None))
}

fn min_seg(s: f32) -> String {
    let s = s.max(0.0) as u32;
    format!("{}:{:02}", s / 60, s % 60)
}

/// Una barra horizontal que se arrastra: el riel, lo lleno (con los colores del fondo) y la bolita.
fn barra_arrastrable(ui: &mut Ui, barra: Rect, valor: f32, slider: crate::ui::Slider) {
    let pal = *ui.pal;
    let cy = barra.y + barra.h / 2.0;
    let sobre = ui.hovered(Rect::new(barra.x, cy - 12.0, barra.w, 24.0));
    let alto = if sobre { 8.0 } else { 6.0 };
    let riel = Rect::new(barra.x, cy - alto / 2.0, barra.w, alto);
    ui.p.rect(riel, alto / 2.0, pal.on_surface.with_alpha(0.16));
    let valor = valor.clamp(0.0, 1.0);
    if valor > 0.0 {
        ui.p.rect_gradient(Rect::new(riel.x, riel.y, (riel.w * valor).max(alto), alto), alto / 2.0, pal.primary,
                           pal.secondary);
    }
    ui.p.circle(riel.x + riel.w * valor, cy, if sobre { 8.0 } else { 6.0 }, pal.on_surface);
    // La zona para agarrarla es más alta que la raya (más fácil de atinar).
    ui.hslider(Rect::new(barra.x, cy - 12.0, barra.w, 24.0), slider);
}

/// Debajo del reproductor (2026-12-17: "no me deja interactuar con la línea del tiempo y el de volumen"): la línea
/// de tiempo que se arrastra para adelantar o regresar, con los tiempos, y debajo el volumen que se arrastra (el
/// icono = silencio, la rueda del mouse también lo mueve). La línea de tiempo de Moon se oculta (parts).
pub fn volumen(ui: &mut Ui, r: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let fila = r.h / 2.0;
    let estilo = TextStyle::new(t.font.small).weight(600.0);
    let ancho_t = t.font.small * 3.4;
    // Fila 1: la línea de tiempo.
    if let Some(track) = ui.state.media.clone()
        && let Some(timeline) = track.timeline
    {
        let total = timeline.duration.as_secs_f32();
        let ahora = timeline.position_at(Instant::now()).as_secs_f32().min(total);
        let y = r.y;
        ui.p.text(&min_seg(ahora), Rect::new(r.x, y, ancho_t, fila), estilo, pal.on_surface_variant);
        let resta = format!("-{}", min_seg(total - ahora));
        let (w, _) = ui.p.measure(&resta, estilo);
        ui.p.text(&resta, Rect::new(r.right() - w, y, w, fila), estilo, pal.on_surface_variant);
        let barra = Rect::new(r.x + ancho_t + 6.0, y, r.w - ancho_t * 2.0 - 12.0, fila);
        let valor = if total > 0.0 { ahora / total } else { 0.0 };
        if track.can_seek {
            barra_arrastrable(ui, barra, valor, crate::ui::Slider::MediaSeek);
        } else {
            let cy = barra.y + barra.h / 2.0;
            ui.p.rect(Rect::new(barra.x, cy - 3.0, barra.w, 6.0), 3.0, pal.on_surface.with_alpha(0.16));
            ui.p.rect(Rect::new(barra.x, cy - 3.0, (barra.w * valor).max(6.0), 6.0), 3.0, pal.primary);
        }
    }
    // Fila 2: el volumen (2026-12-17: "que el control de volumen sea un botón, no me des el slider hasta que
    // apriete el botón"): cerrado, un botón redondo de vidrio con la bocina; al apretarlo sale la cápsula de vidrio
    // con la bocina (clic = silencio) y la barra; se cierra al sacar el mouse.
    let Some(v) = ui.state.volume else { return };
    let y = r.y + fila;
    let cy = y + fila / 2.0;
    let valor = if v.muted { 0.0 } else { f32::from(v.percent) / 100.0 };
    let icono = if v.muted || v.percent == 0 { icons::VOLUME_OFF } else { icons::VOLUME_UP };
    let lado = (fila - 4.0).clamp(24.0, 34.0);
    let capsula = Rect::new(r.x, cy - lado / 2.0, (r.w * 0.55).clamp(lado * 4.0, 300.0), lado);
    let orden = std::sync::atomic::Ordering::Relaxed;
    if VOLUMEN_ABIERTO.load(orden) && !ui.hovered(capsula) {
        VOLUMEN_ABIERTO.store(false, orden);
    }
    boton_fila(ui, Rect::new(r.right() - lado, capsula.y, lado, lado), r);
    let p = suave("volumen", if VOLUMEN_ABIERTO.load(orden) { 1.0 } else { 0.0 });
    let ancho = lado + (capsula.w - lado) * p;
    let caja = Rect::new(capsula.x, capsula.y, ancho, lado);
    ui.p.rect(caja, lado / 2.0, pal.surface.with_alpha(0.35));
    ui.p.rect(caja, lado / 2.0, pal.on_surface.with_alpha(0.08));
    let boton = Rect::new(capsula.x, capsula.y, lado, lado);
    let sobre = ui.hovered(boton);
    ui.p.icon(icono, boton.center().0, cy, lado * if sobre { 0.62 } else { 0.55 }, 1.0, pal.on_surface);
    if p < 0.5 {
        ui.click(boton, Action::LunaWidget(Accion::Volumen));
        return;
    }
    ui.click(boton, Action::ToggleMute);
    let opacidad = ui.p.opacity;
    ui.p.opacity = opacidad * ((p - 0.5) * 2.0);
    let barra = Rect::new(boton.right() + 4.0, y, caja.right() - boton.right() - lado * 0.6, fila);
    let maximo = ui.config.services.max_volume.max(0.01);
    if barra.w > 10.0 {
        barra_arrastrable(ui, barra, valor / maximo, crate::ui::Slider::Volume);
        ui.scroll(caja, Action::VolumeStep(0));
    }
    ui.p.opacity = opacidad;
}

/// Los iconos del sistema (apps de la bandeja) en rejilla dentro de `col`, de arriba abajo y pegados a la derecha;
/// se achican hasta 24 px para que quepan todos. Clic derecho = su menú (abrir, cerrar...).
fn rejilla_bandeja(ui: &mut Ui, col: Rect) {
    let pal = *ui.pal;
    let apps = ui.state.tray.clone();
    let hueco = 6.0;
    let n = apps.len().max(1);
    let mut lado: f32 = 40.0;
    while lado > 24.0 {
        let filas = ((col.h + hueco) / (lado + hueco)).floor().max(1.0) as usize;
        let columnas = ((col.w + hueco) / (lado + hueco)).floor().max(1.0) as usize;
        if filas * columnas >= n {
            break;
        }
        lado -= 2.0;
    }
    let paso = lado + hueco;
    let filas = ((col.h + hueco) / paso).floor().max(1.0) as usize;
    let columnas = ((col.w + hueco) / paso).floor().max(1.0) as usize;
    let usadas = n.div_ceil(filas).min(columnas);
    let x_der = col.right() - usadas as f32 * paso + hueco;
    for (i, app) in apps.iter().take(filas * columnas).enumerate() {
        let (cx_i, fy) = (i / filas, i % filas);
        let tile = Rect::new(x_der + cx_i as f32 * paso, col.y + fy as f32 * paso, lado, lado);
        let over = ui.hovered(tile);
        ui.p.rect(tile, lado * 0.3, pal.on_surface.with_alpha(if over { 0.14 } else { 0.06 }));
        ui.click(tile, Action::OpenTrayApp(app.path.clone()));
        let side = lado * if over { 0.64 } else { 0.58 };
        let (cx, cy) = tile.center();
        let icon_rect = Rect::new(cx - side / 2.0, cy - side / 2.0, side, side);
        // 2026-12-18 ("hay iconos que no tienen imagen"): primero la foto que Windows guarda del icono de la bandeja;
        // el del .exe solo si falta. Ollama, MSI Center y WhatsApp no traen icono en el .exe y salía el genérico.
        if let Some(icon) = &app.icon {
            ui.p.image_fit(app.key, icon, icon_rect);
        } else if let Some(icon) = ui.state.icons.get(&app.path) {
            ui.p.image_fit(state::image_key(&app.path), &icon, icon_rect);
        } else {
            ui.p.icon(icons::APPS, cx, cy, side, 0.0, pal.on_surface_variant);
        }
    }
}

/// ¿Este escritorio lleva los controles escondidos en la orilla de arriba?
#[must_use]
pub fn controles_en_cajon(config: &moon_config::Config) -> bool {
    config.desktop.widgets.iter().any(|w| w.kind == "luna_control" && w.style == "luna_cajon")
}

pub fn cajon_controles_size(ui: &crate::ui::Ctx) -> (f32, f32) {
    if controles_en_cajon(ui.config) { (540.0, 110.0) } else { (0.0, 0.0) }
}

/// El cajón de la orilla de arriba: el brillo en un renglón y los iconos del sistema abajo.
pub fn cajon_controles_draw(ui: &mut Ui, r: Rect) {
    // Con fondo propio: en Música sale encima del buscador y sin él se enciman.
    let fondo = ui.pal.surface.with_alpha(0.96);
    ui.p.rect(r, ui.t.rounding.large, fondo);
    let cajon = Rect::new(r.x + 12.0, r.y + 6.0, r.w - 24.0, 98.0);
    let y_brillo = cajon.y;
    sombra_icono(ui, icons::BRIGHTNESS_HIGH, cajon.x + 10.0, y_brillo + 15.0, 18.0, Color::rgba(1.0, 1.0, 1.0, 0.9));
    if let Some((monitor, valor)) = ui.state.brightness.iter().next().map(|(m, v)| (*m, *v)) {
        boton(ui, Rect::new(cajon.x + 25.0, y_brillo, 30.0, 30.0), MENOS, Action::BrightnessStep(monitor, -1));
        barra_arrastrable(ui, Rect::new(cajon.x + 62.0, y_brillo, cajon.w - 101.0, 30.0), valor,
                          crate::ui::Slider::Brightness(monitor));
        boton(ui, Rect::new(cajon.right() - 30.0, y_brillo, 30.0, 30.0), icons::ADD, Action::BrightnessStep(monitor, 1));
    }
    rejilla_bandeja(ui, Rect::new(cajon.x, y_brillo + 40.0, cajon.w, 58.0));
}

fn lateral_abierto() -> &'static Mutex<bool> {
    static A: OnceLock<Mutex<bool>> = OnceLock::new();
    A.get_or_init(|| Mutex::new(false))
}

/// El panel que se esconde a la derecha (estilo "luna_lateral" del widget luna_control): cerrado no se ve nada
/// (2026-12-17: "quita esto" = la rayita de la orilla); al pasar el mouse por la orilla derecha sale deslizándose
/// con el brillo y los iconos del sistema, y se esconde cuando el mouse se va del panel. Del ancho justo de lo que
/// lleva, pegado a la orilla ("está muy separado este widget": el brillo quedaba lejos de los iconos).
fn lateral(ui: &mut Ui, r: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let pad = t.padding.large;
    // Cuántas columnas de iconos hacen falta (40 px y 6 de hueco, como la rejilla).
    let n = ui.state.tray.len().max(1);
    let alto_util = r.h - pad * 2.0;
    let filas = ((alto_util + 6.0) / 46.0).floor().max(1.0) as usize;
    let columnas = n.div_ceil(filas).max(1) as f32;
    let ancho = (pad * 2.0 + 52.0 + 12.0 + columnas * 46.0 - 6.0).min(r.w);
    let panel_r = Rect::new(r.right() - ancho, r.y, ancho, r.h);
    let orilla = Rect::new(r.right() - 24.0, r.y, 24.0, r.h);
    let abierto = {
        let Ok(mut a) = lateral_abierto().lock() else { return };
        if ui.hovered(orilla) {
            *a = true;
        } else if !ui.hovered(panel_r) {
            *a = false;
        }
        *a
    };
    let p = suave_en("lateral", if abierto { 1.0 } else { 0.0 }, 140.0);
    if p <= 0.01 {
        return;
    }
    let dentro = Rect::new(panel_r.x + (1.0 - p) * ancho, r.y, ancho, r.h);
    let opacidad = ui.p.opacity;
    ui.p.opacity = opacidad * p;
    fondo_de_panel(ui, dentro);
    let caja = dentro.inset(pad);
    let bri = Rect::new(caja.x, caja.y, 52.0, caja.h);
    let brillo = ui.state.brightness.iter().next().map(|(m, v)| (*m, *v));
    if let Some((monitor, valor)) = brillo {
        let icono = if valor < 0.34 { icons::BRIGHTNESS_LOW } else { icons::BRIGHTNESS_HIGH };
        columna(ui, bri, valor, pal.tertiary, icono, Action::BrightnessStep(monitor, 0),
                Action::BrightnessStep(monitor, 1), Action::BrightnessStep(monitor, -1),
                Action::BrightnessStep(monitor, 0));
    } else {
        ui.p.icon(icons::BRIGHTNESS_LOW, bri.center().0, bri.y + 20.0, 22.0, 1.0, pal.on_surface_variant);
    }
    let izq = bri.right() + 12.0;
    rejilla_bandeja(ui, Rect::new(izq, caja.y, (caja.right() - izq).max(40.0), caja.h));
    ui.p.opacity = opacidad;
}

// ---------------------------------------------------------------- lo que viene

/// Una canción de la lista: título, artista, estilo de letra y la ruta de su portada (o vacío).
type Cancion = (String, String, String, String);

/// "agrega la lista de canciones también en botón" (2026-12-17). Luna (luna/fila_musica.py) lee la lista de Apple
/// Music y escribe luna_fila.txt: "título\tartista\testilo\tportada" por renglón (estilo vacío = Luna lo averigua).
/// Si ya se saltó a una de ellas, se muestran las que siguen a la que suena.
fn fila() -> Vec<Cancion> {
    static F: Mutex<FilaLeida> = Mutex::new((None, Vec::new()));
    leer_fila("luna_fila.txt", &F)
}

type FilaLeida = (Option<Instant>, Vec<Cancion>);

fn leer_fila(archivo: &str, cache: &Mutex<FilaLeida>) -> Vec<Cancion> {
    let Ok(mut f) = cache.lock() else { return Vec::new() };
    if f.0.is_none_or(|t| t.elapsed() >= Duration::from_millis(250)) {
        f.0 = Some(Instant::now());
        f.1 = std::fs::read_to_string(carpeta().join(archivo))
            .unwrap_or_default()
            .lines()
            .filter_map(|l| {
                let mut c = l.split('\t');
                let titulo = c.next()?.trim().to_string();
                let mut otro = || c.next().unwrap_or("").trim().to_string();
                (!titulo.is_empty()).then(|| (titulo, otro(), otro(), otro()))
            })
            .collect();
    }
    f.1.clone()
}

/// La portada de una canción de la lista (el jpg que bajó Luna), leída una vez.
fn portada_de(ruta: &str) -> Option<Arc<moon_shell::icons::IconImage>> {
    static P: OnceLock<Mutex<HashMap<String, Option<Arc<moon_shell::icons::IconImage>>>>> = OnceLock::new();
    if ruta.is_empty() {
        return None;
    }
    let mut p = P.get_or_init(|| Mutex::new(HashMap::new())).lock().ok()?;
    p.entry(ruta.to_string())
        .or_insert_with(|| {
            let bytes = std::fs::read(ruta).ok()?;
            moon_shell::imagery::decode(&bytes, 160, 4_000_000).map(Arc::new)
        })
        .clone()
}

/// Cómo se llama cada estilo de letra para la gente.
fn nombre_estilo(estilo: &str) -> &'static str {
    match estilo {
        "gigante" => "rap",
        "repetido" => "electrónica",
        "letras" => "rock",
        "diagonal" => "balada",
        "circulo" => "tranquila",
        "espejo" => "indie",
        "escalera" => "pop",
        _ => "Luna revisa…",
    }
}

/// Salta por la lista de la app con las teclas multimedia.
fn saltar(n: i32) {
    static SALTANDO: Mutex<()> = Mutex::new(());
    std::thread::spawn(move || {
        let Ok(_salto) = SALTANDO.try_lock() else { return };
        use windows::Win32::UI::Input::KeyboardAndMouse::{
            INPUT, INPUT_0, INPUT_KEYBOARD, KEYBD_EVENT_FLAGS, KEYBDINPUT, KEYEVENTF_KEYUP, SendInput,
            VK_MEDIA_NEXT_TRACK, VK_MEDIA_PREV_TRACK,
        };
        let vk = if n < 0 { VK_MEDIA_PREV_TRACK } else { VK_MEDIA_NEXT_TRACK };
        let tecla = |flags: KEYBD_EVENT_FLAGS| INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 { ki: KEYBDINPUT { wVk: vk, dwFlags: flags, ..Default::default() } },
        };
        for _ in 0..n.unsigned_abs().min(30) {
            let entradas = [tecla(KEYBD_EVENT_FLAGS(0)), tecla(KEYEVENTF_KEYUP)];
            // SAFETY: el arreglo vive durante la llamada.
            unsafe {
                SendInput(&entradas, size_of::<INPUT>() as i32);
            }
            std::thread::sleep(Duration::from_millis(450));
        }
    });
    if let Ok(mut g) = fila_giro().lock() {
        *g = 0;
    }
    FILA_ABIERTA.store(false, std::sync::atomic::Ordering::Relaxed);
}

/// Cuántas canciones se giró el disco (0 = las primeras 5).
fn fila_giro() -> &'static Mutex<i32> {
    static G: OnceLock<Mutex<i32>> = OnceLock::new();
    G.get_or_init(|| Mutex::new(0))
}

/// Las que vienen, sin las que ya sonaron (si la que suena está en la lista, desde la siguiente).
fn que_viene(ui: &Ui) -> Vec<Cancion> {
    let lista = fila();
    let sonando = ui.state.media.as_ref().map(|t| t.title.to_lowercase()).unwrap_or_default();
    match lista.iter().position(|c| c.0.to_lowercase() == sonando) {
        Some(i) => lista[i + 1..].to_vec(),
        None => lista,
    }
}

/// El botón de lista (tres rayas) y, abierta, la lista de lo que viene (2026-12-17, diseño del cartel "my recent
/// favs"; "debe quedar arriba de todo, el disco no debe salir del cuadro, me debe dejar cambiar de canción o ver qué
/// canción sigue, a cada canción agrégale su portada y su nombre, dale una animación de giro al disco para ver qué
/// canción sigue después de la 5ta"): papel claro recortado a su cuadro; medio disco negro que gira con las flechas
/// (◀ ▶) y las canciones como carteles con su portada y su nombre en abanico; abajo la funda con "01 título".
/// Clic en un cartel o en un renglón = salta a esa canción. Mientras está abierta, la letra no se dibuja encima.
fn boton_fila(ui: &mut Ui, b: Rect, tarjeta: Rect) {
    let pal = *ui.pal;
    let abierta = FILA_ABIERTA.load(std::sync::atomic::Ordering::Relaxed);
    let sobre = ui.hovered(b);
    ui.p.circle(b.center().0, b.center().1, b.h / 2.0,
                if abierta { pal.primary.with_alpha(0.45) } else { pal.surface.with_alpha(0.35) });
    ui.p.circle(b.center().0, b.center().1, b.h / 2.0, pal.on_surface.with_alpha(if sobre { 0.16 } else { 0.08 }));
    let (cx, cy) = b.center();
    let w = b.w * 0.42;
    for k in -1..=1 {
        let y = cy + k as f32 * b.h * 0.16;
        let (x0, ancho) = if k == 1 { (cx - w / 2.0 + w * 0.3, w * 0.7) } else { (cx - w / 2.0, w) };
        ui.p.rect(Rect::new(x0, y - 1.0, ancho, 2.0), 1.0, pal.on_surface);
    }
    ui.click(b, Action::LunaWidget(Accion::Fila));
    let p = suave_en("fila", if abierta { 1.0 } else { 0.0 }, 140.0);
    if p <= 0.01 {
        return;
    }
    let lista = que_viene(ui);
    let n = lista.len();
    let giro = fila_giro().lock().map(|g| *g).unwrap_or(0).clamp(0, (n as i32 - 5).max(0));
    let giro_visto = suave("fila_giro", giro as f32);
    let alto = 400.0;
    let panel = Rect::new(tarjeta.x, tarjeta.y - 12.0 - alto * p, tarjeta.w, alto * p);
    let opacidad = ui.p.opacity;
    ui.p.opacity = opacidad * p;
    let papel = Color::rgba(0.95, 0.94, 0.92, 0.97);
    let tinta = Color::rgba(0.08, 0.08, 0.09, 1.0);
    let blanco = Color::rgba(1.0, 1.0, 1.0, 1.0);
    ui.p.rect(panel, 18.0, papel.mix(pal.primary, 0.06));
    // Clic en el papel (fuera de cartel, renglón o flecha) = cerrar.
    ui.click(panel, Action::LunaWidget(Accion::Fila));
    ui.p.clip(panel);
    let mono = |tam: f32| TextStyle::new(tam).weight(700.0).face("Consolas");
    let (lw, _) = ui.p.measure("LO QUE", mono(26.0));
    ui.p.text("LO QUE", Rect::new(panel.center().0 - 6.0 - lw, panel.y + 14.0, lw + 2.0, 30.0), mono(26.0), tinta);
    ui.p.text("viene", Rect::new(panel.center().0 + 6.0, panel.y + 6.0, panel.w * 0.5, 40.0),
              TextStyle::new(34.0).weight(400.0).face("Segoe Script"), tinta);
    // El disco: medio vinilo cuyo centro queda en el borde de la funda; gira con el giro de la lista.
    let funda_y = panel.bottom() - 150.0;
    let (dx, dy) = (panel.center().0, funda_y + 30.0);
    let radio = (panel.w * 0.36).min(200.0);
    let paso = 0.55_f32; // radianes entre carteles
    ui.p.circle(dx, dy, radio, Color::rgba(0.06, 0.06, 0.07, 1.0));
    for k in 1..7 {
        ui.p.arc(dx, dy, radio * (0.5 + k as f32 * 0.07), 0.0, std::f32::consts::TAU, 1.0, blanco.with_alpha(0.07));
    }
    // El brillo del disco se mueve con el giro.
    for base in [0.0, std::f32::consts::PI] {
        ui.p.arc(dx, dy, radio * 0.75, base - giro_visto * paso, 0.6, radio * 0.3, blanco.with_alpha(0.06));
    }
    ui.p.circle(dx, dy, radio * 0.3, Color::rgba(0.13, 0.13, 0.14, 1.0));
    ui.p.circle(dx, dy, radio * 0.17, papel.mix(pal.primary, 0.25));
    // Los carteles: cada canción tiene su lugar en el borde del disco; el giro los recorre.
    let colores = [pal.primary, pal.secondary, pal.tertiary, pal.primary_container, pal.secondary_container];
    for (i, (titulo, _, estilo, portada)) in lista.iter().enumerate() {
        let a = (i as f32 - giro_visto - 2.0) * paso;
        if a.abs() > 1.45 {
            continue;
        }
        let visible = (1.0 - ((a.abs() - 1.1) / 0.35).max(0.0)).clamp(0.0, 1.0);
        let (px, py) = (dx + a.sin() * radio * 1.08, dy - a.cos() * radio * 1.08);
        let (cw, ch) = (84.0, 104.0);
        let cartel = Rect::new(px - cw / 2.0, py - ch / 2.0, cw, ch);
        let fondo = colores[i % colores.len()];
        let imagen = portada_de(portada);
        let titulo = titulo.clone();
        let estilo_txt = nombre_estilo(estilo).to_uppercase();
        let clave = crate::state::image_key(&format!("luna_fila:{portada}"));
        let op = ui.p.opacity;
        ui.p.opacity = op * visible;
        ui.p.rotated(a.to_degrees() * 0.55, px, py, |pinta| {
            pinta.rect(Rect::new(cartel.x + 3.0, cartel.y + 4.0, cw, ch), 3.0, Color::rgba(0.0, 0.0, 0.0, 0.35));
            pinta.rect(cartel, 3.0, blanco);
            let foto = Rect::new(cartel.x + 5.0, cartel.y + 5.0, cw - 10.0, cw - 10.0);
            match &imagen {
                Some(img) => pinta.image(clave, img, foto, 1.0),
                None => {
                    pinta.rect_gradient(foto, 1.0, fondo.mix(tinta, 0.35), fondo.mix(blanco, 0.2));
                    pinta.text(&estilo_txt, foto.inset(5.0), TextStyle::new(10.0).weight(700.0).face("Consolas"),
                               blanco.with_alpha(0.85));
                }
            }
            pinta.text(&titulo, Rect::new(cartel.x + 5.0, foto.bottom() + 2.0, cw - 10.0, 16.0),
                       TextStyle::new(10.5).weight(700.0).face("Bahnschrift"), tinta);
        });
        ui.p.opacity = op;
        if visible > 0.5 {
            ui.click(cartel, Action::LunaWidget(Accion::Saltar(i as i32 + 1)));
        }
        let (nx, ny) = (dx + a.sin() * radio * 0.62, dy - a.cos() * radio * 0.62);
        ui.p.text(&format!("{}", i + 1), Rect::new(nx - 14.0, ny - 12.0, 28.0, 24.0), mono(16.0).center(),
                  blanco.with_alpha(0.9 * visible));
    }
    // Flechas para girar el disco (las de después de la 5ta y de regreso).
    for (lado, paso_giro, x) in [(icons::CHEVRON_LEFT, -1, panel.x + 30.0), (icons::CHEVRON_RIGHT, 1, panel.right() - 30.0)] {
        let activa = if paso_giro < 0 { giro > 0 } else { giro + 5 < n as i32 };
        let fy = funda_y - 50.0;
        let fl = Rect::new(x - 20.0, fy - 20.0, 40.0, 40.0);
        let sobre = ui.hovered(fl);
        ui.p.circle(x, fy, 20.0, tinta.with_alpha(if !activa { 0.08 } else if sobre { 0.85 } else { 0.7 }));
        ui.p.icon(lado, x, fy, 26.0, 1.0, if activa { blanco } else { blanco.with_alpha(0.4) });
        if activa {
            ui.click(fl, Action::LunaWidget(Accion::Girar(paso_giro)));
        }
    }
    // La funda de papel con la lista de las 5 que se ven.
    let funda = Rect::new(panel.x + panel.w * 0.08, funda_y, panel.w * 0.84, panel.bottom() - funda_y);
    ui.p.rect(Rect::new(funda.x + 2.0, funda.y - 3.0, funda.w, 6.0), 2.0, Color::rgba(0.0, 0.0, 0.0, 0.15));
    ui.p.rect(funda, 2.0, papel);
    let dentro = funda.inset(18.0);
    if lista.is_empty() {
        ui.p.text("Luna está leyendo la lista de tu app de música…", dentro, mono(14.0), tinta);
    }
    for (k, (titulo, artista, estilo, _)) in lista.iter().enumerate().skip(giro as usize).take(5).map(|(i, c)| (i, c)) {
        let fila_n = k as i32 - giro;
        let y = dentro.y + fila_n as f32 * 23.0;
        let renglon = Rect::new(dentro.x - 6.0, y - 1.0, dentro.w + 12.0, 23.0);
        if ui.hovered(renglon) {
            ui.p.rect(renglon, 4.0, pal.primary.with_alpha(0.18));
        }
        ui.click(renglon, Action::LunaWidget(Accion::Saltar(k as i32 + 1)));
        ui.p.text(&format!("{:02}", k + 1), Rect::new(dentro.x, y, 40.0, 22.0), mono(16.0), tinta);
        let detalle = if estilo.is_empty() { artista.clone() } else { format!("{artista} · {}", nombre_estilo(estilo)) };
        ui.p.text(&detalle, Rect::new(dentro.x + 44.0, y + 3.0, dentro.w * 0.4, 18.0),
                  TextStyle::new(11.0).face("Consolas"), tinta.with_alpha(0.55));
        let titulo = titulo.to_lowercase();
        let (tw, _) = ui.p.measure(&titulo, mono(16.0));
        let tw = tw.min(dentro.w * 0.55);
        ui.p.text(&titulo, Rect::new(dentro.right() - tw, y, tw + 1.0, 22.0), mono(16.0), tinta);
    }
    ui.p.unclip();
    ui.p.opacity = opacidad;
}

/// ¿Está abierta la lista? (la letra no se dibuja encima mientras sí).
#[must_use]
pub fn lista_abierta() -> bool {
    FILA_ABIERTA.load(std::sync::atomic::Ordering::Relaxed)
}

// ---------------------------------------------------------------- reproductor de Música (propio)

static GIRO_VINILO: Mutex<i32> = Mutex::new(0);

const MAX_HISTORIAL: usize = 40;

#[derive(serde::Serialize, serde::Deserialize)]
struct HistorialEntry {
    app: String,
    title: String,
    artist: String,
    #[serde(default)]
    portada: String,
    #[serde(skip)]
    artwork: Option<Arc<moon_shell::icons::IconImage>>,
}

fn historial_musica() -> &'static Mutex<Vec<HistorialEntry>> {
    static HISTORIAL: OnceLock<Mutex<Vec<HistorialEntry>>> = OnceLock::new();
    HISTORIAL.get_or_init(|| {
        let ruta = carpeta().join("luna_historial_musica.json");
        let mut entradas: Vec<HistorialEntry> = std::fs::read(ruta).ok()
            .and_then(|bytes| serde_json::from_slice(&bytes).ok()).unwrap_or_default();
        let sobrantes = entradas.len().saturating_sub(MAX_HISTORIAL);
        entradas.drain(..sobrantes);
        Mutex::new(entradas)
    })
}

fn misma_pista(entrada: &HistorialEntry, pista: &crate::media::Track) -> bool {
    entrada.app.eq_ignore_ascii_case(&pista.app)
        && entrada.title == pista.title
        && entrada.artist == pista.artist
}

fn anotar_reproduccion(historial: &mut Vec<HistorialEntry>, pista: &crate::media::Track) -> bool {
    if !pista.playing || !titulo_real(&pista.title) || pista.app.is_empty() {
        return false;
    }
    if let Some(ultima) = historial.last_mut().filter(|e| misma_pista(e, pista)) {
        if ultima.artwork.is_none() {
            ultima.artwork = pista.artwork.clone();
        }
        return false;
    }
    historial.push(HistorialEntry {
        app: pista.app.clone(),
        title: pista.title.clone(),
        artist: pista.artist.clone(),
        portada: String::new(),
        artwork: pista.artwork.clone(),
    });
    let sobrantes = historial.len().saturating_sub(MAX_HISTORIAL);
    historial.drain(..sobrantes);
    true
}

#[derive(serde::Deserialize)]
struct SiguienteLetra {
    pista: [String; 3],
    siguiente: (String, String, String, u64),
}

pub fn letra_siguiente(track: &crate::media::Track) -> Option<crate::lyrics::Song> {
    if !es_sona(&track.app) || !track.playing {
        return None;
    }
    let bytes = std::fs::read(carpeta().join("luna_letra_siguiente.json")).ok()?;
    let datos = serde_json::from_slice::<SiguienteLetra>(&bytes).ok()?;
    let [titulo, artista, album] = &datos.pista;
    if !coincide(track, titulo, artista) || album != &track.album {
        return None;
    }
    let (title, artist, album, seconds) = datos.siguiente;
    Some(crate::lyrics::Song { title, artist, album, seconds })
}

/// La última canción de la que ya se sabe que no hay letra sincronizada.
static SIN_LETRA: Mutex<Option<(String, String)>> = Mutex::new(None);

fn letra_descartada(track: &crate::media::Track) -> bool {
    SIN_LETRA.lock().is_ok_and(|s| s.as_ref().is_some_and(|(t, a)| *t == track.title && *a == track.artist))
}

pub fn estado_letra(track: &crate::media::Track, status: &str) {
    if let Ok(mut s) = SIN_LETRA.lock() {
        *s = (status == "sin_marcas").then(|| (track.title.clone(), track.artist.clone()));
    }
    let datos = serde_json::json!({"pista": [&track.title, &track.artist, &track.album], "estado": status});
    let nombre = "luna_letra_estado.json";
    let bytes = datos.to_string();
    if std::fs::read_to_string(carpeta().join(nombre)).ok().as_deref() != Some(bytes.as_str()) {
        guardar_estado_musica(nombre, bytes.as_bytes());
    }
}

static VIDEO_MUSICA: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
static VIDEO_FALLIDO: Mutex<Option<PathBuf>> = Mutex::new(None);
/// El video de la canción es un edit de Luna (luna_letra_motion.rs), no un video musical.
static VIDEO_ES_EDIT: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Suena una favorita y su edit ya está de fondo: Moon no oscurece el fondo ni dibuja mármol ni letra encima.
fn edit_sonando() -> bool {
    VIDEO_MUSICA.load(std::sync::atomic::Ordering::Relaxed)
        && VIDEO_ES_EDIT.load(std::sync::atomic::Ordering::Relaxed)
}

/// Esta canción tiene un video musical, aunque en Sona se haya elegido ver la portada.
static HAY_VIDEO: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

thread_local! {
    /// El último cuadro del video, para que Sona lo enseñe en el lugar de la portada.
    static CUADRO: std::cell::RefCell<Option<windows::Win32::Graphics::Direct2D::ID2D1Bitmap1>> = const { std::cell::RefCell::new(None) };
}

pub fn poner_cuadro_video(cuadro: Option<windows::Win32::Graphics::Direct2D::ID2D1Bitmap1>) {
    CUADRO.with(|c| *c.borrow_mut() = cuadro);
}

fn cuadro_del_video() -> Option<windows::Win32::Graphics::Direct2D::ID2D1Bitmap1> {
    CUADRO.with(|c| c.borrow().clone())
}

pub fn mostrar_video_musica(visible: bool) {
    VIDEO_MUSICA.store(visible, std::sync::atomic::Ordering::Relaxed);
}

/// ¿Lo que se ve detrás es el video de la canción?
pub fn con_video_detras() -> bool {
    VIDEO_MUSICA.load(std::sync::atomic::Ordering::Relaxed)
}

pub fn video_musica_fallido(ruta: PathBuf) {
    if let Ok(mut ultima) = VIDEO_FALLIDO.lock() {
        *ultima = Some(ruta);
    }
}

fn nombre_video(texto: &str) -> String {
    texto.trim().chars().map(|c| if c.is_control() || "\\/:*?\"<>|".contains(c) { '_' } else { c })
        .collect::<String>().trim_end_matches(['.', ' ']).to_string()
}

pub fn video_musica(track: &crate::media::Track) -> Option<String> {
    // 2026-12-23 ("los videos de fondo en lugar de los edits"): cada estilo elige qué va detrás.
    let ajustes = luna_vitrina::ajustes();
    let fondo = ajustes.perfil().fondo.as_str();
    if luna_explorar::sin_video() {
        luna_sona_video::listo(&track.title); // que siga alguien al pendiente de Sona
        VIDEO_ES_EDIT.store(false, std::sync::atomic::Ordering::Relaxed);
        HAY_VIDEO.store(false, std::sync::atomic::Ordering::Relaxed);
        return None;
    }
    if fondo == "album" && ajustes.estilo != "sona" {
        VIDEO_ES_EDIT.store(false, std::sync::atomic::Ordering::Relaxed);
        return None;
    }
    let video = buscar_video(track, fondo);
    HAY_VIDEO.store(video.is_some(), std::sync::atomic::Ordering::Relaxed);
    video.filter(|_| fondo != "album")
}

fn buscar_video(track: &crate::media::Track, fondo: &str) -> Option<String> {
    if !suena_vinilo(Some(track)) || !titulo_real(&track.title) || track.artist.trim().is_empty() || saltando() {
        return None;
    }
    let (_, raiz) = lanzador()?;
    let carpeta = std::path::Path::new(&raiz).parent()?.join("Datos").join("Musica").join("Videos");
    let pista = format!("{} - {}", nombre_video(&track.artist), nombre_video(&track.title));
    let grabacion = format!("{pista} - {}", nombre_video(&track.album));
    let ultimo = VIDEO_FALLIDO.lock().ok();
    VIDEO_ES_EDIT.store(false, std::sync::atomic::Ordering::Relaxed);
    for nombre in [grabacion, pista] {
        for ext in ["mp4", "m4v", "webm", "mkv", "mov"] {
            let ruta = carpeta.join(format!("{nombre}.{ext}"));
            if ruta.is_file() && !ultimo.as_ref().is_some_and(|r| r.as_ref() == Some(&ruta)) {
                return ruta.to_str().map(str::to_owned);
            }
        }
    }
    // Los que ya tiene Sona en esta PC (luna/sona.py escribe dónde están).
    if !luna_motor::solo_apple()
        && let Some(ruta) = luna_letra_motion::video_sona(&track.title, &track.artist)
        && !ultimo.as_ref().is_some_and(|r| r.as_deref() == Some(std::path::Path::new(&ruta)))
    {
        return Some(ruta);
    }
    // Nuestra Sona entrega el video de lo que suena; `listo` solo mantiene a Luna al pendiente del perfil y la fila.
    let en_ventana = es_sona(&track.app) && luna_sona_video::listo(&track.title);
    if luna_motor::propio() {
        let url = luna_motor::video(&track.title).filter(|_| es_sona(&track.app));
        if let Some(url) = url.filter(|u| !ultimo.as_ref().is_some_and(|r| r.as_deref() == Some(std::path::Path::new(u)))) {
            return Some(url);
        }
    } else if en_ventana // lo que la otra Sona está pasando en su ventana, sin archivo (luna_sona_video.rs)
        && !ultimo.as_ref().is_some_and(|r| r.as_deref() == Some(std::path::Path::new(luna_sona_video::RUTA)))
    {
        return Some(luna_sona_video::RUTA.to_string());
    }
    if fondo != "edits" {
        return None;
    }
    // 2026-12-18: si no hay video musical, el edit de motion graphics de la favorita (renderizado por Luna).
    let edit = luna_letra_motion::video(&track.title, &track.artist)?;
    if ultimo.as_ref().is_some_and(|r| r.as_deref() == Some(std::path::Path::new(&edit))) {
        return None;
    }
    VIDEO_ES_EDIT.store(true, std::sync::atomic::Ordering::Relaxed);
    Some(edit)
}

fn guardar_estado_musica(nombre: &str, bytes: &[u8]) {
    let ruta = carpeta().join(nombre);
    let tmp = ruta.with_extension("tmp");
    if std::fs::create_dir_all(carpeta()).is_ok() && std::fs::write(&tmp, bytes).is_ok() {
        let _ = std::fs::rename(tmp, ruta);
    }
}

/// Publica la reproducción confirmada por Windows, incluso si Música está cerrado.
pub fn registrar_reproduccion(pista: Option<&crate::media::Track>) {
    let Some(pista) = pista.filter(|p| titulo_real(&p.title)) else {
        let _ = std::fs::remove_file(ruta_cancion());
        return;
    };
    let clave = format!("{}\t{}", pista.title, pista.artist);
    let generos = del_reproductor().lock().ok().filter(|r| r.0 == clave)
        .map(|r| r.1.clone()).unwrap_or_default();
    let datos = format!("{}\n{}\n{}\n{}\n{}\n{}\n", pista.title, pista.artist, pista.album, generos, pista.app,
                        u8::from(pista.playing));
    if std::fs::read_to_string(ruta_cancion()).ok().as_deref() != Some(datos.as_str()) {
        guardar_estado_musica("luna_cancion.txt", datos.as_bytes());
    }
    if saltando() && SALTO.lock().is_ok_and(|s| s.as_ref().is_some_and(|salto|
        !es_motor(&pista.app) || !coincide(pista, &salto.titulo, &salto.artista))) {
        return;
    }
    registrar_historial(pista);
}

fn registrar_historial(pista: &crate::media::Track) {
    let Ok(mut historial) = historial_musica().lock() else { return };
    if anotar_reproduccion(&mut historial, pista) && let Ok(bytes) = serde_json::to_vec(&*historial) {
        guardar_estado_musica("luna_historial_musica.json", &bytes);
    }
}

type PortadaVinilo = Option<Arc<moon_shell::icons::IconImage>>;
type PistaVinilo = (String, String, PortadaVinilo);

fn ultimas_de_app(historial: &[HistorialEntry], pista: &crate::media::Track) -> Vec<PistaVinilo> {
    let mut entradas = historial.iter().rev()
        .filter(|e| e.app.eq_ignore_ascii_case(&pista.app) || (es_sona(&e.app) && es_sona(&pista.app))).peekable();
    if entradas.peek().is_some_and(|e| misma_pista(e, pista)) {
        entradas.next();
    }
    // Sin la que suena y sin repetidas (salían «Out of Mind» y «Schakal» dos veces); la portada, si la app no la dio
    // en esta sesión, sale del catálogo de Luna (antes quedaban cuadros negros).
    let mut vistas: Vec<(String, String)> = vec![(pista.title.to_lowercase(), pista.artist.to_lowercase())];
    entradas.filter(|e| titulo_real(&e.title)).filter(|e| {
        let k = (e.title.to_lowercase(), e.artist.to_lowercase());
        if vistas.contains(&k) { false } else { vistas.push(k); true }
    }).take(MAX_HISTORIAL).map(|e| {
        let img = e.artwork.clone().or_else(|| portada_de(&e.portada))
            .or_else(|| portada_de(&ruta_en_catalogo(&e.title, &e.artist)));
        (e.title.clone(), e.artist.clone(), img)
    }).collect()
}

fn recorrido_vinilo(ui: &Ui) -> (Vec<PistaVinilo>, Vec<Cancion>) {
    static RECORRIDO: Mutex<FilaLeida> = Mutex::new((None, Vec::new()));
    let Some(track) = ui.state.media.as_ref() else { return (Vec::new(), Vec::new()) };
    let anteriores = historial_musica().lock()
        .map(|h| ultimas_de_app(&h, track)).unwrap_or_default();
    if !es_sona(&track.app) {
        return (anteriores, Vec::new());
    }
    std::hint::black_box("musica_reproduccion_confirmada_v1");
    let lista = leer_fila("luna_vinilo.txt", &RECORRIDO);
    let titulo = track.title.to_lowercase();
    let artista = track.artist.split(" — ").next().unwrap_or("").trim().to_lowercase();
    // La que suena en la fila: primero por título y artista, luego solo por título; si Luna aún no la ve ahí (la
    // fila se lee cada tantos segundos), van todas las de la fila menos la que suena (antes no salía ninguna).
    let posicion = lista.iter().position(|(t, a, _, _)| {
        t.to_lowercase() == titulo && (artista.is_empty() || a.to_lowercase() == artista)
    }).or_else(|| lista.iter().position(|(t, _, _, _)| t.to_lowercase() == titulo));
    let siguientes = match posicion {
        Some(i) => lista[i + 1..].to_vec(),
        None => Vec::new(),
    };
    (anteriores, siguientes)
}

#[cfg(test)]
mod pruebas_historial_vinilo {
    use super::*;

    fn pista(app: &str, titulo: &str, suena: bool) -> crate::media::Track {
        let mut pista = crate::media::Track::default();
        pista.app = app.into();
        pista.title = titulo.into();
        pista.artist = "Artista".into();
        pista.playing = suena;
        pista
    }

    #[test]
    fn solo_reproducciones_reales_en_orden_incluso_si_la_cola_no_coincide() {
        let mut historial = Vec::new();
        let a = pista("Sona.exe", "Una", true);
        let b = pista("Sona.exe", "Dos", true);
        assert!(anotar_reproduccion(&mut historial, &a));
        assert!(!anotar_reproduccion(&mut historial, &a));
        assert!(!anotar_reproduccion(&mut historial, &pista("Sona.exe", "Nunca sonó", false)));
        assert!(anotar_reproduccion(&mut historial, &pista("Spotify", "De otra app", true)));
        assert!(anotar_reproduccion(&mut historial, &b));
        assert!(anotar_reproduccion(&mut historial, &a));
        let anteriores = ultimas_de_app(&historial, &a);
        // La que suena no se repite entre las que ya pasaron.
        assert_eq!(anteriores.iter().map(|e| e.0.as_str()).collect::<Vec<_>>(), ["Dos"]);
        let restaurado: Vec<HistorialEntry> = serde_json::from_slice(&serde_json::to_vec(&historial).unwrap()).unwrap();
        assert_eq!(ultimas_de_app(&restaurado, &a).len(), 1);
    }

    #[test]
    fn las_que_faltan_a_la_derecha_y_las_pasadas_a_la_izquierda() {
        let (cx, cy, radio) = (1000.0, 500.0, 378.0);
        let (x, y) = punto_arco_vinilo(cx, cy, radio, 0.0);
        assert!((x - cx).abs() < 0.01 && y < cy); // 0 = arriba
        for i in 1..=6 {
            let a = i as f32 * 0.36;
            let (x_sig, _) = punto_arco_vinilo(cx, cy, radio, a);
            let (x_ant, _) = punto_arco_vinilo(cx, cy, radio, -a);
            assert!(x_sig > cx && x_ant < cx);
        }
        let portada = etiqueta_vinilo(cx, cy, 300.0);
        assert_eq!(portada.center(), (cx, cy));
    }

    #[test]
    fn el_aro_rodea_todo_el_disco() {
        let paso = std::f32::consts::TAU / 7.0;
        let angulos: Vec<f32> = (-6..0).map(|d| angulo_aro(d as f32 + 3.0, paso, true)).collect();
        let (min, max) = angulos.iter().fold((9.0_f32, -9.0_f32), |(lo, hi), a| (lo.min(*a), hi.max(*a)));
        assert!(max - min > 4.0); // 6 canciones repartidas en casi toda la vuelta
        assert!(angulos.iter().all(|a| a.abs() <= std::f32::consts::PI + 1e-4));
        assert!(!titulo_real("Sin reproducción") && titulo_real("00:00"));
    }

    #[test]
    fn la_portada_da_sus_colores() {
        let mut bgra = vec![0u8; 24 * 24 * 4];
        for y in 0..24 {
            for x in 0..24 {
                let k = (y * 24 + x) * 4;
                bgra[k..k + 4].copy_from_slice(if x < 12 { &[0, 0, 255, 255] } else { &[255, 0, 0, 255] });
            }
        }
        let img = moon_shell::icons::IconImage { width: 24, height: 24, bgra };
        let (colores, chica) = reducir_portada(&img).unwrap();
        assert!(colores[0].r > 0.9 && colores[1].b > 0.9); // izquierda roja, derecha azul
        assert_eq!((chica.width, chica.height), (12, 12));
    }

    #[test]
    fn solo_sona_es_sona() {
        assert!(es_sona("Sona.exe") && es_sona(r"C:\Programas\Sona\Sona.exe") && es_sona("sona"));
        assert!(es_sona("LunaMusica.exe"));
        assert!(!es_sona("Persona.exe") && !es_sona("AppleInc.AppleMusicWin_nzyj5cx40ttqa!App") && !es_sona("Brave"));
    }

    #[test]
    fn el_historial_tiene_un_limite() {
        let mut historial = Vec::new();
        for i in 0..MAX_HISTORIAL + 3 {
            anotar_reproduccion(&mut historial, &pista("Sona.exe", &i.to_string(), true));
        }
        assert_eq!(historial.len(), MAX_HISTORIAL);
        assert_eq!(historial[0].title, "3");
    }
}

/// El reproductor del escritorio Música (2026-12-17: "cada vez que se reproduzca una canción, de donde sea, el disco lo
/// pones a la mitad de la pantalla, quitas el reloj, pones el color del álbum de fondo de pantalla, el disco lo rodeas
/// como de slime goteando, alrededor del disco pones la letra dependiendo del género, el disco debe palpitar como
/// corazón y al darle clic sale rodeado de las canciones pasadas y las que faltan, y se recorre con la ruedita" y "si
/// no se escucha ninguna canción quitas todo menos el disco y abajo pones el reloj"). Ocupa toda la pantalla (estilo
/// "luna_disco"); el color del álbum de fondo lo pinta `liquido`, que va debajo.
pub fn reproductor(ui: &mut Ui, r: Rect) {
    if luna_vitrina::activa() {
        luna_vitrina::dibujar(ui, r);
    } else {
        reproductor_disco(ui, r);
    }
    luna_vitrina::con_piezas(ui, r);
    luna_vitrina::panel(ui, r);
    luna_explorar::sobre_escritorio(ui, r);
}

fn reproductor_disco(ui: &mut Ui, r: Rect) {
    let escala = (r.h / 1000.0).min(r.w / 1500.0).min(1.0);
    if escala <= 0.0 {
        return;
    }
    let (cx, cy) = r.center();
    let puntero = ui.pointer;
    let inicio = ui.hits.len();
    ui.pointer = puntero.map(|(x, y)| (cx + (x - cx) / escala, cy + (y - cy) / escala));
    ui.p.push_scale(escala, cx, cy);
    dibujar_vinilo(ui, cx, cy, r.w / 2.0 / escala, r.h / escala);
    ui.p.pop_transform();
    ui.pointer = puntero;
    for hit in &mut ui.hits[inicio..] {
        let zona = hit.rect;
        let x = (cx + (zona.x - cx) * escala).max(r.x);
        let y = (cy + (zona.y - cy) * escala).max(r.y);
        let der = (cx + (zona.right() - cx) * escala).min(r.right());
        let abajo = (cy + (zona.bottom() - cy) * escala).min(r.bottom());
        hit.rect = Rect::new(x, y, (der - x).max(0.0), (abajo - y).max(0.0));
    }
}

/// ¿Hay música? Suena, o sonó hace menos de 4 s (una pausa corta o el cambio de canción no mueve todo).
fn musica_activa(ui: &Ui) -> bool {
    static ULTIMA: Mutex<Option<Instant>> = Mutex::new(None);
    let suena = ui.state.media.as_ref().is_some_and(|t| t.playing);
    let Ok(mut ultima) = ULTIMA.lock() else { return suena };
    if suena {
        *ultima = Some(Instant::now());
    }
    ultima.is_some_and(|t| t.elapsed() < Duration::from_secs(4))
}

/// ¿El escritorio Música está en modo disco? (el reproductor a pantalla completa con su letra alrededor).
fn modo_disco(ui: &Ui) -> bool {
    ui.config.desktop.widgets.iter().any(|w| w.kind == "music" && w.style == "luna_disco")
}

type Album = Option<([Color; 4], Arc<moon_shell::icons::IconImage>)>;

/// Los colores del álbum que suena (uno por cuadrante de la portada) y la portada en 12×12, que estirada con suavizado
/// es un degradado de sus colores para el fondo. Los guarda en luna_paleta_album.txt para los LED.
fn album(ui: &Ui) -> Album {
    static CACHE: Mutex<Option<(String, Instant, Album)>> = Mutex::new(None);
    let track = ui.state.media.as_ref()?;
    let clave = format!("{}\t{}", track.title, track.artist);
    let Ok(mut cache) = CACHE.lock() else { return None };
    if let Some((k, cuando, valor)) = cache.as_ref()
        && *k == clave
        && (valor.is_some() || cuando.elapsed() < Duration::from_millis(1500))
    {
        return valor.clone();
    }
    if saltando() {
        return cache.as_ref().and_then(|(_, _, valor)| valor.clone());
    }
    let valor = portada_actual(track).and_then(|art| reducir_portada(&art));
    if let Some((colores, _)) = &valor {
        let texto: Vec<String> = colores
            .iter()
            .map(|c| format!("{} {} {}", (c.r * 255.0) as u8, (c.g * 255.0) as u8, (c.b * 255.0) as u8))
            .collect();
        let _ = std::fs::write(carpeta().join("luna_paleta_album.txt"), texto.join(";"));
    } else {
        let _ = std::fs::remove_file(carpeta().join("luna_paleta_album.txt"));
    }
    *cache = Some((clave, Instant::now(), valor.clone()));
    valor
}

fn reducir_portada(art: &moon_shell::icons::IconImage) -> Album {
    const N: usize = 12;
    let (w, h) = (art.width as usize, art.height as usize);
    if w < N || h < N || art.bgra.len() < w * h * 4 {
        return None;
    }
    let mut bgra = vec![0u8; N * N * 4];
    let mut cuadrantes = [[0.0_f32; 4]; 4];
    for j in 0..N {
        for i in 0..N {
            let (x0, x1) = (i * w / N, (i + 1) * w / N);
            let (y0, y1) = (j * h / N, (j + 1) * h / N);
            let mut suma = [0.0_f32; 4];
            for y in (y0..y1).step_by(((y1 - y0) / 4).max(1)) {
                for x in (x0..x1).step_by(((x1 - x0) / 4).max(1)) {
                    let k = (y * w + x) * 4;
                    suma[0] += f32::from(art.bgra[k]);
                    suma[1] += f32::from(art.bgra[k + 1]);
                    suma[2] += f32::from(art.bgra[k + 2]);
                    suma[3] += 1.0;
                }
            }
            let n = suma[3].max(1.0);
            let k = (j * N + i) * 4;
            bgra[k] = (suma[0] / n) as u8;
            bgra[k + 1] = (suma[1] / n) as u8;
            bgra[k + 2] = (suma[2] / n) as u8;
            bgra[k + 3] = 255;
            let q = usize::from(i >= N / 2) + 2 * usize::from(j >= N / 2);
            cuadrantes[q][0] += suma[2] / n;
            cuadrantes[q][1] += suma[1] / n;
            cuadrantes[q][2] += suma[0] / n;
            cuadrantes[q][3] += 1.0;
        }
    }
    let colores = cuadrantes.map(|q| {
        let n = q[3].max(1.0) * 255.0;
        Color::rgba(q[0] / n, q[1] / n, q[2] / n, 1.0)
    });
    Some((colores, Arc::new(moon_shell::icons::IconImage { width: N as u32, height: N as u32, bgra })))
}

/// Los 4 colores de las notas ahora: los del álbum mientras hay música, si no los del fondo de pantalla.
fn colores_actuales(ui: &Ui) -> [Color; 4] {
    if musica_activa(ui)
        && let Some((colores, _)) = album(ui)
    {
        return colores;
    }
    colores_fondo(ui.pal)
}

/// El color de la nota que más suena (y el de la segunda).
fn notas_fuertes(ui: &Ui) -> (Color, Color) {
    let croma = ui.state.spectrum.chroma;
    let mut orden: Vec<usize> = (0..croma.len()).collect();
    orden.sort_by(|a, b| croma[*b].total_cmp(&croma[*a]));
    let fondo = colores_actuales(ui);
    (
        color_nota(&fondo, orden.first().copied().unwrap_or(0)),
        color_nota(&fondo, orden.get(1).copied().unwrap_or(0)),
    )
}

#[derive(Clone, Copy)]
enum FormaEscena { Niebla, Rayos, Surcos, Prisma }

#[derive(Clone, Copy)]
struct PerfilMusical {
    forma: FormaEscena,
    tono: Color,
    movimiento: f32,
    energia: f32,
    brillo: f32,
    pulso: f32,
    compas: Option<Subdivision>,
    recorrido: usize,
    fase: f32,
    semilla: u32,
}

struct Escucha {
    clave: u32,
    actualizada: Instant,
    nivel: f32,
    brillo: f32,
    golpe: f32,
    ultimo: Option<Instant>,
    periodo: PeriodoPulso,
    fase: f32,
}

#[derive(Clone, Copy)]
struct Subdivision {
    segundos: f32,
    desde_golpe: f32,
}

#[derive(Default)]
struct PeriodoPulso {
    segundos: f32,
    coincidencias: u8,
}

impl PeriodoPulso {
    fn agregar(&mut self, intervalo: f32) {
        if !(0.26..=2.5).contains(&intervalo) {
            *self = Self::default();
            return;
        }
        // Un golpe omitido extiende el intervalo al doble. Consérvalo en la misma pulsación.
        let medido = if self.coincidencias >= 2 && (1.8..=2.2).contains(&(intervalo / self.segundos)) {
            intervalo * 0.5
        } else {
            intervalo
        };
        if medido > 1.35 {
            *self = Self::default();
        } else if self.coincidencias > 0 && (medido - self.segundos).abs() <= self.segundos * 0.20 {
            self.segundos = 0.76 * self.segundos + 0.24 * medido;
            self.coincidencias = (self.coincidencias + 1).min(8);
        } else {
            *self = Self { segundos: medido, coincidencias: 1 };
        }
    }

    fn subdivision(&self, desde_golpe: f32, tocando: bool) -> Option<Subdivision> {
        (tocando && self.coincidencias >= 3 && desde_golpe <= self.segundos * 1.18)
            .then_some(Subdivision { segundos: self.segundos, desde_golpe })
    }
}

fn semilla_pista(track: &crate::media::Track) -> u32 {
    [&track.title, &track.artist, &track.album].into_iter()
        .flat_map(|s| s.bytes().chain(std::iter::once(0)))
        .fold(2_166_136_261, |h, byte| (h ^ u32::from(byte)).wrapping_mul(16_777_619))
}

fn perfil_musical(ui: &Ui) -> PerfilMusical {
    static ESCUCHA: Mutex<Option<Escucha>> = Mutex::new(None);
    let track = ui.state.media.as_ref();
    let clave = track.map_or(0, semilla_pista);
    let tocando = track.is_some_and(|t| t.playing) && !saltando();
    let estilo = track.map_or_else(String::new, |t| estilo_de(&t.title, &t.artist));
    let forma = match estilo.as_str() {
        "circulo" | "diagonal" => FormaEscena::Niebla,
        "letras" => FormaEscena::Rayos,
        "gigante" | "repetido" => FormaEscena::Surcos,
        "espejo" | "escalera" => FormaEscena::Prisma,
        _ => match clave % 4 {
            0 => FormaEscena::Niebla, 1 => FormaEscena::Rayos,
            2 => FormaEscena::Surcos, _ => FormaEscena::Prisma,
        },
    };
    let ahora = Instant::now();
    let mut estado = ESCUCHA.lock().unwrap_or_else(|p| p.into_inner());
    if estado.as_ref().is_none_or(|e| e.clave != clave || e.actualizada.elapsed() > Duration::from_secs(2)) {
        *estado = Some(Escucha { clave, actualizada: ahora, nivel: 0.0, brillo: 0.5, golpe: 0.0,
            ultimo: None, periodo: PeriodoPulso::default(), fase: clave as f32 % 628.0 / 100.0 });
    }
    let e = estado.as_mut().unwrap();
    let dt = ahora.saturating_duration_since(e.actualizada).as_secs_f32();
    if dt >= 0.008 {
        let sonido = crate::modules::motion::sound(ui.state.spectrum);
        let mezcla = 1.0 - (-dt / 0.36).exp();
        let (masa, alta) = sonido.bands.iter().enumerate().fold((0.0, 0.0), |(m, a), (i, b)| {
            let b = b.clamp(0.0, 1.0);
            (m + b, a + b * i as f32 / (sonido.bands.len() - 1) as f32)
        });
        let brillo = if tocando && masa > 0.01 { alta / masa } else { e.brillo };
        let nivel = if tocando { sonido.level.clamp(0.0, 1.0) } else { 0.0 };
        let golpe = if tocando { sonido.beat.clamp(0.0, 1.0) } else { 0.0 };
        if golpe >= 0.82 && e.golpe < 0.82 {
            if let Some(previo) = e.ultimo {
                e.periodo.agregar(ahora.duration_since(previo).as_secs_f32());
            }
            e.ultimo = Some(ahora);
        }
        e.golpe = golpe;
        e.nivel += (nivel - e.nivel) * mezcla;
        e.brillo += (brillo - e.brillo) * mezcla;
        let velocidad = if e.periodo.coincidencias >= 3 { (0.55 / e.periodo.segundos).clamp(0.4, 1.9) }
            else { 0.7 };
        if tocando {
            e.fase += dt.min(0.12) * velocidad * crate::modules::motion::speed();
        } else {
            e.ultimo = None;
            e.periodo = PeriodoPulso::default();
        }
        e.actualizada = ahora;
    }
    let ultima = e.ultimo.map_or(10.0, |t| ahora.saturating_duration_since(t).as_secs_f32());
    let energia = e.nivel;
    let brillo = e.brillo;
    let pulso = if tocando { (-ultima / 0.15).exp() } else { 0.0 };
    let fase = e.fase;
    let compas = e.periodo.subdivision(ultima, tocando);
    drop(estado);
    let fondo = colores_actuales(ui);
    let matiz = (clave & 255) as f32 / 255.0;
    let (h, s, _) = a_hsl(fondo[(clave >> 9) as usize % fondo.len()]);
    let tono = de_hsl((h + (matiz - 0.5) * 0.20).rem_euclid(1.0),
        (s + 0.24).clamp(0.38, 0.86), 0.37 + 0.26 * brillo);
    PerfilMusical { forma, tono, movimiento: 0.55 + energia * 1.25 + pulso * 0.4,
        energia, brillo, pulso, compas, recorrido: if clave & 1 == 0 { 1 } else { 3 }, fase, semilla: clave }
}

fn escena_musical(ui: &mut Ui, r: Rect) {
    std::hint::black_box("musica_escena_y_letra_v2");
    let perfil = perfil_musical(ui);
    let (cx, cy) = r.center();
    let diametro = r.w.min(r.h) * 0.5;
    let s = perfil.energia;
    let p = perfil.pulso;
    let fase = perfil.fase;
    let tono = perfil.tono;
    let tau = std::f32::consts::TAU;
    let variacion = (perfil.semilla % 23) as f32 / 23.0;
    match perfil.forma {
        FormaEscena::Niebla => {
            for i in 0..4 {
                let a = fase * (0.23 + variacion * 0.1) + i as f32 * tau / 4.0;
                let x = cx + r.w * 0.36 * a.cos();
                let y = cy + r.h * 0.28 * (a * 1.3).sin();
                ui.p.radial(x, y, diametro * (0.58 + s * 0.20),
                    &[(0.0, tono.with_alpha(0.19 + s * 0.15)), (1.0, tono.with_alpha(0.0))]);
            }
        }
        FormaEscena::Rayos => {
            let bandas = crate::modules::motion::sound(ui.state.spectrum).bands;
            for (i, banda) in bandas.iter().step_by(2).enumerate() {
                let a = i as f32 * tau / 24.0 - fase * 0.065;
                let origen = diametro * (0.62 + 0.10 * variacion);
                let largo = diametro * (0.045 + *banda * 0.29 + 0.035 * p);
                ui.p.line(punto_arco_vinilo(cx, cy, origen, a),
                    punto_arco_vinilo(cx, cy, origen + largo, a),
                    1.0 + 2.0 * s, tono.with_alpha(0.10 + 0.24 * *banda));
            }
        }
        FormaEscena::Surcos => {
            for i in 0..9 {
                let t = i as f32;
                let radio = diametro * (0.53 + t * 0.064 + p * 0.038);
                let a = fase * (0.14 + t * 0.016) + t * (0.72 + variacion);
                ui.p.arc(cx, cy, radio, a, 2.0 + s * 1.7, 1.0 + 2.0 * p,
                    tono.with_alpha(0.09 + p * 0.16 + 0.07 * s));
            }
        }
        FormaEscena::Prisma => {
            for i in 0..8 {
                let a = fase * (0.09 + 0.05 * variacion) + i as f32 * tau / 8.0;
                let radio = diametro * (0.68 + 0.18 * (a * 1.7).cos() + p * 0.05);
                let (x, y) = punto_arco_vinilo(cx, cy, radio, a);
                let largo = diametro * (0.10 + 0.22 * s);
                ui.p.line((x - largo, y - largo * perfil.brillo), (x + largo, y + largo * perfil.brillo),
                    1.0 + p * 1.5, tono.with_alpha(0.13 + s * 0.12));
            }
        }
    }
}



struct LineaCantada {
    indice: usize,
    por_palabra: bool,
    palabras: Vec<String>,
    edades: Vec<Option<f32>>,
}

fn pistas_letra(linea: &moon_core::lyrics::Line, posicion: Duration, indice: usize) -> LineaCantada {
    let edad = |tiempo| posicion.checked_sub(tiempo).map(|edad| edad.as_secs_f32());
    let (palabras, edades) = if linea.words.is_empty() {
        linea.text.split_whitespace().map(|p| (p.to_string(), edad(linea.at))).unzip()
    } else {
        // 2026-12-30: hay letras con un tiempo por SÍLABA («me», «mo», «ria»); cada una salía como si fuera una palabra.
        // Se juntan las que van pegadas; en japonés o chino no hay espacios, y ahí cada marca sigue sola.
        let de_palabra = |c: char| (c.is_alphanumeric() || matches!(c, '\'' | '’' | '-')) && c < '\u{2e80}';
        let mut anterior = 0;
        let mut juntas: Vec<(String, Option<f32>)> = Vec::new();
        for marca in &linea.words {
            let Some(trozo) = linea.text.get(anterior..marca.end) else { continue };
            let pegada = linea.text[..anterior].chars().next_back().is_some_and(de_palabra)
                && trozo.chars().next().is_some_and(de_palabra);
            anterior = marca.end;
            let texto = trozo.trim();
            match juntas.last_mut() {
                Some((palabra, _)) if pegada => palabra.push_str(texto),
                _ if texto.is_empty() => {}
                _ => juntas.push((texto.to_string(), edad(marca.at))),
            }
        }
        juntas.into_iter().unzip()
    };
    LineaCantada { indice, por_palabra: !linea.words.is_empty(), palabras, edades }
}

fn linea_cantada(ui: &Ui, track: &crate::media::Track) -> Option<LineaCantada> {
    let view = ui.state.lyrics.as_ref()?;
    exportar_letra(track, &view.lines);
    let posicion = posicion_de_letra(track, Instant::now(), view.offset_ms)?;
    let indice = moon_core::lyrics::index_at(&view.lines, posicion)?;
    Some(pistas_letra(&view.lines[indice], posicion, indice))
}

/// Una palabra (o el grupo de palabras chicas que la acompaña) puesta en el cartel. x, y = su centro.
struct Pieza {
    texto: String,
    x: f32,
    y: f32,
    tam: f32,
    giro: f32,
    fila: usize,
    palabra: usize,
    chica: bool,
}

/// El color c con luz `l` y bien saturado (para letras sobre el fondo del álbum).
fn brillante(c: Color, l: f32) -> Color {
    let (h, s, _) = a_hsl(c);
    de_hsl(h, s.max(0.55), l)
}

#[cfg(test)]
mod pruebas_oido_letra {
    use super::*;

    #[test]
    fn cada_renglon_cambia_cuando_entra_la_voz() {
        // Renglón a los 10 s que en realidad entra a los 10.3; el de los 20 s entra a los 19.9.
        let a = Aprendida { global: 0, lineas: vec![(10_000, 300), (20_000, -100)] };
        assert_eq!(corregir_ms(10_300, &a), 10_000);
        assert_eq!(corregir_ms(19_900, &a), 20_000);
        assert_eq!(corregir_ms(5_000, &a), 4_700);
        assert_eq!(corregir_ms(30_000, &a), 30_100);
        // Sin renglones: solo lo de toda la canción.
        assert_eq!(corregir_ms(1_000, &Aprendida { global: 200, lineas: vec![] }), 800);
    }
}

#[cfg(test)]
mod pruebas_instante_letra {
    use super::*;
    use moon_core::lyrics::{Line, Word};

    #[test]
    fn palabras_en_su_marca_sin_animacion_de_entrada() {
        let ms = Duration::from_millis;
        let linea = Line { at: ms(900), text: "Á qué ritmo".into(),
            words: vec![Word { at: ms(1000), end: 2 }, Word { at: ms(1250), end: 7 },
                        Word { at: ms(1500), end: 13 }] };
        assert_eq!(pistas_letra(&linea, ms(999), 0).edades, vec![None, None, None]);
        assert_eq!(pistas_letra(&linea, ms(1250), 0).edades, vec![Some(0.25), Some(0.0), None]);
        assert_eq!(pistas_letra(&linea, ms(1000), 0).edades, vec![Some(0.0), None, None]);
    }

    #[test]
    fn las_silabas_se_juntan_en_su_palabra() {
        let linea = |texto: &str, fines: &[usize]| moon_core::lyrics::Line {
            at: Duration::from_secs(1), text: texto.into(),
            words: fines.iter().enumerate().map(|(i, &end)| moon_core::lyrics::Word { at: Duration::from_secs(1 + i as u64), end }).collect()
        };
        let pistas = pistas_letra(&linea("don't re-member me", &[3, 5, 9, 12, 15, 18]), Duration::from_secs(9), 0);
        assert_eq!(pistas.palabras, ["don't", "re-member", "me"]);
        assert_eq!(pistas.edades, [Some(8.0), Some(6.0), Some(3.0)], "cuenta desde su primera sílaba");
        let japones = pistas_letra(&linea("教えて", &[3, 6, 9]), Duration::from_secs(9), 0);
        assert_eq!(japones.palabras, ["教", "え", "て"]);
    }

    #[test]
    fn el_chat_no_ensena_las_marcas_del_modelo() {
        assert_eq!(sin_marcas("Tiene **52.0 °C**.\n## Datos\n* **RAM:** 7 GB\n  - `C:` libre"),
            "Tiene 52.0 °C.\nDatos\n• RAM: 7 GB\n  • C: libre");
    }

    #[test]
    fn una_linea_sin_tiempos_por_palabra_sale_completa() {
        let linea = Line { at: Duration::from_secs(1), text: "Tal cual".into(), words: vec![] };
        assert_eq!(pistas_letra(&linea, linea.at, 0).edades, vec![Some(0.0), Some(0.0)]);
    }
}

/// Arma la línea como cartel de tipografía (las referencias de Pinterest del usuario, 2026-12-17: «I WAS OUT OF MY
/// MIND», «MAKES IT HARD TO BREATHE»): las palabras grandes llenan filas justificadas al ancho de la caja y las
/// cortas (≤3 letras) van chiquitas junto a la siguiente, giradas 90° si `giradas`. En cajas anchas (arriba y abajo
/// del disco) caben más palabras por fila.
fn armar_cartel(ui: &mut Ui, caja: Rect, palabras: &[String], limite: usize, giradas: bool, peso: f32) -> Vec<Pieza> {
    let mayus: Vec<String> = palabras.iter().map(|p| p.to_uppercase()).collect();
    let total: usize = mayus.iter().map(|p| p.chars().count()).sum();
    let limite = if caja.w > caja.h * 2.2 { (total / 2 + 1).max(limite + 6) } else { limite };
    // fichas: (chicas, grande)
    let mut fichas: Vec<(Vec<usize>, usize)> = Vec::new();
    let mut chicas: Vec<usize> = Vec::new();
    for (k, p) in mayus.iter().enumerate() {
        if p.chars().count() <= 3 && k + 1 < mayus.len() {
            chicas.push(k);
        } else {
            fichas.push((std::mem::take(&mut chicas), k));
        }
    }
    let mut filas: Vec<Vec<(Vec<usize>, usize)>> = vec![Vec::new()];
    let mut letras = 0;
    for f in fichas {
        let n = mayus[f.1].chars().count();
        if letras + n > limite && !filas.last().is_some_and(Vec::is_empty) {
            filas.push(Vec::new());
            letras = 0;
        }
        letras += n;
        if let Some(fila) = filas.last_mut() {
            fila.push(f);
        }
    }
    let st = TextStyle::new(100.0).weight(peso);
    let st_chica = TextStyle::new(100.0).weight(peso.min(800.0));
    let hueco = 7.0;
    // ancho de cada fila a tamaño 100
    let mut medidas: Vec<(f32, Vec<(f32, f32)>)> = Vec::new(); // (ancho fila, [(ancho chicas, ancho grande)])
    for fila in &filas {
        let mut ancho = 0.0;
        let mut partes = Vec::new();
        for (ch, g) in fila {
            let wg = ui.p.measure(&mayus[*g], st).0;
            let wc = if ch.is_empty() {
                0.0
            } else if giradas {
                100.0 * 0.34 * ch.len() as f32
            } else {
                let texto = ch.iter().map(|k| mayus[*k].as_str()).collect::<Vec<_>>().join(" ");
                ui.p.measure(&texto, st_chica).0 * 0.3
            };
            ancho += wg + wc + if wc > 0.0 { hueco * 0.5 } else { 0.0 } + hueco;
            partes.push((wc, wg));
        }
        medidas.push(((ancho - hueco).max(1.0), partes));
    }
    let tams: Vec<f32> = medidas.iter().map(|(a, _)| (caja.w / a * 100.0).min(170.0)).collect();
    let alto: f32 = tams.iter().map(|t| t * 0.86).sum();
    let f = (caja.h / alto.max(1.0)).min(1.0);
    let mut y = caja.center().1 - alto * f / 2.0;
    let mut piezas = Vec::new();
    for (fi, (fila, (ancho, partes))) in filas.iter().zip(&medidas).enumerate() {
        let tam = tams[fi] * f;
        let k = tam / 100.0;
        let alto_fila = tams[fi] * 0.86 * f;
        let mut x = caja.center().0 - ancho * k / 2.0;
        let yc = y + alto_fila / 2.0;
        for ((ch, g), (wc, wg)) in fila.iter().zip(partes) {
            if !ch.is_empty() {
                if giradas {
                    // columnas de palabras chicas giradas, una por palabra (como «TOLD ME» / «SOMEBODY»)
                    for (m, c) in ch.iter().enumerate() {
                        let largo = ui.p.measure(&mayus[*c], st_chica).0;
                        let t_ch = (tam * 0.3).min(alto_fila * 0.95 / largo.max(1.0) * 100.0);
                        piezas.push(Pieza { texto: mayus[*c].clone(), x: x + (m as f32 + 0.5) * wc * k / ch.len() as f32,
                                            y: yc, tam: t_ch, giro: -90.0, fila: fi, palabra: *c, chica: true });
                    }
                } else {
                    let texto = ch.iter().map(|c| mayus[*c].as_str()).collect::<Vec<_>>().join(" ");
                    piezas.push(Pieza { texto, x: x + wc * k / 2.0, y: yc - tam * 0.18, tam: tam * 0.3, giro: 0.0,
                                        fila: fi, palabra: ch[0], chica: true });
                }
                x += wc * k + hueco * 0.5 * k;
            }
            piezas.push(Pieza { texto: mayus[*g].clone(), x: x + wg * k / 2.0, y: yc, tam, giro: 0.0, fila: fi,
                                palabra: *g, chica: false });
            x += wg * k + hueco * k;
        }
        y += alto_fila;
    }
    piezas
}

/// Pinta un texto centrado en (x, y), girado `giro` grados.
fn texto_en(ui: &mut Ui, texto: &str, x: f32, y: f32, tam: f32, peso: f32, giro: f32, color: Color) {
    let st = TextStyle::new(tam).weight(peso).center();
    let ancho = ui.p.measure(texto, st).0 + tam;
    let caja = Rect::new(x - ancho / 2.0, y - tam * 0.62, ancho, tam * 1.3);
    let texto = texto.to_string();
    if giro.abs() < 0.01 {
        ui.p.text(&texto, caja, st, color);
    } else {
        ui.p.rotated(giro, x, y, |p| p.text(&texto, caja, st, color));
    }
}

/// La línea que se canta como tipografía cinética según el género (las referencias del usuario):
/// rap = bloque con chicas giradas y una palabra de color; pop = cartel de colores; rock = letras dibujadas a mano que
/// tiemblan cuadro por cuadro; electrónica = la palabra repetida y recortada sobre un bloque de color; tranquila = una
/// palabra gigante que brilla con cortes de video; balada e indie = pincel con una raya. Cada palabra entra (grande a
/// su tamaño) cuando se canta y todo late con el golpe; las que faltan se ven apenas.
#[allow(clippy::too_many_arguments)]
fn letra_cinetica(
    ui: &mut Ui, caja: Rect, palabras: &[String], edades: &[Option<f32>], estilo: &str, semilla: u32, colores: [Color; 4],
    acento: Color,
) {
    if palabras.is_empty() || !edades.iter().any(Option::is_some) || caja.w < 60.0 || caja.h < 40.0 {
        return;
    }
    let azar = |k: u32| ((semilla.rotate_left(k * 7) % 1000) as f32) / 1000.0;
    let golpe = crate::modules::motion::sound(ui.state.spectrum).beat.clamp(0.0, 1.0);
    let late = 1.0 + 0.06 * golpe;
    let entra = |k: usize| -> (f32, f32) {
        match edades.get(k).copied().flatten() {
            Some(edad) => (1.0, 1.0 + 0.18 * (1.0 - ease(edad / 0.16))),
            _ => (0.0, 1.0),
        }
    };

    let blanco = Color::rgba(1.0, 1.0, 1.0, 1.0);
    let cuadro = (tiempo() * 8.0) as u32; // "cuadro por cuadro": 8 dibujos por segundo
    let ruido = |a: u32, b: u32| ((a.wrapping_mul(73_856_093) ^ b.wrapping_mul(19_349_663) ^ semilla) % 1000) as f32 / 1000.0 - 0.5;
    let actual = edades.iter().rposition(Option::is_some).unwrap_or(0);
    let linea_visible = palabras.iter().zip(edades)
        .filter_map(|(texto, edad)| edad.map(|_| texto.as_str())).collect::<Vec<_>>().join(" ");
    let op = ui.p.opacity;
    match estilo {
        "repetido" => {
            let palabra = palabras[actual].to_uppercase();
            let n = palabra.chars().count();
            let cola: String = if n > 4 { palabra.chars().skip(n - 3).collect() } else { palabra.clone() };
            let st = TextStyle::new(100.0).weight(800.0);
            let tam = (caja.w * 0.88 / ui.p.measure(&palabra, st).0.max(1.0) * 100.0).min(caja.h / 3.4).min(190.0) * late;
            let (x, y) = caja.center();
            let alto = tam * 0.9 * 3.0 + tam * 0.7;
            let fondo = brillante(colores[(azar(1) * 4.0) as usize % 4], 0.5);
            ui.p.rect(Rect::new(caja.x, y - alto / 2.0, caja.w, alto), 6.0, fondo.with_alpha(0.92 * op));
            let tinta = Color::rgba(0.06, 0.06, 0.07, 1.0);
            for (m, txt) in [&cola, &palabra, &cola].into_iter().enumerate() {
                texto_en(ui, txt, x, y + (m as f32 - 1.0) * tam * 0.9, tam, 800.0, 0.0, tinta);
            }
            let linea = linea_visible.to_uppercase();
            texto_en(ui, &linea, x, y - alto / 2.0 + 14.0, 12.0, 600.0, 0.0, tinta);
            texto_en(ui, &linea, x, y + alto / 2.0 - 14.0, 12.0, 600.0, 0.0, tinta);
        }
        "circulo" => {
            let palabra = palabras[actual].to_uppercase();
            let st = TextStyle::new(100.0).weight(900.0);
            let (_, crece) = entra(actual);
            let tam = (caja.w * 0.92 / ui.p.measure(&palabra, st).0.max(1.0) * 100.0).min(caja.h * 0.8).min(230.0)
                * late * crece;
            let (x, y) = caja.center();
            let brillo = brillante(acento, 0.62);
            for (r, a) in [(9.0_f32, 0.07_f32), (5.0, 0.12), (2.5, 0.22)] {
                for d in 0..8 {
                    let ang = d as f32 * std::f32::consts::TAU / 8.0;
                    texto_en(ui, &palabra, x + ang.cos() * r, y + ang.sin() * r, tam, 900.0, 0.0, brillo.with_alpha(a));
                }
            }
            texto_en(ui, &palabra, x, y, tam, 900.0, 0.0, blanco.mix(brillo, 0.15));
            // cortes de video: franjas que saltan 7 veces por segundo
            let ancho = ui.p.measure(&palabra, TextStyle::new(tam).weight(900.0)).0 + 30.0;
            let salto = (tiempo() * 7.0) as u32;
            for f in 0..4_u32 {
                let fy = y - tam * 0.45 + (ruido(salto, f) + 0.5) * tam * 0.9;
                let alto = 2.0 + 4.0 * (ruido(salto, f + 9) + 0.5);
                ui.p.rect(Rect::new(x - ancho / 2.0, fy, ancho, alto), 0.0, Color::rgba(0.0, 0.0, 0.0, 0.55 * op));
            }
            texto_en(ui, &linea_visible, x, y + tam * 0.62 + 16.0, 16.0, 500.0, 0.0, blanco.with_alpha(0.8));
        }
        _ => {
            let (limite, giradas, peso) = match estilo {
                "letras" => (6, false, 800.0),
                "diagonal" | "espejo" => (9, false, 450.0),
                "escalera" => (8, false, 850.0),
                _ => (7 + (azar(2) * 4.0) as usize, true, 900.0),
            };
            let piezas = armar_cartel(ui, caja, palabras, limite, giradas, peso);
            let larga = (0..palabras.len()).max_by_key(|k| palabras[*k].chars().count()).unwrap_or(0);
            let corrimiento = (azar(3) * 4.0) as usize;
            for pz in &piezas {
                let (alfa, crece) = entra(pz.palabra);
                if alfa == 0.0 {
                    continue;
                }
                let tam = pz.tam * crece * late;
                ui.p.opacity = op * alfa;
                match estilo {
                    "letras" => {
                        // dibujado a mano: tres trazos que tiemblan cuadro por cuadro y rayones encima
                        for m in 0..3_u32 {
                            let dx = ruido(cuadro, m * 3 + pz.palabra as u32) * 6.0;
                            let dy = ruido(cuadro, m * 5 + 1 + pz.palabra as u32) * 6.0;
                            let giro = ruido(cuadro, m * 7 + 2 + pz.palabra as u32) * 7.0;
                            let a = if m == 2 { 0.95 } else { 0.4 };
                            texto_en(ui, &pz.texto, pz.x + dx, pz.y + dy, tam, peso, pz.giro + giro, blanco.with_alpha(a));
                        }
                        let ancho = ui.p.measure(&pz.texto, TextStyle::new(tam).weight(peso)).0;
                        for m in 0..2_u32 {
                            let y1 = pz.y + ruido(cuadro, 40 + m) * tam * 0.7;
                            let y2 = pz.y + ruido(cuadro, 50 + m) * tam * 0.7;
                            ui.p.line((pz.x - ancho * 0.55, y1), (pz.x + ancho * 0.55, y2), 1.4, blanco.with_alpha(0.5 * op * alfa));
                        }
                    }
                    "diagonal" | "espejo" => {
                        let tinta = brillante(colores[(1 + corrimiento) % 4], 0.62);
                        let dx = ruido(cuadro / 2, pz.palabra as u32) * 2.5;
                        texto_en(ui, &pz.texto, pz.x + dx, pz.y, tam, peso, pz.giro + ruido(cuadro / 2, 7) * 3.0, tinta);
                        if pz.palabra == actual && !pz.chica {
                            let ancho = ui.p.measure(&pz.texto, TextStyle::new(tam).weight(peso)).0;
                            ui.p.line((pz.x - ancho * 0.6, pz.y + tam * 0.04), (pz.x + ancho * 0.6, pz.y - tam * 0.02),
                                      2.0, blanco.with_alpha(0.85 * op * alfa));
                        }
                    }
                    "escalera" => {
                        let tinta = if pz.chica {
                            brillante(colores[(corrimiento + 2) % 4], 0.66)
                        } else {
                            brillante(colores[(pz.fila + corrimiento) % 4], 0.58)
                        };
                        texto_en(ui, &pz.texto, pz.x + 2.0, pz.y + 3.0, tam, peso, pz.giro, Color::rgba(0.0, 0.0, 0.0, 0.35));
                        texto_en(ui, &pz.texto, pz.x, pz.y, tam, peso, pz.giro, tinta);
                    }
                    _ => {
                        let tinta = if pz.palabra == larga && !pz.chica { brillante(acento, 0.55) } else { blanco };
                        texto_en(ui, &pz.texto, pz.x + 2.0, pz.y + 3.0, tam, peso, pz.giro, Color::rgba(0.0, 0.0, 0.0, 0.35));
                        texto_en(ui, &pz.texto, pz.x, pz.y, tam, peso, pz.giro, tinta);
                    }
                }
            }
        }
    }
    ui.p.opacity = op;
}

/// La letra se dibuja alrededor del vinilo y encuentra una franja libre si aparece la cola.
#[allow(clippy::too_many_arguments)]
fn anillo_letra(ui: &mut Ui, cx: f32, cy: f32, radio: f32, medio: f32, alto: f32,
    acento: Color, cola: bool) {
    // 2026-12-18: las favoritas traen la letra dentro de su edit (video de fondo): aquí no se dibuja otra encima.
    if edit_sonando() || luna_motor::abierta() {
        return;
    }
    let Some(track) = ui.state.media.clone() else { return };
    let Some(linea) = linea_cantada(ui, &track) else { return };
    let Some(edad) = linea.edades.iter().rev().flatten().next().copied() else { return };
    let indice = linea.indice;
    let perfil = perfil_musical(ui);
    let estilo = estilo_de(&track.title, &track.artist);
    let semilla = semilla_pista(&track);
    let acento = acento.mix(perfil.tono, 0.55);
    let colores = colores_actuales(ui);
    // los 4 lugares alrededor del disco
    let margen = 40.0;
    let arriba = (cy - alto / 2.0 + 120.0).max(cy - radio - 260.0);
    // Con el reproductor de Sona, abajo está su barra y arriba su buscador: la letra quedaba tapada (2026-12-30).
    let abajo = if luna_motor::propio() { ALTO_BARRA_SONA } else { 40.0 };
    let lugares = [
        Rect::new(cx - medio + margen, cy - 300.0, medio - radio - margen - 70.0, 600.0),
        Rect::new(cx - medio + 140.0, arriba, 2.0 * medio - 280.0, cy - radio - 30.0 - arriba),
        Rect::new(cx + radio + 70.0, cy - 300.0, medio - radio - margen - 70.0, 600.0),
        Rect::new(cx - medio + 140.0, cy + radio + 30.0, 2.0 * medio - 280.0, (alto / 2.0 - abajo) - (radio + 30.0)),
    ];
    let lugares: Vec<Rect> = lugares.into_iter().filter(|l| l.w >= 72.0 && l.h >= 86.0).collect();
    if lugares.is_empty() {
        return;
    }
    let elegido = if cola && luna_motor::propio() {
        // A los lados del aro de portadas.
        let ancho = medio - (radio + 78.0 + 59.0) - margen - 20.0;
        let x = if (indice * perfil.recorrido + semilla as usize) % 2 == 0 { cx - medio + margen } else { cx + medio - margen - ancho };
        Rect::new(x, cy - 220.0, ancho, 440.0)
    } else if cola {
        // Fuera del aro de portadas y de sus acciones, también cuando la letra sigue sonando.
        let banda = (alto / 2.0 - radio - 78.0 - 59.0).max(40.0);
        Rect::new(cx - medio * 0.65, cy - alto / 2.0 + 10.0, medio * 1.3, banda)
    } else {
        lugares[(indice * perfil.recorrido + semilla as usize) % lugares.len()]
    };
    let lugar = if elegido.w >= 72.0 && elegido.h >= 46.0 { elegido }
        else { lugares.into_iter().max_by(|a, b| (a.w.max(0.0) * a.h.max(0.0))
                .total_cmp(&(b.w.max(0.0) * b.h.max(0.0)))).unwrap_or(elegido) };
    // La palabra en curso da un acento al borde del vinilo. Solo pinta; nunca registra clics ni rueda.
    let (lx, ly) = lugar.center();
    let direccion = (lx - cx).atan2(cy - ly);
    let entrada = (-edad / 0.24).exp();
    let fuerza = 0.14 + 0.27 * entrada + 0.13 * perfil.pulso;
    ui.p.arc(cx, cy, radio + 7.0, direccion - 0.42, 0.84, 1.5 + 2.5 * entrada,
        brillante(acento, 0.68).with_alpha(fuerza));
    if !luna_letra_estilos::dibujar(ui, lugar, &linea, &estilo, perfil, acento, luna_vitrina::letra_elegida()) {
        letra_cinetica(ui, lugar, &linea.palabras, &linea.edades, &estilo, semilla, colores, acento);
    }
}

/// Lo que ocupan abajo la barra del reproductor de Sona y su aire.
const ALTO_BARRA_SONA: f32 = 130.0;

/// El punto del aro de radio `radio` en el ángulo `angulo` (0 = arriba, a favor del reloj).
fn punto_arco_vinilo(cx: f32, cy: f32, radio: f32, angulo: f32) -> (f32, f32) {
    (cx + angulo.sin() * radio, cy - angulo.cos() * radio)
}

fn zonas_vinilo(cx: f32, cy: f32, radio: f32) -> [Rect; 3] {
    [(0.95, 0.30), (0.75, 0.64), (0.40, 0.91)].map(|(ancho, alto)|
        Rect::new(cx - ancho * radio, cy - alto * radio, ancho * 2.0 * radio, alto * 2.0 * radio))
}

#[cfg(test)]
mod pruebas_vinilo_click {
    use super::*;

    #[test]
    fn el_estado_de_reproduccion_decide_las_capas_visuales() {
        let mut pista = crate::media::Track::default();
        assert!(!suena_vinilo(None));
        assert!(!suena_vinilo(Some(&pista)));
        pista.playing = true;
        assert!(suena_vinilo(Some(&pista)));
    }

    #[test]
    fn la_zona_del_disco_queda_en_el_centro_y_no_alcanza_las_letras() {
        let zonas = zonas_vinilo(0.0, 0.0, 300.0);
        assert!(zonas.iter().any(|r| r.contains(270.0, 0.0)));
        assert!(zonas.iter().any(|r| r.contains(0.0, 265.0)));
        assert!(zonas.iter().all(|r| !r.contains(240.0, 240.0) && !r.contains(0.0, -327.0)));
    }
}

fn dibujar_vinilo(ui: &mut Ui, cx: f32, cy: f32, medio: f32, alto: f32) {
    std::hint::black_box("musica_vinilo_pausa_independiente_v5");
    std::hint::black_box("musica_vinilo_limpio_v4");
    let salto = saltando();
    let pista_real = ui.state.media.clone();
    let sonando = suena_vinilo(pista_real.as_ref());
    let track = pista_real.as_ref().filter(|_| !salto);
    let opciones = opciones_vinilo();
    let abierta = opciones && FILA_ABIERTA.load(std::sync::atomic::Ordering::Relaxed);
    let p = suave_en("fila", if abierta { 1.0 } else { 0.0 }, 140.0);
    let radio = 300.0;
    let orbita = radio + 78.0;
    let blanco = Color::rgba(1.0, 1.0, 1.0, 1.0);
    if abierta && p > 0.3 {
        ui.scroll(
            Rect::new(cx - orbita - 70.0, cy - orbita - 70.0, (orbita + 70.0) * 2.0, (orbita + 70.0) * 2.0),
            Action::LunaWidget(Accion::GirarVinilo(0)),
        );
    }
    // 2026-12-18 ("que el disco interactúe con los edits"): con el edit de fondo, el disco tiembla con cada golpe
    // del edit y se le enciende un aro de su color (los golpes vienen del .json que Luna dejó junto al video).
    let reaccion = track.filter(|_| edit_sonando() && sonando).and_then(|t| {
        let pos = posicion_reproduccion(t, Instant::now())?.as_secs_f32();
        luna_letra_motion::reaccion(&t.title, &t.artist, pos).map(|(e, c)| (e, c, pos))
    });
    let (dx, dy) = match reaccion {
        Some((e, _, pos)) => {
            let k = (pos * 60.0) as u32;
            let d = (e * 6.0).min(8.0);
            let ruido = |s: u32| (k.wrapping_mul(2_654_435_761).wrapping_add(s.wrapping_mul(40_503)) >> 16 & 0xFF) as f32
                / 255.0 - 0.5;
            (cx + ruido(1) * 2.0 * d, cy + ruido(2) * 2.0 * d)
        }
        None => (cx, cy),
    };
    disco(ui, dx, dy, radio, giro_disco(sonando), pista_real.as_ref());
    if let Some((e, color, _)) = reaccion {
        let fuerza = e.min(1.0);
        for j in 0..4 {
            let jf = j as f32;
            ui.p.arc(dx, dy, radio + 4.0 + jf * 5.0 + e * 10.0, 0.0, std::f32::consts::TAU, 3.0,
                color.with_alpha((0.55 - jf * 0.12) * (0.25 + 0.75 * fuerza)));
        }
    }
    // Se registran antes de la línea de tiempo y los botones. Sus zonas tienen prioridad.
    let objetivo = Action::LunaWidget(Accion::OpcionesVinilo);
    for zona in zonas_vinilo(cx, cy, radio) {
        ui.click(zona, objetivo.clone());
    }
    if sonando {
        let (color, _) = notas_fuertes(ui);
        anillo_letra(ui, cx, cy, radio, medio, alto, color, abierta);
    }
    if !opciones {
        return;
    }

    // Con música: título arriba de la portada y controles abajo, dentro del disco.
    let opacidad = ui.p.opacity;
    ui.p.opacity = opacidad;
    let ancho = 300.0;
    let (titulo, artista) = track.map_or((if salto { "Cambiando canción…" } else { "" }, ""),
        |tr| (tr.title.as_str(), tr.artist.as_str()));
    let y_t = cy - 168.0;
    con_sombra(ui, titulo, Rect::new(cx - ancho / 2.0, y_t, ancho, 24.0),
               TextStyle::new(17.0).weight(700.0).center(), blanco);
    con_sombra(ui, artista, Rect::new(cx - ancho / 2.0, y_t + 24.0, ancho, 16.0),
               TextStyle::new(12.0).center(), blanco.with_alpha(0.7));
    if salto {
        ui.p.opacity = opacidad;
        return;
    }
    linea_de_tiempo(ui, Rect::new(cx - ancho / 2.0, cy + 112.0, ancho, 22.0));
    let fy = cy + 160.0;
    for (dx, icono, control, tam) in [
        (-58.0, icons::SKIP_PREVIOUS, crate::media::Control::Previous, 28.0),
        (0.0, if sonando { icons::PAUSE } else { icons::PLAY_ARROW }, crate::media::Control::PlayPause, 40.0),
        (58.0, icons::SKIP_NEXT, crate::media::Control::Next, 28.0),
    ] {
        let x = cx + dx;
        let b = Rect::new(x - 22.0, fy - 22.0, 44.0, 44.0);
        let sobre = ui.hovered(b);
        sombra_icono(ui, icono, x, fy, if sobre { tam + 4.0 } else { tam }, blanco);
        ui.click(b, Action::Media(control));
    }
    let cola_boton = Rect::new(cx - 168.0, fy + 30.0, 76.0, 30.0); // que «Cerrar cola» no toque la lupa
    let etiqueta_cola = if abierta { "Cerrar cola" } else { "Cola" };
    con_sombra(ui, etiqueta_cola, cola_boton, TextStyle::new(12.0).weight(650.0).center(), blanco);
    ui.click(cola_boton, Action::LunaWidget(Accion::Fila));
    boton_volumen(ui, Rect::new(cx - 15.0, fy + 30.0, ancho / 2.0 + 15.0, 30.0));
    luna_vitrina::engrane(ui, (cx - 38.0, fy + 45.0), 0.9);
    luna_vitrina::lupa(ui, (cx - 72.0, fy + 45.0), 0.9);
    if let Some(view) = ui.state.lyrics.as_ref() {
        let etiqueta = format!("Letra {:+} ms", view.offset_ms);
        con_sombra(ui, &etiqueta, Rect::new(cx - 40.0, fy + 68.0, 80.0, 22.0), TextStyle::new(11.0).center(), blanco);
        for (signo, dx, paso) in [("−", -70.0, -1), ("+", 46.0, 1)] {
            let boton = Rect::new(cx + dx, fy + 67.0, 24.0, 24.0);
            con_sombra(ui, signo, boton, TextStyle::new(17.0).center(), blanco);
            ui.click(boton, Action::LyricsOffset(paso));
        }
    }
    ui.p.opacity = opacidad;

    // Clic en la portada: alrededor, las que ya pasaron a la izquierda y las que faltan a la derecha; la ruedita gira
    // el aro (cada vuelta de la ruedita, una canción) y la que queda arriba es la que sigue de ese lado.
    let aparece = ((p - 0.3) / 0.7).clamp(0.0, 1.0);
    if !abierta || aparece <= 0.01 {
        return;
    }
    ui.p.opacity = opacidad * aparece;
    let (anteriores, siguientes) = recorrido_vinilo(ui);
    let giro = GIRO_VINILO.lock().map(|mut giro| {
        *giro = (*giro).clamp(-(anteriores.len() as i32), siguientes.len() as i32);
        *giro
    }).unwrap_or(0);
    let giro_visto = suave("giro_vinilo", giro as f32);
    // "las canciones deben rodear todo el disco" (2026-12-17): repartidas en la vuelta completa (hasta 16 lugares);
    // las pasadas antes y las que faltan después, en el sentido del reloj; si son más de 15, la ruedita va
    // enseñando las demás.
    let total = anteriores.len() + siguientes.len();
    let lugares = (total + 1).clamp(2, 16);
    let paso = std::f32::consts::TAU / lugares as f32;
    let lleno = total < 16;
    let medio = if lleno { (siguientes.len() as f32 - anteriores.len() as f32) / 2.0 } else { 0.0 };
    if anteriores.is_empty() && siguientes.is_empty() {
        con_sombra(ui, "Todavía no hay canciones en el historial ni en la fila",
                   Rect::new(cx - 220.0, cy - orbita - 30.0, 440.0, 22.0), TextStyle::new(14.0).center(), blanco);
    }
    let aro = anteriores.iter().enumerate().map(|(i, (titulo, artista, imagen))| {
        (-(i as i32 + 1), titulo, artista, "", imagen.clone())
    }).chain(siguientes.iter().enumerate().map(|(i, (titulo, artista, _, portada))| {
        (i as i32 + 1, titulo, artista, portada.as_str(), None)
    }));
    for (distancia, titulo, artista, portada, imagen) in aro {
        let a = angulo_aro(distancia as f32 - medio - giro_visto, paso, lleno);
        let visible = if lleno { 1.0 } else { ((std::f32::consts::PI - a.abs()) / (paso * 0.6)).clamp(0.0, 1.0) };
        if visible <= 0.0 {
            continue;
        }
        let o = radio + (orbita - radio) * aparece;
        let (px, py) = punto_arco_vinilo(cx, cy, o, a);
        let lado = 64.0;
        let foto = Rect::new(px - lado / 2.0, py - lado / 2.0, lado, lado);
        let op = ui.p.opacity;
        ui.p.opacity = op * visible;
        let sobre = ui.hovered(foto);
        let clave = crate::state::image_key(&format!("luna_arco:{titulo}:{artista}:{portada}"));
        let img = imagen.or_else(|| portada_de(portada));
        ui.p.rotated(a.to_degrees(), px, py, |pinta| {
            let f = if sobre { foto.inset(-5.0) } else { foto };
            pinta.rect(Rect::new(f.x + 2.0, f.y + 4.0, f.w, f.h), 8.0, Color::rgba(0.0, 0.0, 0.0, 0.4));
            match &img {
                Some(img) => pinta.image(clave, img, f, 8.0),
                None => {
                    let (x, y) = f.center();
                    pinta.circle(x, y, f.w / 2.0, Color::rgba(0.05, 0.05, 0.06, 0.95));
                    pinta.arc(x, y, f.w * 0.36, 0.0, std::f32::consts::TAU, 0.8, blanco.with_alpha(0.12));
                    pinta.circle(x, y, f.w * 0.16, Color::rgba(1.0, 1.0, 1.0, 0.85));
                }
            }
        });
        let t_corto: String = titulo.chars().take(18).collect();
        let (tx, ty) = punto_arco_vinilo(cx, cy, o + 58.0, a);
        con_sombra(ui, &t_corto, Rect::new(tx - 60.0, ty - 8.0, 120.0, 16.0),
                   TextStyle::new(11.0).weight(650.0).center(), blanco);
        ui.p.opacity = op;
        if visible > 0.5 {
            // Atrás: la primera tecla "anterior" solo regresa al inicio de la que suena.
            let salto = if distancia > 0 { distancia } else { distancia - 1 };
            let silenciado = ui.state.volume.is_some_and(|v| v.muted);
            ui.click(foto, Action::LunaWidget(Accion::SaltarA(salto, titulo.to_string(), artista.to_string(), silenciado)));
        }
    }
    ui.p.opacity = opacidad;
}

/// Ángulo de una canción del aro (0 = arriba, en el sentido del reloj). Con el aro lleno da la vuelta (la ruedita lo
/// gira sin que ninguna desaparezca); si no, las de más allá de abajo se esconden.
fn angulo_aro(lugar: f32, paso: f32, lleno: bool) -> f32 {
    let a = lugar * paso;
    if lleno {
        (a + std::f32::consts::PI).rem_euclid(std::f32::consts::TAU) - std::f32::consts::PI
    } else {
        a
    }
}

/// ¿Es una canción de verdad? Apple Music da «Sin reproducción» de título cuando no suena nada (salía en el aro).
fn titulo_real(titulo: &str) -> bool {
    let t = titulo.trim().to_lowercase();
    !t.is_empty() && !matches!(t.as_str(), "sin reproducción" | "sin reproduccion" | "not playing" | "nothing playing"
        | "no se está reproduciendo nada")
}

/// Texto blanco con su sombra (se lee sobre el video sin fondo).
fn con_sombra(ui: &mut Ui, texto: &str, r: Rect, st: TextStyle, c: Color) {
    ui.p.text(texto, Rect::new(r.x + 1.0, r.y + 1.5, r.w, r.h), st, Color::rgba(0.0, 0.0, 0.0, 0.55 * c.a));
    ui.p.text(texto, r, st, c);
}

fn sombra_icono(ui: &mut Ui, icono: char, x: f32, y: f32, tam: f32, c: Color) {
    ui.p.icon(icono, x + 1.0, y + 1.5, tam, 1.0, Color::rgba(0.0, 0.0, 0.0, 0.5 * c.a));
    ui.p.icon(icono, x, y, tam, 1.0, c);
}

/// La portada que Luna bajó para una canción (catalogo.json, clave "título\tartista" en minúsculas), o vacío.
fn ruta_en_catalogo(titulo: &str, artista: &str) -> String {
    static CAT: Mutex<Option<(Instant, serde_json::Value)>> = Mutex::new(None);
    let Ok(mut cat) = CAT.lock() else { return String::new() };
    if cat.as_ref().is_none_or(|(t, _)| t.elapsed() > Duration::from_secs(5)) {
        let ruta = std::env::var_os("LOCALAPPDATA").map(|d| PathBuf::from(d).join("Luna").join("catalogo.json"));
        let v = ruta.and_then(|r| std::fs::read(r).ok())
            .and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or(serde_json::Value::Null);
        *cat = Some((Instant::now(), v));
    }
    let clave = format!("{}\t{}", titulo, artista.split(" — ").next().unwrap_or("").trim()).to_lowercase();
    cat.as_ref().and_then(|(_, v)| v.get(&clave)?.get("portada")?.as_str().map(str::to_string)).unwrap_or_default()
}

/// El vinilo: negro con surcos y brillos que giran, la portada redonda de etiqueta y el hoyo del centro.
/// 2026-12-19 (prueba con video): Apple Music avisa el título nuevo ANTES de cambiar su imagen, y Moon se quedaba
/// con la portada de la canción anterior toda la canción (ZZ Top en el disco mientras sonaba Banda MS). Primero va
/// la portada del catálogo de Luna (es por título y artista: no se puede equivocar de canción); la de Windows solo
/// si el catálogo no la tiene.
fn portada_actual(track: &crate::media::Track) -> Option<Arc<moon_shell::icons::IconImage>> {
    portada_catalogo(track).or_else(|| portada_windows_fresca(track))
}

/// La de Windows, salvo que sea la MISMA imagen que tenía la canción anterior (Apple Music no la cambió todavía):
/// entonces nada (el disco sin etiqueta) hasta que Luna baje la del catálogo.
fn portada_windows_fresca(track: &crate::media::Track) -> Option<Arc<moon_shell::icons::IconImage>> {
    // (clave de la canción, huella de su imagen) de la actual y de la anterior
    static VISTAS: Mutex<(Option<(String, u64)>, Option<(String, u64)>)> = Mutex::new((None, None));
    let imagen = track.artwork.clone()?;
    let huella = {
        use std::hash::{Hash, Hasher};
        let mut h = std::collections::hash_map::DefaultHasher::new();
        (imagen.width, imagen.height).hash(&mut h);
        imagen.bgra.iter().step_by(97).for_each(|b| b.hash(&mut h));
        h.finish()
    };
    let clave = format!("{}\t{}", track.title, track.artist).to_lowercase();
    let mut vistas = VISTAS.lock().ok()?;
    if vistas.0.as_ref().is_none_or(|(c, _)| *c != clave) {
        let anterior = vistas.0.take();
        *vistas = (Some((clave.clone(), huella)), anterior);
    } else if let Some(actual) = vistas.0.as_mut() {
        actual.1 = huella;
    }
    let vieja = vistas.1.as_ref().is_some_and(|(c, h)| *c != clave && *h == huella);
    (!vieja).then_some(imagen)
}

fn portada_catalogo(track: &crate::media::Track) -> Option<Arc<moon_shell::icons::IconImage>> {
    static CACHE: Mutex<Option<(String, Instant, String)>> = Mutex::new(None);
    let mut cache_lock = CACHE.lock().ok()?;

    let clave = format!("{}\t{}", track.title, track.artist.split(" — ").next().unwrap_or("").trim()).to_lowercase();

    if let Some((cached_key, timestamp, path)) = &*cache_lock {
        if cached_key == &clave && timestamp.elapsed() < Duration::from_secs(2) {
            return portada_de(path);
        }
    }

    let mut path_buf = PathBuf::new();
    if let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") {
        path_buf = PathBuf::from(local_app_data).join("Luna").join("catalogo.json");
    }

    let mut ruta_final = String::new();
    if let Ok(data) = std::fs::read(&path_buf) {
        if let Ok(v) = serde_json::from_slice::<serde_json::Value>(&data) {
            if let Some(obj) = v.get(&clave).and_then(|v| v.get("portada")) {
                if let Some(s) = obj.as_str() {
                    ruta_final = s.to_string();
                }
            }
        }
    }

    *cache_lock = Some((clave, Instant::now(), ruta_final.clone()));
    portada_de(&ruta_final)
}

/// La portada va en el centro del disco y gira con él (antes iba corrida a un lado y quieta).
fn etiqueta_vinilo(cx: f32, cy: f32, radio: f32) -> Rect {
    let etiqueta = radio * 0.31;
    Rect::new(cx - etiqueta, cy - etiqueta, etiqueta * 2.0, etiqueta * 2.0)
}


fn disco(ui: &mut Ui, cx: f32, cy: f32, radio: f32, angulo: f32, track: Option<&crate::media::Track>) {
    let blanco = Color::rgba(1.0, 1.0, 1.0, 1.0);
    ui.p.circle(cx + 3.0, cy + 6.0, radio, Color::rgba(0.0, 0.0, 0.0, 0.35));
    ui.p.circle(cx, cy, radio, Color::rgba(0.05, 0.05, 0.06, 0.55));
    for k in 0..10 {
        ui.p.arc(cx, cy, radio * (0.42 + k as f32 * 0.056), 0.0, std::f32::consts::TAU, 0.8, blanco.with_alpha(0.06));
    }
    // Brillos finos y sutiles (antes se veían como manchas).
    for base in [0.0, std::f32::consts::PI] {
        for (k, a) in [(0.6_f32, 0.035_f32), (0.75, 0.05), (0.9, 0.03)] {
            ui.p.arc(cx, cy, radio * k, angulo + base, 0.5, 1.5, blanco.with_alpha(a * 2.0));
        }
    }
    let r_et = etiqueta_vinilo(cx, cy, radio);
    let etiqueta = r_et.w / 2.0;
    if let Some(tr) = track
        && let Some(art) = portada_actual(tr)
    {
        let clave = crate::state::image_key(&format!("luna_disco:{}:{}:{}", tr.title, tr.artist, art.width));
        ui.p.rotated(angulo.to_degrees(), cx, cy, |pinta| pinta.image(clave, &art, r_et, etiqueta));
    } else {
        ui.p.circle(cx, cy, etiqueta, ui.pal.primary);
    }
    ui.p.circle(cx, cy, radio * 0.03, Color::rgba(0.05, 0.05, 0.06, 0.9));
}

/// El ángulo del disco (radianes): avanza solo mientras suena.
fn giro_disco(sonando: bool) -> f32 {
    static GIRO: OnceLock<Mutex<(f32, Option<Instant>)>> = OnceLock::new();
    let g = GIRO.get_or_init(|| Mutex::new((0.0, None)));
    let Ok(mut g) = g.lock() else { return 0.0 };
    let ahora = Instant::now();
    if sonando && let Some(antes) = g.1 {
        g.0 = (g.0 + ahora.duration_since(antes).as_secs_f32() * 1.4) % std::f32::consts::TAU;
    }
    g.1 = Some(ahora);
    g.0
}

/// Tiempo transcurrido | barra que se arrastra | lo que falta.
/// La de la barra musical.
fn tiempo_barra(ui: &mut Ui, f: Rect) {
    linea_de_tiempo(ui, f);
}

fn linea_de_tiempo(ui: &mut Ui, f: Rect) {
    let t = *ui.t;
    let pal = *ui.pal;
    let estilo = TextStyle::new(t.font.small).weight(600.0);
    let ancho_t = t.font.small * 3.4;
    let Some(track) = ui.state.media.clone() else { return };
    let Some(timeline) = track.timeline else { return };
    let total = timeline.duration.as_secs_f32();
    let barra = Rect::new(f.x + ancho_t + 6.0, f.y, f.w - ancho_t * 2.0 - 12.0, f.h);
    let Some(real) = posicion_reproduccion(&track, Instant::now()) else { return };
    let ahora = tiempo_visto(ui, &track, real.as_secs_f32().min(total), total, barra);
    ui.p.text(&min_seg(ahora), Rect::new(f.x, f.y, ancho_t, f.h), estilo, pal.on_surface.with_alpha(0.75));
    let resta = format!("-{}", min_seg(total - ahora));
    let (w, _) = ui.p.measure(&resta, estilo);
    ui.p.text(&resta, Rect::new(f.right() - w, f.y, w, f.h), estilo, pal.on_surface.with_alpha(0.75));
    let valor = if total > 0.0 { ahora / total } else { 0.0 };
    if luna_explorar::adelanta(&track) {
        barra_arrastrable(ui, barra, valor, crate::ui::Slider::MediaSeek);
    } else {
        let cy = barra.y + barra.h / 2.0;
        ui.p.rect(Rect::new(barra.x, cy - 3.0, barra.w, 6.0), 3.0, pal.on_surface.with_alpha(0.16));
        ui.p.rect(Rect::new(barra.x, cy - 3.0, (barra.w * valor).max(6.0), 6.0), 3.0, pal.primary);
    }
}

/// Lo que enseña la línea de tiempo (2026-12-17: "la línea del tiempo se traba al adelantar o atrasar, no se ve
/// fluido"): mientras se arrastra, donde está el mouse (antes seguía la posición de la app y brincaba); al soltar, el
/// punto pedido sigue corriendo hasta que la app reporta esa posición (unos segundos tarda Apple Music), sin regresar.
fn tiempo_visto(ui: &Ui, track: &crate::media::Track, reportado: f32, total: f32, barra: Rect) -> f32 {
    static BUSCADO: Mutex<Option<(String, f32, Instant)>> = Mutex::new(None);
    let clave = format!("{}\t{}", track.title, track.artist);
    let arrastrando = deslizando().lock().ok().and_then(|d| *d)
        .is_some_and(|(_, d)| d.slider == crate::ui::Slider::MediaSeek);
    let Ok(mut buscado) = BUSCADO.lock() else { return reportado };
    if arrastrando && let Some((px, _)) = ui.pointer && barra.w > 0.0 {
        let objetivo = ((px - barra.x) / barra.w).clamp(0.0, 1.0) * total;
        *buscado = Some((clave, objetivo, Instant::now()));
        return objetivo;
    }
    if let Some((k, objetivo, cuando)) = buscado.as_ref()
        && *k == clave
        && cuando.elapsed() < Duration::from_secs(5)
    {
        let esperado = (objetivo + if track.playing { cuando.elapsed().as_secs_f32() } else { 0.0 }).min(total);
        if (reportado - esperado).abs() > 1.2 {
            return esperado;
        }
    }
    *buscado = None;
    reportado
}

/// El volumen de Sona sale del mezclador: Moon lo lee aunque su aviso de volumen esté apagado (2026-12-23: sin eso, el
/// botón movía el volumen de toda la PC).
pub fn quiere_mezclador() -> bool {
    luna_motor::propio()
}

/// El volumen como botón: cerrado, la bocina en un círculo de vidrio; al apretarlo se abre la cápsula con la barra
/// (clic en la bocina = silencio) y se cierra al sacar el mouse. `zona` = hasta dónde puede crecer.
fn boton_volumen(ui: &mut Ui, zona: Rect) {
    let pal = *ui.pal;
    // El de Sona (el mismo del mezclador de Windows); si Windows todavía no la enlista, el general.
    let apple = luna_motor::suena_apple();
    let sona = ui.state.mixer.iter().find(|a| luna_motor::es_su_sonido(&a.path, apple)).map(|a| (a.id, a.level, a.muted));
    let maximo = ui.config.services.max_volume.max(0.01);
    let (valor, mudo, slider, silencio) = match (sona, ui.state.volume) {
        (Some((id, nivel, mudo)), _) => (nivel, mudo, crate::ui::Slider::App(id), Action::MixerMute(id)),
        // Nuestra Sona todavía no está en el mezclador (6 s como mucho): mover el de toda la PC sería otra cosa.
        (None, _) if luna_motor::propio() => {
            let lado = zona.h;
            return sombra_icono(ui, icons::VOLUME_UP, zona.x + lado / 2.0, zona.center().1, lado * 0.7, pal.on_surface.with_alpha(0.35));
        }
        (None, Some(v)) => (f32::from(v.percent) / 100.0 / maximo, v.muted, crate::ui::Slider::Volume, Action::ToggleMute),
        (None, None) => return,
    };
    let lado = zona.h;
    let cy = zona.center().1;
    let valor = if mudo { 0.0 } else { valor };
    let icono = if valor < 0.005 { icons::VOLUME_OFF } else { icons::VOLUME_UP };
    let capsula = Rect::new(zona.x, zona.y, zona.w.clamp(lado, 220.0), lado);
    let orden = std::sync::atomic::Ordering::Relaxed;
    let arrastrando = deslizando().lock().ok().and_then(|d| *d)
        .is_some_and(|(_, d)| d.slider == slider);
    if VOLUMEN_ABIERTO.load(orden) && !ui.hovered(capsula) && !arrastrando {
        VOLUMEN_ABIERTO.store(false, orden);
    }
    let p = suave("volumen", if VOLUMEN_ABIERTO.load(orden) { 1.0 } else { 0.0 });
    let caja = Rect::new(capsula.x, capsula.y, lado + (capsula.w - lado) * p, lado);
    let _ = caja; // sin fondo ("quítale el fondo a todo"): solo la bocina y, abierta, la barra
    let boton = Rect::new(capsula.x, capsula.y, lado, lado);
    let sobre = ui.hovered(boton);
    sombra_icono(ui, icono, boton.center().0, cy, lado * if sobre { 0.78 } else { 0.7 }, pal.on_surface);
    if p < 0.5 {
        ui.click(boton, Action::LunaWidget(Accion::Volumen));
        return;
    }
    ui.scroll(caja, sona.map_or(Action::VolumeStep(0), |(id, _, _)| Action::AppVolumeStep(id, 0)));
    ui.click(boton, silencio);
    let opacidad = ui.p.opacity;
    ui.p.opacity = opacidad * ((p - 0.5) * 2.0);
    let barra = Rect::new(boton.right() + 2.0, capsula.y, caja.right() - boton.right() - lado * 0.5, lado);
    if barra.w > 10.0 {
        barra_arrastrable(ui, barra, valor, slider);
    }
    ui.p.opacity = opacidad;
}

// ---------------------------------------------------------------- letra según el género

/// Lo que suena, para que la vigía de Luna averigüe su género (luna/genero.py):
/// "título\nartista\nálbum\ngéneros del reproductor".
fn ruta_cancion() -> PathBuf {
    carpeta().join("luna_cancion.txt")
}

/// Lo que Luna contestó: "título\tartista\testilo".
fn ruta_genero() -> PathBuf {
    carpeta().join("luna_genero.txt")
}

struct Genero {
    cancion: String,
    leido: Option<Instant>,
    estilo: String,
}

fn genero() -> &'static Mutex<Genero> {
    static G: OnceLock<Mutex<Genero>> = OnceLock::new();
    G.get_or_init(|| Mutex::new(Genero { cancion: String::new(), leido: None, estilo: String::new() }))
}

/// "pero si se usan programas como Apple Music, Spotify, el género y la letra lo tienen" (2026-12-17): el género
/// que el reproductor le manda a Windows con la canción (parche en media.rs). Apple Music lo manda; Spotify casi
/// nunca: entonces lo averigua Luna.
fn del_reproductor() -> &'static Mutex<(String, String)> {
    static R: OnceLock<Mutex<(String, String)>> = OnceLock::new();
    R.get_or_init(|| Mutex::new((String::new(), String::new())))
}

/// Lo llama media.rs al leer la canción.
pub fn genero_del_reproductor(titulo: &str, artista: &str, generos: &[String]) {
    if let Ok(mut r) = del_reproductor().lock() {
        *r = (format!("{titulo}\t{artista}"), generos.join(", "));
    }
}

/// El estilo de letra de un género escrito (en inglés o español, como lo mande el reproductor o Luna).
#[must_use]
pub fn estilo_por_genero(genero: &str) -> Option<&'static str> {
    let g = genero.to_lowercase();
    let tiene = |palabras: &[&str]| palabras.iter().any(|p| g.contains(p));
    if g.trim().is_empty() {
        None
    } else if tiene(&["rap", "hip", "trap", "reggaet", "regueton", "urbano", "drill", "grime"]) {
        Some("gigante")
    } else if tiene(&["electr", "edm", "house", "techno", "dance", "trance", "dubstep", "drum", "synth"]) {
        Some("repetido")
    } else if tiene(&["rock", "metal", "punk", "grunge", "hardcore", "emo"]) {
        Some("letras")
    } else if tiene(&["balad", "r&b", "rnb", "soul", "jazz", "blues", "bolero", "romant"]) {
        Some("diagonal")
    } else if tiene(&["lo-fi", "lofi", "acous", "acúst", "acust", "folk", "ambient", "classical", "clásic", "clasic",
                      "chill", "piano", "instrumental", "new age", "soundtrack", "tranquil", "reggae", "ska",
                      "dancehall", "dub", "singer"]) {
        Some("circulo")
    } else if tiene(&["indie", "alternat"]) {
        Some("espejo")
    } else if tiene(&["pop", "latin", "anime", "j-pop", "k-pop", "cumbia", "salsa", "bachata", "regional",
                      "mexican", "banda", "norteñ", "corrido", "grupero", "ranchera"]) {
        Some("escalera")
    } else {
        None
    }
}

/// El estilo de la letra para esta canción: el género del reproductor si lo mandó; si no, avisa a Luna (con lo que
/// sí sabe) y lee su respuesta cada segundo.
fn estilo_de(titulo: &str, artista: &str) -> String {
    let Ok(mut g) = genero().lock() else { return String::new() };
    let clave = format!("{titulo}\t{artista}");
    if g.cancion != clave {
        g.cancion = clave.clone();
        g.estilo.clear();
        g.leido = None;
        let generos = del_reproductor()
            .lock()
            .ok()
            .filter(|r| r.0 == clave)
            .map(|r| r.1.clone())
            .unwrap_or_default();
        if let Some(e) = estilo_por_genero(&generos) {
            g.estilo = e.to_string();
        }
    }
    if g.estilo.is_empty() && g.leido.is_none_or(|l| l.elapsed() >= Duration::from_secs(1)) {
        g.leido = Some(Instant::now());
        if let Ok(texto) = std::fs::read_to_string(ruta_genero()) {
            let partes: Vec<&str> = texto.trim_end().split('\t').collect();
            if partes.len() == 3 && format!("{}\t{}", partes[0], partes[1]) == clave {
                g.estilo = partes[2].to_string();
            }
        }
    }
    g.estilo.clone()
}

/// Un número fijo por texto (para que las letras sueltas caigan siempre igual en el mismo renglón).
fn semilla(texto: &str, k: usize) -> f32 {
    let mut h: u32 = 2_166_136_261;
    for b in texto.bytes() {
        h = (h ^ u32::from(b)).wrapping_mul(16_777_619);
    }
    h = (h ^ k as u32).wrapping_mul(2_654_435_761);
    (h >> 8) as f32 / (1u32 << 24) as f32
}

/// Texto con sombra suave, para leerse sobre el mármol y el video.
fn texto_sombra(ui: &mut Ui, texto: &str, r: Rect, estilo: TextStyle, c: Color) {
    let sombra = ui.pal.shadow.with_alpha(0.35 * c.a);
    ui.p.text(texto, Rect::new(r.x + 2.0, r.y + 3.0, r.w, r.h), estilo, sombra);
    ui.p.text(texto, r, estilo, c);
}

/// Estilo del texto de la letra a `tam` px.
fn letra_estilo(tam: f32, peso: f32) -> TextStyle {
    TextStyle::new(tam).weight(peso).face("Bahnschrift")
}

/// Tamaño para que `texto` quepa en `ancho` (sin pasar de `maximo`).
fn cabe(ui: &mut Ui, texto: &str, ancho: f32, maximo: f32, peso: f32) -> f32 {
    let (w, _) = ui.p.measure(texto, letra_estilo(maximo, peso));
    if w > ancho && w > 0.0 { (maximo * ancho / w).max(10.0) } else { maximo }
}

/// La letra con el estilo del género de la canción (estilo "luna_genero" del widget lyrics). Los estilos salen de
/// los carteles que mandó el usuario; el género lo averigua Luna una vez por artista (luna/genero.py):
///   gigante  (rap, trap, reguetón, hip hop): la 1.ª palabra arriba a la izquierda y la que se canta abajo a la
///            derecha, enormes ("SOME ... SAY").
///   escalera (pop, j-pop, k-pop, latino; también mientras Luna no contesta): los pedazos del renglón uno bajo otro,
///            alternando izquierda y derecha conforme se cantan ("believe me / it's alright / ...").
///   repetido (electrónica, EDM, house): la palabra más larga repetida en renglones, en contorno y la última llena.
///   letras   (rock, metal, punk): las letras de la palabra que se canta sueltas y giradas, y el renglón abajo.
///   diagonal (balada, R&B, soul, jazz): los renglones girados, en escalón.
///   circulo  (tranquila: lo-fi, acústica, folk, ambiental, clásica): el renglón alrededor de un círculo que gira.
///   espejo   (indie, alternativa): el renglón y su reflejo de cabeza.
pub fn letra_genero(ui: &mut Ui, widget: &Widget, r: Rect, pantalla: Rect, view: DeskView) {
    if modo_disco(ui) {
        if luna_vitrina::sueltas(ui) {
            luna_vitrina::letra_pieza(ui, widget, r, pantalla, view.editing);
        }
        return; // la letra va alrededor del disco (anillo_letra)
    }
    if lista_abierta() {
        return; // la lista de canciones queda arriba de todo
    }
    let _ = widget;
    let Some(track) = ui.state.media.clone() else { return };
    let estilo = estilo_de(&track.title, &track.artist);
    let blanco = Color::rgba(1.0, 1.0, 1.0, 0.96);
    let acento = saturar(ui.pal.primary, 1.5).mix(Color::rgba(1.0, 1.0, 1.0, 1.0), 0.35);
    let Some(view) = ui.state.lyrics.clone() else {
        let tam = cabe(ui, &track.title, r.w * 0.9, r.h * 0.3, 800.0);
        texto_sombra(ui, &track.title, r, letra_estilo(tam, 800.0).center(), blanco.with_alpha(0.7));
        return;
    };
    // Mismo reloj que los demás estilos (con lo aprendido de la voz).
    exportar_letra(&track, &view.lines);
    let Some(posicion) = posicion_de_letra(&track, Instant::now(), view.offset_ms) else { return };
    let Some(i) = moon_core::lyrics::index_at(&view.lines, posicion) else { return };
    let linea = &view.lines[i];
    let texto = linea.text.trim();
    if texto.is_empty() {
        return; // parte instrumental: solo el mármol
    }
    // Las palabras y cuántas ya se cantaron (si la letra no trae tiempos por palabra, se reparten en el renglón).
    let palabras: Vec<&str> = texto.split_whitespace().collect();
    let siguiente = view.lines.get(i + 1).map_or(linea.at + Duration::from_secs(4), |l| l.at);
    let largo = siguiente.saturating_sub(linea.at).as_secs_f32().max(0.5);
    let dentro = posicion.saturating_sub(linea.at).as_secs_f32();
    let cantadas = if linea.words.is_empty() {
        ((dentro / (largo * 0.85)) * palabras.len() as f32).ceil().clamp(1.0, palabras.len() as f32) as usize
    } else {
        moon_core::lyrics::words_at(linea, posicion).clamp(1, palabras.len())
    };
    let entra = ease(dentro / 0.35); // cada renglón aparece en 0.35 s
    let c = blanco.with_alpha(0.96 * entra);
    let a = acento.with_alpha(0.96 * entra);
    match estilo.as_str() {
        "gigante" => {
            let primera = palabras[0].to_uppercase();
            let actual = palabras[cantadas - 1].to_uppercase();
            let tam = r.h * 0.42;
            let t1 = cabe(ui, &primera, r.w * 0.7, tam, 900.0);
            texto_sombra(ui, &primera, Rect::new(r.x, r.y, r.w, t1 * 1.2), letra_estilo(t1, 900.0), c);
            if cantadas > 1 {
                let t2 = cabe(ui, &actual, r.w * 0.7, tam, 900.0);
                let (w, _) = ui.p.measure(&actual, letra_estilo(t2, 900.0));
                let caja = Rect::new(r.right() - w - 4.0, r.bottom() - t2 * 1.2, w + 4.0, t2 * 1.2);
                texto_sombra(ui, &actual, caja, letra_estilo(t2, 900.0), a);
            }
        }
        "repetido" => {
            let palabra = palabras.iter().max_by_key(|p| p.chars().count()).copied().unwrap_or("").to_uppercase();
            let filas = 5;
            let alto = r.h / filas as f32;
            let tam = cabe(ui, &palabra, r.w * 0.95, alto * 0.9, 900.0);
            let estilo = letra_estilo(tam, 900.0).center();
            for k in 0..filas {
                let caja = Rect::new(r.x, r.y + k as f32 * alto, r.w, alto);
                if k + 1 == filas {
                    texto_sombra(ui, &palabra, caja, estilo, a);
                } else {
                    let visible = ((entra * filas as f32) - k as f32).clamp(0.0, 1.0);
                    ui.p.text_outline(&palabra, caja, estilo, 1.6, blanco.with_alpha(0.85 * visible), false);
                }
            }
        }
        "letras" => {
            let palabra = palabras[cantadas - 1];
            let letras: Vec<char> = palabra.chars().collect();
            let n = letras.len().max(1);
            let tam = (r.h * 0.34).min(r.w * 0.8 / n as f32 * 1.3);
            let estilo = letra_estilo(tam, 800.0).center();
            let paso = (r.w * 0.8) / n as f32;
            for (k, letra) in letras.iter().enumerate() {
                let s = letra.to_string();
                let cx = r.x + r.w * 0.1 + paso * (k as f32 + 0.5);
                let cy = r.y + r.h * 0.42 + (semilla(palabra, k) - 0.5) * r.h * 0.35;
                let giro = (semilla(palabra, k + 31) - 0.5) * 70.0;
                let caja = Rect::new(cx - tam, cy - tam * 0.7, tam * 2.0, tam * 1.4);
                ui.p.rotated(giro, cx, cy, |p| {
                    p.text(&s, caja, estilo, c);
                });
            }
            let tam = cabe(ui, texto, r.w * 0.9, r.h * 0.12, 800.0);
            texto_sombra(ui, texto, Rect::new(r.x, r.bottom() - tam * 1.4, r.w, tam * 1.4),
                         letra_estilo(tam, 800.0).center(), a);
        }
        "diagonal" => {
            let pedazos = pedazos(&palabras, 3);
            let tam = (r.h * 0.17).min(70.0);
            let (cx, cy) = r.center();
            let mostrar = mostrados(&pedazos, cantadas);
            ui.p.rotated(-28.0, cx, cy, |p| {
                for (k, pedazo) in pedazos.iter().enumerate().take(mostrar) {
                    let y = cy - tam * 2.0 + k as f32 * tam * 1.35;
                    let x = cx - r.w * 0.3 + k as f32 * tam * 1.2;
                    let caja = Rect::new(x, y, r.w, tam * 1.3);
                    let col = if k + 1 == mostrar { a } else { c };
                    p.text(pedazo, Rect::new(caja.x + 2.0, caja.y + 3.0, caja.w, caja.h), letra_estilo(tam, 800.0),
                           Color::rgba(0.0, 0.0, 0.0, 0.3 * entra));
                    p.text(pedazo, caja, letra_estilo(tam, 800.0), col);
                }
            });
        }
        "circulo" => {
            let letras: Vec<char> = format!("{texto} · ").chars().collect();
            let radio = r.h * 0.4;
            let (cx, cy) = r.center();
            let tam = (2.0 * std::f32::consts::PI * radio / letras.len().max(1) as f32 * 1.6).clamp(14.0, r.h * 0.12);
            let estilo = letra_estilo(tam, 700.0).center();
            let giro0 = tiempo() * 8.0;
            let n = letras.len().max(1) as f32;
            for (k, letra) in letras.iter().enumerate() {
                let ang = giro0 + k as f32 / n * 360.0;
                let rad = (ang - 90.0).to_radians();
                let (x, y) = (cx + radio * rad.cos(), cy + radio * rad.sin());
                let s = letra.to_string();
                let caja = Rect::new(x - tam, y - tam * 0.7, tam * 2.0, tam * 1.4);
                let col = if (k as f32) < n * cantadas as f32 / palabras.len() as f32 { a } else { c };
                ui.p.rotated(ang, x, y, |p| {
                    p.text(&s, caja, estilo, col);
                });
            }
        }
        "espejo" => {
            let tam = cabe(ui, texto, r.w * 0.9, r.h * 0.2, 800.0);
            let estilo = letra_estilo(tam, 800.0).center();
            let arriba = Rect::new(r.x, r.y + r.h * 0.25, r.w, tam * 1.3);
            texto_sombra(ui, texto, arriba, estilo, c);
            let abajo = Rect::new(r.x, r.y + r.h * 0.55, r.w, tam * 1.3);
            let (cx, cy) = abajo.center();
            ui.p.rotated(180.0, cx, cy, |p| {
                p.text(texto, abajo, estilo, a.with_alpha(0.55 * entra));
            });
        }
        _ => {
            // escalera (pop y lo que Luna aún no conoce)
            let pedazos = pedazos(&palabras, 4);
            let mostrar = mostrados(&pedazos, cantadas);
            let alto = r.h / 4.0;
            for (k, pedazo) in pedazos.iter().enumerate().take(mostrar) {
                let tam = cabe(ui, pedazo, r.w * 0.6, alto * 0.78, 800.0);
                let (w, _) = ui.p.measure(pedazo, letra_estilo(tam, 800.0));
                let x = if k % 2 == 0 { r.x + r.w * 0.08 * k as f32 } else { r.right() - w - r.w * 0.08 * (3 - k) as f32 };
                let caja = Rect::new(x, r.y + k as f32 * alto, w + 4.0, alto);
                let col = if k + 1 == mostrar { a } else { c };
                texto_sombra(ui, pedazo, caja, letra_estilo(tam, 800.0), col);
            }
        }
    }
}

/// El renglón en `n` pedazos de palabras casi iguales.
fn pedazos(palabras: &[&str], n: usize) -> Vec<String> {
    let n = n.min(palabras.len()).max(1);
    let por = palabras.len().div_ceil(n);
    palabras.chunks(por.max(1)).map(|c| c.join(" ")).collect()
}

/// Cuántos pedazos se ven: los que ya empezaron a cantarse.
fn mostrados(pedazos: &[String], cantadas: usize) -> usize {
    let mut cuenta = 0;
    let mut visto = 0;
    for p in pedazos {
        if cuenta < cantadas {
            visto += 1;
        }
        cuenta += p.split_whitespace().count();
    }
    visto.max(1)
}


#[cfg(test)]
mod pruebas_periodo_pulso {
    use super::*;

    #[test]
    fn confirma_el_pulso_y_tolera_un_golpe_perdido() {
        let mut p = PeriodoPulso::default();
        p.agregar(0.50);
        p.agregar(0.52);
        assert!(p.subdivision(0.2, true).is_none());
        p.agregar(0.48);
        let base = p.segundos;
        p.agregar(1.0);
        assert!((p.subdivision(0.2, true).unwrap().segundos - base).abs() < 0.03);
        assert!(p.subdivision(0.8, true).is_none());
        assert!(p.subdivision(0.3, false).is_none());
        p.agregar(0.31);
        assert!(p.subdivision(0.2, true).is_none());
    }
}
