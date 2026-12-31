//! Moon y su motor de música, sin nadie en medio (2026-12-23). Usuario: "los clics deben llegar directo a Sona", "Moon solo
//! modifica los estilos y Sona se hace el motor musical de Luna" y "conéctala con Moon y quita el panel viejo".
//!
//! Luna Musica (nuestra copia de Sona, un programa aparte: E:\Luna\Programas\LunaMusica) pone sus propias piezas sobre el
//! escritorio Música: menú, buscador, reproductor y lista. Aquí Moon la abre, le dice cuándo verse y con qué estilo
//! (luna_musica_piezas.json), lee cómo va (luna_musica_motor.json) y le pide lo demás por su puente: una dirección de esta misma
//! PC con una clave que cambia cada vez que se abre. En una PC sin esa copia, todo sigue como antes.
use super::{carpeta, datos, guardar_estado_musica, lanzador, luna_vitrina};
use moon_theme::Color;
use serde_json::{Value, json};
use std::{
    io::{Read, Write},
    net::TcpStream,
    path::PathBuf,
    sync::{Mutex, atomic::{AtomicU32, AtomicU64, Ordering}},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

/// Las piezas que se pueden mover, con el nombre que lee la gente.
pub(super) const PIEZAS: [(&str, &str); 5] = [("buscador", "Buscador"), ("pantalla", "Resultados"),
    ("reproductor", "Reproductor"), ("cola", "Lista"), ("sonando", "Sonando")];
/// Escribe cada 3 s; pasado esto, ya no está.
const VIGENCIA_MS: u64 = 10_000;

/// Dónde está nuestra copia, si esta PC la tiene.
fn programa() -> Option<PathBuf> {
    static VISTO: Mutex<Option<(Instant, Option<PathBuf>)>> = Mutex::new(None);
    let mut visto = VISTO.lock().ok()?;
    if let Some((cuando, ruta)) = visto.as_ref() && cuando.elapsed() < Duration::from_secs(10) {
        return ruta.clone();
    }
    let ruta = lanzador().and_then(|(_, raiz)| {
        Some(std::path::Path::new(&raiz).parent()?.join("Programas").join("LunaMusica").join("LunaMusica.exe"))
    }).filter(|r| r.is_file());
    *visto = Some((Instant::now(), ruta.clone()));
    ruta
}

/// ¿La música de Moon la hace nuestra Sona? Con ella no hay otro entorno: las demás cuentas solo le pasan sus listas.
pub fn propio() -> bool {
    if cfg!(test) {
        return std::env::var_os("MOON_MOTOR").is_some();
    }
    programa().is_some()
}

pub(super) fn es_propia(fuente: &str) -> bool {
    let f = fuente.to_ascii_lowercase();
    f == "lunamusica" || f == "lunamusica.exe" || f.ends_with("\\lunamusica.exe")
}

fn ahora_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64)
}

fn vigente(v: &Value, ahora: u64) -> bool {
    v["cuando"].as_u64().is_some_and(|c| ahora.saturating_sub(c) < VIGENCIA_MS)
}

/// Lo que dice de sí misma, si está abierta.
fn estado() -> Option<Value> {
    Some(datos("luna_musica_motor.json")).filter(|v| vigente(v, ahora_ms()))
}

// ---------------------------------------------------------------- pedirle cosas

/// Una letra o número tal cual; lo demás en %XX.
fn codificar(t: &str) -> String {
    t.bytes().map(|b| if b.is_ascii_alphanumeric() || b"-_.~".contains(&b) { char::from(b).to_string() } else { format!("%{b:02X}") }).collect()
}

/// «127.0.0.1:puerto» y «/clave» de su puente; nada que no sea de esta PC.
fn partir_puente(base: &str) -> Option<(&str, &str)> {
    let resto = base.strip_prefix("http://")?;
    let (donde, clave) = resto.split_at(resto.find('/')?);
    donde.strip_prefix("127.0.0.1:")?.parse::<u16>().ok()?;
    (clave.len() > 8 && clave[1..].bytes().all(|b| b.is_ascii_alphanumeric())).then_some((donde, clave))
}

/// Le manda una orden directamente (en otro hilo: el escritorio no espera).
pub(super) fn pedir(orden: &'static str, lleva: &[(&str, &str)]) {
    let pares: Vec<String> = lleva.iter().map(|(k, v)| format!("{k}={}", codificar(v))).collect();
    let Some(v) = estado() else {
        asegurar();
        return moon_shell::log::line(&format!("sona: «{orden}» no llegó, se está abriendo"));
    };
    if matches!(orden, "buscar" | "cuentas") && let Some(pid) = v["pid"].as_u64() {
        // SAFETY: le cede el teclado solo a ese proceso, para escribir en su buscador.
        let _ = unsafe { windows::Win32::UI::WindowsAndMessaging::AllowSetForegroundWindow(pid as u32) };
    }
    let _ = std::thread::Builder::new().name("pide-sona".into()).spawn(move || {
        let Some((donde, clave)) = v["puente"].as_str().and_then(partir_puente) else { return };
        let mande = || -> std::io::Result<String> {
            let mut c = TcpStream::connect(donde)?;
            c.set_read_timeout(Some(Duration::from_secs(15)))?;
            write!(c, "GET {clave}/{orden}?{} HTTP/1.1\r\nHost: {donde}\r\nConnection: close\r\n\r\n", pares.join("&"))?;
            let mut r = [0; 12];
            c.read_exact(&mut r)?;
            Ok(String::from_utf8_lossy(&r[9..]).into_owned())
        };
        match mande() {
            Ok(r) if r == "200" => {}
            Ok(r) => moon_shell::log::line(&format!("sona: «{orden}» no se pudo ({r})")),
            Err(e) => moon_shell::log::line(&format!("sona: «{orden}» no llegó: {e}")),
        }
    });
}

/// El buscador de Sona, listo para escribir. Fuera del escritorio Música sale encima de los programas (y otra vez lo quita).
pub(super) fn buscar(encima: bool) {
    pedir("buscar", &[("encima", if encima { "1" } else { "0" })]);
}

/// Su menú de cuentas: qué cuenta de música lee.
pub(super) fn cuentas(encima: bool) {
    pedir("cuentas", &[("encima", if encima { "1" } else { "0" })]);
}

/// La dirección del video de esta canción, si Sona ya lo encontró.
pub(super) fn video(titulo: &str) -> Option<String> {
    let v = estado()?;
    let url = v["video_url"].as_str().filter(|u| u.starts_with("http://127.0.0.1:"))?;
    (v["titulo"].as_str()?.trim() == titulo.trim()).then(|| url.to_string())
}

/// Con la cuenta de Apple, el video es el de Apple: ni el que la Sona vieja bajó de YouTube ni otro.
pub(super) fn solo_apple() -> bool {
    propio() && estado().is_some_and(|v| v["de"] == "apple")
}

/// Con la cuenta de Apple suena su app oficial, manejada por Sona: la bocina mueve la de esa app.
pub(super) fn suena_apple() -> bool {
    propio() && estado().is_some_and(|v| v["suena"] == "apple")
}

/// Tiene abierto al centro su buscador, su biblioteca o sus estadísticas: lo que Moon dibuja ahí quedaría a medio tapar.
pub(super) fn abierta() -> bool {
    propio() && estado().is_some_and(|v| v["abierta"] == true)
}

/// El programa del mezclador que lleva la música.
pub(super) fn es_su_sonido(ruta: &str, apple: bool) -> bool {
    if apple { ruta.to_ascii_lowercase().ends_with("\\amplibraryagent.exe") } else { super::es_motor(ruta) }
}

/// Cómo va, en una línea para los ajustes.
pub(super) fn linea() -> String {
    estado().map_or_else(|| "Sona: abriendo…".into(), |v| en_palabras(&v))
}

fn en_palabras(v: &Value) -> String {
    let fase = match v["fase"].as_str().unwrap_or("") {
        "playing" => "sonando", "paused" => "en pausa", "resolving" | "buffering" => "cargando", "error" => "con un fallo", _ => "lista",
    };
    let errores = v["errores"].as_u64().unwrap_or(0);
    format!("Sona: {fase} · {} MB · {} · {}", v["memoria_mb"].as_u64().unwrap_or(0),
        if v["cuenta"] == true { "con cuenta" } else { "sin cuenta" },
        match errores { 0 => "sin errores".to_string(), 1 => "1 error".into(), n => format!("{n} errores") })
}

// ---------------------------------------------------------------- abrirla y vestirla

/// El color del álbum que está dibujando Moon: las piezas llevan el mismo vidrio.
static COLOR: AtomicU32 = AtomicU32::new(0x0B_0B0E);

pub(super) fn color(c: Color) {
    let n = |x: f32| (x.clamp(0.0, 1.0) * 255.0) as u32;
    COLOR.store(n(c.r) << 16 | n(c.g) << 8 | n(c.b), Ordering::Relaxed);
}

/// La abre si no está. Si se cierra una y otra vez, no insiste.
pub(super) fn asegurar() {
    static ABIERTAS: Mutex<Vec<Instant>> = Mutex::new(Vec::new());
    if cfg!(test) || estado().is_some() {
        return;
    }
    let (Some(ruta), Ok(mut abiertas)) = (programa(), ABIERTAS.lock()) else { return };
    abiertas.retain(|t| t.elapsed() < Duration::from_secs(900));
    if abiertas.len() >= 4 || abiertas.last().is_some_and(|t| t.elapsed() < Duration::from_secs(20)) {
        return;
    }
    abiertas.push(Instant::now());
    let hecho = std::process::Command::new(&ruta).arg("--escritorio").current_dir(ruta.parent().unwrap_or(&ruta)).spawn();
    moon_shell::log::line(&match hecho {
        Ok(_) => "sona: abierta".to_string(),
        Err(e) => format!("sona: no se pudo abrir: {e}"),
    });
}

fn estilo(a: &luna_vitrina::Ajustes, visible: bool, color: u32) -> Value {
    // La lista y «Sonando» caen donde se abren los ajustes: se apartan mientras están abiertos (tapaban sus botones).
    let libre = !luna_vitrina::panel_abierto();
    let ver = |p: &str| match p { "buscador" => a.sona_buscador, "reproductor" => a.sona_reproductor, "cola" | "sonando" => libre, _ => true };
    let mut piezas: serde_json::Map<String, Value> = PIEZAS.iter().map(|(p, _)| {
        let va = |eje: &str| a.mover.get(&format!("{p}_{eje}")).copied().unwrap_or(0);
        ((*p).to_string(), json!({"ver": ver(p), "dx": va("x"), "dy": va("y")}))
    }).collect();
    piezas.insert("menu".into(), json!({"ver": a.sona_menu})); // sus opciones van repartidas en el buscador y el reproductor
    json!({"visible": visible, "color": format!("#{color:06X}"), "opaco": a.sona_opaco, "radio": a.sona_radio, "texto": a.sona_texto, "piezas": piezas})
}

/// Lo que pidió la persona en el menú de cuentas de Sona: (cuándo, qué, plataforma).
fn peticion(v: &Value, ahora: u64) -> Option<(u64, &'static str, String)> {
    let n = v["n"].as_u64().filter(|n| ahora.saturating_sub(*n) < 15_000)?;
    let orden = match v["orden"].as_str()? { "cuenta" => "cuenta", "plataforma" => "plataforma", _ => return None };
    let cual = v["id"].as_str().filter(|c| !c.is_empty() && *c != "sona" && c.bytes().all(|b| b.is_ascii_lowercase()))?;
    Some((n, orden, cual.to_string()))
}

/// Cada segundo, y al entrar o salir de Música: que esté abierta, y que se vea solo donde toca.
pub fn revisar(en_musica: bool) {
    static DICHO: Mutex<String> = Mutex::new(String::new());
    if cfg!(test) || programa().is_none() {
        return;
    }
    if en_musica {
        asegurar();
        // Desde su menú de cuentas: que Luna le lea las listas de otra. Una petición vieja no cuenta.
        static ATENDIDA: AtomicU64 = AtomicU64::new(0);
        if let Some((n, orden, cual)) = peticion(&datos("luna_musica_pide.json"), ahora_ms())
            && ATENDIDA.swap(n, Ordering::Relaxed) != n
        {
            super::luna_explorar::hacer(orden, &cual);
        }
    }
    let nuevo = estilo(&luna_vitrina::ajustes(), en_musica, COLOR.load(Ordering::Relaxed)).to_string();
    if let Ok(mut dicho) = DICHO.lock() && (*dicho != nuevo || !carpeta().join("luna_musica_piezas.json").is_file()) {
        guardar_estado_musica("luna_musica_piezas.json", nuevo.as_bytes());
        *dicho = nuevo;
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_puente_es_solo_de_esta_pc() {
        assert_eq!(partir_puente("http://127.0.0.1:51234/abcdefghijk23"), Some(("127.0.0.1:51234", "/abcdefghijk23")));
        for malo in ["http://10.0.0.5:80/abcdefghijk23", "http://127.0.0.1:x/abcdefghijk23", "http://127.0.0.1:80/a b\r\nX: 1abcdef",
                     "https://127.0.0.1:80/abcdefghijk23", "http://127.0.0.1:80", ""] {
            assert_eq!(partir_puente(malo), None, "{malo}");
        }
        assert_eq!(codificar("Qué & así/ñ"), "Qu%C3%A9%20%26%20as%C3%AD%2F%C3%B1");
    }

    #[test]
    fn se_reconoce_y_se_sabe_si_sigue_abierta() {
        assert!(es_propia("LunaMusica.exe") && es_propia(r"E:\Luna\Programas\LunaMusica\LunaMusica.exe") && !es_propia("Sona.exe"));
        let agente = r"C:\Program Files\WindowsApps\AppleInc.AppleMusicWin\AMPLibraryAgent.exe";
        assert!(es_su_sonido(agente, true) && !es_su_sonido(agente, false) && !es_su_sonido("LunaMusica.exe", true));
        let v = json!({"cuando": 100_000, "fase": "playing", "memoria_mb": 190, "cuenta": false, "errores": 1});
        assert!(vigente(&v, 105_000) && !vigente(&v, 120_000) && !vigente(&json!({}), 0));
        let p = |t: &str| peticion(&serde_json::from_str(t).unwrap(), 20_000);
        assert_eq!(p(r#"{"n": 15000, "orden": "cuenta", "id": "spotify"}"#), Some((15_000, "cuenta", "spotify".into())));
        assert!(p(r#"{"n": 1000, "orden": "cuenta", "id": "spotify"}"#).is_none() && p(r#"{"n": 15000, "orden": "buscar", "id": "spotify"}"#).is_none());
        assert_eq!(en_palabras(&v), "Sona: sonando · 190 MB · sin cuenta · 1 error");
    }

    #[test]
    fn el_estilo_dice_que_se_ve_y_donde() {
        let mut a = luna_vitrina::Ajustes { sona_menu: false, ..Default::default() };
        a.mover.insert("buscador_x".into(), -12);
        let v = estilo(&a, true, 0x12_34AB);
        assert_eq!((v["color"].as_str(), v["visible"].as_bool()), (Some("#1234AB"), Some(true)));
        assert_eq!((v["piezas"]["menu"]["ver"].as_bool(), v["piezas"]["buscador"]["dx"].as_i64()), (Some(false), Some(-12)));
    }
}